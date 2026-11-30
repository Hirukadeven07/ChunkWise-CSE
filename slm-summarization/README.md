# SLM Summarisation

Summarises the annual reports of CSE-listed companies with a small language model (SLM) running locally through Ollama. It reads what Data Extraction produces and writes a summary of each report whose numbers can be checked against the report's own tables. The model is `qwen3:4b-instruct` (Qwen 3, 4B), chosen by SLM benchmarking.

Work happens on feature branches named `slm-summarization/feature/...`, merged into `slm-summarization/dev` by pull request. Stable releases go to `slm-summarization/production`.

**Status:** setup only. This folder has the package, the config and its tests; the pipeline below is added in later pull requests.

## Data flow

1. **Input from Data Extraction** (`data-extraction/`): for each report, `<report>.json` (the Docling document), `<report>.sections.json` (where the key sections start and end) and `key_figures.csv` (headline figures read from the tables by code, with their pages).
2. **Load:** the Docling JSON becomes a list of blocks in reading order (heading, paragraph, list item, table), each with its page and section. Page headers and footers are skipped, and tables become readable text.
3. **Chunk:** blocks are packed into chunks of about 700 tokens that never split a sentence or table row and never cross a section.
4. **Summarise** in two stages ("map-reduce"): each chunk gets a short summary, the chunk summaries of a section are combined into a section summary, and the section summaries into one report summary.
5. **Check the numbers:** every number in a summary is compared with `key_figures.csv` and the text it came from, and marked as verified (with its page), not found, or a mismatch.
6. **Output:** `<report>.summary.json` and a readable `<report>.summary.md`.

## Setup

```bash
cd slm-summarization
pip install -e ".[dev]"
cse-summarize config --config configs/default.yaml   # check the config and print the settings
```

## Settings

`configs/default.yaml`; relative paths are resolved from the config file's folder.

| Setting | Meaning |
|---|---|
| `input_dir` | Data Extraction's output folder |
| `output_dir` | Where the summaries are written |
| `ollama.host` | Address of the Ollama server |
| `ollama.model` | The model to use, `qwen3:4b-instruct` by default |
| `ollama.timeout_s` | Seconds to wait for one answer |
| `ollama.num_ctx` | The model's context window, in tokens |
| `chunking.target_tokens` | Size of each chunk, in tokens |
| `chunking.overlap_tokens` | Tokens repeated between neighbouring chunks |
| `generation.temperature` | Randomness of the answers; low keeps them factual |
| `generation.max_retries` | Retries when the model returns broken JSON or an error |

Unknown settings are rejected, so a typo in the config is reported instead of ignored.

## Tests

```bash
pytest
```

Report PDFs, extracted data and outputs are never committed (see `.gitignore`); keep local copies in `data/` and `outputs/`.
