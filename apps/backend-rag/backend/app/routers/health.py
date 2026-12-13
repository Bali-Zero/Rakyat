"""
ZANTARA RAG - Health Check Router

Provides health check endpoints for monitoring service status:
- /health - Basic health check for load balancers
- /health/detailed - Comprehensive service status for debugging
"""

import asyncio
import logging
import os
import time
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import APIRouter, Request, Response

from backend.app.core.config import settings
from backend.app.models import HealthResponse
from backend.core.collection_registry import SKILLS_MIRROR_COLLECTION

logger = logging.getLogger(__name__)

# P0-0: how long /health tolerates `startup_complete=False` before flipping to 503.
# Cold-start RAG warmup (Qdrant + embeddings + KG) is ~30-90s on Fly.io shared-2x;
# 180s gives generous headroom while still catching deadlocked init that would
# otherwise stay "initializing" indefinitely. Fly.io now caps health-check
# grace_period at 60s; this deadline is the app-level guard after boot starts.
STARTUP_WARMUP_DEADLINE_S = float(os.getenv("STARTUP_WARMUP_DEADLINE_S", "180"))


def _resolve_build_sha() -> str:
    """Read the git commit SHA baked into this image at build time.

    Cicatrix family #2 (esiste != armato): before this, /health could say
    the process was alive but never WHICH commit was actually running — the
    `version` field below is a hand-maintained label, not a build identity.
    `GIT_SHA` is set via `docker build --build-arg GIT_SHA=<sha>` from
    `.github/workflows/fly-deploy.yml` (`${{ github.sha }}`) and baked into
    the image as an ENV var (Dockerfile) — read ONCE here at import time.
    No subprocess, no request-time `git` shell-out, no latency added.

    Local dev / any build that did not pass the arg reads as the explicit
    "unknown" marker, on purpose — never a fabricated or silently-omitted
    SHA. A health endpoint that guesses its own identity is worse than one
    that admits it does not know.
    """
    raw = os.getenv("GIT_SHA", "").strip()
    return raw if raw else "unknown"


BUILD_SHA = _resolve_build_sha()


_qdrant_client: httpx.AsyncClient | None = None


def _build_skills_mirror_probe(
    live_counts: dict[str, int],
    freshness: dict[str, Any],
) -> dict[str, Any]:
    """Build a read-only health/drift probe for the skills mirror collection."""
    live_points = live_counts.get(SKILLS_MIRROR_COLLECTION)
    registered = SKILLS_MIRROR_COLLECTION in freshness
    issues: list[str] = []

    if not registered:
        issues.append("missing_from_collection_manager")
    if live_points is None:
        issues.append("missing_from_qdrant")
    elif live_points == 0:
        issues.append("empty_collection")

    if not registered:
        status = "registry_drift"
    elif live_points is None:
        status = "missing"
    elif live_points == 0:
        status = "empty"
    else:
        status = "ok"

    return {
        "collection": SKILLS_MIRROR_COLLECTION,
        "status": status,
        "registered": registered,
        "live_points": live_points,
        "issues": issues,
    }


def _get_qdrant_client() -> httpx.AsyncClient:
    """Persistent httpx client for Qdrant health checks."""
    global _qdrant_client
    if _qdrant_client is None or _qdrant_client.is_closed:
        headers = {}
        if settings.qdrant_api_key:
            headers["api-key"] = settings.qdrant_api_key
        _qdrant_client = httpx.AsyncClient(
            base_url=settings.qdrant_url,
            headers=headers,
            timeout=5.0,
        )
    return _qdrant_client


async def close_qdrant_health_client() -> None:
    """Close the persistent Qdrant health check client."""
    global _qdrant_client
    if _qdrant_client and not _qdrant_client.is_closed:
        await _qdrant_client.aclose()
        _qdrant_client = None


def _check_startup_failed(app) -> dict[str, Any] | None:
    """Return error dict if startup failed, None otherwise."""
    if getattr(app.state, "startup_failed", False):
        return {
            "status": "startup_failed",
            "error": getattr(app.state, "startup_error", "Unknown"),
        }
    return None


def _check_warmup_timeout(app) -> dict[str, Any] | None:
    """P0-0: return error dict if startup is incomplete and the warmup deadline has passed.

    Cicatrix STRUCTURAL 2026-04-29 — without this check, an init that hangs
    (deadlocked DB pool, Qdrant retry loop, slow embedding load) keeps the
    backend in "initializing" forever and Fly.io never auto-restarts.

    Returns None when:
      - startup_complete is True (happy path)
      - startup_started_at is missing (older code path / process group)
      - we are still inside STARTUP_WARMUP_DEADLINE_S (legitimate warmup)
    """
    if getattr(app.state, "startup_complete", False):
        return None
    started_at = getattr(app.state, "startup_started_at", None)
    if started_at is None:
        return None
    elapsed = time.time() - started_at
    if elapsed <= STARTUP_WARMUP_DEADLINE_S:
        return None
    return {
        "status": "startup_timeout",
        "error": (
            f"startup_complete=False after {int(elapsed)}s "
            f"(deadline {int(STARTUP_WARMUP_DEADLINE_S)}s)"
        ),
        "elapsed_seconds": int(elapsed),
    }


def _check_worker_defect(app) -> dict[str, Any] | None:
    """rag worker only: a started worker that cannot search must not read as healthy.

    Covers the search service that failed to initialise while start-up still
    completed (search_service_missing) and a cached orchestrator whose vector
    tool was built without a retriever (orchestrator_retriever_missing).
    """
    if getattr(app.state, "process_mode", None) != "rag":
        return None
    reason = None
    if (
        getattr(app.state, "startup_complete", None) is True
        and getattr(app.state, "search_service", None) is None
    ):
        reason = "search_service_missing"
    else:
        from backend.app.deps.orchestrator import orchestrator_defect

        reason = orchestrator_defect()
    if reason is None:
        return None
    return {"status": reason, "error": reason}


