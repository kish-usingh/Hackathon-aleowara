"""Command line: run a decision file in order, export sets, benchmark, inspect inbox/ledger."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .evaluate import benchmark
from .export import detail_rows, write_csv, write_detail_csv, write_json
from .intake import Engine
from .model import DEFAULT_WORKBOOK, DataError, load_dataset, order_decisions, read_decisions_file
from .propagate import propagate, recipients_of, rings


def _engine(args):
    ds = load_dataset(args.workbook)
    return ds, Engine(ds, args.db, fresh=args.fresh)


def cmd_run(args) -> int:
    ds, eng = _engine(args)
    decisions = order_decisions(read_decisions_file(args.decisions) if args.decisions else ds.decisions, getattr(args, "by_time", False))
    outcomes = eng.run_sequence(decisions)
    out = Path(args.out)
    write_csv(outcomes, out / "decision_outputs.csv")
    write_json(outcomes, out / "decision_outputs.json")
    write_detail_csv(detail_rows(ds, eng, outcomes), out / "decision_details.csv")
    for o in outcomes:
        print(f"{o.decision_id:6} {o.outcome:16} items={len(o.work_ids):3} recipients={len(o.recipient_ids):2} {o.note}")
    print(f"\nwrote {out / 'decision_outputs.csv'} and .json; ledger rows={len(eng.ledger())}")
    return 0


def cmd_score(args) -> int:
    """Run decisions in order and compare the work-item and recipient sets with a key file."""
    from .evaluate import read_key, score_against_key
    ds, eng = _engine(args)
    decisions = order_decisions(read_decisions_file(args.decisions) if args.decisions else ds.decisions, args.by_time)
    outcomes = eng.run_sequence(decisions)
    rows, s = score_against_key(outcomes, read_key(args.key))
    for r in rows:
        if not r["in_key"]:
            print(f"{r['decision_id']:8} (not in key)")
        else:
            print(f"{r['decision_id']:8} work F1 {r['wi_f1']:.3f}  recipients F1 {r['rc_f1']:.3f}"
                  + ("" if r["wi_f1"] == r["rc_f1"] == 1 else f"   missed work {r['missed_work']} extra work {r['extra_work']} missed people {r['missed_people']} extra people {r['extra_people']}"))
    print(f"\nscored {s['scored']}, exact {s['exact']}, mean work F1 {s['mean_wi_f1']:.3f}, mean recipient F1 {s['mean_recipient_f1']:.3f}")
    return 0 if s["exact"] == s["scored"] else 1


def cmd_benchmark(args) -> int:
    ds, eng = _engine(args)
    decisions = read_decisions_file(args.decisions) if args.decisions else ds.decisions
    outcomes = eng.run_sequence(decisions)
    rows, s = benchmark(ds, decisions, outcomes)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "benchmark.json").write_text(json.dumps(
        {"summary": s, "rows": [r.__dict__ for r in rows]}, indent=2), encoding="utf-8")
    print(json.dumps(s, indent=2))
    bad = [r for r in rows if r.wi_f1 < 1 or r.rc_f1 < 1]
    for r in bad:
        print("MISS", r.decision_id, "missed_wi", r.missed_wi, "extra_wi", r.extra_wi,
              "missed_rc", r.missed_rc, "extra_rc", r.extra_rc)
    return 0 if not bad else 1


def cmd_inbox(args) -> int:
    ds, eng = _engine(args)
    eng.run_sequence(ds.decisions)
    for a in eng.inbox(args.employee):
        print(f"[{a['action_id']}] {a['status']:12} {a['kind']:8} {a['title']}\n    {a['body']}")
        for w in a["why"]:
            print("    why:", w)
    return 0


def cmd_submission_check(args) -> int:
    from .submission_check import format_table, run_submission_check
    res = run_submission_check()
    print(format_table(res))
    return 1 if any(r.status == "FAIL" for r in res) else 0


def cmd_show(args) -> int:
    ds = load_dataset(args.workbook)
    d = ds.decisions_by_id.get(args.decision)
    if not d:
        print(f"error: unknown decision {args.decision}", file=sys.stderr)
        return 2
    print(f"=== {d.decision_id}: {d.decision_type} | {d.status} | {d.visibility} ===")
    if not d.is_approved:
        print("  -> draft decision: no action, no notification (R1)")
        return 0
    target = ds.decisions_by_id.get(d.reverses_id) if d.is_reversal else d
    if target is None or not target.is_approved:
        print("  -> reversal of a decision that never took effect: nothing to withdraw")
        return 0
    imp = propagate(ds, target.root_work_id)
    groups = recipients_of(ds, imp)
    print("  action:", "WITHDRAW (reverses " + d.reverses_id + ")" if d.is_reversal else "APPLY")
    for n, ids in sorted(rings(imp).items()):
        print(f"  ring {n}: " + ", ".join(f"{w}({ds.work_items[w].deliverable}{'' if ds.work_items[w].is_open else ', CLOSED'})" for w in sorted(ids)))
    print("  notify:")
    conf = d.is_confidential or target.is_confidential
    for o, items in groups.items():
        e = ds.employees[o]
        view = "redacted" if conf and e.clearance != "Confidential" else "full"
        print(f"    {o} ({e.team}, {e.clearance}) [{view}]  tasks: {','.join(i.work_id for i in items)}")
    closed = [(r.work_id, ds.work_items[r.work_id].owner_id) for r in imp.reached if not ds.work_items[r.work_id].is_open]
    if closed:
        print("  not notified (closed work):", ", ".join(f"{w}->{o}" for w, o in closed))
    return 0


def cmd_checkdata(args) -> int:
    from .checkdata import validate
    path = args.file or args.workbook
    rep = validate(path)
    print(f"Checking {path}")
    if rep.summary:
        print("  " + ", ".join(f"{v} {k.replace('_', ' ')}" for k, v in rep.summary.items()))
    for e in rep.errors:
        print("  ERROR  ", e)
    for w in rep.warnings:
        print("  WARNING", w)
    print("\nResult:", "OK to run" if rep.ok else f"FIX {len(rep.errors)} ERROR(S) BEFORE RUNNING",
          f"({len(rep.warnings)} warning(s))")
    return 0 if rep.ok else 1


def cmd_report(args) -> int:
    from pathlib import Path as P
    from .report import build
    data = P(args.workbook).parent
    refund = data / "PS02_refund_demo.xlsx"
    jury = P(__file__).resolve().parent.parent / "tests" / "fixtures" / "jury_style_sample.csv"
    md = build(args.workbook, str(refund) if refund.exists() else None, str(jury) if jury.exists() else None)
    out = P(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md, encoding="utf-8")
    print(md.split("\n")[4])
    print("wrote", out)
    return 0 if "**FAIL**" not in md else 1


def cmd_preflight(args) -> int:
    """Check an incoming decisions file WITHOUT acting on it. Exit code: 0 safe to run, 1 needs attention (can still run), 2 cannot run."""
    from .preflight import CANNOT, SAFE, render_text, run_preflight
    ds = load_dataset(args.workbook)
    label = "the released workbook" if Path(args.workbook).resolve() == Path(DEFAULT_WORKBOOK).resolve() else Path(args.workbook).name
    pf = run_preflight(ds, args.file, args.by_time, label)
    print(json.dumps(pf.to_dict(), indent=2) if args.json else render_text(pf))
    return {SAFE: 0, CANNOT: 2}.get(pf.verdict, 1)


def _state_dir():
    import os
    d = Path(os.environ.get("RIPPLE_STATE_DIR") or Path(__file__).resolve().parent.parent / "state")
    d.mkdir(parents=True, exist_ok=True)
    return d


def cmd_users(args) -> int:
    """Create one login per employee, or reset one person's password. Passwords are shown once and saved only to state/credentials.csv."""
    from .auth import write_credentials
    from .system import RippleSystem
    ds = load_dataset(args.workbook)
    s = RippleSystem(ds, str(_state_dir() / "ripple.db"))
    if args.reset:
        if args.reset not in ds.employees:
            print(f"error: unknown employee {args.reset}", file=sys.stderr)
            return 2
        pw = s.auth.set_password(args.reset)
        write_credentials(_state_dir() / "credentials.csv", ds, {args.reset: pw})
        print(f"{args.reset} ({ds.employees[args.reset].team} {ds.employees[args.reset].role}): new password {pw}")
        return 0
    creds = s.auth.ensure_users(ds.employees)
    write_credentials(_state_dir() / "credentials.csv", ds, creds)
    if creds:
        print(f"created {len(creds)} logins; saved to {_state_dir() / 'credentials.csv'} (owner-only, never commit it)")
        for e, pw in creds.items():
            print(f"  {e}  {ds.employees[e].team:12} {ds.employees[e].role:10} {pw}")
    else:
        print("every employee already has a login. Passwords are stored hashed and cannot be shown again; reset one with --reset EMPLOYEE_ID")
    return 0


