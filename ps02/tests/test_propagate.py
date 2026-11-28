import pytest

from ripple.model import Dataset, Employee, WorkItem
from ripple.propagate import propagate, recipients_of


def test_root_included_and_transitive(ds):
    # hand-checked in the Dependencies sheet: W002 -> W003, W006, W010 (and onwards)
    imp = propagate(ds, "W002")
    ids = imp.work_ids
    assert ids[0] == "W002" and imp.reached[0].hop == 0
    assert {"W003", "W006", "W010"} <= set(ids)
    assert len(ids) == len(set(ids)) == 7  # matches independent oracle (B001)


def test_paths_are_valid_edges(ds):
    for r in propagate(ds, "W001").reached:
        for a, b in zip(r.path, r.path[1:]):
            assert b in ds.successors[a]
        assert r.hop == len(r.path) - 1


def test_closed_work_traversed_but_owner_not_notified(ds):
    # W048 (open, E023) -> W049 (CLOSED). Hand-checked: both are affected, only E023 notified.
    imp = propagate(ds, "W048")
    assert imp.work_ids == ["W048", "W049"]
    assert ds.work_items["W049"].status == "Closed"
    assert list(recipients_of(ds, imp)) == ["E023"]


def test_recipients_are_distinct_owners_of_open_items(ds):
    imp = propagate(ds, "W002")
    groups = recipients_of(ds, imp)
    assert list(groups) == sorted(groups)
    for owner, items in groups.items():
        assert all(ds.work_items[i.work_id].owner_id == owner and ds.work_items[i.work_id].is_open for i in items)


def test_unknown_root_raises(ds):
    with pytest.raises(KeyError):
        propagate(ds, "W999")


def test_cycle_terminates():
    emp = {"E1": Employee("E1", "T", "R", None, "Internal")}
    wi = {k: WorkItem(k, "P", k, "E1", "T", "Open", None, "Internal") for k in "ABC"}
    cyc = Dataset(emp, wi, {"A": ["B"], "B": ["C"], "C": ["A"]}, [])
    assert propagate(cyc, "A").work_ids == ["A", "B", "C"]


def test_diamond_visits_once_via_shortest_path():
    emp = {"E1": Employee("E1", "T", "R", None, "Internal")}
    wi = {k: WorkItem(k, "P", k, "E1", "T", "Open", None, "Internal") for k in "ABCD"}
    d = Dataset(emp, wi, {"A": ["B", "C"], "B": ["D"], "C": ["D"]}, [])
    imp = propagate(d, "A")
    assert imp.work_ids.count("D") == 1
    assert [r.hop for r in imp.reached if r.work_id == "D"] == [2]


def test_deterministic(ds):
    assert propagate(ds, "W001") == propagate(ds, "W001")
