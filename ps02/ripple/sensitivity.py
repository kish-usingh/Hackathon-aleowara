"""Quantify how alternative readings of ambiguous rules affect the 60 practice decisions."""
from __future__ import annotations

from dataclasses import dataclass

from .intake import Engine
from .model import Dataset, order_decisions


@dataclass
class ReadingSensitivity:
    code: str
    reading: str
    default_rule: str
    diff_work_set: int
    diff_recipient_set: int
    diff_either: int
    total_decisions: int
    example_ids: list[str]


READINGS = (
    ("a", "Work-item set contains only Open items", "R2/R3: closed items are in affected work set; only owner notification is skipped", {"open_work_only": True}, False),
    ("b", "Decision maker is excluded from recipients", "R3 literal: decider is notified if they own an open affected item", {"exclude_decider": True}, False),
    ("c", "Decision maker's manager is added to recipients", "R3 literal: only owners of open affected items are notified", {"add_decider_manager": True}, False),
    ("d", "Reversal of a draft returns the referenced decision's scope", "R1+R5: a draft never created actions, so reversing it withdraws nothing (empty sets)", {"reverse_draft_returns_scope": True}, False),
    ("e", "Timestamp order instead of file order", "Sequential file order ('test sequentially')", {}, True),
)


def analyze_sensitivity(ds: Dataset) -> list[ReadingSensitivity]:
    baseline_outs = {o.decision_id: o for o in Engine(ds).run_sequence(ds.decisions)}
    total = len(ds.decisions)
    results: list[ReadingSensitivity] = []

    for code, label, default_desc, eng_kwargs, by_time in READINGS:
        decisions = order_decisions(ds.decisions, by_time=by_time)
        alt_outs = {o.decision_id: o for o in Engine(ds, **eng_kwargs).run_sequence(decisions)}
        diff_w = 0
        diff_r = 0
        diff_any = 0
        examples: list[str] = []
        for d in ds.decisions:
            did = d.decision_id
            b = baseline_outs[did]
            a = alt_outs[did]
            w_changed = set(b.work_ids) != set(a.work_ids)
            r_changed = set(b.recipient_ids) != set(a.recipient_ids)
            if w_changed:
                diff_w += 1
            if r_changed:
                diff_r += 1
            if w_changed or r_changed:
                diff_any += 1
                if len(examples) < 5:
                    examples.append(did)
        results.append(
            ReadingSensitivity(
                code=code,
                reading=label,
                default_rule=default_desc,
                diff_work_set=diff_w,
                diff_recipient_set=diff_r,
                diff_either=diff_any,
                total_decisions=total,
                example_ids=examples,
            )
        )
    return results


def format_sensitivity_markdown(rows: list[ReadingSensitivity]) -> str:
    lines = [
        "| # | Alternative reading | Our default reading | Work-item set differs | Recipient set differs | Any set differs | Example decisions |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        ex = ", ".join(r.example_ids) if r.example_ids else "none"
        lines.append(
            f"| ({r.code}) | {r.reading} | {r.default_rule} | {r.diff_work_set} / {r.total_decisions} | "
            f"{r.diff_recipient_set} / {r.total_decisions} | {r.diff_either} / {r.total_decisions} | {ex} |"
        )
    return "\n".join(lines)
