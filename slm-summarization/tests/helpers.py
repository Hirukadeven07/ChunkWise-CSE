"""Small Docling-format documents and a fake model, so the tests need no real report and no Ollama."""

from __future__ import annotations

import json

from cse_summarize.llm import Answer


def docling_doc(*items: tuple) -> dict:
    """Build a DoclingDocument from items in reading order.

    An item is (label, text, page) for a text item, ("list", [(text, page), ...]) for a list
    group, or ("table", rows, page, header_rows) where rows is a list of lists of cell texts.
    """
    doc = {"schema_name": "DoclingDocument", "texts": [], "tables": [], "groups": [], "pictures": [],
           "body": {"self_ref": "#/body", "children": []}}

    def add_text(label, text, page, parent="#/body"):
        ref = f"#/texts/{len(doc['texts'])}"
        doc["texts"].append({"self_ref": ref, "parent": {"$ref": parent}, "label": label, "text": text,
                             "prov": [{"page_no": page, "bbox": {}, "charspan": [0, len(text)]}]})
        return {"$ref": ref}

    for item in items:
        if item[0] == "list":
            ref = f"#/groups/{len(doc['groups'])}"
            group = {"self_ref": ref, "label": "list", "children": []}
            doc["groups"].append(group)
            group["children"] = [add_text("list_item", text, page, ref) for text, page in item[1]]
            doc["body"]["children"].append({"$ref": ref})
        elif item[0] == "table":
            _, rows, page, header_rows = item
            ref = f"#/tables/{len(doc['tables'])}"
            cells = [{"text": text, "start_row_offset_idx": r, "end_row_offset_idx": r + 1,
                      "start_col_offset_idx": c, "end_col_offset_idx": c + 1, "column_header": r < header_rows}
                     for r, row in enumerate(rows) for c, text in enumerate(row)]
            doc["tables"].append({"self_ref": ref, "label": "table", "prov": [{"page_no": page, "bbox": {}}],
                                  "data": {"table_cells": cells, "num_rows": len(rows), "num_cols": len(rows[0])}})
            doc["body"]["children"].append({"$ref": ref})
        elif item[0] == "picture_text":
            pic = f"#/pictures/{len(doc['pictures'])}"
            doc["pictures"].append({"self_ref": pic, "label": "picture", "children": [add_text("text", item[1], item[2], pic)]})
            doc["body"]["children"].append({"$ref": pic})
        else:
            label, text, page = item
            doc["body"]["children"].append(add_text(label, text, page))
    return doc


def sections_file(doc: dict, assignments: dict[int, str | None], names: dict[str, str]) -> dict:
    """A <report>.sections.json like Data Extraction writes: text index -> section key."""
    return {
        "report_id": "test",
        "sections": [{"key": k, "name": v, "found": True} for k, v in names.items()],
        "blocks": [{"ref": t["self_ref"], "page": t["prov"][0]["page_no"], "section": assignments.get(i)}
                   for i, t in enumerate(doc["texts"])],
    }


def write_report(folder, doc: dict, sections: dict | None = None, name: str = "COMPANY_PLC_2022"):
    """Save a document as Data Extraction would: <folder>/A/COMPANY PLC/<name>.json."""
    company = folder / "A" / "COMPANY PLC"
    company.mkdir(parents=True, exist_ok=True)
    (company / f"{name}.json").write_text(json.dumps(doc), encoding="utf-8")
    if sections is not None:
        (company / f"{name}.sections.json").write_text(json.dumps(sections), encoding="utf-8")
    return company / f"{name}.json"


class FakeLLM:
    """Stands in for Ollama. Answers every prompt with a fixed summary, records the prompts,
    and can be told to fail on prompts that contain a given word."""

    model = "fake-model"

    def __init__(self, fail_on: str | None = None, pages: list[int] | None = None):
        self.prompts: list[str] = []
        self.fail_on = fail_on
        self.pages = pages

    def ask_json(self, prompt: str, schema: dict) -> Answer:
        self.prompts.append(prompt)
        if self.fail_on and self.fail_on in prompt:
            return Answer(None, "reply is not valid JSON: broken", 0.0, 3)
        n = len(self.prompts)
        return Answer({"summary": f"Summary {n}.", "pages": self.pages if self.pages is not None else [1, 2, 999]}, None, 0.01, 1)
