"""Plain-language data check: run this first whenever the workbook changes. Reports ALL problems, not just the first."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import openpyxl

from .model import CLOSED_STATES, OPEN_VISIBILITY, CLEARANCE_RANK, _find_sheet, canon_row, canon_header

REQUIRED = {
    "Employees": ("employee_id", "team", "role"),
    "Work_Items": ("work_id", "program_id", "deliverable", "owner_id", "team", "status"),
    "Dependencies": ("dependent_work_id", "prerequisite_work_id"),
    "Decisions": ("decision_id", "status"),
}


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)  # the system cannot run correctly until fixed
    warnings: list[str] = field(default_factory=list)  # runs, but behaves in a way you should know about
    summary: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors


def _rows(wb, name):
    real = _find_sheet(wb, name)
    if real is None:
        return None, None
    raw = list(wb[real].iter_rows(values_only=True))
    if not raw:
        return real, []
    header = [str(h).strip() if h is not None else "" for h in raw[0]]
    return real, ([canon_row(dict(zip(header, r))) for r in raw[1:] if any(c is not None for c in r)], set(canon_row({h: 1 for h in header})))


def _s(v):
    return None if v is None or str(v).strip() == "" else str(v).strip()


def validate(path: str | Path) -> Report:
    rep = Report()
    try:
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    except Exception as exc:
        rep.errors.append(f"Cannot open the file as an Excel workbook: {exc}")
        return rep
    data: dict[str, list[dict]] = {}
    for sheet, req in REQUIRED.items():
        real, got = _rows(wb, sheet)
        if real is None:
            rep.errors.append(f"Missing sheet '{sheet}'. Sheets found: {', '.join(wb.sheetnames)}.")
            continue
        rows, cols = got if got else ([], set())
        missing = [c for c in req if c not in cols]
        if missing:
            rep.errors.append(f"Sheet '{real}' is missing column(s): {', '.join(missing)}. "
                              f"Rename the column in the file, or add it to ALIASES in ripple/model.py.")
            continue
        data[sheet] = rows
    if _find_sheet(wb, "Rules") is None:
        rep.warnings.append("No 'Rules' sheet. That is fine; the engine has rules R1-R5 built in.")
    wb.close()
    if rep.errors:
        return rep

    emps, items, deps, decs = data["Employees"], data["Work_Items"], data["Dependencies"], data["Decisions"]
    rep.summary = {"employees": len(emps), "teams": len({_s(e["team"]) for e in emps}), "work_items": len(items),
                   "programs": len({_s(w["program_id"]) for w in items}), "dependencies": len(deps), "decisions": len(decs)}

    def dupes(rows, key, label):
        for k, n in Counter(_s(r.get(key)) for r in rows).items():
            if n > 1:
                rep.errors.append(f"{label} id '{k}' appears {n} times. Every id must be unique.")

    dupes(emps, "employee_id", "Employee"); dupes(items, "work_id", "Work item"); dupes(decs, "decision_id", "Decision")
    eids = {_s(e["employee_id"]) for e in emps}
    wids = {_s(w["work_id"]) for w in items}
    dids = {_s(d["decision_id"]) for d in decs}

    for w in items:
        if _s(w["owner_id"]) not in eids:
            rep.errors.append(f"Work item {w['work_id']} is owned by '{w['owner_id']}', who is not in Employees. Nobody could be told about it.")
    for d in deps:
        for col in ("dependent_work_id", "prerequisite_work_id"):
            if _s(d[col]) not in wids:
                rep.errors.append(f"Dependency row refers to unknown work item '{d[col]}' ({col}).")
    for d in decs:
        did = d["decision_id"]
        status = (_s(d.get("status")) or "").lower()
        if status not in ("approved", "draft"):
            rep.warnings.append(f"Decision {did} has status '{d.get('status')}'. Only 'Approved' acts; anything else is treated as a draft (does nothing).")
        rev = _s(d.get("reverses_id"))
        is_rev = bool(rev) or (_s(d.get("decision_type")) or "").lower() == "reverse"
        root = _s(d.get("root_work_id"))
        if not is_rev and root not in wids:
            rep.errors.append(f"Decision {did} is about work item '{root}', which does not exist.")
        if is_rev and not rev:
            rep.warnings.append(f"Decision {did} is a Reverse but has no reverses_id, so it cannot withdraw anything.")
        if rev and rev not in dids:
            rep.warnings.append(f"Decision {did} reverses '{rev}', which is not in this file (fine if it was processed earlier).")
        dec_by = _s(d.get("decider_id"))
        if dec_by and dec_by not in eids:
            rep.errors.append(f"Decision {did} was made by '{dec_by}', who is not in Employees.")

    for w in items:
        st = (_s(w["status"]) or "").lower()
        if st not in ("open", "closed"):
            kind = "closed (owner will NOT be told)" if st in CLOSED_STATES else "still open (owner WILL be told)"
            rep.warnings.append(f"Work item {w['work_id']} has status '{w['status']}'. Treated as {kind}.")
    for sheet, rows, col in (("Work_Items", items, "visibility"), ("Decisions", decs, "visibility")):
        odd = {(_s(r.get(col)) or "") for r in rows if (_s(r.get(col)) or "").lower() not in OPEN_VISIBILITY | {"confidential"}}
        if odd:
            rep.warnings.append(f"{sheet}.{col} has unfamiliar value(s) {sorted(odd)}. They are treated as Confidential (fail closed).")
    odd = {(_s(e.get("clearance")) or "") for e in emps if (_s(e.get("clearance")) or "").lower() not in CLEARANCE_RANK}
    if odd:
        rep.warnings.append(f"Employees.clearance has unfamiliar value(s) {sorted(odd)}. They are treated as Internal, the lowest level.")
    managers = [e for e in emps if (_s(e["role"]) or "").lower() == "manager"]
    if len(managers) < 2:
        rep.warnings.append("Fewer than 2 managers: the approval step needs a manager who is not the decision maker.")
    if not any((_s(e.get("clearance")) or "").lower() == "confidential" and (_s(e["role"]) or "").lower() == "manager" for e in emps):
        rep.warnings.append("No manager has Confidential clearance, so confidential decisions will have no eligible approver.")

    # cycles (harmless to the engine, but worth knowing)
    g = defaultdict(list)
    for d in deps:
        g[_s(d["prerequisite_work_id"])].append(_s(d["dependent_work_id"]))
    state: dict = {}
    def has_cycle(n):
        state[n] = 1
        for m in g.get(n, ()):
            if state.get(m) == 1 or (m not in state and has_cycle(m)):
                return True
        state[n] = 2
        return False
    if any(n not in state and has_cycle(n) for n in list(g)):
        rep.warnings.append("The dependency graph contains a cycle. The engine handles it (each item is visited once), but check it is intended.")
    return rep
