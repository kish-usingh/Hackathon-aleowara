"""Shared UI state, styling and widgets for the Ripple CRM-style app."""
from __future__ import annotations

import html
import math
from dataclasses import replace

import pandas as pd
import streamlit as st

from ripple.intake import Engine
from ripple.llm import llm_from_env
from ripple.mail import transport_from_env
from ripple.model import Decision, load_dataset
from ripple.propagate import propagate
from ripple.story import pick_story
from ripple.system import RippleSystem
from ripple.translate import LLMTranslator, TemplateTranslator
from ripple.workflow import eligible_approvers

PAGES = {"home": "views/home.py", "new": "views/new_decision.py", "intake": "views/intake.py", "decisions": "views/decisions.py", "work": "views/my_work.py",
         "people": "views/people.py", "mail": "views/mail.py", "proof": "views/proof.py", "data": "views/data_scoring.py", "tour": "views/tour.py"}

CSS = """
<style>
.block-container {padding-top: 3.4rem; max-width: 1250px;}
p.page-title {font-size:1.9rem !important; font-weight:800 !important; margin:0 !important; line-height:1.2;} p.page-sub {color:#64748B; margin:0 0 12px 0;}
.badge {display:inline-block; border-radius:999px; padding:2px 10px; font-size:.78rem; font-weight:600;}
.b-pending {background:#FEF3C7; color:#92400E;} .b-acknowledged {background:#D1FAE5; color:#065F46;}
.b-withdrawn {background:#E5E7EB; color:#374151;} .b-redacted {background:#EDE9FE; color:#5B21B6;}
.b-sent {background:#D1FAE5; color:#065F46;} .b-failed {background:#FEE2E2; color:#991B1B;} .b-queued {background:#E5E7EB; color:#374151;}
.b-blue {background:#DBEAFE; color:#1E40AF;}
.big {font-size:2.0rem; font-weight:700; line-height:1.1;} .lbl {color:#475569; font-size:.88rem;}
.stat {background:#fff; border:1px solid #E2E8F0; border-radius:14px; padding:12px 16px; height:100%;}
.say {background:#fff; border-left:5px solid #4F46E5; border-radius:8px; padding:12px 16px; margin:8px 0 12px 0; box-shadow:0 1px 2px rgba(0,0,0,.05); font-size:1.02rem;}
.notice {background:#ECFDF5; border:1px solid #A7F3D0; color:#065F46; border-radius:10px; padding:10px 14px; margin:10px 0;}
.path {font-family:ui-monospace,Menlo,monospace; font-size:.85rem; color:#334155;}
.mail {background:#fff; border:1px solid #E2E8F0; border-radius:10px; padding:12px 14px; margin:6px 0;}
.mail .hd {color:#475569; font-size:.85rem; margin-bottom:4px;} .mail .sub {font-weight:700; margin-bottom:6px;}
.mail pre {white-space:pre-wrap; font-family:ui-monospace,Menlo,monospace; font-size:.82rem; margin:0; color:#1E293B;}
.pipe {display:flex; gap:6px; flex-wrap:wrap; margin:6px 0 12px 0;}
.pipe span {padding:6px 14px; border-radius:999px; font-size:.9rem; background:#F1F5F9; color:#64748B; border:1px solid #E2E8F0;}
.pipe .on {background:#4F46E5; color:#fff; border-color:#4F46E5; font-weight:700;} .pipe .done {background:#D1FAE5; color:#065F46; border-color:#A7F3D0;}
.cast {display:flex; gap:10px; flex-wrap:wrap; margin:8px 0 6px 0;}
.card {flex:1 1 170px; max-width:230px; background:#fff; border:1px solid #E2E8F0; border-radius:14px; padding:10px 12px;}
.card .role {font-size:.7rem; letter-spacing:.06em; text-transform:uppercase; color:#64748B;}
.card .t {font-weight:700; font-size:1.02rem; margin:2px 0;} .card .s {font-size:.78rem; color:#64748B; margin-bottom:6px;}
.chip {display:inline-block; border-radius:8px; padding:3px 8px; font-size:.8rem; font-weight:600;}
.t-idle {background:#F1F5F9; color:#64748B;} .t-blue {background:#DBEAFE; color:#1E40AF;} .t-amber {background:#FEF3C7; color:#92400E;}
.t-green {background:#D1FAE5; color:#065F46;} .t-purple {background:#EDE9FE; color:#5B21B6;} .t-grey {background:#E5E7EB; color:#374151;}
.card.dim {background:#F8FAFC; border-style:dashed;}
table.mx {border-collapse:collapse; width:100%; margin:6px 0;} table.mx th, table.mx td {border:1px solid #E2E8F0; padding:8px 12px; text-align:center;}
table.mx th {background:#F1F5F9;} table.mx td:first-child, table.mx th:first-child {text-align:left;}
.yes {color:#047857; font-weight:700;} .no {color:#B91C1C; font-weight:700;}
.colh {font-weight:800; padding:8px 12px; border-radius:10px; margin-bottom:8px; display:flex; justify-content:space-between;}
.kcard {background:#fff; border:1px solid #E2E8F0; border-radius:12px; padding:10px 12px; margin-bottom:8px; box-shadow:0 1px 2px rgba(0,0,0,.04);}
.kcard .id {font-weight:700;} .kcard .tx {color:#334155; font-size:.9rem; margin:4px 0;} .kcard .mt {color:#64748B; font-size:.78rem;}
.feed {border-left:3px solid #C7D2FE; padding:2px 0 2px 12px; margin:6px 0; font-size:.92rem;} .feed small {color:#64748B;}
.who {background:#EEF2FF; border:1px solid #C7D2FE; border-radius:12px; padding:8px 12px; font-size:.9rem;}
</style>
"""

