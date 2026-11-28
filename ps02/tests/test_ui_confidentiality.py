"""The UI itself must enforce clearance. Regression: Decisions and Mail used to show confidential text to Internal viewers."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from ripple.model import parse_decision

APP = str(Path(__file__).resolve().parent.parent / "app.py")
SECRET = "Q3 acquisition budget of 4 million"
PAGES = ["decisions", "mail", "proof", "home", "my_work", "people"]


def dump(at):
    out = []
    for kind in ("markdown", "text", "caption", "code", "info", "success", "warning", "error"):
        out += [getattr(e, "value", "") for e in getattr(at, kind)]
    for df in at.dataframe:
        out.append(df.value.to_csv())
    out += [str(ex.label) for ex in at.expander]
    return " ".join(str(o) for o in out)


@pytest.fixture
def app():
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    sy = at.session_state.live
    d = parse_decision({"decision_id": "C1", "root_work_id": "W080", "decision_type": "Suspend", "status": "draft", "visibility": "Confidential",
                        "decision_text": SECRET, "program_id": "P008", "decider_id": "E030"})
    p = sy.propose(d)
    sy.approve(p["proposal_id"], p["approver_id"])
    return at


def visit(at, who, page):
    at.session_state["me_id"] = who
    at.switch_page(f"views/{page}.py").run()
    if page == "decisions":
        at.session_state["open_decision"] = "C1"
        at.run()
    assert [e.value for e in at.exception] == []
    return dump(at)


@pytest.mark.parametrize("page", PAGES)
@pytest.mark.parametrize("viewer", ["E012", "E015", "E017"])  # Marketing, Sales, Support: Internal clearance
def test_internal_clearance_never_sees_confidential_content(app, viewer, page):
    text = visit(app, viewer, page)
    assert SECRET not in text
    if page in ("decisions", "mail"):
        assert "Suspend" not in text  # not even the decision type


def test_cleared_author_still_sees_everything(app):
    assert SECRET in visit(app, "E030", "decisions")
    assert SECRET in visit(app, "E030", "mail")


def test_recipient_without_clearance_still_gets_a_safe_instruction(app):
    text = visit(app, "E012", "my_work")
    assert "withheld" in text.lower() and "Hold any campaign" in text  # redacted, but a department-flavoured safe task
    assert SECRET not in text


def test_internal_viewer_sees_a_lock_not_an_error(app):
    text = visit(app, "E026", "decisions")  # Operations: not a recipient at all
    assert "Confidential" in text and "restricted" in text.lower()


def test_home_activity_feed_hides_confidential_events_from_internal_viewers():
    """From the teammate branch final-hardening: the Home feed must not say who proposed or approved a confidential decision."""
    from dataclasses import replace
    from ripple.model import parse_decision
    at = AppTest.from_file(str(Path(__file__).resolve().parent.parent / "app.py"), default_timeout=60)
    at.run()
    sy = at.session_state.live
    d = parse_decision({"decision_id": "C1", "root_work_id": "W074", "decision_type": "Suspend", "status": "draft", "visibility": "Confidential",
                        "decision_text": "SECRET-TEXT-ZZ", "decider_id": "E030"})
    p = sy.propose(d)
    sy.approve(p["proposal_id"], p["approver_id"])
    at.session_state["me_id"] = "E026"  # Internal clearance
    at.switch_page("views/home.py").run()
    text = " ".join(m.value for m in at.markdown)
    assert "SECRET-TEXT-ZZ" not in text and "proposed decision C1" not in text and "approved decision C1" not in text
