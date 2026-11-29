"""Data & scoring: load your own data, score against the rule-derived key, run the jury's unseen file."""
from __future__ import annotations

import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st

from ripple.checkdata import validate
from ripple.evaluate import benchmark
from ripple.export import COLUMNS, rows as export_rows
from ripple.intake import Engine
from ripple.model import DEFAULT_WORKBOOK, DataError, load_dataset, read_decisions_file
from ui_common import data_label, get_ds, go_cb, live, me, render_readings_in_force, reset_all, say, stat, title, use_official_data, use_refund_demo, use_refund_policy_demo, use_uploaded_workbook

ds, sy = get_ds(), live()
title("⚙️ Data & scoring", "Load different data, see how the engine scores, and run the jury's unseen decisions.")

st.markdown("### Your data")
say("Ripple reads a workbook with four sheets: <b>Employees, Work_Items, Dependencies, Decisions</b>. If your data changes, load the new workbook here. "
    "Ripple checks it, explains every problem in plain words, and everything (including the tour) re-adapts. Nothing is hard-coded.")
st.markdown(f"Currently using: **{data_label()}**")
demo_file = Path(DEFAULT_WORKBOOK).parent / "PS02_refund_demo.xlsx"
c1, c2 = st.columns(2)
if demo_file.exists():
    c1.button("🍔 Use the refund demo data", on_click=use_refund_demo, width="stretch",
              help="Official workbook plus two extra links so a refund decision reaches both Finance and Support. For demos only, not for scoring.")
policy_file = demo_file.parent / "PS02_refund_policy_demo.xlsx"
if policy_file.exists():
    st.button("🗺️ Use the refund policy map (9 teams, 13 links, each justified)", on_click=use_refund_policy_demo, width="stretch",
              help="Official workbook plus one hand-designed program. Shows tiers (full / need to act / FYI) and a reversal with a never-told person. See docs/analysis/refund-policy-map.md. For demos only.")
if data_label() != "the hackathon workbook":
    c2.button("↩ Go back to the hackathon data", on_click=use_official_data, width="stretch")
up_data = st.file_uploader("Load a different company workbook (.xlsx)", type=["xlsx"], key="data_up")
if up_data is not None:
    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as fh:
        fh.write(up_data.getvalue())
    rep = validate(fh.name)
    if rep.summary:
        st.markdown("**Found:** " + ", ".join(f"{v} {k.replace('_', ' ')}" for k, v in rep.summary.items()))
    for e in rep.errors:
        st.error(e)
    for w in rep.warnings:
        st.warning(w)
    if rep.ok:
        st.success("This workbook can be used." + (" (with the warnings above)" if rep.warnings else ""))
        if st.button("Use this data", type="primary", key="use_data"):
            try:
                load_dataset(fh.name)  # fail here, with a plain message, before anything is switched
                use_uploaded_workbook(up_data.getvalue(), up_data.name)
                st.rerun()
            except DataError as ex:
                st.error(str(ex))
    else:
        st.info("Fix the errors above in your file and upload it again. The same check on the command line: `python -m ripple check-data FILE`.")

st.divider()
st.markdown("### Scorecard")
say("The jury feeds decisions that are <b>already approved or draft</b> and scores <b>sets</b>: which work items and which people, using precision, recall and F1 "
    "(both empty counts as correct). That path goes straight to the rule engine. The approval and email workflow is for decisions created inside the system.")
st.caption("No official answer key is released for the 60 practice decisions. Our key comes from a separate second implementation of the workbook rules (R1–R5). The jury's real key stays secret.")
with st.expander("Readings we run with (what the score depends on)"):
    st.caption("Where the rules leave room we chose a reading and measured what it would change: docs/analysis/ambiguity-register.md. These are unchanged by any check.")
    render_readings_in_force()
if st.button("Score the practice decisions", type="primary"):
    outs = Engine(ds).run_sequence(ds.decisions)
    rows_, s = benchmark(ds, ds.decisions, outs)
    c = st.columns(3)
    stat(c[0], f"{s['mean_wi_f1']:.3f}", "work-item F1")
    stat(c[1], f"{s['mean_recipient_f1']:.3f}", "recipient F1")
    stat(c[2], f"{s['exact_matches']} / {s['decisions']}", "decisions exactly right")
    st.dataframe(pd.DataFrame([r.__dict__ for r in rows_]).drop(columns=["missed_wi", "extra_wi", "missed_rc", "extra_rc"]), hide_index=True, width="stretch", height=300)

st.divider()
st.markdown("### Load historical decisions")
st.caption("Replays the decisions from the workbook into your workspace (no emails: they were executed long ago) so Decisions, People and My work have data and reversals have targets.")
if st.button("Load the historical decisions", key="replay"):
    for x in ds.decisions:
        sy.ingest_finalized(x)
    st.success("Loaded. Open Decisions.")

st.divider()
st.markdown("### Unseen test (jury file)")
st.caption("The jury's unseen decisions are checked (preflight) and run on the Intake page, where you can also introduce single approved, draft and reversed decisions, inspect redacted content and action status, and compare with a key.")
st.button("📥 Open Intake", type="primary", on_click=go_cb, args=("intake",))
