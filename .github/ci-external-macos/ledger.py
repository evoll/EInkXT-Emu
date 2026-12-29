#!/usr/bin/env python3
"""Persistent single-dispatch reservation for a dedicated CI coordinator.

Store the SQLite database on persistent, private storage. A missing database
must NOT be treated as an empty one by the dispatching process.
"""
import contextlib
import json
import sqlite3
from pathlib import Path
from datetime import datetime, timezone

from request_plan import plan
from artifacts import version_for

SCHEMA = """
CREATE TABLE IF NOT EXISTS reservations (
  ref TEXT NOT NULL,
  sha TEXT NOT NULL,
  provider TEXT NOT NULL CHECK(provider IN ('codemagic','circleci')),
  minutes INTEGER NOT NULL CHECK(minutes >= 120),
  request TEXT NOT NULL,
  state TEXT NOT NULL CHECK(state IN ('reserved','submitting','submitted','unknown','terminal')),
  remote_id TEXT,
  outcome TEXT,
  updated_at TEXT NOT NULL,
  PRIMARY KEY(ref,sha)
);
CREATE UNIQUE INDEX IF NOT EXISTS only_one_active
ON reservations ((1)) WHERE state != 'terminal';
"""


def now():
    return datetime.now(timezone.utc).isoformat()


class Ledger:
    def __init__(self, path, *, initialize=False):
        self.path = Path(path).resolve()
        if not initialize and not self.path.is_file():
            raise ValueError("Persistent ledger missing; do not dispatch")
        self.db = sqlite3.connect(self.path, isolation_level=None, timeout=30)
        self.db.row_factory = sqlite3.Row
        if initialize:
            self.db.executescript(SCHEMA)
        else:
            self.db.execute("SELECT state FROM reservations LIMIT 1")

    def close(self):
        self.db.close()

    @contextlib.contextmanager
    def transaction(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self.db.rollback()
            raise
        else:
            self.db.commit()

    def get(self, ref, sha):
        row = self.db.execute("SELECT * FROM reservations WHERE ref=? AND sha=?",
                              (ref, sha)).fetchone()
        return dict(row) if row else None

    def active(self):
        row = self.db.execute("SELECT ref,sha,provider,minutes,state,remote_id,outcome,updated_at FROM reservations WHERE state != 'terminal'").fetchone()
        return dict(row) if row else None

    def reserve(self, budgets, minutes, ref, sha, config, *, verified_at=None):
        """Return a new reservation or reject any duplicate/active job.
        Balances must be freshly verified against the provider account; the
        ledger does not guess monthly renewal dates or actual billed minutes.
        """
        version_for(ref, sha)
        if type(minutes) is not int or minutes < 120:
            raise ValueError("Invalid minute reservation")
        with self.transaction():
            if self.get(ref, sha):
                raise ValueError("Ref and SHA already reserved; reconcile first")
            # A moved release tag is also not silently re-built.
            if ref != "ci/runner-modernization" and self.db.execute(
                    "SELECT 1 FROM reservations WHERE ref=?", (ref,)).fetchone():
                raise ValueError("Release tag was already reserved with another SHA")
            if self.db.execute("SELECT 1 FROM reservations WHERE state != 'terminal'").fetchone():
                raise ValueError("Another external build is reserved or not reconciled")
            request = plan(budgets, minutes, ref, sha, config)
            if request["provider"] == "none":
                return request
            if verified_at is not None:
                verified = datetime.fromisoformat(verified_at)
                last = self.db.execute(
                    "SELECT MAX(updated_at) FROM reservations WHERE provider=? AND state='terminal'",
                    (request["provider"],)).fetchone()[0]
                if verified.tzinfo is None or (last and verified <= datetime.fromisoformat(last)):
                    raise ValueError("Provider budget must be reverified after previous terminal run")
            self.db.execute(
                "INSERT INTO reservations VALUES(?,?,?,?,?,'reserved',NULL,NULL,?)",
                (ref, sha, request["provider"], minutes, json.dumps(request), now()))
            return request

    def begin_submission(self, ref, sha):
        """Durably mark before making one POST. Never replay after a crash."""
        with self.transaction():
            row = self.get(ref, sha)
            if not row or row["state"] != "reserved":
                raise ValueError("No unused reservation; do not submit")
            self.db.execute("UPDATE reservations SET state='submitting',updated_at=? WHERE ref=? AND sha=?",
                            (now(), ref, sha))
            return json.loads(row["request"])

    def submitted(self, ref, sha, remote_id):
        if not isinstance(remote_id, str) or not remote_id.strip():
            raise ValueError("Missing remote build ID")
        with self.transaction():
            row = self.get(ref, sha)
            if not row or row["state"] not in ("submitting", "unknown"):
                raise ValueError("No unresolved submission")
            self.db.execute(
                "UPDATE reservations SET state='submitted',remote_id=?,updated_at=? WHERE ref=? AND sha=?",
                (remote_id, now(), ref, sha))

    def uncertain(self, ref, sha):
        with self.transaction():
            row = self.get(ref, sha)
            if not row or row["state"] != "submitting":
                raise ValueError("No in-flight submission")
            self.db.execute("UPDATE reservations SET state='unknown',updated_at=? WHERE ref=? AND sha=?",
                            (now(), ref, sha))

    def finish(self, ref, sha, outcome, *, confirmed_remote_id=None, confirmed_not_started=False):
        """Only release the global lock when the provider is reconciled.
        Caller must have independently verified the terminal status/identity or
        proved that no build was started. No automatic fallback on failure.
        """
        if outcome not in ("success", "failed", "cancelled", "not-started"):
            raise ValueError("Invalid terminal outcome")
        with self.transaction():
            row = self.get(ref, sha)
            if not row or row["state"] == "terminal":
                raise ValueError("No active reservation")
            if outcome == "not-started":
                if row["state"] == "submitted" or confirmed_not_started is not True:
                    raise ValueError("Cannot establish that no build started")
            elif row["state"] != "submitted" or not confirmed_remote_id or row["remote_id"] != confirmed_remote_id:
                raise ValueError("Remote terminal identity not verified")
            self.db.execute("UPDATE reservations SET state='terminal',outcome=?,updated_at=? WHERE ref=? AND sha=?",
                            (outcome, now(), ref, sha))

