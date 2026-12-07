"""Whole-document "chunking", a baseline: all the text of the chosen sections as one chunk.

It is far longer than a small model's context window, which is the point: it shows what is
lost when a report is cut off or squeezed in whole. The chunk's section is left empty, since it
spans every chosen section.
"""

from __future__ import annotations

from cse_chunk.chunk import Chunk, kind_of, page_span, unique_refs
from cse_chunk.config import ChunkingSettings
from cse_chunk.load import Block


def chunk_blocks(blocks: list[Block], settings: ChunkingSettings) -> list[Chunk]:
    if not blocks:
        return []
    return [
        Chunk(
            section=None,
            text="\n\n".join(block.text for block in blocks),
            pages=page_span(blocks),
            refs=unique_refs(blocks),
            kind=kind_of(blocks),
        )
    ]
