"""Ripple: a CRM-style workspace for decisions.   Run:  streamlit run app.py   (or: python -m ripple serve  for a multi-device demo)"""
from __future__ import annotations

from pathlib import Path

import streamlit as st

from ui_common import (PAGES, data_label, esc, get_ds, get_translator, inject_css, is_solo, live, live_refresh, render_login, require_login, role, me,
                       sign_out)

st.set_page_config(page_title="Ripple: decisions that reach the right people", page_icon=str(Path(__file__).resolve().parent / "assets" / "icon.svg"), layout="wide")
inject_css()

ds = get_ds()
sy = live()

# ---------------------------------------------------------------- real login (or an explicit solo mode)
if require_login() and st.session_state.get("auth_mode") is None:
    render_login()
    st.stop()

ASSETS = Path(__file__).resolve().parent / "assets"
st.logo(str(ASSETS / "logo.svg"), icon_image=str(ASSETS / "icon.svg"), size="large")
st.sidebar.caption("Tell exactly the people a decision affects. Nobody else.")

# top navigation bar: the four screens you use all day are first; setup, proof and the tour sit in their own menus
pages = {
    "Workspace": [
        st.Page(PAGES["home"], title="Home", icon="🏠", default=True),
        st.Page(PAGES["new"], title="New decision", icon="➕"),
        st.Page(PAGES["decisions"], title="Decisions", icon="📋"),
        st.Page(PAGES["work"], title="My work", icon="✅"),
    ],
    "People & mail": [
        st.Page(PAGES["people"], title="People", icon="👥"),
        st.Page(PAGES["mail"], title="Mail", icon="📧"),
    ],
    "Data & proof": [
        st.Page(PAGES["intake"], title="Intake", icon="📥"),
        st.Page(PAGES["data"], title="Data & scoring", icon="⚙️"),
        st.Page(PAGES["proof"], title="Proof", icon="🛡"),
    ],
    "Demo": [
        st.Page(PAGES["tour"], title="Guided tour", icon="🎬"),
    ],
}
nav = st.navigation(pages, position="top")

# a button elsewhere asked to open another page (must happen after the pages are registered)
target = st.session_state.pop("go_to", None)
if target:
    st.switch_page(PAGES[target])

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
    cur = ds.employees[me()]
    if is_solo():
        st.warning("Solo demo mode: one person is playing every role.", icon="🎭")
        people = sorted(ds.employees)
        st.selectbox("Signed in as", people, index=people.index(me()), key="me_pick", on_change=on_pick, format_func=lambda e: f"{role(e)} · {e}")
    else:
        st.caption("Signed in as")
    st.markdown(f'<div class="who"><b>{esc(role(me()))}</b> ({esc(me())})<br>'
                f'{"✅ can approve decisions · " if cur.role == "Manager" else ""}clearance: <b>{esc(cur.clearance)}</b></div>', unsafe_allow_html=True)
    if is_solo():
        st.caption("Quick switch")
        pend = sy.open_proposals()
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
    if require_login():
        st.button("Sign out", key="signout", on_click=sign_out, width="stretch")
    st.markdown("---")
    st.markdown(
        '<div class="key"><b>Colour key</b>'
        '<span class="k k-amber">Needs you</span><span class="k k-blue">In progress or seen</span><span class="k k-green">Done</span>'
        '<span class="k k-rose">Undo or problem</span><span class="k k-violet">Confidential or waiting on others</span><span class="k k-slate">FYI or withdrawn</span></div>',
        unsafe_allow_html=True)
    st.caption(f"Data: **{data_label()}**")
    st.caption(f"Mail: {sy.mailer.transport.name.split(' (')[0]} · Language: {get_translator().name.split(' (')[0]}")
    st.caption("All data is synthetic. Emails to made-up addresses stay in the outbox.")


@st.fragment(run_every="2s")
def watcher():
    """Other people act on other devices. When the shared ledger changes, refresh this screen too."""
    v = live().version()
    seen = st.session_state.get("seen_v")
    st.session_state.seen_v = v
    if seen is not None and seen != v:
        st.rerun()


if live_refresh():
    watcher()

nav.run()
st.session_state.seen_v = live().version()  # our own actions must not trigger a refresh of ourselves
