"""Proof: the system checks its own promises, plus the audit trail."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from ripple import selfcheck
from ripple.export import notification_efficiency
from ui_common import clearance_ok, confidential_ids, get_ds, live, me, stat, title

ds, sy = get_ds(), live()
title("🛡 Proof", "The system re-verifies its own promises against the ledger and the mailbox. A leak or an action before approval would turn a line red.")
checks = selfcheck.run(sy)
for c in checks:
    st.markdown(("✅ " if c.passed else "❌ ") + c.name + (f"  — {c.detail}" if c.detail else ""))
(st.success if all(c.passed for c in checks) else st.error)("ALL 8 PROMISES HOLD" if all(c.passed for c in checks) else "SOMETHING FAILED")

import json
dec_rows = list(sy.engine.db.execute("SELECT decision_id, state, recipient_ids FROM decisions ORDER BY seq"))
if dec_rows:
    st.markdown("### Notification efficiency")
    total_emp = len(ds.employees)
    eff_table = []
    counts = []
    for r in dec_rows:
        if not clearance_ok(me()) and r["decision_id"] in confidential_ids(sy):
            continue
        recips = json.loads(r["recipient_ids"])
        outcome_code = "draft_logged" if r["state"] == "draft" else ("reversal_applied" if r["state"] == "reversal" else "applied")
        eff = notification_efficiency(len(recips), total_emp, outcome_code)
        counts.append(eff["notified_count"])
        eff_table.append({
            "decision_id": r["decision_id"],
            "state": r["state"],
            "notified": f"{eff['notified_count']} of {total_emp}",
            "reduction vs broadcast": "nothing sent" if r["state"] == "draft" else f"{eff['fewer_than_broadcast_pct']:.1f}% fewer people than a company-wide broadcast",
            "summary": eff["label"],
        })
    if eff_table:
        mean_n = sum(counts) / len(counts)
        max_n = max(counts)
        mean_pct = (total_emp - mean_n) / max(total_emp, 1) * 100.0
        st.caption(
            f"Aggregate over {len(counts)} processed decision(s): mean **notified {mean_n:.2f} of {total_emp}** "
            f"(**{mean_pct:.1f}% fewer people than a company-wide broadcast**), max **{max_n} of {total_emp}**."
        )
        st.dataframe(pd.DataFrame(eff_table), hide_index=True, width="stretch", height=220)

st.markdown("### Audit trail")
conf = confidential_ids(sy)
led = [a for a in sy.engine.ledger() if clearance_ok(me()) or a["decision_id"] not in conf or a["recipient_id"] == me()]  # uncleared: only their own rows about confidential decisions
if not led:
    st.write("Nothing yet.")
else:
    df = pd.DataFrame(led)[["action_id", "decision_id", "recipient_id", "kind", "status", "redacted", "work_ids", "withdrawn_by", "created_at", "acknowledged_at", "completed_at"]]
    df["work_ids"] = df["work_ids"].map(", ".join)
    assert "title" not in df.columns and "body" not in df.columns
    c = st.columns(4)
    stat(c[0], len(df), "messages")
    stat(c[1], int((df.status == "pending").sum()), "pending")
    stat(c[2], int(df.status.isin(["acknowledged", "done"]).sum()), "seen or done")
    stat(c[3], int((df.status == "withdrawn").sum()), "withdrawn")
    st.write("")
    sel = st.multiselect("Filter by status", ["pending", "acknowledged", "done", "withdrawn"])
    st.dataframe(df[df.status.isin(sel)] if sel else df, hide_index=True, width="stretch", height=320)
    st.download_button("⬇ Export the audit trail (CSV)", df.to_csv(index=False), "ripple_audit_trail.csv", "text/csv")
with st.expander("Event log"):
    ev = [e for e in sy.engine.events() if clearance_ok(me()) or e["decision_id"] not in conf]
    if ev:
        st.dataframe(pd.DataFrame(ev), hide_index=True, width="stretch")
