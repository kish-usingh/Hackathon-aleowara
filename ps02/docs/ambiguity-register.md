# Ambiguity register: every unclear case in the PS-02 rules, our decision, and the risk

Purpose: the jury scores our two output sets (work items, people) against a secret key. Where the Challenge Book or the workbook `Rules` sheet is silent or open to two readings,
we chose one, wrote it down, measured how much it matters, and isolated it in code so it can change in one place.
This document is **transparency, not a claim that our readings are right.** Only the organizers can say that.

Numbers come from `python scripts/ambiguity_analysis.py` (output saved in `results/ambiguity_analysis.txt`, run on 2026-11-28 against the 60 practice decisions).
A decision counts as "changed" if its work-item set **or** its recipient set would differ from ours.
For a file you have not seen, `python -m ripple preflight FILE` (also shown on the Intake file tab) computes how many of ITS decisions depend on each reading below. There are 54 approved decisions with a scope (6 are reversals) and 6 drafts.

## The rules as written (workbook `Rules` sheet)

| Rule | Text |
|---|---|
| R1 | Only approved decisions trigger actions. |
| R2 | Follow prerequisite to dependent transitively; include root. |
| R3 | Notify distinct owners of open affected work; traverse closed work but do not notify its owner for that item. |
| R4 | Confidential decisions are redacted for Internal clearance; provide safe action context. |
| R5 | Reversals withdraw/review actions of referenced decision using same affected scope. |

Book, p.8: *"Compare recipient and work-item sets with the key; inspect redacted content and action status."* Book, p.16: *"F1 = 2PR/(P+R), both-empty counts as correct."*

## Summary, ordered by how much it could matter

| ID | Ambiguity | Our decision | Practice decisions that would change under the alternative | Marks exposed | Question |
|---|---|---|---|---|---|
| A | Are **closed** work items in the work-item set? | Yes: root plus every transitive dependent, open or closed | **23 of 54** | stakeholder accuracy (3), indirect impact (2) | Q1 |
| B | Is the **decision maker** a recipient when they own an open affected item? | Yes (R3 is literal) | **52 of 54** | stakeholder accuracy (3) | Q2 |
| E | What does a reversal of a **draft, unknown, already-reversed or reversal** target return? | Empty sets, nothing sent | 0 of 54 here; unknown in the unseen 12 | reversal and draft handling (2) | Q4 |
| I | What does a **draft** return? | Empty sets (R1) | 0 (drafts are 6 of 60 and we return empty) | reversal and draft handling (2) | Q3 |
| J | Does a **Confidential work item** under an *Internal* decision need redaction? (R4 names decisions only) | No for the sets; we mask other teams' confidential item names in the path text | 21 of 54 chains include such an item; sets unaffected | confidentiality (1) | Q5 |
| K | Is the decision **type** (e.g. "Suspend") part of the "safe action context"? | No: type, text and author are hidden | message content only, sets unaffected | confidentiality (1), communication (2) | Q5 |
| D | A **closed root**: is its owner notified? | No (R3), but the root stays in the item set | 2 of 54 (B028, B031) | stakeholder accuracy (3) | Q1 |
| C | Is the decision maker's **manager** added? | No (no rule mentions managers) | 54 of 54 | stakeholder accuracy (3) | Q2 |
| F | **File order** or timestamp order? | File order ("test sequentially") | 0 of 54 (the two orders are identical here) | reversal handling (2) | Q6 |
| G | A reversal listed **before** its target | Rejected, unless the target is a published practice decision (then replayed first) | 0 of 54 | reversal handling (2) | Q6 |
| H | Reversal recipients: the target's recipients, or only those who still hold a live action? | The target's recorded recipients | 0 (every reversal here targets an untouched decision) | reversal handling (2) | Q4 |

Ranking by exposure: **A and B are the two questions worth asking first.** B is the largest on paper (52 of 54) but the literal reading of R3 strongly supports ours; A is the genuine open question.

## Details

