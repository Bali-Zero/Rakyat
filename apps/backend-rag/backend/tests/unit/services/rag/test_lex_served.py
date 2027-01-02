"""`lex_served.served_search`: same query as the PR-1 search, a bounded pool, formatted scores."""

import asyncio
import copy
import functools
import gzip
import hashlib
import inspect
import json
import logging
import re
import ssl
import threading
from datetime import date
from types import SimpleNamespace

import certifi
import httpx
import pytest
from pydantic import SecretStr
from qdrant_client import QdrantClient, models

from backend.app.core.config import settings
from backend.services.rag import lex_served, lex_v1
from backend.services.rag.voyage_public import BASE_URL, DIMENSIONS
from backend.services.rag.voyage_shadow import LegalSparseV1

ON = date(2026, 11, 28)
QUESTION = "kuncirahasia pembayaran nomorunik"
REAL_PROVIDER = lex_served._provider
REAL_ASYNC_CLIENT = httpx.AsyncClient
# sha256 of the mode-`off` output of `world()` captured on base e06dcae2, before this change.
GOLDEN_OFF_SHA256 = (
    "246af4765e17f5c7525fd768d97b27e8f4a23c933e76a164ef8ad01f188db46a"  # pragma: allowlist secret
)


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
            # A copy: a hit altered in place by the code under test must not alter the record.
            self.results.append((name, copy.deepcopy(result)))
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
    posted, reranked = [], []
    recorder.rerank = None

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if request.url.path.endswith("/rerank"):
            reranked.append(body)
            assert recorder.rerank is not None, "unexpected rerank call"
            response = recorder.rerank(body)
            return await response if inspect.isawaitable(response) else response
        assert request.url.path.endswith("/embeddings"), request.url.path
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
    monkeypatch.setattr(lex_served, "_rerank_warned", False)
    recorder.posted = posted
    recorder.reranked = reranked
    recorder.handler = handler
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


# --- LEGAL_LEX_V1_RERANK (PR-4) -----------------------------------------------------------


def world(db, n=8):
    q = slot(QUESTION)
    for i in range(n):
        plant(
            db,
            1 + i,
            f"{QUESTION} bagian{i} pasal {i + 1}",
            vec((q, 1.0 - 0.08 * i), (900 + i, 0.08 * i)),
            document_id=f"D{i}",
        )


def digest(hits):
    return hashlib.sha256(json.dumps(hits, sort_keys=True, default=str).encode()).hexdigest()


def pool_points(wired):
    (points,) = [r.points for name, r in wired.results if name == "query_points"]
    return points


def query_limits(wired):
    (call,) = [c for c in wired.calls if c[0] == "query_points"]
    kwargs = call[3]
    return kwargs["limit"], [p.limit for p in kwargs["prefetch"]]


def rerank_lines(caplog):
    return [r.getMessage() for r in caplog.records if "rerank=" in r.getMessage()]


def warnings_of(caplog):
    return [
        r.getMessage()
        for r in caplog.records
        if r.name == lex_served.logger.name and r.levelno == logging.WARNING
    ]


def rows_response(rows, model="rerank-3"):
    body = {"object": "list", "data": rows, "usage": {"total_tokens": 1}}
    if model is not None:
        body["model"] = model
    return httpx.Response(200, json=body)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("on", "on"),
        (" ON ", "on"),
        ("On\n", "on"),
        ("off", "off"),
        (" OFF ", "off"),
        ("merge", "merge"),
        (" Merge\n", "merge"),
        ("own", "own"),
        (" OWN ", "own"),
    ],
)
def test_the_rerank_setting_reads_its_values_with_case_and_space(
    value, expected, monkeypatch, caplog
):
    monkeypatch.setattr(lex_served, "_rerank_warned", False)
    monkeypatch.setattr(settings, "legal_lex_v1_rerank", value)
    with caplog.at_level(logging.WARNING, logger=lex_served.logger.name):
        assert lex_served.rerank_mode(settings) == expected
    assert warnings_of(caplog) == []


def test_the_rerank_setting_defaults_to_off():
    assert type(settings).model_fields["legal_lex_v1_rerank"].default == "off"


def test_an_unknown_rerank_setting_serves_off_and_warns_once_without_the_value(monkeypatch, caplog):
    monkeypatch.setattr(lex_served, "_rerank_warned", False)
    monkeypatch.setattr(settings, "legal_lex_v1_rerank", "maybe-ZZQX7")
    with caplog.at_level(logging.WARNING, logger=lex_served.logger.name):
        assert lex_served.rerank_mode(settings) == "off"
        assert lex_served.rerank_mode(settings) == "off"
    assert warnings_of(caplog) == ["legal_lex_v1: unknown rerank setting, serving off"]
    assert "ZZQX7" not in caplog.text


