# Ripple: PS-02 The Ripple Effect

When a business decision is made, Ripple finds **everyone it affects** (directly and indirectly), tells **only them**, shows each person **only what they are cleared to see**,
tracks who has acted, and **unwinds it** when the decision is reversed. It is a CRM-style workspace: a decision is a "deal" that moves through a pipeline
(*Awaiting approval → In progress → Completed → Reversed*), you sign in as a person, and everyone sees only their own work.

> Official problem statement (Challenge Book p.7): *identify, understand and manage the downstream consequences of business decisions across interconnected teams and
> individuals. Determine affected stakeholders, responsibilities and operational consequences, facilitate relevant timely communication, minimize unnecessary disclosure and
> support accountable coordinated action when decisions are approved or reversed.*

## Quick start

```bash
cd ps02
python3 -m venv .venv && source .venv/bin/activate      # or reuse ../.venv
pip install -r requirements.txt
streamlit run app.py                                    # http://localhost:8501
./run_tests.sh                                          # tests + benchmark + evaluation evidence into results/
```

First time in the app: **Home → Load the refund demo data → Quick switch: Boss → New decision**, type *"Reduce refund window to 14 days."* and follow it through.
Or press **Guided tour**. The full script for an 8-minute demo is in `PROJECT_GUIDE.txt` section 8.

## Scope

**In scope** (Challenge Book p.8, "Expected solution"): decision intake (finalized decisions; drafts never act), impact discovery (direct and indirect work and the people responsible),
targeted action (no unrelated staff), governance (redaction; acknowledgement and pending tracking), reversals (withdraw or review dependent actions).
Plus the "advanced" items: context-aware reasoning (plain-English understanding), dynamic impact analysis (preview before approval), feedback-driven coordination (reminders).

**Out of scope** (track boundary, p.7): software outage prediction and historical knowledge search. No real email, no real login, no real employee data.

Requirement-by-requirement proof: **`docs/ps02-traceability.md`**.

## How it works

```mermaid
flowchart LR
  subgraph In["Two ways in"]
    A["Already decided<br/>(jury file, Intake page, CLI)"]
    B["New decision<br/>(plain English)"]
  end
  B --> U["understand.py<br/>type, topic, detail,<br/>sensitivity, candidate work"] --> P["Proposal<br/>(draft: acts on nothing)"] --> AP["Approver<br/>four-eyes + clearance<br/>sees impact preview"]
  AP -->|approve| E
  A --> E["Engine.submit<br/>R1 drafts act on nothing<br/>R5 reversals withdraw"]
  E --> G["propagate.py<br/>R2 BFS prerequisite to dependent<br/>R3 owners of open work"]
  G --> R["governance.py<br/>R4 redact by clearance"] --> T["translate.py<br/>a task per department"]
  T --> L[("SQLite ledger<br/>decisions, actions, events")]
  L --> M["mail.py<br/>email recipients first,<br/>confirmation to author last"]
  L --> UI["Workspace UI<br/>pipeline, My work, Mail, Proof"]
  L --> X["CSV export<br/>decision_outputs, decision_details"]
```

