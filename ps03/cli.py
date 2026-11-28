"""Owner: P4 (agent-app). One pipeline used by both the CLI and the Streamlit app."""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from ps03 import assess, domain as domain_mod, engine
from ps03.schema import Domain, Finding, Tables

KNOWN_SHARE_MIN = 0.8
SCORE_COLS = [
    "case_id", "path", "elapsed_minutes", "longest_wait_activity", "longest_wait_minutes",
    "labels", "harm_class", "flags", "evidence_event_ids",
]


class LoadError(Exception):
    """The input file or domain workbook could not be read."""


@dataclass
class RunResult:
    tables: Tables
    domain: Domain
    instances: pd.DataFrame
    cases: pd.DataFrame            # engine.cases + assess.LABEL_COLS
    savings: pd.DataFrame
    ledger: pd.DataFrame
    findings: list[Finding] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def run(input_path, domain_workbook) -> RunResult:
    """Load -> engine -> assess. Returns a result object with every table and the ledger."""
    warnings: list[str] = []
    try:
        tables = domain_mod.load_tables(input_path)
    except (OSError, ValueError, KeyError) as exc:
        raise LoadError(f"Could not load {Path(str(input_path)).name}: {exc}") from exc
    try:
        dom = domain_mod.load_domain(domain_workbook)
    except (OSError, ValueError, KeyError) as exc:
        raise LoadError(f"Could not load domain workbook {Path(str(domain_workbook)).name}: {exc}") from exc

    if tables.sop is not None and Path(str(input_path)).resolve() != Path(str(domain_workbook)).resolve():
        try:
            own = domain_mod.load_domain(input_path)
            own.policies = own.policies or dom.policies
            dom = own
            warnings.append(f"Using the SOP found in the input file ({tables.found_in.get('sop', '?')}).")
        except (OSError, ValueError, KeyError) as exc:
            warnings.append(f"Input has an SOP table that could not be used ({exc}); "
                            f"using {dom.name} instead.")

    _, share = domain_mod.detect_domain(tables, {dom.name: dom})
    if share < KNOWN_SHARE_MIN:
        warnings.append(f"Only {share:.0%} of the input's activities are in the {dom.name} SOP; "
                        "is this the right domain?")
    if tables.cases is None:
        warnings.append("No Cases table found: opened_at falls back to each case's first Start.")

    inst, f_inst = engine.instances(tables, dom)
    case_df, f_cases = engine.cases(inst, tables, dom)
    labeled, f_labels = assess.label_cases(case_df, inst, dom)
    sav, f_sav = assess.savings(labeled, inst, dom)
    findings = [*f_inst, *f_cases, *f_labels, *f_sav]
    led = assess.ledger(f_inst, f_cases, f_labels, f_sav)
    return RunResult(tables=tables, domain=dom, instances=inst, cases=labeled, savings=sav,
                     ledger=led, findings=findings, warnings=warnings)


def _join(value) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple, set)):
        items = sorted(value) if isinstance(value, set) else value
        return "; ".join(str(v) for v in items)
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass
    return str(value)


def score_table(result: RunResult) -> pd.DataFrame:
    """The per-case export: schema case columns plus labels, harm class, flags and evidence."""
    df = result.cases.copy()
    for col in SCORE_COLS:
        if col not in df.columns:
            df[col] = ""
    out = df[SCORE_COLS].copy()
    for col in ("labels", "flags", "evidence_event_ids"):
        out[col] = out[col].map(_join)
    return out.reset_index(drop=True)


def _flagged(scored: pd.DataFrame) -> int:
    conforming = scored["harm_class"].astype(str).isin(["conforming", "beneficial", ""])
    return int((~conforming | (scored["flags"] != "")).sum())


def main(argv: list[str] | None = None) -> int:
    """`python -m ps03 score <file> --domain <workbook> [--out scored.csv]`."""
    parser = argparse.ArgumentParser(prog="python -m ps03", description="PS-03 process engine")
    sub = parser.add_subparsers(dest="command", required=True)
    sc = sub.add_parser("score", help="score every case in an event log file")
    sc.add_argument("file", help="input .xlsx or .csv with an event log table")
    sc.add_argument("--domain", required=True, help="domain workbook with SOP and Policies")
    sc.add_argument("--out", help="output CSV (default: <input stem>_scored.csv next to input)")
    args = parser.parse_args(argv)

    src = Path(args.file)
    out = Path(args.out) if args.out else src.with_name(f"{src.stem}_scored.csv")
    try:
        result = run(src, args.domain)
    except LoadError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # never a traceback on stage
        print(f"error: scoring failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    scored = score_table(result)
    try:
        scored.to_csv(out, index=False)
    except OSError as exc:
        print(f"error: could not write {out}: {exc}", file=sys.stderr)
        return 2
    print(f"{len(scored)} cases scored, {_flagged(scored)} flagged, "
          f"{len(result.warnings)} warnings -> {out}")
    for w in result.warnings:
        print(f"warning: {w}")
    return 0
