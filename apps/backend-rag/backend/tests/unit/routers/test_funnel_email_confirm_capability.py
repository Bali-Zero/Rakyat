"""The Visa Clock confirmation token is a capability: it never reaches a log, a metric label
or Sentry (twin of the unsubscribe capability tests). The token below is a synthetic fake."""

from __future__ import annotations

import logging

from fastapi.testclient import TestClient

TOKEN = "x" * 150
PATH = f"/api/funnel_email/confirm/{TOKEN}"
REDACTED = "/api/funnel_email/confirm/[REDACTED]"


def _client(monkeypatch) -> TestClient:
    from fastapi import FastAPI

    from backend.app.dependencies import get_database_pool
    from backend.app.routers import funnel_email
    from backend.middleware.hybrid_auth import HybridAuthMiddleware

    async def _confirm(*, pool, token):
        return None  # an invalid token: the page is generic, nothing is released

    monkeypatch.setattr(funnel_email, "confirm_reminders", _confirm)
    app = FastAPI()
    app.include_router(funnel_email.router)
    app.dependency_overrides[get_database_pool] = lambda: object()
    app.add_middleware(HybridAuthMiddleware)
    return TestClient(app, raise_server_exceptions=False)


def test_get_and_post_are_public_and_the_token_is_not_logged(monkeypatch, caplog):
    client = _client(monkeypatch)
    with caplog.at_level(logging.DEBUG):
        assert client.get(PATH).status_code == 200
        assert client.post(PATH).status_code == 200
    records = [r for r in caplog.records if r.name.startswith("backend")]
    accessed = [r for r in records if r.getMessage() == "Public endpoint accessed"]
    assert accessed and all(getattr(r, "endpoint", None) == REDACTED for r in accessed)
    for record in records:
        assert TOKEN[:12] not in record.getMessage()
        assert all(TOKEN[:12] not in str(v) for v in vars(record).values())


def test_two_tokens_share_one_metric_label(monkeypatch):
    from backend.app.metrics import public_endpoint_access_total

    child = public_endpoint_access_total.labels(endpoint=REDACTED, method="POST")
    before = child._value.get()
    client = _client(monkeypatch)
    for token in ("x" * 150, "y" * 150):
        assert client.post(f"/api/funnel_email/confirm/{token}").status_code == 200
    assert child._value.get() == before + 2


def test_sentry_url_scrub_redacts_the_path():
    from backend.app.setup.sentry_config import _path_only_url

    assert _path_only_url(PATH) == REDACTED
    assert _path_only_url(f"//host{PATH}") == f"//host{REDACTED}"
    assert _path_only_url(f"https://api.example.test{PATH}?x=1") == (
        f"https://api.example.test{REDACTED}"
    )
