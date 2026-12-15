"""
Pricing API

- GET /api/pricing/all        — Full official price catalog (PricingService SSOT)
- GET /api/pricing/search     — Search official prices by keyword (?q=...)
- POST /api/pricing/scenario  — Retired: answers 410 Gone (use GET /api/pricing/service)
"""

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from backend.app.dependencies import get_current_user
from backend.services.pricing.pricing_service import (
    _is_internal_service,
    _omit_internal_rows,
    get_pricing_service,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/pricing", tags=["pricing"])

# Retired POST /scenario (410). Still registered _RAG-only in router_manifest so
# the light api process proxies it (rag_proxy) instead of answering 404.
scenario_router = APIRouter(prefix="/api/pricing", tags=["pricing"])


@router.get("/all")
async def get_all_prices() -> dict[str, Any]:
    """
    Return the full official Bali Zero price catalog.
    Single source of truth — never hardcode or guess prices.
    """
    svc = get_pricing_service()
    result = svc.get_all_prices()
    if "error" in result:
        raise HTTPException(status_code=503, detail=result["error"])
    return _omit_internal_rows(result, svc)


@router.get("/search")
async def search_pricing(
    q: str = Query(..., min_length=1, description="Service name or keyword"),
) -> dict[str, Any]:
    """
    Search the official price catalog by keyword.
    Returns matching services with exact prices.
    """
    svc = get_pricing_service()
    result = svc.search_service(q)
    if "error" in result:
        raise HTTPException(status_code=503, detail=result["error"])
    return _omit_internal_rows(result, svc)


@router.get("/service")
async def get_service_price(
    key: str = Query(
        ...,
        min_length=1,
        max_length=200,
        description="Exact catalogue key, e.g. 'E33 Second Home (5 Years)'",
    ),
) -> dict[str, Any]:
    """Return the official price for ONE service, by exact catalogue key.

    This is the only pricing route reachable without auth (registered in
    `backend/app/auth/public_endpoints.py`), because it is what the public
    website needs to render a price instead of a hardcoded literal — Golden
    Rule #11 says prices come from PricingTool, and until this existed there
    was no public surface through which they could.

    Exact-key only, deliberately. `/search` scores and guesses, which is right
    for a human typing a keyword and wrong for a page rendering a number: a
    near-miss shown as "the price" is worse than no price at all.

    404 for an unknown key, 503 when the catalogue itself failed to load — the
    caller must be able to tell "this service does not exist" from "the price
    source is down", because only the second one should fall back to a cached
    literal.
    """
    svc = get_pricing_service()
    if not svc.loaded:
        raise HTTPException(status_code=503, detail="Official prices not loaded")

    entry = svc.get_service_by_key(key)
    # An `"internal": true` row is hidden from public surfaces: same 404 as unknown.
    # (Kept out of the docstring: it feeds the OpenAPI description and its pin.)
    if entry is None or entry.get("internal") is True or _is_internal_service(svc, key, entry):
        raise HTTPException(status_code=404, detail=f"Unknown service key: {key}")
    return entry


@scenario_router.post("/scenario", deprecated=True)
async def calculate_scenario_pricing(
    current_user: dict | None = Depends(get_current_user),
) -> dict[str, Any]:
    """
    Retired: scenario pricing summed figures read from texts, not the official
    price list. Keep the route as an explicit 410 so old callers fail closed
    with a clear migration signal. No pricing computation, database read or
    external call happens here. The auth dependency is the one main had: it
    keeps the route's declared authorization posture; the global middleware
    still answers anonymous callers.
    """
    raise HTTPException(
        status_code=410,
        detail="Scenario pricing retired; use GET /api/pricing/service for official prices.",
    )
