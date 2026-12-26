"""HTTP/authentication checks for the bounded public editorial import."""

import json
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.routers import intel, intel_scraper
from backend.app.services.api_key_auth import APIKeyAuth
from backend.app.utils import internal_api_auth
from backend.middleware.hybrid_auth import HybridAuthMiddleware
from backend.services.editorial_intake import intake_lock
from backend.services.intel.intel_staging_service import IntelStagingService

HEADERS = {"X-Workspace-Marketing-Key": "test-workspace-import-key"}


@pytest.fixture
def intake(tmp_path, monkeypatch):
    service = IntelStagingService.__new__(IntelStagingService)
    service.base_staging_dir = tmp_path
    service.news_staging_dir = tmp_path / "news"
    service.visa_staging_dir = tmp_path / "visa"
    service.news_staging_dir.mkdir()
    service.visa_staging_dir.mkdir()
    monkeypatch.setattr(intel, "staging_service", service)
    monkeypatch.setattr(intel_scraper, "staging_service", service)
    monkeypatch.setattr(
        intel.settings, "workspace_marketing_api_key", HEADERS["X-Workspace-Marketing-Key"]
    )
    monkeypatch.setattr(intel_scraper, "invalidate_cache", AsyncMock())
    # Both middleware and scraper dependency must authenticate the same synthetic
    # test credential. Keep the real validators instead of bypassing either gate.
    monkeypatch.setattr(intel.settings, "api_keys", "test-scraper-key")
    monkeypatch.setattr(intel.settings, "api_key_roles", "test-scraper-key:user")
    monkeypatch.setattr(internal_api_auth, "api_key_auth", APIKeyAuth())
    app = FastAPI()
    app.include_router(intel.router)
    app.include_router(intel_scraper.router)
    app.add_middleware(HybridAuthMiddleware)
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, service


def payload(**changes):
    return {
        "confirmation": "DAMAR_CONFIRMED",
        "request_key": "test-import-0001",
        "title": "Public source report",
        "content": "Public reporting prepared for editorial review. " * 10,
        "category": "business",
        "seo_title": "Public source report",
        "seo_description": "A public report for editorial review before publication.",
        "slug": "public-source-report",
        "cover_image_alt": "Public report illustration",
        "source_url": "https://example.org/public-report",
        "source_name": "Synthetic public source",
        "published_at": "2026-12-16",
        **changes,
    }


@pytest.mark.parametrize(
    "headers", [{}, {"X-Workspace-Marketing-Key": "wrong-key"}, {"X-API-Key": "test-scraper-key"}]
)
def test_import_requires_its_own_scoped_key(intake, headers):
    client, service = intake
    assert (
        client.post(
            "/api/workspace-marketing/news/import", json=payload(), headers=headers
        ).status_code
        == 401
    )
    assert not list(service.news_staging_dir.glob("*.json"))


def test_unconfigured_key_fails_closed(intake, monkeypatch):
    client, service = intake
    monkeypatch.setattr(intel.settings, "workspace_marketing_api_key", "")
    assert (
        client.post(
            "/api/workspace-marketing/news/import", json=payload(), headers=HEADERS
        ).status_code
        == 401
    )
    assert not list(service.news_staging_dir.glob("*.json"))


@pytest.mark.parametrize(
    "changes",
    [
        {"confirmation": "YES"},
        {"request_key": "../escape"},
        {"content": "x" * 12001},
        {"status": "published"},
        {"cover_image_base64": "not-allowed"},
        {"category": "crm"},
        {"slug": "../escape"},
        {"source_url": "https://127.0.0.1/private"},
    ],
)
def test_rejects_nonpublic_or_oversized_fields(intake, changes):
    client, service = intake
    assert (
        client.post(
            "/api/workspace-marketing/news/import", json=payload(**changes), headers=HEADERS
        ).status_code
        == 422
    )
    assert not list(service.news_staging_dir.glob("*.json"))