### A. Closed work items in the work-item set (23 of 54 would change)
- **Text:** R2 "include root"; R3 "notify distinct owners of **open affected work**; **traverse** closed work but do not notify its owner for that item."
- **Why it is open:** "open affected work" implies affected work also contains non-open items, and "traverse" means the walk continues through closed work. But the book never says whether the *key's work-item set* lists closed items.
- **Our decision:** the affected set is the root plus every transitive dependent, open or closed. Example: B029 starts at W048 (Open) and reaches W049 (Closed); we return `{W048, W049}` and notify only W048's owner.
- **Alternative:** the key lists only open items (`{W048}`), so the closed ones are traversed but not listed.
- **If wrong:** on the 23 affected decisions (B004, B008, B010, B012, B017, B022, B023, B028, B029, B030, B031, B033, B034, B035, B041, B044, B046, B047, B052, B053, B056, B057, B058) our work-item set has extra items, so precision of the work-item set drops. Recipient sets are unaffected.
- **Where to change:** `Engine._apply` in `ripple/intake.py` (the item list stored and returned as `impact.work_ids`). Reversals reuse the stored list, so one change covers both.
- **Tests that encode our reading (update them deliberately, never weaken):** `tests/test_propagate.py::test_closed_work_traversed_but_owner_not_notified`, `ripple/evaluate.py::oracle` (the independent oracle), evaluation scenario N3.

### B. The decision maker as a recipient (52 of 54 would change)
- **Text:** R3 only. No rule excludes anyone.
- **Fact about the data:** the decision maker owns an open affected item in **52 of the 54** decisions (they are almost always the owner of the root item). So this reading changes nearly everything if the key excludes them.
- **Our decision:** included, because R3 says "distinct owners of open affected work" and the decider is such an owner. We think a key generated from R3 includes them.
- **Alternative:** the decision maker already knows, so they are not "notified".
- **If wrong:** recipient F1 would drop on almost every decision (one extra person in sets of about 4).
- **Where to change:** `propagate.recipients_of` in `ripple/propagate.py` (skip the decider). The decider is known from the decision.
- **Test:** `tests/test_intake.py::test_approved_creates_one_consolidated_action_per_recipient`, plus the oracle.

### C. The decision maker's manager (54 of 54 would change)
- **Text:** nothing mentions managers in the rules. **Decision:** not added. Very unlikely to be intended; listed for completeness. Managers are only copied on reminders.

### D. A closed root
- **Text:** R2 "include root"; R3 "do not notify its owner for that item." **Decision:** the root is in the item set, its owner is not notified. 2 decisions (B028, B031). Covered by Q1.

### E and H. Reversals of unusual targets
- **Text:** R5 "withdraw/review actions of referenced decision using same affected scope."
- **Our decisions:** a reversal returns the referenced decision's work items and recipients. A reversal of a **draft** (no actions exist), of an **already-reversed** decision, of **another reversal**, or of an **unknown** decision returns empty sets and sends nothing. Nothing crashes.
- **Why empty:** R5 withdraws *actions*; a draft never created any (R1). The book's "both-empty counts as correct" rule exists precisely because keys contain empty sets.
- **If wrong:** the 12 unseen decisions may include one of these cases; none exists in the practice set (0 of 54), so we cannot measure it.
- **Where to change:** `Engine._reversal` in `ripple/intake.py`.
- **Tests:** `test_reversal_of_draft_target_is_noop`, `test_double_reversal_is_noop`, `test_reversal_of_reversal_is_noop`, `test_reversal_of_unknown_target_rejected_then_retry_works` in `tests/test_intake.py`.

### I. A draft
- **Text:** R1. **Decision:** empty work-item set, empty recipient set, no action, nothing logged as an action. Supported by the book's both-empty rule. Evidence: `tests/test_intake.py::test_draft_produces_nothing`.

### J and K. What "redacted" and "safe action context" mean
- **Text:** R4 "redacted for Internal clearance; provide safe action context." The book also says the jury will "inspect redacted content."
- **Our decision:** an Internal-clearance recipient of a Confidential decision gets their own work item, its due date, their manager as contact, and a department-flavoured instruction ("hold any customer-facing change tied to this work"). The decision **text, type and author, and other teams' confidential work-item names, are hidden**, including inside the "why am I getting this" path.
- **Open points:** (1) whether the decision *type* is safe to show; (2) whether a Confidential **work item** under an **Internal** decision needs redaction, which R4 does not mention (21 of 54 decision chains include such an item).
- **Risk:** these affect the redacted message content only, never the two scored sets. Being stricter protects the confidentiality mark but may cost a little on "relevant communication" if the jury expected the type to be visible.
- **Where to change:** `ripple/governance.py` (`render`, `_label`, `_path_text`).
- **Tests:** `tests/test_governance.py::test_no_confidential_leak_to_internal_clearance`, `tests/test_ui_confidentiality.py`.

