from cse_chunk.chunk import Chunk, number
from cse_chunk.config import ChunkingSettings
from cse_chunk.filter import drop_boilerplate
from cse_chunk.load import Block, table_text
from cse_chunk.strategies.structure_aware import chunk_blocks
from cse_chunk.tokens import count_tokens, split_sentences

SMALL = ChunkingSettings(target_tokens=100, min_tokens=20, max_tokens=150, overlap_tokens=15)
NO_OVERLAP = ChunkingSettings(target_tokens=100, min_tokens=20, max_tokens=150, overlap_tokens=0)


def para(n_words, section="chairman_message", page=1, start=0, ref=None):
    text = " ".join(f"w{i}" for i in range(start, start + n_words)) + "."
    return Block(ref=ref or f"#/texts/{start}", kind="paragraph", text=text, page=page, section=section)


def sentences(n, words_each=10, section="chairman_message", page=1, ref="#/texts/0"):
    text = " ".join("Word " + " ".join(["word"] * (words_each - 2)) + f" end{i}." for i in range(n))
    return Block(ref=ref, kind="paragraph", text=text, page=page, section=section)


def heading(text, section="chairman_message", page=1, ref=None):
    return Block(ref=ref or f"#/texts/h{text}", kind="heading", text=text, page=page, section=section)


def table(n_rows, section="profit_or_loss", page=5, ref="#/tables/0"):
    rows = (("", "2025", "2024"),) + tuple((f"Line item {i}", f"{i},000", f"{i},500") for i in range(n_rows))
    return Block(ref=ref, kind="table", text=table_text(rows), page=page, section=section, rows=rows, header_rows=1)


def test_tokens_and_sentences():
    assert count_tokens("") == 0
    assert count_tokens("one two three four five six seven eight nine ten") == 13
    assert split_sentences("Revenue rose to Rs. 5 Mn. in 2025. Profit fell. Mr. A. B. Perera retired.") == [
        "Revenue rose to Rs. 5 Mn. in 2025.", "Profit fell.", "Mr. A. B. Perera retired.",
    ]


def test_chunks_never_cross_a_section():
    blocks = [para(30, "chairman_message", 1), para(30, "ceo_review", 2, start=100), para(30, "ceo_review", 2, start=200)]
    chunks = chunk_blocks(blocks, SMALL)
    assert [c.section for c in chunks] == ["chairman_message", "ceo_review"]
    assert chunks[1].refs == ["#/texts/100", "#/texts/200"]


def test_chunks_stay_within_the_hard_limit_and_keep_sentences_whole():
    chunks = chunk_blocks([sentences(60)], SMALL)  # one paragraph of ~780 tokens
    assert len(chunks) > 1
    assert all(c.tokens <= SMALL.max_tokens for c in chunks)
    for c in chunks:
        assert c.text.endswith(".")  # every chunk ends on a sentence boundary


def test_a_new_heading_starts_a_new_chunk_once_the_chunk_is_big_enough():
    blocks = [heading("Overview"), para(30, start=0), heading("Outlook"), para(30, start=100)]
    chunks = chunk_blocks(blocks, SMALL)
    assert [c.heading for c in chunks] == ["Overview", "Outlook"]
    assert chunks[1].text.startswith("Outlook")


def test_a_heading_is_not_left_at_the_end_of_a_chunk():
    blocks = [para(70, start=0), heading("Outlook"), para(60, start=100)]
    chunks = chunk_blocks(blocks, NO_OVERLAP)
    assert len(chunks) == 2
    assert not chunks[0].text.endswith("Outlook")
    assert chunks[1].text.startswith("Outlook") and chunks[1].heading == "Outlook"


def test_text_under_a_heading_keeps_that_heading_in_later_chunks():
    blocks = [heading("Risk overview", "risk_management"), sentences(30, section="risk_management")]
    chunks = chunk_blocks(blocks, SMALL)
    assert len(chunks) >= 2
    assert {c.heading for c in chunks} == {"Risk overview"}


def test_small_chunks_are_joined_to_a_neighbour_in_the_same_section():
    blocks = [heading("A"), para(60, start=0), heading("B"), para(5, start=100), heading("C"), para(60, start=200)]
    chunks = chunk_blocks(blocks, NO_OVERLAP)
    assert all(c.tokens >= NO_OVERLAP.min_tokens for c in chunks)
    assert any("B" in c.text.split("\n\n") for c in chunks)


def test_a_table_that_fits_stays_whole():
    [chunk] = chunk_blocks([table(5)], SMALL)
    assert chunk.kind == "table"
    assert chunk.text.splitlines()[0] == " | 2025 | 2024"
    assert len(chunk.text.splitlines()) == 6


def test_a_long_table_is_split_by_rows_with_its_header_repeated():
    chunks = chunk_blocks([table(60)], SMALL)
    assert len(chunks) > 1
    for c in chunks:
        assert c.text.splitlines()[0] == " | 2025 | 2024"
        assert c.tokens <= SMALL.max_tokens and c.kind == "table"
    body = [line for c in chunks for line in c.text.splitlines()[1:]]
    assert body == [f"Line item {i} | {i},000 | {i},500" for i in range(60)]  # every row once, in order


def test_continuing_chunks_start_with_the_end_of_the_previous_one():
    chunks = chunk_blocks([sentences(30)], SMALL)
    first_last_sentence = split_sentences(chunks[0].text)[-1]
    assert chunks[1].text.startswith(first_last_sentence)
    assert all(c.tokens <= SMALL.max_tokens for c in chunks)


def test_tables_are_not_repeated_as_overlap():
    blocks = [table(5, section="cash_flows"), para(90, section="cash_flows", start=500)]
    chunks = chunk_blocks(blocks, SMALL)
    assert sum("Line item 0" in c.text for c in chunks) == 1


def test_chunk_kind_pages_and_record():
    blocks = [para(20, "profit_or_loss", 4), table(3, page=5)]
    [chunk] = number(chunk_blocks(blocks, SMALL), {"report_id": "N/NTB/ntb_2024", "company": "NTB", "year": 2024,
                                                     "strategy": "structure_aware"})
    record = chunk.to_record()
    assert record["_id"] == "N/NTB/ntb_2024#structure_aware#0000"
    assert record["type"] == "mixed" and record["pages"] == [4, 5]
    assert record["section_name"] == "Statement of profit or loss"
    assert record["has_numbers"] is True and record["year"] == 2024


def test_boilerplate_chunks_are_dropped_but_small_figures_are_kept():
    chunks = [Chunk("notes", "Continued", (3, 3), ["#/texts/1"], "narrative"),
              Chunk("notes", "EPS Rs. 4.50", (3, 3), ["#/texts/2"], "narrative"),
              Chunk("notes", " ".join(["word"] * 40), (3, 3), ["#/texts/3"], "narrative")]
    assert [c.refs[0] for c in drop_boilerplate(chunks)] == ["#/texts/2", "#/texts/3"]
