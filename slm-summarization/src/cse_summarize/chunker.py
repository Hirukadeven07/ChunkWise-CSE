"""Blocks -> chunks small enough for a small model's context window.

Rules:
* a chunk never runs across two sections, so every chunk summary belongs to one section;
* a sentence or a table row is never cut in half (long paragraphs are split between
  sentences, long tables between rows, with the column headers repeated);
* neighbouring chunks of the same section share a little text (the overlap), so a point
  that falls on a boundary is seen whole at least once.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from itertools import groupby

from cse_summarize.loader import Block

SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(\"'])")


def count_tokens(text: str) -> int:
    """Rough token count: about 4 characters per token for English.

    Good enough for sizing chunks, and needs no tokenizer download. Numbers and tables use
    a few more tokens than this, which is why the chunk size leaves room to spare.
    """
    return max(1, len(text) // 4)


@dataclass
class Piece:
    """The smallest unit we never cut: a heading, a sentence group, a list item or table rows."""

    text: str
    page: int | None
    end_page: int | None
    heading: str
    tokens: int = 0

    def __post_init__(self):
        self.tokens = count_tokens(self.text)


@dataclass
class Chunk:
    chunk_id: str  # "0007"
    section: str
    start_page: int | None
    end_page: int | None
    headings: list[str]  # headings the chunk's text falls under, in order
    text: str
    tokens: int
    pieces: list[Piece] = field(default_factory=list, repr=False)


def make_chunks(blocks: list[Block], target_tokens: int, overlap_tokens: int) -> list[Chunk]:
    """Pack blocks into chunks of about target_tokens, section by section."""
    chunks: list[Chunk] = []
    # groupby keeps neighbouring blocks of the same section together, so a chunk cannot
    # cross a section boundary.
    for section, section_blocks in groupby(blocks, key=lambda b: b.section):
        pieces = [p for block in section_blocks for p in _pieces(block, target_tokens)]
        for group in _pack(pieces, target_tokens, overlap_tokens):
            chunks.append(_chunk(len(chunks), section, group))
    return chunks


def _pieces(block: Block, target_tokens: int) -> list[Piece]:
    """Split one block into pieces that each fit in a chunk."""
    def piece(text: str) -> Piece:
        return Piece(text, block.page, block.end_page, block.heading)

    if block.kind == "heading":
        return [piece(f"## {block.text}")]
    if block.kind == "list_item":
        return [piece(f"- {block.text}")]
    if block.kind == "table":
        return [piece(text) for text in _split_table(block, target_tokens)]
    if count_tokens(block.text) <= target_tokens:
        return [piece(block.text)]
    # A paragraph longer than a whole chunk: split it between sentences.
    return [piece(text) for text in _group(SENTENCE_END.split(block.text), " ", target_tokens)]


def _split_table(block: Block, target_tokens: int) -> list[str]:
    lines = block.text.split("\n")
    title = f"Table (page {block.page}):" if block.page else "Table:"
    header, rows = lines[: block.header_lines], lines[block.header_lines :]
    whole = "\n".join([title, *lines])
    if count_tokens(whole) <= target_tokens or not rows:
        return [whole]
    # Too long: split between rows, and repeat the column headers on each part so the model
    # still knows which year or entity each number is for.
    top = "\n".join([title, *header])
    room = max(1, target_tokens - count_tokens(top))
    return [f"{top}\n{part}" for part in _group(rows, "\n", room)]


def _group(parts: list[str], sep: str, limit: int) -> list[str]:
    """Join parts (sentences or rows) into groups of at most `limit` tokens.

    A single part bigger than the limit is kept whole: cutting it would break a sentence or
    a row, and a slightly oversized chunk is better than a broken one.
    """
    groups, current = [], []
    for part in parts:
        if current and count_tokens(sep.join(current + [part])) > limit:
            groups.append(sep.join(current))
            current = []
        current.append(part)
    if current:
        groups.append(sep.join(current))
    return groups


def _pack(pieces: list[Piece], target: int, overlap: int) -> list[list[Piece]]:
    """Pack pieces into groups of about `target` tokens, each starting with a little overlap."""
    groups: list[list[Piece]] = []
    current: list[Piece] = []
    new_in_current = 0  # pieces in `current` that are not overlap from the previous chunk
    for p in pieces:
        if new_in_current and sum(x.tokens for x in current) + p.tokens > target:
            groups.append(current)
            current = _tail(current, overlap)
            new_in_current = 0
        current.append(p)
        new_in_current += 1
    if new_in_current:
        groups.append(current)
    return groups


def _tail(pieces: list[Piece], overlap: int) -> list[Piece]:
    """The last whole pieces of a chunk that fit in `overlap` tokens (none if the last is bigger)."""
    tail: list[Piece] = []
    for p in reversed(pieces):
        if sum(x.tokens for x in tail) + p.tokens > overlap:
            break
        tail.insert(0, p)
    return tail


def _chunk(index: int, section: str, pieces: list[Piece]) -> Chunk:
    starts = [p.page for p in pieces if p.page]
    ends = [p.end_page for p in pieces if p.end_page]
    headings = list(dict.fromkeys(p.heading for p in pieces if p.heading))
    text = "\n".join(p.text for p in pieces)
    return Chunk(
        chunk_id=f"{index:04d}",
        section=section,
        start_page=min(starts) if starts else None,
        end_page=max(ends) if ends else None,
        headings=headings,
        text=text,
        tokens=count_tokens(text),
        pieces=pieces,
    )
