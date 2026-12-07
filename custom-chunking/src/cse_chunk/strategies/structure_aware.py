"""Structure-aware chunking, the custom method.

The report is chunked one key section at a time, so a chunk never mixes two sections:

1. Every block becomes one piece, unless it is longer than ``max_tokens``: a long paragraph
   is split between sentences, and a long table between rows, with its header rows repeated
   in each part so every part can be read on its own.
2. Pieces are packed in reading order up to about ``target_tokens``. A chunk is closed at a
   heading once it has at least ``min_tokens``, so chunks start where the report's topics
   start, and a heading is never left at the end of a chunk without its text.
3. Chunks under ``min_tokens`` are joined to a neighbour in the same section when the two fit
   in ``max_tokens``.
4. A chunk that continues the text of the one before it (it does not start with a heading)
   begins with up to ``overlap_tokens`` of that chunk's last sentences, so a point split across
   two chunks is not lost. Tables are not repeated as overlap.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import groupby

from cse_chunk.chunk import Chunk, kind_of, page_span, unique_refs
from cse_chunk.config import ChunkingSettings
from cse_chunk.load import Block, table_text
from cse_chunk.tokens import count_tokens, split_sentences, words_for_tokens


@dataclass(frozen=True)
class Piece:
    """A block, or part of one, that goes into a chunk whole."""

    block: Block
    text: str
    tokens: int

    @property
    def is_heading(self) -> bool:
        return self.block.kind == "heading"


def chunk_blocks(blocks: list[Block], settings: ChunkingSettings) -> list[Chunk]:
    chunks: list[Chunk] = []
    for section, run in groupby(blocks, key=lambda block: block.section):
        pieces = [piece for block in run for piece in split_block(block, settings)]
        groups = merge_small(pack(pieces, settings), settings)
        chunks.extend(_to_chunks(section, groups, settings))
    return chunks


def split_block(block: Block, settings: ChunkingSettings) -> list[Piece]:
    tokens = count_tokens(block.text)
    if tokens <= settings.max_tokens:
        return [Piece(block, block.text, tokens)]
    if block.kind == "table" and block.rows:
        return _split_table(block, settings)
    return _split_text(block, block.text, settings)


def pack(pieces: list[Piece], settings: ChunkingSettings) -> list[list[Piece]]:
    groups: list[list[Piece]] = []
    current: list[Piece] = []
    size = 0
    for piece in pieces:
        only_headings = bool(current) and all(p.is_heading for p in current)
        if current and piece.is_heading and size >= settings.min_tokens and not only_headings:
            close = True
        elif current and size + piece.tokens > settings.target_tokens:
            # Keep a heading with the start of its text when they fit within the hard limit.
            close = not (only_headings and size + piece.tokens <= settings.max_tokens)
        else:
            close = False
        if close:
            carried = _trailing_headings(current)
            groups.append(current)
            current, size = carried, sum(p.tokens for p in carried)
        current.append(piece)
        size += piece.tokens
    if current:
        groups.append(current)
    return [group for group in groups if group]


def merge_small(groups: list[list[Piece]], settings: ChunkingSettings) -> list[list[Piece]]:
    groups = [list(group) for group in groups]
    merged = True
    while merged and len(groups) > 1:
        merged = False
        for i, group in enumerate(groups):
            size = _size(group)
            if size >= settings.min_tokens:
                continue
            before = _size(groups[i - 1]) if i > 0 else None
            after = _size(groups[i + 1]) if i + 1 < len(groups) else None
            if before is not None and before + size <= settings.max_tokens:
                groups[i - 1].extend(group)
            elif after is not None and after + size <= settings.max_tokens:
                groups[i + 1][:0] = group
            else:
                continue
            del groups[i]
            merged = True
            break
    return groups


def _to_chunks(section: str | None, groups: list[list[Piece]], settings: ChunkingSettings) -> list[Chunk]:
    chunks = []
    last_heading: str | None = None
    previous: list[Piece] | None = None
    for group in groups:
        heading = group[0].text if group[0].is_heading else last_heading
        text = "\n\n".join(piece.text for piece in group)
        tokens = _size(group)
        overlap = _overlap(previous, settings.overlap_tokens) if previous and not group[0].is_heading else ""
        if overlap and tokens + count_tokens(overlap) <= settings.max_tokens:
            text = f"{overlap}\n\n{text}"
        blocks = [piece.block for piece in group]
        chunks.append(
            Chunk(
                section=section,
                text=text,
                pages=page_span(blocks),
                refs=unique_refs(blocks),
                kind=kind_of(blocks),
                heading=heading,
            )
        )
        for piece in group:
            if piece.is_heading:
                last_heading = piece.text
        previous = group
    return chunks


def _overlap(group: list[Piece], overlap_tokens: int) -> str:
    """The last sentences of a chunk, up to overlap_tokens, unless it ends with a table."""
    last = group[-1]
    if overlap_tokens <= 0 or last.block.kind in ("table", "heading"):
        return ""
    taken: list[str] = []
    size = 0
    for sentence in reversed(split_sentences(last.text)):
        tokens = count_tokens(sentence)
        if size + tokens > overlap_tokens:
            break
        taken.insert(0, sentence)
        size += tokens
    if len(taken) == len(split_sentences(last.text)) and len(group) == 1:
        return ""  # the whole previous chunk would be repeated
    return " ".join(taken)


def _split_text(block: Block, text: str, settings: ChunkingSettings) -> list[Piece]:
    """Split between sentences into pieces of about target_tokens. A single sentence longer
    than max_tokens (rare: usually a list Docling read as one line) is split between words."""
    pieces: list[Piece] = []
    current: list[str] = []
    size = 0
    for sentence in split_sentences(text):
        tokens = count_tokens(sentence)
        if tokens > settings.max_tokens:
            if current:
                pieces.append(_piece(block, " ".join(current)))
                current, size = [], 0
            words = sentence.split()
            step = words_for_tokens(settings.target_tokens)
            pieces.extend(_piece(block, " ".join(words[i:i + step])) for i in range(0, len(words), step))
            continue
        if current and size + tokens > settings.target_tokens:
            pieces.append(_piece(block, " ".join(current)))
            current, size = [], 0
        current.append(sentence)
        size += tokens
    if current:
        pieces.append(_piece(block, " ".join(current)))
    return pieces


def _split_table(block: Block, settings: ChunkingSettings) -> list[Piece]:
    """Split between rows, repeating the header rows at the top of every part."""
    header = block.rows[: block.header_rows]
    header_tokens = count_tokens(table_text(header))
    if header_tokens > settings.target_tokens // 2:
        header, header_tokens = (), 0  # a header this big would crowd out the rows
    pieces: list[Piece] = []
    rows: list[tuple[str, ...]] = []
    size = header_tokens
    for row in block.rows[block.header_rows:]:
        tokens = count_tokens(" | ".join(row))
        if rows and size + tokens > settings.target_tokens:
            pieces.append(_piece(block, table_text(tuple(header) + tuple(rows))))
            rows, size = [], header_tokens
        if header_tokens + tokens > settings.max_tokens:
            pieces.extend(_split_text(block, " | ".join(row), settings))
            continue
        rows.append(row)
        size += tokens
    if rows:
        pieces.append(_piece(block, table_text(tuple(header) + tuple(rows))))
    return pieces


def _piece(block: Block, text: str) -> Piece:
    return Piece(block, text, count_tokens(text))


def _trailing_headings(group: list[Piece]) -> list[Piece]:
    """Take headings off the end of a chunk so they start the next one with their text."""
    carried: list[Piece] = []
    while len(group) > 1 and group[-1].is_heading:
        carried.insert(0, group.pop())
    return carried


def _size(group: list[Piece]) -> int:
    return sum(piece.tokens for piece in group)