def _worker_not_ready_reason(app) -> str | None:
    """Why the worker cannot serve, as a code; None for a healthy worker or a warm-up in time."""
    for check in (_check_startup_failed, _check_warmup_timeout, _check_worker_defect):
        err = check(app)
        if err is not None:
            return str(err["status"])
    return None


# api process: cached, single-flight view of the rag worker's /health/ready. Not its /health:
# that one walks every Qdrant collection on each request and can outlast the time-out.
_RAG_WORKER_TTL_S = 20.0
_RAG_WORKER_TIMEOUT_S = 2.0
_rag_worker_cache: tuple[float, dict[str, str]] | None = None
_rag_worker_lock = asyncio.Lock()


async def _fetch_rag_worker_ready() -> tuple[int, Any]:
    from backend.app.rag_proxy import get_proxy_client

    client = await get_proxy_client()
    resp = await client.get("/health/ready", timeout=httpx.Timeout(_RAG_WORKER_TIMEOUT_S))
    try:
        body = resp.json()
    except Exception:
        body = None
    return resp.status_code, body


def _map_rag_worker_answer(code: int, body: Any) -> dict[str, str]:
    if code == 200 and isinstance(body, dict) and body.get("ready") is True:
        return {"status": "healthy", "message": "ready"}
    detail = body.get("detail") if isinstance(body, dict) else None
    if code == 200 or not isinstance(detail, dict):
        return {"status": "unhealthy", "message": f"http_{code}"}
    reason = detail.get("reason")
    if isinstance(reason, str) and reason:
        return {"status": "unhealthy", "message": reason[:64]}
    if detail.get("startup_complete") is False:
        # A warm-up in time: the worker names a reason once it has failed or run late.
        return {"status": "ok", "message": "starting"}
    return {"status": "unhealthy", "message": "not_ready"}


async def _rag_worker_view() -> dict[str, str] | None:
    """Worker readiness as seen from the api. Never raises; None when no worker URL."""
    global _rag_worker_cache
    try:
        if not os.getenv("RAG_WORKER_URL", "").strip():
            return None
        cached = _rag_worker_cache
        if cached is not None and time.monotonic() < cached[0]:
            return cached[1]
        async with _rag_worker_lock:
            cached = _rag_worker_cache
            if cached is not None and time.monotonic() < cached[0]:
                return cached[1]
            try:
                code, body = await asyncio.wait_for(
                    _fetch_rag_worker_ready(), timeout=_RAG_WORKER_TIMEOUT_S
                )
                view = _map_rag_worker_answer(code, body)
            except Exception as exc:  # incl. timeout and connection errors
                view = {"status": "unreachable", "message": type(exc).__name__}
            _rag_worker_cache = (time.monotonic() + _RAG_WORKER_TTL_S, view)
            return view
    except Exception:
        return None


async def get_qdrant_stats() -> dict[str, Any]:
    """
    Get real stats from Qdrant - collections count and total documents.
    """
    try:
        client = _get_qdrant_client()

        # Get all collections
        response = await client.get("/collections")
        response.raise_for_status()
        collections_data = response.json().get("result", {}).get("collections", [])

        total_documents = 0
        for coll in collections_data:
            coll_name = coll.get("name")
            if coll_name:
                try:
                    coll_response = await client.get(f"/collections/{coll_name}")
                    coll_response.raise_for_status()
                    points = coll_response.json().get("result", {}).get("points_count", 0)
                    total_documents += points
                    # Update per-collection Prometheus gauge
                    try:
                        from backend.app.metrics import qdrant_collection_points_count

                        qdrant_collection_points_count.labels(collection=coll_name).set(points)
                    except Exception:
                        pass
                except Exception as coll_err:
                    logger.debug("Skip failed collection %s: %s", coll_name, coll_err)

        return {
            "collections": len(collections_data),
            "total_documents": total_documents,
        }
    except Exception as e:
        logger.warning("Failed to get Qdrant stats: %s", e)
        return {"collections": 0, "total_documents": 0, "error": str(e)}


router = APIRouter(prefix="/health", tags=["health"])


def _check_resource_thresholds(process_mode: str | None) -> tuple[str | None, str | None]:
    """
    Check memory and disk thresholds for Fly.io health-based auto-restart.

    Returns (status_override, message) if thresholds exceeded, else (None, None).
    Only triggers unhealthy (→ auto-restart) on the rag process to avoid
    restarting the light api process for legitimate ML model memory usage.
    """
    try:
        import psutil as _psutil

        # Memory check — RAG process only (ML models legitimately use ~70-80%)
        if process_mode == "rag":
            vm = _psutil.virtual_memory()
            mem_pct = vm.percent
            if mem_pct >= 90:
                logger.warning(f"Memory critical: {mem_pct:.1f}% used — triggering unhealthy")
                return "unhealthy", f"Memory {mem_pct:.1f}% >= 90% threshold"
            if mem_pct >= 85:
                logger.warning(f"Memory high: {mem_pct:.1f}% used")
                # degraded but not unhealthy — still serves traffic

        # Disk check — /data volume (Fly.io persistent storage)
        try:
            disk = _psutil.disk_usage("/data")
            disk_pct = disk.percent
            if disk_pct >= 90:
                logger.warning(f"Disk /data critical: {disk_pct:.1f}% — triggering unhealthy")
                return "unhealthy", f"Disk /data {disk_pct:.1f}% >= 90% threshold"
            if disk_pct >= 80:
                logger.warning(f"Disk /data high: {disk_pct:.1f}%")
                return "degraded", f"Disk /data {disk_pct:.1f}% >= 80% threshold"
        except (FileNotFoundError, PermissionError):
            pass  # /data not mounted on this process — normal for api process

    except ImportError:
        pass  # psutil not available — skip resource checks

    return None, None


