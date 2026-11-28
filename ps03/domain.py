"""Owner: P1 (agent-domain). Load tables from any .xlsx/.csv and build the Domain config."""
from __future__ import annotations

from pathlib import Path

from ps03.schema import Domain, Tables


def load_tables(path: str | Path) -> Tables:
    """Find Event_Log / Cases / SOP / Policies in any sheet (or CSV) by column signature."""
    raise NotImplementedError


def load_domain(workbook: str | Path) -> Domain:
    """Build a Domain from a public workbook's SOP and Policies tables."""
    raise NotImplementedError


def detect_domain(tables: Tables, domains: dict[str, Domain]) -> tuple[str, float]:
    """Return (domain name, share of event activities found in that domain's SOP)."""
    raise NotImplementedError
