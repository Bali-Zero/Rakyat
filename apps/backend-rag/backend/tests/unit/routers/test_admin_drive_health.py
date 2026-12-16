"""Tests for admin Drive health and poll endpoints."""

import asyncio
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from backend.app.routers.admin_drive_health import drive_poll_status, trigger_drive_poll


class FakeAcquire:
    def __init__(self, conn: Any) -> None:
        self.conn = conn

    async def __aenter__(self) -> Any:
        return self.conn

    async def __aexit__(self, *_args: Any) -> bool:
        return False


class FakePool:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.conn = AsyncMock()
        self.conn.fetch.return_value = rows

    def acquire(self) -> FakeAcquire:
        return FakeAcquire(self.conn)


_UNSET = object()
_DEFAULT_ADMIN = {"role": "admin", "user_id": "admin-1"}


def _request_with_pool(pool: Any | None, user: Any = _UNSET) -> MagicMock:
    request = MagicMock()
    if pool is None:
        request.app.state.db_pool = None
    else:
        request.app.state.db_pool = pool
    request.state = SimpleNamespace(
        user=dict(_DEFAULT_ADMIN) if user is _UNSET else user,
    )
    return request


@pytest.mark.asyncio
async def test_drive_poll_status_reports_worker_heartbeat() -> None:
    pool = FakePool(
        [
            {
                "key": "drive_poll_worker_heartbeat_at",
                "value": "2099-01-01T00:00:00+00:00",
                "updated_at": None,
            },
            {
                "key": "drive_poll_worker_last_status",
                "value": "ok",
                "updated_at": None,
            },
            {
                "key": "drive_poll_worker_last_result",
                "value": '{"status": "ok", "processed": 4}',
                "updated_at": None,
            },
        ],
    )

    with patch.dict("os.environ", {"DRIVE_POLL_API_MODE": ""}, clear=False):
        result = await drive_poll_status(_request_with_pool(pool))

    assert result["status"] == "ok"
    assert result["worker_owned"] is True
    assert result["result"]["healthy"] is True
    assert result["result"]["last_result"]["processed"] == 4


@pytest.mark.asyncio
async def test_drive_poll_status_is_stale_without_heartbeat() -> None:
    with patch.dict("os.environ", {"DRIVE_POLL_API_MODE": ""}, clear=False):
        result = await drive_poll_status(_request_with_pool(FakePool([])))

    assert result["status"] == "stale"
    assert result["result"]["healthy"] is False
    assert result["result"]["status"] == "never_seen"


@pytest.mark.asyncio
async def test_drive_poll_status_redacts_worker_error_details() -> None:
    pool = FakePool(
        [
            {
                "key": "drive_poll_worker_heartbeat_at",
                "value": "2099-01-01T00:00:00+00:00",
                "updated_at": None,
            },
            {
                "key": "drive_poll_worker_last_status",
                "value": "error",
                "updated_at": None,
            },
            {
                "key": "drive_poll_worker_last_error",
                "value": "Traceback: secret internal path",
                "updated_at": None,
            },
        ],
    )

    with patch.dict("os.environ", {"DRIVE_POLL_API_MODE": ""}, clear=False):
        result = await drive_poll_status(_request_with_pool(pool))

    assert result["status"] == "stale"
    assert result["result"]["last_error_present"] is True
    assert result["result"]["last_error_message"] == "Last Drive poll worker run failed; see server logs"
    assert "secret internal path" not in str(result)


@pytest.mark.asyncio
async def test_drive_poll_status_treats_worker_timeout_as_unhealthy() -> None:
    pool = FakePool(
        [
            {
                "key": "drive_poll_worker_heartbeat_at",
                "value": "2099-01-01T00:00:00+00:00",
                "updated_at": None,
            },
            {
                "key": "drive_poll_worker_last_status",
                "value": "timeout",
                "updated_at": None,
            },
            {
                "key": "drive_poll_worker_last_finished_at",
                "value": "2099-01-01T00:14:00+00:00",
                "updated_at": None,
            },
            {
                "key": "drive_poll_worker_last_error",
                "value": "Drive poll worker exceeded 840s",
                "updated_at": None,
            },
        ],
    )

    with patch.dict("os.environ", {"DRIVE_POLL_API_MODE": ""}, clear=False):
        result = await drive_poll_status(_request_with_pool(pool))

    assert result["status"] == "stale"
    assert result["result"]["status"] == "timeout"
    assert result["result"]["healthy"] is False
    assert result["result"]["stale"] is False
    assert result["result"]["last_error_present"] is True


