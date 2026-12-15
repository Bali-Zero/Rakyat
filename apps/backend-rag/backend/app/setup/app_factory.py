"""
FastAPI Application Factory

Creates and configures FastAPI application instance with all middleware,
routers, and lifecycle handlers.

Modern Architecture (2026-02-11):
- Uses @asynccontextmanager lifespan API (FastAPI 0.100+)
- Consolidates startup/shutdown in single context manager
- Prevents lifespan conflicts and recursion bugs
"""

import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager, suppress
from typing import Any

from fastapi import FastAPI

from backend.app.core.config import settings
from backend.app.setup.exception_handlers import register_exception_handlers
from backend.app.setup.logging_config import configure_logging
from backend.app.setup.middleware_config import register_middleware
from backend.app.setup.observability import setup_observability
from backend.core.plain_json import PlainJSONResponse

# Configure structured logging FIRST (before any logger is used)
if not getattr(configure_logging, "_done", False):
    configure_logging()
    configure_logging._done = True

logger = logging.getLogger("zantara.backend")


def _assert_roster_source(app: FastAPI) -> None:
    """Staff roster off-repo (2026-10-26): production boots ONLY with the Fly secret TEAM_MEMBERS_JSON.

    A missing, unreadable or empty roster in production is a refusal to start - never a silent empty team.
    Logs a COUNT and a source name, never a record. Non-production: a warning when the roster is empty.
    """
    from backend.core.team_roster import (
        ENV_JSON,
        TeamRosterError,
        load_team_roster,
        roster_required,
        team_roster_source,
    )

    production = roster_required()
    # The loader's own resolution (it strips whitespace): a blank TEAM_MEMBERS_JSON is NOT the env source.
    resolved = team_roster_source()
    source = (
        "env"
        if resolved == f"env:{ENV_JSON}"
        else ("none" if resolved is None else resolved.split(":", 1)[0] + "-source")
    )
    try:
        members = load_team_roster()
    except TeamRosterError as exc:
        if production:
            raise RuntimeError(
                f"team roster: unreadable in production ({source}): refusing to start"
            ) from exc
        logger.warning("team roster: unreadable (%s): %s", source, exc.__class__.__name__)
        members = []
    if production and source != "env":
        raise RuntimeError(
            "team roster: TEAM_MEMBERS_JSON is not set in production (the roster lives off-repo): refusing to start"
        )
    if production and not members:
        raise RuntimeError("team roster: empty in production: refusing to start")
    if not members:
        logger.warning("team roster: empty (%s) - non-production, continuing", source)
    app.state.team_roster_count = len(members)
    app.state.team_roster_source = source
    logger.info("team roster: %d members from %s", len(members), source)


SHUTDOWN_TIMEOUT = 2.0  # seconds per service stop()


