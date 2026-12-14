"""The unsubscribe token is a capability: it must not leave the process.

Router alone (no auth middleware). Covers the one identical page, the DB-error log line, and
the real Sentry SDK with an in-memory transport (no network): the token must be absent from the
entire serialized event whether the DB error is caught (200) or unexpected (500).
"""

from __future__ import annotations

import json
import logging
from unittest.mock import MagicMock

import asyncpg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.dependencies import get_database_pool
from backend.app.routers import funnel_email
from backend.services.notifications.funnel_email import repository as repo_module
from backend.tests.conftest import leave_no_sentry_client_behind

TOKEN = "kbli" + "x" * 24
PATH = f"/api/funnel_email/unsubscribe/{TOKEN}"


def _make_app() -> FastAPI:
    app = FastAPI()
    app.include_router(funnel_email.router)
    app.dependency_overrides[get_database_pool] = lambda: MagicMock()
    return app


def _patch_repo(monkeypatch, result):
    async def fake(self, token):
        if isinstance(result, BaseException):
            raise result
        return result

    monkeypatch.setattr(repo_module.EmailSubscriptionRepository, "unsubscribe_by_token", fake)


def test_known_and_unknown_tokens_give_identical_pages(monkeypatch):
    client = TestClient(_make_app())
    _patch_repo(monkeypatch, 1)
    known = client.get(PATH)
    _patch_repo(monkeypatch, 0)
    unknown = client.get(PATH)
    assert known.status_code == unknown.status_code == 200
    assert known.content == unknown.content


def test_db_error_log_carries_no_token(monkeypatch, caplog):
    _patch_repo(monkeypatch, asyncpg.PostgresError("boom"))
    client = TestClient(_make_app())
    with caplog.at_level(logging.DEBUG):
        resp = client.get(PATH)
    assert resp.status_code == 200
    backend_records = [r for r in caplog.records if r.name.startswith("backend")]
    assert backend_records, "the DB-error line must still be logged"
    for record in backend_records:
        blob = json.dumps(record.__dict__, default=str) + record.getMessage()
        assert TOKEN not in blob
        assert TOKEN[:8] not in blob


@pytest.fixture
def sentry_events():
    import sentry_sdk
    from sentry_sdk.transport import Transport

    from backend.app.setup import sentry_config

    captured: list = []

    class MemoryTransport(Transport):
        def capture_envelope(self, envelope):
            captured.append(envelope)

    sentry_sdk.init(
        dsn="https://public@o0.ingest.sentry.io/0",
        transport=MemoryTransport,
        traces_sample_rate=0.0,
        send_default_pii=False,
        include_local_variables=False,
        max_request_body_size="never",
        before_send=sentry_config._before_send,
        before_breadcrumb=sentry_config._before_breadcrumb,
        before_send_transaction=sentry_config._before_send_transaction,
    )
    try:
        yield captured
    finally:
        sentry_sdk.flush()
        sentry_sdk.get_client().close()
        # NOT `sentry_sdk.init()`: with no DSN that binds an ACTIVE client (see the helper).
        leave_no_sentry_client_behind()


def _serialized(envelopes) -> tuple[int, str]:
    errors = 0
    blob = ""
    for env in envelopes:
        for item in env.items:
            payload = (
                item.payload.json if item.payload.json is not None else str(item.payload.bytes)
            )
            if isinstance(payload, dict) and "exception" in payload:
                errors += 1
            blob += json.dumps(payload, default=str)
    return errors, blob


@pytest.mark.parametrize(
    ("error", "status"),
    [(asyncpg.PostgresError("boom"), 200), (RuntimeError("unexpected"), 500)],
)
def test_token_is_absent_from_every_sentry_event(monkeypatch, sentry_events, error, status):
    import sentry_sdk

    _patch_repo(monkeypatch, error)
    client = TestClient(_make_app(), raise_server_exceptions=False)
    resp = client.get(PATH)
    assert resp.status_code == status
    sentry_sdk.flush()
    errors, blob = _serialized(sentry_events)
    assert errors >= 1, "an error event must have been captured"
    assert TOKEN not in blob


def test_sentry_url_fields_redact_the_capability_path():
    from backend.app.setup.sentry_config import _before_send_impl

    redacted = "/api/funnel_email/unsubscribe/[REDACTED]"
    event = {
        "request": {"url": f"https://api.example.com{PATH}?a=1"},
        "breadcrumbs": {
            "values": [{"data": {"url": f"//api//funnel_email//unsubscribe//{TOKEN}"}}]
        },
        "contexts": {"x": {"http.url": PATH}},
    }
    out = _before_send_impl(event, {})
    assert out["request"]["url"] == f"https://api.example.com{redacted}"
    assert out["breadcrumbs"]["values"][0]["data"]["url"] == redacted
    assert out["contexts"]["x"]["http.url"] == redacted
    assert TOKEN not in json.dumps(out)


def test_sentry_transaction_name_and_network_path_reference():
    from backend.app.setup.sentry_config import _before_send_impl, _path_only_url

    redacted = "/api/funnel_email/unsubscribe/[REDACTED]"
    out = _before_send_impl({"transaction": f"http://testserver{PATH}"}, {})
    assert out["transaction"] == f"http://testserver{redacted}"
    assert _before_send_impl({"transaction": PATH}, {})["transaction"] == redacted
    for template in ("/api/visa/{id}", "/api/funnel_email/fire-due", "tasks.run_job"):
        assert _before_send_impl({"transaction": template}, {})["transaction"] == template
    assert _path_only_url(f"//host{PATH}") == f"//host{redacted}"
    assert _path_only_url(f"//api//funnel_email//unsubscribe//{TOKEN}") == redacted


@pytest.mark.parametrize("level", ["error", "critical"])
def test_token_is_absent_when_a_middleware_errors_before_routing(sentry_events, level):
    import logging as _logging

    import sentry_sdk

    app = _make_app()

    @app.middleware("http")
    async def failing_before_routing(request, call_next):
        getattr(_logging.getLogger("backend.middleware.probe"), level)("middleware failure")
        return await call_next(request)

    client = TestClient(app, raise_server_exceptions=False)
    client.get(PATH)
    sentry_sdk.flush()
    blob = "".join(
        json.dumps(
            item.payload.json if item.payload.json is not None else str(item.payload.bytes),
            default=str,
        )
        for env in sentry_events
        for item in env.items
    )
    assert "middleware failure" in blob
    assert TOKEN not in blob