def _counter_snapshot(counter: Any) -> tuple[int, dict[str, int]]:
    """Read a Prometheus Counter's CURRENT value via its public collect() API.

    Returns (total, breakdown) — total summed across every label
    combination, breakdown keyed by the joined label values (empty dict
    for a counter with no labels). This is a snapshot of THIS process'
    in-memory counter (prometheus_client keeps state per-process, not
    per-fleet) — see the "scope" field on faq_semantic_cache below.
    """
    total = 0
    breakdown: dict[str, int] = {}
    for sample in counter.collect()[0].samples:
        if not sample.name.endswith("_total"):
            continue  # skip the paired "_created" timestamp samples
        total += int(sample.value)
        if sample.labels:
            key = ",".join(f"{k}={v}" for k, v in sorted(sample.labels.items()))
            breakdown[key] = int(sample.value)
    return total, breakdown


@router.get(
    "",
    response_model=HealthResponse,
    response_model_exclude_unset=True,
)  # /health without trailing slash (for Fly.io health checks)
@router.get(
    "/",
    response_model=HealthResponse,
    response_model_exclude_unset=True,
    include_in_schema=False,
)  # /health/ with trailing slash
async def health_check(request: Request, response: Response) -> HealthResponse:
    """
    System health check - Non-blocking during startup.

    Returns "initializing" immediately if service not ready.
    Prevents container crashes during warmup by not creating heavy objects.

    Resource thresholds (Fly.io auto-restart via HTTP 503 + unhealthy status):
    - Memory >90% (rag process only): HTTP 503, status="unhealthy"
    - Disk /data >90%: HTTP 503, status="unhealthy"
    - Disk /data >80%: HTTP 200, status="degraded"

    NOTE: Fly.io [[services.http_checks]] only restarts on non-2xx responses.
    Returning JSON {"status":"unhealthy"} with HTTP 200 does NOT trigger restart.
    We must return HTTP 503 to make Fly.io act.
    """
    try:
        # P0-0: surface app.state.startup_failed as HTTP 503 BEFORE any other branch.
        # _check_startup_failed already exists (lines 48-55); the bug fixed here
        # is that health_check never called it, so a deterministically-broken
        # backend reported HTTP 200 + status='healthy' indefinitely. Fly.io
        # auto-restart only fires on non-2xx, so without 503 the machine never
        # recycles. See cicatrix STRUCTURAL 2026-04-29 'Backend /health masks
        # app.state.startup_failed'.
        startup_err = _check_startup_failed(request.app)
        if startup_err is not None:
            response.status_code = 503
            return HealthResponse(
                status="unhealthy",
                version="v100-qdrant",
                build_sha=BUILD_SHA,
                database={
                    "status": "unknown",
                    "type": "postgresql",
                    "message": startup_err["error"],
                },
                embeddings={
                    "status": "unknown",
                    "message": startup_err["status"],
                },
            )

        # P0-0: also flip to 503 if startup is still incomplete past the warmup
        # deadline. Below the deadline we keep returning 200 with the existing
        # "initializing" body so Fly.io's 600s grace period still works for
        # legitimate cold starts.
        warmup_err = _check_warmup_timeout(request.app)
        if warmup_err is not None:
            response.status_code = 503
            return HealthResponse(
                status="unhealthy",
                version="v100-qdrant",
                build_sha=BUILD_SHA,
                database={
                    "status": "unknown",
                    "type": "postgresql",
                    "message": warmup_err["error"],
                },
                embeddings={
                    "status": "unknown",
                    "message": warmup_err["status"],
                },
            )

        worker_err = _check_worker_defect(request.app)
        if worker_err is not None:
            response.status_code = 503
            return HealthResponse(
                status="unhealthy",
                version="v100-qdrant",
                build_sha=BUILD_SHA,
                database={
                    "status": "unknown",
                    "type": "postgresql",
                    "message": worker_err["error"],
                },
                embeddings={
                    "status": "unknown",
                    "message": worker_err["status"],
                },
            )

        process_mode = getattr(request.app.state, "process_mode", None)

        # Get search service from backend.app.state
        search_service = getattr(request.app.state, "search_service", None)

        # Light process (api) has search_service=None by design — report healthy
        # Heavy process (rag) without search_service is still warming up
        if not search_service:
            is_light_process = process_mode == "light"
            if is_light_process:
                # Still check resources even for light process (disk is shared)
                status_override, override_msg = _check_resource_thresholds(process_mode)
                if status_override == "unhealthy":
                    response.status_code = 503
                return HealthResponse(
                    status=status_override or "healthy",
                    version="v100-qdrant",
                    build_sha=BUILD_SHA,
                    database={"status": "connected", "type": "postgresql"},
                    embeddings={
                        "status": "operational",
                        "model": "text-embedding-3-small",
                        "dimensions": 1536,
                        "note": override_msg or "RAG handled by rag process group",
                    },
                    **({"rag_worker": view} if (view := await _rag_worker_view()) else {}),
                )
            logger.info("Health check: Service initializing (warmup in progress)")
            return HealthResponse(
                status="initializing",
                version="v100-qdrant",
                build_sha=BUILD_SHA,
                database={"status": "initializing", "message": "Warming up Qdrant connections"},
                embeddings={"status": "initializing", "message": "Loading embedding model"},
            )

        # Service is ready - perform lightweight check (no new instantiations)
        try:
            # Check resource thresholds (memory + disk) — may trigger Fly.io auto-restart
            status_override, override_msg = _check_resource_thresholds(process_mode)

            # Set HTTP 503 for "unhealthy" so Fly.io [[services.http_checks]] triggers restart.
            # Fly.io only restarts on non-2xx — a JSON field alone does nothing.
            if status_override == "unhealthy":
                response.status_code = 503

            # Update DB pool Prometheus gauges
            db_pool = getattr(request.app.state, "db_pool", None)
            if db_pool:
                try:
                    from backend.app.metrics import (
                        active_connections,
                        db_pool_idle,
                        db_pool_size,
                    )

                    pool_sz = db_pool.get_size()
                    idle_sz = db_pool.get_idle_size()
                    db_pool_size.labels(service="rag").set(pool_sz)
                    db_pool_idle.labels(service="rag").set(idle_sz)
                    active_connections.set(pool_sz - idle_sz)
                except Exception:
                    pass

            # Get model info without triggering heavy operations
            model_info = getattr(search_service.embedder, "model", "unknown")
            dimensions = getattr(search_service.embedder, "dimensions", 0)

            # Get real Qdrant stats
            qdrant_stats = await get_qdrant_stats()

            return HealthResponse(
                status=status_override or "healthy",
                version="v100-qdrant",
                build_sha=BUILD_SHA,
                database={
                    "status": "connected",
                    "type": "qdrant",
                    "collections": qdrant_stats.get("collections", 0),
                    "total_documents": qdrant_stats.get("total_documents", 0),
                    **({"resource_warning": override_msg} if override_msg else {}),
                },
                embeddings={
                    "status": "operational",
                    "provider": getattr(search_service.embedder, "provider", "unknown"),
                    "model": model_info,
                    "dimensions": dimensions,
                },
            )
        except AttributeError as ae:
            # Embedder not fully initialized yet
            logger.warning("Health check: Embedder partially initialized: %s", ae)
            return HealthResponse(
                status="initializing",
                version="v100-qdrant",
                build_sha=BUILD_SHA,
                database={"status": "partial", "message": "Services starting"},
                embeddings={"status": "loading", "message": str(ae)},
            )

    except Exception as e:
        # Log error but don't crash - return degraded status
        logger.error("Health check error: %s", e, exc_info=True)
        return HealthResponse(
            status="degraded",
            version="v100-qdrant",
            build_sha=BUILD_SHA,
            database={"status": "error", "error": str(e)},
            embeddings={"status": "error", "error": str(e)},
        )