async def test_a_question_without_sparse_terms_never_reads_the_rerank_setting(
    db, wired, monkeypatch
):
    read = []
    monkeypatch.setattr(lex_served, "rerank_mode", lambda cfg: read.append(cfg) or "on")
    plant(db, 1, "alfa beta", vec((slot("?!"), 1.0)))
    assert await search(question="?!") == []
    assert read == [] and wired.calls == [] and wired.reranked == []


@pytest.mark.parametrize("value", [None, "off", " Off "])
async def test_off_is_todays_search_in_io_and_output(db, wired, monkeypatch, caplog, value):
    if value is not None:
        monkeypatch.setattr(settings, "legal_lex_v1_rerank", value)
    world(db)
    with caplog.at_level(logging.INFO, logger=lex_served.logger.name):
        hits = await search()
    assert digest(hits) == GOLDEN_OFF_SHA256
    assert query_limits(wired) == (5, [15, 15])
    assert wired.reranked == [] and len(wired.posted) == 1
    assert rerank_lines(caplog) == []


def two_lists(db):
    """Dense places D0..D5 in that order; only D5 holds the question's words."""
    q = slot(QUESTION)
    for i in range(6):
        plant(
            db,
            1 + i,
            f"{QUESTION} pasal" if i == 5 else f"alfa{i} beta{i}",
            vec((q, 1.0 - 0.08 * i), (900 + i, 0.08 * i)),
            document_id=f"D{i}",
        )


def served_ids(hits):
    return [h["metadata"]["document_id"] for h in hits]


async def test_merge_counts_dense_ranks_four_times_word_ranks(db, wired, monkeypatch, caplog):
    two_lists(db)
    # RRF: D5 = 1/7 + 1/2 leads D0 = 1/2.
    assert served_ids(await search(limit=6)) == ["D5", "D0", "D1", "D2", "D3", "D4"]
    monkeypatch.setattr(settings, "legal_lex_v1_rerank", "merge")
    wired.results.clear()
    with caplog.at_level(logging.INFO, logger=lex_served.logger.name):
        hits = await search(limit=6)
    # D0 = 4/10; D5 = 4/15 + 1/10 = 0.3667; D1 = 4/11 = 0.3636.
    assert (lex_served.MERGE_WEIGHTS, lex_served.MERGE_K) == ((4.0, 1.0), 10)  # as measured
    assert served_ids(hits) == ["D0", "D5", "D1", "D2", "D3", "D4"]
    ((pool, _, _),) = [r for name, r in wired.results if name == "query_batch_points"]
    by_id = {str(p.id): p for p in pool.points}
    for hit in hits:  # the text and the RRF score of the pool, untouched
        assert hit == lex_served._format([by_id[hit["id"]]])[0]
    assert wired.reranked == []
    assert rerank_lines(caplog) == ["legal_lex_v1 rerank=merge pool=6"]
    assert warnings_of(caplog) == []


async def test_merge_serves_the_head_of_a_pool_of_100_from_one_request(db, wired, monkeypatch):
    monkeypatch.setattr(settings, "legal_lex_v1_rerank", "merge")
    two_lists(db)
    assert served_ids(await search(limit=2)) == ["D0", "D5"]
    assert [c[0] for c in wired.calls if c[0].startswith("query")] == ["query_batch_points"]
    (call,) = [c for c in wired.calls if c[0] == "query_batch_points"]
    pool, dense, words = call[3]["requests"]
    eligible = lex_v1.eligible(ON)
    assert pool.query == models.FusionQuery(fusion=models.Fusion.RRF)
    assert (pool.limit, [p.limit for p in pool.prefetch]) == (100, [300, 300])
    assert [p.filter for p in pool.prefetch] == [eligible, eligible]
    assert (dense.using, words.using) == (lex_v1.DENSE, lex_v1.SPARSE)
    assert (dense.query, words.query) == tuple(p.query for p in pool.prefetch)
    assert (dense.limit, words.limit) == (300, 300)
    assert [r.filter for r in (pool, dense, words)] == [eligible] * 3
    assert (pool.with_payload, dense.with_payload, words.with_payload) == (True, None, None)


async def test_merge_takes_a_pool_of_limit_when_the_limit_is_larger(db, wired, monkeypatch):
    monkeypatch.setattr(settings, "legal_lex_v1_rerank", "merge")
    monkeypatch.setattr(lex_served, "RERANK_POOL", 3)
    two_lists(db)
    assert len(await search(limit=5)) == 5


