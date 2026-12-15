"""POST /api/admin/practice/auto-create: 200 on clean stats, 500 with full stats on errors."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.dependencies import get_database_pool
from backend.app.routers import admin_practice_auto_create

URL = "/api/admin/practice/auto-create"


def _client(*, authenticated: bool = True) -> TestClient:
    app = FastAPI()
    app.include_router(admin_practice_auto_create.router)
    if authenticated:
        app.dependency_overrides[admin_practice_auto_create.verify_api_key] = lambda: True
    app.dependency_overrides[get_database_pool] = lambda: MagicMock()
    return TestClient(app)


@pytest.mark.parametrize(
    ("stats", "expected_status"),
    [
        (
            {"visas_checked": 3, "practices_created": 1, "practices_skipped": 1, "errors": 1},
            500,
        ),
        (
            {"visas_checked": 3, "practices_created": 2, "practices_skipped": 1, "errors": 0},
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
