"""The draft cycle: the decision maker drafts per-person messages, the manager reviews them, edits bounce back for confirmation, and only then is anything sent."""
import json
import sqlite3
from dataclasses import replace

import pytest

from ripple import selfcheck
from ripple.system import ApprovalError, RippleSystem

BRIEF = {"what_changed": "Refund window is now 14 days", "start_date": "2026-12-01", "reason": "Saves 12 lakh a year and cuts refund abuse", "full_context_ids": ["E006"]}


@pytest.fixture
def s(ds):
    return RippleSystem(ds)


def dec(mk, i="D1"):
    return replace(mk(decision_id=i, root_work_id="W001", decision_type="Scope change", decision_text="Reduce refund window to 14 days.", decider_id="E003"), status="draft")


def propose(s, mk, **kw):
    return s.propose(dec(mk), approver_id="E004", brief=BRIEF, **kw)


def kinds(s):
    return [(e["kind"], e["to_id"]) for e in s.mailer.emails()]


# ---------------------------------------------------------------- proposing with drafts
def test_proposing_with_a_brief_drafts_a_message_for_every_person_and_sends_nothing(s, mk):
    p = propose(s, mk)
    assert p["state"] == "pending" and len(p["drafts"]["messages"]) == 7 and p["brief"]["what_changed"] == BRIEF["what_changed"]
    assert s.engine.ledger() == []  # nobody affected has been told
    assert kinds(s) == [("approval_request", "E004"), ("submitted", "E003")]
    body = s.mailer.emails(to_id="E004")[0]["body"]
    assert "drafted 7 different messages" in body and "1 full context" in body and "1 fyi only" in body and "5 need to act" in body


def test_without_a_brief_nothing_changes(s, mk):
    p = s.propose(dec(mk), approver_id="E004")
    assert p["drafts"] == {"messages": {}, "log": []} and p["brief"] == {}
    s.approve(p["proposal_id"], "E004")
    assert {a["tier"] for a in s.engine.ledger()} == {"need_to_act"}  # the benchmark-style default


# ---------------------------------------------------------------- the manager does not edit: send directly
def test_approving_unedited_drafts_sends_exactly_those_messages(s, mk):
    p = propose(s, mk)
    drafts = p["drafts"]["messages"]
    r = s.approve(p["proposal_id"], "E004")
    assert r.outcome.outcome == "applied" and not p["drafts"]["messages"]["E012"]["edited"]
    for a in s.engine.ledger():
        assert (a["title"], a["body"], a["tier"]) == (drafts[a["recipient_id"]]["title"], drafts[a["recipient_id"]]["body"], drafts[a["recipient_id"]]["tier"])
    assert {a["recipient_id"]: a["tier"] for a in s.engine.ledger()}["E026"] == "fyi"
    assert kinds(s)[-1] == ("confirmation", "E003")  # still strictly last
    mails = {e["to_id"]: e for e in s.mailer.emails() if e["kind"] == "act"}
    assert "Saves 12 lakh" in mails["E006"]["body"] and "Saves 12 lakh" not in mails["E012"]["body"] and "Saves 12 lakh" not in mails["E026"]["body"]


def test_every_person_really_receives_a_different_message(s, mk):
    p = propose(s, mk)
    s.approve(p["proposal_id"], "E004")
    bodies = [a["body"] for a in s.engine.ledger()]
    assert len(set(bodies)) == len(bodies) == 7
    assert all(selfcheck_ok for selfcheck_ok in [c.passed for c in selfcheck.run(s)])


# ---------------------------------------------------------------- the decision maker edits before sending
def test_the_decision_makers_edits_before_submitting_are_what_gets_sent(s, mk):
    base = s.build_drafts(dec(mk), BRIEF)
    base["E012"]["body"] = "Marketing: please hold the Christmas banner until 1 December.\n\nYour task:\n  1. Pause the banner"
    base["E012"]["edited"] = True
    p = s.propose(dec(mk), approver_id="E004", brief=BRIEF, drafts=base)
    assert p["drafts"]["messages"]["E012"]["edited"] and p["drafts"]["log"][0]["detail"].endswith("edited by the decision maker")
    s.approve(p["proposal_id"], "E004")
    assert next(a for a in s.engine.ledger() if a["recipient_id"] == "E012")["body"].startswith("Marketing: please hold the Christmas banner")


