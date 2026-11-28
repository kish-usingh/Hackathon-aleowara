"""New decision: type it in plain English, confirm what was understood, see the ripple, send for approval."""
from __future__ import annotations

import streamlit as st

from ripple.model import parse_decision
from ripple.system import ApprovalError
from ripple.understand import TYPES, understand
from ripple.workflow import build_preview, default_approver
from ui_common import (esc, get_ds, get_llm, go_cb, live, me, preview_card, ripple_circles, role, say, show_note, title)

ds, sy, m = get_ds(), live(), me()
title("➕ New decision", f"You are {role(m)} ({m}). Type the decision in plain English; Ripple works out who it affects.")
st.caption("A decision typed here goes to a manager for approval before anyone is told. Already decided (approved, draft or reversed) and just need to record it? Use **Intake**.")
show_note()
if st.session_state.get("err"):
    st.error(st.session_state.pop("err"))

text = st.text_input("What was decided?", "Reduce refund window to 14 days.", key="boss_text")
if st.button("🧠 Understand it", type="primary", key="und_btn"):
    st.session_state.und = understand(ds, text, get_llm())
u = st.session_state.get("und")
if u is not None and u.text != text.strip():
    st.caption("The sentence changed. Press “Understand it” again.")
if u is None:
    st.caption("Try: “Postpone the launch by 2 weeks”, “Pause the security audit, it is confidential”, “Cut the marketing budget by 10%”.")
else:
    tone = {"high": "🟢 confident", "medium": "🟡 fairly sure", "low": "🔴 not sure, please check"}[u.confidence]
    say(f"<b>What I understood</b> ({esc(u.engine)}) · {tone}<br>"
        f"• <b>Type:</b> {esc(u.decision_type)} (from {esc(u.type_reason)})<br>"
        f"• <b>Topic:</b> {esc(u.topic or 'not recognised')}" + (f" · usually involves: {esc(', '.join(u.topic_teams))}" if u.topic_teams else "") + "<br>"
        f"• <b>Detail:</b> {esc(u.detail or 'none found')}<br>"
        f"• <b>Visibility:</b> {esc(u.visibility)} ({esc(u.visibility_reason)})")
    st.caption("This is a suggestion. You confirm or change it. Nothing has been sent.")
    f1, f2, f3 = st.columns([2.4, 1, 1])
    cand = {c.label(ds): c.work_id for c in u.candidates}
    manual = "— I'll choose the work myself —"
    pick = f1.selectbox("Which work does this concern?", list(cand) + [manual], key=f"und_root_{u.text}")
    if pick == manual:
        root = st.selectbox("Pick the work item", sorted(ds.work_items), key=f"und_manual_{u.text}",
                            format_func=lambda w: f"{w} · {ds.work_items[w].deliverable} (program {ds.work_items[w].program_id}) · {ds.work_items[w].team}")
    else:
        root = cand[pick]
    dtype = f2.selectbox("Type", TYPES, index=TYPES.index(u.decision_type), key=f"und_type_{u.text}")
    vis = f3.selectbox("Visibility", ["Internal", "Confidential"], index=["Internal", "Confidential"].index(u.visibility), key=f"und_vis_{u.text}")
    dec = parse_decision({"decision_id": f"N{len(sy.proposals()) + 1:03d}", "root_work_id": root, "decision_type": dtype, "status": "draft", "visibility": vis,
                          "decision_text": u.text, "program_id": ds.work_items[root].program_id, "decider_id": m})
    try:
        ap = default_approver(ds, dec)
        pv = build_preview(ds, sy.engine, dec).to_dict()
        st.markdown("### The ripple: who this would touch")
        left, right = st.columns([1.2, 1])
        with left:
            ripple_circles(root, set(pv["recipients"]))
        with right:
            preview_card(pv)
        st.button(f"📤 Send to the {role(ap)} for approval", type="primary", key="boss_send", on_click=lambda: _send(dec, ap))
    except (ApprovalError, ValueError) as ex:
        st.error(str(ex))


def _send(dec, ap):
    try:
        p = sy.propose(dec, ap)
        st.session_state.note = (f"Sent as {p['decision'].decision_id}. {role(ap)} ({ap}) has been emailed. Nobody affected has been told yet. "
                                 "Open Decisions to follow it.")
        st.session_state.open_decision = p["decision"].decision_id
        st.session_state.go_to = "decisions"
    except ApprovalError as ex:
        st.session_state.note = None
        st.session_state.err = str(ex)
