"""Per-decision output artifact the jury can diff against its key."""
from __future__ import annotations

import csv
import json
from pathlib import Path

from .intake import Outcome

COLUMNS = ["decision_id", "outcome", "work_item_ids", "recipient_ids"]


def rows(outcomes: list[Outcome]) -> list[dict]:
    return [{"decision_id": o.decision_id, "outcome": o.outcome,
             "work_item_ids": ";".join(o.work_ids), "recipient_ids": ";".join(o.recipient_ids)}
            for o in outcomes]


def write_csv(outcomes: list[Outcome], path: str | Path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows(outcomes))
    return p


def write_json(outcomes: list[Outcome], path: str | Path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    data = [{"decision_id": o.decision_id, "outcome": o.outcome, "work_item_ids": o.work_ids,
             "recipient_ids": o.recipient_ids, "note": o.note} for o in outcomes]
    p.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return p


DETAIL_COLUMNS = [
    "decision_id",
    "outcome",
    "work_id",
    "deliverable",
    "department",
    "owner_id",
    "work_status",
    "ring",
    "impact",
    "owner_emailed",
    "version_sent",
    "notified_count",
    "total_employees",
    "fewer_than_broadcast_pct",
    "notification_efficiency",
]


def notification_efficiency(notified_count: int, total_employees: int, outcome: str = "applied") -> dict:
    """Compute per-decision notification efficiency vs a company-wide broadcast."""
    total = max(total_employees, 1)
    n = max(notified_count, 0)
    fewer_pct = round((total - n) / total * 100.0, 1)
    if outcome == "draft_logged":
        label = f"0 of {total_employees}, nothing sent"
    elif n == 0:
        label = f"notified 0 of {total_employees} (100.0% fewer people than a company-wide broadcast; nothing sent)"
    else:
        label = f"notified {n} of {total_employees} ({fewer_pct:.1f}% fewer people than a company-wide broadcast)"
    return {
        "notified_count": n,
        "total_employees": total_employees,
        "spared_count": total_employees - n,
        "fewer_than_broadcast_pct": fewer_pct,
        "label": label,
    }


def aggregate_efficiency(outcomes: list[Outcome], total_employees: int) -> dict:
    """Aggregate notification efficiency across a run (mean and max notified, plus broadcast reduction)."""
    per = [notification_efficiency(len(o.recipient_ids), total_employees, o.outcome) for o in outcomes]
    counts = [p["notified_count"] for p in per]
    active = [p["notified_count"] for o, p in zip(outcomes, per) if o.outcome in ("applied", "reversal_applied")]
    total = max(total_employees, 1)
    mean_all = sum(counts) / len(counts) if counts else 0.0
    max_all = max(counts) if counts else 0
    mean_active = sum(active) / len(active) if active else 0.0
    mean_fewer_pct = round((total - mean_all) / total * 100.0, 1) if counts else 100.0
    mean_active_fewer_pct = round((total - mean_active) / total * 100.0, 1) if active else 100.0
    return {
        "decisions": len(outcomes),
        "active_decisions": len(active),
        "total_employees": total_employees,
        "mean_notified": round(mean_all, 2),
        "max_notified": max_all,
        "mean_active_notified": round(mean_active, 2),
        "mean_fewer_than_broadcast_pct": mean_fewer_pct,
        "mean_active_fewer_than_broadcast_pct": mean_active_fewer_pct,
    }


def impact_label(hop: int) -> str:
    """The book's diagram: the decision, DIRECT impact (the next step), INDIRECT impact (further downstream)."""
    return "decision's own work" if hop == 0 else "direct" if hop == 1 else "indirect"


def detail_rows(ds, eng, outcomes: list[Outcome]) -> list[dict]:
    """One row per affected work item: how far it is from the decision, whether its owner was emailed, and which version they got."""
    from .propagate import propagate
    out = []
    total_emp = len(ds.employees)
    for o in outcomes:
        if not o.work_ids:
            continue
        eff = notification_efficiency(len(o.recipient_ids), total_emp, o.outcome)
        hops = {r.work_id: r.hop for r in propagate(ds, o.work_ids[0]).reached}  # the first affected item is always the root
        sent = {a["recipient_id"]: a for a in eng.ledger() if a["decision_id"] == o.decision_id}
        for wid in o.work_ids:
            w = ds.work_items[wid]
            emailed = w.is_open and w.owner_id in o.recipient_ids
            a = sent.get(w.owner_id) if emailed else None
            out.append({"decision_id": o.decision_id, "outcome": o.outcome, "work_id": wid, "deliverable": w.deliverable, "department": w.team,
                        "owner_id": w.owner_id, "work_status": w.status, "ring": hops[wid], "impact": impact_label(hops[wid]),
                        "owner_emailed": "yes" if emailed else ("no (work already closed)" if not w.is_open else "no"),
                        "version_sent": ("redacted" if a["redacted"] else "full") if a else "",
                        "notified_count": eff["notified_count"],
                        "total_employees": eff["total_employees"],
                        "fewer_than_broadcast_pct": eff["fewer_than_broadcast_pct"],
                        "notification_efficiency": eff["label"]})
    return out


def write_detail_csv(rows_: list[dict], path: str | Path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=DETAIL_COLUMNS)
        w.writeheader()
        w.writerows(rows_)
    return p
