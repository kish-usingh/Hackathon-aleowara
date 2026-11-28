"""P4: CLI pipeline vs the hand-built key (scripts/build_key.py), batch scoring, load errors."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from ps03 import cli

ROOT = Path(__file__).resolve().parents[1]
KEY = Path(__file__).with_name("key_client_delivery.csv")
KEY_COLS = ["path", "elapsed_minutes", "longest_wait_activity", "longest_wait_minutes"]


def _run_or_skip(input_path, workbook):
    try:
        return cli.run(input_path, workbook)
    except NotImplementedError as exc:
        import traceback
        mod = Path(traceback.extract_tb(exc.__traceback__)[-1].filename).stem
        pytest.skip(f"waiting on {mod}")


@pytest.fixture(scope="module")
def cd_result():
    wb = ROOT / "INNOVEDAM_2026_Participant_Pack" / "PS03_1_Client_Delivery.xlsx"
    return _run_or_skip(wb, wb)


def test_key_has_16_cases_2_per_pattern():
    key = pd.read_csv(KEY)
    assert len(key) == 16 and key["case_id"].is_unique
    assert key["pattern"].value_counts().eq(2).all() and key["pattern"].nunique() == 8


def test_run_reproduces_key(cd_result):
    key = pd.read_csv(KEY).set_index("case_id")
    scored = cli.score_table(cd_result).set_index("case_id")
    mismatches = []
    for cid, row in key.iterrows():
        assert cid in scored.index, f"{cid} missing from output"
        for col in KEY_COLS:
            got, want = scored.at[cid, col], row[col]
            if isinstance(want, str):
                ok = str(got) == want
            else:
                ok = int(got) == int(want)
            if not ok:
                mismatches.append(f"{cid} {col}: got {got!r}, want {want!r}")
    assert not mismatches, "\n".join(mismatches)


def test_score_table_columns(cd_result):
    scored = cli.score_table(cd_result)
    assert list(scored.columns) == cli.SCORE_COLS
    assert len(scored) == 125


@pytest.fixture
def jury_like(tmp_path, client_delivery):
    """Only Event_Log + Cases, under unfamiliar sheet names."""
    sheets = pd.read_excel(client_delivery, sheet_name=["Event_Log", "Cases"])
    path = tmp_path / "held_out.xlsx"
    with pd.ExcelWriter(path) as xw:
        sheets["Cases"].to_excel(xw, sheet_name="input_b", index=False)
        sheets["Event_Log"].to_excel(xw, sheet_name="input_a", index=False)
    return path


def test_cli_score_writes_125_rows(jury_like, client_delivery):
    _run_or_skip(jury_like, client_delivery)  # skip cleanly while engine/assess are stubs
    out = jury_like.with_name("scored.csv")
    proc = subprocess.run(
        [sys.executable, "-m", "ps03", "score", str(jury_like), "--domain", str(client_delivery),
         "--out", str(out)], cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    assert "125 cases scored" in proc.stdout
    scored = pd.read_csv(out)
    assert len(scored) == 125 and list(scored.columns) == cli.SCORE_COLS


def test_cli_default_out_path(jury_like, client_delivery):
    _run_or_skip(jury_like, client_delivery)
    assert cli.main(["score", str(jury_like), "--domain", str(client_delivery)]) == 0
    assert jury_like.with_name("held_out_scored.csv").exists()


def test_cli_no_event_table_exits_2(tmp_path, client_delivery):
    bad = tmp_path / "no_events.csv"
    pd.DataFrame({"case_id": ["C001"], "opened_at": ["2026-08-19 16:21:00"]}).to_csv(bad, index=False)
    proc = subprocess.run(
        [sys.executable, "-m", "ps03", "score", str(bad), "--domain", str(client_delivery)],
        cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 2
    assert "event log" in proc.stderr.lower()
    assert "Traceback" not in proc.stderr


def test_cli_missing_file_exits_2(tmp_path, client_delivery):
    rc = cli.main(["score", str(tmp_path / "nope.xlsx"), "--domain", str(client_delivery)])
    assert rc == 2


def test_app_compiles():
    subprocess.run([sys.executable, "-m", "py_compile", str(ROOT / "app.py")], check=True)
