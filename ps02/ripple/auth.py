"""Demo-grade authentication: one password per employee, salted and hashed, with lockout. Not production auth (no TLS, no session expiry)."""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import sqlite3
import time
from pathlib import Path

ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O/1/I: easy to read aloud across a demo table
ROUNDS_DEFAULT = 200_000


def _rounds() -> int:
    return int(os.environ.get("RIPPLE_PBKDF2_ROUNDS", ROUNDS_DEFAULT))  # tests lower this; real runs keep the strong default
MAX_FAILS, LOCK_SECONDS = 5, 30

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  employee_id TEXT PRIMARY KEY, salt TEXT NOT NULL, pwhash TEXT NOT NULL, failed INTEGER NOT NULL DEFAULT 0, locked_until REAL NOT NULL DEFAULT 0);
"""


def _hash(pw: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), _rounds()).hex()


def new_password(n: int = 6) -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(n))


class Auth:
    def __init__(self, db: sqlite3.Connection):
        self.db = db
        db.executescript(SCHEMA)
        db.commit()

    def set_password(self, employee_id: str, pw: str | None = None) -> str:
        pw = pw or new_password()
        salt = secrets.token_hex(16)
        self.db.execute("INSERT INTO users(employee_id,salt,pwhash,failed,locked_until) VALUES(?,?,?,0,0) "
                        "ON CONFLICT(employee_id) DO UPDATE SET salt=excluded.salt, pwhash=excluded.pwhash, failed=0, locked_until=0",
                        (employee_id, salt, _hash(pw, salt)))
        self.db.commit()
        return pw

    def ensure_users(self, employee_ids) -> dict[str, str]:
        """Create a login for everyone who has none. Returns ONLY the newly created {employee: password} (shown once, never stored in clear)."""
        have = {r[0] for r in self.db.execute("SELECT employee_id FROM users")}
        return {e: self.set_password(e) for e in sorted(employee_ids) if e not in have}

    def verify(self, employee_id: str, pw: str, now: float | None = None) -> tuple[bool, str]:
        now = time.time() if now is None else now
        row = self.db.execute("SELECT * FROM users WHERE employee_id=?", (employee_id,)).fetchone()
        if row is None:
            return False, "No login exists for this person."
        if row["locked_until"] > now:
            return False, f"Too many wrong attempts. Try again in {int(row['locked_until'] - now) + 1} seconds."
        ok = hmac.compare_digest(_hash((pw or "").strip().upper(), row["salt"]), row["pwhash"])
        if ok:
            self.db.execute("UPDATE users SET failed=0, locked_until=0 WHERE employee_id=?", (employee_id,))
            self.db.commit()
            return True, "ok"
        failed = row["failed"] + 1
        locked = now + LOCK_SECONDS if failed >= MAX_FAILS else 0
        self.db.execute("UPDATE users SET failed=?, locked_until=? WHERE employee_id=?", (0 if locked else failed, locked, employee_id))
        self.db.commit()
        return False, ("Too many wrong attempts. Locked for 30 seconds." if locked else "Wrong password.")


def write_credentials(path: str | Path, ds, creds: dict[str, str]) -> None:
    """Append newly created credentials to a local, owner-only file so the presenter can hand each teammate their password. Never commit this file."""
    if not creds:
        return
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    new = not p.exists()
    with p.open("a", encoding="utf-8") as fh:
        if new:
            fh.write("employee_id,department,role,password\n")
        for e, pw in creds.items():
            emp = ds.employees[e]
            fh.write(f"{e},{emp.team},{emp.role},{pw}\n")
    os.chmod(p, 0o600)
