"""The draft cycle through the real pages: boss writes, manager edits, boss confirms, manager sends."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent.parent / "app.py")


@pytest.fixture
def app():
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    return at


def btn(at, key):
    return next(b for b in at.button if b.key == key)


def keyed(at, prefix):
    return [b for b in at.button if (b.key or "").startswith(prefix)]


def areas(at, prefix):
    return [t for t in at.text_area if (t.key or "").startswith(prefix)]


def open_decision(app, who):
    btn(app, who).click().run()
    app.switch_page("views/decisions.py").run()
    app.session_state["open_decision"] = "N001"
    app.run()


def test_boss_drafts_manager_edits_boss_confirms_manager_sends(app):
    [b for b in app.button if "refund demo" in b.label][0].click().run()
    btn(app, "qs_0").click().run()
    app.switch_page("views/new_decision.py").run()
    btn(app, "und_btn").click().run()
    assert len(areas(app, "dr_")) >= 5  # a separate editable message per person
    texts = [t.value for t in areas(app, "dr_")]
    assert len(set(texts)) == len(texts)  # and no two are the same
    btn(app, "boss_send").click().run()
    sy = app.session_state.live
    p = sy.proposals()[0]
    assert p["state"] == "pending" and len(p["drafts"]["messages"]) >= 5 and sy.engine.ledger() == []

    pid = p["proposal_id"]

    # the manager changes one message: it goes back, nothing is sent
    open_decision(app, "qs_1")
    box = areas(app, "N001_pending_")[0]
    rid = box.key.rsplit("_", 1)[1]
    box.set_value(box.value + "\nPlease also tell your manager.").run()
    keyed(app, "ed_")[0].click().run()
    assert sy.proposal(pid)["state"] == "awaiting_author" and sy.engine.ledger() == []
    assert [e for e in sy.mailer.emails() if e["kind"] == "draft_changed"][0]["to_id"] == p["proposer_id"]

    # the boss sees it, confirms, and the manager can then send
    open_decision(app, "qs_0")
    assert not keyed(app, "ok_")  # the author cannot approve
    keyed(app, "cf_")[0].click().run()
    assert sy.proposal(pid)["state"] == "confirmed"
    open_decision(app, "qs_1")
    keyed(app, "ok_")[0].click().run()
    sent = {a["recipient_id"]: a for a in sy.engine.ledger()}
    assert sent[rid]["body"].endswith("Please also tell your manager.") and len({a["body"] for a in sent.values()}) == len(sent)
    assert {a["tier"] for a in sent.values()} >= {"need_to_act", "fyi"} or len(sent) >= 5
    assert not app.exception
