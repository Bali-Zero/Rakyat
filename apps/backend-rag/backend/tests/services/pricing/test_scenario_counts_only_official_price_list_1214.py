"""The scenario quote counts only the official price list (defect L-SCEN-VISA).

A visa rule that says "invests at least USD 25,000,000" is a threshold, not a fee. Only the
pricing collection is the price list: a figure read from any other Oracle collection never
enters ``cost_items`` or a total.
"""

import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import backend.app.routers.dynamic_pricing as dynamic_pricing_module
from backend.app.dependencies import get_current_user
from backend.services.pricing import ScenarioNotPriceable as ExportedNotPriceable
from backend.services.pricing.dynamic_pricing_service import (
    DynamicPricingService,
    PricingDataUnavailable,
    ScenarioNotPriceable,
)

PRICING = "bali_zero_pricing_hybrid"
SCENARIO = "KITAS investor and PT PMA setup in Bali"

OFFICIAL = [
    {"id": "p1", "text": "Notary fee for incorporation: Rp 5.000.000 one time."},
    {"id": "p2", "text": "KITAS investor service: Rp 12.500.000 one time."},
]
THRESHOLDS = [
    {"id": "v1", "text": "A foreign investor invests at least USD 25,000,000 (5-year stay) now."},
    {"id": "v2", "text": "Holders who invest at least US$25.000.000 in the company qualify."},
    {"id": "v3", "text": "Minimum placement of US$5.000.000 in government bonds applies."},
]


def _source(name: str, results: list, **extra) -> dict:
    return {
        "collection": name,
        "results": results,
        "result_count": len(results),
        "success": bool(results),
        **extra,
    }


def _synthesis(sources: dict):
    return SimpleNamespace(
        sources=sources,
        timeline=None,
        risks=[],
        confidence=0.5,
        oracles_consulted=[k for k, v in sources.items() if v.get("success")],
        scenario_type="business_setup",
    )


def _service(sources: dict, search_return: dict | None = None) -> DynamicPricingService:
    synthesis = MagicMock()
    synthesis.synthesize = AsyncMock(return_value=_synthesis(sources))
    search = MagicMock()
    search.search = AsyncMock(return_value=search_return or {"results": []})
    return DynamicPricingService(cross_oracle_synthesis_service=synthesis, search_service=search)


def _mixed() -> dict:
    return {
        PRICING: _source(PRICING, OFFICIAL),
        "visa_oracle": _source("visa_oracle", THRESHOLDS),
    }


def test_exception_is_exported_with_the_pricing_package() -> None:
    assert ExportedNotPriceable is ScenarioNotPriceable
    assert not issubclass(ScenarioNotPriceable, PricingDataUnavailable)


@pytest.mark.asyncio
async def test_visa_thresholds_are_not_summed_as_fees() -> None:
    result = await _service(_mixed()).calculate_pricing(SCENARIO)

    assert {c.source_oracle for c in result.cost_items} == {PRICING}
    assert sorted(c.amount for c in result.cost_items) == [5_000_000, 12_500_000]
    assert result.total_setup_cost == 17_500_000
    assert result.total_recurring_cost == 0
    assert sum(result.breakdown_by_category.values()) == 17_500_000
    assert result.key_assumptions[1] == "Based on 2 cost data points"


@pytest.mark.asyncio
async def test_official_figure_read_by_the_direct_search_still_counts() -> None:
    sources = {"visa_oracle": _source("visa_oracle", THRESHOLDS)}
    service = _service(sources, {"results": OFFICIAL})
    result = await service.calculate_pricing(SCENARIO)

    assert result.total_setup_cost == 17_500_000
    assert {c.source_oracle for c in result.cost_items} == {PRICING}


@pytest.mark.asyncio
async def test_only_non_official_items_raise_scenario_not_priceable() -> None:
    sources = {
        PRICING: _source(PRICING, [{"id": "p0", "text": "no figure here"}]),
        "visa_oracle": _source("visa_oracle", THRESHOLDS),
    }
    with pytest.raises(ScenarioNotPriceable):
        await _service(sources).calculate_pricing(SCENARIO)


@pytest.mark.asyncio
async def test_non_official_items_with_the_price_list_unread_stay_an_outage() -> None:
    sources = {"visa_oracle": _source("visa_oracle", THRESHOLDS)}
    service = _service(sources, {"results": [], "error": "Search service temporarily unavailable"})
    with pytest.raises(PricingDataUnavailable):
        await service.calculate_pricing(SCENARIO)


@pytest.mark.asyncio
async def test_a_quote_made_only_of_official_items_is_unchanged() -> None:
    result = await _service({PRICING: _source(PRICING, OFFICIAL)}).calculate_pricing(SCENARIO)

    assert [(c.category, c.amount, c.source_oracle) for c in result.cost_items] == [
        ("Legal", 5_000_000, PRICING),
        ("Visa", 12_500_000, PRICING),
    ]
    assert result.total_setup_cost == 17_500_000
    assert result.breakdown_by_category == {"Legal": 5_000_000, "Visa": 12_500_000}
    assert result.key_assumptions == [
        "Consulted 1 Oracle collections",
        "Based on 2 cost data points",
        "Costs are estimates and subject to change",
        "Exchange rate: 1 USD = 15,000 IDR (if applicable)",
    ]
    # Literal pinned from main's calculator on the same stubs (d2a794261a): 0.31.
    assert result.confidence == pytest.approx(0.31)


