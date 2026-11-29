# PS-02 The Ripple Effect: Requirements

Source of truth: INNOVEDAM 2026 Challenge Book (PS-02 pp.6-8, evaluation p.15, submission p.16) and the
`Rules` sheet of `PS02_Ripple_Effect.xlsx`. Where the book is silent, the choice is listed under Assumptions.

## 1. Problem (official)
Identify, understand and manage the downstream consequences of business decisions across interconnected
teams and individuals: determine affected stakeholders and responsibilities, communicate only to the
relevant people, minimise unnecessary disclosure, and support accountable coordinated action when decisions
are approved or reversed. Track boundary: human responsibilities after a decision, not outage prediction or
knowledge search.

## 2. Data (released workbook)
| Sheet | Rows | Used for |
|---|---|---|
| Employees | 30 (10 teams) | owner, team, manager, clearance (Internal / Confidential) |
| Work_Items | 120 (12 programs) | owner, status (Open/Closed), due date, visibility |
| Dependencies | 132 | `dependent_work_id` requires `prerequisite_work_id` (all `requires`) |
| Decisions | 60 | id, root work item, type, status (Approved/Draft), visibility, `reverses_id`, text |
| Rules | 5 | R1-R5 below |

Jury-only (not released): 12 unseen decisions with impact/recipient keys, same schema as `Decisions`,
tested in sequence so reversal references exist.

## 3. Rules (the specification, implemented literally)
| ID | Rule | Where implemented |
|---|---|---|
| R1 | Only approved decisions trigger actions. | `intake.py` `_submit` |
| R2 | Follow prerequisite to dependent transitively; include the root. | `propagate.py` |
| R3 | Notify distinct owners of open affected work; traverse closed work but do not notify its owner for that item. | `propagate.recipients_of` |
| R4 | Confidential decisions are redacted for Internal clearance; provide safe action context. | `governance.py` |
| R5 | Reversals withdraw/review actions of the referenced decision using the same affected scope. | `intake._reversal` |

## 4. Functional requirements (book p.8 "Expected solution")
| # | Capability | Requirement | Acceptance check |
|---|---|---|---|
| F1 | Decision intake | Accept finalised decisions from the workbook, a file (.xlsx/.csv/.json) or the UI form; never act on drafts. | `test_draft_produces_nothing`, `test_unseen_jury_file_in_sequence` |
| F2 | Impact discovery | Return affected work items (root + all transitive dependents) and responsible people. | `test_propagate.py`, oracle F1 = 1.0 |
| F3 | Targeted action | One consolidated message per recipient with a "why am I getting this" path; nobody else is notified. | `test_no_notification_to_unrelated_staff`, `test_every_notification_has_a_path_explanation` |
| F4 | Governance | Redact confidential context for Internal clearance; track pending / acknowledged / withdrawn. | `test_governance.py`, `test_ack.py` |
| F5 | Reversals | Withdraw pending actions, ask acknowledged recipients to review, notify holders; later decisions still act normally. | `test_reversal_*` in `test_intake.py` |

### 4a. Approval and email ecosystem (added after the first build)
The book's "Decision intake" asks the system to accept *finalized* decisions and avoid acting on drafts. A real organisation also needs
the step that makes a decision final. This layer sits in front of decisions created **inside** the system and does not change the
benchmark path (decisions that arrive already Approved still go straight to the rule engine).

