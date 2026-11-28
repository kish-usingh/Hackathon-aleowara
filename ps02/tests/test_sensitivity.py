"""Tests for T8: sensitivity analysis of alternative readings of ambiguous rules."""
from __future__ import annotations

from ripple.cli import main
from ripple.evaluate import benchmark
from ripple.intake import Engine
from ripple.model import parse_decision
from ripple.sensitivity import analyze_sensitivity, format_sensitivity_markdown


def test_sensitivity_command_and_counts_on_practice_set(ds, capsys):
    rows = analyze_sensitivity(ds)
    by_code = {r.code: r for r in rows}
    assert set(by_code) == {"a", "b", "c", "d", "e"}
    # (a) Open work items only changes 23/60 work-item sets, 0 recipient sets
    assert by_code["a"].diff_work_set == 23 and by_code["a"].diff_recipient_set == 0
    # (b) Exclude decider changes 52/60 recipient sets, 0 work-item sets
    assert by_code["b"].diff_work_set == 0 and by_code["b"].diff_recipient_set == 52
    # (c) Add decider's manager changes 54/60 recipient sets, 0 work-item sets
    assert by_code["c"].diff_work_set == 0 and by_code["c"].diff_recipient_set == 54
    # (d) and (e) do not change practice set outputs
    assert by_code["d"].diff_either == 0
    assert by_code["e"].diff_either == 0

    md = format_sensitivity_markdown(rows)
    assert "(a)" in md and "23 / 60" in md and "52 / 60" in md and "54 / 60" in md
    assert main(["sensitivity"]) == 0
    assert "23 / 60" in capsys.readouterr().out


def test_reversal_of_draft_returns_scope_toggle_and_default_unchanged(ds):
    d_draft = ds.decisions_by_id["B009"]  # draft on W021
    rev = parse_decision({"decision_id": "R_B009", "decision_type": "Reverse", "status": "Approved", "reverses_id": "B009"})

    # Default behaviour: reversal of a draft is a no-op with empty sets
    e_def = Engine(ds)
    e_def.submit(d_draft)
    o_def = e_def.submit(rev)
    assert o_def.outcome == "reversal_noop" and o_def.work_ids == [] and o_def.recipient_ids == []

    # Alternative reading (d): returns the referenced draft's scope
    e_alt = Engine(ds, reverse_draft_returns_scope=True)
    e_alt.submit(d_draft)
    o_alt = e_alt.submit(rev)
    assert o_alt.outcome == "reversal_applied" and d_draft.root_work_id in o_alt.work_ids and len(o_alt.recipient_ids) > 0

    # Default benchmark on all 60 practice decisions stays 1.000
    outs = Engine(ds).run_sequence(ds.decisions)
    _, s = benchmark(ds, ds.decisions, outs)
    assert s["exact_matches"] == 60 and s["mean_wi_f1"] == 1.0 and s["mean_recipient_f1"] == 1.0
