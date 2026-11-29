"""Build data/PS02_refund_policy_demo.xlsx: the OFFICIAL workbook plus one hand-designed program (P013 "Refund policy change").

Why: the demo only makes sense if the map is realistic. Too simple and the ripple shows two teams and looks boring; too tangled and nothing makes sense.
Every link below was checked on paper with one question: "if the refund window changes, does THIS team really have to do something, and does it
have to wait for THAT team first?". The reasoning is written out in docs/analysis/refund-policy-map.md.

The official rows are copied unchanged. Do not use this file for benchmark scoring.
"""
from pathlib import Path

import openpyxl

root = Path(__file__).resolve().parent.parent
wb = openpyxl.load_workbook(root / "data" / "PS02_Ripple_Effect.xlsx")
team_of = {r[0]: r[1] for r in wb["Employees"].iter_rows(min_row=2, values_only=True)}

# work_id, deliverable, owner, status, due date, visibility
ITEMS = [
    ("W121", "Refund policy", "E019", "Open", "2026-12-01", "Confidential"),  # Finance Manager: the decision is about this
    ("W122", "Customer terms", "E023", "Open", "2026-12-03", "Internal"),  # Legal
    ("W123", "Refund provision", "E020", "Open", "2026-12-04", "Confidential"),  # Finance
    ("W124", "Refund rule in checkout", "E005", "Open", "2026-12-05", "Internal"),  # Engineering
    ("W125", "Fraud rule review", "E029", "Open", "2026-12-06", "Internal"),  # Security
    ("W126", "Help articles", "E017", "Open", "2026-12-08", "Internal"),  # Support
    ("W127", "Support macros", "E018", "Open", "2026-12-09", "Internal"),  # Support (a second person, so two people in one team get different messages)
    ("W128", "Website policy page", "E008", "Open", "2026-12-08", "Internal"),  # Design = the website team
    ("W129", "Returns handling", "E026", "Open", "2026-12-10", "Internal"),  # Operations
    ("W130", "FAQ and campaign copy", "E012", "Open", "2026-12-12", "Internal"),  # Marketing
    ("W131", "Sales collateral", "E014", "Open", "2026-12-12", "Internal"),  # Sales
    ("W132", "Restocking plan", "E027", "Closed", "2026-11-20", "Internal"),  # Operations, ALREADY CLOSED: its owner is never told, so a reversal never touches them
    ("W133", "Quarterly forecast", "E021", "Open", "2026-12-15", "Confidential"),  # Finance
]

# (prerequisite, dependent): the dependent cannot be finished until the prerequisite is. Impact flows left to right.
LINKS = [
    ("W121", "W122"), ("W121", "W123"), ("W121", "W124"),  # ring 1: the people the policy touches directly
    ("W124", "W125"), ("W122", "W126"), ("W124", "W127"), ("W126", "W127"),  # ring 2 (W127 is reachable two ways: the shortest path wins)
    ("W122", "W128"), ("W124", "W129"), ("W123", "W133"),
    ("W128", "W130"), ("W128", "W131"), ("W129", "W132"),  # ring 3: distant teams, FYI by default
]

ws_items, ws_deps = wb["Work_Items"], wb["Dependencies"]
for wid, what, owner, status, due, vis in ITEMS:
    ws_items.append([wid, "P013", what, owner, team_of[owner], status, due, vis])
for pre, dep in LINKS:
    ws_deps.append([dep, pre, "requires"])
out = root / "data" / "PS02_refund_policy_demo.xlsx"
wb.save(out)
print(f"wrote {out}: +{len(ITEMS)} work items, +{len(LINKS)} dependencies")
