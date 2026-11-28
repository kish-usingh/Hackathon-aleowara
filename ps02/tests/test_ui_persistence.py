"""Tests for T5: UI ledger persistence across reloads and Reset demo data confirmation."""
from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

from ripple.model import parse_decision
from ui_common import ui_db_path

APP = str(Path(__file__).resolve().parent.parent / "app.py")


def test_default_test_env_uses_memory_and_env_override_works(monkeypatch, tmp_path):
    assert ui_db_path() == ":memory:"
    custom = tmp_path / "sub" / "ui.db"
    monkeypatch.setenv("RIPPLE_UI_DB", str(custom))
    assert ui_db_path() == str(custom)
    assert custom.parent.exists()


def test_ui_state_survives_fresh_session_and_reset_clears_it(monkeypatch, tmp_path):
    db_file = tmp_path / "ripple_ui.db"
    monkeypatch.setenv("RIPPLE_UI_DB", str(db_file))

    # Session 1: propose, approve, and acknowledge an action
    at1 = AppTest.from_file(APP, default_timeout=60)
    at1.run()
    sy1 = at1.session_state.live
    d = parse_decision({
        "decision_id": "P100",
        "root_work_id": "W002",
        "decision_type": "Reschedule",
        "status": "draft",
        "visibility": "Internal",
        "decision_text": "Shift build milestone by 3 days.",
        "program_id": "P001",
        "decider_id": "E006",
    })
    prop = sy1.propose(d)
    sy1.approve(prop["proposal_id"], prop["approver_id"])
    first_act = sy1.engine.ledger()[0]
    sy1.engine.acknowledge(first_act["action_id"], first_act["recipient_id"])
    n_actions = len(sy1.engine.ledger())
    n_emails = len(sy1.mailer.emails())
    assert n_actions > 0 and n_emails > 0

    # Session 2: brand new browser session (fresh AppTest) pointing to same SQLite file
    at2 = AppTest.from_file(APP, default_timeout=60)
    at2.run()
    sy2 = at2.session_state.live
    assert sy2.engine.decision_states().get("P100") == "approved"
    assert len(sy2.proposals()) == 1
    assert len(sy2.engine.ledger()) == n_actions
    assert len(sy2.mailer.emails()) == n_emails
    restored_act = next(a for a in sy2.engine.ledger() if a["action_id"] == first_act["action_id"])
    assert restored_act["status"] == "acknowledged"

    # Verify Pipeline (Decisions), My work, Mail, and Proof pages restore state cleanly
    for page in ("decisions", "my_work", "mail", "proof"):
        at2.switch_page(f"views/{page}.py").run()
        assert [e.value for e in at2.exception] == []

    # Sidebar Reset demo data button requires confirmation step
    next(b for b in at2.button if b.key == "reset_demo_btn").click().run()
    assert at2.session_state.confirm_reset_demo is True
    # Cancel first: data stays intact
    next(b for b in at2.button if b.key == "reset_demo_cancel").click().run()
    assert len(at2.session_state.live.engine.ledger()) == n_actions

    # Now click Reset and Confirm: data is cleared on disk and in session
    next(b for b in at2.button if b.key == "reset_demo_btn").click().run()
    next(b for b in at2.button if b.key == "reset_demo_confirm").click().run()
    assert at2.session_state.live.proposals() == []
    assert at2.session_state.live.engine.ledger() == []
    assert at2.session_state.live.mailer.emails() == []

    # Session 3: a subsequent reload stays clean after reset
    at3 = AppTest.from_file(APP, default_timeout=60)
    at3.run()
    assert at3.session_state.live.proposals() == []
    assert at3.session_state.live.engine.ledger() == []
