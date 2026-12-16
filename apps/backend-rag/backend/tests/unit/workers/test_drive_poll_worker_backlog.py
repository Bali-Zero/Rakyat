"""The worker measures and alarms after a recorded cycle, and never disturbs the cycle."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.workers import drive_poll_worker as worker
from backend.workers.drive_poll_worker import DrivePollWorkerConfig, run_once

T0 = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
CANARY = "CANARY-folder-1a2b3c"


class _Acquire:
    def __init__(self, conn: Any) -> None:
        self.conn = conn

    async def __aenter__(self) -> Any:
        return self.conn

    async def __aexit__(self, *_args: Any) -> bool:
        return False


class _Pool:
    """system_settings kept in a dict; every write is logged in order."""

    def __init__(self, settings: dict[str, str] | None = None) -> None:
        self.settings = dict(settings or {})
        self.writes: list[str] = []
        self.closed = False
        self.conn = MagicMock()
        self.conn.fetchval = AsyncMock(side_effect=self._fetchval)
        self.conn.execute = AsyncMock(side_effect=self._execute)

    async def _fetchval(self, sql: str, *args: Any) -> Any:
        key = args[0] if args else "drive_poll_page_token"
        return self.settings.get(key)

    async def _execute(self, _sql: str, key: str, value: str) -> None:
        self.writes.append(key)
        self.settings[key] = value

    def acquire(self) -> _Acquire:
        return _Acquire(self.conn)

    async def close(self) -> None:
        self.closed = True


def _config(*, once: bool = True) -> DrivePollWorkerConfig:
    return DrivePollWorkerConfig(
        database_url="postgresql://test/db",
        interval_seconds=300,
        jitter_seconds=0,
        timeout_seconds=840,
        inline_ocr=False,
        once=once,
    )


def _measured(now: datetime, waiting: int = 5) -> dict[str, Any]:
    return {"changes_waiting": waiting, "complete": True, "measured_at": now.isoformat()}


async def _cycle(
    pool: _Pool, result: dict[str, Any], *, measure: AsyncMock, once: bool = True
) -> Any:
    with (
        patch(
            "backend.workers.drive_poll_worker.asyncpg.create_pool",
            new=AsyncMock(return_value=pool),
        ),
        patch(
            "backend.workers.drive_poll_worker.poll_drive_changes",
            new=AsyncMock(return_value=result),
        ),
        patch("backend.workers.drive_poll_worker.measure_backlog", new=measure),
        patch("backend.workers.drive_poll_worker.ServiceAccountDriveService", new=MagicMock()),
    ):
        return await run_once(_config(once=once))


PARTIAL = {"status": "partial", "more_pages": True, "oldest_change_time": "2026-11-20T00:00:00Z"}


async def test_the_steps_run_after_the_state_is_recorded_and_with_once() -> None:
    pool = _Pool({"drive_poll_page_token": "tok-now"})
    measure = AsyncMock(return_value=_measured(T0))
    result = await _cycle(pool, dict(PARTIAL), measure=measure, once=True)
    assert result["status"] == "partial"
    status_at = pool.writes.index("drive_poll_worker_last_result")
    assert pool.writes.index("drive_poll_progress") > status_at
    assert pool.writes.index("drive_poll_backlog") > status_at
    assert measure.await_count == 1
    assert measure.await_args.kwargs["start_token"] == "tok-now"
    assert json.loads(pool.settings["drive_poll_progress"])["cycles"] == 1
    assert json.loads(pool.settings["drive_poll_backlog"])["changes_waiting"] == 5
    assert pool.settings["drive_poll_page_token"] == "tok-now"


async def test_a_raising_measure_changes_nothing_of_the_cycle_and_logs_no_text(
    caplog: pytest.LogCaptureFixture,
) -> None:
    pool = _Pool({"drive_poll_page_token": "tok-now"})
    measure = AsyncMock(side_effect=RuntimeError(CANARY))
    with caplog.at_level(logging.DEBUG):
        result = await _cycle(pool, dict(PARTIAL), measure=measure)
    assert result["status"] == "partial"
    assert pool.settings["drive_poll_worker_last_status"] == "partial"
    assert pool.settings["drive_poll_worker_last_error"] == ""
    assert pool.settings["drive_poll_page_token"] == "tok-now"
    assert "drive_poll_backlog" not in pool.settings
    assert "drive_poll_progress" in pool.settings  # the other step is not stopped
    assert CANARY not in caplog.text
    assert "RuntimeError" in caplog.text
    assert sum(1 for r in caplog.records if "step failed" in r.getMessage()) == 1
    assert all(r.exc_info is None for r in caplog.records if "step failed" in r.getMessage())


async def test_a_raising_progress_changes_nothing_of_the_cycle_and_logs_no_text(
    caplog: pytest.LogCaptureFixture,
) -> None:
    pool = _Pool({"drive_poll_page_token": "tok-now"})
    measure = AsyncMock(return_value=_measured(T0))
    with (
        caplog.at_level(logging.DEBUG),
        patch("backend.workers.drive_poll_worker.next_progress", side_effect=ValueError(CANARY)),
    ):
        result = await _cycle(pool, dict(PARTIAL), measure=measure)
    assert result["status"] == "partial"
    assert pool.settings["drive_poll_worker_last_status"] == "partial"
    assert pool.settings["drive_poll_page_token"] == "tok-now"
    assert "drive_poll_progress" not in pool.settings
    assert "drive_poll_backlog" in pool.settings  # the other step is not stopped
    assert CANARY not in caplog.text
    assert "ValueError" in caplog.text


@pytest.mark.parametrize(
    "status", ["error", "timeout", "circuit_open", "already_running", "initialized"]
)
async def test_no_step_after_a_cycle_that_is_not_ok_partial_or_no_changes(status: str) -> None:
    pool = _Pool({"drive_poll_page_token": "tok-now"})
    measure = AsyncMock(return_value=_measured(T0))
    await _cycle(pool, {"status": status, "more_pages": True}, measure=measure)
    assert "drive_poll_progress" not in pool.settings
    assert "drive_poll_backlog" not in pool.settings
    measure.assert_not_awaited()


async def test_measure_is_due_every_6_hours_and_survives_a_restart() -> None:
    pool = _Pool({"drive_poll_page_token": "tok-now"})
    clock = {"now": T0}

    async def fake_measure(*_a: Any, **_k: Any) -> dict[str, Any]:
        return _measured(clock["now"])

    measure = AsyncMock(side_effect=fake_measure)
    with (
        patch("backend.workers.drive_poll_worker.ServiceAccountDriveService", new=MagicMock()),
        patch("backend.workers.drive_poll_worker.measure_backlog", new=measure),
    ):
        await worker._after_cycle(pool, dict(PARTIAL), T0)
        assert measure.await_count == 1
        for later in (timedelta(minutes=5), timedelta(hours=5, minutes=59)):
            clock["now"] = T0 + later
            await worker._after_cycle(pool, dict(PARTIAL), clock["now"])
        assert measure.await_count == 1  # nothing in memory: only system_settings remembers
        clock["now"] = T0 + timedelta(hours=6, minutes=1)
        await worker._after_cycle(pool, dict(PARTIAL), clock["now"])
        assert measure.await_count == 2


async def test_a_garbled_saved_measure_is_due() -> None:
    pool = _Pool({"drive_poll_page_token": "t", "drive_poll_backlog": "{not json"})
    measure = AsyncMock(return_value=_measured(T0))
    with (
        patch("backend.workers.drive_poll_worker.ServiceAccountDriveService", new=MagicMock()),
        patch("backend.workers.drive_poll_worker.measure_backlog", new=measure),
    ):
        await worker._after_cycle(pool, dict(PARTIAL), T0)
    assert measure.await_count == 1


async def test_nothing_waiting_saves_zero_without_drive_and_only_when_not_already_zero() -> None:
    pool = _Pool({"drive_poll_page_token": "t"})
    measure = AsyncMock()
    ok = {"status": "ok", "more_pages": False}
    with (
        patch("backend.workers.drive_poll_worker.ServiceAccountDriveService") as drive,
        patch("backend.workers.drive_poll_worker.measure_backlog", new=measure),
    ):
        await worker._after_cycle(pool, ok, T0)
        assert json.loads(pool.settings["drive_poll_backlog"])["changes_waiting"] == 0
        pool.writes.clear()
        await worker._after_cycle(pool, ok, T0 + timedelta(minutes=5))
        assert "drive_poll_backlog" not in pool.writes
        pool.settings["drive_poll_backlog"] = json.dumps(_measured(T0, waiting=9))
        await worker._after_cycle(pool, {"status": "no_changes", "more_pages": False}, T0)
        assert json.loads(pool.settings["drive_poll_backlog"])["changes_waiting"] == 0
    measure.assert_not_awaited()
    drive.assert_not_called()


async def test_the_window_survives_a_restart_through_system_settings() -> None:
    pool = _Pool({"drive_poll_page_token": "t", "drive_poll_backlog": json.dumps(_measured(T0))})
    now = T0
    for _ in range(36):
        old = (now - timedelta(hours=2)).isoformat()
        await worker._after_cycle(
            pool, {"status": "partial", "more_pages": True, "oldest_change_time": old}, now
        )
        now += timedelta(minutes=5)
    assert json.loads(pool.settings["drive_poll_progress"])["stuck"] is True


ATTEMPT = "drive_poll_backlog_attempt_at"


async def _walks_after(pool: _Pool, measure: AsyncMock, minutes: list[int]) -> list[int]:
    """Run a cycle at each offset (minutes after T0) and return the walk count after each."""
    counts = []
    with (
        patch("backend.workers.drive_poll_worker.ServiceAccountDriveService", new=MagicMock()),
        patch("backend.workers.drive_poll_worker.measure_backlog", new=measure),
    ):
        for m in minutes:
            await worker._after_cycle(pool, dict(PARTIAL), T0 + timedelta(minutes=m))
            counts.append(measure.await_count)
    return counts


async def test_a_failed_walk_waits_one_hour_and_then_tries_again() -> None:
    pool = _Pool({"drive_poll_page_token": "tok"})
    measure = AsyncMock(side_effect=OSError("down"))
    counts = await _walks_after(pool, measure, [0, 5, 10, 30, 59, 61])
    assert counts == [1, 1, 1, 1, 1, 2]  # one walk per hour, not one per cycle
    assert "drive_poll_backlog" not in pool.settings


async def test_the_attempt_is_written_before_the_walk_starts() -> None:
    pool = _Pool({"drive_poll_page_token": "tok"})
    seen: dict[str, Any] = {}

    async def crash(*_a: Any, **_k: Any) -> dict[str, Any]:
        seen["attempt"] = pool.settings.get(ATTEMPT)
        raise RuntimeError("process died in the middle")

    counts = await _walks_after(pool, AsyncMock(side_effect=crash), [0, 5])
    assert seen["attempt"] == T0.isoformat()
    assert counts == [1, 1]


async def test_a_good_measure_still_waits_six_hours_and_the_attempt_is_not_the_measure() -> None:
    pool = _Pool({"drive_poll_page_token": "tok"})
    measure = AsyncMock(side_effect=lambda *_a, **_k: _measured(T0))
    counts = await _walks_after(pool, measure, [0, 61, 359, 361])
    assert counts == [1, 1, 1, 2]  # the hour has passed at 61 but the measure is not 6 hours old


@pytest.mark.parametrize("garbled", ["never", "", "{}", "2999-01-01T00:00:00+00:00"])
async def test_an_unreadable_or_future_attempt_is_no_attempt(garbled: str) -> None:
    pool = _Pool({"drive_poll_page_token": "tok", ATTEMPT: garbled})
    counts = await _walks_after(pool, AsyncMock(return_value=_measured(T0)), [0])
    assert counts == [1]


async def test_a_zero_after_a_drain_does_not_postpone_the_next_measure() -> None:
    pool = _Pool({"drive_poll_page_token": "tok"})
    measure = AsyncMock(return_value=_measured(T0 + timedelta(minutes=125), waiting=40))
    with (
        patch("backend.workers.drive_poll_worker.ServiceAccountDriveService", new=MagicMock()),
        patch("backend.workers.drive_poll_worker.measure_backlog", new=measure),
    ):
        await worker._after_cycle(
            pool, {"status": "ok", "more_pages": False}, T0 + timedelta(minutes=120)
        )
        saved = json.loads(pool.settings["drive_poll_backlog"])
        assert saved["changes_waiting"] == 0 and saved["measured_at"]  # kept for readers
        assert measure.await_count == 0
        # changes wait again five minutes later: measured, not postponed by the zero
        await worker._after_cycle(pool, dict(PARTIAL), T0 + timedelta(minutes=125))
    assert measure.await_count == 1
    assert json.loads(pool.settings["drive_poll_backlog"])["changes_waiting"] == 40


async def test_a_drain_is_not_an_attempt_but_a_recent_attempt_still_waits() -> None:
    recent = (T0 - timedelta(minutes=10)).isoformat()
    pool = _Pool({"drive_poll_page_token": "tok", ATTEMPT: recent})
    counts = await _walks_after(pool, AsyncMock(return_value=_measured(T0)), [0, 49, 51])
    assert counts == [0, 0, 1]
    assert pool.settings[ATTEMPT] == (T0 + timedelta(minutes=51)).isoformat()