def test_import_retry_uses_real_staging_writer_and_preserves_copy(intake):
    client, service = intake
    first = client.post("/api/workspace-marketing/news/import", json=payload(), headers=HEADERS)
    assert first.status_code == 200
    result = first.json()
    item = service.load_staging_item("news", result["item_id"])
    assert item["status"] == "pending"
    assert item["content"] == payload()["content"]
    assert item["published_at"] == "2026-12-16"
    assert "confirmation" not in item and "request_key" not in item
    before = json.dumps(item, sort_keys=True)
    retry = client.post("/api/workspace-marketing/news/import", json=payload(), headers=HEADERS)
    assert retry.status_code == 200 and retry.json()["duplicate"] is True
    assert retry.json()["item_id"] == result["item_id"]
    assert (
        json.dumps(service.load_staging_item("news", result["item_id"]), sort_keys=True) == before
    )
    conflict = client.post(
        "/api/workspace-marketing/news/import",
        json=payload(title="Changed source title"),
        headers=HEADERS,
    )
    assert conflict.status_code == 409


def test_scraper_and_workspace_import_share_lock(intake):
    client, service = intake
    with intake_lock(service.base_staging_dir):
        response = client.post(
            "/api/workspace-marketing/news/import", json=payload(), headers=HEADERS
        )
        assert response.status_code == 409
        response = client.post(
            "/api/intel/scraper/submit",
            json={
                "title": "Public report",
                "content": "Public report",
                "source_url": "https://example.org/public-report",
                "source_name": "Synthetic",
                "category": "business",
                "relevance_score": 50,
            },
            headers={"X-API-Key": "test-scraper-key"},
        )
        assert response.status_code == 409
    assert not list(service.news_staging_dir.glob("*.json"))


@pytest.mark.parametrize("archived", [False, True])
def test_scraper_reuses_imported_source_even_after_age_or_archive(intake, archived):
    client, service = intake
    first = client.post(
        "/api/workspace-marketing/news/import", json=payload(), headers=HEADERS
    ).json()
    path = service.news_staging_dir / (first["item_id"] + ".json")
    item = json.loads(path.read_text())
    item["detected_at"] = "2020-01-01"
    path.write_text(json.dumps(item))
    if archived:
        archive = path.parent / "archived" / "rejected"
        archive.mkdir(parents=True)
        path = path.rename(archive / path.name)
    before = path.read_bytes()
    result = client.post(
        "/api/intel/scraper/submit",
        json={
            "title": "Scraped title must not overwrite approved copy",
            "content": "Scraped content",
            "source_url": "https://EXAMPLE.ORG/public-report#section",
            "source_name": "Synthetic",
            "category": "business",
            "relevance_score": 50,
            "destination": "editorial_news",
            "enrichment": {"the_facts": "Must not be backfilled"},
        },
        headers={"X-API-Key": "test-scraper-key"},
    )
    assert result.status_code == 200, result.text
    assert result.json()["duplicate"] is True
    assert result.json()["item_id"] == first["item_id"]
    assert result.json()["status"] == ("rejected" if archived else "pending")
    assert path.read_bytes() == before
    assert len(list(service.news_staging_dir.rglob("*.json"))) == 1


def test_upload_releases_lock_and_rechecks_import_that_wins(intake, monkeypatch):
    from backend.services.editorial_intake import import_editorial_draft

    client, service = intake
    imported = {}

    async def upload(submission, item_id):
        # Import obtains the actual lock while simulated network upload is active.
        data = payload()
        key = data.pop("request_key")
        data.pop("confirmation")
        imported.update(import_editorial_draft(service, data, key))
        return {"image_drive_file_id": "unused-upload"}

    monkeypatch.setattr(intel_scraper, "_upload_scraper_cover", upload)
    result = client.post(
        "/api/intel/scraper/submit",
        json={
            "title": "Scraped source",
            "content": "Scraped content",
            "source_url": "https://example.org/public-report",
            "source_name": "Synthetic",
            "category": "business",
            "relevance_score": 50,
            "destination": "editorial_news",
        },
        headers={"X-API-Key": "test-scraper-key"},
    )
    assert result.status_code == 200, result.text
    assert result.json()["duplicate"] is True
    assert result.json()["item_id"] == imported["item_id"]
    assert len(list(service.news_staging_dir.glob("*.json"))) == 1
    assert service.load_staging_item("news", imported["item_id"])["title"] == payload()["title"]
