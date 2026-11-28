"""Owner: P3 (agent-assess). Labels, harm classes, savings and the evidence ledger.

Policies implemented literally: P3 (alternative valid only when route_authorization = Approved),
P4 (incomplete cases are never completed violations), P5 (repeat and rework are "investigate").
No activity name appears here; everything comes from the Domain.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, fields

import pandas as pd

from ps03.schema import HARM_ORDER, LABEL_COLS, PATH_SEP, Domain, Finding

# Base labels (repeat_step and rework carry ": <activity>").
STANDARD = "standard"
AUTHORIZED_ALT = "authorized_alternative"
UNAUTHORIZED_ALT = "unauthorized_alternative"
REPEAT = "repeat_step"
REWORK = "rework"
MISSING_CONTROL = "missing_control"
CONTROL_PENDING = "control_pending"
QUEUE_DELAY = "queue_delay"
INCOMPLETE = "incomplete"
OTHER = "other_deviation"
COMBINED = "combined"

HARM = {
    STANDARD: "conforming",
    AUTHORIZED_ALT: "beneficial",
    UNAUTHORIZED_ALT: "harmful",
    REPEAT: "investigate",
    REWORK: "investigate",
    MISSING_CONTROL: "harmful",
    CONTROL_PENDING: "not_assessed",
    QUEUE_DELAY: "inefficiency",
    INCOMPLETE: "not_assessed",
    OTHER: "investigate",
}
# Labels that count towards "combined". control_pending and incomplete are not assessed (P4).
DEVIATIONS = {UNAUTHORIZED_ALT, REPEAT, REWORK, MISSING_CONTROL, QUEUE_DELAY, OTHER}

# Problem-statement parts (book p.11 functional minimums, in order).
PART_CONFORMANCE = 2
PART_BOTTLENECK = 3
PART_OPTIMIZATION = 5

MIN_GROUP = 5           # authorized cases needed in a complexity group before projecting
MAX_FINDING_IDS = 10
PROJECTION_CAVEAT = "authorization criteria are not in the data; assumes no capacity change"


def base_label(label: str) -> str:
    """'repeat_step: Assign' -> 'repeat_step'."""
    return label.split(":", 1)[0].strip()


def _norm(value) -> str:
    return "" if pd.isna(value) else str(value).strip().lower()


def _is_completed(status) -> bool:
    return _norm(status) == "completed"


def _is_in_progress(status) -> bool:
    return _norm(status) == "in progress"


def _is_approved(auth) -> bool:
    return _norm(auth) == "approved"


def _split_path(path) -> list[str]:
    if not isinstance(path, str) or not path:
        return []
    return path.split(PATH_SEP)


def _eid(value) -> str | None:
    return None if pd.isna(value) else str(value)


def _ordered_instances(inst: pd.DataFrame) -> dict[str, list[dict]]:
    """case_id -> instance rows in path order (start time, then step_instance)."""
    if inst is None or inst.empty:
        return {}
    df = inst.sort_values(["case_id", "start", "step_instance"], na_position="last", kind="stable")
    return {cid: g.to_dict("records") for cid, g in df.groupby("case_id", sort=False)}


def _align(path: list[str], rows: list[dict]) -> list[dict | None]:
    """Instance row for each path position: the k-th occurrence of A maps to the k-th instance of A."""
    by_act: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_act[r["activity"]].append(r)
    seen: dict[str, int] = defaultdict(int)
    out: list[dict | None] = []
    for act in path:
        k = seen[act]
        seen[act] += 1
        out.append(by_act[act][k] if k < len(by_act[act]) else None)
    return out


def _control_evidence(control: str, aligned: list[dict | None], path: list[str], domain: Domain) -> list[str]:
    """Absence has no event; cite the first step that ran where the control should have been."""
    after: set[str] = set()
    for route in (domain.standard_route, domain.alternative_route):
        if control in route:
            after |= set(route[route.index(control) + 1:])
    for act, row in zip(path, aligned):
        if act in after and row is not None and _eid(row["start_event_id"]):
            return [_eid(row["start_event_id"])]
    for row in reversed(aligned):
        if row is not None:
            eid = _eid(row["complete_event_id"]) or _eid(row["start_event_id"])
            if eid:
                return [eid]
    return []


def _label_one(case: dict, rows: list[dict], domain: Domain) -> tuple[list[str], dict[str, list[str]]]:
    """Labels for one case and the event ids behind each label."""
    path = _split_path(case["path"])
    aligned = _align(path, rows)
    status = case["status"]
    completed, in_progress = _is_completed(status), _is_in_progress(status)
    ev: dict[str, list[str]] = {}

    def add(label: str, ids) -> None:
        bucket = ev.setdefault(label, [])
        for i in ids:
            if i and i not in bucket:
                bucket.append(i)

    def start_id(i: int) -> list[str]:
        row = aligned[i]
        return [_eid(row["start_event_id"])] if row is not None else []

    if path == list(domain.standard_route):
        last = next((r for r in reversed(aligned) if r is not None), None)
        add(STANDARD, [_eid(last["complete_event_id"])] if last is not None else [])

    alt_pos = [i for i, a in enumerate(path) if a in domain.alternative_only]
    if alt_pos:
        label = AUTHORIZED_ALT if _is_approved(case["route_authorization"]) else UNAUTHORIZED_ALT
        add(label, [e for i in alt_pos for e in start_id(i)])

    for i in range(1, len(path)):
        act = path[i]
        if act == path[i - 1]:
            add(f"{REPEAT}: {act}", start_id(i))
        elif act in path[: i - 1]:
            add(f"{REWORK}: {act}", start_id(i))

    present = set(path)
    for control in sorted(domain.mandatory_controls):
        if control in present:
            continue
        if completed:
            add(MISSING_CONTROL, _control_evidence(control, aligned, path, domain))
        elif in_progress:
            add(CONTROL_PENDING, _control_evidence(control, aligned, path, domain))

    for i, row in enumerate(aligned):
        if row is not None and pd.notna(row["wait_min"]) and row["wait_min"] > domain.queue_delay_min:
            add(QUEUE_DELAY, start_id(i))

    if in_progress:
        last = next((r for r in reversed(aligned) if r is not None), None)
        add(INCOMPLETE, [_eid(last["start_event_id"])] if last is not None else [])

    on_route = path in (list(domain.standard_route), list(domain.alternative_route))
    if completed and not on_route and not any(base_label(lbl) in DEVIATIONS for lbl in ev):
        add(OTHER, [e for i in range(len(path)) for e in start_id(i)][:1])

    # Distinct deviation types: one Design > Build loop gives two rework labels but is one deviation.
    if len({base_label(lbl) for lbl in ev} & DEVIATIONS) >= 2:
        add(COMBINED, [])
    return list(ev), ev


def _harm(labels: list[str], status) -> str:
    classes = [HARM[base_label(lbl)] for lbl in labels if base_label(lbl) in HARM]
    if _is_in_progress(status):  # P4: an incomplete case is never a completed violation
        classes = [c for c in classes if c != "harmful"] + ["not_assessed"]
    if not classes:
        return "not_assessed"
    return min(classes, key=HARM_ORDER.index)


_CLAIMS = {
    STANDARD: "{n} cases follow the standard route exactly",
    AUTHORIZED_ALT: "{n} cases use an alternative-only step with route_authorization = Approved (P3: valid)",
    UNAUTHORIZED_ALT: "{n} cases use an alternative-only step without route_authorization = Approved (P3: not valid)",
    REPEAT: "{n} cases run {act} twice in a row (P5: investigate)",
    REWORK: "{n} cases return to {act} after a different step (P5: investigate)",
    MISSING_CONTROL: "{n} completed cases have no mandatory control ({controls})",
    CONTROL_PENDING: "{n} in-progress cases have not reached the mandatory control ({controls}) yet (P4: not assessed)",
    QUEUE_DELAY: "{n} cases wait more than {thr} minutes before a step",
    INCOMPLETE: "{n} cases are still in progress (P4: not assessed)",
    OTHER: "{n} completed cases match neither SOP route and carry no other deviation label",
    COMBINED: "{n} cases carry two or more deviation labels",
}


def label_cases(case_df: pd.DataFrame, inst: pd.DataFrame, domain: Domain) -> tuple[pd.DataFrame, list[Finding]]:
    """Return case_df plus schema.LABEL_COLS, and one evidence Finding per label."""
    by_case = _ordered_instances(inst)
    labels_col, harm_col, ids_col = [], [], []
    per_label: dict[str, list[tuple[str, list[str]]]] = defaultdict(list)
    for case in case_df.to_dict("records"):
        labels, ev = _label_one(case, by_case.get(case["case_id"], []), domain)
        labels_col.append(labels)
        harm_col.append(_harm(labels, case["status"]))
        ids_col.append(list(dict.fromkeys(e for lbl in labels for e in ev[lbl])))
        for lbl in labels:
            per_label[lbl].append((case["case_id"], ev[lbl]))

    out = case_df.copy()
    out[LABEL_COLS[0]] = labels_col
    out[LABEL_COLS[1]] = harm_col
    out[LABEL_COLS[2]] = ids_col

    total = max(len(case_df), 1)
    controls = ", ".join(sorted(domain.mandatory_controls))
    findings = []
    for lbl, hits in per_label.items():
        base = base_label(lbl)
        act = lbl.split(":", 1)[1].strip() if ":" in lbl else ""
        ids = list(dict.fromkeys(e for _, eids in hits for e in eids))[:MAX_FINDING_IDS]
        n = len(hits)
        part = PART_BOTTLENECK if base in (REPEAT, REWORK, QUEUE_DELAY) else PART_CONFORMANCE
        findings.append(Finding(
            id=f"label:{lbl}", part=part,
            claim=_CLAIMS[base].format(n=n, act=act, controls=controls, thr=domain.queue_delay_min)
            + f"; harm class {HARM.get(base, 'see member labels')}",
            metric=round(100 * n / total, 1), n_cases=n, event_ids=ids, label="evidence",
        ))
    return out, findings


def _issue_rows(labeled: pd.DataFrame, inst: pd.DataFrame, domain: Domain) -> list[dict]:
    """Minutes lost per issue label, with the instance event ids behind them."""
    by_case = _ordered_instances(inst)
    med_wait = inst.groupby("activity")["wait_min"].median() if not inst.empty else pd.Series(dtype=float)
    acc: dict[str, dict] = {}
    for case in labeled.to_dict("records"):
        path = _split_path(case["path"])
        aligned = _align(path, by_case.get(case["case_id"], []))
        labels = set(case["labels"])
        for i, row in enumerate(aligned):
            if row is None:
                continue
            act = path[i]
            hits = []
            if i > 0 and act == path[i - 1] and f"{REPEAT}: {act}" in labels:
                hits.append((f"{REPEAT}: {act}", (row["wait_min"] or 0) + (row["proc_min"] or 0)))
            elif i > 1 and act != path[i - 1] and act in path[: i - 1] and f"{REWORK}: {act}" in labels:
                hits.append((f"{REWORK}: {act}", (row["wait_min"] or 0) + (row["proc_min"] or 0)))
            if QUEUE_DELAY in labels and pd.notna(row["wait_min"]) and row["wait_min"] > domain.queue_delay_min:
                hits.append((QUEUE_DELAY, max(row["wait_min"] - med_wait.get(act, 0), 0)))
            for issue, minutes in hits:
                a = acc.setdefault(issue, {"cases": set(), "n_instances": 0, "minutes": 0.0, "ids": []})
                a["cases"].add(case["case_id"])
                a["n_instances"] += 1
                a["minutes"] += float(minutes)
                if _eid(row["start_event_id"]):
                    a["ids"].append(_eid(row["start_event_id"]))
    return [
        {"issue": k, "issue_type": base_label(k), "n_cases": len(v["cases"]), "n_instances": v["n_instances"],
         "minutes": v["minutes"], "ids": v["ids"]}
        for k, v in acc.items()
    ]


def _fast_path(labeled: pd.DataFrame) -> tuple[list[Finding], list[dict]]:
    """Observed fast-path difference per complexity group, and the projection (assumption)."""
    done = labeled[[_is_completed(s) for s in labeled["status"]]]
    has = lambda lbl: [lbl in labels for labels in done["labels"]]  # noqa: E731
    std, alt = done[has(STANDARD)], done[has(AUTHORIZED_ALT)]
    by_cx = "complexity" in labeled.columns
    groups = sorted(set(alt["complexity"].dropna())) if by_cx else ["all"]

    findings, rows = [], []
    proj_total, eligible_total, proj_ids, used = 0.0, 0, [], []
    for g in groups:
        s = std[std["complexity"] == g] if by_cx else std
        a = alt[alt["complexity"] == g] if by_cx else alt
        if s.empty or a.empty:
            continue
        diff = float(s["elapsed_minutes"].median() - a["elapsed_minutes"].median())
        scope = f"complexity {g}" if by_cx else "all completed cases"
        ids = [i for eids in a["evidence_event_ids"] for i in eids][:MAX_FINDING_IDS]
        findings.append(Finding(
            id=f"fast_path:observed:{g}", part=PART_OPTIMIZATION,
            claim=(f"{scope}: median elapsed is {a['elapsed_minutes'].median():.0f} min for {len(a)} "
                   f"authorized alternative cases vs {s['elapsed_minutes'].median():.0f} min for {len(s)} "
                   f"standard cases (difference {diff:.0f} min)"),
            metric=diff, n_cases=len(a) + len(s), event_ids=ids, label="evidence",
        ))
        if len(a) >= MIN_GROUP and diff > 0:
            proj_total += diff * len(s)
            eligible_total += len(s)
            proj_ids += ids
            used.append(f"{g}: {len(s)} x {diff:.0f}")

    if eligible_total:
        f = Finding(
            id="fast_path:projected", part=PART_OPTIMIZATION,
            claim=(f"If the {eligible_total} eligible standard cases had the observed median difference, "
                   f"about {proj_total:.0f} minutes in total would be recovered ({'; '.join(used)})"),
            metric=proj_total, n_cases=eligible_total, event_ids=proj_ids[:MAX_FINDING_IDS],
            label="assumption", caveat=PROJECTION_CAVEAT,
            data_needed="the criteria used to authorize the alternative route",
        )
        findings.append(f)
        rows.append({"issue": "fast_path", "issue_type": "fast_path", "n_cases": eligible_total,
                     "n_instances": 0, "minutes": proj_total, "label": "assumption", "finding_id": f.id})
    return findings, rows


SAVINGS_COLS = ["rank", "issue", "issue_type", "n_cases", "n_instances", "minutes", "minutes_per_case",
                "label", "finding_id"]


def savings(labeled: pd.DataFrame, inst: pd.DataFrame, domain: Domain) -> tuple[pd.DataFrame, list[Finding]]:
    """Minutes lost per issue type, fast-path comparison and projection, ranked by minutes recoverable."""
    findings, rows = [], []
    for r in _issue_rows(labeled, inst, domain):
        per_case = r["minutes"] / r["n_cases"]
        what = ("excess wait over the activity median" if r["issue_type"] == QUEUE_DELAY
                else "wait and processing of the extra instances")
        f = Finding(
            id=f"savings:{r['issue']}", part=PART_OPTIMIZATION,
            claim=(f"{r['issue']}: {what} totals {r['minutes']:.0f} min across {r['n_cases']} cases "
                   f"({per_case:.0f} min per affected case, {r['n_instances']} instances)"),
            metric=r["minutes"], n_cases=r["n_cases"], event_ids=r["ids"][:MAX_FINDING_IDS], label="evidence",
        )
        findings.append(f)
        rows.append({k: r[k] for k in ("issue", "issue_type", "n_cases", "n_instances", "minutes")}
                    | {"label": "evidence", "finding_id": f.id})

    fp_findings, fp_rows = _fast_path(labeled)
    findings += fp_findings
    rows += fp_rows

    table = pd.DataFrame(rows, columns=[c for c in SAVINGS_COLS if c not in ("rank", "minutes_per_case")])
    table["minutes_per_case"] = (table["minutes"] / table["n_cases"].where(table["n_cases"] > 0)).fillna(0.0)
    table = table.sort_values(["minutes", "issue"], ascending=[False, True], kind="stable").reset_index(drop=True)
    table.insert(0, "rank", range(1, len(table) + 1))
    return table[SAVINGS_COLS], findings


def ledger(*finding_lists: list[Finding]) -> pd.DataFrame:
    """All findings as one table, evidence first, then by n_cases descending."""
    cols = [f.name for f in fields(Finding)]
    rows = [asdict(f) for lst in finding_lists for f in lst]
    df = pd.DataFrame(rows, columns=cols)
    df["_order"] = (df["label"] != "evidence").astype(int)
    return (df.sort_values(["_order", "n_cases"], ascending=[True, False], kind="stable")
              .drop(columns="_order").reset_index(drop=True))