async def test_merge_with_no_eligible_hit_serves_nothing(db, wired, monkeypatch):
    monkeypatch.setattr(settings, "legal_lex_v1_rerank", "merge")
    assert await search() == []


# One int score: Voyage sends floats, an int is valid JSON and must be accepted.
SCORES = {0: 0.1, 1: 0.9, 2: 0.5, 3: 0.5, 4: 1, 5: 0.2, 6: 0.3, 7: 0.05}
# Neither score order nor index order; the tied pair (2, 3) is listed higher index first.
LISTED = [5, 3, 0, 7, 2, 6, 4, 1]
RERANKED = [4, 1, 2, 3, 6, 5, 0, 7]


async def test_on_serves_the_pool_hits_rerank_3_ranks_highest_in_its_order(
    db, wired, monkeypatch, caplog
):
    monkeypatch.setattr(settings, "legal_lex_v1_rerank", "on")
    world(db)
    wired.rerank = lambda body: rows_response(
        [{"index": i, "relevance_score": SCORES[i]} for i in LISTED]
    )
    with caplog.at_level(logging.INFO, logger=lex_served.logger.name):
        hits = await search()
    assert query_limits(wired) == (100, [300, 300])
    pool = pool_points(wired)
    assert len(pool) == 8
    assert wired.posted == [[QUESTION]]
    (body,) = wired.reranked
    assert body == {
        "query": lex_served.RERANK_INSTRUCTION + QUESTION,
        "documents": [p.payload["text"] for p in pool],
        "model": "rerank-3",
        "top_k": 8,
        "return_documents": False,
        "truncation": True,
    }
    chosen = [pool[i] for i in RERANKED[:5]]
    assert [h["id"] for h in hits] == [str(p.id) for p in chosen]
    for hit, point in zip(hits, chosen, strict=True):
        assert hit == lex_served._format([point])[0]
    moved = sum(1 for i, p in enumerate(chosen) if p is not pool[i])
    assert moved > 0
    (line,) = rerank_lines(caplog)
    assert re.fullmatch(rf"legal_lex_v1 rerank=ok pool=8 moved={moved} ms=\d+", line)
    assert warnings_of(caplog) == []


async def test_a_limit_above_the_pool_size_takes_a_pool_of_limit(db, wired, monkeypatch):
    monkeypatch.setattr(settings, "legal_lex_v1_rerank", "on")
    # The served pool is the largest limit allowed, so a smaller pool shows the rule.
    monkeypatch.setattr(lex_served, "RERANK_POOL", 50)
    world(db)
    wired.rerank = lambda body: rows_response(
        [{"index": i, "relevance_score": SCORES[i]} for i in LISTED]
    )
    hits = await search(limit=60)
    assert query_limits(wired) == (60, [180, 180])
    pool = pool_points(wired)
    assert [h["id"] for h in hits] == [str(pool[i].id) for i in RERANKED]


def _raise_connect(body):
    raise httpx.ConnectError("refused")


def _raw(content):
    return lambda body: httpx.Response(
        200, content=content.encode(), headers={"content-type": "application/json"}
    )


def _rows(**override):
    def respond(body):
        rows = [{"index": i, "relevance_score": SCORES[i]} for i in LISTED]
        if "rows" in override:
            rows = override["rows"](rows)
        return rows_response(rows, model=override.get("model", "rerank-3"))

    return respond


FAILURES = {
    "http_500": lambda body: httpx.Response(500),
    "http_401": lambda body: httpx.Response(401),
    "transport": _raise_connect,
    "too_few_rows": _rows(rows=lambda rows: rows[:-1]),
    "no_model": _rows(model=None),
    "other_model": _rows(model="rerank-3-lite"),
    "duplicate_index": _rows(rows=lambda rows: rows[:-1] + [dict(rows[0])]),
    "index_out_of_range": _rows(
        rows=lambda rows: rows[:-1] + [{"index": 8, "relevance_score": 0.4}]
    ),
    "text_score": _rows(rows=lambda rows: [{**rows[0], "relevance_score": "high"}] + rows[1:]),
    "bool_score": _rows(rows=lambda rows: [{**rows[0], "relevance_score": True}] + rows[1:]),
    "nan_score": _raw(
        '{"model": "rerank-3", "data": ['
        + ", ".join(
            f'{{"index": {i}, "relevance_score": {"NaN" if i == 5 else SCORES[i]}}}' for i in LISTED
        )
        + "]}"
    ),
    "infinite_score": _raw(
        '{"model": "rerank-3", "data": ['
        + ", ".join(
            f'{{"index": {i}, "relevance_score": {"Infinity" if i == 5 else SCORES[i]}}}'
            for i in LISTED
        )
        + "]}"
    ),
    "not_json": _raw("not json"),
}