### F and G. Order
- **Text:** "Test sequentially so reversal references exist." **Decision:** file order by default; `--by-time` and an Intake checkbox switch to timestamp order. In the practice file the two orders are identical and no reversal precedes its target. If a reversal arrives before a target the ledger has not seen, a published practice decision is replayed first; anything else is rejected, not guessed.

### Smaller choices (no question needed)
- **"Open" means any status that is not closed/done/complete(d)/cancelled/resolved.** The practice data has only Open and Closed.
- **Recipients are owners only,** never team members or managers (R3).
- **Repeated approval of the same decision ID is idempotent.** The practice set has seven work items that several approved decisions point at (for example W002: B001, B013, B037); each is independent, and a reversal touches only its own target.
- **Missing visibility is treated as Confidential; unknown clearance as Internal** (fail closed).
- **Acknowledgement statuses** (the book says only "track acknowledgement or pending action"): `pending`, `acknowledged`, `done`, `withdrawn`.

## Questions for the organizers (ready to send; each is answerable yes or no)

Record each answer in the table below. If an answer changes a reading, change **one place** in the code, update the tests that encoded the old reading **deliberately** (do not weaken them), and re-run `./run_tests.sh`.

1. **Closed work.** For B029 (W048 Open, its dependent W049 Closed), is the key's work-item set `{W048, W049}` or `{W048}`? More generally, does the key list closed items that the traversal passes through, and a closed root? *(Reading A and D, 23 + 2 practice decisions.)*
2. **The decision maker.** B001's decision maker E006 owns open affected item W002. Is E006 in the recipient key? *(Reading B and C, up to 52 practice decisions.)*
3. **Drafts.** For a Draft decision, are both key sets empty?
4. **Reversals.** Is a reversal's key the referenced decision's full work-item set and recipients? And what is the key when the target is a draft, unknown, already reversed, or itself a reversal?
5. **Redaction.** For an Internal-clearance recipient of a Confidential decision: (a) may the decision *type* (for example "Suspend") be shown as safe action context? (b) does a Confidential *work item* under an *Internal* decision need redaction?
6. **Order.** Are the unseen decisions run in file order or timestamp order?
7. **Schema.** Is the unseen file exactly the `Decisions` sheet columns, with `reverses_id` filled for every reversal?

| # | Date asked | Asked of | Answer | Code changed? |
|---|---|---|---|---|
| 1 | `TODO-HUMAN` | `TODO-HUMAN` | `TODO-HUMAN` | `TODO-HUMAN` |
| 2 | `TODO-HUMAN` | `TODO-HUMAN` | `TODO-HUMAN` | `TODO-HUMAN` |
| 3 | `TODO-HUMAN` | `TODO-HUMAN` | `TODO-HUMAN` | `TODO-HUMAN` |
| 4 | `TODO-HUMAN` | `TODO-HUMAN` | `TODO-HUMAN` | `TODO-HUMAN` |
| 5 | `TODO-HUMAN` | `TODO-HUMAN` | `TODO-HUMAN` | `TODO-HUMAN` |
| 6 | `TODO-HUMAN` | `TODO-HUMAN` | `TODO-HUMAN` | `TODO-HUMAN` |
| 7 | `TODO-HUMAN` | `TODO-HUMAN` | `TODO-HUMAN` | `TODO-HUMAN` |

## If the organizers cannot answer before the live test

We run with the decisions above. In the demo, say so openly: *"Here are the seven places the rules leave room. We chose a reading for each, measured what it would change, and isolated it in one function."*
That is a stronger technical defence than pretending the rules were unambiguous. The two worth being ready to discuss are **A** (closed items in the work-item set) and **B** (the decision maker as a recipient).
