"""A failed price search is an outage, never a quote of zero (be-garuda-finance-h14, -h7).

SearchService.search never raises: on a rejected level, a missing embedding or a
Qdrant/httpx error it answers ``{"results": [], "error": ...}``, and the
cross-oracle synthesis marks a failed source ``success: False``. The scenario
price used to read only ``results`` and answer a 200 with Rp 0 totals.
"""

from collections import OrderedDict
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import backend.app.routers.dynamic_pricing as dynamic_pricing_module
from backend.app.dependencies import get_current_user
from backend.services.pricing import PricingDataUnavailable as ExportedUnavailable
from backend.services.pricing.dynamic_pricing_service import (
    NO_PRICE_DATA_ASSUMPTION,
    DynamicPricingService,
    PricingDataUnavailable,
)
from backend.services.search.search_service import SearchService

PRICING = "bali_zero_pricing_hybrid"
SEARCH_ERROR = {"results": [], "error": "Search service temporarily unavailable"}
CHUNK = {"id": "c1", "text": "Contoh notary fee for incorporation: Rp 5.000.000 one time."}


def _synthesis(sources: dict):
    return SimpleNamespace(
        sources=sources,
        timeline=None,
        risks=[],
        confidence=0.5,
        oracles_consulted=[k for k, v in sources.items() if v.get("success")],
        scenario_type="business_setup",
    )


def _failed(name: str) -> dict:
    return {"collection": name, "results": [], "result_count": 0, "success": False}


def _service(sources: dict, search_return: dict) -> DynamicPricingService:
    synthesis = MagicMock()
    synthesis.synthesize = AsyncMock(return_value=_synthesis(sources))
    search = MagicMock()
    search.search = AsyncMock(return_value=search_return)
    return DynamicPricingService(cross_oracle_synthesis_service=synthesis, search_service=search)


def test_exception_is_exported_with_the_pricing_package() -> None:
    assert ExportedUnavailable is PricingDataUnavailable
    assert issubclass(PricingDataUnavailable, RuntimeError)


@pytest.mark.asyncio
async def test_rejected_direct_search_with_nothing_extracted_raises() -> None:
    service = _service({"kbli": _failed("kbli")}, SEARCH_ERROR)
    with pytest.raises(PricingDataUnavailable):
        await service.calculate_pricing("Contoh scenario")


@pytest.mark.asyncio
async def test_search_error_with_no_sources_at_all_raises() -> None:
    service = _service({}, SEARCH_ERROR)
    with pytest.raises(PricingDataUnavailable):
        await service.calculate_pricing("Contoh scenario")


@pytest.mark.asyncio
async def test_genuine_empty_is_a_200_marked_not_a_quote_with_zero_confidence() -> None:
    sources = {"kbli": {"collection": "kbli", "results": [{"text": "no figures"}], "success": True}}
    service = _service(sources, {"results": []})
    result = await service.calculate_pricing("Contoh scenario")

    assert result.cost_items == []
    assert result.total_setup_cost == 0
    assert result.total_recurring_cost == 0
    assert result.confidence == 0.0
    assert result.key_assumptions[0] == NO_PRICE_DATA_ASSUMPTION
    assert result.key_assumptions[1].startswith("Consulted ")


@pytest.mark.asyncio
async def test_pricing_read_by_the_synthesis_with_no_figure_is_not_an_outage() -> None:
    # The synthesis read the pricing collection successfully, so the direct search is
    # skipped: no figure in its texts is a genuine empty, never a 503.
    sources = {
        PRICING: {"collection": PRICING, "results": [{"text": "no figures"}], "success": True}
    }
    service = _service(sources, SEARCH_ERROR)
    result = await service.calculate_pricing("Contoh scenario")

    service.search.search.assert_not_awaited()
    assert result.cost_items == []
    assert result.confidence == 0.0
    assert result.key_assumptions[0] == NO_PRICE_DATA_ASSUMPTION


