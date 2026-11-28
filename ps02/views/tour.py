"""Guided tour: one real decision from the loaded data, step by step."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pandas as pd
import streamlit as st

from ripple import selfcheck
from ripple.propagate import propagate
from ripple.story import cast_state, visibility_matrix
from ui_common import email_card, esc, get_ds, new_system, notice, preview_card, role, say, stat, story, timeline, title, who

ds = get_ds()
title("🎬 Guided tour", "One real decision, step by step. Use Next and Back. Nothing you do here affects your own workspace.")

def ripple_graph(root: str, recips: set[str]):
    imp = propagate(ds, root)
    members = set(imp.work_ids)
    dot = ['digraph G {rankdir=LR; bgcolor=transparent; node [shape=box, style="rounded,filled", fontname=Helvetica, fontsize=11, color="#CBD5E1"];',
           'edge [color="#64748B"];']
    for r in imp.reached:
        w = ds.work_items[r.work_id]
        told = w.is_open and w.owner_id in recips
        fill = "#FDE68A" if r.hop == 0 else ("#C7D2FE" if told else "#E2E8F0")
        mark = "" if w.is_open else "\\n(closed: owner not told)"
        dot.append(f'"{w.work_id}" [label="ring {r.hop}\\n{w.deliverable}\\n{role(w.owner_id)} ({w.owner_id}){mark}", fillcolor="{fill}"];')
        for nxt in ds.successors.get(r.work_id, []):
            if nxt in members:
                dot.append(f'"{r.work_id}" -> "{nxt}";')
    dot.append("}")
    st.graphviz_chart("\n".join(dot), width="stretch")
    st.caption("Each box is a piece of work. Arrows mean “needs the one before it”. Ring = how many steps from the decision. "
               "Yellow = what the decision is about · blue = its owner gets an email · grey = already finished, owner left alone.")


def cast_board(cards: list[dict], total_people: int):
    html_cards = "".join(
        f'<div class="card"><div class="role">{esc(c["role"])}</div><div class="t">{esc(c["title"])}</div>'
        f'<div class="s">{esc(c["sub"])}</div><span class="chip t-{c["tone"]}">{esc(c["chip"])}</span></div>' for c in cards)
    others = total_people - len(cards)
    html_cards += (f'<div class="card dim"><div class="role">Everyone else</div><div class="t">{others} people</div>'
                   f'<div class="s">not involved</div><span class="chip t-idle">Not disturbed</span></div>')
    st.markdown(f'<div class="cast">{html_cards}</div>', unsafe_allow_html=True)


def pipeline(view: int):
    stages = [("Propose", [1]), ("Approve", [2]), ("Email", [2, 3]), ("Confirm", [2]), ("Acknowledge", [4]), ("Reverse", [5])]
    out = []
    for name, steps in stages:
        cls = "on" if view in steps else ("done" if min(steps) < view else "")
        out.append(f'<span class="{cls}">{"✓ " if cls == "done" else ""}{name}</span>')
    st.markdown(f'<div class="pipe">{" → ".join(out)}</div>', unsafe_allow_html=True)


S = story()
if S is None:
    st.warning("This data has no approved decision that affects at least two people, so there is no story to tell. "
               "Use “Try it yourself”, or load different data in the last tab.")
else:
    if "demo" not in st.session_state:
        st.session_state.demo = new_system()
        st.session_state.demo_view = 0
        st.session_state.demo_done = 0  # highest step already executed
        st.session_state.demo_snap = {"cast": {}}
    dm, snap = st.session_state.demo, st.session_state.demo_snap
    view = st.session_state.demo_view
    d = S.decision
    N = 7
    did = d.decision_id
    what = ds.work_items[d.root_work_id].deliverable
    author, approver = role(S.author), role(S.approver)
    stage_of = {0: "start", 1: "proposed", 2: "approved", 3: "approved", 4: "acked", 5: "reversed", 6: "reversed"}

    def execute(step: int):
        """Run the real system for this step once; snapshot what it looked like at that moment."""
        if step == 1:
            snap["p1"] = dm.propose(replace(d, status="draft"))
            snap["emails1"] = dm.mailer.emails()
            snap["actions1"] = len(dm.engine.ledger())
        elif step == 2:
            p = snap["p1"]
            r = dm.approve(p["proposal_id"], p["approver_id"])
            snap["emails2"] = [e for e in dm.mailer.emails() if e["decision_id"] == did]
            snap["out2"] = r.outcome
        elif step == 4:
            a = next(x for x in dm.engine.inbox(S.ack_person) if x["decision_id"] == did)
            dm.engine.complete(a["action_id"], S.ack_person)
            snap["acked"] = [x for x in dm.engine.ledger() if x["decision_id"] == did]
        elif step == 5:
            rp = dm.propose_reversal(did, S.author)
            snap["rp"] = rp
            dm.approve(rp["proposal_id"], rp["approver_id"])
            snap["emails5"] = [e for e in dm.mailer.emails() if e["decision_id"] == rp["decision"].decision_id]
            snap["old"] = [x for x in dm.engine.ledger() if x["decision_id"] == did]
        elif step == 6:
            snap["checks"] = selfcheck.run(dm)
            snap["email_total"] = len(dm.mailer.emails())
        snap["cast"][step] = cast_state(dm, S, stage_of[step])

    if 0 not in snap["cast"]:
        snap["cast"][0] = cast_state(dm, S, "start")

    titles = ["Meet the company", "A decision is proposed. Nothing happens yet.", "The manager says yes. The right people are emailed.",
              "Same decision, different emails", "People respond. Nobody is forgotten.", "The decision is reversed. Everything unwinds.",
              "Proof: the system checks itself"]
    nxt_labels = ["Next: someone proposes a decision ▶", "Next: the manager approves ▶", "Next: see what each person can see ▶",
                  "Next: people respond ▶", "Next: reverse the decision ▶", "Next: the proof ▶", "That's the whole story"]
    pipeline(view)
    st.subheader(f"Step {view + 1} of {N} · {titles[view]}")

    # ---------- step bodies
    if view == 0:
        c = st.columns(4)
        stat(c[0], len(ds.employees), "people")
        stat(c[1], len(ds.work_items), "pieces of work")
        stat(c[2], ds.edge_count, "“this needs that first” links")
        stat(c[3], len({e.team for e in ds.employees.values()}), "teams")
        say("<b>The problem.</b> A decision made by one team changes the work of other teams. "
            "Tell everyone: noise, and secrets leak. Tell nobody: work is missed. Tell a few by hand: who was missed, and who saw what? "
            "<b>Ripple</b> works out exactly who is affected, emails only them, shows each person only what they are cleared to see, proves it, and can undo it.")
        say(f"<b>Today's story</b> (picked automatically from your data). A <b>{esc(author)}</b> wants to <b>{esc((d.decision_type or 'change').lower())}</b> the "
            f"<b>“{esc(what)}”</b> work. It is <b>{esc(d.visibility.lower())}</b>. Watch who finds out, how, and what they get to see.")
        for n in S.notes:
            st.info(n)
    elif view == 1:
        p = snap["p1"]
        say(f"The <b>{esc(author)}</b> proposes the decision. A proposal never acts, so Ripple does only two things: it works out the impact, and it emails the "
            f"<b>approver</b> (the <b>{esc(approver)}</b>, who must be someone else, and cleared for {esc(d.visibility.lower())} decisions). "
            "Nobody affected has been told.")
        c = st.columns(3)
        stat(c[0], snap["actions1"], "affected people told so far")
        stat(c[1], len(snap["emails1"]), "emails sent (approver + a receipt to the author)")
        stat(c[2], p["state"], "proposal status")
        st.markdown("##### This is the ripple the approver is shown before saying yes")
        preview_card(p["preview"])
        ripple_graph(p["preview"]["rings"]["0"][0], set(p["preview"]["recipients"]))
        with st.expander("The email the approver receives"):
            email_card(next(e for e in snap["emails1"] if e["kind"] == "approval_request"))
        notice("nobody affected has been emailed. Only the approver knows.")
    elif view == 2:
        out = snap["out2"]
        say(f"The <b>{esc(approver)}</b> approves. Now Ripple acts. Each affected person gets <b>one</b> email, built only from what they may see. "
            f"<b>Only after all of those are sent</b> does the <b>{esc(author)}</b> get a confirmation.")
        ems = [e for e in snap["emails2"] if e["kind"] in ("act", "confirmation")]
        df = pd.DataFrame([{"#": e["email_id"], "order": i + 1, "to": f"{role(e['to_id'])} ({e['to_id']})",
                            "email": "✅ CONFIRMATION to the decision maker" if e["kind"] == "confirmation" else
                                     ("🔒 redacted action email" if "confidential decision" in e["subject"] else "🟠 full action email"),
                            "status": e["status"]} for i, e in enumerate(ems)])
        st.dataframe(df.drop(columns=["#"]), hide_index=True, width="stretch")
        last_act = max(e["email_id"] for e in ems if e["kind"] == "act")
        conf = next(e["email_id"] for e in ems if e["kind"] == "confirmation")
        pos = [e["email_id"] for e in ems].index(conf) + 1
        (st.success if last_act < conf else st.error)(
            f"The confirmation is email {pos} of {len(ems)}: sent after all {sum(e['kind'] == 'act' for e in ems)} action emails." if last_act < conf else "Order violated")
        with st.expander("The confirmation email the decision maker receives"):
            email_card(next(e for e in snap["emails2"] if e["kind"] == "confirmation"))
        notice(f"{len(out.recipient_ids)} people were emailed and {len(ds.employees) - len(out.recipient_ids)} were left alone.")
    elif view == 3:
        if S.full_view and S.redacted_view:
            say(f"One decision, two people, two different emails. The <b>{esc(role(S.full_view))}</b> is cleared for confidential decisions. "
                f"The <b>{esc(role(S.redacted_view))}</b> is not, but still has to act on their own work.")
            left, right = st.columns(2)
            for col, who_id, cap in ((left, S.full_view, "cleared: sees everything"), (right, S.redacted_view, "not cleared: redacted")):
                with col:
                    st.markdown(f"**{esc(role(who_id))}** ({esc(who_id)}) · {cap}")
                    email_card(next(e for e in snap["emails2"] if e["kind"] == "act" and e["to_id"] == who_id))
            people, rows = visibility_matrix(dm, S)
            head = "".join(f"<th>{esc(role(p))}<br><small>{'cleared' if p == S.full_view else 'not cleared'}</small></th>" for p in people)
            body = "".join(f"<tr><td>{esc(r['field'])}</td>" + "".join(
                f'<td class="{"yes" if r[p] else "no"}">{"✔ sees it" if r[p] else "✖ hidden"}</td>' for p in people) + "</tr>" for r in rows)
            st.markdown("##### Who can see what (measured from the real emails above)")
            st.markdown(f'<table class="mx"><tr><th>Information</th>{head}</tr>{body}</table>', unsafe_allow_html=True)
            notice("the uncleared person still gets a clear instruction for their own work, but not the decision text, its type, who made it, or other teams' work.")
        else:
            say("In this data the story decision is not confidential, so everyone sees the same email. (With confidential decisions, uncleared people get a redacted version.)")
            email_card(next(e for e in snap["emails2"] if e["kind"] == "act"))
    elif view == 4:
        say(f"The <b>{esc(role(S.ack_person))}</b> marks their task <b>done</b>, so Ripple knows the work was really carried out. The others are still <b>waiting</b>. "
            "If nobody responds, Ripple reminds them after a day and copies their manager.")
        led = pd.DataFrame(snap["acked"])[["recipient_id", "status", "acknowledged_at"]]
        led.insert(0, "person", led["recipient_id"].map(lambda e: f"{role(e)} ({e})"))
        led = led.drop(columns=["recipient_id"])
        led.columns = ["person", "status", "acknowledged at"]
        st.dataframe(led, hide_index=True, width="stretch")
        if st.button("⏩ Pretend 25 hours have passed and send reminders", key="demo_ff"):
            sent = dm.remind_overdue(datetime.now(timezone.utc) + timedelta(hours=25), 24)
            snap["reminders"] = sent
            snap["cast"][4] = cast_state(dm, S, "acked")
            st.rerun()
        for e in snap.get("reminders", []):
            email_card(e)
        if snap.get("reminders"):
            notice("only the people who had not responded were reminded, and each one's manager was copied.")
        else:
            notice("this person is marked done. Everyone else stays “pending” until they respond.")
    elif view == 5:
        rp = snap["rp"]
        say(f"The decision is withdrawn. It goes through the <b>same approval</b>, so it cannot be undone casually. Everyone who got an instruction is emailed. "
            f"The <b>{esc(role(S.ack_person))}</b> had already <b>finished</b>, so they get a new <b>UNDO task</b>. Anyone who had not started just gets a short stop notice, and anyone who never received the original gets nothing.")
        ems = [e for e in snap["emails5"] if e["kind"] in ("review", "withdraw", "confirmation")]
        timeline(ems)
        left, right = st.columns(2)
        with left:
            st.markdown("##### The original instructions are now")
            led = pd.DataFrame(snap["old"])[["recipient_id", "status", "withdrawn_by"]]
            led.insert(0, "person", led["recipient_id"].map(lambda e: f"{role(e)} ({e})"))
            led = led.drop(columns=["recipient_id"])
            led.columns = ["person", "status now", "withdrawn by"]
            st.dataframe(led, hide_index=True, width="stretch")
        with right:
            st.markdown(f"##### {esc(role(S.ack_person))}'s email")
            email_card(next(e for e in snap["emails5"] if e["to_id"] == S.ack_person and e["kind"] in ("review", "withdraw")))
        notice("someone who finished gets an UNDO task, someone who had not started gets “stand down”. Then the decision maker is confirmed.")
    else:
        checks = snap["checks"]
        say("After every action Ripple can re-verify its own promises against the ledger and the mailbox. A leak, an out-of-order email or an action before approval would turn a line red.")
        for c in checks:
            st.markdown(("✅ " if c.passed else "❌ ") + c.name)
        c = st.columns(4)
        stat(c[0], len(ds.employees), "people in the company")
        stat(c[1], len(S.recipients), "people ever emailed")
        stat(c[2], snap["email_total"], "emails in the whole story")
        stat(c[3], sum(not x.passed for x in checks), "rule violations")
        st.markdown("**What you just saw:** propose → approve → email only the right people (redacted by clearance) → confirm to the decision maker → track and remind → reverse through the same gate → prove it.")

    st.markdown("##### Where everyone stands")
    cast_board(snap["cast"][view], len(ds.employees))

    notes = {0: "Name the problem in one breath: 'A decision lands in one team, but other teams have to act, and some must not see why.'",
             1: "Point at the cast board: only the approver is lit up. 'Nothing has happened to the affected people yet.'",
             2: "Read the order column. 'The confirmation is last, on purpose, so it can tell the truth about delivery.'",
             3: "Point at the table. 'This is measured from the actual emails, not a slide.'",
             4: "'Accountability: we know who has seen it, and we chase the rest.'",
             5: "'Same gate for undoing. Notice review versus stand down.'",
             6: "'Eight promises, checked by the system itself. If one broke, it would turn red here.'"}
    with st.expander("🎤 What to say"):
        st.write(notes[view])

    # ---------- navigation
    st.write("")
    n1, n2, n3, _ = st.columns([1, 2.4, 1, 3])
    if n1.button("◀ Back", key="demo_back", disabled=view == 0):
        st.session_state.demo_view -= 1
        st.rerun()
    if view < N - 1:
        if n2.button(nxt_labels[view], type="primary", key="demo_next"):
            target = view + 1
            if target > st.session_state.demo_done:
                execute(target)
                st.session_state.demo_done = target
            st.session_state.demo_view = target
            st.rerun()
    else:
        n2.caption("End. Try “Try it yourself” to run your own decision.")
    if n3.button("↺ Restart", key="demo_restart"):
        for k in ("demo", "demo_view", "demo_done", "demo_snap"):
            st.session_state.pop(k, None)
        st.rerun()

