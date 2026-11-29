"""Jury preflight: look at an incoming decisions file and say whether it is safe to run, WITHOUT acting on it.

It reads the file with the normal loader, then does a DRY RUN on a throwaway in-memory ledger: no workspace, no emails, no files outside a temp folder.
It reports what the file contains, in which order it would run, which reversals point at something that has not appeared earlier, whether the scored exports can
be produced, and which of our readings of ambiguous rules the file actually depends on (see docs/analysis/ambiguity-register.md). It changes no scoring behaviour.
"""
from __future__ import annotations

import csv
import json
import tempfile
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path

import openpyxl

from .export import COLUMNS, DETAIL_COLUMNS, detail_rows, write_csv, write_detail_csv, write_json
from .intake import Engine
from .model import Dataset, _find_decision_sheet, _find_sheet, canon_row, order_decisions, read_decisions_file

SAFE, ATTENTION, CANNOT = "SAFE TO RUN", "NEEDS ATTENTION", "CANNOT RUN"
RELEASED_SIZES = (30, 120, 132)  # employees, work items, dependencies in the released workbook

# (register id, the reading we run with). The ids match the summary table in docs/analysis/ambiguity-register.md.
ASSUMPTIONS = (
    ("A", "Work-item set = the decision's root plus every transitive dependent, OPEN OR CLOSED. Closed items are traversed and listed; their owner is not notified."),
    ("B", "The decision maker IS a recipient when they own an open affected item (rule R3 is literal; no rule excludes them)."),
    ("E", "A reversal whose target is a draft, unknown, already reversed, or itself a reversal returns EMPTY sets and sends nothing."),
    ("I", "A draft returns EMPTY sets and acts on nothing (rule R1)."),
    ("F", "Decisions run in FILE order, not timestamp order, unless timestamp order is requested."),
    ("J", "Redaction follows the DECISION's visibility: text, type and author are hidden from Internal clearance. A Confidential work item under an Internal decision is not redacted in the sets."),
)


@dataclass
class Finding:
    level: str  # info | warn | error
    code: str
    message: str
    decisions: list[str] = field(default_factory=list)


@dataclass
class Preflight:
    path: str
    dataset: str
    verdict: str = CANNOT
    can_run: bool = False
    order_mode: str = "file order"
    decisions: int = 0
    approved: int = 0
    drafts: int = 0
    reversals: int = 0
    confidential: int = 0
    processing_order: list[str] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    reversal_rows: list[dict] = field(default_factory=list)
    decision_rows: list[dict] = field(default_factory=list)
    exports: dict = field(default_factory=dict)
    assumptions: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    def of_level(self, level: str) -> list[Finding]:
        return [f for f in self.findings if f.level == level]


def assumptions_in_force() -> list[dict]:
    """The readings we run with, without any file (used by the scoring page)."""
    return [{"id": i, "reading": t} for i, t in ASSUMPTIONS]


# ------------------------------------------------------------------ reading the file
def _header(path: Path) -> list[str]:
    """Raw header cells of the decisions table, using the same sheet choice as the loader."""
    suffix = path.suffix.lower()
    if suffix in (".xlsx", ".xlsm"):
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            ws = wb[_find_decision_sheet(wb)]
            first = next(ws.iter_rows(values_only=True), None)
        finally:
            wb.close()
        return [str(c).strip() for c in (first or ()) if c is not None]
    if suffix == ".csv":
        with path.open(newline="", encoding="utf-8-sig") as fh:
            return [h.strip() for h in (next(csv.reader(fh), None) or [])]
    if suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        rows = data if isinstance(data, list) else data.get("decisions", [data]) if isinstance(data, dict) else []
        keys: list[str] = []
        for r in rows[:50]:
            if isinstance(r, dict):
                keys += [k for k in r if k not in keys]
        return keys
    return []


def _plain(exc: Exception) -> str:
    msg = str(exc).strip() or type(exc).__name__
    return f"{msg}" if not isinstance(exc, (KeyError,)) else f"missing field {msg}"


def _closed_in(ds: Dataset, work_ids: list[str]) -> list[str]:
    return [w for w in work_ids if w in ds.work_items and not ds.work_items[w].is_open]


