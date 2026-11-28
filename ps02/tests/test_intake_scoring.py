"""Direct/indirect labelling, the detailed export, key comparison, and timestamp ordering."""
import csv

import pytest

from ripple.cli import main
from ripple.evaluate import read_key, score_against_key
from ripple.export import COLUMNS, aggregate_efficiency, detail_rows, impact_label, notification_efficiency, write_csv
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


def test_notification_efficiency_on_approved_draft_and_reversal(ds):
    e = Engine(ds)
    # Approved decision B008 notifies 3 of 30 employees (90.0% fewer than company-wide broadcast)
    o_app = e.submit(ds.decisions_by_id["B008"])
    eff_app = notification_efficiency(len(o_app.recipient_ids), len(ds.employees), o_app.outcome)
    assert eff_app["notified_count"] == 3 and eff_app["total_employees"] == 30
    assert eff_app["fewer_than_broadcast_pct"] == 90.0
    assert eff_app["label"] == "notified 3 of 30 (90.0% fewer people than a company-wide broadcast)"

    # Draft decision B009 shows "0 of 30, nothing sent"
    o_drf = e.submit(ds.decisions_by_id["B009"])
    eff_drf = notification_efficiency(len(o_drf.recipient_ids), len(ds.employees), o_drf.outcome)
    assert eff_drf["notified_count"] == 0
    assert eff_drf["label"] == "0 of 30, nothing sent"

    # Reversal decision B010 reverses B008 and notifies the same 3 of 30 holders
    o_rev = e.submit(ds.decisions_by_id["B010"])
    eff_rev = notification_efficiency(len(o_rev.recipient_ids), len(ds.employees), o_rev.outcome)
    assert eff_rev["notified_count"] == 3
    assert eff_rev["label"] == "notified 3 of 30 (90.0% fewer people than a company-wide broadcast)"

    # Reversal of a draft (no-op) shows 0 of 30
    o_noop = e.submit(parse_decision({"decision_id": "R_DRF", "decision_type": "Reverse", "status": "Approved", "reverses_id": "B009"}))
    eff_noop = notification_efficiency(len(o_noop.recipient_ids), len(ds.employees), o_noop.outcome)
    assert eff_noop["notified_count"] == 0 and "notified 0 of 30" in eff_noop["label"]

    # Detail rows include notification_efficiency and decision_outputs.csv columns stay unchanged
    assert COLUMNS == ["decision_id", "outcome", "work_item_ids", "recipient_ids"]
    drows = detail_rows(ds, e, [o_app, o_drf, o_rev])
    assert all(r["notification_efficiency"] == "notified 3 of 30 (90.0% fewer people than a company-wide broadcast)" for r in drows)

    # Aggregate over all 60 practice decisions
    all_outs = Engine(ds).run_sequence(ds.decisions)
    agg = aggregate_efficiency(all_outs, len(ds.employees))
    assert agg["decisions"] == 60 and agg["total_employees"] == 30
    assert 0 < agg["mean_notified"] < 30 and 0 < agg["max_notified"] <= 30
    assert agg["mean_fewer_than_broadcast_pct"] > 70.0
