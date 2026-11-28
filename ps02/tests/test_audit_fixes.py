"""Gaps found by auditing the product against the challenge book. Each test pins one."""
import os
import tempfile
from datetime import datetime, timedelta, timezone

import openpyxl

from ripple.intake import Engine
from ripple.model import IST, load_dataset, now_iso, parse_decision, parse_ts
from ripple.system import RippleSystem


def _company_with_uncleared_manager():
    wb = openpyxl.load_workbook("data/PS02_Ripple_Effect.xlsx")
    for row in wb["Employees"].iter_rows(min_row=2):
        if row[0].value == "E030":
            row[3].value = "E004"  # a Confidential-cleared person now reports to an Internal-cleared manager
    p = os.path.join(tempfile.mkdtemp(), "x.xlsx")
    wb.save(p)
    return load_dataset(p)


def _confidential(root="W080"):
    return parse_decision({"decision_id": "C1", "root_work_id": root, "decision_type": "Suspend", "status": "draft", "visibility": "Confidential",
                           "decision_text": "SECRET-TEXT", "program_id": "P008", "decider_id": "E030"})


def test_reminder_never_copies_a_manager_who_is_not_cleared_for_the_text():
    ds = _company_with_uncleared_manager()
    s = RippleSystem(ds)
    p = s.propose(_confidential())
    s.approve(p["proposal_id"], p["approver_id"])
    sent = s.remind_overdue(datetime.now(timezone.utc) + timedelta(hours=25), 24)
    full = next(e for e in sent if e["to_id"] == "E030")  # cleared recipient: the reminder carries the full secret text
    assert "SECRET-TEXT" in full["body"] and full["cc_addrs"] == ""
    assert any(e["event"] == "reminder_cc_skipped" for e in s.engine.events())
    red = next(e for e in sent if e["to_id"] == "E012")  # redacted recipient: copying their manager is safe
    assert "SECRET-TEXT" not in red["body"] and red["cc_addrs"] == "e010@ripple.example"


def test_cleared_manager_is_still_copied(ds):
    s = RippleSystem(ds)
    p = s.propose(_confidential())
    s.approve(p["proposal_id"], p["approver_id"])
    sent = s.remind_overdue(datetime.now(timezone.utc) + timedelta(hours=25), 24)
    assert next(e for e in sent if e["to_id"] == "E030")["cc_addrs"] == "e028@ripple.example"  # E028 is Confidential-cleared


def test_timestamps_follow_the_dataset_ist_convention():
    assert now_iso().endswith("+05:30")
    assert parse_ts("2026-09-20 10:00:00").utcoffset() == timedelta(hours=5, minutes=30)  # naive input is IST
    assert parse_ts("2026-09-20T10:00:00+00:00").utcoffset() == timedelta(0)
    s = RippleSystem(load_dataset())
    p = s.propose(parse_decision({"decision_id": "T1", "root_work_id": "W002", "decision_type": "Reschedule", "status": "draft", "visibility": "Internal",
                                  "decision_text": "x", "decider_id": "E006"}))
    s.approve(p["proposal_id"], p["approver_id"])
    assert all(a["created_at"].endswith("+05:30") for a in s.engine.ledger())


def test_reversal_target_is_inferred_from_its_text_when_the_column_is_blank(ds):
    e = Engine(ds)
    a = e.submit(ds.decisions_by_id["B008"])
    r = e.submit(parse_decision({"decision_id": "J9", "root_work_id": "W080", "decision_type": "Reverse", "status": "Approved", "visibility": "Confidential",
                                 "decision_text": "reverse B008 and withdraw prior instructions."}))
    assert r.outcome == "reversal_applied" and (r.work_ids, r.recipient_ids) == (a.work_ids, a.recipient_ids)
    assert any(ev["event"] == "inferred_target" for ev in e.events())


def test_ambiguous_or_unknown_text_target_is_not_guessed(ds):
    e = Engine(ds)
    e.submit(ds.decisions_by_id["B008"])
    e.submit(ds.decisions_by_id["B003"])
    both = e.submit(parse_decision({"decision_id": "J1", "decision_type": "Reverse", "status": "Approved", "decision_text": "reverse B008 and B003"}))
    none = e.submit(parse_decision({"decision_id": "J2", "decision_type": "Reverse", "status": "Approved", "decision_text": "reverse the thing"}))
    assert both.outcome == "rejected" and none.outcome == "rejected"


def test_security_audit_home_activity_and_defaults_do_not_leak(ds, monkeypatch):
    """T11: Home recent activity hides confidential decision author/approver events from Internal viewers;
    default mail transport is local outbox and default LLM is disabled."""
    from ripple.llm import llm_from_env
    from ripple.mail import OutboxTransport, transport_from_env
    from streamlit.testing.v1 import AppTest

    monkeypatch.delenv("RIPPLE_MAIL", raising=False)
    monkeypatch.delenv("RIPPLE_LLM", raising=False)
    assert isinstance(transport_from_env(), OutboxTransport)
    assert llm_from_env() is None

    from pathlib import Path
    at = AppTest.from_file(str(Path(__file__).resolve().parent.parent / "app.py"), default_timeout=60)
    at.run()
    sy = at.session_state.live
    p = sy.propose(_confidential())
    sy.approve(p["proposal_id"], p["approver_id"])

    # Sign in as Internal-clearance viewer E026 (Operations) on Home page
    at.session_state["me_id"] = "E026"
    at.switch_page("views/home.py").run()
    home_text = " ".join(m.value for m in at.markdown)
    assert "SECRET-TEXT" not in home_text
    assert "proposed decision C1" not in home_text
    assert "approved decision C1" not in home_text
