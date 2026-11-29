"""`lex_served.served_search`: same query as the PR-1 search, a bounded pool, formatted scores."""

import asyncio
import hashlib
import json
import threading
from datetime import date

import httpx
import pytest
from qdrant_client import QdrantClient, models

from backend.app.core.config import settings
from backend.services.rag import lex_served, lex_v1
from backend.services.rag.voyage_public import BASE_URL, DIMENSIONS
from backend.services.rag.voyage_shadow import LegalSparseV1

ON = date(2026, 11, 28)
QUESTION = "kuncirahasia pembayaran nomorunik"


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def slot(text):
    return int(sha(text)[:8], 16) % DIMENSIONS


def vec(*parts):
    out = [0.0] * DIMENSIONS
    for index, weight in parts:
        out[index] += weight
    return out


def plant(db, point_id, text, dense, **payload):
    sparse = LegalSparseV1().generate_sparse_vector(text)
    vectors = {lex_v1.DENSE: dense}
    if sparse["indices"]:
        vectors[lex_v1.SPARSE] = models.SparseVector(**sparse)
    base = {
        "kind": "chunk",
        "text": text,
        "status_vigensi": "berlaku",
        "valid_to": None,
        "document_id": f"UU-{point_id}-2099",
        "title": "Judul",
        "url": "https://x.example",
        "retrieval_scope": "current",
    }
    db.upsert(
        lex_v1.COLLECTION,
        [models.PointStruct(id=point_id, vector=vectors, payload={**base, **payload})],
        wait=True,
    )


class Recorder:
    def __init__(self, inner):
        self.inner, self.calls, self.results = inner, [], []

    def __getattr__(self, name):
        target = getattr(self.inner, name)
        if not callable(target):
            return target

        def call(*args, **kwargs):
            self.calls.append((name, threading.current_thread().name, args, kwargs))
            result = target(*args, **kwargs)
            self.results.append((name, result))
            return result

        return call


@pytest.fixture
def db(tmp_path):
    client = QdrantClient(path=str(tmp_path / "store"))
    lex_v1.ensure_collection(client, create=True)
    marker = {"kind": "ready", "contract": lex_v1.CONTRACT, "release": "x", "chunk_count": 0}
    client.upsert(lex_v1.COLLECTION, [models.PointStruct(id=0, vector={}, payload=marker)])
    yield client
    client.close()


@pytest.fixture
def wired(db, monkeypatch):
    monkeypatch.setattr(lex_served, "_ready_ok", False)
    monkeypatch.setattr(lex_served, "_db", None)
    monkeypatch.setattr(lex_v1, "BACKOFF_SECONDS", 0.0)
    recorder = Recorder(db)
    posted = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        posted.append(body["input"])
        data = [
            {"index": i, "embedding": vec((slot(QUESTION), 1.0))}
            for i, _ in enumerate(body["input"])
        ]
        return httpx.Response(200, json={"model": body["model"], "data": data})

    monkeypatch.setattr(lex_served, "_reader", lambda cfg: recorder)
    monkeypatch.setattr(
        lex_served,
        "_provider",
        lambda cfg: httpx.AsyncClient(base_url=BASE_URL, transport=httpx.MockTransport(handler)),
    )
    recorder.posted = posted
    return recorder


def search(limit=5, question=QUESTION):
    return lex_served.served_search(question, limit, on=ON, cfg=settings)


def ids(hits):
    return [h["metadata"]["document_id"] for h in hits]


async def test_dicabut_and_expired_points_never_come_back(db, wired):
    q = slot(QUESTION)
    for n in range(3):
        plant(db, 100 + n, QUESTION, vec((q, 1.0)), status_vigensi="dicabut")
        plant(db, 110 + n, QUESTION, vec((q, 1.0)), valid_to="2020-01-01", status_vigensi="diubah")
        plant(db, 120 + n, QUESTION, vec((q, 1.0)), kind="other")
    plant(db, 1, "alfa beta gamma", vec((q, 0.9), (1000, 0.1)), document_id="A")
    plant(db, 2, QUESTION + " tambahan", vec((1002, 1.0)), document_id="B")
    for n in range(5):
        plant(
            db,
            10 + n,
            f"delta{n} epsilon",
            vec((q, 0.8 - 0.1 * n), (1001, 0.2)),
            document_id=f"F{n}",
        )
    hits = await search(limit=2)
    assert set(ids(hits)) == {"A", "B"} and len(hits) == 2


async def test_every_prefetch_and_the_fused_query_carry_the_eligibility_filter(db, wired):
    plant(db, 1, "alfa beta", vec((slot(QUESTION), 1.0)))
    await search(limit=2)
    (call,) = [c for c in wired.calls if c[0] == "query_points"]
    kwargs = call[3]
    expected = lex_v1.eligible(ON)
    assert kwargs["query_filter"] == expected
    assert [p.using for p in kwargs["prefetch"]] == [lex_v1.DENSE, lex_v1.SPARSE]
    assert all(p.filter == expected for p in kwargs["prefetch"])
    assert kwargs["limit"] == 2 and all(p.limit == 6 for p in kwargs["prefetch"])


async def test_a_question_without_sparse_terms_serves_nothing_and_touches_nothing(db, wired):
    assert LegalSparseV1().generate_query_sparse_vector("?!")["indices"] == []
    plant(db, 1, "alfa beta", vec((slot("?!"), 1.0)))
    assert await search(question="?!") == []
    assert wired.calls == [] and wired.posted == []


