# Chunk Summarisation: design

Date: 2026-12-07. Status: draft for approval. Figures decided 8 Dec. Updated for the financial-statements-only chunking (custom-chunking/dev, 7 Dec).

## Why this component exists

A user of the ChunkWise app picks an annual report and gets a summary of it, written by
Qwen 3 4B Instruct running **on the user's own machine** (the `slm-summarization` component).
Even the chunked text is too big for that. Since 7 Dec 2026 `custom-chunking` chunks only the
financial statements by default (income statement, financial position, cash flows, changes in
equity, and the notes). For John Keells 2026 (612 pages) that is 228 chunks, about 69k tokens by
the chunker's word-based estimate but **about 107k real Qwen tokens**, because the statements
are tables and Qwen spends one token per digit. Reading 107k tokens on a typical laptop CPU
(about 60 tokens/s) takes about 30 minutes, and holding that much context needs about 16 GB of
memory on top of the model, more than a 16 GB laptop has.

So the slow part is done once, ahead of time, by the team on a Colab GPU: this component reads
each report's chunks, summarises them in groups, and writes one compact **digest** per report,
usually about 5–8k tokens of bullet points with the figures kept. The user's machine then only
has to read the digest and write the final summary: about 3–5 minutes on a CPU-only laptop,
well under a minute on an Apple M-series Pro.

```
data-extraction → custom-chunking → chunk-summarization → slm-summarization
 Docling JSON      chunks            digest per report     final summary
                   (MongoDB)         (MongoDB)             (user's machine)
                                     run by the team,
                                     on a Colab GPU
```

The digest is consumed **only** by the final summarisation. It is not shown to users and not
used for retrieval.

## Goals

1. One digest per report and chunking strategy, in MongoDB, that the app fetches by report and
   passes as-is to the local model.
2. The digest fits a token budget (`digest.max_tokens`, 10,000 by default) so the final step
   stays fast on the slowest user machine. With the current chunking a digest is expected to be
   about 5–8k tokens, so the budget is a ceiling that is rarely reached.
3. Figures survive: numbers in the digest are copied from the report, never invented or
   recalculated, and every digest heading carries its page range so a point can be checked.
4. Fast enough to run every report the team has: about 1–2 minutes per report on a Colab T4
   (after the model is loaded), so a batch of 50 reports fits in one Colab session.
5. Reruns are safe and cheap: a report whose digest is `ok` and was made from the same chunks
   with the same model, prompt version and settings is skipped unless forced; anything else
   (`partial`, `error`, changed chunks or settings) is redone.

## Non-goals

- The final summary itself, and anything in the app or back-end (that is `slm-summarization`
  and the back-end team).
