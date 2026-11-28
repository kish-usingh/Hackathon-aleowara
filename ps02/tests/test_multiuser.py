"""Real separation of people: logins, one shared ledger across sessions, concurrent writers, and real-mailbox mapping."""
import os
import stat
import threading
from dataclasses import replace

import pytest

from ripple.auth import Auth, write_credentials
from ripple.mail import SmtpTransport, load_mail_map
from ripple.system import RippleSystem


@pytest.fixture
def db_path(tmp_path):
    return str(tmp_path / "ripple.db")


def b008(ds):
    return replace(ds.decisions_by_id["B008"], status="draft")


# ---------------------------------------------------------------- authentication
def test_every_employee_gets_a_login_and_passwords_are_not_stored_in_clear(ds, db_path):
    s = RippleSystem(ds, db_path)
    creds = s.auth.ensure_users(ds.employees)
    assert set(creds) == set(ds.employees) and len(set(creds.values())) > 25  # distinct in practice
    assert all(len(p) == 6 for p in creds.values())
    raw = " ".join(str(dict(r)) for r in s.db.execute("SELECT * FROM users"))
    assert not any(p in raw for p in creds.values())  # only salts and hashes are stored
    assert s.auth.ensure_users(ds.employees) == {}  # idempotent: existing logins untouched


def test_login_accepts_the_right_password_and_rejects_the_wrong_one(ds, db_path):
    a = RippleSystem(ds, db_path).auth
    creds = a.ensure_users(["E001", "E004"])
    assert a.verify("E001", creds["E001"])[0]
    assert a.verify("E001", creds["E001"].lower())[0]  # case-insensitive, easier on a phone
    assert not a.verify("E001", creds["E004"])[0]  # someone else's password
    assert not a.verify("E001", "")[0] and not a.verify("E999", "x")[0]


def test_lockout_after_repeated_failures_then_recovery(ds, db_path):
    a = RippleSystem(ds, db_path).auth
    pw = a.ensure_users(["E001"])["E001"]
    for i in range(5):
        ok, msg = a.verify("E001", "WRONG1", now=1000 + i)
    assert not ok and "Locked" in msg
    ok, msg = a.verify("E001", pw, now=1010)  # even the right password is refused while locked
    assert not ok and "Too many" in msg
    assert a.verify("E001", pw, now=1000 + 4 + 31)[0]  # after the lock expires
    assert a.verify("E001", pw, now=2000)[0]


def test_password_reset_replaces_the_old_one(ds, db_path):
    a = RippleSystem(ds, db_path).auth
    old = a.ensure_users(["E001"])["E001"]
    new = a.set_password("E001")
    assert not a.verify("E001", old)[0] and a.verify("E001", new)[0]


def test_credentials_file_is_owner_only(ds, tmp_path):
    p = tmp_path / "credentials.csv"
    write_credentials(p, ds, {"E001": "ABC234", "E004": "XYZ789"})
    assert stat.S_IMODE(os.stat(p).st_mode) == 0o600
    text = p.read_text()
    assert "E001,Product,Manager,ABC234" in text
    write_credentials(p, ds, {"E007": "QQQ222"})  # appended, header not repeated
    assert text.count("employee_id") == 1 and "E007" in p.read_text() and p.read_text().count("employee_id") == 1


# ---------------------------------------------------------------- one shared ledger
def test_two_sessions_see_each_others_actions(ds, db_path):
    boss, approver = RippleSystem(ds, db_path), RippleSystem(ds, db_path)  # two browser sessions, one file
    v0 = approver.version()
    p = boss.propose(b008(ds))
    assert approver.version() != v0  # the approver's session can notice something happened
    assert [x["proposal_id"] for x in approver.proposals("pending")] == [p["proposal_id"]]
    approver.approve(p["proposal_id"], p["approver_id"])
    assert boss.engine.decision_states()["B008"] == "approved"
    assert {a["recipient_id"] for a in boss.engine.ledger()} == {"E012", "E015", "E030"}
    support_view = RippleSystem(ds, db_path)  # a third device
    task = support_view.engine.inbox("E012")[0]
    assert support_view.engine.acknowledge(task["action_id"], "E012")
    assert boss.engine.inbox("E012")[0]["status"] == "acknowledged"