async def test_scores_are_the_served_hybrid_transform(db, wired):
    plant(
        db,
        1,
        QUESTION,
        vec((slot(QUESTION), 1.0)),
        document_id="A",
        url=None,
        official_url="https://off.example/a",
    )
    plant(db, 2, QUESTION + " dua", vec((slot(QUESTION), 0.5), (7, 0.5)), document_id="B")
    hits = await search()
    assert hits
    for hit in hits:
        assert hit["score_kind"] == "hybrid_rrf_formatted"
        assert hit["score_raw"] > 0
        assert hit["score"] == round(1 / (2 - hit["score_raw"]), 4)
        assert 0.5 <= hit["score"] <= 1.0
    (points,) = [r.points for name, r in wired.results if name == "query_points"]
    by_id = {str(p.id): p for p in points}
    assert {h["id"] for h in hits} == set(by_id)
    for hit in hits:
        assert hit["score_raw"] == by_id[hit["id"]].score
    first = next(h for h in hits if h["metadata"]["document_id"] == "A")
    assert first["metadata"]["url"] == "https://off.example/a"
    assert "text" not in first["metadata"] and first["text"] == QUESTION


async def test_qdrant_runs_on_the_lex_pool_never_on_the_loop_or_the_default_executor(
    db, wired, monkeypatch
):
    plant(db, 1, QUESTION, vec((slot(QUESTION), 1.0)))
    loop = asyncio.get_running_loop()

    def forbidden(*args, **kwargs):
        raise AssertionError("the default executor was used")

    monkeypatch.setattr(asyncio, "to_thread", forbidden)
    monkeypatch.setattr(loop, "run_in_executor", forbidden)
    assert await search()
    names = {c[1] for c in wired.calls}
    assert names and all(n.startswith("lex-v1") for n in names)
    assert threading.current_thread().name not in names


async def test_exhausted_slots_raise_busy_and_the_tool_falls_back(db, wired, monkeypatch, caplog):
    import logging

    from backend.services.rag.agentic import lex_scope

    plant(db, 1, QUESTION, vec((slot(QUESTION), 1.0)))
    held = [lex_served._SLOTS.acquire(blocking=False) for _ in range(2)]
    assert all(held)
    try:
        with pytest.raises(lex_served.LexBusy):
            await search()
        with caplog.at_level(logging.INFO, logger=lex_scope.logger.name):
            assert await lex_scope.fetch(QUESTION, 5) == ([], "busy")
    finally:
        for _ in held:
            lex_served._SLOTS.release()
    assert wired.calls == []
    assert await search()


async def test_a_slot_stays_held_until_the_worker_exits():
    started, release = threading.Event(), threading.Event()

    def slow():
        started.set()
        release.wait(5)
        return 1

    task = asyncio.create_task(lex_served.io(slow))
    await asyncio.get_running_loop().run_in_executor(None, started.wait, 5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    held = [lex_served._SLOTS.acquire(blocking=False) for _ in range(2)]
    assert held == [True, False]
    lex_served._SLOTS.release()
    release.set()
    await asyncio.sleep(0.05)
    again = [lex_served._SLOTS.acquire(blocking=False) for _ in range(2)]
    assert again == [True, True]
    for _ in range(2):
        lex_served._SLOTS.release()


async def test_an_unready_collection_is_refused_and_readiness_is_cached_on_success_only(
    db, wired, monkeypatch
):
    plant(db, 1, QUESTION, vec((slot(QUESTION), 1.0)))
    db.upsert(
        lex_v1.COLLECTION,
        [
            models.PointStruct(
                id=0, vector={}, payload={"kind": "build", "contract": lex_v1.CONTRACT}
            )
        ],
    )
    with pytest.raises(lex_v1.LexError, match="not ready"):
        await search()
    assert lex_served._ready_ok is False
    marker = {"kind": "ready", "contract": lex_v1.CONTRACT, "release": "x", "chunk_count": 0}
    db.upsert(lex_v1.COLLECTION, [models.PointStruct(id=0, vector={}, payload=marker)])
    assert await search()
    assert lex_served._ready_ok is True
    wired.calls.clear()
    submitted = []
    real_io = lex_served.io

    async def spy_io(func, *args):
        submitted.append(func.__name__)
        return await real_io(func, *args)

    monkeypatch.setattr(lex_served, "io", spy_io)
    assert await search()
    assert "retrieve" not in [c[0] for c in wired.calls]
    assert submitted == ["_query"]


async def test_a_search_logs_no_tokenizer_line(db, wired, caplog):
    import logging

    plant(db, 1, QUESTION, vec((slot(QUESTION), 1.0)))
    caplog.clear()
    with caplog.at_level(logging.INFO):
        assert await search() and await search()
    assert "BM25Vectorizer" not in caplog.text


async def test_limit_is_validated_before_any_io(db, wired):
    for bad in (0, 101, -1):
        with pytest.raises(lex_v1.LexError):
            await search(limit=bad)
    assert wired.calls == [] and wired.posted == []


async def test_a_provider_failure_raises_after_one_call(db, wired, monkeypatch):
    plant(db, 1, QUESTION, vec((slot(QUESTION), 1.0)))
    monkeypatch.setattr(
        lex_served,
        "_provider",
        lambda cfg: httpx.AsyncClient(
            base_url=BASE_URL, transport=httpx.MockTransport(lambda r: httpx.Response(401))
        ),
    )
    with pytest.raises(httpx.HTTPStatusError):
        await search()
    assert [c for c in wired.calls if c[0] == "query_points"] == []


def test_the_provider_refuses_to_start_without_a_key(monkeypatch):
    class Cfg:
        voyage_api_key = None

    with pytest.raises(lex_v1.LexError):
        lex_served._provider(Cfg())
