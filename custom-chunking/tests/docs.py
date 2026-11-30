"""Build small reports in Data Extraction's output format for the tests, so no real report is needed.

A report is a list of pages; each page is a list of items:

- ("heading" | "text" | "list_item" | "page_header" | "page_footer" | "document_index", text)
- ("table", rows, header_rows)       rows of cells; a cell is text or (text, columns it spans)
- ("picture", [text, ...])           a chart with the text found inside it

``sections`` maps a page number to the section key of everything on it.
"""

from __future__ import annotations

import json
from pathlib import Path


def make_report(pages: list[list[tuple]], sections: dict[int, str | None], grouped: bool = False):
    """Return (docling_doc, sections_doc) for the given pages."""
    texts, tables, groups, pictures, body, tagged = [], [], [], [], [], []

    def add_text(label: str, text: str, page: int) -> str:
        ref = f"#/texts/{len(texts)}"
        texts.append({
            "self_ref": ref,
            "label": label,
            "text": text,
            "orig": text,
            "children": [],
            "prov": [{"page_no": page, "bbox": {}, "charspan": [0, len(text)]}],
        })
        tagged.append({"ref": ref, "page": page, "section": sections.get(page)})
        return ref

    for page, items in enumerate(pages, 1):
        refs = []
        for item in items:
            kind = item[0]
            if kind == "table":
                ref = f"#/tables/{len(tables)}"
                tables.append(_table(ref, item[1], item[2], page))
                tagged.append({"ref": ref, "page": page, "section": sections.get(page)})
                refs.append({"$ref": ref})
            elif kind == "picture":
                ref = f"#/pictures/{len(pictures)}"
                children = [{"$ref": add_text("text", text, page)} for text in item[1]]
                pictures.append({"self_ref": ref, "label": "picture", "children": children,
                                 "prov": [{"page_no": page}]})
                refs.append({"$ref": ref})
            elif kind == "document_index":
                ref = f"#/tables/{len(tables)}"
                table = _table(ref, [[item[1], "3"]], 0, page)
                table["label"] = "document_index"
                tables.append(table)
                refs.append({"$ref": ref})
            else:
                refs.append({"$ref": add_text(kind if kind != "heading" else "section_header", item[1], page)})
        if grouped:
            ref = f"#/groups/{len(groups)}"
            groups.append({"self_ref": ref, "label": "unspecified", "children": refs})
            body.append({"$ref": ref})
        else:
            body.extend(refs)

    doc = {
        "schema_name": "DoclingDocument",
        "body": {"self_ref": "#/body", "children": body},
        "texts": texts,
        "tables": tables,
        "groups": groups,
        "pictures": pictures,
    }
    return doc, {"report_id": "test", "pages": len(pages), "sections": [], "blocks": tagged}


def write_report(folder: Path, report_id: str, pages, sections, grouped: bool = False) -> Path:
    """Write <report>.json and <report>.sections.json under folder, as Data Extraction does."""
    doc, tagged = make_report(pages, sections, grouped)
    base = folder.joinpath(*report_id.split("/"))
    base.parent.mkdir(parents=True, exist_ok=True)
    json_path = base.with_name(base.name + ".json")
    json_path.write_text(json.dumps(doc), encoding="utf-8")
    base.with_name(base.name + ".sections.json").write_text(json.dumps(tagged), encoding="utf-8")
    return json_path


def _table(ref: str, rows: list[list], header_rows: int, page: int) -> dict:
    cells = []
    n_cols = max(sum(c[1] if isinstance(c, tuple) else 1 for c in row) for row in rows)
    for r, row in enumerate(rows):
        col = 0
        for cell in row:
            text, span = cell if isinstance(cell, tuple) else (cell, 1)
            cells.append({
                "text": text,
                "start_row_offset_idx": r,
                "end_row_offset_idx": r + 1,
                "start_col_offset_idx": col,
                "end_col_offset_idx": col + span,
                "col_span": span,
                "row_span": 1,
                "column_header": r < header_rows,
            })
            col += span
    return {
        "self_ref": ref,
        "label": "table",
        "prov": [{"page_no": page, "bbox": {}, "charspan": [0, 0]}],
        "captions": [],
        "children": [],
        "data": {"table_cells": cells, "num_rows": len(rows), "num_cols": n_cols},
    }


INCOME_ROWS = [
    ["", ("Group", 2)],
    ["", "2025", "2024"],
    ["Revenue", "1,234,567", "1,100,000"],
    ["Profit before tax", "150,000", "(20,000)"],
    ["Profit for the year", "105,000", "(20,000)"],
]


def words(n: int, start: int = 0) -> str:
    """A sentence-like paragraph of n words."""
    return " ".join(f"word{i}" for i in range(start, start + n)) + "."
