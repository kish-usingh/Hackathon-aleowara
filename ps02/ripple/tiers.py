"""Tiered messages: every person gets only the context their role needs.

The private fields are removed FIRST (`filter_for_tier`). The message writer, rule-based or AI, is only ever handed the filtered data, so it cannot leak what it never saw.

  full         the decision maker, the approver, and anyone the author marks (for example the head of Finance): everything, including the reason and the numbers.
  need_to_act  people who must do something: what changed, the start date, and their steps. No reason, no numbers.
  fyi          people who only need to know: one line.

This sits INSIDE the clearance rule (R4): an Internal-clearance person on a confidential decision still gets the redacted message, whatever their tier.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from .model import now_iso

TIERS = ("full", "need_to_act", "fyi")
TIER_LABEL = {"full": "Full context", "need_to_act": "Need to act", "fyi": "FYI only"}
NEAR_RING = 2  # people within this many steps of the decision must act; further away is FYI by default


def filter_for_tier(decision: dict, tier: str) -> dict:
    """Return ONLY what a message writer may see for this tier. An unknown tier gets the least (fail closed)."""
    if tier == "full":
        return dict(decision)  # everything
    if tier == "need_to_act":
        return {k: decision[k] for k in ("what_changed", "start_date", "actions") if k in decision}
    return {k: decision[k] for k in ("what_changed", "start_date") if k in decision}


def default_tier(ring: int) -> str:
    return "need_to_act" if ring <= NEAR_RING else "fyi"


def fmt_date(iso: str | None) -> str:
    """'2026-12-01' -> '1 December'. Anything unreadable is shown as written."""
    if not iso:
        return ""
    try:
        d = date.fromisoformat(str(iso)[:10])
        return f"{d.day} {d.strftime('%B')}"
    except ValueError:
        return str(iso)


def default_start(days: int = 7) -> str:
    return (datetime.fromisoformat(now_iso()).date() + timedelta(days=days)).isoformat()


def write_message(person: dict, safe: dict, tier: str) -> tuple[str, str]:
    """Build (title, body) from SAFE data only. `person` carries the recipient's own work and headline; `safe` is the output of filter_for_tier."""
    what = (safe.get("what_changed") or "").strip().rstrip(".")
    start = fmt_date(safe.get("start_date"))
    when = f" from {start}" if start else ""
    if tier == "fyi" or tier not in ("full", "need_to_act"):
        line = f"{what}{when}." if what else "A decision was made that you should know about."
        return f"FYI: {what}" if what else "FYI", line
    lines = [f"What changed: {what}" if what else "A decision was made."]
    if start:
        lines.append(f"Starts: {start}")
    if person.get("work"):
        lines.append(f"Your work: {person['work']}")
    if tier == "full":
        if safe.get("reason"):
            lines.append(f"Why (shared with full-context people only): {safe['reason']}")
        if safe.get("decision_text") and safe["decision_text"].strip().rstrip(".") != what:
            lines.append(f"Decision as recorded: {safe['decision_text']}")
    steps = safe.get("actions") or []
    body = "\n".join(lines)
    if steps:
        body += "\n\nYour task:\n" + "\n".join(f"  {i}. {s}" for i, s in enumerate(steps, 1))
    return person.get("headline") or ("Action required" if tier == "need_to_act" else "Full context"), body


def private_terms(brief: dict, decision_text: str | None) -> list[str]:
    """Strings that must never appear in a message below Full tier: the private reason, and the decision text unless it IS the public line."""
    what = (brief.get("what_changed") or "").strip().rstrip(".").lower()
    terms = [brief.get("reason") or ""]
    if decision_text and decision_text.strip().rstrip(".").lower() != what:
        terms.append(decision_text)
    return [t.strip() for t in terms if t and len(t.strip()) >= 4]


def find_leaks(text: str, terms: list[str]) -> list[str]:
    low = (text or "").lower()
    return [t for t in terms if t.lower() in low]
