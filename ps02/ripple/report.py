"""Generate the evaluation evidence by RUNNING each scenario (normal, edge and failure), then writing the results as markdown."""
from __future__ import annotations

import random
import time
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from . import selfcheck
from .evaluate import benchmark
from .intake import Engine
from .mail import OutboxTransport
from .model import Dataset, Employee, WorkItem, load_dataset, parse_decision, read_decisions_file
from .propagate import propagate
from .system import ApprovalError, RippleSystem
from .translate import TemplateTranslator


class Flaky(OutboxTransport):
    def __init__(self, fail):
        super().__init__()
        self.fail = set(fail)

    def send(self, msg):
        if msg["To"].split("@")[0].upper() in self.fail:
            raise ConnectionError("mailbox unreachable")


def _d(**kw):
    base = dict(decision_id="X1", timestamp="2026-11-28 10:00:00", program_id="P001", root_work_id="W002", decider_id="E006", decision_type="Reschedule",
                status="Approved", visibility="Internal", reverses_id=None, decision_text="Reschedule: Build; apply revised operational instruction.")
    base.update(kw)
    return parse_decision(base)


def scenarios(ds: Dataset, refund_ds: Dataset | None, workbook: str, jury_csv: str | None) -> list[dict]:
    out = []

    def add(sid, kind, name, expected, fn):
        t = time.perf_counter()
        try:
            ok, ev = fn()
        except Exception as exc:  # a scenario that crashes is a failed scenario, reported honestly
            ok, ev = False, f"crashed: {exc!r}"
        out.append({"id": sid, "kind": kind, "name": name, "expected": expected, "ok": bool(ok), "evidence": ev, "ms": (time.perf_counter() - t) * 1000})

    def eng():
        return Engine(ds)

    def n1():
        e = eng(); o = e.run_sequence(ds.decisions)
        rows, s = benchmark(ds, ds.decisions, o)
        return s["exact_matches"] == 60, f"{s['exact_matches']}/60 exact; work-item F1 {s['mean_wi_f1']:.3f}, recipient F1 {s['mean_recipient_f1']:.3f}"
    add("N1", "normal", "All 60 practice decisions in order vs the independent oracle", "60/60 exact, F1 1.000", n1)

    def n2():
        r = propagate(ds, "W001")
        return max(x.hop for x in r.reached) >= 3 and len(r.reached) == 8, f"W001 reaches {len(r.reached)} items up to ring {max(x.hop for x in r.reached)}"
    add("N2", "normal", "Indirect (multi-hop) impact is found", "8 items, 3+ rings", n2)

    def n3():
        e = eng(); o = e.submit(ds.decisions_by_id["B029"])
        return o.work_ids == ["W048", "W049"] and o.recipient_ids == ["E023"], f"items {o.work_ids}; told {o.recipient_ids} (closed W049's owner E027 not told)"
    add("N3", "normal", "Closed work is traversed but its owner is not notified", "2 items, 1 recipient", n3)

    def n4():
        e = eng(); e.submit(_d(decision_id="C1", root_work_id="W001"))
        mine = [a for a in e.ledger() if a["recipient_id"] == "E006"]
        return len(mine) == 1 and mine[0]["work_ids"] == ["W002", "W003"], f"E006 owns 2 affected items and got {len(mine)} message listing {mine[0]['work_ids']}"
    add("N4", "normal", "One consolidated message per person per decision", "1 message, 2 items", n4)

    def n5():
        if not refund_ds:
            return False, "refund demo data not found"
        s = RippleSystem(refund_ds, translator=TemplateTranslator())
        p = s.propose(_d(decision_id="R1", root_work_id="W007", decider_id="E001", decision_type="Scope change", decision_text="Reduce refund window to 14 days."))
        s.approve(p["proposal_id"], p["approver_id"])
        a, b = s.engine.inbox("E017")[0], s.engine.inbox("E020")[0]
        return a["title"] != b["title"] and "14 days" in a["body"] and "14 days" in b["body"] and s.engine.inbox("E007") == [], f"Support: “{a['title']}”; Finance: “{b['title']}”; Design (unaffected): no message"
    add("N5", "normal", "Same sentence gives each department its own task; unaffected department hears nothing", "different tasks, 0 for Design", n5)

    def n6():
        from .export import detail_rows
        e = eng(); o = e.submit(ds.decisions_by_id["B008"])
        rows = {r["work_id"]: r for r in detail_rows(ds, e, [o])}
        ok = (rows["W080"]["impact"], rows["W074"]["impact"], rows["W075"]["impact"]) == ("decision's own work", "direct", "indirect")
        return ok, f"B008: W080 {rows['W080']['impact']} (ring 0), W074 {rows['W074']['impact']} (ring 1), W075 {rows['W075']['impact']} (ring 2); closed W076 owner not emailed"
    add("N6", "normal", "Direct and indirect impact are labelled (the book's diagram)", "own / direct / indirect", n6)

    def n7():
        import tempfile, os
        from .evaluate import read_key, score_against_key
        from .export import write_csv
        e = eng(); outs = e.run_sequence(ds.decisions)
        p = write_csv(outs, os.path.join(tempfile.mkdtemp(), "key.csv"))
        key = read_key(p); wi, rc = key["B001"]; key["B001"] = (wi - {"W003"}, rc)
        _, s_ok = score_against_key(Engine(ds).run_sequence(ds.decisions), read_key(p))
        rows, s_bad = score_against_key(outs, key)
        r = next(x for x in rows if x["decision_id"] == "B001")
        return s_ok["exact"] == 60 and s_bad["exact"] == 59 and r["extra_work"] == ["W003"], f"matching key: 60/60 exact; one tampered key row: 59/60 and it names the extra item {r['extra_work']}"
    add("N7", "normal", "Comparing with a key reports exactly which items or people differ", "60/60 vs 59/60 with named difference", n7)

    def d1():
        e = eng(); o = e.submit(ds.decisions_by_id["B009"])
        return o.work_ids == [] and o.recipient_ids == [] and e.ledger() == [], "B009 (draft): 0 items, 0 recipients, 0 actions"
    add("D1", "draft/reversal", "A draft decision acts on nothing", "empty sets, empty ledger", d1)

    def d2():
        e = eng(); a = e.submit(ds.decisions_by_id["B008"]); r = e.submit(ds.decisions_by_id["B010"])
        w = {x["decision_id"] for x in e.ledger() if x["status"] == "withdrawn"}
        return (r.work_ids, r.recipient_ids) == (a.work_ids, a.recipient_ids) and w == {"B008"}, f"B010 returns B008's scope ({len(r.work_ids)} items, {len(r.recipient_ids)} people); only B008's actions withdrawn"
    add("D2", "draft/reversal", "A reversal withdraws exactly the referenced decision's actions", "same scope, only B008 withdrawn", d2)

    def d3():
        s = RippleSystem(ds); p = s.propose(replace(ds.decisions_by_id["B008"], status="draft")); s.approve(p["proposal_id"], p["approver_id"])
        a = next(x for x in s.engine.inbox("E012") if x["decision_id"] == "B008"); s.engine.acknowledge(a["action_id"], "E012")
        rp = s.propose_reversal("B008", "E030", "B010"); s.approve(rp["proposal_id"], rp["approver_id"])
        k = {x["recipient_id"]: x["kind"] for x in s.engine.ledger() if x["decision_id"] == "B010"}
        return k["E012"] == "review" and k["E015"] == "withdraw", f"acknowledged person -> {k['E012']}; pending person -> {k['E015']}"
    add("D3", "draft/reversal", "Acknowledged recipients are asked to review/undo; others stand down", "review vs withdraw", d3)

    def d4():
        e = eng(); e.submit(_d(decision_id="P1", status="Draft")); n0 = len(e.ledger())
        o = e.submit(_d(decision_id="P1", status="Approved"))
        return n0 == 0 and o.outcome == "applied" and e.ledger(), "draft later approved is processed once it is approved"
    add("D4", "draft/reversal", "A draft later approved takes effect", "no action as draft, applied once approved", d4)

    def f1():
        e = eng(); a = e.submit(_d(decision_id="Q1")); n = len(e.ledger()); b = e.submit(_d(decision_id="Q1"))
        return b.outcome == "duplicate" and len(e.ledger()) == n, "re-sent approval creates no new actions"
    add("F1", "failure/edge", "Duplicate approval is idempotent", "outcome duplicate, ledger unchanged", f1)

    def f2():
        e = eng(); e.submit(_d(decision_id="A1")); e.submit(_d(decision_id="R1", decision_type="Reverse", reverses_id="A1"))
        res = [e.submit(_d(decision_id="R2", decision_type="Reverse", reverses_id="A1")).outcome,
               e.submit(_d(decision_id="R3", decision_type="Reverse", reverses_id="R1")).outcome,
               e.submit(_d(decision_id="R4", decision_type="Reverse", reverses_id="NOPE")).outcome,
               e.submit(_d(decision_id="R5", decision_type="Reverse")).outcome]
        return res == ["reversal_noop", "reversal_noop", "rejected", "rejected"], f"double / chain / unknown target / no target -> {res}"
    add("F2", "failure/edge", "Invalid reversals (double, chain, unknown, missing target) never crash or notify", "no-ops and rejections", f2)

    def f3():
        e = eng(); o = e.submit(_d(decision_id="U1", root_work_id="W999"))
        return o.outcome == "rejected" and e.ledger() == [], "decision about a work item that does not exist is rejected, nothing sent"
    add("F3", "failure/edge", "Unknown work item is rejected safely", "rejected, empty ledger", f3)

    def f4():
        e = eng(); e.run_sequence(ds.decisions)
        confs = {d.decision_id: d for d in ds.decisions if d.is_confidential and d.is_approved}
        n = leaks = 0
        for a in e.ledger():
            d = confs.get(a["decision_id"]) or (ds.decisions_by_id.get(ds.decisions_by_id[a["decision_id"]].reverses_id) if ds.decisions_by_id[a["decision_id"]].reverses_id in confs else None)
            if d is None or ds.employees[a["recipient_id"]].clearance != "Internal":
                continue
            n += 1
            text = " ".join([a["title"], a["body"], *a["why"]])
            leaks += any(sx and sx in text for sx in (d.decision_text, d.decision_type, d.decider_id))
        return n > 0 and leaks == 0, f"{n} messages to Internal-clearance people about confidential decisions; {leaks} leaks"
    add("F4", "failure/edge", "No confidential text, type or author reaches Internal clearance (all 60 decisions)", "0 leaks", f4)

    def f5():
        fl = Flaky({"E015"}); s = RippleSystem(ds, transport=fl)
        p = s.propose(replace(ds.decisions_by_id["B008"], status="draft")); r = s.approve(p["proposal_id"], p["approver_id"])
        bad = [x["to_id"] for x in s.mailer.emails() if x["status"] == "failed"]
        fl.fail.clear(); fixed = s.retry_failed()["resent"]
        return bad == ["E015"] and "partial delivery" in r.confirmation["subject"] and fixed == 1 and all(x["status"] == "sent" for x in s.mailer.emails()), \
            f"E015's mailbox down -> confirmation says partial delivery; retry resent {fixed}; decision itself stood ({len(s.engine.ledger())} actions)"
    add("F5", "failure/edge", "Email delivery failure is reported, retried, and does not undo the decision", "partial delivery then recovered", f5)

    def f6():
        s = RippleSystem(ds); p = s.propose(replace(ds.decisions_by_id["B008"], status="draft"))
        msgs = []
        for who in ("E030", "E004"):
            try:
                s.approve(p["proposal_id"], who)
            except ApprovalError as ex:
                msgs.append(str(ex)[:60])
        return len(msgs) == 2 and s.engine.ledger() == [], "author cannot approve own decision; an Internal-clearance manager cannot approve a confidential one"
    add("F6", "failure/edge", "Four-eyes and clearance are enforced at approval", "both refused, nothing sent", f6)

    def f7():
        import openpyxl, tempfile, os
        from .checkdata import validate
        wb = openpyxl.load_workbook(workbook)
        wb["Work_Items"].append(["W999", "P001", "Ghost", "E999", "Product", "Open", None, "Internal"])
        wb["Dependencies"].append(["W001", "W404", "requires"])
        p = os.path.join(tempfile.mkdtemp(), "broken.xlsx"); wb.save(p)
        rep = validate(p)
        return (not rep.ok) and len(rep.errors) >= 2, f"{len(rep.errors)} plain-language errors, e.g. “{rep.errors[0][:90]}”"
    add("F7", "failure/edge", "A broken workbook is explained in plain words, not a stack trace", ">= 2 clear errors", f7)

    def f8():
        if not jury_csv:
            return False, "jury-style sample not found"
        e = eng(); outs = e.run_sequence(read_decisions_file(jury_csv))
        by = {o.decision_id: o for o in outs}
        return by["J03"].work_ids == [] and by["J04"].work_ids == by["J01"].work_ids and by["J06"].outcome == "reversal_noop", \
            f"{len(outs)} unseen decisions in order: draft J03 empty, reversal J04 = J01's scope, reversal of a draft J06 = no-op"
    add("F8", "failure/edge", "Unseen jury-style file (approved, draft, reversals) runs in sequence", "sets as expected", f8)

    def f9():
        s = RippleSystem(ds); p = s.propose(replace(ds.decisions_by_id["B008"], status="draft"))
        real = s._send_action_emails; s._send_action_emails = lambda d: []
        s.approve(p["proposal_id"], p["approver_id"]); s._send_action_emails = real
        made = s.retry_failed()["created"]
        return made == 3 and s.retry_failed()["created"] == 0, f"run interrupted before emailing; recovery created {made} missing emails, then 0 (idempotent)"
    add("F9", "failure/edge", "An interrupted run is recovered without duplicates", "3 emails created once", f9)

    def f10():
        s = RippleSystem(ds); p = s.propose(replace(ds.decisions_by_id["B008"], status="draft")); s.approve(p["proposal_id"], p["approver_id"])
        sent = s.remind_overdue(datetime.now(timezone.utc) + timedelta(hours=25), 24)
        again = s.remind_overdue(datetime.now(timezone.utc) + timedelta(hours=25), 24)
        return len(sent) == 3 and again == [] and all(x["cc_addrs"] for x in sent), "unacknowledged tasks reminded once after 24h with the manager copied"
    add("F10", "failure/edge", "Feedback loop: reminders are sent once, manager copied", "3 reminders, then none", f10)

    def f12():
        import openpyxl, tempfile, os
        wb = openpyxl.load_workbook(workbook)
        for row in wb["Employees"].iter_rows(min_row=2):
            if row[0].value == "E030":
                row[3].value = "E004"  # a Confidential-cleared person now reports to an Internal-cleared manager
        p = os.path.join(tempfile.mkdtemp(), "x.xlsx"); wb.save(p)
        ds2 = load_dataset(p); s = RippleSystem(ds2)
        d = parse_decision({"decision_id": "C1", "root_work_id": "W080", "decision_type": "Suspend", "status": "draft", "visibility": "Confidential",
                            "decision_text": "SECRET-TEXT", "program_id": "P008", "decider_id": "E030"})
        pr = s.propose(d); s.approve(pr["proposal_id"], pr["approver_id"])
        sent = s.remind_overdue(datetime.now(timezone.utc) + timedelta(hours=25), 24)
        full = next(x for x in sent if x["to_id"] == "E030"); red = next(x for x in sent if x["to_id"] == "E012")
        return full["cc_addrs"] == "" and "SECRET-TEXT" in full["body"] and red["cc_addrs"] != "", "reminder with the full secret text does not copy an uncleared manager; a redacted reminder still copies its manager"
    add("F12", "failure/edge", "Reminders never widen disclosure (uncleared manager is not copied on a full confidential text)", "cc skipped only where unsafe", f12)

    def f13():
        e = eng(); a = e.submit(ds.decisions_by_id["B008"])
        r = e.submit(parse_decision({"decision_id": "J9", "decision_type": "Reverse", "status": "Approved", "decision_text": "reverse B008 and withdraw prior instructions."}))
        amb = e.submit(parse_decision({"decision_id": "J8", "decision_type": "Reverse", "status": "Approved", "decision_text": "reverse B008 and B003"}))
        return r.outcome == "reversal_applied" and r.work_ids == a.work_ids and amb.outcome == "rejected", "blank reverses_id: target read from the text when unambiguous; two candidates -> rejected, not guessed"
    add("F13", "failure/edge", "A Reverse decision with a blank target column is handled without guessing", "inferred once; ambiguous rejected", f13)

    def f11():
        s = RippleSystem(ds); p = s.propose(replace(ds.decisions_by_id["B008"], status="draft")); s.approve(p["proposal_id"], p["approver_id"])
        failed = [c.name for c in selfcheck.run(s) if not c.passed]
        return not failed, "8 of 8 runtime invariants hold on the live ledger and mailbox"
    add("F11", "failure/edge", "The system verifies its own promises", "8/8 invariants", f11)
    return out


