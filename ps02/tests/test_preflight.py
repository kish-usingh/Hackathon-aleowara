"""Jury preflight: checks an incoming file WITHOUT acting on it, and never changes scoring behaviour."""
import hashlib
import json
import os
import re
from pathlib import Path

import openpyxl
import pytest

from ripple import preflight as pfmod
from ripple.cli import main
from ripple.intake import Engine
from ripple.model import load_dataset
from ripple.preflight import ASSUMPTIONS, ATTENTION, CANNOT, SAFE, assumptions_in_force, run_preflight

PRACTICE = "data/PS02_Ripple_Effect.xlsx"
HEADER = "decision_id,timestamp,program_id,root_work_id,decider_id,decision_type,status,visibility,reverses_id,decision_text"


def csv_file(tmp_path, rows, header=HEADER, name="d.csv", newline="\n", bom=False):
    p = tmp_path / name
    text = newline.join([header, *rows]) + newline
    p.write_bytes((b"\xef\xbb\xbf" if bom else b"") + text.encode())
    return p


def row(i, root="W002", typ="Reschedule", status="Approved", vis="Internal", rev="", ts="2026-11-29 09:00:00", text="x", decider="E006"):
    return f"{i},{ts},P001,{root},{decider},{typ},{status},{vis},{rev},{text}"


def codes(pf, level=None):
    return {f.code for f in pf.findings if level is None or f.level == level}


# ---------------------------------------------------------------- the practice file
def test_practice_file_is_safe_and_reproduces_the_registers_numbers(ds):
    pf = run_preflight(ds, PRACTICE, dataset_label="the hackathon workbook")
    assert pf.verdict == SAFE and pf.can_run
    assert (pf.decisions, pf.approved, pf.drafts, pf.reversals) == (60, 54, 6, 6)
    assert pf.order_mode == "file order" and pf.processing_order[:3] == ["B001", "B002", "B003"]
    assert pf.exports["ok"] and pf.exports["rows"] == 60
    n = {a["id"]: a["affects"] for a in pf.assumptions}
    assert n == {"A": 23, "B": 52, "E": 0, "I": 6, "F": 0, "J": 21}  # the same figures as docs/analysis/ambiguity-register.md
    assert {r["outcome"] for r in pf.reversal_rows} == {"reversal_applied"}
    assert all(r["target_situation"].startswith("target appeared earlier") for r in pf.reversal_rows)


def test_preflight_acts_on_nothing(ds):
    state = Path(os.environ["RIPPLE_STATE_DIR"])
    before = (len(ds.employees), len(ds.work_items), ds.edge_count, len(ds.decisions))
    run_preflight(ds, PRACTICE)
    assert before == (len(ds.employees), len(ds.work_items), ds.edge_count, len(ds.decisions))
    assert not state.exists() or list(state.iterdir()) == []  # no ledger, no credentials, no emails anywhere


def test_dry_run_matches_a_real_run_decision_by_decision(ds):
    pf = run_preflight(ds, PRACTICE)
    real = {o.decision_id: o for o in Engine(ds).run_sequence(ds.decisions)}
    for r in pf.decision_rows:
        o = real[r["decision_id"]]
        assert (r["outcome"], r["work_items"], r["people"]) == (o.outcome, len(o.work_ids), len(o.recipient_ids))


def test_scored_output_is_identical_before_and_after_a_preflight(tmp_path, ds):
    def digest():
        main(["run", "--out", str(tmp_path / "o")])
        return hashlib.sha256((tmp_path / "o" / "decision_outputs.csv").read_bytes()).hexdigest()
    a = digest()
    run_preflight(ds, PRACTICE)
    assert digest() == a


# ---------------------------------------------------------------- reversals and their targets
def test_reversal_before_its_target_is_flagged_and_the_engine_really_rejects_it(tmp_path, ds):
    p = csv_file(tmp_path, [row("J1", typ="Reverse", rev="J2", root=""), row("J2", root="W002")])
    pf = run_preflight(ds, p)
    assert pf.verdict == ATTENTION and pf.can_run and "REVERSAL_TARGET_LATER" in codes(pf, "warn")
    r = pf.reversal_rows[0]
    assert "LATER" in r["target_situation"] and r["outcome"] == "rejected"  # what we predict is what the engine does


def test_reversal_of_an_unknown_target(tmp_path, ds):
    pf = run_preflight(ds, csv_file(tmp_path, [row("J1", typ="Reverse", rev="ZZZ9", root="")]))
    assert pf.verdict == ATTENTION and "REVERSAL_TARGET_UNKNOWN" in codes(pf)


