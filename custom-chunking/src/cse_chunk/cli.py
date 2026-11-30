"""Command line: cse-chunk <command> --config configs/default.yaml

  config   check the config and print the settings a run would use
  run      chunk every extracted report and write <report>.<strategy>.chunks.jsonl
  store    load the chunk files into MongoDB (connection string from $MONGODB_URI)
"""

from __future__ import annotations

import argparse
import logging
import sys

from cse_chunk.config import STRATEGIES, Config, ConfigError, load_config
from cse_chunk.load import find_reports, select
from cse_chunk.runner import run_chunking
from cse_chunk.sections import SECTION_KEYS


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cse-chunk", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    show = sub.add_parser("config", help="check the config and print the settings")
    _common(show)

    run = sub.add_parser("run", help="chunk the extracted reports")
    _common(run)
    _strategy(run)
    run.add_argument("--only", nargs="+", metavar="WORD", help="only reports whose path contains one of these words")
    run.add_argument("--limit", type=int, help="stop after this many reports")
    run.add_argument("--force", action="store_true", help="redo reports that are already chunked")

    store = sub.add_parser("store", help="load the chunk files into MongoDB")
    _common(store)
    _strategy(store)
    store.add_argument("--only", nargs="+", metavar="WORD", help="only reports whose path contains one of these words")

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"Config error: {exc}", file=sys.stderr)
        return 2

    if args.command == "config":
        _print_config(config)
        return 0
    if args.command == "store":
        return _store(config, args)
    return _run(config, args)


def _common(command: argparse.ArgumentParser) -> None:
    command.add_argument("--config", default="configs/default.yaml", help="path to the YAML config")


def _strategy(command: argparse.ArgumentParser) -> None:
    command.add_argument("--strategy", choices=[*STRATEGIES, "all"],
                         help="the config's strategy by default; 'all' runs every strategy")


def _strategies(config: Config, choice: str | None) -> list[str]:
    if choice == "all":
        return list(STRATEGIES)
    return [choice or config.strategy]


def _run(config: Config, args) -> int:
    try:
        reports = select(find_reports(config.input_dir), args.only)
    except FileNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    if args.limit:
        reports = reports[: args.limit]
    if not reports:
        print(f"No extracted reports (<report>.json with <report>.sections.json) in {config.input_dir}")
        return 0
    counts = run_chunking(config, reports, _strategies(config, args.strategy), force=args.force)
    print(", ".join(f"{n} {status}" for status, n in sorted(counts.items())) or "nothing to do")
    print(f"Chunks in {config.output_dir}")
    return 1 if counts.get("error") else 0


def _store(config: Config, args, client=None) -> int:
    from cse_chunk.store import StoreError, connect, store_all

    if not config.output_dir.is_dir():
        print(f"Error: no chunks yet in {config.output_dir}; run `cse-chunk run` first", file=sys.stderr)
        return 2
    try:
        collection = connect(config.mongodb, client)
        counts = store_all(collection, config.output_dir, _strategies(config, args.strategy), args.only)
    except StoreError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # pymongo's errors: server not reachable, authentication failed, ...
        print(f"MongoDB error: {exc}", file=sys.stderr)
        return 1
    where = f"{config.mongodb.database}.{config.mongodb.collection}"
    print(f"Stored {counts['chunks']} chunks from {counts['reports']} chunk files in {where}")
    return 0


def _print_config(config: Config) -> None:
    c = config.chunking
    content = config.content
    kept = [name for name, on in (("tables", content.include_tables), ("picture text", content.include_picture_text)) if on]
    print(f"input_dir:  {config.input_dir}")
    print(f"output_dir: {config.output_dir}")
    print(f"strategy:   {config.strategy}")
    all_sections = len(config.sections) == len(SECTION_KEYS)
    print(f"sections:   {'all 11' if all_sections else ', '.join(config.sections)}")
    print(f"chunks:     ~{c.target_tokens} tokens ({c.min_tokens}-{c.max_tokens}), {c.overlap_tokens} overlap")
    print(f"content:    text{''.join(', ' + name for name in kept)}"
          f"{', without page headers and footers' if content.skip_page_furniture else ''}"
          f"{', boilerplate dropped' if content.drop_boilerplate else ''}")
    print(f"mongodb:    {config.mongodb.database}.{config.mongodb.collection}, URI from ${config.mongodb.uri_env}")


if __name__ == "__main__":
    sys.exit(main())
