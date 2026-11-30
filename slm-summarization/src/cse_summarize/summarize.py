"""Map-reduce summarisation: chunk summaries -> section summaries -> one report summary.

Map:    every chunk gets its own short summary (each call sees only ~700 tokens of report).
Reduce: the chunk summaries of a section are combined into a section summary, then the
        section summaries into the overall report summary.

A small model cannot read a 100-page report at once, but it can read one chunk at a time,
and summaries are much shorter than the text they came from, so they fit when combined.
"""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from typing import Callable

from cse_summarize import prompts
from cse_summarize.chunker import Chunk, count_tokens
from cse_summarize.llm import LLM
from cse_summarize.loader import Report

# Room kept for the prompt's own instructions when deciding how many summaries fit in one call.
PROMPT_OVERHEAD_TOKENS = 600


@dataclass
class Summary:
    """One summary written by the model, or the reason it could not be written."""

    summary: str
    pages: list[int]
    start_page: int | None
    end_page: int | None
    error: str | None = None
    seconds: float = 0.0


@dataclass
class ChunkSummary(Summary):
    chunk_id: str = ""
    tokens: int = 0
    headings: list[str] = field(default_factory=list)


@dataclass
class SectionSummary(Summary):
    name: str = ""
    chunks: list[ChunkSummary] = field(default_factory=list)


@dataclass
class ReportSummary:
    report_id: str
    company: str
    year: int | None
    model: str
    overall: Summary
    sections: list[SectionSummary]
    stats: dict


def summarize_report(
    report: Report,
    chunks: list[Chunk],
    llm: LLM,
    input_budget_tokens: int,
    progress: Callable[[str], None] = lambda message: None,
) -> ReportSummary:
    """Summarise one report. A failed call is recorded and the run carries on."""
    start = time.monotonic()
    calls = {"made": 0, "failed": 0}

    def ask(prompt: str, allowed_pages: set[int], start_page, end_page) -> Summary:
        answer = llm.ask_json(prompt, prompts.SUMMARY_SCHEMA)
        calls["made"] += 1
        text = answer.data.get("summary") if answer.data else None
        if not isinstance(text, str) or not text.strip():
            calls["failed"] += 1
            return Summary("", [], start_page, end_page, answer.error or "reply has no summary", answer.seconds)
        return Summary(text.strip(), _clean_pages(answer.data.get("pages"), allowed_pages), start_page, end_page, None, answer.seconds)

    # ---- Map: one summary per chunk.
    sections: list[SectionSummary] = []
    for i, chunk in enumerate(chunks, 1):
        progress(f"chunk {i}/{len(chunks)} ({chunk.section}, {_pages_label(chunk.start_page, chunk.end_page)})")
        pages = _page_range(chunk.start_page, chunk.end_page)
        prompt = prompts.chunk_prompt(
            report.company, report.year, chunk.section, _pages_label(chunk.start_page, chunk.end_page), chunk.text
        )
        result = ask(prompt, pages, chunk.start_page, chunk.end_page)
        chunk_summary = ChunkSummary(**asdict(result), chunk_id=chunk.chunk_id, tokens=chunk.tokens, headings=chunk.headings)
        # Chunks of one section are next to each other (the chunker never mixes sections),
        # but a section name can come back later in the report, so match on the last one only.
        if not sections or sections[-1].name != chunk.section:
            sections.append(SectionSummary("", [], None, None, name=chunk.section))
        sections[-1].chunks.append(chunk_summary)

    # ---- Reduce 1: chunk summaries -> one summary per section.
    for i, section in enumerate(sections, 1):
        progress(f"section {i}/{len(sections)} ({section.name})")
        parts = [c for c in section.chunks if not c.error]
        section.start_page = _min_page(c.start_page for c in section.chunks)
        section.end_page = _max_page(c.end_page for c in section.chunks)
        if not parts:
            section.error = "every chunk summary in this section failed"
            continue
        if len(parts) == 1:
            # Nothing to combine: reuse the chunk summary and save a model call.
            only = parts[0]
            section.summary, section.pages, section.error = only.summary, only.pages, None
            continue
        combined = _reduce(
            parts,
            lambda text: prompts.section_prompt(report.company, report.year, section.name, text),
            ask,
            input_budget_tokens,
        )
        section.summary, section.pages, section.error, section.seconds = (
            combined.summary, combined.pages, combined.error, combined.seconds,
        )

    # ---- Reduce 2: section summaries -> the overall report summary.
    progress("overall summary")
    done = [s for s in sections if not s.error]
    start_page = _min_page(s.start_page for s in sections)
    end_page = _max_page(s.end_page for s in sections)
    if done:
        overall = _reduce(
            done, lambda text: prompts.report_prompt(report.company, report.year, text), ask, input_budget_tokens, label_by_name=True
        )
    else:
        overall = Summary("", [], start_page, end_page, "every section summary failed")
    overall.start_page, overall.end_page = start_page, end_page

    stats = {
        "blocks": len(report.blocks),
        "chunks": len(chunks),
        "sections": len(sections),
        "model_calls": calls["made"],
        "failed_calls": calls["failed"],
        "seconds": round(time.monotonic() - start, 1),
        "used_sections_file": report.used_sections_file,
    }
    return ReportSummary(report.report_id, report.company, report.year, llm.model, overall, sections, stats)