@router.get("/detailed")
async def detailed_health(request: Request) -> dict[str, Any]:
    """
    Detailed health of this process and its locally checked dependencies.

    Returns comprehensive information about each service for debugging
    and monitoring purposes. Includes:
    - Individual service status (healthy/degraded/unavailable)
    - Error messages for failed services
    - Database connectivity check
    - Delegated RAG services whose remote health is not checked here
    - Overall process health assessment

    Returns:
        dict: Detailed health status with per-service breakdown
    """
    services: dict[str, dict[str, Any]] = {}
    process_mode = getattr(request.app.state, "process_mode", None) or "unknown"
    is_light = process_mode == "light"
    rag_delegation = {
        "status": "delegated",
        "critical": False,
        "details": {"target_process": "rag", "health_status": "not_checked"},
    }

    # Check SearchService (Critical)
    try:
        ss = getattr(request.app.state, "search_service", None)
        if ss:
            services["search"] = {
                "status": "healthy",
                "critical": not is_light,
                "details": {
                    "provider": getattr(ss.embedder, "provider", "unknown"),
                    "model": getattr(ss.embedder, "model", "unknown"),
                },
            }
        else:
            services["search"] = {"status": "unavailable", "critical": not is_light}
    except Exception as e:
        services["search"] = {"status": "error", "critical": not is_light, "error": str(e)}

    # Check AI Client (Critical)
    try:
        ai = getattr(request.app.state, "ai_client", None)
        if ai:
            services["ai"] = {
                "status": "healthy",
                "critical": not is_light,
                "details": {"type": type(ai).__name__},
            }
        else:
            services["ai"] = {"status": "unavailable", "critical": not is_light}
    except Exception as e:
        services["ai"] = {"status": "error", "critical": not is_light, "error": str(e)}

    # Check Database Pool
    try:
        db_pool = getattr(request.app.state, "db_pool", None)
        if db_pool:
            # Perform a lightweight connectivity check
            async with db_pool.acquire() as conn:
                await conn.execute("SELECT 1")
            services["database"] = {
                "status": "healthy",
                "critical": is_light,
                "details": {
                    "min_size": db_pool.get_min_size(),
                    "max_size": db_pool.get_max_size(),
                    "size": db_pool.get_size(),
                },
            }
        else:
            services["database"] = {"status": "unavailable", "critical": is_light}
    except Exception as e:
        services["database"] = {"status": "error", "critical": is_light, "error": str(e)}

    # Check Memory Service
    try:
        memory_service = getattr(request.app.state, "memory_service", None)
        if memory_service:
            services["memory"] = {
                "status": "healthy",
                "critical": False,
                "details": {"type": type(memory_service).__name__},
            }
        else:
            services["memory"] = {"status": "unavailable", "critical": False}
    except Exception as e:
        services["memory"] = {"status": "error", "critical": False, "error": str(e)}

    # Check Intelligent Router
    try:
        router_instance = getattr(request.app.state, "intelligent_router", None)
        if router_instance:
            services["router"] = {
                "status": "healthy",
                "critical": not is_light,
                "details": {"type": type(router_instance).__name__},
            }
        else:
            services["router"] = {"status": "unavailable", "critical": not is_light}
    except Exception as e:
        services["router"] = {"status": "error", "critical": not is_light, "error": str(e)}

    # Check Health Monitor
    try:
        health_monitor = getattr(request.app.state, "health_monitor", None)
        if health_monitor:
            # Use public get_status method which checks task liveness
            monitor_status = health_monitor.get_status()
            services["health_monitor"] = {
                "status": "healthy",
                "critical": False,
                "details": monitor_status,
            }
        else:
            services["health_monitor"] = {"status": "unavailable", "critical": False}
    except Exception as e:
        services["health_monitor"] = {"status": "error", "critical": False, "error": str(e)}

    if is_light:
        # initialize_services_light omits these RAG services. Preserve any
        # observed local error instead of replacing it with delegation.
        for name in ("search", "ai", "memory", "router", "health_monitor"):
            if services[name]["status"] == "unavailable":
                services[name] = rag_delegation.copy()

    # Check generic query cache (backend.core.cache.CacheService — powers
    # KG/query-expansion/embedding caching, e.g. kg_cache.py, query_expansion.py,
    # search_service.py). NOT the WA orchestrator's FAQ/semantic cache — see
    # faq_semantic_cache below for that. Renamed 2026-07-21 (was "query_cache",
    # which read as "the WA cache" but measured a different service entirely).
    try:
        from backend.core.cache import get_cache_service

        cache_stats = get_cache_service().get_stats()
        services["generic_query_cache"] = {
            "status": "healthy",
            "critical": False,
            "details": cache_stats,
        }
    except Exception as e:
        services["generic_query_cache"] = {
            "status": "unavailable",
            "critical": False,
            "error": str(e),
        }

    # Check FAQ + semantic cache — the two tiers the WA orchestrator actually
    # checks before the expensive ReAct loop (orchestrator_core.py:
    # check_faq_cache / check_semantic_cache). Reads the real Prometheus
    # counters those methods increment, NOT the generic cache above.
    try:
        from backend.app.metrics import (
            faq_cache_errors_total,
            faq_cache_hits_total,
            faq_cache_misses_total,
            semantic_cache_errors_total,
            semantic_cache_hits_total,
            semantic_cache_misses_total,
        )

        faq_hits, faq_hits_by_domain = _counter_snapshot(faq_cache_hits_total)
        faq_misses, _ = _counter_snapshot(faq_cache_misses_total)
        faq_errors, _ = _counter_snapshot(faq_cache_errors_total)
        faq_total = faq_hits + faq_misses

        sem_hits, sem_hits_by_match_type = _counter_snapshot(semantic_cache_hits_total)
        sem_misses, _ = _counter_snapshot(semantic_cache_misses_total)
        sem_errors, _ = _counter_snapshot(semantic_cache_errors_total)
        sem_total = sem_hits + sem_misses

        services["faq_semantic_cache"] = {
            "status": "healthy",
            "critical": False,
            "details": {
                # Made explicit on purpose: prometheus_client counters are
                # process-local. This process may be one of several Fly
                # machines/workers — this is NOT a fleet-wide hit-rate.
                "scope": "per-worker (this process only), since last restart — NOT a fleet-wide aggregate",
                "faq_cache": {
                    "hits": faq_hits,
                    "misses": faq_misses,
                    "errors": faq_errors,
                    "hit_rate": round(faq_hits / faq_total, 3) if faq_total else None,
                    "hits_by_domain": faq_hits_by_domain,
                },
                "semantic_cache": {
                    "hits": sem_hits,
                    "misses": sem_misses,
                    "errors": sem_errors,
                    "hit_rate": round(sem_hits / sem_total, 3) if sem_total else None,
                    "hits_by_match_type": sem_hits_by_match_type,
                },
            },
        }
    except Exception as e:
        services["faq_semantic_cache"] = {
            "status": "unavailable",
            "critical": False,
            "error": str(e),
        }

    # Check Rate Limiter
    try:
        from backend.middleware.rate_limiter import get_rate_limit_stats

        rl_stats = get_rate_limit_stats()
        services["rate_limiter"] = {
            "status": "healthy",
            "critical": False,
            "details": rl_stats,
        }
    except Exception as e:
        services["rate_limiter"] = {"status": "unavailable", "critical": False, "error": str(e)}

    # Check Redis (via RedisManager)
    try:
        redis_manager = getattr(request.app.state, "redis_manager", None)
        if redis_manager:
            redis_health = await redis_manager.health_check()
            services["redis"] = {
                "status": "healthy" if redis_health.get("connected") else "unavailable",
                "critical": False,
                "details": {
                    "connected": redis_health.get("connected", False),
                    "latency_ms": redis_health.get("latency_ms", -1),
                    "keys": redis_health.get("keys", 0),
                    "memory_used": redis_health.get("memory_used", "0B"),
                    "components": redis_health.get("components", {}),
                },
            }
        else:
            services["redis"] = {
                "status": "unavailable",
                "critical": False,
                "details": {"reason": "RedisManager not initialized"},
            }
    except Exception as e:
        services["redis"] = {"status": "error", "critical": False, "error": str(e)}

    # Get service registry status if available
    service_registry_status = None
    try:
        registry = getattr(request.app.state, "service_registry", None)
        if registry:
            service_registry_status = registry.get_status()
    except Exception as e:
        logger.warning("Failed to get service registry status: %s", e)

    # Check KG LangGraph Orchestrator (Phase 3)
    try:
        import os

        kg_langgraph_enabled = os.getenv("ENABLE_KG_LANGGRAPH", "false").lower() in (
            "true",
            "1",
            "yes",
        )

        # Get orchestrator from global instance if available
        from backend.app.dependencies import _agentic_rag_orchestrator

        if _agentic_rag_orchestrator and hasattr(
            _agentic_rag_orchestrator,
            "kg_langgraph_orchestrator",
        ):
            kg_orchestrator = _agentic_rag_orchestrator.kg_langgraph_orchestrator
            if kg_orchestrator:
                services["kg_langgraph"] = {
                    "status": "healthy",
                    "critical": False,
                    "details": {
                        "enabled": True,
                        "initialized": kg_orchestrator.app is not None,
                    },
                }
            else:
                services["kg_langgraph"] = {
                    "status": "disabled",
                    "critical": False,
                    "details": {
                        "enabled": False,
                        "reason": "ENABLE_KG_LANGGRAPH=false or db_pool missing",
                    },
                }
        else:
            # Orchestrator not yet created (lazy-init on first query)
            if is_light:
                services["kg_langgraph"] = rag_delegation.copy()
            elif kg_langgraph_enabled:
                services["kg_langgraph"] = {
                    "status": "pending_first_query",
                    "critical": False,
                    "details": {
                        "enabled": True,
                        "reason": "Lazy-init: orchestrator will initialize on first query",
                    },
                }
            else:
                services["kg_langgraph"] = {
                    "status": "disabled",
                    "critical": False,
                    "details": {
                        "enabled": False,
                        "reason": "ENABLE_KG_LANGGRAPH=false",
                    },
                }
    except Exception as e:
        services["kg_langgraph"] = {"status": "error", "critical": False, "error": str(e)}

    # Calculate overall status
    critical_services = ["database"] if is_light else ["search", "ai"]
    critical_healthy = all(
        services.get(s, {}).get("status") == "healthy" for s in critical_services
    )

    any_degraded = any(
        service.get("status") not in {"healthy", "delegated"} for service in services.values()
    )

    if not critical_healthy:
        overall_status = "critical"
    elif any_degraded:
        overall_status = "degraded"
    else:
        overall_status = "healthy"

    return {
        "status": overall_status,
        "scope": "process-local",
        "process_mode": process_mode,
        "build_sha": BUILD_SHA,
        "services": services,
        "critical_services": critical_services,
        "registry": service_registry_status,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "version": "v100-qdrant",
    }


