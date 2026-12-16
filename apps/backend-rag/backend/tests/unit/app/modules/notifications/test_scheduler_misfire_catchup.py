"""A daily expiry check that starts late, or across a restart, is not lost.

Real AsyncIOScheduler and real job objects; the clock is injected (`sched._utcnow`, run times
passed to the executor function), no test sleeps and none reads the date it runs on.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

pytest.importorskip("apscheduler.executors.base")  # needs the real package, not a stub
from apscheduler.events import EVENT_JOB_EXECUTED, EVENT_JOB_MISSED  # noqa: E402
from apscheduler.executors.base import run_coroutine_job  # noqa: E402

from backend.app.modules.notifications import scheduler as sched  # noqa: E402

DAILY, HOURLY, CATCHUP = "daily_notification_check", "hourly_pending_send", "daily_check_catchup"
TZ = sched.CronTrigger(hour=sched.DAILY_CHECK_HOUR, minute=0).timezone


def _at(y: int, mo: int, d: int, h: int = 0, mi: int = 0, s: int = 0) -> datetime:
    """A wall-clock moment in the zone of the daily trigger."""
    return datetime(y, mo, d, h, mi, s, tzinfo=TZ)


def _pool() -> MagicMock:
    @asynccontextmanager
    async def acquire():
        yield MagicMock()

    pool = MagicMock()
    pool.acquire = acquire
    return pool


async def _started(monkeypatch, now: datetime, pool: object = "pool"):
    monkeypatch.setattr(sched, "_utcnow", lambda: now)
    s = sched.NotificationScheduler(db_pool=_pool() if pool == "pool" else pool)
    s._daily_check = AsyncMock()
    s._send_pending_alerts = AsyncMock()
    await s.start()
    return s


@pytest.mark.asyncio
async def test_both_jobs_carry_grace_coalesce_and_one_instance(monkeypatch):
    s = await _started(monkeypatch, _at(2026, 1, 31, 3))
    try:
        for job_id, grace in ((DAILY, 3600), (HOURLY, 3000)):
            job = s.scheduler.get_job(job_id)
            assert (job.misfire_grace_time, job.coalesce, job.max_instances) == (grace, True, 1)
    finally:
        await s.stop()


@pytest.mark.asyncio
@pytest.mark.parametrize("job_id", [DAILY, HOURLY])
async def test_a_job_90_seconds_late_still_runs(monkeypatch, job_id):
    s = await _started(monkeypatch, _at(2026, 1, 31, 3))
    try:
        job = s.scheduler.get_job(job_id)
        late = datetime.now(TZ) - timedelta(seconds=90)
        events = await run_coroutine_job(job, "default", [late], "test")
        assert [e.code for e in events] == [EVENT_JOB_EXECUTED]
        job.func.assert_awaited_once()
        # and past the window it is still dropped, so the grace is a bound and not an "always"
        job.func.reset_mock()
        way_late = datetime.now(TZ) - timedelta(hours=2)
        events = await run_coroutine_job(job, "default", [way_late], "test")
        assert [e.code for e in events] == [EVENT_JOB_MISSED]
        job.func.assert_not_awaited()
    finally:
        await s.stop()


@pytest.mark.asyncio
async def test_several_missed_runs_collapse_into_one(monkeypatch):
    s = await _started(monkeypatch, _at(2026, 1, 31, 3))
    try:
        job = s.scheduler.get_job(HOURLY)
        job.modify(next_run_time=datetime.now(TZ) - timedelta(hours=3, minutes=30))
        executor = s.scheduler._lookup_executor("default")
        executor.submit_job = MagicMock()
        s.scheduler._process_jobs()
        (submitted_job, run_times), _ = executor.submit_job.call_args
        assert submitted_job.id == HOURLY
        assert len(run_times) == 1
    finally:
        await s.stop()


@pytest.mark.asyncio
async def test_a_missed_job_is_said_at_warning_with_fixed_words(monkeypatch, caplog):
    s = await _started(monkeypatch, _at(2026, 1, 31, 3))
    try:
        assert any(cb == s._on_job_missed for cb, _ in s.scheduler._listeners)
        with caplog.at_level(logging.WARNING, logger=sched.logger.name):
            s._on_job_missed(SimpleNamespace(job_id=DAILY))
        rec = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert rec and "Scheduled job missed its window" in rec[0].getMessage()
    finally:
        await s.stop()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("now", "catch_up"),
    [
        (_at(2026, 1, 31, 8, 59, 59), False),  # before the time: nothing to do
        (_at(2026, 3, 1, 0, 30), False),  # first minutes of a month
        (_at(2026, 12, 31, 0, 0), False),  # start of the last day of the year
        (_at(2026, 1, 31, 9, 0, 0), True),  # exactly the time
        (_at(2026, 1, 31, 9, 0, 2), True),  # within the grace
        (_at(2026, 12, 31, 23, 59), True),  # month and year end, hours later
        (_at(2026, 3, 1, 14, 0), True),
    ],
)
async def test_the_catch_up_is_planned_only_after_the_time(monkeypatch, now, catch_up):
    s = await _started(monkeypatch, now)
    try:
        job = s.scheduler.get_job(CATCHUP)
        assert (job is not None) is catch_up
        if catch_up:
            assert job.func == s._daily_check
            assert job.trigger.run_date == now + timedelta(seconds=sched.CATCHUP_DELAY_S)
            s._daily_check.assert_not_awaited()  # the start itself runs nothing
    finally:
        await s.stop()


@pytest.mark.asyncio
async def test_no_pool_plans_no_catch_up(monkeypatch):
    s = await _started(monkeypatch, _at(2026, 1, 31, 12), pool=None)
    try:
        assert s.scheduler.get_job(CATCHUP) is None
    finally:
        await s.stop()


@pytest.mark.asyncio
async def test_two_starts_close_together_plan_one_catch_up(monkeypatch):
    s = await _started(monkeypatch, _at(2026, 1, 31, 12))
    try:
        await s.start()  # already running: refused
        first = await _started(monkeypatch, _at(2026, 1, 31, 12, 0, 5))  # a second process object
        try:
            assert [j.id for j in s.scheduler.get_jobs()].count(CATCHUP) == 1
            assert [j.id for j in first.scheduler.get_jobs()].count(CATCHUP) == 1
        finally:
            await first.stop()
    finally:
        await s.stop()


def _db(rows: set, sent_today: set = frozenset()):
    """A fake pool: the unique key (client, type) of one day, as the real index enforces it."""
    conn = MagicMock()

    async def execute(sql, client_id, alert_type, *rest):
        assert "ON CONFLICT (client_id, alert_type, created_date)" in sql
        if (client_id, alert_type) not in rows:  # the unique index stops the second row
            rows.add((client_id, alert_type))
            pool.new.append((client_id, alert_type))

    async def fetchval(sql, client_id, alert_type):  # AlertDeduplicator: last sent_at
        return datetime.now(TZ) if (client_id, alert_type) in sent_today else None

    conn.execute, conn.fetchval = execute, fetchval

    @asynccontextmanager
    async def acquire():
        yield conn

    pool = MagicMock()
    pool.acquire = acquire
    pool.new = []
    return pool


def _alert(client_id: int, kind: str) -> SimpleNamespace:
    st = SimpleNamespace(value="pending")
    return SimpleNamespace(
        client_id=client_id,
        alert_type=SimpleNamespace(value=kind),
        status=st,
        message="m",
        email_subject="s",
        email_body="b",
        created_at=datetime.now(TZ),
    )


async def _check(monkeypatch, pool, alerts):
    s = sched.NotificationScheduler(db_pool=pool)
    checker = MagicMock()
    checker.check_all_clients.return_value = alerts
    service = MagicMock()
    service.get_pending_alerts = AsyncMock(return_value=[])
    service.process_alerts_batch = AsyncMock()
    monkeypatch.setattr(sched, "get_clients_from_db", AsyncMock(return_value=[object()]))
    monkeypatch.setattr(sched, "ExpiryChecker", lambda: checker)
    monkeypatch.setattr(sched, "NotificationService", lambda _pool: service)
    await s._daily_check()
    return service


@pytest.mark.asyncio
async def test_a_repeated_check_over_rows_already_there_writes_and_sends_nothing(monkeypatch):
    rows = {(1, "visa_warning"), (2, "passport_warning")}
    alerts = [_alert(1, "visa_warning"), _alert(2, "passport_warning")]
    for _ in range(2):
        pool = _db(rows)
        service = await _check(monkeypatch, pool, alerts)
        assert pool.new == []
    assert rows == {(1, "visa_warning"), (2, "passport_warning")}
    service.process_alerts_batch.assert_not_awaited()  # nothing pending, so no provider call


@pytest.mark.asyncio
async def test_an_alert_already_sent_today_is_not_even_offered_again(monkeypatch):
    rows: set = set()
    pool = _db(rows, sent_today={(1, "visa_warning")})
    await _check(monkeypatch, pool, [_alert(1, "visa_warning"), _alert(2, "visa_warning")])
    assert rows == {(2, "visa_warning")}


@pytest.mark.asyncio
async def test_a_second_run_after_a_partial_first_one_inserts_only_the_missing(monkeypatch):
    rows = {(1, "visa_warning")}  # the first run died after one row
    alerts = [_alert(1, "visa_warning"), _alert(2, "visa_warning"), _alert(3, "birthday")]
    pool = _db(rows)
    await _check(monkeypatch, pool, alerts)
    assert pool.new == [(2, "visa_warning"), (3, "birthday")]
    assert rows == {(1, "visa_warning"), (2, "visa_warning"), (3, "birthday")}


@pytest.mark.asyncio
async def test_a_planned_catch_up_is_said_at_info(monkeypatch, caplog):
    with caplog.at_level(logging.INFO, logger=sched.logger.name):
        s = await _started(monkeypatch, _at(2026, 1, 31, 12))
    await s.stop()
    assert any(
        r.levelno == logging.INFO and "planned after a start past its time" in r.getMessage()
        for r in caplog.records
    )
