"""App database (SQLite): user accounts and the audit log of every question asked."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path

import bcrypt

from datadesk.rbac import Policy, User

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    username TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    role TEXT NOT NULL,
    region TEXT NOT NULL DEFAULT 'All',
    employee_id INTEGER,
    password_hash TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    username TEXT NOT NULL,
    role TEXT NOT NULL,
    question TEXT NOT NULL,
    route TEXT,
    outcome TEXT NOT NULL,
    sql TEXT,
    tables TEXT,
    doc_ids TEXT,
    denied_resource TEXT,
    engine TEXT,
    latency_ms REAL
);
CREATE INDEX IF NOT EXISTS audit_ts ON audit(ts);
"""


_DUMMY_HASH = bcrypt.hashpw(b"not-a-real-password", bcrypt.gensalt(rounds=10))


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.con = sqlite3.connect(str(path), check_same_thread=False)
        self.con.row_factory = sqlite3.Row
        self.con.executescript(SCHEMA)

    # ------------------------------------------------------------ users
    def seed_users(self, policy: Policy) -> None:
        with self._lock:
            for u in policy.users:
                exists = self.con.execute("SELECT 1 FROM users WHERE username = ?", (u["username"],)).fetchone()
                if exists:
                    continue
                pw = bcrypt.hashpw(str(u["password"]).encode(), bcrypt.gensalt(rounds=10)).decode()
                self.con.execute(
                    "INSERT INTO users(username, name, role, region, employee_id, password_hash) VALUES (?,?,?,?,?,?)",
                    (u["username"], u["name"], u["role"], u.get("region", "All"), u.get("employee_id"), pw),
                )
            self.con.commit()

    def verify(self, username: str, password: str) -> User | None:
        row = self.con.execute("SELECT * FROM users WHERE username = ? AND active = 1", (username.lower(),)).fetchone()
        if row is None:
            bcrypt.checkpw(password.encode(), _DUMMY_HASH)  # same timing whether or not the user exists
            return None
        if not bcrypt.checkpw(password.encode(), row["password_hash"].encode()):
            return None
        return self._user(row)

    def get_user(self, username: str) -> User | None:
        row = self.con.execute("SELECT * FROM users WHERE username = ? AND active = 1", (username,)).fetchone()
        return self._user(row) if row else None

    def list_users(self) -> list[dict]:
        rows = self.con.execute("SELECT username, name, role, region, active FROM users ORDER BY role, username")
        return [dict(r) for r in rows.fetchall()]

    @staticmethod
    def _user(row: sqlite3.Row) -> User:
        return User(
            username=row["username"],
            name=row["name"],
            role=row["role"],
            region=row["region"],
            employee_id=row["employee_id"],
        )

    # ------------------------------------------------------------ audit
    def log(
        self,
        user: User,
        question: str,
        route: str,
        outcome: str,
        sql: str = "",
        tables: list[str] | None = None,
        doc_ids: list[str] | None = None,
        denied: str = "",
        engine: str = "",
        latency_ms: float = 0.0,
    ) -> None:
        with self._lock:
            self.con.execute(
                "INSERT INTO audit(ts, username, role, question, route, outcome, sql, tables, doc_ids, denied_resource,"
                " engine, latency_ms) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    datetime.now(UTC).isoformat(timespec="seconds"),
                    user.username,
                    user.role,
                    question[:2000],
                    route,
                    outcome,
                    sql,
                    json.dumps(tables or []),
                    json.dumps(doc_ids or []),
                    denied,
                    engine,
                    latency_ms,
                ),
            )
            self.con.commit()

    def audit(self, limit: int = 200, outcome: str | None = None) -> list[dict]:
        q = "SELECT * FROM audit"
        args: tuple = ()
        if outcome:
            q += " WHERE outcome = ?"
            args = (outcome,)
        q += " ORDER BY id DESC LIMIT ?"
        rows = self.con.execute(q, (*args, limit)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["tables"] = json.loads(d["tables"] or "[]")
            d["doc_ids"] = json.loads(d["doc_ids"] or "[]")
            out.append(d)
        return out

    def audit_stats(self) -> dict:
        rows = self.con.execute("SELECT outcome, COUNT(*) n FROM audit GROUP BY outcome").fetchall()
        by_role = self.con.execute("SELECT role, COUNT(*) n FROM audit GROUP BY role ORDER BY n DESC").fetchall()
        return {"by_outcome": {r["outcome"]: r["n"] for r in rows}, "by_role": {r["role"]: r["n"] for r in by_role}}