@pytest.mark.parametrize("failure", sorted(FAILURES))
async def test_a_failed_rerank_serves_the_pool_in_rrf_order(
    db, wired, monkeypatch, caplog, failure
):
    monkeypatch.setattr(settings, "legal_lex_v1_rerank", "on")
    world(db)
    wired.rerank = FAILURES[failure]
    with caplog.at_level(logging.INFO, logger=lex_served.logger.name):
        hits = await search()
    pool = pool_points(wired)
    assert len(wired.reranked) == 1
    assert hits == lex_served._format(pool[:5])
    (warning,) = warnings_of(caplog)
    assert re.fullmatch(r"legal_lex_v1 rerank failed: [A-Za-z_][A-Za-z0-9_]*", warning)
    (line,) = rerank_lines(caplog)
    assert re.fullmatch(r"legal_lex_v1 rerank=failed pool=8 moved=0 ms=\d+", line)


async def test_a_rerank_slower_than_its_budget_serves_the_pool_in_rrf_order(
    db, wired, monkeypatch, caplog
):
    monkeypatch.setattr(settings, "legal_lex_v1_rerank", "on")
    monkeypatch.setattr(lex_served, "RERANK_TIMEOUT_SECONDS", 0.05)
    world(db)

    async def slow(body):
        await asyncio.sleep(5)
        return rows_response([{"index": i, "relevance_score": SCORES[i]} for i in LISTED])

    wired.rerank = slow
    with caplog.at_level(logging.INFO, logger=lex_served.logger.name):
        hits = await search()
    assert hits == lex_served._format(pool_points(wired)[:5])
    assert warnings_of(caplog) == ["legal_lex_v1 rerank failed: TimeoutError"]
    (line,) = rerank_lines(caplog)
    assert line.startswith("legal_lex_v1 rerank=failed pool=8 moved=0 ms=")


async def test_a_cancelled_call_propagates_with_no_warning_and_no_line(
    db, wired, monkeypatch, caplog
):
    monkeypatch.setattr(settings, "legal_lex_v1_rerank", "on")
    world(db)
    pending = asyncio.Event()

    async def hang(body):
        pending.set()
        await asyncio.sleep(30)

    wired.rerank = hang
    with caplog.at_level(logging.INFO, logger=lex_served.logger.name):
        task = asyncio.create_task(search())
        await asyncio.wait_for(pending.wait(), 10)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert warnings_of(caplog) == [] and rerank_lines(caplog) == []


async def test_an_empty_pool_serves_nothing_and_calls_no_rerank(db, wired, monkeypatch, caplog):
    monkeypatch.setattr(settings, "legal_lex_v1_rerank", "on")
    plant(db, 1, QUESTION, vec((slot(QUESTION), 1.0)), status_vigensi="dicabut")
    with caplog.at_level(logging.INFO, logger=lex_served.logger.name):
        assert await search() == []
    assert wired.reranked == []
    assert rerank_lines(caplog) == ["legal_lex_v1 rerank=skipped pool=0 moved=0 ms=0"]


async def test_a_pool_of_one_serves_it_and_calls_no_rerank(db, wired, monkeypatch, caplog):
    monkeypatch.setattr(settings, "legal_lex_v1_rerank", "on")
    plant(db, 1, QUESTION, vec((slot(QUESTION), 1.0)), document_id="ONE")
    with caplog.at_level(logging.INFO, logger=lex_served.logger.name):
        hits = await search()
    assert ids(hits) == ["ONE"] and wired.reranked == []
    assert rerank_lines(caplog) == ["legal_lex_v1 rerank=skipped pool=1 moved=0 ms=0"]


async def test_a_busy_or_broken_pool_query_raises_as_today_and_writes_no_line(
    db, wired, monkeypatch, caplog
):
    monkeypatch.setattr(settings, "legal_lex_v1_rerank", "on")
    world(db)
    monkeypatch.setattr(lex_served, "_ready_ok", True)
    held = [lex_served._SLOTS.acquire(blocking=False) for _ in range(2)]
    assert all(held)
    try:
        with caplog.at_level(logging.INFO, logger=lex_served.logger.name):
            with pytest.raises(lex_served.LexBusy):
                await search()
    finally:
        for _ in held:
            lex_served._SLOTS.release()

    class Broken:
        def query_points(self, *args, **kwargs):
            raise RuntimeError("qdrant down")

    monkeypatch.setattr(lex_served, "_reader", lambda cfg: Broken())
    with caplog.at_level(logging.INFO, logger=lex_served.logger.name):
        with pytest.raises(RuntimeError):
            await search()
    assert rerank_lines(caplog) == [] and wired.reranked == []


