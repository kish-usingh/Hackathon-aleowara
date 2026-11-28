"""RippleSystem: propose -> approve (four-eyes) -> email affected people -> confirm to the decision maker.

The benchmark path (Engine.submit on already-Approved decisions) is untouched. This layer only gates
decisions created inside the system and adds email, reminders and delivery tracking.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone

from . import mail
from .intake import Engine, Outcome
from .mail import Mailer
from .model import IST, Dataset, Decision, clearance_level, parse_decision, parse_ts
from .workflow import build_preview, default_approver, eligible_approvers

SCHEMA = """
CREATE TABLE IF NOT EXISTS proposals(
  proposal_id TEXT PRIMARY KEY, decision_id TEXT NOT NULL UNIQUE, proposer_id TEXT NOT NULL, approver_id TEXT NOT NULL,
  state TEXT NOT NULL, payload TEXT NOT NULL, preview TEXT NOT NULL, created_at TEXT NOT NULL,
  decided_at TEXT, decided_by TEXT, reason TEXT);
"""


def _now() -> datetime:
    return datetime.now(IST)


def _parse(ts: str) -> datetime:
    return parse_ts(ts)


@dataclass
class Result:
    proposal_id: str
    outcome: Outcome | None = None
    recipient_emails: list[dict] = field(default_factory=list)
    confirmation: dict | None = None


class ApprovalError(ValueError):
    pass


class RippleSystem:
    def __init__(self, ds: Dataset, db_path: str = ":memory:", *, transport=None, redirect: str | None = None, fresh: bool = False, translator=None):
        self.ds = ds
        self.engine = Engine(ds, db_path, fresh=fresh, translator=translator)
        self.db = self.engine.db
        self.db.executescript(SCHEMA)
        self.db.commit()
        self.mailer = Mailer(self.db, ds, transport, redirect)

    # ------------------------------------------------------------ proposals
    def _next_id(self) -> str:
        n = self.db.execute("SELECT COUNT(*) FROM proposals").fetchone()[0]
        return f"P-{n + 1:04d}"

    def _decision_exists(self, decision_id: str) -> bool:
        return bool(self.db.execute("SELECT 1 FROM proposals WHERE decision_id=?", (decision_id,)).fetchone()
                    or self.engine._row(decision_id))

    def propose(self, decision: Decision, approver_id: str | None = None) -> dict:
        """Submit a decision for approval. Nothing is acted on and nobody but the approver is emailed."""
        d = replace(decision, status="draft")
        if not d.decider_id or d.decider_id not in self.ds.employees:
            raise ApprovalError("decision maker is unknown")
        if self._decision_exists(d.decision_id):
            raise ApprovalError(f"decision id {d.decision_id} is already in use")
        if d.is_reversal and not d.reverses_id:
            raise ApprovalError("a reversal must name the decision it reverses")
        if not d.is_reversal and (not d.root_work_id or d.root_work_id not in self.ds.work_items):
            raise ApprovalError(f"unknown work item {d.root_work_id!r}")
        ok = eligible_approvers(self.ds, d)
        approver = approver_id or default_approver(self.ds, d)
        if approver not in ok:
            raise ApprovalError(f"{approver} cannot approve this decision (must be a manager, not the decision maker, "
                                f"cleared for {d.visibility})")
        pv = build_preview(self.ds, self.engine, d).to_dict()
        pid = self._next_id()
        self.db.execute("INSERT INTO proposals VALUES(?,?,?,?,?,?,?,?,NULL,NULL,NULL)",
                        (pid, d.decision_id, d.decider_id, approver, "pending", json.dumps(d.__dict__), json.dumps(pv), _now().isoformat(timespec="seconds")))
        self.engine._event(d.decision_id, "proposed", f"{pid} by {d.decider_id}, approver {approver}")
        self.db.commit()
        s, b = mail.approval_request(self.ds, d, approver, pv)
        self.mailer.send("approval_request", approver, s, b, d.decision_id)
        s, b = mail.submitted_receipt(self.ds, d, approver)
        self.mailer.send("submitted", d.decider_id, s, b, d.decision_id)
        return self.proposal(pid)

    def propose_reversal(self, target_id: str, proposer_id: str, decision_id: str | None = None, text: str = "") -> dict:
        t = self.engine._row(target_id)
        known = self.ds.decisions_by_id.get(target_id)
        if t is None and not known:
            raise ApprovalError(f"unknown decision {target_id}")
        base = Decision(**json.loads(t["payload"])) if t else known
        d = parse_decision({"decision_id": decision_id or f"R-{target_id}", "timestamp": None, "program_id": base.program_id,
                            "root_work_id": base.root_work_id, "decider_id": proposer_id, "decision_type": "Reverse",
                            "status": "draft", "visibility": base.visibility, "reverses_id": target_id,
                            "decision_text": text or f"Reverse {target_id} and withdraw prior instructions."})
        return self.propose(d)

    def proposal(self, pid: str) -> dict:
        r = self.db.execute("SELECT * FROM proposals WHERE proposal_id=?", (pid,)).fetchone()
        if not r:
            raise ApprovalError(f"unknown proposal {pid}")
        p = dict(r)
        p["decision"] = Decision(**json.loads(p.pop("payload")))
        p["preview"] = json.loads(p["preview"])
        return p

    def proposals(self, state: str | None = None) -> list[dict]:
        ids = [r[0] for r in self.db.execute("SELECT proposal_id FROM proposals ORDER BY proposal_id")]
        out = [self.proposal(i) for i in ids]
        return [p for p in out if not state or p["state"] == state]

    # ------------------------------------------------------------ decide
    def _check_approver(self, p: dict, approver_id: str):
        if p["state"] != "pending":
            raise ApprovalError(f"proposal {p['proposal_id']} is already {p['state']}")
        if approver_id == p["proposer_id"]:
            raise ApprovalError("four-eyes rule: you cannot approve your own decision")
        if approver_id not in eligible_approvers(self.ds, p["decision"]):
            raise ApprovalError(f"{approver_id} is not allowed to approve this decision (needs a manager with sufficient clearance)")

    def reject(self, pid: str, approver_id: str, reason: str = "") -> dict:
        p = self.proposal(pid)
        self._check_approver(p, approver_id)
        self.db.execute("UPDATE proposals SET state='rejected', decided_by=?, decided_at=?, reason=? WHERE proposal_id=?",
                        (approver_id, _now().isoformat(timespec="seconds"), reason, pid))
        self.engine._event(p["decision"].decision_id, "rejected_by_approver", f"{approver_id}: {reason}")
        self.db.commit()
        s, b = mail.rejection_email(self.ds, p["decision"], approver_id, reason)
        self.mailer.send("rejection", p["decision"].decider_id, s, b, p["decision"].decision_id)
        return self.proposal(pid)

    def approve(self, pid: str, approver_id: str) -> Result:
        p = self.proposal(pid)
        self._check_approver(p, approver_id)
        d = replace(p["decision"], status="approved", timestamp=_now().isoformat(timespec="seconds"))  # effective from approval
        out = self.engine.submit(d)  # R1-R5 live here
        if out.outcome == "rejected":
            state = "failed"
        else:
            state = "approved"
        self.db.execute("UPDATE proposals SET state=?, decided_by=?, decided_at=?, reason=? WHERE proposal_id=?",
                        (state, approver_id, _now().isoformat(timespec="seconds"), out.note if state == "failed" else None, pid))
        self.engine._event(d.decision_id, "approved_by_approver", f"{approver_id} -> {out.outcome}")
        self.db.commit()
        res = Result(pid, out)
        res.recipient_emails = self._send_action_emails(d.decision_id)
        pv = build_preview_from_outcome(self, d, out, p["preview"])
        s, b = mail.confirmation_email(self.ds, d, approver_id, out, res.recipient_emails, pv)
        res.confirmation = self.mailer.send("confirmation", d.decider_id, s, b, d.decision_id)  # strictly AFTER recipient emails
        return res

    def _send_action_emails(self, decision_id: str) -> list[dict]:
        sent = []
        have = {e["action_id"] for e in self.mailer.emails(decision_id=decision_id) if e["action_id"]}
        for a in self.engine.ledger():
            if a["decision_id"] == decision_id and a["action_id"] not in have:
                s, b = mail.action_email(self.ds, a)
                sent.append(self.mailer.send(a["kind"], a["recipient_id"], s, b, decision_id, a["action_id"]))
        return sent

    # ------------------------------------------------------------ batch / history
    def ingest_finalized(self, d: Decision) -> Outcome:
        """Benchmark/historical path: the decision is already approved elsewhere. No emails."""
        return self.engine.submit(d)

    # ------------------------------------------------------------ reliability
    def retry_failed(self) -> dict:
        """Resend failed emails and send any action emails an interrupted run never queued."""
        resent = 0
        for e in self.mailer.emails():
            if e["status"] == "failed":
                resent += self.mailer.retry(e["email_id"])["status"] == "sent"
        created = 0
        for p in self.proposals("approved"):
            created += len(self._send_action_emails(p["decision"].decision_id))
        return {"resent": resent, "created": created}

    def _may_copy(self, a: dict, manager_id: str) -> bool:
        """A manager may be copied only if the text the recipient got is redacted, or the decision is not confidential, or the manager is cleared."""
        if a["redacted"]:
            return True
        row = self.engine._row(a["decision_id"])
        conf = False
        if row is not None:
            d = Decision(**json.loads(row["payload"]))
            conf = d.is_confidential
            if d.reverses_id and (t := self.engine._row(d.reverses_id)) is not None:
                conf = conf or Decision(**json.loads(t["payload"])).is_confidential
        return (not conf) or clearance_level(self.ds.employees[manager_id].clearance) >= 1

    def remind_overdue(self, now: datetime | None = None, after_hours: int = 24) -> list[dict]:
        """Unacknowledged actions older than `after_hours` get one reminder, copying the manager."""
        now = now or _now()
        done = {e["action_id"] for e in self.mailer.emails() if e["kind"] == "reminder"}
        sent = []
        for a in self.engine.ledger():
            if a["status"] != "pending" or a["action_id"] in done:
                continue
            if now - _parse(a["created_at"]) < timedelta(hours=after_hours):
                continue
            mgr = self.ds.employees[a["recipient_id"]].manager_id
            if mgr and not self._may_copy(a, mgr):  # never widen disclosure: skip the cc, record why
                self.engine._event(a["decision_id"], "reminder_cc_skipped", f"{mgr} is not cleared for action {a['action_id']}")
                mgr = None
            s, b = mail.reminder_email(self.ds, a, after_hours)
            sent.append(self.mailer.send("reminder", a["recipient_id"], s, b, a["decision_id"], a["action_id"], (mgr,) if mgr else ()))
        return sent


def build_preview_from_outcome(system: RippleSystem, d: Decision, out: Outcome, stored_preview: dict) -> dict:
    """Use the preview made at proposal time, but with the real recipients now that the engine has run."""
    pv = dict(stored_preview)
    if out.outcome in ("applied", "reversal_applied"):
        pv["recipients"] = {r: pv["recipients"].get(r, []) for r in out.recipient_ids} or pv["recipients"]
    return pv
