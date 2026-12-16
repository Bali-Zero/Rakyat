"""The site promises e-mail reminders only while the job that sends them runs.

Real PostgreSQL for the recorded time, on a throwaway schema; skips when the isolated test
database is not reachable. No mail can leave: ``fire_due`` is replaced in every route test.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import AsyncIterator
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import asyncpg
import pytest
import pytest_asyncio

from backend.app.routers import funnel_email as mail_router
from backend.app.routers import visa_check as clock_router
from backend.services.notifications.funnel_email.liveness import (
    ALIVE_FOR,
    LAST_RUN_KEY,
    record_run,
    reminders_active,
)

_DSN = os.environ.get("TEST_DATABASE_URL", "postgresql://test:test@localhost:5433/test")
_MINUTE = timedelta(minutes=1)


def _stats(*, sent: int = 0, failed: int = 0) -> dict[str, int]:
    return {"due": sent + failed, "sent": sent, "skipped_render": 0, "failed": failed, "missed": 0}


@pytest_asyncio.fixture
async def pool() -> AsyncIterator[asyncpg.Pool]:
    try:
        admin = await asyncpg.connect(_DSN)
    except Exception:
        pytest.skip("isolated test Postgres is not reachable")
    schema = f"alive_t_{uuid.uuid4().hex[:12]}"
    try:
        await admin.execute(f"CREATE SCHEMA {schema}")
        await admin.execute(
            f"CREATE TABLE {schema}.system_settings (LIKE public.system_settings INCLUDING ALL)"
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


async def _last_run_was(pool: asyncpg.Pool, age: timedelta) -> None:
    await record_run(pool, _stats())
    await pool.execute(
        "UPDATE system_settings SET updated_at = NOW() - $2::interval WHERE key = $1",
        LAST_RUN_KEY,
        age,
    )


@pytest.mark.asyncio
async def test_a_job_that_never_ran_is_not_alive(pool):
    assert await reminders_active(pool) is False


@pytest.mark.asyncio
@pytest.mark.parametrize("stats", [_stats(), _stats(sent=2), _stats(sent=1, failed=3)])
async def test_a_run_that_worked_is_a_sign_of_life(pool, stats):
    await record_run(pool, stats)
    assert await reminders_active(pool) is True


@pytest.mark.asyncio
async def test_a_dead_job_stops_the_promise_and_a_new_run_restores_it(pool):
    await _last_run_was(pool, ALIVE_FOR - _MINUTE)
    assert await reminders_active(pool) is True
    await _last_run_was(pool, ALIVE_FOR + _MINUTE)
    assert await reminders_active(pool) is False
    await record_run(pool, _stats())
    assert await reminders_active(pool) is True


@pytest.mark.asyncio
async def test_a_run_in_which_every_mail_failed_is_not_a_sign_of_life(pool):
    await _last_run_was(pool, ALIVE_FOR + _MINUTE)
    await record_run(pool, _stats(failed=3))
    assert await reminders_active(pool) is False


@pytest.mark.asyncio
async def test_a_database_error_is_not_alive_and_never_raises(pool):
    await pool.execute("DROP TABLE system_settings")
    await record_run(pool, _stats(sent=1))
    assert await reminders_active(pool) is False


@pytest.mark.asyncio
async def test_the_sending_route_leaves_the_sign_and_a_refused_or_broken_call_does_not(
    pool, monkeypatch
):
    monkeypatch.setenv("INTERNAL_CRON_KEY", "synthetic-key")
    fire = AsyncMock(side_effect=RuntimeError("synthetic"))
    monkeypatch.setattr(mail_router, "fire_due", fire)

    with pytest.raises(mail_router.HTTPException):
        await mail_router.cron_fire_due(db_pool=pool, x_internal_key="wrong")
    with pytest.raises(RuntimeError):
        await mail_router.cron_fire_due(db_pool=pool, x_internal_key="synthetic-key")
    assert await reminders_active(pool) is False

    fire.side_effect = None
    fire.return_value = _stats(sent=1)
    answer = await mail_router.cron_fire_due(db_pool=pool, x_internal_key="synthetic-key")
    assert answer.sent == 1
    assert await reminders_active(pool) is True


@pytest.mark.asyncio
async def test_both_answers_of_the_clock_say_if_the_reminders_are_active(pool, monkeypatch):
    today = date.today()
    saved = SimpleNamespace(
        hash="clock8400001000",
        visa_type=clock_router.VisaType.C1,
        entry_date=today,
        expiry_date=today + timedelta(days=59),
        extensions_possible=2,
        extension_days=60,
        created_at=datetime.now(timezone.utc),
    )
    repo = clock_router.VisaCheckRepository
    monkeypatch.setattr(repo, "save_clock", AsyncMock(return_value=saved))
    monkeypatch.setattr(repo, "load_clock", AsyncMock(return_value=saved))
    monkeypatch.setattr(repo, "bump_view_count", AsyncMock())
    request = clock_router.ClockRequest(
        visa_type=clock_router.VisaType.C1, entry_date=today, in_country_now=True
    )

    async def answers() -> list[bool]:
        posted = await clock_router.submit_clock(request, db_pool=pool)
        read = await clock_router.get_clock(hash=saved.hash, db_pool=pool)
        return [posted.reminders_active, read.reminders_active]

    assert await answers() == [False, False]
    await record_run(pool, _stats())
    assert await answers() == [True, True]


@pytest.mark.asyncio
async def test_the_confirmation_page_promises_mail_only_while_the_job_is_alive(pool, monkeypatch):
    monkeypatch.setattr(mail_router, "confirm_reminders", AsyncMock(return_value=5))
    page = await mail_router.confirm_submit(token="t" * 16, db_pool=pool)
    assert b"not active at the moment" in page.body
    assert b"You will now receive" not in page.body

    await record_run(pool, _stats())
    page = await mail_router.confirm_submit(token="t" * 16, db_pool=pool)
    assert b"You will now receive your Visa Clock reminders." in page.body
    assert b"not active" not in page.body
