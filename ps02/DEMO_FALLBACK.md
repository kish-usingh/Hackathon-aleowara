# PS-02 Ripple: Live Demo Fallback Plan

If Streamlit cannot start (e.g., port conflict, browser issue, or display projection problem during the 8-minute defence), you can deliver the **entire 8-minute demo and live unseen test from the terminal and pre-generated artifacts** without losing a single mark.

## 1. Quick Fix First (10 seconds)
If `preflight` reported **port 8501 already in use**, either stop the existing Streamlit process or launch on another port:
```bash
cd ps02
python -m ripple preflight --port 8502
streamlit run app.py --server.port 8502
```

---

## 2. Full CLI + Evidence Walkthrough (if the browser UI is unavailable)

### Step A — Full Workflow Story (`propose -> approve -> email -> confirm -> acknowledge -> reverse`)
Run the end-to-end workflow demo command in the terminal:
```bash
cd ps02
python -m ripple demo --out results/workflow_demo
```
**What to show the jury:**
1. The terminal output prints the 4-step story on decision `B008` (a Confidential `Suspend` decision on work item `W080`), the 12 emails in exact send order, and the 8 runtime self-check invariants (`PASS`).
2. Open the saved transcript and real `.eml` files in `results/workflow_demo/`:
   - `results/workflow_demo/workflow_transcript.txt` — complete numbered log.
   - `results/workflow_demo/outbox/*.eml` — 12 standard RFC-5322 email files (can be opened in any text editor or Apple Mail).
   - Compare a cleared recipient's email (`E030`, Confidential clearance) with an uncleared recipient's redacted email (`E012`, Internal clearance) to prove Rule R4 redaction.

### Step B — Inspect Rings, Direct/Indirect Impact, and Redaction on Any Decision
```bash
python -m ripple show B008
python -m ripple show B009    # Draft decision -> no action, no notification (R1)
python -m ripple show B029    # Reaches closed work item W049 -> traversed, owner E027 not notified (R3)
```
And compare two employee inboxes side by side:
- `results/samples/inbox_E026_internal_clearance.txt` (redacted confidential decisions)
- `results/samples/inbox_E023_confidential_clearance.txt` (full details)

### Step C — Live Unseen Jury File (1-minute unseen test)
When the jury hands over their unseen decisions file (`jury.xlsx`, `jury.csv`, or `jury.json`):
```bash
# 1. Optional plain-language data check if they give a full workbook
python -m ripple check-data path/to/jury_file.xlsx

# 2. Run the unseen decisions sequentially in file order
python -m ripple run --decisions path/to/jury_file.csv --out results/jury_live

# 3. If the jury also provides an answer key file, compute precision/recall/F1 per decision
python -m ripple score --decisions path/to/jury_file.csv --key path/to/jury_key.csv
```
**Outputs ready to hand to the jury:**
- `results/jury_live/decision_outputs.csv` (`decision_id,outcome,work_item_ids,recipient_ids`)
- `results/jury_live/decision_details.csv` (ring, direct/indirect label, owner emailed, full vs redacted version, action status, notification efficiency)

### Step D — Pre-captured UI Screenshots (`results/screenshots/`)
Open `results/screenshots/` in Finder or Preview to walk through the 14 screens in story order:
- `c01` — Home empty workspace (three ways in)
- `c02` — New decision: plain-English sentence understood + concentric ripple circles
- `c03` — Pipeline board (`Awaiting approval`)
- `c04` — Home as the approver (`Approval needed`)
- `c05` — Decision page: affected work labelled direct / indirect, department tasks, messages
- `c06` & `c07` — Support's task vs Finance's distinct task from the same sentence
- `c08` — Boss's decision page: progress bar by department
- `c09` — Reversal: Support (had finished) gets `UNDO ...` with department-specific undo steps
- `c10` — Intake page: confidential decision typed in; both scored sets, direct/indirect, each recipient's version
- `c11` & `c12` — Internal viewer sees only a lock on the board and a restricted decision page
- `c13` — Mail log with confidential emails restricted for Internal clearance
- `c14` — Proof page: 8 of 8 runtime invariants hold
