"""Read a plain-English decision ("Reduce refund window to 14 days.") and propose a structured decision.

Built-in language rules by default (offline, deterministic, explainable). With an LLM attached it can also read the sentence,
but matching the sentence to real work items stays rule-based so the suggestion can always be explained.
The result is a SUGGESTION: a person confirms it before anything is sent for approval.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from .model import Dataset
from .propagate import propagate

TYPE_RULES = [
    ("Cancel", r"\b(cancel|stop|abandon|drop|scrap|terminate|shut ?down)\b"),
    ("Suspend", r"\b(suspend|pause|freeze|hold|halt)\b"),
    ("Reschedule", r"\b(postpone|delay|reschedule|push back|push|defer|move|bring forward|extend)\b"),
    ("Budget revision", r"\b(budget|funding|spend|cost|cut|fund)\b"),
    ("Scope change", r"\b(reduce|increase|change|update|revise|raise|lower|shorten|lengthen|cap|limit|add|remove|require|introduce)\b"),
]

# topic -> (keyword regex, departments that usually care, deliverables that usually carry it)
TOPICS = {
    "refund": (r"refund|chargeback|money.?back|return window|credit note", ["Finance", "Support", "Legal", "Sales", "Marketing"], ["Contract", "Budget", "Support training"]),
    "pricing": (r"pric(e|es|ing)|discount|\bfees?\b|tariff|subscription", ["Finance", "Sales", "Marketing", "Legal", "Product"], ["Budget", "Sales enablement", "Contract"]),
    "budget": (r"budget|funding|spend|headcount|forecast", ["Finance", "Operations", "Legal"], ["Budget", "Contract"]),
    "launch": (r"launch|release|go.?live|\bship\b|campaign|rollout", ["Marketing", "Sales", "Support", "Engineering", "Product"], ["Launch assets", "Delivery", "Sales enablement"]),
    "security": (r"security|breach|vulnerab|audit|compliance|penetration|incident|gdpr|privacy", ["Security", "Engineering", "Legal", "Operations"], ["Security review"]),
    "contract": (r"contract|legal|\bterms\b|policy|agreement|\bsla\b", ["Legal", "Finance", "Operations"], ["Contract"]),
    "support": (r"support|ticket|help.?desk|customer service|training", ["Support", "Sales", "Marketing"], ["Support training"]),
    "quality": (r"\bbugs?\b|defect|quality|testing|\bqa\b|regression", ["Engineering", "Product"], ["QA", "Build"]),
}

CONFIDENTIAL_WORDS = r"confidential|secret|private|layoff|redundanc|acquisition|merger|salary|lawsuit|investigation|restricted|\bnda\b|do not share|don't share|embargo"
DETAIL = re.compile(r"(\d+(?:\.\d+)?)\s*(%|percent|working days|days?|weeks?|months?|hours?)", re.I)
TYPES = [t for t, _ in TYPE_RULES]


@dataclass
class Candidate:
    work_id: str
    score: float
    teams: list[str]
    reason: str

    def label(self, ds: Dataset) -> str:
        w = ds.work_items[self.work_id]
        return f"{self.work_id} · {w.deliverable} (program {w.program_id}) → reaches {', '.join(self.teams)}"


@dataclass
class Understanding:
    text: str
    decision_type: str
    type_reason: str
    topic: str | None
    topic_teams: list[str]
    detail: str | None
    visibility: str
    visibility_reason: str
    candidates: list[Candidate] = field(default_factory=list)
    confidence: str = "low"
    engine: str = "built-in language rules (offline)"

    @property
    def summary(self) -> str:
        bits = [self.decision_type]
        if self.topic:
            bits.append(f"about {self.topic}")
        if self.detail:
            bits.append(f"({self.detail})")
        return " ".join(bits)


def extract_detail(text: str) -> str | None:
    m = DETAIL.search(text or "")
    return f"{m.group(1)} {m.group(2).lower()}" if m else None


def detect_topic(text: str) -> str | None:
    best, best_n = None, 0
    for name, (rx, _, _) in TOPICS.items():
        n = len(re.findall(rx, text, re.I))
        if n > best_n:
            best, best_n = name, n
    return best


def _type(text: str) -> tuple[str, str]:
    for t, rx in TYPE_RULES:
        m = re.search(rx, text, re.I)
        if m:
            return t, f"the word “{m.group(0).lower()}”"
    return "Scope change", "no clear verb, so the safest general type"


def _visibility(text: str) -> tuple[str, str]:
    m = re.search(CONFIDENTIAL_WORDS, text, re.I)
    if m:
        return "Confidential", f"the word “{m.group(0).lower()}” suggests it is sensitive"
    return "Internal", "nothing in the text looks sensitive"


def _candidates(ds: Dataset, text: str, topic: str | None) -> list[Candidate]:
    desired = set(TOPICS[topic][1]) if topic else set()
    preferred = TOPICS[topic][2] if topic else []
    mentioned_teams = {t for t in {e.team for e in ds.employees.values()} if re.search(rf"\b{re.escape(t.lower())}\b", text.lower())}
    mentioned_items = {d for d in {w.deliverable for w in ds.work_items.values()} if re.search(rf"\b{re.escape(d.lower())}\b", text.lower())}
    prog = re.search(r"\bprogram\s*0*(\d+)\b|\bP0*(\d+)\b", text, re.I)
    prog_id = f"P{int(prog.group(1) or prog.group(2)):03d}" if prog else None
    out = []
    for wid, w in ds.work_items.items():
        teams = sorted({ds.work_items[x].team for x in propagate(ds, wid).work_ids if ds.work_items[x].is_open})
        if not teams:
            continue
        overlap = len(desired & set(teams))
        score = 10 * overlap + 6 * len(mentioned_teams & set(teams)) + (8 if w.deliverable in mentioned_items else 0)
        if w.deliverable in preferred:
            score += 4 - min(preferred.index(w.deliverable), 3)
        if prog_id and w.program_id == prog_id:
            score += 8
        score -= 0.5 * len(set(teams) - desired) if desired else 0
        if score <= 0:
            continue
        why = []
        if overlap:
            why.append(f"reaches {overlap} team(s) usually involved in {topic}: {', '.join(sorted(desired & set(teams)))}")
        if mentioned_teams & set(teams):
            why.append(f"reaches the team(s) you named: {', '.join(sorted(mentioned_teams & set(teams)))}")
        if w.deliverable in mentioned_items:
            why.append(f"you mentioned “{w.deliverable}”")
        if prog_id and w.program_id == prog_id:
            why.append(f"it is in {prog_id}, as you said")
        out.append(Candidate(wid, score, teams, "; ".join(why) or "weak match"))
    out.sort(key=lambda c: (-c.score, c.work_id))
    seen, top = set(), []
    for c in out:  # diversify: one candidate per distinct ripple shape first
        key = (tuple(c.teams), ds.work_items[c.work_id].deliverable)
        if key in seen:
            continue
        seen.add(key)
        top.append(c)
        if len(top) == 5:
            break
    return top


def understand(ds: Dataset, text: str, llm=None) -> Understanding:
    text = (text or "").strip()
    dtype, treason = _type(text)
    topic = detect_topic(text)
    vis, vreason = _visibility(text)
    engine = "built-in language rules (offline)"
    if llm is not None:
        try:
            raw = llm.complete(
                "Read this business decision and answer with ONLY a JSON object with keys "
                '"type" (one of ' + ", ".join(TYPES) + '), "topic" (one of ' + ", ".join(TOPICS) + ' or null), '
                '"visibility" (Internal or Confidential). Decision: ' + json.dumps(text))
            data = json.loads(raw[raw.index("{"): raw.rindex("}") + 1])
            if data.get("type") in TYPES:
                dtype, treason = data["type"], "read by the language model"
            if data.get("topic") in TOPICS:
                topic = data["topic"]
            if data.get("visibility") in ("Internal", "Confidential"):
                vis, vreason = data["visibility"], "read by the language model"
            engine = "LLM reads the sentence; rules match it to real work (offline fallback ready)"
        except Exception:  # any LLM problem falls back to the rules silently, never blocks the user
            engine = "built-in language rules (LLM unavailable, used rules)"
    cands = _candidates(ds, text, topic)
    desired = set(TOPICS[topic][1]) if topic else set()
    overlap = len(desired & set(cands[0].teams)) if cands else 0
    conf = "high" if topic and overlap >= 2 else "medium" if cands and (topic or overlap) else "low"
    return Understanding(text, dtype, treason, topic, TOPICS[topic][1] if topic else [], extract_detail(text), vis, vreason, cands, conf, engine)
