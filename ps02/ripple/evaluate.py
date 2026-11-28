"""Benchmark harness. The ORACLE is a second, independent implementation of rules R1-R5 written
straight from the Rules sheet (fixed-point set iteration over the raw edge list, no shared code with
propagate.py / intake.py). It stands in for the jury key, which we do not have."""
from __future__ import annotations

from dataclasses import dataclass

from .model import Dataset


def f1(pred: set, truth: set) -> tuple[float, float, float]:
    """Precision, recall, F1. Both-empty counts as correct (book p.16)."""
    if not pred and not truth:
        return 1.0, 1.0, 1.0
    tp = len(pred & truth)
    p = tp / len(pred) if pred else 0.0
    r = tp / len(truth) if truth else 0.0
    return p, r, (2 * p * r / (p + r) if p + r else 0.0)


def oracle(ds: Dataset, decisions) -> dict[str, tuple[set, set]]:
    edges = [(pre, dep) for pre, deps in ds.successors.items() for dep in deps]
    scope_of: dict[str, tuple[set, set]] = {}
    state: dict[str, str] = {}
    key: dict[str, tuple[set, set]] = {}

    def scope(root):
        reach = {root}
        changed = True
        while changed:
            changed = False
            for a, b in edges:
                if a in reach and b not in reach:
                    reach.add(b)
                    changed = True
        owners = {ds.work_items[w].owner_id for w in reach if ds.work_items[w].is_open}
        return reach, owners

    for d in decisions:
        is_rev = bool(d.reverses_id) or (d.decision_type or "").lower() == "reverse"
        if d.status != "approved":
            key[d.decision_id] = (set(), set())
            state.setdefault(d.decision_id, "draft")
            continue
        if is_rev:
            t = d.reverses_id
            if state.get(t) == "approved":
                key[d.decision_id] = scope_of[t]
                state[t] = "reversed"
            else:
                key[d.decision_id] = (set(), set())
            state[d.decision_id] = "reversal"
            continue
        scope_of[d.decision_id] = scope(d.root_work_id)
        state[d.decision_id] = "approved"
        key[d.decision_id] = scope_of[d.decision_id]
    return key


@dataclass
class Row:
    decision_id: str
    status: str
    kind: str
    wi_p: float
    wi_r: float
    wi_f1: float
    rc_p: float
    rc_r: float
    rc_f1: float
    missed_wi: list
    extra_wi: list
    missed_rc: list
    extra_rc: list


def benchmark(ds: Dataset, decisions, outcomes) -> tuple[list[Row], dict]:
    key = oracle(ds, decisions)
    by = {o.decision_id: o for o in outcomes}
    rows = []
    for d in decisions:
        k_wi, k_rc = key[d.decision_id]
        o = by[d.decision_id]
        p_wi, p_rc = set(o.work_ids), set(o.recipient_ids)
        a = f1(p_wi, k_wi)
        b = f1(p_rc, k_rc)
        kind = "reversal" if (d.reverses_id or (d.decision_type or "").lower() == "reverse") else "decision"
        rows.append(Row(d.decision_id, d.status, kind, *a, *b, sorted(k_wi - p_wi), sorted(p_wi - k_wi),
                        sorted(k_rc - p_rc), sorted(p_rc - k_rc)))
    n = len(rows) or 1
    summary = {
        "decisions": len(rows),
        "mean_wi_f1": sum(r.wi_f1 for r in rows) / n,
        "mean_recipient_f1": sum(r.rc_f1 for r in rows) / n,
        "exact_matches": sum(1 for r in rows if r.wi_f1 == 1.0 and r.rc_f1 == 1.0),
    }
    return rows, summary


# ---------------------------------------------------------------- compare with a key file (the jury's, or our own for practice)
import csv as _csv
import json as _json
import re as _re
from pathlib import Path as _Path

_WI = ("work_item_ids", "work_items", "work_ids", "affected_work_items", "affected_work", "impact", "impacted_work_items")
_RC = ("recipient_ids", "recipients", "people", "notified", "affected_people", "notify")


def _split(v) -> set:
    if v is None:
        return set()
    if isinstance(v, (list, tuple, set)):
        return {str(x).strip() for x in v if str(x).strip()}
    return {t for t in _re.split(r"[;,|\s]+", str(v)) if t}


def read_key(path) -> dict[str, tuple[set, set]]:
    """Read a key as {decision_id: (work_item_set, recipient_set)} from .csv / .xlsx / .json. Header names are matched loosely."""
    from .model import canon_header, canon_row
    p = _Path(path)
    suffix = p.suffix.lower()
    if suffix == ".json":
        data = _json.loads(p.read_text(encoding="utf-8"))
        rows = data if isinstance(data, list) else data.get("decisions", data.get("key", []))
    elif suffix in (".xlsx", ".xlsm"):
        import openpyxl
        wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
        raw = list(wb[wb.sheetnames[0]].iter_rows(values_only=True))
        wb.close()
        head = [str(h) for h in raw[0]]
        rows = [dict(zip(head, r)) for r in raw[1:]]
    else:
        with p.open(newline="", encoding="utf-8-sig") as fh:
            rows = list(_csv.DictReader(fh))
    key = {}
    for r in rows:
        c = canon_row(r)
        did = str(c.get("decision_id", "")).strip()
        if not did:
            continue
        wi = next((c[k] for k in _WI if k in c), None)
        rc = next((c[k] for k in _RC if k in c), None)
        key[did] = (_split(wi), _split(rc))
    if not key:
        raise ValueError("no decision rows found in the key file (needs decision_id plus work item and recipient columns)")
    return key


def score_against_key(outcomes, key: dict) -> tuple[list[dict], dict]:
    """Precision / recall / F1 per decision (both-empty is correct), plus means. Decisions missing from the key are reported, not scored."""
    rows = []
    for o in outcomes:
        if o.decision_id not in key:
            rows.append({"decision_id": o.decision_id, "in_key": False})
            continue
        k_wi, k_rc = key[o.decision_id]
        a, b = f1(set(o.work_ids), k_wi), f1(set(o.recipient_ids), k_rc)
        rows.append({"decision_id": o.decision_id, "in_key": True, "wi_precision": a[0], "wi_recall": a[1], "wi_f1": a[2],
                     "rc_precision": b[0], "rc_recall": b[1], "rc_f1": b[2],
                     "missed_work": sorted(k_wi - set(o.work_ids)), "extra_work": sorted(set(o.work_ids) - k_wi),
                     "missed_people": sorted(k_rc - set(o.recipient_ids)), "extra_people": sorted(set(o.recipient_ids) - k_rc)})
    scored = [r for r in rows if r["in_key"]]
    n = len(scored) or 1
    return rows, {"scored": len(scored), "not_in_key": len(rows) - len(scored), "mean_wi_f1": sum(r["wi_f1"] for r in scored) / n,
                  "mean_recipient_f1": sum(r["rc_f1"] for r in scored) / n, "exact": sum(1 for r in scored if r["wi_f1"] == 1 and r["rc_f1"] == 1)}