| # | Capability | Requirement | Acceptance check |
|---|---|---|---|
| F6 | Proposal | A new decision starts as a proposal. Nothing is acted on; only the approver and the author are emailed. | `test_proposal_creates_no_actions_and_emails_only_approver_and_author` |
| F7 | Approval (four-eyes) | A manager who is not the author, cleared for the decision's visibility, approves or rejects. The approver sees an impact preview first. | `test_internal_manager_cannot_approve_confidential`, `test_author_cannot_approve_own_decision`, `test_approver_email_contains_impact_preview` |
| F8 | Email to affected people | On approval each recipient gets exactly one email, built only from their redacted action text. | `test_emails_respect_clearance`, `test_approval_emails_recipients_then_confirms_to_decision_maker` |
| F9 | Confirmation to decision maker | Sent strictly after all recipient emails; lists delivery, redactions, silenced closed work, pending acknowledgements. | `test_confirmation_lists_delivery_redaction_and_silenced` |
| F10 | Reversal through the same gate | A reversal is a proposal too; holders get a withdraw or review email, then the decision maker is confirmed. | `test_reversal_goes_through_approval_and_asks_acknowledged_to_review` |
| F11 | Delivery reliability | A failed email is recorded, reported as partial delivery, retried; an interrupted run is recovered. | `test_failed_delivery_is_reported_and_retried`, `test_interrupted_run_is_recovered` |
| F12 | Follow-up | Unacknowledged actions get one reminder after N hours, manager copied. | `test_overdue_actions_get_one_reminder_copying_the_manager` |
| F14 | Data change handling | A changed workbook is validated in plain language (all problems at once) and loads without code changes; the demo adapts. | `tests/test_data_changes.py` |
| F13 | Self-verification | Eight runtime invariants re-checked against the ledger and mailbox. | `test_selfcheck_*` (including negative controls) |

### 4b. Plain-English decisions and department tasks
| # | Capability | Requirement | Acceptance check |
|---|---|---|---|
| F15 | Understand a sentence | Read free text into type, topic, detail and a sensitivity suggestion; suggest the work item it concerns with reasons and a confidence level; a person confirms. | `test_reads_the_boss_sentence`, `test_type_and_topic`, `test_gibberish_is_low_confidence_and_has_no_guess` |
| F16 | Department-specific tasks | The same decision gives each department a different, concrete task; uncleared people get a safe, department-flavoured instruction with no decision content. | `test_each_department_gets_a_different_task`, `test_redacted_task_is_department_flavoured_but_carries_nothing`, `test_translator_is_never_handed_secrets_for_uncleared_people` |
| F17 | Task lifecycle and undo | Pending, seen, done; the boss sees progress; reversal sends UNDO to those who started and stand down to the rest. | `test_task_done_flow_and_reversal_asks_to_undo` |
| F18 | Optional LLM | Off by default; validated; never receives redacted context; any failure falls back to the offline rules. | `test_llm_reading_is_validated_and_falls_back`, `test_llm_translator_rewrites_only_when_safe`, `test_llm_never_sees_a_redacted_context` |

### 4c. Workspace (CRM-style product shell)
| # | Capability | Requirement | Acceptance check |
|---|---|---|---|
| F19 | One coherent product | Sidebar pages (Home, New decision, Decisions, My work, People, Mail, Proof, Data & scoring, Guided tour); "signed in as" with one-click role switch; role-aware approvals and tasks; empty states. | `tests/test_ui.py` |
| F20 | Pipeline | Each decision is shown in Awaiting approval / In progress / Completed / Reversed with progress, a detail page, a timeline and the messages each department received. | `test_full_crm_flow_boss_to_department_to_undo` |
| F21 | Identity is stable | The signed-in person must not change when a button redirects to another page. | `test_identity_survives_a_button_redirect` |
| F22 | Evidence generated, not typed | The evaluation report is produced by running scenarios. | `tests/test_report.py` |

