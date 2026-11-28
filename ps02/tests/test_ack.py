def test_acknowledge_flow(eng, mk):
    out = eng.submit(mk(decision_id="A"))
    me = out.recipient_ids[0]
    action = eng.inbox(me)[0]
    assert action["status"] == "pending"
    assert eng.acknowledge(action["action_id"], me)
    after = eng.inbox(me)[0]
    assert after["status"] == "acknowledged" and after["acknowledged_at"]
    assert not eng.acknowledge(action["action_id"], me)  # already acknowledged


def test_cannot_acknowledge_someone_elses_action(eng, mk):
    out = eng.submit(mk(decision_id="A"))
    a = eng.inbox(out.recipient_ids[0])[0]
    assert not eng.acknowledge(a["action_id"], out.recipient_ids[1])
    assert eng.inbox(out.recipient_ids[0])[0]["status"] == "pending"


def test_cannot_acknowledge_withdrawn_or_unknown(eng, mk):
    out = eng.submit(mk(decision_id="A"))
    eng.submit(mk(decision_id="R", decision_type="Reverse", reverses_id="A"))
    me = out.recipient_ids[0]
    old = next(x for x in eng.inbox(me) if x["decision_id"] == "A")
    assert old["status"] == "withdrawn" and not eng.acknowledge(old["action_id"], me)
    assert not eng.acknowledge(99999, me)


def test_acknowledgement_is_audited(eng, mk):
    out = eng.submit(mk(decision_id="A"))
    me = out.recipient_ids[0]
    eng.acknowledge(eng.inbox(me)[0]["action_id"], me)
    assert any(e["event"] == "acknowledged" for e in eng.events())
