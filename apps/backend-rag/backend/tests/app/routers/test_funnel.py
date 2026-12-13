"""
Tests for funnel session tracking endpoints.

Uses the same pattern as test_hr_owner_cashout.py:
- Build a minimal FastAPI app with dependency overrides (no real DB required)
- AsyncClient + ASGITransport
"""

import time
from unittest.mock import AsyncMock, MagicMock, patch

import jwt
import pytest
from fastapi import FastAPI, Request
from httpx import ASGITransport, AsyncClient

from backend.app.core.config import settings
from backend.app.deps.auth import get_current_user
from backend.app.deps.database import get_database_pool
from backend.app.routers.funnel import router
from backend.services.lead_capture import attribution


def make_app(user: dict | None = None) -> FastAPI:
    app = FastAPI()
    app.include_router(router)

    # Build a mock pool whose acquire() is an async context manager
    mock_conn = AsyncMock()
    mock_conn.transaction = MagicMock(return_value=MagicMock())
    mock_conn.transaction.return_value.__aenter__ = AsyncMock()
    mock_conn.transaction.return_value.__aexit__ = AsyncMock(return_value=False)
    mock_conn.execute = AsyncMock(return_value=None)
    mock_conn.fetchrow = AsyncMock(return_value=None)

    mock_cm = MagicMock()
    mock_cm.__aenter__ = AsyncMock(return_value=mock_conn)
    mock_cm.__aexit__ = AsyncMock(return_value=False)

    mock_pool = MagicMock()
    mock_pool.acquire = MagicMock(return_value=mock_cm)

    async def fake_pool():
        return mock_pool

    app.dependency_overrides[get_database_pool] = fake_pool
    if user is not None:
        app.dependency_overrides[get_current_user] = lambda: user
    return app


@pytest.mark.asyncio
async def test_touch_creates_session() -> None:
    app = make_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.post(
            "/api/funnel/session/touch",
            json={
                "session_id": "11111111-1111-4111-8111-111111111111",
                "funnel": "visa",
                "step_state": {"step": 1},
            },
        )
    assert r.status_code == 200, r.text
    assert r.json()["ok"] is True


@pytest.mark.asyncio
async def test_touch_rejects_bad_funnel() -> None:
    app = make_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.post(
            "/api/funnel/session/touch",
            json={
                "session_id": "22222222-2222-4222-8222-222222222222",
                "funnel": "invalid",
            },
        )
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_touch_rejects_short_session_id() -> None:
    app = make_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.post(
            "/api/funnel/session/touch",
            json={
                "session_id": "short",
                "funnel": "kbli",
            },
        )
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_touch_rejects_oversized_payload() -> None:
    app = make_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.post(
            "/api/funnel/session/touch",
            json={
                "session_id": "22222222-2222-4222-8222-222222222222",
                "funnel": "visa",
                "step_state": {"blob": "x" * 9000},
            },
        )
    assert r.status_code == 413


@pytest.mark.asyncio
async def test_convert_session_requires_auth() -> None:
    app = make_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.post(
            "/api/funnel/session/convert",
            json={
                "session_id": "33333333-3333-4333-8333-333333333333",
                "client_id": "44444444-4444-4444-8444-444444444444",
            },
        )
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_convert_session_ignores_client_id_of_a_second_bearer_credential() -> None:
    # The request authenticated as an API-key identity with no client_id; a
    # validly signed Bearer token on the same request must not lend it one.
    client_id = "44444444-4444-4444-8444-444444444444"
    app = make_app()

    @app.middleware("http")
    async def api_key_identity(request: Request, call_next):
        request.state.user = {
            "id": "api-key-user",
            "email": "api-key@example.invalid",
            "role": "user",
            "auth_method": "api_key",
        }
        return await call_next(request)

    bearer = jwt.encode(
        {
            "sub": "portal-user",
            "email": "portal@example.invalid",
            "role": "client",
            "client_id": client_id,
            "iat": int(time.time()),
            "exp": int(time.time()) + 600,
        },
        settings.jwt_secret_key,
        algorithm="HS256",
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.post(
            "/api/funnel/session/convert",
            headers={"Authorization": f"Bearer {bearer}"},
            json={
                "session_id": "33333333-3333-4333-8333-333333333333",
                "client_id": client_id,
            },
        )
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_convert_session_rejects_foreign_client_id() -> None:
    app = make_app(
        user={"user_id": "client-user-1", "role": "client", "client_id": "own-client-id"}
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.post(
            "/api/funnel/session/convert",
            json={
                "session_id": "33333333-3333-4333-8333-333333333333",
                "client_id": "44444444-4444-4444-8444-444444444444",
            },
        )
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_convert_session_no_match_is_not_a_conversion() -> None:
    client_id = "44444444-4444-4444-8444-444444444444"
    app = make_app(user={"user_id": "client-user-2", "role": "client", "client_id": client_id})
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.post(
            "/api/funnel/session/convert",
            json={
                "session_id": "33333333-3333-4333-8333-333333333333",
                "client_id": client_id,
            },
        )
    assert r.status_code == 200, r.text
    assert r.json()["ok"] is False


@pytest.mark.parametrize(
    "role, cookie",
    [("staff", "11111111-1111-4111-8111-111111111111"), ("client", "invalid"), ("client", "")],
)
def test_no_anonymous_or_staff_claim(role: str, cookie: str) -> None:
    request = MagicMock(cookies={"bz_session": cookie})
    with patch.object(attribution, "spawn") as spawn:
        attribution.record_signin(request, {"role": role, "client_id": 42}, MagicMock())
        spawn.assert_not_called()


@pytest.mark.asyncio
async def test_tracking_outage_is_contained_and_anonymous(caplog) -> None:
    with patch.object(attribution, "claim_session", side_effect=RuntimeError("sensitive-data")):
        await attribution._record(MagicMock(), "anon", "42")
    assert "sensitive-data" not in caplog.text
