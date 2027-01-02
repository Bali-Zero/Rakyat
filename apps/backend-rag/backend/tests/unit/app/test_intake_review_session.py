"""The standalone reader consults its canonical authority before accessing a proposal."""

import secrets
import time
from unittest.mock import AsyncMock, MagicMock

import httpx
import jwt
import pytest
from fastapi.testclient import TestClient

from backend.app.core.config import settings
from backend.app.intake_review_reader import create_app

USER = {"id": "42", "email": "reviewer@example.invalid", "role": "admin"}
PATH = "/api/intake/review/document-categories"


@pytest.fixture
def reader(monkeypatch):
    key = secrets.token_hex(48)
    monkeypatch.setattr(settings, "jwt_secret_key", key)
    monkeypatch.delenv("INTAKE_REVIEW_BRIDGE_SECRET", raising=False)
    app = create_app()
    app.state.db_pool = MagicMock()
    conn = AsyncMock()
    conn.fetch.return_value = []
    conn.fetchval.return_value = 1
    app.state.db_pool.acquire.return_value.__aenter__.return_value = conn
    received = []

    def authority(req):
        received.append(req)
        if isinstance(app.state.answer, Exception):
            raise app.state.answer
        return app.state.answer

    app.state.answer = httpx.Response(200, json={"valid": True, "user": USER})
    app.state.review_authority = httpx.AsyncClient(transport=httpx.MockTransport(authority))

    def token(**changes):
        now = int(time.time())
        claims = {
            "sub": USER["id"],
            "email": USER["email"],
            "role": USER["role"],
            "iat": now,
            "exp": now + 120,
            "type": "access",
            "jti": secrets.token_hex(12),
        }
        claims.update(changes)
        return jwt.encode(claims, key, algorithm="HS256")

    return app, TestClient(app), token, received, conn


def test_live_decision_is_not_cached_and_no_request_data_is_forwarded(reader):
    app, client, token, received, conn = reader
    session = token()
    headers = {
        "Authorization": f"Bearer {session}",
        "Cookie": "unused=fixture",
        "X-Debug-Key": "fixture",
    }
    first = client.get(PATH + "?search=fixture", headers=headers)
    assert first.status_code == 200 and first.json() == {"items": []}
    app.state.answer = httpx.Response(401)
    assert client.get(PATH, headers=headers).status_code == 401
    assert len(received) == 2
    for req in received:
        assert str(req.url) == "https://nuzantara-rag.fly.dev/api/auth/check"
        assert req.headers["Authorization"] == f"Bearer {session}"
        assert "cookie" not in req.headers and "x-debug-key" not in req.headers and not req.content
    conn.fetch.assert_awaited_once()
    assert first.headers["cache-control"] == "no-store, private"


@pytest.mark.parametrize(
    "status,body,expected",
    [
        (403, {}, 403),
        (503, {}, 503),
        (429, {}, 503),
        (302, {}, 503),
        (200, {"valid": False}, 401),
        (200, {"valid": True, "user": {}}, 503),
        (200, {"valid": True, "user": {**USER, "id": "123"}}, 401),
        (200, {"valid": True, "user": {**USER, "email": "other@example.invalid"}}, 401),
        (200, {"valid": True, "user": {**USER, "role": "partner"}}, 403),
    ],
)
def test_authority_decisions_fail_closed(reader, status, body, expected):
    app, client, token, _, conn = reader
    app.state.answer = httpx.Response(status, json=body)
    response = client.post(
        "/api/intake/review/1/approve", headers={"Authorization": "Bearer " + token()}, json={}
    )
    assert response.status_code == expected and "no-store" in response.headers["cache-control"]
    conn.fetchrow.assert_not_awaited()


@pytest.mark.parametrize(
    "changes,code",
    [
        ({"type": "refresh"}, 401),
        ({"type": None}, 401),
        ({"jti": ""}, 401),
        ({"exp": 1}, 401),
        ({"role": "client"}, 403),
        ({"role": "monitoring"}, 403),
        ({"role": ""}, 403),
    ],
)
def test_ineligible_token_never_reaches_authority(reader, changes, code):
    _, client, token, requests, _ = reader
    assert (
        client.get(PATH, headers={"Authorization": "Bearer " + token(**changes)}).status_code
        == code
    )
    assert not requests


def test_cookie_precedence_csrf_and_health(reader):
    app, client, token, requests, conn = reader
    session = token()
    cookie = {"Cookie": f"nz_access_token={session}; nz_csrf_token=fixture"}
    assert client.get("/healthz").status_code == 200 and not requests
    assert client.get(PATH, headers={"X-API-Key": "dummy"}).status_code == 401
    assert (
        client.get(PATH, headers={**cookie, "Authorization": "Bearer invalid"}).status_code == 401
    )
    assert client.post("/api/intake/review/1/approve", headers=cookie, json={}).status_code == 403
    assert not requests
    assert client.get(PATH, headers=cookie).status_code == 200
    app.state.answer = httpx.ConnectError("fixture outage")
    assert (
        client.post(
            "/api/intake/review/1/approve", headers={**cookie, "X-CSRF-Token": "fixture"}, json={}
        ).status_code
        == 503
    )
    conn.fetchrow.assert_not_awaited()


def test_bad_signature_and_duplicate_authorization_are_rejected_locally(reader):
    _, client, token, requests, _ = reader
    good = token()
    header, payload, _ = good.split(".")
    assert (
        client.get(
            PATH, headers={"Authorization": f"Bearer {header}.{payload}.notasignature"}
        ).status_code
        == 401
    )
    assert (
        client.get(
            PATH, headers=[("Authorization", f"Bearer {good}"), ("Authorization", f"Bearer {good}")]
        ).status_code
        == 401
    )
    assert not requests


ARRIVALS = "/api/intake/review/health/arrivals"


def test_arrivals_admin_only(reader, monkeypatch, tmp_path):
    from backend.app import intake_arrivals

    monkeypatch.setattr(intake_arrivals, "STATE", tmp_path)
    app, client, token, _, conn = reader
    assert client.get(ARRIVALS).status_code == 401
    app.state.answer = httpx.Response(200, json={"valid": True, "user": {**USER, "role": "staff"}})
    response = client.get(ARRIVALS, headers={"Authorization": "Bearer " + token(role="staff")})
    assert response.status_code == 403
    conn.fetch.assert_not_awaited()
    app.state.answer = httpx.Response(200, json={"valid": True, "user": USER})
    response = client.get(ARRIVALS, headers={"Authorization": "Bearer " + token()})
    assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
    assert response.json() == {
        "drive": "stale",
        "whatsapp": "stale",
        "book": "unknown",
        "dropbox": "unknown",
    }
    conn.fetch.assert_awaited_once()
