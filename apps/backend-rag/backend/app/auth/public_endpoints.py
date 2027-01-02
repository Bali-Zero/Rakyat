"""
Public endpoints registry for HybridAuthMiddleware.

Single source of truth for every route that bypasses JWT/API-key auth.
Each entry MUST carry a category and a business justification — a route
cannot be made public without a documented reason.

Matching rules:
- `match == "exact"`: request path must equal prefix
- `match == "prefix"`: `request.path.startswith(prefix)` — use for path
  families like `/api/bridge/` or `/api/portal/invite/validate/`
- `match == "template"`: FastAPI-style path params match one path segment,
  e.g. `/api/items/{item_id}/upload` matches `/api/items/123/upload` only.

Adding/removing entries:
1. Edit this file only — HybridAuthMiddleware reads the registry directly.
2. The middleware-config integration test (test_public_endpoints_registry.py)
   enforces:
     - every registered path MUST resolve to a mounted FastAPI route
     - every public-looking path in the FastAPI app MUST appear here
   → so drift in either direction surfaces in CI.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Category(str, Enum):
    INFRA = "infra"
    AUTH = "auth"
    WEBHOOK = "webhook"
    OAUTH_CALLBACK = "oauth_callback"
    CLIENT_PORTAL = "client_portal"
    PUBLIC_KNOWLEDGE = "public_knowledge"
    MARKETING = "marketing"
    PREVIEW = "preview"
    FUNNEL = "funnel"
    VISA_ORACLE = "visa_oracle"
    BRIDGE = "bridge"


def path_matches_template(path: str, template: str) -> bool:
    """FastAPI-style template match: SAME number of `/`-separated segments,
    literal segments equal, `{param}` segments non-empty.

    Extracted from `PublicEndpoint.matches` so a second caller cannot own a
    second copy of this logic (cicatrix #3 — a guard that drifts from the
    matcher it claims to mirror is worse than no guard). The other caller is
    `middleware/hybrid_auth.py::contract_401_envelope`, which needs exactly
    this shape to decide whether a refused path is a frozen-contract
    operation rather than an arbitrary descendant of its prefix.

    What segment COUNT does and does not reject, measured rather than assumed
    (the previous wording of this paragraph claimed `/a/b/` fails against
    `/a/b`; it does not — Kimi K3 caught that by running this function,
    second-reader review of #6235):

      - `/a//b` FAILS against `/a/b` — the inner double slash survives
        `strip("/")` and leaves an empty segment, so the counts differ (3 vs 2).
      - `/a/b/c` FAILS against `/a/b` — one segment too many.
      - `/a/b/` MATCHES `/a/b`, and so does `//a/b//`. `strip("/")` removes
        leading and trailing slashes BEFORE splitting, so a trailing slash
        never produces a segment. That is the long-standing behaviour of
        every `match="template"` public entry, deliberately left unchanged
        here: the path is CLASSIFIED as the slash-less operation, which is a
        statement about THIS function and nothing else.

        Whether the slash-less operation then SERVES it is a routing question
        this function cannot answer, and no unit test here answers it either:
        three adversarial rounds established that a test running in the same
        process as the router it inspects cannot distinguish the contract's
        operation from a counterfeit installed ahead of it. So the observable
        half is pinned here — for two paths on `garuda_staff_router` and one on
        `garuda_orders_router`,
        `test_a_trailing_slash_answers_307_to_the_slash_less_path_with_the_same_envelope`
        asserts a 307 to the slash-less path and an identical envelope, and
        claims nothing about which route produced it — while the claim that
        those paths ARE the frozen contract's operations is anchored where it
        has an external reference:
        `backend/tests/app/routers/test_garuda_voa_openapi_parity.py`, which
        builds the schema from the deployed `main_api` singleton and compares
        it operation by operation against the frozen `openapi.yaml`. Where it
        runs, stated as what is measured rather than as a promise:
        `scripts/ci/shard_tests.py enumerate` lists it (the only directory it
        excludes outright is `EXCLUDED_DIRS = ("backend/tests/e2e",)`, `:82`; it
        also selects by target root and keeps only `test_*.py` / `*_test.py`,
        `:124`), so it is partitioned
        into the `Backend Shard N` matrix; those shards are gated by the
        change-map (`tests.yml:875-907`, fail-OPEN to running) and fan into
        `Backend Tests (Python)` (`tests.yml:1197-1198`). Whether that job is
        REQUIRED on `main` is branch-protection CONFIGURATION: no test in this
        repo pins it, and it can change without a line of code changing, so this
        docstring cannot assert it as a property. What was measured, via the
        branch-protection API: `Backend Tests (Python)` is AMONG `main`'s
        required contexts — one of 13 when the full set was re-read on
        2026-09-13, first observed 2026-09-12. A dated observation about
        membership, not a guarantee this file can keep. The first version of
        this sentence said the set was EXACTLY that one context, which was
        false: it came from reading a `grep`-filtered view of the API output as
        if the surviving line were the whole set. Either way "on every PR" would overstate a job the
        change-map can skip. Named here as the anchor, not re-proved here.

        NOT `.github/workflows/garuda-contract-parity.yml`, whose NAME invites
        exactly that mistake: it installs only pytest and pyyaml (`:50`) and its
        suite (`products/garuda-voa/contracts/tests/`) never imports FastAPI and
        never builds the live schema, so it cannot compare the frozen OpenAPI
        document against the live generated one. It is NOT, however, a suite
        that only checks a document against itself — that wording shipped in
        #6275 and an adversarial round refuted it:
        `test_reason_codes_match_the_engine_enum_exactly`
        (`test_contract_invariants.py:380`) compares `reason-codes.yaml` against
        the engine's `DeclineCode` enum, which is real parity — just not the
        frozen-vs-live parity claimed here. Note the narrower verb: that suite
        DOES import one engine module
        (`test_contract_invariants.py:53`, a function-local
        `from backend.services.garuda_flow.eligibility import DeclineCode` after
        a `sys.path` insert), so "never imports the app" — the wording shipped in
        #6275 — is false, and was caught by the gate on that PR. What it never
        does is construct the running application. That distinction is
        measured, not assumed -- the parity file's own header records the
        drift the misreading allowed (2026-08-24/25), and this paragraph named
        the workflow before the gate on #6275 caught it. Registry-wide
        behaviour is a ledger row (PENDING-ARMS, #6267 gate condition 2).

        The matching itself is pinned both ways by
        `test_path_matches_template_trailing_and_inner_slashes` in
        `tests/unit/middleware/test_public_endpoints_registry.py`, so a
        future change to it is a decision, not an accident.
    """
    template_parts = template.strip("/").split("/")
    path_parts = path.strip("/").split("/")
    if len(template_parts) != len(path_parts):
        return False
    return all(
        bool(actual) if expected.startswith("{") and expected.endswith("}") else actual == expected
        for expected, actual in zip(template_parts, path_parts, strict=True)
    )


@dataclass(frozen=True)
class PublicEndpoint:
    prefix: str
    category: Category
    reason: str
    match: str = "prefix"  # "prefix" | "exact" | "template"
    requires_route_auth: bool = False
    methods: tuple[str, ...] | None = None
    exclude: tuple[str, ...] = ()

    def matches(self, path: str, method: str | None = None) -> bool:
        if self.exclude and path.rstrip("/") in {ex.rstrip("/") for ex in self.exclude}:
            return False
        if method is not None and self.methods is not None:
            if method.upper() not in self.methods:
                return False
        if self.match == "exact":
            return path == self.prefix
        if self.match == "template":
            return path_matches_template(path, self.prefix)
        return path.startswith(self.prefix)


# Exact-match roots: `/` must not swallow every path via startswith.
_ROOT_EXACT = (
    PublicEndpoint(
        "/",
        Category.INFRA,
        "Root path for simple connectivity checks",
        match="exact",
    ),
    PublicEndpoint(
        "",
        Category.INFRA,
        "Defensive: empty path equivalent to root",
        match="exact",
    ),
)

# The health router's probes are public one by one, never as a prefix: every
# other `/health/...` route (metrics, db, redis, collections, kg-stats,
# detailed) takes the same gate as `/metrics` in HybridAuthMiddleware.
_INFRA = (
    PublicEndpoint(
        "/health",
        Category.INFRA,
        "Load-balancer and monitoring health check (post-deploy check in fly-deploy.yml)",
        match="exact",
    ),
    PublicEndpoint(
        "/health/",
        Category.INFRA,
        "Same health check with a trailing slash",
        match="exact",
    ),
    PublicEndpoint(
        "/health/ready",
        Category.INFRA,
        "Readiness probe: the [[http_service.checks]] path in fly.toml, and the blackbox probe target",
        match="exact",
    ),
    PublicEndpoint(
        "/health/live",
        Category.INFRA,
        "Liveness probe; also the fallback the outbox healer receptor reads on a 404",
        match="exact",
    ),
    # Read without credentials by the healer receptor on the fleet machines
    # (backstage scripts/healer_receptor_garuda_outbox.py): the handler keeps
    # it unauthenticated on purpose and returns aggregate counts only.
    PublicEndpoint(
        "/health/garuda-outbox",
        Category.INFRA,
        "GARUDA outbox undrained counts, aggregate only, read by the healer receptor without credentials",
        match="exact",
    ),
    # Removed 2026-04-18: /api/health had no mounted router (health.py mounts
    # under /health, not /api/health). Entry was stale — external probes MUST
    # use /health.
    # Sprint 1.B 2026-05-02: per-channel health endpoint for Cell-side
    # heartbeat bridge. Cell on Pro polls these to write
    # ~/.organism/last_seen/channel.{name}.json sidecars.
    # Spec: docs/superpowers/specs/2026-05-01-post-agentic-injection-design.md §3.3.5
    PublicEndpoint(
        "/api/channels/whatsapp/health",
        Category.INFRA,
        "Channel health (whatsapp) — Cell heartbeat bridge poll target",
        match="exact",
    ),
    PublicEndpoint(
        "/api/channels/telegram/health",
        Category.INFRA,
        "Channel health (telegram) — Cell heartbeat bridge poll target",
        match="exact",
    ),
    PublicEndpoint(
        "/api/channels/instagram/health",
        Category.INFRA,
        "Channel health (instagram) — Cell heartbeat bridge poll target",
        match="exact",
    ),
    PublicEndpoint(
        "/api/channels/web/health",
        Category.INFRA,
        "Channel health (web) — Cell heartbeat bridge poll target",
        match="exact",
    ),
    PublicEndpoint(
        "/api/metrics/frontend",
        Category.INFRA,
        "Best-effort frontend browser metrics ingestion - no PII, no auth header",
        match="exact",
    ),
    # P1.2 asset upload proxy (2026-05-26): /api/assets/upload is auth-protected
    # via X-Asset-Upload-Token header (env ASSET_UPLOAD_TOKEN); only /health is
    # public for liveness probe of the asset upload service (Tigris config check).
    PublicEndpoint(
        "/api/assets/health",
        Category.INFRA,
        "Asset upload service health probe (Tigris config check, no creds exposed)",
        match="exact",
    ),
    # Public-endpoint matching is deliberately method-agnostic. These paths
    # paths bypass HybridAuthMiddleware only so their dedicated route key can
    # run; the router exposes GET only, therefore POST/PUT/PATCH/DELETE still
    # terminate at FastAPI with 405 and never reach a mutating handler.
    PublicEndpoint(
        "/api/workspace-marketing/capabilities",
        Category.BRIDGE,
        "Marketing bridge capability contract - dedicated route key enforced in-router",
        match="exact",
        requires_route_auth=True,
    ),
    PublicEndpoint(
        "/api/workspace-marketing/news/pending",
        Category.BRIDGE,
        "ChatGPT Business News Room projection - dedicated route key enforced in-router",
        match="exact",
        requires_route_auth=True,
    ),
    PublicEndpoint(
        "/api/workspace-marketing/news/import",
        Category.BRIDGE,
        "Damar public draft import - dedicated route key and explicit confirmation enforced in-router",
        match="exact",
        requires_route_auth=True,
    ),
    PublicEndpoint(
        "/api/workspace-marketing/news/{item_id}",
        Category.BRIDGE,
        "ChatGPT Business single-news projection - dedicated route key enforced in-router",
        match="template",
        requires_route_auth=True,
    ),
    PublicEndpoint(
        "/api/workspace-marketing/news/{item_id}/publish",
        Category.BRIDGE,
        "Damar workspace agent News Room publish - dedicated route key enforced in-router",
        match="template",
        requires_route_auth=True,
    ),
    PublicEndpoint(
        "/api/workspace-marketing/news/{item_id}/editorial",
        Category.BRIDGE,
        "Damar workspace article editing - dedicated route key enforced in-router",
        match="template",
        requires_route_auth=True,
    ),
    PublicEndpoint(
        "/api/workspace-marketing/news/{item_id}/cover",
        Category.BRIDGE,
        "Damar workspace cover attachment - dedicated route key enforced in-router",
        match="template",
        requires_route_auth=True,
    ),
    PublicEndpoint(
        "/api/workspace-marketing/news/{item_id}/publication-status",
        Category.BRIDGE,
        "Damar workspace publication proof - dedicated route key enforced in-router",
        match="template",
        requires_route_auth=True,
    ),
    PublicEndpoint(
        "/api/workspace-marketing/news/{item_id}/confirm-live",
        Category.BRIDGE,
        "Damar workspace durable live confirmation - dedicated route key enforced in-router",
        match="template",
        requires_route_auth=True,
    ),
    # Intel Lake Wave 1 (2026-05-12, mig 168): unified intel pipeline ingest
    # endpoint. Public to bypass HybridAuthMiddleware — but enforces its own
    # X-Producer-Token header auth in the router (env INTEL_LAKE_PRODUCER_TOKEN).
    # See backend/app/routers/intel_lake.py and research/symbiosis/2026-05-12-intel-lake-design.md
    PublicEndpoint(
        "/api/intel/lake/observations",
        Category.INFRA,
        "Intel Lake observation ingest — X-Producer-Token auth in-router",
        match="exact",
    ),
    PublicEndpoint(
        "/api/intel/lake/observations-batch",
        Category.INFRA,
        "Intel Lake batched observation ingest — X-Producer-Token auth in-router",
        match="exact",
    ),
    # wa-mirror CRM write-back (2026-06-06): service-side lead promotion +
    # strategic_recap from the Pro-local wa-corpus to the Fly CRM. Public to bypass
    # HybridAuthMiddleware — but enforces its OWN X-CRM-Write-Key header auth +
    # WA_MIRROR_CRM_WRITE_ENABLED flag in-router (verify_crm_write_key). Uses a
    # DISTINCT scoped key from wa_mirror_internal_key (least-privilege — this key
    # authorizes ONLY phone-keyed lead upsert). See
    # backend/app/routers/crm_clients.py::upsert_client_by_phone.
    PublicEndpoint(
        "/api/crm/clients/upsert-by-phone",
        Category.INFRA,
        "wa-mirror CRM lead upsert — X-CRM-Write-Key + WA_MIRROR_CRM_WRITE_ENABLED auth in-router",
        match="exact",
    ),
    PublicEndpoint(
        "/api/crm/clients/resolve-kitas-holder",
        Category.INFRA,
        "read-only exact holder lookup, scoped X-CRM-Write-Key enforced in-router",
        match="exact",
        methods=("POST",),
        requires_route_auth=True,
    ),
    PublicEndpoint(
        "/api/crm/clients/resolve-uuid",
        Category.INFRA,
        "read-only live client id by uuid, scoped X-CRM-Write-Key enforced in-router",
        match="exact",
        methods=("POST",),
        requires_route_auth=True,
    ),
    # My Impact measuring scripts: automatic journey and repeat-contact observations. Public to
    # bypass HybridAuthMiddleware; the scoped X-Impact-Feed-Key (HR_IMPACT_FEED_KEY, 503 when
    # unset, constant-time compare) is the only credential and opens this one route.
    PublicEndpoint(
        "/api/hr/impact/feed/publish",
        Category.INFRA,
        "My Impact measuring system - scoped X-Impact-Feed-Key enforced in-router, 503 when unset",
        match="exact",
        methods=("POST",),
    ),
    # Related-subject registry (slice 1): the registry's own flag
    # RELATED_SUBJECT_REGISTRY_ENABLED (default off, 503) plus the same scoped
    # X-CRM-Write-Key, checked in-router (verify_related_subject_write). Public to
    # bypass HybridAuthMiddleware; the key is the only credential. See
    # backend/app/routers/crm_related_subjects.py.
    PublicEndpoint(
        "/api/crm/related-subjects/register",
        Category.INFRA,
        "related-subject registry — X-CRM-Write-Key + RELATED_SUBJECT_REGISTRY_ENABLED auth in-router",
        match="exact",
    ),
    # Slice 2 (documents by reference): the same flag and key, checked by the same in-router
    # dependency. Scoped to POST, so a GET on this path is not public. The slice-1 entry above
    # is unchanged and still matches every method.
    PublicEndpoint(
        "/api/crm/related-subjects/documents/register",
        Category.INFRA,
        "related-subject documents registry — X-CRM-Write-Key + RELATED_SUBJECT_REGISTRY_ENABLED auth in-router",
        match="exact",
        methods=("POST",),
    ),
    # Slice 4A (recorded names): the same flag and key, checked by the same in-router
    # dependency, POST only. The two entries above are unchanged.
    PublicEndpoint(
        "/api/crm/related-subjects/names/register",
        Category.INFRA,
        "related-subject names registry — X-CRM-Write-Key + RELATED_SUBJECT_REGISTRY_ENABLED auth in-router",
        match="exact",
        methods=("POST",),
    ),
    # Slice 4B (proposed client links): the same flag and key, POST only.
    PublicEndpoint(
        "/api/crm/related-subjects/links/register",
        Category.INFRA,
        "related-subject links registry — X-CRM-Write-Key + RELATED_SUBJECT_REGISTRY_ENABLED auth in-router",
        match="exact",
        methods=("POST",),
    ),
    # Slice 4C (merges): the same flag and key, POST only.
    PublicEndpoint(
        "/api/crm/related-subjects/merges/register",
        Category.INFRA,
        "related-subject merges registry — X-CRM-Write-Key + RELATED_SUBJECT_REGISTRY_ENABLED auth in-router",
        match="exact",
        methods=("POST",),
    ),
    # Slice 4D (detachments): the same flag and key, POST only.
    PublicEndpoint(
        "/api/crm/related-subjects/identifiers/detach",
        Category.INFRA,
        "related-subject detach registry — X-CRM-Write-Key + RELATED_SUBJECT_REGISTRY_ENABLED auth in-router",
        match="exact",
        methods=("POST",),
    ),
    # Slice 4E (birth dates): the same flag and key, POST only.
    PublicEndpoint(
        "/api/crm/related-subjects/birth-date/register",
        Category.INFRA,
        "related-subject birth date registry — X-CRM-Write-Key + RELATED_SUBJECT_REGISTRY_ENABLED auth in-router",
        match="exact",
        methods=("POST",),
    ),
    PublicEndpoint(
        "/api/crm/internal/clients/{client_id}/documents/upload",
        Category.INFRA,
        "wa-mirror intake document upload — X-CRM-Write-Key + WA_MIRROR_CRM_WRITE_ENABLED auth in-router",
        match="template",
    ),
    PublicEndpoint(
        "/api/crm/internal/companies/{company_uuid}/documents/upload",
        Category.INFRA,
        "wa-mirror intake standalone company document upload — X-CRM-Write-Key + WA_MIRROR_CRM_WRITE_ENABLED auth in-router",
        match="template",
    ),
    PublicEndpoint(
        "/api/crm/internal/issued-evisas/reconcile",
        Category.INFRA,
        "Scoped CRM write key and time-bound HMAC on the complete request in-router",
        match="exact",
        methods=("POST",),
    ),
    PublicEndpoint(
        "/api/crm/internal/payment-proofs/ingest",
        Category.INFRA,
        "Scoped CRM write key and route-bound time-bound HMAC on the complete request in-router",
        match="exact",
        methods=("POST",),
    ),
    PublicEndpoint(
        "/api/crm/internal/payment-proofs/suggest-amount",
        Category.INFRA,
        "Scoped CRM write key and route-bound time-bound HMAC on the complete request in-router",
        match="exact",
        methods=("POST",),
    ),
    PublicEndpoint(
        "/api/crm/internal/stay-permits/reconcile",
        Category.INFRA,
        "Scoped CRM write key and time-bound HMAC on the complete request in-router",
        match="exact",
        methods=("POST",),
    ),
    # BOT-V4 S2 broker transport (Codex re-verdict, finding 1): the Pro
    # broker daemon authenticates with the DEDICATED WA_BROKER_KEY via
    # require_wa_broker_key (constant-time, fail-closed when unconfigured,
    # rate-limited on failures). That key is NOT in the general API-key
    # list, so without these entries HybridAuthMiddleware read the
    # X-API-Key header, rejected the unknown key, and the documented
    # single-credential contract 401'd before the route's own gate ever
    # ran — the service only worked with two undocumented credentials.
    PublicEndpoint(
        "/api/wa-broker/claim",
        Category.INFRA,
        "codex broker claim — dedicated WA_BROKER_KEY auth in-router (require_wa_broker_key)",
        match="exact",
    ),
    PublicEndpoint(
        "/api/wa-broker/complete",
        Category.INFRA,
        "codex broker complete — dedicated WA_BROKER_KEY auth in-router (require_wa_broker_key)",
        match="exact",
    ),
)

_AUTH = (
    PublicEndpoint(
        "/api/auth/login",
        Category.AUTH,
        "User login endpoint — must be public for initial authentication",
    ),
    PublicEndpoint(
        "/api/auth/csrf-token",
        Category.AUTH,
        "CSRF token generation — must be public for CSRF protection flow",
    ),
    PublicEndpoint(
        "/api/auth/request-magic-link",
        Category.AUTH,
        "Passwordless magic-link request (FASE 6) — must be public; an "
        "unauthenticated client asks for a sign-in link. Enumeration-safe.",
        match="exact",
    ),
    PublicEndpoint(
        "/api/auth/verify-magic/",
        Category.AUTH,
        "Passwordless magic-link verify (FASE 6) — must be public; consumes the "
        "single-use token and establishes the session. Prefix match: the token "
        "is a path param.",
    ),
    # 2026-05-28: removed "/api/workflow/" prefix entry. All workflow_queue routes
    # (/enqueue, /status/{job_id}, /chains) require Depends(get_current_user), so the
    # public declaration was dead+contradictory (middleware bypassed auth, route 401'd).
    # The "downstream guards audit" the old comment awaited is now done — guards exist.
)

_WEBHOOKS = (
    PublicEndpoint(
        "/webhook/whatsapp",
        Category.WEBHOOK,
        "Meta WhatsApp webhook — verified by WHATSAPP_VERIFY_TOKEN",
    ),
    # Removed 2026-04-18: /api/whatsapp/webhook alias_router intentionally
    # disabled (manifest comment: "legacy alias causes duplicate responses").
    PublicEndpoint(
        "/webhook/instagram",
        Category.WEBHOOK,
        "Meta Instagram webhook — verified by INSTAGRAM_VERIFY_TOKEN",
    ),
    # Removed 2026-04-18: /webhook/twitter webhook_router intentionally
    # disabled (manifest: "CRC broken, OAuth incomplete").
    # Removed 2026-08-18 (Zero ruled REMOVE): /webhook/telegram and
    # telegram_webhook.py itself deleted — the route was structurally dead by
    # design (the `api` process it was mounted on always had
    # app.state.channel_router = None, so Depends(get_channel_router) 503'd
    # on every request; the live Telegram channel is Pro OpenClaw, per
    # CLAUDE.md §12). See .claude/skills/modus/PENDING-ARMS.md (closed lines).
)

_OAUTH = (
    PublicEndpoint(
        "/api/integrations/zoho/callback",
        Category.OAUTH_CALLBACK,
        "Zoho OAuth callback — required by OAuth 2.0 flow",
    ),
    PublicEndpoint(
        "/api/integrations/google-drive/callback",
        Category.OAUTH_CALLBACK,
        "Google Drive OAuth callback — required by OAuth 2.0 flow",
    ),
    PublicEndpoint(
        "/api/admin/drive/health",
        Category.OAUTH_CALLBACK,
        "Drive health check — public status for diagnostics",
    ),
    PublicEndpoint(
        "/admin/google-drive/callback-system",
        Category.OAUTH_CALLBACK,
        "Admin OAuth callback (public per OAuth 2.0 spec)",
    ),
    PublicEndpoint(
        "/admin/zoho/callback",
        Category.OAUTH_CALLBACK,
        "Admin Zoho OAuth callback (public per OAuth 2.0 spec)",
    ),
)

_CLIENT_PORTAL = (
    PublicEndpoint(
        "/api/portal/invite/validate/",
        Category.CLIENT_PORTAL,
        "Client invitation validation — token-based security",
    ),
    PublicEndpoint(
        "/api/portal/invite/complete",
        Category.CLIENT_PORTAL,
        "Client registration completion — token-based security",
    ),
    PublicEndpoint(
        "/api/portal/invite/enter",
        Category.CLIENT_PORTAL,
        "Sign-in with a single-use invitation token — the token is the credential",
        match="exact",
    ),
    PublicEndpoint(
        "/api/portal/invite/renew",
        Category.CLIENT_PORTAL,
        "Fresh sign-in link for an old invitation — mailed only to the address on "
        "the client record, same answer for every token",
        match="exact",
    ),
    PublicEndpoint(
        "/api/hr/late-reply/",
        Category.CLIENT_PORTAL,
        "HR late check-in reply form — per-incident token-based security "
        "(secrets.compare_digest), GET form + POST submit, no PII collected. "
        "Token IS the auth.",
    ),
)

_PUBLIC_KNOWLEDGE = (
    PublicEndpoint(
        "/api/pricing/service",
        Category.PUBLIC_KNOWLEDGE,
        "Single-service price lookup by exact catalogue key. The public website "
        "must render prices from PricingTool rather than hardcoded literals "
        "(Golden Rule #11), and its visitors are anonymous — without this entry "
        "every client-facing price stays a hand-maintained copy that drifts from "
        "the SSOT. EXACT match on purpose: /api/pricing/all, /search and "
        "/scenario stay authenticated. The response carries catalogue rows only "
        "(key, name, price, category, validity, notes) — the same figures already "
        "published on balizero.com, no client or CRM data.",
        match="exact",
    ),
    PublicEndpoint(
        "/api/knowledge/visa",
        Category.PUBLIC_KNOWLEDGE,
        "Public visa types knowledge base — informational content for website visitors",
    ),
    PublicEndpoint(
        "/api/oracle/health",
        Category.PUBLIC_KNOWLEDGE,
        "Oracle health check — public status endpoint",
    ),
    PublicEndpoint(
        "/api/agent/health",
        Category.PUBLIC_KNOWLEDGE,
        "LangGraph agent layer health check — public monitoring endpoint",
    ),
    PublicEndpoint(
        "/api/channels/health-public",
        Category.PUBLIC_KNOWLEDGE,
        "Innervation Genoma channel liveness — Cell aggregator polls this "
        "endpoint via the http bridge_source type. Returns ONLY per-channel "
        "{status: up|degraded|down}, no DLQ/metrics/PII (defense-in-depth: "
        "the route handler itself is also no-auth; this entry exists so the "
        "hybrid_auth middleware lets the request through to the handler).",
        match="exact",
    ),
    PublicEndpoint(
        "/api/cell/metrics",
        Category.PUBLIC_KNOWLEDGE,
        "CELL ErrorRateSensor reads this internally — no user data exposed",
    ),
    PublicEndpoint(
        "/api/v1/kbli-notebook/",
        Category.PUBLIC_KNOWLEDGE,
        "KBLI Explorer — public business classification search, inspect, and chat",
    ),
    # Removed 2026-04-18: /api/webhook/chat and /api/webhook/chat/history —
    # no router implements these paths (grep 'webhook/chat' returned 0 hits).
    # Stale entries from a removed chat-webhook prototype.
)

_MARKETING = (
    # RT-02 (2026-11-16): replaced blanket "/api/news" prefix with method-scoped
    # exact/template entries so ALL admin mutating routes (POST /api/news,
    # POST /api/news/bulk, POST /api/news/{news_id}/image,
    # PATCH /api/news/{news_id}/status) are blocked at HybridAuthMiddleware AND
    # independently gated by Depends(get_admin_user) in news.py.
    PublicEndpoint(
        "/api/news",
        Category.MARKETING,
        "Public news/intel feed list — approved articles only; POST create gated by get_admin_user in-router",
        match="exact",
        methods=("GET", "HEAD"),
    ),
    PublicEndpoint(
        "/api/news/categories",
        Category.MARKETING,
        "Public news category counts for approved articles",
        match="exact",
        methods=("GET", "HEAD"),
    ),
    PublicEndpoint(
        "/api/news/feed/rss",
        Category.MARKETING,
        "Public RSS XML feed for approved news items",
        match="exact",
        methods=("GET", "HEAD"),
    ),
    PublicEndpoint(
        "/api/news/subscribe",
        Category.MARKETING,
        "Public news alert subscription opt-in",
        match="exact",
        methods=("POST",),
    ),
    PublicEndpoint(
        "/api/news/unsubscribe",
        Category.MARKETING,
        "Public news alert opt-out — HMAC token or owner/admin auth verified in-router",
        match="exact",
        methods=("POST",),
    ),
    PublicEndpoint(
        "/api/news/{slug}",
        Category.MARKETING,
        "Public single approved news item by slug (excludes /api/news/bulk admin endpoint)",
        match="template",
        methods=("GET", "HEAD"),
        exclude=("/api/news/bulk",),
    ),
    # RT-01 (2026-11-16): removed blanket "/api/blog/" prefix that exposed
    # /api/blog/newsletter/subscribers, /log, and /preferences anonymously.
    # (/api/blog/articles lives in Next.js apps/mouth, not FastAPI.)
    PublicEndpoint(
        "/api/blog/newsletter/subscribe",
        Category.MARKETING,
        "Newsletter subscription — public marketing endpoint",
        match="exact",
        methods=("POST",),
    ),
    PublicEndpoint(
        "/api/blog/newsletter/confirm",
        Category.MARKETING,
        "Newsletter confirmation — token-based verification (GET link + POST)",
        match="exact",
        methods=("GET", "POST"),
    ),
    PublicEndpoint(
        "/api/blog/newsletter/unsubscribe",
        Category.MARKETING,
        "Newsletter unsubscribe — HMAC/DB token verification enforced in-router (legal requirement)",
        match="exact",
        methods=("POST",),
    ),
    PublicEndpoint(
        "/api/blog/ask",
        Category.MARKETING,
        "AskZantara widget on blog articles — public Q&A feature",
        match="exact",
        methods=("POST",),
    ),
)

_PREVIEW = (
    # REMOVED 2026-08-12 (P0, measured live): "/api/dashboard/map/" was a PREFIX
    # entry, so every route the dashboard router ever mounts inherited public
    # access — including `GET /api/dashboard/map/clients/geo`, which ran
    # `SELECT id, full_name, email, phone, status, address FROM clients WHERE
    # status='active' LIMIT 500` with no principal and no ownership filter. An
    # anonymous request from the public internet answered HTTP 200 with 500
    # client rows (500 names, 274 phones, 164 emails, 110 addresses).
    #
    # The blanket prefix IS the defect, not just the one route: it also left
    # `POST /api/dashboard/map/analytics/log-lookup` writable anonymously with a
    # caller-supplied `user_email`, i.e. forgeable attribution. A router that can
    # reach the `clients` table must never sit behind a prefix entry — if a
    # specific route here genuinely needs to be public, add THAT path, never the
    # prefix, and never one that shares a router with client data.
    #
    # The three entries below are NOT new public access: they restore, per-route,
    # the posture the 2026-07-17 mutating-routes audit had already justified one
    # by one (`research/operations/2026-07-17-mutating-routes-authz-ledger.md`
    # lines 233-235, category `preview`). That audit read THIS router and cleared
    # these three as stateless compute — and never named `GET /clients/geo`,
    # because its scope was mutating methods only. The client book was invisible
    # to an audit that read the file it lives in: the scope was the METHOD, not
    # the DATA. Hence per-route entries — the granularity the audit's own
    # verdicts were written at, which the prefix silently over-delivered.
    PublicEndpoint(
        "/api/dashboard/map/validate-property",
        Category.PREVIEW,
        "Stateless KBLI/zoning compute for the property map — no DB read or "
        "write, no PII in or out (cleared per-route by the 2026-07-17 audit)",
        match="exact",
    ),
    PublicEndpoint(
        "/api/dashboard/map/gistaru-zone",
        Category.PREVIEW,
        "Stateless geo/zone lookup for the property map — no DB read or write "
        "(cleared per-route by the 2026-07-17 audit)",
        match="exact",
    ),
    PublicEndpoint(
        "/api/dashboard/map/analyze-investment",
        Category.PREVIEW,
        "Stateless investment compute — verified no DB write (cleared per-route "
        "by the 2026-07-17 audit). Its KBLI block degrades to state=ERROR in "
        "prod because the dataset is not in the image (kbli-navigator L2.11b)",
        match="exact",
    ),
    # `POST /api/dashboard/map/analytics/log-lookup` is DELIBERATELY absent: it
    # is the one route here that WRITES (CREATE TABLE IF NOT EXISTS + INSERT),
    # and it attributed each row to a `user_email` taken from the request body,
    # so anonymous access meant an unauthenticated writer could file lookups
    # under any employee's name. The 2026-07-17 audit cleared it as "telemetry
    # insert only, same shape as /api/metrics/frontend" — but that endpoint
    # carries no PII, and an email IS an identifier, so the shapes were never
    # the same. It now takes the acting email from the authenticated principal.
    # Measured before closing it (prod, 2026-08-12): 5 rows, 1 distinct email,
    # all written 2026-03-02 and none since — no live consumer to break.
)

_FUNNEL = (
    PublicEndpoint(
        "/api/lead/capture",
        Category.FUNNEL,
        "Anonymous WhatsApp handoff CTA (articles, KBLI Navigator, 4-apps). "
        "Writes lead_intents (source/context/utm/fingerprint only — no PII); "
        "payload capped at 8KB by the router. POST-only, exact path.",
        match="exact",
    ),
    PublicEndpoint(
        "/api/funnel/session/touch",
        Category.FUNNEL,
        "Pre-auth lead cookie bz_session touch — anonymous UUID, no PII. "
        "Required for cross-funnel session attribution.",
        match="exact",
    ),
    PublicEndpoint(
        "/api/analytics/funnel-event",
        Category.FUNNEL,
        "11 whitelisted funnel events (see packages/core/analytics/funnel-view.ts). "
        "No PII — session_id only.",
    ),
    PublicEndpoint(
        "/api/prime/zoning",
        Category.FUNNEL,
        "Prime Intelligence geospatial zoning API — public map intelligence layer",
    ),
    PublicEndpoint(
        "/api/prime/search-kbli",
        Category.FUNNEL,
        "Prime Intelligence KBLI business activity search — public map intelligence layer",
        match="exact",
    ),
    PublicEndpoint(
        "/api/prime/zones-geojson",
        Category.FUNNEL,
        "Zone polygon GeoJSON for 3D map rendering (public)",
    ),
    PublicEndpoint(
        "/api/prime/v2/resolve",
        Category.FUNNEL,
        "PRIME NEXUS: Layer 1 spatial resolution (public zone data)",
    ),
    PublicEndpoint(
        "/api/prime/v2/analyze",
        Category.FUNNEL,
        "PRIME NEXUS: Layer 2 investment analysis (public, rate-limited)",
    ),
    PublicEndpoint(
        "/api/prime/v2/density",
        Category.FUNNEL,
        "PRIME NEXUS: Competitor density per zone (public)",
    ),
    PublicEndpoint(
        "/api/prime/v2/predict",
        Category.FUNNEL,
        "PRIME NEXUS: Zone trend prediction (public)",
    ),
    PublicEndpoint(
        "/api/prime/v2/temporal",
        Category.FUNNEL,
        "PRIME NEXUS: Temporal activity (public — zone-level only)",
    ),
    PublicEndpoint(
        "/api/prime/v2/regulations",
        Category.FUNNEL,
        "PRIME NEXUS: Regulation feed per zone (public)",
    ),
    PublicEndpoint(
        "/api/prime/v2/proposal/",
        Category.FUNNEL,
        "PRIME NEXUS: Public proposal view (token-based)",
    ),
    PublicEndpoint(
        "/api/prime/v2/health",
        Category.FUNNEL,
        "PRIME NEXUS: Health check",
    ),
)

_VISA_ORACLE = (
    PublicEndpoint(
        "/api/v1/visa-oracle/recommend",
        Category.VISA_ORACLE,
        "Anonymous visa quiz recommendations — no user data, pure scoring logic",
    ),
    PublicEndpoint(
        "/api/v1/visa-oracle/chat",
        Category.VISA_ORACLE,
        "Anonymous visa Q&A chat — rate-limited by IP hash, no PII collected",
    ),
    PublicEndpoint(
        "/api/v1/visa-oracle/handoff",
        Category.VISA_ORACLE,
        "WhatsApp/Telegram handoff — builds deep-link URL + team notification",
    ),
    PublicEndpoint(
        "/api/v1/visa-oracle/visa-types",
        Category.VISA_ORACLE,
        "Visa types catalog — used by Next.js SSG at build time",
    ),
    # Visa Oracle v2 evaluate read-path (W1, routers/visa_oracle_evaluate.py).
    # Anonymous by design: the v2 interview runs pre-account. Canonical
    # ApplicantFacts in, mode=CURATED envelope out (SHADOW era), one full-fact
    # SHADOW visa_decisions audit row per call. Dedicated 30/min rate-limit
    # bucket, 32KB body cap, content-type enforcement, HMAC-fingerprint-only
    # logs, synthetic traffic_source classes gated by a server-side allowlist
    # env. Exact match only — the path is a single fixed POST.
    PublicEndpoint(
        "/api/visa-oracle/evaluate",
        Category.VISA_ORACLE,
        "Visa Oracle v2 evaluate read-path — anonymous canonical-facts evaluation, "
        "rate-limited 30/min, no PII persisted or logged (HMAC fingerprints only)",
        match="exact",
    ),
    PublicEndpoint(
        "/api/visa-oracle/referral-events",
        Category.VISA_ORACLE,
        "Anonymous Visa Oracle interview counters, restricted to verified evaluations and aggregate reporting",
        match="exact",
    ),
    PublicEndpoint(
        "/api/public/tax-calendar/obligations",
        Category.FUNNEL,
        "Public tax calendar — anonymous, stateless catalog projection, rate-limited 30/min",
        match="exact",
    ),
    PublicEndpoint(
        "/api/public/privacy-requests",
        Category.CLIENT_PORTAL,
        "A person's request about their own data (PP 33/2026, Art. 21: an easy channel, client or not). "
        "Writes one request for the team, never says whether the person is a client, rate-limited 10/min",
        match="exact",
        methods=("POST",),
    ),
    # Visa Check v1 homepage funnel (routers/visa_check.py, mounted at /api/visa).
    # Anonymous, no PII (nationality/purpose/budget only), rate-limited per-IP
    # by RateLimitMiddleware via the "/api/" bucket (120 req/min). The hash IS
    # the access token for result pages. Registered 2026-07-23: the funnel was
    # dead in prod since 2026-04-25 (PR #108) because these routes were never
    # declared public — HybridAuth returned 401 to every anonymous call.
    # Exact/template matches only — no blanket "/api/visa/" prefix.
    PublicEndpoint(
        "/api/visa/check/start",
        Category.VISA_ORACLE,
        "Visa Check funnel branch selector — anonymous yes/no routing, no data persisted",
        match="exact",
    ),
    PublicEndpoint(
        "/api/visa/clock",
        Category.VISA_ORACLE,
        "Visa Check Clock submission — anonymous overstay-timeline wizard, no PII",
        match="exact",
    ),
    PublicEndpoint(
        "/api/visa/clock/email",
        Category.VISA_ORACLE,
        "Visa Check Clock email reminder opt-in — schedules up to 5 checkpoint drip reminders",
        match="exact",
    ),
    PublicEndpoint(
        "/api/funnel_email/unsubscribe/{token}",
        Category.FUNNEL,
        "One-click unsubscribe link carried by every funnel reminder e-mail; anonymous by "
        "design, the handler answers the same page for every token and the token is redacted "
        "from logs, metrics and Sentry. GET on this template only — "
        "/api/funnel_email/fire-due stays admin",
        match="template",
        methods=("GET",),
    ),
    PublicEndpoint(
        "/api/funnel_email/confirm/{token}",
        Category.FUNNEL,
        "Double opt-in link carried by the Visa Clock confirmation e-mail; anonymous by "
        "design, the signed token is verified in the handler (address digest and app, 7-day "
        "expiry; it releases every held future row of that address and app), every bad "
        "token gets the same page, and the token is "
        "redacted from logs, metrics and Sentry. GET shows a button only, POST confirms",
        match="template",
        methods=("GET", "POST"),
    ),
    PublicEndpoint(
        "/api/visa/match",
        Category.VISA_ORACLE,
        "Visa Check Match submission — anonymous visa recommendation, no PII",
        match="exact",
    ),
    PublicEndpoint(
        "/api/visa/clock/{hash}",
        Category.VISA_ORACLE,
        "Visa Check Clock result page — shareable URL, the hash is the access token",
        match="template",
    ),
    PublicEndpoint(
        "/api/visa/match/{hash}",
        Category.VISA_ORACLE,
        "Visa Check Match result page — shareable URL, the hash is the access token",
        match="template",
    ),
    # GARUDA VOA magic-link auth (L4, routers/garuda_portal_auth.py, prefix
    # /api/visa/voa/auth — a disjoint sub-path of L2/L3's shared /api/visa/voa,
    # never a blanket prefix on that shared root). Anonymous by design: an
    # eligibility-check result owner has no account until this flow mints
    # one — see magic_link.py module docstring. Same defect class as the
    # "Visa Check funnel dead in prod" note above, caught here the same way:
    # a real end-to-end request through `main_api.app` (not a bare FastAPI()
    # + include_router() test double) returned 401 before this entry existed.
    # CLOSED (orchestrator, 2026-08-25): `/api/visa/voa` itself (L2's
    # garuda_voa_public.py + L3's garuda_orders_router.py) had the SAME gap
    # the paragraph above used to flag — no registry entry, so every public
    # route under this root 401'd in production even with
    # GARUDA_PUBLIC_ENABLED=true (confirmed live: eligibility/check/orders
    # all returned 401 against nuzantara-rag.fly.dev on 2026-08-25).
    #
    # `garuda_orders_router.py` ALSO mounts a STAFF-ONLY route on the same
    # root — `/api/visa/voa/staff/orders/{order_id}/late-resolution`
    # (`_require_staff_actor`, Authorization-header session) — so a blanket
    # `/api/visa/voa/` prefix entry was rejected: it would make that internal
    # surface public too, which is strictly worse than the bug being fixed.
    # Every entry below is EXACT or TEMPLATE, never PREFIX, specifically so
    # this file's `PublicEndpoint.matches()` cannot leak the staff path:
    #   - `match="exact"` requires byte-for-byte path equality — the staff
    #     path is a different literal string entirely.
    #   - `match="template"` requires the SAME NUMBER of `/`-separated
    #     segments as the entry (see `matches()` above) — the staff path has
    #     7 segments (`api/visa/voa/staff/orders/{order_id}/late-resolution`);
    #     the deepest entry below (`.../orders/{order_id}/browser-return-
    #     observations`) has 6, `.../eligibility-checks/{result_id}` and
    #     `.../orders/{order_id}` have 5. No entry here can ever reach 7
    #     segments, so none can structurally match the staff route — this is
    #     a property of segment COUNT, not of vigilance, and a future entry
    #     added the same way (exact/template, never a bare directory prefix)
    #     inherits the same guarantee for free.
    # `test_garuda_voa_public_root_allowlist.py` pins both halves: every
    # public route below answers anonymously through the REAL mounted app
    # (`main_api.app`, not a bare `FastAPI()+include_router()` double — the
    # note above was only caught that way), and every staff route is still
    # refused by the middleware itself. That second assertion used to read
    # the middleware's OWN "Authentication required" body; since the W3C
    # contract-closure PR the middleware serves the frozen contract's
    # SESSION_REQUIRED envelope on `/api/visa/voa/staff/**`
    # (`hybrid_auth.contract_401_envelope` — a response-SHAPE change, body
    # plus the contract's three privacy headers, never a grant: it matches
    # the frozen OPERATION TEMPLATES via `path_matches_template` below, so it
    # can claim neither the bare `/api/visa/voa/staff` nor an arbitrary
    # descendant of it), so the body no longer discriminates and the test
    # asserts two things that cannot go blind instead:
    # `find_entry(<staff path>) is None` (reads THIS registry directly) and
    # the `WWW-Authenticate: Bearer` header the middleware's 401 branch sets
    # and no GARUDA router ever does.
    PublicEndpoint(
        "/api/visa/voa/eligibility-checks",
        Category.VISA_ORACLE,
        "GARUDA VOA createEligibilityCheck (L2, garuda_voa_public.py) — anonymous "
        "eligibility funnel entry point, contract-frozen, GARUDA_PUBLIC_ENABLED "
        "re-checked per-request by the handler itself",
        match="exact",
    ),
    PublicEndpoint(
        "/api/visa/voa/eligibility-checks/{result_id}",
        Category.VISA_ORACLE,
        "GARUDA VOA getEligibilityResult/deleteEligibilityResult (L2, garuda_voa_"
        "public.py) — anonymous, gated by the garuda_result_session cookie the "
        "handler itself verifies, not by team auth",
        match="template",
    ),
    PublicEndpoint(
        "/api/visa/voa/orders",
        Category.VISA_ORACLE,
        "GARUDA VOA createOrderFromCheck (L3, garuda_orders_router.py) — the "
        "customer checkout step; gated by the garuda_session magic-link cookie "
        "(_require_magic_session_actor), not by team auth",
        match="exact",
    ),
    PublicEndpoint(
        "/api/visa/voa/orders/{order_id}",
        Category.VISA_ORACLE,
        "GARUDA VOA getOrderAndPractice (L3/L4) — same magic-link session gate "
        "as createOrderFromCheck above, scoped to the caller's own order "
        "(result_id_ref ownership predicate, #4910)",
        match="template",
    ),
    PublicEndpoint(
        "/api/visa/voa/orders/{order_id}/browser-return-observations",
        Category.VISA_ORACLE,
        "GARUDA VOA observePaymentBrowserReturn (L3) — same magic-link session "
        "gate as the two entries above",
        match="template",
    ),
    PublicEndpoint(
        "/api/visa/voa/orders/{order_id}/checkout-session",
        Category.VISA_ORACLE,
        "GARUDA VOA resumeOrderCheckout (L3, tracker Pay now) — same magic-link "
        "session gate and result_id_ref ownership predicate as getOrderAndPractice",
        match="template",
    ),
    PublicEndpoint(
        "/api/visa/voa/webhooks/payment",
        Category.WEBHOOK,
        "GARUDA VOA receivePaymentWebhook (L3, garuda_orders_router.py) — inbound "
        "Xendit Invoices callback. Xendit authenticates it with a static "
        "`x-callback-token` header compared constant-time against the stored "
        "verification token (XenditPaymentProvider.verify_signature, "
        "xendit.py — NOT an HMAC body signature; Xendit Invoices callbacks "
        "carry none), never by team auth or Idempotency-Key. This route is "
        "the nastiest of the GARUDA VOA public routes to get wrong: it is not "
        "part of the visible funnel, so a 401 here fails SILENTLY — the "
        "customer already paid, Xendit cannot tell us, and the order sits "
        "unpaid forever while the money has moved, surfacing days later as a "
        "support case rather than as an obvious broken page.",
        match="exact",
    ),
    # CORRECTED (Gear-3 gate finding E, PR #4959): this used to be a single
    # `/api/visa/voa/auth/` PREFIX entry (no `match=` given, and
    # `PublicEndpoint.match` defaults to "prefix") — directly contradicting
    # this file's own module docstring above ("Every entry below is EXACT
    # or TEMPLATE, never PREFIX"). Measured:
    # `is_public_path("/api/visa/voa/auth/anything-future-added-here")`
    # returned `True`. No live leak today (`garuda_portal_auth.py` mounts
    # exactly two routes under this prefix and the staff late-resolution
    # path is disjoint from it), but any future route landed under
    # `/api/visa/voa/auth/` would become anonymous with no review. Two
    # EXACT entries for the two real routes instead — same posture as
    # every other GARUDA VOA entry in this block.
    PublicEndpoint(
        "/api/visa/voa/auth/magic-links",
        Category.AUTH,
        "GARUDA VOA requestMagicLink (L4, garuda_portal_auth.py) — anonymous by "
        "design, contract-frozen (products/garuda-voa/contracts/openapi.yaml), "
        "GARUDA_PUBLIC_ENABLED re-checked per-request by the handler itself",
        match="exact",
    ),
    PublicEndpoint(
        "/api/visa/voa/auth/sessions",
        Category.AUTH,
        "GARUDA VOA exchangeMagicLink (L4, garuda_portal_auth.py) — anonymous by "
        "design, contract-frozen (products/garuda-voa/contracts/openapi.yaml), "
        "GARUDA_PUBLIC_ENABLED re-checked per-request by the handler itself",
        match="exact",
    ),
    PublicEndpoint(
        "/api/visa/voa/auth/magic-links/preview",
        Category.AUTH,
        "GARUDA VOA previewMagicLink (L4, garuda_portal_auth.py) — anonymous, "
        "non-consuming lookup so the continue page can show whose application "
        "a link opens before the customer spends it (2026-08-28 council "
        "residual login-CSRF finding). NOT part of the frozen contract "
        "(products/garuda-voa/contracts/openapi.yaml — LANES.md reserves that "
        "file to the orchestrator); GARUDA_PUBLIC_ENABLED re-checked "
        "per-request by the handler itself, same as its two frozen siblings",
        match="exact",
    ),
)

_BRIDGE = (
    PublicEndpoint(
        "/api/bridge/",
        Category.BRIDGE,
        "Pro<->Fly bidirectional bridge (Phase 1 Sinapsi). "
        "Bypass is intentional: router uses X-Bridge-Auth with hmac.compare_digest "
        "against BRIDGE_API_KEY and rejects unauthorized requests with 401/503.",
    ),
)


PUBLIC_ENDPOINTS: tuple[PublicEndpoint, ...] = (
    *_ROOT_EXACT,
    *_INFRA,
    *_AUTH,
    *_WEBHOOKS,
    *_OAUTH,
    *_CLIENT_PORTAL,
    *_PUBLIC_KNOWLEDGE,
    *_MARKETING,
    *_PREVIEW,
    *_FUNNEL,
    *_VISA_ORACLE,
    *_BRIDGE,
)


def is_public_path(path: str, method: str | None = None) -> bool:
    """Return True if `path` matches any registered public endpoint."""
    for ep in PUBLIC_ENDPOINTS:
        if ep.matches(path, method=method):
            return True
    return False


def find_entry(path: str, method: str | None = None) -> PublicEndpoint | None:
    """Return the registry entry that matches `path`, or None."""
    for ep in PUBLIC_ENDPOINTS:
        if ep.matches(path, method=method):
            return ep
    return None