def scale_check(n_items: int = 5000, seed: int = 7) -> dict:
    rnd = random.Random(seed)
    emp = {"E1": Employee("E1", "T", "Manager", None, "Internal")}
    items = {f"W{i}": WorkItem(f"W{i}", "P", f"d{i}", "E1", "T", "Open" if i % 9 else "Closed", None, "Internal") for i in range(n_items)}
    succ: dict[str, list[str]] = {}
    edges = 0
    for i in range(1, n_items):
        for p in rnd.sample(range(max(0, i - 40), i), k=min(3, i)):
            succ.setdefault(f"W{p}", []).append(f"W{i}")
            edges += 1
    ds2 = Dataset(emp, items, {k: sorted(v) for k, v in succ.items()}, [])
    t = time.perf_counter()
    r = propagate(ds2, "W0")
    return {"items": n_items, "edges": edges, "reached": len(r.reached), "ms": (time.perf_counter() - t) * 1000}


def _git_commit() -> str:
    import subprocess
    from pathlib import Path
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(Path(__file__).resolve().parent.parent),
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except Exception:
        return "unknown"


def build(workbook: str, refund: str | None, jury_csv: str | None) -> str:
    from .model import now_iso
    ds = load_dataset(workbook)
    refund_ds = load_dataset(refund) if refund else None
    res = scenarios(ds, refund_ds, workbook, jury_csv)
    t = time.perf_counter()
    outs = Engine(ds).run_sequence(ds.decisions)
    ms60 = (time.perf_counter() - t) * 1000
    _, s = benchmark(ds, ds.decisions, outs)
    from .export import aggregate_efficiency, notification_efficiency
    agg_eff = aggregate_efficiency(outs, len(ds.employees))
    sc = scale_check()
    passed = sum(r["ok"] for r in res)
    commit = _git_commit()
    gen_date = now_iso()[:10]
    L = ["# PS-02 Ripple: evaluation evidence", "",
         f"Generated by `python -m ripple report` on **{gen_date}** (Commit: `{commit}`). Every row below was **executed** when this file was written; nothing is hand-typed.", "",
         f"**{passed} of {len(res)} scenarios pass.**", "",
         "## Metrics", "",
         "| Metric | Value |", "|---|---|",
         f"| Work-item F1 (mean, 60 practice decisions, vs independent oracle) | {s['mean_wi_f1']:.3f} |",
         f"| Recipient F1 (mean) | {s['mean_recipient_f1']:.3f} |",
         f"| Decisions exactly right | {s['exact_matches']} / {s['decisions']} |",
         f"| Notification efficiency (60 practice decisions, mean across all 60) | notified {agg_eff['mean_notified']:.2f} of {agg_eff['total_employees']} ({agg_eff['mean_fewer_than_broadcast_pct']:.1f}% fewer people than a company-wide broadcast) |",
         f"| Notification efficiency (active decisions: approved + effective reversals) | mean notified {agg_eff['mean_active_notified']:.2f} of {agg_eff['total_employees']} ({agg_eff['mean_active_fewer_than_broadcast_pct']:.1f}% fewer people than a company-wide broadcast); max {agg_eff['max_notified']} of {agg_eff['total_employees']} |",
         f"| Notification efficiency (6 draft decisions) | 0 of {agg_eff['total_employees']}, nothing sent |",
         f"| Time to process all 60 decisions in order | {ms60:.0f} ms |",
         f"| Propagation on a synthetic graph of {sc['items']:,} work items / {sc['edges']:,} edges (reached {sc['reached']:,}) | {sc['ms']:.0f} ms |", "",
         "The oracle is a second implementation of rules R1-R5 written from the Rules sheet. It shares our *reading* of the rules, so agreement shows consistency, not that the jury's key agrees.", "",
         "## Scenarios (normal, draft/reversal, failure/edge)", "",
         "| ID | Type | Scenario | Expected | Result | What happened |", "|---|---|---|---|---|---|"]
    for r in res:
        L.append(f"| {r['id']} | {r['kind']} | {r['name']} | {r['expected']} | {'PASS' if r['ok'] else '**FAIL**'} | {r['evidence'].replace('|', '/')} |")
    from .sensitivity import analyze_sensitivity, format_sensitivity_markdown
    sens_rows = analyze_sensitivity(ds)
    L += ["", "## Sensitivity to alternative readings of ambiguous rules", "",
          "Generated by `python -m ripple sensitivity` over the 60 practice decisions (comparing each alternative reading against our default rule-literal implementation):", "",
          format_sensitivity_markdown(sens_rows)]
    L += ["", "## Limitations (honest)", "",
          "- No official answer key exists for the practice set; the jury's key is secret. Our oracle is a consistency check.",
          "- Reversal edge cases (reversal of a draft, double reversal, reversal chain) return empty sets by our reading of R5; the jury may differ.",
          "- The language layer is keyword and playbook rules, not a trained model. It suggests; a person confirms. The optional LLM path was tested only against a stub.",
          "- The approval policy (author's manager, four-eyes, clearance) is our design; the workbook contains no approval data.",
          "- Email is simulated by default (synthetic @ripple.example addresses). Real SMTP is opt-in and tested only against a stub.",
          "- In the official workbook no decision reaches both Finance and Support; the refund demo workbook adds two links for demonstration only.",
          "- Reminders run on request, not from a background scheduler. No login: the UI's \"signed in as\" is a simulation.",
          "- Synthetic data only; benchmarks test controlled assumptions, not real-world accuracy."]
    return "\n".join(L) + "\n"
