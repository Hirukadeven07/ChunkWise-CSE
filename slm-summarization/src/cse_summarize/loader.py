"""Docling JSON (+ sections file when there is one) -> clean blocks in reading order.

A Docling document (the <report>.json from Data Extraction) keeps every text item in `texts`
and every table in `tables`. `body.children` gives the reading order as references such as
{"$ref": "#/texts/12"}, and groups (lists, for example) hold more references in their own
`children`. We follow those references to get one flat list of blocks, each with its kind,
text, pages, section and the nearest heading above it.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

# Docling labels -> our four kinds of block. Anything not listed becomes a paragraph.
HEADING_LABELS = {"title", "section_header"}
LIST_LABELS = {"list_item"}
# Repeated on every page (company name, page numbers), so they only add noise.
SKIPPED_LABELS = {"page_header", "page_footer"}

OTHER_SECTION = "Other parts of the report"
YEAR = re.compile(r"(?<!\d)(20\d{2})(?!\d)")


@dataclass(frozen=True)
class Block:
    """One piece of the report: a heading, paragraph, list item or table."""

    kind: str  # "heading", "paragraph", "list_item" or "table"
    text: str  # for a table: its rows as readable text, one row per line
    page: int | None  # first page it is on (1-based, like Docling's page_no)
    end_page: int | None  # last page it is on; tables can run over two pages
    section: str  # the report section it belongs to
    heading: str  # the nearest heading above it ("" if there is none yet)
    header_lines: int = 0  # tables only: how many of the first lines are column headers


@dataclass(frozen=True)
class Report:
    """A report loaded from Data Extraction's output."""

    report_id: str  # for example "A/ABANS ELECTRICALS PLC/ABANS_ELECTRICALS_PLC_2022"
    company: str
    year: int | None
    blocks: list[Block]
    used_sections_file: bool


def load_report(json_path: Path, input_dir: Path) -> Report:
    """Load one report. Uses <report>.sections.json next to it when that file exists."""
    doc = json.loads(json_path.read_text(encoding="utf-8"))
    sections_path = json_path.with_name(json_path.stem + ".sections.json")
    sections = None
    if sections_path.is_file():
        sections = json.loads(sections_path.read_text(encoding="utf-8"))

    rel = json_path.relative_to(input_dir).with_suffix("")
    years = YEAR.findall(json_path.stem)
    return Report(
        report_id=rel.as_posix(),
        company=rel.parent.name,
        year=int(years[-1]) if years else None,
        blocks=doc_to_blocks(doc, sections),
        used_sections_file=sections is not None,
    )


def doc_to_blocks(doc: dict, sections: dict | None = None) -> list[Block]:
    """Turn a Docling document into blocks in reading order.

    With a sections file, a block takes the name of the section Data Extraction found for it
    (for example "Chairman's message"). Blocks outside those sections, and every block when
    there is no sections file, fall back to the nearest heading above them, so no text is lost.
    """
    section_of_ref = {}
    if sections:
        names = {s["key"]: s["name"] for s in sections.get("sections", [])}
        section_of_ref = {b["ref"]: names.get(b["section"]) for b in sections.get("blocks", []) if b.get("section")}

    blocks: list[Block] = []
    heading = ""
    for ref, item in _reading_order(doc):
        label = item.get("label", "")
        if label in SKIPPED_LABELS or _inside_picture(item):
            continue
        pages = [int(p["page_no"]) for p in item.get("prov", []) if p.get("page_no")]
        page, end_page = (min(pages), max(pages)) if pages else (None, None)

        if ref.startswith("#/tables/"):
            kind = "table"
            lines, header_lines = table_to_lines(item)
            text = "\n".join(lines)
        else:
            kind = "heading" if label in HEADING_LABELS else "list_item" if label in LIST_LABELS else "paragraph"
            text, header_lines = _clean(item.get("text", "")), 0
        if not text:
            continue

        if kind == "heading":
            heading = text
        if sections is not None and section_of_ref.get(ref):
            section = section_of_ref[ref]
        else:
            # No section from Data Extraction: use the nearest heading as the section name.
            section = heading or OTHER_SECTION
        blocks.append(Block(kind, text, page, end_page, section, heading, header_lines))
    return blocks


