# Custom Chunking

Splits the JSON that Data Extraction produces for each CSE annual report into chunks that follow the report's own structure, ready for summarisation and retrieval. Chunks never cross a key section, never split a sentence or a table row, and keep the page numbers and section of the text they hold, so anything built on them can be traced back to the report.

Work happens on feature branches named `custom-chunking/feature/...`, merged into `custom-chunking/dev` by pull request. Stable releases go to `custom-chunking/production`.

**Status:** the config and the loader are in place; the chunking strategies, the output files and MongoDB storage are added in the next pull requests.

## Data flow

1. **Input from Data Extraction** (`data-extraction/`): for each report, `<report>.json` (the Docling document) and `<report>.sections.json` (where the key sections start and end, and the section of every block).
2. **Load** (`load.py`): the Docling JSON becomes a list of blocks in reading order (heading, paragraph, list item, table, picture text), each with its page and its section from `<report>.sections.json`. Only blocks in the chosen key sections are kept; the cover, board profiles and anything else outside them are left out. Page headers and footers, the table of contents and running titles repeated on many pages are skipped. Tables become rows of cells (`Revenue | 1,234,567 | 1,100,000`), with a cell spanning several columns written once.
3. **Chunk:** blocks are packed into chunks of about `target_tokens`, within one section. A chunk is closed at a heading when it is already big enough, so chunks start where the report's topics start. A table that fits stays whole; a larger one is split by rows, with its header repeated in each part. Chunks smaller than `min_tokens` are joined to their neighbour in the same section.
4. **Output:** `<report>.chunks.jsonl`, one chunk per line, in the same sub-folders as the input, plus `chunks_summary.csv` with the number and size of the chunks of each report.

Each chunk will look like this:

```json
{
  "chunk_id": "N/NATIONS TRUST BANK PLC/nationstrustbankplc_2024#0012",
  "report_id": "N/NATIONS TRUST BANK PLC/nationstrustbankplc_2024",
  "section": "chairman_message",
  "heading": "Message from the Chairman",
  "pages": [8, 9],
  "tokens": 684,
  "refs": ["#/texts/57", "#/texts/58", "#/texts/59"],
  "text": "..."
}
```

`refs` are the places of the chunk's blocks in the Docling JSON, as in `<report>.sections.json`.

## Setup

```bash
cd custom-chunking
pip install -e ".[dev]"
cse-chunk config --config configs/default.yaml   # check the config and print the settings
```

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
