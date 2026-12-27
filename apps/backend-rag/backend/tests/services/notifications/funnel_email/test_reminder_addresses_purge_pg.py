"""The e-mail addresses of the visa reminders go after 90 days, or at the visa date -- real PostgreSQL.

Addresses are synthetic (example.test). Runs on a throwaway schema cloned from the migrated test
database; skips when the isolated test Postgres is not reachable.
"""

from __future__ import annotations

import asyncio
import json
import os
import uuid
from collections.abc import AsyncIterator
from datetime import date, timedelta
from types import SimpleNamespace

import asyncpg
import pytest
import pytest_asyncio

from backend.app import main_api
from backend.services.notifications.funnel_email import repository
from backend.services.notifications.funnel_email.repository import (
    REMINDER_MAX_AGE_DAYS,
    EmailSubscriptionRepository,
    purge_old_reminders,
)

_DSN = os.environ.get("TEST_DATABASE_URL", "postgresql://test:test@localhost:5433/test")
_OLD = REMINDER_MAX_AGE_DAYS + 1


@pytest_asyncio.fixture
async def pool() -> AsyncIterator[asyncpg.Pool]:
    try:
        admin = await asyncpg.connect(_DSN)
    except Exception:
        pytest.skip("isolated test Postgres is not reachable")
    schema = f"rempurge_t_{uuid.uuid4().hex[:12]}"
    try:
        await admin.execute(f"CREATE SCHEMA {schema}")
        await admin.execute(
            f"SET search_path = {schema};"
            " CREATE TABLE email_subscriptions"
            " (LIKE public.email_subscriptions INCLUDING ALL);"
        )
        p = await asyncpg.create_pool(
            _DSN, min_size=1, max_size=2, server_settings={"search_path": schema}
        )
        try:
            yield p
        finally:
            await p.close()
    finally:
        await admin.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        await admin.close()


async def _row(
    pool: asyncpg.Pool,
    name: str,
    *,
    age: int,
    app: str = "visa_clock",
    payload: str | None = "{}",
    opted_out: bool = False,
    who: str | None = None,
) -> None:
    await pool.execute(
        """
        INSERT INTO email_subscriptions
            (email, app, context_hash, trigger_type, unsubscribed, unsubscribe_token, payload, created_at)
        VALUES (COALESCE($6, $1) || '@example.test', $2, $1, 'visa_clock_d7', $3, $1, $4::text::jsonb,
                NOW() - make_interval(days => $5))
        """,
        name,
        app,
        opted_out,
        payload,
        age,
        who,
    )


async def _left(pool: asyncpg.Pool) -> set[str]:
    return {
        r["context_hash"] for r in await pool.fetch("SELECT context_hash FROM email_subscriptions")
    }


async def _day(pool: asyncpg.Pool, days: int) -> str:
    today: date = await pool.fetchval("SELECT CURRENT_DATE")
    return (today + timedelta(days=days)).isoformat()


async def test_an_address_goes_after_the_limit_and_not_before(pool: asyncpg.Pool) -> None:
    past = json.dumps({"expiry_date": await _day(pool, -1)})
    await _row(pool, "old", age=_OLD, payload=past)
    await _row(pool, "old_opted_out", age=_OLD, payload=past, opted_out=True)
    await _row(pool, "young", age=REMINDER_MAX_AGE_DAYS - 1, payload=past)

    assert await purge_old_reminders(pool) == 2
    assert await _left(pool) == {"young"}


async def test_a_reminder_stays_until_its_date_the_day_included(pool: asyncpg.Pool) -> None:
    for name, days in (("yesterday", -1), ("today", 0), ("tomorrow", 1)):
        day = await _day(pool, days)
        await _row(pool, f"visa_{name}", age=_OLD, payload=json.dumps({"expiry_date": day}))
        await _row(
            pool,
            f"trip_{name}",
            age=_OLD,
            app="visa_match",
            payload=json.dumps({"arrival_date": day}),
        )

    assert await purge_old_reminders(pool) == 2
    assert await _left(pool) == {"visa_today", "visa_tomorrow", "trip_today", "trip_tomorrow"}


