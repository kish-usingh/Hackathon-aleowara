# PS-02 traceability: every requirement in the Challenge Book, where it is met, and the proof

Source: `reference/INNOVEDAM_2026_Challenge_Book.pdf`, PS-02 pages 6-8, evaluation page 15, data and submission pages 16-17.
Every `tests/...::name` below is checked to exist by `tests/test_traceability.py`, so this table cannot drift from the code.
Status: **Met** = built and tested. **Met (our reading)** = built and tested, but the book leaves room for interpretation (see the note).
**Open** = not done by the code; the team must do it.

## 1. Official problem statement (p.7)

| Clause | Where it is met | Proof |
|---|---|---|
| "identify, understand and manage the downstream consequences of business decisions across interconnected teams and individuals" | `ripple/propagate.py` (BFS over dependencies), ripple circles, pipeline board | `tests/test_propagate.py::test_root_included_and_transitive`, evaluation report N1, N2 |
| "Determine affected stakeholders" | `propagate.recipients_of`: distinct owners of open affected work | `tests/test_propagate.py::test_recipients_are_distinct_owners_of_open_items`, `tests/test_benchmark.py::test_engine_matches_oracle_on_all_practice_decisions` |
| "responsibilities and operational consequences" | `ripple/translate.py`: a different concrete task per department | `tests/test_language.py::test_each_department_gets_a_different_task` |
| "facilitate relevant timely communication" | per-recipient email + in-app task; reminder after 24 h with the manager copied | `tests/test_workflow.py::test_approval_emails_recipients_then_confirms_to_decision_maker`, `tests/test_workflow.py::test_overdue_actions_get_one_reminder_copying_the_manager` |
| "minimize unnecessary disclosure" | field-level redaction in `ripple/governance.py`; clearance enforced in every UI page; email built only from redacted text; reminders never widen disclosure | `tests/test_governance.py::test_no_confidential_leak_to_internal_clearance`, `tests/test_ui_confidentiality.py::test_internal_clearance_never_sees_confidential_content`, `tests/test_audit_fixes.py::test_reminder_never_copies_a_manager_who_is_not_cleared_for_the_text` |
| "support accountable coordinated action when decisions are approved or reversed" | action ledger (pending, seen, done, withdrawn), audit trail with CSV export, four-eyes approval, 8 runtime invariants | `tests/test_ack.py::test_acknowledge_flow`, `tests/test_language.py::test_task_done_flow_and_reversal_asks_to_undo`, `tests/test_workflow.py::test_selfcheck_passes_on_full_flow` |
| Track boundary: human responsibilities after a decision, not outage prediction or knowledge search | scope statement in `README.md`; nothing in the code predicts outages or searches history | n/a (scope) |

## 2. Expected solution table (p.8)