# ------------------------------------------------------------------ the preflight
def run_preflight(ds: Dataset, path: str | Path, by_time: bool = False, dataset_label: str = "") -> Preflight:
    p = Path(path)
    pf = Preflight(path=str(p), dataset=dataset_label or "(not named)")
    add = lambda level, code, msg, ids=None: pf.findings.append(Finding(level, code, msg, list(ids or [])))  # noqa: E731

    # ---- the data the decisions will run against
    if "refund demo" in (dataset_label or "").lower() or "refund_demo" in (dataset_label or "").lower():
        add("warn", "DEMO_DATA", "The active data is the REFUND DEMO variant (two extra dependency links). It is for demos only: do not use it for scoring. "
                                  "Switch back to the hackathon data first.")
    sizes = (len(ds.employees), len(ds.work_items), ds.edge_count)
    if sizes == RELEASED_SIZES:
        add("info", "DATA_SIZES", f"Data has the released workbook's sizes: {sizes[0]} employees, {sizes[1]} work items, {sizes[2]} dependencies.")
    else:
        add("warn", "DATA_SIZES", f"Data has {sizes[0]} employees, {sizes[1]} work items, {sizes[2]} dependencies; the released workbook has "
                                   f"{RELEASED_SIZES[0]}, {RELEASED_SIZES[1]}, {RELEASED_SIZES[2]}. Check this is the data you mean to score on.")

    # ---- can the file be read at all?
    if not p.exists():
        add("error", "NO_FILE", f"File not found: {p.name}")
        return _finish(pf)
    if p.suffix.lower() not in (".xlsx", ".xlsm", ".csv", ".json"):
        add("error", "BAD_TYPE", f"Unsupported file type '{p.suffix}'. Use .xlsx, .csv or .json.")
        return _finish(pf)
    if p.suffix.lower() in (".xlsx", ".xlsm"):
        try:
            wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
            names = list(wb.sheetnames)
            used = _find_decision_sheet(wb)
            wb.close()
            from .model import canon_header
            if len(names) > 1 and "decision" not in canon_header(used):
                add("warn", "SHEET", f"The workbook has {len(names)} sheets ({', '.join(names)}) and none is named like 'Decisions'. Reading the first sheet, '{used}'.")
            else:
                add("info", "SHEET", f"Reading sheet '{used}' of {len(names)}.")
        except Exception:  # an unreadable workbook is reported just below
            pass
    try:
        header = _header(p)
        decisions = read_decisions_file(p)
    except Exception as exc:  # a bad file must produce a plain message, never a stack trace
        add("error", "UNREADABLE", f"The file could not be read: {_plain(exc)}")
        return _finish(pf)
    pf.decisions = len(decisions)
    if not decisions:
        add("error", "EMPTY", "The file has no decision rows (it is empty, or only a header).")
        return _finish(pf)

    canon = set(canon_row({h: 1 for h in header}))
    if "decision_id" not in canon:
        add("error", "NO_ID_COLUMN", "There is no decision_id column.")
    if "status" not in canon:
        add("error", "NO_STATUS_COLUMN", "There is no status column: every decision would be treated as a draft and do nothing.")
    if "visibility" not in canon:
        add("warn", "NO_VISIBILITY_COLUMN", "There is no visibility column: every decision would be treated as Confidential (fail closed).")
    if not {"root_work_id"} <= canon and any(not d.is_reversal for d in decisions):
        add("error", "NO_ROOT_COLUMN", "There is no root_work_id column: no decision could say which work it is about.")
    if pf.of_level("error"):
        return _finish(pf)

    # ---- what is in it
    pf.approved = sum(1 for d in decisions if d.is_approved)
    pf.drafts = sum(1 for d in decisions if not d.is_approved)
    pf.reversals = sum(1 for d in decisions if d.is_reversal)
    pf.confidential = sum(1 for d in decisions if d.is_confidential)
    odd = sorted({d.status for d in decisions if d.status not in ("approved", "draft")})
    if odd:
        add("warn", "STATUS", f"Unfamiliar status value(s) {odd}: treated as a draft (does nothing).", [d.decision_id for d in decisions if d.status in odd])
    dupes = [k for k, n in Counter(d.decision_id for d in decisions).items() if n > 1]
    if dupes:
        add("warn", "DUPLICATE_IDS", "Decision id(s) appear more than once. Only the first occurrence acts; later ones are ignored.", dupes)

    # ---- the order they would run in
    ordered = order_decisions(decisions, by_time)
    stamped = [d for d in decisions if d.timestamp]
    by_time_possible = len(stamped) == len(decisions)
    if by_time and not by_time_possible:
        pf.order_mode = "file order (timestamp order was requested, but not every decision has a timestamp)"
        add("warn", "ORDER", "Timestamp order was requested but some decisions have no timestamp, so file order is used.")
    elif by_time:
        pf.order_mode = "timestamp order"
    else:
        pf.order_mode = "file order"
    if by_time_possible:
        try:
            same = [d.decision_id for d in decisions] == [d.decision_id for d in order_decisions(decisions, True)]
            add("info" if same else "warn", "ORDER_AGREE",
                "File order and timestamp order are identical." if same else
                "File order and timestamp order DIFFER. The book says to test sequentially; confirm which order the jury means (question 6 in docs/analysis/ambiguity-register.md).")
        except ValueError:
            add("warn", "TIMESTAMPS", "Some timestamps could not be read, so timestamp order is not available.")
    pf.processing_order = [d.decision_id for d in ordered]
    position = {d.decision_id: i for i, d in enumerate(ordered)}

    # ---- the dry run, on a scratch in-memory ledger
    try:
        eng = Engine(ds)
        outcomes = [eng.submit(d) for d in ordered]
    except Exception as exc:  # pragma: no cover - the engine is built not to raise
        add("error", "DRY_RUN", f"The dry run failed: {_plain(exc)}")
        return _finish(pf)
    out_by = {o.decision_id: o for o in outcomes}
    events = eng.events()
    replayed = {e["decision_id"] for e in events if e["event"] == "implicit_replay"}
    inferred = {e["decision_id"]: e["detail"] for e in events if e["event"] == "inferred_target"}

    for d, o in zip(ordered, outcomes):
        pf.decision_rows.append({"decision_id": d.decision_id, "status": d.status or "(blank)", "kind": "reversal" if d.is_reversal else "decision",
                                 "outcome": o.outcome, "work_items": len(o.work_ids), "people": len(o.recipient_ids)})
    rejected = [(d, o) for d, o in zip(ordered, outcomes) if o.outcome == "rejected" and not d.is_reversal]
    if rejected:
        add("warn", "REJECTED", "Some decisions would be rejected and send nothing: " + "; ".join(f"{d.decision_id} ({o.note})" for d, o in rejected[:8]),
            [d.decision_id for d, _ in rejected])

    # ---- reversals: where do their targets stand?
    later, unknown, edge = [], [], []
    for d, o in zip(ordered, outcomes):
        if not d.is_reversal:
            continue
        target = d.reverses_id or inferred.get(d.decision_id)
        if not target:
            situation, level = "names no target (and none could be read from its text)", "warn"
        elif target in position and position[target] < position[d.decision_id]:
            situation, level = "target appeared earlier in this file", "ok"
        elif target in position:
            situation, level = "target appears LATER in the file (out of sequence)", "warn"
            later.append(d.decision_id)
        elif target in replayed:
            situation, level = "target is not in this file; it is a published practice decision and is replayed first", "info"
        elif target in ds.decisions_by_id:
            situation, level = "target is not in this file; it is a published practice decision that never took effect", "info"
        else:
            situation, level = "target is not in this file and not a known decision", "warn"
            unknown.append(d.decision_id)
        if o.outcome in ("reversal_noop", "rejected") or (not d.is_approved):
            edge.append(d.decision_id)
        pf.reversal_rows.append({"decision_id": d.decision_id, "target": target or "", "target_situation": situation, "outcome": o.outcome,
                                 "what_happens": o.note or {"reversal_applied": "withdraws the target's actions", "draft_logged": "a draft reversal does nothing"}.get(o.outcome, ""),
                                 "work_items": len(o.work_ids), "people": len(o.recipient_ids), "level": level})
    if later:
        add("warn", "REVERSAL_TARGET_LATER", "These reversals come BEFORE the decision they reverse, so they would be rejected: " + ", ".join(later), later)
    if unknown:
        add("warn", "REVERSAL_TARGET_UNKNOWN", "These reversals point at a decision that is neither in this file nor a known practice decision: " + ", ".join(unknown), unknown)
    unusual = [r["decision_id"] for r in pf.reversal_rows if r["outcome"] in ("reversal_noop",) or r["outcome"] == "draft_logged"]
    if unusual:
        add("warn", "REVERSAL_EDGE", "These reversals have nothing to withdraw (draft, already reversed or reversal target, or a draft reversal): "
                                      + ", ".join(unusual) + ". We return empty sets for them (assumption E).", unusual)

    # ---- can the scored exports be produced?
    pf.exports = _check_exports(ds, eng, outcomes, len(decisions))
    if not pf.exports["ok"]:
        add("error", "EXPORT", "The scored exports could not be produced: " + pf.exports["error"])

    # ---- which of our readings does THIS file depend on?
    decider_of = {d.decision_id: d.decider_id for d in decisions}
    for k, v in ds.decisions_by_id.items():
        decider_of.setdefault(k, v.decider_id)
    closed_ids, decider_ids, redacted_msgs = [], [], sum(1 for a in eng.ledger() if a["redacted"])
    chain_conf = []
    for d, o in zip(ordered, outcomes):
        if not o.work_ids:
            continue
        if _closed_in(ds, o.work_ids):
            closed_ids.append(d.decision_id)
        owner = decider_of.get(d.reverses_id) if d.is_reversal and d.reverses_id else decider_of.get(d.decision_id)
        if owner and owner in o.recipient_ids:
            decider_ids.append(d.decision_id)
        if not d.is_confidential and any(ds.work_items[w].visibility.lower() != "internal" for w in o.work_ids if w in ds.work_items):
            chain_conf.append(d.decision_id)
    counts = {
        "A": (len(closed_ids), closed_ids, "decisions whose work-item set includes at least one closed item"),
        "B": (len(decider_ids), decider_ids, "decisions where the decision maker is among the recipients"),
        "E": (len(edge), edge, "reversals that return empty sets"),
        "I": (pf.drafts, [d.decision_id for d in decisions if not d.is_approved], "drafts (empty sets)"),
        "F": (0 if (not by_time_possible or [d.decision_id for d in decisions] == [d.decision_id for d in order_decisions(decisions, True)]) else 1, [],
              "1 if file and timestamp order differ, else 0"),
        "J": (len(chain_conf), chain_conf, f"Internal decisions whose chain includes a Confidential work item ({redacted_msgs} redacted messages in total)"),
    }
    for aid, text in ASSUMPTIONS:
        n, ids, what = counts[aid]
        pf.assumptions.append({"id": aid, "reading": text, "affects": n, "of": pf.decisions, "what": what, "decision_ids": ids[:30]})
    return _finish(pf)