def test_reversal_of_a_published_practice_decision_is_just_a_note(tmp_path, ds):
    pf = run_preflight(ds, csv_file(tmp_path, [row("J1", typ="Reverse", rev="B008", root="")]))
    assert pf.verdict == SAFE
    r = pf.reversal_rows[0]
    assert "replayed first" in r["target_situation"] and r["outcome"] == "reversal_applied" and r["people"] == 3


def test_reversal_of_a_draft_double_reversal_and_chain_are_reported_as_empty(tmp_path, ds):
    pf = run_preflight(ds, csv_file(tmp_path, [
        row("J1", status="Draft"), row("J2", typ="Reverse", rev="J1", root=""),  # draft target
        row("J3"), row("J4", typ="Reverse", rev="J3", root=""), row("J5", typ="Reverse", rev="J3", root=""),  # double reversal
        row("J6", typ="Reverse", rev="J4", root="")]))  # chain
    assert pf.verdict == ATTENTION and "REVERSAL_EDGE" in codes(pf)
    out = {r["decision_id"]: r["outcome"] for r in pf.reversal_rows}
    assert out == {"J2": "reversal_noop", "J4": "reversal_applied", "J5": "reversal_noop", "J6": "reversal_noop"}
    assert next(a for a in pf.assumptions if a["id"] == "E")["affects"] == 3  # the register's reading E, counted for this file


def test_a_draft_reversal_is_reported(tmp_path, ds):
    pf = run_preflight(ds, csv_file(tmp_path, [row("J1"), row("J2", typ="Reverse", status="Draft", rev="J1", root="")]))
    assert "REVERSAL_EDGE" in codes(pf) and pf.reversal_rows[0]["outcome"] == "draft_logged"


def test_blank_reverses_id_is_read_from_the_text_when_unambiguous(tmp_path, ds):
    pf = run_preflight(ds, csv_file(tmp_path, [row("J1", typ="Reverse", root="", rev="", text="reverse B008 and withdraw prior instructions.")]))
    assert pf.reversal_rows[0]["target"] == "B008" and pf.verdict == SAFE


# ---------------------------------------------------------------- problems in the content
def test_unknown_work_item_duplicate_ids_and_odd_status(tmp_path, ds):
    pf = run_preflight(ds, csv_file(tmp_path, [row("J1", root="W999"), row("J2"), row("J2"), row("J3", status="Final")]))
    assert {"REJECTED", "DUPLICATE_IDS", "STATUS"} <= codes(pf, "warn") and pf.verdict == ATTENTION
    assert next(f for f in pf.findings if f.code == "DUPLICATE_IDS").decisions == ["J2"]
    assert "W999" in next(f for f in pf.findings if f.code == "REJECTED").message or "unknown" in next(f for f in pf.findings if f.code == "REJECTED").message.lower()


def test_missing_columns(tmp_path, ds):
    no_status = run_preflight(ds, csv_file(tmp_path, ["J1,W002,E006"], header="decision_id,root_work_id,decider_id", name="a.csv"))
    assert no_status.verdict == CANNOT and "NO_STATUS_COLUMN" in codes(no_status, "error")
    no_root = run_preflight(ds, csv_file(tmp_path, ["J1,Approved"], header="decision_id,status", name="b.csv"))
    assert no_root.verdict == CANNOT and "NO_ROOT_COLUMN" in codes(no_root, "error")
    no_vis = run_preflight(ds, csv_file(tmp_path, ["J1,W002,Approved"], header="decision_id,root_work_id,status", name="c.csv"))
    assert no_vis.verdict == ATTENTION and "NO_VISIBILITY_COLUMN" in codes(no_vis, "warn")


@pytest.mark.parametrize("make", [
    lambda t: t / "nope.csv",  # missing file
    lambda t: _write(t / "x.txt", b"hello"),  # unsupported type
    lambda t: _write(t / "e.csv", b""),  # empty
    lambda t: _write(t / "h.csv", (HEADER + "\n").encode()),  # header only
    lambda t: _write(t / "e.json", b"[]"),  # empty json list
    lambda t: _write(t / "bad.json", b"{not json"),  # corrupt json
    lambda t: _write(t / "bad.xlsx", b"this is not a zip file"),  # corrupt workbook
    lambda t: _write(t / "noid.csv", (HEADER + "\n,2026-11-29,P1,W002,E006,Cancel,Approved,Internal,,x\n").encode()),  # a row with no id
])
def test_unreadable_files_give_a_plain_verdict_never_a_traceback(tmp_path, ds, make):
    pf = run_preflight(ds, make(tmp_path))
    assert pf.verdict == CANNOT and not pf.can_run and pf.of_level("error")
    assert all("Traceback" not in f.message for f in pf.findings)


