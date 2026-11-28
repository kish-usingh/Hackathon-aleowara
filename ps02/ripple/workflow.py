"""Approval policy and the impact preview shown to the approver (no side effects)."""
from __future__ import annotations

import json
from dataclasses import dataclass, field

from .governance import may_see
from .model import Dataset, Decision, clearance_level
from .propagate import propagate, recipients_of, rings


def required_clearance(decision: Decision) -> int:
    return 1 if decision.is_confidential else 0


def eligible_approvers(ds: Dataset, decision: Decision) -> list[str]:
    """Four-eyes: a manager, never the decision maker, cleared for the decision's visibility."""
    need = required_clearance(decision)
    return sorted(e.employee_id for e in ds.employees.values()
                  if e.role == "Manager" and e.employee_id != decision.decider_id
                  and clearance_level(e.clearance) >= need)


def default_approver(ds: Dataset, decision: Decision) -> str:
    """The decision maker's own manager if eligible, otherwise the lowest-ID eligible manager."""
    ok = eligible_approvers(ds, decision)
    if not ok:
        raise ValueError("no eligible approver for this decision")
    mgr = ds.employees[decision.decider_id].manager_id
    return mgr if mgr in ok else ok[0]


@dataclass
class Preview:
    decision_id: str
    kind: str  # apply | withdraw | none
    note: str = ""
    root_label: str = ""
    rings: dict = field(default_factory=dict)
    recipients: dict = field(default_factory=dict)  # employee -> work ids
    silenced: list = field(default_factory=list)  # [(work_id, owner)] closed work, owner not told
    redacted_for: list = field(default_factory=list)
    people_total: int = 0

    def to_dict(self) -> dict:
        return {**self.__dict__, "rings": {str(k): v for k, v in self.rings.items()}}


def build_preview(ds: Dataset, engine, d: Decision) -> Preview:
    pv = Preview(d.decision_id, "apply", people_total=len(ds.employees))
    conf = d.is_confidential
    root = d.root_work_id
    if d.is_reversal:
        pv.kind = "withdraw"
        trow = engine._row(d.reverses_id) if d.reverses_id else None
        target = None
        if trow is None:
            known = ds.decisions_by_id.get(d.reverses_id or "")
            if known and known.is_approved and not known.is_reversal:
                target = known  # the engine would replay it first
        elif trow["state"] == "approved":
            target = Decision(**json.loads(trow["payload"]))
        if target is None:
            reason = {"draft": "the target was only a draft", "reversed": "the target is already reversed",
                      "reversal": "the target is itself a reversal"}.get(trow["state"] if trow else "", "the target decision is unknown")
            return Preview(d.decision_id, "none", f"nothing to withdraw: {reason}", people_total=len(ds.employees))
        root, conf = target.root_work_id, conf or target.is_confidential
    if not root or root not in ds.work_items:
        return Preview(d.decision_id, "none", f"unknown work item {root!r}", people_total=len(ds.employees))
    imp = propagate(ds, root)
    groups = recipients_of(ds, imp)
    w = ds.work_items[root]
    pv.root_label = f"{root} {w.deliverable} (program {w.program_id})"
    pv.rings = rings(imp)
    pv.recipients = {o: [r.work_id for r in items] for o, items in groups.items()}
    pv.silenced = [(r.work_id, ds.work_items[r.work_id].owner_id) for r in imp.reached if not ds.work_items[r.work_id].is_open]
    pv.redacted_for = [o for o in groups if conf and not may_see(ds, o, True)]
    return pv


STATUS_WORDS = {"pending": "not started", "acknowledged": "seen, not finished", "done": "done", "withdrawn": "already withdrawn"}


def build_reversal_plan(ds: Dataset, engine, target_id: str) -> list[dict]:
    """For every person who owns work the decision touched: did they receive the original, where is their task, and what will a reversal do?

      never received          -> nothing is sent
      not started / seen only -> the task is cancelled, with a short stop notice
      done                    -> a new UNDO task
      FYI-only                -> one line, never a task
    Reads the ledger only; nothing is changed. A test checks this plan against what a real reversal does."""
    row = engine._row(target_id)
    if row is None or row["state"] != "approved":
        return []
    target = Decision(**json.loads(row["payload"]))
    scope = propagate(ds, target.root_work_id)
    acts = {a["recipient_id"]: a for a in engine.ledger() if a["decision_id"] == target_id and a["kind"] == "act"}
    owners: dict[str, list[str]] = {}
    for r in scope.reached:
        owners.setdefault(ds.work_items[r.work_id].owner_id, []).append(r.work_id)
    plan = []
    for emp_id, wids in sorted(owners.items()):
        e = ds.employees[emp_id]
        a = acts.get(emp_id)
        base = {"person": emp_id, "department": e.team, "role": e.role, "work_ids": wids}
        if a is None:
            closed = all(not ds.work_items[w].is_open for w in wids)
            plan.append({**base, "received_original": "no", "task_status": "-", "tier": "-",
                         "on_reversal": "Nothing is sent: they never received the original" + (" (their work was already closed)" if closed else "")})
            continue
        if a["status"] == "withdrawn":
            on = "Nothing more: already withdrawn"
        elif a["tier"] == "fyi":
            on = "One-line update (FYI only, no task)"
        elif a["status"] == "done":
            on = "New UNDO task"
        elif a["status"] == "acknowledged":
            on = "Task cancelled, short stop notice (they had seen it)"
        else:
            on = "Task cancelled, short stand-down notice"
        plan.append({**base, "received_original": "yes", "task_status": STATUS_WORDS.get(a["status"], a["status"]), "tier": a["tier"], "on_reversal": on})
    return plan
