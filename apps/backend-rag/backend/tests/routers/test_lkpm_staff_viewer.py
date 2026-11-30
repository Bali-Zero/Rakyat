"""Owner decision 2026-12-01: the Tax Responsible reads LKPM without being an assignee.

Real `_require_lkpm_staff` (not stubbed), in-memory service double. Pins that a
staff viewer passes the staff gate and that it is NOT assignable.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

from backend.app.routers import lkpm as lkpm_router

_VIEWER = "ari.firda@balizero.com"


def _identity(email: str, role: str = "Tax Responsible") -> dict:
    return {"role": role, "email": email, "user_id": "u-1"}


def _app(monkeypatch: pytest.MonkeyPatch, user: dict) -> FastAPI:
    service = SimpleNamespace(get_history=AsyncMock(return_value=[]))
    app = FastAPI()
    app.include_router(lkpm_router.router)
    app.dependency_overrides[lkpm_router.get_current_user] = lambda: user
    app.dependency_overrides[lkpm_router.get_database_pool] = lambda: object()
    monkeypatch.setattr(lkpm_router, "_get_service", lambda _pool: service)
    return app


async def _get_history(app: FastAPI):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        return await c.get("/api/v1/lkpm/history/1")


def test_the_viewer_is_lkpm_staff_case_insensitively() -> None:
    assert lkpm_router._is_lkpm_staff(_identity(_VIEWER))
    assert lkpm_router._is_lkpm_staff(_identity(_VIEWER.upper()))


@pytest.mark.asyncio
async def test_the_viewer_gets_200_on_history(monkeypatch: pytest.MonkeyPatch) -> None:
    resp = await _get_history(_app(monkeypatch, _identity(_VIEWER)))
    assert resp.status_code == 200


def test_the_viewer_is_not_an_assignee() -> None:
    assert _VIEWER not in lkpm_router.LKPM_ASSIGNEES
    assert lkpm_router.LKPM_STAFF_VIEWERS.isdisjoint(lkpm_router.LKPM_ASSIGNEES)
    with pytest.raises(ValidationError):
        lkpm_router.LKPMAssignBody(lkpm_assigned_to=_VIEWER)


@pytest.mark.asyncio
async def test_without_the_viewer_set_the_same_identity_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Guilt: the 200 above comes from LKPM_STAFF_VIEWERS and from nothing else."""
    monkeypatch.setattr(lkpm_router, "LKPM_STAFF_VIEWERS", frozenset())
    resp = await _get_history(_app(monkeypatch, _identity(_VIEWER)))
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_an_unrelated_staff_email_is_still_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    resp = await _get_history(_app(monkeypatch, _identity("someone.else@balizero.com")))
    assert resp.status_code == 403
