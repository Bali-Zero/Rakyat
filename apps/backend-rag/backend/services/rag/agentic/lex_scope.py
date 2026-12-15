"""Request scope, supersedes map and log line for the served `legal_lex_v1` retrieval."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections.abc import AsyncIterator, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date
from importlib import import_module
from pathlib import Path
from typing import Literal

from backend.app.core.config import settings
from backend.core.collection_registry import canonicalize_collection_name

logger = logging.getLogger(__name__)

Mode = Literal["off", "founder", "on"]
Rule = Literal["merge", "share"]
FOUNDER_ROLES = ("Founder", "admin")
SERVE_TIMEOUT_SECONDS = 6.0
WARM_TIMEOUT_SECONDS = 10.0
# The `share` rule receives the whole reranked pool, so it must equal `lex_served.RERANK_POOL`
# (lex_served is imported lazily here, so it is not imported at module level to compare).
SHARE_LIMIT = 100
# A PP 28/2025 annex chunk carries this payload domain: a Lampiran I row, one chunk per KBLI row and
# scale band, whose text head names the code; or a Lampiran II-IV chunk, whose head names none.
# Two annex rows in the share positions pushed the norms' articles out (release 5, 2026-12-03);
# the bands of one row count as that one row (2026-12-04).
ANNEX_DOMAIN = "kbli"
ANNEX_CAP = 1
# Lex hits the `share` rule may add right after the legal positions, on top of those positions.
SHARE_EXTRA_MAX = 3
_ANNEX_CODE = re.compile(r"KBLI (\d{5})")

_allowed: ContextVar[bool] = ContextVar("legal_lex_v1_allowed", default=False)
_bad_mode_logged = False
_bad_rule_logged = False
_bad_extra_logged = False
_supersedes: Mapping[str, frozenset[str]] | None = None


def mode() -> Mode:
    global _bad_mode_logged
    value = str(settings.legal_lex_v1_mode).strip().lower()
    if value in ("off", "founder", "on"):
        return value  # type: ignore[return-value]
    if not _bad_mode_logged:
        _bad_mode_logged = True
        logger.warning("legal_lex_v1: unknown mode, serving off")
    return "off"


def federated_rule() -> Rule:
    """How lex hits enter a federated call: `merge` by score (PR-2) or `share` the legal positions."""
    global _bad_rule_logged
    value = str(settings.legal_lex_v1_federated).strip().lower()
    if value in ("merge", "share"):
        return value  # type: ignore[return-value]
    if not _bad_rule_logged:
        _bad_rule_logged = True
        logger.warning("legal_lex_v1: unknown federated rule, serving merge")
    return "merge"


def share_extra() -> int:
    """`LEGAL_LEX_V1_SHARE_EXTRA`: an integer in 0..3; anything else serves 0, logged once."""
    global _bad_extra_logged
    try:
        value = int(str(settings.legal_lex_v1_share_extra).strip())
    except ValueError:
        value = -1
    if 0 <= value <= SHARE_EXTRA_MAX:
        return value
    if not _bad_extra_logged:
        _bad_extra_logged = True
        logger.warning("legal_lex_v1: bad share_extra, serving 0")
    return 0


@contextmanager
def lex_request(current_user: object) -> Iterator[bool]:
    current = mode()
    if current != "founder":
        yield current == "on"
        return
    allowed = isinstance(current_user, dict) and current_user.get("role") in FOUNDER_ROLES
    token = _allowed.set(allowed)
    try:
        yield allowed
    finally:
        try:
            _allowed.reset(token)
        except ValueError:
            _allowed.set(False)


async def _scoped(stream: AsyncIterator, current_user: object) -> AsyncIterator:
    # The scope is held only while the wrapped generator runs one step: it is never suspended
    # inside a `with`, so there is no scope left behind when a consumer stops early.
    try:
        while True:
            with lex_request(current_user):
                try:
                    event = await stream.__anext__()
                except StopAsyncIteration:
                    return
            yield event
    finally:
        await stream.aclose()


def scoped_stream(stream: AsyncIterator, current_user: object) -> AsyncIterator:
    """Run each step of an orchestrator stream inside `lex_request`; a no-op unless `founder`."""
    return _scoped(stream, current_user) if mode() == "founder" else stream


def lex_allowed() -> bool:
    current = mode()
    return current == "on" or (current == "founder" and _allowed.get())


def _validated(data: object) -> dict[str, frozenset[str]]:
    from backend.services.rag import lex_v1

    if not isinstance(data, dict) or not all(
        isinstance(k, str) and isinstance(v, list) and all(isinstance(x, str) for x in v)
        for k, v in data.items()
    ):
        raise lex_v1.LexError("supersedes file must map canonical id to a list of old ids")
    return {k: frozenset(v) for k, v in data.items()}


def _loaded_path_and_sha() -> tuple[str, str] | None:
    path, sha = settings.legal_lex_v1_supersedes, settings.legal_lex_v1_supersedes_sha256
    return (path, sha) if path and sha else None


async def superseded_ids() -> Mapping[str, frozenset[str]]:
    """Canonical id -> old ids it replaces. File outcomes are cached once; never raises."""
    global _supersedes
    if _supersedes is not None:
        return _supersedes
    from backend.services.rag import lex_served, lex_v1

    mapping: dict[str, frozenset[str]] = {}
    failure: str | None = None
    pinned = _loaded_path_and_sha()
    if pinned is None:
        failure = "path or sha unset"
    else:
        try:
            raw = await lex_served.io(lex_v1.read_pinned, Path(pinned[0]), pinned[1])
            mapping = _validated(json.loads(raw.decode("utf-8")))
        except lex_served.LexBusy:
            return {}
        except FileNotFoundError:
            failure = "file missing"
        except lex_v1.LexError as error:
            failure = str(error)
        except Exception as error:
            failure = type(error).__name__
    if _supersedes is None:
        _supersedes = mapping
        if failure is None:
            logger.info(
                "legal_lex_v1 supersedes loaded canonicals=%d old_ids=%d",
                len(mapping),
                sum(len(v) for v in mapping.values()),
            )
        else:
            logger.warning("legal_lex_v1 supersedes unavailable: %s", failure)
    return _supersedes


def fetch_limit(single: bool, top_k: int, share_rule: bool) -> int:
    """Lex hits to fetch: `min(5, top_k)` for one target, the whole pool under `share`, else 5."""
    if single:
        return min(5, top_k)
    return SHARE_LIMIT if share_rule else 5


async def fetch(question: str, limit: int) -> tuple[list[dict], str]:
    """Lex hits and the fallback kind (`none` when hits came back); never raises on failure."""
    try:
        from backend.services.rag import lex_served

        try:
            async with asyncio.timeout(SERVE_TIMEOUT_SECONDS) as budget:
                hits = await lex_served.served_search(
                    question, limit, on=date.today(), cfg=settings, deadline=budget.when()
                )
        except lex_served.LexBusy:
            return [], "busy"
    except TimeoutError:
        return [], "timeout"
    except Exception as error:
        logger.warning("legal_lex_v1 served failed: %s", type(error).__name__)
        return [], "error"
    return (hits, "none") if hits else ([], "empty")


async def warm() -> None:
    """Pay at start-up what the first served call pays once: imports, ready check, supersedes map.

    Never raises: after a failure the first question pays, as it did before this existed.
    """
    if mode() == "off":
        return
    start = time.monotonic()
    try:
        async with asyncio.timeout(WARM_TIMEOUT_SECONDS):
            lex_served = await asyncio.to_thread(import_module, "backend.services.rag.lex_served")
            await lex_served.warm(settings)
            await superseded_ids()
    except Exception as error:
        logger.warning("legal_lex_v1 warm=failed: %s", type(error).__name__)
        return
    logger.info("legal_lex_v1 warm=ok ms=%d", round((time.monotonic() - start) * 1000))


async def old_copy_ids(hits: list[dict]) -> frozenset[str]:
    """Old ids replaced by the canonical norms among the lex hits (and only those)."""
    returned = {(h.get("metadata") or {}).get("document_id") for h in hits}
    try:
        async with asyncio.timeout(SERVE_TIMEOUT_SECONDS):
            mapping = await superseded_ids()
    except Exception:
        # A slow or broken read drops nothing for this call; nothing is cached by it.
        return frozenset()
    old: set[str] = set()
    for canonical in returned:
        old |= mapping.get(canonical, frozenset())
    return frozenset(old)


def is_old_copy(chunk: object, old: frozenset[str]) -> bool:
    if not old or not isinstance(chunk, dict):
        return False
    if canonicalize_collection_name(chunk.get("_source_collection", "")) != "legal_unified":
        return False
    metadata = chunk.get("metadata") or {}
    for field in ("document_id", "chapter_id", "id"):
        if metadata.get(field):
            return str(metadata[field]) in old
    return False


def _text_head(chunk: object) -> str:
    text = chunk.get("text", "") if isinstance(chunk, dict) else getattr(chunk, "text", "")
    return text[:100]


def _is_legal_unified(chunk: object) -> bool:
    return (
        isinstance(chunk, dict)
        and canonicalize_collection_name(chunk.get("_source_collection", "")) == "legal_unified"
    )


def _is_lex(chunk: object) -> bool:
    return isinstance(chunk, dict) and chunk.get("_source_collection") == "legal_lex_v1"


def _is_annex_row(chunk: object) -> bool:
    return _is_lex(chunk) and (chunk.get("metadata") or {}).get("domain") == ANNEX_DOMAIN


def _annex_key(chunk: dict) -> tuple[str, str] | None:
    """(document, KBLI code) of an annex chunk; None when its text head names no code."""
    match = _ANNEX_CODE.search(_text_head(chunk))
    if match is None:
        return None
    return str((chunk.get("metadata") or {}).get("document_id")), match.group(1)


def _admit(item: object, seen: set[str], rows: list[tuple[str, str] | None]) -> bool:
    """Dedupe by text head and apply the annex cap; records an admitted item in `seen`/`rows`."""
    head = _text_head(item)
    if head in seen:
        return False
    if _is_annex_row(item):
        row = _annex_key(item)  # type: ignore[arg-type]
        if row is None or row not in rows:
            if len(rows) >= ANNEX_CAP:
                return False
            rows.append(row)
    seen.add(head)
    return True


def share_positions(
    base: list, top_k: int, lex_hits: list[dict], old: frozenset[str], extra: int = 0
) -> tuple[list, int, int]:
    """The `share` rule: the `legal_unified` positions of `base[:top_k]` go to the lex hits.

    `base` is the mode-off list (deduped, score-sorted, no lex, nothing dropped). Every other
    position keeps its chunk; a position left when nothing can fill it is removed. Lex annex
    chunks of at most `ANNEX_CAP` rows fill positions: a further band of a row already in passes,
    a chunk of any other row (or one whose head names no code) is skipped for the next candidate.
    With `extra` > 0, up to that many further lex hits (never a `legal_unified` leftover) follow
    the last legal position, under the same dedupe and annex cap, so the list may reach
    `top_k + extra`. When no position of `base[:top_k]` is `legal_unified` and `extra` > 0, the
    list is `top` untouched followed by up to `extra` lex hits (same dedupe and annex cap); with
    `extra` = 0 it is `top` exactly. Returns (chunks, slots, dropped); `slots` counts the legal positions.
    """
    top = base[:top_k]
    dropped = sum(1 for chunk in base if is_old_copy(chunk, old))
    slots = [i for i, chunk in enumerate(top) if _is_legal_unified(chunk)]
    if not slots:
        tail: list = []
        if extra > 0:
            seen_top = {_text_head(chunk) for chunk in top}
            rows_top: list[tuple[str, str] | None] = []
            for item in lex_hits:
                if len(tail) >= extra:
                    break
                if _is_lex(item) and _admit(item, seen_top, rows_top):
                    tail.append(item)
        return [*top, *tail], 0, dropped
    at_slot = set(slots)
    seen = {_text_head(chunk) for i, chunk in enumerate(top) if i not in at_slot}
    fill: list = []
    rows: list[tuple[str, str] | None] = []
    candidates = [
        *lex_hits,
        *(c for c in base if _is_legal_unified(c) and not is_old_copy(c, old)),
    ]
    for item in candidates:
        if _admit(item, seen, rows):
            fill.append(item)
    extras = [item for item in fill[len(slots) : len(slots) + max(extra, 0)] if _is_lex(item)]
    chunks, taken = [], 0
    for i, chunk in enumerate(top):
        if i not in at_slot:
            chunks.append(chunk)
        elif taken < len(fill):
            chunks.append(fill[taken])
            taken += 1
        if i == slots[-1]:
            chunks.extend(extras)
    return chunks, len(slots), dropped


def log_attempt(
    *,
    scope: str,
    hits: int,
    dropped: int,
    chunks: list,
    fallback: str,
    slots: int | None = None,
) -> None:
    lead = kept = 0
    if fallback == "none":
        flags = [
            isinstance(c, dict) and c.get("_source_collection") == "legal_lex_v1" for c in chunks
        ]
        kept = sum(flags)
        lead = next((i for i, flag in enumerate(flags) if not flag), len(flags))
    line = "legal_lex_v1 served mode=%s scope=%s hits=%d dropped=%d lead=%d kept=%d fallback=%s"
    args: list[object] = [mode(), scope, hits, dropped, lead, kept, fallback]
    if slots is not None:
        line += " slots=%d"
        args.append(slots)
    logger.info(line, *args)