COLS = [("Awaiting approval", "#FEF3C7", "#92400E"), ("In progress", "#DBEAFE", "#1E40AF"), ("Completed", "#D1FAE5", "#065F46"), ("Reversed / rejected", "#E5E7EB", "#374151")]
STATUS_ICON = {"pending": "⏳ waiting", "acknowledged": "👀 seen", "done": "✅ done", "withdrawn": "↩ withdrawn"}
KIND = {"approval_request": "🟣 approval request", "submitted": "📨 submitted", "act": "🟠 action required", "withdraw": "⚪ withdrawn",
        "review": "🔁 please review", "confirmation": "✅ confirmation", "rejection": "⛔ rejected", "reminder": "⏰ reminder"}


def inject_css():
    st.markdown(CSS, unsafe_allow_html=True)


# ------------------------------------------------------------------ data + state
@st.cache_resource
def default_ds():
    return load_dataset()


def get_ds():
    return st.session_state.get("ds") or default_ds()


def data_label() -> str:
    return st.session_state.get("data_label", "the hackathon workbook")


def get_llm():
    try:
        return llm_from_env()
    except RuntimeError:
        return None


def get_translator():
    llm = get_llm()
    return LLMTranslator(llm) if llm else TemplateTranslator()


def ui_db_path() -> str:
    import os
    from pathlib import Path
    if "RIPPLE_UI_DB" in os.environ:
        raw = os.environ["RIPPLE_UI_DB"].strip()
        if raw and raw != ":memory:":
            Path(raw).parent.mkdir(parents=True, exist_ok=True)
        return raw or ":memory:"
    if "PYTEST_CURRENT_TEST" in os.environ:
        return ":memory:"
    p = Path(__file__).resolve().parent / ".demo" / "ripple_ui.db"
    p.parent.mkdir(parents=True, exist_ok=True)
    return str(p)


def new_system(*, db_path: str | None = None, fresh: bool = False) -> RippleSystem:
    path = ui_db_path() if db_path is None else db_path
    return RippleSystem(get_ds(), db_path=path, transport=transport_from_env(), translator=get_translator(), fresh=fresh)


def live() -> RippleSystem:
    if "live" not in st.session_state:
        st.session_state.live = new_system()
    return st.session_state.live


def reset_all(*, wipe_db: bool = True):
    old = st.session_state.get("live")
    if old is not None:
        try:
            old.db.close()
        except Exception:
            pass
    for k in ("live", "demo", "demo_view", "demo_done", "demo_snap", "story", "und", "open_decision", "note", "intake_log", "intake_run", "confirm_reset_demo"):
        st.session_state.pop(k, None)
    if wipe_db:
        st.session_state.live = new_system(fresh=True)


