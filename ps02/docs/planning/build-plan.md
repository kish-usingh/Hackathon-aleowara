# PS-02 Build Plan

Approach B from `docs/planning/design-decision.md`: rule engine + BFS + SQLite action ledger + Streamlit UI.
The design doc was written before the workbook arrived; this plan replaces its open questions with answers from the data.

## What the data settled
- Propagation rules are 5 one-line rules, not edge types or depth limits. Edges are all `requires`; impact flows prerequisite to dependent.
- The released graph is acyclic and has no cross-program edges. A visited set is kept anyway for the unseen test.
- 9 work items are Closed. They matter for R3 (traversed, owner not notified).
- 6 drafts and 6 reversals in the practice set; every reversal names its target in `reverses_id`.
- Clearance is on the employee (Internal / Confidential); visibility is on both decision and work item.
- No answer key is released, so correctness is checked with an independent oracle plus hand-verified cases.

## Architecture
```
xlsx/csv/json --> model.py (typed load + validation)
                       |
decision --> intake.py Engine.submit --> propagate.py (BFS, R2/R3)
                 |  state machine (R1, R5)      |
                 |                              v
                 +--> governance.py (R4 redaction, per-recipient message)
                 |
                 v
          SQLite: decisions | actions | events      --> export.py (CSV/JSON per decision)
                 |                                  --> app.py (Streamlit)  --> cli.py
```
Decision states: `draft`, `approved`, `reversed`, `reversal`, `rejected`.
Action status: `pending` -> `acknowledged`; either -> `withdrawn` (by a reversal). Action kinds: `act`, `withdraw`, `review`.

## Second iteration: approval + email ecosystem
First-principles reasoning, from "what must be true for a decision to be safely acted on":
1. Acting on a decision that nobody authorised is the worst failure, so a decision created inside the system must be approved by someone other than its author (four-eyes).
2. The approver must know the blast radius before saying yes, so approval is preceded by an impact preview (people, rings, redactions, silenced closed work).
3. Notification is only useful if the right people see only what they may see, so an email is built from the stored redacted action row and cannot contain more.
4. The author must know it worked, so a confirmation is sent strictly after all recipient emails, and reports partial delivery honestly.
5. Email can fail and processes can die, so every email is a database row with a status, failures are retried and a half-finished run is recoverable.
6. Instructions are only accountable if someone follows up, so unacknowledged actions get one reminder with the manager copied.
7. Promises should be machine-checked, so eight invariants run against the live ledger and mailbox.
8. The benchmark must not regress, so already-Approved input keeps its direct path and sends no email.

Review of the supplied `ripple_graph.py` (an AI-generated prototype; see the README disclosure) (adopted / not adopted):
| Idea | Decision |
|---|---|
| "Rings" (distance from the decision) | adopted: `propagate.rings`, ring labels in graph, approval email and CLI |
| Explicit "not notified (closed work)" list | adopted: `silenced` in preview, approval email, confirmation, UI |
| Self-check invariants | adopted and extended from 4 to 8 checks, run on the live system, with negative-control tests |
| Single text gate for redaction | adopted as a design rule: email is built only from the stored redacted row |
| `python ripple_graph.py B008` style detail view | adopted: `python -m ripple show B008` |
| Redacted text "A suspend decision affects your work" | not adopted: it leaks the decision type; ours withholds type, author and text |
| Reversal derived from `reverses_id` without state | not adopted: it would notify holders of a reversed *draft*; ours uses the ledger |
| No persistence / acknowledgement / withdrawal | already covered by our ledger |

