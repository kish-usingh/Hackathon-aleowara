"""Mail: every email the system sent, in send order."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import streamlit as st

from ui_common import KIND, clearance_ok, confidential_ids, email_card, get_ds, live, me, stat, timeline, title, who

ds, sy = get_ds(), live()
title("📧 Mail", "Every email the system sent, in the order it was sent. Each recipient's email contains only what they are cleared to see.")
conf = confidential_ids(sy)
cleared = clearance_ok(me())


def visible(e: dict) -> bool:
    """Emails about confidential decisions are readable only by their recipient and by cleared people."""
    return e["decision_id"] not in conf or cleared or e["to_id"] == me()


def mask(e: dict) -> dict:
    return e if visible(e) else {**e, "subject": "🔒 restricted (confidential decision)", "body": "Restricted for your clearance.", "cc_addrs": ""}


allm = [mask(e) for e in sy.mailer.emails()]
c = st.columns(4)
stat(c[0], len(allm), "emails")
stat(c[1], sum(e["status"] == "sent" for e in allm), "delivered")
stat(c[2], sum(e["status"] == "failed" for e in allm), "failed")
stat(c[3], sum(e["kind"] == "reminder" for e in allm), "reminders")
st.write("")
b1, b2, _ = st.columns([1.2, 2.4, 3])
if b1.button("🔁 Retry failed", key="retry"):
    st.session_state.mail_note = f"Retry result: {sy.retry_failed()}"
    st.rerun()
if b2.button("⏩ Pretend 25 hours passed, send reminders", key="ff"):
    sent = sy.remind_overdue(datetime.now(timezone.utc) + timedelta(hours=25), 24)
    st.session_state.mail_note = f"{len(sent)} reminder(s) sent, manager copied."
    st.rerun()
if st.session_state.get("mail_note"):
    st.info(st.session_state.pop("mail_note"))
who_box = st.selectbox("Open the mailbox of", ["Everyone"] + sorted(ds.employees), key="mb_who", format_func=lambda e: e if e == "Everyone" else who(e))
box = [mask(e) for e in sy.mailer.emails(None if who_box == "Everyone" else who_box)]
if not box:
    st.write("No emails yet. Create and approve a decision to see them.")
else:
    timeline(box)
    for e in reversed(box):
        with st.expander(f"#{e['email_id']} · {KIND.get(e['kind'], e['kind'])} · to {e['to_id']} · {e['subject']}"):
            email_card(e)
