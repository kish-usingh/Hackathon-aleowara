"""Build the hand-check answer key for Client delivery (tests/key_client_delivery.csv).

Deliberately independent of ps03: reads the workbook with openpyxl and uses plain loops, so a
bug in the engine cannot leak into the key. Rules (Policies P1, P2):
  - path: activities of each (case_id, step_instance) instance ordered by Start time
  - elapsed_minutes: last Complete minus opened_at
  - wait: Start minus previous instance's Complete; first step waits from opened_at
  - longest wait: largest wait, ties go to the earliest instance
"""
from __future__ import annotations

import csv
import sys
from datetime import datetime
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
WORKBOOK = ROOT / "INNOVEDAM_2026_Participant_Pack" / "PS03_1_Client_Delivery.xlsx"
OUT = ROOT / "tests" / "key_client_delivery.csv"
QUEUE_DELAY_MIN = 480
PER_PATTERN = 2


def parse_ts(value) -> datetime:
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value).strip())


def minutes(a: datetime, b: datetime) -> int:
    return int((b - a).total_seconds() // 60)


def read_sheet(wb, name):
    rows = list(wb[name].iter_rows(values_only=True))
    header = [str(h) for h in rows[0]]
    return [dict(zip(header, r)) for r in rows[1:] if any(v is not None for v in r)]


def compute(events, cases):
    opened = {c["case_id"]: parse_ts(c["opened_at"]) for c in cases}
    status = {c["case_id"]: c["status"] for c in cases}
    auth = {c["case_id"]: c["route_authorization"] for c in cases}

    inst = {}  # (case_id, step_instance) -> {activity, start, complete}
    for e in events:
        key = (e["case_id"], int(e["step_instance"]))
        rec = inst.setdefault(key, {"activity": e["activity"], "start": None, "complete": None})
        if e["lifecycle"] == "Start":
            rec["start"] = parse_ts(e["timestamp"])
        elif e["lifecycle"] == "Complete":
            rec["complete"] = parse_ts(e["timestamp"])

    by_case = {}
    for (cid, step), rec in inst.items():
        by_case.setdefault(cid, []).append((rec["start"], step, rec))

    out = {}
    for cid, items in by_case.items():
        items.sort(key=lambda t: (t[0], t[1]))
        acts = [rec["activity"] for _, _, rec in items]
        prev = opened[cid]
        best_act, best_wait = None, None
        for start, _, rec in items:
            w = minutes(prev, start)
            if best_wait is None or w > best_wait:  # strict: ties keep the earliest
                best_act, best_wait = rec["activity"], w
            prev = rec["complete"]
        last_complete = max(rec["complete"] for _, _, rec in items if rec["complete"] is not None)
        out[cid] = {
            "case_id": cid,
            "acts": acts,
            "path": " > ".join(acts),
            "elapsed_minutes": minutes(opened[cid], last_complete),
            "longest_wait_activity": best_act,
            "longest_wait_minutes": best_wait,
            "status": status[cid],
            "auth": auth[cid],
        }
    return out


def has_repeat_approval(acts):
    return any(a == b == "Client approval" for a, b in zip(acts, acts[1:]))


def has_rework(acts):
    return any(acts[i:i + 3] == ["Design", "Build", "Design"] for i in range(len(acts)))


def patterns(c):
    acts = c["acts"]
    p = set()
    missing_qa = "QA" not in acts and c["status"] == "Completed"
    if missing_qa:
        p.add("missing control")
    if has_repeat_approval(acts):
        p.add("repeat approval")
    if has_rework(acts):
        p.add("rework")
    if "Expedited design and build" in acts and c["auth"] == "Approved":
        p.add("approved fast path")
    if c["longest_wait_minutes"] > QUEUE_DELAY_MIN:
        p.add("queue delay")
    if c["status"] == "In progress":
        p.add("incomplete")
    return p


def main() -> int:
    wb = load_workbook(WORKBOOK, read_only=True, data_only=True)
    events = read_sheet(wb, "Event_Log")
    cases = read_sheet(wb, "Cases")
    sop = [r for r in read_sheet(wb, "SOP") if r["route"] == "Standard"]
    standard = [r["activity"] for r in sorted(sop, key=lambda r: r["sequence"])]

    computed = compute(events, cases)
    pools = {k: [] for k in ["standard", "repeat approval", "missing control", "rework",
                             "approved fast path", "queue delay", "incomplete", "combined"]}
    for cid in sorted(computed):
        c = computed[cid]
        p = patterns(c)
        if c["acts"] == standard and not p:
            pools["standard"].append(cid)
        elif len(p) == 1:
            pools[next(iter(p))].append(cid)
        elif "missing control" in p and "repeat approval" in p and len(p) == 2:
            pools["combined"].append(cid)
    if len(pools["combined"]) < PER_PATTERN:  # fall back to any two-pattern case
        for cid in sorted(computed):
            if len(patterns(computed[cid])) >= 2 and cid not in pools["combined"]:
                pools["combined"].append(cid)

    rows = []
    for name, ids in pools.items():
        if len(ids) < PER_PATTERN:
            print(f"pattern {name!r}: only {len(ids)} clean cases", file=sys.stderr)
        for cid in ids[:PER_PATTERN]:
            c = computed[cid]
            rows.append({"case_id": cid, "pattern": name, "path": c["path"],
                         "elapsed_minutes": c["elapsed_minutes"],
                         "longest_wait_activity": c["longest_wait_activity"],
                         "longest_wait_minutes": c["longest_wait_minutes"]})

    with OUT.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    for name, ids in pools.items():
        print(f"{name:20s} {len(ids):3d} candidates -> {ids[:PER_PATTERN]}")
    print(f"wrote {len(rows)} rows to {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