| Capability and expected demonstration | Where it is met | Proof |
|---|---|---|
| **Decision intake**: "Accept and interpret finalized business decisions; avoid acting on drafts." | Intake page and `Engine.submit`; plain-English interpretation in `ripple/understand.py` | `tests/test_intake.py::test_draft_produces_nothing`, `tests/test_ui_intake.py::test_approved_draft_and_reversed_decisions_in_sequence`, `tests/test_language.py::test_reads_the_boss_sentence` |
| **Impact discovery**: "Identify direct and indirect affected work and responsible people." | rings (0 own work, 1 direct, 2+ indirect), `impact` column in the UI and in `decision_details.csv`, owner per item | `tests/test_intake_scoring.py::test_impact_labels_follow_the_books_diagram`, `tests/test_intake_scoring.py::test_detail_rows_label_every_work_item`, `tests/test_ui_intake.py::test_results_show_direct_and_indirect_impact` |
| **Targeted action**: "Communicate relevant consequences without notifying unrelated staff." | only owners of open affected items are told; one consolidated message each | `tests/test_governance.py::test_no_notification_to_unrelated_staff`, `tests/test_intake.py::test_approved_creates_one_consolidated_action_per_recipient`, evaluation report N3, N4 |
| **Governance**: "Redact confidential context; track acknowledgement or pending action." | redaction (R4), `pending`, `acknowledged`, `done`, `withdrawn` statuses, dashboard | `tests/test_governance.py::test_redacted_message_still_tells_recipient_what_to_do`, `tests/test_ack.py::test_cannot_acknowledge_someone_elses_action` |
| **Notification efficiency** (idea from teammate branch): every decision shows how many fewer people were told than a company-wide broadcast, in the UI, the details export and the evaluation report | `ripple/export.py` (`notification_efficiency`, `aggregate_efficiency`), `ui_common.py` (`preview_card`) | `tests/test_notification_efficiency.py::test_the_label_says_how_much_less_than_a_broadcast`, `tests/test_notification_efficiency.py::test_the_run_summary_covers_all_sixty_practice_decisions` |
| **Unseen-file loader hardening** (teammate branch): shuffled or oddly named columns, BOM, CRLF, several sheets, empty or header-only files and unknown targets all load correctly or give a plain message | `ripple/model.py` (`read_decisions_file`) | `tests/test_loader_hardening.py::test_loader_fuzz_shuffled_columns_case_spacing_extra_cols_bom_crlf_and_status_variants`, `tests/test_loader_hardening.py::test_loader_empty_file_and_header_only_give_plain_message` |
| **Submission check** (teammate branch): `python -m ripple submission-check` checks the p.16 deliverables, leftover placeholders, tests, benchmark, secrets and git hygiene | `ripple/submission_check.py` | `tests/test_submission_check.py::test_cli_submission_check_fails_when_todo_human_present` |
| **Targeted, tiered communication** (our design on top of "relevant timely communication", p.7): every person gets a different message at one of three levels: full context (reason and numbers), need to act (what changed, start date, steps), FYI only (one line). Private fields are removed before the writer sees the data | `ripple/tiers.py` (`filter_for_tier`), `ripple/system.py` (`build_drafts`) | `tests/test_tiers.py::test_every_person_gets_a_different_message_at_their_own_tier`, `tests/test_tiers.py::test_the_writer_only_ever_receives_the_filtered_data`, `tests/test_tiers.py::test_an_unknown_tier_gets_the_least_context` |
| **Draft, edit and approve** (our design): the decision maker sees and edits each person's message; the manager approves them as written (sent at once) or edits them, which sends the final text back to the decision maker to confirm before anything is sent | `ripple/system.py` (`edit_drafts`, `confirm_drafts`, `approve`), `views/new_decision.py`, `ui_common.py` (`proposal_workbench`) | `tests/test_draft_flow.py::test_approving_unedited_drafts_sends_exactly_those_messages`, `tests/test_draft_flow.py::test_a_manager_edit_goes_back_to_the_decision_maker_and_sends_nothing`, `tests/test_draft_flow.py::test_confirm_then_the_manager_sends_the_edited_text`, `tests/test_ui_drafts.py::test_boss_drafts_manager_edits_boss_confirms_manager_sends` |
| **Privacy holds through editing**: an edit cannot put the private reason into a lower tier, and a tampered draft is caught again at send time | `ripple/system.py` (`_validate_drafts`), `ripple/selfcheck.py` (check 4) | `tests/test_draft_flow.py::test_an_edit_cannot_put_the_private_reason_into_a_lower_tier`, `tests/test_draft_flow.py::test_a_tampered_draft_is_caught_again_at_send_time`, `tests/test_draft_flow.py::test_the_self_check_turns_red_if_a_private_reason_reaches_a_lower_tier` |
| **Reversal plan and log**: before approving, a table shows for each person whether they received the original, their task status and what the reversal will do; the plan is tested against what the real reversal does | `ripple/workflow.py` (`build_reversal_plan`), `ui_common.py` (`render_reversal_plan`, `reversal_log`) | `tests/test_reversal_plan.py::test_the_plan_covers_every_case_in_the_spec`, `tests/test_reversal_plan.py::test_what_the_plan_says_is_what_the_reversal_does`, `tests/test_reversal_plan.py::test_the_undo_task_is_a_real_task_that_can_be_finished` |
| **Realistic demo data**: a hand-designed refund-policy map (9 teams, 13 links, each justified) for demos; never used for scoring | `data/PS02_refund_policy_demo.xlsx`, `docs/analysis/refund-policy-map.md`, `scripts/make_refund_policy_demo.py` | `tests/test_refund_policy_map.py::test_the_ripple_has_the_designed_shape`, `tests/test_refund_policy_map.py::test_the_map_is_valid_and_the_official_rows_are_untouched` |
| **Reversals**: "Withdraw or revise dependent actions when a decision changes." | reversal withdraws: people who had not started (or only seen the message) get a short stop notice and their task is cancelled; people who finished get a new UNDO task; FYI-only people get one line; people who never received the original get nothing. **Met (our reading):** "revise" is delivered as the review/undo notice followed by a new decision; there is no in-place amendment of one decision | `tests/test_intake.py::test_reversal_withdraws_pending_actions`, `tests/test_intake.py::test_reversal_of_a_finished_task_creates_an_undo_task`, `tests/test_intake.py::test_reversal_of_a_seen_but_unfinished_task_is_a_short_stop_notice`, `tests/test_intake.py::test_people_who_never_got_the_original_get_nothing_on_reversal`, `tests/test_workflow.py::test_reversal_goes_through_approval_and_asks_finished_people_to_undo` |
| Illustrative scenario: "A confidential budget decision might also require an action from a person who should not see the underlying financial details." | a redacted recipient still gets a department-flavoured safe task | `tests/test_language.py::test_redacted_task_is_department_flavoured_but_carries_nothing` |
| Diagram: "Route relevant context only; log acknowledgement and reversal." | per-recipient context, "why am I getting this" path, ledger and events | `tests/test_governance.py::test_every_notification_has_a_path_explanation` |
| Entry level: rule-based traversal, targeted in-app notifications, action log | all three | `tests/test_propagate.py::test_paths_are_valid_edges`, `tests/test_ui.py::test_full_crm_flow_boss_to_department_to_undo` |
| Advanced: context-aware reasoning | plain-English understanding with reasons and confidence | `tests/test_language.py::test_type_and_topic` |
| Advanced: dynamic impact analysis | impact preview shown to the approver before approval | `tests/test_workflow.py::test_approver_email_contains_impact_preview` |
| Advanced: feedback-driven coordination | acknowledge, done, reminders, dashboard | `tests/test_workflow.py::test_overdue_actions_get_one_reminder_copying_the_manager` |

