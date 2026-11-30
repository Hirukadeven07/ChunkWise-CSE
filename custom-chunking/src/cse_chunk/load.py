"""Read one report from Data Extraction's output into a list of blocks in reading order.

Each report has two files side by side:

- ``<report>.json``: the Docling document. Its ``body`` lists the items in reading order as
  ``{"$ref": "#/texts/12"}`` references, sometimes through groups (lists, some layouts) and
  pictures (the text found inside a chart).
- ``<report>.sections.json``: where the key sections are, and the section of every text item
  and table (``blocks: [{"ref", "page", "section"}]``).
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from cse_chunk.config import ContentSettings

YEAR = re.compile(r"(?<!\d)(20\d{2})(?!\d)")
SECTIONS_SUFFIX = ".sections.json"

# Docling labels and the kind of block they become. Labels not listed are read as paragraphs.
HEADING_LABELS = {"title", "section_header"}
LIST_LABELS = {"list_item"}
FURNITURE_LABELS = {"page_header", "page_footer"}
# A table of contents says nothing about the company, and would repeat every section's title.
SKIP_LABELS = {"document_index"}


class LoadError(ValueError):
    """A report's files are missing or are not what Data Extraction writes."""


@dataclass(frozen=True)
class ReportFiles:
    """One extracted report: its Docling JSON and its sections file."""

    report_id: str
    company: str
    year: int | None
    json_path: Path
    sections_path: Path


@dataclass(frozen=True)
class Block:
    """One heading, paragraph, list item, table or piece of picture text.

    For a table, ``rows`` holds its cells row by row and the first ``header_rows`` rows are the
    column headers; ``text`` is the same table as readable lines (``cell | cell``).
    """

    ref: str
    kind: str  # heading | paragraph | list_item | table | picture_text
    text: str
    page: int | None
    section: str | None
    rows: tuple[tuple[str, ...], ...] = ()
    header_rows: int = 0


def find_reports(input_dir: Path) -> list[ReportFiles]:
    """Every report under input_dir that has both a Docling JSON and a sections file."""
    if not input_dir.is_dir():
        raise FileNotFoundError(f"input folder not found: {input_dir}")
    reports = []
    for sections_path in input_dir.rglob(f"*{SECTIONS_SUFFIX}"):
        stem = sections_path.name[: -len(SECTIONS_SUFFIX)]
        json_path = sections_path.with_name(stem + ".json")
        if not json_path.is_file():
            continue
        rel = PurePosixPath(*json_path.relative_to(input_dir).with_suffix("").parts)
        years = YEAR.findall(stem)
        reports.append(
            ReportFiles(
                report_id=str(rel),
                company=rel.parent.name if len(rel.parts) > 1 else "",
                year=int(years[-1]) if years else None,
                json_path=json_path,
                sections_path=sections_path,
            )
        )
    return sorted(reports, key=lambda report: report.report_id)


def select(reports: list, only: list[str] | None) -> list:
    """Keep the reports whose report_id contains any of the given words (case-insensitive)."""
    if not only:
        return reports
    words = [word.lower() for word in only]
    return [r for r in reports if any(word in r.report_id.lower() for word in words)]


def load_blocks(report: ReportFiles, content: ContentSettings, sections: tuple[str, ...]) -> list[Block]:
    """The blocks of the chosen sections, in reading order."""
    doc = _read_json(report.json_path)
    tagged = _read_json(report.sections_path)
    blocks = read_blocks(doc, tagged, content)
    wanted = set(sections)
    blocks = [block for block in blocks if block.section in wanted]
    if content.drop_boilerplate:
        blocks = drop_repeated_lines(blocks)
    return blocks


def read_blocks(doc: dict, tagged: dict, content: ContentSettings) -> list[Block]:
    """Every block of a Docling document, tagged with its section from the sections file."""
    if doc.get("schema_name") not in (None, "DoclingDocument") or "body" not in doc:
        raise LoadError("not a Docling document")
    section_of = {b.get("ref"): b.get("section") for b in tagged.get("blocks") or [] if isinstance(b, dict)}
    blocks: list[Block] = []
    seen: set[str] = set()

    def visit(ref: str, in_picture: bool) -> None:
        if ref in seen:
            return
        seen.add(ref)
        item = _resolve(doc, ref)
        if item is None:
            return
        kind = ref.split("/")[1] if ref.count("/") >= 2 else ""
        if kind == "texts":
            block = _text_block(ref, item, section_of.get(ref), in_picture, content)
            if block is not None:
                blocks.append(block)
        elif kind == "tables" and content.include_tables and item.get("label") not in SKIP_LABELS:
            block = _table_block(ref, item, section_of.get(ref))
            if block is not None:
                blocks.append(block)
        for child in item.get("children") or []:
            if isinstance(child, dict) and "$ref" in child:
                visit(child["$ref"], in_picture or kind == "pictures")

    for child in doc["body"].get("children") or []:
        if isinstance(child, dict) and "$ref" in child:
            visit(child["$ref"], False)
    return blocks


