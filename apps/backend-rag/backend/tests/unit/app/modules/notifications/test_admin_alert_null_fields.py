"""An alert row with no subject, or whose client has no e-mail, must not break the admin routes.

`notification_alerts.email_subject` and `clients.email` are nullable in production
(welcome mails carry no subject; a client may have no e-mail). The response model
used to declare both as `str`, so one such row among the latest 50 turned the whole
dashboard into a ValidationError. The routes are driven through a real TestClient.
"""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.modules.notifications.admin_router import router as admin_router

_NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)


class _PoolCtx:
    def __init__(self, conn: AsyncMock) -> None:
        self._conn = conn

    async def __aenter__(self) -> AsyncMock:
        return self._conn

    async def __aexit__(self, *_a: object) -> bool:
        return False


class _Pool:
    def __init__(self, conn: AsyncMock) -> None:
        self._conn = conn

    def acquire(self) -> _PoolCtx:
        return _PoolCtx(self._conn)


def _row(alert_id: int, *, subject: str | None, email: str | None) -> dict:
    return {
        "id": alert_id,
        "client_id": alert_id,
        "client_name": f"Fixture Client {alert_id}",
        "client_email": email,
        "alert_type": "welcome",
        "status": "sent",
        "email_subject": subject,
        "email_body": None,
        "created_at": _NOW,
        "sent_at": None,
        "error_message": None,
    }


_ROWS = [
    _row(1, subject="Hello", email="one@example.test"),
    _row(2, subject=None, email="two@example.test"),
    _row(3, subject="Hi", email=None),
]


def _client(conn: AsyncMock) -> TestClient:
    app = FastAPI()
    app.include_router(admin_router)
    app.dependency_overrides[get_current_user] = lambda: {
        "email": "t@balizero.com",
        "role": "founder",
    }
    app.dependency_overrides[get_database_pool] = lambda: _Pool(conn)
    return TestClient(app)


def test_dashboard_answers_null_for_missing_subject_and_email() -> None:
    conn = AsyncMock()
    conn.fetchrow.return_value = {
        "total_24h": 3,
        "total_7d": 3,
        "total_30d": 3,
        "pending": 0,
        "sent_24h": 0,
        "failed_24h": 0,
    }
    conn.fetch.side_effect = [[], [], [], _ROWS]  # by type, by status, top clients, recent
    conn.fetchval.return_value = _NOW

    resp = _client(conn).get("/api/admin/notifications/dashboard")

    assert resp.status_code == 200, resp.text
    alerts = resp.json()["recent_alerts"]
    assert [a["id"] for a in alerts] == [1, 2, 3]
    assert alerts[0]["email_subject"] == "Hello"
    assert alerts[1]["email_subject"] is None
    assert alerts[1]["client_email"] == "two@example.test"
    assert alerts[2]["client_email"] is None
    assert alerts[2]["email_subject"] == "Hi"


def test_alert_list_keeps_rows_with_missing_subject_and_email() -> None:
    conn = AsyncMock()
    conn.fetch.return_value = [dict(r, full_count=3) for r in _ROWS]

    resp = _client(conn).get("/api/admin/notifications/alerts")

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["total"] == 3
    assert all("full_count" not in item for item in body["alerts"])
    assert [a["email_subject"] for a in body["alerts"]] == ["Hello", None, "Hi"]
    assert [a["client_email"] for a in body["alerts"]] == [
        "one@example.test",
        "two@example.test",
        None,
    ]


@pytest.mark.parametrize(
    "params",
    [
        {"before_id": 1},
        {"before_created_at": _NOW.isoformat()},
        {"before_id": 1, "before_created_at": "2026-12-01T00:00:00"},
        {"before_id": 0, "before_created_at": _NOW.isoformat()},
        {"before_id": 2**63, "before_created_at": _NOW.isoformat()},
        {"before_id": 1, "before_created_at": _NOW.isoformat(), "offset": 1},
    ],
)
def test_invalid_alert_boundary_never_restarts_the_list(params: dict) -> None:
    conn = AsyncMock()
    response = _client(conn).get("/api/admin/notifications/alerts", params=params)
    assert response.status_code == 422
    conn.fetch.assert_not_awaited()
    conn.fetchval.assert_not_awaited()
