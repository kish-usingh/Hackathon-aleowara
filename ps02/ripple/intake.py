"""Decision intake state machine + SQLite action ledger (R1, R3, R5)."""
from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone

from .governance import render
from .model import Dataset, Decision, now_iso
from .propagate import propagate, recipients_of

SCHEMA = """
CREATE TABLE IF NOT EXISTS decisions(
  decision_id TEXT PRIMARY KEY, seq INTEGER NOT NULL, state TEXT NOT NULL,
  payload TEXT NOT NULL, work_ids TEXT NOT NULL DEFAULT '[]',
  recipient_ids TEXT NOT NULL DEFAULT '[]', reversed_by TEXT, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS actions(
  action_id INTEGER PRIMARY KEY AUTOINCREMENT, decision_id TEXT NOT NULL, recipient_id TEXT NOT NULL,
  kind TEXT NOT NULL, status TEXT NOT NULL, work_ids TEXT NOT NULL, redacted INTEGER NOT NULL,
  title TEXT NOT NULL, body TEXT NOT NULL, why TEXT NOT NULL,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, acknowledged_at TEXT, withdrawn_by TEXT, completed_at TEXT);
CREATE TABLE IF NOT EXISTS events(
  event_id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, decision_id TEXT, event TEXT NOT NULL, detail TEXT);
"""

# decision states
DRAFT, APPROVED, REVERSED, REVERSAL, REJECTED = "draft", "approved", "reversed", "reversal", "rejected"


def _now() -> str:
    return now_iso()


@dataclass
class Outcome:
    decision_id: str
    outcome: str  # machine code, see OUTCOMES
    work_ids: list[str] = field(default_factory=list)
    recipient_ids: list[str] = field(default_factory=list)
    note: str = ""


OUTCOMES = {
    "draft_logged": "Draft recorded; no work items, no notifications (R1).",
    "applied": "Approved decision propagated; actions created.",
    "duplicate": "Decision ID already processed; no new actions (idempotent).",
    "reversal_applied": "Referenced actions withdrawn; withdrawal notices created (R5).",
    "reversal_noop": "Reversal had nothing to withdraw.",
    "rejected": "Decision could not be processed; nothing sent.",
}


