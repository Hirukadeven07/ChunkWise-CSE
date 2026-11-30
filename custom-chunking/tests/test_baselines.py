import pytest

from cse_chunk.config import STRATEGIES, ChunkingSettings
from cse_chunk.load import Block
from cse_chunk.strategies import STRATEGY_FUNCTIONS, fixed_size, whole_document
from cse_chunk.tokens import words_for_tokens

SETTINGS = ChunkingSettings(target_tokens=100, min_tokens=20, max_tokens=150, overlap_tokens=13)


def block(n_words, section, page, ref, start=0, kind="paragraph"):
    text = " ".join(f"w{i}" for i in range(start, start + n_words))
    return Block(ref=ref, kind=kind, text=text, page=page, section=section)


BLOCKS = [
    block(120, "chairman_message", 3, "#/texts/0"),
    block(50, "ceo_review", 7, "#/texts/1", start=120),
    block(40, "profit_or_loss", 20, "#/tables/0", start=170, kind="table"),
]


def test_every_strategy_in_the_config_has_a_function():
    assert set(STRATEGY_FUNCTIONS) == set(STRATEGIES)


def test_fixed_size_cuts_equal_windows_with_overlap():
    chunks = fixed_size.chunk_blocks(BLOCKS, SETTINGS)
    size, overlap = words_for_tokens(100), words_for_tokens(13)
    lengths = [len(c.text.split()) for c in chunks]
    assert all(n == size for n in lengths[:-1]) and lengths[-1] <= size
    first, second = chunks[0].text.split(), chunks[1].text.split()
    assert second[:overlap] == first[-overlap:]
    assert all(c.tokens <= SETTINGS.target_tokens for c in chunks)
    words = [w for c in chunks for w in c.text.split()]
    assert set(words) == {f"w{i}" for i in range(210)}  # nothing is lost


def test_fixed_size_ignores_sections_but_records_its_sources():
    chunks = fixed_size.chunk_blocks(BLOCKS, SETTINGS)
    crossing = [c for c in chunks if len(c.refs) > 1]
    assert crossing, "fixed windows run across section boundaries"
    assert crossing[0].section == "chairman_message" and crossing[0].pages == (3, 7)


def test_fixed_size_without_overlap_has_no_repeats():
    chunks = fixed_size.chunk_blocks(BLOCKS, ChunkingSettings(100, 20, 150, 0))
    words = [w for c in chunks for w in c.text.split()]
    assert len(words) == len(set(words)) == 210


def test_whole_document_is_one_chunk_of_everything():
    [chunk] = whole_document.chunk_blocks(BLOCKS, SETTINGS)
    assert chunk.section is None and chunk.kind == "mixed"
    assert chunk.pages == (3, 20) and chunk.refs == ["#/texts/0", "#/texts/1", "#/tables/0"]
    assert len(chunk.text.split()) == 210


@pytest.mark.parametrize("name", STRATEGIES)
def test_no_blocks_give_no_chunks(name):
    assert STRATEGY_FUNCTIONS[name]([], SETTINGS) == []
