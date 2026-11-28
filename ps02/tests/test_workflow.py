"""Approval workflow, email ordering, redaction in email, failure handling, reminders."""
import email
import json
import smtplib
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from ripple import selfcheck
from ripple.evaluate import benchmark
from ripple.mail import OutboxTransport, SmtpTransport, transport_from_env
from ripple.propagate import propagate, rings
from ripple.system import ApprovalError, RippleSystem
from ripple.workflow import default_approver, eligible_approvers


@pytest.fixture
def system(ds):
    return RippleSystem(ds)


def b008(ds, **kw):
    return replace(ds.decisions_by_id["B008"], status="draft", **kw)


def kinds(system, decision_id=None):
    return [(e["kind"], e["to_id"]) for e in system.mailer.emails(decision_id=decision_id)]


# ---------------------------------------------------------------- proposal is silent
def test_proposal_creates_no_actions_and_emails_only_approver_and_author(system, ds):
    p = system.propose(b008(ds))
    assert p["state"] == "pending" and p["approver_id"] == "E028"
    assert system.engine.ledger() == []
    assert kinds(system) == [("approval_request", "E028"), ("submitted", "E030")]


def test_approver_email_contains_impact_preview(system, ds):
    system.propose(b008(ds))
    body = system.mailer.emails(to_id="E028")[0]["body"]
    assert "4 work items" in body and "3 people will be emailed" in body
    assert "W076 -> E017" in body and "27 of 30 people are not disturbed" in body
    assert "Nothing is sent until you approve" in body


# ---------------------------------------------------------------- approver policy
def test_default_approver_is_the_authors_manager(ds):
    assert default_approver(ds, b008(ds)) == "E028"


def test_manager_author_gets_another_eligible_manager(ds):
    d = replace(ds.decisions_by_id["B001"], status="draft", decider_id="E004", visibility="Internal")
    ap = default_approver(ds, d)
    assert ap != "E004" and ds.employees[ap].role == "Manager"


def test_confidential_decisions_need_cleared_approvers(ds):
    assert eligible_approvers(ds, b008(ds)) == ["E019", "E022", "E028"]  # managers with Confidential clearance only
    d = replace(b008(ds), decider_id="E028")
    assert "E028" not in eligible_approvers(ds, d) and set(eligible_approvers(ds, d)) <= {"E019", "E022"}


def test_internal_manager_cannot_approve_confidential(system, ds):
    p = system.propose(b008(ds))
    with pytest.raises(ApprovalError, match="not allowed"):
        system.approve(p["proposal_id"], "E004")
    assert system.engine.ledger() == []


def test_author_cannot_approve_own_decision(system, ds):
    d = replace(ds.decisions_by_id["B001"], status="draft")  # author E006 (not a manager)
    p = system.propose(d)
    with pytest.raises(ApprovalError, match="four-eyes"):
        system.approve(p["proposal_id"], "E006")


def test_explicit_ineligible_approver_rejected_at_proposal(system, ds):
    with pytest.raises(ApprovalError, match="cannot approve"):
        system.propose(b008(ds), approver_id="E006")


def test_bad_proposals(system, ds):
    with pytest.raises(ApprovalError, match="unknown work item"):
        system.propose(b008(ds, root_work_id="W999"))
    with pytest.raises(ApprovalError, match="decision maker"):
        system.propose(b008(ds, decider_id="E999"))
    system.propose(b008(ds))
    with pytest.raises(ApprovalError, match="already in use"):
        system.propose(b008(ds))


