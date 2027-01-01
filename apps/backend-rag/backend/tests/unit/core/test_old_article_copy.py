"""The March copy of our articles has old prices: it stays in the store and no search reads it (owner, 2027-01-01)."""

from __future__ import annotations

import httpx
import pytest

from backend.core import qdrant_db
from backend.core.qdrant_db import QdrantClient
from backend.scripts import index_mdx_to_balizero_news as copier

NEWS = "balizero_news"
SPARSE = {"indices": [1, 2], "values": [0.5, 0.5]}
LEFT_OUT = {"key": "metadata.collection_type", "match": {"value": "editorial_mdx"}}


class Store:
    """A store in strict mode: it refuses a filter on a field that has no index, as the real one does."""

    def __init__(self, can_index: bool = True) -> None:
        self.can_index = can_index
        self.indexed: list[str] = []
        self.index_calls = 0
        self.searches: list[dict] = []
        self.points = [
            {
                "id": "march",
                "payload": {"text": "old", "metadata": {"collection_type": "editorial_mdx"}},
            },
            {
                "id": "nested",
                "payload": {"text": "news", "metadata": {"collection_type": "news_rag"}},
            },
            {"id": "flat", "payload": {"text": "news", "title": "no type at all"}},
        ]

    def _answer(self, status: int, body: dict, url: str) -> httpx.Response:
        return httpx.Response(
            status, json=body, request=httpx.Request("POST", f"http://store{url}")
        )

    async def put(self, url: str, params: dict, json: dict) -> httpx.Response:
        self.index_calls += 1
        if not self.can_index:
            return self._answer(403, {"status": {"error": "forbidden"}}, url)
        self.indexed.append(json["field_name"])
        return self._answer(200, {"result": {"status": "completed"}}, url)

    async def post(self, url: str, json: dict) -> httpx.Response:
        self.searches.append(json)
        refused = (json.get("filter") or {}).get("must_not", [])
        for condition in refused:
            if condition["key"] not in self.indexed:
                return self._answer(400, {"status": {"error": "Index required but not found"}}, url)
        out = {(c["key"].removeprefix("metadata."), c["match"]["value"]) for c in refused}
        found = [
            {**p, "score": 0.9}
            for p in self.points
            if not out & set((p["payload"].get("metadata") or {}).items())
        ]
        return self._answer(
            200, {"result": {"points": found} if url.endswith("/query") else found}, url
        )


@pytest.fixture(autouse=True)
def _fresh_process(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(qdrant_db, "_copy_field_indexed", set())


def _client(store: Store, collection: str = NEWS) -> QdrantClient:
    client = QdrantClient(qdrant_url="http://localhost:6333", collection_name=collection)

    async def get_client() -> Store:
        return store

    client._get_client = get_client  # type: ignore[method-assign,assignment]
    return client


async def _dense(client: QdrantClient, **more) -> dict:
    return await client.search([0.1, 0.2], limit=5, **more)


async def _named(client: QdrantClient, **more) -> dict:
    return await client.search([0.1, 0.2], limit=5, vector_name="dense", **more)


async def _hybrid(client: QdrantClient, **more) -> dict:
    return await client.hybrid_search([0.1, 0.2], query_sparse=SPARSE, limit=5, **more)


async def _hybrid_without_words(client: QdrantClient, **more) -> dict:
    return await client.hybrid_search([0.1, 0.2], query_sparse=None, limit=5, **more)


READS = pytest.mark.parametrize("read", [_dense, _named, _hybrid, _hybrid_without_words])


@pytest.mark.asyncio
@READS
async def test_a_search_of_the_news_leaves_out_the_copy_and_keeps_the_news(read) -> None:
    store = Store()
    result = await read(_client(store))
    assert result["ids"] == ["nested", "flat"]
    assert store.indexed == ["metadata.collection_type"]
    assert store.searches[-1]["filter"]["must_not"] == [LEFT_OUT]


@pytest.mark.asyncio
@READS
async def test_the_filter_of_the_caller_stays_and_is_not_changed(read) -> None:
    store = Store()
    asked = {"tier": {"$in": ["T1"]}}
    await read(_client(store), filter=asked)
    sent = store.searches[-1]["filter"]
    assert sent["must"] == [{"key": "metadata.tier", "match": {"any": ["T1"]}}]
    assert sent["must_not"] == [LEFT_OUT]
    assert asked == {"tier": {"$in": ["T1"]}}


@pytest.mark.asyncio
async def test_the_index_is_asked_for_once_for_each_store() -> None:
    store = Store()
    for _ in range(3):
        await _dense(_client(store))
    assert store.index_calls == 1


@pytest.mark.asyncio
@READS
async def test_without_the_index_the_search_finds_nothing_rather_than_old_prices(read) -> None:
    store = Store(can_index=False)
    result = await read(_client(store))
    assert result["ids"] == []
    store.can_index = True  # the next search tries again
    assert (await read(_client(store)))["ids"] == ["nested", "flat"]


@pytest.mark.asyncio
@READS
@pytest.mark.parametrize("collection", ["visa_oracle", "curated_qa", "intel_authoritative_sources"])
async def test_every_other_collection_is_searched_as_before(collection: str, read) -> None:
    store = Store()
    result = await read(_client(store, collection))
    assert result["ids"] == ["march", "nested", "flat"]
    assert store.index_calls == 0
    assert all("filter" not in search for search in store.searches)


def test_the_script_that_made_the_copy_writes_the_type_left_out(tmp_path) -> None:
    chunk = {"heading": "Costs", "text": "IDR 1", "_embedding_text": "IDR 1"}
    payload = copier.build_payload({"title": "A"}, "immigration", chunk, 0, 1, tmp_path / "a.mdx")
    assert payload["metadata"]["collection_type"] == LEFT_OUT["match"]["value"]
    assert copier.COLLECTION_NAME == NEWS
