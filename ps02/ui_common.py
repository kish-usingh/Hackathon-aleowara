"""Shared UI state, styling and widgets for the Ripple CRM-style app."""
from __future__ import annotations

import html
import json
import math
import os
from dataclasses import replace
from pathlib import Path

import pandas as pd
import streamlit as st

from ripple.intake import Engine
from ripple.llm import llm_from_env
from ripple.auth import write_credentials
from ripple.mail import transport_from_env
from ripple.model import DEFAULT_WORKBOOK, Decision, load_dataset
from ripple.propagate import propagate
from ripple.story import pick_story
from ripple.system import RippleSystem
from ripple.translate import LLMTranslator, TemplateTranslator
from ripple.workflow import eligible_approvers

PAGES = {"home": "views/home.py", "new": "views/new_decision.py", "intake": "views/intake.py", "decisions": "views/decisions.py", "work": "views/my_work.py",
         "people": "views/people.py", "mail": "views/mail.py", "proof": "views/proof.py", "data": "views/data_scoring.py", "tour": "views/tour.py"}

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=Space+Grotesk:wght@600;700&display=swap');
.stApp, .stApp p, .stApp label, .stApp input, .stApp textarea, .stApp button {font-family:'Inter', system-ui, sans-serif;}
.stApp h1, .stApp h2, .stApp h3, .stApp h4, p.page-title {font-family:'Space Grotesk','Inter',system-ui,sans-serif; letter-spacing:-.01em;}
[data-testid="stHeader"] {background:rgba(255,255,255,.94); backdrop-filter:blur(8px); border-bottom:1px solid #E2E8F0;}
[data-testid="stHeader"]::after {content:""; position:absolute; left:0; right:0; bottom:-1px; height:3px; background:linear-gradient(90deg,#0F766E,#14B8A6 60%,#F2B84B);}
[data-testid="stSidebar"] {background:#FFFFFF; border-right:1px solid #E2E8F0;}
[data-testid="stSidebar"] [data-testid="stSidebarHeader"] {padding-bottom:0;}
.stButton > button {border-radius:10px; font-weight:600; transition:box-shadow .15s, transform .15s, border-color .15s;}
.stButton > button:hover {box-shadow:0 4px 12px rgba(15,118,110,.18); border-color:#0F766E; transform:translateY(-1px);}
.stButton > button[kind="primary"] {background:#0F766E; border-color:#0F766E;}
.stButton > button[kind="primary"]:hover {background:#0B5F58; border-color:#0B5F58; color:#fff;}
[data-testid="stVerticalBlockBorderWrapper"] {border-radius:16px;}
.stat {box-shadow:0 1px 3px rgba(15,23,42,.06);} .stat .big {color:#0F1B2D;}
.say {border-radius:12px;}
.kcard {transition:box-shadow .15s, transform .15s;} .kcard:hover {box-shadow:0 6px 16px rgba(15,23,42,.10); transform:translateY(-1px);}
.who {position:relative; padding-left:56px !important; min-height:38px; line-height:1.4;}
.who::before {content:""; position:absolute; left:12px; top:50%; margin-top:-17px; width:34px; height:34px; border-radius:50%; background:radial-gradient(circle at 35% 35%, #4DBFB2, #0F766E);}
p.page-title {color:#0F1B2D;} p.page-sub {font-size:1.02rem;}
.feed {border-left-color:#4DBFB2;}
.block-container {padding-top: 4.2rem; max-width: 1280px;}
p.page-title {font-size:1.9rem !important; font-weight:800 !important; margin:0 !important; line-height:1.2;} p.page-sub {color:#64748B; margin:0 0 12px 0;}
.badge {display:inline-block; border-radius:999px; padding:2px 10px; font-size:.78rem; font-weight:600;}
.b-pending {background:#FEF3C7; color:#92400E;} .b-acknowledged {background:#D1FAE5; color:#065F46;}
.b-withdrawn {background:#E5E7EB; color:#374151;} .b-redacted {background:#EDE9FE; color:#5B21B6;}
.b-sent {background:#D1FAE5; color:#065F46;} .b-failed {background:#FEE2E2; color:#991B1B;} .b-queued {background:#E5E7EB; color:#374151;}
.b-blue {background:#DBEAFE; color:#1E40AF;}
.big {font-size:2.0rem; font-weight:700; line-height:1.1;} .lbl {color:#475569; font-size:.88rem;}
.stat {background:#fff; border:1px solid #E2E8F0; border-radius:14px; padding:12px 16px; height:100%;}
.say {background:#fff; border-left:5px solid #0F766E; border-radius:8px; padding:12px 16px; margin:8px 0 12px 0; box-shadow:0 1px 2px rgba(0,0,0,.05); font-size:1.02rem;}
.notice {background:#ECFDF5; border:1px solid #A7F3D0; color:#065F46; border-radius:10px; padding:10px 14px; margin:10px 0;}
.path {font-family:ui-monospace,Menlo,monospace; font-size:.85rem; color:#334155;}
.mail {background:#fff; border:1px solid #E2E8F0; border-radius:10px; padding:12px 14px; margin:6px 0;}
.mail .hd {color:#475569; font-size:.85rem; margin-bottom:4px;} .mail .sub {font-weight:700; margin-bottom:6px;}
.mail pre {white-space:pre-wrap; font-family:ui-monospace,Menlo,monospace; font-size:.82rem; margin:0; color:#1E293B;}
.pipe {display:flex; gap:6px; flex-wrap:wrap; margin:6px 0 12px 0;}
.pipe span {padding:6px 14px; border-radius:999px; font-size:.9rem; background:#F1F5F9; color:#64748B; border:1px solid #E2E8F0;}
.pipe .on {background:#0F766E; color:#fff; border-color:#0F766E; font-weight:700;} .pipe .done {background:#D1FAE5; color:#065F46; border-color:#A7F3D0;}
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
.feed {border-left:3px solid #99D8D0; padding:2px 0 2px 12px; margin:6px 0; font-size:.92rem;} .feed small {color:#64748B;}
.who {background:#E6F4F1; border:1px solid #99D8D0; border-radius:12px; padding:8px 12px; font-size:.9rem;}
/* ===================== glass theme: soft pastel backdrop, frosted panels, one colour per meaning ===================== */
:root {--amber:#E9951B; --amber-t:rgba(245,165,36,.17); --amber-b:rgba(233,149,27,.55);
       --green:#1E9E6A; --green-t:rgba(34,160,107,.15); --green-b:rgba(30,158,106,.5);
       --blue:#3178B8;  --blue-t:rgba(59,130,196,.15);  --blue-b:rgba(49,120,184,.5);
       --rose:#D6404A;  --rose-t:rgba(229,72,77,.14);   --rose-b:rgba(214,64,74,.5);
       --violet:#7A5FC9; --violet-t:rgba(139,111,214,.17); --violet-b:rgba(122,95,201,.5);
       --slate:#6B7A90; --slate-t:rgba(123,138,160,.15); --slate-b:rgba(107,122,144,.4);
       --glass:rgba(255,255,255,.52); --glass-edge:rgba(255,255,255,.75); --glass-shadow:0 8px 30px rgba(34,70,96,.10);}
.stApp {background:
   radial-gradient(1000px 560px at 6% -8%, #BFE6DF 0%, rgba(191,230,223,0) 62%),
   radial-gradient(900px 560px at 100% 0%, #CFDDF7 0%, rgba(207,221,247,0) 58%),
   radial-gradient(1000px 640px at 55% 112%, #E4D6F3 0%, rgba(228,214,243,0) 62%), #EAF2F3 !important; background-attachment:fixed !important;}
.stApp, .stApp p, .stApp label {color:#1E2A3A;}
[data-testid="stHeader"] {background:rgba(255,255,255,.45) !important; backdrop-filter:blur(16px) saturate(150%);}
[data-testid="stSidebar"] {background:rgba(255,255,255,.42) !important; backdrop-filter:blur(18px) saturate(150%); border-right:1px solid var(--glass-edge) !important;}
[data-testid="stSidebar"] > div:first-child {background:transparent !important;}
img[data-testid="stSidebarLogo"], img[data-testid="stHeaderLogo"] {height:3.9rem !important; max-width:none !important;}
[data-testid="stSidebarHeader"] {height:5.2rem !important; padding-top:.6rem !important; align-items:center;}
.stat, .say, .kcard, .mail, .card, .who, [data-testid="stVerticalBlockBorderWrapper"], [data-testid="stExpander"] details, [data-testid="stDataFrame"] {
   background:var(--glass) !important; backdrop-filter:blur(14px) saturate(150%); -webkit-backdrop-filter:blur(14px) saturate(150%);
   border:1px solid var(--glass-edge) !important; box-shadow:var(--glass-shadow) !important;}
[data-testid="stVerticalBlockBorderWrapper"] [data-testid="stVerticalBlockBorderWrapper"] {box-shadow:none !important;}
.stTextInput input, .stTextArea textarea, .stSelectbox [data-baseweb="select"] > div, .stDateInput input, .stNumberInput input, .stMultiSelect [data-baseweb="select"] > div {
   background:rgba(255,255,255,.62) !important; border:1px solid rgba(255,255,255,.85) !important; border-radius:12px !important;}
.stButton > button {background:rgba(255,255,255,.6); border:1px solid rgba(255,255,255,.9); backdrop-filter:blur(8px); color:#1E2A3A;}
.stButton > button[kind="primary"] {background:linear-gradient(135deg,#2E8C8F,#2A7BA0) !important; border-color:rgba(255,255,255,.4) !important; color:#fff !important; box-shadow:0 6px 16px rgba(42,123,160,.28);}
.stButton > button[kind="primary"]:hover {background:linear-gradient(135deg,#277B7E,#236A8C) !important; color:#fff !important;}
.mk, .mk * {display:none;}
[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .mk) {backdrop-filter:blur(14px) saturate(150%); border-radius:16px !important; box-shadow:var(--glass-shadow); border-top-color:var(--glass-edge) !important; border-right-color:var(--glass-edge) !important; border-bottom-color:var(--glass-edge) !important;}
[data-testid="stElementContainer"]:has(.mk) {display:none;}
.say {border-left:6px solid var(--blue) !important; background:linear-gradient(0deg,var(--blue-t),var(--blue-t)), var(--glass) !important;}
.notice {background:var(--green-t) !important; border:1px solid var(--green-b) !important; color:#0B5A3D !important; backdrop-filter:blur(10px); border-radius:12px;}
/* the five meanings on any bordered card: put an invisible marker inside and the card takes its colour */
[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .mk-pending), [data-testid="stVerticalBlockBorderWrapper"]:has(.mk-t-need_to_act) {border-left:7px solid var(--amber) !important; background:linear-gradient(0deg,var(--amber-t),var(--amber-t)), var(--glass) !important;}
[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .mk-acknowledged) {border-left:7px solid var(--blue) !important; background:linear-gradient(0deg,var(--blue-t),var(--blue-t)), var(--glass) !important;}
[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .mk-done) {border-left:7px solid var(--green) !important; background:linear-gradient(0deg,var(--green-t),var(--green-t)), var(--glass) !important;}
[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .mk-undo) {border-left:7px solid var(--rose) !important; background:linear-gradient(0deg,var(--rose-t),var(--rose-t)), var(--glass) !important;}
[data-testid="stVerticalBlockBorderWrapper"]:has(.mk-t-full) {border-left:7px solid var(--violet) !important; background:linear-gradient(0deg,var(--violet-t),var(--violet-t)), var(--glass) !important;}
[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .mk-withdrawn), [data-testid="stVerticalBlockBorderWrapper"]:has(.mk-t-fyi) {border-left:7px solid var(--slate) !important; background:linear-gradient(0deg,var(--slate-t),var(--slate-t)), var(--glass) !important;}
/* Streamlit's own message boxes, one colour each */
[data-testid="stAlert"] {backdrop-filter:blur(12px); border-radius:14px !important; border:1px solid transparent;}
[data-testid="stAlert"]:has([data-testid="stAlertContentInfo"])    {background:var(--blue-t) !important;   border-color:var(--blue-b) !important;}
[data-testid="stAlert"]:has([data-testid="stAlertContentWarning"]) {background:var(--amber-t) !important;  border-color:var(--amber-b) !important;}
[data-testid="stAlert"]:has([data-testid="stAlertContentSuccess"]) {background:var(--green-t) !important;  border-color:var(--green-b) !important;}
[data-testid="stAlert"]:has([data-testid="stAlertContentError"])   {background:var(--rose-t) !important;   border-color:var(--rose-b) !important;}
/* attention lines on Home and board cards by stage */
.attn {border-radius:14px; padding:12px 16px; margin:6px 0; backdrop-filter:blur(12px); border:1px solid; border-left-width:7px; font-size:1.02rem;}
.attn-amber {background:var(--amber-t); border-color:var(--amber-b);} .attn-blue {background:var(--blue-t); border-color:var(--blue-b);}
.attn-green {background:var(--green-t); border-color:var(--green-b);} .attn-rose {background:var(--rose-t); border-color:var(--rose-b);}
.attn-violet {background:var(--violet-t); border-color:var(--violet-b);}
.kcard {border-left:7px solid var(--slate) !important;}
.kc0 {border-left-color:var(--amber) !important; background:linear-gradient(0deg,var(--amber-t),var(--amber-t)), var(--glass) !important;}
.kc1 {border-left-color:var(--blue) !important; background:linear-gradient(0deg,var(--blue-t),var(--blue-t)), var(--glass) !important;}
.kc2 {border-left-color:var(--green) !important; background:linear-gradient(0deg,var(--green-t),var(--green-t)), var(--glass) !important;}
.kc3 {border-left-color:var(--slate) !important;}
.kc-conf {border-left-color:var(--violet) !important; background:linear-gradient(0deg,var(--violet-t),var(--violet-t)), var(--glass) !important;}
.badge {border:1px solid rgba(255,255,255,.7);}
.b-pending {background:var(--amber-t); color:#8A5200;} .b-acknowledged {background:var(--blue-t); color:#1F4F80;} .b-sent {background:var(--green-t); color:#0B5A3D;}
.b-failed {background:var(--rose-t); color:#8E1F27;} .b-redacted {background:var(--violet-t); color:#4F3B96;} .b-withdrawn, .b-queued {background:var(--slate-t); color:#44526A;} .b-blue {background:var(--blue-t); color:#1F4F80;}
.who::before {background:radial-gradient(circle at 35% 35%, #7FD0C8, #2A7F8A);}
p.page-title {color:#14263B;} p.page-sub {color:#4A5B72;}
.feed {border-left-color:var(--blue-b);}
.key {display:flex; flex-wrap:wrap; gap:6px; align-items:center; font-size:.8rem;} .key b {width:100%; color:#4A5B72;}
.key .k {border-radius:999px; padding:2px 10px; border:1px solid; font-weight:600;}
.k-amber {background:var(--amber-t); border-color:var(--amber-b); color:#8A5200;} .k-blue {background:var(--blue-t); border-color:var(--blue-b); color:#1F4F80;}
.k-green {background:var(--green-t); border-color:var(--green-b); color:#0B5A3D;} .k-rose {background:var(--rose-t); border-color:var(--rose-b); color:#8E1F27;}
.k-violet {background:var(--violet-t); border-color:var(--violet-b); color:#4F3B96;} .k-slate {background:var(--slate-t); border-color:var(--slate-b); color:#44526A;}
</style>
"""

COLS = [("Awaiting approval", "#FEF3C7", "#92400E"), ("In progress", "#DBEAFE", "#1E40AF"), ("Completed", "#D1FAE5", "#065F46"), ("Reversed / rejected", "#E5E7EB", "#374151")]
STATUS_ICON = {"pending": "⏳ waiting", "acknowledged": "👀 seen", "done": "✅ done", "withdrawn": "↩ withdrawn"}
KIND = {"approval_request": "🟣 approval request", "submitted": "📨 submitted", "act": "🟠 action required", "withdraw": "⚪ withdrawn",
        "review": "🔁 undo task", "confirmation": "✅ confirmation", "rejection": "⛔ rejected", "reminder": "⏰ reminder",
        "draft_changed": "✏️ changes to confirm", "ready_to_send": "📬 ready to send"}


TIER_BADGE = {"full": ("Full context", "redacted"), "need_to_act": ("Need to act", "blue"), "fyi": ("FYI only", "withdrawn")}
OPEN_LABEL = {"pending": "With the manager", "awaiting_author": "Manager changed messages: decision maker to confirm", "confirmed": "Final messages confirmed: ready to send"}


def tier_badge(t: str) -> str:
    label, cls = TIER_BADGE.get(t, (t, "blue"))
    return f'<span class="badge b-{cls}">{esc(label)}</span>'


def inject_css():
    st.markdown(CSS, unsafe_allow_html=True)


# ------------------------------------------------------------------ data + state
# ------------------------------------------------------------------ shared state (one ledger, one dataset, for EVERY browser session)
def state_dir() -> Path:
    d = Path(os.environ.get("RIPPLE_STATE_DIR") or Path(__file__).resolve().parent / "state")
    d.mkdir(parents=True, exist_ok=True)
    return d


def require_login() -> bool:
    """Real per-person logins are OPT-IN (RIPPLE_REQUIRE_LOGIN=1). The default opens straight into the workspace in a labelled solo mode, so nobody is
    ever locked out by a screen asking for a password they do not have."""
    return os.environ.get("RIPPLE_REQUIRE_LOGIN", "0") == "1"


def live_refresh() -> bool:
    return os.environ.get("RIPPLE_LIVE", "1") != "0"


def _active() -> tuple[Path, str]:
    f = state_dir() / "active_dataset.json"
    if f.exists():
        try:
            j = json.loads(f.read_text(encoding="utf-8"))
            p = Path(j["path"])
            if p.exists():
                return p, j.get("label", p.name)
        except (ValueError, KeyError, OSError):
            pass
    return Path(DEFAULT_WORKBOOK), "the hackathon workbook"


@st.cache_resource(max_entries=6)
def _load(path: str, mtime: float):
    return load_dataset(path)


def get_ds():
    p, _ = _active()
    return _load(str(p), p.stat().st_mtime)


def data_label() -> str:
    return _active()[1]


def activate_dataset(path: Path, label: str):
    """Make this workbook the dataset for EVERYONE, and start a clean shared workspace on it."""
    (state_dir() / "active_dataset.json").write_text(json.dumps({"path": str(path), "label": label}), encoding="utf-8")
    sy = live()
    sy.clear_workspace()
    reset_session()


def is_solo() -> bool:
    """Solo mode = one person plays every role (rehearsal only). With login on, it is an explicit, labelled choice."""
    return (not require_login()) or st.session_state.get("auth_mode") == "solo"


def get_llm():
    try:
        return llm_from_env()
    except RuntimeError:
        return None


def get_translator():
    llm = get_llm()
    return LLMTranslator(llm) if llm else TemplateTranslator()


def new_system() -> RippleSystem:
    return RippleSystem(get_ds(), transport=transport_from_env(), translator=get_translator())


def ledger_path() -> Path:
    return state_dir() / "ripple.db"


def live() -> RippleSystem:
    """This session's connection to the ONE shared ledger file. Every browser session, on every device, sees the same world."""
    p, _ = _active()
    key = (str(p), p.stat().st_mtime)
    if "live" not in st.session_state or st.session_state.get("live_key") != key:
        ds = get_ds()
        sy = RippleSystem(ds, str(ledger_path()), transport=transport_from_env(), translator=get_translator())
        if require_login():
            creds = sy.auth.ensure_users(ds.employees)
            if creds:
                write_credentials(state_dir() / "credentials.csv", ds, creds)
                print(f"\n[Ripple] created {len(creds)} logins; passwords saved to {state_dir() / 'credentials.csv'} (owner-only)\n", flush=True)
        st.session_state.live, st.session_state.live_key = sy, key
    return st.session_state.live


def reset_session():
    """Forget this browser session's temporary UI state. The shared ledger is untouched."""
    for k in ("demo", "demo_view", "demo_done", "demo_snap", "story", "und", "open_decision", "note", "intake_log", "intake_run"):
        st.session_state.pop(k, None)


def reset_all():  # kept for older call sites
    reset_session()


def story():
    key = str(_active()[0])
    if st.session_state.get("story_key") != key or "story" not in st.session_state:
        st.session_state.story, st.session_state.story_key = pick_story(get_ds()), key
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
    if pv["kind"] == "none":
        st.info(f"If approved, nothing would happen: {pv['note']}.")
        return
    from ripple.export import notification_efficiency
    people = len(pv["recipients"])
    eff = notification_efficiency(people, pv["people_total"], "applied")
    c = st.columns(4)
    stat(c[0], sum(len(v) for v in pv["rings"].values()), "pieces of work affected")
    stat(c[1], people, "people were emailed" if past else "people would be emailed")
    stat(c[2], pv["people_total"] - people, "people left alone")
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
            fill = "#FDE68A" if k == 0 else ("#99D8D0" if emailed.get(t) else "#E2E8F0")
            out.append(f'<g opacity="0"><animate attributeName="opacity" from="0" to="1" begin="{k * 0.5}s" dur="0.5s" fill="freeze"/>'
                       f'<rect x="{x - wpx / 2}" y="{y - 14}" width="{wpx}" height="28" rx="14" fill="{fill}" stroke="#6366F1" stroke-width="1"/>'
                       f'<text x="{x}" y="{y + 5}" text-anchor="middle" font-family="Helvetica,Arial" font-size="13" font-weight="700" fill="#1E1B4B">{esc(label)}</text></g>')
    out.append("</svg>")
    st.markdown("".join(out), unsafe_allow_html=True)
    st.caption("★ = the team the decision is about. Each ring outwards is one more step downstream. Blue = someone there is emailed · grey = their work is already finished.")


def task_card(a: dict, eng: Engine, key: str, owner: str):
    """One message/task for one person, with the right buttons. FYI messages are just read; undo tasks can be finished."""
    undo = a["kind"] in ("review", "withdraw")
    cls = {"pending": "pending", "acknowledged": "acknowledged", "done": "sent", "withdrawn": "withdrawn"}[a["status"]]
    tags = f'<span class="badge b-{cls}">{esc(STATUS_ICON.get(a["status"], a["status"]))}</span>'
    if a["kind"] == "act":
        tags += " " + tier_badge(a.get("tier", "need_to_act"))
    if a["redacted"]:
        tags += ' <span class="badge b-redacted">🔒 details withheld</span>'
    with st.container(border=True):
        st.markdown(f'<span class="mk mk-{"undo" if a["kind"] == "review" and a["status"] != "done" else a["status"]}"></span>', unsafe_allow_html=True)  # the card takes the colour of its status
        st.markdown(f"**{'↩ ' if undo else '📌 '}{esc(a['title'])}** &nbsp;{tags}", unsafe_allow_html=True)
        head, steps = split_body(a["body"])
        st.markdown(head.replace("\n", "  \n"))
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
        can_finish = steps and a["status"] in ("pending", "acknowledged") and (
            (a["kind"] == "act" and a.get("tier") != "fyi") or a["kind"] == "review")  # FYI has nothing to finish; a stand-down notice is not a task
        if can_finish and b2.button("✅ Mark undone" if a["kind"] == "review" else "✅ Mark my task done", type="primary", key=f"done_{key}_{a['action_id']}"):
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
    pending_rev = {p["decision"].reverses_id for p in sy.open_proposals() if p["decision"].is_reversal}
    for p in sy.proposals():
        d = p["decision"]
        seen.add(d.decision_id)
        if d.is_reversal and p["state"] == "approved":
            continue  # shown inside its target
        if p["state"] in ("pending", "awaiting_author", "confirmed"):
            stage, tone = "Awaiting approval", 0
        elif p["state"] in ("rejected", "failed"):
            stage, tone = "Reversed / rejected", 3
        else:
            stage, tone = None, None
        if stage:
            label = ("Reversal of " + d.reverses_id) if d.is_reversal else d.decision_type
            out.append({"id": d.decision_id, "decision": d, "stage": stage, "col": tone, "label": label, "proposal": p, "n": len(p["preview"].get("recipients", {})), "progress": None,
                        "sub": OPEN_LABEL.get(p["state"], "")})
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
         "completed": "finished a task for", "acknowledged": "saw the task for", "drafts_edited": "changed messages on",
         "drafts_confirmed": "confirmed the final messages for"}


def activity(sy: RippleSystem, n: int = 8) -> list[tuple[str, str]]:
    out = []
    conf, cleared = confidential_ids(sy), clearance_ok(me())
    for e in sy.engine.events():
        if e["event"] not in HUMAN:
            continue
        det = e["detail"] or ""
        did = e["decision_id"]
        if did in conf and not cleared:  # who proposed or approved a confidential decision is itself confidential
            continue
        if e["event"] in ("completed", "acknowledged"):
            emp = det.split()[0]
            text = f"{role(emp)} ({emp}) {HUMAN[e['event']]} decision {did}"
        elif e["event"] == "proposed":
            by = det.split(" by ")[1].split(",")[0] if " by " in det else ""
            text = f"{role(by) if by else 'Someone'} ({by}) proposed decision {did}"
        elif e["event"] in ("drafts_edited", "drafts_confirmed"):
            who_ = det.split(" ")[0]
            text = f"{role(who_) if who_ in get_ds().employees else who_} ({who_}) {HUMAN[e['event']]} decision {did}"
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
    f = Path(DEFAULT_WORKBOOK).parent / "PS02_refund_demo.xlsx"
    activate_dataset(f, "refund demo (official data + 2 extra links)")


def use_refund_policy_demo():
    f = Path(DEFAULT_WORKBOOK).parent / "PS02_refund_policy_demo.xlsx"
    activate_dataset(f, "refund policy demo (official data + hand-designed program P013)")


def use_official_data():
    (state_dir() / "active_dataset.json").unlink(missing_ok=True)
    live().clear_workspace()
    reset_session()


def use_uploaded_workbook(data: bytes, name: str):
    """Save an uploaded workbook under state/uploads and make it the shared dataset."""
    up = state_dir() / "uploads"
    up.mkdir(exist_ok=True)
    dest = up / f"{abs(hash(data)) % 10**8}_{Path(name).name}"
    dest.write_bytes(data)
    activate_dataset(dest, name)


def draft_studio(msgs: dict, key: str, editable: bool) -> dict[str, str]:
    """Every person's message, grouped by department. Returns {recipient: the text as currently shown or edited}."""
    by_dept: dict[str, list[str]] = {}
    for rid, m in msgs.items():
        by_dept.setdefault(m["department"], []).append(rid)
    out: dict[str, str] = {}
    for dept in sorted(by_dept):
        st.markdown(f"##### {dept}")
        for rid in sorted(by_dept[dept]):
            m = msgs[rid]
            tags = tier_badge(m["tier"]) + (' <span class="badge b-redacted">🔒 redacted for clearance</span>' if m.get("redacted") else "") + \
                (' <span class="badge b-pending">✏ edited</span>' if m.get("edited") else "")
            with st.container(border=True):
                st.markdown(f'<span class="mk mk-t-{m["tier"]}"></span>', unsafe_allow_html=True)
                st.markdown(f"**{esc(role(rid))}** ({esc(rid)}) &nbsp;{tags}", unsafe_allow_html=True)
                if editable:
                    out[rid] = st.text_area("Message", m["body"], key=f"{key}_{rid}", height=170, label_visibility="collapsed")
                else:
                    st.text(m["body"])
                    out[rid] = m["body"]
    return out


def proposal_workbench(sy: RippleSystem, p: dict, key: str):
    """The approve / edit / confirm cycle, for whoever is signed in:
      the manager reviews the drafts and either approves them as written (sent at once) or edits them and sends them back to the decision maker;
      the decision maker confirms the final text; then the manager sends. Nobody else sees the drafts."""
    from ripple.system import ApprovalError
    ds, d, m, state, msgs = get_ds(), p["decision"], me(), p["state"], p["drafts"]["messages"]
    author = p["proposer_id"]
    is_author = m == author
    can_approve = m in eligible_approvers(ds, d) and not is_author
    if not (is_author or can_approve):
        st.info(f"Only the decision maker and a manager who is not the author, cleared for {d.visibility} decisions, can see and approve this "
                f"(by default the {role(p['approver_id'])}, {p['approver_id']}).")
        return
    st.markdown(f"**Status:** {OPEN_LABEL.get(state, state)}")
    log = p["drafts"]["log"]
    if log:
        with st.expander("History"):
            for x in log:
                st.markdown(f"- {esc(x['at'].replace('T', ' ')[:16])} · {esc(role(x['by']))} ({esc(x['by'])}) {esc(x['action'])}: {esc(x['detail'])}")
    edits: dict[str, str] = {}
    if msgs:
        if state == "awaiting_author":
            changed_before = [(r, mm) for r, mm in msgs.items() if mm["body"].strip() != mm["original_body"].strip()]
            say(f"<b>{esc(role(p['approver_id']))} changed {len(changed_before)} message(s).</b> This is the final text for each person. <b>Nothing has been sent.</b> "
                "Confirm it so the manager can send it, or edit it further first.")
            for r, mm in changed_before:
                with st.expander(f"Changed: {role(r)} ({r}): before and final"):
                    st.markdown("**Before**")
                    st.text(mm["original_body"])
                    st.markdown("**Final**")
                    st.text(mm["body"])
        st.markdown("#### Who gets which message")
        editable = (can_approve and state in ("pending", "confirmed")) or (is_author and state == "awaiting_author")
        edits = draft_studio(msgs, f"{key}_{state}_{len(log)}", editable)  # the key changes after every step, so the boxes show the new text
    changed = {r: t for r, t in edits.items() if t.strip() != msgs[r]["body"].strip()}

    def done(text: str):
        st.session_state.note = text
        st.rerun()

    if can_approve and state in ("pending", "confirmed"):
        reason = st.text_input("Reason (only needed to reject)", key=f"why_{key}")
        if changed:
            st.warning(f"You changed {len(changed)} message(s). Send them back to {role(author)} to confirm; nothing is sent until they do.")
        b1, b2, b3 = st.columns([1.6, 2.2, 1])
        try:
            if b1.button("✅ Approve and send" + (" as written" if msgs else ""), type="primary", key=f"ok_{key}", disabled=bool(changed)):
                r = sy.approve(p["proposal_id"], m)
                done(f"Approved and sent. {len(r.recipient_emails)} email(s) went to the affected people first, then a confirmation to {role(d.decider_id)} ({d.decider_id}).")
            if msgs and b2.button(f"✏ Send my {len(changed)} change(s) to {role(author)}", key=f"ed_{key}", disabled=not changed):
                sy.edit_drafts(p["proposal_id"], m, changed)
                done(f"Sent back to {role(author)} ({author}) to confirm the final text. Nothing has been sent to the affected people.")
            if b3.button("⛔ Reject", key=f"no_{key}"):
                sy.reject(p["proposal_id"], m, reason)
                done("Rejected. Nobody affected was told; the author was emailed.")
        except ApprovalError as ex:
            st.error(str(ex))
    elif is_author and state == "awaiting_author":
        b1, b2, _ = st.columns([1.8, 1.6, 2])
        try:
            if changed and b2.button(f"💾 Save my {len(changed)} edit(s)", key=f"sv_{key}"):
                sy.edit_drafts(p["proposal_id"], m, changed)
                done("Saved. Confirm when the text is final.")
            if b1.button("✅ Confirm the final messages", type="primary", key=f"cf_{key}", disabled=bool(changed)):
                sy.confirm_drafts(p["proposal_id"], m)
                done(f"Confirmed. {role(p['approver_id'])} ({p['approver_id']}) can now send them.")
        except ApprovalError as ex:
            st.error(str(ex))
        if changed:
            st.caption("Save your edits first, then confirm.")
    elif can_approve and state == "awaiting_author":
        st.info(f"Waiting for {role(author)} ({author}) to confirm your changes before the messages can be sent.")
    elif is_author:
        st.caption("Waiting for the manager. Nothing has been sent to the affected people.")


def approval_controls(sy: RippleSystem, p: dict, key: str):
    """Kept as the one entry point the pages use."""
    proposal_workbench(sy, p, key)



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


# ------------------------------------------------------------------ login
def render_login():
    """Everyone signs in as THEMSELVES, on their own device. Solo mode (one person plays all roles) is an explicit, labelled choice."""
    ds, sy = get_ds(), live()
    st.markdown("## 🌊 Ripple")
    title("Sign in", "Each person signs in as themselves, on their own device. Everyone shares one live ledger.")
    people = sorted(ds.employees)
    c1, c2 = st.columns([2, 1])
    emp = c1.selectbox("Who are you?", people, format_func=lambda e: f"{role(e)} · {e} · {ds.employees[e].clearance} clearance", key="login_emp")
    pw = c2.text_input("Password", type="password", key="login_pw", help="Your presenter has it (see below).")
    if st.button("Sign in", type="primary", key="login_go"):
        ok, msg = sy.auth.verify(emp, pw)
        if ok:
            st.session_state.auth_mode, st.session_state.me_id = "login", emp
            st.rerun()
        st.error(msg)
    st.divider()
    with st.expander("Rehearsing alone? Solo demo mode"):
        st.caption("In solo mode one person plays every role (boss, approver, recipient) by switching in the sidebar. It is a rehearsal aid, "
                   "not a real multi-user demo, and the app says so on every page.")
        if st.button("Enter solo demo mode", key="solo_go"):
            managers = sorted(e.employee_id for e in ds.employees.values() if e.role == "Manager")
            st.session_state.auth_mode, st.session_state.me_id = "solo", (managers[0] if managers else people[0])
            st.rerun()
    with st.expander("Presenter: where are the passwords?"):
        st.markdown(f"Created on first start and saved on **this machine only** in `{state_dir() / 'credentials.csv'}` (owner-readable, never committed). "
                    "Give each teammate only their own row. Passwords are stored hashed (PBKDF2, salted); five wrong attempts lock that person for 30 seconds. "
                    "Reset one with `python -m ripple users --reset E017`.")
        st.caption("This is demo-grade authentication for a LAN demo: no TLS, no session expiry. Do not expose it to the internet.")


def sign_out():
    for k in ("auth_mode", "me_id", "me_pick", "login_pw"):
        st.session_state.pop(k, None)
    reset_session()


# ------------------------------------------------------------------ jury preflight panel
def render_preflight(pf) -> None:
    """Show a Preflight result. It is a dry run: nothing was sent and the workspace was not touched."""
    from ripple.preflight import ATTENTION, SAFE
    st.markdown("#### Preflight: is this file safe to run?")
    (st.success if pf.verdict == SAFE else st.warning if pf.verdict == ATTENTION else st.error)(
        f"**{pf.verdict}**" + ("" if pf.verdict == SAFE else f" · {len(pf.of_level('error'))} problem(s), {len(pf.of_level('warn'))} to check"))
    st.caption("A dry run on a scratch ledger: nothing is sent, and your workspace is not touched.")
    if pf.decisions:
        c = st.columns(5)
        stat(c[0], pf.decisions, "decisions")
        stat(c[1], pf.approved, "approved")
        stat(c[2], pf.drafts, "draft / not approved")
        stat(c[3], pf.reversals, "reversals")
        stat(c[4], pf.confidential, "confidential")
        st.markdown(f"**Order:** {pf.order_mode}")
        if pf.processing_order:
            st.caption(" → ".join(pf.processing_order[:40]) + (" → …" if len(pf.processing_order) > 40 else ""))
    if pf.exports:
        e = pf.exports
        (st.success if e["ok"] else st.error)(
            f"Exports can be produced: decision_outputs.csv ({e['rows']} rows) and decision_details.csv ({e['detail_rows']} rows)." if e["ok"]
            else f"The scored exports cannot be produced: {e['error']}")
    for f in pf.of_level("error"):
        st.error(f"{f.message}")
    for f in pf.of_level("warn"):
        st.warning(f.message + (f" ({', '.join(f.decisions[:8])})" if f.decisions and f.code not in ("REJECTED",) else ""))
    infos = pf.of_level("info")
    if infos:
        with st.expander("Notes"):
            for f in infos:
                st.markdown(f"- {f.message}")
    if pf.reversal_rows:
        with st.expander(f"Reversals ({len(pf.reversal_rows)}) and where their targets stand", expanded=any(r["level"] == "warn" for r in pf.reversal_rows)):
            st.dataframe(pd.DataFrame(pf.reversal_rows).drop(columns=["level"]), hide_index=True, width="stretch")
    if pf.decision_rows:
        with st.expander(f"What each decision would do ({len(pf.decision_rows)})"):
            st.dataframe(pd.DataFrame(pf.decision_rows), hide_index=True, width="stretch", height=260)
    if pf.assumptions:
        with st.expander("Readings we run with, and how many decisions in THIS file depend on each", expanded=pf.verdict != SAFE):
            st.caption("Where the rules leave room we chose a reading. See docs/analysis/ambiguity-register.md. The default behaviour is unchanged by this check.")
            st.dataframe(pd.DataFrame([{"id": a["id"], "reading": a["reading"], "decisions affected": f"{a['affects']} of {a['of']}", "meaning": a["what"]}
                                       for a in pf.assumptions]), hide_index=True, width="stretch")


def render_readings_in_force() -> None:
    from ripple.preflight import assumptions_in_force
    st.dataframe(pd.DataFrame(assumptions_in_force()), hide_index=True, width="stretch")


# ------------------------------------------------------------------ reversal: the plan before, the log after
def render_reversal_plan(plan: list[dict]):
    """Per person: did they receive the original, where is their task, and what will a reversal do?"""
    if not plan:
        st.caption("Nothing to reverse yet.")
        return
    st.dataframe(pd.DataFrame([{"person": f"{role(r['person'])} ({r['person']})", "received the original?": r["received_original"], "their task": r["task_status"],
                                "detail level": TIER_BADGE.get(r["tier"], (r["tier"],))[0] if r["tier"] != "-" else "-", "what the reversal does": r["on_reversal"]} for r in plan]),
                 hide_index=True, width="stretch")
    st.caption("Only people who received the original are contacted. Someone who never received it is never told.")


def reversal_log(sy: RippleSystem, did: str) -> list[dict]:
    """What a reversal actually did, person by person (read from the ledger)."""
    import json
    ds = get_ds()
    row = sy.engine._row(did)
    if row is None:
        return []
    target = Decision(**json.loads(row["payload"]))
    rev_ids = {p["decision"].decision_id for p in sy.proposals() if p["decision"].reverses_id == did and p["state"] == "approved"}
    led = sy.engine.ledger()
    original = {a["recipient_id"]: a for a in led if a["decision_id"] == did and a["kind"] == "act"}
    notices = {a["recipient_id"]: a for a in led if a["decision_id"] in rev_ids}
    owners = sorted({ds.work_items[r.work_id].owner_id for r in propagate(ds, target.root_work_id).reached})
    out = []
    for e in owners:
        n = notices.get(e)
        out.append({"person": f"{role(e)} ({e})", "received the original?": "yes" if e in original else "no",
                    "what they got on reversal": ("a new UNDO task" if n and n["kind"] == "review" else "a short notice" if n else "nothing"),
                    "status": STATUS_ICON.get(n["status"], n["status"]) if n else "-"})
    return out
