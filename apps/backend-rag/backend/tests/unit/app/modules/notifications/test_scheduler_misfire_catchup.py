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


def _pool(trace: object = False) -> MagicMock:
    conn = MagicMock()
    conn.fetchval = (
        AsyncMock(side_effect=trace)
        if isinstance(trace, Exception)
        else AsyncMock(return_value=trace)
    )

    @asynccontextmanager
    async def acquire():
        yield conn

    pool = MagicMock()
    pool.acquire = acquire
    pool.conn = conn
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
            due = now.replace(hour=sched.DAILY_CHECK_HOUR, minute=0, second=0, microsecond=0)
            assert job.args == (due,)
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


@pytest.mark.asyncio
async def test_the_catch_up_runs_the_check_when_today_left_no_row(monkeypatch):
    due = _at(2026, 1, 31, 9)
    s = await _started(monkeypatch, due + timedelta(hours=1))
    s.db_pool = _pool(trace=False)
    await s._catch_up_daily_check(due)
    s._daily_check.assert_awaited_once()
    assert s.db_pool.conn.fetchval.await_args.args[1] == due  # asks for rows since the time
    await s.stop()


@pytest.mark.asyncio
async def test_the_catch_up_does_nothing_when_today_has_rows(monkeypatch):
    due = _at(2026, 1, 31, 9)
    s = await _started(monkeypatch, due + timedelta(hours=1))
    s.db_pool = _pool(trace=True)
    await s._catch_up_daily_check(due)
    s._daily_check.assert_not_awaited()
    await s.stop()


@pytest.mark.asyncio
async def test_a_failing_trace_query_neither_stops_the_start_nor_leaks(monkeypatch, caplog):
    due = _at(2026, 1, 31, 9)
    secret = "Zorblax Quenterfield Q9X7741K2"
    pool = _pool(trace=ValueError(secret))
    s = await _started(monkeypatch, due + timedelta(hours=1), pool=pool)  # the start goes on
    try:
        assert s.is_running and s.scheduler.get_job(CATCHUP) is not None
        with caplog.at_level(logging.DEBUG, logger=sched.logger.name):
            await s._catch_up_daily_check(due)  # does not raise
        s._daily_check.assert_awaited_once()  # fails open: a repeated check beats a lost one
        text = "\n".join(r.getMessage() + repr(vars(r)) for r in caplog.records)
        assert "Catch-up trace query failed: ValueError" in text
        assert "Quenterfield" not in text and "Q9X7741K2" not in text
    finally:
        await s.stop()


@pytest.mark.asyncio
async def test_a_catch_up_run_is_said_at_warning(monkeypatch, caplog):
    due = _at(2026, 1, 31, 9)
    s = await _started(monkeypatch, due + timedelta(hours=1))
    try:
        with caplog.at_level(logging.WARNING, logger=sched.logger.name):
            await s._catch_up_daily_check(due)
        assert any(
            r.levelno == logging.WARNING
            and "left no trace today, running it late" in r.getMessage()
            for r in caplog.records
        )
    finally:
        await s.stop()