def story():
    if "story" not in st.session_state:
        st.session_state.story = pick_story(get_ds())
    return st.session_state.story


def me() -> str:
    ds = get_ds()
    cur = st.session_state.get("me_id")  # a plain value: widget state is dropped when a button redirects to another page
    if cur in ds.employees:
        return cur
    managers = sorted(e.employee_id for e in ds.employees.values() if e.role == "Manager")
    return managers[0] if managers else sorted(ds.employees)[0]


def goto(page: str, decision_id: str | None = None):
    if decision_id is not None:
        st.session_state.open_decision = decision_id
    st.switch_page(PAGES[page])


def go_cb(page: str, decision_id: str | None = None):
    """on_click callback version (switch_page is allowed inside callbacks)."""
    if decision_id is not None:
        st.session_state.open_decision = decision_id
    st.session_state.go_to = page


# ------------------------------------------------------------------ small widgets
def esc(s) -> str:
    return html.escape(str(s))


def role(e: str) -> str:
    emp = get_ds().employees[e]
    return f"{emp.team} {emp.role}"


def who(e: str) -> str:
    return f"{e} · {role(e)}"


def title(text: str, sub: str = ""):
    st.markdown(f'<p class="page-title">{esc(text)}</p><p class="page-sub">{esc(sub)}</p>', unsafe_allow_html=True)


def stat(col, value, label):
    col.markdown(f'<div class="stat"><div class="big">{esc(value)}</div><div class="lbl">{esc(label)}</div></div>', unsafe_allow_html=True)


def say(text: str):
    st.markdown(f'<div class="say">{text}</div>', unsafe_allow_html=True)


def notice(text: str):
    st.markdown(f'<div class="notice">👀 <b>Notice:</b> {text}</div>', unsafe_allow_html=True)


def badge(status: str, cls: str | None = None) -> str:
    return f'<span class="badge b-{cls or status}">{esc(status)}</span>'


def email_card(e: dict):
    cc = f" · cc {esc(e['cc_addrs'])}" if e.get("cc_addrs") else ""
    st.markdown(
        f'<div class="mail"><div class="hd">{esc(KIND.get(e["kind"], e["kind"]))} &nbsp;{badge(e["status"])} &nbsp;'
        f'To: <b>{esc(who(e["to_id"]))}</b> &lt;{esc(e["to_addr"])}&gt;{cc}</div>'
        f'<div class="sub">{esc(e["subject"])}</div><pre>{esc(e["body"])}</pre></div>', unsafe_allow_html=True)


def timeline(emails: list[dict]):
    df = pd.DataFrame([{"#": e["email_id"], "type": KIND.get(e["kind"], e["kind"]), "to": who(e["to_id"]),
                        "status": e["status"], "subject": e["subject"]} for e in emails])
    st.dataframe(df, hide_index=True, width="stretch")


def split_body(body: str) -> tuple[str, list[str]]:
    head, _, rest = body.partition("Your task:\n")
    return head.strip(), [ln.strip() for ln in rest.splitlines() if ln.strip()]


def preview_card(pv: dict, past: bool = False):
    """past=True for a decision that has already been carried out."""
    from ripple.export import notification_efficiency
    if pv["kind"] == "none":
        st.info(f"If approved, nothing would happen: {pv['note']}.")
        return
    people = len(pv["recipients"])
    total = pv["people_total"]
    eff = notification_efficiency(people, total, "applied")
    c = st.columns(4)
    stat(c[0], sum(len(v) for v in pv["rings"].values()), "pieces of work affected")
    stat(c[1], people, "people were emailed" if past else "people would be emailed")
    stat(c[2], total - people, "people left alone")
    stat(c[3], len(pv["redacted_for"]), "got a redacted email" if past else "would get a redacted email")
    st.write("")
    st.caption(f"🎯 **Notification efficiency:** {eff['label']}")
    st.markdown(("**Emailed:** " if past else "**Would be emailed:** ") + ", ".join(f"{role(p)} ({p})" for p in pv["recipients"]))
    if pv["silenced"]:
        st.markdown("**Left alone because their work is already finished:** " + ", ".join(f"{role(o)} ({o})" for _, o in pv["silenced"]))


