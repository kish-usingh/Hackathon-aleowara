"""Typed dataset + loader for PS02_Ripple_Effect.xlsx (and jury decision files)."""
from __future__ import annotations

import csv
import json
import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from dataclasses import dataclass, field
from pathlib import Path

import openpyxl

DEFAULT_WORKBOOK = Path(__file__).resolve().parent.parent / "data" / "PS02_Ripple_Effect.xlsx"

CLEARANCE_RANK = {"internal": 0, "confidential": 1}

# The workbook README: "ISO local timestamps (IST)". Everything we stamp uses IST (+05:30); naive input timestamps are read as IST.
IST = timezone(timedelta(hours=5, minutes=30))


def now_iso() -> str:
    return datetime.now(IST).isoformat(timespec="seconds")


def parse_ts(ts: str) -> datetime:
    d = datetime.fromisoformat(str(ts).replace(" ", "T"))
    return d if d.tzinfo else d.replace(tzinfo=IST)

# A work item counts as closed only if its status says so; anything else (Open, In Progress, blank) is still live work.
CLOSED_STATES = {"closed", "done", "complete", "completed", "cancelled", "canceled", "resolved"}
# Visibility values that are safe to show everyone. Anything else is treated as confidential (fail closed).
OPEN_VISIBILITY = {"internal", "public"}

# If your file names a column differently, add it here: your_header -> expected_header (lower_snake_case).
# Headers are first normalised (case, spaces, dashes), so "Work Items" / "work-items" already match "work_items".
ALIASES = {
    "employee": "employee_id", "emp_id": "employee_id", "manager": "manager_id", "owner": "owner_id",
    "task_id": "work_id", "work_item_id": "work_id", "work_item": "work_id", "title": "deliverable",
    "dependent": "dependent_work_id", "prerequisite": "prerequisite_work_id", "depends_on": "prerequisite_work_id",
    "decided_by": "decider_id", "type": "decision_type", "root_work_item": "root_work_id", "root_work_item_id": "root_work_id",
    "reverses": "reverses_id", "text": "decision_text",
}


def canon_header(h) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(h).strip().lower()).strip("_")


def canon_row(row: dict) -> dict:
    """Normalise header names (case/spacing) and apply ALIASES when the expected column is absent."""
    canon = {canon_header(k): v for k, v in row.items() if k is not None}
    out = {}
    for k, v in canon.items():
        target = ALIASES.get(k)
        out[target if target and target not in canon else k] = v
    return out


class DataError(ValueError):
    """The workbook or decision file is malformed."""


def _clean(v):
    if v is None:
        return None
    s = str(v).strip()
    return s or None


@dataclass(frozen=True)
class Employee:
    employee_id: str
    team: str
    role: str
    manager_id: str | None
    clearance: str


@dataclass(frozen=True)
class WorkItem:
    work_id: str
    program_id: str
    deliverable: str
    owner_id: str
    team: str
    status: str
    due_date: str | None
    visibility: str

    @property
    def is_open(self) -> bool:
        return self.status.strip().lower() not in CLOSED_STATES


@dataclass(frozen=True)
class Decision:
    decision_id: str
    timestamp: str | None
    program_id: str | None
    root_work_id: str | None
    decider_id: str | None
    decision_type: str | None
    status: str  # normalised: "approved" | "draft" | other lower-case text
    visibility: str  # normalised: "internal" | "confidential"
    reverses_id: str | None
    decision_text: str | None

    @property
    def is_approved(self) -> bool:
        return self.status == "approved"

    @property
    def is_reversal(self) -> bool:
        return bool(self.reverses_id) or (self.decision_type or "").strip().lower() == "reverse"

    @property
    def is_confidential(self) -> bool:
        # Fail closed: anything that is not explicitly Internal/Public is treated as confidential.
        return self.visibility not in OPEN_VISIBILITY


def clearance_level(clearance: str | None) -> int:
    """Unknown/blank clearance is the lowest level (fail closed)."""
    return CLEARANCE_RANK.get((clearance or "").strip().lower(), 0)