def cmd_selfcheck(args) -> int:
    from . import selfcheck
    from .system import RippleSystem
    ds = load_dataset(args.workbook)
    sysm = RippleSystem(ds)
    for d in ds.decisions:
        sysm.ingest_finalized(d)
    results = selfcheck.run(sysm)
    for c in results:
        print(("PASS " if c.passed else "FAIL ") + c.name + (f"  [{c.detail}]" if c.detail else ""))
    print("\nSelf-check:", "ALL PASSED" if all(c.passed for c in results) else "SOMETHING FAILED")
    return 0 if all(c.passed for c in results) else 1


def cmd_demo(args) -> int:
    """Full workflow on real data: propose -> approve -> emails -> confirm -> acknowledge -> reverse. Writes .eml files."""
    from dataclasses import replace
    from . import selfcheck
    from .mail import OutboxTransport
    from .system import RippleSystem
    ds = load_dataset(args.workbook)
    out = Path(args.out)
    sysm = RippleSystem(ds, transport=OutboxTransport(out / "outbox"))
    log = []

    def say(msg):
        print(msg)
        log.append(msg)

    p = sysm.propose(replace(ds.decisions_by_id["B008"], status="draft"))
    say(f"1. {p['decision'].decider_id} proposes B008 -> approval requested from {p['approver_id']}; actions so far: {len(sysm.engine.ledger())}")
    r = sysm.approve(p["proposal_id"], p["approver_id"])
    say(f"2. {p['approver_id']} approves -> {len(r.recipient_emails)} recipient emails, then confirmation to {p['proposer_id']}")
    first = sysm.engine.inbox("E012")[0]
    sysm.engine.acknowledge(first["action_id"], "E012")
    say("3. E012 acknowledges")
    rp = sysm.propose_reversal("B008", "E030", "B010")
    rr = sysm.approve(rp["proposal_id"], rp["approver_id"])
    say(f"4. B010 reverses B008 (approved by {rp['approver_id']}) -> {len(rr.recipient_emails)} withdrawal emails, then confirmation")
    say("\nEmail log (send order):")
    for e in sysm.mailer.emails():
        say(f"  #{e['email_id']:02d} {e['kind']:16} -> {e['to_id']}  [{e['status']}]  {e['subject']}")
    say("\nSelf-check:")
    for c in selfcheck.run(sysm):
        say(("  PASS " if c.passed else "  FAIL ") + c.name)
    out.mkdir(parents=True, exist_ok=True)
    (out / "workflow_transcript.txt").write_text("\n".join(log) + "\n", encoding="utf-8")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="ripple", description="PS-02 Ripple Effect engine")
    ap.add_argument("--workbook", default=str(DEFAULT_WORKBOOK))
    ap.add_argument("--db", default=":memory:", help="SQLite path (default in-memory)")
    ap.add_argument("--fresh", action="store_true", help="delete the SQLite file first")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("score", help="run decisions in order and compare the sets with a key file")
    sp.add_argument("--decisions", help=".xlsx/.csv/.json of decisions (default: workbook practice decisions)")
    sp.add_argument("--key", required=True, help="key file (.csv/.xlsx/.json): decision_id + work item ids + recipient ids")
    sp.add_argument("--by-time", action="store_true", help="process in timestamp order instead of file order")
    sp.set_defaults(fn=cmd_score)
    for name, fn in (("run", cmd_run), ("benchmark", cmd_benchmark)):
        sp = sub.add_parser(name)
        sp.add_argument("--decisions", help=".xlsx/.csv/.json of decisions (default: workbook practice decisions)")
        sp.add_argument("--by-time", action="store_true", help="process in timestamp order instead of file order")
        sp.add_argument("--out", default="results/run")
        sp.set_defaults(fn=fn)
    sp = sub.add_parser("show", help="rings, recipients and silenced items for one practice decision")
    sp.add_argument("decision")
    sp.set_defaults(fn=cmd_show)
    sp = sub.add_parser("check-data", help="validate a workbook in plain language (run this whenever the data changes)")
    sp.add_argument("file", nargs="?")
    sp.set_defaults(fn=cmd_checkdata)
    sp = sub.add_parser("report", help="run every normal/edge/failure scenario and write the evaluation evidence")
    sp.add_argument("--out", default="results/evaluation_report.md")
    sp.set_defaults(fn=cmd_report)
    sp = sub.add_parser("preflight", help="check an incoming decisions file (dry run, acts on nothing): safe to run, needs attention, or cannot run")
    sp.add_argument("file", help=".xlsx / .csv / .json of decisions")
    sp.add_argument("--by-time", action="store_true", help="check timestamp order instead of file order")
    sp.add_argument("--json", action="store_true", help="machine-readable output")
    sp.set_defaults(fn=cmd_preflight)
    sp = sub.add_parser("users", help="create one login per employee, or --reset one person's password (only needed if you turn logins on)")
    sp.add_argument("--reset", metavar="EMPLOYEE_ID")
    sp.set_defaults(fn=cmd_users)
    sp = sub.add_parser("selfcheck", help="run the runtime invariants on the 60 practice decisions")
    sp.set_defaults(fn=cmd_selfcheck)
    sp = sub.add_parser("demo", help="full propose -> approve -> email -> confirm -> reverse flow")
    sp.add_argument("--out", default="results/workflow_demo")
    sp.set_defaults(fn=cmd_demo)
    sp = sub.add_parser("inbox")
    sp.add_argument("employee")
    sp.set_defaults(fn=cmd_inbox)
    sp = sub.add_parser("submission-check", help="check the p.16 submission deliverables, placeholders, tests, benchmark and git hygiene")
    sp.set_defaults(fn=cmd_submission_check)
    args = ap.parse_args(argv)
    try:
        return args.fn(args)
    except (DataError, FileNotFoundError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
