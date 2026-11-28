"""UI smoke + flow tests: drive the real Streamlit pages headlessly."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent.parent / "app.py")

PAGES = ["home", "new_decision", "intake", "decisions", "my_work", "people", "mail", "proof", "data_scoring", "tour"]


@pytest.fixture
def app():
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    return at


def errors(at):
    return [e.value for e in at.exception]


def btn(at, key):
    return next(b for b in at.button if b.key == key)


def keyed(at, prefix):
    return [b for b in at.button if (b.key or "").startswith(prefix)]


def test_every_page_loads_without_errors(app):
    assert errors(app) == []
    for p in PAGES:
        app.switch_page(f"views/{p}.py").run()
        assert errors(app) == [], p


def test_empty_workspace_offers_three_ways_in(app):
    labels = [b.label for b in app.button]
    assert any("tour" in l.lower() for l in labels) and any("first decision" in l for l in labels) and any("refund demo" in l for l in labels)


def test_full_crm_flow_boss_to_department_to_undo(app):
    [b for b in app.button if "refund demo" in b.label][0].click().run()
    import json, os
    assert "refund demo" in json.loads((Path(os.environ["RIPPLE_STATE_DIR"]) / "active_dataset.json").read_text())["label"]  # a SHARED setting, not per-session
    btn(app, "qs_0").click().run()  # sign in as the boss
    app.switch_page("views/new_decision.py").run()
    btn(app, "und_btn").click().run()
    assert app.session_state.und.topic == "refund" and app.session_state.und.candidates[0].work_id == "W007"
    btn(app, "boss_send").click().run()
    sy = app.session_state.live
    assert [(p["decision"].decision_id, p["state"]) for p in sy.proposals()] == [("N001", "pending")]
    assert sy.engine.ledger() == []  # nothing happens before approval

    # a non-approver cannot approve; the designated approver can
    btn(app, "qs_2").click().run()  # support person
    app.switch_page("views/decisions.py").run()
    app.session_state["open_decision"] = "N001"
    app.run()
    assert keyed(app, "ok_") == []  # no approve button for a non-manager
    btn(app, "qs_1").click().run()  # approver
    app.switch_page("views/decisions.py").run()
    app.session_state["open_decision"] = "N001"
    app.run()
    keyed(app, "ok_")[0].click().run()
    assert errors(app) == [] and sy.engine.decision_states()["N001"] == "approved"

    # each department sees its own task; an unaffected one sees nothing
    titles = {}
    for key, emp in (("qs_2", "E017"), ("qs_3", "E020")):
        btn(app, key).click().run()
        app.switch_page("views/my_work.py").run()
        assert app.session_state.me_id == emp
        titles[emp] = sy.engine.inbox(emp)[0]["title"]
    assert titles["E017"] != titles["E020"]
    app.session_state["me_id"] = "E007"  # Design
    app.switch_page("views/my_work.py").run()
    assert sy.engine.inbox("E007") == [] and errors(app) == []

    # support finishes the task
    btn(app, "qs_2").click().run()
    app.switch_page("views/my_work.py").run()
    keyed(app, "done_")[0].click().run()
    assert sy.engine.inbox("E017")[0]["status"] == "done"

    # boss reverses; approver approves; the finished department is asked to undo, the others stand down
    btn(app, "qs_0").click().run()
    app.switch_page("views/decisions.py").run()
    app.session_state["open_decision"] = "N001"
    app.run()
    keyed(app, "rev_")[0].click().run()
    btn(app, "qs_1").click().run()
    app.switch_page("views/decisions.py").run()
    app.session_state["open_decision"] = "N001"
    app.run()
    keyed(app, "ok_")[0].click().run()
    kinds = {a["recipient_id"]: a["kind"] for a in sy.engine.ledger() if a["kind"] != "act"}
    assert kinds["E017"] == "review" and kinds["E020"] == "withdraw"
    app.switch_page("views/proof.py").run()
    assert any("ALL 8" in s.value for s in app.success)


def test_changed_data_still_loads_every_page(app, tmp_path):
    import openpyxl
    from ripple.model import load_dataset
    wb = openpyxl.load_workbook("data/PS02_Ripple_Effect.xlsx")
    for ws in wb:
        for c in ws[1]:
            c.value = str(c.value).replace("_", " ").title()
        ws.title = ws.title.replace("_", " ")
    p = tmp_path / "changed.xlsx"
    wb.save(p)
    import json, os
    (Path(os.environ["RIPPLE_STATE_DIR"])).mkdir(parents=True, exist_ok=True)
    (Path(os.environ["RIPPLE_STATE_DIR"]) / "active_dataset.json").write_text(json.dumps({"path": str(p), "label": "changed.xlsx"}))
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    for page in PAGES:
        at.switch_page(f"views/{page}.py").run()
        assert errors(at) == [], page


def test_identity_survives_a_button_redirect(app):
    """Regression: the Review button redirects to another page; the signed-in person must not silently change."""
    [b for b in app.button if "refund demo" in b.label][0].click().run()
    btn(app, "qs_0").click().run()
    app.switch_page("views/new_decision.py").run()
    btn(app, "und_btn").click().run()
    btn(app, "boss_send").click().run()
    btn(app, "qs_1").click().run()
    assert app.session_state.me_id == "E004"
    app.switch_page("views/home.py").run()
    btn(app, "rv_N001").click().run()  # redirects to the decision page
    assert app.session_state.me_id == "E004" and app.session_state.open_decision == "N001"
    app.switch_page("views/decisions.py").run()  # the harness does not follow redirects by itself
    assert app.session_state.me_id == "E004", "identity must survive the page switch"
    assert keyed(app, "ok_"), "the approver must see the Approve button on the decision page"
    keyed(app, "ok_")[0].click().run()
    assert app.session_state.live.engine.decision_states()["N001"] == "approved"