## Phases and status
| # | Phase | Deliverable | Status |
|---|---|---|---|
| 1 | Read book + workbook, profile data | rule interpretation, assumptions in `docs/planning/requirements.md` | done |
| 2 | Loader + validation | `model.py`, 9 loader tests | done |
| 3 | Propagation | `propagate.py`, hand-checked cases (W048/W049 closed, diamond, cycle) | done |
| 4 | Intake state machine + ledger | `intake.py`, reversal edge cases, restart persistence | done |
| 5 | Governance | `governance.py`, leak tests over all 60 decisions | done |
| 6 | Output + CLI | `export.py`, `cli.py`, jury-style file run | done |
| 7 | Benchmark harness | `evaluate.py` oracle + F1, negative-control test | done |
| 8 | UI | `app.py`: feed, impact graph, inbox + acknowledge, ledger, benchmark, jury upload | done |
| 9 | Evidence | `run_tests.sh` -> `results/`; 9 screenshots | done |
| 10 | Approval workflow | `workflow.py`, `system.py`: proposals, four-eyes policy, preview, approve/reject | done |
| 11 | Email layer | `mail.py`: outbox + optional SMTP, templates, delivery status, retry, redirect | done |
| 12 | Follow-up and reliability | reminders with manager cc, interrupted-run recovery | done |
| 13 | Self-check | `selfcheck.py`: 8 invariants + negative controls | done |
| 14 | UI v3 | Propose & approve, Mailbox, self-check panel | done |
| 14b | UI v4 (clarity) | one-step-at-a-time demo: pipeline strip, cast board, plain-English text, measured who-can-see-what table, presenter notes | done |
| 14d | Plain-English layer | `understand.py`, `translate.py`, `llm.py`: sentence -> suggestion -> department tasks; done status; UNDO wording | done |
| 14e | Persona demo | "You drive it": Boss / Manager / team member, ripple circles, progress dashboard, reverse; refund demo workbook | done |
| 14f | CRM workspace | `app.py` + `ui_common.py` + `views/`: sidebar, signed-in-as, pipeline board, decision page, My work, People, Home | done |
| 14g | Evidence | `ripple/report.py` -> `results/evaluation_report.md` (20 scenarios + scale); `tests/test_ui.py` | done |
| 14h | Audit against the book | found and fixed: UI leaked confidential text to Internal viewers; reminders could cc an uncleared manager; added Intake page, direct/indirect labels, key scoring, IST, traceability | done |
| 14c | Data-change resilience | tolerant loader, `check-data`, auto-picked story, load-your-own-workbook panel | done |
| 15 | Team tasks still open | see below | open |

## Remaining work (needs the team, not the code)
1. Fill in contribution table (names, roles) in `docs/guide/PROJECT_GUIDE.txt`.
2. Commit to git inside the event window (book requires commit history). Nothing has been committed from this folder yet.
3. Rehearse the 8-minute demo (1 problem, 1 architecture, 3 live, 1 unseen test, 2 questions). Script in `docs/guide/PROJECT_GUIDE.txt`.
4. Decide on the ambiguous cases below if the organisers clarify them.

## Risks and open questions
| Risk | Mitigation |
|---|---|
| Jury key treats an edge case differently (reversal of reversal, double reversal, draft target) | Behaviour is isolated in `intake._reversal`; one place to change |
| Jury key expects decider excluded or manager added as recipient | R3 says owners only; change in `recipients_of` if clarified |
| Jury decisions reuse practice IDs | Run with a fresh ledger (`--fresh`, or "Start from an empty workspace" on the Intake file tab). Run `python -m ripple preflight FILE` first |
| Jury file has different column casing/order | Header names are lower-cased and matched by name; csv/xlsx/json accepted |
| Our oracle shares our reading of the rules | Reported as consistency, not accuracy. Hand-checked cases cover R3 and R5 |

## Stretch (not built)
- Real SMTP has been tested only against a stub; point `RIPPLE_SMTP_HOST` at a local debugging server (e.g. MailHog) before relying on it.
- Reply-to-acknowledge by email, calendar holds for rescheduled items, multi-step approval chains for high-impact decisions.
- Optional LLM drafting of email prose. It must receive only the redacted action text (the same single gate), so it cannot leak.
