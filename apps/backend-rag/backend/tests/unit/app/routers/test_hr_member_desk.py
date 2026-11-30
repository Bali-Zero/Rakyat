"""Owner decision 2026-12-01: the owner and the Growth Systems Owner read a member's desk.

Real router and real gate; the people service, the two desk services and the audit are
doubles. Pins who passes, that the MEMBER's id (never the caller's) reaches the service,
that nothing is read for a refused caller, and that a broken audit does not break the read.
"""

from __future__ import annotations

import uuid
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.app.routers import hr_people

MEMBER_ID = str(uuid.UUID(int=7))
CALLER_ID = str(uuid.UUID(int=1))
BASE = f"/api/hr/people/{MEMBER_ID}"


class _Tx:
    async def __aenter__(self) -> None:
        return None

    async def __aexit__(self, *exc: object) -> bool:
        return False


class _Acquire:
    def __init__(self, conn: Any) -> None:
        self.conn = conn

    async def __aenter__(self) -> Any:
        return self.conn

    async def __aexit__(self, *exc: object) -> bool:
        return False


def _pool() -> Any:
    conn = MagicMock()
    conn.transaction = MagicMock(return_value=_Tx())
    pool = MagicMock()
    pool.acquire = MagicMock(side_effect=lambda: _Acquire(conn))
    return pool


@pytest.fixture
def doubles(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    people = MagicMock()
    people.member_email = AsyncMock(return_value="someone@balizero.com")
    desk = AsyncMock(return_value={"team_member_id": MEMBER_ID, "on_payroll": True})
    payroll = AsyncMock(return_value={"id": 42})
    reminder = AsyncMock(return_value={"bonus_month": None, "proofs_until": None, "practices": []})
    audit = AsyncMock()
    monkeypatch.setattr(hr_people, "_get_people_service", lambda _pool: people)
    monkeypatch.setattr(hr_people, "delivery_desk", desk)
    monkeypatch.setattr(hr_people, "payroll_member", payroll)
    monkeypatch.setattr(hr_people, "proof_reminder_alert", reminder)
    from backend.services.security import audit_service

    monkeypatch.setattr(audit_service.SecurityAuditService, "log_event", audit)
    return {
        "people": people,
        "desk": desk,
        "payroll": payroll,
        "reminder": reminder,
        "audit": audit,
    }


def _app(email: str, role: str = "member") -> FastAPI:
    app = FastAPI()
    app.include_router(hr_people.router)
    user = {"email": email, "role": role, "user_id": CALLER_ID}
    app.dependency_overrides[hr_people.get_current_user] = lambda: user
    app.dependency_overrides[hr_people.get_database_pool] = _pool
    return app


async def _get(app: FastAPI, path: str):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        return await c.get(path)


@pytest.mark.parametrize(
    "email", ["zero@balizero.com", "antonellosiano@balizero.com", "Subhi@BaliZero.com "]
)
@pytest.mark.asyncio
async def test_a_viewer_reads_the_members_desk(doubles: dict[str, Any], email: str) -> None:
    resp = await _get(_app(email), f"{BASE}/delivery-desk")
    assert resp.status_code == 200
    assert resp.json()["team_member_id"] == MEMBER_ID
    # The service was asked for the MEMBER, not for the caller.
    assert doubles["desk"].await_args.args[1] == MEMBER_ID
    assert doubles["desk"].await_args.args[1] != CALLER_ID


@pytest.mark.asyncio
async def test_a_viewer_reads_the_members_proof_reminder(doubles: dict[str, Any]) -> None:
    resp = await _get(_app("zero@balizero.com"), f"{BASE}/proof-reminder")
    assert resp.status_code == 200
    assert doubles["payroll"].await_args.args[1] == MEMBER_ID
    assert doubles["reminder"].await_args.args[1] == 42
    assert resp.json()["team_member_id"] == MEMBER_ID


@pytest.mark.asyncio
async def test_a_member_off_payroll_gets_an_empty_reminder_that_still_names_them(
    doubles: dict[str, Any],
) -> None:
    doubles["payroll"].return_value = None
    resp = await _get(_app("zero@balizero.com"), f"{BASE}/proof-reminder")
    assert resp.json() == {
        "bonus_month": None,
        "proofs_until": None,
        "practices": [],
        "team_member_id": MEMBER_ID,
    }
    doubles["reminder"].assert_not_awaited()


@pytest.mark.parametrize("view", ["delivery-desk", "proof-reminder"])
@pytest.mark.asyncio
async def test_a_read_that_fails_is_not_recorded_as_a_view(
    doubles: dict[str, Any], view: str
) -> None:
    doubles["desk"].side_effect = RuntimeError("db down")
    doubles["payroll"].side_effect = RuntimeError("db down")
    app = _app("zero@balizero.com")
    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test"
    ) as c:
        resp = await c.get(f"{BASE}/{view}")
    assert resp.status_code == 500
    doubles["audit"].assert_not_awaited()


