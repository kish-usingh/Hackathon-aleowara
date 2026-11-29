# PS-02 "The Ripple Effect" — Submission Checklist (INNOVEDAM 2026)

Every row below maps directly to a requirement or judging item on **Challenge Book pages 8, 15, and 16**.
Status values:
- **Done** — implemented, verified by automated tests and/or executed evidence.
- **Partial** — implemented and verified against our own rule-derived oracle or under documented interpretation assumptions where the official jury key is secret.
- **Human action** — requires human team input, git commit activity, or live presentation rehearsal before final submission.

---

## 1. Expected Solution Capabilities (Challenge Book p.8)

| # | Capability / Requirement (p.8) | Status | Evidence file or command | Caveat / Notes |
|---|---|---|---|---|
| 1.1 | **Decision intake**: Accept and interpret finalized business decisions; avoid acting on drafts (R1) | Done | `ps02/ripple/intake.py`, `ps02/views/intake.py`, `pytest tests/test_intake.py -k draft` | Drafts log state only (`0 of 30, nothing sent`). Plain-English intake (`ps02/ripple/understand.py`) suggests fields for human confirmation. |
| 1.2 | **Impact discovery**: Identify direct and indirect affected work and responsible people (R2, R3) | Done | `ps02/ripple/propagate.py`, `ps02/ripple/export.py`, `pytest tests/test_propagate.py tests/test_intake_scoring.py` | Ring 0 = decision's own work, Ring 1 = direct, Ring 2+ = indirect. Closed items are traversed (R3), owner not notified. |
| 1.3 | **Targeted action**: Communicate relevant consequences without notifying unrelated staff | Done | `ps02/ripple/translate.py`, `ps02/ripple/mail.py`, `pytest tests/test_governance.py::test_no_notification_to_unrelated_staff` | One consolidated message per affected owner of open work, with a "Why am I getting this?" dependency path. |
| 1.4 | **Governance**: Redact confidential context (R4); track acknowledgement or pending action | Done | `ps02/ripple/governance.py`, `ps02/tests/test_ui_confidentiality.py` | Field-level redaction (text, type, decider, hidden intermediate items) enforced across ledger, emails, and all 10 UI pages. |
| 1.5 | **Reversals**: Withdraw or revise dependent actions when a decision changes (R5) | Partial | `ps02/ripple/intake.py` (`_reversal`), `pytest tests/test_intake.py -k reversal` | Pending actions get `withdraw` ("stand down"); acknowledged/done actions get `review` ("UNDO ..."). Caveat: "revise" is delivered as an undo/review notice followed by a new decision rather than in-place mutation; reversal edge cases (reversal of draft, double reversal) return empty sets under our reading. |
| 1.6 | **Entry level**: Rule-based traversal, targeted in-app notifications, action log | Done | `ps02/ripple/propagate.py`, `ps02/views/my_work.py`, `ps02/views/proof.py` | Persisted in SQLite (`decisions`, `actions`, `events`, `proposals`, `emails`). |
| 1.7 | **Advanced**: Context-aware reasoning, dynamic impact analysis, feedback-driven coordination | Done | `ps02/ripple/understand.py`, `ps02/ripple/workflow.py`, `ps02/ripple/system.py` (`remind_overdue`) | Keyword + department playbook (offline deterministic; optional LLM hook off by default), pre-approval blast-radius preview, 24h reminders copying manager (skipping CC if uncleared). |

---

## 2. Live Unseen Benchmark Criteria — 10 Marks (Challenge Book pp.8, 16)

