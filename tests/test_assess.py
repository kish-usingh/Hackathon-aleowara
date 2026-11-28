"""Labels, harm classes, savings and ledger on hand-built instance and case tables."""
import pandas as pd
import pytest

from ps03 import assess
from ps03.schema import CASE_COLS, INSTANCE_COLS, LABEL_COLS, PATH_SEP, Domain, Finding

CD_STD = ["Intake", "Requirements", "Design", "Build", "QA", "Client approval", "Release", "Handover"]
CD_ALT = ["Intake", "Requirements", "Expedited design and build", "QA", "Client approval", "Release", "Handover"]
CD = Domain(
    name="Client delivery", standard_route=CD_STD, alternative_route=CD_ALT,
    mandatory_controls={"QA"}, alternative_only={"Expedited design and build"}, final_activity="Handover",
)

IT_STD = ["Report", "Triage", "Assign", "Diagnose", "Mitigate", "Validate", "Resolve", "Postmortem"]
IT_ALT = ["Report", "Triage", "Known issue fast track", "Validate", "Resolve", "Postmortem"]
IT = Domain(
    name="IT incident", standard_route=IT_STD, alternative_route=IT_ALT,
    mandatory_controls={"Validate"}, alternative_only={"Known issue fast track"}, final_activity="Postmortem",
)

OPENED = pd.Timestamp("2026-08-01 09:00")