# ---------------------------------------------------------------- approval -> emails -> confirmation
def test_approval_emails_recipients_then_confirms_to_decision_maker(system, ds):
    p = system.propose(b008(ds))
    r = system.approve(p["proposal_id"], "E028")
    assert r.outcome.outcome == "applied" and r.outcome.recipient_ids == ["E012", "E015", "E030"]
    order = kinds(system, "B008")
    assert order[-1] == ("confirmation", "E030")
    assert {to for k, to in order if k == "act"} == {"E012", "E015", "E030"}
    ids = [e["email_id"] for e in system.mailer.emails(decision_id="B008")]
    conf = max(e["email_id"] for e in system.mailer.emails(decision_id="B008") if e["kind"] == "confirmation")
    assert all(e["email_id"] < conf for e in system.mailer.emails(decision_id="B008") if e["kind"] == "act")
    assert system.proposal(p["proposal_id"])["state"] == "approved"
    assert len(ids) == 6


def test_approved_path_gives_same_sets_as_benchmark_path(ds):
    via_approval = RippleSystem(ds)
    p = via_approval.propose(b008(ds))
    r = via_approval.approve(p["proposal_id"], "E028")
    direct = RippleSystem(ds).ingest_finalized(ds.decisions_by_id["B008"])
    assert (r.outcome.work_ids, r.outcome.recipient_ids) == (direct.work_ids, direct.recipient_ids)


def test_confirmation_lists_delivery_redaction_and_silenced(system, ds):
    p = system.propose(b008(ds))
    r = system.approve(p["proposal_id"], "E028")
    body = r.confirmation["body"]
    assert "approved by E028" in body and "3 of 30" in body
    assert "E012" in body and "redacted" in body and "W076 -> E017" in body
    assert r.confirmation["to_id"] == "E030"


def test_double_approval_and_approve_after_reject_fail(system, ds):
    p = system.propose(b008(ds))
    system.approve(p["proposal_id"], "E028")
    n = len(system.mailer.emails())
    with pytest.raises(ApprovalError, match="already approved"):
        system.approve(p["proposal_id"], "E028")
    assert len(system.mailer.emails()) == n


def test_rejection_notifies_only_the_author_and_nothing_acts(system, ds):
    p = system.propose(b008(ds))
    system.reject(p["proposal_id"], "E028", "Not now")
    assert system.engine.ledger() == []
    assert kinds(system)[-1] == ("rejection", "E030")
    assert "Not now" in system.mailer.emails(to_id="E030")[-1]["body"]
    with pytest.raises(ApprovalError, match="already rejected"):
        system.approve(p["proposal_id"], "E028")


# ---------------------------------------------------------------- redaction in email
def test_emails_respect_clearance(system, ds):
    p = system.propose(b008(ds))
    system.approve(p["proposal_id"], "E028")
    d = ds.decisions_by_id["B008"]
    for e in system.mailer.emails(decision_id="B008"):
        if e["kind"] != "act":
            continue
        text = e["subject"] + e["body"]
        if e["to_id"] in ("E012", "E015"):  # Internal clearance
            for secret in (d.decision_text, d.decision_type, d.decider_id, "Security review"):
                assert secret not in text, (e["to_id"], secret)
            assert "Review your work item" in text
        else:
            assert d.decision_text in text


# ---------------------------------------------------------------- reversal through approval
def test_reversal_goes_through_approval_and_asks_finished_people_to_undo(system, ds):
    p = system.propose(b008(ds))
    system.approve(p["proposal_id"], "E028")
    a = next(x for x in system.engine.inbox("E012") if x["decision_id"] == "B008")
    assert system.engine.complete(a["action_id"], "E012")  # E012 finished their task
    rp = system.propose_reversal("B008", "E030", "B010")
    assert rp["state"] == "pending" and rp["preview"]["kind"] == "withdraw"
    assert all(x["status"] != "withdrawn" for x in system.engine.ledger())  # not yet
    r = system.approve(rp["proposal_id"], rp["approver_id"])
    assert r.outcome.outcome == "reversal_applied"
    kind_by = {to: k for k, to in kinds(system, "B010") if k in ("review", "withdraw")}
    assert kind_by == {"E012": "review", "E015": "withdraw", "E030": "withdraw"}
    assert kinds(system, "B010")[-1] == ("confirmation", "E030")