@pytest.mark.parametrize("passing", [True, False])
async def test_the_key_goes_only_into_the_header_never_into_a_log(
    db, wired, monkeypatch, caplog, passing
):
    sentinel = "sk-sentinel-QW7RT2"  # pragma: allowlist secret
    monkeypatch.setattr(settings, "legal_lex_v1_rerank", "on")
    monkeypatch.setattr(settings, "voyage_api_key", SecretStr(sentinel))
    monkeypatch.setattr(lex_served, "_provider", REAL_PROVIDER)
    world(db)
    seen = []

    async def handler(request):
        seen.append((request.url.path, request.headers.get("authorization")))
        return await wired.handler(request)

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        functools.partial(REAL_ASYNC_CLIENT, transport=httpx.MockTransport(handler)),
    )
    wired.rerank = (
        _rows() if passing else (lambda body: httpx.Response(500, json={"detail": sentinel}))
    )
    with caplog.at_level(logging.DEBUG):
        hits = await search()
    assert hits
    assert [path.rsplit("/", 1)[-1] for path, _ in seen] == ["embeddings", "rerank"]
    assert all(auth == f"Bearer {sentinel}" for _, auth in seen)
    assert rerank_lines(caplog) and all(
        sentinel not in r.getMessage() and QUESTION not in r.getMessage() for r in caplog.records
    )


async def test_a_pool_of_a_hundred_is_sent_whole_and_served_in_rerank_order(db, wired, monkeypatch):
    monkeypatch.setattr(settings, "legal_lex_v1_rerank", "on")
    assert lex_served.RERANK_POOL == 100
    world(db, n=100)
    wanted = list(reversed(range(100)))
    wired.rerank = lambda body: rows_response(
        [{"index": i, "relevance_score": 1.0 + n} for n, i in enumerate(wanted[::-1])][::-1]
    )
    hits = await search(limit=100)
    assert query_limits(wired) == (100, [300, 300])
    pool = pool_points(wired)
    assert len(pool) == 100
    (body,) = wired.reranked
    assert len(body["documents"]) == 100 and body["top_k"] == 100
    assert [h["id"] for h in hits] == [str(pool[i].id) for i in wanted]


async def test_slow_rerank_cannot_consume_the_served_pool(db, wired, monkeypatch, caplog):
    """The optional sort must yield to the caller before the outer timeout fires."""
    from backend.services.rag.agentic import lex_scope

    monkeypatch.setattr(settings, "legal_lex_v1_rerank", "on")
    monkeypatch.setattr(lex_scope, "SERVE_TIMEOUT_SECONDS", 1.0)
    world(db)
    cancelled = asyncio.Event()

    async def slow(_body):
        try:
            await asyncio.sleep(4)
        finally:
            cancelled.set()

    wired.rerank = slow
    with caplog.at_level(logging.INFO, logger=lex_served.logger.name):
        hits, reason = await lex_scope.fetch(QUESTION, 5)
    assert reason == "none"
    assert hits == lex_served._format(pool_points(wired)[:5])
    assert cancelled.is_set()
    assert warnings_of(caplog) == ["legal_lex_v1 rerank failed: TimeoutError"]


async def test_no_rerank_call_when_only_the_return_margin_remains(db, wired, monkeypatch):
    monkeypatch.setattr(settings, "legal_lex_v1_rerank", "on")
    world(db)
    hits = await lex_served.served_search(
        QUESTION, 5, on=ON, cfg=settings, deadline=asyncio.get_running_loop().time()
    )
    assert hits == lex_served._format(pool_points(wired)[:5])
    assert wired.reranked == []


# --- `own`: our reranker, a service on our hardware ----------------------------------------

OWN_TOKEN = "sentinel-QX41ZV"  # pragma: allowlist secret