## 3. Dataset and rules (p.8, workbook Rules sheet)

| Item | Where it is met | Proof |
|---|---|---|
| 30 employees / 10 teams, 120 work items / 12 programs, 132 dependencies, 60 decisions | `ripple/model.py` loader with validation | `tests/test_model.py::test_row_counts_match_challenge_book` |
| R1 only approved decisions trigger actions | `Engine._submit` | `tests/test_intake.py::test_draft_produces_nothing` |
| R2 follow prerequisite to dependent transitively; include root | `propagate.propagate` | `tests/test_propagate.py::test_root_included_and_transitive` |
| R3 notify distinct owners of open work; traverse closed work without notifying its owner | `propagate.recipients_of` | `tests/test_propagate.py::test_closed_work_traversed_but_owner_not_notified` |
| R4 confidential decisions redacted for Internal clearance, with safe action context | `ripple/governance.py` | `tests/test_governance.py::test_no_confidential_leak_to_internal_clearance` |
| R5 reversals withdraw/review the referenced decision's actions, same scope | `Engine._reversal` | `tests/test_intake.py::test_reversal_only_touches_its_target` |
| Cycles terminate | visited set | `tests/test_propagate.py::test_cycle_terminates` |

## 4. Unseen test (p.8)

| Requirement | Where it is met | Proof |
|---|---|---|
| "Introduce approved, draft and reversed decisions." | Intake page (one at a time or a file) and CLI `run` | `tests/test_cli.py::test_unseen_jury_file_in_sequence`, `tests/test_ui_intake.py::test_approved_draft_and_reversed_decisions_in_sequence` |
| "Compare recipient and work-item sets with the key" | `decision_outputs.csv`; optional key comparison (Intake page, CLI `score`) with precision, recall, F1 | `tests/test_intake_scoring.py::test_key_comparison_reports_exactly_what_is_wrong`, `tests/test_benchmark.py::test_f1_math` |
| "inspect redacted content and action status" | per-recipient expander on Intake and Decisions pages: version (full or redacted) and status | `tests/test_ui_intake.py::test_uncleared_viewer_cannot_read_the_full_version_of_a_confidential_decision` |
| "Test sequentially so reversal references exist" | file order by default (timestamp order optional); a reversal of a published decision the ledger has not seen replays it first | `tests/test_intake_scoring.py::test_order_by_timestamp_when_asked_else_file_order`, `tests/test_intake.py::test_reversal_replays_published_target_when_ledger_is_fresh` |
| Blank `reverses_id` on a Reverse decision | target inferred from the text only if unambiguous, else rejected | `tests/test_audit_fixes.py::test_reversal_target_is_inferred_from_its_text_when_the_column_is_blank`, `tests/test_audit_fixes.py::test_ambiguous_or_unknown_text_target_is_not_guessed` |
| Both-empty counts as correct (p.16) | `evaluate.f1` | `tests/test_benchmark.py::test_f1_math` |
| Know before the live test whether a file we have not seen is safe to run | **Jury preflight** (`python -m ripple preflight FILE`, and automatically on the Intake file tab): a dry run on a scratch ledger that acts on nothing. It reports validity, order, drafts, reversals whose target has not appeared earlier, whether the exports can be produced, and how many decisions in the file depend on each ambiguous reading | `tests/test_preflight.py::test_practice_file_is_safe_and_reproduces_the_registers_numbers`, `tests/test_preflight.py::test_preflight_acts_on_nothing`, `tests/test_preflight.py::test_reversal_before_its_target_is_flagged_and_the_engine_really_rejects_it` |

