# The refund-policy demo map: every link, and why it is real

`data/PS02_refund_policy_demo.xlsx` = the official workbook plus one hand-designed program, **P013 "Refund policy change"** (13 work items, 13 dependency links, 9 teams).
Built by `scripts/make_refund_policy_demo.py`. The official rows are copied unchanged. **For demos only: never use it for scoring.**

## Why this exists
A demo map that is too simple shows two teams and looks boring. One that is too tangled makes no sense. Second-order effects ("Marketing is affected because the website page is affected,
because Legal's terms changed") only look right if the links are right. So each link below was checked on paper with one question:
**"If the refund window changes, does this team really have to do something, and does it have to wait for that team first?"**

The decision: **"Reduce refund window to 14 days."** It starts at **W121 Refund policy**, owned by the Finance Manager.

## The work items

| Item | Deliverable | Team | Owner | Status | Why this team is here |
|---|---|---|---|---|---|
| W121 | Refund policy | Finance | E019 (manager) | Open | The decision is about this: Finance owns the policy |
| W122 | Customer terms | Legal | E023 | Open | The terms state the refund window in writing |
| W123 | Refund provision | Finance | E020 | Open | Finance sets money aside for refunds; a shorter window changes how much |
| W124 | Refund rule in checkout | Engineering | E005 | Open | The cut-off day is enforced in code |
| W125 | Fraud rule review | Security | E029 | Open | A shorter window changes when refund abuse happens |
| W126 | Help articles | Support | E017 | Open | Articles quote the legal wording |
| W127 | Support macros | Support | E018 | Open | Canned replies describe how the system behaves; a second Support person, so two people in one team get different messages |
| W128 | Website policy page | Design (the "website team") | E008 | Open | The public page republishes the terms |
| W129 | Returns handling | Operations | E026 | Open | The returns desk accepts or refuses returns by the system rule |
| W130 | FAQ and campaign copy | Marketing | E012 | Open | Copy points readers to the website page |
| W131 | Sales collateral | Sales | E014 | Open | Decks link to the website page |
| W132 | Restocking plan | Operations | E027 | **Closed** | Already finished, so its owner is **never told**; a reversal never touches them either |
| W133 | Quarterly forecast | Finance | E021 | Open | The provision feeds the forecast |

## The links (prerequisite first, then the item that has to wait for it)

| # | Link | The paper check | Ring of the dependent |
|---|---|---|---|
| 1 | W121 → W122 | Legal cannot finish the terms until Finance has set the policy | 1 |
| 2 | W121 → W123 | The provision cannot be recalculated before the policy is fixed | 1 |
| 3 | W121 → W124 | Engineering cannot code the cut-off before the policy says what it is | 1 |
| 4 | W124 → W125 | Security reviews the fraud rule once the system rule exists, not before | 2 |
| 5 | W122 → W126 | Support copies the wording of the final terms | 2 |
| 6 | W124 → W127 | Macros describe real system behaviour, so they wait for the rule | 2 |
| 7 | W126 → W127 | Macros reuse the help-article wording (a second route to W127: the **shortest** path, ring 2, is the one shown) | 3 (shortest is 2) |
| 8 | W122 → W128 | The website page republishes the terms | 2 |
| 9 | W124 → W129 | The returns desk follows the live system rule | 2 |
| 10 | W123 → W133 | The forecast uses the provision | 2 |
| 11 | W128 → W130 | Marketing copy links to the website page | 3 |
| 12 | W128 → W131 | Sales decks link to the website page | 3 |
| 13 | W129 → W132 | The restocking plan follows returns handling (already closed) | 3 |

## What the map gives the demo

| Ring | Who | Default tier |
|---|---|---|
| 0 | Finance Manager (root) | Full context if marked |
| 1 | Legal, Finance (provision), Engineering | Need to act |
| 2 | Security, Support (two people), Design (website), Operations, Finance (forecast) | Need to act |
| 3 | Marketing, Sales | **FYI only** (one line) |
| 3 | Operations (E027, closed) | **Never told** |

12 of 30 people are told; 18 are left alone. The head of Finance is marked full context, so they see the private reason and the numbers; Support and the website team see what changed, the start date and their steps; Marketing sees one line.
On a reversal: someone who finished gets an UNDO task, someone who has not started gets a short stop notice, Marketing and Sales get one line, and E027 gets nothing.

## Check it yourself
`python -m ripple check-data data/PS02_refund_policy_demo.xlsx` (clean), then in the app: **Data & scoring → Use the refund policy demo data**.
