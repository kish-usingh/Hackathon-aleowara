from ripple.report import build, scale_check


def test_every_evaluation_scenario_passes():
    md = build("data/PS02_Ripple_Effect.xlsx", "data/PS02_refund_demo.xlsx", "tests/fixtures/jury_style_sample.csv")
    assert "**FAIL**" not in md and "24 of 24 scenarios pass" in md
    assert "Commit:" in md and "Sensitivity to alternative readings" in md
    assert "Limitations" in md


def test_propagation_scales():
    r = scale_check(3000)
    assert r["reached"] > 2000 and r["ms"] < 2000
