import copy

from ripple.evaluate import benchmark, f1, oracle
from ripple.intake import Engine


def test_f1_math():
    assert f1(set(), set()) == (1.0, 1.0, 1.0)  # both empty is correct (book p.16)
    assert f1({"a"}, set())[2] == 0.0 and f1(set(), {"a"})[2] == 0.0
    p, r, f = f1({"a", "b"}, {"b", "c"})
    assert (p, r, f) == (0.5, 0.5, 0.5)


def test_engine_matches_oracle_on_all_practice_decisions(ds):
    outs = Engine(ds).run_sequence(ds.decisions)
    rows, s = benchmark(ds, ds.decisions, outs)
    assert s["exact_matches"] == 60 and s["mean_wi_f1"] == 1.0 and s["mean_recipient_f1"] == 1.0


def test_harness_detects_errors(ds):
    """Negative control: a wrong answer must lower F1, otherwise the benchmark proves nothing."""
    outs = Engine(ds).run_sequence(ds.decisions)
    bad = copy.deepcopy(outs)
    bad[0].recipient_ids = bad[0].recipient_ids[:-1] + ["E999"]
    bad[1].work_ids = []
    rows, s = benchmark(ds, ds.decisions, bad)
    assert rows[0].rc_f1 < 1 and rows[1].wi_f1 == 0 and s["exact_matches"] == 58


def test_oracle_reversal_uses_referenced_scope(ds):
    key = oracle(ds, ds.decisions)
    assert key["B010"] == key["B008"] and key["B010"][0]
    assert key["B009"] == (set(), set())  # draft
