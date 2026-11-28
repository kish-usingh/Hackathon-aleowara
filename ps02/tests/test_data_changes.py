"""If the data changes: tolerant loading, plain-language data check, and a demo story that adapts."""
from dataclasses import replace

import openpyxl
import pytest

from ripple.checkdata import validate
from ripple.cli import main
from ripple.evaluate import benchmark
from ripple.intake import Engine
from ripple.model import DataError, load_dataset
from ripple.story import cast_state, pick_story, visibility_matrix
from ripple.system import RippleSystem

SRC = "data/PS02_Ripple_Effect.xlsx"


def variant(tmp_path, mutate=None):
    """A workbook with different-looking headers/sheet names, like a re-exported file."""
    wb = openpyxl.load_workbook(SRC)
    for ws in wb:
        for c in ws[1]:
            c.value = str(c.value).replace("_", " ").title()  # "work_id" -> "Work Id"
        ws.title = ws.title.replace("_", " ")  # "Work_Items" -> "Work Items"
    if mutate:
        mutate(wb)
    p = tmp_path / "variant.xlsx"
    wb.save(p)
    return p


def test_headers_and_sheet_names_are_tolerated(tmp_path):
    ds = load_dataset(variant(tmp_path))
    assert len(ds.work_items) == 120 and ds.edge_count == 132 and len(ds.decisions) == 60
    outs = Engine(ds).run_sequence(ds.decisions)
    assert benchmark(ds, ds.decisions, outs)[1]["exact_matches"] == 60


def test_alias_columns_are_applied(tmp_path):
    def rename(wb):
        wb["Decisions"]["F1"].value = "Decided By"  # was decider_id
        wb["Decisions"]["J1"].value = "Text"  # was decision_text
        wb["Work Items"]["C1"].value = "Title"  # was deliverable
    ds = load_dataset(variant(tmp_path, rename))
    assert ds.decisions[0].decider_id == "E006" and ds.decisions[0].decision_text.startswith("Budget revision")
    assert ds.work_items["W001"].deliverable == "Scope"


def test_unknown_status_counts_as_live_work_and_done_as_closed(tmp_path):
    def mutate(wb):
        ws = wb["Work Items"]
        for row in ws.iter_rows(min_row=2):
            if row[0].value == "W003":
                row[5].value = "In Progress"
            if row[0].value == "W002":
                row[5].value = "Done"
    ds = load_dataset(variant(tmp_path, mutate))
    assert ds.work_items["W003"].is_open and not ds.work_items["W002"].is_open
    rep = validate(variant(tmp_path, mutate))
    assert rep.ok and any("W003" in w and "WILL be told" in w for w in rep.warnings) and any("W002" in w and "NOT be told" in w for w in rep.warnings)


def test_public_visibility_is_not_redacted_but_unknown_fails_closed(tmp_path):
    ds = load_dataset(SRC)
    assert not replace(ds.decisions[0], visibility="public").is_confidential
    assert replace(ds.decisions[0], visibility="top secret").is_confidential


def test_missing_column_gives_actionable_message(tmp_path):
    def drop(wb):
        wb["Work Items"]["D1"].value = "Responsible"  # owner_id renamed to something unknown
    with pytest.raises(DataError, match="owner_id.*ALIASES"):
        load_dataset(variant(tmp_path, drop))


# ---------------------------------------------------------------- check-data
def test_checkdata_clean_on_released_workbook():
    rep = validate(SRC)
    assert rep.ok and rep.warnings == [] and rep.summary["work_items"] == 120


def test_checkdata_reports_every_problem_at_once(tmp_path):
    def break_it(wb):
        wb["Work_Items"].append(["W999", "P001", "Ghost", "E999", "Product", "Open", None, "Internal"])  # unknown owner
        wb["Dependencies"].append(["W001", "W404", "requires"])  # unknown prerequisite
        wb["Decisions"].append(["Z1", None, "P001", "W500", "E001", "Cancel", "Approved", "Internal", None, "x"])  # unknown root
        wb["Employees"].append(["E001", "Product", "Manager", None, "Internal"])  # duplicate id
    p = tmp_path / "broken.xlsx"
    wb = openpyxl.load_workbook(SRC)
    break_it(wb)
    wb.save(p)
    rep = validate(p)
    text = " | ".join(rep.errors)
    assert not rep.ok and len(rep.errors) >= 4
    assert "E999" in text and "W404" in text and "W500" in text and "E001" in text and "appears 2 times" in text