@pytest.mark.asyncio
async def test_partial_data_with_one_failed_source_is_unchanged() -> None:
    sources = {
        "kbli": _failed("kbli"),
        "legal": {"collection": "legal", "results": [CHUNK], "result_count": 1, "success": True},
    }
    # The direct search also reports an error: items were extracted, so no raise.
    service = _service(sources, SEARCH_ERROR)
    result = await service.calculate_pricing("Contoh scenario")

    assert result.total_setup_cost == 5_000_000
    assert len(result.cost_items) == 1
    assert result.key_assumptions == [
        "Consulted 1 Oracle collections",
        "Based on 1 cost data points",
        "Costs are estimates and subject to change",
        "Exchange rate: 1 USD = 15,000 IDR (if applicable)",
    ]
    assert result.confidence == pytest.approx(0.5 * 0.4 + (1 / 10) * 0.3 + (1 / 6) * 0.3)


@pytest.fixture
def app() -> FastAPI:
    application = FastAPI()
    application.include_router(dynamic_pricing_module.router)
    application.dependency_overrides[get_current_user] = lambda: {"id": "1", "role": "admin"}
    return application


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


def _real_search_with_no_embedding() -> SearchService:
    """The real SearchService.search error path: no embedding raises ValueError inside."""
    svc = object.__new__(SearchService)
    svc.embedder = MagicMock(provider="stub", dimensions=3)
    svc.embedder.generate_query_embedding = AsyncMock(return_value=[])
    svc.query_expander = MagicMock()
    svc.query_expander.expand = AsyncMock(side_effect=lambda q: q)
    svc._embedding_cache = OrderedDict()
    svc._embedding_cache_max = 8
    return svc


def test_router_answers_503_when_the_real_search_path_fails(
    app: FastAPI, client: TestClient
) -> None:
    synthesis = MagicMock()
    synthesis.synthesize = AsyncMock(return_value=_synthesis({"kbli": _failed("kbli")}))
    app.state.cross_oracle_synthesis_service = synthesis
    app.state.search_service = _real_search_with_no_embedding()

    response = client.post("/api/pricing/scenario", json={"scenario": "Contoh", "user_level": 3})

    assert response.status_code == 503
    assert response.json() == {"detail": "Pricing data temporarily unavailable"}


def test_router_answers_503_on_a_stubbed_outage(app: FastAPI, client: TestClient) -> None:
    app.state.cross_oracle_synthesis_service = MagicMock()
    app.state.cross_oracle_synthesis_service.synthesize = AsyncMock(
        return_value=_synthesis({"kbli": _failed("kbli")})
    )
    app.state.search_service = MagicMock()
    app.state.search_service.search = AsyncMock(return_value=SEARCH_ERROR)

    response = client.post("/api/pricing/scenario", json={"scenario": "Contoh", "user_level": 3})

    assert response.status_code == 503
    assert response.json()["detail"] == "Pricing data temporarily unavailable"


@pytest.mark.parametrize("level", [4, 5])
def test_levels_above_what_search_accepts_are_rejected_with_422(
    app: FastAPI, client: TestClient, level: int
) -> None:
    app.state.cross_oracle_synthesis_service = MagicMock()
    app.state.search_service = MagicMock()
    response = client.post(
        "/api/pricing/scenario", json={"scenario": "Contoso", "user_level": level}
    )
    assert response.status_code == 422


@pytest.mark.parametrize("level", [0, 4, 5])
def test_level_bounds_stay_one_to_three(client: TestClient, level: int) -> None:
    response = client.post(
        "/api/pricing/scenario", json={"scenario": "Contoh", "user_level": level}
    )
    assert response.status_code == 422


def test_level_three_still_reaches_the_service_and_answers_200(
    app: FastAPI, client: TestClient
) -> None:
    sources = {
        "legal": {"collection": "legal", "results": [CHUNK], "result_count": 1, "success": True}
    }
    app.state.cross_oracle_synthesis_service = MagicMock()
    app.state.cross_oracle_synthesis_service.synthesize = AsyncMock(
        return_value=_synthesis(sources)
    )
    app.state.search_service = MagicMock()
    app.state.search_service.search = AsyncMock(return_value={"results": []})

    response = client.post("/api/pricing/scenario", json={"scenario": "Contoh", "user_level": 3})

    assert response.status_code == 200
    assert response.json()["total_setup_cost"] == 5_000_000
