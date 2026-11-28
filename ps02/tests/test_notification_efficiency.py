"""Notification efficiency: how many fewer people were told than a company-wide broadcast. (Idea from the teammate branch final-hardening.)"""
from ripple.export import aggregate_efficiency, detail_rows, notification_efficiency
from ripple.intake import Engine


def test_the_label_says_how_much_less_than_a_broadcast():
    e = notification_efficiency(4, 30, "applied")
    assert e["notified_count"] == 4 and e["spared_count"] == 26 and e["fewer_than_broadcast_pct"] == 86.7
    assert e["label"] == "notified 4 of 30 (86.7% fewer people than a company-wide broadcast)"


def test_drafts_and_empty_outcomes_say_nothing_was_sent():
    assert notification_efficiency(0, 30, "draft_logged")["label"] == "0 of 30, nothing sent"
    assert "nothing sent" in notification_efficiency(0, 30, "applied")["label"]


def test_the_run_summary_covers_all_sixty_practice_decisions(ds):
    outs = Engine(ds).run_sequence(ds.decisions)
    agg = aggregate_efficiency(outs, len(ds.employees))
    assert agg["decisions"] == 60 and agg["active_decisions"] == 54 and agg["total_employees"] == 30
    assert 0 < agg["mean_active_notified"] < 10 and agg["mean_active_fewer_than_broadcast_pct"] > 60 and agg["max_notified"] <= 30


def test_every_detail_row_carries_the_numbers(ds):
    eng = Engine(ds)
    outs = eng.run_sequence(ds.decisions)
    row = detail_rows(ds, eng, outs)[0]
    assert {"notified_count", "total_employees", "fewer_than_broadcast_pct", "notification_efficiency"} <= set(row)