def _find_sheet_named(names: list[str]):
    from .model import canon_header
    return next((n for n in names if canon_header(n) == "decisions"), None)


def _check_exports(ds: Dataset, eng: Engine, outcomes: list, n: int) -> dict:
    """Produce the scored exports into a temp folder and read them back. Nothing is written anywhere else."""
    try:
        with tempfile.TemporaryDirectory() as td:
            a = write_csv(outcomes, Path(td) / "decision_outputs.csv")
            write_json(outcomes, Path(td) / "decision_outputs.json")
            det = detail_rows(ds, eng, outcomes)
            b = write_detail_csv(det, Path(td) / "decision_details.csv")
            with a.open(newline="", encoding="utf-8") as fh:
                rd = csv.DictReader(fh)
                cols, rows = list(rd.fieldnames or []), sum(1 for _ in rd)
            with b.open(newline="", encoding="utf-8") as fh:
                dcols = list(csv.DictReader(fh).fieldnames or [])
        ok = cols == COLUMNS and rows == n and dcols == DETAIL_COLUMNS
        return {"ok": ok, "error": "" if ok else f"unexpected shape (columns {cols}, rows {rows} of {n})",
                "files": ["decision_outputs.csv", "decision_outputs.json", "decision_details.csv"], "columns": cols, "rows": rows, "detail_rows": len(det)}
    except Exception as exc:
        return {"ok": False, "error": _plain(exc), "files": [], "columns": [], "rows": 0, "detail_rows": 0}


