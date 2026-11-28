"""Intake page: introduce approved, draft and reversed decisions and inspect the result, as the book's unseen test describes."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent.parent / "app.py")
KINDS = {"in_id": "text_input", "in_text": "text_input"}


@pytest.fixture
def at():
    a = AppTest.from_file(APP, default_timeout=60)
    a.run()
    a.switch_page("views/intake.py").run()
    return a


def go(at, **kw):
    for k, v in kw.items():
        w = at.text_input if k in KINDS else at.selectbox
        w(key=k).set_value(v)
        at.run()
    next(b for b in at.button if b.key == "in_go").click().run()
    assert [e.value for e in at.exception] == []


def everything(at):
    out = [getattr(e, "value", "") for k in ("markdown", "text", "caption", "info", "success") for e in getattr(at, k)]
    out += [df.value.to_csv() for df in at.dataframe] + [str(x.label) for x in at.expander]
    return " ".join(map(str, out))


def test_approved_draft_and_reversed_decisions_in_sequence(at):
    go(at, in_id="J001", in_type="Suspend", in_status="Approved", in_vis="Confidential", in_root="W080")
    go(at, in_id="J002", in_type="Reschedule", in_status="Draft", in_root="W002")
    go(at, in_id="J003", in_type="Reverse", in_status="Approved", in_vis="Confidential", in_target="J001")
    log = {d.decision_id: o for d, o in at.session_state.intake_log}
    assert log["J001"].outcome == "applied" and log["J001"].recipient_ids == ["E012", "E015", "E030"]
    assert log["J002"].outcome == "draft_logged" and log["J002"].work_ids == [] and log["J002"].recipient_ids == []
    assert (log["J003"].work_ids, log["J003"].recipient_ids) == (log["J001"].work_ids, log["J001"].recipient_ids)
    sy = at.session_state.live
    assert not any(a["decision_id"] == "J002" for a in sy.engine.ledger())  # the draft acted on nothing
    assert {a["status"] for a in sy.engine.ledger() if a["decision_id"] == "J001"} == {"withdrawn"}
    assert sy.mailer.emails() == []  # the benchmark path never sends email


def test_results_show_direct_and_indirect_impact(at):
    go(at, in_id="J001", in_type="Reschedule", in_status="Approved", in_root="W001")
    tables = " ".join(df.value.to_csv() for df in at.dataframe)
    assert "decision's own work" in tables and "direct" in tables and "indirect" in tables


def test_a_reversal_with_no_target_is_reported_not_crashed(at):
    go(at, in_id="J001", in_type="Reverse", in_status="Approved", in_target="")
    assert at.session_state.intake_log[0][1].outcome == "rejected"
    assert "Rejected" in everything(at)


def test_uncleared_viewer_cannot_read_the_full_version_of_a_confidential_decision(at):
    at.session_state["me_id"] = "E012"  # Marketing, Internal clearance
    at.run()
    go(at, in_id="J001", in_type="Suspend", in_status="Approved", in_vis="Confidential", in_root="W080", in_text="SECRET-PLAN-7731")
    text = everything(at)
    assert "SECRET-PLAN-7731" not in text.replace("Decision text", "")
    assert "restricted" in text.lower()  # the cleared recipient's full version is hidden; the redacted ones are readable
    assert "redacted version" in text