def test_reversal_of_unapproved_target_is_noop_with_clear_confirmation(system, ds):
    rp = system.propose_reversal("B009", "E002", "R9")  # B009 is a practice draft
    assert rp["preview"]["kind"] == "none"
    r = system.approve(rp["proposal_id"], rp["approver_id"])
    assert r.outcome.outcome == "reversal_noop" and r.outcome.recipient_ids == []
    assert "nothing was sent" in r.confirmation["subject"]


def test_unknown_reversal_target(system):
    with pytest.raises(ApprovalError, match="unknown decision"):
        system.propose_reversal("ZZZ", "E030")


# ---------------------------------------------------------------- failures and retry
class FlakyTransport(OutboxTransport):
    def __init__(self, fail_for):
        super().__init__()
        self.fail_for = set(fail_for)

    def send(self, msg):
        if msg["To"].split("@")[0].upper() in self.fail_for:
            raise ConnectionError("mailbox unreachable")
        super().send(msg)


def test_failed_delivery_is_reported_and_retried(ds):
    flaky = FlakyTransport({"E015"})
    s = RippleSystem(ds, transport=flaky)
    p = s.propose(b008(ds))
    r = s.approve(p["proposal_id"], "E028")
    bad = [e for e in s.mailer.emails() if e["status"] == "failed"]
    assert [e["to_id"] for e in bad] == ["E015"] and "unreachable" in bad[0]["error"]
    assert "partial delivery" in r.confirmation["subject"] and "WARNING" in r.confirmation["body"]
    assert r.outcome.outcome == "applied" and len(s.engine.ledger()) == 3  # the decision itself still stands
    flaky.fail_for.clear()
    assert s.retry_failed()["resent"] == 1
    assert all(e["status"] == "sent" for e in s.mailer.emails())


def test_interrupted_run_is_recovered(ds, monkeypatch):
    s = RippleSystem(ds)
    p = s.propose(b008(ds))
    real = s._send_action_emails
    monkeypatch.setattr(s, "_send_action_emails", lambda decision_id: [])  # simulate a crash before emailing
    s.approve(p["proposal_id"], "E028")
    assert not [e for e in s.mailer.emails() if e["kind"] == "act"]
    monkeypatch.setattr(s, "_send_action_emails", real)
    assert s.retry_failed()["created"] == 3
    assert s.retry_failed()["created"] == 0  # idempotent


# ---------------------------------------------------------------- transports
def test_outbox_writes_parseable_eml_files(ds, tmp_path):
    s = RippleSystem(ds, transport=OutboxTransport(tmp_path))
    s.approve((p := s.propose(b008(ds)))["proposal_id"], "E028")
    files = sorted(tmp_path.glob("*.eml"))
    assert len(files) == 6
    msg = email.message_from_bytes(files[0].read_bytes())
    assert msg["To"] == "e028@ripple.example" and msg["From"].startswith("Ripple")
    assert msg["X-Ripple-Kind"] == "approval_request"


def test_demo_redirect_sends_everything_to_one_inbox(ds):
    seen = []

    class Spy(OutboxTransport):
        def send(self, msg):
            seen.append((msg["To"], msg["Subject"], msg["Cc"]))

    s = RippleSystem(ds, transport=Spy(), redirect="me@example.org")
    s.approve(s.propose(b008(ds))["proposal_id"], "E028")
    assert {to for to, _, _ in seen} == {"me@example.org"}
    assert any(sub.startswith("[to E012]") for _, sub, _ in seen)
    assert s.mailer.emails()[0]["to_addr"] == "e028@ripple.example"  # DB keeps the true address


