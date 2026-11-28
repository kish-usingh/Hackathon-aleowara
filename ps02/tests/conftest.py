import sys
from dataclasses import replace
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ripple.intake import Engine  # noqa: E402
from ripple.model import Decision, load_dataset, parse_decision  # noqa: E402


@pytest.fixture(scope="session")
def ds():
    return load_dataset()


@pytest.fixture
def eng(ds):
    return Engine(ds)


def make_decision(**kw) -> Decision:
    base = dict(decision_id="X001", timestamp="2026-11-28 10:00:00", program_id="P001", root_work_id="W002",
                decider_id="E006", decision_type="Reschedule", status="Approved", visibility="Internal",
                reverses_id=None, decision_text="Reschedule: Build; apply revised operational instruction.")
    base.update(kw)
    return parse_decision(base)


@pytest.fixture
def mk():
    return make_decision


@pytest.fixture(autouse=True)
def _isolated_state(tmp_path, monkeypatch):
    """Every test gets its own state folder, no login screen and no auto-refresh timer (individual tests switch these on)."""
    monkeypatch.setenv("RIPPLE_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("RIPPLE_REQUIRE_LOGIN", "0")
    monkeypatch.setenv("RIPPLE_LIVE", "0")
    monkeypatch.setenv("RIPPLE_PBKDF2_ROUNDS", "2000")
    monkeypatch.delenv("RIPPLE_MAIL_MAP", raising=False)
