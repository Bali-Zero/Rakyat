"""Serve `legal_lex_v1` hits to the legal vector search, behind `LEGAL_LEX_V1_MODE`.

Same query as `lex_v1.search`, but through a dedicated bounded worker pool and a process-wide
read-only Qdrant client; the Voyage client is built per call. Nothing here runs unless
`agentic.lex_scope` allows the request. `LEGAL_LEX_V1_RERANK` picks what orders the hits: `off`
serves Qdrant's RRF order; `merge` reorders a larger RRF pool by a weighted merge of the dense
and word ranks, with no rerank call; `own` has our own reranker, a service on our hardware behind
`LEGAL_LEX_V1_RERANK_URL`, reorder the head of the merged pool; `on` has Voyage `rerank-3` order the
RRF pool under a fixed instruction (the embedding still reads the bare question). Any failure of a
rerank call serves the pool in the order it had.
"""

from __future__ import annotations

import asyncio
import functools
import json
import logging
import math
import re
import ssl
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from typing import Any, Literal

import certifi
import httpx
from qdrant_client import models

from backend.core import score_provenance
from backend.core.qdrant_library import QdrantClient
from backend.services.misc.result_formatter import format_search_results
from backend.services.rag import lex_v1
from backend.services.rag.voyage_public import BASE_URL, ordered_data
from backend.services.rag.voyage_shadow import LegalSparseV1

logger = logging.getLogger(__name__)

QDRANT_TIMEOUT_SECONDS = 3
VOYAGE_TIMEOUT_SECONDS = 3.0
RERANK_MODEL = "rerank-3"
RERANK_POOL = 100
# With the pool of 100, 2 of 44 live reranks hit a 2.0 s budget (live run 2026-12-01); the whole
# served call must still end inside `lex_scope.SERVE_TIMEOUT_SECONDS`.
RERANK_TIMEOUT_SECONDS = 3.0
# Leave time for HTTP cleanup and formatting the RRF hits when embedding
# and retrieval have already used most of the caller's serving budget.
_RERANK_RETURN_MARGIN = 0.25
# Prepended to the question for the rerank call only. Measured with the pool of 100 against the
# pool of 50 without it on 136 eval cases: blind A/B 12 better, 3 worse, 21 tie.
RERANK_INSTRUCTION = (
    "Instruct: The question comes from a foreign investor or expatriate in Indonesia (ordinary "
    "company such as a PT PMA, visas and stay permits, tax, property, employment). Rank first the "
    "provisions that directly answer the question for that ordinary situation. Rank lower "
    "provisions that apply only to a specialised regulated sector or entity (banks, payment system "
    "providers, insurers, pension or social security programmes, migrant-worker placement "
    "agencies, state-owned enterprises) unless the question is about that sector.\n"
    "Query: "
)
# `merge`: a hit at place p (from 0) of a list earns weight / (MERGE_K + p); the dense list counts
# four times the word list. Merged here because Qdrant takes RRF weights only from server 1.17.
# On 125 recorded questions against the RRF order: right law in the first two 88 against 80,
# article nDCG@10 0.452 against 0.407 (76 with an article label).
MERGE_WEIGHTS = (4.0, 1.0)
MERGE_K = 10
# `own`: the service reads the first OWN_DEPTH hits of the merged pool, each cut at OWN_CHARS, and
# answers their new order; the hits behind them keep their places. The time limit only interrupts
# waiting, so little runs on the event loop around it: the certificates are read once in a process,
# on a thread of their own, and the answer is taken unencoded and up to OWN_ANSWER_BYTES.
OWN_DEPTH = 30
OWN_CHARS = 2400
OWN_TIMEOUT_SECONDS = 3.5
OWN_ANSWER_BYTES = 4096  # thirty places are about 100 bytes
_OWN_TLS_POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix="lex-own-tls")

_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="lex-v1")
_SLOTS = threading.BoundedSemaphore(2)
_db: QdrantClient | None = None
_db_lock = threading.Lock()
_ready_ok = False
_rerank_warned = False
# Query tokenizing keeps no state (only document scoring reads `avg_doc_length`).
_TOKENIZER = LegalSparseV1()


class LexBusy(RuntimeError):
    """Every worker slot is taken; the caller falls back to the baseline."""


async def io(func, *args):
    """Run a blocking call on the dedicated pool; the slot is held until the worker exits."""
    if not _SLOTS.acquire(blocking=False):
        raise LexBusy("lex workers busy")
    try:
        future = _POOL.submit(func, *args)
    except BaseException:
        _SLOTS.release()
        raise
    future.add_done_callback(lambda _: _SLOTS.release())
    return await asyncio.wrap_future(future)


def _reader(cfg) -> QdrantClient:
    global _db
    with _db_lock:
        if _db is None:
            _db = QdrantClient(
                url=cfg.qdrant_url,
                api_key=cfg.qdrant_api_key,
                timeout=QDRANT_TIMEOUT_SECONDS,
                check_compatibility=False,
            )
        return _db


