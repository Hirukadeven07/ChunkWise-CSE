"""Fixed-size chunking, a baseline.

The text of the chosen sections is read as one stream of words and cut every
``target_tokens``, with ``overlap_tokens`` repeated between neighbours, wherever the cut falls:
in the middle of a sentence, a table or across two sections. This is the usual fixed-window
chunking that structure-aware chunking is compared against.

So the results can still be traced, each chunk records the blocks its words came from, their
pages, and the section of its first word.
"""

from __future__ import annotations

from cse_chunk.chunk import Chunk, kind_of, page_span, unique_refs
from cse_chunk.config import ChunkingSettings
from cse_chunk.load import Block
from cse_chunk.tokens import words_for_tokens


def chunk_blocks(blocks: list[Block], settings: ChunkingSettings) -> list[Chunk]:
    words: list[tuple[str, int]] = []  # each word, and the index of the block it came from
    for number, block in enumerate(blocks):
        words.extend((word, number) for word in block.text.split())
    size = words_for_tokens(settings.target_tokens)
    step = max(1, size - (words_for_tokens(settings.overlap_tokens) if settings.overlap_tokens else 0))
    chunks = []
    for start in range(0, len(words), step):
        window = words[start:start + size]
        covered = [blocks[n] for n in dict.fromkeys(n for _, n in window)]
        chunks.append(
            Chunk(
                section=covered[0].section,
                text=" ".join(word for word, _ in window),
                pages=page_span(covered),
                refs=unique_refs(covered),
                kind=kind_of(covered),
            )
        )
        if start + size >= len(words):
            break
    return chunks