### 4d. Added after auditing against the Challenge Book
| # | Capability | Requirement | Acceptance check |
|---|---|---|---|
| F23 | Direct and indirect impact | Affected work is labelled the decision's own work (ring 0), direct (ring 1) or indirect (ring 2+), with the responsible owner, in the UI and in `decision_details.csv`. | `test_impact_labels_follow_the_books_diagram`, `test_detail_rows_label_every_work_item` |
| F24 | Intake page for the unseen test | Introduce approved, draft and reversed decisions one at a time or from a file; see both sets; inspect each recipient's version (full or redacted) and status; optional key comparison. | `tests/test_ui_intake.py`, `test_key_comparison_reports_exactly_what_is_wrong` |
| F25 | Clearance enforced by the UI | No page shows confidential text, type, author, affected teams or full-version messages to an uncleared viewer. | `tests/test_ui_confidentiality.py` |
| F26 | Reminders never widen disclosure | A manager is copied only if the text is redacted, the decision is not confidential, or the manager is cleared. | `test_reminder_never_copies_a_manager_who_is_not_cleared_for_the_text` |
| F27 | Dataset time convention | Timestamps are ISO local time, IST (+05:30); naive input is read as IST. | `test_timestamps_follow_the_dataset_ist_convention` |
| F28 | Traceability | Every PS-02 sentence in the book maps to a feature and a test; the pointers are machine-checked. | `tests/test_traceability.py` |

### 4e. Jury preflight
| # | Capability | Requirement | Acceptance check |
|---|---|---|---|
| F29 | Check a file before running it | A dry run, on a scratch ledger, of an incoming decisions file. It reports file validity and decision count, the processing order, drafts and reversals found, reversals whose target has not appeared earlier, whether the scored exports can be produced, and a result: SAFE TO RUN, NEEDS ATTENTION or CANNOT RUN. It acts on nothing and changes no scoring behaviour. It shows the readings we run with (`docs/analysis/ambiguity-register.md`) and how many decisions in the file depend on each. It warns if the refund demo variant is the active data. | `tests/test_preflight.py` |

### 4f. Solo mode by default, real logins opt-in
| # | Capability | Requirement | Acceptance check |
|---|---|---|---|
| F30 | Never lock anyone out | By default the app opens straight into the workspace in a labelled solo demo mode; no password is needed. | `tests/test_login_ui.py::test_default_has_no_login_screen_and_is_labelled_solo`, `test_the_default_is_off_in_code` |
| F31 | Real logins when asked for | With `RIPPLE_REQUIRE_LOGIN=1`: per-person sign-in, salted and hashed passwords, 30-second lockout after five wrong attempts, no way to switch person, and one shared ledger across sessions. | `tests/test_login_ui.py`, `tests/test_multiuser.py` |

## 5. Benchmark (10 marks) and how each is addressed
| Criterion | Marks | Approach |
|---|---|---|
| Affected stakeholder accuracy | 3 | Rule-literal traversal; recipient set = distinct owners of open affected items |
| Indirect impact discovery | 2 | Multi-hop BFS with visited set and shortest-path record |
| Relevant action communication | 2 | Per-recipient message with decision-type action verb, due date, path explanation |
| Reversal and draft handling | 2 | Persisted SQLite state machine; drafts log only; reversals use the target's recorded scope |
| Confidentiality / notification efficiency | 1 | Field-level redaction incl. path text; one message per recipient per decision |

Scoring metric: set F1 on work-item IDs and recipient IDs per decision, `F1 = 2PR/(P+R)`, both-empty = correct.

## 6. Assumptions (decisions the book/rules leave open)
1. **Draft or non-approved status** produces empty work-item and recipient sets.
2. **Reversal output** = the referenced decision's work-item set and recipient set (R5 "same affected scope"),
   i.e. the holders of the actions being withdrawn. A reversal creates no new impact.
3. **Reversal of an acknowledged action** is withdrawn and the holder gets a "review what you acknowledged" notice;
   pending ones get a plain "withdrawn" notice.
4. **Invalid reversals** (target draft, already reversed, itself a reversal, unknown) are recorded and produce empty
   sets; nothing is sent. An unknown target that exists as an approved practice decision is replayed first.
5. **Repeated approval** of the same decision ID is idempotent. An approved decision later re-sent as draft is ignored.
6. **Deciders** are not excluded from notification; they are notified only if they own an open affected item (R3 literal).
7. **Work-item `visibility`**: Confidential items are masked in path text for Internal-clearance viewers unless they own the item.
8. **Fail closed**: unknown visibility is treated as Confidential, unknown clearance as Internal.
9. **Sequential order** is file order. No sorting by timestamp.
10. No cross-program restriction is applied (the released data has none; R2 states none).
11. **Approval policy** (our choice; the workbook has none): approver = the author's own manager if eligible, else the lowest-ID eligible manager.
    Eligible = role Manager, not the author, clearance at least the decision's visibility. Confidential decisions therefore need a Confidential-cleared manager.
