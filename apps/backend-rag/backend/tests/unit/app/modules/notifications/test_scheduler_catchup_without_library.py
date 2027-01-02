"""The late-start catch-up and the repeated daily check, without the scheduler library.

`AsyncIOScheduler`, `CronTrigger` and `DateTrigger` are replaced by recorders, so these run in the
hosted checks (where apscheduler is not installed) as well as with the real library. The clock is
injected through `sched._utcnow`; no test sleeps or reads the date it runs on.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.tests.apscheduler_stub import install_if_missing

install_if_missing()

from backend.app.modules.notifications import scheduler as sched  # noqa: E402

UTC = timezone.utc


class _Trigger:
    def __init__(self, *args, run_date=None, **kwargs) -> None:
        self.timezone, self.run_date = UTC, run_date


class _Recorder:
    def __init__(self, *args, **kwargs) -> None:
        self.jobs: list[dict] = []

    def add_listener(self, *args) -> None: ...

    def add_job(self, func, **kwargs) -> None:
        self.jobs.append({"func": func, **kwargs})

    def start(self) -> None: ...

    def get_jobs(self) -> list:
        return self.jobs


async def _start(monkeypatch, now: datetime, pool: object = object()) -> _Recorder:
    monkeypatch.setattr(sched, "AsyncIOScheduler", _Recorder)
    monkeypatch.setattr(sched, "CronTrigger", _Trigger)
    monkeypatch.setattr(sched, "DateTrigger", lambda run_date: _Trigger(run_date=run_date))
    monkeypatch.setattr(sched, "_utcnow", lambda: now)
    s = sched.NotificationScheduler(db_pool=pool)
    await s.start()
    return s.scheduler


def _by_id(rec: _Recorder) -> dict:
    return {j["id"]: j for j in rec.jobs}


@pytest.mark.asyncio
async def test_both_jobs_carry_grace_coalesce_and_one_instance(monkeypatch):
    jobs = _by_id(await _start(monkeypatch, datetime(2026, 1, 31, 3, tzinfo=UTC)))
    for job_id, grace in (("daily_notification_check", 3600), ("hourly_pending_send", 3000)):
        job = jobs[job_id]
        assert (job["misfire_grace_time"], job["coalesce"], job["max_instances"]) == (
            grace,
            True,
            1,
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("now", "planned"),
    [
        (datetime(2026, 1, 31, 8, 59, 59, tzinfo=UTC), False),
        (datetime(2026, 3, 1, 0, 30, tzinfo=UTC), False),
        (datetime(2026, 12, 31, 0, 0, tzinfo=UTC), False),
        (datetime(2026, 1, 31, 9, 0, 0, tzinfo=UTC), True),
        (datetime(2026, 1, 31, 9, 0, 2, tzinfo=UTC), True),
        (datetime(2026, 12, 31, 23, 59, tzinfo=UTC), True),
    ],
)
async def test_the_catch_up_is_planned_only_at_or_after_the_time(monkeypatch, now, planned):
    jobs = _by_id(await _start(monkeypatch, now))
    assert ("daily_check_catchup" in jobs) is planned
    if planned:
        job = jobs["daily_check_catchup"]
        assert job["trigger"].run_date == now + timedelta(seconds=sched.CATCHUP_DELAY_S)


@pytest.mark.asyncio
async def test_no_pool_plans_no_catch_up(monkeypatch):
    rec = await _start(monkeypatch, datetime(2026, 1, 31, 12, tzinfo=UTC), pool=None)
    assert "daily_check_catchup" not in _by_id(rec)


def _db(rows: set, sent_today: set = frozenset()):
    """A fake pool: the unique key (client, type) of one day, as the real index enforces it."""
    conn = MagicMock()

    async def execute(sql, client_id, alert_type, *rest):
        assert "ON CONFLICT (client_id, alert_type, created_date)" in sql
        if (client_id, alert_type) not in rows:  # the unique index stops the second row
            rows.add((client_id, alert_type))
            pool.new.append((client_id, alert_type))

    async def fetchval(sql, client_id, alert_type):  # AlertDeduplicator: last sent_at
        return datetime.now(UTC) if (client_id, alert_type) in sent_today else None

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
        created_at=datetime.now(UTC),
    )


async def _check(monkeypatch, pool, alerts):
    s = sched.NotificationScheduler(db_pool=pool)
    checker = MagicMock()
    checker.check_all_clients.return_value = alerts
    service = MagicMock()
    service.get_pending_alerts = AsyncMock(return_value=[])
    service.process_alerts_batch = AsyncMock()
    seen_days: list = []
    get_clients = AsyncMock(return_value=[object()])

    def _make_checker(*, today):
        seen_days.append(today)
        return checker

    monkeypatch.setattr(sched, "get_clients_from_db", get_clients)
    monkeypatch.setattr(sched, "ExpiryChecker", _make_checker)
    monkeypatch.setattr(sched, "NotificationService", lambda _pool: service)
    await s._daily_check()
    assert len(seen_days) == 1
    assert get_clients.await_args.kwargs["today"] == seen_days[0]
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
