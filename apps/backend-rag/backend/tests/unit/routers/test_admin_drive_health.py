"""Tests for admin Drive health and poll endpoints."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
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


def _fresh_backlog_row() -> dict[str, Any]:
    """A measured, shrinking queue: the poll is healthy only with one of these."""
    now = datetime.now(UTC)
    rounds = [
        {
            "at": (now - timedelta(hours=1 + 6 * (4 - i))).isoformat(),
            "waiting": 10 - i,
            "oldest_at": None,
            "complete": True,
        }
        for i in range(5)
    ]
    return {"key": "drive_poll_backlog", "value": json.dumps({"rounds": rounds}), "updated_at": now}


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
            _fresh_backlog_row(),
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
    assert (
        result["result"]["last_error_message"]
        == "Last Drive poll worker run failed; see server logs"
    )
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
            _fresh_backlog_row(),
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
        patch(
            "backend.app.routers.admin_drive_health._drive_poll_api_timeout_seconds",
            return_value=0.01,
        ),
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


# --- the Drive poll backlog on the status route -------------------------------------------

_DB_NOW = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)


def _round(hours_ago: float, waiting: int, *, delay_hours: float | None = 5, complete: bool = True):
    return {
        "at": (_DB_NOW - timedelta(hours=hours_ago)).isoformat(),
        "waiting": waiting,
        "oldest_at": None
        if delay_hours is None
        else (_DB_NOW - timedelta(hours=hours_ago + delay_hours)).isoformat(),
        "complete": complete,
    }


def _five(waiting: list[int], **kw: Any) -> list[dict[str, Any]]:
    return [_round(1 + 6 * (4 - i), w, **kw) for i, w in enumerate(waiting)]


def _status_rows(
    rounds: Any = None,
    *,
    raw: str | None = None,
    status: str = "ok",
    heartbeat: str = "2099-01-01T00:00:00+00:00",
) -> list[dict[str, Any]]:
    def row(key: str, value: str) -> dict[str, Any]:
        return {"key": key, "value": value, "updated_at": _DB_NOW, "db_now": _DB_NOW}

    rows = [
        row("drive_poll_worker_heartbeat_at", heartbeat),
        row("drive_poll_worker_last_status", status),
    ]
    if raw is not None:
        rows.append(row("drive_poll_backlog", raw))
    elif rounds is not None:
        rows.append(row("drive_poll_backlog", json.dumps({"rounds": rounds})))
    return rows


async def _status(rows: list[dict[str, Any]]) -> dict[str, Any]:
    with patch.dict("os.environ", {"DRIVE_POLL_API_MODE": ""}, clear=False):
        return await drive_poll_status(_request_with_pool(FakePool(rows)))


@pytest.mark.asyncio
async def test_a_poll_that_is_always_behind_is_not_healthy() -> None:
    result = await _status(_status_rows(_five([40, 40, 41, 40, 42])))
    assert result["result"]["healthy"] is False
    assert result["result"]["problem"] == "not_shrinking"
    assert result["problem"] == "not_shrinking"
    assert result["status"] == "stale"
    assert result["result"]["backlog"]["changes_waiting"] == 42
    assert result["result"]["backlog"]["four_rounds_ago"] == 40
    assert result["result"]["backlog"]["at_least"] is False


@pytest.mark.asyncio
async def test_a_shrinking_queue_is_healthy_and_shows_its_numbers() -> None:
    result = await _status(_status_rows(_five([50, 40, 30, 20, 10])))
    assert result["result"]["healthy"] is True
    assert result["result"]["problem"] is None
    assert result["status"] == "ok"
    assert set(result["result"]["backlog"]) == {
        "changes_waiting",
        "at_least",
        "oldest_change_at",
        "measured_at",
        "four_rounds_ago",
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("rows", "problem"),
    [
        (_status_rows(None), "not_measured"),
        (_status_rows(raw="{garbled"), "not_measured"),
        (_status_rows(raw=json.dumps({"rounds": [{"at": "x", "waiting": -1}]})), "not_measured"),
        (_status_rows([_round(30, 5)]), "not_measured"),
        (_status_rows([_round(1, 5, complete=False)]), "too_many_to_count"),
        (_status_rows(None, status="circuit_open"), "circuit_open"),
        (_status_rows(None, status="error"), "error"),
        (_status_rows(None, status="timeout"), "timeout"),
        (_status_rows(None, heartbeat="2020-01-01T00:00:00+00:00"), "stale"),
    ],
)
async def test_every_problem_of_the_poll_status(rows: list[dict[str, Any]], problem: str) -> None:
    result = await _status(rows)
    assert result["result"]["problem"] == problem
    assert result["result"]["healthy"] is False


@pytest.mark.asyncio
async def test_no_unknown_field_of_the_record_reaches_the_answer() -> None:
    rounds = _five([50, 40, 30, 20, 10])
    rounds[-1]["file_name"] = "CANARY-secret.pdf"
    result = await _status(_status_rows(rounds))
    assert "CANARY" not in json.dumps(result)
