import csv
import json

from cse_chunk.cli import main
from cse_chunk.runner import SUMMARY_NAME, chunks_path, read_chunks
from docs import INCOME_ROWS, words, write_report

REPORT = "N/NATIONS TRUST BANK PLC/nationstrustbankplc_2024"


def setup(tmp_path, extra=""):
    extracted = tmp_path / "extracted"
    pages = [
        [("text", "Cover page.")],
        [("heading", "Message from the Chairman"), ("text", words(300))],
        [("heading", "Statement of Profit or Loss"), ("table", INCOME_ROWS, 2)],
        [("text", "Board of directors profiles.")],
    ]
    write_report(extracted, REPORT, pages, {2: "chairman_message", 3: "profit_or_loss"})
    config = tmp_path / "config.yaml"
    config.write_text(
        "input_dir: extracted\noutput_dir: out\n"
        "chunking:\n  target_tokens: 200\n  min_tokens: 20\n  max_tokens: 300\n  overlap_tokens: 20\n" + extra,
        encoding="utf-8",
    )
    return config, tmp_path / "out"


def summary(out):
    with (out / SUMMARY_NAME).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def test_run_writes_jsonl_chunks_and_a_summary(tmp_path):
    config, out = setup(tmp_path)
    assert main(["run", "--config", str(config)]) == 0
    path = chunks_path(out, REPORT, "structure_aware")
    assert path.name == "nationstrustbankplc_2024.structure_aware.chunks.jsonl"
    records = read_chunks(path)
    assert {r["section"] for r in records} == {"chairman_message", "profit_or_loss"}
    assert [r["index"] for r in records] == list(range(len(records)))
    assert records[0]["_id"] == f"{REPORT}#structure_aware#0000"
    assert records[0]["company"] == "NATIONS TRUST BANK PLC" and records[0]["year"] == 2024
    assert not any("Cover page" in r["text"] or "Board of directors" in r["text"] for r in records)
    assert records[-1]["type"] == "table" and "Revenue | 1,234,567 | 1,100,000" in records[-1]["text"]
    [row] = summary(out)
    assert row["status"] == "done" and row["sections"] == "2/11" and int(row["chunks"]) == len(records)


def test_all_strategies_can_be_run_side_by_side(tmp_path):
    config, out = setup(tmp_path)
    assert main(["run", "--config", str(config), "--strategy", "all"]) == 0
    rows = {row["strategy"]: row for row in summary(out)}
    assert set(rows) == {"structure_aware", "fixed_size", "whole_document"}
    assert rows["whole_document"]["chunks"] == "1" and rows["whole_document"]["sections"] == "all"
    for strategy in rows:
        assert chunks_path(out, REPORT, strategy).is_file()


def test_done_reports_are_skipped_unless_forced(tmp_path, capsys):
    config, out = setup(tmp_path)
    main(["run", "--config", str(config)])
    path = chunks_path(out, REPORT, "structure_aware")
    path.write_text(json.dumps({"_id": "old"}) + "\n", encoding="utf-8")
    main(["run", "--config", str(config)])
    assert "1 skipped" in capsys.readouterr().out
    assert read_chunks(path) == [{"_id": "old"}]
    main(["run", "--config", str(config), "--force"])
    assert read_chunks(path)[0]["_id"].endswith("#0000")


def test_a_broken_report_is_recorded_and_the_run_fails(tmp_path):
    config, out = setup(tmp_path)
    (tmp_path / "extracted" / "N" / "NATIONS TRUST BANK PLC" / "nationstrustbankplc_2024.json").write_text("{", encoding="utf-8")
    assert main(["run", "--config", str(config)]) == 1
    [row] = summary(out)
    assert row["status"] == "error" and "not valid JSON" in row["error"]


def test_only_selects_reports_and_keeps_other_summary_rows(tmp_path):
    config, out = setup(tmp_path)
    write_report(tmp_path / "extracted", "S/SAMPATH BANK PLC/sampath_2023", [[("text", words(50))]], {1: "ceo_review"})
    main(["run", "--config", str(config)])
    main(["run", "--config", str(config), "--only", "sampath", "--force"])
    assert {row["company"] for row in summary(out)} == {"NATIONS TRUST BANK PLC", "SAMPATH BANK PLC"}


def test_missing_input_folder_is_reported(tmp_path, capsys):
    config = tmp_path / "config.yaml"
    config.write_text("input_dir: nope\noutput_dir: out\n", encoding="utf-8")
    assert main(["run", "--config", str(config)]) == 2
    assert "input folder not found" in capsys.readouterr().err
