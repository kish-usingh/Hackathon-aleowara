"""Owner: P3 (agent-assess). Labels, harm classes, savings and the evidence ledger."""
from __future__ import annotations

import pandas as pd

from ps03.schema import Domain, Finding


def label_cases(case_df: pd.DataFrame, inst: pd.DataFrame, domain: Domain) -> tuple[pd.DataFrame, list[Finding]]:
    """Return case_df plus schema.LABEL_COLS."""
    raise NotImplementedError


def savings(labeled: pd.DataFrame, inst: pd.DataFrame, domain: Domain) -> tuple[pd.DataFrame, list[Finding]]:
    """Minutes lost per issue type, fast-path comparison and projection."""
    raise NotImplementedError


def ledger(*finding_lists: list[Finding]) -> pd.DataFrame:
    """All findings as one table, evidence first."""
    raise NotImplementedError