12. **Already-Approved input is final.** Decisions that arrive with status Approved (the jury file, the 60 practice rows) skip the approval gate and send no email.
    Only proposals made inside the system go through approval and email.
13. **Email is simulated by default.** Addresses are synthetic (`e012@ripple.example`, a reserved domain). Real SMTP is opt-in via environment variables;
    `RIPPLE_DEMO_REDIRECT` sends every message to a single inbox for demos.
14. **Approval time is the effective time.** An approved proposal's actions are stamped with the approval time, not the proposal time.
15. A reversal of a decision that never took effect (draft, or itself a reversal), even one the ledger has not seen, is a no-op with empty sets, not an error.
16. **Data tolerance.** Header case/spacing and sheet-name case/spacing are ignored; a small ALIASES table maps other names. The `Rules` sheet is optional.
    A work item is finished only if its status is closed/done/complete(d)/cancelled/canceled/resolved; any other value (In Progress, blank) is live work.
    `Public` visibility is not confidential; every other unfamiliar visibility value is, and every unfamiliar clearance is Internal (fail closed).
17. The demo story is chosen from the loaded data (best confidential decision with both cleared and uncleared recipients and a skipped closed item).
    If no decision affects at least two people the demo says so.
18. **The language layer is a suggestion engine.** Built-in keyword and playbook rules; a person confirms the work item, type and visibility before anything is sent.
    An LLM may be switched on but only reads the boss's own sentence and rewrites wording for recipients who may see it.
19. **Task wording never changes who is told.** Recipients, work items and redaction come only from the rule engine; the translator only chooses words.
20. **Reversals need approval too.** Undoing a decision goes through the same four-eyes gate as making it.
21. **Demo variant data.** `data/PS02_refund_demo.xlsx` (official + 2 dependency links) exists only so a refund decision reaches both Finance and Support. The official data has no such path; the variant must not be used for scoring.
22. A Reverse decision with a blank `reverses_id` names its target in its text ("reverse B008 and ..."). The target is used only if exactly one known decision id appears; otherwise the decision is rejected, never guessed.
23. The signed-in person sees confidential decisions only if they hold Confidential clearance or are the decision's author. Everyone else sees a lock and their own redacted instruction.
24. The Intake page shows the two scored sets (work item ids, recipient ids) to everyone, because they are what gets compared with the key; message content still respects clearance.
25. "Revise" (Reversals row of the book) is delivered as a review/UNDO notice followed by a new decision. There is no in-place amendment of a single decision.

## 7. Non-functional requirements
- Runs locally, no paid API, no network, open stack (Python, SQLite, Streamlit, standard-library email/smtplib).
- Deterministic: same input gives same output; cycles terminate.
- State persists in SQLite so sequential tests and restarts work; `--fresh` (CLI) or "Start from an empty workspace" (Intake) gives a clean run.
- Failure handling: bad files exit with a clear message (exit code 2); a failing decision rolls back and is logged, others continue.
- All data synthetic; no real employee data.

## 8. Required submission (book p.16) and where it lives
| Deliverable | Location |
|---|---|
| Source repository | this folder (`ripple/`, `app.py`, `tests/`) |
| Working prototype + setup | `docs/guide/PROJECT_GUIDE.txt` section "How to run" |
| README / architecture | `README.md`, `docs/guide/PROJECT_GUIDE.txt` |
| Evaluation evidence | `results/` (tests, benchmark, exports, self-check, workflow demo with .eml files, screenshots) |
| Contribution & disclosure | `docs/guide/PROJECT_GUIDE.txt` last section (team names to be filled in) |
