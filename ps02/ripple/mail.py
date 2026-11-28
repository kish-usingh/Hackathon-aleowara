"""Email layer. Default transport is a local outbox (no network, no real addresses).

Every address is synthetic (<id>@ripple.example, a reserved domain that can never be real).
Recipient emails are built ONLY from the stored, already-redacted action row, so an email
cannot carry text its recipient was not cleared to see.
"""
from __future__ import annotations

import os
import smtplib
import sqlite3
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path

from .model import Dataset, now_iso

DOMAIN = "ripple.example"
SENDER = f"Ripple <ripple@{DOMAIN}>"

SCHEMA = """
CREATE TABLE IF NOT EXISTS emails(
  email_id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, kind TEXT NOT NULL,
  decision_id TEXT, action_id INTEGER, to_id TEXT NOT NULL, to_addr TEXT NOT NULL, cc_addrs TEXT NOT NULL DEFAULT '',
  subject TEXT NOT NULL, body TEXT NOT NULL, status TEXT NOT NULL, error TEXT, attempts INTEGER NOT NULL DEFAULT 0);
"""


def address(employee_id: str) -> str:
    return f"{employee_id.lower()}@{DOMAIN}"


def load_mail_map(path: str | Path | None = None) -> dict[str, str]:
    """Optional {employee_id: real address} for teammates who agreed to receive demo mail. CSV with columns employee_id,address."""
    import csv
    import re
    p = path or os.environ.get("RIPPLE_MAIL_MAP")
    if not p or not Path(p).exists():
        return {}
    out = {}
    with Path(p).open(newline="", encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            e, a = (r.get("employee_id") or "").strip(), (r.get("address") or "").strip()
            if e and re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", a):
                out[e] = a
    return out


def _now() -> str:
    return now_iso()


# ------------------------------------------------------------------ transports
class OutboxTransport:
    """Keeps mail local. Optionally also writes one .eml file per message."""
    name = "outbox (simulated, nothing leaves this machine)"

    def __init__(self, directory: str | Path | None = None):
        self.dir = Path(directory) if directory else None
        self.count = 0

    def send(self, msg: EmailMessage) -> None:
        if self.dir:
            self.dir.mkdir(parents=True, exist_ok=True)
            self.count += 1
            (self.dir / f"{self.count:04d}_{msg['To'].split('@')[0]}.eml").write_bytes(bytes(msg))


class SmtpTransport:
    """Real SMTP, opt-in via RIPPLE_MAIL=smtp. Credentials come from the environment only."""

    def __init__(self, host: str, port: int = 587, user: str | None = None, password: str | None = None,
                 starttls: bool = True):
        self.host, self.port, self.user, self.password, self.starttls = host, port, user, password, starttls
        self.name = f"smtp {host}:{port}"

    def send(self, msg: EmailMessage) -> None:
        with smtplib.SMTP(self.host, self.port, timeout=15) as s:
            if self.starttls:
                s.starttls()
            if self.user:
                s.login(self.user, self.password or "")
            s.send_message(msg)


def transport_from_env():
    if os.environ.get("RIPPLE_MAIL", "outbox").lower() == "smtp":
        host = os.environ.get("RIPPLE_SMTP_HOST")
        if not host:
            raise RuntimeError("RIPPLE_MAIL=smtp needs RIPPLE_SMTP_HOST")
        return SmtpTransport(host, int(os.environ.get("RIPPLE_SMTP_PORT", "587")),
                             os.environ.get("RIPPLE_SMTP_USER"), os.environ.get("RIPPLE_SMTP_PASS"),
                             os.environ.get("RIPPLE_SMTP_STARTTLS", "1") != "0")
    return OutboxTransport()


# ------------------------------------------------------------------ mailer
class Mailer:
    def __init__(self, db: sqlite3.Connection, ds: Dataset, transport=None, redirect: str | None = None, address_map: dict | None = None):
        self.db, self.ds = db, ds
        self.map = load_mail_map() if address_map is None else address_map
        self.transport = transport or OutboxTransport()
        # demo safety: send every message to ONE address instead of the synthetic ones
        self.redirect = redirect or os.environ.get("RIPPLE_DEMO_REDIRECT") or None
        db.executescript(SCHEMA)
        db.commit()

    def send(self, kind: str, to_id: str, subject: str, body: str, decision_id: str | None = None,
             action_id: int | None = None, cc_ids: tuple[str, ...] = ()) -> dict:
        cur = self.db.execute(
            """INSERT INTO emails(ts,kind,decision_id,action_id,to_id,to_addr,cc_addrs,subject,body,status)
               VALUES(?,?,?,?,?,?,?,?,?,'queued')""",
            (_now(), kind, decision_id, action_id, to_id, self.map.get(to_id) or address(to_id), ",".join(self.map.get(c) or address(c) for c in cc_ids), subject, body))
        self.db.commit()
        return self._deliver(cur.lastrowid)

    def _deliver(self, email_id: int) -> dict:
        row = self.db.execute("SELECT * FROM emails WHERE email_id=?", (email_id,)).fetchone()
        msg = EmailMessage()
        msg["From"] = SENDER
        msg["To"] = self.redirect or row["to_addr"]
        if row["cc_addrs"] and not self.redirect:
            msg["Cc"] = row["cc_addrs"]
        msg["Subject"] = (f"[to {row['to_id']}] " if self.redirect else "") + row["subject"]
        msg["Date"] = formatdate(localtime=False)
        msg["Message-ID"] = make_msgid(domain=DOMAIN)
        msg["X-Ripple-Kind"] = row["kind"]
        msg.set_content(row["body"])
        try:
            if isinstance(self.transport, SmtpTransport) and not self.redirect and row["to_addr"].endswith("@" + DOMAIN):
                status, err = "simulated", None  # real SMTP is on, but this person has no real mailbox mapped: never send to a made-up address
            else:
                self.transport.send(msg)
                status, err = "sent", None
        except Exception as exc:  # delivery failure must never crash the decision flow
            status, err = "failed", repr(exc)[:300]
        self.db.execute("UPDATE emails SET status=?, error=?, attempts=attempts+1 WHERE email_id=?", (status, err, email_id))
        self.db.commit()
        return self.get(email_id)

    def get(self, email_id: int) -> dict:
        return dict(self.db.execute("SELECT * FROM emails WHERE email_id=?", (email_id,)).fetchone())

    def retry(self, email_id: int) -> dict:
        return self._deliver(email_id)

    def emails(self, to_id: str | None = None, decision_id: str | None = None) -> list[dict]:
        q, args = "SELECT * FROM emails WHERE 1=1", []
        if to_id:
            q += " AND to_id=?"; args.append(to_id)
        if decision_id:
            q += " AND decision_id=?"; args.append(decision_id)
        return [dict(r) for r in self.db.execute(q + " ORDER BY email_id", args)]


# ------------------------------------------------------------------ templates
def who(ds: Dataset, e: str) -> str:
    emp = ds.employees[e]
    return f"{e} ({emp.team} {emp.role})"


def _rings_line(rings: dict[int, list[str]]) -> str:
    return " · ".join(f"ring {k}: {len(v)}" for k, v in sorted(rings.items()))


def approval_request(ds: Dataset, decision, approver: str, pv: dict, drafts: dict | None = None) -> tuple[str, str]:
    people = len(pv["recipients"])
    lines = [f"Hello {who(ds, approver)},", "",
             f"{who(ds, decision.decider_id)} asks you to approve decision {decision.decision_id}.", "",
             f"  Type:        {decision.decision_type}",
             f"  Visibility:  {decision.visibility.title()}",
             f"  About:       {pv['root_label']}",
             f"  Decision:    {decision.decision_text or '(no text)'}", ""]
    if pv["kind"] == "none":
        lines += [f"If approved: nothing would happen ({pv['note']})."]
    else:
        verb = "withdrawn for" if pv["kind"] == "withdraw" else "affected for"
        lines += ["If you approve:",
                  f"  - {sum(len(v) for v in pv['rings'].values())} work items {verb} this decision ({_rings_line({int(k): v for k, v in pv['rings'].items()})})",
                  f"  - {people} people will be emailed: " + ", ".join(who(ds, p) for p in pv["recipients"])]
        if pv["redacted_for"]:
            lines.append(f"  - {len(pv['redacted_for'])} of them have Internal clearance and will get a redacted version: " + ", ".join(pv["redacted_for"]))
        if pv["silenced"]:
            lines.append("  - Not emailed (work already closed): " + ", ".join(f"{w} -> {o}" for w, o in pv["silenced"]))
        lines.append(f"  - {pv['people_total'] - people} of {pv['people_total']} people are not disturbed")
    if drafts:
        from collections import Counter
        from .tiers import TIER_LABEL
        n = Counter(m["tier"] for m in drafts.values())
        lines += ["", f"The decision maker drafted {len(drafts)} different messages: " + ", ".join(f"{n[t]} {TIER_LABEL[t].lower()}" for t in TIER_LABEL if n[t]) + ".",
                  "You can edit any of them. If you change anything, the decision maker is asked to confirm the final text before it is sent."]
    lines += ["", "Nothing is sent until you approve. Open Ripple (Decisions) to review and decide."]
    return f"[Approval needed] Decision {decision.decision_id}: {people} people would be notified", "\n".join(lines)


def submitted_receipt(ds: Dataset, decision, approver: str) -> tuple[str, str]:
    return (f"Decision {decision.decision_id} submitted for approval",
            f"Hello {who(ds, decision.decider_id)},\n\nYour decision {decision.decision_id} is waiting for approval by "
            f"{who(ds, approver)}. Nobody has been notified yet. You will get a confirmation email once it is approved and "
            f"the affected people have been emailed.")


def action_email(ds: Dataset, a: dict) -> tuple[str, str]:
    """Built only from the stored (already redacted) action row."""
    me = who(ds, a["recipient_id"])
    tag = {"act": "Action required", "withdraw": "Withdrawn", "review": "Please review"}[a["kind"]]
    if a["redacted"]:
        subject = f"[{tag}] A confidential decision affects your work ({', '.join(a['work_ids'])})"
    else:
        subject = f"[{tag}] {a['title']}"
    body = [f"Hello {me},", "", a["title"], "", a["body"], "", "Why you are receiving this:"]
    body += [f"  {w}" for w in a["why"]]
    body += ["", f"Reference: action #{a['action_id']}. Please acknowledge in Ripple (My work) within 24 hours so the decision owner can see it is handled; "
                 "after that your manager is copied on a reminder."]
    return subject, "\n".join(body)


def reminder_email(ds: Dataset, a: dict, hours: int) -> tuple[str, str]:
    subject, body = action_email(ds, a)
    return ("[Reminder] " + subject,
            f"This was sent {hours}+ hours ago and is still unacknowledged. Your manager is copied.\n\n" + body)


def rejection_email(ds: Dataset, decision, approver: str, reason: str) -> tuple[str, str]:
    return (f"Decision {decision.decision_id} was not approved",
            f"Hello {who(ds, decision.decider_id)},\n\n{who(ds, approver)} did not approve decision {decision.decision_id}.\n"
            f"Reason: {reason or '(none given)'}\n\nNobody was notified and no work items were touched.")


def confirmation_email(ds: Dataset, decision, approver: str, outcome, sent: list[dict], pv: dict) -> tuple[str, str]:
    people = len(outcome.recipient_ids)
    ok = [e for e in sent if e["status"] == "sent"]
    bad = [e for e in sent if e["status"] != "sent"]
    head = f"Hello {who(ds, decision.decider_id)},\n"
    if outcome.outcome not in ("applied", "reversal_applied"):
        return (f"Decision {decision.decision_id}: nothing was sent",
                f"{head}\nDecision {decision.decision_id} was approved by {who(ds, approver)} but no one needed to be notified "
                f"({outcome.note or outcome.outcome}).")
    kind = "reversal" if outcome.outcome == "reversal_applied" else "decision"
    lines = [head, f"Your {kind} {decision.decision_id} was approved by {who(ds, approver)} and has been carried out.", "",
             "Emails delivered to the affected people BEFORE this confirmation:"]
    for e in sent:
        mark = "sent  " if e["status"] == "sent" else "FAILED"
        red = "  [redacted version]" if "confidential decision" in e["subject"] else ""
        lines.append(f"  [{mark}] {who(ds, e['to_id'])}{red}")
    lines += ["", "Summary:",
              f"  - Work items affected: {sum(len(v) for v in pv['rings'].values())} ({_rings_line({int(k): v for k, v in pv['rings'].items()})})",
              f"  - People emailed: {people} of {pv['people_total']} ({pv['people_total'] - people} not disturbed)"]
    if pv["redacted_for"]:
        lines.append("  - Got a redacted version (details withheld): " + ", ".join(pv["redacted_for"]))
    if pv["silenced"]:
        lines.append("  - Not emailed (work already closed): " + ", ".join(f"{w} -> {o}" for w, o in pv["silenced"]))
    lines.append(f"  - Waiting for acknowledgement: {len(ok)}")
    if bad:
        lines += ["", f"WARNING: {len(bad)} email(s) could not be delivered and will be retried: " + ", ".join(e["to_id"] for e in bad)]
    subj = f"Confirmed: {kind} {decision.decision_id} executed, {people} people notified" + (" (partial delivery)" if bad else "")
    return subj, "\n".join(lines)


def draft_changed_email(ds: Dataset, decision, approver: str, changes: list[dict]) -> tuple[str, str]:
    """To the decision maker: the manager edited some messages. Nothing has been sent; this is the final text, awaiting their confirmation."""
    lines = [f"Hello {who(ds, decision.decider_id)},", "",
             f"{who(ds, approver)} reviewed your drafts for decision {decision.decision_id} and changed {len(changes)} message(s). "
             "NOTHING HAS BEEN SENT. This is the final message for each person. Please confirm in Ripple (My work) so the manager can send them, "
             "or edit them further first.", ""]
    for c in changes:
        lines += [f"To: {who(ds, c['to'])}  [{c['tier_label']}]", "  Before:", *[f"    {x}" for x in c["before"].splitlines()],
                  "  FINAL:", *[f"    {x}" for x in c["after"].splitlines()], ""]
    return f"[Please confirm] {role_of(ds, approver)} changed {len(changes)} message(s) on decision {decision.decision_id}; this is the final text", "\n".join(lines)


def ready_to_send_email(ds: Dataset, decision, author: str, approver: str) -> tuple[str, str]:
    return (f"[Ready to send] {role_of(ds, author)} confirmed the final messages for decision {decision.decision_id}",
            f"Hello {who(ds, approver)},\n\n{who(ds, author)} confirmed the final messages for decision {decision.decision_id}, including your changes. "
            "Open Ripple and approve to send them to the people affected.")


def role_of(ds: Dataset, e: str) -> str:
    emp = ds.employees[e]
    return f"{emp.team} {emp.role}"
