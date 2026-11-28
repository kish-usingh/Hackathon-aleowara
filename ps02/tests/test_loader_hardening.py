"""Unseen-file loader: messy real-world files give a plain message or load correctly, never a crash. (From the teammate branch final-hardening.)"""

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
