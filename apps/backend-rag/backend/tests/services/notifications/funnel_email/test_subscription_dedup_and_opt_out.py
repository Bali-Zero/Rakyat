"""Reminder subscriptions are deduplicated and a one-click opt-out holds.

The table has no unique key on (email, app, context_hash, trigger_type), so
the repository must serialize per email+app and check before inserting.
"""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone

import pytest

from backend.services.notifications.funnel_email import scheduler
from backend.services.notifications.funnel_email.scheduler import subscribe_visa_clock


@pytest.fixture(autouse=True)
def _no_confirmation_mail(monkeypatch):
    """These tests pin storage dedup only; the confirmation e-mail has its own file."""

    async def _skip(*_a, **_k):
        return None

    monkeypatch.setattr(scheduler, "_send_confirmation_once", _skip)


class FakeConn:
    """Tiny in-memory asyncpg-like connection, keyed on the statement issued."""

    def __init__(self, db: FakeDb) -> None:
        self.db = db

    @asynccontextmanager
    async def transaction(self):
        self.db.tx_depth += 1
        try:
            yield
        finally:
            self.db.tx_depth -= 1

    async def fetchval(self, sql: str, *args):
        self.db.log.append(("fetchval", " ".join(sql.split()), self.db.tx_depth))
        return None

    async def execute(self, sql: str, *args):
        self.db.log.append(("execute", " ".join(sql.split()), self.db.tx_depth))
        return "OK"

    async def fetchrow(self, sql: str, *args):
        s = " ".join(sql.split())
        self.db.log.append(("fetchrow", s, self.db.tx_depth))
        if s.startswith("SELECT pg_advisory_xact_lock"):
            return None
        if s.startswith("INSERT INTO email_subscriptions"):
            email, app, ch, trig, fire, token, payload = args
            row = {
                "id": len(self.db.rows) + 1,
                "email": email,
                "app": app,
                "context_hash": ch,
                "trigger_type": trig,
                "next_fire_at": fire,
                "fired_count": 0,
                "unsubscribed": False,
                "unsubscribe_token": token,
                "payload": json.loads(payload),
                "created_at": datetime.now(timezone.utc),
                "updated_at": datetime.now(timezone.utc),
            }
            self.db.rows.append(row)
            return row
        if s.startswith("SELECT") and "unsubscribed = TRUE" in s:
            email, app = args
            hits = [
                r
                for r in self.db.rows
                if r["email"] == email and r["app"] == app and r["unsubscribed"]
            ]
            return hits[-1] if hits else None
        if s.startswith("SELECT") and "context_hash = $3" in s:
            email, app, ch, trig = args
            for r in self.db.rows:
                if (r["email"], r["app"], r["context_hash"], r["trigger_type"]) == (
                    email,
                    app,
                    ch,
                    trig,
                ):
                    return r
            return None
        raise AssertionError(f"unexpected statement: {s}")


class FakeDb:
    def __init__(self) -> None:
        self.rows: list[dict] = []
        self.log: list[tuple[str, str, int]] = []
        self.tx_depth = 0

    @asynccontextmanager
    async def acquire(self):
        yield FakeConn(self)


def _subscribe(db: FakeDb, email: str, result_hash: str):
    return asyncio.run(
        subscribe_visa_clock(
            email=email,
            visa_type="C1",
            entry_date=date.today(),
            expiry_date=date.today() + timedelta(days=400),
            result_hash=result_hash,
            whatsapp_url="https://example.com/wa",
            pool=db,
        )
    )


def test_same_email_and_hash_twice_leaves_five_rows():
    db = FakeDb()
    first = _subscribe(db, "Person@Example.com ", "h1")
    second = _subscribe(db, "person@example.com", "h1")
    assert len(db.rows) == 5
    assert len(first) == 5
    assert [s.id for s in second] == [s.id for s in first]


def test_opt_out_holds_for_a_new_result_hash():
    db = FakeDb()
    _subscribe(db, "person@example.com", "h1")
    for r in db.rows:
        r["unsubscribed"] = True
        r["next_fire_at"] = None
    again = _subscribe(db, "person@example.com", "h2")
    assert again == []
    assert len(db.rows) == 5
    assert all(r["unsubscribed"] for r in db.rows)


def test_other_email_is_unaffected_by_an_opt_out():
    db = FakeDb()
    _subscribe(db, "person@example.com", "h1")
    for r in db.rows:
        r["unsubscribed"] = True
    other = _subscribe(db, "other@example.org", "h1")
    assert len(other) == 5
    assert len(db.rows) == 10
    assert all(not s.unsubscribed for s in other)


def test_advisory_lock_is_taken_in_a_transaction_before_any_insert():
    db = FakeDb()
    _subscribe(db, "person@example.com", "h1")
    lock_idx = next(i for i, (_, s, _) in enumerate(db.log) if "pg_advisory_xact_lock" in s)
    insert_idx = next(i for i, (_, s, _) in enumerate(db.log) if s.startswith("INSERT"))
    assert lock_idx < insert_idx
    assert db.log[lock_idx][2] >= 1
    assert db.log[insert_idx][2] >= 1