def ripple_circles(root: str, recips: set[str]):
    """Concentric rings: the team the decision is about in the middle, each ring out is one more step downstream."""
    ds = get_ds()
    imp = propagate(ds, root)
    rings_: dict[int, list[str]] = {}
    emailed: dict[str, bool] = {}
    seen_teams: set[str] = set()
    for r in imp.reached:
        w = ds.work_items[r.work_id]
        emailed[w.team] = emailed.get(w.team, False) or (w.is_open and w.owner_id in recips)
        if w.team not in seen_teams:
            seen_teams.add(w.team)
            rings_.setdefault(r.hop, []).append(w.team)
    R = max(rings_) if rings_ else 0
    size, cx = 540, 270
    step = (cx - 50) / max(R, 1) if R else 0
    out = [f'<svg viewBox="0 0 {size} {size}" style="width:100%;max-width:{size}px;display:block;margin:auto">']
    for k in range(R, 0, -1):
        out.append(f'<circle cx="{cx}" cy="{cx}" r="{k * step}" fill="rgba(79,70,229,{0.05 + 0.03 * (R - k)})" stroke="#A5B4FC" stroke-width="1.5" opacity="0">'
                   f'<animate attributeName="opacity" from="0" to="1" begin="{(k - 1) * 0.5}s" dur="0.6s" fill="freeze"/></circle>')
    for k, teams in sorted(rings_.items()):
        for i, t in enumerate(teams):
            ang = 2 * math.pi * i / len(teams) + k * 0.9 - math.pi / 2
            x, y = (cx, cx) if k == 0 else (cx + k * step * math.cos(ang), cx + k * step * math.sin(ang))
            label = t + ("" if k else " ★")
            wpx = 8 * len(label) + 18
            fill = "#FDE68A" if k == 0 else ("#C7D2FE" if emailed.get(t) else "#E2E8F0")
            out.append(f'<g opacity="0"><animate attributeName="opacity" from="0" to="1" begin="{k * 0.5}s" dur="0.5s" fill="freeze"/>'
                       f'<rect x="{x - wpx / 2}" y="{y - 14}" width="{wpx}" height="28" rx="14" fill="{fill}" stroke="#6366F1" stroke-width="1"/>'
                       f'<text x="{x}" y="{y + 5}" text-anchor="middle" font-family="Helvetica,Arial" font-size="13" font-weight="700" fill="#1E1B4B">{esc(label)}</text></g>')
    out.append("</svg>")
    st.markdown("".join(out), unsafe_allow_html=True)
    st.caption("★ = the team the decision is about. Each ring outwards is one more step downstream. Blue = someone there is emailed · grey = their work is already finished.")


def task_card(a: dict, eng: Engine, key: str, owner: str):
    """One message/task for one person, with the right buttons."""
    undo = a["kind"] in ("review", "withdraw")
    cls = {"pending": "pending", "acknowledged": "acknowledged", "done": "sent", "withdrawn": "withdrawn"}[a["status"]]
    tags = f'<span class="badge b-{cls}">{esc(STATUS_ICON.get(a["status"], a["status"]))}</span>'
    if a["redacted"]:
        tags += ' <span class="badge b-redacted">🔒 details withheld</span>'
    with st.container(border=True):
        st.markdown(f"**{'↩ ' if undo else '📌 '}{esc(a['title'])}** &nbsp;{tags}", unsafe_allow_html=True)
        head, steps = split_body(a["body"])
        st.write(head)
        if steps:
            st.markdown("**Your task**")
            for stp in steps:
                st.markdown(f"- {stp.split('. ', 1)[1] if stp[:1].isdigit() and '. ' in stp else stp}")
        with st.expander("Why am I getting this?"):
            for w in a["why"]:
                st.markdown(f'<div class="path">{esc(w)}</div>', unsafe_allow_html=True)
        b1, b2, _ = st.columns([1, 1.4, 4])
        if a["status"] == "pending" and b1.button("👀 I've seen this", key=f"seen_{key}_{a['action_id']}"):
            eng.acknowledge(a["action_id"], owner)
            st.rerun()
        if a["kind"] == "act" and a["status"] in ("pending", "acknowledged") and b2.button("✅ Mark my task done", type="primary", key=f"done_{key}_{a['action_id']}"):
            eng.complete(a["action_id"], owner)
            st.rerun()


