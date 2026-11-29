"""Home: what needs you, and how decisions are moving."""
from __future__ import annotations

import streamlit as st

from ripple.workflow import eligible_approvers
from ui_common import (activity, decisions_index, esc, get_ds, go_cb, live, me, role, say, show_note, stat, title, use_refund_demo)

ds, sy, m = get_ds(), live(), me()
idx = decisions_index(sy)
title(f"Welcome, {role(m)}", "Your command centre: what needs you, and how decisions are moving.")
show_note()

if not idx:
    say("<b>New here?</b> Ripple makes sure that when a company decision is made, <b>exactly the people it affects</b> hear about it, each sees only what they "
        "may see, and the decision can be undone cleanly. Pick one way in:")
    c1, c2, c3 = st.columns(3)
    c1.button("🎬 Take the 3-minute tour", type="primary", on_click=go_cb, args=("tour",), width="stretch")
    c2.button("➕ Create your first decision", on_click=go_cb, args=("new",), width="stretch")
    c3.button("🍔 Load the refund demo data", on_click=use_refund_demo, width="stretch",
              help="Official data plus two links so a refund decision reaches both Finance and Support.")

acts = [a for a in sy.engine.ledger() if a["kind"] == "act"]
live_acts = [a for a in acts if a["status"] != "withdrawn"]
done = sum(a["status"] == "done" for a in live_acts)
stages = {k: sum(1 for x in idx if x["stage"] == k) for k in ("Awaiting approval", "In progress", "Completed", "Reversed / rejected")}
people = len(ds.employees)
spared = [1 - x["n"] / people for x in idx if x["stage"] in ("In progress", "Completed") and x["n"]]
c = st.columns(5)
stat(c[0], stages["Awaiting approval"] + stages["In progress"], "decisions in flight")
stat(c[1], sum(a["status"] == "pending" for a in acts), "tasks waiting")
stat(c[2], f"{done / len(live_acts):.0%}" if live_acts else "–", "tasks done")
stat(c[3], f"{sum(spared) / len(spared):.0%}" if spared else "–", "people left alone, on average")
stat(c[4], len(sy.mailer.emails()), "emails sent")

st.markdown("### Needs your attention")
shown = False
for p in sy.open_proposals():
    d = p["decision"]
    if m in eligible_approvers(ds, d) and m != p["proposer_id"] and p["state"] in ("pending", "confirmed"):
        shown = True
        left, right = st.columns([5, 1])
        what = "📬 <b>Ready to send</b> (final messages confirmed)" if p["state"] == "confirmed" else "🟡 <b>Approval needed</b>"
        kind = "Reversal of " + d.reverses_id if d.is_reversal else d.decision_type
        left.markdown(f'<div class="attn attn-amber">{what}: {esc(d.decision_id)} · {esc(kind)} from {esc(role(d.decider_id))}: “{esc(d.decision_text or "")}”</div>',
                      unsafe_allow_html=True)
        right.button("Review", key=f"rv_{d.decision_id}", on_click=go_cb, args=("decisions", d.decision_id))
    elif m == p["proposer_id"] and p["state"] == "awaiting_author":
        shown = True
        left, right = st.columns([5, 1])
        left.markdown(f"<div class='attn attn-rose'>✏️ <b>{esc(role(p['approver_id']))} changed messages on {esc(d.decision_id)}.</b> Nothing has been sent. Confirm the final text.</div>", unsafe_allow_html=True)
        right.button("Review", key=f"cf_open_{d.decision_id}", on_click=go_cb, args=("decisions", d.decision_id))
mine = [a for a in sy.engine.inbox(m) if a["status"] in ("pending", "acknowledged") and a["kind"] in ("act", "review", "withdraw")]
mine = [a for a in mine if not (a["kind"] == "act" and a["status"] == "done")]
if mine:
    shown = True
    left, right = st.columns([5, 1])
    left.markdown(f"<div class='attn attn-blue'>📌 <b>{len(mine)} task(s) / message(s) waiting for you</b> · latest: {esc(mine[-1]['title'])}</div>", unsafe_allow_html=True)
    right.button("Open", key="mine_open", on_click=go_cb, args=("work",))
waiting_mine = [p for p in sy.open_proposals() if p["proposer_id"] == m and p["state"] in ("pending", "confirmed")]
if waiting_mine:
    shown = True
    st.markdown(f"<div class='attn attn-violet'>⏳ You have {len(waiting_mine)} decision(s) waiting for approval.</div>", unsafe_allow_html=True)
if not shown:
    st.markdown("<div class='attn attn-green'>✅ You're all caught up." + ("" if idx else " Start with the tour above.") + "</div>", unsafe_allow_html=True)

st.markdown("### Pipeline")
cols = st.columns(4)
for col, (name, n) in zip(cols, stages.items()):
    stat(col, n, name)
st.button("Open the pipeline board →", on_click=go_cb, args=("decisions",))

feed = activity(sy)
if feed:
    st.markdown("### Recent activity")
    for ts, text in feed:
        st.markdown(f'<div class="feed">{esc(text)}<br><small>{esc(ts.replace("T", " ")[:19])}</small></div>', unsafe_allow_html=True)
