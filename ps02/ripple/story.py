"""Pick a demo story from whatever data is loaded, and describe the 'cast board' at each stage.

Nothing here hard-codes an ID: change the workbook and the demo picks a new, suitable decision by itself.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

from .governance import may_see
from .model import Dataset, Decision
from .workflow import build_preview, default_approver, eligible_approvers


@dataclass
class Story:
    decision: Decision  # a real approved decision from the data, replayed as a proposal
    author: str
    approver: str
    recipients: list[str]
    ack_person: str
    full_view: str | None  # a recipient cleared to see everything (for the contrast step)
    redacted_view: str | None  # a recipient who gets the redacted version
    silenced: list = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def pick_story(ds: Dataset) -> Story | None:
    best, best_score = None, -1
    for d in ds.decisions:
        if not d.is_approved or d.is_reversal or not d.root_work_id or d.root_work_id not in ds.work_items:
            continue
        if not d.decider_id or d.decider_id not in ds.employees:
            continue
        draft = replace(d, status="draft")
        try:
            approver = default_approver(ds, draft)
        except ValueError:
            continue
        pv = build_preview(ds, _NoLedger(), draft)
        people = list(pv.recipients)
        if len(people) < 2:
            continue
        redacted = [p for p in people if p in pv.redacted_for]
        full = [p for p in people if p not in pv.redacted_for]
        score = 10 * min(len(people), 4) + (20 if pv.silenced else 0) + (5 if ds.employees[d.decider_id].role != "Manager" else 0)
        if 3 <= len(people) <= 6:
            score += 10
        if d.is_confidential and redacted and full:
            score += 100
        if score > best_score or (score == best_score and best and d.decision_id < best.decision.decision_id):
            ack = redacted[0] if redacted else people[0]
            notes = []
            if not (d.is_confidential and redacted and full):
                notes.append("This data has no confidential decision with both cleared and uncleared recipients, so the redaction contrast is skipped.")
            best = Story(d, d.decider_id, approver, people, ack, full[0] if full and d.is_confidential else None,
                         redacted[0] if redacted else None, pv.silenced, notes)
            best_score = score
    return best


class _NoLedger:
    """build_preview wants a ledger to look up reversal targets; a plain new decision never needs one."""
    def _row(self, _id):
        return None


# ------------------------------------------------------------------ cast board
def _label(ds: Dataset, e: str) -> tuple[str, str]:
    emp = ds.employees[e]
    return f"{emp.team} {emp.role}", f"{e} · {emp.clearance}"


def cast_state(system, story: Story, stage: str) -> list[dict]:
    """People involved + a one-line status chip for the current stage. stage: start|proposed|approved|acked|reversed"""
    ds, eng = system.ds, system.engine
    did = story.decision.decision_id
    rev = next((p["decision"].decision_id for p in system.proposals() if p["decision"].reverses_id == did and p["state"] == "approved"), None)
    emails = system.mailer.emails()
    acts = {a["recipient_id"]: a for a in eng.ledger() if a["decision_id"] == did and a["kind"] == "act"}
    notices = {a["recipient_id"]: a for a in eng.ledger() if rev and a["decision_id"] == rev}
    reminded = {e["to_id"] for e in emails if e["kind"] == "reminder" and e["decision_id"] == did}
    confirmed = any(e["kind"] == "confirmation" and e["to_id"] == story.author and e["decision_id"] == did for e in emails)

    def card(person, role, chip, tone):
        title, sub = _label(ds, person)
        return {"person": person, "role": role, "title": title, "sub": sub, "chip": chip, "tone": tone}

    cards = []
    a_chip, a_tone = {"start": ("—", "idle"), "proposed": ("✍ Proposed it", "blue")}.get(stage, ("✍ Proposed it", "blue"))
    if confirmed:
        a_chip, a_tone = ("✅ Confirmation received", "green")
    cards.append(card(story.author, "Decision maker", a_chip, a_tone))
    p_chip, p_tone = {"start": ("—", "idle"), "proposed": ("📧 Asked to approve", "amber")}.get(stage, ("👍 Approved it", "green"))
    cards.append(card(story.approver, "Approver", p_chip, p_tone))
    for r in story.recipients:
        if r in (story.author, story.approver):
            continue
        a = acts.get(r)
        redacted = bool(a and a["redacted"])
        if stage in ("start", "proposed") or a is None:
            chip, tone = "Not told (nothing approved yet)", "idle"
        elif r in notices:
            chip, tone = (("🔁 Asked to review & undo", "purple") if notices[r]["kind"] == "review" else ("↩ Told to stand down", "grey"))
        elif a["status"] == "acknowledged":
            chip, tone = "✔ Acknowledged", "green"
        else:
            chip, tone = ("📧 Emailed (redacted)" if redacted else "📧 Emailed (full details)"), ("purple" if redacted else "amber")
            if r in reminded:
                chip += " · ⏰ reminded"
        cards.append(card(r, "Affected", chip, tone))
    # author may also be a recipient (owner of the root item)
    if story.author in acts and stage not in ("start", "proposed"):
        cards[0]["chip"] += " · also affected"
    return cards


# ------------------------------------------------------------------ who can see what (measured, not asserted)
def visibility_matrix(system, story: Story) -> tuple[list[str], list[dict]]:
    ds, eng = system.ds, system.engine
    d = story.decision
    people = [p for p in (story.full_view, story.redacted_view) if p]
    from .propagate import propagate
    reach = propagate(ds, d.root_work_id).work_ids
    rows = []
    texts = {}
    for p in people:
        mails = [e for e in system.mailer.emails(to_id=p) if e["decision_id"] == d.decision_id and e["kind"] == "act"]
        texts[p] = " ".join(f"{e['subject']} {e['body']}" for e in mails)

    def item_label(w):
        return f"{w} {ds.work_items[w].deliverable}"

    def check(field_name, fn):
        rows.append({"field": field_name, **{p: fn(p, texts[p]) for p in people}})

    if d.decision_text:
        check("What was decided (the text)", lambda p, t: d.decision_text in t)
    if d.decision_type:
        check("Type of decision", lambda p, t: d.decision_type.lower() in t.lower())
    if d.decider_id:
        check("Who decided", lambda p, t: d.decider_id in t)
    check("Their own work item and what to do",
          lambda p, t: any(item_label(w) in t for w in reach if ds.work_items[w].owner_id == p and ds.work_items[w].is_open))
    check("Other teams' work items in the chain",
          lambda p, t: any(item_label(w) in t for w in reach if ds.work_items[w].owner_id != p))
    return people, rows