@pytest.mark.asyncio
async def test_an_unknown_member_is_404_on_the_reminder_too(doubles: dict[str, Any]) -> None:
    doubles["people"].member_email = AsyncMock(return_value=None)
    resp = await _get(_app("zero@balizero.com"), f"{BASE}/proof-reminder")
    assert resp.status_code == 404
    doubles["payroll"].assert_not_awaited()
    doubles["audit"].assert_not_awaited()


@pytest.mark.parametrize(
    ("email", "role"), [("zero@balizero.com", "client"), ("someone@example.test", "admin")]
)
@pytest.mark.asyncio
async def test_the_member_list_refuses_a_client_session_and_a_role_claim(
    doubles: dict[str, Any], email: str, role: str
) -> None:
    doubles["people"].roster = AsyncMock(return_value=[])
    resp = await _get(_app(email, role), "/api/hr/people/desk-members")
    assert resp.status_code == 403
    doubles["people"].roster.assert_not_awaited()


@pytest.mark.parametrize(
    ("email", "role"),
    [
        ("asya@balizero.com", "member"),  # global admin and HR writer
        ("adit@balizero.com", "member"),  # HR admin
        ("krisna@balizero.com", "member"),
        ("someone@example.test", "admin"),  # the role claim grants nothing
        ("zero@balizero.com", "client"),  # a client session never passes
    ],
)
@pytest.mark.parametrize("view", ["delivery-desk", "proof-reminder"])
@pytest.mark.asyncio
async def test_everyone_else_is_refused_before_any_read(
    doubles: dict[str, Any], email: str, role: str, view: str
) -> None:
    resp = await _get(_app(email, role), f"{BASE}/{view}")
    assert resp.status_code == 403
    doubles["people"].member_email.assert_not_awaited()
    doubles["desk"].assert_not_awaited()
    doubles["payroll"].assert_not_awaited()
    doubles["audit"].assert_not_awaited()


@pytest.mark.asyncio
async def test_an_unknown_member_is_404_for_a_viewer(doubles: dict[str, Any]) -> None:
    doubles["people"].member_email = AsyncMock(return_value=None)
    resp = await _get(_app("zero@balizero.com"), f"{BASE}/delivery-desk")
    assert resp.status_code == 404
    doubles["desk"].assert_not_awaited()


@pytest.mark.asyncio
async def test_the_read_is_recorded_with_actor_and_member(doubles: dict[str, Any]) -> None:
    await _get(_app("subhi@balizero.com"), f"{BASE}/delivery-desk")
    kwargs = doubles["audit"].await_args.kwargs
    assert kwargs["action"] == "member_desk_view"
    assert kwargs["user_email"] == "subhi@balizero.com"
    assert kwargs["resource_id"] == MEMBER_ID
    assert kwargs["details"] == {"view": "delivery-desk"}


@pytest.mark.asyncio
async def test_a_broken_audit_does_not_break_the_read(doubles: dict[str, Any]) -> None:
    doubles["audit"].side_effect = RuntimeError("audit down")
    resp = await _get(_app("zero@balizero.com"), f"{BASE}/delivery-desk")
    assert resp.status_code == 200


def test_the_people_router_has_no_member_addressed_desk_write() -> None:
    """Read-only by construction: the two desk paths answer GET and nothing else."""
    methods = {
        method
        for route in hr_people.router.routes
        if route.path.endswith(("/delivery-desk", "/proof-reminder"))
        for method in route.methods
    }
    assert methods == {"GET"}


@pytest.mark.asyncio
async def test_a_viewer_lists_members_without_hr_flags(doubles: dict[str, Any]) -> None:
    doubles["people"].roster = AsyncMock(
        return_value=[
            {
                "team_member_id": MEMBER_ID,
                "name": "A Member",
                "role": "Consultant",
                "active": True,
                "flags": {"pending_bonuses": 3},
                "hire_date": "2024-01-01",
            },
            {"team_member_id": CALLER_ID, "name": "Gone", "role": None, "active": False},
        ]
    )
    resp = await _get(_app("subhi@balizero.com"), "/api/hr/people/desk-members")
    assert resp.status_code == 200
    assert resp.json() == {
        "viewer_team_member_id": CALLER_ID,
        "members": [{"team_member_id": MEMBER_ID, "name": "A Member", "role": "Consultant"}],
    }
    doubles["people"].roster.assert_awaited_once_with(None)


@pytest.mark.parametrize("email", ["asya@balizero.com", "krisna@balizero.com"])
@pytest.mark.asyncio
async def test_the_member_list_is_refused_to_everyone_else(
    doubles: dict[str, Any], email: str
) -> None:
    doubles["people"].roster = AsyncMock(return_value=[])
    resp = await _get(_app(email), "/api/hr/people/desk-members")
    assert resp.status_code == 403
    doubles["people"].roster.assert_not_awaited()