| # | Benchmark Criterion (Marks) | Status | Evidence file or command | Caveat / Notes |
|---|---|---|---|---|
| 2.1 | **Affected stakeholder accuracy (3 marks)** | Partial | `python -m ripple benchmark --out results/benchmark`, `ps02/results/benchmark/benchmark.json` | Recipient F1 = 1.000 (60/60 exact) against our independent rule-derived oracle. Caveat: official jury key is secret; alternative readings (e.g. excluding decider or adding decider's manager) are quantified in `ps02/docs/analysis/ambiguity-register.md`. |
| 2.2 | **Indirect impact discovery (2 marks)** | Partial | `python -m ripple show B008`, `ps02/results/exports/practice/decision_details.csv` | Work-item F1 = 1.000 (60/60 exact) against our independent oracle. Caveat: if the jury key excludes Closed work items from `work_item_ids`, 23/60 practice decisions differ (`Engine(..., open_work_only=True)`). |
| 2.3 | **Relevant action communication (2 marks)** | Done | `ps02/ripple/translate.py`, `ps02/results/workflow_demo/outbox/*.eml`, `pytest tests/test_language.py` | Department-specific task headline, steps, due date, and dependency path explanation per recipient. |
| 2.4 | **Reversal and draft handling (2 marks)** | Partial | `python -m ripple run --decisions tests/fixtures/jury_style_sample.csv --out results/exports/jury_style` | Tested sequentially in file order; handles drafts, reversals, blank `reverses_id` inferred from text, and unseen file formats (`.xlsx`/`.csv`/`.json`). Caveat: reversal of a draft returns empty sets by default (`reverse_draft_returns_scope=True` toggles alternative reading). |
| 2.5 | **Confidentiality / notification efficiency (1 mark)** | Done | `ps02/results/evaluation_report.md`, `pytest tests/test_ui_confidentiality.py tests/test_intake_scoring.py` | 0 leaks across all 60 practice decisions and all UI roles. Mean 3.68 of 30 notified across all 60 practice decisions (87.7% fewer people than a company-wide broadcast); drafts notify 0 of 30. |

---

## 3. Final Judging Rubric — 70 Marks (Challenge Book p.15)

| # | Judging Criterion (Marks) | Status | Evidence file or command | Caveat / Notes |
|---|---|---|---|---|
| 3.1 | **Functional completeness (15 marks)** | Done | `ps02/docs/analysis/traceability.md`, `python -m ripple report` (`24 of 24 scenarios pass`) | Covers all 5 expected capabilities plus all 3 advanced capabilities and four-eyes approval + email workflow. |
| 3.2 | **Engineering quality (15 marks)** | Done | `cd ps02 && python -m pytest -q` (199 passed), `python -m ripple selfcheck` (8/8 invariants) | Modular architecture, parameterised SQLite transactions, independent oracle, negative-control tests, 5,000-item scale test (~3 ms). |
| 3.3 | **Innovation (10 marks)** | Done | `ps02/ripple/understand.py`, `ps02/ripple/translate.py`, `ps02/ripple/selfcheck.py` | Plain-English sentence to department-tailored tasks & undo steps, path-level redaction, self-verifying runtime invariants, auto-adapting story tour. |
| 3.4 | **Live benchmark (10 marks)** | Partial | `python -m ripple run --decisions FILE --out OUT`, `python -m ripple score --key KEY` | Both CLI and UI (`Intake` page) run unseen files sequentially in <1 second and export `decision_outputs.csv` and `decision_details.csv`. Scored 1.000 against our own oracle; live unseen file will be supplied by jury. |
| 3.5 | **Industry applicability (5 marks)** | Done | `ps02/app.py`, `ps02/views/`, `ps02/docs/guide/PROJECT_GUIDE.txt` §10 | CRM-style decision pipeline (*Awaiting approval → In progress → Completed → Reversed*), role switching, audit CSV export, RFC-5322 `.eml` outbox. |
| 3.6 | **Reliability and security (5 marks)** | Done | `ps02/tests/test_ui_confidentiality.py`, `ps02/tests/test_audit_fixes.py`, `ps02/tests/test_ui_persistence.py` | Fail-closed visibility/clearance, secrets from env only, no real SMTP by default, email retry + crash recovery, SQLite-persisted UI ledger with confirmation reset, tolerant unseen-file loader. |
| 3.7 | **User experience (5 marks)** | Done | `cd ps02 && streamlit run app.py`, `ps02/results/screenshots/c01..c14` | Clean CRM workspace, concentric SVG ripple circles, one-click persona quick switch, guided tour, plain-language workbook validator. |
| 3.8 | **Technical defence (5 marks)**: explain trade-offs, limitations, and **individual contributions** | Human action | `ps02/docs/guide/PROJECT_GUIDE.txt` §§7, 10, 11; `ps02/docs/analysis/ambiguity-register.md`; `python scripts/contributions.py` | Trade-offs, limitations, and rule sensitivity are documented and quantified. **Human action required:** team members must fill in their rows in `ps02/README.md` and `ps02/docs/guide/PROJECT_GUIDE.txt` §11 and make commits under their own git identities. |

---

## 4. Required Submission Deliverables (Challenge Book p.16)

| # | Required Deliverable (p.16) | Status | Evidence file or command | Caveat / Notes |
|---|---|---|---|---|
| 4.1 | **Source repository** with runnable code and **commit history from the event window** | Human action | `git log`, `python scripts/contributions.py` | Runnable code and multi-commit history exist on branch `final-hardening`. **Human action required:** confirm whether to merge `final-hardening` or keep branch, confirm root scope (`ps03/`), and ensure each team member has commits under their own git identity. |
| 4.2 | **Working prototype** with setup instructions and a demo on released data | Done | `/README.md`, `ps02/README.md`, `ps02/docs/guide/DEMO_FALLBACK.md` | Launch with `streamlit run app.py`, unseen-file check (`python -m ripple preflight FILE`), final check (`python -m ripple submission-check`), plus terminal/artifact fallback plan (`docs/guide/DEMO_FALLBACK.md`). |
| 4.3 | **README / architecture**: scope, assumptions, data model, dependencies | Done | `/README.md`, `ps02/README.md`, `ps02/docs/planning/requirements.md`, `ps02/docs/planning/build-plan.md` | Verified automatically by `python -m ripple submission-check`. |
| 4.4 | **Evaluation evidence**: normal and failure scenarios, metrics, limitations | Done | `ps02/results/evaluation_report.md`, `ps02/run_tests.sh` | 24/24 executed scenarios (normal, draft/reversal, failure/edge), F1 metrics, notification efficiency, scale check, sensitivity table, and honest limitations. |
| 4.5 | **Contribution and disclosure**: individual roles; third-party libraries, models, tools, and reused code | Human action | `ps02/README.md`, `ps02/docs/guide/PROJECT_GUIDE.txt` §11, `python -m ripple submission-check` | Library table and AI tool disclosure (`ripple_graph.py` from Claude chat, Claude Code, Google Antigravity, no runtime AI model) are complete. **Human action required:** replace `TODO-HUMAN` rows in `ps02/README.md` and `ps02/docs/guide/PROJECT_GUIDE.txt` §11 with each member's name, role, and deliverables, then re-run `python -m ripple submission-check` until it exits 0. |

---

## 5. 8-Minute Demo Timing Breakdown (Challenge Book p.16)

| Segment | Allotted Time | Status | Script & Evidence | Caveat / Notes |
|---|---|---|---|---|
| Problem framing | 1 minute | Human action | `ps02/docs/guide/PROJECT_GUIDE.txt` §8 | Rehearse spoken transition from broadcast noise vs silent handoff misses. |
| Architecture overview | 1 minute | Human action | `ps02/README.md` Mermaid diagram, `ps02/docs/guide/PROJECT_GUIDE.txt` §8 | Explain two paths (direct benchmark engine vs propose/approve/email workflow) and rules R1–R5. |
| Live product walkthrough | 3 minutes | Human action | `ps02/docs/guide/PROJECT_GUIDE.txt` §8, `cd ps02 && streamlit run app.py` | Rehearse: Boss proposes refund decision -> Approver reviews preview & approves -> Support & Finance see distinct tasks -> Design sees nothing -> Support completes task -> Boss reverses -> Support gets UNDO -> Proof page shows 8/8 invariants & notification efficiency. |
| Live unseen test | 1 minute | Human action | UI `Intake` page or `python -m ripple run --decisions FILE --out results/jury` | Rehearse uploading/running unseen file and downloading `decision_outputs.csv` + `decision_details.csv`. |
| Jury Q&A and technical defence | 2 minutes | Human action | `ps02/docs/guide/PROJECT_GUIDE.txt` §10, `ps02/docs/analysis/ambiguity-register.md` | Each member must be ready to defend their own commits and explain rule sensitivity numbers. |