def test_concurrent_writers_do_not_corrupt_or_lock(ds, db_path):
    RippleSystem(ds, db_path)
    errors, results = [], []

    def work(i):
        try:
            s = RippleSystem(ds, db_path)
            d = replace(ds.decisions_by_id["B001"], decision_id=f"T{i:02d}", status="draft")
            p = s.propose(d)
            results.append(s.approve(p["proposal_id"], p["approver_id"]).outcome.outcome)
        except Exception as exc:  # pragma: no cover
            errors.append(repr(exc))

    threads = [threading.Thread(target=work, args=(i,)) for i in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert errors == [] and results == ["applied"] * 6
    chk = RippleSystem(ds, db_path)
    assert len(chk.proposals("approved")) == 6 and len(chk.engine.ledger()) == 6 * 6  # B001 reaches 6 people
    from ripple import selfcheck
    assert all(c.passed for c in selfcheck.run(chk))


def test_clearing_the_workspace_keeps_the_logins(ds, db_path):
    s = RippleSystem(ds, db_path)
    s.auth.ensure_users(["E001"])
    s.approve((p := s.propose(b008(ds)))["proposal_id"], p["approver_id"])
    s.clear_workspace()
    assert s.engine.ledger() == [] and s.proposals() == [] and s.mailer.emails() == []
    assert s.db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1


# ---------------------------------------------------------------- real mailboxes for real teammates
class Spy(SmtpTransport):
    def __init__(self):
        super().__init__("localhost", 25)
        self.sent = []

    def send(self, msg):
        self.sent.append((msg["To"], msg["Cc"]))


def test_only_mapped_people_get_real_mail_everyone_else_is_simulated(ds):
    spy = Spy()
    s = RippleSystem(ds, transport=spy)
    s.mailer.map = {"E028": "approver.teammate@example.org", "E012": "support.teammate@example.org"}
    p = s.propose(b008(ds))
    s.approve(p["proposal_id"], p["approver_id"])
    by = {(e["to_id"], e["kind"]): e for e in s.mailer.emails()}
    assert by[("E028", "approval_request")]["status"] == "sent" and by[("E012", "act")]["status"] == "sent"
    assert by[("E015", "act")]["status"] == "simulated" and by[("E030", "confirmation")]["status"] == "simulated"
    assert {to for to, _ in spy.sent} == {"approver.teammate@example.org", "support.teammate@example.org"}  # nothing went to a made-up address
    assert all(not to.endswith("@ripple.example") for to, _ in spy.sent)


def test_without_a_real_smtp_server_nothing_changes(ds):
    s = RippleSystem(ds)  # default simulated outbox
    s.mailer.map = {"E028": "x@example.org"}
    p = s.propose(b008(ds))
    assert s.mailer.emails(to_id="E028")[0]["to_addr"] == "x@example.org" and s.mailer.emails(to_id="E028")[0]["status"] == "sent"


def test_mail_map_file_ignores_bad_addresses(tmp_path, monkeypatch):
    p = tmp_path / "map.csv"
    p.write_text("employee_id,address\nE001,boss@example.org\nE002,not-an-address\n,orphan@example.org\nE003, spaced@example.org \n")
    assert load_mail_map(p) == {"E001": "boss@example.org", "E003": "spaced@example.org"}
    monkeypatch.setenv("RIPPLE_MAIL_MAP", str(p))
    assert load_mail_map() == {"E001": "boss@example.org", "E003": "spaced@example.org"}
    monkeypatch.delenv("RIPPLE_MAIL_MAP")
    assert load_mail_map() == {}
