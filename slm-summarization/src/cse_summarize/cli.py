"""Command line: cse-summarize <command> --config configs/default.yaml

  config   check the config and print the settings a run would use
  run      summarise every extracted report in input_dir (or some, with --only / --limit)
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import asdict

from cse_summarize.chunker import make_chunks
from cse_summarize.config import Config, ConfigError, load_config
from cse_summarize.llm import LLM, LLMError, OllamaLLM
from cse_summarize.loader import find_reports, is_docling, load_report
from cse_summarize.output import output_paths, write_outputs
from cse_summarize.summarize import summarize_report


def main(argv: list[str] | None = None, llm: LLM | None = None) -> int:
    """Entry point. `llm` lets the tests pass a fake model instead of Ollama."""
    parser = argparse.ArgumentParser(prog="cse-summarize", description="Summarise extracted CSE annual reports with an SLM.")
    sub = parser.add_subparsers(dest="command", required=True)
    show = sub.add_parser("config", help="check the config and print the settings")
    show.add_argument("--config", default="configs/default.yaml", help="path to the YAML config")
    run = sub.add_parser("run", help="summarise the extracted reports")
    run.add_argument("--config", default="configs/default.yaml", help="path to the YAML config")
    run.add_argument("--only", nargs="+", metavar="WORD", help="only reports whose path contains any of these words")
    run.add_argument("--limit", type=int, help="stop after this many reports")
    run.add_argument("--model", help="use this Ollama model instead of the one in the config")
    run.add_argument("--force", action="store_true", help="summarise again reports that already have a summary")
    args = parser.parse_args(argv)

    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"Config error: {exc}", file=sys.stderr)
        return 2

    if args.command == "config":
        print(f"input_dir:  {config.input_dir}")
        print(f"output_dir: {config.output_dir}")
        print(f"model:      {config.ollama.model} at {config.ollama.host}")
        print(f"chunks:     ~{config.chunking.target_tokens} tokens, {config.chunking.overlap_tokens} overlap")
        print(f"temperature {config.generation.temperature}, up to {config.generation.max_retries} retries")
        return 0
    return _run(config, args, llm)


def _run(config: Config, args, llm: LLM | None) -> int:
    if not config.input_dir.is_dir():
        print(f"Input folder not found: {config.input_dir}", file=sys.stderr)
        return 2
    paths = [p for p in find_reports(config.input_dir) if is_docling(p)]
    if args.only:
        words = [w.lower() for w in args.only]
        paths = [p for p in paths if any(w in p.relative_to(config.input_dir).as_posix().lower() for w in words)]
    if args.limit:
        paths = paths[: args.limit]
    if not paths:
        print("No extracted reports (Docling JSON) found.", file=sys.stderr)
        return 1

    if llm is None:
        llm = OllamaLLM(config, args.model)
        try:
            llm.check()
        except LLMError as exc:
            print(f"Ollama error: {exc}", file=sys.stderr)
            return 2

    settings = {
        "model": llm.model,
        **{f"chunking.{k}": v for k, v in asdict(config.chunking).items()},
        **{f"generation.{k}": v for k, v in asdict(config.generation).items()},
        "ollama.num_ctx": config.ollama.num_ctx,
    }
    # What a reduce call may hold: the context window minus the room left for the answer.
    budget = config.ollama.num_ctx - config.generation.max_answer_tokens

    failures = 0
    for n, path in enumerate(paths, 1):
        report = load_report(path, config.input_dir)
        json_out, _ = output_paths(report.report_id, config.output_dir)
        if json_out.exists() and not args.force:
            print(f"[{n}/{len(paths)}] {report.report_id}: already summarised, skipped (use --force to redo)")
            continue
        chunks = make_chunks(report.blocks, config.chunking.target_tokens, config.chunking.overlap_tokens)
        print(f"[{n}/{len(paths)}] {report.report_id}: {len(report.blocks)} blocks, {len(chunks)} chunks")
        result = summarize_report(report, chunks, llm, budget, progress=lambda m: print(f"    {m}", flush=True))
        json_path, md_path = write_outputs(result, settings, config.output_dir)
        print(f"    done in {result.stats['seconds']} s, {result.stats['failed_calls']} failed calls -> {md_path}")
        failures += bool(result.overall.error)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
