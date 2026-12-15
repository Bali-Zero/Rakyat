"""Serve `legal_lex_v1` hits to the legal vector search, behind `LEGAL_LEX_V1_MODE`.

Same query as `lex_v1.search`, but through a dedicated bounded worker pool and a process-wide
read-only Qdrant client; the Voyage client is built per call. Nothing here runs unless
`agentic.lex_scope` allows the request. With `LEGAL_LEX_V1_RERANK=on` a larger RRF pool is
ordered by Voyage `rerank-3` under a fixed instruction (the embedding still reads the bare
question); any failure of that call serves the pool in RRF order.
"""

from __future__ import annotations

import asyncio
import logging
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from typing import Any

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


async def warm(cfg) -> None:
    """Open the Qdrant client and run the ready check; nothing is sent to Voyage."""
    await io(_check_ready, cfg)


def _query(cfg, request: dict[str, Any], where: models.Filter, limit: int) -> list:
    return (
        _reader(cfg)
        .query_points(
            lex_v1.COLLECTION, **request, query_filter=where, limit=limit, with_payload=True
        )
        .points
    )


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
    rerank = rerank_on(cfg)
    if not _ready_ok:
        await io(_check_ready, cfg)
    async with _provider(cfg) as api:
        (vector,) = await lex_v1.embed_retry(api, [question], documents=False)
    where = lex_v1.eligible(on)
    size = max(limit, RERANK_POOL) if rerank else limit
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
    if not rerank:
        return _format(await io(_query, cfg, request, where, limit))
    pool = await io(_query, cfg, request, where, size)
    return _format(await _reranked(question, pool, limit, cfg, deadline=deadline))


def rerank_on(cfg: Any) -> bool:
    """`LEGAL_LEX_V1_RERANK`: `on` or `off`; any other value serves `off`, logged once."""
    global _rerank_warned
    value = str(cfg.legal_lex_v1_rerank).strip().lower()
    if value == "on":
        return True
    if value != "off" and not _rerank_warned:
        _rerank_warned = True
        logger.warning("legal_lex_v1: unknown rerank setting, serving off")
    return False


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


async def _reranked(
    question: str, pool: list, limit: int, cfg: Any, *, deadline: float | None = None
) -> list:
    """The `limit` pool hits `rerank-3` ranks highest; the pool's RRF head on any failure."""
    if len(pool) <= 1:
        logger.info("legal_lex_v1 rerank=skipped pool=%d moved=0 ms=0", len(pool))
        return pool[:limit]
    start = time.monotonic()
    try:
        timeout = RERANK_TIMEOUT_SECONDS
        if deadline is not None:
            remaining = deadline - asyncio.get_running_loop().time() - _RERANK_RETURN_MARGIN
            if remaining <= 0:
                logger.info("legal_lex_v1 rerank=skipped pool=%d moved=0 ms=0", len(pool))
                return pool[:limit]
            timeout = min(timeout, remaining)
        async with asyncio.timeout(timeout):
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
        order = _rerank_order(response, len(pool))
    except Exception as error:
        ms = round((time.monotonic() - start) * 1000)
        logger.warning("legal_lex_v1 rerank failed: %s", type(error).__name__)
        logger.info("legal_lex_v1 rerank=failed pool=%d moved=0 ms=%d", len(pool), ms)
        return pool[:limit]
    ms = round((time.monotonic() - start) * 1000)
    chosen = [pool[i] for i in order][:limit]
    moved = sum(1 for i, hit in enumerate(chosen) if hit is not pool[i])
    logger.info("legal_lex_v1 rerank=ok pool=%d moved=%d ms=%d", len(pool), moved, ms)
    return chosen
