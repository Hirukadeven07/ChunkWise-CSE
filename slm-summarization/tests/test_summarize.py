import json

from cse_summarize.chunker import make_chunks
from cse_summarize.cli import main
from cse_summarize.loader import Block, Report
from cse_summarize.summarize import summarize_report
from helpers import FakeLLM, docling_doc, sections_file, write_report


def report_with(blocks):
    return Report("A/X/X_2022", "X PLC", 2022, blocks, False)


def blocks_for(sections: dict[str, int], pages_per_section=2):
    """`count` paragraphs per section, on consecutive pages."""
    blocks, page = [], 1
    for name, count in sections.items():
        for i in range(count):
            blocks.append(Block("paragraph", f"{name} paragraph {i} about revenue of Rs. 1,234 Mn.", page, page, name, name))
            page += 1
    return blocks


def test_map_reduce_makes_chunk_section_and_overall_summaries():
    report = report_with(blocks_for({"Chairman": 6, "Risk": 1}))
    chunks = make_chunks(report.blocks, 40, 0)
    llm = FakeLLM()
    result = summarize_report(report, chunks, llm, 7000)
    chairman, risk = result.sections
    assert len(chairman.chunks) > 1 and chairman.summary and not chairman.error
    # A section with one chunk reuses that chunk's summary instead of calling the model again.
    assert risk.summary == risk.chunks[0].summary
    assert result.overall.summary and result.stats["failed_calls"] == 0
    # One call per chunk, one for the Chairman section, one for the overall summary.
    assert result.stats["model_calls"] == len(chunks) + 2
    assert "Chairman" in llm.prompts[-1] and "Risk" in llm.prompts[-1]


def test_invented_page_numbers_are_dropped():
    report = report_with(blocks_for({"Chairman": 2}))
    result = summarize_report(report, make_chunks(report.blocks, 700, 0), FakeLLM(pages=[1, 2, 999]), 7000)
    assert result.sections[0].chunks[0].pages == [1, 2]
    assert 999 not in result.overall.pages


def test_a_failed_chunk_is_recorded_and_the_run_carries_on():
    report = report_with(blocks_for({"Chairman": 1, "Risk": 1}))
    llm = FakeLLM(fail_on="Section: Risk")
    result = summarize_report(report, make_chunks(report.blocks, 700, 0), llm, 7000)
    chairman, risk = result.sections
    assert not chairman.error
    assert risk.chunks[0].error.startswith("reply is not valid JSON") and risk.error
    assert result.overall.summary and result.stats["failed_calls"] == 1


def test_everything_failing_gives_an_error_not_a_crash():
    report = report_with(blocks_for({"Chairman": 1}))
    result = summarize_report(report, make_chunks(report.blocks, 700, 0), FakeLLM(fail_on="annual report"), 7000)
    assert result.overall.error and not result.overall.summary


def test_empty_section_list_still_writes_an_error():
    result = summarize_report(report_with([]), [], FakeLLM(), 7000)
    assert result.sections == [] and result.overall.error


def test_many_chunk_summaries_are_combined_in_groups_when_they_do_not_fit():
    report = report_with(blocks_for({"Notes": 40}))
    chunks = make_chunks(report.blocks, 20, 0)
    llm = FakeLLM()
    # A tiny budget forces the section's summaries to be combined in several rounds.
    result = summarize_report(report, chunks, llm, 700)
    assert result.sections[0].summary
    assert result.stats["model_calls"] > len(chunks) + 2


def test_prompts_carry_the_rules_and_the_source_text():
    report = report_with(blocks_for({"Chairman": 1}))
    llm = FakeLLM()
    summarize_report(report, make_chunks(report.blocks, 700, 0), llm, 7000)
    first = llm.prompts[0]
    assert "Use only the information in the text below" in first
    assert "Rs. 1,234 Mn" in first and "X PLC" in first and "p. 1" in first


def test_cli_run_writes_json_and_markdown(tmp_path):
    data, out = tmp_path / "data", tmp_path / "out"
    doc = docling_doc(
        ("page_header", "COMPANY PLC", 1),
        ("section_header", "Chairman's Message", 2),
        ("text", "Revenue was Rs. 1,234 Mn in 2022.", 2),
        ("section_header", "Risk Management", 5),
        ("text", "Currency risk rose.", 5),
    )
    sections = sections_file(doc, {1: "chairman_message", 2: "chairman_message"}, {"chairman_message": "Chairman's message"})
    write_report(data, doc, sections)
    config = tmp_path / "config.yaml"
    config.write_text(f"input_dir: {data}\noutput_dir: {out}\n")

    assert main(["run", "--config", str(config)], llm=FakeLLM()) == 0
    summary = json.loads((out / "A" / "COMPANY PLC" / "COMPANY_PLC_2022.summary.json").read_text())
    assert summary["model"] == "fake-model" and summary["company"] == "COMPANY PLC" and summary["year"] == 2022
    assert [s["name"] for s in summary["sections"]] == ["Chairman's message", "Risk Management"]
    assert summary["overall"]["summary"] and summary["stats"]["used_sections_file"]
    assert summary["settings"]["chunking.target_tokens"] == 700
    md = (out / "A" / "COMPANY PLC" / "COMPANY_PLC_2022.summary.md").read_text()
    assert "## Overall summary" in md and "### Chairman's message (p. 2)" in md

    # A second run skips the report; --force summarises it again.
    llm = FakeLLM()
    assert main(["run", "--config", str(config)], llm=llm) == 0 and llm.prompts == []
    assert main(["run", "--config", str(config), "--force", "--only", "company"], llm=llm) == 0 and llm.prompts


def test_cli_run_with_no_reports_fails_clearly(tmp_path, capsys):
    (tmp_path / "data").mkdir()
    config = tmp_path / "config.yaml"
    config.write_text(f"input_dir: {tmp_path / 'data'}\noutput_dir: {tmp_path / 'out'}\n")
    assert main(["run", "--config", str(config)], llm=FakeLLM()) == 1
    assert "No extracted reports" in capsys.readouterr().err