def _provider(cfg) -> httpx.AsyncClient:
    if cfg.voyage_api_key is None:
        raise lex_v1.LexError("no voyage key")
    return httpx.AsyncClient(  # golden-rule-10-exempt: the caller enters it with async with
        base_url=BASE_URL,
        headers={"Authorization": "Bearer " + cfg.voyage_api_key.get_secret_value()},
        timeout=VOYAGE_TIMEOUT_SECONDS,
        follow_redirects=False,
    )


def _check_ready(cfg) -> None:
    global _ready_ok
    if _ready_ok:
        return
    db = _reader(cfg)
    lex_v1.ensure_collection(db, create=False)
    ready = lex_v1.read_marker(db, None, 0)
    if ready is None or ready.get("kind") != "ready" or ready.get("contract") != lex_v1.CONTRACT:
        raise lex_v1.LexError("collection is not ready")
    _ready_ok = True


def _query(cfg, request: dict[str, Any], where: models.Filter, limit: int) -> list:
    return (
        _reader(cfg)
        .query_points(
            lex_v1.COLLECTION, **request, query_filter=where, limit=limit, with_payload=True
        )
        .points
    )


def _merged(cfg, request: dict[str, Any], where: models.Filter, size: int) -> list:
    """The RRF pool in weighted-merge order; ties keep the RRF order, every hit its RRF score."""
    pool, *ranked = _reader(cfg).query_batch_points(
        lex_v1.COLLECTION,
        requests=[
            models.QueryRequest(**request, filter=where, limit=size, with_payload=True),
            *(
                models.QueryRequest(query=p.query, using=p.using, filter=where, limit=p.limit)
                for p in request["prefetch"]
            ),
        ],
    )
    earned: defaultdict[Any, float] = defaultdict(float)
    for weight, branch in zip(MERGE_WEIGHTS, ranked, strict=True):
        for place, hit in enumerate(branch.points):
            earned[hit.id] += weight / (MERGE_K + place)
    return sorted(pool.points, key=lambda hit: -earned[hit.id])


def _format(hits: list) -> list[dict]:
    metadatas, texts = [], []
    for hit in hits:
        payload = dict(hit.payload or {})
        texts.append(payload.pop("text", ""))
        if not payload.get("url") and payload.get("official_url"):
            payload["url"] = payload["official_url"]
        metadatas.append(payload)
    raw = {
        "ids": [str(hit.id) for hit in hits],
        "documents": texts,
        "metadatas": metadatas,
        "distances": [1.0 - hit.score for hit in hits],
        "scores": [hit.score for hit in hits],
    }
    return format_search_results(
        raw,
        lex_v1.COLLECTION,
        score_kind=score_provenance.HYBRID_RRF_FORMATTED,
    )


async def served_search(
    question: str, limit: int, *, on: date, cfg, deadline: float | None = None
) -> list[dict]:
    """Hybrid RRF hits, formatted as the served hybrid path formats them; `[]` without sparse terms."""
    if not 0 < limit <= 100:
        raise lex_v1.LexError("limit must be from 1 to 100")
    sparse = _TOKENIZER.generate_query_sparse_vector(question)
    if not sparse["indices"]:
        return []
    mode = rerank_mode(cfg)
    if not _ready_ok:
        await io(_check_ready, cfg)
    async with _provider(cfg) as api:
        (vector,) = await lex_v1.embed_retry(api, [question], documents=False)
    where = lex_v1.eligible(on)
    size = limit if mode == "off" else max(limit, RERANK_POOL)
    request: dict[str, Any] = {
        "prefetch": [
            models.Prefetch(query=list(vector), using=lex_v1.DENSE, limit=3 * size, filter=where),
            models.Prefetch(
                query=models.SparseVector(**sparse),
                using=lex_v1.SPARSE,
                limit=3 * size,
                filter=where,
            ),
        ],
        "query": models.FusionQuery(fusion=models.Fusion.RRF),
    }
    if mode == "off":
        return _format(await io(_query, cfg, request, where, limit))
    if mode == "merge":
        pool = await io(_merged, cfg, request, where, size)
        logger.info("legal_lex_v1 rerank=merge pool=%d", len(pool))
        return _format(pool[:limit])
    own = mode == "own"
    pool = await io(_merged if own else _query, cfg, request, where, size)
    return _format(await _reranked(question, pool, limit, cfg, deadline=deadline, own=own))


def rerank_mode(cfg: Any) -> Literal["off", "merge", "own", "on"]:
    """`LEGAL_LEX_V1_RERANK`: `off`, `merge`, `own` or `on`; anything else serves `off`, logged once."""
    global _rerank_warned
    value = str(cfg.legal_lex_v1_rerank).strip().lower()
    if value in ("off", "merge", "own", "on"):
        return value  # type: ignore[return-value]
    if not _rerank_warned:
        _rerank_warned = True
        logger.warning("legal_lex_v1: unknown rerank setting, serving off")
    return "off"


