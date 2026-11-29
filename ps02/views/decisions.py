"""Decisions: the pipeline board, and a detail page for each decision."""
from __future__ import annotations

import json
from dataclasses import replace

import pandas as pd
import streamlit as st

from ripple.model import Decision
from ripple.system import ApprovalError
from ripple.workflow import build_preview, build_reversal_plan
from ui_common import (COLS, TIER_BADGE, render_reversal_plan, reversal_log, approval_controls, badge, can_see_full, decisions_index, email_card, esc, get_ds, go_cb, live, me, preview_card, restricted_box,
                       impact_table, ripple_circles, role, say, show_note, stat, task_card, task_dashboard, title, who)

ds, sy, m = get_ds(), live(), me()
show_note()


def open_card(did: str):
    st.session_state.open_decision = did


def close_detail():
    st.session_state.pop("open_decision", None)


def board():
    title("📋 Decisions", "Every decision moves left to right: awaiting approval → in progress → completed. Open one to see everything about it.")
    idx = decisions_index(sy)
    if not idx:
        say("No decisions yet. Create one in <b>New decision</b>, take the <b>Guided tour</b>, or load history in <b>Data & scoring</b>.")
        c1, c2 = st.columns(2)
        c1.button("➕ New decision", type="primary", on_click=go_cb, args=("new",), width="stretch")
        c2.button("🎬 Guided tour", on_click=go_cb, args=("tour",), width="stretch")
        return
    cols = st.columns(4)
    for ci, (name, bg, fg) in enumerate(COLS):
        items = [x for x in idx if x["col"] == ci]
        with cols[ci]:
            st.markdown(f'<div class="colh" style="background:{bg};color:{fg}"><span>{name}</span><span>{len(items)}</span></div>', unsafe_allow_html=True)
            for x in sorted(items, key=lambda z: z["id"], reverse=True)[:12]:
                d = x["decision"]
                prog = f" · {x['progress'][0]}/{x['progress'][1]} done" if x["progress"] else ""
                rev = " · reversal pending" if x.get("pending_reversal") else ""
                if can_see_full(sy, x["id"], d.decider_id):
                    st.markdown(f'<div class="kcard kc{ci}"><div class="id">{esc(x["id"])} · {esc(x["label"])}</div><div class="tx">{esc((d.decision_text or "")[:90])}</div>'
                                f'<div class="mt">{esc(role(d.decider_id))} · {x["n"]} people{prog}{rev}</div></div>', unsafe_allow_html=True)
                else:  # nothing about a confidential decision, not even its type, author or size, reaches an uncleared viewer
                    st.markdown(f'<div class="kcard kc-conf"><div class="id">{esc(x["id"])} · 🔒 Confidential</div><div class="tx">Details restricted for your clearance.</div></div>', unsafe_allow_html=True)
                st.button("Open", key=f"o_{x['id']}", on_click=open_card, args=(x["id"],), width="stretch")
            if len(items) > 12:
                st.caption(f"+ {len(items) - 12} more")


