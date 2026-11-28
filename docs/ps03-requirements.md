# PS-03 The Unwritten Process: must-implement requirements

Source: `INNOVEDAM_2026_Challenge_Book.pdf` (pages 9-11, 15-17). INNOVEDAM 2026,
28-29 November 2026, 24-hour hackathon, Vedam School of Technology, Pune.

## Dataset (pick ONE scenario, record it with the organizers)

| Scenario | Workbook | Cases | Events |
|---|---|---|---|
| Client delivery | `PS03_1_Client_Delivery.xlsx` | 125 | 2,006 |
| Procure-to-pay | `PS03_2_Procure_to_Pay.xlsx` | 125 | 2,022 |
| IT incident management | `PS03_3_IT_Incident.xlsx` | 125 | 1,978 |
| Employee onboarding | `PS03_4_Employee_Onboarding.xlsx` | 125 | 1,990 |

- 30 actors per scenario. Synthetic data with deterministic injected conditions.
- Each workbook has a README tab: joins, conventions, policy, row counts. Read it first.
- Events are **shuffled lifecycle events** (expect start/complete per activity), so both
  waiting time and processing time can be computed.
- The workbook carries the standard SOP **and authorized alternative SOPs**.

## Functional minimums (all five are required)

| Capability | Must demonstrate |
|---|---|
| Process discovery | Reconstruct activity sequences from shuffled lifecycle event logs |
| Conformance | Compare observed paths with the standard AND authorized alternative SOPs |
| Bottleneck analysis | Waiting time and processing time; repeat work; missing controls |
| Operational intelligence | Explain findings with event evidence; no unsupported causal claims |
| Optimization | Recommend changes, quantify potential benefit, **handle new cases** |

Entry level: group by case, sort timestamps, visualize paths, queue times.
Advanced: variants, conformance, improvement modeling from event statistics.

## Jury live test (unseen data)

- 25 unseen cases from our chosen scenario, given as input tabs at judging time,
  same input schema as the public workbook.
- Case mix: standard, repeat approval, missing control, rework, approved fast path,
  queue delay, incomplete (still in progress), combined variants.
- Scored against a hidden key on: **exact ordered activity path**, **elapsed minutes**
  (from supplied timestamps), **longest wait** (which step).
- So the tool must ingest a new file of the same schema and output, per case:
  ordered path, elapsed minutes, longest-wait step, deviation labels.

## Scoring

PS-03 benchmark (10): workflow reconstruction 3, deviation + bottleneck detection 2,
evidence-based optimization 2, unseen data adaptability 2, explainability 1.

Overall 100: Checkpoint 1 = 10 (problem understanding 3, approach 3, architecture 2,
feasibility 2). Checkpoint 2 = 20 (core functionality 6, technical implementation 5,
integration 4, testing 3, contribution 2). Final = 70 (functional completeness 15,
engineering quality 15, innovation 10, live benchmark 10, industry applicability 5,
reliability + security 5, UX 5, technical defence 5).
Tie-break order: functionality, engineering quality, live benchmark.

## Required submission

- Source repo with runnable code and commit history from the event window.
- Working prototype, local or hosted, setup instructions, demo on released data.
- README / architecture: scope, assumptions, data model, dependencies.
- Evaluation evidence: normal and failure scenarios, metrics, limitations.
- Contribution and disclosure: individual roles; third-party libraries, models,
  tools (including Claude Code / gstack) and reused code.

## Demo (8 minutes)

1 min problem and value, 1 min architecture, 3 min live demo, 1 min unseen test,
2 min jury questions.

## Rules

- Working solution, not a pitch deck or chat-only interface. Any stack; AI optional.
- No paid API, hardware or live enterprise account required. Local execution is fine.
- Synthetic data only; do not present results as real business performance.