@router.get("/ready")
async def readiness_check(request: Request) -> dict[str, Any]:
    """
    Kubernetes-style readiness probe.

    Returns 200 only if critical services are ready to handle traffic.
    Used by load balancers to determine if instance should receive traffic.

    Returns:
        dict: Readiness status with critical service check
    """
    # Light process (api): ready when db_pool is available
    is_light = getattr(request.app.state, "process_mode", None) == "light"
    if is_light:
        db_ready = getattr(request.app.state, "db_pool", None) is not None
        if not db_ready:
            from fastapi import HTTPException

            raise HTTPException(
                status_code=503,
                detail={"ready": False, "process": "light", "db_pool": False},
            )
        return {
            "ready": True,
            "process": "light",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    # Heavy process (rag): ready when critical services are initialized
    search_ready = getattr(request.app.state, "search_service", None) is not None
    ai_ready = getattr(request.app.state, "ai_client", None) is not None
    services_initialized = getattr(request.app.state, "services_initialized", False)

    # `is False`: only the lifespan that initialises in the background sets the flag.
    startup_pending = getattr(request.app.state, "startup_complete", None) is False
    reason = _worker_not_ready_reason(request.app)

    is_ready = search_ready and ai_ready and services_initialized
    if not is_ready or startup_pending or reason is not None:
        from fastapi import HTTPException

        detail: dict[str, Any] = {
            "ready": False,
            "process": "rag",
            "search_service": search_ready,
            "ai_client": ai_ready,
            "services_initialized": services_initialized,
        }
        if startup_pending:
            detail["startup_complete"] = False
        if reason is not None:
            detail["reason"] = reason
        raise HTTPException(status_code=503, detail=detail)

    return {
        "ready": True,
        "process": "rag",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/live")
async def liveness_check() -> dict[str, Any]:
    """
    Kubernetes-style liveness probe.

    Returns 200 if the application is running (even if not fully ready).
    Used by orchestrators to determine if instance needs restart.

    Returns:
        dict: Liveness status
    """
    return {
        "alive": True,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/metrics/qdrant")
async def qdrant_metrics() -> dict[str, Any]:
    """
    Qdrant operation metrics accumulated by this process since startup.

    Returns metrics including:
    - Search operation counts and average latency
    - Upsert operation counts and average latency
    - Document counts processed
    - Retry counts
    - Error counts
    """
    try:
        from backend.core.qdrant_db import get_qdrant_metrics

        metrics = get_qdrant_metrics()
        return {
            "status": "ok",
            "scope": "process-local",
            "build_sha": BUILD_SHA,
            "metrics": metrics,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    except Exception as e:
        logger.error("Failed to get Qdrant metrics: %s", e, exc_info=True)
        return {
            "status": "error",
            "scope": "process-local",
            "build_sha": BUILD_SHA,
            "error": str(e),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }


# TEMPORARY debug endpoint removed - use /api/debug/state instead
# Configuration debugging is available via the debug router at /api/debug/state
# which requires authentication and is only available in development/staging


@router.get("/kg-stats")
async def knowledge_graph_stats(request: Request) -> dict[str, Any]:
    """
    Knowledge Graph statistics for auditing and monitoring.

    Returns:
        dict: KG statistics including node/edge counts and distributions
    """
    try:
        db_pool = getattr(request.app.state, "db_pool", None)
        if not db_pool:
            return {
                "status": "error",
                "error": "Database pool not available",
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }

        async with db_pool.acquire() as conn:
            # Total counts
            nodes = await conn.fetchval("SELECT COUNT(*) FROM kg_nodes")
            edges = await conn.fetchval("SELECT COUNT(*) FROM kg_edges")

            # By collection
            by_coll = await conn.fetch("""
                SELECT source_collection, COUNT(*) as count
                FROM kg_nodes
                GROUP BY source_collection
                ORDER BY count DESC
            """)

            # By entity type
            by_type = await conn.fetch("""
                SELECT entity_type, COUNT(*) as count
                FROM kg_nodes
                GROUP BY entity_type
                ORDER BY count DESC
                LIMIT 15
            """)

            # By relationship type
            by_rel = await conn.fetch("""
                SELECT relationship_type, COUNT(*) as count
                FROM kg_edges
                GROUP BY relationship_type
                ORDER BY count DESC
                LIMIT 15
            """)

            # KBLI nodes
            kbli_nodes = await conn.fetchval(
                "SELECT COUNT(*) FROM kg_nodes WHERE entity_id LIKE 'kbli:%'",
            )

            # Perizinan nodes
            perizinan_nodes = await conn.fetchval(
                "SELECT COUNT(*) FROM kg_nodes WHERE entity_type = 'perizinan'",
            )

            # Orphan nodes
            orphans = await conn.fetchval("""
                SELECT COUNT(*) FROM kg_nodes n
                WHERE NOT EXISTS (
                    SELECT 1 FROM kg_edges e
                    WHERE e.source_entity_id = n.entity_id
                       OR e.target_entity_id = n.entity_id
                )
            """)

            # Connectivity
            connected = nodes - orphans
            connectivity_pct = (connected / nodes * 100) if nodes > 0 else 0
            avg_edges_per_node = (edges / nodes) if nodes > 0 else 0

            return {
                "status": "ok",
                "summary": {
                    "total_nodes": nodes,
                    "total_edges": edges,
                    "connected_nodes": connected,
                    "orphan_nodes": orphans,
                    "connectivity_pct": round(connectivity_pct, 1),
                    "avg_edges_per_node": round(avg_edges_per_node, 1),
                    "kbli_nodes": kbli_nodes,
                    "perizinan_nodes": perizinan_nodes,
                },
                "nodes_by_collection": [
                    {"collection": row["source_collection"] or "NULL", "count": row["count"]}
                    for row in by_coll
                ],
                "top_entity_types": [
                    {"entity_type": row["entity_type"], "count": row["count"]} for row in by_type
                ],
                "top_relationship_types": [
                    {"relationship_type": row["relationship_type"], "count": row["count"]}
                    for row in by_rel
                ],
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }

    except Exception as e:
        logger.error("Failed to get KG stats: %s", e, exc_info=True)
        return {
            "status": "error",
            "error": str(e),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }


@router.get("/metrics/summary")
async def metrics_summary(request: Request) -> dict[str, Any]:
    """
    Human-readable JSON metrics summary for debugging and MCP tools.

    Aggregates the most important Prometheus metrics into a single JSON response.
    Unlike /metrics (Prometheus text format), this is designed for:
    - curl debugging
    - MCP check_health_detailed
    - Dashboard quick-glance

    Returns:
        dict: Top-level system, RAG, cache, AI, and resource metrics
    """
    import time as time_mod

    import psutil as _psutil

    from backend.app.metrics import (
        BOOT_TIME,
    )

    now = datetime.now(timezone.utc)
    uptime_seconds = time_mod.time() - BOOT_TIME

    # Resource snapshot
    process = _psutil.Process()
    mem_info = process.memory_info()
    rss_mb = mem_info.rss / (1024 * 1024)

    # DB pool
    db_pool_info = {}
    db_pool = getattr(request.app.state, "db_pool", None)
    if db_pool:
        try:
            db_pool_info = {
                "size": db_pool.get_size(),
                "max_size": db_pool.get_max_size(),
                "idle": db_pool.get_idle_size(),
                "saturation_pct": round((db_pool.get_size() / db_pool.get_max_size()) * 100, 1)
                if db_pool.get_max_size() > 0
                else 0,
            }
        except Exception:
            db_pool_info = {"error": "unavailable"}

    # Health monitor status
    health_monitor_info = {}
    health_monitor = getattr(request.app.state, "health_monitor", None)
    if health_monitor:
        try:
            hm_status = health_monitor.get_status()
            health_monitor_info = {
                "running": hm_status.get("running", False),
                "services": hm_status.get("last_status", {}),
                "resources": hm_status.get("resources", {}),
            }
        except Exception:
            health_monitor_info = {"error": "unavailable"}

    # Alert service channels
    alert_channels = {}
    try:
        from backend.services.monitoring.alert_service import get_alert_service

        alert_svc = get_alert_service()
        alert_channels = {
            "telegram": alert_svc.enable_telegram,
            "slack": alert_svc.enable_slack,
            "discord": alert_svc.enable_discord,
            "logging": True,
        }
    except Exception:
        alert_channels = {"error": "unavailable"}

    # Qdrant stats (cached — reuse from health check)
    qdrant_info = await get_qdrant_stats()

    return {
        "status": "ok",
        "timestamp": now.isoformat(),
        "system": {
            "uptime_seconds": round(uptime_seconds, 0),
            "uptime_human": _format_uptime(uptime_seconds),
            "memory_rss_mb": round(rss_mb, 1),
            "cpu_percent": process.cpu_percent(interval=None),
            "pid": process.pid,
        },
        "database": {
            "pool": db_pool_info,
        },
        "vector_db": {
            "collections": qdrant_info.get("collections", 0),
            "total_documents": qdrant_info.get("total_documents", 0),
        },
        "monitoring": {
            "health_monitor": health_monitor_info,
            "alert_channels": alert_channels,
            "latency_threshold_ms": settings.latency_alert_threshold_ms,
            "memory_threshold_pct": settings.memory_alert_threshold_percent,
        },
        "config": {
            "embedding_model": "text-embedding-3-small",
            "version": "v100-qdrant",
        },
    }


def _format_uptime(seconds: float) -> str:
    """Format uptime seconds into human-readable string."""
    days = int(seconds // 86400)
    hours = int((seconds % 86400) // 3600)
    minutes = int((seconds % 3600) // 60)
    if days > 0:
        return f"{days}d {hours}h {minutes}m"
    if hours > 0:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"


@router.get("/db")
async def db_health(request: Request) -> dict:
    """Database health summary from Olympus Guardian."""
    olympus = getattr(request.app.state, "olympus", None)
    if olympus is None:
        return {"status": "not_initialized", "detail": "Olympus Guardian not running"}
    return await olympus.get_health_summary()


@router.get("/collections")
async def collections_health(request: Request) -> dict[str, Any]:
    """
    Collection freshness and live point count for all Qdrant collections.

    Combines the CollectionManager's freshness tracking (last ingest timestamp)
    with live Qdrant point counts. Useful for monitoring data staleness.

    Returns:
        dict: Per-collection last_updated timestamp, age, and live point count
    """
    # Get freshness data from CollectionManager if available
    freshness: dict[str, Any] = {}
    try:
        search_service = getattr(request.app.state, "search_service", None)
        if search_service:
            collection_manager = getattr(search_service, "collection_manager", None)
            if collection_manager and hasattr(collection_manager, "get_collection_freshness"):
                freshness = collection_manager.get_collection_freshness()
    except Exception as e:
        logger.warning("Failed to get collection freshness: %s", e)

    # Get live point counts + vector config from Qdrant (per-collection, not the
    # in-process op-counter get_qdrant_stats() below returns only an aggregate for).
    qdrant_stats = await get_qdrant_stats()
    live_counts: dict[str, int] = {}
    live_config: dict[str, dict[str, Any]] = {}
    try:
        client = _get_qdrant_client()
        response = await client.get("/collections")
        response.raise_for_status()
        collections_data = response.json().get("result", {}).get("collections", [])
        for coll in collections_data:
            coll_name = coll.get("name")
            if coll_name:
                try:
                    coll_response = await client.get(f"/collections/{coll_name}")
                    coll_response.raise_for_status()
                    result = coll_response.json().get("result", {})
                    live_counts[coll_name] = result.get("points_count", 0)
                    vectors = result.get("config", {}).get("params", {}).get("vectors", {})
                    live_config[coll_name] = {
                        "status": result.get("status", "unknown"),
                        # Named-vector collections (hybrid dense+sparse) nest per
                        # vector name here instead of a flat size/distance pair —
                        # same simplification as QdrantClient.get_stats() (qdrant_db.py).
                        "vector_size": vectors.get("size") if isinstance(vectors, dict) else None,
                        "distance": vectors.get("distance") if isinstance(vectors, dict) else None,
                        "segments_count": result.get("segments_count"),
                    }
                except Exception:
                    pass
    except Exception as e:
        logger.warning("Failed to get live Qdrant counts: %s", e)

    # Merge freshness + live counts + live config
    collections: dict[str, Any] = {}
    all_names = set(freshness.keys()) | set(live_counts.keys())
    for name in sorted(all_names):
        entry: dict[str, Any] = {}
        if name in freshness:
            entry.update(freshness[name])
        entry["live_points"] = live_counts.get(name, None)
        entry.update(live_config.get(name, {}))
        collections[name] = entry

    return {
        "status": "ok",
        "total_collections": len(collections),
        "total_documents": qdrant_stats.get("total_documents", 0),
        "collections": collections,
        "skills_mirror": _build_skills_mirror_probe(live_counts, freshness),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/redis")
async def redis_health(request: Request) -> dict[str, Any]:
    """
    Redis memory health endpoint.

    Returns memory usage, eviction policy, evicted keys count, and connected clients.
    Used by monitoring to detect memory pressure before Redis starts evicting keys.

    Returns:
        dict: Redis memory health info
    """
    redis_manager = getattr(request.app.state, "redis_manager", None)
    if not redis_manager:
        return {
            "status": "unavailable",
            "detail": "RedisManager not initialized",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    mem_info = await redis_manager.get_redis_memory_info()

    # Determine status based on memory pressure
    status = "healthy"
    if mem_info.get("error"):
        status = "error"
    elif mem_info.get("maxmemory", 0) > 0:
        usage_ratio = mem_info["used_memory"] / mem_info["maxmemory"]
        if usage_ratio > 0.9:
            status = "critical"
        elif usage_ratio > 0.75:
            status = "warning"

    return {
        "status": status,
        "memory": {
            "used": mem_info.get("used_memory_human", "0B"),
            "used_bytes": mem_info.get("used_memory", 0),
            "max": mem_info.get("maxmemory_human", "0B"),
            "max_bytes": mem_info.get("maxmemory", 0),
            "policy": mem_info.get("maxmemory_policy", "unknown"),
        },
        "evicted_keys": mem_info.get("evicted_keys", 0),
        "connected_clients": mem_info.get("connected_clients", 0),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/metrics/prometheus", include_in_schema=False)
async def prometheus_metrics():
    """Prometheus text format metrics for external scraping (Grafana Cloud, Prometheus)."""
    from starlette.responses import Response

    from backend.app.metrics import generate_latest

    return Response(
        content=generate_latest(),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )


@router.get("/garuda-outbox", include_in_schema=False)
async def garuda_outbox_health(request: Request) -> dict[str, Any]:
    """The GARUDA outbox's undrained counts, readable WITHOUT Telegram.

    THE GAP THIS CLOSES. `count_undrained`'s `exhausted` had exactly one
    non-test consumer: `_send_outbox_alarm` in `main_api.py`, which pages over
    Telegram. So the number that says "a job died" could only be heard on the
    wire that dies with it — and on 2026-09-20 that is precisely what happened:
    row 36 (`staff_page_charge_without_webhook`, a charge with no webhook, i.e.
    money) spent all five attempts on a `400 Bad Request: can't parse entities`
    and nothing said so for a day. Cause and signal shared a wire; the silence
    read as health (superscar #2, and W84's rule that healthy silence must be
    provable).

    This endpoint is the OTHER path's eyes. It is deliberately:

    - **unauthenticated**, like the liveness and readiness probes and unlike
      the rest of `/health/*`, because a reader that needs a credential is a
      reader that goes quiet the day the credential does — the failure this
      whole row exists to end;
    - **aggregate only**. No id, no job payload, no `job_type`: a count leaks
      nothing about a customer, while a per-type breakdown on a public URL
      would narrate which of our jobs fail. Whoever is paged reads the detail
      from the database with `scripts/pg.sh`, which is credentialed.

    `degraded` is the field a reader acts on. It is computed HERE rather than
    left to the caller so that two readers cannot disagree about what "bad"
    means — the drift that makes one alarm fire and another stay silent on the
    same number.
    """
    pool = getattr(request.app.state, "db_pool", None)
    if pool is None:
        # Not "healthy": a reader must be able to tell "nothing is stuck" from
        # "I could not look" (#2 — existence is not arming).
        return {
            "status": "unknown",
            "degraded": None,
            "error": "no database pool on app.state",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    try:
        from backend.services.garuda_orders.outbox_consumer import count_undrained

        async with pool.acquire() as conn:
            counts = await count_undrained(conn)
    except Exception as exc:  # broad on purpose: the reason must reach the reader
        logger.warning("garuda-outbox health probe failed: %s", exc)
        return {
            "status": "unknown",
            "degraded": None,
            "error": type(exc).__name__,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    exhausted = counts.get("exhausted", 0)
    older_24h = counts.get("older_than_24h", 0)
    # An hour, not a day, and the reason is a shape the codex/gpt-5.6-terra
    # council seat found here: an UNROUTABLE row (no handler for its
    # `job_type`) has its attempt bump rolled back by `drain_once`, so it
    # never exhausts — it was invisible to both other terms for a full day
    # while every drain pass failed to dispatch it. The drain loop sleeps
    # seconds, so a row still undispatched after an hour is stuck by
    # definition, whatever the reason.
    older_1h = counts.get("older_than_1h", 0)
    degraded = bool(exhausted or older_24h or older_1h)
    return {
        "status": "ok",
        "degraded": degraded,
        "counts": counts,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
