"""Reversal done right: only people who got the original are touched, and each gets what fits where their task stands."""
from dataclasses import replace

import pytest

from ripple.system import RippleSystem
from ripple.translate import TemplateTranslator
from ripple.workflow import build_reversal_plan

BRIEF = {"what_changed": "Security review paused", "start_date": "2026-12-01", "reason": "Because of a private budget cut"}


@pytest.fixture
def s(ds):
    return RippleSystem(ds, translator=TemplateTranslator())


def approved_b008(s, ds, brief=None):
    d = replace(ds.decisions_by_id["B008"], status="draft")
    p = s.propose(d, brief=brief)
    s.approve(p["proposal_id"], p["approver_id"])
    return p


def act(s, emp):
    return next(a for a in s.engine.ledger() if a["decision_id"] == "B008" and a["recipient_id"] == emp)


def test_the_plan_covers_every_case_in_the_spec(s, ds):
    approved_b008(s, ds)
    s.engine.complete(act(s, "E015")["action_id"], "E015")  # E015 finished
    s.engine.acknowledge(act(s, "E030")["action_id"], "E030")  # E030 saw it only; E012 has not started; E017 owns CLOSED W076
    plan = {r["person"]: r for r in build_reversal_plan(ds, s.engine, "B008")}
    assert plan["E012"]["received_original"] == "yes" and plan["E012"]["task_status"] == "not started" and "cancelled" in plan["E012"]["on_reversal"]
    assert plan["E015"]["task_status"] == "done" and plan["E015"]["on_reversal"] == "New UNDO task"
    assert plan["E030"]["task_status"] == "seen, not finished" and "stop notice" in plan["E030"]["on_reversal"]
    assert plan["E017"]["received_original"] == "no" and plan["E017"]["on_reversal"].startswith("Nothing is sent") and "already closed" in plan["E017"]["on_reversal"]
    assert set(plan) == {"E012", "E015", "E030", "E017"}  # everyone who owns work in the scope, and nobody else


def test_what_the_plan_says_is_what_the_reversal_does(s, ds):
    """The plan is only worth showing if it is true. Run the real reversal and compare, person by person."""
    approved_b008(s, ds)
    s.engine.complete(act(s, "E015")["action_id"], "E015")
    s.engine.acknowledge(act(s, "E030")["action_id"], "E030")
    plan = {r["person"]: r for r in build_reversal_plan(ds, s.engine, "B008")}
    rp = s.propose_reversal("B008", "E030", "B010")
    assert {r["person"]: r["on_reversal"] for r in rp["preview"]["plan"]} == {k: v["on_reversal"] for k, v in plan.items()}  # stored with the proposal
    s.approve(rp["proposal_id"], rp["approver_id"])
    sent = {a["recipient_id"]: a for a in s.engine.ledger() if a["decision_id"] == "B010"}
    assert set(sent) == {"E012", "E015", "E030"}  # the never-received person got nothing at all
    assert "E017" not in {a["recipient_id"] for a in s.engine.ledger()}
    assert sent["E015"]["kind"] == "review" and "Undo what you changed" in sent["E015"]["body"] and "Stand down" not in sent["E015"]["body"]  # done -> UNDO task (redacted: E015 is uncleared)
    assert sent["E012"]["kind"] == "withdraw" and "stand down" in sent["E012"]["body"].lower()  # not started -> short notice
    assert sent["E030"]["kind"] == "withdraw" and "stop" in sent["E030"]["body"].lower()  # seen only -> short stop notice
    assert {act(s, e)["status"] for e in ("E012", "E015", "E030")} == {"withdrawn"}  # every original task is closed off


def test_the_undo_task_is_a_real_task_that_can_be_finished(s, ds):
    approved_b008(s, ds)
    s.engine.complete(act(s, "E015")["action_id"], "E015")
    rp = s.propose_reversal("B008", "E030", "B010")
    s.approve(rp["proposal_id"], rp["approver_id"])
    undo = next(a for a in s.engine.inbox("E015") if a["decision_id"] == "B010")
    assert s.engine.complete(undo["action_id"], "E015")
    assert next(a for a in s.engine.inbox("E015") if a["decision_id"] == "B010")["status"] == "done"


def test_fyi_people_get_one_line_whatever_their_status(s, ds):
    d = replace(ds.decisions_by_id["B008"], status="draft", visibility="internal", decision_type="Suspend")
    p = s.propose(d, brief={**BRIEF, "tiers": {"E015": "fyi", "E012": "fyi"}})
    s.approve(p["proposal_id"], p["approver_id"])
    assert {a["recipient_id"]: a["tier"] for a in s.engine.ledger()}["E015"] == "fyi"
    s.engine.complete(act(s, "E015")["action_id"], "E015")  # even a finished FYI task
    plan = {r["person"]: r for r in build_reversal_plan(ds, s.engine, "B008")}
    assert plan["E015"]["on_reversal"].startswith("One-line update") and plan["E012"]["on_reversal"].startswith("One-line update")
    rp = s.propose_reversal("B008", "E030", "B010")
    s.approve(rp["proposal_id"], rp["approver_id"])
    n = next(a for a in s.engine.ledger() if a["decision_id"] == "B010" and a["recipient_id"] == "E015")
    assert n["kind"] == "withdraw" and "FYI" in n["title"] and "Nothing for you to do" in n["body"]


def test_a_reversal_keeps_the_confidentiality_it_had(s, ds):
    approved_b008(s, ds)  # confidential
    rp = s.propose_reversal("B008", "E030", "B010")
    s.approve(rp["proposal_id"], rp["approver_id"])
    n = next(a for a in s.engine.ledger() if a["decision_id"] == "B010" and a["recipient_id"] == "E012")  # Internal clearance
    assert n["redacted"] and "Suspend" not in n["body"] and ds.decisions_by_id["B008"].decision_text not in n["body"]


def test_plan_is_empty_for_something_that_was_never_approved(s, ds):
    assert build_reversal_plan(ds, s.engine, "B008") == [] and build_reversal_plan(ds, s.engine, "NOPE") == []


def test_a_second_reversal_changes_nothing(s, ds):
    approved_b008(s, ds)
    rp = s.propose_reversal("B008", "E030", "B010")
    s.approve(rp["proposal_id"], rp["approver_id"])
    n = len(s.engine.ledger())
    rp2 = s.propose_reversal("B008", "E030", "B011x")
    r = s.approve(rp2["proposal_id"], rp2["approver_id"])
    assert r.outcome.outcome == "reversal_noop" and len(s.engine.ledger()) == n  # nobody is notified twice
