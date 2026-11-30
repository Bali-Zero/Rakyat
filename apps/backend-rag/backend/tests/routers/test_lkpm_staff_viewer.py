"""Owner decision 2026-12-01: the Tax Responsible reads LKPM without being an assignee.

Real gates (not stubbed), in-memory service double. Pins that a staff viewer
passes the staff READ gate, is refused every staff write, is not assignable
and cannot assign or read OSS credentials.
"""

from __future__ import annotations

import inspect
import re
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


def test_the_viewer_is_refused_by_the_write_gate() -> None:
    with pytest.raises(lkpm_router.HTTPException) as refused:
        lkpm_router._require_lkpm_operator(_identity(_VIEWER))
    assert refused.value.status_code == 403


def test_an_assignee_and_an_admin_pass_the_write_gate() -> None:
    """Innocence: the write gate refuses the viewer, not the staff."""
    assignee = _identity("kadek.tax@balizero.com", role="Tax Lead")
    assert lkpm_router._require_lkpm_operator(assignee) is assignee
    admin = _identity(_VIEWER, role="admin")
    assert lkpm_router._require_lkpm_operator(admin) is admin


def test_no_write_route_uses_the_read_gate() -> None:
    """Every non-GET route that admits staff does it through the write gate.

    A new staff write wired to `_require_lkpm_staff` would silently open to the
    read-only viewers; this fails instead.
    """
    source = inspect.getsource(lkpm_router)
    routes = re.split(r"(?m)^@router\.", source)[1:]
    writes = [r for r in routes if not r.startswith("get(")]
    assert len(writes) >= 6
    offenders = [r.split("\n", 1)[0] for r in writes if "_require_lkpm_staff(" in r]
    assert offenders == []
    assert sum("_require_lkpm_operator(" in r for r in writes) >= 6


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("post", "/api/v1/lkpm/validate/1", None),
        ("post", "/api/v1/lkpm/mark-submitted/1", {}),
        ("put", "/api/v1/lkpm/reports/1/assign", {"lkpm_assigned_to": None}),
        ("get", "/api/v1/lkpm/credentials/1", None),
    ],
)
@pytest.mark.asyncio
async def test_the_viewer_is_refused_on_writes_assign_and_credentials(
    monkeypatch: pytest.MonkeyPatch, method: str, path: str, body: dict | None
) -> None:
    app = _app(monkeypatch, _identity(_VIEWER))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        resp = await c.request(method.upper(), path, json=body)
    assert resp.status_code == 403, resp.text
