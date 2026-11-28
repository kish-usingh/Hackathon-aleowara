"""Owner: P2 (agent-engine). Sole owner of the instances and cases tables (P1, P2 policies).

P1: an instance is the Start/Complete pair with the same (case_id, step_instance); instances are
ordered by Start, then step_instance, then event_id, so input row order never matters.
P2: wait = Start(i) - Complete(i-1); the first instance waits from the case's opened_at.
All durations are whole minutes (nullable Int64; missing stays NA, never 0).
"""
from __future__ import annotations

import pandas as pd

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
    Finding,
    Tables,
)

# Fixed output order for flag lists, so flags are deterministic.
FLAG_ORDER = [
    FLAG_DATA_ISSUE, FLAG_ORPHAN_COMPLETE, FLAG_OPEN_STEP,
    FLAG_UNKNOWN_ACTIVITY, FLAG_OVERLAP, FLAG_NO_CASE_ROW,
]

_FLAG_CLAIMS = {
    FLAG_DATA_ISSUE: "Events dropped for a missing or unparseable timestamp",
    FLAG_ORPHAN_COMPLETE: "Complete events without a Start; instance dropped from the path",
    FLAG_OPEN_STEP: "Start events without a Complete; step kept with no processing time",
    FLAG_UNKNOWN_ACTIVITY: "Activities not in the domain SOP; kept in the path",
    FLAG_OVERLAP: "Steps starting before the prior step completed; wait clamped to 0",
    FLAG_NO_CASE_ROW: "Cases missing from the Cases table; opened_at taken as the first Start",
}


def _minutes(delta: pd.Series) -> pd.Series:
    """Timedelta -> rounded integer minutes, NA kept as NA."""
    return (delta.dt.total_seconds() / 60).round().astype("Int64")


def _key(s: pd.Series) -> pd.Series:
    return s.astype("string").str.strip()


def _opened_at(tables: Tables) -> pd.Series:
    """case_id -> parsed opened_at (first row wins on duplicate case_ids)."""
    if tables.cases is None or "case_id" not in tables.cases.columns:
        return pd.Series(dtype="datetime64[ns]", index=pd.Index([], dtype="string", name="case_id"))
    c = tables.cases.assign(case_id=_key(tables.cases["case_id"]))
    c = c.drop_duplicates("case_id").set_index("case_id")
    return pd.to_datetime(c["opened_at"], errors="coerce") if "opened_at" in c else pd.Series(pd.NaT, index=c.index)


def _flag_lists(mask_by_flag: dict[str, pd.Series], index: pd.Index) -> pd.Series:
    """Combine boolean masks into one list[str] per row, in FLAG_ORDER."""
    out = pd.Series([[] for _ in range(len(index))], index=index, dtype=object)
    for flag in FLAG_ORDER:
        mask = mask_by_flag.get(flag)
        if mask is None or not mask.any():
            continue
        out[mask] = out[mask].map(lambda fl, f=flag: fl + [f])
    return out


def _finding(flag: str, case_ids: pd.Series, event_ids: pd.Series) -> Finding:
    n = int(case_ids.nunique())
    return Finding(
        id=f"dq_{flag}", part=1, claim=f"{_FLAG_CLAIMS[flag]} ({n} cases)", metric=n,
        n_cases=n, event_ids=sorted(event_ids.dropna().astype(str).unique().tolist()),
        label="evidence",
    )