# ---------------------------------------------------------------- the manager edits: back to the decision maker
def test_a_manager_edit_goes_back_to_the_decision_maker_and_sends_nothing(s, mk):
    p = propose(s, mk)
    pid = p["proposal_id"]
    new = p["drafts"]["messages"]["E017"]["body"] + "\nAlso check open tickets from this week."
    q = s.edit_drafts(pid, "E004", {"E017": new})
    assert q["state"] == "awaiting_author" and q["drafts"]["messages"]["E017"]["edited"] and "E004" in q["drafts"]["messages"]["E017"]["edited_by"]
    mail = next(e for e in s.mailer.emails() if e["kind"] == "draft_changed")
    assert mail["to_id"] == "E003" and "NOTHING HAS BEEN SENT" in mail["body"] and "FINAL:" in mail["body"] and "Also check open tickets" in mail["body"]
    assert "Before:" in mail["body"] and "changed 1 message" in mail["body"]
    assert s.engine.ledger() == [] and not [e for e in s.mailer.emails() if e["kind"] == "act"]
    with pytest.raises(ApprovalError, match="waiting for E003 to confirm"):
        s.approve(pid, "E004")  # the manager cannot send until the author has seen the final text


def test_confirm_then_the_manager_sends_the_edited_text(s, mk):
    p = propose(s, mk)
    pid = p["proposal_id"]
    final = p["drafts"]["messages"]["E017"]["body"] + "\nAlso check open tickets from this week."
    s.edit_drafts(pid, "E004", {"E017": final})
    q = s.confirm_drafts(pid, "E003")
    assert q["state"] == "confirmed"
    ready = next(e for e in s.mailer.emails() if e["kind"] == "ready_to_send")
    assert ready["to_id"] == "E004" and "confirmed the final messages" in ready["body"]
    r = s.approve(pid, "E004")
    assert r.outcome.outcome == "applied"
    assert next(a for a in s.engine.ledger() if a["recipient_id"] == "E017")["body"] == final  # exactly the confirmed final text
    assert next(a for a in s.engine.ledger() if a["recipient_id"] == "E012")["body"] == p["drafts"]["messages"]["E012"]["body"]  # untouched ones as drafted
    assert kinds(s)[-1] == ("confirmation", "E003") and s.proposal(pid)["state"] == "approved"
    assert [x["action"] for x in s.proposal(pid)["drafts"]["log"]] == ["drafted", "edited", "confirmed"]


def test_the_decision_maker_can_edit_further_when_the_changes_come_back(s, mk):
    p = propose(s, mk)
    pid = p["proposal_id"]
    s.edit_drafts(pid, "E004", {"E017": "Manager wording."})
    s.edit_drafts(pid, "E003", {"E017": "Decision maker's final wording."})  # the author edits what came back
    assert s.proposal(pid)["state"] == "awaiting_author"  # still needs their confirmation
    s.confirm_drafts(pid, "E003")
    s.approve(pid, "E004")
    assert next(a for a in s.engine.ledger() if a["recipient_id"] == "E017")["body"] == "Decision maker's final wording."


def test_the_manager_can_edit_again_after_confirmation(s, mk):
    p = propose(s, mk)
    pid = p["proposal_id"]
    s.edit_drafts(pid, "E004", {"E017": "First change."})
    s.confirm_drafts(pid, "E003")
    s.edit_drafts(pid, "E004", {"E017": "Second change."})  # another edit sends it back again
    assert s.proposal(pid)["state"] == "awaiting_author" and len([e for e in s.mailer.emails() if e["kind"] == "draft_changed"]) == 2


def test_an_edit_that_changes_nothing_does_nothing(s, mk):
    p = propose(s, mk)
    n = len(s.mailer.emails())
    q = s.edit_drafts(p["proposal_id"], "E004", {"E017": p["drafts"]["messages"]["E017"]["body"]})
    assert q["state"] == "pending" and len(s.mailer.emails()) == n


# ---------------------------------------------------------------- who may do what
def test_only_the_right_people_can_edit_or_confirm(s, mk):
    p = propose(s, mk)
    pid = p["proposal_id"]
    with pytest.raises(ApprovalError, match="cannot edit"):
        s.edit_drafts(pid, "E017", {"E017": "hack"})  # an employee
    with pytest.raises(ApprovalError, match="before sending them for approval, or after"):
        s.edit_drafts(pid, "E003", {"E017": "x"})  # the author, while it is with the manager
    with pytest.raises(ApprovalError, match="nothing waiting"):
        s.confirm_drafts(pid, "E003")
    s.edit_drafts(pid, "E004", {"E017": "y"})
    with pytest.raises(ApprovalError, match="only the decision maker"):
        s.confirm_drafts(pid, "E004")  # the manager cannot confirm on the author's behalf
    with pytest.raises(ApprovalError, match="four-eyes"):
        s.approve(pid, "E003")


