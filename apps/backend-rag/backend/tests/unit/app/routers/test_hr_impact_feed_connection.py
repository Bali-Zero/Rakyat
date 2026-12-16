"""A connection that cannot be made answers the same fixed 503 as a database error, with no address."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime

import asyncpg
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.app.routers import hr_impact as api
from backend.app.services.hr import impact_feed
from backend.app.services.hr.impact import BALI

PAYLOAD = {
    "month": "2026-12",
    "metric": "workflows",
    "watermark": datetime(2026, 12, 20, 12, tzinfo=BALI).isoformat(),
    "expected": 0,
    "events": [],
}


class _Pool:
    def __init__(self, error):
        self.error = error

    @asynccontextmanager
    async def acquire(self):
        raise self.error
        yield


async def _post(error):
    app = FastAPI()
    app.include_router(api.router)
    app.dependency_overrides[impact_feed.verify_feed_key] = lambda: None
    app.dependency_overrides[api.get_database_pool] = lambda: _Pool(error)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="https://example.test/api/hr/impact/"
    ) as http:
        return await http.post("feed/publish", json=PAYLOAD)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [
        ConnectionRefusedError(111, "Connect call failed ('192.0.2.7', 5432)"),
        OSError("connect call failed ('192.0.2.7', 5432)"),
        TimeoutError(),
        asyncpg.InterfaceError("connection is closed"),
        asyncpg.PostgresError("down"),
    ],
)
async def test_a_connection_that_cannot_be_made_answers_a_fixed_503(error):
    got = await _post(error)
    assert got.status_code == 503
    assert got.json() == {"detail": "Could not store the window."}
    assert "192.0.2.7" not in got.text and "5432" not in got.text
    assert got.headers["cache-control"] == "private, no-store"


@pytest.mark.asyncio
async def test_a_programming_error_is_not_turned_into_a_retry():
    app = FastAPI()
    app.include_router(api.router)
    app.dependency_overrides[impact_feed.verify_feed_key] = lambda: None
    app.dependency_overrides[api.get_database_pool] = lambda: _Pool(KeyError("x"))
    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False),
        base_url="https://example.test/api/hr/impact/",
    ) as http:
        got = await http.post("feed/publish", json=PAYLOAD)
    assert got.status_code == 500