def _write(p, data):
    p.write_bytes(data)
    return p


# ---------------------------------------------------------------- formats the jury might use
def test_shuffled_columns_odd_headers_bom_crlf_and_status_variants_are_fine(tmp_path, ds):
    header = "Decision Text , STATUS,Decision-ID,Root Work ID,Visibility,reverses_id,decision_type,decider_id"
    p = tmp_path / "j.csv"
    rows = ["x, Approved ,J1,W002,Internal,,Cancel,E006", "y,approved,J2,W011,Internal,,Cancel,E002", "z,APPROVED ,J3,W030,Confidential,,Suspend,E030", "d,Draft,J4,W002,Internal,,Cancel,E006"]
    p.write_bytes(b"\xef\xbb\xbf" + "\r\n".join([header, *rows]).encode() + b"\r\n")
    pf = run_preflight(ds, p)
    assert pf.verdict == SAFE and (pf.approved, pf.drafts) == (3, 1) and pf.exports["ok"]


def _xlsx(tmp_path, name, sheets):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for title, rows in sheets:
        ws = wb.create_sheet(title)
        for r in rows:
            ws.append(r)
    p = tmp_path / name
    wb.save(p)
    return p


ONE = [HEADER.split(","), ["J1", "2026-11-29", "P001", "W002", "E006", "Cancel", "Approved", "Internal", "", "x"]]


def test_xlsx_with_a_sheet_named_decisions_reads_that_sheet(tmp_path, ds):
    pf = run_preflight(ds, _xlsx(tmp_path, "a.xlsx", [("Notes", [["nothing", "here"]]), ("Decisions", ONE)]))
    assert pf.decisions == 1 and pf.verdict == SAFE
    assert any("Reading sheet 'Decisions' of 2" in f.message for f in pf.findings)


def test_xlsx_with_no_sheet_named_decisions_warns_and_says_which_sheet_it_read(tmp_path, ds):
    """The loader reads the FIRST sheet when none is named like 'Decisions'. The preflight must say so, because that is a way to silently read the wrong data."""
    pf = run_preflight(ds, _xlsx(tmp_path, "b.xlsx", [("Notes", [["nothing", "here"]]), ("Unseen set", ONE)]))
    sheet = next(f for f in pf.findings if f.code == "SHEET")
    assert sheet.level == "warn" and "none is named like 'Decisions'" in sheet.message and "'Notes'" in sheet.message
    assert pf.verdict == CANNOT  # the first sheet has no decision rows


def test_json_input(tmp_path, ds):
    p = tmp_path / "j.json"
    p.write_text(json.dumps({"decisions": [{"decision_id": "J1", "root_work_id": "W002", "status": "Approved", "visibility": "Internal", "decision_type": "Cancel"}]}))
    assert run_preflight(ds, p).verdict == SAFE


# ---------------------------------------------------------------- order
def test_timestamp_order_is_reported_and_used_only_when_asked(tmp_path, ds):
    p = csv_file(tmp_path, [row("B", ts="2026-11-29 10:00:00"), row("A", ts="2026-11-29 09:00:00")])
    file_order = run_preflight(ds, p)
    assert file_order.processing_order == ["B", "A"] and file_order.order_mode == "file order"
    assert "ORDER_AGREE" in codes(file_order, "warn") and file_order.verdict == ATTENTION  # they differ: say so
    assert next(a for a in file_order.assumptions if a["id"] == "F")["affects"] == 1
    timed = run_preflight(ds, p, by_time=True)
    assert timed.processing_order == ["A", "B"] and timed.order_mode == "timestamp order"


def test_timestamp_order_requested_but_not_possible_falls_back_with_a_warning(tmp_path, ds):
    p = csv_file(tmp_path, [row("B", ts=""), row("A", ts="2026-11-29 09:00:00")])
    pf = run_preflight(ds, p, by_time=True)
    assert pf.processing_order == ["B", "A"] and "ORDER" in codes(pf, "warn") and pf.order_mode.startswith("file order")