def task_dashboard(sy: RippleSystem, decision_id: str):
    ds = get_ds()
    acts = [a for a in sy.engine.ledger() if a["decision_id"] == decision_id and a["kind"] == "act"]
    if not acts:
        st.write("No tasks.")
        return
    live_acts = [a for a in acts if a["status"] != "withdrawn"]
    done = sum(a["status"] == "done" for a in live_acts)
    if live_acts:
        st.progress(done / len(live_acts), text=f"{done} of {len(live_acts)} tasks done")
    else:
        st.info("This decision was reversed: all its tasks are withdrawn.")
    st.dataframe(pd.DataFrame([{"department": ds.employees[a["recipient_id"]].team, "person": f"{role(a['recipient_id'])} ({a['recipient_id']})",
                                "status": STATUS_ICON.get(a["status"], a["status"]), "task": a["title"]} for a in acts]), hide_index=True, width="stretch")
    undo = [a for a in sy.engine.ledger() if a["kind"] in ("review", "withdraw") and
            any(p["decision"].reverses_id == decision_id and p["decision"].decision_id == a["decision_id"] for p in sy.proposals())]
    if undo:
        st.markdown("**Undo messages sent after the reversal**")
        st.dataframe(pd.DataFrame([{"department": ds.employees[a["recipient_id"]].team, "person": f"{role(a['recipient_id'])} ({a['recipient_id']})",
                                    "message": a["title"], "status": STATUS_ICON.get(a["status"], a["status"])} for a in undo]), hide_index=True, width="stretch")


# ------------------------------------------------------------------ pipeline index
def decisions_index(sy: RippleSystem) -> list[dict]:
    """Every decision the system knows, with its stage in the pipeline. Reversal records are folded into their target."""
    ds = get_ds()
    eng = sy.engine
    out, seen = [], set()
    pending_rev = {p["decision"].reverses_id for p in sy.proposals("pending") if p["decision"].is_reversal}
    for p in sy.proposals():
        d = p["decision"]
        seen.add(d.decision_id)
        if d.is_reversal and p["state"] == "approved":
            continue  # shown inside its target
        if p["state"] == "pending":
            stage, tone = "Awaiting approval", 0
        elif p["state"] in ("rejected", "failed"):
            stage, tone = "Reversed / rejected", 3
        else:
            stage, tone = None, None
        if stage:
            label = ("Reversal of " + d.reverses_id) if d.is_reversal else d.decision_type
            out.append({"id": d.decision_id, "decision": d, "stage": stage, "col": tone, "label": label, "proposal": p, "n": len(p["preview"].get("recipients", {})), "progress": None})
    states = eng.decision_states()
    acts_by: dict[str, list[dict]] = {}
    for a in eng.ledger():
        if a["kind"] == "act":
            acts_by.setdefault(a["decision_id"], []).append(a)
    import json
    for did, st_ in states.items():
        if st_ not in ("approved", "reversed") or did in {x["id"] for x in out if x["stage"] == "Awaiting approval"}:
            continue
        row = eng._row(did)
        d = Decision(**json.loads(row["payload"]))
        acts = acts_by.get(did, [])
        live_a = [a for a in acts if a["status"] != "withdrawn"]
        done = sum(a["status"] == "done" for a in live_a)
        if st_ == "reversed":
            stage, col = "Reversed / rejected", 3
        elif live_a and done < len(live_a):
            stage, col = "In progress", 1
        else:
            stage, col = "Completed", 2
        prop = next((p for p in sy.proposals() if p["decision"].decision_id == did), None)
        out.append({"id": did, "decision": d, "stage": stage, "col": col, "label": d.decision_type or "Decision", "proposal": prop,
                    "n": len(acts), "progress": (done, len(live_a)) if live_a else None, "pending_reversal": did in pending_rev})
    return out


