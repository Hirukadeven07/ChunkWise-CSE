"""Command line: cse-chunk <command> --config configs/default.yaml

For now there is one command, `config`, which loads the config and prints the settings
the run would use. The `run` command is added with the chunking pipeline.
"""

from __future__ import annotations

import argparse
import sys

from cse_chunk.config import ConfigError, load_config
from cse_chunk.sections import SECTION_KEYS


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cse-chunk", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    show = sub.add_parser("config", help="check the config and print the settings")
    show.add_argument("--config", default="configs/default.yaml", help="path to the YAML config")
    args = parser.parse_args(argv)

    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"Config error: {exc}", file=sys.stderr)
        return 2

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
    return 0


if __name__ == "__main__":
    sys.exit(main())
