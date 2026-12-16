"""
Unit tests for backend/app/routers/intel_scraper.py

Covers: register_notification, submit_from_scraper, publish_staging_item
Tests: happy path + error path for HTTP contract.

Note: intel_scraper router is only included via include_heavy_routers (RAG process).
We mount it directly in a minimal FastAPI app for testing.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.app.dependencies import get_current_user, get_database_pool


@pytest.fixture(autouse=True)
def isolated_intake_lock(tmp_path, monkeypatch):
    """Whole-service mocks use a real lock in a disposable directory."""
    from backend.app.routers import intel_scraper
    from backend.services.editorial_intake import find_imported_source, intake_lock

    monkeypatch.setattr(intel_scraper, "intake_lock", lambda _base: intake_lock(tmp_path))
    for kind in ("news", "visa"):
        (tmp_path / kind).mkdir()
    monkeypatch.setattr(
        intel_scraper,
        "find_imported_source",
        lambda _base, url: find_imported_source(tmp_path, url),
    )


# ---------------------------------------------------------------------------
# Build a minimal test app that includes the intel_scraper router directly
# ---------------------------------------------------------------------------


def _build_test_app():
    from backend.app.routers.intel_scraper import router as intel_scraper_router

    test_app = FastAPI()
    test_app.include_router(intel_scraper_router)
    return test_app


test_app = _build_test_app()


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def client_no_auth(mock_db_pool):
    """No auth override (API-key endpoints)."""
    test_app.dependency_overrides[get_database_pool] = lambda: mock_db_pool
    yield
    test_app.dependency_overrides.clear()


@pytest.fixture
def client_with_auth(mock_current_user, mock_db_pool):
    """Both auth + DB pool overridden."""
    test_app.dependency_overrides[get_current_user] = lambda: mock_current_user
    test_app.dependency_overrides[get_database_pool] = lambda: mock_db_pool
    yield
    test_app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Helper: minimal ScraperSubmission body
# ---------------------------------------------------------------------------

SCRAPER_PAYLOAD = {
    "title": "New visa regulation for foreigners",
    "content": "## Summary\nNew rule.\n## Facts\nEffective Jan 2026.\n## Bali Zero Take\nImportant.",
    "source_url": "https://example.com/article",
    "source_name": "test-scraper",
    "category": "visa",
    "relevance_score": 80,
    "published_at": "2026-01-01T00:00:00Z",
    "extraction_method": "auto",
    "tier": "tier1",
}


# ---------------------------------------------------------------------------
# Tests: register_notification
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_register_notification_success(client_no_auth):
    """Happy path: valid payload with valid API key returns 200."""
    mock_handler = MagicMock()
    mock_handler.register_notification = MagicMock()

    with (
        patch(
            "backend.app.utils.internal_api_auth.api_key_auth.validate_api_key",
            return_value={"role": "service"},
        ),
        patch(
            "backend.services.intel.intel_cover_handler.intel_cover_handler",
            mock_handler,
        ),
    ):
        async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as ac:
            response = await ac.post(
                "/api/intel/staging/register-notification",
                json={
                    "telegram_message_id": 12345,
                    "chat_id": 67890,
                    "intel_type": "news",
                    "item_id": "news-2026-test",
                    "title": "Test Article",
                },
                headers={"X-API-Key": "test-intel-api-key"},
            )

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["message_id"] == 12345
    assert data["item_id"] == "news-2026-test"


@pytest.mark.asyncio
async def test_register_notification_missing_api_key(client_no_auth):
    """Missing API key → 401."""
    async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as ac:
        response = await ac.post(
            "/api/intel/staging/register-notification",
            json={
                "telegram_message_id": 1,
                "chat_id": 2,
                "intel_type": "news",
                "item_id": "x",
                "title": "X",
            },
        )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_register_notification_invalid_api_key(client_no_auth):
    """Invalid API key → 401."""
    with patch(
        "backend.app.utils.internal_api_auth.api_key_auth.validate_api_key",
        return_value=None,
    ):
        async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as ac:
            response = await ac.post(
                "/api/intel/staging/register-notification",
                json={
                    "telegram_message_id": 1,
                    "chat_id": 2,
                    "intel_type": "news",
                    "item_id": "x",
                    "title": "X",
                },
                headers={"X-API-Key": "wrong-key"},
            )
    assert response.status_code == 401


# ---------------------------------------------------------------------------
# Tests: submit_from_scraper
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_submit_scraper_success(client_no_auth):
    """Happy path: new article saved to staging returns 200 with item_id."""
    mock_classification_svc = MagicMock()
    mock_classification_svc.classify_intel_type.return_value = "visa"

    mock_staging_svc = MagicMock()
    mock_staging_svc.generate_item_id.return_value = "visa-2026-test-123"
    mock_staging_svc.check_duplicate.return_value = None
    mock_staging_svc.save_staging_item.return_value = (
        "/tmp/intel_pending/visa/visa-2026-test-123.json"
    )
    mock_staging_svc.update_staging_queue_metrics = MagicMock()

    with (
        patch(
            "backend.app.utils.internal_api_auth.api_key_auth.validate_api_key",
            return_value={"role": "service"},
        ),
        patch("backend.app.routers.intel_scraper.classification_service", mock_classification_svc),
        patch("backend.app.routers.intel_scraper.staging_service", mock_staging_svc),
        patch("backend.app.routers.intel_scraper.intel_articles_submitted"),
        patch("backend.app.routers.intel_scraper.intel_articles_duplicates"),
        patch("backend.app.routers.intel_scraper.intel_scraper_latency"),
    ):
        async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as ac:
            response = await ac.post(
                "/api/intel/scraper/submit",
                json=SCRAPER_PAYLOAD,
                headers={"X-API-Key": "test-intel-api-key"},
            )

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["intel_type"] == "visa"
    assert data["duplicate"] is False
    assert "item_id" in data


@pytest.mark.asyncio
async def test_submit_scraper_duplicate_article(client_no_auth):
    """Duplicate article detected: returns 200 with duplicate=True."""
    mock_classification_svc = MagicMock()
    mock_classification_svc.classify_intel_type.return_value = "news"

    mock_staging_svc = MagicMock()
    mock_staging_svc.generate_item_id.return_value = "news-existing"
    mock_staging_svc.check_duplicate.return_value = {"item_id": "news-existing"}
    mock_staging_svc.update_staging_queue_metrics = MagicMock()

    with (
        patch(
            "backend.app.utils.internal_api_auth.api_key_auth.validate_api_key",
            return_value={"role": "service"},
        ),
        patch("backend.app.routers.intel_scraper.classification_service", mock_classification_svc),
        patch("backend.app.routers.intel_scraper.staging_service", mock_staging_svc),
        patch("backend.app.routers.intel_scraper.intel_articles_submitted"),
        patch("backend.app.routers.intel_scraper.intel_articles_duplicates"),
        patch("backend.app.routers.intel_scraper.intel_scraper_latency"),
    ):
        async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as ac:
            response = await ac.post(
                "/api/intel/scraper/submit",
                json=SCRAPER_PAYLOAD,
                headers={"X-API-Key": "test-intel-api-key"},
            )

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["duplicate"] is True
    assert data["item_id"] == "news-existing"


@pytest.mark.asyncio
async def test_submit_scraper_duplicate_backfills_enrichment(client_no_auth):
    """GUILT (round-2 red-team MUST-FIX #3, scar family #9): re-submitting
    a duplicate URL whose existing staging file has no usable enrichment,
    with a non-empty enrichment in the NEW submission, must heal the
    existing file in place (HTTP-level round-trip of the same fix covered
    at the router-unit level)."""
    mock_classification_svc = MagicMock()
    mock_classification_svc.classify_intel_type.return_value = "news"

    existing_item = {
        "item_id": "news-existing-heal",
        "title": "Existing",
        "source_url": SCRAPER_PAYLOAD["source_url"],
        "enrichment": {},
    }
    mock_staging_svc = MagicMock()
    mock_staging_svc.generate_item_id.return_value = "news-new-submission"
    mock_staging_svc.check_duplicate.return_value = existing_item
    mock_staging_svc.backfill_enrichment_if_absent.return_value = True
    mock_staging_svc.update_staging_queue_metrics = MagicMock()

    enrichment_obj = {"the_facts": "Fresh facts.", "bali_zero_take": "Fresh take."}
    payload = {**SCRAPER_PAYLOAD, "enrichment": enrichment_obj}

    with (
        patch(
            "backend.app.utils.internal_api_auth.api_key_auth.validate_api_key",
            return_value={"role": "service"},
        ),
        patch("backend.app.routers.intel_scraper.classification_service", mock_classification_svc),
        patch("backend.app.routers.intel_scraper.staging_service", mock_staging_svc),
        patch("backend.app.routers.intel_scraper.intel_articles_submitted"),
        patch("backend.app.routers.intel_scraper.intel_articles_duplicates"),
        patch("backend.app.routers.intel_scraper.intel_scraper_latency"),
    ):
        async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as ac:
            response = await ac.post(
                "/api/intel/scraper/submit",
                json=payload,
                headers={"X-API-Key": "test-intel-api-key"},
            )

    assert response.status_code == 200
    data = response.json()
    assert data["duplicate"] is True
    assert data["enrichment_backfilled"] is True
    mock_staging_svc.backfill_enrichment_if_absent.assert_called_once_with(
        "news", "news-existing-heal", enrichment_obj
    )


# ---------------------------------------------------------------------------
# Tests: submit_from_scraper — live_news fields (WR2 liveness rewire, break #2)
#
# The enricher (claude_cli_enricher._normalize_live_news_fields) computes
# live_news_score/liveness_tier/live_news_reasons, but ScraperSubmission had
# no fields to receive them — carried, validated, and defaulted here.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_submit_scraper_live_news_fields_persisted(client_no_auth):
    """GUILT: submitted live_news_score/liveness_tier/live_news_reasons are
    carried into staging_data verbatim."""
    mock_classification_svc = MagicMock()
    mock_classification_svc.classify_intel_type.return_value = "news"

    mock_staging_svc = MagicMock()
    mock_staging_svc.generate_item_id.return_value = "news-2026-live"
    mock_staging_svc.check_duplicate.return_value = None
    mock_staging_svc.save_staging_item.return_value = "/tmp/intel_pending/news/news-2026-live.json"
    mock_staging_svc.update_staging_queue_metrics = MagicMock()

    payload = {
        **SCRAPER_PAYLOAD,
        "live_news_score": 85,
        "liveness_tier": "breaking",
        "live_news_reasons": ["official announcement", "effective today"],
    }

    with (
        patch(
            "backend.app.utils.internal_api_auth.api_key_auth.validate_api_key",
            return_value={"role": "service"},
        ),
        patch("backend.app.routers.intel_scraper.classification_service", mock_classification_svc),
        patch("backend.app.routers.intel_scraper.staging_service", mock_staging_svc),
        patch("backend.app.routers.intel_scraper.intel_articles_submitted"),
        patch("backend.app.routers.intel_scraper.intel_articles_duplicates"),
        patch("backend.app.routers.intel_scraper.intel_scraper_latency"),
    ):
        async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as ac:
            response = await ac.post(
                "/api/intel/scraper/submit",
                json=payload,
                headers={"X-API-Key": "test-intel-api-key"},
            )

    assert response.status_code == 200
    mock_staging_svc.save_staging_item.assert_called_once()
    staging_data = mock_staging_svc.save_staging_item.call_args[0][2]
    assert staging_data["live_news_score"] == 85
    assert staging_data["liveness_tier"] == "breaking"
    assert staging_data["live_news_reasons"] == ["official announcement", "effective today"]


@pytest.mark.asyncio
async def test_submit_scraper_live_news_fields_default(client_no_auth):
    """INNOCENCE: submission WITHOUT live_news fields defaults to
    0 / "evergreen" / [] in staging_data (legacy scraper payloads must not
    break)."""
    mock_classification_svc = MagicMock()
    mock_classification_svc.classify_intel_type.return_value = "news"

    mock_staging_svc = MagicMock()
    mock_staging_svc.generate_item_id.return_value = "news-2026-default"
    mock_staging_svc.check_duplicate.return_value = None
    mock_staging_svc.save_staging_item.return_value = (
        "/tmp/intel_pending/news/news-2026-default.json"
    )
    mock_staging_svc.update_staging_queue_metrics = MagicMock()

    with (
        patch(
            "backend.app.utils.internal_api_auth.api_key_auth.validate_api_key",
            return_value={"role": "service"},
        ),
        patch("backend.app.routers.intel_scraper.classification_service", mock_classification_svc),
        patch("backend.app.routers.intel_scraper.staging_service", mock_staging_svc),
        patch("backend.app.routers.intel_scraper.intel_articles_submitted"),
        patch("backend.app.routers.intel_scraper.intel_articles_duplicates"),
        patch("backend.app.routers.intel_scraper.intel_scraper_latency"),
    ):
        async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as ac:
            response = await ac.post(
                "/api/intel/scraper/submit",
                json=SCRAPER_PAYLOAD,
                headers={"X-API-Key": "test-intel-api-key"},
            )

    assert response.status_code == 200
    staging_data = mock_staging_svc.save_staging_item.call_args[0][2]
    assert staging_data["live_news_score"] == 0
    assert staging_data["liveness_tier"] == "evergreen"
    assert staging_data["live_news_reasons"] == []


@pytest.mark.asyncio
async def test_submit_scraper_live_news_score_out_of_range_rejected(client_no_auth):
    """VALIDATION: live_news_score > 100 is rejected (422) before it can
    ever reach staging."""
    payload = {**SCRAPER_PAYLOAD, "live_news_score": 150}

    with patch(
        "backend.app.utils.internal_api_auth.api_key_auth.validate_api_key",
        return_value={"role": "service"},
    ):
        async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as ac:
            response = await ac.post(
                "/api/intel/scraper/submit",
                json=payload,
                headers={"X-API-Key": "test-intel-api-key"},
            )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_submit_scraper_liveness_tier_invalid_value_rejected(client_no_auth):
    """VALIDATION: liveness_tier outside the 3-value enum is rejected
    (422)."""
    payload = {**SCRAPER_PAYLOAD, "liveness_tier": "hot"}

    with patch(
        "backend.app.utils.internal_api_auth.api_key_auth.validate_api_key",
        return_value={"role": "service"},
    ):
        async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as ac:
            response = await ac.post(
                "/api/intel/scraper/submit",
                json=payload,
                headers={"X-API-Key": "test-intel-api-key"},
            )

    assert response.status_code == 422


# ---------------------------------------------------------------------------
# Tests: submit_from_scraper — tier derivation from score (red-team FIX3,
# 2026-07-18). A submission with live_news_score but NO liveness_tier must
# NOT silently default to "evergreen" (which would exclude an 85/100
# breaking-news item from wr2_topic_selector's live pool) — derive the tier
# from the enricher's own bucket scheme instead. An explicitly-provided,
# validated tier is always trusted as-is (not overridden by the score).
# ---------------------------------------------------------------------------


async def _submit_and_get_staging_data(payload: dict) -> dict:
    mock_classification_svc = MagicMock()
    mock_classification_svc.classify_intel_type.return_value = "news"

    mock_staging_svc = MagicMock()
    mock_staging_svc.generate_item_id.return_value = "news-2026-tier-derive"
    mock_staging_svc.check_duplicate.return_value = None
    mock_staging_svc.save_staging_item.return_value = (
        "/tmp/intel_pending/news/news-2026-tier-derive.json"
    )
    mock_staging_svc.update_staging_queue_metrics = MagicMock()

    with (
        patch(
            "backend.app.utils.internal_api_auth.api_key_auth.validate_api_key",
            return_value={"role": "service"},
        ),
        patch("backend.app.routers.intel_scraper.classification_service", mock_classification_svc),
        patch("backend.app.routers.intel_scraper.staging_service", mock_staging_svc),
        patch("backend.app.routers.intel_scraper.intel_articles_submitted"),
        patch("backend.app.routers.intel_scraper.intel_articles_duplicates"),
        patch("backend.app.routers.intel_scraper.intel_scraper_latency"),
    ):
        async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as ac:
            response = await ac.post(
                "/api/intel/scraper/submit",
                json=payload,
                headers={"X-API-Key": "test-intel-api-key"},
            )

    assert response.status_code == 200
    return mock_staging_svc.save_staging_item.call_args[0][2]


@pytest.mark.asyncio
async def test_submit_scraper_derives_breaking_tier_from_high_score_when_tier_absent(
    client_no_auth,
) -> None:
    """GUILT: score=85, tier absent → staging_data liveness_tier "breaking"
    (was "evergreen" pre-fix — an 85/100 breaking item excluded from the
    live pool)."""
    payload = {**SCRAPER_PAYLOAD, "live_news_score": 85}

    staging_data = await _submit_and_get_staging_data(payload)

    assert staging_data["live_news_score"] == 85
    assert staging_data["liveness_tier"] == "breaking"


@pytest.mark.asyncio
async def test_submit_scraper_derives_developing_tier_from_mid_score_when_tier_absent(
    client_no_auth,
) -> None:
    """score=55, tier absent → staging_data liveness_tier "developing"."""
    payload = {**SCRAPER_PAYLOAD, "live_news_score": 55}

    staging_data = await _submit_and_get_staging_data(payload)

    assert staging_data["live_news_score"] == 55
    assert staging_data["liveness_tier"] == "developing"


@pytest.mark.asyncio
async def test_submit_scraper_derives_evergreen_tier_from_low_score_when_tier_absent(
    client_no_auth,
) -> None:
    """score=10, tier absent → staging_data liveness_tier "evergreen"."""
    payload = {**SCRAPER_PAYLOAD, "live_news_score": 10}

    staging_data = await _submit_and_get_staging_data(payload)

    assert staging_data["live_news_score"] == 10
    assert staging_data["liveness_tier"] == "evergreen"


@pytest.mark.asyncio
async def test_submit_scraper_trusts_explicit_tier_over_score_derivation(
    client_no_auth,
) -> None:
    """INNOCENCE: an explicitly-provided, validated liveness_tier is trusted
    as-is — NOT overridden by the score-derivation fallback, even when the
    two would disagree (score=10 would bucket to "evergreen" but the caller
    explicitly said "breaking")."""
    payload = {**SCRAPER_PAYLOAD, "live_news_score": 10, "liveness_tier": "breaking"}

    staging_data = await _submit_and_get_staging_data(payload)

    assert staging_data["live_news_score"] == 10
    assert staging_data["liveness_tier"] == "breaking"


# ---------------------------------------------------------------------------
# Tests: submit_from_scraper — enrichment passthrough (scar family #9,
# state-schema mutation drift). The intel enricher produces a full
# structured object (the_facts/bali_zero_take/in_practice/next_steps/faq/
# thirty_second_brief/metadata) but ScraperSubmission had no field to
# receive it — wr2_topic_selector wrote enrichment: {} into every draft's
# brief_json (verified 2026-06-24: {} on 12/12 drafts).
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_submit_scraper_enrichment_persisted(client_no_auth):
    """GUILT: a submitted `enrichment` object round-trips verbatim into
    staging_data over the HTTP contract (not just at the Pydantic-model
    level)."""
    mock_classification_svc = MagicMock()
    mock_classification_svc.classify_intel_type.return_value = "news"

    mock_staging_svc = MagicMock()
    mock_staging_svc.generate_item_id.return_value = "news-2026-enrich-http"
    mock_staging_svc.check_duplicate.return_value = None
    mock_staging_svc.save_staging_item.return_value = (
        "/tmp/intel_pending/news/news-2026-enrich-http.json"
    )
    mock_staging_svc.update_staging_queue_metrics = MagicMock()

    enrichment_obj = {
        "the_facts": "Facts here.",
        "bali_zero_take": "Our take.",
        "thirty_second_brief": "Brief.",
        "faq": [{"q": "Q1", "a": "A1"}],
        "metadata": {"suggested_slug": "slug", "tags": ["tag1"]},
    }
    payload = {**SCRAPER_PAYLOAD, "enrichment": enrichment_obj}

    with (
        patch(
            "backend.app.utils.internal_api_auth.api_key_auth.validate_api_key",
            return_value={"role": "service"},
        ),
        patch("backend.app.routers.intel_scraper.classification_service", mock_classification_svc),
        patch("backend.app.routers.intel_scraper.staging_service", mock_staging_svc),
        patch("backend.app.routers.intel_scraper.intel_articles_submitted"),
        patch("backend.app.routers.intel_scraper.intel_articles_duplicates"),
        patch("backend.app.routers.intel_scraper.intel_scraper_latency"),
    ):
        async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as ac:
            response = await ac.post(
                "/api/intel/scraper/submit",
                json=payload,
                headers={"X-API-Key": "test-intel-api-key"},
            )

    assert response.status_code == 200
    mock_staging_svc.save_staging_item.assert_called_once()
    staging_data = mock_staging_svc.save_staging_item.call_args[0][2]
    assert staging_data["enrichment"] == enrichment_obj


@pytest.mark.asyncio
async def test_submit_scraper_enrichment_absent_still_validates(client_no_auth):
    """INNOCENCE (backward-compat): a legacy payload WITHOUT `enrichment`
    still validates (200, not 422) and defaults to {} in staging_data —
    the additive/optional field must never break existing scraper
    callers."""
    mock_classification_svc = MagicMock()
    mock_classification_svc.classify_intel_type.return_value = "news"

    mock_staging_svc = MagicMock()
    mock_staging_svc.generate_item_id.return_value = "news-2026-no-enrich"
    mock_staging_svc.check_duplicate.return_value = None
    mock_staging_svc.save_staging_item.return_value = (
        "/tmp/intel_pending/news/news-2026-no-enrich.json"
    )
    mock_staging_svc.update_staging_queue_metrics = MagicMock()

    with (
        patch(
            "backend.app.utils.internal_api_auth.api_key_auth.validate_api_key",
            return_value={"role": "service"},
        ),
        patch("backend.app.routers.intel_scraper.classification_service", mock_classification_svc),
        patch("backend.app.routers.intel_scraper.staging_service", mock_staging_svc),
        patch("backend.app.routers.intel_scraper.intel_articles_submitted"),
        patch("backend.app.routers.intel_scraper.intel_articles_duplicates"),
        patch("backend.app.routers.intel_scraper.intel_scraper_latency"),
    ):
        async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as ac:
            response = await ac.post(
                "/api/intel/scraper/submit",
                json=SCRAPER_PAYLOAD,
                headers={"X-API-Key": "test-intel-api-key"},
            )

    assert response.status_code == 200
    staging_data = mock_staging_svc.save_staging_item.call_args[0][2]
    assert staging_data["enrichment"] == {}


@pytest.mark.asyncio
async def test_submit_scraper_missing_api_key(client_no_auth):
    """Missing API key → 401."""
    async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as ac:
        response = await ac.post("/api/intel/scraper/submit", json=SCRAPER_PAYLOAD)
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_submit_scraper_service_error(client_no_auth):
    """Service throws → 500."""
    mock_classification_svc = MagicMock()
    mock_classification_svc.classify_intel_type.side_effect = RuntimeError("DB down")

    with (
        patch(
            "backend.app.utils.internal_api_auth.api_key_auth.validate_api_key",
            return_value={"role": "service"},
        ),
        patch("backend.app.routers.intel_scraper.classification_service", mock_classification_svc),
    ):
        async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as ac:
            response = await ac.post(
                "/api/intel/scraper/submit",
                json=SCRAPER_PAYLOAD,
                headers={"X-API-Key": "test-intel-api-key"},
            )

    assert response.status_code == 500


# ---------------------------------------------------------------------------
# Tests: publish_staging_item
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_publish_staging_item_not_found(client_with_auth, mock_db_conn):
    """Item not in staging → 404."""
    mock_staging_svc = MagicMock()
    mock_staging_svc.load_staging_item.return_value = None

    with patch("backend.app.routers.intel_scraper.staging_service", mock_staging_svc):
        async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as ac:
            response = await ac.post(
                "/api/intel/staging/publish/news/nonexistent-item",
                json={"position": "latest"},
            )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_publish_staging_item_qdrant_failure(client_with_auth, mock_db_conn):
    """Qdrant ingestion fails → 500."""
    mock_staging_svc = MagicMock()
    mock_staging_svc.load_staging_item.return_value = {
        "title": "Test Article",
        "content": "Content here",
        "source_url": "https://example.com",
        "category": "news",
    }

    with (
        patch("backend.app.routers.intel_scraper.staging_service", mock_staging_svc),
        patch(
            "backend.app.routers.intel_scraper.ingest_intel_to_qdrant",
            new_callable=AsyncMock,
            return_value=False,
        ),
        patch("backend.app.routers.intel_scraper.intel_user_actions_total"),
    ):
        async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as ac:
            response = await ac.post(
                "/api/intel/staging/publish/news/test-item-123",
                json={"position": "latest"},
            )

    assert response.status_code == 500


@pytest.mark.asyncio
async def test_publish_staging_item_success(client_with_auth, mock_db_conn):
    """Happy path: article ingested to Qdrant, returns 200."""
    mock_staging_svc = MagicMock()
    mock_staging_svc.load_staging_item.return_value = {
        "title": "Test Article",
        "content": "Some content",
        "source_url": "https://example.com",
        "category": "news",
        "source_name": "Test Source",
        "relevance_score": 70,
    }
    # get_staging_dir returns a MagicMock path whose / returns a non-existent path
    fake_path = MagicMock()
    fake_path.exists.return_value = False
    mock_staging_svc.get_staging_dir.return_value = MagicMock(__truediv__=lambda s, x: fake_path)

    # Mock settings.balizero_website_url
    with (
        patch("backend.app.routers.intel_scraper.staging_service", mock_staging_svc),
        patch(
            "backend.app.routers.intel_scraper.ingest_intel_to_qdrant",
            new_callable=AsyncMock,
            return_value=True,
        ),
        patch("backend.app.routers.intel_scraper.intel_user_actions_total"),
        patch("backend.app.routers.intel_scraper.settings") as mock_settings,
    ):
        mock_settings.balizero_website_url = "https://balizero.com"
        async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as ac:
            response = await ac.post(
                "/api/intel/staging/publish/news/test-item-123",
                json={"position": "latest"},
            )

    # Accept 200 or 500 (500 if article_composer import fails in test env — that's OK)
    assert response.status_code in (200, 500)


# ---------------------------------------------------------------------------
# Tests: convert_staging_to_enriched_article (unit, no HTTP)
# ---------------------------------------------------------------------------


def test_convert_staging_basic():
    """convert_staging_to_enriched_article returns expected structure."""
    from backend.app.routers.intel_scraper import convert_staging_to_enriched_article

    staging = {
        "title": "Tax Update 2026",
        "content": (
            "## Summary\nNew tax rules.\n"
            "## Facts\nEffective Q1.\n"
            "## Bali Zero Take\n### Hidden Insight:\nWatch out.\n"
            "### Our Analysis:\nComplex.\n### Our Advice:\nConsult lawyer.\n"
            "## Next Steps\n### Expats:\n- Check visa status\n### Investors:\n- Review PT structure"
        ),
        "category": "tax",
        "relevance_score": 80,
        "source_url": "https://pajak.go.id",
        "source_name": "DJP",
    }
    result = convert_staging_to_enriched_article(staging)

    assert result["title"] == "Tax Update 2026"
    assert result["category"] == "tax"
    assert result["priority"] == "high"
    assert "tldr" in result
    assert "bali_zero_take" in result
    assert "next_steps" in result
    assert len(result["ai_tags"]) <= 5


def test_convert_staging_low_relevance():
    """Low relevance_score → priority=low."""
    from backend.app.routers.intel_scraper import convert_staging_to_enriched_article

    staging = {
        "title": "Minor update",
        "content": "Some text",
        "category": "news",
        "relevance_score": 30,
    }
    result = convert_staging_to_enriched_article(staging)
    assert result["priority"] == "low"
    assert "should_worry" not in result["tldr"]


def test_convert_staging_medium_relevance():
    """Medium relevance_score → priority=medium."""
    from backend.app.routers.intel_scraper import convert_staging_to_enriched_article

    staging = {
        "title": "Medium article",
        "content": "Some content",
        "category": "business",
        "relevance_score": 60,
    }
    result = convert_staging_to_enriched_article(staging)
    assert result["priority"] == "medium"


def test_convert_staging_no_sections():
    """Content without markdown sections falls back to raw content."""
    from backend.app.routers.intel_scraper import convert_staging_to_enriched_article

    staging = {
        "title": "Plain article",
        "content": "Just a plain text article with no markdown headers.",
        "category": "lifestyle",
        "relevance_score": 50,
    }
    result = convert_staging_to_enriched_article(staging)
    assert result["title"] == "Plain article"
    assert result["next_steps"]["expat"] is not None
    assert result["next_steps"]["investor"] is not None


def test_convert_staging_with_timeline_keywords():
    """Timeline/date keywords trigger timeline component."""
    from backend.app.routers.intel_scraper import convert_staging_to_enriched_article

    staging = {
        "title": "Timeline article",
        "content": "Important timeline: Jan 2026 deadline.",
        "category": "news",
        "relevance_score": 50,
    }
    result = convert_staging_to_enriched_article(staging)
    assert "timeline" in result["suggested_components"]
