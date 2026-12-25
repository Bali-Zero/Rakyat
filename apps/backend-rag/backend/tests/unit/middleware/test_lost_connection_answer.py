"""A lost database connection is answered "try again"; nothing else is."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import asyncpg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.setup.exception_handlers import general_exception_handler
from backend.middleware.error_monitoring import ErrorMonitoringMiddleware

LOST = [
    asyncpg.InterfaceError("cannot perform operation: connection is closed"),
    asyncpg.InterfaceError(  # the server dropped it between two queries of the route
        "cannot call Connection.fetchval(): connection has been released back to the pool"
    ),
    asyncpg.ConnectionDoesNotExistError("connection was closed in the middle of operation"),
    asyncpg.AdminShutdownError("terminating connection due to administrator command"),
    asyncpg.CrashShutdownError("terminating connection because of crash of another process"),
    asyncpg.CannotConnectNowError("the database system is starting up"),
]
NOT_LOST = [
    asyncpg.InterfaceError("cannot perform operation: another operation is in progress"),
    asyncpg.InterfaceError("the server expects 1 argument for this query, 0 were passed"),
    asyncpg.DataError("connection is closed"),  # a value can hold any words
    asyncpg.QueryCanceledError("canceling statement due to statement timeout"),
    asyncpg.UndefinedColumnError("no such column"),
    RuntimeError("connection is closed"),
]


def _call(error: Exception, pool=None, method="GET", path="/route"):
    app = FastAPI()
    alerts = AsyncMock()
    app.state.db_pool = pool
    app.add_middleware(ErrorMonitoringMiddleware, alert_service=alerts)

    @app.api_route("/route", methods=["GET"])
    @app.api_route("/api/visa-oracle/evaluate", methods=["POST"])
    async def route():
        raise error

    return TestClient(app).request(method, path), alerts.send_http_error_alert


@pytest.mark.parametrize("error", LOST, ids=lambda e: type(e).__name__)
def test_a_lost_connection_is_503_and_renews_the_pool(error, caplog):
    pool = Mock(expire_connections=AsyncMock())
    response, alert = _call(error, pool)

    assert response.status_code == 503
    assert response.headers["Retry-After"] == "3"
    assert response.json() == {
        "detail": "Database connection temporarily unavailable. Please retry.",
        "request_id": response.headers["X-Request-ID"],
    }
    pool.expire_connections.assert_awaited_once()
    # A database that is down is not silent.
    alert.assert_awaited_once()
    assert alert.await_args.kwargs["status_code"] == 503
    assert type(error).__name__ in alert.await_args.kwargs["error_detail"]
    assert "in route" in caplog.text


@pytest.mark.parametrize("error", NOT_LOST, ids=lambda e: type(e).__name__)
def test_anything_else_stays_500_and_leaves_the_pool_alone(error):
    pool = Mock(expire_connections=AsyncMock())
    response, alert = _call(error, pool)

    assert response.status_code == 500
    assert "Retry-After" not in response.headers
    assert alert.await_args.kwargs["status_code"] == 500
    pool.expire_connections.assert_not_awaited()


@pytest.mark.parametrize(
    "pool", [None, Mock(expire_connections=AsyncMock(side_effect=RuntimeError("ROW")))]
)
def test_the_answer_does_not_depend_on_the_pool(pool, caplog):
    assert _call(LOST[0], pool)[0].status_code == 503
    assert "ROW" not in caplog.text
    assert ("Pool expire failed" in caplog.text) is (pool is not None)


def test_the_private_evaluation_answers_as_before():
    pool = Mock(expire_connections=AsyncMock())
    response, _ = _call(LOST[0], pool, "POST", "/api/visa-oracle/evaluate")

    assert response.status_code == 500
    pool.expire_connections.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("error", "status"), [(e, 503) for e in LOST] + [(e, 500) for e in NOT_LOST]
)
async def test_the_app_wide_handler_follows_the_same_rule(error, status):
    pool = Mock(expire_connections=AsyncMock())
    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(db_pool=pool)),
        state=SimpleNamespace(correlation_id="cid"),
        method="GET",
        url=SimpleNamespace(path="/route"),
    )
    response = await general_exception_handler(request, error)

    assert response.status_code == status
    assert json.loads(response.body)["correlation_id"] == "cid"
    assert response.headers.get("Retry-After") == ("3" if status == 503 else None)
    assert pool.expire_connections.await_count == (1 if status == 503 else 0)