## 5. Problem-specific benchmark, 10 marks (p.8)

| Criterion (marks) | How it is earned | Proof |
|---|---|---|
| Affected stakeholder accuracy (3) | recipients = distinct owners of open affected work, exactly per R3 | `tests/test_benchmark.py::test_engine_matches_oracle_on_all_practice_decisions` |
| Indirect impact discovery (2) | multi-hop BFS, shortest path recorded, labelled indirect | `tests/test_propagate.py::test_diamond_visits_once_via_shortest_path`, `tests/test_intake_scoring.py::test_detail_rows_label_every_work_item` |
| Relevant action communication (2) | per-department task, due date, "why am I getting this", what to do and by when | `tests/test_language.py::test_each_department_gets_a_different_task`, `tests/test_governance.py::test_every_notification_has_a_path_explanation` |
| Reversal and draft handling (2) | drafts act on nothing; reversal, double reversal, chain, unknown and missing targets all handled | `tests/test_intake.py::test_double_reversal_is_noop`, `tests/test_intake.py::test_reversal_of_reversal_is_noop`, `tests/test_intake.py::test_reversal_of_unknown_target_rejected_then_retry_works` |
| Confidentiality / notification efficiency (1) | field-level redaction; nobody unrelated is told; clearance enforced in the UI itself | `tests/test_governance.py::test_no_confidential_leak_to_internal_clearance`, `tests/test_ui_confidentiality.py::test_recipient_without_clearance_still_gets_a_safe_instruction` |

## 6. Required submission (p.16)

| Deliverable | Status | Where |
|---|---|---|
| Source repository: runnable code **and commit history from the event window** | code **Met**; commit history **Partial**: `ps02/` is committed and pushed (`git log -- ps02`), but every commit is by one author; the book wants individual contributions to be demonstrable | each member makes real commits under their own identity for work they actually do; see `README.md` "Team and contributions" |
| Working prototype: local or hosted, setup instructions, demo using released data | **Met** | `README.md` quick start; `streamlit run app.py` |
| README / architecture: scope, assumptions, data model, dependencies | **Met** | `README.md` |
| Evaluation evidence: normal and failure scenarios, metrics, limitations | **Met** | `results/evaluation_report.md` (generated by running the scenarios) |
| Contribution and disclosure: individual roles; third-party libraries, models, tools, reused code | disclosure **Met**; individual roles **Met (in progress)**: all four rows are filled in the README and guide; the rows for two members describe assigned work and must be checked against `git log --author` before submitting | `docs/guide/PROJECT_GUIDE.txt` section 11 |

## 7. Participation principles and ethics (pp.2, 16)

| Principle | Status | Note |
|---|---|---|
| "Build a working solution, not only a pitch deck, mock-up or conversational interface" | **Met** | a running workspace with a rule engine, ledger and email layer |
| "any stack; AI is optional"; "no paid API" | **Met** | no model is required; an optional LLM hook is off by default |
| "Simulated data and local execution are acceptable" | **Met** | local SQLite, synthetic data, simulated outbox |
| Data ethics: synthetic only, no real employee data | **Met** | all addresses are `@ripple.example` |

## 8. What no code can guarantee

Every open reading, how many practice decisions it would change, and the questions to ask the organizers are in `docs/analysis/ambiguity-register.md`.

The jury's key is secret. Where the book leaves an edge case open (reversal of a draft, double reversal, chain of reversals, whether the decider is notified), we chose a reading and documented it in `docs/planning/requirements.md` section 6. If the jury reads it differently, that decision type can lose marks; the behaviour is isolated in `Engine._reversal` and `propagate.recipients_of` so it can be changed in one place.