def instances(tables: Tables, domain: Domain) -> tuple[pd.DataFrame, list[Finding]]:
    """One row per activity instance, columns schema.INSTANCE_COLS."""
    ev = tables.events.copy()
    for col in ("actor_id", "department"):
        if col not in ev.columns:
            ev[col] = pd.NA
    ev["case_id"] = _key(ev["case_id"])
    ev["event_id"] = _key(ev["event_id"])
    ev["lifecycle"] = _key(ev["lifecycle"]).str.lower()
    ev["ts"] = pd.to_datetime(ev["timestamp"], errors="coerce")
    # Deterministic row order before anything positional happens.
    ev = ev.sort_values(["case_id", "step_instance", "ts", "event_id"], kind="mergesort")

    bad = ev["ts"].isna()
    dropped = ev[bad]
    ev = ev[~bad]

    cols = ["case_id", "step_instance", "activity", "actor_id", "department", "event_id", "ts"]
    starts = ev[ev["lifecycle"] == "start"][cols].drop_duplicates(["case_id", "step_instance"])
    comps = ev[ev["lifecycle"] == "complete"][cols].drop_duplicates(["case_id", "step_instance"])
    m = starts.merge(comps, on=["case_id", "step_instance"], how="outer",
                     suffixes=("_s", "_c"), indicator=True)
    orphans = m[m["_merge"] == "right_only"]
    m = m[m["_merge"] != "right_only"]

    inst = pd.DataFrame({
        "case_id": m["case_id"].astype("string"),
        "step_instance": m["step_instance"],
        "activity": m["activity_s"].fillna(m["activity_c"]),
        "start": m["ts_s"],
        "complete": m["ts_c"],
        "actor_id": m["actor_id_s"].fillna(m["actor_id_c"]),
        "department": m["department_s"].fillna(m["department_c"]),
        "start_event_id": m["event_id_s"],
        "complete_event_id": m["event_id_c"],
    })
    inst = inst.sort_values(["case_id", "start", "step_instance", "start_event_id"],
                            kind="mergesort").reset_index(drop=True)

    opened = _opened_at(tables)
    first_start = inst.groupby("case_id")["start"].transform("min")
    case_open = inst["case_id"].map(opened)
    no_row = ~inst["case_id"].isin(opened.index)
    anchor = case_open.where(~no_row, first_start)

    prev_complete = inst.groupby("case_id")["complete"].shift()
    is_first = inst.groupby("case_id").cumcount() == 0
    prev = prev_complete.where(~is_first, anchor)
    wait = _minutes(inst["start"] - prev)
    overlap = (wait < 0).fillna(False).astype(bool)
    inst["wait_min"] = wait.mask(overlap, 0)
    inst["proc_min"] = _minutes(inst["complete"] - inst["start"])

    open_step = inst["complete"].isna()
    unknown = ~inst["activity"].isin(domain.activities)
    data_issue = inst["case_id"].isin(dropped["case_id"])
    orphan = inst["case_id"].isin(orphans["case_id"])
    inst["flags"] = _flag_lists({
        FLAG_DATA_ISSUE: data_issue, FLAG_ORPHAN_COMPLETE: orphan, FLAG_OPEN_STEP: open_step,
        FLAG_UNKNOWN_ACTIVITY: unknown, FLAG_OVERLAP: overlap, FLAG_NO_CASE_ROW: no_row,
    }, inst.index)
    inst = inst[INSTANCE_COLS]

    findings: list[Finding] = []
    evidence = {
        FLAG_DATA_ISSUE: (dropped["case_id"], dropped["event_id"]),
        FLAG_ORPHAN_COMPLETE: (orphans["case_id"], orphans["event_id_c"]),
        FLAG_OPEN_STEP: (inst.loc[open_step, "case_id"], inst.loc[open_step, "start_event_id"]),
        FLAG_UNKNOWN_ACTIVITY: (inst.loc[unknown, "case_id"], pd.concat(
            [inst.loc[unknown, "start_event_id"], inst.loc[unknown, "complete_event_id"]])),
        FLAG_OVERLAP: (inst.loc[overlap, "case_id"], inst.loc[overlap, "start_event_id"]),
        FLAG_NO_CASE_ROW: (inst.loc[no_row & is_first, "case_id"],
                           inst.loc[no_row & is_first, "start_event_id"]),
    }
    for flag in FLAG_ORDER:
        case_ids, event_ids = evidence[flag]
        if len(case_ids):
            findings.append(_finding(flag, case_ids, event_ids))
    return inst, findings


def cases(inst: pd.DataFrame, tables: Tables, domain: Domain) -> tuple[pd.DataFrame, list[Finding]]:
    """One row per case, columns schema.CASE_COLS."""
    g = inst.groupby("case_id", sort=True)
    out = pd.DataFrame({
        "path": g["activity"].agg(lambda a: PATH_SEP.join(a.astype(str))),
        "n_steps": g.size(),
        "first_start": g["start"].min(),
        "last_seen": inst["complete"].fillna(inst["start"]).groupby(inst["case_id"]).max(),
        "flags": g["flags"].agg(lambda s: [f for f in FLAG_ORDER if any(f in fl for fl in s)]),
    })

    # Longest wait: max wait_min, ties to the earliest instance (inst is already in path order).
    w = inst[inst["wait_min"].notna()]
    w = w.sort_values("wait_min", ascending=False, kind="mergesort").drop_duplicates("case_id")
    w = w.set_index("case_id")
    out["longest_wait_activity"] = w["activity"].reindex(out.index)
    out["longest_wait_minutes"] = w["wait_min"].reindex(out.index).astype("Int64")

    opened = _opened_at(tables)
    out["opened_at"] = opened.reindex(out.index).fillna(out["first_start"])
    if tables.cases is not None:
        meta = tables.cases.assign(case_id=_key(tables.cases["case_id"])).drop_duplicates("case_id")
        meta = meta.set_index("case_id")
    else:
        meta = pd.DataFrame(index=pd.Index([], dtype="string"))
    for col in ("status", "route_authorization", "priority", "complexity"):
        out[col] = meta[col].reindex(out.index) if col in meta.columns else pd.NA

    anchor = out["first_start"] if domain.elapsed_start == "first_start" else out["opened_at"]
    out["elapsed_minutes"] = _minutes(out["last_seen"] - anchor)
    out = out.reset_index()[CASE_COLS]

    findings: list[Finding] = []
    if len(meta.index):
        idle = sorted(set(meta.index.dropna()) - set(out["case_id"]))
        if idle:
            findings.append(Finding(
                id="dq_case_without_events", part=1,
                claim=f"Cases rows with no events in the log ({len(idle)} cases): {', '.join(idle)}",
                metric=len(idle), n_cases=len(idle), event_ids=[], label="evidence",
            ))
    return out, findings
