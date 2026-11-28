"""RippleSystem: propose -> approve (four-eyes) -> email affected people -> confirm to the decision maker.

The benchmark path (Engine.submit on already-Approved decisions) is untouched. This layer only gates
decisions created inside the system and adds email, reminders and delivery tracking.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone

from . import mail
from .auth import Auth
from .intake import Engine, Outcome
from .mail import Mailer
from .model import IST, Dataset, Decision, clearance_level, parse_decision, parse_ts
from .workflow import build_preview, build_reversal_plan, default_approver, eligible_approvers

SCHEMA = """
CREATE TABLE IF NOT EXISTS proposals(
  proposal_id TEXT PRIMARY KEY, decision_id TEXT NOT NULL UNIQUE, proposer_id TEXT NOT NULL, approver_id TEXT NOT NULL,
  state TEXT NOT NULL, payload TEXT NOT NULL, preview TEXT NOT NULL, created_at TEXT NOT NULL,
  decided_at TEXT, decided_by TEXT, reason TEXT, brief TEXT, drafts TEXT);
"""

OPEN_STATES = ("pending", "awaiting_author", "confirmed")  # a proposal that is still being worked on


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
        cols = {r[1] for r in self.db.execute("PRAGMA table_info(proposals)")}
        for c in ("brief", "drafts"):  # older ledger files
            if c not in cols:
                self.db.execute(f"ALTER TABLE proposals ADD COLUMN {c} TEXT")
        self.db.commit()
        self.mailer = Mailer(self.db, ds, transport, redirect)
        self.auth = Auth(self.db)

    # ------------------------------------------------------------ shared workspace
    def version(self) -> tuple:
        """Changes whenever anyone does anything. Other sessions poll this to refresh themselves."""
        q = self.db.execute("SELECT (SELECT COALESCE(MAX(event_id),0) FROM events), (SELECT COUNT(*) FROM emails), (SELECT COUNT(*) FROM proposals), "
                            "(SELECT COALESCE(MAX(updated_at),'') FROM actions), (SELECT COALESCE(MAX(decided_at),'') FROM proposals)").fetchone()
        return tuple(q)

    def clear_workspace(self) -> None:
        """Empty the shared workspace (decisions, tasks, emails, proposals, events). Logins are kept."""
        for t in ("emails", "proposals", "events", "actions", "decisions"):
            self.db.execute(f"DELETE FROM {t}")
        self.db.commit()

    # ------------------------------------------------------------ proposals
    def _next_id(self) -> str:
        """Next free proposal id. Based on the highest existing number, not a row count, so concurrent sessions do not reuse an id."""
        n = self.db.execute("SELECT COALESCE(MAX(CAST(SUBSTR(proposal_id, 3) AS INTEGER)), 0) FROM proposals").fetchone()[0]
        return f"P-{n + 1:04d}"

    def _decision_exists(self, decision_id: str) -> bool:
        return bool(self.db.execute("SELECT 1 FROM proposals WHERE decision_id=?", (decision_id,)).fetchone()
                    or self.engine._row(decision_id))

    def propose(self, decision: Decision, approver_id: str | None = None, brief: dict | None = None, drafts: dict | None = None) -> dict:
        """Submit a decision for approval. Nothing is acted on and nobody but the approver is emailed.

        With a `brief` (what changed, start date, private reason, who gets full context) every affected person gets their OWN drafted message, by tier. `drafts`
        are those messages as the decision maker edited them; without them the default drafts are used. Without a brief the engine's normal messages are used."""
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
        if d.is_reversal and d.reverses_id:
            pv["plan"] = build_reversal_plan(self.ds, self.engine, d.reverses_id)  # who got it, where their task is, what the reversal will do
        brief = dict(brief or {})
        drafts_json = None
        if brief and not d.is_reversal:
            msgs = drafts if drafts is not None else self.build_drafts(d, brief)
            self._validate_drafts(d, brief, msgs)
            drafts_json = json.dumps({"messages": msgs, "log": [{"at": _now().isoformat(timespec="seconds"), "by": d.decider_id, "action": "drafted",
                                                                  "detail": f"{len(msgs)} messages" + (", edited by the decision maker" if any(m.get("edited") for m in msgs.values()) else "")}]})
        for _ in range(12):  # another session may take the id between our read and our write; just take the next one
            pid = self._next_id()
            try:
                self.db.execute("INSERT INTO proposals(proposal_id,decision_id,proposer_id,approver_id,state,payload,preview,created_at,brief,drafts) VALUES(?,?,?,?,?,?,?,?,?,?)",
                                (pid, d.decision_id, d.decider_id, approver, "pending", json.dumps(d.__dict__), json.dumps(pv), _now().isoformat(timespec="seconds"),
                                 json.dumps(brief) if brief else None, drafts_json))
                break
            except sqlite3.IntegrityError as exc:
                self.db.rollback()
                if "decision_id" in str(exc):
                    raise ApprovalError(f"decision id {d.decision_id} is already in use") from exc
        else:  # pragma: no cover
            raise ApprovalError("could not allocate a proposal id, please retry")
        self.engine._event(d.decision_id, "proposed", f"{pid} by {d.decider_id}, approver {approver}")
        self.db.commit()
        s, b = mail.approval_request(self.ds, d, approver, pv, json.loads(drafts_json)["messages"] if drafts_json else None)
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
        p["brief"] = json.loads(p["brief"]) if p.get("brief") else {}
        p["drafts"] = json.loads(p["drafts"]) if p.get("drafts") else {"messages": {}, "log": []}
        return p

    def open_proposals(self) -> list[dict]:
        """Proposals still being worked on: with the manager, back with the decision maker for confirmation, or ready to send."""
        return [p for p in self.proposals() if p["state"] in OPEN_STATES]

    def proposals(self, state: str | None = None) -> list[dict]:
        ids = [r[0] for r in self.db.execute("SELECT proposal_id FROM proposals ORDER BY proposal_id")]
        out = [self.proposal(i) for i in ids]
        return [p for p in out if not state or p["state"] == state]

    # ------------------------------------------------------------ decide
    def _check_approver(self, p: dict, approver_id: str, allowed: tuple = ("pending", "confirmed")):
        if approver_id == p["proposer_id"]:  # who you are is checked before what state the proposal is in
            raise ApprovalError("four-eyes rule: you cannot approve your own decision")
        if p["state"] == "awaiting_author" and "awaiting_author" not in allowed:
            raise ApprovalError(f"waiting for {p['proposer_id']} to confirm the changes to the messages before they can be sent")
        if p["state"] not in allowed:
            raise ApprovalError(f"proposal {p['proposal_id']} is already {p['state']}")
        if approver_id == p["proposer_id"]:
            raise ApprovalError("four-eyes rule: you cannot approve your own decision")
        if approver_id not in eligible_approvers(self.ds, p["decision"]):
            raise ApprovalError(f"{approver_id} is not allowed to approve this decision (needs a manager with sufficient clearance)")

    def reject(self, pid: str, approver_id: str, reason: str = "") -> dict:
        p = self.proposal(pid)
        self._check_approver(p, approver_id, OPEN_STATES)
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
        msgs = p["drafts"].get("messages") or {}
        if msgs:
            self._validate_drafts(d, p["brief"], msgs)  # checked again at send time, whatever happened in between
            self.engine.message_overrides = (d.decision_id, {r: {"tier": m["tier"], "title": m["title"], "body": m["body"]} for r, m in msgs.items()})
        try:
            out = self.engine.submit(d)  # R1-R5 live here
        finally:
            self.engine.message_overrides = None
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

    # ------------------------------------------------------------ drafts: who gets what, edited by the decision maker and the manager
    def build_drafts(self, decision: Decision, brief: dict) -> dict:
        """{recipient: {tier, department, title, body, ...}}: a different message for each person who must be told.

        The private fields are removed by `filter_for_tier` BEFORE the message is written; the writer only ever sees the filtered data. Clearance (R4) still wins:
        an uncleared person on a confidential decision gets the redacted message whatever their tier."""
        from .governance import may_see, render
        from .propagate import propagate, recipients_of
        from .tiers import TIERS, default_tier, filter_for_tier, write_message
        from .translate import TemplateTranslator, context_for
        ds = self.ds
        groups = recipients_of(ds, propagate(ds, decision.root_work_id))
        full_ids, forced = set(brief.get("full_context_ids") or []), brief.get("tiers") or {}
        what = (brief.get("what_changed") or decision.decision_text or "").strip()
        writer = self.engine.translator or TemplateTranslator()
        out = {}
        for rid, items in groups.items():
            ring = min(r.hop for r in items)
            tier = forced.get(rid) or ("full" if rid in full_ids else default_tier(ring))
            tier = tier if tier in TIERS else default_tier(ring)
            redacted = decision.is_confidential and not may_see(ds, rid, True)
            if redacted:
                m = render(ds, decision, rid, items, "act", None, self.engine.translator, None, tier)  # the safe message; no tier can unlock it
                title, body = m.title, m.body
            else:
                work = "; ".join(f"{r.work_id} {ds.work_items[r.work_id].deliverable} (due {ds.work_items[r.work_id].due_date or 'n/a'})" for r in items)
                public = replace(decision, decision_text=what)  # the task wording is derived from the PUBLIC line only
                task = writer.task(context_for(ds, public, rid, items, "act", False, tier))
                person = {"work": work, "headline": task.headline}
                full = {"what_changed": what, "start_date": brief.get("start_date", ""), "reason": brief.get("reason", ""),
                        "decision_text": decision.decision_text or "", "actions": task.steps}
                title, body = write_message(person, filter_for_tier(full, tier), tier)
            emp = ds.employees[rid]
            out[rid] = {"tier": tier, "department": emp.team, "role": emp.role, "title": title, "body": body, "original_title": title, "original_body": body,
                        "redacted": redacted, "ring": ring, "work_ids": [r.work_id for r in items], "edited": False, "edited_by": []}
        return out

    def _validate_drafts(self, decision: Decision, brief: dict, msgs: dict) -> None:
        """No message below Full tier, and no redacted message, may contain the private reason or the decision text. An editor cannot paste a secret into a lower tier."""
        from .tiers import find_leaks, private_terms
        base = private_terms(brief, decision.decision_text)
        for rid, m in msgs.items():
            terms = list(base)
            if m.get("redacted"):
                terms += [t for t in (decision.decision_text, decision.decision_type, decision.decider_id) if t and len(t) >= 4]
            if m["tier"] != "full" or m.get("redacted"):
                bad = find_leaks(m["title"] + "\n" + m["body"], terms)
                if bad:
                    raise ApprovalError(f"The message for {rid} is {'redacted' if m.get('redacted') else m['tier'].replace('_', ' ')} but contains private text "
                                        f"(\"{bad[0][:40]}\"). Remove it, or give that person full context.")

    def edit_drafts(self, pid: str, editor_id: str, edits: dict) -> dict:
        """Edit the drafted messages. The approver's edit sends the proposal back to the decision maker to confirm; nothing is sent."""
        p = self.proposal(pid)
        msgs = p["drafts"].get("messages") or {}
        if not msgs:
            raise ApprovalError("this proposal has no drafted messages to edit")
        as_approver = editor_id == p["approver_id"] or (editor_id != p["proposer_id"] and editor_id in eligible_approvers(self.ds, p["decision"]))
        if as_approver:
            self._check_approver(p, editor_id)
        elif editor_id == p["proposer_id"]:
            if p["state"] != "awaiting_author":
                raise ApprovalError("you can edit the messages before sending them for approval, or after the manager's changes come back to you")
        else:
            raise ApprovalError(f"{editor_id} cannot edit these messages")
        changes = []
        for rid, new in edits.items():
            if rid not in msgs:
                continue
            body = new["body"] if isinstance(new, dict) else new
            title = new.get("title", msgs[rid]["title"]) if isinstance(new, dict) else msgs[rid]["title"]
            if body.strip() == msgs[rid]["body"].strip() and title.strip() == msgs[rid]["title"].strip():
                continue
            changes.append({"to": rid, "tier_label": __import__("ripple.tiers", fromlist=["TIER_LABEL"]).TIER_LABEL[msgs[rid]["tier"]],
                            "before": msgs[rid]["body"], "after": body.strip()})
            msgs[rid].update(title=title.strip(), body=body.strip(), edited=True)
            msgs[rid]["edited_by"] = sorted(set(msgs[rid].get("edited_by", []) + [editor_id]))
        if not changes:
            return p
        self._validate_drafts(p["decision"], p["brief"], msgs)
        p["drafts"]["log"].append({"at": _now().isoformat(timespec="seconds"), "by": editor_id, "action": "edited", "detail": ", ".join(c["to"] for c in changes)})
        new_state = "awaiting_author" if as_approver else p["state"]
        self.db.execute("UPDATE proposals SET drafts=?, state=? WHERE proposal_id=?", (json.dumps(p["drafts"]), new_state, pid))
        self.engine._event(p["decision"].decision_id, "drafts_edited", f"{editor_id} changed {len(changes)} message(s)")
        self.db.commit()
        if as_approver:
            s, b = mail.draft_changed_email(self.ds, p["decision"], editor_id, changes)
            self.mailer.send("draft_changed", p["proposer_id"], s, b, p["decision"].decision_id)
        return self.proposal(pid)

    def confirm_drafts(self, pid: str, author_id: str) -> dict:
        """The decision maker confirms the final messages after the manager's changes. The proposal goes back to the manager to send."""
        p = self.proposal(pid)
        if author_id != p["proposer_id"]:
            raise ApprovalError("only the decision maker can confirm the final messages")
        if p["state"] != "awaiting_author":
            raise ApprovalError("there is nothing waiting for your confirmation")
        p["drafts"]["log"].append({"at": _now().isoformat(timespec="seconds"), "by": author_id, "action": "confirmed", "detail": "final messages"})
        self.db.execute("UPDATE proposals SET drafts=?, state='confirmed' WHERE proposal_id=?", (json.dumps(p["drafts"]), pid))
        self.engine._event(p["decision"].decision_id, "drafts_confirmed", f"{author_id} confirmed the final messages")
        self.db.commit()
        s, b = mail.ready_to_send_email(self.ds, p["decision"], author_id, p["approver_id"])
        self.mailer.send("ready_to_send", p["approver_id"], s, b, p["decision"].decision_id)
        return self.proposal(pid)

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
