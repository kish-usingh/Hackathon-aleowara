"""People: the directory, like contacts in a CRM."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from ui_common import esc, get_ds, is_solo, live, me, role, title

ds, sy = get_ds(), live()
title("👥 People", "Everyone in the company, their clearance, and how much is on their plate.")
led = sy.engine.ledger()
rows = []
for e in sorted(ds.employees.values(), key=lambda x: x.employee_id):
    mine = [a for a in led if a["recipient_id"] == e.employee_id and a["kind"] == "act"]
    rows.append({"id": e.employee_id, "department": e.team, "role": e.role, "clearance": e.clearance, "manager": e.manager_id or "",
                 "open tasks": sum(a["status"] in ("pending", "acknowledged") for a in mine), "done": sum(a["status"] == "done" for a in mine),
                 "work items owned": sum(1 for w in ds.work_items.values() if w.owner_id == e.employee_id)})
df = pd.DataFrame(rows)
f1, f2 = st.columns(2)
dept = f1.multiselect("Department", sorted(df["department"].unique()))
clr = f2.multiselect("Clearance", sorted(df["clearance"].unique()))
mask = pd.Series(True, index=df.index)
if dept:
    mask &= df["department"].isin(dept)
if clr:
    mask &= df["clearance"].isin(clr)
view = df[mask]
st.dataframe(view, hide_index=True, width="stretch", height=480)
pick = st.selectbox("Sign in as this person", list(view["id"]), format_func=lambda e: f"{role(e)} · {e}") if (len(view) and is_solo()) else None
if pick and st.button("Sign in as this person"):
    st.session_state.me_id = pick
    st.session_state.me_pick = pick
    st.rerun()
