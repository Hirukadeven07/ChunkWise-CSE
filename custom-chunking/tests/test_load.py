import json

import pytest

from cse_chunk.config import ContentSettings
from cse_chunk.load import LoadError, find_reports, load_blocks, read_blocks, select
from cse_chunk.sections import SECTION_KEYS
from docs import INCOME_ROWS, make_report, write_report

ALL = ContentSettings()


def kinds(blocks):
    return [(b.kind, b.text) for b in blocks]


def test_blocks_follow_reading_order_through_groups():
    doc, tagged = make_report(
        [[("heading", "Message from the Chairman"), ("text", "A good year.")], [("list_item", "Growth")]],
        {1: "chairman_message", 2: "chairman_message"},
        grouped=True,
    )
    blocks = read_blocks(doc, tagged, ALL)
    assert kinds(blocks) == [
        ("heading", "Message from the Chairman"),
        ("paragraph", "A good year."),
        ("list_item", "Growth"),
    ]
    assert [b.page for b in blocks] == [1, 1, 2]
    assert {b.section for b in blocks} == {"chairman_message"}


def test_page_furniture_and_contents_pages_are_skipped():
    doc, tagged = make_report(
        [[("page_header", "Annual Report 2024"), ("document_index", "Chairman's message"),
          ("text", "Body."), ("page_footer", "12")]],
        {1: "chairman_message"},
    )
    assert kinds(read_blocks(doc, tagged, ALL)) == [("paragraph", "Body.")]
    kept = read_blocks(doc, tagged, ContentSettings(skip_page_furniture=False))
    assert ("paragraph", "Annual Report 2024") in kinds(kept)


def test_tables_become_rows_with_spanning_cells_written_once():
    doc, tagged = make_report([[("table", INCOME_ROWS, 2)]], {1: "profit_or_loss"})
    [table] = read_blocks(doc, tagged, ALL)
    assert table.kind == "table"
    assert table.header_rows == 2
    assert table.rows[0] == ("", "Group")
    assert table.rows[2] == ("Revenue", "1,234,567", "1,100,000")
    assert table.text.splitlines()[2] == "Revenue | 1,234,567 | 1,100,000"


def test_tables_and_picture_text_can_be_left_out():
    pages = [[("table", INCOME_ROWS, 2), ("picture", ["Revenue up 12%"]), ("text", "Body.")]]
    doc, tagged = make_report(pages, {1: "management_discussion"})
    assert [b.kind for b in read_blocks(doc, tagged, ALL)] == ["table", "picture_text", "paragraph"]
    only_text = ContentSettings(include_tables=False, include_picture_text=False)
    assert [b.kind for b in read_blocks(doc, tagged, only_text)] == ["paragraph"]


def test_only_the_chosen_sections_are_kept(tmp_path):
    write_report(
        tmp_path, "N/NTB PLC/ntb_2024",
        [[("text", "Cover.")], [("text", "Chair.")], [("text", "Board profiles.")], [("text", "Risk.")]],
        {1: None, 2: "chairman_message", 3: None, 4: "risk_management"},
    )
    [report] = find_reports(tmp_path)
    assert [b.text for b in load_blocks(report, ALL, SECTION_KEYS)] == ["Chair.", "Risk."]
    assert [b.text for b in load_blocks(report, ALL, ("risk_management",))] == ["Risk."]


def test_running_titles_repeated_on_many_pages_are_dropped(tmp_path):
    pages = [[("text", "Nations Trust Bank | Annual Report 2024"), ("text", f"Page {n} body text.")] for n in range(6)]
    write_report(tmp_path, "N/NTB PLC/ntb_2024", pages, {n: "notes" for n in range(1, 7)})
    [report] = find_reports(tmp_path)
    texts = [b.text for b in load_blocks(report, ALL, SECTION_KEYS)]
    assert len(texts) == 6 and all("body" in t for t in texts)


def test_reports_are_found_with_company_and_year(tmp_path):
    write_report(tmp_path, "N/NATIONS TRUST BANK PLC/nationstrustbankplc_2024", [[("text", "x")]], {})
    write_report(tmp_path, "S/SAMPATH BANK PLC/sampath_2023", [[("text", "x")]], {})
    (tmp_path / "S" / "SAMPATH BANK PLC" / "orphan.json").write_text("{}", encoding="utf-8")
    reports = find_reports(tmp_path)
    assert [(r.report_id, r.company, r.year) for r in reports] == [
        ("N/NATIONS TRUST BANK PLC/nationstrustbankplc_2024", "NATIONS TRUST BANK PLC", 2024),
        ("S/SAMPATH BANK PLC/sampath_2023", "SAMPATH BANK PLC", 2023),
    ]
    assert [r.company for r in select(reports, ["sampath"])] == ["SAMPATH BANK PLC"]


def test_a_broken_report_is_reported(tmp_path):
    json_path = write_report(tmp_path, "A/ACME/acme_2024", [[("text", "x")]], {})
    json_path.write_text("not json", encoding="utf-8")
    [report] = find_reports(tmp_path)
    with pytest.raises(LoadError, match="not valid JSON"):
        load_blocks(report, ALL, SECTION_KEYS)
    json_path.write_text(json.dumps({"schema_name": "Other"}), encoding="utf-8")
    with pytest.raises(LoadError, match="not a Docling document"):
        load_blocks(report, ALL, SECTION_KEYS)


def test_missing_input_folder_is_reported(tmp_path):
    with pytest.raises(FileNotFoundError):
        find_reports(tmp_path / "nope")
