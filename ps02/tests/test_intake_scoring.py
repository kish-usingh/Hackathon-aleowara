"""Direct/indirect labelling, the detailed export, key comparison, and timestamp ordering."""
import csv

import pytest

from ripple.cli import main
from ripple.evaluate import read_key, score_against_key
from ripple.export import detail_rows, impact_label, write_csv
from ripple.intake import Engine
from ripple.model import order_decisions, parse_decision


def test_impact_labels_follow_the_books_diagram():
    assert [impact_label(h) for h in (0, 1, 2, 5)] == ["decision's own work", "direct", "indirect", "indirect"]


def test_detail_rows_label_every_work_item(ds):
    e = Engine(ds)
    o = e.submit(ds.decisions_by_id["B008"])
    rows = {r["work_id"]: r for r in detail_rows(ds, e, [o])}
    assert rows["W080"]["impact"] == "decision's own work" and rows["W074"]["impact"] == "direct" and rows["W075"]["impact"] == "indirect"
    assert rows["W076"]["owner_emailed"] == "no (work already closed)" and rows["W076"]["version_sent"] == ""
    assert rows["W074"]["version_sent"] == "redacted" and rows["W080"]["version_sent"] == "full"  # Internal vs Confidential clearance


def test_draft_has_no_detail_rows(ds):
    e = Engine(ds)
    assert detail_rows(ds, e, [e.submit(ds.decisions_by_id["B009"])]) == []


def test_our_own_output_scores_perfectly_against_itself(ds, tmp_path):
    e = Engine(ds)
    outs = e.run_sequence(ds.decisions)
    p = write_csv(outs, tmp_path / "key.csv")
    rows, s = score_against_key(Engine(ds).run_sequence(ds.decisions), read_key(p))
    assert s["scored"] == 60 and s["exact"] == 60 and s["mean_wi_f1"] == s["mean_recipient_f1"] == 1.0


@pytest.mark.parametrize("wi,rc", [("work_items", "recipients"), ("affected_work_items", "people"), ("WORK ITEM IDS", "Recipient IDs")])
def test_key_headers_are_matched_loosely(tmp_path, wi, rc):
    p = tmp_path / "k.csv"
    p.write_text(f"decision_id,{wi},{rc}\nD1,W001;W002,E003 E006\nD2,,\n")
    k = read_key(p)
    assert k["D1"] == ({"W001", "W002"}, {"E003", "E006"}) and k["D2"] == (set(), set())


def test_key_comparison_reports_exactly_what_is_wrong(ds, tmp_path):
    outs = Engine(ds).run_sequence(ds.decisions)
    p = write_csv(outs, tmp_path / "k.csv")
    key = read_key(p)
    wi, rc = key["B001"]
    key["B001"] = (wi - {"W003"}, rc | {"E999"})  # tamper: our answer now has an extra work item and misses a person
    rows, s = score_against_key(outs, key)
    r = next(x for x in rows if x["decision_id"] == "B001")
    assert r["extra_work"] == ["W003"] and r["missed_people"] == ["E999"] and r["wi_f1"] < 1 and r["rc_f1"] < 1 and s["exact"] == 59


def test_decision_missing_from_the_key_is_reported_not_scored(ds, tmp_path):
    outs = Engine(ds).run_sequence(ds.decisions[:3])
    p = tmp_path / "k.csv"
    p.write_text("decision_id,work_item_ids,recipient_ids\nB001,W002,E006\n")
    rows, s = score_against_key(outs, read_key(p))
    assert s["scored"] == 1 and s["not_in_key"] == 2


def test_empty_key_is_a_clear_error(tmp_path):
    p = tmp_path / "k.csv"
    p.write_text("a,b\n1,2\n")
    with pytest.raises(ValueError, match="no decision rows"):
        read_key(p)


def test_order_by_timestamp_when_asked_else_file_order():
    ds_ = [parse_decision({"decision_id": i, "status": "approved", "timestamp": t}) for i, t in (("B", "2026-09-02 10:00:00"), ("A", "2026-09-01 10:00:00"))]
    assert [d.decision_id for d in order_decisions(ds_)] == ["B", "A"]
    assert [d.decision_id for d in order_decisions(ds_, True)] == ["A", "B"]
    ds_.append(parse_decision({"decision_id": "C", "status": "approved"}))  # one has no timestamp: do not guess
    assert [d.decision_id for d in order_decisions(ds_, True)] == ["B", "A", "C"]


def test_cli_run_writes_detail_file_and_score_command(tmp_path, capsys):
    assert main(["run", "--out", str(tmp_path)]) == 0
    rows = list(csv.DictReader((tmp_path / "decision_details.csv").open()))
    assert {"ring", "impact", "owner_emailed", "version_sent"} <= set(rows[0]) and any(r["impact"] == "indirect" for r in rows)
    assert main(["score", "--key", str(tmp_path / "decision_outputs.csv")]) == 0
    assert "mean work F1 1.000" in capsys.readouterr().out
    bad = tmp_path / "bad.csv"
    bad.write_text("decision_id,work_item_ids,recipient_ids\nB001,W999,E999\n")
    assert main(["score", "--key", str(bad)]) == 1
