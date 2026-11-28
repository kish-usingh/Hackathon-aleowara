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


ALL_PAGES = ["home", "new_decision", "intake", "decisions", "my_work", "people", "mail", "proof", "data_scoring", "tour"]


def test_every_page_across_four_roles_after_full_propose_approve_act_reverse_cycle():
    """T10: After a full propose -> approve -> act -> reverse cycle on a Confidential decision,
    open every page as an author, an approver, a Confidential-clearance person and an Internal-clearance person.
    Assert no exception, no stack trace text, and no confidential decision text or type visible to Internal people."""
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    sy = at.session_state.live

    # 1. Propose Confidential decision C1 (author E030, approver E028, recipients E030 [Confidential], E012 [Internal], E015 [Internal])
    d = parse_decision({
        "decision_id": "C1",
        "root_work_id": "W080",
        "decision_type": "Suspend",
        "status": "draft",
        "visibility": "Confidential",
        "decision_text": SECRET,
        "program_id": "P008",
        "decider_id": "E030",
    })
    p = sy.propose(d)
    approver_id = p["approver_id"]  # E028
    # 2. Approve
    sy.approve(p["proposal_id"], approver_id)
    # 3. Act (acknowledge and complete an action)
    act_e012 = next(a for a in sy.engine.inbox("E012") if a["decision_id"] == "C1")
    sy.engine.acknowledge(act_e012["action_id"], "E012")
    sy.engine.complete(act_e012["action_id"], "E012")
    # 4. Reverse (propose reversal and approve it)
    rp = sy.propose_reversal("C1", "E030", "R-C1")
    sy.approve(rp["proposal_id"], rp["approver_id"])

    roles = [
        ("author", "E030", True),
        ("approver", approver_id, True),
        ("confidential_person", "E023", True),
        ("internal_person", "E012", False),
    ]

    for role_label, emp_id, is_cleared in roles:
        for page in ALL_PAGES:
            at.session_state["me_id"] = emp_id
            at.session_state["open_decision"] = None
            at.switch_page(f"views/{page}.py").run()
            assert [e.value for e in at.exception] == [], f"{role_label} ({emp_id}) on {page}"
            text = dump(at)
            assert "Traceback (most recent call last)" not in text, f"stack trace on {page} for {emp_id}"
            if not is_cleared:
                assert SECRET not in text, f"secret leaked on {page} to {emp_id}"
                if page in ("decisions", "mail"):
                    assert "Suspend" not in text, f"decision type leaked on {page} to {emp_id}"
            # Also check decision detail view on the Decisions page
            if page == "decisions":
                at.session_state["open_decision"] = "C1"
                at.run()
                assert [e.value for e in at.exception] == [], f"{role_label} ({emp_id}) on decisions detail"
                dtext = dump(at)
                assert "Traceback (most recent call last)" not in dtext
                if not is_cleared:
                    assert SECRET not in dtext and "Suspend" not in dtext
