"""
Router Manifest — Single source of truth for all router declarations.

SCAR CONTEXT: PRs #54, #55, #60 shipped routers only in include_routers()
but missed include_light_routers() (used by main_api in production).
Result: /api/experience, /api/skill, /api/metabolic silently 404'd in prod.

This manifest makes it structurally impossible to repeat that mistake.
Each router is declared ONCE with its process_groups. The include_*
functions read this manifest instead of maintaining separate import lists.

Registration ORDER is data too (it decides which of two overlapping paths wins),
so each registration target has an order list below. A router that is declared
but not yet listed in an order list is still registered, after the listed ones,
in manifest order: forgetting the order list can no longer cause a 404.

HOW TO ADD A NEW ROUTER:
  1. Create your router file in backend/app/routers/
  2. Add a RouterEntry below (alphabetical order)
  3. Set process_groups: {"api"} for light, {"rag"} for heavy, {"api","rag"} for both
  4. Optional: add its key to the _ORDER_* lists if its position matters
  5. Run: PYTHONPATH=. pytest backend/tests/setup/ -q
  6. Done. No other file needs editing.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class RouterEntry:
    """Single router declaration in the manifest.

    Attributes:
        name: Module name under backend.app.routers (e.g. "auth").
              For module routers, use dotted path (e.g. "modules.knowledge").
        process_groups: Which Fly.io processes include this router.
                       "api" = main_api (light, public HTTP)
                       "rag" = main_rag (heavy, internal RAG)
        attr: Attribute name on the imported module (default "router").
              Use for multi-router modules (e.g. "v1_router", "webhook_router").
        prefix: Optional prefix override for include_router().
        condition: Optional callable returning bool — if False, router is skipped.
                  Must be cheap (reads settings, no I/O).
        tags: Descriptive tags for documentation/filtering.
        import_path: Full import path override (for module routers not in
                    backend.app.routers). If None, uses f"backend.app.routers.{name}".
        import_when_disabled: Import the module even when `condition` is False
                    (it was always imported before the manifest drove registration).
    """

    name: str
    process_groups: frozenset[str]
    attr: str = "router"
    prefix: str | None = None
    condition: Callable[[], bool] | None = None
    tags: tuple[str, ...] = ()
    import_path: str | None = None
    import_when_disabled: bool = False


# Valid process groups — enforce typo prevention
PROCESS_GROUPS = frozenset({"api", "rag"})

# Shorthand constants for readability
_API = frozenset({"api"})
_RAG = frozenset({"rag"})
_BOTH = frozenset({"api", "rag"})


def _is_debug_enabled() -> bool:
    """Condition for debug router: enabled in dev/staging or when ADMIN_API_KEY is set."""
    from backend.app.core.config import settings

    return settings.environment.lower() != "production" or bool(settings.admin_api_key)


def _is_autonomous_lab_enabled() -> bool:
    """Condition for the internal autonomous lab draft API."""
    from backend.app.core.config import settings

    return settings.autonomous_lab_enabled


def _is_garuda_flow_enabled() -> bool:
    """Condition for the owner-only GARUDA archive support router."""
    from backend.app.core.config import settings

    return settings.garuda_flow_enabled


def _get_api_v1_prefix() -> str:
    from backend.app.core.config import settings

    return settings.API_V1_STR


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# CANONICAL ROUTER MANIFEST
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#
# Alphabetical order. One entry per router attribute.
# process_groups: _API (light/public), _RAG (heavy/internal), _BOTH
#
# To add a new router: insert one RouterEntry, run tests. Done.
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

ROUTER_MANIFEST: tuple[RouterEntry, ...] = (
    # ── Accounting (cash-control for Asya) ──
    RouterEntry(name="accounting", process_groups=_API, tags=("crm-accounting",)),
    RouterEntry(name="accounting_proofs", process_groups=_API, tags=("crm-accounting",)),
    RouterEntry(name="accounting_splits", process_groups=_API, tags=("crm-accounting",)),
    # ── Admin ──
    RouterEntry(name="admin_conversation_cleanup", process_groups=_API, tags=("admin",)),
    RouterEntry(name="admin_crm_kg", process_groups=_API, tags=("admin", "crm-kg")),
    RouterEntry(name="admin_drive_auth", process_groups=_API, tags=("admin", "drive")),
    RouterEntry(name="admin_drive_health", process_groups=_API, tags=("admin", "drive")),
    RouterEntry(name="admin_drive_refresh", process_groups=_API, tags=("admin", "drive")),
    RouterEntry(name="admin_drive_setup", process_groups=_API, tags=("admin", "drive")),
    RouterEntry(name="admin_email_health", process_groups=_API, tags=("admin", "email")),
    RouterEntry(name="admin_logs", process_groups=_API, tags=("admin",)),
    RouterEntry(name="admin_pii", process_groups=_API, tags=("admin", "pii", "compliance")),
    RouterEntry(name="admin_practice_auto_create", process_groups=_API, tags=("admin",)),
    RouterEntry(name="admin_rate_limit", process_groups=_BOTH, tags=("admin", "rate-limit")),
    RouterEntry(name="admin_self_healing", process_groups=_BOTH, tags=("admin", "self-healing")),
    RouterEntry(name="admin_team_activity", process_groups=_API, tags=("admin",)),
    RouterEntry(name="admin_zoho_auth", process_groups=_API, tags=("admin", "integrations")),
    # ── Agent / AI ──
    RouterEntry(name="agent", process_groups=_RAG, tags=("agent",)),
    RouterEntry(name="assistants_control_board", process_groups=_BOTH, tags=("admin", "assistants")),
    # ── Assets (Tigris upload proxy) ──
    RouterEntry(name="asset_upload", process_groups=_API, tags=("assets", "tigris", "wr2", "wr3")),
    RouterEntry(name="agents", process_groups=_RAG, tags=("agent",)),
    RouterEntry(name="agentic_rag", process_groups=_RAG, tags=("agent", "rag")),
    RouterEntry(name="autonomous_agents", process_groups=_RAG, tags=("agent",)),
    RouterEntry(name="autonomous_execution", process_groups=_RAG, tags=("agent",)),
    RouterEntry(
        name="autonomous_lab",
        process_groups=_API,
        condition=_is_autonomous_lab_enabled,
        tags=("autonomous-lab", "internal"),
    ),
    # ── Analytics ──
    RouterEntry(name="analytics", process_groups=_API, tags=("analytics",)),
    RouterEntry(name="article_composer", process_groups=_API, tags=("blog",)),
    # ── Auth / Core ──
    RouterEntry(name="auth", process_groups=_API, tags=("core",)),
    RouterEntry(name="blog_ask", process_groups=_RAG, tags=("blog", "rag")),
    # ── Bridge ──
    RouterEntry(name="bridge", process_groups=_API, tags=("infra",)),
    # ── CELL ──
    RouterEntry(name="cell_status", process_groups=_API, tags=("cell",)),
    # ── Channels ──
    RouterEntry(name="channels", process_groups=_API, tags=("channels",)),
    RouterEntry(name="channel_health", process_groups=_API, tags=("channels", "health")),
    # ── CRM ──
    RouterEntry(name="crm_analytics", process_groups=_API, tags=("crm",)),
    RouterEntry(name="crm_clients", process_groups=_RAG, tags=("crm", "rag")),
    RouterEntry(name="crm_client_drafts", process_groups=_BOTH, tags=("crm",)),
    RouterEntry(name="crm_client_messages", process_groups=_BOTH, tags=("crm",)),
    RouterEntry(name="crm_renewals", process_groups=_BOTH, tags=("crm",)),
    RouterEntry(name="crm_clients_documents", process_groups=_API, tags=("crm",)),
    RouterEntry(name="crm_company", process_groups=_API, tags=("crm",)),
    RouterEntry(name="crm_enhanced", process_groups=_RAG, tags=("crm", "rag")),
    RouterEntry(name="crm_enhanced_alerts", process_groups=_API, tags=("crm",)),
    RouterEntry(name="crm_enhanced_documents", process_groups=_API, tags=("crm",)),
    RouterEntry(name="crm_guardian_drive", process_groups=_API, tags=("crm", "drive")),
    RouterEntry(name="crm_intelligence", process_groups=_API, tags=("crm", "intelligence")),
    RouterEntry(name="crm_interactions", process_groups=_API, tags=("crm",)),
    RouterEntry(name="crm_notifications", process_groups=_API, tags=("crm",)),
    RouterEntry(name="team_invites_messaging", process_groups=_API, tags=("crm", "portal")),
    RouterEntry(name="crm_practice_delivery", process_groups=_BOTH, tags=("crm", "portal")),
    RouterEntry(name="payment_proofs_internal", process_groups=_API, tags=("accounting",)),
    RouterEntry(name="crm_practice_summary", process_groups=_BOTH, tags=("crm",)),
    RouterEntry(name="crm_visa_followup", process_groups=_BOTH, tags=("crm",)),
    RouterEntry(name="crm_practices", process_groups=_RAG, tags=("crm", "rag")),
    RouterEntry(name="crm_related_subjects", process_groups=_API, tags=("crm",)),
    RouterEntry(
        name="crm_related_registry_read", process_groups=_API, tags=("crm-related-registry",)
    ),
    RouterEntry(
        name="crm_related_link_reviews", process_groups=_API, tags=("crm-related-registry",)
    ),
    RouterEntry(name="crm_duties", process_groups=_API, tags=("crm",)),
    # ── Conversations / Memory ──
    RouterEntry(name="conversations", process_groups=_RAG, tags=("memory",)),
    # ── Dashboard ──
    RouterEntry(name="dashboard", process_groups=_RAG, tags=("dashboard",)),
    RouterEntry(name="dashboard_featured_articles", process_groups=_RAG, tags=("dashboard",)),
    RouterEntry(name="dashboard_summary", process_groups=_RAG, tags=("dashboard",)),
    # ── Debug (conditional) ──
    RouterEntry(
        name="debug",
        attr="router",
        process_groups=_API,
        condition=_is_debug_enabled,
        import_when_disabled=True,
        tags=("debug",),
    ),
    RouterEntry(
        name="debug",
        attr="v1_router",
        process_groups=_API,
        condition=_is_debug_enabled,
        import_when_disabled=True,
        tags=("debug",),
    ),
    # ── Documents ──
    RouterEntry(name="documents_proxy", process_groups=_API, tags=("integrations",)),
    # ── Dream ──
    RouterEntry(name="dream", process_groups=_RAG, tags=("module",)),
    # ── Dynamic Pricing ──
    # _BOTH since 2026-07-25: the public website renders prices from PricingTool
    # (Golden Rule #11) and reaches the backend through the light _API process.
    # While this router was _RAG-only there was NO pricing route on the public
    # surface at all, so every client-facing price was necessarily a hardcoded
    # literal. Only GET /api/pricing/service is auth-exempt (see
    # backend/app/auth/public_endpoints.py); /all and /search keep requiring
    # auth on both processes. POST /scenario is retired (answers 410 Gone) and
    # split out below as _RAG-only: on the api process it is not a local route,
    # the rag_proxy catch-all (HEAVY_PREFIXES "/api/pricing") forwards it.
    RouterEntry(name="dynamic_pricing", process_groups=_BOTH, tags=("pricing",)),
    RouterEntry(
        name="dynamic_pricing",
        attr="scenario_router",
        process_groups=_RAG,
        tags=("pricing",),
    ),
    # ── E33 Second Home (internal console, F4a case entrance) ──
    RouterEntry(name="e33_cases", process_groups=_API, tags=("e33",)),
    # ── EventBus ──
    RouterEntry(name="event_bus", process_groups=_API, tags=("infra",)),
    # ── Experience / Skill / Metabolic (SCAR: PR #54/#55/#60) ──
    # These are LIGHT routers (SQLite local, no RAG deps) — must be in api group.
    # Originally misclassified as rag-only, causing 404 in production.
    RouterEntry(name="experience", process_groups=_API, tags=("cell", "scar-pr54")),
    RouterEntry(name="skill", process_groups=_API, tags=("cell", "scar-pr55")),
    RouterEntry(name="metabolic_health", process_groups=_API, tags=("cell", "scar-pr60")),
    # ── Federation / Feedback ──
    RouterEntry(name="federation", process_groups=_API, tags=("agent",)),
    RouterEntry(name="feedback", process_groups=_API, tags=("core",)),
    RouterEntry(name="frontend_metrics", process_groups=_API, tags=("observability", "frontend")),
    # ── Funnel (cross-funnel lead tracking, pre-auth) ──
    RouterEntry(name="funnel", process_groups=_API, tags=("funnel",)),
    # ── GARUDA assignee enumeration (CRM-side of the contract-frozen prefix) ──
    # NOT part of the frozen /api/visa/voa contract, and deliberately not under
    # that prefix: the staff picker this serves was fed by the CRM roster
    # (GET /api/team/members) before it, and the roster lists rows
    # `assignPractice` refuses. Same actor resolution and same admin test as
    # garuda_staff_router; no GARUDA_PUBLIC_ENABLED mount condition — see
    # garuda_assignment_targets.py's module docstring for why a fourth copy of
    # that reader would buy nothing.
    RouterEntry(
        name="garuda_assignment_targets",
        process_groups=_API,
        tags=("visa", "garuda", "staff", "crm"),
    ),
    # ── GARUDA VOA L3 checkout + orders (contract-frozen) ──
    # No mount-time condition: mirrors garuda_voa_public below — the flag
    # (GARUDA_PUBLIC_ENABLED) is re-checked per-request by the router's own
    # dependencies, not gated at mount. One authoritative gate, not two.
    RouterEntry(
        name="garuda_orders_router",
        process_groups=_API,
        tags=("visa", "garuda", "checkout", "orders"),
    ),
    # ── GARUDA VOA (owner-only historical archive; preview is stateless) ──
    RouterEntry(
        name="garuda_voa",
        process_groups=_API,
        condition=_is_garuda_flow_enabled,
        tags=("visa", "internal", "garuda"),
    ),
    # ── GARUDA VOA public eligibility funnel (contract-frozen, L2) ──
    # No mount-time condition: the router mounts unconditionally and each of
    # its 3 routes re-checks GARUDA_PUBLIC_ENABLED from the environment on
    # every request (garuda_voa_public.py::_public_enabled), returning 404
    # via the closed error vocabulary when unset/false. Default OFF.
    RouterEntry(
        name="garuda_voa_public",
        process_groups=_API,
        tags=("visa", "garuda", "public"),
    ),
    # ── GARUDA VOA magic-link authentication (contract-frozen, L4) ──
    # Same no-mount-time-condition posture as garuda_voa_public/
    # garuda_orders_router above: GARUDA_PUBLIC_ENABLED is re-checked
    # per-request by the router's own dependency, not gated at mount.
    RouterEntry(
        name="garuda_portal_auth",
        process_groups=_API,
        tags=("visa", "garuda", "public", "auth"),
    ),
    # ── GARUDA VOA documents + OCR hinge (contract-frozen, L5) ──
    # Same no-mount-time-condition posture as the other three garuda_voa*
    # routers above. Production store defaults fail-closed (503) until L1's
    # retention-covered store exists — see garuda_documents_router.py's
    # module docstring for the full three-blocker chain.
    RouterEntry(
        name="garuda_documents_router",
        process_groups=_API,
        tags=("visa", "garuda", "documents"),
    ),
    # ── GARUDA VOA staff surface (step 8, contract-frozen PR-02..PR-11) ──
    # Same no-mount-time-condition posture as the other four garuda_voa*
    # routers above: GARUDA_PUBLIC_ENABLED is re-checked per-request by the
    # router's own dependency, not gated at mount.
    RouterEntry(
        name="garuda_staff_router",
        process_groups=_API,
        tags=("visa", "garuda", "staff"),
    ),
    # ── Google Drive / Integrations ──
    RouterEntry(name="google_drive", process_groups=_API, tags=("integrations",)),
    # ── Guardian ──
    RouterEntry(name="guardian", process_groups=_API, tags=("guardian", "monitoring")),
    # ── Core infra ──
    RouterEntry(name="handlers", process_groups=_BOTH, tags=("core",)),
    RouterEntry(name="health", process_groups=_BOTH, tags=("core",)),
    # ── HR ──
    RouterEntry(name="hr", process_groups=_API, tags=("hr",)),
    RouterEntry(name="hr_editorial", process_groups=_API, tags=("hr-editorial",)),
    RouterEntry(name="hr_impact", process_groups=_API, tags=("hr",)),
    RouterEntry(name="hr_late_reply", process_groups=_API, tags=("hr",)),
    RouterEntry(name="hr_my_late_incident", process_groups=_API, tags=("hr", "gate")),
    RouterEntry(name="hr_owner_cashout", process_groups=_API, tags=("hr",)),
    RouterEntry(name="hr_people", process_groups=_API, tags=("hr",)),
    # ── Image Generation ──
    RouterEntry(name="image_generation", process_groups=_API, tags=("media",)),
    # ── Ingestion ──
    RouterEntry(name="legal_ingest", process_groups=_RAG, tags=("ingest",)),
    # ── Instagram ──
    RouterEntry(name="instagram_chat", attr="router", process_groups=_API, tags=("channels",)),
    RouterEntry(
        name="instagram_chat", attr="webhook_router", process_groups=_API, tags=("channels",)
    ),
    # ── Document-intake HITL review (FASE 5A, RAG process — LOCAL Pro DB only) ──
    RouterEntry(name="intake_review", process_groups=_RAG, tags=("intake", "crm", "hitl")),
    # ── Intake login gate status probe (API process — frontend-facing on Fly).
    #    Evaluator queries the local pool; on Fly intake tables are empty so the
    #    documents count is 0 (graceful) until the Pro→Fly count-mirror lands. ──
    RouterEntry(name="intake_gate", process_groups=_API, tags=("intake", "gate")),
    # ── Intel (RAG process only — needs /data volume) ──
    RouterEntry(name="intel", process_groups=_RAG, tags=("intel",)),
    RouterEntry(name="intel_analytics", process_groups=_RAG, tags=("intel",)),
    RouterEntry(name="intel_lake", process_groups=_BOTH, tags=("intel", "intel-lake")),
    RouterEntry(
        name="intel_observability",
        process_groups=_BOTH,
        tags=("intel", "intel-lake", "wr2", "observability"),
    ),
    RouterEntry(name="intel_scraper", process_groups=_RAG, tags=("intel",)),
    # ── KBLI ──
    RouterEntry(name="kbli_notebook", process_groups=_RAG, prefix="__API_V1__", tags=("kbli",)),
    RouterEntry(
        name="kbli_notebook_chat", process_groups=_RAG, prefix="__API_V1__", tags=("kbli",)
    ),
    # ── KG ──
    RouterEntry(name="kg_agentic", process_groups=_RAG, tags=("kg", "agent")),
    # ── Knowledge ──
    RouterEntry(name="knowledge_activity", process_groups=_API, tags=("knowledge",)),
    RouterEntry(name="knowledge_visa", process_groups=_RAG, tags=("knowledge",)),
    # ── LAM Memory ──
    RouterEntry(name="lam_memory", process_groups=_RAG, tags=("memory",)),
    # ── Lead Capture (4-app homepage → WhatsApp handoff, shared infra) ──
    RouterEntry(name="lead_capture", process_groups=_API, tags=("funnel", "lead")),
    # ── Funnel Email (drip scheduler + unsubscribe for 4-app homepage) ──
    RouterEntry(name="funnel_email", process_groups=_API, tags=("funnel", "email")),
    # ── Compliance Alerts (outcome recording + autotune metrics) ──
    RouterEntry(name="compliance_alerts", process_groups=_API, tags=("compliance",)),
    # ── Compliance Obligations (A2: reviewer API, HITL bridge to compliance_alerts) ──
    RouterEntry(name="compliance_obligations", process_groups=_API, tags=("compliance",)),
    RouterEntry(name="tax_calendar_public", process_groups=_API, tags=("compliance", "public")),
    # ── LKPM Compliance ──
    RouterEntry(name="lkpm", process_groups=_API, tags=("compliance",)),
    # ── LLM Cost Tracking (remote ingestion for Pro/Air cron agents) ──
    RouterEntry(name="llm_costs", process_groups=_API, tags=("observability", "admin")),
    # ── Media ──
    RouterEntry(name="media", process_groups=_API, tags=("media",)),
    # ── Messaging ──
    RouterEntry(name="messaging_identity", process_groups=_API, tags=("channels",)),
    # ── Naga (Deep Research) ──
    RouterEntry(name="naga", process_groups=_RAG, tags=("research",)),
    # ── Newsletter ──
    RouterEntry(name="newsletter", process_groups=_API, tags=("blog",)),
    # ── News ──
    RouterEntry(name="news", process_groups=_RAG, tags=("intel",)),
    # ── Nusantara Health ──
    RouterEntry(name="nusantara_health", process_groups=_API, tags=("core",)),
    # ── Olympus (full-only: internal admin) ──
    RouterEntry(name="olympus", attr="internal_router", process_groups=_API, tags=("admin",)),
    # ── Observability (cell-core) ──
    # Sprint 1 PR-1.2: HTTP bridge for cell-core ObservedShellBus (Sprint 0
    # Track C2). X-API-Key auth via verify_internal_api_key dep — NOT in
    # PUBLIC_ENDPOINTS. Backed by observed_shell_events table (mig 151).
    RouterEntry(
        name="observed_shell", process_groups=_API, tags=("observability", "cell-core", "internal")
    ),
    # ── Omnichannel ──
    RouterEntry(name="omnichannel", process_groups=_API, tags=("channels",)),
    # ── Oracle ──
    RouterEntry(name="oracle_universal", process_groups=_RAG, tags=("oracle",)),
    # ── Performance ──
    RouterEntry(name="performance", process_groups=_API, tags=("analytics",)),
    # ── Partners (CRM) ──
    RouterEntry(name="partners", process_groups=_API, tags=("crm", "partners")),
    # ── Portal ──
    RouterEntry(name="portal", process_groups=_API, tags=("portal",)),
    RouterEntry(name="portal_admin", process_groups=_API, tags=("portal",)),
    RouterEntry(name="portal_billing", process_groups=_API, tags=("portal",)),
    RouterEntry(name="portal_dashboard", process_groups=_API, tags=("portal",)),
    RouterEntry(name="portal_drive", process_groups=_API, tags=("portal",)),
    RouterEntry(name="portal_family", process_groups=_API, tags=("portal",)),
    RouterEntry(name="portal_matters", process_groups=_API, tags=("portal",)),
    RouterEntry(name="portal_media", process_groups=_API, tags=("portal",)),
    RouterEntry(name="portal_invite", process_groups=_API, tags=("portal",)),
    RouterEntry(name="portal_notifications", process_groups=_API, tags=("portal",)),
    RouterEntry(name="portal_notification_prefs", process_groups=_API, tags=("portal",)),
    RouterEntry(name="portal_process_timeline", process_groups=_API, tags=("portal",)),
    # ── Privacy requests (website form, portal, Kita list) ──
    RouterEntry(name="privacy_requests", process_groups=_API, tags=("privacy",)),
    # ── Prime ──
    RouterEntry(name="prime", process_groups=_API, tags=("prime",)),
    RouterEntry(name="prime_v2", process_groups=_API, tags=("prime",)),
    # ── Query Analytics ──
    RouterEntry(name="query_analytics", process_groups=_API, tags=("analytics",)),
    # ── Research Control (SOTA kill-switches) ──
    RouterEntry(name="research_control", process_groups=_API, tags=("sota", "kill-switch")),
    # ── Session ──
    RouterEntry(name="session", process_groups=_API, tags=("core",)),
    # ── Sheets ──
    RouterEntry(name="sheets", process_groups=_API, tags=("integrations",)),
    # ── Team ──
    RouterEntry(name="team", process_groups=_API, tags=("team",)),
    RouterEntry(name="team_activity", process_groups=_API, tags=("team",)),
    RouterEntry(name="team_analytics", process_groups=_API, tags=("team",)),
    RouterEntry(name="team_drive", process_groups=_API, tags=("team", "integrations")),
    # ── Twitter / X ──
    # Re-enabled 2026-04-29 (P0-6 zero-crash audit). Was previously DISABLED
    # 2026-04-03 ("CRC broken, OAuth incomplete"); the CRC handshake was
    # actually correct, the disable was conservative. Now lives behind the
    # ack-first persistence layer so any handler exception lands in
    # ``inbound_webhooks`` for the WebhookProcessor to retry.
    RouterEntry(name="twitter", attr="router", process_groups=_API, tags=("channels",)),
    RouterEntry(name="twitter", attr="webhook_router", process_groups=_API, tags=("channels",)),
    # ── Visa Check (homepage 4-app — Clock + Match branches) ──
    RouterEntry(name="visa_check", process_groups=_API, tags=("visa", "funnel")),
    # ── Visa Oracle (public — prefix override) ──
    RouterEntry(name="visa_oracle", process_groups=_API, prefix="__API_V1__", tags=("visa",)),
    # ── Visa Oracle v2 evaluate read-path (W1 — public, exact path, rate-limited) ──
    RouterEntry(name="visa_oracle_evaluate", process_groups=_API, tags=("visa",)),
    RouterEntry(name="visa_oracle_referral_metrics", process_groups=_API, tags=("visa",)),
    RouterEntry(name="visa_oracle_testing", process_groups=_API, tags=("visa",)),
    # ── Voice ──
    RouterEntry(name="voice", process_groups=_RAG, tags=("media",)),
    # ── War Room Dashboard (Sprint 11 — metrics aggregate queries) ──
    RouterEntry(
        name="war_room_dashboard",
        process_groups=_API,
        tags=("war-room", "admin"),
    ),
    # ── WR2 IG Publish (server-side operator-gated carousel publish, Legge 5) ──
    RouterEntry(
        name="wr2_publish",
        process_groups=_API,
        tags=("war-room", "wr2", "publish", "admin"),
    ),
    # ── Webhooks ──
    RouterEntry(name="webhooks", process_groups=_API, tags=("channels",)),
    # ── WebSocket ──
    RouterEntry(name="websocket", process_groups=_API, tags=("channels",)),
    # ── WhatsApp ──
    RouterEntry(
        name="wa_broker",
        process_groups=_API,
        tags=("channels", "wa-broker"),
    ),
    RouterEntry(
        name="wa_inbox",
        process_groups=_API,
        tags=("channels", "wa-meta-inbox"),
    ),
    RouterEntry(
        name="wa_mirror_messages", process_groups=_API, tags=("channels", "crm", "wa-mirror")
    ),
    # BOT-V4 S2 (D2): deterministic codex-route context-package builder —
    # RAG-heavy (needs SearchService + AgenticRAGOrchestrator), internal-only.
    RouterEntry(name="wa_package", process_groups=_RAG, tags=("channels", "wa-broker")),
    RouterEntry(name="whatsapp_chat", process_groups=_BOTH, tags=("channels", "rag")),
    RouterEntry(name="whatsapp_conversations", process_groups=_API, tags=("channels",)),
    # ── Workflow ──
    RouterEntry(name="workflow_analytics", process_groups=_API, tags=("analytics",)),
    RouterEntry(name="workflow_queue", process_groups=_API, tags=("infra",)),
    # ── Workspace (kita team ops) ──
    RouterEntry(name="workspace_inbox", process_groups=_API, tags=("workspace",)),
    RouterEntry(name="workspace_analytics", process_groups=_API, tags=("workspace", "analytics")),
    # ── Zoho ──
    RouterEntry(name="zoho_email", process_groups=_API, tags=("integrations",)),
    # ── Module routers (not in backend.app.routers) ──
    RouterEntry(
        name="knowledge",
        process_groups=_RAG,
        import_path="backend.app.modules.knowledge.router",
        tags=("module", "rag"),
    ),
    RouterEntry(
        name="notifications",
        process_groups=_API,
        import_path="backend.app.modules.notifications.router",
        tags=("module",),
    ),
    RouterEntry(
        name="notifications_admin",
        process_groups=_API,
        import_path="backend.app.modules.notifications.admin_router",
        tags=("module",),
    ),
    RouterEntry(
        name="cron_notifiers",
        process_groups=_API,
        import_path="backend.app.routers.cron_notifiers",
        tags=("cron",),
    ),
)

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Disabled routers — documented here for audit trail
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# twitter / twitter.webhook_router — RE-ENABLED 2026-04-29 (P0-6 zero-crash audit).
#   Original disable: 2026-04-03 ("CRC broken, OAuth incomplete"). The CRC
#   handshake at backend/app/routers/twitter.py was actually correct; the
#   register-time block was conservative. Re-registered above in the
#   "Twitter / X" section with ack-first persistence (P0-6 audit).
# team_members — REMOVED 2026-08-19. Disabled 2026-04-03 as a duplicate of
#   team.py's /members endpoint, but the file itself stayed on disk — a 2026-08-19
#   fix for service-account exclusion was applied to this dead copy and ran
#   nowhere in production (audit found the fix on the wrong router; see
#   team.py::get_team_members for the live query). Deleted rather than kept
#   "fixed" here, to not leave a disabled duplicate that looks handled.
# audio — included separately in app_factory.py


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# REGISTRATION ORDER
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#
# One list per registration target: "full" = monolith (create_app, every entry),
# "api" = main_api, "rag" = main_rag. Token = router module name, or name:attr
# when the entry's attr is not "router". Order is what the hand-written
# include_* functions had; do not sort it.

_ORDER_FULL = """
auth health nusantara_health olympus:internal_router handlers debug debug:v1_router agent
lam_memory agents autonomous_agents autonomous_execution autonomous_lab agentic_rag
kg_agentic conversations session experience skill
metabolic_health federation feedback funnel lead_capture visa_check funnel_email garuda_voa
garuda_voa_public garuda_orders_router garuda_portal_auth garuda_documents_router
garuda_staff_router garuda_assignment_targets assistants_control_board crm_clients crm_client_drafts crm_client_messages crm_renewals intake_review
crm_clients_documents crm_company crm_enhanced crm_enhanced_documents crm_guardian_drive
crm_enhanced_alerts crm_intelligence accounting accounting_proofs accounting_splits crm_interactions crm_notifications
crm_visa_followup crm_practice_delivery payment_proofs_internal crm_practice_summary crm_practices crm_related_subjects crm_related_registry_read crm_related_link_reviews
crm_duties crm_analytics team_invites_messaging partners channel_health channels omnichannel
workspace_inbox observed_shell hr hr_late_reply hr_my_late_incident hr_owner_cashout
hr_impact
hr_editorial
hr_people intake_gate notifications notifications_admin cron_notifiers portal portal_admin
portal_billing portal_dashboard portal_drive portal_family portal_invite portal_matters portal_media
portal_notifications portal_notification_prefs portal_process_timeline privacy_requests compliance_alerts
compliance_obligations tax_calendar_public e33_cases lkpm analytics war_room_dashboard
wr2_publish workspace_analytics research_control legal_ingest naga
oracle_universal kbli_notebook kbli_notebook_chat websocket twitter
twitter:webhook_router whatsapp_chat whatsapp_conversations wa_mirror_messages
wa_broker wa_inbox wa_package instagram_chat instagram_chat:webhook_router intel_lake intel
intel_scraper intel_analytics intel_observability webhooks messaging_identity zoho_email
google_drive documents_proxy team_drive sheets admin_crm_kg admin_drive_auth
admin_drive_health admin_email_health admin_pii admin_rate_limit admin_drive_refresh
admin_drive_setup admin_self_healing admin_zoho_auth frontend_metrics llm_costs newsletter
blog_ask article_composer asset_upload news performance prime prime_v2 dynamic_pricing
dynamic_pricing:scenario_router dream
knowledge knowledge_visa knowledge_activity team team_activity team_analytics media
voice image_generation query_analytics workflow_analytics workflow_queue
admin_conversation_cleanup admin_practice_auto_create admin_logs admin_team_activity
dashboard dashboard_featured_articles dashboard_summary cell_status event_bus bridge
guardian visa_oracle visa_oracle_evaluate visa_oracle_testing
""".split()

_ORDER_API = """
accounting accounting_proofs accounting_splits auth health nusantara_health olympus:internal_router handlers debug
debug:v1_router autonomous_lab session federation feedback funnel lead_capture visa_check
funnel_email garuda_voa garuda_voa_public garuda_orders_router garuda_portal_auth
garuda_documents_router garuda_staff_router garuda_assignment_targets experience skill
metabolic_health assistants_control_board crm_client_drafts crm_client_messages crm_renewals crm_clients_documents crm_company crm_enhanced_documents
crm_enhanced_alerts crm_guardian_drive crm_intelligence crm_interactions crm_notifications
crm_related_subjects crm_related_registry_read crm_related_link_reviews
crm_duties crm_analytics
team_invites_messaging partners channel_health channels omnichannel workspace_inbox
observed_shell hr hr_late_reply hr_my_late_incident hr_owner_cashout
hr_impact
hr_editorial hr_people intake_gate
notifications notifications_admin cron_notifiers portal portal_admin portal_billing
portal_dashboard portal_drive portal_family portal_invite portal_matters portal_media
portal_notifications portal_notification_prefs portal_process_timeline privacy_requests crm_visa_followup crm_practice_delivery payment_proofs_internal crm_practice_summary compliance_alerts
compliance_obligations tax_calendar_public e33_cases lkpm analytics war_room_dashboard
wr2_publish workspace_analytics research_control websocket twitter
twitter:webhook_router whatsapp_chat whatsapp_conversations wa_mirror_messages
wa_broker wa_inbox instagram_chat instagram_chat:webhook_router webhooks messaging_identity
zoho_email google_drive documents_proxy dynamic_pricing team_drive sheets admin_crm_kg
admin_drive_auth admin_drive_health admin_email_health admin_pii admin_rate_limit
admin_drive_refresh admin_drive_setup admin_self_healing admin_zoho_auth frontend_metrics
llm_costs newsletter article_composer asset_upload performance prime prime_v2 team
team_activity team_analytics media image_generation intel_lake intel_observability
query_analytics workflow_analytics workflow_queue admin_conversation_cleanup
admin_practice_auto_create admin_logs admin_team_activity cell_status event_bus bridge
guardian knowledge_activity visa_oracle visa_oracle_evaluate visa_oracle_testing
""".split()

_ORDER_RAG = """
health handlers admin_rate_limit admin_self_healing agent lam_memory agents
autonomous_agents autonomous_execution agentic_rag kg_agentic conversations
assistants_control_board crm_clients crm_client_drafts crm_client_messages crm_renewals intake_review crm_enhanced crm_visa_followup crm_practice_delivery crm_practice_summary crm_practices
legal_ingest naga oracle_universal intel intel_scraper intel_analytics
intel_lake intel_observability kbli_notebook kbli_notebook_chat blog_ask news
dynamic_pricing dynamic_pricing:scenario_router dream knowledge knowledge_visa voice whatsapp_chat wa_package
dashboard dashboard_featured_articles dashboard_summary
""".split()

_ORDERS: dict[str, list[str]] = {"full": _ORDER_FULL, "api": _ORDER_API, "rag": _ORDER_RAG}


def _key(entry: RouterEntry) -> str:
    return entry.name if entry.attr == "router" else f"{entry.name}:{entry.attr}"


def ordered_entries(target: str) -> tuple[RouterEntry, ...]:
    """Entries of a registration target in registration order, conditions NOT applied.

    target: "full" (every entry), "api" or "rag". Entries named in the target's
    order list come first, in that order; the rest follow in manifest order.
    """
    if target not in _ORDERS:
        raise ValueError(f"Unknown registration target '{target}'. Valid: {sorted(_ORDERS)}")
    members = {
        _key(e): e for e in ROUTER_MANIFEST if target == "full" or target in e.process_groups
    }
    listed = [k for k in _ORDERS[target] if k in members]
    rest = [k for k in members if k not in set(listed)]
    return tuple(members[k] for k in (*listed, *rest))


def routers_for_group(group: str, *, include_disabled: bool = False) -> tuple[RouterEntry, ...]:
    """Return all routers declared for a given process group.

    Args:
        group: Process group name ("api" or "rag")
        include_disabled: When True, return entries even if their condition is false.

    Returns:
        Tuple of RouterEntry instances for the group
    """
    if group not in PROCESS_GROUPS:
        raise ValueError(f"Unknown process group '{group}'. Valid: {sorted(PROCESS_GROUPS)}")
    return tuple(
        entry
        for entry in ROUTER_MANIFEST
        if group in entry.process_groups
        and (include_disabled or entry.condition is None or entry.condition())
    )


def all_router_names() -> frozenset[str]:
    """Return all unique router module names in the manifest."""
    return frozenset(r.name for r in ROUTER_MANIFEST)


def validate_manifest() -> list[str]:
    """Validate manifest integrity. Returns list of error messages (empty = OK)."""
    errors: list[str] = []

    # Check process groups are valid
    for entry in ROUTER_MANIFEST:
        invalid = entry.process_groups - PROCESS_GROUPS
        if invalid:
            errors.append(f"Router '{entry.name}' has invalid process_groups: {invalid}")
        if not entry.process_groups:
            errors.append(f"Router '{entry.name}' has empty process_groups")

    # Check for duplicate (name, attr) pairs
    seen: set[tuple[str, str]] = set()
    for entry in ROUTER_MANIFEST:
        key = (entry.name, entry.attr)
        if key in seen:
            errors.append(f"Duplicate router entry: name={entry.name}, attr={entry.attr}")
        seen.add(key)

    # Every order-list token must name a declared entry that belongs to its target
    for target, tokens in _ORDERS.items():
        valid = {_key(e) for e in ROUTER_MANIFEST if target == "full" or target in e.process_groups}
        for token in tokens:
            if token not in valid:
                errors.append(f"Order list '{target}' names '{token}', not a router of that target")
        if len(tokens) != len(set(tokens)):
            errors.append(f"Order list '{target}' has duplicate tokens")

    return errors
