"""The key sections Data Extraction finds in each report, as written to <report>.sections.json."""

from __future__ import annotations

# Key and readable name of each section, in the order Data Extraction lists them.
SECTION_NAMES: dict[str, str] = {
    "chairman_message": "Chairman's message",
    "ceo_review": "CEO / Managing Director's review",
    "management_discussion": "Management discussion and analysis",
    "risk_management": "Risk management",
    "corporate_governance": "Corporate governance",
    "auditor_report": "Independent auditor's report",
    "profit_or_loss": "Statement of profit or loss",
    "financial_position": "Statement of financial position",
    "cash_flows": "Statement of cash flows",
    "changes_in_equity": "Statement of changes in equity",
    "notes": "Notes to the financial statements",
}

SECTION_KEYS: tuple[str, ...] = tuple(SECTION_NAMES)
