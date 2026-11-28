"""Logins are OPT-IN. Default: no login screen. With RIPPLE_REQUIRE_LOGIN=1: real per-person sign-in, one shared ledger, no way to become somebody else."""
import csv
import os
import stat
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent.parent / "app.py")


def creds():
    p = Path(os.environ["RIPPLE_STATE_DIR"]) / "credentials.csv"
    return {r["employee_id"]: r["password"] for r in csv.DictReader(p.open())}


def start():
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    return at


def sign_in(at, emp, pw):
    at.selectbox(key="login_emp").set_value(emp)
    at.text_input(key="login_pw").set_value(pw)
    next(b for b in at.button if b.key == "login_go").click().run()
    return at


# ---------------------------------------------------------------- the default: no login screen
def test_default_has_no_login_screen_and_is_labelled_solo(monkeypatch):
    monkeypatch.delenv("RIPPLE_REQUIRE_LOGIN", raising=False)  # the real default
    at = start()
    assert [e.value for e in at.exception] == []
    assert not any(b.key == "login_go" for b in at.button)
    assert any("Solo demo mode" in w.value for w in at.sidebar.warning)  # honest about what it is
    assert any((b.key or "").startswith("qs_") for b in at.button)  # Boss / Approver / Support / Finance shortcuts
    assert not (Path(os.environ["RIPPLE_STATE_DIR"]) / "credentials.csv").exists()  # no logins are created unless asked for


def test_the_default_is_off_in_code(monkeypatch):
    from ui_common import require_login
    monkeypatch.delenv("RIPPLE_REQUIRE_LOGIN", raising=False)
    assert require_login() is False
    monkeypatch.setenv("RIPPLE_REQUIRE_LOGIN", "1")
    assert require_login() is True
    monkeypatch.setenv("RIPPLE_REQUIRE_LOGIN", "0")
    assert require_login() is False


# ---------------------------------------------------------------- opt-in: real logins
@pytest.fixture
def login_on(monkeypatch):
    monkeypatch.setenv("RIPPLE_REQUIRE_LOGIN", "1")


def test_the_first_screen_is_a_login_not_the_app(login_on):
    at = start()
    assert [e.value for e in at.exception] == []
    assert any(b.key == "login_go" for b in at.button)
    assert not any((b.key or "").startswith("qs_") for b in at.button)  # nothing to switch person with


def test_logins_are_created_for_everyone_and_saved_owner_only(login_on):
    start()
    c = creds()
    assert len(c) == 30 and all(len(p) == 6 for p in c.values())
    assert stat.S_IMODE(os.stat(Path(os.environ["RIPPLE_STATE_DIR"]) / "credentials.csv").st_mode) == 0o600


def test_wrong_password_refused_right_one_signs_in_and_sign_out_returns(login_on):
    at = start()
    c = creds()
    sign_in(at, "E001", "WRONG1")
    assert any("Wrong password" in e.value for e in at.error) and at.session_state.get("auth_mode") is None
    sign_in(at, "E001", c["E001"])
    assert at.session_state.auth_mode == "login" and at.session_state.me_id == "E001"
    assert not any(b.key == "login_go" for b in at.button)
    assert not at.sidebar.selectbox  # in login mode there is no dropdown to become somebody else
    assert not any((b.key or "").startswith("qs_") for b in at.button)
    next(b for b in at.button if b.key == "signout").click().run()
    assert any(b.key == "login_go" for b in at.button)


def test_someone_elses_password_does_not_work(login_on):
    at = start()
    c = creds()
    sign_in(at, "E001", c["E004"])
    assert at.session_state.get("auth_mode") is None


def test_lockout_after_five_wrong_attempts(login_on):
    at = start()
    c = creds()
    for _ in range(5):
        sign_in(at, "E017", "NOPE12")
    sign_in(at, "E017", c["E017"])  # the right password, but locked
    assert any("Too many" in e.value for e in at.error) and at.session_state.get("auth_mode") is None


def test_solo_mode_is_still_an_explicit_labelled_choice_when_logins_are_on(login_on):
    at = start()
    next(b for b in at.button if b.key == "solo_go").click().run()
    assert at.session_state.auth_mode == "solo"
    assert any("Solo demo mode" in w.value for w in at.sidebar.warning)


def test_two_people_on_two_devices_share_one_live_ledger(login_on):
    boss = start()
    c = creds()
    approver = start()
    sign_in(boss, "E001", c["E001"])
    sign_in(approver, "E004", c["E004"])
    assert boss.session_state.me_id == "E001" and approver.session_state.me_id == "E004"  # two different people at once

    boss.switch_page("views/new_decision.py").run()
    next(b for b in boss.button if b.key == "und_btn").click().run()
    next(b for b in boss.button if b.key == "boss_send").click().run()
    assert [p["proposal_id"] for p in boss.session_state.live.proposals("pending")] == ["P-0001"]

    approver.switch_page("views/home.py").run()  # a different session, a different "device"
    assert any(b.key and b.key.startswith("rv_") for b in approver.button), "the approver must see the boss's proposal"

    boss.switch_page("views/decisions.py").run()  # the author cannot approve their own decision
    assert not [b for b in boss.button if (b.key or "").startswith("ok_")]
    approver.switch_page("views/decisions.py").run()
    approver.session_state["open_decision"] = "N001"
    approver.run()
    next(b for b in approver.button if (b.key or "").startswith("ok_")).click().run()
    assert boss.session_state.live.engine.decision_states()["N001"] == "approved"  # the boss's own session sees it

    support = start()
    sign_in(support, "E017", c["E017"])
    support.switch_page("views/my_work.py").run()
    assert any(b.key and b.key.startswith("done_") for b in support.button)  # their own task, on their own device
    assert [e.value for e in support.exception] == []


def test_live_refresh_timer_does_not_break_the_app(login_on, monkeypatch):
    monkeypatch.setenv("RIPPLE_LIVE", "1")
    at = start()
    sign_in(at, "E001", creds()["E001"])
    assert [e.value for e in at.exception] == []


# ---------------------------------------------------------------- the users command the login screen points to
def test_users_command_creates_and_resets_logins(capsys):
    from ripple.cli import main
    assert main(["users"]) == 0
    out = capsys.readouterr().out
    assert "created 30 logins" in out
    assert main(["users"]) == 0 and "already has a login" in capsys.readouterr().out
    old = creds()["E017"]
    assert main(["users", "--reset", "E017"]) == 0
    out = capsys.readouterr().out
    new = out.split("new password")[1].strip()
    assert "new password" in out and len(new) == 6 and new != old  # a fresh password, shown once
    assert main(["users", "--reset", "E999"]) == 2