HUMAN = {"proposed": "proposed", "approved_by_approver": "approved", "rejected_by_approver": "rejected", "reversal_applied": "reversed",
         "completed": "finished a task for", "acknowledged": "saw the task for"}


def activity(sy: RippleSystem, n: int = 8) -> list[tuple[str, str]]:
    out = []
    conf = confidential_ids(sy)
    cleared = clearance_ok(me())
    for e in sy.engine.events():
        if e["event"] not in HUMAN:
            continue
        did = e["decision_id"]
        if did in conf and not cleared:
            continue
        det = e["detail"] or ""
        if e["event"] in ("completed", "acknowledged"):
            emp = det.split()[0]
            text = f"{role(emp)} ({emp}) {HUMAN[e['event']]} decision {did}"
        elif e["event"] == "proposed":
            by = det.split(" by ")[1].split(",")[0] if " by " in det else ""
            text = f"{role(by) if by else 'Someone'} ({by}) proposed decision {did}"
        elif e["event"] in ("approved_by_approver", "rejected_by_approver"):
            by = det.split(" ")[0].rstrip(":")
            text = f"{role(by) if by in get_ds().employees else by} ({by}) {HUMAN[e['event']]} decision {did}"
        else:
            text = f"Decision {did} was {HUMAN[e['event']]}"
        out.append((e["ts"], text))
    return out[-n:][::-1]


# ------------------------------------------------------------------ shared actions
def show_note():
    n = st.session_state.pop("note", None)
    if n:
        st.success(n)


def use_refund_demo():
    from pathlib import Path
    from ripple.model import DEFAULT_WORKBOOK
    f = Path(DEFAULT_WORKBOOK).parent / "PS02_refund_demo.xlsx"
    st.session_state.ds = load_dataset(f)
    st.session_state.data_label = "refund demo (official data + 2 extra links)"
    reset_all()


def use_official_data():
    st.session_state.pop("ds", None)
    st.session_state.pop("data_label", None)
    reset_all()


def approval_controls(sy: RippleSystem, p: dict, key: str):
    """Approve / reject as the SIGNED-IN person. Only eligible managers can; everyone else is told how."""
    from ripple.system import ApprovalError
    d = p["decision"]
    m = me()
    ok = m in eligible_approvers(get_ds(), d) and m != p["proposer_id"]
    if not ok:
        st.info(f"Only a manager who is not the author, cleared for {d.visibility} decisions, can approve this "
                f"(by default the {role(p['approver_id'])}, {p['approver_id']}). Use **Quick switch → Approver** in the sidebar.")
        return
    reason = st.text_input("Reason (only needed to reject)", key=f"why_{key}")
    b1, b2, _ = st.columns([1.5, 1, 3])
    if b1.button("✅ Approve and send", type="primary", key=f"ok_{key}"):
        try:
            r = sy.approve(p["proposal_id"], m)
            st.session_state.note = (f"Approved. {len(r.recipient_emails)} email(s) went to the affected departments first, "
                                     f"then a confirmation to {role(d.decider_id)} ({d.decider_id}).")
            st.rerun()
        except ApprovalError as ex:
            st.error(str(ex))
    if b2.button("⛔ Reject", key=f"no_{key}"):
        try:
            sy.reject(p["proposal_id"], m, reason)
            st.session_state.note = "Rejected. Nobody affected was told; the author was emailed."
            st.rerun()
        except ApprovalError as ex:
            st.error(str(ex))


# ------------------------------------------------------------------ confidentiality in the UI itself
def confidential_ids(sy: RippleSystem) -> set[str]:
    """Decision ids whose content needs clearance: confidential decisions, and reversals of them."""
    import json
    ids: set[str] = set()
    decs: dict[str, Decision] = {}
    for p in sy.proposals():
        decs[p["decision"].decision_id] = p["decision"]
    for r in sy.engine.db.execute("SELECT decision_id, payload FROM decisions"):
        decs[r["decision_id"]] = Decision(**json.loads(r["payload"]))
    for did, d in decs.items():
        tgt = decs.get(d.reverses_id) if d.reverses_id else None
        if d.is_confidential or (tgt is not None and tgt.is_confidential):
            ids.add(did)
    return ids


