"""Owner: P1 (agent-domain). Load tables from any .xlsx/.csv and build the Domain config."""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

from ps03.schema import CASE_COLS_RAW, EVENT_COLS, POLICY_COLS, SOP_COLS, Domain, Tables

# Checked in this order; each sheet is assigned to at most one table, each table to one sheet.
SIGNATURES: dict[str, list[str]] = {
    "events": EVENT_COLS,
    "cases": CASE_COLS_RAW,
    "sop": SOP_COLS,
    "policies": POLICY_COLS,
}
DATE_COLS = {"events": ["timestamp"], "cases": ["opened_at"]}


def normalize_column(name: object) -> str:
    """'  Case ID ' -> 'case_id'."""
    return re.sub(r"[\s\-]+", "_", str(name).strip()).lower()


def _read_sheets(path: Path) -> dict[str, pd.DataFrame]:
    suffix = path.suffix.lower()
    if suffix == ".csv":
        return {path.name: pd.read_csv(path)}
    if suffix in (".xlsx", ".xlsm", ".xls"):
        return pd.read_excel(path, sheet_name=None)
    raise ValueError(f"Unsupported file type {path.suffix!r}; expected .xlsx or .csv")


def load_tables(path: str | Path) -> Tables:
    """Find Event_Log / Cases / SOP / Policies in any sheet (or CSV) by column signature."""
    path = Path(path)
    sheets = {
        name: df.rename(columns=normalize_column) for name, df in _read_sheets(path).items()
    }
    found: dict[str, pd.DataFrame] = {}
    found_in: dict[str, str] = {}
    for table, required in SIGNATURES.items():
        for name, df in sheets.items():
            if name in found_in.values() or not set(required) <= set(df.columns):
                continue
            df = df.copy()
            for col in DATE_COLS.get(table, []):
                df[col] = pd.to_datetime(df[col], errors="coerce", format="mixed")
            found[table], found_in[table] = df, name
            break
    if "events" not in found:
        seen = "; ".join(f"{name}: {list(df.columns)}" for name, df in sheets.items())
        best = max(sheets.values(), key=lambda df: len(set(EVENT_COLS) & set(df.columns)),
                   default=pd.DataFrame())
        missing = [c for c in EVENT_COLS if c not in best.columns]
        raise ValueError(
            f"No event log table in {path.name}: missing columns {missing} "
            f"(required {EVENT_COLS}). Sheets seen: {seen}"
        )
    return Tables(
        events=found["events"],
        cases=found.get("cases"),
        sop=found.get("sop"),
        policies=found.get("policies"),
        source=str(path),
        found_in=found_in,
    )


def _domain_name(path: Path) -> str:
    """'PS03_1_Client_Delivery' -> 'client_delivery'."""
    return re.sub(r"^(?:[A-Za-z]*\d+_)+", "", path.stem).lower() or path.stem.lower()


def load_domain(workbook: str | Path) -> Domain:
    """Build a Domain from a public workbook's SOP and Policies tables."""
    workbook = Path(workbook)
    tables = load_tables(workbook)
    if tables.sop is None:
        raise ValueError(f"No SOP table (columns {SOP_COLS}) in {workbook.name}")
    sop = tables.sop.dropna(subset=["route", "activity"]).copy()
    sop["route"] = sop["route"].astype(str).str.strip()
    sop["activity"] = sop["activity"].astype(str).str.strip()
    sop["sequence"] = pd.to_numeric(sop["sequence"], errors="coerce")
    sop = sop.sort_values("sequence", kind="stable")

    is_standard = sop["route"].str.lower() == "standard"
    if not is_standard.any():
        raise ValueError(f"No 'Standard' route in the SOP of {workbook.name}")
    standard = sop.loc[is_standard, "activity"].tolist()
    other_routes = sop.loc[~is_standard, "route"].unique()
    alternative = (
        sop.loc[sop["route"] == other_routes[0], "activity"].tolist() if len(other_routes) else []
    )
    mandatory = set(
        sop.loc[sop["control"].astype(str).str.strip().str.lower() == "mandatory", "activity"]
    )
    policies: dict[str, str] = {}
    if tables.policies is not None:
        pol = tables.policies.dropna(subset=["rule"])
        policies = {str(r).strip(): str(d) for r, d in zip(pol["rule"], pol["description"])}
    return Domain(
        name=_domain_name(workbook),
        standard_route=standard,
        alternative_route=alternative,
        mandatory_controls=mandatory,
        alternative_only=set(alternative) - set(standard),
        final_activity=standard[-1],
        policies=policies,
    )


def detect_domain(tables: Tables, domains: dict[str, Domain]) -> tuple[str, float]:
    """Return (domain name, share of event activities found in that domain's SOP)."""
    if not domains:
        raise ValueError("No domains to choose from")
    seen = set(tables.events["activity"].dropna().astype(str).str.strip())
    shares = {
        name: (len(seen & d.activities) / len(seen) if seen else 0.0)
        for name, d in domains.items()
    }
    best = max(shares, key=shares.get)
    return best, shares[best]
