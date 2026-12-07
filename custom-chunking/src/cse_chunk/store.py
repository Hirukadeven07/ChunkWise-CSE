"""Load the chunk files into MongoDB, one document per chunk.

Each document is the chunk record from the JSONL file, with the chunk id as ``_id``. Storing a
report again replaces its chunks for that strategy (delete, then insert), so re-running after a
change to the chunking never leaves old chunks behind or adds duplicates.

Indexes:

- ``report_id, strategy, index`` (unique): a report's chunks in order
- ``company, year, strategy, section``: what the summariser and the back-end ask for, such as
  "the chairman's message chunks of Nations Trust Bank for 2024"
"""

from __future__ import annotations

import os
from collections import Counter
from pathlib import Path, PurePosixPath

from cse_chunk.config import MongoSettings
from cse_chunk.runner import read_chunks

SUFFIX = ".chunks.jsonl"


class StoreError(RuntimeError):
    """MongoDB cannot be reached or is not set up."""


def connect(settings: MongoSettings, client=None):
    """The chunks collection, with its indexes. Pass a client to use one already open."""
    if client is None:
        uri = os.environ.get(settings.uri_env, "").strip()
        if not uri:
            raise StoreError(
                f"set the {settings.uri_env} environment variable to your MongoDB connection string, "
                "for example mongodb://localhost:27017"
            )
        try:
            import pymongo
        except ImportError as exc:
            raise StoreError('pymongo is not installed: pip install -e ".[mongo]"') from exc
        client = pymongo.MongoClient(uri, serverSelectionTimeoutMS=10_000)
    collection = client[settings.database][settings.collection]
    ensure_indexes(collection)
    return collection


def ensure_indexes(collection) -> None:
    collection.create_index(
        [("report_id", 1), ("strategy", 1), ("index", 1)], unique=True, name="report_strategy_index"
    )
    collection.create_index(
        [("company", 1), ("year", 1), ("strategy", 1), ("section", 1)], name="company_year_strategy_section"
    )


def store_report(collection, report_id: str, strategy: str, records: list[dict]) -> int:
    """Replace one report's chunks for one strategy. Returns how many were stored."""
    collection.delete_many({"report_id": report_id, "strategy": strategy})
    if records:
        collection.insert_many(records, ordered=True)
    return len(records)


def chunk_files(output_dir: Path, strategies: list[str]) -> list[tuple[str, str, Path]]:
    """(report_id, strategy, path) of every chunk file in output_dir for the given strategies."""
    found = []
    for path in output_dir.rglob(f"*{SUFFIX}"):
        stem = path.name[: -len(SUFFIX)]
        report_name, _, strategy = stem.rpartition(".")
        if strategy not in strategies or not report_name:
            continue
        rel = PurePosixPath(*path.relative_to(output_dir).parts[:-1], report_name)
        found.append((str(rel), strategy, path))
    return sorted(found)


def store_all(collection, output_dir: Path, strategies: list[str], only: list[str] | None = None) -> Counter:
    """Store every chunk file in output_dir. Returns the number of reports and chunks stored."""
    counts: Counter = Counter()
    files = chunk_files(output_dir, strategies)
    if only:
        words = [word.lower() for word in only]
        files = [f for f in files if any(word in f[0].lower() for word in words)]
    for report_id, strategy, path in files:
        counts["chunks"] += store_report(collection, report_id, strategy, read_chunks(path))
        counts["reports"] += 1
    return counts

