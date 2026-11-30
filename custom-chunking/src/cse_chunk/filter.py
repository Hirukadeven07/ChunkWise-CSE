"""Drop chunks that carry nothing worth summarising."""

from __future__ import annotations

from cse_chunk.chunk import Chunk
from cse_chunk.tokens import has_numbers

# A chunk this small with no figures in it is a stray line: a lone heading, "Continued", a
# photo credit. Chunks with figures are kept however small, since a number may matter.
MIN_USEFUL_TOKENS = 15


def drop_boilerplate(chunks: list[Chunk]) -> list[Chunk]:
    return [chunk for chunk in chunks if chunk.tokens >= MIN_USEFUL_TOKENS or has_numbers(chunk.text)]
