# Hackathon-aleowara: INNOVEDAM 2026

**Submission: PS-02 "The Ripple Effect", folder [`ps02/`](ps02/).**

Ripple finds everyone a business decision affects (directly and indirectly), tells only them, shows each person only what they are cleared to see,
tracks who has acted, and unwinds it when the decision is reversed. It is rule-based and deterministic; no AI model runs inside the product.

<!-- HUMAN: confirm scope before submitting -->

## Run it (PS-02)

```bash
cd ps02
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py          # open http://localhost:8501
./run_tests.sh                # tests, benchmark and evaluation evidence into ps02/results/
```

First time in the app: **Home → Load the refund demo data → Quick switch: Boss → New decision**, type *"Reduce refund window to 14 days."*, or press **Guided tour**.
The app opens straight into the workspace in a labelled **solo demo mode** (one person plays every role, switched with the sidebar buttons). Real per-person logins are optional: see `ps02/README.md`.

## Where things are

```
.
├── README.md                     you are here
├── reference/                    the Challenge Book (the brief we follow)
└── ps02/                         the PS-02 submission
    ├── README.md                 scope, architecture, data model, assumptions, limitations
    ├── app.py, ui_common.py, views/   the workspace (Streamlit)
    ├── ripple/                   the engine: rules R1-R5, messages, approval, ledger, email
    ├── data/                     the released workbook (unchanged) and two demo variants
    ├── tests/                    pytest suites
    ├── results/                  generated evidence (test output, benchmark, evaluation report, screenshots)
    ├── scripts/                  data builders and analysis helpers
    └── docs/
        ├── guide/                project guide, demo fallback plan, submission checklist
        ├── planning/             requirements, build plan, design decision
        ├── analysis/             ambiguity register, traceability, refund-policy map
        └── presentation/         the slide deck (open index.html)
```

Start with [`ps02/README.md`](ps02/README.md). The requirement-by-requirement proof is [`ps02/docs/analysis/traceability.md`](ps02/docs/analysis/traceability.md),
the item-by-item status is [`ps02/docs/guide/SUBMISSION_CHECKLIST.md`](ps02/docs/guide/SUBMISSION_CHECKLIST.md), and the evidence is [`ps02/results/evaluation_report.md`](ps02/results/evaluation_report.md).

All data is synthetic. The PS-02 workbook used by the app is in `ps02/data/`.
