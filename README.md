# Ripple: PS-02 The Ripple Effect (INNOVEDAM 2026)

When a business decision is made, Ripple discovers every direct and indirect work item and stakeholder it affects across interconnected teams, notifies only the responsible owners of open work, redacts confidential context for recipients without clearance, tracks acknowledgement and completion, and unwinds or revises actions when a decision is reversed.
It provides both a deterministic rule engine (R1–R5) for batch/benchmark evaluation and a CRM-style workspace UI with a four-eyes approval gate, department-tailored tasks, and simulated email delivery.
Everything runs locally offline on standard Python and SQLite with no paid APIs or external models required.

**Submission: PS-02, folder `ps02/`**

## Quick start

```bash
cd ps02
python3 -m venv .venv && source .venv/bin/activate      # or reuse ../.venv
pip install -r requirements.txt
streamlit run app.py                                    # launches workspace UI at http://localhost:8501
./run_tests.sh                                          # runs pytest + benchmark + evaluation evidence into results/
```

Or run the one-command launcher from inside `ps02/`:

```bash
cd ps02
./demo.sh
```

## Repository layout

| Path | Description |
|---|---|
| [`ps02/`](ps02/) | **PS-02 submission ("The Ripple Effect")** — deterministic rule engine, SQLite ledger, Streamlit CRM UI, CLI, tests, and generated evaluation evidence |
| [`ps02/README.md`](ps02/README.md) | PS-02 architecture, scope, data model, assumptions, limitations, dependencies, and disclosure |
| [`ps02/PROJECT_GUIDE.txt`](ps02/PROJECT_GUIDE.txt) | Full system guide, CLI reference, 8-minute demo script, data-change playbook, and defence Q&A |
| [`ps02/docs/ps02-traceability.md`](ps02/docs/ps02-traceability.md) | Clause-by-clause traceability from the INNOVEDAM 2026 Challenge Book to code and tests |
| [`ps02/results/evaluation_report.md`](ps02/results/evaluation_report.md) | Executed evaluation report (normal, draft/reversal, and failure/edge scenarios, metrics, sensitivity analysis) |
| `ps03/`, root `app.py`, `docs/designs/`, root `tests/`, root `scripts/` | Other-track work, **not part of this submission** |

> Note: `ps03/`, the root `app.py` and `docs/designs/` are other-track work, **not part of this submission**.
<!-- HUMAN: confirm scope before submitting -->
