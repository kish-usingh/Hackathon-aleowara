# Decision: which INNOVEDAM 2026 track to pick

Generated 2026-11-28 from the challenge book only (participant workbooks not yet received).
Design docs per track: `ps01-missing-context.md`, `ps02-ripple-effect.md`,
`ps03-unwritten-process.md`, `ps04-before-it-breaks.md`.

## Facts that apply to every track
- Same 100-mark evaluation for all four tracks. Each track has a 10-mark benchmark, which falls
  inside the 10-mark live benchmark of the final 70.
- Ties are broken on functionality, then engineering quality, then live benchmark.
- The live test uses unseen inputs. A system that only works on the practice data loses
  "unseen data" marks in every track.
- No paid API. Local execution is fine.

## Side-by-side

| | PS-01 Missing Context | PS-02 Ripple Effect | PS-03 Unwritten Process | PS-04 Before It Breaks |
|---|---|---|---|---|
| Core technique | Retrieval + rule resolution | Graph traversal + state machine | Event-log processing (pandas) | Graph traversal + risk rules |
| How the jury scores it | Free-text answers vs key | Set F1 (recipients, work items) | Exact path, minutes, longest wait | Component/risk pairs |
| How objective the score is | Low-medium | High | High | High |
| Hardest part | Not leaking restricted data; as-of time | Reversals across sequential tests | Exact ordering of shuffled events | Edge direction; cycles; risk rules |
| Need for AI | Tempting, optional | None | None | None |
| Likely crowding | Very high (RAG chatbots) | Medium | Medium | Medium |
| Room for innovation | Medium (everyone does RAG) | Medium ("why am I notified") | High (evidence ledger) | Medium-high (uncertainty + paths) |
| Industry story | Strong | Weakest (book admits it) | Strong (Celonis, Microsoft, NTT) | Strong (GitHub, Cloudflare outages) |
| Extra choice | None | None | Pick 1 of 4 domains | None |
| Work already done | None | None | Requirements + design + roast | None |

## Risk to the live benchmark (10 marks) for a competent 4-person team
- PS-02, PS-04: low. Rules are given; F1 is easy to self-check on practice data.
- PS-03: low-medium. Objective too, but exact path match punishes one ordering bug.
- PS-01: medium-high. Free-text correctness and one-leak-zeroes-the-case.

## Recommendation
**PS-03**, with **PS-02** as the runner-up.

Why PS-03: its benchmark is as objective as PS-02 or PS-04, and it has the clearest innovation
story (the evidence ledger answers the "evidence vs. assumptions" clause most teams will ignore).
It is pandas work a first/second-year team can test by hand. You also already have the
requirements breakdown and roast.

Pick **PS-02** instead if the team is more comfortable with graph or backend logic than with data
analysis. It has the most predictable benchmark of the four, but its innovation story is weaker.

Avoid **PS-01** unless someone on the team has built retrieval systems before. It is the most
crowded track and the hardest to score high on.

**PS-04** is a good choice for a team with backend or DevOps interest. It is technically close
to PS-02, so choose between them on which story you can tell better.

## How to decide in 15 minutes
1. Each member reads the "Roast" and "What Makes This Cool" sections of the four docs (5 min).
2. Each member scores every track 1-5 on: "I can build my part of this", "I can defend this to
   judges", "I'm excited by this" (5 min).
3. Pick the highest total; break ties with the benchmark-risk list above (5 min).
4. Register the track (and for PS-03, the domain) with the organizers, then get the participant ZIP.

## What the independent gstack review found (1 round per track)
Every draft scored 6/10. The blocking findings are recorded in each doc's "Reviewer Concerns"
section and will be fixed for the chosen track once its workbook is read.

| Track | Blocking | Hardest traps the review surfaced |
|---|---|---|
| PS-01 | 9 | Role must never come from query text; cited rationale/timeline records can leak restricted content; status must be time-varying for as-of queries; unseen free-text queries need a parser that generalizes |
| PS-02 | 8 | Reversal semantics (withdraw vs. revise, who is notified); draft->approved->reversed transitions; redaction needs an access model and must cover the path explanation; one consolidated notification per person |
| PS-03 | 13 | Public data may ship no answer key, so self-benchmark needs hand-labels; tie-break and start/complete pairing must be committed; incomplete and overlapping cases need defined outputs; every label needs a harm class |
| PS-04 | 9 | Multiple paths to a component: keep the worst risk, not the first found; telemetry edges need a direction and type; risk vs. confidence must be separate; unknown change types need a fallback |

Common to all four: **build a batch mode** that reads the jury's input file and writes
machine-checkable output (CSV/JSON). A UI-only system makes the live test slow and error-prone.

PS-03 has the most blocking findings. That reflects how much detail it needs about the data, not
a weaker idea: almost all 13 are answered by the workbook README tab.

## Blocking for any track
The participant ZIP from the organizers (Excel workbooks with README tabs). Every design doc has
open questions that only the workbook answers.
