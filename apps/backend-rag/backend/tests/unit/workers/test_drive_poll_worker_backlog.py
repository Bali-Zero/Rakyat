"""The backlog task beside the Drive poll: real threads that block, a database double."""

from __future__ import annotations

import asyncio
import json
import threading
from datetime import UTC, datetime
from typing import Any
from unittest.mock import patch

import pytest

from backend.services.crm import drive_poll_backlog as bl
from backend.workers import drive_poll_worker as worker

pytestmark = pytest.mark.asyncio
NOW = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)


class Conn:
    """A connection double: answers by what the statement is, records every write."""

    def __init__(
        self, *, lock: bool = True, due: bool = True, position: str | None = "tok"
    ) -> None:
        self.lock, self.due, self.position = lock, due, position
        self.writes: list[str] = []
        self.dead = False
        self.close_hangs = False
        self.closed = self.terminated = False
        self.connects = 0

    async def fetchval(self, sql: str, *_args: Any) -> Any:
        if "pg_try_advisory_lock" in sql:
            return self.lock
        if "make_interval" in sql:
            return self.due
        if "drive_poll_page_token" in sql:
            return self.position
        if sql == "SELECT 1":
            if self.dead:
                raise ConnectionResetError
            return 1
        return NOW

    async def fetchrow(self, *_args: Any) -> dict[str, Any]:
        return {"now": NOW, "value": None}

    async def execute(self, _sql: str, key: str, value: str, *_rest: Any) -> None:
        self.writes.append(key)

    async def close(self) -> None:
        self.closed = True
        if self.close_hangs:
            await asyncio.Event().wait()

    def terminate(self) -> None:
        self.terminated = True


class Drive:
    """Its one request blocks on a real thread event until ``gate`` is set."""

    def __init__(self, gate: threading.Event | None = None) -> None:
        self.gate = gate or threading.Event()
        self.entered = threading.Event()
        self.service = self

    def changes(self) -> Drive:
        return self

    def list(self, **_kw: Any) -> Drive:
        return self

    def execute(self) -> dict[str, Any]:
        self.entered.set()
        assert self.gate.wait(15)
        return {"changes": [{"time": "2026-12-16T01:00:00Z"}, {"time": "x"}]}


def make(conn: Conn, drive: Drive | Exception | None = None) -> tuple[bl.BacklogMeasure, list[int]]:
    built: list[int] = []

    async def connect(*_a: Any, **_k: Any) -> Conn:
        conn.connects += 1
        return conn

    def make_client() -> Any:
        built.append(1)
        if isinstance(drive, Exception):
            raise drive
        return drive

    return bl.BacklogMeasure("postgresql://x/db", connect=connect, make_client=make_client), built


async def wait_for_thread(event: threading.Event) -> None:
    for _ in range(2000):
        if event.is_set():
            return
        await asyncio.sleep(0.005)
    raise AssertionError("the walk never started")


async def test_a_measure_writes_the_attempt_before_the_walk_and_then_the_record() -> None:
    gate = threading.Event()
    gate.set()
    conn = Conn()
    measurer, built = make(conn, Drive(gate))
    assert await measurer.measure() == "saved"
    assert conn.writes == [bl.ATTEMPT_KEY, bl.BACKLOG_KEY]
    assert conn.connects == 1  # lock, attempt and save are on one connection
    assert built == [1]
    assert conn.closed


@pytest.mark.parametrize(
    ("conn", "answer"),
    [
        (Conn(lock=False), "locked"),
        (Conn(due=False), "not_due"),
        (Conn(position=None), "no_position"),
    ],
)
async def test_no_walk_when_not_to_measure(conn: Conn, answer: str) -> None:
    measurer, built = make(conn, Drive())
    assert await measurer.measure() == answer
    assert built == [] and conn.writes == [] and conn.closed