def table_to_lines(table: dict) -> tuple[list[str], int]:
    """A Docling table as readable lines, and how many of the first lines are its title.

    Docling gives a list of cells with their row and column positions. Each body row becomes
    "label: column = value | column = value", where a column's name comes from the header
    cells above it (for example "Group 2022"). Naming every value keeps each number tied to
    its year and entity even when cells are empty, which "label: value, value" would lose.
    Title cells across the whole table, and the header of the label column (often the unit,
    such as "Rs. '000"), become lines of their own at the top.
    """
    data = table.get("data", {})
    cells = data.get("table_cells", [])
    num_cols = data.get("num_cols") or max((c.get("end_col_offset_idx", 1) for c in cells), default=0)

    titles: list[str] = []
    column_words: dict[int, list[str]] = {}
    body: dict[int, dict[int, str]] = {}
    for cell in sorted(cells, key=lambda c: (c.get("start_row_offset_idx", 0), c.get("start_col_offset_idx", 0))):
        text = _clean(cell.get("text", ""))
        row, first = cell.get("start_row_offset_idx", 0), cell.get("start_col_offset_idx", 0)
        last = max(first + 1, cell.get("end_col_offset_idx", first + 1))
        if not cell.get("column_header"):
            body.setdefault(row, {})[first] = text
        elif text and (first == 0 or last - first >= num_cols):
            titles.append(text)
        elif text:
            for col in range(first, last):
                column_words.setdefault(col, []).append(text)

    def name(col: int) -> str:
        return " ".join(dict.fromkeys(column_words.get(col, [])))

    lines = list(dict.fromkeys(titles))
    header_lines = len(lines)
    for row in sorted(body):
        label = body[row].get(0, "")
        values = [(name(col), text) for col, text in sorted(body[row].items()) if col > 0 and text]
        if not label and not values:
            continue
        parts = " | ".join(f"{n} = {v}" if n else v for n, v in values)
        lines.append(f"{label}: {parts}" if label and parts else label or parts)
    return lines, header_lines


def _reading_order(doc: dict):
    """Yield (ref, item) for every text item and table, following body.children and groups."""
    seen: set[str] = set()

    def visit(ref: str):
        if ref in seen:
            return
        seen.add(ref)
        item = _resolve(doc, ref)
        if item is None:
            return
        if ref.startswith(("#/texts/", "#/tables/")):
            yield ref, item
        for child in item.get("children", []):
            if isinstance(child, dict) and "$ref" in child:
                yield from visit(child["$ref"])

    for child in doc.get("body", {}).get("children", []):
        if isinstance(child, dict) and "$ref" in child:
            yield from visit(child["$ref"])


def _resolve(doc: dict, ref: str) -> dict | None:
    # "#/texts/12" -> doc["texts"][12]
    parts = ref.lstrip("#/").split("/")
    if len(parts) != 2 or not parts[1].isdigit():
        return None
    items = doc.get(parts[0])
    index = int(parts[1])
    return items[index] if isinstance(items, list) and index < len(items) else None


def _inside_picture(item: dict) -> bool:
    # Text Docling reads inside a picture (chart labels, logos) comes in small fragments that
    # make no sense on their own, so it is left out.
    return str(item.get("parent", {}).get("$ref", "")).startswith("#/pictures/")


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def find_reports(input_dir: Path) -> list[Path]:
    """Every Docling JSON under input_dir, sorted, skipping our own and other helper files."""
    paths = []
    for path in sorted(input_dir.rglob("*.json")):
        if path.name.endswith((".sections.json", ".summary.json")):
            continue
        paths.append(path)
    return paths


def is_docling(path: Path) -> bool:
    """Cheap check that a JSON file is a Docling document, without loading all of it."""
    with path.open(encoding="utf-8") as f:
        return '"DoclingDocument"' in f.read(2000)
