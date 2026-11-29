"""Proof: the system checks its own promises, plus the audit trail."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from ripple import selfcheck
from ui_common import clearance_ok, confidential_ids, get_ds, live, me, say, stat, title

ds, sy = get_ds(), live()
title("🛡 Proof", "The system re-verifies its own promises against the ledger and the mailbox. A leak or an action before approval would turn a line red.")
checks = selfcheck.run(sy)
for c in checks:
    st.markdown(("✅ " if c.passed else "❌ ") + c.name + (f"  — {c.detail}" if c.detail else ""))
(st.success if all(c.passed for c in checks) else st.error)("ALL 8 PROMISES HOLD" if all(c.passed for c in checks) else "SOMETHING FAILED")
st.markdown("### Audit trail")
conf = confidential_ids(sy)
led = [a for a in sy.engine.ledger() if clearance_ok(me()) or a["decision_id"] not in conf or a["recipient_id"] == me()]  # uncleared: only their own rows about confidential decisions
if not led:
    st.write("Nothing yet.")
else:
    df = pd.DataFrame(led)[["action_id", "decision_id", "recipient_id", "kind", "status", "redacted", "work_ids", "withdrawn_by", "created_at", "acknowledged_at", "completed_at"]]
    df["work_ids"] = df["work_ids"].map(", ".join)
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


st.markdown("### Check a jury file before running it")
say("Before a decisions file is run, <b>preflight</b> it: a dry run on a scratch ledger that sends nothing. It says whether the file is safe to run, which reversals point at "
    "something that has not appeared earlier, whether the scored exports can be produced, and which of our readings of ambiguous rules the file depends on "
    "(<code>docs/analysis/ambiguity-register.md</code>). The same check runs automatically on the <b>Intake</b> file tab.")
st.code("python -m ripple preflight YOUR_FILE.csv        # exit code 0 safe, 1 needs attention, 2 cannot run\n"
        "python -m ripple run   --decisions YOUR_FILE.csv --out out/\n"
        "python -m ripple score --decisions YOUR_FILE.csv --key YOUR_KEY.csv", language="bash")