# ---------------------------------------------------------------- the data it runs against, and the exports
def test_the_refund_demo_data_is_flagged_as_not_for_scoring():
    demo = load_dataset("data/PS02_refund_demo.xlsx")
    pf = run_preflight(demo, PRACTICE, dataset_label="refund demo (official data + 2 extra links)")
    assert pf.verdict == ATTENTION and "DEMO_DATA" in codes(pf, "warn") and "DATA_SIZES" in codes(pf, "warn")
    assert "do not use it for scoring" in next(f for f in pf.findings if f.code == "DEMO_DATA").message


def test_an_export_failure_is_an_error(monkeypatch, ds):
    def boom(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(pfmod, "write_csv", boom)
    pf = run_preflight(ds, PRACTICE)
    assert pf.verdict == CANNOT and not pf.exports["ok"] and "disk full" in pf.exports["error"] and "EXPORT" in codes(pf, "error")


# ---------------------------------------------------------------- the readings we run with
def test_every_reading_in_force_is_listed_in_the_ambiguity_register():
    register = (Path(__file__).resolve().parent.parent / "docs" / "analysis" / "ambiguity-register.md").read_text(encoding="utf-8")
    ids_in_register = set(re.findall(r"^\| ([A-Z]) \|", register, flags=re.M))
    assert {i for i, _ in ASSUMPTIONS} <= ids_in_register
    assert [a["id"] for a in assumptions_in_force()] == [i for i, _ in ASSUMPTIONS]


def test_the_closed_items_reading_is_visible_and_default_behaviour_is_unchanged(ds):
    """Reading A is what we run with: closed items stay in the work-item set. The preflight shows it; it must not change it."""
    o = Engine(ds).submit(ds.decisions_by_id["B029"])
    assert o.work_ids == ["W048", "W049"] and o.recipient_ids == ["E023"]
    a = next(x for x in run_preflight(ds, PRACTICE).assumptions if x["id"] == "A")
    assert "OPEN OR CLOSED" in a["reading"] and "B029" in a["decision_ids"]


# ---------------------------------------------------------------- command line
def test_cli_exit_codes_and_json(tmp_path, capsys):
    assert main(["preflight", PRACTICE]) == 0
    assert "RESULT: SAFE TO RUN" in capsys.readouterr().out
    late = csv_file(tmp_path, [row("J1", typ="Reverse", rev="J2", root=""), row("J2")])
    assert main(["preflight", str(late)]) == 1
    assert "NEEDS ATTENTION" in capsys.readouterr().out
    assert main(["preflight", str(tmp_path / "missing.csv")]) == 2
    assert "File not found" in capsys.readouterr().out
    assert main(["preflight", str(late), "--json"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert data["verdict"] == ATTENTION and data["reversal_rows"][0]["decision_id"] == "J1"


def test_cli_flags_the_demo_workbook(capsys):
    assert main(["--workbook", "data/PS02_refund_demo.xlsx", "preflight", PRACTICE]) == 1
    assert "REFUND DEMO" in capsys.readouterr().out


# ---------------------------------------------------------------- the panel in the UI
def _panel_app():
    import streamlit as st
    from ripple.model import load_dataset
    from ripple.preflight import run_preflight
    from ui_common import render_preflight
    ds = load_dataset()
    render_preflight(run_preflight(ds, st.session_state["pf_path"], False, "the hackathon workbook"))


@pytest.mark.parametrize("path,verdict", [(PRACTICE, "SAFE TO RUN"), ("tests/fixtures/jury_style_sample.csv", None)])
def test_the_ui_panel_renders_a_verdict(path, verdict):
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_function(_panel_app, default_timeout=60)
    at.session_state["pf_path"] = str(Path(path).resolve())
    at.run()
    assert [e.value for e in at.exception] == []
    banner = " ".join(x.value for x in list(at.success) + list(at.warning) + list(at.error))
    assert ("SAFE TO RUN" in banner or "NEEDS ATTENTION" in banner or "CANNOT RUN" in banner)
    if verdict:
        assert verdict in banner


def test_the_ui_panel_explains_a_bad_file_in_plain_words(tmp_path):
    from streamlit.testing.v1 import AppTest
    bad = _write(tmp_path / "bad.xlsx", b"not a workbook")
    at = AppTest.from_function(_panel_app, default_timeout=60)
    at.session_state["pf_path"] = str(bad)
    at.run()
    assert [e.value for e in at.exception] == []
    text = " ".join(e.value for e in at.error)
    assert "CANNOT RUN" in text and "could not be read" in text and "Traceback" not in text
