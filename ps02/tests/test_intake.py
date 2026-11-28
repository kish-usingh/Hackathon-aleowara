"""Decision state machine: drafts, approvals, duplicates and every reversal edge case."""
import json

from ripple.intake import Engine
from ripple.translate import TemplateTranslator


def test_draft_produces_nothing(eng, mk):
    out = eng.submit(mk(decision_id="D1", status="Draft"))
    assert out.outcome == "draft_logged" and out.work_ids == [] and out.recipient_ids == []
    assert eng.ledger() == []


def test_approved_creates_one_consolidated_action_per_recipient(eng, mk):
    out = eng.submit(mk(decision_id="D2", root_work_id="W001"))  # E006 owns two open items here
    ledger = eng.ledger()
    assert sorted(a["recipient_id"] for a in ledger) == sorted(set(out.recipient_ids))
    e006 = [a for a in ledger if a["recipient_id"] == "E006"]
    assert len(e006) == 1 and e006[0]["work_ids"] == ["W002", "W003"]


def test_duplicate_approval_is_idempotent(eng, mk):
    first = eng.submit(mk(decision_id="D3"))
    n = len(eng.ledger())
    again = eng.submit(mk(decision_id="D3"))
    assert again.outcome == "duplicate" and again.work_ids == first.work_ids
    assert len(eng.ledger()) == n


def test_draft_then_approved_promotes(eng, mk):
    eng.submit(mk(decision_id="D4", status="Draft"))
    assert eng.ledger() == []
    out = eng.submit(mk(decision_id="D4", status="Approved"))
    assert out.outcome == "applied" and out.recipient_ids and eng.ledger()


def test_approved_then_draft_does_not_undo(eng, mk):
    eng.submit(mk(decision_id="D5"))
    n = len(eng.ledger())
    out = eng.submit(mk(decision_id="D5", status="Draft"))
    assert out.outcome == "duplicate" and len(eng.ledger()) == n
    assert eng.decision_states()["D5"] == "approved"


def test_unknown_root_rejected_without_side_effects(eng, mk):
    out = eng.submit(mk(decision_id="D6", root_work_id="W999"))
    assert out.outcome == "rejected" and eng.ledger() == []


def test_reversal_withdraws_pending_actions(eng, mk):
    a = eng.submit(mk(decision_id="A", root_work_id="W002"))
    r = eng.submit(mk(decision_id="R", decision_type="Reverse", reverses_id="A"))
    assert r.outcome == "reversal_applied"
    assert (r.work_ids, r.recipient_ids) == (a.work_ids, a.recipient_ids)  # same affected scope (R5)
    acts = [x for x in eng.ledger() if x["decision_id"] == "A"]
    assert acts and all(x["status"] == "withdrawn" and x["withdrawn_by"] == "R" for x in acts)
    notices = [x for x in eng.ledger() if x["decision_id"] == "R"]
    assert {x["kind"] for x in notices} == {"withdraw"} and len(notices) == len(a.recipient_ids)
    assert eng.decision_states() == {"A": "reversed", "R": "reversal"}


def test_reversal_of_a_finished_task_creates_an_undo_task(ds, mk):
    eng = Engine(ds, translator=TemplateTranslator())  # wording comes from the department translator, as in the real workflow
    """Done -> a NEW undo task (kind 'review'), which the person can complete. Not started -> a short notice."""
    a = eng.submit(mk(decision_id="A", root_work_id="W002"))
    first = next(x for x in eng.ledger() if x["recipient_id"] == a.recipient_ids[0])
    assert eng.complete(first["action_id"], first["recipient_id"])
    eng.submit(mk(decision_id="R", decision_type="Reverse", reverses_id="A"))
    notices = {x["recipient_id"]: x for x in eng.ledger() if x["decision_id"] == "R"}
    assert notices[first["recipient_id"]]["kind"] == "review" and "UNDO" in notices[first["recipient_id"]]["title"]
    assert {n["kind"] for r, n in notices.items() if r != first["recipient_id"]} == {"withdraw"}
    undo = notices[first["recipient_id"]]
    assert eng.complete(undo["action_id"], undo["recipient_id"])  # the undo task is a real task
    assert next(x for x in eng.ledger() if x["action_id"] == undo["action_id"])["status"] == "done"


