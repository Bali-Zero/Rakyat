"""
AgenticRAGOrchestrator dependency.

Lazy singleton — created on first request using services from app.state.
Exposed as module-level variable for health.py backward compatibility.
"""

import asyncio
import logging
import time
from typing import Any

from fastapi import HTTPException, Request

logger = logging.getLogger(__name__)

__all__ = [
    "_agentic_rag_orchestrator",
    "get_orchestrator",
    "orchestrator_defect",
    "wait_until_started",
    "warm_orchestrator",
]

# Global orchestrator instance (lazy-loaded on first request, or eager-warmed
# at startup — see warm_orchestrator())
_agentic_rag_orchestrator = None
_orchestrator_lock = asyncio.Lock()

# A request that arrives while the background start-up is still running waits
# this long for it; after that it is refused with 503 and the caller retries.
_STARTUP_WAIT_S = 30.0
_STARTUP_POLL_S = 0.25


def _still_starting(app: Any) -> bool:
    """True while the background start-up has neither finished nor failed.

    Only the lifespan that initialises services in the background sets
    `startup_complete`; where the flag is absent nothing is starting.
    """
    state = app.state
    return getattr(state, "startup_complete", None) is False and not getattr(
        state, "startup_failed", False
    )


def orchestrator_defect() -> str | None:
    """Reason the cached singleton cannot search, or None. Never raises.

    The vector tool keeps the retriever it was built with for the life of the
    process, so a singleton built before `search_service` existed stays blind.
    Path: orchestrator.tools["vector_search"].retriever (set in create_agentic_rag).
    """
    try:
        orchestrator = _agentic_rag_orchestrator
        if orchestrator is None:
            return None
        tool = orchestrator.tools.get("vector_search")
        if tool is not None and hasattr(tool, "retriever") and tool.retriever is None:
            return "orchestrator_retriever_missing"
    except Exception:
        return None
    return None


async def wait_until_started(app: Any) -> None:
    """Hold a request until `app.state` is fully built, or refuse it with 503.

    The lifespan accepts requests before `initialize_services` has run. A
    singleton built then reads `search_service=None` from `app.state` and keeps
    that None retriever for the life of the process: every search of the
    retriever's collections then fails and no health surface reports it.
    """
    deadline = time.monotonic() + _STARTUP_WAIT_S
    while _still_starting(app) and time.monotonic() < deadline:
        await asyncio.sleep(_STARTUP_POLL_S)
    if _still_starting(app):
        raise HTTPException(
            status_code=503,
            detail={
                "error": "RAG worker starting",
                "message": "Services are still initializing. Retry shortly.",
                "retry_after_seconds": 10,
                "retry_after": 10,
                "service": "orchestrator",
            },
        )


async def _get_or_create_orchestrator(app: Any) -> Any:
    """Shared construction path for get_orchestrator() and warm_orchestrator().

    Takes the FastAPI `app` (not `request`) so it can be called both from a
    request-scoped dependency and from the app lifespan, where no Request
    exists yet.
    """
    global _agentic_rag_orchestrator

    if _agentic_rag_orchestrator is not None:
        return _agentic_rag_orchestrator

    async with _orchestrator_lock:
        # Double-check after acquiring lock
        if _agentic_rag_orchestrator is not None:
            return _agentic_rag_orchestrator

        from backend.services.rag.agentic import create_agentic_rag

        db_pool = getattr(app.state, "db_pool", None)
        search_service = getattr(app.state, "search_service", None)
        specialized_router = getattr(app.state, "specialized_router", None)
        # P7 (SPEC v2 D3): thread the FAQ cache through so exact-match answers
        # (< 1ms) are reachable from this request-scoped singleton too.
        faq_cache = getattr(app.state, "faq_cache", None)
        _agentic_rag_orchestrator = create_agentic_rag(
            retriever=search_service,
            db_pool=db_pool,
            specialized_service_router=specialized_router,
            faq_cache=faq_cache,
        )

        # R5 Phase 5: inject SurfaceRouter for KG fast-path
        surface_router = getattr(app.state, "surface_router", None)
        if surface_router and hasattr(_agentic_rag_orchestrator, "core"):
            _agentic_rag_orchestrator.core._surface_router = surface_router
            logger.info(
                "✅ [R5 Phase 5] SurfaceRouter injected into OrchestratorCore (main singleton)"
            )

    return _agentic_rag_orchestrator


async def get_orchestrator(request: Request) -> Any:
    """
    Dependency injection for AgenticRAGOrchestrator.

    Lazy initialization: created on first call using services from app.state.
    Subsequent calls return the same singleton. Lock prevents race condition
    where two concurrent requests both create an instance.

    While the background start-up is still running the singleton is not
    built: the request waits for it, then gets 503 (see wait_until_started).

    Returns:
        AgenticRAGOrchestrator: Singleton orchestrator instance
    """
    if _agentic_rag_orchestrator is None:
        await wait_until_started(request.app)
    return await _get_or_create_orchestrator(request.app)


async def warm_orchestrator(app: Any) -> Any:
    """Eager-construct the singleton at startup (PENDING-ARMS L345).

    Without this, the first call to get_orchestrator() anywhere happens
    inside the WhatsApp BackgroundTasks job (after the 200 ack already left
    the wire), so the first client message after every deploy/restart pays
    the orchestrator's ~5-25s import cost (langchain_anthropic, torch,
    sklearn) on the reply path instead of at deploy time.
    """
    return await _get_or_create_orchestrator(app)
