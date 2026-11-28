"""The hand-designed refund-policy demo map: its shape is part of the demo, so its shape is tested."""
import openpyxl
import pytest

from ripple.checkdata import validate
from ripple.model import load_dataset
from ripple.propagate import propagate, recipients_of, rings
from ripple.system import RippleSystem
from ripple.understand import understand

DEMO = "data/PS02_refund_policy_demo.xlsx"
OFFICIAL = "data/PS02_Ripple_Effect.xlsx"


@pytest.fixture(scope="module")
def demo():
    return load_dataset(DEMO)


def test_the_map_is_valid_and_the_official_rows_are_untouched(demo):
    rep = validate(DEMO)
    assert rep.ok and rep.warnings == []
    off = openpyxl.load_workbook(OFFICIAL, read_only=True)
    new = openpyxl.load_workbook(DEMO, read_only=True)
    for sheet in ("Employees", "Work_Items", "Dependencies", "Decisions", "Rules"):
        a = list(off[sheet].iter_rows(values_only=True))
        b = list(new[sheet].iter_rows(values_only=True))
        assert b[: len(a)] == a  # every official row identical and in place
    assert len(demo.work_items) == 120 + 13 and demo.edge_count == 132 + 13
    assert load_dataset(OFFICIAL).edge_count == 132  # the official workbook itself was not edited


def test_the_ripple_has_the_designed_shape(demo):
    imp = propagate(demo, "W121")
    r = {k: sorted(v) for k, v in rings(imp).items()}
    assert r == {0: ["W121"], 1: ["W122", "W123", "W124"], 2: ["W125", "W126", "W127", "W128", "W129", "W133"], 3: ["W130", "W131", "W132"]}
    assert len({demo.work_items[w].team for w in imp.work_ids}) == 9  # nine teams: not boring, not a hairball
    assert next(x for x in imp.reached if x.work_id == "W127").hop == 2  # reachable two ways; the shortest wins


def test_only_the_right_people_are_told(demo):
    g = recipients_of(demo, propagate(demo, "W121"))
    assert sorted(g) == ["E005", "E008", "E012", "E014", "E017", "E018", "E019", "E020", "E021", "E023", "E026", "E029"]  # 12 of 30
    assert "E027" not in g and demo.work_items["W132"].status == "Closed"  # the closed item's owner is never told


def test_the_sentence_finds_the_right_starting_point(demo):
    u = understand(demo, "Reduce refund window to 14 days.")
    assert u.candidates[0].work_id == "W121" and u.confidence == "high" and u.topic == "refund"


def test_the_demo_gives_each_kind_of_person_a_different_message(demo):
    from dataclasses import replace
    from ripple.model import parse_decision
    s = RippleSystem(demo)
    d = parse_decision({"decision_id": "R1", "root_work_id": "W121", "decision_type": "Scope change", "status": "draft", "visibility": "Internal",
                        "decision_text": "Reduce refund window to 14 days.", "decider_id": "E001"})
    drafts = s.build_drafts(d, {"what_changed": "Refund window is now 14 days", "start_date": "2026-12-01", "reason": "Saves 12 lakh a year", "full_context_ids": ["E019"]})
    tiers = {r: m["tier"] for r, m in drafts.items()}
    assert tiers["E019"] == "full" and tiers["E012"] == "fyi" and tiers["E014"] == "fyi"  # head of Finance full; Marketing and Sales one line
    assert all(tiers[e] == "need_to_act" for e in ("E017", "E018", "E008", "E005", "E023", "E026"))  # Support, website, Engineering, Legal, Operations act
    assert drafts["E017"]["body"] != drafts["E018"]["body"]  # even two people in the same team differ
    assert "Saves 12 lakh" in drafts["E019"]["body"] and not any("Saves 12 lakh" in drafts[e]["body"] for e in drafts if e != "E019")