def test_reversal_of_a_seen_but_unfinished_task_is_a_short_stop_notice(ds, mk):
    eng = Engine(ds, translator=TemplateTranslator())  # wording comes from the department translator, as in the real workflow
    """Seen is not started-and-finished: cancel the task with a short notice, do not demand an undo."""
    a = eng.submit(mk(decision_id="A", root_work_id="W002"))
    first = next(x for x in eng.ledger() if x["recipient_id"] == a.recipient_ids[0])
    assert eng.acknowledge(first["action_id"], first["recipient_id"])
    eng.submit(mk(decision_id="R", decision_type="Reverse", reverses_id="A"))
    n = next(x for x in eng.ledger() if x["decision_id"] == "R" and x["recipient_id"] == first["recipient_id"])
    assert n["kind"] == "withdraw" and "stop" in n["title"].lower() and "UNDO" not in n["title"]
    assert next(x for x in eng.ledger() if x["action_id"] == first["action_id"])["status"] == "withdrawn"  # the original task is cancelled
    assert not eng.complete(n["action_id"], n["recipient_id"])  # a stand-down notice is not a task


def test_people_who_never_got_the_original_get_nothing_on_reversal(eng, mk):
    a = eng.submit(mk(decision_id="A", root_work_id="W048"))  # W048 -> W049 (CLOSED): its owner E027 never received anything
    eng.submit(mk(decision_id="R", decision_type="Reverse", reverses_id="A"))
    told = {x["recipient_id"] for x in eng.ledger() if x["decision_id"] == "R"}
    assert told == set(a.recipient_ids) and "E027" not in told
    assert not any(x["recipient_id"] == "E027" for x in eng.ledger())


def test_fyi_people_get_a_one_line_update_never_an_undo_task(ds, mk):
    eng = Engine(ds, translator=TemplateTranslator())  # wording comes from the department translator, as in the real workflow
    a = eng.submit(mk(decision_id="A", root_work_id="W002"))
    first = next(x for x in eng.ledger() if x["recipient_id"] == a.recipient_ids[0])
    eng.db.execute("UPDATE actions SET tier='fyi' WHERE action_id=?", (first["action_id"],))
    eng.db.commit()
    assert eng.complete(first["action_id"], first["recipient_id"])  # even if they marked it done
    eng.submit(mk(decision_id="R", decision_type="Reverse", reverses_id="A"))
    n = next(x for x in eng.ledger() if x["decision_id"] == "R" and x["recipient_id"] == first["recipient_id"])
    assert n["kind"] == "withdraw" and "FYI" in n["title"] and "Nothing for you to do" in n["body"]


def test_reversal_of_draft_target_is_noop(eng, mk):
    eng.submit(mk(decision_id="A", status="Draft"))
    r = eng.submit(mk(decision_id="R", decision_type="Reverse", reverses_id="A"))
    assert r.outcome == "reversal_noop" and r.work_ids == [] and eng.ledger() == []


def test_draft_reversal_does_nothing(eng, mk):
    eng.submit(mk(decision_id="A"))
    n = len(eng.ledger())
    r = eng.submit(mk(decision_id="R", decision_type="Reverse", reverses_id="A", status="Draft"))
    assert r.outcome == "draft_logged" and len(eng.ledger()) == n
    assert all(x["status"] == "pending" for x in eng.ledger())


def test_double_reversal_is_noop(eng, mk):
    eng.submit(mk(decision_id="A"))
    eng.submit(mk(decision_id="R1", decision_type="Reverse", reverses_id="A"))
    n = len(eng.ledger())
    r2 = eng.submit(mk(decision_id="R2", decision_type="Reverse", reverses_id="A"))
    assert r2.outcome == "reversal_noop" and len(eng.ledger()) == n


