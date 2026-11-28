"""My work: approvals waiting for me, my tasks, and what I have proposed."""
from __future__ import annotations

import streamlit as st

from ripple.workflow import eligible_approvers
from ui_common import approval_controls, esc, get_ds, go_cb, live, me, preview_card, ripple_circles, role, say, show_note, task_card, title

ds, sy, m = get_ds(), live(), me()
emp = ds.employees[m]
title("✅ My work", f"Signed in as {role(m)} ({m}) · {emp.clearance} clearance. Switch person in the sidebar to see someone else's view.")
show_note()

approvals = [p for p in sy.open_proposals()
             if (m in eligible_approvers(ds, p["decision"]) and m != p["proposer_id"] and p["state"] in ("pending", "confirmed"))
             or (m == p["proposer_id"] and p["state"] == "awaiting_author")]
if approvals:
    st.markdown("### 🟡 Waiting for you")
    for p in approvals:
        d = p["decision"]
        with st.container(border=True):
            st.markdown(f"**{esc(d.decision_id)}** · {esc('Reversal of ' + d.reverses_id if d.is_reversal else d.decision_type)} · from {esc(role(d.decider_id))} ({esc(d.decider_id)})")
            st.markdown(f"> {d.decision_text or ''}")
            pv = p["preview"]
            if pv["kind"] != "none" and pv["rings"]:
                left, right = st.columns([1.2, 1])
                with left:
                    ripple_circles(pv["rings"]["0"][0], set(pv["recipients"]))
                with right:
                    preview_card(pv)
            approval_controls(sy, p, f"mw_{d.decision_id}")

box = sy.engine.inbox(m)
st.markdown("### 📌 My tasks and messages")
if not box:
    say("<b>Nothing for you.</b> No decision so far touches your work, so you were not emailed. That is the point: people who are not affected are left alone.")
else:
    show = st.radio("Show", ["Needs me", "Everything"], horizontal=True)
    for a in reversed(box):
        needs = a["status"] in ("pending", "acknowledged") and not (a["kind"] != "act" and a["status"] == "acknowledged")
        if show == "Needs me" and not needs:
            continue
        task_card(a, sy.engine, "mw", m)

mine = [p for p in sy.proposals() if p["proposer_id"] == m]
if mine:
    st.markdown("### 📋 Decisions I proposed")
    for p in reversed(mine):
        d = p["decision"]
        c1, c2 = st.columns([5, 1])
        c1.markdown(f"**{esc(d.decision_id)}** · {esc(d.decision_type)} · “{esc((d.decision_text or '')[:80])}” — *{esc(p['state'])}*")
        c2.button("Open", key=f"mw_open_{d.decision_id}", on_click=go_cb, args=("decisions", d.decision_id))
