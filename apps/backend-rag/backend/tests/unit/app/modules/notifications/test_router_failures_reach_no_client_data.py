"""The router's 500 answers carry a fixed detail: the exception text reaches neither the response
body, the global handler's WARNING, nor the exception chain a Sentry event would report. The app
is the project's own handler registration on the real router."""

from __future__ import annotations

import logging
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.modules.notifications import router as router_mod
from backend.app.setup import exception_handlers as handlers
from backend.app.setup.logging_config import StructuredFormatter

_NAME = "Zorblax Quenterfield"
_PASSPORT = "Q9X7741K2"
_LEAK = f"null value for {_NAME} ({_PASSPORT}) violates not-null constraint"
_NEEDLES = (_NAME, "Quenterfield", _PASSPORT, "violates")


class _BoomPool:
    def acquire(self):
        raise RuntimeError(_LEAK)


def _chain(exc: BaseException) -> list[BaseException]:
    """What Sentry's walk_exception_chain reports: __cause__, else an unsuppressed __context__."""
    out = []
    while exc is not None:
        out.append(exc)
        if exc.__cause__ is not None:
            exc = exc.__cause__
        elif exc.__context__ is not None and not exc.__suppress_context__:
            exc = exc.__context__
        else:
            exc = None
    return out


@pytest.fixture
def seen():
    return []


@pytest.fixture
def client(seen):
    app = FastAPI()
    app.include_router(router_mod.router)
    handlers.register_exception_handlers(app)

    async def recording(request, exc):  # the project's handler, plus a look at what reached it
        seen.append(exc)
        return await handlers.http_exception_handler(request, exc)

    app.add_exception_handler(router_mod.HTTPException, recording)
    app.dependency_overrides[get_current_user] = lambda: {
        "email": "tester@balizero.com",
        "role": "founder",
    }
    app.dependency_overrides[get_database_pool] = lambda: _BoomPool()
    return TestClient(app)


def _check(resp, seen, caplog, detail):
    assert resp.status_code == 500
    assert resp.json()["detail"] == detail
    assert len(seen) == 1
    for exc in _chain(seen[0]):
        assert not any(n in str(exc) or n in repr(exc) for n in _NEEDLES), exc
    assert len(_chain(seen[0])) == 1  # no chained cause for an event to carry
    out = "\n".join(StructuredFormatter().format(r) + repr(vars(r)) for r in caplog.records)
    assert "HTTPException: 500" in out  # the global handler's WARNING was rendered
    for needle in _NEEDLES:
        assert needle not in out and needle not in resp.text, needle


def test_the_status_failure_answers_a_fixed_detail(client, seen, caplog):
    with caplog.at_level(logging.DEBUG):
        resp = client.get("/api/notifications/status")
    _check(resp, seen, caplog, "Failed to get status")


def test_the_expiry_check_failure_answers_a_fixed_detail(client, seen, caplog):
    with (
        patch.object(router_mod, "get_clients_from_db", AsyncMock(side_effect=ValueError(_LEAK))),
        caplog.at_level(logging.DEBUG),
    ):
        resp = client.post("/api/notifications/check", json={})
    _check(resp, seen, caplog, "Expiry check failed")


def test_the_send_pending_failure_answers_a_fixed_detail(client, seen, caplog):
    service = MagicMock()
    service.get_pending_alerts = AsyncMock(side_effect=RuntimeError(_LEAK))
    with (
        patch.object(router_mod, "NotificationService", return_value=service),
        caplog.at_level(logging.DEBUG),
    ):
        resp = client.post("/api/notifications/send-pending")
    _check(resp, seen, caplog, "Failed to send pending alerts")
