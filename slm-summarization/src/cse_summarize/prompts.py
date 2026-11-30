"""Every prompt the model sees, in one place, so they are easy to read, show and change.

All three prompts follow the same rules: use only the text given, copy numbers exactly with
their units, never work out new numbers, and answer as JSON {"summary": ..., "pages": [...]}.
"""

# The shape every answer must have. Ollama passes this to the model as a JSON schema, so the
# reply can be parsed by code instead of searched for in free text.
SUMMARY_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "pages": {"type": "array", "items": {"type": "integer"}},
    },
    "required": ["summary", "pages"],
}

RULES = """Rules:
- Use only the information in the text below. Do not add outside knowledge.
- Copy every number exactly as written, with its unit and year (for example "Rs. 1,234 Mn in 2022").
- Never calculate, round or estimate numbers that are not in the text.
- If the text has nothing important (for example a table of contents or legal boilerplate), say so in one sentence.
- Answer only with JSON: {"summary": "...", "pages": [page numbers the summary is based on]}."""

CHUNK_PROMPT = """You are summarising part of the annual report of {company} ({year}), a company listed on the Colombo Stock Exchange.

Section: {section}
Pages: {pages}

Write a short summary (2 to 5 sentences) of the key points in this text: results, financial figures, events, plans and risks.

{rules}

Text:
\"\"\"
{text}
\"\"\""""

SECTION_PROMPT = """You are summarising the "{section}" section of the annual report of {company} ({year}).

Below are summaries of consecutive parts of this section, each with its pages. Combine them into one summary of the section (4 to 8 sentences). Keep the most important points and figures, and remove repetition.

{rules}

Part summaries:
{summaries}"""

REPORT_PROMPT = """You are writing the overall summary of the annual report of {company} ({year}), a company listed on the Colombo Stock Exchange.

Below are summaries of the report's sections, each with its pages. Write one summary of the whole report (6 to 10 sentences) for an investor: financial performance with the key figures, main events, strategy and outlook, and the main risks.

{rules}

Section summaries:
{summaries}"""


def chunk_prompt(company: str, year, section: str, pages: str, text: str) -> str:
    return CHUNK_PROMPT.format(company=company, year=year or "year unknown", section=section, pages=pages, text=text, rules=RULES)


def section_prompt(company: str, year, section: str, summaries: str) -> str:
    return SECTION_PROMPT.format(company=company, year=year or "year unknown", section=section, summaries=summaries, rules=RULES)


def report_prompt(company: str, year, summaries: str) -> str:
    return REPORT_PROMPT.format(company=company, year=year or "year unknown", summaries=summaries, rules=RULES)