def parse_decision(row: dict) -> Decision:
    r = {k: _clean(v) for k, v in canon_row(row).items()}
    if not r.get("decision_id"):
        raise DataError("decision row has no decision_id")
    vis = (r.get("visibility") or "Confidential").lower()  # missing visibility -> confidential
    return Decision(
        decision_id=r["decision_id"],
        timestamp=r.get("timestamp"),
        program_id=r.get("program_id"),
        root_work_id=r.get("root_work_id"),
        decider_id=r.get("decider_id"),
        decision_type=r.get("decision_type"),
        status=(r.get("status") or "").lower(),
        visibility=vis,
        reverses_id=r.get("reverses_id"),
        decision_text=r.get("decision_text"),
    )


def _find_decision_sheet(wb) -> str:
    exact = _find_sheet(wb, "Decisions") or _find_sheet(wb, "Decision")
    if exact:
        return exact
    fuzzy = next((n for n in wb.sheetnames if "decision" in canon_header(n)), None)
    return fuzzy or wb.sheetnames[0]


def read_decisions_file(path: str | Path) -> list[Decision]:
    """Read decisions from .xlsx (sheet named like 'decision' or first sheet), .csv or .json (list of objects)."""
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix not in (".xlsx", ".xlsm", ".csv", ".json"):
        raise DataError(f"unsupported decision file type: {p.suffix}")
    if not p.exists():
        raise FileNotFoundError(f"decision file not found: {p}")
    if suffix in (".xlsx", ".xlsm"):
        try:
            wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
        except Exception as exc:
            raise DataError(f"could not read Excel file {p.name}: {exc}") from exc
        if not wb.sheetnames:
            wb.close()
            raise DataError(f"workbook {p.name} has no sheets")
        name = _find_decision_sheet(wb)
        ws = wb[name]
        rows = list(ws.iter_rows(values_only=True))
        wb.close()
        if not rows:
            raise DataError(f"decision file {p.name} (sheet '{name}') is empty")
        header = [str(h).strip() if h is not None else "" for h in rows[0]]
        have = set(canon_row({h: 1 for h in header if h}))
        if "decision_id" not in have:
            raise DataError(f"decision file {p.name} is missing a 'decision_id' column (found: {', '.join(h for h in header if h) or 'none'})")
        out = [parse_decision(dict(zip(header, r))) for r in rows[1:] if any(_clean(c) is not None for c in r)]
        if not out:
            raise DataError(f"decision file {p.name} contains no decision rows")
        return out
    if suffix == ".csv":
        raw = p.read_text(encoding="utf-8-sig", errors="replace")
        if not raw.strip():
            raise DataError(f"decision file {p.name} is empty")
        with p.open(newline="", encoding="utf-8-sig") as fh:
            reader = csv.DictReader(fh)
            if not reader.fieldnames:
                raise DataError(f"decision file {p.name} is empty")
            have = set(canon_row({h: 1 for h in reader.fieldnames if h}))
            if "decision_id" not in have:
                raise DataError(f"decision file {p.name} is missing a 'decision_id' column (found: {', '.join(h for h in reader.fieldnames if h) or 'none'})")
            out = [parse_decision(r) for r in reader if any(_clean(v) is not None for v in r.values())]
        if not out:
            raise DataError(f"decision file {p.name} contains a header only (no decision rows)")
        return out
    if suffix == ".json":
        raw = p.read_text(encoding="utf-8-sig").strip()
        if not raw:
            raise DataError(f"decision file {p.name} is empty")
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise DataError(f"decision file {p.name} is not valid JSON: {exc}") from exc
        if isinstance(data, dict):
            data = data.get("decisions", [data] if data else [])
        if not isinstance(data, list) or not data:
            raise DataError(f"decision file {p.name} contains no decision rows")
        return [parse_decision(r) for r in data]
    raise DataError(f"unsupported decision file type: {p.suffix}")


@dataclass
class Dataset:
    employees: dict[str, Employee]
    work_items: dict[str, WorkItem]
    # prerequisite -> dependents (impact flows in this direction, rule R2)
    successors: dict[str, list[str]]
    decisions: list[Decision]
    rules: list[tuple[str, str]] = field(default_factory=list)
    edge_count: int = 0

    @property
    def decisions_by_id(self) -> dict[str, Decision]:
        return {d.decision_id: d for d in self.decisions}


