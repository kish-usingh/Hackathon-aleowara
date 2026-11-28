"""R4: field-level redaction. Builds a per-recipient message; the full text never leaves here
for a recipient who lacks clearance."""
from __future__ import annotations

from dataclasses import dataclass

from .model import Dataset, Decision, clearance_level
from .propagate import Reached

ACTION_VERB = {
    "budget revision": "Reassess budget and allocated resources for",
    "reschedule": "Reschedule",
    "cancel": "Stop work on and wind down",
    "suspend": "Put on hold",
    "scope change": "Revise scope and deliverables of",
    "reverse": "Review",
}
SAFE_ACTION = "Review your work item and confirm any change with your manager."
HIDDEN = "[withheld: confidential]"


@dataclass(frozen=True)
class Message:
    kind: str  # act | withdraw | review
    redacted: bool
    title: str
    body: str
    why: list[str]  # one human-readable path per affected item
    work_ids: list[str]


def may_see(ds: Dataset, recipient_id: str, confidential: bool) -> bool:
    if not confidential:
        return True
    return clearance_level(ds.employees[recipient_id].clearance) >= 1


def _label(ds: Dataset, wid: str, viewer: str, redact_all: bool) -> str:
    w = ds.work_items[wid]
    own = w.owner_id == viewer
    if redact_all and not own:
        return "[hidden step]"
    if w.visibility.lower() != "internal" and not own and clearance_level(ds.employees[viewer].clearance) < 1:
        return f"{wid} [confidential item]"
    tag = (" (yours" + (", closed" if not w.is_open else "") + ")") if own else (" (closed)" if not w.is_open else "")
    return f"{wid} {w.deliverable}{tag}"


def _path_text(ds: Dataset, r: Reached, viewer: str, redact_all: bool, origin: str) -> str:
    steps = [_label(ds, wid, viewer, redact_all) for wid in r.path]
    if not redact_all:
        steps = [f"Decision {origin}"] + steps
    else:
        # collapse everything between the hidden decision and the viewer's own item
        steps = ["[confidential decision]"] + ([f"... {len(r.path) - 1} step(s) hidden ..."] if len(r.path) > 1 else []) + [steps[-1]]
    return " -> ".join(steps)


def render(ds: Dataset, decision: Decision, recipient_id: str, items: list[Reached],
           kind: str = "act", confidential: bool | None = None, translator=None, subject: Decision | None = None,
           tier: str = "need_to_act", seen: bool = False) -> Message:
    """Build the single consolidated message for one recipient and one decision.

    With a translator the message carries a department-specific task. The translator is only ever handed the decision's text when
    the recipient may see it (the single redaction gate).
    """
    conf = decision.is_confidential if confidential is None else confidential
    redact = conf and not may_see(ds, recipient_id, True)
    ids = [r.work_id for r in items]
    mine = ", ".join(
        f"{r.work_id} {ds.work_items[r.work_id].deliverable} (due {ds.work_items[r.work_id].due_date or 'n/a'})"
        for r in items
    )
    origin = decision.reverses_id if kind != "act" and decision.reverses_id else decision.decision_id
    why = [_path_text(ds, r, recipient_id, redact, origin) for r in items]
    mgr = ds.employees[recipient_id].manager_id
    task = None
    if translator is not None:
        from .translate import context_for
        task = translator.task(context_for(ds, subject or decision, recipient_id, items, kind, redact, tier, seen))  # for a reversal, `subject` is the decision being undone

    if redact:
        head = {"act": "Action required on a confidential decision",
                "withdraw": "Earlier instruction withdrawn (confidential decision)",
                "review": "Earlier instruction withdrawn: please undo what you did (confidential decision)"}[kind]
        body = (f"Details of this decision are withheld. {SAFE_ACTION} "
                f"Affected work: {mine}."
                + (f" Contact: {mgr}." if mgr else ""))
        if kind == "review":  # they had finished the task: say so, do not tell them to "stand down"
            body = (f"A confidential decision you were notified about has been reversed. You had finished the task for: {mine}. "
                    f"Confirm with your manager{f' ({mgr})' if mgr else ''}.")
        elif kind != "act":
            body = (f"A confidential decision you were notified about has been reversed. "
                    f"Stand down on: {mine}. Confirm with your manager{f' ({mgr})' if mgr else ''}.")
        if task:
            body += "\n\n" + task.text()
    else:
        verb = ACTION_VERB.get((decision.decision_type or "").lower(), "Review")
        text = decision.decision_text or ""
        if kind == "act":
            head = f"{decision.decision_type or 'Decision'} {decision.decision_id}: action required"
            body = f"{verb} {mine}. Decision {decision.decision_id} by {decision.decider_id}: {text}"
        elif kind == "withdraw":
            head = f"Decision {decision.reverses_id} reversed: instruction withdrawn"
            body = f"Withdraw the earlier instruction for {mine}. {text}"
        else:
            head = f"Decision {decision.reverses_id} reversed: undo what you did"
            body = f"You had finished the earlier instruction. Undo any change made for {mine}. {text}"
        if task:
            head = task.headline
            shown = subject or decision
            body = (f"Decision {origin}" + (f" ({shown.decision_type})" if shown.decision_type else "")
                    + (f" by {decision.decider_id}" if kind == "act" and decision.decider_id else "") + f": {text}\n\n" + task.text())
    return Message(kind, redact, head, body.strip(), why, ids)