async def _safe_stop(name: str, coro, timeout: float | None = None) -> None:
    """Stop a service with timeout (SHUTDOWN_TIMEOUT unless given). Logs warning if it hangs."""
    timeout = SHUTDOWN_TIMEOUT if timeout is None else timeout
    try:
        await asyncio.wait_for(coro, timeout=timeout)
        logger.info("✅ %s stopped", name)
    except asyncio.TimeoutError:
        logger.warning("⚠️ %s stop() timed out after %ss — skipping", name, timeout)
    except Exception as e:
        logger.warning("⚠️ %s stop() error: %s", name, e)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Modern FastAPI lifespan context manager.

    Handles application startup and shutdown in a single, clean context.
    Replaces deprecated @app.on_event("startup") and @app.on_event("shutdown").

    Startup Phase:
    - Initialize AlertService
    - Initialize all backend services (RAG, CRM, Integrations, etc.)

    Shutdown Phase:
    - Stop all background tasks (WebSocket listener, Health Monitor, etc.)
    - Stop autonomous agents (Compliance Monitor, Scheduler)
    - Close HTTP clients and connections

    Args:
        app: FastAPI application instance

    Yields:
        None (control back to FastAPI for request handling)
    """
    # ========== STARTUP PHASE ==========
    # CRITICAL: Yield quickly so uvicorn starts accepting connections.
    # Fly.io health checks require HTTP 200 on /health within 60s grace period.
    # The /health endpoint returns "initializing" when services aren't ready yet.
    logger.info("🚀 Starting ZANTARA backend - deferring heavy service init to background...")
    # Mark this as the heavy RAG process so health.py resource thresholds work correctly.
    # main_api.py sets "light"; without this the memory check silently never fires on the rag VM.
    app.state.process_mode = "rag"

    # P0-0: track startup timing so /health can surface a warmup deadline.
    # Without this, an init that hangs (deadlocked DB pool, slow embedding load,
    # silent Qdrant retry loop) stays "initializing" forever and Fly.io never
    # auto-restarts. See cicatrix STRUCTURAL 2026-04-29.
    app.state.startup_started_at = time.time()
    app.state.startup_complete = False
    app.state.startup_failed = False

    # Staff roster off-repo (2026-10-26): in production, refuse to start without TEAM_MEMBERS_JSON (fast, no I/O beyond env).
    _assert_roster_source(app)

    async def _background_init():
        """Initialize all services in background after server starts listening."""
        # Langfuse POC observability (feat/observability-langfuse-poc).
        # Init here, not in create_app(), because:
        # 1. We're past the uvicorn "accept connections" point — safe to
        #    spend ms on setup without tripping Fly's 60s health grace.
        # 2. Langfuse SDK does its own OTEL tracer_provider registration.
        #    Running in a background task keeps that off the main loop.
        # Heavy pip imports (langfuse, openinference) live inside
        # init_observability(); the no-op path costs ~1ms.
        try:
            from backend.core.observability import init_observability

            await asyncio.to_thread(init_observability, "nuzantara-rag")
        except Exception as e:
            logger.warning("⚠️ Langfuse init skipped: %s", e)

        try:
            from backend.services.monitoring.alert_service import AlertService

            app.state.alert_service = AlertService()
            logger.info("✅ AlertService initialized")
        except Exception as e:
            logger.error("⚠️ Failed to initialize AlertService: %s", e)

        try:
            from backend.app.setup.service_initializer import initialize_services

            await initialize_services(app)
        except Exception as e:
            logger.critical(
                "❌ CRITICAL: Service initialization failed: %s",
                e,
                exc_info=True,
            )
            app.state.startup_failed = True
            app.state.startup_error = str(e)
            return  # Stop background init, health check will report 503

        from backend.app.utils.client_pools import validate_client_pools_on_pool

        await validate_client_pools_on_pool(getattr(app.state, "db_pool", None))

        # The api process owns notification delivery so pending alerts have one sender.
        app.state.notification_scheduler = None
        logger.info("Notification Scheduler runs on the api process")

        # Before ready, so no question can meet it: the first embedding call would otherwise import
        # ~490 openai modules on the event loop and freeze the process for seconds.
        try:
            if settings.embedding_provider == "openai":
                from backend.core.embeddings import preload_openai_embeddings

                await asyncio.to_thread(preload_openai_embeddings)
                logger.info("✅ OpenAI embeddings modules preloaded")
        except Exception as e:
            logger.warning("⚠️ OpenAI embeddings preload failed (non-critical): %s", e)

        # P0-0: mark startup complete so /health stops returning warmup status.
        app.state.startup_complete = True
        logger.info("✅ ZANTARA startup complete - all services ready")

        # FASE 5C: announce intake-writer flag state loudly (WARNING when real
        # commits are active, INFO when dry-run). Never let the flag be silent.
        try:
            from backend.services.intake.writer import log_writer_status

            log_writer_status()
        except Exception as e:  # never let a log line break startup
            logger.warning("⚠️ intake writer status log skipped: %s", e)

        # Warm-up CrossEncoder model in background thread (prevents 10-30s first-request spike)
        try:
            from backend.services.rag.reranker import CrossEncoderReranker

            reranker = CrossEncoderReranker()
            await asyncio.to_thread(lambda: reranker.model)  # triggers _load_model() off event loop
            logger.info("✅ CrossEncoder model warm-up complete")
        except Exception as e:
            logger.warning("⚠️ CrossEncoder warm-up failed (non-critical): %s", e)

        # Eager-warm the AgenticRAGOrchestrator singleton (PENDING-ARMS L345):
        # without this, the first call happens inside the WhatsApp
        # BackgroundTasks job, so the first client reply after every
        # deploy/restart pays the ~5-25s import cost on the client path.
        try:
            from backend.app.deps.orchestrator import warm_orchestrator

            await warm_orchestrator(app)
            logger.info("✅ AgenticRAGOrchestrator singleton warmed at startup")
        except Exception as e:
            logger.warning("⚠️ Orchestrator warm-up failed (non-critical): %s", e)

        # The first legal search also pays a ready check of the index; it has a 6 s budget to keep.
        try:
            from backend.services.rag.agentic import lex_scope

            await lex_scope.warm()
        except Exception as e:
            logger.warning("⚠️ legal_lex_v1 warm-up failed (non-critical): %s", e)

        # Background workers kill switch (2026-04-12 incident).
        # When DISABLE_BACKGROUND_WORKERS=1 we skip every long-running async
        # worker that holds DB connections and retries on failure. These are
        # the ones that poisoned the asyncpg pool during the disk-full cascade:
        # Workflow Queue, Legal Full Ingestion, Practice Status Listener, EventBus.
        # Keep as a safety switch; unset the env var when you want to re-enable.
        app.state._portal_email_worker_task = None
        if os.getenv("DISABLE_BACKGROUND_WORKERS") == "1":
            logger.warning(
                "⚠️ DISABLE_BACKGROUND_WORKERS=1 — skipping Workflow Queue + "
                "Legal Ingestion + Practice Status Listener + EventBus",
            )
            app.state._workflow_worker_task = None
            app.state.workflow_checkpointer = None
            app.state._legal_worker_task = None
            app.state.practice_status_listener = None
            app.state.event_bus = None
        else:
            # Manual portal-message email has a durable message-keyed queue.
            try:
                from backend.services.portal.portal_message_email import (
                    run_worker as portal_email_worker,
                )

                app.state._portal_email_worker_task = asyncio.create_task(
                    portal_email_worker(app.state.db_pool)
                )
                logger.info("Portal message email worker started")
            except Exception as exc:
                logger.error("Portal email worker initialization failed: %s", type(exc).__name__)

            # Initialize Workflow Queue (PG SKIP LOCKED + LangGraph checkpointer)
            try:
                from backend.services.workflow.checkpointer import get_checkpointer
                from backend.services.workflow.queue import run_worker

                db_url = settings.database_url
                app.state.workflow_checkpointer = await get_checkpointer(db_url)

                worker_task = asyncio.create_task(run_worker(app.state.db_pool, app.state))
                app.state._workflow_worker_task = worker_task
                logger.info("✅ Workflow queue worker started (PG SKIP LOCKED)")
            except Exception as e:
                logger.error("⚠️ Failed to initialize Workflow Queue: %s", e)

            # Initialize Legal Full Ingestion Worker
            try:
                from backend.services.ingestion.legal_full_ingestion_worker import (
                    run_worker as legal_run_worker,
                )

                legal_worker_task = asyncio.create_task(
                    legal_run_worker(app.state.db_pool, app.state)
                )
                app.state._legal_worker_task = legal_worker_task
                logger.info("✅ Legal ingestion worker started (PG SKIP LOCKED)")
            except Exception as e:
                logger.error("⚠️ Failed to initialize Legal Ingestion Worker: %s", e)

            # Initialize Practice Status Listener (M4 + M5)
            # Listens on pg_notify 'practice_changed' channel for real-time email dispatch:
            # - M4: payment_status → 'paid' → payment confirmation to client + team member
            # - M5: status milestone (on_process / submitted / approved / completed) → client email
            try:
                from backend.services.crm.practice_status_listener import PracticeStatusListener

                db_dsn = settings.database_url
                practice_listener = PracticeStatusListener(
                    db_dsn=db_dsn,
                    db_pool=app.state.db_pool,
                )
                await practice_listener.start()
                app.state.practice_status_listener = practice_listener
                logger.info("✅ Practice Status Listener started (M4 + M5 notifications)")
            except Exception as e:
                logger.error("⚠️ Failed to initialize Practice Status Listener: %s", e)

            # Initialize EventBus (PG LISTEN/NOTIFY + in-process pub/sub)
            # Extends PracticeStatusListener pattern to client_changed, compliance_alert
            try:
                from backend.services.events.event_bus import EventBus
                from backend.services.events.handlers import register_handlers

                event_bus = EventBus(
                    db_dsn=settings.database_url,
                    db_pool=app.state.db_pool,
                )
                await event_bus.start()
                register_handlers(event_bus, app.state.db_pool)
                # Phase 3 TICKET A.2 — crm-cell HGT pattern broadcasting
                # (subscribes to practice.status_changed + lkpm.ingest_completed
                # in addition to compliance_handlers). See spec v2:
                # research/symbiosis/2026-05-12-ticket-a2-narrow-spec.md
                try:
                    from backend.services.events.handlers.crm_hgt_handlers import (
                        register_crm_hgt_handlers,
                    )

                    register_crm_hgt_handlers(event_bus)
                except Exception as crm_exc:
                    logger.warning(
                        "⚠️ crm_hgt_handlers registration failed (non-fatal): %s", crm_exc
                    )
                app.state.event_bus = event_bus
                logger.info("✅ EventBus started (client_changed, compliance_alert)")
            except Exception as e:
                logger.error("⚠️ Failed to initialize EventBus: %s", e)

            # Initialize WebhookProcessor (P0-6 zero-crash audit 2026-04-29)
            # Drains the inbound_webhooks table populated by ack-first
            # webhook routers (whatsapp, telegram, instagram, twitter).
            # Handles failures + Fly machine crash recovery via PG LISTEN
            # on inbound_webhook_queued + 5s polling fallback.
            try:
                from backend.services.channels.webhook_processor import (
                    WebhookProcessor,
                )

                # Per-channel handlers retry the same business logic the
                # routers normally invoke synchronously. They re-route via
                # the existing ChannelRouter on app.state.channel_router.
                async def _route_via_channel_router(channel_name: str, payload: dict) -> None:
                    cr = getattr(app.state, "channel_router", None)
                    if cr is None:
                        raise RuntimeError(
                            "ChannelRouter not initialized — cannot retry "
                            f"inbound {channel_name} webhook"
                        )
                    await cr.route_message(channel_name, payload)

                # WhatsApp recovery is scope-aware (2026-08-25 double-reply
                # scar prong 2): a meta-inbox-targeted payload must recover
                # through process_meta_inbox_payload (idempotent, passes the
                # wa_reply_claims gate), never through the retired
                # ChannelRouter pipeline used for every other channel. A payload for
                # any other number is closed with an explicit reason; a payload
                # that cannot be classified still goes to ChannelRouter.
                async def _route_whatsapp(payload: dict) -> str | None:
                    from backend.app.routers.whatsapp_chat import (
                        route_whatsapp_recovery,
                    )

                    return await route_whatsapp_recovery(
                        payload,
                        db_pool=app.state.db_pool,
                        legacy_route=lambda p: _route_via_channel_router("whatsapp", p),
                    )

                webhook_processor = WebhookProcessor(
                    db_pool=app.state.db_pool,
                    handlers={
                        "whatsapp": _route_whatsapp,
                        "telegram": lambda p: _route_via_channel_router("telegram", p),
                        "instagram": lambda p: _route_via_channel_router("instagram", p),
                        "twitter": lambda p: _route_via_channel_router("twitter", p),
                    },
                )
                await webhook_processor.start()
                app.state.webhook_processor = webhook_processor
                logger.info("✅ WebhookProcessor started (whatsapp+telegram+instagram+twitter)")
            except Exception as e:
                logger.error("⚠️ Failed to initialize WebhookProcessor: %s", e)

    # Schedule background initialization
    init_task = asyncio.create_task(_background_init())
    app.state._init_task = init_task

    logger.info("✅ Server listening - background service init started")

    # ========== YIELD CONTROL TO FASTAPI ==========
    # Application runs and handles requests immediately.
    # /health returns "initializing" until services are ready.
    yield

    # Wait for background init to complete before shutdown
    if not init_task.done():
        logger.info("Waiting for background init to complete before shutdown...")
        init_task.cancel()
        with suppress(asyncio.CancelledError):
            await init_task

    # ========== SHUTDOWN PHASE ==========
    logger.info("🛑 Shutting down ZANTARA services...")

    # Practice Status Listener (M4 + M5) FIRST: it stops receiving, lets the changes already
    # received finish their emails within its own budget and names the rest, while the pool and
    # the HTTP clients are still open and before the machine's kill_timeout runs out.
    practice_listener = getattr(app.state, "practice_status_listener", None)
    if practice_listener:
        from backend.services.crm.practice_status_listener import STOP_BUDGET_S

        await _safe_stop(
            "Practice Status Listener", practice_listener.stop(), timeout=STOP_BUDGET_S
        )

    # Flush Langfuse next — before httpx clients close, so the SDK can
    # still POST its span buffer to cloud.langfuse.com. The machines run
    # with Fly's default kill_timeout (5 s); Langfuse flush is bounded by
    # LANGFUSE_FLUSH_INTERVAL (1s default). Runs off-loop to avoid blocking
    # the event loop on HTTP.
    try:
        from backend.core.observability import shutdown_observability

        await asyncio.to_thread(shutdown_observability)
        logger.info("✅ Langfuse flushed")
    except Exception as e:
        logger.warning("⚠️ Langfuse shutdown skipped: %s", e)

    portal_email_task = getattr(app.state, "_portal_email_worker_task", None)
    if portal_email_task and not portal_email_task.done():
        portal_email_task.cancel()
        with suppress(asyncio.CancelledError):
            await portal_email_task

    # Shutdown Workflow Queue Worker
    workflow_worker_task = getattr(app.state, "_workflow_worker_task", None)
    if workflow_worker_task and not workflow_worker_task.done():
        workflow_worker_task.cancel()
        with suppress(asyncio.CancelledError):
            await workflow_worker_task
        logger.info("✅ Workflow queue worker stopped")

    # Shutdown Legal Ingestion Worker
    legal_worker_task = getattr(app.state, "_legal_worker_task", None)
    if legal_worker_task and not legal_worker_task.done():
        legal_worker_task.cancel()
        with suppress(asyncio.CancelledError):
            await legal_worker_task
        logger.info("✅ Legal ingestion worker stopped")

    # Close LangGraph checkpointer psycopg3 pool
    try:
        from backend.services.workflow.checkpointer import close_checkpointer

        await close_checkpointer()
    except Exception as e:
        logger.debug("Checkpointer close skipped: %s", e)

    # Close the intake→CRM push HTTP client (Golden Rule 10 — persistent client)
    try:
        from backend.services.intake.crm_push import close_client as close_crm_push_client

        await close_crm_push_client()
    except Exception as e:
        logger.debug("CRM push client close skipped: %s", e)

    # NOTE: there is no shutdown for the WebSocket Redis Listener, the Compliance Monitor or
    # the Autonomous Scheduler: nothing starts them. Their starter, _init_background_services(),
    # was disabled for the omnichannel stabilization and then deleted.

    # Shutdown ConfirmationService (VASSAL Phase 3) — before Redis closes
    confirmation_service = getattr(app.state, "confirmation_service", None)
    if confirmation_service:
        await _safe_stop("ConfirmationService", confirmation_service.stop())

    # Shutdown Health Monitor
    health_monitor = getattr(app.state, "health_monitor", None)
    if health_monitor:
        await _safe_stop("Health Monitor", health_monitor.stop())
        if hasattr(health_monitor, "close"):
            await _safe_stop("Health Monitor close", health_monitor.close())

    # Shutdown Metrics Pusher
    metrics_pusher_task = getattr(app.state, "metrics_pusher_task", None)
    if metrics_pusher_task:
        metrics_pusher_task.cancel()
        with suppress(asyncio.CancelledError):
            await metrics_pusher_task
        logger.info("✅ Metrics Pusher stopped")

    # Shutdown Notification Scheduler
    notification_scheduler = getattr(app.state, "notification_scheduler", None)
    if notification_scheduler:
        await _safe_stop("Notification Scheduler", notification_scheduler.stop())

    # Shutdown Daily Check-in Notifier
    daily_notifier = getattr(app.state, "daily_notifier", None)
    if daily_notifier:
        await _safe_stop("Daily Check-in Notifier", daily_notifier.stop())

    # Shutdown Weekly Email Reporter
    weekly_reporter = getattr(app.state, "weekly_reporter", None)
    if weekly_reporter:
        await _safe_stop("Weekly Email Reporter", weekly_reporter.stop())

    # Shutdown Team Timesheet Service (auto-logout monitor)
    ts_service = getattr(app.state, "ts_service", None)
    if ts_service:
        await _safe_stop("Timesheet Service", ts_service.stop_auto_logout_monitor())

    # Shutdown Attendance Monitor (escalation + daily digest schedulers)
    attendance_monitor = getattr(app.state, "attendance_monitor", None)
    if attendance_monitor:
        await _safe_stop(
            "Attendance Monitor",
            attendance_monitor.stop_schedulers(),
        )

    # Shutdown EventBus
    event_bus = getattr(app.state, "event_bus", None)
    if event_bus:
        await _safe_stop("EventBus", event_bus.stop())

    # Shutdown WebhookProcessor (P0-6)
    webhook_processor = getattr(app.state, "webhook_processor", None)
    if webhook_processor:
        await _safe_stop("WebhookProcessor", webhook_processor.stop())

    # Shutdown Database Health Check Loop
    db_health_check_task = getattr(app.state, "db_health_check_task", None)
    if db_health_check_task:
        db_health_check_task.cancel()
        with suppress(asyncio.CancelledError):
            await db_health_check_task
        logger.info("✅ Database Health Check Loop stopped")

    # SYSTEMATIC CLEANUP of persistent HTTP clients and service connections
    # This addresses Stream I: HTTP Client Lifecycle Consolidation
    logger.info("🧹 Performing systematic service cleanup...")

    services_to_close = [
        "alert_service",
        "search_service",
        # SearchService shares this manager but does not own its shutdown hook.
        "collection_manager",
        "ai_client",
        "intelligent_router",
        "tool_executor",
        "mcp_client",
        "faq_cache",
        "memory_service",
        "activity_logger",
        "team_drive_service",
        "vision_rag",
        "pdf_vision_service",
        "jurnal_service",
        "github_publisher",
        "scraper",
        "enrichment_service",
        "nlm_enrichment_service",
        "prime_nexus_service",
    ]

    for attr_name in services_to_close:
        service = getattr(app.state, attr_name, None)
        if service and hasattr(service, "close"):
            try:
                # Call async close method
                if asyncio.iscoroutinefunction(service.close):
                    await service.close()
                else:
                    service.close()
                logger.info("✅ Service '%s' closed successfully", attr_name)
            except Exception as e:
                logger.warning("⚠️ Error closing service '%s': %s", attr_name, e)

    # Explicitly close any remaining HTTPX clients in state (backup check)
    for attr_name, attr_val in app.state.__dict__.items():
        if attr_name not in services_to_close and hasattr(attr_val, "close"):
            # Check if it looks like an httpx.AsyncClient or our service
            if "client" in attr_name.lower() or "service" in attr_name.lower():
                try:
                    if asyncio.iscoroutinefunction(attr_val.close):
                        await attr_val.close()
                    else:
                        attr_val.close()
                    logger.info("✅ Additional service '%s' closed", attr_name)
                except Exception as close_err:
                    logger.debug("Could not close '%s': %s", attr_name, close_err)

    # Close channel adapter HTTP clients (security audit 2026-04-03)
    channel_router = getattr(app.state, "channel_router", None)
    if channel_router and hasattr(channel_router, "_adapters"):
        for name, adapter in channel_router._adapters.items():
            if hasattr(adapter, "close"):
                try:
                    await adapter.close()
                    logger.info("✅ Channel adapter '%s' closed", name)
                except Exception as e:
                    logger.debug("Could not close adapter '%s': %s", name, e)

    # Close persistent Qdrant health check client
    try:
        from backend.app.routers.health import close_qdrant_health_client

        await close_qdrant_health_client()
        logger.info("✅ Qdrant health check client closed")
    except Exception as e:
        logger.debug("Qdrant health client close: %s", e)

    # Close persistent KBLI Notebook Qdrant client
    try:
        from backend.app.routers.kbli_notebook import close_kbli_http_client

        await close_kbli_http_client()
        logger.info("✅ KBLI Notebook Qdrant client closed")
    except ImportError:
        pass
    except Exception as e:
        logger.warning("⚠️ Error closing KBLI Notebook Qdrant client: %s", e)

    # Close asyncpg database pool (not in services_to_close because it uses .close() differently)
    db_pool = getattr(app.state, "db_pool", None)
    if db_pool:
        try:
            await db_pool.close()
            logger.info("✅ Database pool closed")
        except Exception as e:
            logger.warning("⚠️ Error closing database pool: %s", e)

    # Module-level client cleanups (Addressing global clients in specific services)
    try:
        from backend.services.rag.kg_subgraph_property import close_property_subgraph_client

        await close_property_subgraph_client()
        logger.info("✅ Property Subgraph module client closed")
    except ImportError:
        pass
    except Exception as e:
        logger.warning("⚠️ Error closing Property Subgraph client: %s", e)

    try:
        from backend.services.misc.autonomous_scheduler import close_scheduler_client

        await close_scheduler_client()
        logger.info("✅ Autonomous Scheduler module client closed")
    except ImportError:
        pass
    except Exception as e:
        logger.warning("⚠️ Error closing Scheduler client: %s", e)

    try:
        from backend.services.rag.agentic.tools import close_agentic_tools_client

        await close_agentic_tools_client()
        logger.info("✅ Agentic Tools module client closed")
    except ImportError:
        pass
    except Exception as e:
        logger.warning("⚠️ Error closing Agentic Tools client: %s", e)

    # LLM provider HTTP client cleanups (S04 solidification)
    try:
        from backend.llm.ollama_client import close_ollama_client

        await close_ollama_client()
        logger.info("✅ Ollama module client closed")
    except ImportError:
        pass
    except Exception as e:
        logger.warning("⚠️ Error closing Ollama client: %s", e)

    try:
        from backend.llm.deepseek_client import close_deepseek_client

        await close_deepseek_client()
        logger.info("✅ DeepSeek module client closed")
    except ImportError:
        pass
    except Exception as e:
        logger.warning("⚠️ Error closing DeepSeek client: %s", e)

    # Close the persistent httpx.AsyncClient used by the email pipeline
    # (Golden Rule #10). Lazy-created on first use by get_email_client().
    try:
        from backend.services.notifications.email_http import close_email_client

        await close_email_client()
        logger.info("✅ Email http client closed")
    except ImportError:
        pass
    except Exception as e:
        logger.warning("⚠️ Error closing email http client: %s", e)

    # P0-5 fase 2 (2026-04-29): close every module-level lazy-singleton
    # AsyncClient introduced by the httpx mass rewrite. Each importer is
    # individually try/except'd so a missing module never blocks shutdown.
    _p0_5_close_hooks = (
        ("backend.services.publisher.linkedin_publisher", "close_linkedin_publisher_client"),
        ("backend.services.publisher.x_publisher", "close_x_publisher_client"),
        ("backend.services.newsletter.publisher", "close_newsletter_publisher_client"),
        ("backend.services.visual.fireworks_fallback", "close_fireworks_client"),
        ("backend.services.visual.vision_qa", "close_vision_qa_client"),
        ("backend.services.layout.layout_qa", "close_layout_qa_client"),
        ("backend.services.review.telegram_adapter", "close_review_telegram_client"),
        ("backend.services.measurer.meta_graph_sampler", "close_meta_graph_sampler_client"),
        ("backend.services.measurer.brevo_stats_client", "close_brevo_stats_client"),
        ("backend.services.measurer.ig_graph_sensor", "close_ig_graph_sensor_client"),
        ("backend.services.intel.intel_validators", "close_intel_validators_client"),
        ("backend.self_healing.checks.http_api", "close_http_api_check_client"),
        ("backend.services.compliance.lkpm_ready_pack", "close_brevo_client"),
    )
    for module_path, close_name in _p0_5_close_hooks:
        try:
            module = __import__(module_path, fromlist=[close_name])
            close_fn = getattr(module, close_name, None)
            if close_fn is None:
                continue
            await close_fn()
            logger.info("✅ P0-5 client closed: %s.%s", module_path, close_name)
        except ImportError:
            pass
        except Exception as e:
            logger.warning("⚠️ P0-5 close error %s.%s: %s", module_path, close_name, e)

    logger.info("✅ ZANTARA shutdown complete")


def create_app() -> FastAPI:
    """
    Create and configure FastAPI application instance.

    Modern Architecture (2026-02-11):
    1. Creates FastAPI instance with lifespan context manager
    2. Configures observability (Prometheus, OpenTelemetry)
    3. Registers middleware (CORS, Auth, Tracing, Error Monitoring, Rate Limiting)
    4. Includes all routers
    5. Lifecycle managed via @asynccontextmanager (no @app.on_event)

    Returns:
        Configured FastAPI application instance with modern lifespan handling
    """
    # Setup FastAPI with modern lifespan context manager
    app = FastAPI(
        title=settings.PROJECT_NAME,
        openapi_url=f"{settings.API_V1_STR}/openapi.json",
        debug=settings.log_level == "DEBUG",  # Environment-based debug mode
        lifespan=lifespan,  # Modern lifespan API (replaces @app.on_event)
        default_response_class=PlainJSONResponse,
    )

    # Register global exception handlers (MUST be before middleware to catch all exceptions)
    register_exception_handlers(app)

    # Register middleware (CORS, Auth, Tracing, Error Monitoring, Rate Limiting)
    register_middleware(app)

    # Include routers (lazy imports to speed up module load)
    from backend.app.setup.router_registration import include_routers

    include_routers(app)

    # FastAPI/Pydantic omit model_validator cross-field conditionals from
    # runtime OpenAPI. The frontend derives its TypeScript contract from this
    # document, so inject the exact same reviewed Decision allOf blocks used
    # by the standalone Visa Engine JSON-Schema export.
    from backend.services.visa_engine.schema_export import (
        inject_openapi_decision_conditionals,
    )

    default_openapi = app.openapi

    def _openapi_with_visa_decision_conditionals() -> dict[str, Any]:
        schema = default_openapi()
        inject_openapi_decision_conditionals(schema)
        return schema

    app.openapi = _openapi_with_visa_decision_conditionals

    # GARUDA VOA public router (`garuda_voa_public.py`) validates `result_id`
    # by hand, never as a Pydantic path constraint, so FastAPI's automatic
    # 422-on-any-parameterized-route default documents an outcome that
    # cannot occur on two of its operations. Chained AFTER the visa-decision
    # wrapper above, not replacing it — see that function's own call to
    # `default_openapi()` for why chaining (not reassigning `app.openapi`
    # directly) is required to keep both fixes live.
    from backend.app.routers.garuda_voa_public import (
        mark_idempotency_key_required,
        strip_unreachable_validation_errors,
    )

    default_openapi_with_visa_conditionals = app.openapi

    def _openapi_with_garuda_voa_fix() -> dict[str, Any]:
        # Two scoped GARUDA transforms, composed in one wrapper: the 422
        # strip, and the `Idempotency-Key` required flag the frozen contract
        # declares and FastAPI cannot infer from an optional `Header`.
        return mark_idempotency_key_required(
            strip_unreachable_validation_errors(default_openapi_with_visa_conditionals())
        )

    app.openapi = _openapi_with_garuda_voa_fix

    from backend.app.routers.root_endpoints import router as root_router

    app.include_router(root_router)

    from backend.app.routers.audio import router as audio_router

    app.include_router(audio_router, prefix="/api")

    from backend.app.routers.system_observability import router as system_observability_router

    app.include_router(system_observability_router)

    # Setup rate limiter for article composer (must be after router inclusion)
    from slowapi import _rate_limit_exceeded_handler
    from slowapi.errors import RateLimitExceeded

    from backend.app.routers import article_composer

    app.state.limiter = article_composer.limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

    # Lifecycle is handled by lifespan context manager (passed to FastAPI constructor)
    # No need for register_startup_handlers/register_shutdown_handlers

    # Setup observability (Prometheus + OpenTelemetry)
    setup_observability(app)

    return app