@pytest.fixture
def own(wired, monkeypatch):
    """`wired` with the setting `own`; `own.answer(body)` is what the service responds."""
    monkeypatch.setattr(settings, "legal_lex_v1_rerank", "own")
    monkeypatch.setattr(settings, "legal_lex_v1_rerank_url", "https://own.example")
    monkeypatch.setattr(settings, "legal_lex_v1_rerank_token", SecretStr(OWN_TOKEN))
    wired.asked = []
    wired.answer = lambda body: httpx.Response(
        200, json={"order": list(range(len(body["documents"])))[::-1]}
    )

    async def handler(request):
        assert (request.method, str(request.url)) == ("POST", "https://own.example/v1/rerank")
        assert request.headers["authorization"] == f"Bearer {OWN_TOKEN}"
        body = json.loads(request.content)
        wired.asked.append(body)
        response = wired.answer(body)
        return await response if inspect.isawaitable(response) else response

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        functools.partial(REAL_ASYNC_CLIENT, transport=httpx.MockTransport(handler)),
    )
    # The embedding keeps the plain client of `wired`.
    monkeypatch.setattr(
        lex_served,
        "_provider",
        lambda cfg: REAL_ASYNC_CLIENT(
            base_url=BASE_URL, transport=httpx.MockTransport(wired.handler)
        ),
    )
    return wired


async def test_own_reorders_the_head_of_the_merged_pool(db, own, monkeypatch, caplog):
    monkeypatch.setattr(lex_served, "OWN_DEPTH", 4)
    monkeypatch.setattr(lex_served, "OWN_CHARS", 12)
    two_lists(db)  # merged order: D0 D5 D1 D2 D3 D4
    own.answer = lambda body: httpx.Response(200, json={"order": [2, 0, 3, 1]})
    with caplog.at_level(logging.INFO, logger=lex_served.logger.name):
        hits = await search(limit=6)
    assert served_ids(hits) == ["D1", "D0", "D2", "D5", "D3", "D4"]
    texts = ["alfa0 beta0", QUESTION[:12], "alfa1 beta1", "alfa2 beta2"]
    assert own.asked == [{"question": QUESTION, "documents": texts}]  # the bare question
    assert hits[3]["text"] == f"{QUESTION} pasal"  # cut for the service only
    assert own.reranked == []  # nothing paid
    (line,) = rerank_lines(caplog)
    assert re.fullmatch(r"legal_lex_v1 rerank=own pool=6 moved=4 ms=\d+", line)
    assert warnings_of(caplog) == []


async def test_own_sends_thirty_passages_of_a_pool_of_a_hundred(db, own, monkeypatch):
    world(db, n=100)
    monkeypatch.setattr(settings, "legal_lex_v1_rerank", "merge")
    merged = served_ids(await search(limit=100))
    monkeypatch.setattr(settings, "legal_lex_v1_rerank", "own")
    hits = await search(limit=100)
    assert (lex_served.OWN_DEPTH, lex_served.OWN_CHARS) == (30, 2400)  # as measured
    (body,) = own.asked
    assert len(body["documents"]) == 30 and len(hits) == 100
    assert served_ids(hits) == merged[:30][::-1] + merged[30:]


OWN_FAILURES = {
    "http_500": lambda body: httpx.Response(500),
    "http_503_busy": lambda body: httpx.Response(503),
    "redirect": lambda body: httpx.Response(302, headers={"location": "https://other.example"}),
    "transport": _raise_connect,
    "not_json": _raw("not json"),
    "no_order": _raw("{}"),
    "null_order": _raw('{"order": null}'),
    "short_order": _raw('{"order": [0, 1, 2, 3, 4, 5, 6]}'),
    "repeated_place": _raw('{"order": [0, 1, 2, 3, 4, 5, 6, 6]}'),
    "place_out_of_range": _raw('{"order": [0, 1, 2, 3, 4, 5, 6, 8]}'),
    "bool_place": _raw('{"order": [0, true, 2, 3, 4, 5, 6, 7]}'),
    "text_place": _raw('{"order": [0, "1", 2, 3, 4, 5, 6, 7]}'),
    "too_long": _raw('{"order": [7, 6, 5, 4, 3, 2, 1, 0]}' + " " * 5000),
    "too_deep": _raw("[" * 4000),
    "compressed": lambda body: httpx.Response(
        200,
        headers={"content-encoding": "gzip"},
        content=gzip.compress(b'{"order": [7, 6, 5, 4, 3, 2, 1, 0]}'),
    ),
}


@pytest.mark.parametrize("failure", sorted(OWN_FAILURES))
async def test_a_failure_of_own_serves_what_merge_serves(db, own, monkeypatch, caplog, failure):
    world(db)
    own.answer = OWN_FAILURES[failure]
    with caplog.at_level(logging.DEBUG):
        hits = await search()
    assert len(own.asked) == 1
    (warning,) = warnings_of(caplog)
    assert re.fullmatch(r"legal_lex_v1 rerank failed: [A-Za-z_][A-Za-z0-9_]*", warning)
    (line,) = rerank_lines(caplog)
    assert re.fullmatch(r"legal_lex_v1 rerank=failed pool=8 moved=0 ms=\d+", line)
    for record in caplog.records:
        assert OWN_TOKEN not in record.getMessage() and QUESTION not in record.getMessage()
    monkeypatch.setattr(settings, "legal_lex_v1_rerank", "merge")
    assert hits == await search()