def test_checkdata_cli_exit_codes(tmp_path, capsys):
    assert main(["check-data"]) == 0
    assert "OK to run" in capsys.readouterr().out
    wb = openpyxl.load_workbook(SRC)
    wb.remove(wb["Dependencies"])
    p = tmp_path / "x.xlsx"
    wb.save(p)
    assert main(["check-data", str(p)]) == 1
    assert "Missing sheet 'Dependencies'" in capsys.readouterr().out
    (tmp_path / "not_excel.xlsx").write_text("hello")
    assert main(["check-data", str(tmp_path / "not_excel.xlsx")]) == 1


# ---------------------------------------------------------------- the demo story adapts
def test_story_is_picked_from_the_data(ds):
    s = pick_story(ds)
    assert s.decision.is_confidential and s.redacted_view and s.full_view
    assert s.approver != s.author and len(s.recipients) >= 2


def test_story_works_on_a_changed_dataset(tmp_path):
    """Make every decision Internal: the story must still exist, and say that redaction is skipped."""
    def mutate(wb):
        ws = wb["Decisions"]
        for row in ws.iter_rows(min_row=2):
            row[7].value = "Internal"
    ds = load_dataset(variant(tmp_path, mutate))
    s = pick_story(ds)
    assert s is not None and s.redacted_view is None and s.notes
    sysm = RippleSystem(ds)
    p = sysm.propose(replace(s.decision, status="draft"))
    r = sysm.approve(p["proposal_id"], p["approver_id"])
    assert r.outcome.recipient_ids and sysm.mailer.emails()[-1]["kind"] == "confirmation"


def test_story_none_when_no_usable_decision(tmp_path):
    def mutate(wb):
        ws = wb["Decisions"]
        for row in ws.iter_rows(min_row=2):
            row[6].value = "Draft"
    assert pick_story(load_dataset(variant(tmp_path, mutate))) is None


def test_cast_board_follows_the_story(ds):
    s = pick_story(ds)
    sysm = RippleSystem(ds)
    chips = lambda stage: {c["person"]: c["chip"] for c in cast_state(sysm, s, stage)}
    assert all("Not told" in v for k, v in chips("start").items() if k not in (s.author, s.approver))
    p = sysm.propose(replace(s.decision, status="draft"))
    assert chips("proposed")[s.approver].startswith("📧 Asked")
    sysm.approve(p["proposal_id"], p["approver_id"])
    c = chips("approved")
    assert "redacted" in c[s.redacted_view] and "Confirmation" in c[s.author]
    mine = next(a for a in sysm.engine.inbox(s.ack_person) if a["decision_id"] == s.decision.decision_id)
    sysm.engine.acknowledge(mine["action_id"], s.ack_person)
    assert "Acknowledged" in chips("acked")[s.ack_person]
    sysm.engine.complete(mine["action_id"], s.ack_person)  # finishing the task is what makes a reversal ask for an UNDO
    rp = sysm.propose_reversal(s.decision.decision_id, s.author)
    sysm.approve(rp["proposal_id"], rp["approver_id"])
    assert "review" in chips("reversed")[s.ack_person].lower()


def test_visibility_matrix_is_measured_from_real_emails(ds):
    s = pick_story(ds)
    sysm = RippleSystem(ds)
    p = sysm.propose(replace(s.decision, status="draft"))
    sysm.approve(p["proposal_id"], p["approver_id"])
    people, rows = visibility_matrix(sysm, s)
    by = {r["field"]: r for r in rows}
    for f in ("What was decided (the text)", "Type of decision", "Who decided"):
        assert by[f][s.full_view] is True and by[f][s.redacted_view] is False
    own = by["Their own work item and what to do"]
    assert own[s.full_view] is True and own[s.redacted_view] is True
