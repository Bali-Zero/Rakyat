"""Tests for the Drive poll background worker."""

from __future__ import annotations

import json
import logging
from typing import Any
from unittest.mock import AsyncMock, patch

import asyncpg
import pytest
from googleapiclient.errors import HttpError
from httplib2 import Response

from backend.workers.drive_poll_worker import (
    DrivePollWorkerConfig,
    load_config,
    main,
    run_once,
)


class FakeAcquire:
    def __init__(self, conn: Any) -> None:
        self.conn = conn

    async def __aenter__(self) -> Any:
        return self.conn

    async def __aexit__(self, *_args: Any) -> bool:
        return False


class FakePool:
    def __init__(self) -> None:
        self.conn = AsyncMock()
        self.closed = False

    def acquire(self) -> FakeAcquire:
        return FakeAcquire(self.conn)

    async def close(self) -> None:
        self.closed = True


def test_load_config_from_env() -> None:
    with patch.dict(
        "os.environ",
        {
            "DATABASE_URL": "postgresql://test/db",
            "DRIVE_POLL_WORKER_INTERVAL_SECONDS": "120",
            "DRIVE_POLL_WORKER_JITTER_SECONDS": "0",
            "DRIVE_POLL_WORKER_TIMEOUT_SECONDS": "240",
            "DRIVE_POLL_WORKER_INLINE_OCR": "true",
        },
        clear=False,
    ):
        config = load_config(["--once"])

    assert config.database_url == "postgresql://test/db"
    assert config.interval_seconds == 120
    assert config.jitter_seconds == 0
    assert config.timeout_seconds == 240
    assert config.inline_ocr is True
    assert config.once is True


@pytest.mark.asyncio
async def test_run_once_records_heartbeat_and_result() -> None:
    fake_pool = FakePool()
    config = DrivePollWorkerConfig(
        database_url="postgresql://test/db",
        interval_seconds=300,
        jitter_seconds=0,
        timeout_seconds=840,
        inline_ocr=False,
        once=True,
    )
    poll = AsyncMock(return_value={"status": "ok", "processed": 3})

    with (
        patch(
            "backend.workers.drive_poll_worker.asyncpg.create_pool",
            new=AsyncMock(return_value=fake_pool),
        ),
        patch("backend.workers.drive_poll_worker.poll_drive_changes", new=poll),
    ):
        result = await run_once(config)

    assert result == {"status": "ok", "processed": 3}
    assert fake_pool.closed is True
    poll.assert_awaited_once_with(inline_ocr=False, acquire_advisory_lock=True)

    written_keys = [call.args[1] for call in fake_pool.conn.execute.await_args_list]
    assert "drive_poll_worker_heartbeat_at" in written_keys
    assert "drive_poll_worker_last_status" in written_keys
    assert "drive_poll_worker_last_result" in written_keys
    written = {call.args[1]: call.args[2] for call in fake_pool.conn.execute.await_args_list}
    assert written["drive_poll_worker_last_error"] == ""


@pytest.mark.asyncio
async def test_run_once_records_timeout_state() -> None:
    fake_pool = FakePool()
    config = DrivePollWorkerConfig(
        database_url="postgresql://test/db",
        interval_seconds=300,
        jitter_seconds=0,
        timeout_seconds=60,
        inline_ocr=False,
        once=True,
    )
    poll = AsyncMock(return_value={"status": "ok"})

    async def fake_wait_for(awaitable: Any, timeout: int) -> Any:
        if hasattr(awaitable, "close"):
            awaitable.close()
        raise TimeoutError

    with (
        patch(
            "backend.workers.drive_poll_worker.asyncpg.create_pool",
            new=AsyncMock(return_value=fake_pool),
        ),
        patch("backend.workers.drive_poll_worker.poll_drive_changes", new=poll),
        patch("backend.workers.drive_poll_worker.asyncio.wait_for", new=fake_wait_for),
    ):
        result = await run_once(config)

    assert result == {
        "status": "timeout",
        "error": "Drive poll worker exceeded 60s",
        "timeout_seconds": 60,
    }
    assert fake_pool.closed is True

    written = {call.args[1]: call.args[2] for call in fake_pool.conn.execute.await_args_list}
    assert written["drive_poll_worker_last_status"] == "timeout"
    assert written["drive_poll_worker_last_error"] == "Drive poll worker exceeded 60s"
    assert "drive_poll_worker_last_finished_at" in written