@pytest.mark.parametrize("missing", ["legal_lex_v1_rerank_url", "legal_lex_v1_rerank_token"])
async def test_own_without_its_address_or_token_serves_merge(db, own, monkeypatch, caplog, missing):
    world(db)
    monkeypatch.setattr(settings, missing, None)
    with caplog.at_level(logging.INFO, logger=lex_served.logger.name):
        hits = await search()
    assert own.asked == [] and warnings_of(caplog) == ["legal_lex_v1 rerank failed: LexError"]
    monkeypatch.setattr(settings, "legal_lex_v1_rerank", "merge")
    assert hits == await search()


async def test_a_slow_own_reranker_serves_merge_inside_the_callers_budget(
    db, own, monkeypatch, caplog
):
    from backend.services.rag.agentic import lex_scope

    monkeypatch.setattr(lex_scope, "SERVE_TIMEOUT_SECONDS", 1.0)
    world(db)

    async def slow(_body):
        await asyncio.sleep(5)

    own.answer = slow
    with caplog.at_level(logging.INFO, logger=lex_served.logger.name):
        hits, reason = await lex_scope.fetch(QUESTION, 5)
    assert reason == "none"
    assert warnings_of(caplog) == ["legal_lex_v1 rerank failed: TimeoutError"]
    monkeypatch.setattr(settings, "legal_lex_v1_rerank", "merge")
    assert (hits, "none") == await lex_scope.fetch(QUESTION, 5)


@pytest.fixture
def reads(monkeypatch):
    """Every read of the certificates: `reads.before()` runs inside each, `reads.by` has its thread."""
    lex_served._own_tls.cache_clear()
    real, seen = certifi.where, SimpleNamespace(by=[], before=lambda: None)

    def where():
        seen.by.append(threading.current_thread().name)
        seen.before()
        return real()

    monkeypatch.setattr(certifi, "where", where)
    yield seen
    lex_served._own_tls.cache_clear()


async def test_certificates_are_read_once_on_their_own_thread_and_only_for_own(
    db, own, reads, monkeypatch, caplog
):
    world(db)
    go = threading.Event()
    reads.before = lambda: go.wait(5)
    monkeypatch.setattr(settings, "legal_lex_v1_rerank", "merge")
    merged = await search()
    assert reads.by == []
    monkeypatch.setattr(settings, "legal_lex_v1_rerank", "own")
    monkeypatch.setattr(lex_served, "OWN_TIMEOUT_SECONDS", 0.05)
    with caplog.at_level(logging.INFO, logger=lex_served.logger.name):
        late = await asyncio.wait_for(asyncio.gather(*(search() for _ in range(2))), 2)
    assert late == [merged, merged] and own.asked == []
    assert warnings_of(caplog) == ["legal_lex_v1 rerank failed: TimeoutError"] * 2
    go.set()
    monkeypatch.setattr(lex_served, "OWN_TIMEOUT_SECONDS", 3.5)
    assert served_ids(await search()) != served_ids(merged) and len(own.asked) == 1
    assert len(reads.by) == 1 and reads.by[0].startswith("lex-own-tls")


async def test_a_failed_read_of_the_certificates_is_tried_again(db, own, reads, caplog):
    world(db)

    def first_fails():
        if len(reads.by) == 1:
            raise OSError("no certificates")

    reads.before = first_fails
    with caplog.at_level(logging.INFO, logger=lex_served.logger.name):
        await search()
        assert own.asked == [] and warnings_of(caplog) == ["legal_lex_v1 rerank failed: OSError"]
        await search()
    assert len(own.asked) == 1 and len(reads.by) == 2


async def test_nothing_of_the_environment_reaches_the_own_client(own, monkeypatch, tmp_path):
    for name in ("SSL_CERT_DIR", "SSL_CERT_FILE", "SSLKEYLOGFILE"):
        monkeypatch.setenv(name, str(tmp_path / "x"))
    monkeypatch.setenv("HTTPS_PROXY", "https://proxy.example")
    lex_served._own_tls.cache_clear()
    tls = lex_served._own_tls()
    assert tls.cert_store_stats()["x509_ca"] > 50  # read already, not looked up in a handshake
    assert (tls.verify_mode, tls.check_hostname) == (ssl.CERT_REQUIRED, True)
    assert tls.keylog_filename is None and not (tmp_path / "x").exists()

    def read_again(*args, **kwargs):
        raise AssertionError("certificates read on the event loop")

    monkeypatch.setattr(httpx, "AsyncClient", REAL_ASYNC_CLIENT)
    monkeypatch.setattr(ssl, "create_default_context", read_again)
    async with lex_served._own_client(settings, tls) as client:
        assert client.headers["accept-encoding"] == "identity"
        assert client.trust_env is False  # no proxy, which would read its own


