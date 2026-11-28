"""How much would each alternative reading of an ambiguous rule change on the practice decisions? Read-only: it changes nothing.

Run:  python scripts/ambiguity_analysis.py            (writes nothing; prints a table)
      python scripts/ambiguity_analysis.py > results/ambiguity_analysis.txt
"""
import statistics
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ripple.intake import Engine  # noqa: E402
from ripple.model import load_dataset, order_decisions  # noqa: E402
from ripple.propagate import propagate, recipients_of  # noqa: E402

ds = load_dataset()
D = ds.decisions
byid = ds.decisions_by_id


def target(d):
    return byid.get(d.reverses_id) if d.reverses_id else None


rows = []
for d in D:
    if not d.is_approved:
        continue
    t = target(d) if d.is_reversal else d
    if t is None or not t.is_approved:
        continue
    imp = propagate(ds, t.root_work_id)
    rec = set(recipients_of(ds, imp))
    rows.append({"id": d.decision_id, "rev": d.is_reversal, "items": imp.work_ids, "rec": rec,
                 "closed": [w for w in imp.work_ids if not ds.work_items[w].is_open],
                 "root_closed": not ds.work_items[t.root_work_id].is_open, "decider": t.decider_id,
                 "manager": ds.employees[t.decider_id].manager_id, "conf": t.is_confidential})

N = len(rows)
print(f"PRACTICE SET: {len(D)} decisions = {N} approved with a scope ({sum(r['rev'] for r in rows)} of them reversals) + {sum(1 for d in D if not d.is_approved)} drafts")
print("An 'alternative reading' counts a decision as changed if its work-item set OR recipient set would differ from ours.\n")

readings = []


def add(code, name, ids, note=""):
    readings.append((code, name, sorted(ids), note))


add("A", "Work-item set contains only OPEN items (closed items traversed but not listed)", [r["id"] for r in rows if r["closed"]])
add("B", "Decision maker is excluded from the recipients", [r["id"] for r in rows if r["decider"] in r["rec"]],
    f"the decision maker owns an open affected item in {sum(1 for r in rows if r['decider'] in r['rec'])} of {N} decisions")
add("C", "The decision maker's manager is added to the recipients", [r["id"] for r in rows if r["manager"] and r["manager"] not in r["rec"]])
add("D", "Closed ROOT: root owner IS notified even though the item is closed", [r["id"] for r in rows if r["root_closed"]])
revs = [d for d in D if d.is_reversal]
add("E", "A reversal whose target is a draft or unknown returns the target's scope (we return empty)",
    [d.decision_id for d in revs if target(d) is None or not target(d).is_approved], "no such reversal in the practice set; the unseen set may have one")
by_time = order_decisions(D, True)
add("F", "Decisions processed in timestamp order instead of file order",
    [] if [d.decision_id for d in D] == [d.decision_id for d in by_time] else ["(order differs)"], "file order and timestamp order are identical here")
pos = {d.decision_id: i for i, d in enumerate(D)}
add("G", "A reversal appears BEFORE its target in the file", [d.decision_id for d in revs if pos[d.reverses_id] > pos[d.decision_id]])

print(f"{'':2}{'reading':84} {'changed':>9}")
for code, name, ids, note in readings:
    print(f"{code:2}{name:84} {len(ids):>4} / {N}" + (f"   ({note})" if note else ""))
print()
for code, name, ids, note in readings:
    if 0 < len(ids) <= 30:
        print(f"{code}: {', '.join(ids)}")

print("\nOTHER FACTS ABOUT THE DATA THAT SHAPE THE QUESTIONS")
roots = Counter(d.root_work_id for d in D if d.is_approved and not d.is_reversal)
print("- work items that several approved decisions point at:", {k: v for k, v in roots.items() if v > 1})
conf_internal_author = [d.decision_id for d in D if d.is_confidential and ds.employees[d.decider_id].clearance == "Internal"]
print("- confidential decisions authored by Internal-clearance people:", conf_internal_author or "none")
cnt = 0
for r in rows:
    if not r["conf"] and any(ds.work_items[w].visibility != "Internal" for w in r["items"]):
        cnt += 1
print(f"- Internal decisions whose chain includes a Confidential-visibility WORK ITEM (rule R4 mentions decisions only): {cnt} of {N}")
eng = Engine(ds)
eng.run_sequence(D)
red = [a for a in eng.ledger() if a["redacted"]]
print(f"- redacted messages produced: {len(red)} to {len({a['recipient_id'] for a in red})} people; confidential approved decisions: {sum(1 for d in D if d.is_confidential and d.is_approved)}")
print(f"- recipients per approved decision: mean {statistics.mean(len(r['rec']) for r in rows):.1f}, max {max(len(r['rec']) for r in rows)}; "
      f"people left alone: mean {100 * statistics.mean(1 - len(r['rec']) / len(ds.employees) for r in rows):.0f}%")
