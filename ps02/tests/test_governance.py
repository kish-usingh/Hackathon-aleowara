"""R4 leak tests: confidential content must never reach an Internal-clearance recipient."""
import json

from ripple.intake import Engine


def _blob(action) -> str:
    return " ".join([action["title"], action["body"], *action["why"]])


def test_no_confidential_leak_to_internal_clearance(ds):
    eng = Engine(ds)
    eng.run_sequence(ds.decisions)
    conf = {d.decision_id: d for d in ds.decisions if d.is_confidential and d.is_approved}
    checked = 0
    for a in eng.ledger():
        if ds.employees[a["recipient_id"]].clearance != "Internal":
            continue
        target = a["decision_id"]
        d = conf.get(target)
        if d is None and a["kind"] != "act":  # a notice that withdraws a confidential decision
            d = conf.get(next(x.reverses_id for x in ds.decisions if x.decision_id == target))
        if d is None:
            continue
        checked += 1
        text = _blob(a)
        assert a["redacted"], a
        assert d.decision_text not in text
        for secret in (d.decision_type, d.decider_id):
            assert secret not in text, (a["action_id"], secret)
        own = {w for w in a["work_ids"]}
        for w in ds.work_items.values():  # other people's confidential deliverables must not appear
            if w.visibility != "Internal" and w.work_id not in own:
                assert f"{w.work_id} {w.deliverable}" not in text
    assert checked >= 10  # the practice set really exercises this path


def test_redacted_message_still_tells_recipient_what_to_do(ds):
    eng = Engine(ds)
    eng.run_sequence(ds.decisions)
    red = [a for a in eng.ledger() if a["redacted"]]
    assert red
    for a in red:
        assert "Review your work item" in a["body"] or "Stand down" in a["body"]
        assert a["work_ids"][0] in a["body"]  # they can still find their work item


def test_cleared_recipient_sees_full_context(ds):
    eng = Engine(ds)
    eng.run_sequence(ds.decisions)
    full = [a for a in eng.ledger() if not a["redacted"] and ds.employees[a["recipient_id"]].clearance == "Confidential"
            and a["decision_id"] in {d.decision_id for d in ds.decisions if d.is_confidential}]
    assert full and all("Decision" in (a["title"] + a["body"]) and not a["redacted"] for a in full)


def test_internal_decision_is_never_redacted(ds):
    eng = Engine(ds)
    eng.run_sequence(ds.decisions)
    internal = {d.decision_id for d in ds.decisions if not d.is_confidential}
    assert not any(a["redacted"] for a in eng.ledger() if a["decision_id"] in internal)


def test_every_notification_has_a_path_explanation(ds):
    eng = Engine(ds)
    eng.run_sequence(ds.decisions)
    for a in eng.ledger():
        assert a["why"] and len(a["why"]) == len(a["work_ids"])


def test_no_notification_to_unrelated_staff(ds):
    eng = Engine(ds)
    outs = {o.decision_id: o for o in eng.run_sequence(ds.decisions)}
    for a in eng.ledger():
        assert a["recipient_id"] in outs[a["decision_id"]].recipient_ids


def test_unknown_visibility_decision_is_redacted_for_internal(ds, mk):
    eng = Engine(ds)
    eng.submit(mk(decision_id="V1", visibility="Top Secret", root_work_id="W002", decision_text="SECRET-TEXT"))
    internals = [a for a in eng.ledger() if ds.employees[a["recipient_id"]].clearance == "Internal"]
    assert internals and all(a["redacted"] and "SECRET-TEXT" not in _blob(a) for a in internals)
