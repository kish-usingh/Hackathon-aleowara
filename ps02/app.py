"""Ripple: a CRM-style workspace for decisions.   Run:  streamlit run app.py"""
from __future__ import annotations

import streamlit as st

from ui_common import PAGES, data_label, esc, get_ds, get_translator, inject_css, live, me, reset_all, role

st.set_page_config(page_title="Ripple: decisions that reach the right people", page_icon="🌊", layout="wide")
inject_css()

ds = get_ds()
sy = live()

st.sidebar.markdown("## 🌊 Ripple")
st.sidebar.caption("Tell exactly the people a decision affects. Nobody else.")

pages = [
    st.Page(PAGES["home"], title="Home", icon="🏠", default=True),
    st.Page(PAGES["new"], title="New decision", icon="➕"),
    st.Page(PAGES["intake"], title="Intake", icon="📥"),
    st.Page(PAGES["decisions"], title="Decisions", icon="📋"),
    st.Page(PAGES["work"], title="My work", icon="✅"),
    st.Page(PAGES["people"], title="People", icon="👥"),
    st.Page(PAGES["mail"], title="Mail", icon="📧"),
    st.Page(PAGES["proof"], title="Proof", icon="🛡"),
    st.Page(PAGES["data"], title="Data & scoring", icon="⚙️"),
    st.Page(PAGES["tour"], title="Guided tour", icon="🎬"),
]
nav = st.navigation(pages)

# a button elsewhere asked to open another page (must happen after the pages are registered)
target = st.session_state.pop("go_to", None)
if target:
    st.switch_page(PAGES[target])

# ---------------------------------------------------------------- who am I (like switching user in a CRM)
managers = sorted(e.employee_id for e in ds.employees.values() if e.role == "Manager")
if st.session_state.get("me_id") not in ds.employees:
    st.session_state.me_id = managers[0] if managers else sorted(ds.employees)[0]


def set_me(emp: str):
    st.session_state.me_id = emp
    st.session_state.me_pick = emp  # keep the dropdown in step


def on_pick():
    st.session_state.me_id = st.session_state.me_pick


with st.sidebar:
    st.markdown("---")
    people = sorted(ds.employees)
    st.selectbox("Signed in as", people, index=people.index(me()), key="me_pick", on_change=on_pick,
                 format_func=lambda e: f"{role(e)} · {e}")
    cur = ds.employees[me()]
    st.markdown(f'<div class="who"><b>{esc(role(me()))}</b> ({esc(me())})<br>'
                f'{"✅ can approve decisions · " if cur.role == "Manager" else ""}clearance: <b>{esc(cur.clearance)}</b></div>', unsafe_allow_html=True)
    st.caption("Quick switch")
    pend = sy.proposals("pending")
    boss = managers[0] if managers else None
    approver = pend[0]["approver_id"] if pend else next((m for m in managers if m != boss), boss)
    def pick_in_team(team: str):
        """Someone in this department who actually has work; otherwise a non-manager; otherwise anyone."""
        members = sorted((e for e in ds.employees.values() if e.team == team), key=lambda x: x.employee_id)
        busy = [e.employee_id for e in members if any(a["kind"] == "act" for a in sy.engine.inbox(e.employee_id))]
        return (busy or [e.employee_id for e in members if e.role != "Manager"] or [e.employee_id for e in members] or [None])[0]

    support, finance = pick_in_team("Support"), pick_in_team("Finance")
    cols = st.columns(2)
    for i, (label, emp) in enumerate((("👔 Boss", boss), ("🧑‍💼 Approver", approver), ("🛟 Support", support), ("💰 Finance", finance))):
        if emp:
            cols[i % 2].button(label, key=f"qs_{i}", on_click=set_me, args=(emp,), width="stretch")
    st.markdown("---")
    if not st.session_state.get("confirm_reset_demo"):
        if st.button("🗑 Reset demo data", key="reset_demo_btn", width="stretch"):
            st.session_state.confirm_reset_demo = True
            st.rerun()
    else:
        st.warning("Clear all proposals, actions, and emails in the demo ledger?")
        rc1, rc2 = st.columns(2)
        if rc1.button("Confirm reset", type="primary", key="reset_demo_confirm", width="stretch"):
            reset_all(wipe_db=True)
            st.session_state.note = "Demo data reset."
            st.rerun()
        if rc2.button("Cancel", key="reset_demo_cancel", width="stretch"):
            st.session_state.pop("confirm_reset_demo", None)
            st.rerun()
    st.caption(f"Data: **{data_label()}**")
    st.caption(f"Mail: {sy.mailer.transport.name.split(' (')[0]} · Language: {get_translator().name.split(' (')[0]}")
    st.caption("All data is synthetic. All emails go to @ripple.example.")

nav.run()