async def test_the_poll_goes_on_while_the_walk_hangs_and_nothing_is_saved(monkeypatch: Any) -> None:
    monkeypatch.setattr(bl, "MEASURE_TIMEOUT_SECONDS", 0.2)
    loop = asyncio.get_running_loop()

    def no_default_executor(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("the default executor is the poll's")

    monkeypatch.setattr(loop, "run_in_executor", no_default_executor)
    gate, conn = threading.Event(), Conn()
    drive = Drive(gate)
    measurer, built = make(conn, drive)
    ticks = 0

    async def poll_cycles() -> None:
        nonlocal ticks
        while True:
            ticks += 1
            await asyncio.sleep(0.001)

    ticker = asyncio.create_task(poll_cycles())
    stop = asyncio.Event()
    task = asyncio.create_task(
        bl.run_backlog_loop(
            "x", stop, measurer=measurer, first_delay_seconds=0, look_every_seconds=0.05
        )
    )
    await wait_for_thread(drive.entered)
    for _ in range(1500):  # past the measure's wait: given up, the thread still hangs
        if measurer.stop.is_set() and conn.closed:
            break
        await asyncio.sleep(0.01)
    before = ticks
    await asyncio.sleep(0.3)  # some more looks, none of which may start a walk
    assert ticks > before
    assert conn.writes == [bl.ATTEMPT_KEY]  # the attempt, never a record
    assert measurer.stop.is_set() and measurer.walking
    assert built == [1]  # no second walk while the thread lives
    gate.set()  # released: the thread ends and the next look starts one
    for _ in range(1500):
        if len(built) == 2:
            break
        await asyncio.sleep(0.01)
    assert len(built) == 2
    stop.set()
    await asyncio.wait_for(task, 5)
    ticker.cancel()


async def test_cancelling_returns_at_once_and_sets_the_stop_signal() -> None:
    gate, conn = threading.Event(), Conn()
    drive = Drive(gate)
    measurer, _ = make(conn, drive)
    task = asyncio.create_task(
        bl.run_backlog_loop("x", asyncio.Event(), measurer=measurer, first_delay_seconds=0)
    )
    await wait_for_thread(drive.entered)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, 10)
    assert measurer.stop.is_set() and conn.closed
    gate.set()


async def test_a_lost_connection_gives_up_and_saves_nothing(monkeypatch: Any) -> None:
    monkeypatch.setattr(bl, "PING_SECONDS", 0.01)
    gate, conn = threading.Event(), Conn()
    conn.dead = True
    drive = Drive(gate)
    measurer, _ = make(conn, drive)
    with pytest.raises(ConnectionResetError):
        await measurer.measure()
    assert measurer.stop.is_set()
    assert conn.writes == [bl.ATTEMPT_KEY]
    gate.set()


async def test_a_drive_client_that_cannot_be_built_saves_nothing() -> None:
    conn = Conn()
    measurer, built = make(conn, RuntimeError("no credentials"))
    with pytest.raises(RuntimeError):
        await measurer.measure()
    assert built == [1] and conn.writes == [bl.ATTEMPT_KEY] and conn.closed


async def test_a_database_that_refuses_the_connection_is_a_warning_and_the_loop_lives(
    caplog: Any,
) -> None:
    async def refuse(*_a: Any, **_k: Any) -> Any:
        raise OSError("refused CANARY-host")

    measurer = bl.BacklogMeasure("postgresql://x/db", connect=refuse)
    stop = asyncio.Event()
    with caplog.at_level("WARNING"):
        task = asyncio.create_task(
            bl.run_backlog_loop(
                "x", stop, measurer=measurer, first_delay_seconds=0, look_every_seconds=0.01
            )
        )
        await asyncio.sleep(0.1)
        assert not task.done()
        stop.set()
        await asyncio.wait_for(task, 2)
    assert "OSError" in caplog.text and "CANARY" not in caplog.text


async def test_a_close_that_hangs_is_terminated(monkeypatch: Any) -> None:
    monkeypatch.setattr(bl, "CLOSE_SECONDS", 0.05)
    conn = Conn(lock=False)
    conn.close_hangs = True
    measurer, _ = make(conn)
    assert await asyncio.wait_for(measurer.measure(), 10) == "locked"
    assert conn.terminated


