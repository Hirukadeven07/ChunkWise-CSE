"""The chunking strategies, by the name used in the config's ``strategy`` setting.

Each one takes the blocks of the chosen sections, in reading order, and returns chunks.
"""

from __future__ import annotations

from collections.abc import Callable

from cse_chunk.chunk import Chunk
from cse_chunk.config import ChunkingSettings
from cse_chunk.load import Block
from cse_chunk.strategies import fixed_size, structure_aware, whole_document

Strategy = Callable[[list[Block], ChunkingSettings], list[Chunk]]

STRATEGY_FUNCTIONS: dict[str, Strategy] = {
    "structure_aware": structure_aware.chunk_blocks,
    "fixed_size": fixed_size.chunk_blocks,
    "whole_document": whole_document.chunk_blocks,
}
