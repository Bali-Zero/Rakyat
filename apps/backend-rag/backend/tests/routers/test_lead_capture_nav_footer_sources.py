"""POST /api/lead/capture accepts the site-chrome WhatsApp sources (DAI-270).

The masthead CTA (NavWhatsAppCTA) and the footer WhatsApp links
(FooterWhatsAppLink, site Footer) used to be bare wa.me links firing only the
deprecated ``home_whatsapp_cta`` analytics event: no lead row and no
``lead_source``. They now post ``nav_whatsapp`` / ``footer_whatsapp`` through
WhatsAppLeadButton. A value missing from ``PublicLeadSource`` is a 422 that the
button swallows into the bare wa.me fallback, which is the homepage_hero bug
(#2495). This test pins the two values at the route itself.
"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.dependencies import get_database_pool
from backend.app.routers import lead_capture
from backend.app.setup.exception_handlers import register_exception_handlers
from backend.services.lead_capture.source import LeadSource

CHROME_SOURCES = ("nav_whatsapp", "footer_whatsapp")


@pytest.fixture
def repository(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    intent = SimpleNamespace(
        id="li_testintent",
        whatsapp_url="https://wa.me/6289000000000?text=hello",
        expires_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    repo = SimpleNamespace(insert=AsyncMock(return_value=intent))
    monkeypatch.setattr(lead_capture, "LeadIntentRepository", lambda _pool: repo)
    return repo


@pytest.fixture
def client(repository: SimpleNamespace) -> TestClient:
    app = FastAPI()
    app.include_router(lead_capture.router)
    register_exception_handlers(app)
    app.dependency_overrides[get_database_pool] = lambda: object()
    return TestClient(app)


@pytest.mark.parametrize("source", CHROME_SOURCES)
def test_site_chrome_source_is_captured(
    client: TestClient, repository: SimpleNamespace, source: str
) -> None:
    response = client.post(
        "/api/lead/capture",
        json={
            "source": source,
            "context": {"trigger": source.split("_")[0], "page": "/"},
            "whatsapp_context": [{"label": "Source", "value": "Site"}],
        },
    )

    assert response.status_code == 201, response.text
    repository.insert.assert_awaited_once()
    assert repository.insert.await_args.kwargs["source"] is LeadSource(source)


@pytest.mark.parametrize("source", CHROME_SOURCES)
def test_site_chrome_source_has_a_message_name_and_no_result_page(source: str) -> None:
    member = LeadSource(source)
    assert member.human_name
    # No tool result to link back to: the deeplink builder only adds a
    # "Reference:" line when a result_hash is sent, and these CTAs send none.
    assert member.result_url_path == "/"
