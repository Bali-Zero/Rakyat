"""Router unit tests for /api/whatsapp/video-clips and /api/wa-inbox/video-clips."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.core.config import settings
from backend.app.dependencies import require_team_member
from backend.app.routers.wa_inbox import router as wa_inbox_router
from backend.app.routers.whatsapp_conversations import router as whatsapp_router


def _build_app() -> FastAPI:
    app = FastAPI()
    app.include_router(whatsapp_router)
    app.include_router(wa_inbox_router)
    return app


def test_whatsapp_video_clips_requires_team_member_auth() -> None:
    client = TestClient(_build_app())
    res = client.get("/api/whatsapp/video-clips?q=kitas")
    assert res.status_code in (401, 403)


def test_whatsapp_video_clips_returns_ranked_clips_when_authenticated() -> None:
    app = _build_app()
    app.dependency_overrides[require_team_member] = lambda: {"id": 1, "role": "admin"}
    client = TestClient(app)

    res = client.get("/api/whatsapp/video-clips?q=pt+pma&language=en&limit=4")
    assert res.status_code == 200
    body = res.json()
    assert body["catalog_size"] == 147
    assert 1 <= len(body["items"]) <= 4
    assert all(
        item["video_url"].startswith("https://media.balizero.com/wa/")
        for item in body["items"]
    )


def test_wa_inbox_video_clips_requires_dedicated_api_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "wa_inbox_api_key", "inbox-test-key-xyz")
    client = TestClient(_build_app())

    assert client.get("/api/wa-inbox/video-clips").status_code == 401
    assert (
        client.get(
            "/api/wa-inbox/video-clips",
            headers={"X-API-Key": "wrong-key"},
        ).status_code
        == 401
    )

    res = client.get(
        "/api/wa-inbox/video-clips?q=epo+erp&limit=3",
        headers={"X-API-Key": "inbox-test-key-xyz"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["catalog_size"] == 147
    assert 1 <= len(body["items"]) <= 3


def test_video_clips_validation_rejects_bad_language_or_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "wa_inbox_api_key", "inbox-test-key-xyz")
    app = _build_app()
    app.dependency_overrides[require_team_member] = lambda: {"id": 1, "role": "admin"}
    client = TestClient(app)

    assert client.get("/api/whatsapp/video-clips?language=fr").status_code == 422
    assert (
        client.get(
            "/api/wa-inbox/video-clips?limit=999",
            headers={"X-API-Key": "inbox-test-key-xyz"},
        ).status_code
        == 422
    )
