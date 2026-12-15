"""The client trend endpoint bounds its months window before touching the pool."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.routers import crm_analytics

_TREND_URL = "/api/crm/analytics/clients/trend"


@pytest.fixture
def client_and_conn() -> tuple[TestClient, MagicMock, MagicMock]:
    app = FastAPI()
    app.include_router(crm_analytics.router)

    conn = MagicMock()
    conn.fetch = AsyncMock(return_value=[])
    conn.fetchval = AsyncMock(return_value=0)
    conn.fetchrow = AsyncMock(return_value=None)
    conn.execute = AsyncMock(return_value=None)

    acquire_cm = MagicMock()
    acquire_cm.__aenter__ = AsyncMock(return_value=conn)
    acquire_cm.__aexit__ = AsyncMock(return_value=False)
    pool = MagicMock()
    pool.acquire = MagicMock(return_value=acquire_cm)

    app.dependency_overrides[get_current_user] = lambda: {
        "email": "admin@example.invalid",
        "role": "admin",
    }
    app.dependency_overrides[get_database_pool] = lambda: pool
    return TestClient(app), pool, conn


@pytest.mark.parametrize("months", [0, -1, 61, 50000])
def test_out_of_range_months_answers_422_without_querying(
    client_and_conn: tuple[TestClient, MagicMock, MagicMock], months: int
) -> None:
    client, pool, conn = client_and_conn

    response = client.get(_TREND_URL, params={"months": months})

    assert response.status_code == 422
    pool.acquire.assert_not_called()
    conn.fetch.assert_not_awaited()
    conn.fetchval.assert_not_awaited()
    conn.fetchrow.assert_not_awaited()


@pytest.mark.parametrize(("months", "expected_points"), [(6, 6), (60, 60)])
def test_in_range_months_still_returns_one_point_per_month(
    client_and_conn: tuple[TestClient, MagicMock, MagicMock],
    months: int,
    expected_points: int,
) -> None:
    client, pool, conn = client_and_conn

    response = client.get(_TREND_URL, params={"months": months})

    assert response.status_code == 200
    assert len(response.json()) == expected_points
    pool.acquire.assert_called_once()
    assert conn.fetchval.await_count == 2 * expected_points
    conn.fetch.assert_not_awaited()
    conn.fetchrow.assert_not_awaited()


def test_default_months_still_returns_six_points(
    client_and_conn: tuple[TestClient, MagicMock, MagicMock],
) -> None:
    client, _, conn = client_and_conn

    response = client.get(_TREND_URL)

    assert response.status_code == 200
    assert len(response.json()) == 6
    assert conn.fetchval.await_count == 12
