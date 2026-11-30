from cse_summarize.loader import OTHER_SECTION, doc_to_blocks, find_reports, is_docling, load_report, table_to_lines
from helpers import docling_doc, sections_file, write_report

INCOME = ("table", [["", "2022", "2021"], ["Revenue", "1,234,567", "1,100,000"], ["Profit for the year", "(20,000)", "105,000"]], 12, 1)


def test_blocks_come_in_reading_order_with_kinds_pages_and_headings():
    doc = docling_doc(
        ("section_header", "Chairman's Message", 3),
        ("text", "Revenue grew this year.", 3),
        ("list", [("New showroom opened", 4), ("Exports started", 4)]),
        INCOME,
    )
    blocks = doc_to_blocks(doc)
    assert [b.kind for b in blocks] == ["heading", "paragraph", "list_item", "list_item", "table"]
    assert [b.page for b in blocks] == [3, 3, 4, 4, 12]
    assert all(b.heading == "Chairman's Message" for b in blocks)
    assert all(b.section == "Chairman's Message" for b in blocks)


def test_page_headers_footers_and_picture_text_are_skipped():
    doc = docling_doc(
        ("page_header", "ABANS ELECTRICALS PLC", 1),
        ("text", "Real content.", 1),
        ("picture_text", "2019 2020 2021", 1),
        ("page_footer", "Annual Report 2022 | 5", 1),
    )
    assert [b.text for b in doc_to_blocks(doc)] == ["Real content."]


def test_tables_become_label_value_rows():
    lines, header_lines = table_to_lines(docling_doc(INCOME)["tables"][0])
    assert lines == ["Revenue: 2022 = 1,234,567 | 2021 = 1,100,000", "Profit for the year: 2022 = (20,000) | 2021 = 105,000"]
    assert header_lines == 0


def test_empty_cells_do_not_shift_numbers_and_titles_and_units_come_first():
    table = ("table", [["Rs. '000", "Note", "2022", "2021"], ["Revenue", "5", "100", "90"], ["Cost of sales", "", "(60)", "(50)"]], 7, 1)
    lines, header_lines = table_to_lines(docling_doc(table)["tables"][0])
    assert lines[0] == "Rs. '000" and header_lines == 1
    assert lines[2] == "Cost of sales: 2022 = (60) | 2021 = (50)"


def test_a_report_with_no_headings_still_loads():
    blocks = doc_to_blocks(docling_doc(("text", "Just text.", 1), ("text", "More text.", 2)))
    assert [b.section for b in blocks] == [OTHER_SECTION, OTHER_SECTION]
    assert all(b.heading == "" for b in blocks)


def test_sections_file_names_are_used_and_untagged_blocks_fall_back_to_headings():
    doc = docling_doc(
        ("section_header", "Message from the Chairman", 3),
        ("text", "We grew.", 3),
        ("section_header", "Board of Directors", 6),
        ("text", "Mr. A is the chairman.", 6),
    )
    sections = sections_file(doc, {0: "chairman_message", 1: "chairman_message"}, {"chairman_message": "Chairman's message"})
    blocks = doc_to_blocks(doc, sections)
    assert [b.section for b in blocks] == ["Chairman's message", "Chairman's message", "Board of Directors", "Board of Directors"]


def test_empty_text_items_are_dropped():
    assert doc_to_blocks(docling_doc(("text", "   ", 1), ("text", "Kept.", 1)))[0].text == "Kept."


def test_load_report_reads_ids_company_year_and_sections_file(tmp_path):
    doc = docling_doc(("text", "Hello.", 1))
    path = write_report(tmp_path, doc, sections_file(doc, {}, {}))
    report = load_report(path, tmp_path)
    assert report.report_id == "A/COMPANY PLC/COMPANY_PLC_2022"
    assert report.company == "COMPANY PLC"
    assert report.year == 2022
    assert report.used_sections_file


def test_find_reports_skips_sections_and_summary_files(tmp_path):
    doc = docling_doc(("text", "Hello.", 1))
    path = write_report(tmp_path, doc, sections_file(doc, {}, {}))
    (path.parent / "COMPANY_PLC_2022.summary.json").write_text("{}")
    (tmp_path / "other.json").write_text('{"not": "docling"}')
    found = find_reports(tmp_path)
    assert path in found and len(found) == 2
    assert [p for p in found if is_docling(p)] == [path]
