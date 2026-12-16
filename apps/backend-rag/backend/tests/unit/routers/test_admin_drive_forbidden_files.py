"""Tests for GET /api/admin/drive/poll/forbidden-files (be-crm-h38)."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user
from backend.app.routers.admin_drive_health import router
from backend.services.crm import drive_poll_census as dc
from backend.services.crm.drive_poll_forbidden import FORBIDDEN_KEY

_ADMIN = {"role": "admin", "user_id": "admin-1"}
_STAFF = {"role": "team", "user_id": "staff-1"}
_UNSET = object()


class _Acquire:
    def __init__(self, conn: Any) -> None:
        self.conn = conn

    async def __aenter__(self) -> Any:
        return self.conn

    async def __aexit__(self, *_args: Any) -> bool:
        return False


class _Pool:
    def __init__(self, settings_rows: dict[str, str] | None = None) -> None:
        self.settings_rows = settings_rows or {}
        self.conn = AsyncMock()
        self.conn.fetchval.side_effect = self._fetchval
        self.conn.fetch.side_effect = self._fetch

    def acquire(self) -> _Acquire:
        return _Acquire(self.conn)

    async def _fetchval(self, sql: str, key: str) -> str | None:
        assert "FROM system_settings" in sql
        return self.settings_rows.get(key)

    async def _fetch(self, sql: str, keys: list[str]) -> list[dict[str, Any]]:
        assert "FROM system_settings" in sql
        return [
            {"key": k, "value": v, "updated_at": None}
            for k, v in self.settings_rows.items()
            if k in keys
        ]


def _client(pool: Any | None, user: Any = _UNSET) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.state.db_pool = pool
    if user is not _UNSET:
        app.dependency_overrides[get_current_user] = lambda: user
    return TestClient(app)


def test_forbidden_files_route_rejects_non_admin_same_as_poll():
    with _client(_Pool(), user=_STAFF) as tc:
        poll_resp = tc.post("/api/admin/drive/poll")
        forbidden_resp = tc.get("/api/admin/drive/poll/forbidden-files")
    assert poll_resp.status_code == 403
    assert forbidden_resp.status_code == poll_resp.status_code
    assert forbidden_resp.json() == poll_resp.json() == {"detail": "admin required"}


def test_forbidden_files_route_rejects_anonymous_same_as_poll():
    with _client(_Pool()) as tc:
        poll_resp = tc.post("/api/admin/drive/poll")
        forbidden_resp = tc.get("/api/admin/drive/poll/forbidden-files")
    assert poll_resp.status_code == 401
    assert forbidden_resp.status_code == poll_resp.status_code
    assert forbidden_resp.json() == poll_resp.json()


def test_forbidden_files_route_returns_entries_newest_first_with_dropped():
    stored = {
        "files": [
            {
                "file_id": "zz-file-old",
                "folder_id": "zz-folder-1",
                "client_id": 42,
                "reason": "forbidden",
                "first_seen": "2026-12-16T10:00:00+00:00",
                "last_seen": "2026-12-16T10:00:00+00:00",
                "times": 1,
            },
            {
                "file_id": "zz-file-new",
                "folder_id": "zz-folder-2",
                "client_id": 43,
                "reason": "appNotAuthorizedToFile",
                "first_seen": "2026-12-16T11:00:00+00:00",
                "last_seen": "2026-12-16T11:00:00+00:00",
                "times": 1,
            },
        ],
        "dropped": 2,
    }
    pool = _Pool({FORBIDDEN_KEY: json.dumps(stored)})
    with _client(pool, user=_ADMIN) as tc:
        resp = tc.get("/api/admin/drive/poll/forbidden-files")
    assert resp.status_code == 200
    body = resp.json()
    assert body["count"] == 2
    assert body["dropped"] == 2
    assert [f["file_id"] for f in body["files"]] == ["zz-file-new", "zz-file-old"]


@pytest.mark.parametrize("raw", [None, "[]", "not json"])
def test_forbidden_files_route_empty_or_wrong_shape_returns_empty_list(raw):
    pool = _Pool({FORBIDDEN_KEY: raw} if raw is not None else {})
    with _client(pool, user=_ADMIN) as tc:
        resp = tc.get("/api/admin/drive/poll/forbidden-files")
    assert resp.status_code == 200
    assert resp.json() == {"count": 0, "files": [], "dropped": 0}


def test_forbidden_files_route_returns_503_without_pool():
    with _client(None, user=_ADMIN) as tc:
        resp = tc.get("/api/admin/drive/poll/forbidden-files")
    assert resp.status_code == 503
    assert resp.json() == {"detail": {"status": "unavailable"}}


def test_poll_status_response_unchanged_and_carries_no_file_id():
    rows = {
        "drive_poll_worker_heartbeat_at": "2099-01-01T00:00:00+00:00",
        "drive_poll_worker_last_status": "ok",
        "drive_poll_worker_last_result": '{"status": "ok", "processed": 4}',
        "drive_poll_backlog": json.dumps(
            {
                "rounds": [
                    {
                        "at": (datetime.now(UTC) - timedelta(hours=1 + 6 * (4 - i))).isoformat(),
                        "waiting": 10 - i,
                        "oldest_at": None,
                        "complete": True,
                    }
                    for i in range(5)
                ]
            }
        ),
        FORBIDDEN_KEY: json.dumps(
            {
                "files": [
                    {
                        "file_id": "zz-secret-drive-id",
                        "folder_id": "zz-secret-folder-id",
                        "client_id": 42,
                        "reason": "forbidden",
                        "first_seen": "2026-12-16T10:00:00+00:00",
                        "last_seen": "2026-12-16T10:00:00+00:00",
                        "times": 1,
                    }
                ],
                "dropped": 0,
            }
        ),
    }
    with _client(_Pool(rows), user=_STAFF) as tc:
        resp = tc.get("/api/admin/drive/poll/status")
    assert resp.status_code == 200
    assert resp.json() == {
        "status": "ok",
        "mode": "worker",
        "worker_owned": True,
        "problem": None,
        "result": {
            "mode": "worker",
            "available": True,
            "status": "ok",
            "healthy": True,
            "stale": False,
            "heartbeat_at": "2099-01-01T00:00:00+00:00",
            "heartbeat_age_seconds": resp.json()["result"]["heartbeat_age_seconds"],
            "stale_after_seconds": 900,
            "last_started_at": None,
            "last_finished_at": None,
            "last_error_present": False,
            "last_error_message": None,
            "last_result": {"status": "ok", "processed": 4},
            "backlog": resp.json()["result"]["backlog"],
            "census": {
                "complete": None,
                "last_attempt": None,
                "out_of_scope": dc.SCOPE_OUT,
                "interval_days": 7,
                "age_days": None,
            },
            "problem": None,
        },
    }
    assert resp.json()["result"]["backlog"]["changes_waiting"] == 6
    assert "zz-secret-drive-id" not in resp.text
    assert "zz-secret-folder-id" not in resp.text


_INSTANT = datetime(2026, 1, 2, 12, 0, tzinfo=UTC)  # one fixed instant: no wall-clock reads


def _census_row(**over: Any) -> str:
    row: dict[str, Any] = dict.fromkeys(dc._INTS, 1)
    row.update(
        folders_not_read=0, control_mismatch=0, bad_items=0, missing_before=None, missing_after=None
    )
    row.update(enumeration="complete", reason=None, cutoff=None, oldest_created_at=None)
    row.update(at=_INSTANT.isoformat())
    return json.dumps({**row, **over})


def test_poll_status_carries_the_census_rebuilt_from_an_allow_list():
    later = (_INSTANT + timedelta(days=1)).isoformat()
    rows = {
        "drive_poll_worker_heartbeat_at": "2099-01-01T00:00:00+00:00",
        "drive_poll_worker_last_status": "ok",
        dc.CENSUS_KEY: _census_row(zz_name="zz-secret-name", missing_observed=7),
        dc.LAST_KEY: _census_row(enumeration="incomplete", reason="time_limit", at=later),
    }
    with _client(_Pool(rows), user=_STAFF) as tc:
        resp = tc.get("/api/admin/drive/poll/status")
    census = resp.json()["result"]["census"]
    assert census["complete"]["missing_observed"] == 7 and census["complete"]["at_least"] is False
    assert census["last_attempt"]["reason"] == "time_limit" and census["last_attempt"]["at_least"]
    assert "zz-secret-name" not in resp.text and "zz_name" not in resp.text
    bad = {**rows, dc.CENSUS_KEY: _census_row(requests=True)}  # a bool is not a count
    with _client(_Pool(bad), user=_STAFF) as tc:
        resp = tc.get("/api/admin/drive/poll/status")
    assert resp.json()["result"]["census"]["complete"] is None
