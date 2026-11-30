# Custom Chunking

Splits the JSON that Data Extraction produces for each CSE annual report into chunks that follow the report's own structure, ready for summarisation and retrieval. Chunks never cross a key section, never split a sentence or a table row, and keep the page numbers and section of the text they hold, so anything built on them can be traced back to the report.

Work happens on feature branches named `custom-chunking/feature/...`, merged into `custom-chunking/dev` by pull request. Stable releases go to `custom-chunking/production`.

**Status:** loading, the three chunking strategies and the output files are in place; MongoDB storage is added in the next pull request.

## Data flow

1. **Input from Data Extraction** (`data-extraction/`): for each report, `<report>.json` (the Docling document) and `<report>.sections.json` (where the key sections start and end, and the section of every block).
2. **Load** (`load.py`): the Docling JSON becomes a list of blocks in reading order (heading, paragraph, list item, table, picture text), each with its page and its section from `<report>.sections.json`. Only blocks in the chosen key sections are kept; the cover, board profiles and anything else outside them are left out. Page headers and footers, the table of contents and running titles repeated on many pages are skipped. Tables become rows of cells (`Revenue | 1,234,567 | 1,100,000`), with a cell spanning several columns written once.
3. **Chunk** with the strategy set in the config (below).
4. **Filter:** chunks under 15 tokens with no figures in them (a lone heading, "Continued") are dropped.
5. **Output:** `<report>.<strategy>.chunks.jsonl`, one chunk per line, in the same sub-folders as the input, plus `chunks_summary.csv` with one row per report and strategy: status, number of chunks, mean and largest size, and how many of the chosen sections have chunks.

## Strategies

| `strategy` | What it does |
|---|---|
| `structure_aware` | The custom method. Chunks one key section at a time, so a chunk never mixes two sections. Blocks are packed up to about `target_tokens`; a chunk is closed at a heading once it has `min_tokens`, so chunks start where the report's topics start, and a heading is never left at the end of a chunk without its text. A long paragraph is split between sentences; a table that fits stays whole, and a longer one is split between rows with its header rows repeated in each part. Chunks under `min_tokens` are joined to a neighbour in the same section, and a chunk that continues the one before it starts with up to `overlap_tokens` of its last sentences (tables are never repeated). |
| `fixed_size` | Baseline. The text is read as one stream of words and cut every `target_tokens`, with `overlap_tokens` repeated, wherever the cut falls, even mid-sentence, mid-table or across sections. |
| `whole_document` | Baseline. All the text of the chosen sections as one chunk, far longer than a small model's context window. |

All three read the same blocks and write the same chunk record, so the summariser and benchmarking can swap one for another.

## Chunk record

One line of the JSONL file (and, later, one MongoDB document):

```json
{
  "_id": "N/NATIONS TRUST BANK PLC/nationstrustbankplc_2024#structure_aware#0012",
  "report_id": "N/NATIONS TRUST BANK PLC/nationstrustbankplc_2024",
  "company": "NATIONS TRUST BANK PLC",
  "year": 2024,
  "strategy": "structure_aware",
  "index": 12,
  "section": "chairman_message",
  "section_name": "Chairman's message",
  "heading": "Message from the Chairman",
  "type": "narrative",
  "pages": [8, 9],
  "tokens": 684,
  "has_numbers": true,
  "refs": ["#/texts/57", "#/texts/58", "#/texts/59"],
  "text": "..."
}
```

- `type` is `narrative` (no tables), `table` (only tables) or `mixed`.
- `refs` are the places of the chunk's blocks in the Docling JSON, as in `<report>.sections.json`, so any chunk can be traced back to the exact text and page it came from.
- `heading` is the nearest heading above the chunk's text; `section` is `null` for `whole_document`.
- Tokens are estimated from words (about 1.3 tokens per word), the same way for every strategy.

## Setup

```bash
cd custom-chunking
pip install -e ".[dev]"
cse-chunk config --config configs/default.yaml   # check the config and print the settings
```

## Running it

Point `input_dir` at Data Extraction's output folder (after its `run` and `sections` commands), then:

```bash
cse-chunk run --config configs/default.yaml                    # the strategy in the config
cse-chunk run --config configs/default.yaml --strategy all     # all three, for comparison
```

`--only NATIONS SAMPATH` limits a run to reports whose path contains any of the given words, `--limit 5` stops after five reports, and `--force` redoes reports that are already chunked. A report that cannot be read is recorded as `error` in `chunks_summary.csv` without stopping the run, and the run then exits with code 1.

## Settings

`configs/default.yaml`; relative paths are resolved from the config file's folder.

| Setting | Meaning |
|---|---|
| `input_dir` | Data Extraction's output folder |
| `output_dir` | Where the chunks are written |
| `strategy` | `structure_aware` (the custom method), or a baseline: `fixed_size` or `whole_document` |
| `sections` | Section keys to chunk; missing or empty means all eleven |
| `chunking.target_tokens` | Size a chunk is filled up to, in tokens |
| `chunking.min_tokens` | Smaller chunks are joined to their neighbour in the same section |
| `chunking.max_tokens` | Hard limit; a longer table or paragraph is split |
| `chunking.overlap_tokens` | Tokens repeated between neighbouring chunks of a section |
| `content.include_tables` | Keep tables in the chunks, as readable rows |
| `content.include_picture_text` | Keep text found inside charts and infographics |
| `content.skip_page_furniture` | Leave out page headers and footers |
| `content.drop_boilerplate` | Leave out running titles repeated on many pages, and tiny chunks with no figures |
| `mongodb.uri_env` | Name of the environment variable holding the MongoDB connection string |
| `mongodb.database`, `mongodb.collection` | Where `cse-chunk store` puts the chunks |

The section keys are the ones Data Extraction uses: `chairman_message`, `ceo_review`, `management_discussion`, `risk_management`, `corporate_governance`, `auditor_report`, `profit_or_loss`, `financial_position`, `cash_flows`, `changes_in_equity` and `notes`. Unknown settings and section keys are rejected, so a typo in the config is reported instead of ignored.

## Tests

```bash
pytest
```

Report PDFs, extracted data and chunks are never committed (see `.gitignore`); keep local copies in `data/` and `outputs/`.