def _find_sheet(wb, name: str) -> str | None:
    want = canon_header(name)
    return next((n for n in wb.sheetnames if canon_header(n) == want), None)


def _sheet_rows(wb, name: str, required: tuple[str, ...] = (), optional_sheet: bool = False) -> list[dict]:
    real = _find_sheet(wb, name)
    if real is None:
        if optional_sheet:
            return []
        raise DataError(f"workbook is missing sheet '{name}' (found: {', '.join(wb.sheetnames)})")
    rows = list(wb[real].iter_rows(values_only=True))
    if not rows:
        raise DataError(f"sheet '{real}' is empty")
    header = [str(h).strip() if h is not None else "" for h in rows[0]]
    out = [canon_row(dict(zip(header, r))) for r in rows[1:] if any(c is not None for c in r)]
    have = set(canon_row({h: 1 for h in header}))
    missing = [c for c in required if c not in have]
    if missing:
        raise DataError(f"sheet '{real}' is missing column(s) {', '.join(missing)} (found: {', '.join(h for h in header if h)}). "
                        f"Rename the column or add it to ALIASES in ripple/model.py")
    return out


def load_dataset(path: str | Path = DEFAULT_WORKBOOK) -> Dataset:
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        emps: dict[str, Employee] = {}
        for r in _sheet_rows(wb, "Employees", ("employee_id", "team", "role")):
            e = Employee(_clean(r["employee_id"]), _clean(r["team"]), _clean(r["role"]),
                         _clean(r.get("manager_id")), _clean(r.get("clearance")) or "Internal")
            if e.employee_id in emps:
                raise DataError(f"duplicate employee {e.employee_id}")
            emps[e.employee_id] = e

        items: dict[str, WorkItem] = {}
        for r in _sheet_rows(wb, "Work_Items", ("work_id", "program_id", "deliverable", "owner_id", "team", "status")):
            w = WorkItem(_clean(r["work_id"]), _clean(r["program_id"]), _clean(r["deliverable"]),
                         _clean(r["owner_id"]), _clean(r["team"]), _clean(r["status"]) or "",
                         _clean(r.get("due_date")), (_clean(r.get("visibility")) or "Confidential"))
            if w.work_id in items:
                raise DataError(f"duplicate work item {w.work_id}")
            if w.owner_id not in emps:
                raise DataError(f"work item {w.work_id} has unknown owner {w.owner_id}")
            items[w.work_id] = w

        succ: dict[str, list[str]] = defaultdict(list)
        seen = set()
        for r in _sheet_rows(wb, "Dependencies", ("dependent_work_id", "prerequisite_work_id")):
            dep, pre = _clean(r["dependent_work_id"]), _clean(r["prerequisite_work_id"])
            for wid in (dep, pre):
                if wid not in items:
                    raise DataError(f"dependency references unknown work item {wid}")
            if (pre, dep) in seen:
                continue  # exact duplicate edge: harmless, ignore
            seen.add((pre, dep))
            succ[pre].append(dep)
        for k in succ:
            succ[k].sort()

        decisions = [parse_decision(r) for r in _sheet_rows(wb, "Decisions", ("decision_id", "status"))]
        rules = [(_clean(r.get("rule")), _clean(r.get("description"))) for r in _sheet_rows(wb, "Rules", optional_sheet=True)]
    finally:
        wb.close()
    return Dataset(emps, items, dict(succ), decisions, rules, edge_count=len(seen))


def order_decisions(decisions: list[Decision], by_time: bool = False) -> list[Decision]:
    """File order by default ("test sequentially"). With by_time, sort by timestamp (stable) when every decision has a valid one."""
    if not by_time:
        return list(decisions)
    try:
        keyed = [(parse_ts(d.timestamp), i, d) for i, d in enumerate(decisions) if d.timestamp]
    except ValueError:
        return list(decisions)
    return [d for _, _, d in sorted(keyed)] if len(keyed) == len(decisions) else list(decisions)
