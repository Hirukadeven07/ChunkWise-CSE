"""Write <report>.summary.json (everything, for code and for the number check) and
<report>.summary.md (the same summaries, for people to read)."""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from cse_summarize.summarize import ReportSummary, Summary


def output_paths(report_id: str, output_dir: Path) -> tuple[Path, Path]:
    """<output_dir>/<LETTER>/<COMPANY>/<file>.summary.json and .summary.md, mirroring the input."""
    base = output_dir / report_id
    return base.with_name(base.name + ".summary.json"), base.with_name(base.name + ".summary.md")


def write_outputs(result: ReportSummary, settings: dict, output_dir: Path) -> tuple[Path, Path]:
    json_path, md_path = output_paths(result.report_id, output_dir)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "report_id": result.report_id,
        "company": result.company,
        "year": result.year,
        "model": result.model,
        "settings": settings,
        "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "stats": result.stats,
        "overall": asdict(result.overall),
        "sections": [asdict(s) for s in result.sections],
    }
    json_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(to_markdown(result), encoding="utf-8")
    return json_path, md_path


def to_markdown(result: ReportSummary) -> str:
    stats = result.stats
    lines = [
        f"# {result.company} ({result.year or 'year unknown'}): summary",
        "",
        f"Model `{result.model}`, {stats['chunks']} chunks, {stats['model_calls']} model calls "
        f"({stats['failed_calls']} failed), {stats['seconds']} s.",
        "",
        "## Overall summary",
        "",
        _text(result.overall),
        "",
        "## Sections",
    ]
    for section in result.sections:
        lines += ["", f"### {section.name} ({_where(section)})", "", _text(section)]
    return "\n".join(lines) + "\n"


def _text(summary: Summary) -> str:
    if summary.error:
        return f"*Not summarised: {summary.error}*"
    cited = f" (pages {', '.join(map(str, summary.pages))})" if summary.pages else ""
    return summary.summary + cited


def _where(summary: Summary) -> str:
    if not summary.start_page:
        return "page unknown"
    if summary.start_page == summary.end_page:
        return f"p. {summary.start_page}"
    return f"pp. {summary.start_page}-{summary.end_page}"