async def test_the_worker_starts_the_backlog_task_beside_the_others() -> None:
    started: list[str] = []
    stop_requested = asyncio.Event()

    def hang(name: str) -> Any:
        async def _hang(*_a: Any) -> None:
            started.append(name)
            await asyncio.Event().wait()

        return _hang

    async def visa_loop(_url: str, stop: asyncio.Event) -> None:
        await stop.wait()

    async def run_once(_config: Any) -> dict[str, Any]:
        await asyncio.sleep(0.01)
        stop_requested.set()
        return {}

    config = worker.DrivePollWorkerConfig("postgresql://x/db", 0, 0, 60, False, False)
    loop = asyncio.get_running_loop()
    handlers: list[Any] = []
    with (
        patch.object(worker, "run_once", new=run_once),
        patch.object(worker, "run_maintenance_loop", new=hang("kg")),
        patch.object(worker, "run_passport_loop", new=hang("passport")),
        patch.object(worker, "run_visa_loop", new=visa_loop),
        patch.object(worker, "run_backlog_loop", new=hang("backlog")),
        patch.object(loop, "add_signal_handler", new=lambda _s, cb: handlers.append(cb)),
    ):
        run = asyncio.create_task(worker.run_forever(config))
        await asyncio.wait_for(stop_requested.wait(), 10)
        handlers[0]()
        assert await asyncio.wait_for(run, 5) == 0
    assert sorted(started) == ["backlog", "kg", "passport"]


async def test_the_record_it_saves_is_numbers_and_times_only() -> None:
    gate = threading.Event()
    gate.set()
    saved: list[str] = []

    class Saving(Conn):
        async def execute(self, _sql: str, key: str, value: str, *_rest: Any) -> None:
            saved.append(value)

    measurer, _ = make(Saving(), Drive(gate))
    await measurer.measure()
    body = json.loads(saved[-1])
    assert set(body["rounds"][0]) == {"at", "waiting", "oldest_at", "complete"}
    assert body["rounds"][0]["waiting"] == 2
    assert body["rounds"][0]["oldest_at"].startswith("2026-12-16T01:00")


async def test_the_drive_client_does_not_probe_the_client_folders() -> None:
    target = (
        "backend.services.integrations.service_account_drive_service.ServiceAccountDriveService"
    )
    with patch(target) as service:
        bl._default_client()
    service.assert_called_once_with(validate_folders=False)


async def test_cancelling_while_the_close_blocks_ends_the_task_as_cancelled() -> None:
    conn = Conn(lock=False)
    conn.close_hangs = True
    measurer, _ = make(conn)
    task = asyncio.create_task(
        measurer.measure()
    )  # no wait_for around it: a swallowed cancel shows
    for _ in range(400):
        if conn.closed:
            break
        await asyncio.sleep(0.005)
    assert conn.closed  # inside the blocked close
    task.cancel()
    done, _pending = await asyncio.wait({task}, timeout=10)
    assert done and task.cancelled()
    assert conn.terminated


async def test_an_abandoned_walk_that_fails_later_leaves_no_error_text(
    monkeypatch: Any, caplog: Any
) -> None:
    import gc

    monkeypatch.setattr(bl, "PING_SECONDS", 0.01)
    handled: list[str] = []
    loop = asyncio.get_running_loop()
    loop.set_exception_handler(lambda _l, ctx: handled.append(repr(ctx)))
    gate, conn = threading.Event(), Conn()
    conn.dead = True

    class Failing(Drive):
        def execute(self) -> dict[str, Any]:
            self.entered.set()
            assert self.gate.wait(15)
            raise RuntimeError("CANARY-marker-text")

    measurer, _ = make(conn, Failing(gate))
    try:
        await measurer.measure()
    except ConnectionResetError:
        pass
    gate.set()
    for _ in range(600):
        if not measurer.walking:
            break
        await asyncio.sleep(0.01)
    assert not measurer.walking
    measurer.walk_future = None  # the next measure replaces it: the abandoned future is freed
    with caplog.at_level("DEBUG"):
        gc.collect()
        await asyncio.sleep(0.1)
        gc.collect()
    assert "CANARY-marker" not in caplog.text
    assert not any("CANARY-marker" in h for h in handled)
    assert not handled
