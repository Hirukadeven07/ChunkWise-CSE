"""Chunk every extracted report and write the chunks to disk.

For each report and strategy, the chunks go to
``<output_dir>/<company folders>/<report>.<strategy>.chunks.jsonl``, one JSON object per line,
mirroring Data Extraction's folders. ``chunks_summary.csv`` in the output folder has one row per
report and strategy, so the strategies can be compared at a glance.
"""

from __future__ import annotations

import csv
import json
import logging
import os
import statistics
from collections import Counter
from pathlib import Path

from cse_chunk.chunk import Chunk, number
from cse_chunk.config import Config
from cse_chunk.filter import drop_boilerplate
from cse_chunk.load import LoadError, ReportFiles, load_blocks
from cse_chunk.strategies import STRATEGY_FUNCTIONS

logger = logging.getLogger(__name__)

SUMMARY_NAME = "chunks_summary.csv"
SUMMARY_COLUMNS = (
    "report_id", "company", "year", "strategy", "status", "chunks",
    "tokens_mean", "tokens_max", "sections", "error",
)


def chunks_path(output_dir: Path, report_id: str, strategy: str) -> Path:
    base = output_dir.joinpath(*report_id.split("/"))
    return base.with_name(f"{base.name}.{strategy}.chunks.jsonl")


def chunk_report(report: ReportFiles, config: Config, strategy: str) -> list[Chunk]:
    blocks = load_blocks(report, config.content, config.sections)
    chunks = STRATEGY_FUNCTIONS[strategy](blocks, config.chunking)
    if config.content.drop_boilerplate and strategy != "whole_document":
        chunks = drop_boilerplate(chunks)
    meta = {"report_id": report.report_id, "company": report.company, "year": report.year, "strategy": strategy}
    return number(chunks, meta)


def write_chunks(path: Path, chunks: list[Chunk]) -> None:
    """Write the JSONL file in one go, so an interrupted run never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as out:
        for chunk in chunks:
            out.write(json.dumps(chunk.to_record(), ensure_ascii=False) + "\n")
    os.replace(tmp, path)


def read_chunks(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as lines:
        return [json.loads(line) for line in lines if line.strip()]


def run_chunking(config: Config, reports: list[ReportFiles], strategies: list[str], force: bool = False) -> Counter:
    """Chunk each report with each strategy, unless its chunks already exist (or force is set).
    A report that fails is logged and recorded, and the run moves on."""
    config.output_dir.mkdir(parents=True, exist_ok=True)
    summary = _read_summary(config.output_dir / SUMMARY_NAME)
    counts: Counter = Counter()
    total = len(reports)
    for n, report in enumerate(reports, 1):
        for strategy in strategies:
            path = chunks_path(config.output_dir, report.report_id, strategy)
            label = f"[{n}/{total}] {report.report_id} ({strategy})"
            if path.is_file() and not force:
                counts["skipped"] += 1
                continue
            try:
                chunks = chunk_report(report, config, strategy)
            except (LoadError, OSError) as exc:
                logger.error("%s: %s", label, exc)
                summary[(report.report_id, strategy)] = _row(report, strategy, "error", [], len(config.sections), str(exc))
                counts["error"] += 1
                continue
            write_chunks(path, chunks)
            status = "done" if chunks else "no_chunks"
            summary[(report.report_id, strategy)] = _row(report, strategy, status, chunks, len(config.sections))
            counts[status] += 1
            logger.info("%s: %d chunks", label, len(chunks))
    _write_summary(config.output_dir / SUMMARY_NAME, summary)
    return counts


def _row(report: ReportFiles, strategy: str, status: str, chunks: list[Chunk], wanted: int, error: str = "") -> dict:
    tokens = [c.tokens for c in chunks]
    found = {c.section for c in chunks if c.section}
    if strategy == "whole_document" and chunks:
        found = {"(all)"}
    return {
        "report_id": report.report_id,
        "company": report.company,
        "year": report.year or "",
        "strategy": strategy,
        "status": status,
        "chunks": len(chunks),
        "tokens_mean": round(statistics.mean(tokens)) if tokens else 0,
        "tokens_max": max(tokens) if tokens else 0,
        "sections": "all" if found == {"(all)"} else f"{len(found)}/{wanted}",
        "error": error,
    }


def _read_summary(path: Path) -> dict[tuple[str, str], dict]:
    """Rows from earlier runs, so a run limited with --only keeps the other reports' rows."""
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8", newline="") as f:
        return {(row["report_id"], row["strategy"]): row for row in csv.DictReader(f)}


def _write_summary(path: Path, rows: dict[tuple[str, str], dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=SUMMARY_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for key in sorted(rows):
            writer.writerow(rows[key])
