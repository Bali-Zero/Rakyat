"""Serve `legal_lex_v1` hits to the legal vector search, behind `LEGAL_LEX_V1_MODE`.

Same query as `lex_v1.search`, but through a dedicated bounded worker pool and a process-wide
read-only Qdrant client; the Voyage client is built per call. Nothing here runs unless
`agentic.lex_scope` allows the request.
"""

from __future__ import annotations

import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from typing import Any

import httpx
from qdrant_client import QdrantClient, models

from backend.core import score_provenance
from backend.services.misc.result_formatter import format_search_results
from backend.services.rag import lex_v1
from backend.services.rag.voyage_public import BASE_URL
from backend.services.rag.voyage_shadow import LegalSparseV1

QDRANT_TIMEOUT_SECONDS = 3
VOYAGE_TIMEOUT_SECONDS = 3.0

_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="lex-v1")
_SLOTS = threading.BoundedSemaphore(2)
_db: QdrantClient | None = None
_db_lock = threading.Lock()
_ready_ok = False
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


async def served_search(question: str, limit: int, *, on: date, cfg) -> list[dict]:
    """Hybrid RRF hits, formatted as the served hybrid path formats them; `[]` without sparse terms."""
    if not 0 < limit <= 100:
        raise lex_v1.LexError("limit must be from 1 to 100")
    sparse = _TOKENIZER.generate_query_sparse_vector(question)
    if not sparse["indices"]:
        return []
    if not _ready_ok:
        await io(_check_ready, cfg)
    async with _provider(cfg) as api:
        (vector,) = await lex_v1.embed_retry(api, [question], documents=False)
    where = lex_v1.eligible(on)
    request: dict[str, Any] = {
        "prefetch": [
            models.Prefetch(query=list(vector), using=lex_v1.DENSE, limit=3 * limit, filter=where),
            models.Prefetch(
                query=models.SparseVector(**sparse),
                using=lex_v1.SPARSE,
                limit=3 * limit,
                filter=where,
            ),
        ],
        "query": models.FusionQuery(fusion=models.Fusion.RRF),
    }
    return _format(await io(_query, cfg, request, where, limit))
