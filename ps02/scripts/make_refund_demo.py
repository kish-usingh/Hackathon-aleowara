"""Build data/PS02_refund_demo.xlsx: the OFFICIAL workbook plus two extra dependency links, for the boss/refund demo.

Why: in the official data no single decision reaches both Finance and Support. A refund decision realistically should (Finance sets the
rule and the money, Support tells customers, Sales and Legal follow). We add two links in program P001 and change nothing else:
    W006 Support training  requires  W007 Budget
    W005 Sales enablement  requires  W007 Budget
The official file is never modified. Do not use this file for benchmark scoring.
"""
from pathlib import Path

import openpyxl

root = Path(__file__).resolve().parent.parent
wb = openpyxl.load_workbook(root / "data" / "PS02_Ripple_Effect.xlsx")
ws = wb["Dependencies"]
for dep, pre in (("W006", "W007"), ("W005", "W007")):
    ws.append([dep, pre, "requires"])
out = root / "data" / "PS02_refund_demo.xlsx"
wb.save(out)
print("wrote", out)
