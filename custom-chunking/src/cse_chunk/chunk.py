"""One chunk of a report, in the same shape whichever strategy made it."""

from __future__ import annotations

from dataclasses import dataclass, field

from cse_chunk.load import Block
from cse_chunk.sections import SECTION_NAMES
from cse_chunk.tokens import count_tokens, has_numbers


@dataclass
class Chunk:
    """A piece of a report small enough for the model, with where it came from.

    ``kind`` is ``narrative`` (no tables), ``table`` (only tables) or ``mixed``. ``refs`` are
    the places of its blocks in the Docling JSON, as in ``<report>.sections.json``.
    """

    section: str | None
    text: str
    pages: tuple[int, int] | None
    refs: list[str]
    kind: str
    heading: str | None = None
    tokens: int = 0
    index: int = 0
    meta: dict = field(default_factory=dict)  # report_id, company, year, strategy

    def __post_init__(self) -> None:
        if not self.tokens:
            self.tokens = count_tokens(self.text)

    @property
    def chunk_id(self) -> str:
        return f"{self.meta.get('report_id', '')}#{self.meta.get('strategy', '')}#{self.index:04d}"

    def to_record(self) -> dict:
        """The chunk as one JSON line, and as one MongoDB document (``_id`` is the chunk id)."""
        return {
            "_id": self.chunk_id,
            "report_id": self.meta.get("report_id"),
            "company": self.meta.get("company"),
            "year": self.meta.get("year"),
            "strategy": self.meta.get("strategy"),
            "index": self.index,
            "section": self.section,
            "section_name": SECTION_NAMES.get(self.section) if self.section else None,
            "heading": self.heading,
            "type": self.kind,
            "pages": list(self.pages) if self.pages else None,
            "tokens": self.tokens,
            "has_numbers": has_numbers(self.text),
            "refs": self.refs,
            "text": self.text,
        }


def kind_of(blocks: list[Block]) -> str:
    content = [b for b in blocks if b.kind != "heading"]
    tables = sum(b.kind == "table" for b in content)
    if content and tables == len(content):
        return "table"
    return "mixed" if tables else "narrative"


def page_span(blocks: list[Block]) -> tuple[int, int] | None:
    pages = [b.page for b in blocks if b.page is not None]
    return (min(pages), max(pages)) if pages else None


def unique_refs(blocks: list[Block]) -> list[str]:
    return list(dict.fromkeys(b.ref for b in blocks))


def number(chunks: list[Chunk], meta: dict) -> list[Chunk]:
    """Give the chunks their place in the report and the report's details."""
    for index, chunk in enumerate(chunks):
        chunk.index = index
        chunk.meta = dict(meta)
    return chunks