def build(case_id, path, waits=None, status="Completed", auth="Standard", proc=10, **extra):
    """Instance rows and one case row for a path string; waits default to 10 min each."""
    acts = path.split(PATH_SEP)
    waits = waits or [10] * len(acts)
    procs = proc if isinstance(proc, list) else [proc] * len(acts)
    rows, t = [], OPENED
    for i, (act, w, p) in enumerate(zip(acts, waits, procs), start=1):
        start = t + pd.Timedelta(minutes=w)
        t = start + pd.Timedelta(minutes=p)
        rows.append({
            "case_id": case_id, "step_instance": i, "activity": act, "start": start, "complete": t,
            "wait_min": w, "proc_min": p, "actor_id": "A001", "department": "Ops",
            "start_event_id": f"{case_id}-{i:02d}-S", "complete_event_id": f"{case_id}-{i:02d}-E", "flags": [],
        })
    inst = pd.DataFrame(rows, columns=INSTANCE_COLS)
    longest = inst.loc[inst["wait_min"].idxmax()]
    case = {
        "case_id": case_id, "path": path, "elapsed_minutes": int((t - OPENED).total_seconds() // 60),
        "longest_wait_activity": longest["activity"], "longest_wait_minutes": int(longest["wait_min"]),
        "n_steps": len(acts), "opened_at": OPENED, "status": status, "route_authorization": auth,
        "priority": pd.NA, "complexity": pd.NA, "flags": [],
    }
    return inst, case | extra


def tables(*built):
    inst = pd.concat([b[0] for b in built], ignore_index=True)
    cases = pd.DataFrame([b[1] for b in built])
    cols = CASE_COLS + [c for c in cases.columns if c not in CASE_COLS]
    return inst, cases[cols]


def label(*built, domain=CD):
    inst, cases = tables(*built)
    out, findings = assess.label_cases(cases, inst, domain)
    return out.set_index("case_id"), findings


def p(*acts):
    return PATH_SEP.join(acts)


STD = p(*CD_STD)
ALT = p(*CD_ALT)
NO_QA = p("Intake", "Requirements", "Design", "Build", "Client approval", "Release", "Handover")

# One row per label: (label, path, waits, status, auth, harm class, evidence event id)
LABEL_CASES = [
    ("standard", STD, None, "Completed", "Standard", "conforming", "X-08-E"),
    ("authorized_alternative", ALT, None, "Completed", "Approved", "beneficial", "X-03-S"),
    ("unauthorized_alternative", ALT, None, "Completed", "Standard", "harmful", "X-03-S"),
    ("repeat_step: Client approval",
     p("Intake", "Requirements", "Design", "Build", "QA", "Client approval", "Client approval", "Release", "Handover"),
     None, "Completed", "Standard", "investigate", "X-07-S"),
    ("rework: Design",
     p("Intake", "Requirements", "Design", "Build", "Design", "Build", "QA", "Client approval", "Release", "Handover"),
     None, "Completed", "Standard", "investigate", "X-05-S"),
    ("missing_control", NO_QA, None, "Completed", "Standard", "harmful", "X-05-S"),
    ("control_pending", p("Intake", "Requirements", "Design"), None, "In progress", "Standard", "not_assessed",
     "X-03-E"),
    ("queue_delay", STD, [10, 10, 10, 700, 10, 10, 10, 10], "Completed", "Standard", "inefficiency", "X-04-S"),
    ("incomplete", p("Intake", "Requirements", "Design"), None, "In progress", "Standard", "not_assessed", "X-03-S"),
    ("other_deviation", p("Intake", "Requirements", "Build", "QA", "Client approval", "Release", "Handover"),
     None, "Completed", "Standard", "investigate", "X-01-S"),
]


@pytest.mark.parametrize("lbl,path,waits,status,auth,harm,eid", LABEL_CASES, ids=[r[0] for r in LABEL_CASES])
def test_each_label_fires_on_minimal_case(lbl, path, waits, status, auth, harm, eid):
    out, findings = label(build("X", path, waits, status, auth))
    row = out.loc["X"]
    assert lbl in row["labels"]
    assert row["harm_class"] == harm
    assert eid in row["evidence_event_ids"]
    f = next(f for f in findings if f.id == f"label:{lbl}")
    assert f.n_cases == 1 and eid in f.event_ids and f.label == "evidence"
    assert list(out.columns[-3:]) == LABEL_COLS


def test_combined_fires_for_missing_qa_plus_repeat():
    path = p("Intake", "Requirements", "Design", "Build", "Client approval", "Client approval", "Release", "Handover")
    row = label(build("X", path))[0].loc["X"]
    assert {"missing_control", "repeat_step: Client approval", "combined"} <= set(row["labels"])
    assert row["harm_class"] == "harmful"


@pytest.mark.parametrize("path", [
    NO_QA,
    # One Design > Build loop: two rework labels, one deviation type.
    p("Intake", "Requirements", "Design", "Build", "Design", "Build", "QA", "Client approval", "Release", "Handover"),
])
def test_single_deviation_type_is_not_combined(path):
    assert "combined" not in label(build("X", path))[0].loc["X"]["labels"]


def test_in_progress_missing_control_is_pending_never_harmful():
    # In progress, no QA, and an unauthorized alternative step: still not harmful (P4).
    path = p("Intake", "Requirements", "Expedited design and build")
    row = label(build("X", path, status="In progress", auth="Standard"))[0].loc["X"]
    assert "control_pending" in row["labels"] and "missing_control" not in row["labels"]
    assert "other_deviation" not in row["labels"]
    assert row["harm_class"] != "harmful"


def test_same_alternative_path_harmful_unless_approved():
    out, _ = label(build("A", ALT, auth="Approved"), build("U", ALT, auth="Standard"))
    assert out.loc["A", "harm_class"] == "beneficial" and out.loc["A", "labels"] == ["authorized_alternative"]
    assert out.loc["U", "harm_class"] == "harmful" and "unauthorized_alternative" in out.loc["U", "labels"]


@pytest.mark.parametrize("wait,delayed", [(480, False), (481, True)])
def test_queue_delay_threshold_is_strictly_greater(wait, delayed):
    row = label(build("X", STD, [10, 10, wait, 10, 10, 10, 10, 10]))[0].loc["X"]
    assert ("queue_delay" in row["labels"]) is delayed


def test_it_incident_names_work():
    repeat = p("Report", "Triage", "Assign", "Assign", "Diagnose", "Mitigate", "Validate", "Resolve", "Postmortem")
    no_validate = p("Report", "Triage", "Known issue fast track", "Resolve", "Postmortem")
    out, _ = label(build("S", p(*IT_STD)), build("R", repeat), build("F", p(*IT_ALT), auth="Approved"),
                   build("N", no_validate, auth="Approved"), domain=IT)
    assert out.loc["S", "labels"] == ["standard"]
    assert "repeat_step: Assign" in out.loc["R", "labels"]
    assert out.loc["F", "labels"] == ["authorized_alternative"]
    assert {"authorized_alternative", "missing_control"} <= set(out.loc["N", "labels"])
    assert "N-04-S" in out.loc["N", "evidence_event_ids"]  # Resolve ran where Validate should be


def _savings_example():
    std_waits = [10] * 8
    repeat = p("Intake", "Requirements", "Design", "Build", "QA", "Client approval", "Client approval", "Release",
               "Handover")
    built = [
        # Repeat: the extra Client approval waits 30 and takes 15 -> 45 min.
        build("R", repeat, [10] * 6 + [30, 10, 10], proc=[10] * 6 + [15, 10, 10], complexity="Low"),
        # Queue delay at Build: 600 vs a Build median of 10 -> 590 min excess.
        build("Q", STD, [10, 10, 10, 600, 10, 10, 10, 10], complexity="Low"),
        build("S1", STD, std_waits, complexity="High"),
        build("S2", STD, std_waits, complexity="High"),
    ] + [build(f"A{i}", ALT, complexity="High", auth="Approved") for i in range(5)]
    inst, cases = tables(*built)
    cases.loc[cases["case_id"].isin(["S1", "S2"]), "elapsed_minutes"] = 1000
    cases.loc[cases["case_id"].str.startswith("A"), "elapsed_minutes"] = 600
    labeled, _ = assess.label_cases(cases, inst, CD)
    return assess.savings(labeled, inst, CD)


def test_savings_numbers_on_hand_example():
    table, findings = _savings_example()
    t = table.set_index("issue")
    assert t.loc["repeat_step: Client approval", "minutes"] == 45
    assert t.loc["queue_delay", "minutes"] == 590
    assert t.loc["fast_path", "minutes"] == 800  # (1000 - 600) x 2 eligible standard High cases
    assert t.loc["fast_path", "label"] == "assumption"
    assert list(table["issue"]) == ["fast_path", "queue_delay", "repeat_step: Client approval"]
    assert list(table["rank"]) == [1, 2, 3]
    obs = next(f for f in findings if f.id == "fast_path:observed:High")
    assert obs.metric == 400 and obs.n_cases == 7 and obs.label == "evidence"
    assert "Q-04-S" in next(f for f in findings if f.id == "savings:queue_delay").event_ids
    for f in findings:
        assert not any(w in f.claim.lower() for w in ("because", "caused", "due to", "leads to"))


def test_no_projection_below_min_group():
    built = [build("S1", STD, complexity="High")] + [
        build(f"A{i}", ALT, complexity="High", auth="Approved") for i in range(4)]
    inst, cases = tables(*built)
    labeled, _ = assess.label_cases(cases, inst, CD)
    table, findings = assess.savings(labeled, inst, CD)
    assert "fast_path" not in set(table["issue"])
    assert not any(f.label == "assumption" for f in findings)


def test_every_assumption_has_caveat():
    _, findings = _savings_example()
    assumptions = [f for f in findings if f.label == "assumption"]
    assert assumptions
    assert all("authorization criteria are not in the data" in f.caveat for f in assumptions)


def test_ledger_orders_evidence_first_then_n_cases():
    def f(fid, n, lbl):
        return Finding(id=fid, part=2, claim=fid, metric=None, n_cases=n, event_ids=[], label=lbl,
                       caveat="c" if lbl == "assumption" else "")
    df = assess.ledger([f("a1", 99, "assumption"), f("e1", 3, "evidence")], [f("e2", 7, "evidence")])
    assert list(df["id"]) == ["e2", "e1", "a1"]
    assert list(df.columns) == ["id", "part", "claim", "metric", "n_cases", "event_ids", "label", "caveat",
                                "data_needed"]
