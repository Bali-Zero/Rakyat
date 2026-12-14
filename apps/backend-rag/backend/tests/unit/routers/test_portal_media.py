"""Tests for private portal video guide signing service and router."""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from backend.app.core.config import settings
from backend.app.dependencies import get_database_pool
from backend.app.routers.portal import get_current_client
from backend.app.routers.portal_media import router as portal_media_router
from backend.app.setup.router_manifest import ROUTER_MANIFEST, ordered_entries
from backend.services.portal import portal_media_service as pms

_FAKE_ENDPOINT = "https://0123456789abcdef0123456789abcdef.r2.cloudflarestorage.com"
_STAFF_WORD_RE = re.compile(r"\b(team\s+leader|crm|practices)\b", re.IGNORECASE)
_PRICE_RE = re.compile(r"\b(?:idr|rp|usd)\s*\d|\$\s*\d", re.IGNORECASE)


def _client_app() -> FastAPI:
    app = FastAPI()
    app.include_router(portal_media_router)
    return app


def test_portal_media_registered_in_router_manifest() -> None:
    manifest_names = {entry.name: entry for entry in ROUTER_MANIFEST}
    assert "portal_media" in manifest_names
    assert "api" in manifest_names["portal_media"].process_groups

    full_names = [entry.name for entry in ordered_entries("full")]
    api_names = [entry.name for entry in ordered_entries("api")]
    assert "portal_media" in full_names
    assert "portal_media" in api_names


def test_catalog_integrity_no_staff_terms_or_prices() -> None:
    guides = pms._PORTAL_VIDEO_GUIDES
    assert len(guides) == 16
    assert [g.video_id for g in guides] == [f"PTL-{i:02d}" for i in range(1, 17)]
    for guide in guides:
        assert guide.video_key.startswith("portal/ptl-")
        assert guide.video_key.endswith(".mp4")
        assert guide.poster_key.startswith("posters/portal/ptl-")
        assert guide.poster_key.endswith(".jpg")
        assert guide.duration_sec > 0
        assert not _STAFF_WORD_RE.search(guide.title), guide.video_id
        assert not _STAFF_WORD_RE.search(guide.summary), guide.video_id
        assert not _PRICE_RE.search(guide.summary), guide.video_id


def test_settings_excludes_r2_secrets_from_repr_and_dump(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "cf_r2_access_key_id", SecretStr("fake-access-key-test"))
    monkeypatch.setattr(settings, "cf_r2_secret_access_key", SecretStr("fake-secret-key-test"))
    monkeypatch.setattr(settings, "cf_r2_endpoint", SecretStr(_FAKE_ENDPOINT))

    assert "fake-access-key-test" not in repr(settings)
    assert "fake-secret-key-test" not in repr(settings)
    assert _FAKE_ENDPOINT not in repr(settings)
    dumped = settings.model_dump()
    assert "cf_r2_access_key_id" not in dumped
    assert "cf_r2_secret_access_key" not in dumped
    assert "cf_r2_endpoint" not in dumped


def test_guides_endpoint_requires_client_auth() -> None:
    app = _client_app()
    app.dependency_overrides[get_database_pool] = lambda: object()
    client = TestClient(app)
    res_guides = client.get("/api/portal/media/guides")
    res_play = client.get("/api/portal/media/guides/PTL-01/play")
    assert res_guides.status_code == 401
    assert res_play.status_code == 401


def test_guides_endpoint_lists_16_without_exposing_raw_keys() -> None:
    app = _client_app()
    app.dependency_overrides[get_current_client] = lambda: {"client_id": 42, "role": "client"}
    client = TestClient(app)

    res = client.get("/api/portal/media/guides")
    assert res.status_code == 200
    assert res.headers["cache-control"] == "private, max-age=300"
    assert res.headers["x-robots-tag"] == "noindex, nofollow"
    body = res.json()
    assert body["success"] is True
    assert body["data"]["total"] == 16
    first = body["data"]["items"][0]
    assert first["video_id"] == "PTL-01"
    assert "video_key" not in first
    assert "poster_key" not in first
    assert "bucket" not in first

    visa_res = client.get("/api/portal/media/guides?category=visa")
    assert visa_res.status_code == 200
    visa_items = visa_res.json()["data"]["items"]
    assert len(visa_items) == 5
    assert all(item["category"] == "visa" for item in visa_items)