@pytest.mark.asyncio
async def test_excluded_thresholds_do_not_change_the_confidence() -> None:
    # The item-coverage term counts only the items in the returned quote, so the three
    # visa threshold figures add nothing to it. The Oracle-coverage term still counts the
    # visa source as consulted (2 of 6): 0.5*0.4 + 2/10*0.3 + 2/6*0.3 = 0.36, against
    # main's 0.44999999999999996 for the same stubs, which also counted the 3 thresholds.
    official = await _service({PRICING: _source(PRICING, OFFICIAL)}).calculate_pricing(SCENARIO)
    mixed = await _service(_mixed()).calculate_pricing(SCENARIO)

    assert official.confidence == pytest.approx(0.31)
    assert mixed.confidence == pytest.approx(0.36)
    assert mixed.total_setup_cost == 17_500_000
    assert {c.source_oracle for c in mixed.cost_items} == {PRICING}


@pytest.mark.asyncio
async def test_a_successful_quote_logs_the_excluded_figure_count_and_sources(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO):
        await _service(_mixed()).calculate_pricing(SCENARIO)

    lines = [r for r in caplog.records if "non-official" in r.getMessage()]
    assert len(lines) == 1
    assert lines[0].levelno == logging.INFO
    assert lines[0].getMessage() == (
        "Quote excludes 3 figures read from non-official collections: visa_oracle"
    )


@pytest.mark.asyncio
async def test_an_official_only_quote_logs_no_exclusion(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO):
        await _service({PRICING: _source(PRICING, OFFICIAL)}).calculate_pricing(SCENARIO)

    assert not [r for r in caplog.records if "non-official" in r.getMessage()]


@pytest.fixture
def app() -> FastAPI:
    application = FastAPI()
    application.include_router(dynamic_pricing_module.router)
    application.include_router(dynamic_pricing_module.scenario_router)
    application.dependency_overrides[get_current_user] = lambda: {"id": "1", "role": "admin"}
    return application


def _wire(app: FastAPI, service: DynamicPricingService) -> TestClient:
    app.state.cross_oracle_synthesis_service = service.synthesis
    app.state.search_service = service.search
    return TestClient(app, raise_server_exceptions=False)


def test_route_answers_the_official_items_only_for_mixed_sources(app: FastAPI) -> None:
    client = _wire(app, _service(_mixed()))
    response = client.post("/api/pricing/scenario", json={"scenario": SCENARIO})

    assert response.status_code == 200
    body = response.json()
    assert body["total_setup_cost"] == 17_500_000
    assert len(body["cost_items"]) == 2
    assert {i["source_oracle"] for i in body["cost_items"]} == {PRICING}


def test_route_refuses_with_422_when_only_non_official_items_exist(app: FastAPI) -> None:
    sources = {
        PRICING: _source(PRICING, [{"id": "p0", "text": "no figure here"}]),
        "visa_oracle": _source("visa_oracle", THRESHOLDS),
    }
    client = _wire(app, _service(sources))
    response = client.post("/api/pricing/scenario", json={"scenario": SCENARIO})

    assert response.status_code == 422
    assert response.json() == {"detail": "No official price-list entry covers this scenario."}
    assert "total_setup_cost" not in response.text


@pytest.mark.parametrize(
    ("text", "usd"),
    [
        ("$2 million", 2_000_000),
        ("US$2,000,000", 2_000_000),
        ("USD 1,5 million", 1_500_000),
        ("$2.25 THOUSAND", 2_250),
        ("2 million dollars", 2_000_000),
        ("100\ndollars", 100),
        ("2 million USD", 2_000_000),
        ("USD 100\nMillion dollar business", 100),
        ("$2 million USD", 2_000_000),
        ("USD 2 millionaires", 2),
    ],
)
def test_scenario_preserves_the_usd_scale_once(app: FastAPI, text: str, usd: int) -> None:
    from backend.services.pricing.dynamic_pricing_service import IDR_PER_USD_ROUGH

    sources = {
        PRICING: _source(PRICING, [{"text": f"Incorporation: {text}"}]),
        "visa_oracle": _source("visa_oracle", THRESHOLDS),
    }
    response = _wire(app, _service(sources)).post(
        "/api/pricing/scenario", json={"scenario": SCENARIO}
    )
    assert response.status_code == 200
    quote = response.json()
    assert quote["total_setup_cost"] == usd * IDR_PER_USD_ROUGH
    assert [item["amount"] for item in quote["cost_items"]] == [quote["total_setup_cost"]]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Rp 5\njuta", 5_000_000),
        ("Rp 500\r\n  ribu", 500_000),
        ("Rp 1,5\njutanya", 1_500_000),
        ("Rp 2\nmillion", 2_000_000),
    ],
)
def test_scenario_preserves_wrapped_rupiah_scales(app: FastAPI, text: str, expected: int) -> None:
    sources = {PRICING: _source(PRICING, [{"text": f"Incorporation: {text}"}])}
    response = _wire(app, _service(sources)).post(
        "/api/pricing/scenario", json={"scenario": SCENARIO}
    )
    assert response.status_code == 200
    assert response.json()["total_setup_cost"] == expected