async def test_the_end_of_line_of_a_token_file_is_dropped(db, own, monkeypatch):
    world(db)
    monkeypatch.setattr(settings, "legal_lex_v1_rerank_token", SecretStr(OWN_TOKEN + "\n"))
    await search()
    assert len(own.asked) == 1  # `own` compares the header


@pytest.mark.parametrize("bad", ["", " ", "a b", "a\nb", "a\x00b", "è"])
async def test_a_malformed_token_never_reaches_the_http_library(db, own, monkeypatch, caplog, bad):
    world(db)
    monkeypatch.setattr(settings, "legal_lex_v1_rerank_token", SecretStr(OWN_TOKEN + bad + "z"))
    if not bad.strip():
        monkeypatch.setattr(settings, "legal_lex_v1_rerank_token", SecretStr(bad))
    with caplog.at_level(logging.DEBUG):
        await search()
    assert own.asked == [] and warnings_of(caplog) == ["legal_lex_v1 rerank failed: LexError"]
    assert all(OWN_TOKEN not in record.getMessage() for record in caplog.records)


async def test_a_failure_of_own_keeps_the_merge_order_and_not_the_rrf_one(db, own):
    two_lists(db)
    own.answer = OWN_FAILURES["http_500"]
    assert served_ids(await search(limit=6)) == ["D0", "D5", "D1", "D2", "D3", "D4"]


async def test_a_cancelled_question_stays_cancelled(db, own):
    world(db)
    asked = asyncio.Event()

    async def never(_body):
        asked.set()
        await asyncio.Event().wait()

    own.answer = never
    task = asyncio.create_task(search())
    await asyncio.wait_for(asked.wait(), 2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


@pytest.mark.parametrize("n", [0, 1])
async def test_a_pool_of_none_or_one_is_not_sent(db, own, n):
    world(db, n=n)
    assert len(await search()) == n and own.asked == []


@pytest.mark.parametrize("base", ["https://own.example/", "https://own.example"])
async def test_the_address_may_end_with_a_slash(db, own, monkeypatch, base):
    world(db)
    monkeypatch.setattr(settings, "legal_lex_v1_rerank_url", base)
    await search()
    assert len(own.asked) == 1  # `own` compares the whole address


async def test_the_limit_of_own_holds_without_a_caller_deadline(db, own, monkeypatch, caplog):
    world(db)
    assert lex_served.OWN_TIMEOUT_SECONDS == 3.5
    monkeypatch.setattr(lex_served, "OWN_TIMEOUT_SECONDS", 0.1)

    class Drops(httpx.AsyncByteStream):
        async def __aiter__(self):
            while True:  # each part comes in time, the whole never does
                await asyncio.sleep(0.02)
                yield b" "

    own.answer = lambda body: httpx.Response(200, stream=Drops())
    with caplog.at_level(logging.INFO, logger=lex_served.logger.name):
        await asyncio.wait_for(search(), 2)
    assert warnings_of(caplog) == ["legal_lex_v1 rerank failed: TimeoutError"]


async def test_an_encoded_answer_is_refused_unread_and_a_long_one_is_read_no_further(db, own):
    world(db)
    read = []

    class Parts(httpx.AsyncByteStream):
        async def __aiter__(self):
            for i in range(100):
                read.append(i)
                yield b" " * 1000

    own.answer = lambda body: httpx.Response(
        200, headers={"content-encoding": "gzip"}, stream=Parts()
    )
    await search()
    assert len(own.asked) == 1 and read == []
    own.answer = lambda body: httpx.Response(200, stream=Parts())
    await search()
    assert len(own.asked) == 2 and read == [0, 1, 2, 3, 4]


def test_the_own_token_is_left_out_of_dumps_and_repr(own):
    assert settings.legal_lex_v1_rerank_token.get_secret_value() == OWN_TOKEN
    assert "legal_lex_v1_rerank_token" not in settings.model_dump()
    assert "legal_lex_v1_rerank_token" not in repr(settings) and OWN_TOKEN not in repr(settings)
