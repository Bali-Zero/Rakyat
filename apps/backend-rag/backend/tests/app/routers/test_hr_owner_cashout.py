"""Integration tests for owner cashout router with auth gating."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.app.deps.auth import get_current_user
from backend.app.deps.database import get_database_pool
from backend.app.routers.hr_owner_cashout import router


class _AsyncContext:
    def __init__(self, value):
        self.value = value

    async def __aenter__(self):
        return self.value

    async def __aexit__(self, exc_type, exc, tb):
        return None


def make_app(user_email: str) -> FastAPI:
    app = FastAPI()
    app.include_router(router)

    async def fake_user():
        return {"email": user_email, "role": "admin"}

    async def fake_pool():
        pool = MagicMock()
        conn = MagicMock()

        async def fetchval(*args, **kwargs):
            return None

        conn.fetchval = MagicMock(side_effect=fetchval)
        pool.acquire = MagicMock(return_value=_AsyncContext(conn))
        return pool

    app.dependency_overrides[get_current_user] = fake_user
    app.dependency_overrides[get_database_pool] = fake_pool
    return app


@pytest.mark.asyncio
async def test_overview_denies_non_owner():
    app = make_app("asya@balizero.com")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.get("/api/hr/owner/cashout/overview")
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_overview_allows_owner():
    app = make_app("zero@balizero.com")
    fake_result = {
        "total_weeks": 22,
        "first_week": None,
        "last_week": None,
        "kpi": {
            "margin_bz_total_idr": 0,
            "margin_bz_last_week_idr": 0,
            "margin_bs_total_idr": 0,
            "practices_total": 0,
            "practices_last_week": 0,
        },
        "trend": [],
    }
    with patch(
        "backend.services.hr.owner_cashout.repository.get_overview",
        new=AsyncMock(return_value=fake_result),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            r = await client.get("/api/hr/owner/cashout/overview")
    assert r.status_code == 200
    assert r.json()["total_weeks"] == 22


@pytest.mark.asyncio
async def test_overview_allows_alias_owner():
    app = make_app("antonellosiano@balizero.com")
    with patch(
        "backend.services.hr.owner_cashout.repository.get_overview",
        new=AsyncMock(
            return_value={
                "total_weeks": 0,
                "first_week": None,
                "last_week": None,
                "kpi": {},
                "trend": [],
            }
        ),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            r = await client.get("/api/hr/owner/cashout/overview")
    assert r.status_code == 200


@pytest.mark.asyncio
async def test_weeks_list_gated():
    app = make_app("random@example.com")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.get("/api/hr/owner/cashout/weeks")
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_week_detail_404():
    app = make_app("zero@balizero.com")
    with patch(
        "backend.services.hr.owner_cashout.repository.get_week_details",
        new=AsyncMock(return_value=None),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            r = await client.get("/api/hr/owner/cashout/weeks/999")
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_sync_trigger_gated():
    app = make_app("adit@balizero.com")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.post("/api/hr/owner/cashout/sync")
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_sync_trigger_owner_returns_202():
    app = make_app("zero@balizero.com")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.post("/api/hr/owner/cashout/sync")
    assert r.status_code == 202
    assert r.json()["status"] == "started"


AGENT = "/api/hr/owner/cashout/agent"
AGENT_RESULT = {
    "label": "Agent",
    "date_from": "2026-01-01",
    "date_to": "2026-02-01",
    "weeks": [],
    "totals": {},
}


@pytest.mark.asyncio
async def test_agent_margin_denies_non_owner():
    app = make_app("employee@example.test")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.get(AGENT)
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_agent_margin_is_404_with_a_code_when_unconfigured():
    app = make_app("zero@balizero.com")
    with patch("backend.app.routers.hr_owner_cashout.settings") as s:
        s.owner_agent_cashout_marker = None
        s.owner_agent_label = None
        s.owner_agent_team_emails = None
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            r = await client.get(AGENT)
    assert r.status_code == 404
    assert r.json()["code"] == "agent_not_configured"
    assert "detail" in r.json()


@pytest.mark.asyncio
async def test_agent_margin_passes_the_settings_and_the_dates():
    app = make_app("zero@balizero.com")
    repo = AsyncMock(return_value=AGENT_RESULT)
    with (
        patch("backend.app.routers.hr_owner_cashout.settings") as s,
        patch("backend.services.hr.owner_cashout.repository.get_agent_margin", new=repo),
    ):
        s.owner_agent_cashout_marker = " (AGENT) "
        s.owner_agent_label = "Agent"
        s.owner_agent_team_emails = None
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            r = await client.get(AGENT, params={"date_from": "2026-01-01", "date_to": "2026-02-01"})
    assert r.status_code == 200
    kwargs = repo.await_args.kwargs
    assert kwargs["marker"] == "(AGENT)" and kwargs["label"] == "Agent"
    assert str(kwargs["date_from"]) == "2026-01-01" and str(kwargs["date_to"]) == "2026-02-01"


@pytest.mark.asyncio
async def test_agent_margin_defaults_to_the_last_eight_weeks():
    from datetime import date, timedelta

    app = make_app("zero@balizero.com")
    repo = AsyncMock(return_value=AGENT_RESULT)
    with (
        patch("backend.app.routers.hr_owner_cashout.settings") as s,
        patch("backend.services.hr.owner_cashout.repository.get_agent_margin", new=repo),
    ):
        s.owner_agent_cashout_marker = "(AGENT)"
        s.owner_agent_label = None
        s.owner_agent_team_emails = None
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            r = await client.get(AGENT)
    assert r.status_code == 200
    kwargs = repo.await_args.kwargs
    assert kwargs["date_to"] == date.today()
    assert kwargs["date_to"] - kwargs["date_from"] == timedelta(weeks=8)
    assert kwargs["label"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "params",
    [
        {"date_from": "not-a-date"},
        {"date_to": "2026-13-45"},
        {"date_from": "2026-03-01", "date_to": "2026-01-01"},
        {"date_to": "0001-01-01"},
        {"date_from": "0001-01-01", "date_to": "0001-03-01"},
        {"date_to": "9999-12-31"},
    ],
)
async def test_agent_margin_refuses_bad_dates(params):
    app = make_app("zero@balizero.com")
    with patch("backend.app.routers.hr_owner_cashout.settings") as s:
        s.owner_agent_cashout_marker = "(AGENT)"
        s.owner_agent_label = None
        s.owner_agent_team_emails = None
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            r = await client.get(AGENT, params=params)
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_agent_margin_passes_the_team_from_settings():
    app = make_app("zero@balizero.com")
    repo = AsyncMock(return_value=AGENT_RESULT)
    with (
        patch("backend.app.routers.hr_owner_cashout.settings") as s,
        patch("backend.services.hr.owner_cashout.repository.get_agent_margin", new=repo),
    ):
        s.owner_agent_cashout_marker = "(AGENT)"
        s.owner_agent_label = None
        s.owner_agent_team_emails = " Team-A@Example.Test, team-b@example.test "
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            r = await client.get(AGENT)
    assert r.status_code == 200
    assert repo.await_args.kwargs["team"] == frozenset(
        {"team-a@example.test", "team-b@example.test"}
    )


@pytest.mark.asyncio
async def test_agent_margin_passes_an_empty_team_when_unset():
    app = make_app("zero@balizero.com")
    repo = AsyncMock(return_value=AGENT_RESULT)
    with (
        patch("backend.app.routers.hr_owner_cashout.settings") as s,
        patch("backend.services.hr.owner_cashout.repository.get_agent_margin", new=repo),
    ):
        s.owner_agent_cashout_marker = "(AGENT)"
        s.owner_agent_label = None
        s.owner_agent_team_emails = None
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await client.get(AGENT)
    assert repo.await_args.kwargs["team"] == frozenset()