def _rerank_order(response: httpx.Response, size: int) -> list[int]:
    rows = ordered_data(response, size, size, model=RERANK_MODEL)
    if response.json().get("model") != RERANK_MODEL:
        raise ValueError("unexpected provider model")
    for row in rows:
        score = row["relevance_score"]
        if type(score) not in (int, float) or not math.isfinite(score):
            raise ValueError("invalid relevance score")
    ranked = sorted(rows, key=lambda row: (-row["relevance_score"], row["index"]))
    return [row["index"] for row in ranked]


async def _paid_order(question: str, pool: list, cfg: Any) -> list[int]:
    async with _provider(cfg) as api:
        response = await api.post(
            "rerank",
            json={
                "query": RERANK_INSTRUCTION + question,
                "documents": [(hit.payload or {}).get("text", "") for hit in pool],
                "model": RERANK_MODEL,
                "top_k": len(pool),
                "return_documents": False,
                "truncation": True,
            },
        )
    return _rerank_order(response, len(pool))


@functools.cache
def _own_tls() -> ssl.SSLContext:
    """Certifi's roots, all read here: nothing from the environment and nothing left for later."""
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    tls.load_verify_locations(certifi.where())
    return tls


def _own_client(cfg: Any, tls: ssl.SSLContext) -> httpx.AsyncClient:
    url, token = cfg.legal_lex_v1_rerank_url, cfg.legal_lex_v1_rerank_token
    if not url or token is None:
        raise lex_v1.LexError("own reranker is not configured")
    bearer = token.get_secret_value().strip()
    if not re.fullmatch(r"[A-Za-z0-9._~+/=-]+", bearer):  # the HTTP library quotes a bad header
        raise lex_v1.LexError("own reranker has a malformed token")
    return httpx.AsyncClient(  # golden-rule-10-exempt: the caller enters it with async with
        base_url=url,
        headers={
            "Authorization": "Bearer " + bearer,
            "Accept-Encoding": "identity",
        },
        timeout=OWN_TIMEOUT_SECONDS,
        follow_redirects=False,
        verify=tls,
        trust_env=False,  # a proxy would read certificates of its own
    )


async def _own_order(question: str, pool: list, cfg: Any) -> list[int]:
    head = pool[:OWN_DEPTH]
    texts = [(hit.payload or {}).get("text", "")[:OWN_CHARS] for hit in head]
    tls = await asyncio.get_running_loop().run_in_executor(_OWN_TLS_POOL, _own_tls)
    body = b""
    async with (
        _own_client(cfg, tls) as api,
        api.stream(
            "POST", "/v1/rerank", json={"question": question, "documents": texts}
        ) as response,
    ):
        response.raise_for_status()
        if "content-encoding" in response.headers:
            raise ValueError("encoded answer")
        async for part in response.aiter_bytes():
            body += part
            if len(body) > OWN_ANSWER_BYTES:
                raise ValueError("answer too long")
    order = json.loads(body)["order"]
    if any(type(i) is not int for i in order) or sorted(order) != list(range(len(head))):
        raise ValueError("not an order of the passages sent")
    return order + list(range(len(head), len(pool)))


async def _reranked(
    question: str,
    pool: list,
    limit: int,
    cfg: Any,
    *,
    deadline: float | None = None,
    own: bool = False,
) -> list:
    """The `limit` pool hits the reranker puts first; the head of the pool as it came on any failure."""
    if len(pool) <= 1:
        logger.info("legal_lex_v1 rerank=skipped pool=%d moved=0 ms=0", len(pool))
        return pool[:limit]
    start = time.monotonic()
    try:
        timeout = OWN_TIMEOUT_SECONDS if own else RERANK_TIMEOUT_SECONDS
        if deadline is not None:
            remaining = deadline - asyncio.get_running_loop().time() - _RERANK_RETURN_MARGIN
            if remaining <= 0:
                logger.info("legal_lex_v1 rerank=skipped pool=%d moved=0 ms=0", len(pool))
                return pool[:limit]
            timeout = min(timeout, remaining)
        async with asyncio.timeout(timeout):
            order = await (_own_order if own else _paid_order)(question, pool, cfg)
    except Exception as error:
        ms = round((time.monotonic() - start) * 1000)
        logger.warning("legal_lex_v1 rerank failed: %s", type(error).__name__)
        logger.info("legal_lex_v1 rerank=failed pool=%d moved=0 ms=%d", len(pool), ms)
        return pool[:limit]
    ms = round((time.monotonic() - start) * 1000)
    chosen = [pool[i] for i in order][:limit]
    moved = sum(1 for i, hit in enumerate(chosen) if hit is not pool[i])
    done = "own" if own else "ok"
    logger.info("legal_lex_v1 rerank=%s pool=%d moved=%d ms=%d", done, len(pool), moved, ms)
    return chosen