def test_play_endpoint_mints_sigv4_presigned_urls(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "cf_r2_access_key_id", SecretStr("AKIA_TEST_ACCESS"))
    monkeypatch.setattr(settings, "cf_r2_secret_access_key", SecretStr("SECRET_TEST_KEY"))
    monkeypatch.setattr(settings, "cf_r2_endpoint", SecretStr(_FAKE_ENDPOINT))
    monkeypatch.setattr(settings, "cf_r2_portal_bucket", "balizero-portal-media")

    app = _client_app()
    app.dependency_overrides[get_current_client] = lambda: {"client_id": 42, "role": "client"}
    client = TestClient(app)

    res = client.get("/api/portal/media/guides/ptl-01/play")
    assert res.status_code == 200
    assert res.headers["cache-control"] == "private, no-store"
    assert res.headers["x-robots-tag"] == "noindex, nofollow"

    data = res.json()["data"]
    assert data["video_id"] == "PTL-01"
    assert data["expires_in"] == 300

    video_parsed = urlparse(data["video_url"])
    poster_parsed = urlparse(data["poster_url"])
    assert video_parsed.scheme == "https"
    assert video_parsed.netloc.endswith(".r2.cloudflarestorage.com")
    assert video_parsed.path.startswith("/balizero-portal-media/portal/ptl-01/")
    assert poster_parsed.path.startswith("/balizero-portal-media/posters/portal/ptl-01/")

    video_qs = parse_qs(video_parsed.query)
    assert video_qs["X-Amz-Algorithm"] == ["AWS4-HMAC-SHA256"]
    assert video_qs["X-Amz-Expires"] == ["300"]
    assert video_qs["response-content-type"] == ["video/mp4"]


def test_play_endpoint_rejects_unknown_and_traversal_ids() -> None:
    app = _client_app()
    app.dependency_overrides[get_current_client] = lambda: {"client_id": 42, "role": "client"}
    client = TestClient(app)

    for bad_id in ("PTL-99", "not-a-video", "..%2Fsecret"):
        res = client.get(f"/api/portal/media/guides/{bad_id}/play")
        assert res.status_code == 404


def test_play_endpoint_fails_closed_503_when_r2_unconfigured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "cf_r2_access_key_id", None)
    monkeypatch.setattr(settings, "cf_r2_secret_access_key", None)
    monkeypatch.setattr(settings, "cf_r2_endpoint", SecretStr("https://evil.example.com"))

    app = _client_app()
    app.dependency_overrides[get_current_client] = lambda: {"client_id": 42, "role": "client"}
    client = TestClient(app)

    res = client.get("/api/portal/media/guides/PTL-01/play")
    assert res.status_code == 503
    detail = res.json()["detail"]
    assert "CF_R2" not in detail
    assert "evil.example.com" not in detail


def test_r2_client_is_cached_across_presign_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    pms._get_cached_r2_client.cache_clear()
    monkeypatch.setattr(settings, "cf_r2_access_key_id", SecretStr("AKIA_CACHE_ACCESS"))
    monkeypatch.setattr(settings, "cf_r2_secret_access_key", SecretStr("SECRET_CACHE_KEY"))
    monkeypatch.setattr(settings, "cf_r2_endpoint", SecretStr(_FAKE_ENDPOINT))
    monkeypatch.setattr(settings, "cf_r2_portal_bucket", "balizero-portal-media")

    calls = 0
    real_boto_client = pms.boto3.client

    def _counting_client(*args: object, **kwargs: object) -> object:
        nonlocal calls
        calls += 1
        return real_boto_client(*args, **kwargs)

    monkeypatch.setattr(pms.boto3, "client", _counting_client)

    try:
        pms.presign_portal_video("PTL-01")
        pms.presign_portal_video("PTL-02")
        assert calls == 1

        monkeypatch.setattr(settings, "cf_r2_secret_access_key", SecretStr("SECRET_CACHE_KEY_ROTATED"))
        pms.presign_portal_video("PTL-01")
        assert calls == 2
    finally:
        pms._get_cached_r2_client.cache_clear()


def test_ptl_15_distinguishes_onshore_epo_and_offshore_erp() -> None:
    guides = {g["video_id"]: g for g in pms.list_portal_video_guides()}
    summary = guides["PTL-15"]["summary"]
    assert "onshore Exit Permit Only (EPO, filed in Indonesia)" in summary
    assert "offshore stay-permit termination (ERP Tidak Kembali / TSP, filed from abroad)" in summary
