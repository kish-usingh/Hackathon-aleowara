"""Tiered messages: every person gets a different message, and the private fields are removed BEFORE any writer sees the data."""
from dataclasses import replace

import pytest

from ripple import tiers
from ripple.system import ApprovalError, RippleSystem
from ripple.tiers import TIERS, default_tier, filter_for_tier, find_leaks, fmt_date, private_terms

BRIEF = {"what_changed": "Refund window is now 14 days", "start_date": "2026-12-01", "reason": "Saves 12 lakh a year and cuts refund abuse",
         "full_context_ids": ["E006"]}
FULL = {"what_changed": "Refund window is now 14 days", "start_date": "2026-12-01", "reason": "Saves 12 lakh a year", "decision_text": "Reduce refund window to 14 days.",
        "actions": ["Update the help articles"]}


def decision(mk, **kw):
    return replace(mk(decision_id="D1", root_work_id="W001", decision_type="Scope change", decision_text="Reduce refund window to 14 days.", decider_id="E003", **kw), status="draft")


# ---------------------------------------------------------------- the filter (the rule, exactly as specified)
def test_filter_keeps_exactly_what_each_tier_may_see():
    assert filter_for_tier(FULL, "full") == FULL
    assert set(filter_for_tier(FULL, "need_to_act")) == {"what_changed", "start_date", "actions"}
    assert set(filter_for_tier(FULL, "fyi")) == {"what_changed", "start_date"}
    assert "reason" not in filter_for_tier(FULL, "need_to_act") and "decision_text" not in filter_for_tier(FULL, "fyi")


@pytest.mark.parametrize("weird", ["", "FULL", "boss", None, "admin"])
def test_an_unknown_tier_gets_the_least_context(weird):
    assert set(filter_for_tier(FULL, weird)) == {"what_changed", "start_date"}  # fail closed


def test_distance_decides_the_default_tier():
    assert [default_tier(r) for r in (0, 1, 2, 3, 5)] == ["need_to_act", "need_to_act", "need_to_act", "fyi", "fyi"]


def test_dates_read_like_a_person_would_write_them():
    assert fmt_date("2026-12-01") == "1 December" and fmt_date("2026-02-14") == "14 February" and fmt_date("soon") == "soon" and fmt_date("") == ""


# ---------------------------------------------------------------- one different message per person
def test_every_person_gets_a_different_message_at_their_own_tier(ds, mk):
    s = RippleSystem(ds)
    d = s.build_drafts(decision(mk), BRIEF)
    assert {r: m["tier"] for r, m in d.items()} == {"E003": "need_to_act", "E006": "full", "E012": "need_to_act", "E014": "need_to_act",
                                                   "E017": "need_to_act", "E026": "fyi", "E029": "need_to_act"}
    assert len({m["body"] for m in d.values()}) == len(d)  # nobody gets the same text as anybody else
    full, act, fyi = d["E006"], d["E012"], d["E026"]
    assert "Saves 12 lakh" in full["body"] and "Why (shared with full-context people only)" in full["body"]
    assert "Saves 12 lakh" not in act["body"] and "Why" not in act["body"] and "Your task" in act["body"] and "Starts: 1 December" in act["body"]
    assert fyi["body"] == "Refund window is now 14 days from 1 December." and "Your task" not in fyi["body"] and fyi["title"].startswith("FYI")
    assert "Decision as recorded" in full["body"] and "Decision as recorded" not in act["body"]  # the typed sentence is private too


def test_tier_overrides_chosen_by_the_author_win_over_distance(ds, mk):
    s = RippleSystem(ds)
    d = s.build_drafts(decision(mk), {**BRIEF, "tiers": {"E026": "need_to_act", "E012": "fyi"}, "full_context_ids": []})
    assert d["E026"]["tier"] == "need_to_act" and d["E012"]["tier"] == "fyi" and "E006" in d and d["E006"]["tier"] == "need_to_act"