class Engine:
    def __init__(
        self,
        ds: Dataset,
        db_path: str = ":memory:",
        *,
        fresh: bool = False,
        translator=None,
        open_work_only: bool = False,
        exclude_decider: bool = False,
        add_decider_manager: bool = False,
        reverse_draft_returns_scope: bool = False,
    ):
        self.ds = ds
        self.translator = translator  # optional: department-specific task wording (never changes who is told)
        self.open_work_only = open_work_only
        self.exclude_decider = exclude_decider
        self.add_decider_manager = add_decider_manager
        self.reverse_draft_returns_scope = reverse_draft_returns_scope
        if fresh and db_path != ":memory:":
            import os
            for suffix in ("", "-wal", "-shm"):
                if os.path.exists(db_path + suffix):
                    os.remove(db_path + suffix)
        self.db = sqlite3.connect(db_path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        if "completed_at" not in {r[1] for r in self.db.execute("PRAGMA table_info(actions)")}:  # older ledger files
            self.db.execute("ALTER TABLE actions ADD COLUMN completed_at TEXT")
        self.db.commit()

    # ---- helpers -------------------------------------------------------------------------
    def _event(self, decision_id, event, detail=""):
        self.db.execute("INSERT INTO events(ts,decision_id,event,detail) VALUES(?,?,?,?)",
                        (_now(), decision_id, event, detail))

    def _row(self, decision_id):
        return self.db.execute("SELECT * FROM decisions WHERE decision_id=?", (decision_id,)).fetchone()

    def _save(self, d: Decision, state: str, work_ids=(), recipients=()):
        seq = self.db.execute("SELECT COALESCE(MAX(seq),0)+1 FROM decisions").fetchone()[0]
        payload = json.dumps(d.__dict__)
        self.db.execute(
            """INSERT INTO decisions(decision_id,seq,state,payload,work_ids,recipient_ids,updated_at)
               VALUES(?,?,?,?,?,?,?)
               ON CONFLICT(decision_id) DO UPDATE SET state=excluded.state, payload=excluded.payload,
               work_ids=excluded.work_ids, recipient_ids=excluded.recipient_ids, updated_at=excluded.updated_at""",
            (d.decision_id, seq, state, payload, json.dumps(list(work_ids)), json.dumps(list(recipients)), _now()))

    def _stored(self, row, outcome, note="") -> Outcome:
        return Outcome(row["decision_id"], outcome, json.loads(row["work_ids"]),
                       json.loads(row["recipient_ids"]), note)

    def _stamp(self, d: Decision) -> str:
        return d.timestamp or _now()

    def _add_action(self, d: Decision, recipient, kind, items, confidential=None, subject: Decision | None = None):
        msg = render(self.ds, d, recipient, items, kind, confidential, self.translator, subject)
        ts = self._stamp(d)
        self.db.execute(
            """INSERT INTO actions(decision_id,recipient_id,kind,status,work_ids,redacted,title,body,why,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (d.decision_id, recipient, kind, "pending", json.dumps(msg.work_ids), int(msg.redacted),
             msg.title, msg.body, json.dumps(msg.why), ts, ts))

    # ---- public API ----------------------------------------------------------------------
    def submit(self, d: Decision) -> Outcome:
        """Process one decision. Safe to call repeatedly; wrapped in a transaction."""
        try:
            out = self._submit(d)
            self.db.commit()
            return out
        except Exception as exc:  # never leave a half-written decision behind
            self.db.rollback()
            self.db.execute("INSERT INTO events(ts,decision_id,event,detail) VALUES(?,?,?,?)",
                            (_now(), d.decision_id, "error", repr(exc)))
            self.db.commit()
            return Outcome(d.decision_id, "rejected", note=f"internal error: {exc!r}")

    def _infer_target(self, d: Decision) -> Decision:
        """A 'Reverse' decision with a blank reverses_id but a text like 'reverse B008 ...' names its target in words. Use it only if unambiguous."""
        if d.reverses_id or (d.decision_type or "").strip().lower() != "reverse" or not d.decision_text:
            return d
        known = set(self.ds.decisions_by_id) | {r["decision_id"] for r in self.db.execute("SELECT decision_id FROM decisions")}
        found = [t for t in re.findall(r"[A-Za-z]{1,4}-?\d{1,5}", d.decision_text) if t in known and t != d.decision_id]
        if len(set(found)) == 1:
            self._event(d.decision_id, "inferred_target", found[0])
            return replace(d, reverses_id=found[0])
        return d

    def _submit(self, d: Decision) -> Outcome:
        d = self._infer_target(d)
        row = self._row(d.decision_id)
        if d.is_reversal:
            return self._reversal(d, row)
        if not d.is_approved:  # R1: drafts (and any non-approved status) never act
            if row and row["state"] in (APPROVED, REVERSED):
                self._event(d.decision_id, "ignored_downgrade", f"status={d.status!r} after approval")
                return self._stored(row, "duplicate", "already approved; later non-approved status ignored")
            if not row:
                self._save(d, DRAFT)
                self._event(d.decision_id, "draft_logged")
            return Outcome(d.decision_id, "draft_logged", note=OUTCOMES["draft_logged"])
        if row and row["state"] in (APPROVED, REVERSED, REVERSAL):
            self._event(d.decision_id, "duplicate_approval")
            return self._stored(row, "duplicate")
        return self._apply(d)

    def _apply(self, d: Decision) -> Outcome:
        if not d.root_work_id or d.root_work_id not in self.ds.work_items:
            self._save(d, REJECTED)
            self._event(d.decision_id, "rejected", f"unknown root_work_id {d.root_work_id!r}")
            return Outcome(d.decision_id, "rejected", note=f"unknown root work item {d.root_work_id!r}")
        impact = propagate(self.ds, d.root_work_id)
        groups = recipients_of(
            self.ds,
            impact,
            exclude_decider=d.decider_id if self.exclude_decider else None,
            add_decider_manager_for=d.decider_id if self.add_decider_manager else None,
        )
        work_ids = [w for w in impact.work_ids if self.ds.work_items[w].is_open] if self.open_work_only else impact.work_ids
        for rid, items in groups.items():  # one consolidated action per recipient (dedupe)
            self._add_action(d, rid, "act", items)
        self._save(d, APPROVED, work_ids, groups.keys())
        self._event(d.decision_id, "applied", f"{len(work_ids)} items, {len(groups)} recipients")
        return Outcome(d.decision_id, "applied", work_ids, list(groups))

    def _reversal(self, d: Decision, row) -> Outcome:
        if row and row["state"] == REVERSAL:
            return self._stored(row, "duplicate")
        if not d.is_approved:  # a draft reversal does nothing
            if not row:
                self._save(d, DRAFT)
                self._event(d.decision_id, "draft_logged", "draft reversal")
            return Outcome(d.decision_id, "draft_logged", note="Draft reversal: nothing withdrawn.")
        target_id = d.reverses_id
        if not target_id:
            self._save(d, REJECTED)
            self._event(d.decision_id, "rejected", "reversal without reverses_id")
            return Outcome(d.decision_id, "rejected", note="reversal names no target decision")
        trow = self._row(target_id)
        if trow is None:
            known = self.ds.decisions_by_id.get(target_id)
            if known and known.is_approved and not known.is_reversal:
                # the target is a published decision we have not processed yet: replay it first
                self._event(target_id, "implicit_replay", f"needed by reversal {d.decision_id}")
                self._apply(known)
                trow = self._row(target_id)
            elif known:  # published but never took effect (draft, or itself a reversal): nothing to withdraw
                reason = "target is itself a reversal" if known.is_reversal else "target was only a draft"
                self._save(d, REVERSAL)
                self._event(d.decision_id, "reversal_noop", reason)
                return Outcome(d.decision_id, "reversal_noop", note=reason)
        if trow is None:
            self._save(d, REJECTED)
            self._event(d.decision_id, "rejected", f"unknown target {target_id}")
            return Outcome(d.decision_id, "rejected", note=f"reversal target {target_id} not found")
        state = trow["state"]
        if state != APPROVED:
            if state == DRAFT and self.reverse_draft_returns_scope:
                target = Decision(**json.loads(trow["payload"]))
                if target.root_work_id and target.root_work_id in self.ds.work_items:
                    imp = propagate(self.ds, target.root_work_id)
                    groups = recipients_of(
                        self.ds,
                        imp,
                        exclude_decider=target.decider_id if self.exclude_decider else None,
                        add_decider_manager_for=target.decider_id if self.add_decider_manager else None,
                    )
                    wids = [w for w in imp.work_ids if self.ds.work_items[w].is_open] if self.open_work_only else imp.work_ids
                    recips = list(groups)
                    self._save(d, REVERSAL, wids, recips)
                    return Outcome(d.decision_id, "reversal_applied", wids, recips, note="draft target scope returned")
            reason = {DRAFT: "target was only a draft", REVERSED: "target already reversed",
                      REVERSAL: "target is itself a reversal", REJECTED: "target was rejected"}[state]
            self._save(d, REVERSAL)
            self._event(d.decision_id, "reversal_noop", reason)
            return Outcome(d.decision_id, "reversal_noop", note=reason)

        target = Decision(**json.loads(trow["payload"]))
        work_ids = json.loads(trow["work_ids"])
        impact_by = {r.work_id: r for r in propagate(self.ds, target.root_work_id).reached}  # same scope
        live = self.db.execute(
            "SELECT * FROM actions WHERE decision_id=? AND kind='act' AND status IN ('pending','acknowledged','done')",
            (target_id,)).fetchall()
        recipients = []
        conf = d.is_confidential or target.is_confidential
        for a in live:
            was_ack = a["status"] in ("acknowledged", "done")  # they may already have acted: ask them to undo
            self.db.execute("UPDATE actions SET status='withdrawn', updated_at=?, withdrawn_by=? WHERE action_id=?",
                            (self._stamp(d), d.decision_id, a["action_id"]))
            items = [impact_by[w] for w in json.loads(a["work_ids"])]
            self._add_action(d, a["recipient_id"], "review" if was_ack else "withdraw", items, conf, target)
            recipients.append(a["recipient_id"])
        self.db.execute("UPDATE decisions SET state=?, reversed_by=?, updated_at=? WHERE decision_id=?",
                        (REVERSED, d.decision_id, _now(), target_id))
        self._save(d, REVERSAL, work_ids, sorted(set(recipients)))
        self._event(d.decision_id, "reversal_applied", f"target={target_id} withdrew {len(live)} actions")
        return Outcome(d.decision_id, "reversal_applied", work_ids, sorted(set(recipients)))

    def acknowledge(self, action_id: int, employee_id: str) -> bool:
        a = self.db.execute("SELECT * FROM actions WHERE action_id=?", (action_id,)).fetchone()
        if not a or a["recipient_id"] != employee_id or a["status"] != "pending":
            return False  # unknown, someone else's, withdrawn or already acknowledged
        ts = _now()
        self.db.execute("UPDATE actions SET status='acknowledged', acknowledged_at=?, updated_at=? WHERE action_id=?",
                        (ts, ts, action_id))
        self._event(a["decision_id"], "acknowledged", f"{employee_id} action {action_id}")
        self.db.commit()
        return True

    def complete(self, action_id: int, employee_id: str) -> bool:
        """The recipient says their task is finished. Allowed from pending or acknowledged, only for their own live action."""
        a = self.db.execute("SELECT * FROM actions WHERE action_id=?", (action_id,)).fetchone()
        if not a or a["recipient_id"] != employee_id or a["status"] not in ("pending", "acknowledged") or a["kind"] != "act":
            return False
        ts = _now()
        self.db.execute("UPDATE actions SET status='done', completed_at=?, updated_at=?, acknowledged_at=COALESCE(acknowledged_at, ?) WHERE action_id=?",
                        (ts, ts, ts, action_id))
        self._event(a["decision_id"], "completed", f"{employee_id} action {action_id}")
        self.db.commit()
        return True

    # ---- read side -----------------------------------------------------------------------
    def inbox(self, employee_id: str) -> list[dict]:
        rows = self.db.execute("SELECT * FROM actions WHERE recipient_id=? ORDER BY action_id", (employee_id,)).fetchall()
        return [self._action_dict(r) for r in rows]

    def ledger(self) -> list[dict]:
        return [self._action_dict(r) for r in self.db.execute("SELECT * FROM actions ORDER BY action_id")]

    def events(self) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM events ORDER BY event_id")]

    def decision_states(self) -> dict[str, str]:
        return {r["decision_id"]: r["state"] for r in self.db.execute("SELECT decision_id,state FROM decisions")}

    @staticmethod
    def _action_dict(r) -> dict:
        d = dict(r)
        d["work_ids"] = json.loads(d["work_ids"])
        d["why"] = json.loads(d["why"])
        d["redacted"] = bool(d["redacted"])
        return d

    def run_sequence(self, decisions: list[Decision]) -> list[Outcome]:
        return [self.submit(d) for d in decisions]
