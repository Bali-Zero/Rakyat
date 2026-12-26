"""The old examples contradict our price list: they stay in the store and no search reads them (owner, 2026-12-25)."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.core.collection_registry import canonicalize_collection_name
from backend.core.qdrant_db import QdrantClient, get_qdrant_metrics
from backend.services.rag.agentic import tools
from backend.services.rag.agentic.query_planner import _DOMAIN_COLLECTIONS
from backend.services.routing.fallback_manager import FallbackManagerService
from backend.services.routing.query_router import QueryRouter
from backend.services.routing.query_router_integration import QueryRouterIntegration
from backend.services.routing.surface_router import SURFACE_COLLECTIONS

EXAMPLES = "training_conversations_hybrid"
SPARSE = {"indices": [1, 2], "values": [0.5, 0.5]}
SET_UP = "How do I set up a company in Bali, what is the minimum capital?"


def _client(collection: str) -> tuple[QdrantClient, list[dict]]:
    """A client whose store answers every search with the same two passages, and what it was asked."""
    asked: list[dict] = []
    found = [{"id": i, "score": 0.9, "payload": {"text": f"passage {i}"}} for i in (1, 2)]

    async def post(url: str, json: dict) -> MagicMock:
        asked.append({"url": url, **json})
        response = MagicMock()
        response.json.return_value = {
            "result": {"points": found} if url.endswith("/query") else found
        }
        return response

    client = QdrantClient(qdrant_url="http://localhost:6333", collection_name=collection)
    client._get_client = AsyncMock(return_value=MagicMock(post=post))  # type: ignore[method-assign]
    return client, asked


async def _dense(client: QdrantClient) -> dict:
    return await client.search([0.1, 0.2], limit=5)


async def _named(client: QdrantClient) -> dict:
    return await client.search([0.1, 0.2], limit=5, vector_name="dense", raise_on_error=True)


async def _hybrid(client: QdrantClient) -> dict:
    return await client.hybrid_search([0.1, 0.2], query_sparse=SPARSE, limit=5)


async def _hybrid_without_words(client: QdrantClient) -> dict:
    return await client.hybrid_search([0.1, 0.2], query_sparse=None, limit=5)


READS = pytest.mark.parametrize("read", [_dense, _named, _hybrid, _hybrid_without_words])


@pytest.mark.asyncio
@READS
async def test_no_search_reads_the_old_examples(read) -> None:
    client, asked = _client(EXAMPLES)
    before = get_qdrant_metrics()["refused_searches"]
    result = await read(client)
    assert asked == []  # the store is not even asked
    assert result["ids"] == result["documents"] == result["metadatas"] == []
    assert result["distances"] == result["scores"] == []
    assert result["total_found"] == 0
    assert get_qdrant_metrics()["refused_searches"] == before + 1


@pytest.mark.asyncio
@READS
@pytest.mark.parametrize("collection", ["legal_unified_hybrid", "visa_oracle", "curated_qa"])
async def test_every_other_collection_is_read(collection: str, read) -> None:
    client, asked = _client(collection)
    result = await read(client)
    assert result["ids"] == ["1", "2"]
    assert [question["limit"] for question in asked] == [5]
    assert [p["limit"] for p in asked[0].get("prefetch", [])] in ([], [20, 20])


def test_no_router_and_no_tool_names_the_old_examples() -> None:
    offered = tools.VectorSearchTool.__new__(tools.VectorSearchTool)
    assert EXAMPLES not in tools.AVAILABLE_COLLECTIONS
    assert EXAMPLES not in offered.description
    named = [name for names in _DOMAIN_COLLECTIONS.values() for name in names]
    named += [name for primary, names in SURFACE_COLLECTIONS.values() for name in (primary, *names)]
    for primary, chain in FallbackManagerService.FALLBACK_CHAINS.items():
        named += [primary, *chain]
    assert named and EXAMPLES not in {canonicalize_collection_name(name) for name in named}


def test_a_question_on_opening_a_company_goes_to_the_laws() -> None:
    router = QueryRouter()
    assert "business" in router.keyword_matcher.detect_multi_domain(SET_UP)
    # the first is a question on the laws too, the others are of the "business" branch alone
    for question in (SET_UP, "business setup capital requirements", "paid-up capital requirement"):
        assert router.route(question) == "legal_unified"
    for question in (SET_UP, f"{SET_UP} And which KITAS for the director?"):
        found = QueryRouterIntegration(router).route_query(question, enable_fallbacks=True)
        assert "legal_unified" in found["collections"]
        assert EXAMPLES not in found["collections"]