def test_the_writer_only_ever_receives_the_filtered_data(ds, mk, monkeypatch):
    """The point of the design: spy on what the message writer is handed. A lower tier never contains the reason or the typed decision text."""
    seen = []
    real = tiers.write_message

    def spy(person, safe, tier):
        seen.append((tier, dict(safe), dict(person)))
        return real(person, safe, tier)
    monkeypatch.setattr(tiers, "write_message", spy)
    RippleSystem(ds).build_drafts(decision(mk), BRIEF)
    assert {t for t, _, _ in seen} == {"full", "need_to_act", "fyi"}
    for tier, safe, person in seen:
        allowed = {"full": {"what_changed", "start_date", "reason", "decision_text", "actions"}, "need_to_act": {"what_changed", "start_date", "actions"}, "fyi": {"what_changed", "start_date"}}[tier]
        assert set(safe) <= allowed
        if tier != "full":
            blob = " ".join(map(str, safe.values())) + " " + " ".join(map(str, person.values()))
            assert "Saves 12 lakh" not in blob and "cuts refund abuse" not in blob


def test_task_wording_is_derived_from_the_public_line_not_the_private_one(ds, mk):
    """If the private reason mentioned '30 days', the department task must still say 14 days, because tasks are written from the public line only."""
    s = RippleSystem(ds)
    d = s.build_drafts(decision(mk), {**BRIEF, "reason": "Competitors allow 30 days but abuse costs us 5 percent"})
    assert "14 days" in d["E017"]["body"] and "30 days" not in d["E017"]["body"] and "5 percent" not in d["E017"]["body"]


# ---------------------------------------------------------------- clearance (R4) is the outer gate
def test_an_uncleared_person_on_a_confidential_decision_is_redacted_whatever_their_tier(ds, mk):
    s = RippleSystem(ds)
    conf = replace(mk(decision_id="C1", root_work_id="W080", decision_type="Suspend", visibility="Confidential", decision_text="SECRET-PLAN-77", decider_id="E030"), status="draft")
    d = s.build_drafts(conf, {"what_changed": "Security review paused", "start_date": "2026-12-01", "reason": "Because of SECRET-PLAN-77 details", "full_context_ids": ["E012"]})
    assert d["E012"]["tier"] == "full" and d["E012"]["redacted"] and "SECRET-PLAN-77" not in d["E012"]["body"] and "Because of" not in d["E012"]["body"]  # marked full, still redacted
    assert not d["E030"]["redacted"]  # the cleared person follows their tier


# ---------------------------------------------------------------- editing cannot smuggle a secret into a lower tier
def test_validation_rejects_private_text_in_a_lower_tier_message(ds, mk):
    s = RippleSystem(ds)
    dec = decision(mk)
    d = s.build_drafts(dec, BRIEF)
    d["E012"]["body"] += "\nBy the way it saves 12 lakh a year"  # the private reason is "Saves 12 lakh a year and cuts refund abuse"; paste the whole thing
    s._validate_drafts(dec, BRIEF, d)  # a paraphrase is not detected: the check is an exact-text guard, not a mind reader
    d["E012"]["body"] += "\nSaves 12 lakh a year and cuts refund abuse"
    with pytest.raises(ApprovalError, match="E012.*private text"):
        s._validate_drafts(dec, BRIEF, d)
    d["E012"]["tier"] = "full"  # the same text is fine once that person has full context
    s._validate_drafts(dec, BRIEF, d)


def test_private_terms_and_leak_helpers():
    assert private_terms({"what_changed": "A.", "reason": "Because money"}, "Typed sentence here") == ["Because money", "Typed sentence here"]
    assert private_terms({"what_changed": "Refund window is 14 days", "reason": ""}, "Refund window is 14 days.") == []  # the public line is not private
    assert find_leaks("we SAVE 12 lakh", ["save 12 lakh"]) == ["save 12 lakh"] and find_leaks("nothing", ["x" * 5]) == []
