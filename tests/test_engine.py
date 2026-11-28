"""engine.instances / engine.cases: exact path, elapsed and longest wait (P1, P2)."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

from ps03 import engine
from ps03.schema import (
    CASE_COLS,
    FLAG_DATA_ISSUE,
    FLAG_NO_CASE_ROW,
    FLAG_OPEN_STEP,
    FLAG_ORPHAN_COMPLETE,
    FLAG_OVERLAP,
    FLAG_UNKNOWN_ACTIVITY,
    INSTANCE_COLS,
    PATH_SEP,
    Domain,
    Tables,
)


def _tables(wb) -> Tables:
    ev = pd.read_excel(wb, "Event_Log")
    ev["timestamp"] = pd.to_datetime(ev["timestamp"])
    cs = pd.read_excel(wb, "Cases")
    cs["opened_at"] = pd.to_datetime(cs["opened_at"])
    return Tables(events=ev, cases=cs)


def _domain(wb, **kw) -> Domain:
    sop = pd.read_excel(wb, "SOP").sort_values(["route", "sequence"])
    std = sop[sop["route"] == "Standard"]["activity"].tolist()
    alt = sop[sop["route"] != "Standard"]["activity"].tolist()
    return Domain(
        name=str(wb), standard_route=std, alternative_route=alt,
        mandatory_controls=set(sop.loc[sop["control"] == "Mandatory", "activity"]),
        alternative_only=set(alt) - set(std), final_activity=std[-1], **kw,
    )


def _run(tables: Tables, domain: Domain):
    inst, f1 = engine.instances(tables, domain)
    case_df, f2 = engine.cases(inst, tables, domain)
    return inst, case_df, f1 + f2


@pytest.fixture(scope="module")
def cd():
    wb = Path(__file__).resolve().parents[1] / "INNOVEDAM_2026_Participant_Pack" / "PS03_1_Client_Delivery.xlsx"
    return _tables(wb), _domain(wb)


# --- all four public workbooks -------------------------------------------------------------

def test_every_workbook_gives_125_clean_cases(workbook):
    inst, case_df, findings = _run(_tables(workbook), _domain(workbook))
    assert list(inst.columns) == INSTANCE_COLS
    assert list(case_df.columns) == CASE_COLS
    assert len(case_df) == 125 and case_df["case_id"].is_unique
    assert (case_df["path"].str.len() > 0).all()
    assert case_df["flags"].map(len).eq(0).all() and inst["flags"].map(len).eq(0).all()
    assert findings == []
    assert case_df["elapsed_minutes"].notna().all() and case_df["longest_wait_minutes"].notna().all()
    assert (inst["wait_min"] >= 0).all() and (inst["proc_min"] >= 0).all()


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_shuffled_rows_give_identical_output(workbook, seed):
    tables, domain = _tables(workbook), _domain(workbook)
    inst, case_df, _ = _run(tables, domain)
    shuffled = Tables(events=tables.events.sample(frac=1, random_state=seed),
                      cases=tables.cases.sample(frac=1, random_state=seed))
    inst2, case_df2, _ = _run(shuffled, domain)
    pd.testing.assert_frame_equal(inst, inst2)
    pd.testing.assert_frame_equal(case_df, case_df2)


# --- hand-computed Client delivery cases ---------------------------------------------------

def _hand(tables: Tables, case_id: str) -> dict:
    """Plain-Python expectation from the raw rows, independent of the engine."""
    rows = tables.events[tables.events["case_id"] == case_id].to_dict("records")
    opened = tables.cases.set_index("case_id").loc[case_id, "opened_at"].to_pydatetime()
    steps = {}
    for r in rows:
        steps.setdefault(r["step_instance"], {})[r["lifecycle"]] = r
    order = sorted(steps.values(), key=lambda s: s["Start"]["timestamp"])
    prev_end, waits, acts = opened, [], []
    for s in order:
        start = s["Start"]["timestamp"].to_pydatetime()
        waits.append(int((start - prev_end).total_seconds() // 60))
        acts.append(s["Start"]["activity"])
        prev_end = s["Complete"]["timestamp"].to_pydatetime()
    best = max(range(len(waits)), key=lambda k: (waits[k], -k))
    return {"path": PATH_SEP.join(acts), "elapsed": int((prev_end - opened).total_seconds() // 60),
            "lw_act": acts[best], "lw_min": waits[best]}


@pytest.mark.parametrize("case_id, kind", [
    ("C003", "standard"),
    ("C001", "queue delay > 480"),
    ("C032", "in progress"),
])
def test_client_delivery_hand_key(cd, case_id, kind):
    tables, domain = cd
    exp = _hand(tables, case_id)
    _, case_df, _ = _run(tables, domain)
    row = case_df.set_index("case_id").loc[case_id]
    assert (row["path"], row["elapsed_minutes"], row["longest_wait_activity"],
            row["longest_wait_minutes"]) == (exp["path"], exp["elapsed"], exp["lw_act"], exp["lw_min"])
    if kind == "queue delay > 480":
        assert exp["lw_min"] > 480
    if kind == "in progress":
        assert row["status"] == "In progress"


def test_first_step_waits_from_opened_at(cd):
    tables, domain = cd
    inst, _, _ = _run(tables, domain)
    first = inst.groupby("case_id").head(1).set_index("case_id")
    opened = tables.cases.set_index("case_id")["opened_at"]
    expected = ((first["start"] - opened.reindex(first.index)).dt.total_seconds() // 60).astype("Int64")
    assert first["wait_min"].tolist() == expected.tolist()


# --- data-quality fixtures -----------------------------------------------------------------

DOM = Domain(name="toy", standard_route=["A", "B", "C"], alternative_route=["A", "X", "C"],
             mandatory_controls={"B"}, alternative_only={"X"}, final_activity="C")
T0 = datetime(2026, 1, 1, 9, 0)


def _ev(case, step, act, life, minute):
    ts = pd.NaT if minute is None else T0 + pd.Timedelta(minutes=minute)
    return {"event_id": f"{case}-{step:02d}-{life[0]}", "case_id": case, "activity": act,
            "lifecycle": life, "timestamp": ts, "actor_id": "A1", "department": "D",
            "system": "S", "step_instance": step}


def _toy(events, cases=("K1",)):
    ev = pd.DataFrame(events)
    ev["timestamp"] = pd.to_datetime(ev["timestamp"])
    cs = pd.DataFrame({"case_id": list(cases), "opened_at": [T0] * len(cases),
                       "status": "Completed", "route_authorization": "Standard"})
    return Tables(events=ev, cases=cs)


def _ok(case="K1"):
    return [_ev(case, 1, "A", "Start", 10), _ev(case, 1, "A", "Complete", 20),
            _ev(case, 2, "B", "Start", 30), _ev(case, 2, "B", "Complete", 50),
            _ev(case, 3, "C", "Start", 60), _ev(case, 3, "C", "Complete", 70)]


def _replace(events, idx, **kw):
    out = [dict(e) for e in events]
    for i in idx:
        out[i].update(kw)
    return out


FIXTURES = {
    # A dropped Start leaves its Complete orphaned, so a missing Start timestamp sets both flags.
    # name: (events, cases, flag(s), expected path, elapsed, longest wait act, minutes, wait_min list)
    "clean (wait tie -> earliest)": (_ok(), ("K1",), None, "A > B > C", 70, "A", 10, [10, 10, 10]),
    "overlap": (_replace(_ok(), [4], timestamp=T0 + pd.Timedelta(minutes=40)), ("K1",),
                FLAG_OVERLAP, "A > B > C", 70, "A", 10, [10, 10, 0]),
    "open step": (_ok()[:5], ("K1",), FLAG_OPEN_STEP, "A > B > C", 60, "A", 10, [10, 10, 10]),
    "orphan complete": (_ok()[:2] + _ok()[3:], ("K1",), FLAG_ORPHAN_COMPLETE,
                        "A > C", 70, "C", 40, [10, 40]),
    "missing timestamp": (_replace(_ok(), [2], timestamp=pd.NaT), ("K1",),
                          [FLAG_DATA_ISSUE, FLAG_ORPHAN_COMPLETE], "A > C", 70, "C", 40, [10, 40]),
    "unknown activity": (_replace(_ok(), [2, 3], activity="Z"), ("K1",),
                         FLAG_UNKNOWN_ACTIVITY, "A > Z > C", 70, "A", 10, [10, 10, 10]),
    # no Cases row: anchor = first Start (minute 10), so first wait 0 and elapsed 60
    "missing Cases row": (_ok(), ("OTHER",), FLAG_NO_CASE_ROW, "A > B > C", 60, "B", 10, [0, 10, 10]),
}


@pytest.mark.parametrize("name", list(FIXTURES))
def test_data_quality_fixture(name):
    events, case_ids, flag, path, elapsed, lw_act, lw_min, waits = FIXTURES[name]
    inst, case_df, findings = _run(_toy(events, case_ids), DOM)
    row = case_df.set_index("case_id").loc["K1"]
    assert (row["path"], row["elapsed_minutes"], row["longest_wait_activity"],
            row["longest_wait_minutes"]) == (path, elapsed, lw_act, lw_min)
    assert inst["wait_min"].tolist() == waits
    dq = [f for f in findings if f.id.startswith("dq_") and f.id != "dq_case_without_events"]
    if flag is None:
        assert row["flags"] == [] and dq == []
    else:
        flags = flag if isinstance(flag, list) else [flag]
        assert row["flags"] == flags
        assert [f.id for f in dq] == [f"dq_{f}" for f in flags]
        assert all(f.n_cases == 1 and f.event_ids and f.label == "evidence" for f in dq)


def test_open_step_has_na_processing_not_zero():
    inst, _, _ = _run(_toy(_ok()[:5]), DOM)
    assert inst["proc_min"].isna().tolist() == [False, False, True]
    assert str(inst["proc_min"].dtype) == "Int64"


def test_cases_row_without_events_is_reported_not_emitted():
    _, case_df, findings = _run(_toy(_ok(), ("K1", "K9")), DOM)
    assert case_df["case_id"].tolist() == ["K1"]
    f = [f for f in findings if f.id == "dq_case_without_events"]
    assert len(f) == 1 and f[0].n_cases == 1 and "K9" in f[0].claim


@pytest.mark.parametrize("elapsed_start, expected", [("opened_at", 70), ("first_start", 60)])
def test_elapsed_start_switch(elapsed_start, expected):
    dom = Domain(**{**DOM.__dict__, "elapsed_start": elapsed_start})
    _, case_df, _ = _run(_toy(_ok()), dom)
    assert case_df["elapsed_minutes"].tolist() == [expected]

