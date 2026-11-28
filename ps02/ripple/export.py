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


DETAIL_COLUMNS = ["decision_id", "outcome", "work_id", "deliverable", "department", "owner_id", "work_status", "ring", "impact", "owner_emailed", "version_sent"]


def impact_label(hop: int) -> str:
    """The book's diagram: the decision, DIRECT impact (the next step), INDIRECT impact (further downstream)."""
    return "decision's own work" if hop == 0 else "direct" if hop == 1 else "indirect"


def detail_rows(ds, eng, outcomes: list[Outcome]) -> list[dict]:
    """One row per affected work item: how far it is from the decision, whether its owner was emailed, and which version they got."""
    from .propagate import propagate
    out = []
    for o in outcomes:
        if not o.work_ids:
            continue
        hops = {r.work_id: r.hop for r in propagate(ds, o.work_ids[0]).reached}  # the first affected item is always the root
        sent = {a["recipient_id"]: a for a in eng.ledger() if a["decision_id"] == o.decision_id}
        for wid in o.work_ids:
            w = ds.work_items[wid]
            emailed = w.is_open and w.owner_id in o.recipient_ids
            a = sent.get(w.owner_id) if emailed else None
            out.append({"decision_id": o.decision_id, "outcome": o.outcome, "work_id": wid, "deliverable": w.deliverable, "department": w.team,
                        "owner_id": w.owner_id, "work_status": w.status, "ring": hops[wid], "impact": impact_label(hops[wid]),
                        "owner_emailed": "yes" if emailed else ("no (work already closed)" if not w.is_open else "no"),
                        "version_sent": ("redacted" if a["redacted"] else "full") if a else ""})
    return out


def write_detail_csv(rows_: list[dict], path: str | Path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=DETAIL_COLUMNS)
        w.writeheader()
        w.writerows(rows_)
    return p