def test_smtp_transport_from_env(monkeypatch):
    sent = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout=None): sent["conn"] = (host, port)
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def starttls(self): sent["tls"] = True
        def login(self, u, p): sent["login"] = u
        def send_message(self, m): sent["to"] = m["To"]

    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    monkeypatch.setenv("RIPPLE_MAIL", "smtp")
    monkeypatch.setenv("RIPPLE_SMTP_HOST", "localhost")
    monkeypatch.setenv("RIPPLE_SMTP_PORT", "1025")
    monkeypatch.setenv("RIPPLE_SMTP_USER", "u")
    t = transport_from_env()
    assert isinstance(t, SmtpTransport)
    from email.message import EmailMessage
    m = EmailMessage(); m["To"] = "x@ripple.example"; m.set_content("hi")
    t.send(m)
    assert sent == {"conn": ("localhost", 1025), "tls": True, "login": "u", "to": "x@ripple.example"}


def test_default_transport_is_local_outbox(monkeypatch):
    monkeypatch.delenv("RIPPLE_MAIL", raising=False)
    assert isinstance(transport_from_env(), OutboxTransport)
    monkeypatch.setenv("RIPPLE_MAIL", "smtp")
    monkeypatch.delenv("RIPPLE_SMTP_HOST", raising=False)
    with pytest.raises(RuntimeError):
        transport_from_env()


# ---------------------------------------------------------------- reminders / escalation
def test_overdue_actions_get_one_reminder_copying_the_manager(system, ds):
    system.approve(system.propose(b008(ds))["proposal_id"], "E028")
    a = next(x for x in system.engine.inbox("E012") if x["decision_id"] == "B008")
    system.engine.acknowledge(a["action_id"], "E012")
    soon = datetime.now(timezone.utc) + timedelta(hours=2)
    assert system.remind_overdue(soon, 24) == []
    later = datetime.now(timezone.utc) + timedelta(hours=25)
    sent = system.remind_overdue(later, 24)
    assert {e["to_id"] for e in sent} == {"E015", "E030"}  # E012 already acknowledged
    e015 = next(e for e in sent if e["to_id"] == "E015")
    assert e015["cc_addrs"] == "e013@ripple.example" and e015["subject"].startswith("[Reminder]")
    assert system.remind_overdue(later, 24) == []  # once only


# ---------------------------------------------------------------- the benchmark path is untouched
def test_batch_path_sends_no_email_and_still_scores_perfectly(ds):
    s = RippleSystem(ds)
    outs = [s.ingest_finalized(d) for d in ds.decisions]
    _, summary = benchmark(ds, ds.decisions, outs)
    assert summary["exact_matches"] == 60
    assert s.mailer.emails() == []


# ---------------------------------------------------------------- self-check
def test_selfcheck_passes_on_full_flow(system, ds):
    system.approve(system.propose(b008(ds))["proposal_id"], "E028")
    system.approve((rp := system.propose_reversal("B008", "E030", "B010"))["proposal_id"], rp["approver_id"])
    system.reject(system.propose(replace(ds.decisions_by_id["B001"], status="draft"))["proposal_id"], "E004", "no")
    res = selfcheck.run(system)
    assert len(res) == 8 and all(c.passed for c in res), [c for c in res if not c.passed]


def test_selfcheck_catches_violations(system, ds):
    """Negative controls: each tampering must flip a check to failed."""
    p = system.propose(b008(ds))
    # an action sneaks in for a still-pending proposal
    system.db.execute("INSERT INTO actions(decision_id,recipient_id,kind,status,work_ids,redacted,title,body,why,created_at,updated_at) "
                      "VALUES('B008','E012','act','pending','[\"W074\"]',0,'t','b','[]','x','x')")
    failed = {c.name for c in selfcheck.run(system) if not c.passed}
    assert any("unapproved" in n for n in failed)


def test_selfcheck_catches_leaked_email(system, ds):
    system.approve(system.propose(b008(ds))["proposal_id"], "E028")
    system.db.execute("UPDATE emails SET body=body||' Suspend: Security review for program 08' WHERE to_id='E012' AND kind='act'")
    failed = {c.name for c in selfcheck.run(system) if not c.passed}
    assert any("confidential" in n.lower() for n in failed)


def test_rings_helper(ds):
    assert rings(propagate(ds, "W080")) == {0: ["W080"], 1: ["W074"], 2: ["W075", "W076"]}