def detail(did: str):
    st.button("← Back to the pipeline", on_click=close_detail)
    idx = {x["id"]: x for x in decisions_index(sy)}
    x = idx.get(did)
    if not x:
        st.warning("That decision no longer exists.")
        return
    d: Decision = x["decision"]
    p = x["proposal"]
    if not can_see_full(sy, did, d.decider_id):
        st.markdown(f'<p class="page-title">{esc(did)} · 🔒 Confidential decision</p>', unsafe_allow_html=True)
        st.markdown(f'{badge(x["stage"], "blue")} &nbsp;{badge("Confidential", "redacted")}', unsafe_allow_html=True)
        restricted_box("content, affected departments, timeline and messages")
        rev_ids = {q["decision"].decision_id for q in sy.proposals() if q["decision"].reverses_id == did}
        mine = [a for a in sy.engine.inbox(m) if a["decision_id"] in ({did} | rev_ids)]
        if mine:
            st.markdown("#### The instruction addressed to you")
            for a in mine:
                task_card(a, sy.engine, "dd", m)
        else:
            st.caption("This decision does not involve you, so nothing was sent to you.")
        return
    st.markdown(f'<p class="page-title">{esc(did)} · {esc(x["label"])}</p>', unsafe_allow_html=True)
    tone = {"Awaiting approval": "pending", "In progress": "blue", "Completed": "sent", "Reversed / rejected": "withdrawn"}[x["stage"]]
    st.markdown(f'{badge(x["stage"], tone)} &nbsp;{badge(d.visibility.title(), "redacted" if d.is_confidential else "blue")} &nbsp; by <b>{esc(who(d.decider_id))}</b>'
                + (f' &nbsp;<span class="badge b-pending">{esc(x["sub"])}</span>' if x.get("sub") else ""), unsafe_allow_html=True)
    st.markdown(f"> {d.decision_text or ''}")

    # ---------------- actions
    if x["stage"] == "Awaiting approval" and p:
        st.markdown("#### Review and decide")
        if d.is_reversal and d.reverses_id and (can_see_full(sy, d.reverses_id)):
            st.markdown("**If this reversal is approved, who gets what**")
            render_reversal_plan(build_reversal_plan(ds, sy.engine, d.reverses_id))
        approval_controls(sy, p, did)
    elif x["stage"] in ("In progress", "Completed") and not x.get("pending_reversal"):
        if st.button("↩ Reverse this decision", key=f"rev_{did}"):
            try:
                sy.propose_reversal(did, m)
                st.session_state.note = "Reversal proposed. A manager must approve it before anyone is told."
                st.rerun()
            except ApprovalError as ex:
                st.error(str(ex))
    elif x.get("pending_reversal"):
        rp = next((q for q in sy.open_proposals() if q["decision"].reverses_id == did), None)
        st.info("A reversal of this decision is waiting for approval.")
        if rp:
            st.markdown("**If the reversal is approved, who gets what**")
            render_reversal_plan(build_reversal_plan(ds, sy.engine, did))
            approval_controls(sy, rp, rp["decision"].decision_id)

    # ---------------- the ripple
    pv = build_preview(ds, sy.engine, replace(d, status="draft")).to_dict() if not d.is_reversal and d.root_work_id else None
    acts = [a for a in sy.engine.ledger() if a["decision_id"] == did and a["kind"] == "act"]
    if pv and pv["kind"] != "none":
        st.markdown("#### The ripple")
        left, right = st.columns([1.2, 1])
        with left:
            ripple_circles(d.root_work_id, {a["recipient_id"] for a in acts} or set(pv["recipients"]))
        with right:
            preview_card({**pv, "recipients": {a["recipient_id"]: a["work_ids"] for a in acts} or pv["recipients"]}, past=bool(acts))
    if d.root_work_id and not d.is_reversal:
        st.markdown("#### Affected work: direct and indirect")
        st.dataframe(impact_table(d.root_work_id, {a["recipient_id"] for a in acts}), hide_index=True, width="stretch")
    if acts:
        st.markdown("#### Tasks, by department")
        task_dashboard(sy, did)
        st.markdown("#### What each person received (a different message each)")
        for a in acts:
            with st.expander(f"{role(a['recipient_id'])} ({a['recipient_id']}) · {TIER_BADGE.get(a.get('tier'), ('',))[0]} · {a['title']}" + ("  🔒 redacted" if a["redacted"] else "")):
                st.text(a["body"])
        if x["stage"] in ("In progress", "Completed") and not x.get("pending_reversal"):
            with st.expander("If this decision is reversed: who gets what"):
                render_reversal_plan(build_reversal_plan(ds, sy.engine, did))
        if x["stage"] == "Reversed / rejected" and sy.engine.decision_states().get(did) == "reversed":
            st.markdown("#### What the reversal did")
            st.dataframe(pd.DataFrame(reversal_log(sy, did)), hide_index=True, width="stretch")

    # ---------------- timeline
    st.markdown("#### Timeline")
    rows = []
    rev_ids = {q["decision"].decision_id for q in sy.proposals() if q["decision"].reverses_id == did}
    for e in sy.engine.events():
        if e["decision_id"] in {did} | rev_ids and e["event"] in ("proposed", "approved_by_approver", "rejected_by_approver", "reversal_applied", "completed", "acknowledged", "applied", "drafts_edited", "drafts_confirmed"):
            rows.append((e["ts"], f"{e['event'].replace('_', ' ')} — {e['detail']}"))
    for em in sy.mailer.emails():
        if em["decision_id"] in {did} | rev_ids:
            rows.append((em["ts"], f"📧 {em['kind']} → {em['to_id']} ({em['status']})"))
    for ts, txt in sorted(rows)[:60]:
        st.markdown(f'<div class="feed">{esc(txt)}<br><small>{esc(ts.replace("T", " ")[:19])}</small></div>', unsafe_allow_html=True)


oid = st.session_state.get("open_decision")
if oid:
    detail(oid)
else:
    board()
