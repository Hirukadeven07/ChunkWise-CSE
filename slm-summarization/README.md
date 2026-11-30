# SLM Summarisation

Summarises the annual reports of CSE-listed companies with a small language model (SLM) running locally through Ollama. It reads what Data Extraction produces and writes a summary of each report, by section and overall, with the pages each summary is based on. The model is `qwen3:4b-instruct` (Qwen 3, 4B), chosen by SLM benchmarking; it is a setting, so it can be changed without touching the code.

Work happens on feature branches named `slm-summarization/feature/...`, merged into `slm-summarization/dev` by pull request. Stable releases go to `slm-summarization/production`.

## Data flow

1. **Input from Data Extraction** (`data-extraction/`): for each report, `<report>.json` (the Docling document) and, when it has been run, `<report>.sections.json` (where the key sections start and end). Later, `key_figures.csv` is used to check the numbers in the summaries.
2. **Load** (`loader.py`): the Docling JSON becomes a list of blocks in reading order (heading, paragraph, list item, table), each with its pages, its section and the nearest heading above it. Page headers, footers and text inside pictures are skipped. Each table row becomes one line, `label: column = value | column = value`, so every number stays tied to its year and entity (for example `Revenue: Group 2022 = 1,234,567 | Group 2021 = 1,100,000`).
   - With a sections file, blocks take the section names Data Extraction found ("Chairman's message", ...). Blocks outside those sections, and all blocks when there is no sections file, use the nearest heading as their section, so no text is lost.
3. **Chunk** (`chunker.py`): blocks are packed into chunks of about 700 tokens (set in the config) with a little overlap. A chunk never splits a sentence or a table row and never crosses a section; a long table is split between rows with its title and unit repeated. Each chunk keeps its section, headings and start and end pages.
4. **Summarise** (`summarize.py`), map-reduce:
   - *map*: each chunk gets a short summary of its key points;
   - *reduce*: the chunk summaries of a section are combined into a section summary, and the section summaries into one overall report summary. When summaries do not fit in one call, they are combined in groups first.
   
   Every call asks for JSON, `{"summary": ..., "pages": [...]}`, through Ollama's structured output, at a low temperature. The prompts (`prompts.py`) tell the model to use only the given text and never invent or calculate numbers. Page numbers the model gives that are outside the text it was shown are dropped. A call that fails or returns broken JSON is retried, then recorded as failed, and the run carries on.
5. **Output** (`output.py`): `<report>.summary.json` with the overall summary, the section summaries and the chunk summaries, each with its pages, plus the model, the settings, the number of model calls and the time taken; and a readable `<report>.summary.md`. The output folder mirrors the input, for example `A/ABANS ELECTRICALS PLC/ABANS_ELECTRICALS_PLC_2022.summary.md`.

`llm.py` is the only file that talks to Ollama.

## Running it

On a Colab GPU: open `notebooks/summarize_on_colab.ipynb` in Colab and follow the steps at the top. It installs Ollama, pulls the model and reads the extracted reports from Google Drive. Until this code is merged into `slm-summarization/dev`, set `BRANCH` in the notebook to the feature branch.

On your own computer, with [Ollama](https://ollama.com) installed (much slower without a GPU):

```bash
ollama pull qwen3:4b-instruct
cd slm-summarization
pip install -e ".[dev]"
cse-summarize config --config configs/default.yaml   # check the config and print the settings
cse-summarize run --config configs/default.yaml      # summarise every extracted report in input_dir
```

`--only ABANS` limits a run to reports whose path contains any of the given words, `--limit 2` stops after two reports, `--model NAME` uses another Ollama model, and `--force` redoes reports that already have a summary.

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
| `chunking.target_tokens` | Size of each chunk, in tokens (estimated as 4 characters per token) |
| `chunking.overlap_tokens` | Tokens repeated between neighbouring chunks of a section |
| `generation.temperature` | Randomness of the answers; low keeps them factual |
| `generation.max_retries` | Retries when the model returns broken JSON or an error |
| `generation.max_answer_tokens` | Longest answer the model may write |

Unknown settings are rejected, so a typo in the config is reported instead of ignored.

## Tests

```bash
pytest
```

The tests use a fake model that returns fixed answers and small Docling-format documents built in `tests/helpers.py`, so they run in under a second without Ollama, a GPU or real reports.

Report PDFs, extracted data and outputs are never committed (see `.gitignore`); keep local copies in `data/` and `outputs/`.