def _uri_http_error(status: int, reason: str) -> HttpError:
    body = json.dumps(
        {
            "error": {
                "errors": [{"reason": reason, "domain": "global"}],
                "code": status,
                "message": "Request failed for zz-secret-folder",
            }
        }
    ).encode()
    return HttpError(
        Response({"status": str(status)}),
        body,
        uri="https://www.googleapis.com/drive/v3/files/zz-secret-folder",
    )


def _worker_config() -> DrivePollWorkerConfig:
    return DrivePollWorkerConfig(
        database_url="postgresql://test/db",
        interval_seconds=300,
        jitter_seconds=0,
        timeout_seconds=840,
        inline_ocr=False,
        once=True,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("status,reason", [(503, "backendError"), (403, "rateLimitExceeded")])
async def test_run_once_raised_http_error_logs_and_stores_no_drive_id(
    status: int, reason: str, caplog: pytest.LogCaptureFixture
) -> None:
    fake_pool = FakePool()
    poll = AsyncMock(side_effect=_uri_http_error(status, reason))

    with (
        caplog.at_level(logging.DEBUG),
        patch(
            "backend.workers.drive_poll_worker.asyncpg.create_pool",
            new=AsyncMock(return_value=fake_pool),
        ),
        patch("backend.workers.drive_poll_worker.poll_drive_changes", new=poll),
    ):
        result = await run_once(_worker_config())

    expected = f"Drive error {status} ({reason})"
    assert result == {"status": "error", "error": expected}
    written = {call.args[1]: call.args[2] for call in fake_pool.conn.execute.await_args_list}
    assert written["drive_poll_worker_last_status"] == "error"
    assert written["drive_poll_worker_last_error"] == expected
    formatted = [logging.Formatter().format(record) for record in caplog.records]
    assert formatted
    assert all("zz-secret-folder" not in line for line in formatted)
    assert any(expected in line for line in formatted)


@pytest.mark.asyncio
async def test_run_once_error_result_stores_safe_error(caplog: pytest.LogCaptureFixture) -> None:
    fake_pool = FakePool()
    poll = AsyncMock(return_value={"status": "error", "error": "Drive error 503 (backendError)"})

    with (
        caplog.at_level(logging.DEBUG),
        patch(
            "backend.workers.drive_poll_worker.asyncpg.create_pool",
            new=AsyncMock(return_value=fake_pool),
        ),
        patch("backend.workers.drive_poll_worker.poll_drive_changes", new=poll),
    ):
        result = await run_once(_worker_config())

    assert result == {"status": "error", "error": "Drive error 503 (backendError)"}
    written = {call.args[1]: call.args[2] for call in fake_pool.conn.execute.await_args_list}
    assert written["drive_poll_worker_last_error"] == ""
    stored_result = json.loads(written["drive_poll_worker_last_result"])
    assert stored_result == {"status": "error", "error": "Drive error 503 (backendError)"}


@pytest.mark.parametrize("status,reason", [(503, "backendError"), (403, "rateLimitExceeded")])
def test_main_http_error_logs_no_drive_id(
    status: int, reason: str, caplog: pytest.LogCaptureFixture
) -> None:
    with (
        caplog.at_level(logging.DEBUG),
        patch.dict("os.environ", {"DATABASE_URL": "postgresql://test/db"}),
        patch(
            "backend.workers.drive_poll_worker.run_forever",
            new=AsyncMock(side_effect=_uri_http_error(status, reason)),
        ),
    ):
        assert main(["--once"]) == 1

    expected = f"Drive error {status} ({reason})"
    formatted = [logging.Formatter().format(record) for record in caplog.records]
    assert formatted
    assert all("zz-secret-folder" not in line for line in formatted)
    assert any(expected in line for line in formatted)


def test_main_database_error_is_logged_by_its_kind_only(caplog: pytest.LogCaptureFixture) -> None:
    error = asyncpg.UniqueViolationError("Failing row contains (zz-person-name)")
    with (
        patch.dict("os.environ", {"DATABASE_URL": "postgresql://test/db"}),
        patch("backend.workers.drive_poll_worker.run_forever", new=AsyncMock(side_effect=error)),
    ):
        assert main(["--once"]) == 1

    lines = [logging.Formatter().format(record) for record in caplog.records]
    assert any("Database error UniqueViolationError" in line for line in lines)
    assert all("zz-person-name" not in line for line in lines)
