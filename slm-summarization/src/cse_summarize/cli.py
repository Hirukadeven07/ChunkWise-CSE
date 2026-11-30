"""Command line: cse-summarize <command> --config configs/default.yaml

For now there is one command, `config`, which loads the config and prints the settings
the run would use. The `run` command is added with the summarisation pipeline.
"""

from __future__ import annotations

import argparse
import sys

from cse_summarize.config import ConfigError, load_config


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cse-summarize", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    show = sub.add_parser("config", help="check the config and print the settings")
    show.add_argument("--config", default="configs/default.yaml", help="path to the YAML config")
    args = parser.parse_args(argv)

    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"Config error: {exc}", file=sys.stderr)
        return 2

    print(f"input_dir:  {config.input_dir}")
    print(f"output_dir: {config.output_dir}")
    print(f"model:      {config.ollama.model} at {config.ollama.host}")
    print(f"chunks:     ~{config.chunking.target_tokens} tokens, {config.chunking.overlap_tokens} overlap")
    print(f"temperature {config.generation.temperature}, up to {config.generation.max_retries} retries")
    return 0


if __name__ == "__main__":
    sys.exit(main())