def test_reversal_of_reversal_is_noop(eng, mk):
    eng.submit(mk(decision_id="A"))
    eng.submit(mk(decision_id="R1", decision_type="Reverse", reverses_id="A"))
    r = eng.submit(mk(decision_id="R2", decision_type="Reverse", reverses_id="R1"))
    assert r.outcome == "reversal_noop"


def test_reversal_of_unknown_target_rejected_then_retry_works(eng, mk):
    r = eng.submit(mk(decision_id="R", decision_type="Reverse", reverses_id="A"))
    assert r.outcome == "rejected"
    eng.submit(mk(decision_id="A"))
    r = eng.submit(mk(decision_id="R", decision_type="Reverse", reverses_id="A"))
    assert r.outcome == "reversal_applied"


def test_reversal_without_target_rejected(eng, mk):
    assert eng.submit(mk(decision_id="R", decision_type="Reverse")).outcome == "rejected"


def test_reversal_only_touches_its_target(eng, mk):
    """B007 and B019 hit the same item; reversing B019 must leave B007's actions alone."""
    ds = eng.ds
    eng.run_sequence([d for d in ds.decisions if d.decision_id in ("B007", "B019", "B020")])
    st = {a["decision_id"]: a["status"] for a in eng.ledger() if a["kind"] == "act"}
    assert st["B007"] == "pending" and st["B019"] == "withdrawn"


def test_decision_after_reversal_acts_normally(eng):
    out = eng.run_sequence([d for d in eng.ds.decisions if d.decision_id in ("B019", "B020", "B055")])
    assert out[2].outcome == "applied" and out[2].recipient_ids


def test_reversal_replays_published_target_when_ledger_is_fresh(eng):
    """Jury runs may reverse a practice decision the ledger has not seen."""
    b010 = next(d for d in eng.ds.decisions if d.decision_id == "B010")
    out = eng.submit(b010)
    assert out.outcome == "reversal_applied" and out.work_ids and out.recipient_ids
    assert any(e["event"] == "implicit_replay" for e in eng.events())


def test_state_survives_restart(ds, mk, tmp_path):
    db = str(tmp_path / "ledger.db")
    e1 = Engine(ds, db)
    a = e1.submit(mk(decision_id="A"))
    e1.db.close()
    e2 = Engine(ds, db)  # new process
    r = e2.submit(mk(decision_id="R", decision_type="Reverse", reverses_id="A"))
    assert r.outcome == "reversal_applied" and r.recipient_ids == a.recipient_ids
    assert all(x["status"] == "withdrawn" for x in e2.ledger() if x["decision_id"] == "A")


def test_fresh_flag_starts_clean(ds, mk, tmp_path):
    db = str(tmp_path / "ledger.db")
    Engine(ds, db).submit(mk(decision_id="A"))
    clean = Engine(ds, db, fresh=True)
    assert clean.ledger() == [] and clean.decision_states() == {}


def test_all_practice_decisions_in_sequence(eng):
    outs = eng.run_sequence(eng.ds.decisions)
    by = {o.decision_id: o for o in outs}
    for d in eng.ds.decisions:
        if d.status == "draft":
            assert by[d.decision_id].work_ids == [] and by[d.decision_id].recipient_ids == []
    withdrawn = {a["decision_id"] for a in eng.ledger() if a["status"] == "withdrawn"}
    assert withdrawn == {"B008", "B019", "B029", "B039", "B049", "B059"}
    # no action exists for any draft decision
    drafts = {d.decision_id for d in eng.ds.decisions if d.status == "draft"}
    assert not any(a["decision_id"] in drafts for a in eng.ledger())


def test_reversal_of_unseen_published_draft_is_noop_not_rejected(eng):
    """B009 is a practice draft the ledger has never seen; reversing it must not be an error."""
    r = eng.submit(eng.ds.decisions_by_id["B009"].__class__(**{**eng.ds.decisions_by_id["B009"].__dict__,
                   "decision_id": "R9", "decision_type": "Reverse", "reverses_id": "B009", "status": "approved"}))
    assert r.outcome == "reversal_noop" and r.work_ids == [] and eng.ledger() == []
