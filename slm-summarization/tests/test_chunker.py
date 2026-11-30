from cse_summarize.chunker import count_tokens, make_chunks
from cse_summarize.loader import Block


def para(text, page=1, section="S", heading="H"):
    return Block("paragraph", text, page, page, section, heading)


def sentence(i):
    return f"Sentence number {i} talks about revenue growth in the year."  # about 15 tokens


def test_small_section_is_one_chunk_with_its_pages_and_headings():
    chunks = make_chunks([para("One.", 3), para("Two.", 4)], 700, 80)
    assert len(chunks) == 1
    assert (chunks[0].start_page, chunks[0].end_page) == (3, 4)
    assert chunks[0].headings == ["H"] and chunks[0].section == "S"


def test_chunks_never_cross_sections():
    blocks = [para("A text.", section="One"), para("B text.", section="Two")]
    chunks = make_chunks(blocks, 700, 80)
    assert [c.section for c in chunks] == ["One", "Two"]


def test_chunks_stay_near_the_target_size_and_overlap():
    blocks = [para(sentence(i), page=i) for i in range(60)]
    chunks = make_chunks(blocks, 100, 20)
    assert len(chunks) > 5
    assert all(c.tokens <= 100 + 20 for c in chunks)
    # The last piece of one chunk is repeated at the start of the next.
    assert chunks[1].text.startswith(chunks[0].text.split("\n")[-1])


def test_long_paragraph_is_split_between_sentences_not_inside_one():
    text = " ".join(sentence(i) for i in range(40))
    chunks = make_chunks([para(text)], 100, 0)
    assert len(chunks) > 1
    for chunk in chunks:
        assert chunk.text.startswith("Sentence number") and chunk.text.endswith("year.")


def test_long_table_is_split_between_rows_with_headers_repeated():
    rows = ["Rs. Mn: 2022, 2021"] + [f"Line item {i}: {i},000, {i},500" for i in range(80)]
    table = Block("table", "\n".join(rows), 40, 41, "Notes", "Notes", header_lines=1)
    chunks = make_chunks([table], 120, 0)
    assert len(chunks) > 2
    for chunk in chunks:
        lines = chunk.text.split("\n")
        assert lines[0] == "Table (page 40):" and lines[1] == "Rs. Mn: 2022, 2021"
        assert all(line.startswith(("Line item", "Rs. Mn", "Table")) for line in lines)
    every_row = [l for c in chunks for l in c.text.split("\n") if l.startswith("Line item")]
    assert every_row == rows[1:]


def test_one_huge_sentence_is_kept_whole():
    text = "word " * 1000
    chunks = make_chunks([para(text.strip() + ".")], 100, 10)
    assert len(chunks) == 1 and chunks[0].tokens > 100


def test_empty_input_gives_no_chunks():
    assert make_chunks([], 700, 80) == []


def test_count_tokens_is_about_four_characters_each():
    assert count_tokens("a" * 400) == 100