- Choosing the model: Qwen 3 4B Instruct was chosen by SLM benchmarking.
- Judging summary quality beyond the figure check below (that belongs to benchmarking).
- Chunking, and which sections are chunked: the chunks come from `custom-chunking` unchanged.
  The digest covers whatever sections the chunks have; today that is the financial statements
  and notes, so the digest (and the final summary) is about financial results. If narrative
  sections (chairman's message, management discussion) are added back to the chunking config,
  this component handles them with no change, but the digests get bigger.

## Anti-goals (failure even if it "works")

- A digest that changes, rounds into something different, or invents a figure.
- A digest so large that the user's laptop takes much longer than ~5 minutes.
- A digest that silently misses sections: if groups failed, the digest record must say so.
- Two summarisers doing the same job: this component replaces the per-chunk "map" step that
  the current `slm-summarization/feature/summarization-pipeline` branch does on its own; that
  branch should shrink to "read the digest, write the final summary" (agreed with its author
  separately, not part of this build).

## Constraints

- **Model:** Qwen 3 4B Instruct, Hugging Face `Qwen/Qwen3-4B-Instruct-2507` for vLLM; the same
  model on the user's side through Ollama (`qwen3:4b-instruct`).
- **Where it runs:** a Colab GPU (T4 on the free tier; L4/A100 if available). vLLM needs Linux
  and an NVIDIA GPU, so it cannot run on the team's Windows laptops or on a Mac.
- **MongoDB:** must be reachable from Colab, so in practice the team's Atlas cluster. Connection
  string from the `MONGODB_URI` environment variable (a Colab secret), never in config or repo.
- **Repo rules:** component folder `chunk-summarization/`, branches `chunk-summarization/dev` and
  `chunk-summarization/production`, feature branches `chunk-summarization/feature/...`, merged by
  pull request. Report data and outputs are never committed.
- **Conventions:** follow `custom-chunking`: Python ≥ 3.10, `pyproject.toml` with a console
  script, YAML config with unknown keys rejected, records that are both a JSONL line and a
  MongoDB document (`to_record()`), pytest with fakes so tests need no GPU, model or database.

## Approaches considered

| | Approach | Time per report (T4) | Trade-off |
|---|---|---|---|
| **A (chosen)** | **vLLM, offline batch:** all of a report's group prompts sent to the GPU at once | ~1–2 min, plus ~5 min install and model load per session | Fastest; cannot run locally on Windows or Mac, so tests use a fake model and a slow Ollama option exists for local trial runs |
| B | Ollama on Colab (as the current summarisation notebook does) | ~5 min | Simple and the same engine as the user's side, but answers one or a few prompts at a time: 50 reports take about 4 hours instead of about 1 |
| C | Hugging Face `transformers` with hand-made batches | between A and B | No benefit over A, and GPU memory and batching must be managed by hand |

A was chosen because the whole point of this component is to make the slow step fast, and the
gap grows with every report. Since the chunking was narrowed to the financial statements the gap
is smaller (about 1 hour against 4 for 50 reports), so B is a workable fallback if vLLM proves
hard to install on Colab; the `OllamaEngine` below makes that a config change. The model is the same in all three, so the summaries would be about
the same.

## Design

### Package and commands

`chunk-summarization/`, package `cse_digest`, console script `cse-digest`:

- `cse-digest config --config configs/default.yaml`: check the config and print the settings.
- `cse-digest run --config configs/default.yaml`: make digests and write them to **files only**.
  Options as in `custom-chunking`: `--only WORD...`, `--limit N`, `--force`, plus
  `--source mongo|files` (default from config) and `--engine vllm|ollama|fake` (default from
  config).
- `cse-digest store --config configs/default.yaml`: load the group and digest files into MongoDB,
  as `cse-chunk store` does. Only digests made by the `vllm` engine are stored unless
  `--allow-engine ollama` is given, and `fake` output is never stored, so a trial run on a laptop
  cannot replace what users get.

On Colab, `output_dir` points into the team's Google Drive (mounted by the notebook), so the
files outlast the session: they are the lasting record of every run, `digests_summary.csv`
covers the whole batch, and skipping (goal 5) looks at the digest files there. A batch spread
over several sessions picks up where it stopped.

### Input

The chunk records exactly as `custom-chunking` writes them (`_id, report_id, company, year,
strategy, index, section, section_name, heading, type, pages, tokens, has_numbers, refs, text`),
read either:

- from MongoDB (`chunkwise_cse.chunks`), filtered by `strategy` (default `structure_aware`), or
- from `<report>.<strategy>.chunks.jsonl` files under a folder (for local runs and tests).

### Step 1: group the chunks

A report's chunks, sorted by `index`, are packed into groups:

- a group never crosses a section (`section` changes → new group);
- a group is filled up to `grouping.target_tokens` (default 4,000) **counted with the Qwen
  tokenizer**, not the chunks' `tokens` field: that field is a words × 1.3 estimate, and Qwen
  spends one token per digit, so number-heavy chunks are much bigger than it says (John Keells
  2026 is about 440k real tokens against 300k estimated). Engines that have no tokenizer at hand
  (`fake`, `ollama`) use an estimate that counts each digit as a token;
- a single chunk is never split; the prompt plus the group plus the answer must fit
  `model.max_model_len` (8,192), which a 4,000-token group always does (custom-chunking caps a
  chunk at 1,000 estimated tokens, at most about 2,500 real ones);
- each group keeps its first and last chunk index, section, section name and page span.

For John Keells 2026 that is about 28 groups: one each for the income statement, financial
position, cash flows and changes in equity (each 2–4k real tokens), and about 24 for the notes
(about 97k real tokens, 95% of the report's chunks).

### Step 2: summarise each group (map)

One prompt per group, all of a report's prompts sent to vLLM in one `LLM.generate()` call:

- the chat template of the model is used; temperature 0 so reruns give the same digest;
- `max_model_len` 8,192; answers capped at `generation.max_answer_tokens` (default 300);
  `dtype` float16 on a T4 (it has no bfloat16), `auto` elsewhere;
- the prompt keeps the rules from the current summarisation prompts: use only the text, copy
  every number exactly with its unit and year, never calculate or estimate, say so in one line if
  the text has nothing important;
- the answer is **plain bullet points**, not JSON (shorter and faster; code turns it into a list
  with `parse_bullets`);
- there are two prompts, chosen by the group's section:
  - *statements* (`profit_or_loss`, `financial_position`, `cash_flows`, `changes_in_equity`):
    list the main line items (revenue, profit before tax, profit for the year, EPS, total assets,
    equity, borrowings, cash from operations and similar) with the current and prior year, for
    the Group and, where shown, the Company;
  - *notes* (and any other section): the figures, events, judgements and risks that matter to an
    investor (segment results, impairments, borrowings, contingencies, events after the reporting
    date); text that only restates accounting standards or policies gets the one-line "nothing
    important" answer, which is dropped. About 40% of John Keells 2026's notes text is such
    policy text;
- **figures are copied exactly as the report writes them, with the unit from the table or
  text** (`Profit before tax, Group: Rs.'000 37,687,616 (2025: 14,881,337)`): never rescaled to
  bn/mn, rounded or recalculated. This makes digests about 20–30% longer than compact figures
  would, but a 4B model rescaling numbers can be off by 1,000x, and exact figures can be checked
  simply against the source (step 3).

A group whose answer is empty or cannot be parsed is retried once (in a second batch with the
other failures); if it fails again it is recorded as failed and the run goes on.

### Step 3: check the figures

Each bullet's numbers are compared with the numbers in its group's chunk text (normalised:
commas, spaces and brackets for negatives handled alike, so `(20,728,988)` matches
`-20,728,988`; years and note numbers count as numbers too). A bullet with a number that
does not appear in the source is **dropped** and counted (`dropped_bullets`), because a wrong
figure is worse than a missing one. The exact normalisation rules are left to the builder, with
tests for the cases above.

### Step 4: render the digest

`render_for_final(group_summaries)` (sketched earlier) turns the groups into compact markdown:

```
Company: JOHN KEELLS HOLDINGS PLC | Year: 2026

## Statement of profit or loss (p.465–466)
- ...

## Notes to the financial statements (p.470–568)
- ...
```

- company and year once at the top; sections in report order; neighbouring groups of one section
  under one heading, with their page ranges merged;
- a bullet already given earlier in the report is left out (exact match after ignoring case,
  spacing and punctuation; digits are kept, so different figures never merge).

### Step 5: keep it within budget

The digest's tokens are counted with the Qwen tokenizer (from `transformers`; it is already there
on Colab). If it is over `digest.max_tokens`, the largest sections are condensed: their bullets
are sent back to the model with a "keep the most important points and figures in at most N
bullets" prompt, N set so the section's share of the budget matches its share of the digest,
then the digest is rendered again. The condensed bullets go through the figure check again. If
it is still over budget after one condensing pass, it is stored anyway and marked
`over_budget: true`.

### Output

Written for every report, both to files (the record of the run, like `custom-chunking`) and to
MongoDB (what the app reads):

1. `<report>.<strategy>.groups.jsonl` and the `group_summaries` collection: one record per group.

   ```json
   {"_id": "<report_id>#<strategy>#group#0041", "report_id": "...", "company": "...",
    "year": 2026, "strategy": "structure_aware", "order": 41, "chunk_indexes": [41, 48],
    "section": "notes", "section_name": "Notes to the financial statements",
    "pages": [512, 519], "bullets": ["..."], "dropped_bullets": 0, "error": null,
    "model": "Qwen/Qwen3-4B-Instruct-2507", "prompt_version": "group-v1",
    "tokens_in": 3980, "tokens_out": 212}
   ```

2. `<report>.<strategy>.digest.md` and the `digests` collection: one document per report and
   strategy. **This is the contract with `slm-summarization`.**

   ```json
   {"_id": "<report_id>#<strategy>", "report_id": "...", "company": "...", "year": 2026,
    "strategy": "structure_aware", "text": "Company: ... (the rendered markdown)",
    "tokens": 6400, "max_tokens": 10000, "over_budget": false,
    "sections": ["Statement of profit or loss", "..."], "groups": 28, "failed_groups": 0,
    "dropped_bullets": 3, "status": "ok",
    "model": "Qwen/Qwen3-4B-Instruct-2507", "prompt_version": "group-v1",
    "created_at": "2026-12-07T10:00:00Z"}
   ```

   `status` is `ok`, `partial` (some groups failed: the digest is still written, without them)
   or `error` (nothing usable; no `text`). The app asks for
   `{company, year, strategy: "structure_aware", status: {$in: ["ok", "partial"]}}` and sends
   `text` to the local model; since the user picks one report, the app can equally ask by
   `report_id`. A digest is unique by its `_id` (`<report_id>#<strategy>`), never by company
   and year, because two report files can share a company and year and `year` can be `null`.
   Indexes: `(company, year, strategy)` (not unique) on `digests`; `(report_id, strategy, order)`
   unique on `group_summaries`.

   Each digest also stores `chunks_fingerprint` (a hash of the report's chunk ids and texts) and
   `settings_fingerprint` (a hash of the grouping, generation and digest settings), which
   skipping compares along with `model` and `prompt_version`.

3. `digests_summary.csv` in the output folder: one row per report (status, chunks, groups,
   failed groups, dropped bullets, digest tokens, over budget, seconds), to check a batch at a
   glance.

Storing a report again replaces its groups and digest (delete then insert), as `cse-chunk store`
does.

### Model engines

A small interface, `Engine.generate(prompts: list[str], max_tokens) -> list[Answer]`, with:

- `VllmEngine`: the real one, for Colab; loads the model once per run;
- `OllamaEngine`: same interface, one prompt at a time, for slow trial runs on a laptop or Mac;
- `FakeEngine`: fixed answers, for tests.

Only the engine modules import vLLM or Ollama, and only when chosen, so the package installs and
its tests run on Windows without either.

### Colab notebook

`notebooks/digest_on_colab.ipynb`: pick the GPU, clone the repo at a branch, `pip install`
the package with the `vllm` extra, read `MONGODB_URI` from Colab secrets, run `cse-digest run`
(with `--only`/`--limit` cells for a trial), and show `digests_summary.csv`. Instructions at the
top, as in the existing notebooks.

### Settings (`configs/default.yaml`)

| Setting | Default | Meaning |
|---|---|---|
| `source` | `mongo` | read chunks from `mongo` or `files` |
| `chunks_dir` | `../../custom-chunking/outputs` | where chunk files are, for `files` |
| `output_dir` | `../outputs` | where groups, digests and the CSV are written |
| `strategy` | `structure_aware` | which chunks to digest |
| `engine` | `vllm` | `vllm`, `ollama` or `fake` |
| `model.hf_id` | `Qwen/Qwen3-4B-Instruct-2507` | model for vLLM |
| `model.ollama_tag` | `qwen3:4b-instruct` | model for Ollama |
| `model.max_model_len` | `8192` | context window per prompt |
| `model.dtype` | `auto` | `float16` on a T4 |
| `grouping.target_tokens` | `4000` | chunk tokens per group |
| `generation.max_answer_tokens` | `300` | longest group answer |
| `generation.temperature` | `0` | randomness |
| `digest.max_tokens` | `10000` | token budget of one digest |
| `prompt_version` | `group-v1` | changes when the prompts change, so old digests are redone |
| `mongodb.uri_env`, `mongodb.database` | `MONGODB_URI`, `chunkwise_cse` | as in `custom-chunking` |
| `mongodb.chunks`, `.groups`, `.digests` | `chunks`, `group_summaries`, `digests` | collections |

### Tests

With `FakeEngine` and `mongomock`, no GPU, model or server: grouping (section boundaries,
target size, a chunk larger than the target), bullet parsing (markers, wrapped lines, empty
answers), the figure check (kept, dropped, `Rs`/`bn` variants), rendering (order, merged pages,
de-duplication that never merges different figures), the budget pass (condenses the largest
sections, marks `over_budget`), failure handling (`partial`, `error`), skip/`--force` by model and
prompt version, and storing (replace, indexes). One manual check on Colab with the John Keells
2026 report, recording time and digest size in the README.

## Decided with the group leader

- This is a separate component between `custom-chunking` and `slm-summarization`; its output goes
  only to the final summarisation.
- The final summary runs on the user's machine; the user picks a report in the app and gets the
  summary. Users never use Colab.
- The model is Qwen 3 4B Instruct.
- The digest is stored as records and handed to the model as compact markdown, not JSON.
- Figures are copied exactly as the report writes them, unit included; never converted to bn/mn
  or rounded (decided 8 Dec, over the shorter converted form).

## Calls made by the designer (check these)

- vLLM batch on Colab (approach A), with Ollama and fake engines behind the same interface.
- Digest budget 10k tokens (expected 5–8k); groups of about 4k tokens; answers capped at 300
  tokens.
- Two map prompts: one for the four primary statements, one for the notes and anything else.
- Bullets with a figure not found in the source are dropped, not kept with a warning.
- Over-budget digests are condensed once by the model, then stored as they are and flagged.
- Digests and group summaries go to MongoDB (Atlas) and to local files; the app reads `digests`.
- Name `chunk-summarization`, package `cse_digest`.
- `run` writes files only; a separate `store` loads them into MongoDB, and never stores
  output from the `fake` engine (nor `ollama` without a flag).
- On Colab the output folder is on Google Drive, so runs and skipping survive across sessions.
- Groups are sized with the real Qwen tokenizer; about 28 groups for John Keells 2026.
- Only `ok` digests from the same chunks, model, prompt version and settings are skipped.
- Digests are unique by report and strategy, not by company and year.

## Left to the builder

- Exact prompt wording (within the rules above) and the figure normalisation details.
- Module layout inside `cse_digest`, and how progress is logged.
- How the second (retry) batch is organised.
