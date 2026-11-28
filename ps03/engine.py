"""Owner: P2 (agent-engine). Sole owner of the instances and cases tables (P1, P2 policies)."""
from __future__ import annotations

import pandas as pd

from ps03.schema import Domain, Finding, Tables


def instances(tables: Tables, domain: Domain) -> tuple[pd.DataFrame, list[Finding]]:
    """One row per activity instance, columns schema.INSTANCE_COLS."""
    raise NotImplementedError


def cases(inst: pd.DataFrame, tables: Tables, domain: Domain) -> tuple[pd.DataFrame, list[Finding]]:
    """One row per case, columns schema.CASE_COLS."""
    raise NotImplementedError