def test_reject_works_at_every_open_stage_and_sends_nothing(s, mk):
    for i, stage in enumerate(("pending", "awaiting_author", "confirmed")):
        p = s.propose(dec(mk, f"D{i}"), approver_id="E004", brief=BRIEF)
        if stage != "pending":
            s.edit_drafts(p["proposal_id"], "E004", {"E017": f"x{i}"})
        if stage == "confirmed":
            s.confirm_drafts(p["proposal_id"], "E003")
        s.reject(p["proposal_id"], "E004", "no")
        assert s.proposal(p["proposal_id"])["state"] == "rejected"
    assert s.engine.ledger() == []


# ---------------------------------------------------------------- privacy holds through edits
def test_an_edit_cannot_put_the_private_reason_into_a_lower_tier(s, mk):
    p = propose(s, mk)
    with pytest.raises(ApprovalError, match="E017.*private text"):
        s.edit_drafts(p["proposal_id"], "E004", {"E017": "FYI the reason: Saves 12 lakh a year and cuts refund abuse"})
    assert s.proposal(p["proposal_id"])["state"] == "pending" and not s.proposal(p["proposal_id"])["drafts"]["messages"]["E017"]["edited"]  # refused, not half-applied


def test_a_tampered_draft_is_caught_again_at_send_time(s, mk):
    p = propose(s, mk)
    pid = p["proposal_id"]
    raw = json.loads(s.db.execute("SELECT drafts FROM proposals WHERE proposal_id=?", (pid,)).fetchone()[0])
    raw["messages"]["E012"]["body"] += "\nSaves 12 lakh a year and cuts refund abuse"  # someone edits the database directly
    s.db.execute("UPDATE proposals SET drafts=? WHERE proposal_id=?", (json.dumps(raw), pid))
    s.db.commit()
    with pytest.raises(ApprovalError, match="private text"):
        s.approve(pid, "E004")
    assert s.engine.ledger() == [] and s.engine.message_overrides is None


def test_the_self_check_turns_red_if_a_private_reason_reaches_a_lower_tier(s, mk):
    p = propose(s, mk)
    s.approve(p["proposal_id"], "E004")
    assert all(c.passed for c in selfcheck.run(s))
    s.db.execute("UPDATE actions SET body=body||' Saves 12 lakh a year and cuts refund abuse' WHERE recipient_id='E012'")
    s.db.commit()
    failed = [c.name for c in selfcheck.run(s) if not c.passed]
    assert failed and "private" in failed[0].lower()


# ---------------------------------------------------------------- shared ledger: other sessions notice
def test_other_sessions_notice_every_step(ds, mk, tmp_path):
    db = str(tmp_path / "l.db")
    boss, mgr = RippleSystem(ds, db), RippleSystem(ds, db)
    p = boss.propose(dec(mk), approver_id="E004", brief=BRIEF)
    v = [mgr.version()]
    mgr.edit_drafts(p["proposal_id"], "E004", {"E017": "z"}); v.append(boss.version())
    boss.confirm_drafts(p["proposal_id"], "E003"); v.append(mgr.version())
    assert len(set(v)) == 3  # each step changes what the other person's screen would show
    assert mgr.proposal(p["proposal_id"])["state"] == "confirmed"


def test_an_older_ledger_file_gains_the_new_columns(ds, tmp_path):
    db = str(tmp_path / "old.db")
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE proposals(proposal_id TEXT PRIMARY KEY, decision_id TEXT NOT NULL UNIQUE, proposer_id TEXT NOT NULL, approver_id TEXT NOT NULL, "
                "state TEXT NOT NULL, payload TEXT NOT NULL, preview TEXT NOT NULL, created_at TEXT NOT NULL, decided_at TEXT, decided_by TEXT, reason TEXT)")
    con.commit(); con.close()
    sys2 = RippleSystem(ds, db)
    cols = {r[1] for r in sys2.db.execute("PRAGMA table_info(proposals)")}
    assert {"brief", "drafts"} <= cols