def _reduce(parts: list[Summary], make_prompt, ask, budget: int, label_by_name: bool = False) -> Summary:
    """Combine summaries into one. If they do not all fit in one call, combine them in groups
    first and then combine the group results (the same idea, one level deeper)."""
    lines = [_as_line(p, label_by_name) for p in parts]
    room = max(200, budget - PROMPT_OVERHEAD_TOKENS)
    groups, current = [], []
    for part, line in zip(parts, lines):
        if current and count_tokens("\n".join(l for _, l in current) + "\n" + line) > room:
            groups.append(current)
            current = []
        current.append((part, line))
    groups.append(current)
    if len(groups) > 1 and all(len(g) == 1 for g in groups):
        # No two summaries fit together (only with a very small context window): send them all
        # at once rather than loop forever. Ollama then keeps the end of the prompt.
        groups = [[pair for g in groups for pair in g]]

    allowed = set().union(*(set(p.pages) | _page_range(p.start_page, p.end_page) for p in parts))
    start_page = _min_page(p.start_page for p in parts)
    end_page = _max_page(p.end_page for p in parts)
    if len(groups) == 1:
        return ask(make_prompt("\n".join(line for _, line in groups[0])), allowed, start_page, end_page)
    partials = [_reduce([p for p, _ in group], make_prompt, ask, budget, label_by_name) for group in groups]
    good = [p for p in partials if not p.error]
    if not good:
        return Summary("", [], start_page, end_page, "every partial summary failed")
    return _reduce(good, make_prompt, ask, budget, label_by_name) if len(good) > 1 else good[0]


def _as_line(part: Summary, by_name: bool) -> str:
    where = _pages_label(part.start_page, part.end_page)
    name = getattr(part, "name", "") if by_name else ""
    label = f"{name} ({where})" if name else f"({where})"
    return f"- {label}: {part.summary}"


def _clean_pages(pages, allowed: set[int]) -> list[int]:
    """Keep only page numbers that really belong to the text summarised.

    A small model sometimes invents page numbers; a page outside the source text cannot be
    right, so it is dropped rather than shown to a reader as a reference.
    """
    if not isinstance(pages, list):
        return []
    found = {int(p) for p in pages if isinstance(p, (int, float)) and not isinstance(p, bool)}
    return sorted(found & allowed) if allowed else []


def _page_range(start: int | None, end: int | None) -> set[int]:
    return set(range(start, end + 1)) if start and end else set()


def _pages_label(start: int | None, end: int | None) -> str:
    if not start:
        return "page unknown"
    return f"p. {start}" if start == end or not end else f"pp. {start}-{end}"


def _min_page(pages) -> int | None:
    pages = [p for p in pages if p]
    return min(pages) if pages else None


def _max_page(pages) -> int | None:
    pages = [p for p in pages if p]
    return max(pages) if pages else None