def drop_repeated_lines(blocks: list[Block], min_pages: int = 5, max_words: int = 12) -> list[Block]:
    """Drop short lines repeated on many pages, such as a running title that Docling read as text
    instead of as a page header ("Annual Report 2024 | Nations Trust Bank")."""
    pages = defaultdict(set)
    for block in blocks:
        if block.kind != "table" and len(block.text.split()) <= max_words:
            pages[_normal(block.text)].add(block.page)
    repeated = {text for text, on in pages.items() if len(on) >= min_pages}
    return [b for b in blocks if b.kind == "table" or _normal(b.text) not in repeated]


def table_text(rows: tuple[tuple[str, ...], ...]) -> str:
    return "\n".join(" | ".join(row) for row in rows)


def _text_block(ref: str, item: dict, section: str | None, in_picture: bool, content: ContentSettings):
    label = item.get("label", "")
    text = " ".join(str(item.get("text", "")).split())
    if not text or label in SKIP_LABELS:
        return None
    if label in FURNITURE_LABELS and content.skip_page_furniture:
        return None
    if in_picture:
        if not content.include_picture_text:
            return None
        kind = "picture_text"
    elif label in HEADING_LABELS:
        kind = "heading"
    elif label in LIST_LABELS:
        kind = "list_item"
    else:
        kind = "paragraph"
    return Block(ref=ref, kind=kind, text=text, page=_first_page(item), section=section)


def _table_block(ref: str, item: dict, section: str | None) -> Block | None:
    """A table as rows of cells. A cell spanning several columns is written once per row."""
    data = item.get("data") or {}
    n_rows, n_cols = int(data.get("num_rows") or 0), int(data.get("num_cols") or 0)
    if not n_rows or not n_cols:
        return None
    grid: list[list[int | None]] = [[None] * n_cols for _ in range(n_rows)]
    cells = data.get("table_cells") or []
    header = [False] * n_rows
    for number, cell in enumerate(cells):
        for r in range(cell.get("start_row_offset_idx", 0), min(cell.get("end_row_offset_idx", 0), n_rows)):
            for c in range(cell.get("start_col_offset_idx", 0), min(cell.get("end_col_offset_idx", 0), n_cols)):
                grid[r][c] = number
            if cell.get("column_header"):
                header[r] = True
    rows = []
    for line in grid:
        row, last = [], object()
        for number in line:
            if number is not None and number == last:
                continue  # the rest of a spanning cell
            last = number
            row.append(" ".join(str(cells[number].get("text", "")).split()) if number is not None else "")
        if any(row):
            rows.append(tuple(row))
    if not rows:
        return None
    header_rows = 0
    while header_rows < len(header) and header[header_rows]:
        header_rows += 1
    header_rows = min(header_rows, len(rows) - 1) if len(rows) > 1 else 0
    rows_t = tuple(rows)
    return Block(
        ref=ref,
        kind="table",
        text=table_text(rows_t),
        page=_first_page(item),
        section=section,
        rows=rows_t,
        header_rows=header_rows,
    )


def _read_json(path: Path) -> dict:
    if not path.is_file():
        raise LoadError(f"file not found: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise LoadError(f"{path.name} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise LoadError(f"{path.name} must hold a JSON object")
    return data


def _resolve(doc: dict, ref: str) -> dict | None:
    # "#/texts/12" -> doc["texts"][12]
    parts = ref.lstrip("#/").split("/")
    if len(parts) != 2 or not parts[1].isdigit():
        return None
    items = doc.get(parts[0])
    index = int(parts[1])
    if not isinstance(items, list) or index >= len(items) or not isinstance(items[index], dict):
        return None
    return items[index]


def _first_page(item: dict) -> int | None:
    for prov in item.get("prov") or []:
        if prov.get("page_no"):
            return int(prov["page_no"])
    return None


def _normal(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()
