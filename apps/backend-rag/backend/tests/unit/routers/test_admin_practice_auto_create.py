"""POST /api/admin/practice/auto-create: 200 on clean stats, 500 with full stats on errors."""

from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.routers import admin_practice_auto_create

URL = "/api/admin/practice/auto-create"


def _client(*, authenticated: bool = True, db_pool: MagicMock | None = None) -> TestClient:
    app = FastAPI()
    app.include_router(admin_practice_auto_create.router)
    if authenticated:
        app.dependency_overrides[admin_practice_auto_create.verify_api_key] = lambda: True
    app.state.db_pool = db_pool if db_pool is not None else MagicMock()
    return TestClient(app)


@pytest.mark.parametrize(
    ("stats", "expected_status"),
    [
        (
            {
                "visas_checked": 3,
                "practices_created": 1,
                "practices_skipped": 1,
                "errors": 1,
                "enabled": True,
            },
            500,
        ),
        (
            {
                "visas_checked": 3,
                "practices_created": 2,
                "practices_skipped": 1,
                "errors": 0,
                "enabled": True,
            },
            200,
        ),
    ],
)
def test_trigger_returns_full_stats_and_non_2xx_when_errors_occur(
    stats: dict, expected_status: int
):
    with patch.object(
        admin_practice_auto_create,
        "run_auto_practice_creator",
        new=AsyncMock(return_value=stats),
    ):
        response = _client().post(URL)

    assert response.status_code == expected_status
    assert response.json() == stats


def test_trigger_still_requires_an_api_key():
    with patch.object(
        admin_practice_auto_create,
        "run_auto_practice_creator",
        new=AsyncMock(),
    ) as mock_run:
        response = _client(authenticated=False).post(URL)

    assert response.status_code == 401
    mock_run.assert_not_awaited()


@pytest.mark.parametrize("value", [None, "", "false", "0"])
def test_trigger_off_answers_200_with_enabled_false_and_never_acquires_pool(
    monkeypatch: pytest.MonkeyPatch, value: str | None
):
    if value is None:
        monkeypatch.delenv("PRACTICE_AUTO_CREATE_ENABLED", raising=False)
    else:
        monkeypatch.setenv("PRACTICE_AUTO_CREATE_ENABLED", value)
    pool = MagicMock()

    response = _client(db_pool=pool).post(URL)

    assert response.status_code == 200
    assert response.json() == {
        "visas_checked": 0,
        "practices_created": 0,
        "practices_skipped": 0,
        "errors": 0,
        "enabled": False,
    }
    pool.acquire.assert_not_called()


def test_trigger_on_with_errors_still_answers_500_with_enabled_true_and_figures(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("PRACTICE_AUTO_CREATE_ENABLED", "true")
    pool = MagicMock()
    conn = AsyncMock()
    conn.fetch.return_value = [
        {
            "visa_record_id": 7,
            "client_id": 101,
            "visa_type": "E33G",
            "visa_number": "SYNTHETIC-E33G",
            "expiry_date": date(2026, 12, 25),
            "status": "active",
            "client_email": "synthetic.client@example.invalid",
            "assigned_to": None,
            "client_status": "active",
        }
    ]
    pool.acquire = MagicMock(
        return_value=AsyncMock(__aenter__=AsyncMock(return_value=conn), __aexit__=AsyncMock()),
    )

    with (
        patch(
            "backend.jobs.auto_practice_creator.check_existing_renewal_practice",
            new=AsyncMock(return_value=False),
        ),
        patch(
            "backend.jobs.auto_practice_creator.create_renewal_practice",
            new=AsyncMock(return_value=None),
        ),
    ):
        response = _client(db_pool=pool).post(URL)

    assert response.status_code == 500
    assert response.json() == {
        "visas_checked": 1,
        "practices_created": 0,
        "practices_skipped": 0,
        "errors": 1,
        "enabled": True,
    }


def test_trigger_without_a_database_pool_is_200_off_503_on_and_401_unauthenticated(
    monkeypatch: pytest.MonkeyPatch,
):
    client = _client()
    client.app.state.db_pool = None

    monkeypatch.delenv("PRACTICE_AUTO_CREATE_ENABLED", raising=False)
    off = client.post(URL)
    assert off.status_code == 200
    assert off.json() == {
        "visas_checked": 0,
        "practices_created": 0,
        "practices_skipped": 0,
        "errors": 0,
        "enabled": False,
    }

    monkeypatch.setenv("PRACTICE_AUTO_CREATE_ENABLED", "true")
    assert client.post(URL).status_code == 503

    stranger = _client(authenticated=False)
    stranger.app.state.db_pool = None
    for value in ("true", "false"):
        monkeypatch.setenv("PRACTICE_AUTO_CREATE_ENABLED", value)
        assert stranger.post(URL).status_code == 401