def _finish(pf: Preflight) -> Preflight:
    if pf.of_level("error"):
        pf.verdict, pf.can_run = CANNOT, False
    elif pf.of_level("warn"):
        pf.verdict, pf.can_run = ATTENTION, True
    else:
        pf.verdict, pf.can_run = SAFE, True
    return pf


# ------------------------------------------------------------------ text for the command line
def render_text(pf: Preflight) -> str:
    out = [f"JURY PREFLIGHT  {Path(pf.path).name}   [data: {pf.dataset}]", f"RESULT: {pf.verdict}", ""]
    if pf.decisions:
        out += [f"  {pf.decisions} decisions: {pf.approved} approved, {pf.drafts} draft or non-approved, {pf.reversals} reversals, {pf.confidential} confidential",
                f"  order: {pf.order_mode}  ->  {' '.join(pf.processing_order[:25])}{' ...' if len(pf.processing_order) > 25 else ''}"]
    if pf.exports:
        e = pf.exports
        out.append(f"  exports: {'can be produced' if e['ok'] else 'CANNOT be produced: ' + e['error']}"
                   + (f" (decision_outputs.csv {e['rows']} rows, decision_details.csv {e['detail_rows']} rows)" if e["ok"] else ""))
    if pf.reversal_rows:
        out += ["", "  reversals:"]
        out += [f"    {r['decision_id']:8} -> {r['target'] or '(none)':8} {r['target_situation']}; result: {r['outcome']}" for r in pf.reversal_rows]
    for level, title in (("error", "PROBLEMS (cannot run until fixed)"), ("warn", "NEEDS ATTENTION"), ("info", "NOTES")):
        fs = pf.of_level(level)
        if fs:
            out += ["", f"  {title}:"] + [f"    [{f.code}] {f.message}" for f in fs]
    if pf.assumptions:
        out += ["", "  READINGS WE RUN WITH (docs/analysis/ambiguity-register.md), and how many decisions in THIS file depend on each:"]
        out += [f"    {a['id']}: {a['reading']}\n       -> {a['affects']} of {a['of']}: {a['what']}" for a in pf.assumptions]
    return "\n".join(out)
