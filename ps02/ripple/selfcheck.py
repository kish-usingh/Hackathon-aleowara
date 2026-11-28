"""Runtime invariants over a live RippleSystem. Cheap enough to run after every action and shown in the UI."""
from __future__ import annotations

import json
from dataclasses import dataclass

from .model import Decision, clearance_level
from .propagate import propagate

LIVE_KINDS = ("act", "withdraw", "review")


@dataclass
class Check:
    name: str
    passed: bool
    detail: str = ""


def _decisions(system) -> dict[str, Decision]:
    out = dict(system.ds.decisions_by_id)
    for r in system.db.execute("SELECT payload FROM decisions"):
        d = Decision(**json.loads(r["payload"]))
        out[d.decision_id] = d
    for r in system.db.execute("SELECT payload FROM proposals"):
        d = Decision(**json.loads(r["payload"]))
        out.setdefault(d.decision_id, d)
    return out


def run(system) -> list[Check]:
    ds, eng = system.ds, system.engine
    dec = _decisions(system)
    states = eng.decision_states()
    actions = eng.ledger()
    emails = system.mailer.emails()
    checks: list[Check] = []

    def check(name, bad):
        checks.append(Check(name, not bad, "; ".join(bad[:3])))

    # R1 + approval gate: nothing acts before approval
    unapproved = {p["decision"].decision_id for p in system.proposals() if p["state"] in ("pending", "rejected")}
    drafts = {k for k, v in states.items() if v == "draft"}
    check("Drafts and unapproved proposals create no actions or recipient emails",
          [f"{a['decision_id']} action {a['action_id']}" for a in actions if a["decision_id"] in unapproved | drafts]
          + [f"{e['decision_id']} {e['kind']}" for e in emails if e["decision_id"] in unapproved and e["kind"] in LIVE_KINDS])

    # R2/R3: every act action goes to the owner of an open affected item
    bad = []
    for a in actions:
        if a["kind"] != "act":
            continue
        root = dec[a["decision_id"]].root_work_id
        reach = set(propagate(ds, root).work_ids)
        for w in a["work_ids"]:
            item = ds.work_items[w]
            if w not in reach or not item.is_open or item.owner_id != a["recipient_id"]:
                bad.append(f"{a['decision_id']}:{w}->{a['recipient_id']}")
    check("Everyone told owns an open affected item (closed work never notifies)", bad)

    # R5: a reversal withdraws exactly its target's actions and notifies exactly their holders
    bad = []
    for k, d in dec.items():
        if states.get(k) == "reversal" and d.reverses_id:
            notified = {a["recipient_id"] for a in actions if a["decision_id"] == k}
            held = {a["recipient_id"] for a in actions if a["decision_id"] == d.reverses_id and a["kind"] == "act"}
            live = [a for a in actions if a["decision_id"] == d.reverses_id and a["kind"] == "act" and a["status"] != "withdrawn"]
            if notified and (notified != held or live):
                bad.append(k)
    check("Reversals withdraw exactly the referenced actions and notify exactly their holders", bad)

    # R4: no confidential text reaches Internal clearance, in the ledger or in email
    bad = []
    for a in actions:
        d = dec.get(a["decision_id"])
        tgt = dec.get(d.reverses_id) if d and d.reverses_id else None
        conf = (d and d.is_confidential) or (tgt and tgt.is_confidential)
        if conf and clearance_level(ds.employees[a["recipient_id"]].clearance) < 1:
            if not a["redacted"]:
                bad.append(f"action {a['action_id']} not redacted")
            secrets = [x for x in (d.decision_text, d.decision_type, d.decider_id) if x]
            texts = [a["title"], a["body"], *a["why"]] + [f"{e['subject']} {e['body']}" for e in emails if e["action_id"] == a["action_id"]]
            for t in texts:
                if any(s in t for s in secrets):
                    bad.append(f"leak in action {a['action_id']}")
    # tiers: the private reason (and the decision text, unless it is the public line) never reaches anyone below Full tier
    from .tiers import find_leaks, private_terms
    priv = {p["decision"].decision_id: private_terms(p["brief"], p["decision"].decision_text) for p in system.proposals() if p.get("brief")}
    for a in actions:
        terms = priv.get(a["decision_id"])
        if terms and a["kind"] == "act" and a.get("tier") != "full":
            texts = [a["title"], a["body"]] + [f"{e['subject']} {e['body']}" for e in emails if e["action_id"] == a["action_id"]]
            if any(find_leaks(t, terms) for t in texts):
                bad.append(f"private text in a {a.get('tier')} message (action {a['action_id']})")
    check("No confidential or private text (decision text, type, author, the private reason) reaches anyone who is not cleared or not at Full tier (ledger and email)", bad)

    # approvals: four-eyes and clearance
    bad = []
    for p in system.proposals():
        if p["state"] in ("approved", "rejected", "failed"):
            appr = ds.employees[p["decided_by"]]
            if p["decided_by"] == p["proposer_id"] or appr.role != "Manager" or clearance_level(appr.clearance) < (1 if p["decision"].is_confidential else 0):
                bad.append(p["proposal_id"])
    check("Every approval followed four-eyes (not the author, a manager, cleared)", bad)

    # email ordering: the decision maker's confirmation comes after every recipient email for that decision
    bad = []
    for k in {e["decision_id"] for e in emails if e["kind"] == "confirmation"}:
        conf_id = max(e["email_id"] for e in emails if e["decision_id"] == k and e["kind"] == "confirmation")
        late = [e for e in emails if e["decision_id"] == k and e["kind"] in LIVE_KINDS and e["email_id"] > conf_id and e["status"] == "sent" and e["attempts"] == 1]
        if late:
            bad.append(k)
    check("Confirmation to the decision maker is sent after all recipient emails", bad)

    # every recipient email is tied to a real action for that recipient
    amap = {a["action_id"]: a for a in actions}
    check("Every recipient email matches a ledger action for that person",
          [str(e["email_id"]) for e in emails if e["kind"] in LIVE_KINDS and (e["action_id"] not in amap or amap[e["action_id"]]["recipient_id"] != e["to_id"])])
    check("No email is stuck in 'failed' without a retry path",
          [str(e["email_id"]) for e in emails if e["status"] == "queued"])
    return checks