def _worker_rows(status: str, **extra: str) -> list[dict[str, Any]]:
    values = {
        "drive_poll_worker_heartbeat_at": "2099-01-01T00:00:00+00:00",
        "drive_poll_worker_last_status": status,
        **extra,
    }
    return [{"key": k, "value": v, "updated_at": None} for k, v in values.items()]


async def _poll_status(rows: list[dict[str, Any]]) -> dict[str, Any]:
    with patch.dict("os.environ", {"DRIVE_POLL_API_MODE": ""}, clear=False):
        return await drive_poll_status(_request_with_pool(FakePool(rows)))


@pytest.mark.asyncio
async def test_drive_poll_status_stuck_progress_is_unhealthy_with_its_problem_word() -> None:
    progress = '{"stuck": true, "cycles": 1}'
    result = await _poll_status(_worker_rows("partial", drive_poll_progress=progress))
    assert result["status"] == "stale"
    assert result["result"]["healthy"] is False
    assert result["result"]["problem"] == "behind_not_shrinking"
    assert result["result"]["progress"] == {"stuck": True, "cycles": 1}


@pytest.mark.asyncio
async def test_drive_poll_status_circuit_open_is_unhealthy() -> None:
    result = await _poll_status(_worker_rows("circuit_open"))
    assert result["status"] == "stale"
    assert result["result"]["healthy"] is False
    assert result["result"]["problem"] == "circuit_open"


@pytest.mark.asyncio
async def test_drive_poll_status_problem_words_for_error_timeout_and_stale() -> None:
    assert (await _poll_status(_worker_rows("error")))["result"]["problem"] == "error"
    assert (await _poll_status(_worker_rows("timeout")))["result"]["problem"] == "timeout"
    old = _worker_rows("ok")
    old[0]["value"] = "2000-01-01T00:00:00+00:00"
    assert (await _poll_status(old))["result"]["problem"] == "stale"


@pytest.mark.asyncio
async def test_drive_poll_status_healthy_shape_is_unchanged_with_a_moving_backlog() -> None:
    backlog = '{"changes_waiting": 12, "complete": true}'
    rows = _worker_rows(
        "partial",
        drive_poll_progress='{"stuck": false, "cycles": 3}',
        drive_poll_backlog=backlog,
    )
    result = await _poll_status(rows)
    assert result["status"] == "ok"
    assert result["result"]["healthy"] is True
    assert result["result"]["problem"] is None
    assert result["result"]["backlog"]["changes_waiting"] == 12
    for kept in ("mode", "available", "status", "stale", "heartbeat_at", "last_result", "last_error_present"):
        assert kept in result["result"]


@pytest.mark.asyncio
async def test_drive_poll_status_absent_or_garbled_progress_and_backlog_are_none() -> None:
    absent = (await _poll_status(_worker_rows("ok")))["result"]
    assert absent["progress"] is None and absent["backlog"] is None and absent["healthy"] is True
    garbled = _worker_rows("ok", drive_poll_progress="{nope", drive_poll_backlog="[1]")
    result = (await _poll_status(garbled))["result"]
    assert result["progress"] is None and result["backlog"] is None
    assert result["healthy"] is True


