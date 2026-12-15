"""POST /api/pricing/scenario is retired: it answers 410 Gone and computes nothing.

The route summed figures read from texts, not the official price list. It stays mounted so
old callers fail closed with a clear migration signal (same shape as the retired
ElevenLabs webhook in ``routers/voice.py``).
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import backend.app.routers.dynamic_pricing as dynamic_pricing_module
from backend.app.auth.public_endpoints import is_public_path
from backend.app.dependencies import get_current_user

GONE = {"detail": "Scenario pricing retired; use GET /api/pricing/service for official prices."}


@pytest.fixture
def app() -> FastAPI:
    application = FastAPI()
    application.include_router(dynamic_pricing_module.router)
    application.include_router(dynamic_pricing_module.scenario_router)
    application.dependency_overrides[get_current_user] = lambda: {"id": "1", "role": "staff"}
    return application


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


def _must_not_be_called(monkeypatch: pytest.MonkeyPatch) -> None:
    import backend.services.pricing.dynamic_pricing_service as service_module

    def boom(*args: object, **kwargs: object) -> None:
        raise AssertionError("the retired scenario route reached DynamicPricingService")

    monkeypatch.setattr(service_module, "DynamicPricingService", boom)


def test_authenticated_post_answers_410_with_the_migration_body(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _must_not_be_called(monkeypatch)
    response = client.post(
        "/api/pricing/scenario", json={"scenario": "PT PMA restaurant", "user_level": 3}
    )
    assert response.status_code == 410
    assert response.json() == GONE


def test_the_410_path_never_reads_app_state_or_the_service(
    app: FastAPI, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _must_not_be_called(monkeypatch)
    app.state.search_service = object()
    app.state.cross_oracle_synthesis_service = object()
    response = client.post("/api/pricing/scenario", json={"scenario": "x"})
    assert response.status_code == 410


def test_a_post_without_a_body_is_410_not_422(client: TestClient) -> None:
    assert client.post("/api/pricing/scenario").status_code == 410


def test_the_official_lookup_next_to_it_is_untouched(client: TestClient) -> None:
    response = client.get("/api/pricing/service", params={"key": "No Such Service 12345"})
    assert response.status_code == 404


def test_the_retired_route_is_not_public_so_the_auth_middleware_still_guards_it() -> None:
    # The route has no per-route auth dependency, like the retired voice route; the global
    # middleware answers 401 to anonymous callers because the path is not in the public list.
    assert not is_public_path("/api/pricing/scenario", "POST")
    assert is_public_path("/api/pricing/service", "GET")