**Two paths, on purpose.** Decisions that arrive already *Approved* or *Draft* (the 60 practice rows, the jury's unseen decisions) go straight to the rule engine, exactly as the book asks;
this is what is scored, and no approval step or email can interfere with it. Decisions *created inside* Ripple go through proposal, approval, email and confirmation.
Both paths call the same `Engine.submit`, and a test proves they return identical sets.

### The rules (workbook `Rules` sheet) and where they live

| Rule | Meaning | Code |
|---|---|---|
| R1 | Only approved decisions trigger actions | `Engine._submit` in `ripple/intake.py` |
| R2 | Follow prerequisite → dependent transitively; include the root | `ripple/propagate.py` |
| R3 | Notify distinct owners of **open** affected work; traverse closed work but do not notify its owner for that item | `propagate.recipients_of` |
| R4 | Confidential decisions are redacted for Internal clearance; give safe action context | `ripple/governance.py` |
| R5 | Reversals withdraw/review the referenced decision's actions, same scope | `Engine._reversal` |

## Data model

**Input workbook** (`data/PS02_Ripple_Effect.xlsx`, joined on stable IDs; blanks mean unknown or not applicable)

| Sheet | Rows | Columns |
|---|---|---|
| Employees | 30 (10 teams) | `employee_id, team, role, manager_id, clearance` (Internal / Confidential) |
| Work_Items | 120 (12 programs) | `work_id, program_id, deliverable, owner_id, team, status (Open/Closed), due_date, visibility` |
| Dependencies | 132 | `dependent_work_id, prerequisite_work_id, relationship` (all `requires`; impact flows prerequisite → dependent) |
| Decisions | 60 | `decision_id, timestamp, program_id, root_work_id, decider_id, decision_type, status (Approved/Draft), visibility, reverses_id, decision_text` |
| Rules | 5 | `rule, description` |

**Persistent ledger** (SQLite, created automatically)

| Table | Holds |
|---|---|
| `decisions` | every processed decision: state (`draft, approved, reversed, reversal, rejected`), its affected work items and recipients |
| `actions` | one row per person per decision: `kind` (act, withdraw, review), `status` (pending, acknowledged, done, withdrawn), the **already-redacted** title/body/path for that person, timestamps |
| `events` | audit log of everything that happened |
| `proposals` | decisions created inside Ripple: author, approver, state, the impact preview |
| `emails` | every email: kind, recipient, subject, body, delivery status, attempts |

Timestamps follow the workbook convention (ISO local time, IST, +05:30).

## Assumptions (full list: `requirement.md` section 6)

1. A draft or non-approved decision produces empty work-item and recipient sets.
2. A reversal returns the referenced decision's work items and recipients (R5 "same affected scope"); it creates no new impact.
3. A reversal of a draft, of an already-reversed decision, of another reversal, or of an unknown decision is a no-op (empty sets), never a crash.
4. The decision maker is notified only if they own an open affected item (R3 literal). Managers are not added.
5. Work counts as finished only if its status says closed / done / complete(d) / cancelled / resolved; anything else (e.g. *In Progress*) is live work.
6. Unfamiliar visibility values are treated as Confidential and unfamiliar clearances as Internal (fail closed).
7. The approval policy (the author's manager, never the author, cleared for the decision's visibility) is our design; the workbook has no approval data.
8. Decisions run in file order ("test sequentially"); timestamp order is an option.

## Evidence

`results/` is produced by `./run_tests.sh`: `evaluation_report.md` (20+ normal, edge and failure scenarios, executed), `test_output/` (pytest, self-check, data check),
`benchmark/` (F1 against an independent oracle), `exports/`, `workflow_demo/` (real `.eml` files), `screenshots/`. Tests live in `tests/`.

## Limitations (honest)

- No official answer key exists for the practice set. Our oracle is a second implementation of R1-R5 written from the Rules sheet; agreement shows consistency, not that the jury's key agrees.
- Where the book leaves edge cases open we chose a reading (assumptions 2-4). They are isolated in two functions so they can change in one place.
- "Revise" (Reversals row) is delivered as a review/UNDO notice followed by a new decision; there is no in-place amendment of one decision.
- The language layer is keyword and department-playbook rules, not a trained model. It suggests; a person confirms. An optional LLM hook is off by default and was tested only against a stub.
- Email is simulated by default (synthetic `@ripple.example` addresses). Real SMTP is opt-in and was tested only against a stub.
- In the official workbook no single decision reaches both Finance and Support; `data/PS02_refund_demo.xlsx` adds two links for demonstration and must not be used for scoring.
- "Signed in as" is a simulation (no authentication). Reminders run on request, not from a scheduler.

## Dependencies and disclosure

| Library | Version | Licence | Used for |
|---|---|---|---|
| streamlit | 1.67.0 | Apache-2.0 | the workspace UI |
| pandas | 3.1.1 | BSD-3-Clause | tables in the UI and exports |
| openpyxl | 3.1.5 | MIT | reading `.xlsx` |
| pytest | 9.2.0 | MIT | tests |

Everything else is the Python standard library (`sqlite3`, `csv`, `json`, `argparse`, `dataclasses`, `email`, `smtplib`). No model, API or paid service is required.
**Tools and disclosure:** (a) `ripple_graph.py` was generated by an AI assistant (Claude, Anthropic, in a chat session) at a team member's request and shared with the team; four of its ideas were re-implemented here (rings, closed-work list, self-checks, a detail command) and no code was copied; (b) Claude Code assisted the main build of this project; (c) Google Antigravity assisted this final hardening pass; (d) no AI model runs inside the product. Data: `PS02_Ripple_Effect.xlsx` from the INNOVEDAM participant pack, unmodified.

## Team and contributions

| Member (GitHub user) | Role | Concrete deliverables (files, commits) |
|---|---|---|
| TODO-HUMAN | TODO-HUMAN | TODO-HUMAN |
| TODO-HUMAN | TODO-HUMAN | TODO-HUMAN |
| TODO-HUMAN | TODO-HUMAN | TODO-HUMAN |
| TODO-HUMAN | TODO-HUMAN | TODO-HUMAN |

More: `PROJECT_GUIDE.txt` (how it works, how to run, demo script, what to do if the data changes, likely jury questions), `requirement.md`, `build-plan.md`.
