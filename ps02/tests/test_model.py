import json

import openpyxl
import pytest

from ripple.model import DataError, clearance_level, load_dataset, parse_decision, read_decisions_file


def test_row_counts_match_challenge_book(ds):
    assert len(ds.employees) == 30
    assert len({e.team for e in ds.employees.values()}) == 10
    assert len(ds.work_items) == 120
    assert len({w.program_id for w in ds.work_items.values()}) == 12
    assert ds.edge_count == 132
    assert len(ds.decisions) == 60
    assert len(ds.rules) == 5


def test_decision_status_normalised(ds):
    assert {d.status for d in ds.decisions} == {"approved", "draft"}
    assert sum(d.is_reversal for d in ds.decisions) == 6


def test_missing_visibility_fails_closed():
    d = parse_decision({"decision_id": "Z1", "status": "Approved"})
    assert d.is_confidential


def test_unknown_clearance_is_lowest():
    assert clearance_level(None) == 0 and clearance_level("TopSecret") == 0
    assert clearance_level("Confidential") == 1


def test_row_without_id_rejected():
    with pytest.raises(DataError):
        parse_decision({"status": "Approved"})


def _broken_copy(tmp_path, mutate):
    wb = openpyxl.load_workbook("data/PS02_Ripple_Effect.xlsx")
    mutate(wb)
    p = tmp_path / "broken.xlsx"
    wb.save(p)
    return p


def test_dangling_dependency_rejected(tmp_path):
    p = _broken_copy(tmp_path, lambda wb: wb["Dependencies"].append(["W999", "W001", "requires"]))
    with pytest.raises(DataError, match="unknown work item"):
        load_dataset(p)


def test_missing_sheet_rejected(tmp_path):
    p = _broken_copy(tmp_path, lambda wb: wb.remove(wb["Dependencies"]))
    with pytest.raises(DataError, match="Dependencies"):
        load_dataset(p)


def test_duplicate_work_item_rejected(tmp_path):
    p = _broken_copy(tmp_path, lambda wb: wb["Work_Items"].append(list(c.value for c in wb["Work_Items"][2])))
    with pytest.raises(DataError, match="duplicate work item"):
        load_dataset(p)


def test_decision_files_csv_json_xlsx(tmp_path):
    csv_p = tmp_path / "d.csv"
    csv_p.write_text("decision_id,status,visibility,root_work_id,decision_type\nJ1,approved,internal,W002,Cancel\n")
    json_p = tmp_path / "d.json"
    json_p.write_text(json.dumps([{"decision_id": "J2", "status": "DRAFT", "root_work_id": "W002"}]))
    assert read_decisions_file(csv_p)[0].decision_id == "J1"
    assert read_decisions_file(json_p)[0].status == "draft"
    assert len(read_decisions_file("data/PS02_Ripple_Effect.xlsx")) == 60
    with pytest.raises(DataError):
        read_decisions_file(tmp_path / "x.txt")
