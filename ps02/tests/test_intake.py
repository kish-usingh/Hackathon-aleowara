"""Decision state machine: drafts, approvals, duplicates and every reversal edge case."""
import json

from ripple.intake import Engine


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


def test_reversal_of_acknowledged_action_asks_for_review(eng, mk):
    a = eng.submit(mk(decision_id="A", root_work_id="W002"))
    first = next(x for x in eng.ledger() if x["recipient_id"] == a.recipient_ids[0])
    assert eng.acknowledge(first["action_id"], first["recipient_id"])
    eng.submit(mk(decision_id="R", decision_type="Reverse", reverses_id="A"))
    kinds = {x["recipient_id"]: x["kind"] for x in eng.ledger() if x["decision_id"] == "R"}
    assert kinds[first["recipient_id"]] == "review"
    assert set(kinds.values()) == {"review", "withdraw"}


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


# ---------------------------------------------------------------- T9: unseen-file loader fuzz tests
def test_loader_fuzz_shuffled_columns_case_spacing_extra_cols_bom_crlf_and_status_variants(eng, tmp_path):
    from ripple.model import read_decisions_file
    p = tmp_path / "fuzz.csv"
    # UTF-8 BOM, CRLF line endings, shuffled columns, mixed header case & spaces, extra columns, status variants ("Approved", "approved ", "APPROVED"), blank reverses_id
    raw = (
        "\ufeff  Extra Metric , STATUS , Reverses ID , Root Work ID , Decision ID , Decision-Type , Visibility , Decision Text , Notes \r\n"
        "99,Approved,,W002,F01,Reschedule,Internal,shift build,ignore me\r\n"
        "42,approved ,,W011,F02,Scope change,Confidential,adjust scope,extra\r\n"
        "11,APPROVED,F01,W002,F03,Reverse,Internal,reverse F01,\r\n"
        "0,Draft ,,W021,F04,Cancel,Internal,draft cancel,\r\n"
    )
    p.write_bytes(raw.encode("utf-8"))
    decs = read_decisions_file(p)
    assert [d.decision_id for d in decs] == ["F01", "F02", "F03", "F04"]
    assert all(d.is_approved for d in decs[:3]) and not decs[3].is_approved
    assert decs[0].reverses_id is None and decs[2].reverses_id == "F01"
    outs = {o.decision_id: o for o in eng.run_sequence(decs)}
    assert outs["F01"].outcome == "applied" and outs["F02"].outcome == "applied"
    assert outs["F03"].outcome == "reversal_applied" and outs["F03"].work_ids == outs["F01"].work_ids
    assert outs["F04"].outcome == "draft_logged" and outs["F04"].work_ids == []


def test_loader_xlsx_with_several_sheets_chooses_sheet_named_like_decision(tmp_path):
    import openpyxl
    from ripple.model import read_decisions_file
    wb = openpyxl.Workbook()
    ws_cover = wb.active
    ws_cover.title = "Instructions"
    ws_cover.append(["Read me first"])
    ws_other = wb.create_sheet("Summary")
    ws_other.append(["foo", "bar"])
    ws_dec = wb.create_sheet("Jury_Decision_List")
    ws_dec.append(["decision_id", "status", "root_work_id", "decision_type", "visibility"])
    ws_dec.append(["JX1", "Approved", "W002", "Reschedule", "Internal"])
    p = tmp_path / "multi_sheet.xlsx"
    wb.save(p)
    decs = read_decisions_file(p)
    assert len(decs) == 1 and decs[0].decision_id == "JX1" and decs[0].is_approved


def test_loader_empty_file_and_header_only_give_plain_message(tmp_path):
    import pytest
    from ripple.model import DataError, read_decisions_file
    empty_csv = tmp_path / "empty.csv"
    empty_csv.write_text("", encoding="utf-8")
    with pytest.raises(DataError, match="is empty"):
        read_decisions_file(empty_csv)

    header_only = tmp_path / "header_only.csv"
    header_only.write_text("decision_id,status,root_work_id\r\n   \r\n", encoding="utf-8")
    with pytest.raises(DataError, match="header only"):
        read_decisions_file(header_only)

    empty_json = tmp_path / "empty.json"
    empty_json.write_text("[]", encoding="utf-8")
    with pytest.raises(DataError, match="no decision rows"):
        read_decisions_file(empty_json)


def test_loader_file_with_duplicate_ids_forward_reversal_unknown_target_and_unknown_work_item(eng, tmp_path):
    from ripple.model import read_decisions_file
    p = tmp_path / "edge_sequence.csv"
    p.write_text(
        "decision_id,status,root_work_id,decision_type,reverses_id,visibility,decision_text\n"
        "E01,Approved,W002,Reschedule,,Internal,first approval\n"
        "E01,Approved,W002,Reschedule,,Internal,duplicate decision id in same file\n"
        "E_REV_EARLY,Approved,W011,Reverse,E_LATE,Internal,reversal whose target comes later in the file\n"
        "E_LATE,Approved,W011,Scope change,,Internal,target that arrived after E_REV_EARLY\n"
        "E_REV_UNKNOWN,Approved,W002,Reverse,NO_SUCH_DECISION,Internal,reversal with unknown target\n"
        "E_BAD_WORK,Approved,W999,Cancel,,Internal,decision on unknown work item\n",
        encoding="utf-8",
    )
    decs = read_decisions_file(p)
    outs = eng.run_sequence(decs)
    assert [(o.decision_id, o.outcome) for o in outs] == [
        ("E01", "applied"),
        ("E01", "duplicate"),
        ("E_REV_EARLY", "rejected"),
        ("E_LATE", "applied"),
        ("E_REV_UNKNOWN", "rejected"),
        ("E_BAD_WORK", "rejected"),
    ]
    assert "not found" in outs[2].note
    assert "not found" in outs[4].note
    assert "unknown root work item" in outs[5].note
    # Valid decisions in the same file still took effect cleanly
    assert outs[0].work_ids and outs[3].work_ids
