"""Intake: record decisions that are ALREADY decided (approved, draft or reversed). This is the benchmark path: straight to the rule engine."""
from __future__ import annotations

import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st

from ripple.evaluate import read_key, score_against_key
from ripple.preflight import run_preflight
from ripple.export import COLUMNS, detail_rows, rows as export_rows, DETAIL_COLUMNS
from ripple.model import DataError, order_decisions, parse_decision, read_decisions_file
from ripple.understand import TYPES
from ui_common import data_label, get_ds, intake_result, live, me, render_preflight, role, say, title, who

ds, m = get_ds(), me()
sy = live()


def _save_upload(up) -> str:
    """Write an uploaded file to a temp folder once per distinct content, so a page refresh does not leak a new file every time."""
    import hashlib
    data = up.getvalue()
    d = st.session_state.setdefault("intake_tmpdir", tempfile.mkdtemp(prefix="ripple_intake_"))
    path = Path(d) / f"{hashlib.sha1(data).hexdigest()[:12]}{Path(up.name).suffix.lower()}"
    if not path.exists():
        path.write_bytes(data)
    return str(path)
title("📥 Intake", "Record decisions that are already decided: approved, draft or reversed. They go straight to the rule engine (no approval step, no email).")
say("<b>Why this page exists.</b> The book says the system must <i>accept and interpret finalized decisions and avoid acting on drafts</i>, and that the jury will "
    "<i>introduce approved, draft and reversed decisions</i> and then <i>inspect redacted content and action status</i>. Do that here. "
    "On the file tab, Ripple first runs a <b>preflight</b> (a dry run that sends nothing) and tells you whether the file is safe to run. "
    "Decisions typed on <b>New decision</b> go through approval instead. The two lists of affected items and people are shown to everyone because they are what gets scored; "
    "message content still respects clearance.")

tab_one, tab_file = st.tabs(["One decision", "A file (jury or import)"])

# ---------------------------------------------------------------- one decision
with tab_one:
    known = sorted(set(ds.decisions_by_id) | set(sy.engine.decision_states()))
    n = len(st.session_state.get("intake_log", [])) + 1
    a, b, c = st.columns(3)
    did = a.text_input("Decision ID", f"J{n:03d}", key="in_id")
    dtype = b.selectbox("Type", TYPES + ["Reverse"], key="in_type")
    status = c.selectbox("Status", ["Approved", "Draft"], key="in_status")
    a, b, c = st.columns(3)
    vis = a.selectbox("Visibility", ["Internal", "Confidential"], key="in_vis")
    decider = b.selectbox("Decided by", sorted(ds.employees), index=sorted(ds.employees).index(m), format_func=who, key="in_by")
    is_rev = dtype == "Reverse"
    if is_rev:
        target = c.selectbox("Reverses decision", [""] + known, key="in_target")
        root = None
    else:
        root = c.selectbox("About work item", sorted(ds.work_items), key="in_root",
                           format_func=lambda w: f"{w} · {ds.work_items[w].deliverable} (program {ds.work_items[w].program_id})")
        target = ""
    text = st.text_input("Decision text", "Apply revised operational instruction." if not is_rev else "Reverse and withdraw prior instructions.", key="in_text")
    if st.button("Process this decision", type="primary", key="in_go"):
        d = parse_decision({"decision_id": did, "root_work_id": root, "program_id": ds.work_items[root].program_id if root else None, "decider_id": decider,
                            "decision_type": dtype, "status": status, "visibility": vis, "reverses_id": target or None, "decision_text": text})
        o = sy.ingest_finalized(d)
        st.session_state.setdefault("intake_log", []).append((d, o))
    log = st.session_state.get("intake_log", [])
    if log:
        st.markdown("#### Result, newest first")
        for i, (d, o) in enumerate(reversed(log)):
            with st.container(border=True):
                intake_result(sy, d, o, f"one{i}")
        if st.button("Clear this list"):
            st.session_state.intake_log = []
            st.rerun()

# ---------------------------------------------------------------- a file
with tab_file:
    st.caption("Same columns as the Decisions sheet. Decisions run strictly in order so a reversal can find the decision it reverses.")
    up = st.file_uploader("Decisions file (.xlsx / .csv / .json)", type=["xlsx", "csv", "json"], key="intake_file")
    o1, o2 = st.columns(2)
    fresh = o1.checkbox("Start from an empty workspace first (recommended for a clean run)", True, help="Clears proposals, tasks and emails in the shared workspace (everyone sees it); the data and logins stay.")
    by_time = o2.checkbox("Process in timestamp order instead of file order", False)
    key_up = st.file_uploader("Key file (optional): decision_id + work item ids + recipient ids", type=["csv", "xlsx", "json"], key="intake_key")
    pf, tmp = None, None
    if up is not None:
        tmp = _save_upload(up)  # once per distinct file content
        pf = run_preflight(ds, tmp, by_time, data_label())
        render_preflight(pf)
    if up is not None and st.button("Run in order", type="primary", key="file_go", disabled=not (pf and pf.can_run)):
        try:
            decisions = order_decisions(read_decisions_file(tmp), by_time)
            key = None
            if key_up is not None:
                with tempfile.NamedTemporaryFile(suffix=Path(key_up.name).suffix, delete=False) as kf:
                    kf.write(key_up.getvalue())
                key = read_key(kf.name)
            if fresh:
                live().clear_workspace()
                st.session_state.pop("open_decision", None)
            target_sys = live()
            outs = [target_sys.ingest_finalized(d) for d in decisions]
            st.session_state.intake_run = {"decisions": decisions, "outs": outs, "key": key, "name": up.name}
            st.rerun()
        except (DataError, KeyError, ValueError) as ex:
            st.error(f"Could not process the file: {ex}")
    run = st.session_state.get("intake_run")
    if run:
        sy = live()
        decisions, outs = run["decisions"], run["outs"]
        st.success(f"Ran {len(outs)} decisions from {run['name']} in order.")
        df = pd.DataFrame(export_rows(outs), columns=COLUMNS)
        st.dataframe(df, hide_index=True, width="stretch")
        det = pd.DataFrame(detail_rows(ds, sy.engine, outs), columns=DETAIL_COLUMNS)
        d1, d2 = st.columns(2)
        d1.download_button("⬇ decision_outputs.csv (the two sets per decision)", df.to_csv(index=False), "decision_outputs.csv", "text/csv", width="stretch")
        d2.download_button("⬇ decision_details.csv (direct / indirect, who was emailed)", det.to_csv(index=False), "decision_details.csv", "text/csv", width="stretch")
        if run["key"]:
            rows_, s = score_against_key(outs, run["key"])
            st.markdown("#### Compared with the key")
            k = st.columns(4)
            k[0].metric("Decisions scored", s["scored"])
            k[1].metric("Exactly right", f"{s['exact']} / {s['scored']}")
            k[2].metric("Work-item F1", f"{s['mean_wi_f1']:.3f}")
            k[3].metric("Recipient F1", f"{s['mean_recipient_f1']:.3f}")
            show = pd.DataFrame([{k_: (", ".join(v) if isinstance(v, list) else v) for k_, v in r.items()} for r in rows_])
            st.dataframe(show, hide_index=True, width="stretch")
        st.markdown("#### Inspect each decision (sets, direct/indirect, each recipient's message and status)")
        for d, o in zip(decisions, outs):
            with st.expander(f"{d.decision_id} · {d.status.title()} · {d.decision_type or ''} → {len(o.work_ids)} work items, {len(o.recipient_ids)} people"):
                intake_result(sy, d, o, f"f_{d.decision_id}")