def clearance_ok(emp: str) -> bool:
    from ripple.model import clearance_level
    return clearance_level(get_ds().employees[emp].clearance) >= 1


def can_see_full(sy: RippleSystem, decision_id: str, decider_id: str | None = None) -> bool:
    """May the signed-in person read this decision's content? Cleared people and the author may; everyone else sees a redacted view."""
    if decision_id not in confidential_ids(sy):
        return True
    return clearance_ok(me()) or me() == decider_id


def restricted_box(what: str = "details"):
    st.markdown(f'<div class="say">🔒 <b>Confidential decision.</b> The {what} are restricted for your clearance '
                f'({esc(get_ds().employees[me()].clearance)}). You still see the instruction addressed to you, in <b>My work</b>.</div>', unsafe_allow_html=True)


# ------------------------------------------------------------------ direct / indirect impact + intake result
def impact_table(root: str, emailed: set[str], names: bool = True) -> pd.DataFrame:
    """Every affected work item: how far from the decision, and whether its owner was emailed. Ring 1 = direct, ring 2+ = indirect (the book's diagram)."""
    from ripple.export import impact_label
    ds = get_ds()
    rows = []
    for r in propagate(ds, root).reached:
        w = ds.work_items[r.work_id]
        row = {"work item": r.work_id}
        if names:
            row.update({"deliverable": w.deliverable, "department": w.team})
        row.update({"owner": w.owner_id, "ring": r.hop, "impact": impact_label(r.hop),
                    "owner emailed": "yes" if (w.is_open and w.owner_id in emailed) else ("no (work already closed)" if not w.is_open else "no")})
        rows.append(row)
    return pd.DataFrame(rows)


OUTCOME_TEXT = {"applied": "✅ Approved and applied", "draft_logged": "📝 Draft: recorded, nothing happens", "reversal_applied": "↩️ Reversal applied: earlier actions withdrawn",
                "duplicate": "⏭ Already processed: nothing sent twice", "reversal_noop": "↩️ Reversal with nothing to withdraw", "rejected": "⛔ Rejected: could not be processed"}


def chips(ids: list[str]) -> str:
    return "".join(f'<span class="badge b-blue" style="margin:2px">{esc(i)}</span>' for i in ids) or "<i>none</i>"


def intake_result(sy: RippleSystem, d: Decision, o, key: str):
    """Everything a jury needs to check one decision: outcome, both sets, direct/indirect, and each recipient's message and status."""
    from ripple.export import notification_efficiency
    ds = get_ds()
    conf = d.decision_id in confidential_ids(sy)
    eff = notification_efficiency(len(o.recipient_ids), len(ds.employees), o.outcome)
    st.markdown(f"**{esc(d.decision_id)}** · {OUTCOME_TEXT.get(o.outcome, o.outcome)}" + (f" — {esc(o.note)}" if o.note and o.outcome in ("rejected", "reversal_noop") else ""), unsafe_allow_html=True)
    st.caption(f"🎯 **Notification efficiency:** {eff['label']}")
    c1, c2 = st.columns(2)
    c1.markdown(f"**Affected work items ({len(o.work_ids)})**<br>{chips(o.work_ids)}", unsafe_allow_html=True)
    c2.markdown(f"**People notified ({len(o.recipient_ids)})**<br>{chips(o.recipient_ids)}", unsafe_allow_html=True)
    if o.work_ids:
        names = (not conf) or can_see_full(sy, d.decision_id, d.decider_id)
        st.dataframe(impact_table(o.work_ids[0], set(o.recipient_ids), names), hide_index=True, width="stretch")
    acts = [a for a in sy.engine.ledger() if a["decision_id"] == d.decision_id]
    for a in acts:
        with st.expander(f"{role(a['recipient_id'])} ({a['recipient_id']}) · {a['kind']} · {'🔒 redacted version' if a['redacted'] else 'full version'} · {STATUS_ICON.get(a['status'], a['status'])}"):
            if a["redacted"] or not conf or can_see_full(sy, d.decision_id, d.decider_id):
                st.text(a["title"] + "\n\n" + a["body"])
            else:
                st.caption("The full version is restricted. Sign in as someone with Confidential clearance to read it.")