@pytest.mark.asyncio
async def test_trigger_drive_poll_defaults_to_worker_status_without_polling() -> None:
    poll_drive_changes = AsyncMock(return_value={"status": "ok", "processed": 2})
    pool = FakePool(
        [
            {
                "key": "drive_poll_worker_heartbeat_at",
                "value": "2099-01-01T00:00:00+00:00",
                "updated_at": None,
            },
            {
                "key": "drive_poll_worker_last_status",
                "value": "ok",
                "updated_at": None,
            },
        ],
    )

    with (
        patch(
            "backend.services.crm.drive_poll_service.poll_drive_changes",
            new=poll_drive_changes,
        ),
        patch.dict("os.environ", {"DRIVE_POLL_API_MODE": ""}, clear=False),
    ):
        result = await trigger_drive_poll(_request_with_pool(pool))

    poll_drive_changes.assert_not_awaited()
    assert result["status"] == "ok"
    assert result["processed"] == 0
    assert result["worker_owned"] is True
    assert result["mode"] == "worker"


@pytest.mark.asyncio
async def test_trigger_drive_poll_disables_inline_ocr_by_default() -> None:
    poll_drive_changes = AsyncMock(return_value={"status": "ok", "processed": 2})

    with (
        patch(
            "backend.services.crm.drive_poll_service.poll_drive_changes",
            new=poll_drive_changes,
        ),
        patch.dict(
            "os.environ",
            {
                "DRIVE_POLL_API_MODE": "direct",
                "DRIVE_POLL_INLINE_OCR": "",
                "DRIVE_POLL_API_TIMEOUT_SECONDS": "30",
            },
            clear=False,
        ),
    ):
        result = await trigger_drive_poll(_request_with_pool(None))

    poll_drive_changes.assert_awaited_once_with(inline_ocr=False)
    assert result["status"] == "ok"
    assert result["processed"] == 2
    assert result["inline_ocr"] is False


@pytest.mark.asyncio
async def test_trigger_drive_poll_can_enable_inline_ocr_by_env() -> None:
    poll_drive_changes = AsyncMock(return_value={"status": "ok", "processed": 1})

    with (
        patch(
            "backend.services.crm.drive_poll_service.poll_drive_changes",
            new=poll_drive_changes,
        ),
        patch.dict(
            "os.environ",
            {
                "DRIVE_POLL_API_MODE": "direct",
                "DRIVE_POLL_INLINE_OCR": "true",
                "DRIVE_POLL_API_TIMEOUT_SECONDS": "30",
            },
            clear=False,
        ),
    ):
        result = await trigger_drive_poll(_request_with_pool(None))

    poll_drive_changes.assert_awaited_once_with(inline_ocr=True)
    assert result["inline_ocr"] is True


@pytest.mark.asyncio
async def test_trigger_drive_poll_timeout_raises_504() -> None:
    async def slow_poll(*, inline_ocr: bool) -> dict[str, Any]:
        await asyncio.sleep(1)
        return {"status": "ok", "processed": 1, "inline_ocr": inline_ocr}

    with (
        patch("backend.services.crm.drive_poll_service.poll_drive_changes", new=slow_poll),
        patch("backend.app.routers.admin_drive_health._drive_poll_api_timeout_seconds", return_value=0.01),
        patch.dict(
            "os.environ",
            {"DRIVE_POLL_API_MODE": "direct", "DRIVE_POLL_INLINE_OCR": ""},
            clear=False,
        ),
        pytest.raises(HTTPException) as exc_info,
    ):
        await trigger_drive_poll(_request_with_pool(None))

    assert exc_info.value.status_code == 504
    assert exc_info.value.detail["status"] == "timeout"
    assert exc_info.value.detail["inline_ocr"] is False


@pytest.mark.asyncio
async def test_trigger_drive_poll_rejects_anonymous_401() -> None:
    with pytest.raises(HTTPException) as exc_info:
        await trigger_drive_poll(_request_with_pool(None, user=None))

    assert exc_info.value.status_code == 401


@pytest.mark.asyncio
async def test_trigger_drive_poll_rejects_non_admin_403() -> None:
    with pytest.raises(HTTPException) as exc_info:
        await trigger_drive_poll(
            _request_with_pool(None, user={"role": "team", "user_id": "staff-1"})
        )

    assert exc_info.value.status_code == 403