async def test_the_date_is_read_in_a_payload_stored_as_a_json_string(pool: asyncpg.Pool) -> None:
    for name, days in (("past", -1), ("future", 30)):
        inner = json.dumps({"expiry_date": await _day(pool, days)})
        await _row(pool, name, age=_OLD, payload=json.dumps(inner))
    assert (
        await pool.fetchval(
            "SELECT count(*) FROM email_subscriptions WHERE jsonb_typeof(payload) = 'string'"
        )
        == 2
    )

    assert await purge_old_reminders(pool) == 1
    assert await _left(pool) == {"future"}


async def test_without_a_date_the_ninety_days_alone_decide(pool: asyncpg.Pool) -> None:
    await _row(pool, "no_date_old", age=_OLD)
    await _row(pool, "null_date_old", age=_OLD, payload='{"expiry_date": null}')
    await _row(pool, "no_payload_old", age=_OLD, payload=None)
    await _row(pool, "no_date_young", age=1)

    assert await purge_old_reminders(pool) == 3
    assert await _left(pool) == {"no_date_young"}


async def test_an_old_unsubscribe_link_still_stops_the_reminder_that_is_left(
    pool: asyncpg.Pool,
) -> None:
    past = json.dumps({"expiry_date": await _day(pool, -1)})
    ahead = json.dumps({"expiry_date": await _day(pool, 30)})
    await _row(pool, "old_visa_0123456789", age=_OLD, payload=past, who="two")
    await _row(pool, "new_visa_0123456789", age=5, payload=ahead, who="two")
    await _row(pool, "same_person_trip", age=_OLD, app="visa_match", payload=past, who="two")
    await _row(pool, "alone", age=_OLD, payload=past)

    assert await purge_old_reminders(pool) == 2  # the other app and the other person
    assert await _left(pool) == {"old_visa_0123456789", "new_visa_0123456789"}

    assert await EmailSubscriptionRepository(pool).unsubscribe_by_token("old_visa_0123456789") == 2

    await pool.execute(
        "UPDATE email_subscriptions SET payload = $1::text::jsonb", past
    )  # the last visa is over as well: the rows go, each at its age
    assert await purge_old_reminders(pool) == 1
    assert await _left(pool) == {"new_visa_0123456789"}


async def test_rows_of_another_app_are_not_touched(pool: asyncpg.Pool) -> None:
    await _row(pool, "other", age=400, app="tax_gap")

    assert await purge_old_reminders(pool) == 0
    assert await _left(pool) == {"other"}


async def test_one_turn_deletes_at_most_the_limit(pool: asyncpg.Pool) -> None:
    for n in range(3):
        await _row(pool, f"r{n}", age=_OLD)

    assert await purge_old_reminders(pool, limit=2) == 2
    assert await purge_old_reminders(pool, limit=2) == 1


async def test_a_database_error_is_logged_by_class_and_not_raised(caplog) -> None:
    class Broken:
        def acquire(self):
            raise RuntimeError("person@example.test")

    with caplog.at_level("WARNING"):
        assert await purge_old_reminders(Broken()) == 0
    assert "RuntimeError" in caplog.text
    assert "example.test" not in caplog.text


async def test_the_hourly_visa_purge_calls_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """The job that sends reminders is not started in production, so the purge must not live there."""
    pool, calls, sleeps = object(), [], []

    async def fake_purge(got: object, *, limit: int) -> int:
        calls.append((got, limit))
        return 0

    async def no_sessions(got: object, *, limit: int) -> int:
        return 0

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        if len(sleeps) == 3:
            raise asyncio.CancelledError

    monkeypatch.setattr(repository, "purge_old_reminders", fake_purge)
    monkeypatch.setattr("backend.app.routers.visa_oracle._purge_expired_sessions", no_sessions)
    monkeypatch.setattr(main_api.asyncio, "sleep", fake_sleep)

    with pytest.raises(asyncio.CancelledError):
        await main_api._run_visa_oracle_sessions_purge_scheduler(
            SimpleNamespace(state=SimpleNamespace(db_pool=pool))
        )
    assert calls == [(pool, main_api._VISA_ORACLE_PURGE_LIMIT)] * 2
