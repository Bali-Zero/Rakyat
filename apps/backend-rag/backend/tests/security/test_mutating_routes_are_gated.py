"""CI gate: every mutating route that BYPASSES HybridAuthMiddleware must be
ACCOUNTED FOR — either an explicitly justified intentional-public exception,
or a declared-and-owned known-ungated hole awaiting an operator decision.

SCOPE — this is narrower than, and complementary to, ``test_route_authz_coverage.py``
--------------------------------------------------------------------------------
``test_route_authz_coverage.py`` (Case OS Fase-1, PR #2304) answers "does this
mutating route have SOME authorization posture" — and it treats an auth
``Depends``, an in-body verifier, membership in ``PUBLIC_ENDPOINTS``, OR an
explicit ``ROUTE_RISKS`` backlog entry as all equally "compliant". A route can
pass that test today while still being fully reachable by ANY authenticated
team member with zero role distinction (that is what ``ROUTE_RISKS`` records —
a declared, owned, NOT-YET-fixed gap).

This file asks a different, narrower question: does ``backend/middleware/hybrid_auth.py``
require ANY credential at all to reach this mutation? A route is public (zero
credential required, full stop) if and only if its path matches an entry in
``backend/app/auth/public_endpoints.py::PUBLIC_ENDPOINTS`` — that registry is
the ONLY way to bypass the fail-closed gate (besides the hardcoded
docs/metrics infra paths and the CORS ``OPTIONS`` preflight, neither of which
carries a mutating verb). ``PUBLIC_ENDPOINTS`` entries are mostly PREFIX
matches written for the read-side of a router (e.g. "public blog articles");
because the match is not HTTP-method-scoped, any mutating route registered
under that same prefix silently inherits the public bypass too, whether or
not anyone intended that. Empirically (2026-07-17 sweep), two prefixes did
exactly this: ``/api/blog/`` swept in ``PATCH /preferences`` + ``POST /log``,
and ``/api/news`` swept in ``POST /`` (create), ``POST /bulk``,
``POST /{news_id}/image``, and ``PATCH /{news_id}/status`` — none of which
have ANY auth dependency in the router either. See the ledger
(``research/operations/2026-07-17-mutating-routes-authz-ledger.md``) for the
full accounting and the PENDING-ARMS lines for those six.

TWO-TIER ACCOUNTING (and why this gate is GREEN today, not RED)
--------------------------------------------------------------------------------
The obvious shape — assert "every public mutation is justified", let the 6
holes fail the build — is WRONG for THIS repo, for a load-bearing reason: the
pre-push hook AND CI both block on ANY red test. A permanently-red gate can
never merge, so this "durable defense" would never actually land on main and
protect anything (W81 — *esiste != armato*: a gate that exists in a PR but
never merges is theater). To ARM the defense it MUST be mergeable, i.e.
green-when-clean.

So this mirrors the repo's own sanctioned pattern for declared-but-unfixed
authz debt (``route_risk_registry.py::ROUTE_RISKS``) with TWO registries:

  * ``INTENTIONALLY_PUBLIC_MUTATIONS`` — reviewed and SAFE to be public
    (webhooks whose identity is proven by signature, auth flows that must run
    before a credential exists, anonymous funnel/lead-gen, or routes
    independently re-gated in-router). A CLOSED decision that zero-credential
    is CORRECT here.
  * ``KNOWN_UNGATED_PUBLIC_MUTATIONS`` — reviewed and NOT safe: a real hole,
    but DECLARED, OWNED (``operator[business]``), and pinned to a PENDING-ARMS
    line in the ledger. NOT "fixed", NOT "justified-safe" — recorded debt
    awaiting Zero's decision (add auth vs narrow the public prefix). The
    6 -> 0 trajectory is "delete the entry once the route is really gated",
    NEVER "relabel it safe to stay green".

A public mutating route is ACCOUNTED FOR iff it is in exactly one of those two
lists. A NEW nude route in NEITHER fails the build — that is the durable
defense, fully intact. Anti-decay tests force ``KNOWN_UNGATED`` to shrink (an
entry whose route was removed, un-published, OR has since gained a real auth
``Depends`` is stale and fails) and forbid rubber-stamps (every known-ungated
entry needs an owner + a PENDING-ARMS reference, and the two registries must
be disjoint).
"""

from __future__ import annotations

import re
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

import pytest
from fastapi import FastAPI

from backend.app.auth.public_endpoints import find_entry
from backend.app.setup.route_walk import iter_leaf_routes
from backend.app.setup.router_registration import include_routers

MUTATING = {"POST", "PUT", "PATCH", "DELETE"}


@dataclass(frozen=True)
class IntentionalPublicMutation:
    """One deliberately-public mutating route + why zero credential is SAFE
    (a closed decision, not a backlog item)."""

    method: str
    path: str
    justification: str


@dataclass(frozen=True)
class KnownUngatedMutation:
    """A mutating route that bypasses hybrid_auth AND has no in-router auth —
    a real hole, DECLARED as owned debt (not fixed, not justified-safe).

    Mirrors ``route_risk_registry.py``'s ``gating_safe=False`` rows: recorded so
    the build stays green and mergeable (arming the durable defense) while the
    actual fix is an OPERATOR decision — add auth vs narrow the public prefix —
    NOT a blind overnight code change. Delete the entry when the route is really
    gated; never relabel it into INTENTIONALLY_PUBLIC_MUTATIONS to stay green.
    """

    method: str
    path: str
    owner: str
    pending_arms: str  # short ref to the ledger's PENDING-ARMS line
    note: str


# Verified live 2026-07-17 against the real app (345 unique mutating
# (method, path) pairs, 46 of them public). Every row below was checked
# against its PUBLIC_ENDPOINTS entry AND/OR its router handler source in this
# sweep — not copied from the registry's own `reason` text blind.
INTENTIONALLY_PUBLIC_MUTATIONS: tuple[IntentionalPublicMutation, ...] = (
    # ── Private marketing bridge: middleware bypass, route-key gated ──
    IntentionalPublicMutation(
        "POST",
        "/api/workspace-marketing/news/import",
        "Private workspace import; require_workspace_marketing_key rejects missing, "
        "wrong, unconfigured and general API keys with 401 before intake. "
        "Covered by test_workspace_editorial_import.py with HybridAuthMiddleware.",
    ),
    IntentionalPublicMutation(
        "PUT",
        "/api/workspace-marketing/news/{item_id}/editorial",
        "Private workspace bridge route; an exact dedicated API-key Depends "
        "runs before the handler and returns 401 without the bridge credential.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/workspace-marketing/news/{item_id}/cover",
        "Private workspace bridge route; an exact dedicated API-key Depends "
        "runs before the handler and returns 401 without the bridge credential.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/workspace-marketing/news/{item_id}/publish",
        "Private workspace bridge route; an exact dedicated API-key Depends "
        "runs before the handler and returns 401 without the bridge credential.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/workspace-marketing/news/{item_id}/confirm-live",
        "Private workspace bridge route; an exact dedicated API-key Depends "
        "runs before the handler and returns 401 without the bridge credential.",
    ),
    # ── Auth flows: must be reachable BEFORE the caller has a credential ──
    IntentionalPublicMutation(
        "POST",
        "/api/auth/login",
        "Login endpoint — cannot require the credential it is issuing.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/auth/request-magic-link",
        "Passwordless magic-link request (FASE 6) — enumeration-safe by design "
        "per public_endpoints.py; an unauthenticated client asks for a link.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/visa/voa/auth/magic-links",
        "GARUDA VOA magic-link request (L4, PR #4901/#4902) — precedes any "
        "credential by construction, same shape as the FASE-6 row above: an "
        "unauthenticated visitor asks for a login link. Reviewed 2026-08-25 "
        "against the handler (request_magic_link in garuda_portal_auth.py), "
        "corrected same day after a team-lead finding that an earlier draft "
        "of this reason misdescribed the short-circuit: the ONLY early "
        "return (before the 202 that always follows) fires on 'no "
        "ResultSession cookie' or 'malformed result_id' — both facts the "
        "CALLER already knows about its own request, requiring no server "
        "lookup, so neither can leak server-side existence. A well-formed "
        "result_id that is simply UNKNOWN or NOT OWNED does not short-circuit "
        "at all: it reaches store.issue() exactly like a real match does, and "
        "both emerge as the identical 202. Enumeration safety therefore rests "
        "on the STORE returning the same shape for unknown/not-owned/real "
        "alike, not on the router skipping work for the unknown case -- a "
        "property PostgresMagicLinkStore (same branch) must keep preserving, "
        "not one this route's early return provides by itself. Also "
        "throttled email-scoped, 5 issues per 15 minutes "
        "(PostgresMagicLinkStore.issue), closing the one abuse vector this "
        "route has (mailbox flooding).",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/visa/voa/auth/sessions",
        "GARUDA VOA magic-link exchange (L4, PR #4901/#4902) — must be public "
        "for the same reason as the row above: the token IS the credential, "
        "so a route that consumes it cannot itself require one. Reviewed "
        "2026-08-25 against the handler (exchange_magic_link): unknown, "
        "expired, and already-consumed tokens collapse to one byte-identical "
        "401 (MAGIC_LINK_INVALID) — ExchangeOutcome carries no reason field a "
        "router could leak through. Residual, stated honestly rather than "
        "omitted: there is NO IP-scoped throttle on this route — deliberately "
        "out of PostgresMagicLinkStore's scope (its exchange() Protocol "
        "signature carries no client IP; an IP-scoped throttle is a "
        "router/middleware concern, same precedent as visa_check's "
        "RateLimitMiddleware) and not added at the router layer in this PR "
        "either. Judged safe anyway, not a declared hole: the token is a "
        "32-byte (256-bit) urlsafe secret with a 15-minute TTL "
        "(MAGIC_LINK_TTL_MINUTES) — no per-IP guess rate makes brute-forcing "
        "that space inside its lifetime remotely feasible, so the missing "
        "throttle does not weaken the actual security property this route "
        "depends on. (A separate, narrower resource-exhaustion concern — "
        "unbounded garuda_magic_link_idempotency growth from repeated invalid "
        "attempts under fresh Idempotency-Keys — is tracked as a dissent "
        "finding in this PR's evidence pack, not as an authz gap.)",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/visa/voa/auth/magic-links/preview",
        "GARUDA VOA magic-link preview (L4, this PR) — must be public for the "
        "same structural reason as the two rows above: the caller has not yet "
        "obtained a session (that is the whole point of previewing before "
        "exchanging), so there is no credential to require. Reviewed against "
        "the handler (preview_magic_link) and PostgresMagicLinkStore.peek() "
        "this PR: (1) NON-MUTATING — peek() issues a single `SELECT ... FROM "
        "garuda_magic_link_tokens`, never touches `used_at`, performs no "
        "INSERT/UPDATE/DELETE, takes no advisory lock, and increments no "
        "rate-limit counter of its own (see next point) — it is a read of "
        "the exact same row exchange() would read, just without the atomic "
        "UPDATE that spends it, so calling this route repeatedly changes "
        "nothing server-side. Classified MUTATING only because it is a POST, "
        "not because it mutates anything. (2) NON-ENUMERATING — a well-"
        "formed but unknown, expired, already-consumed, or foreign token "
        "all fall through the same `PeekOutcome(valid=False)` branch and "
        "answer the identical 401 MAGIC_LINK_INVALID as its exchange "
        "sibling; PeekOutcome carries no reason field a router could leak "
        "through. CORRECTED (Gear-3 council finding, codex-gpt-5.6-sol, "
        "2026-09-02): an earlier draft of this entry additionally claimed "
        "'absent, malformed' tokens land on the same 401 — false. Those "
        "fail MagicLinkExchange's `min_length=32` Pydantic constraint "
        "before store.peek ever runs and answer 422 INVALID_REQUEST "
        "instead; that is an orthogonal parse-error signal (the caller "
        "already knows its own request didn't parse), not a second "
        "distinguishable outcome about any real token's existence. "
        "(3) RATE LIMITING — no store-level throttle, same reasoning "
        "exchange() already documents for itself and this route's own "
        "docstring restates: the Protocol carries no client IP to key a "
        "per-identity limit on, so it answers under the generic per-IP "
        "`/api/` RateLimitMiddleware bucket (120 req/min) its two frozen "
        "siblings already share — not a new exemption, the same posture. "
        "(4) METHOD — deliberately kept POST, not narrowed to GET to dodge "
        "this gate: the actual caller (continue/page.tsx's server-side "
        "previewMagicLink()) sends the raw 32-byte bearer token in a JSON "
        "body, mirroring exchangeMagicLink's exact request shape; moving to "
        "GET would relocate that same secret into a URL query string, which "
        "access/CDN/error-tracking logs capture far more readily than a "
        "request body — a regression, not a hardening, for a route whose "
        "whole payload is a bearer credential. RESIDUAL, stated honestly "
        "rather than omitted (same Gear-3 council finding): masking.py "
        "reveals only the local part's first 2 characters, a fixed-width "
        "mask that a self-chosen attacker-controlled email can be crafted "
        "to collide with (e.g. 'uxxxxxxxxx1@gmail.com' and 'uxx3@gmail.com' "
        "both mask to 'jo***@kuxas.com'). This does not affect THIS gate's "
        "mutating/non-enumerating verdict — it is a separate question about "
        "how effectively the masked preview defeats the login-CSRF spoof "
        "this endpoint exists to mitigate, tracked as a real, CONFIRMED, "
        "not-yet-fixed finding for the feature owner, not a hole in the "
        "authz posture this registry accounts for.",
    ),
    # ── Signed/verified webhooks: identity SHOULD be proven by signature, not
    #    JWT — architecturally these two routes are correctly public. (A third,
    #    /webhook/telegram, was removed 2026-08-18 — see below.) BUT
    #    a 2026-07-17 adversarial-review pass (Codex, independently re-verified
    #    by this session reading the handler source) found the ACTUAL
    #    verification depth does not match what each entry's PUBLIC_ENDPOINTS
    #    reason text claims. Kept in this allowlist (being public is the right
    #    design), but see the ledger's "claimed-vs-actual" section + PENDING-ARMS
    #    — the verification gap is the real, separate, higher-priority issue.
    IntentionalPublicMutation(
        "POST",
        "/webhook/whatsapp",
        "Meta WhatsApp webhook. VERIFIED 2026-07-17: whatsapp_chat.py "
        "_verify_whatsapp_signature DOES check X-Hub-Signature-256 HMAC-SHA256 "
        "when WHATSAPP_APP_SECRET is set — BUT its own docstring says "
        "'True if signature is valid OR verification is disabled (no app "
        "secret configured)': a silent fail-open if that env var is ever "
        "unset. Config-dependent, not exploitable in this repo's default "
        "state, but a landmine — see PENDING-ARMS.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/webhook/instagram",
        "Meta Instagram webhook. VERIFIED 2026-07-17: instagram_chat.py's "
        "GET handshake DOES check INSTAGRAM_VERIFY_TOKEN, but the POST "
        "handler (webhook_router.post, line 167) has ZERO signature check — "
        "no X-Hub-Signature-256 HMAC verification of the actual message "
        "payload at all. The registry reason overclaims — see PENDING-ARMS.",
    ),
    # /webhook/telegram entry removed 2026-08-18 (Zero ruled REMOVE): the router it
    # named, telegram_webhook.py, no longer exists — the route was structurally dead
    # by design (its process never had a live ChannelRouter). See
    # .claude/skills/modus/PENDING-ARMS.md (closed lines) for the measurement.
    # ── Bridge (Pro<->Fly): X-Bridge-Auth hmac.compare_digest in-router ──
    IntentionalPublicMutation(
        "POST",
        "/api/bridge/ingest/article",
        "Pro<->Fly bridge (Phase 1 Sinapsi) — X-Bridge-Auth hmac.compare_digest "
        "against BRIDGE_API_KEY, rejects unauthorized with 401/503 in-router.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/bridge/ingest/enrichment",
        "Same bridge HMAC auth as ingest/article.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/bridge/intake-gate/doc-counts",
        "Same bridge HMAC auth as ingest/article.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/bridge/wa-media/ack",
        "Same bridge HMAC auth as ingest/article.",
    ),
    # ── wa-mirror / Intel Lake: scoped X-*-Key headers checked in-router ──
    IntentionalPublicMutation(
        "POST",
        "/api/crm/clients/upsert-by-phone",
        "wa-mirror CRM lead upsert — X-CRM-Write-Key + "
        "WA_MIRROR_CRM_WRITE_ENABLED checked in-router (crm_clients.py).",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/crm/clients/resolve-kitas-holder",
        "Read-only exact-pair lookup uses POST to keep identifiers out of the URL; "
        "verify_crm_write_key enforces the scoped service credential and enable flag.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/crm/clients/resolve-uuid",
        "Read-only live client id by uuid; verify_crm_write_key enforces the scoped "
        "service credential and enable flag.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/hr/impact/feed/publish",
        "My Impact measuring system — scoped X-Impact-Feed-Key checked in-router "
        "(impact_feed.verify_feed_key); no key configured = 503. Writes only "
        "hr_impact_observations.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/crm/related-subjects/register",
        "related-subject registry — X-CRM-Write-Key + RELATED_SUBJECT_REGISTRY_ENABLED "
        "checked in-router (crm_related_subjects.py); flag off = 503.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/crm/related-subjects/documents/register",
        "related-subject documents registry (slice 2) — same X-CRM-Write-Key + "
        "RELATED_SUBJECT_REGISTRY_ENABLED gate as register, checked in-router "
        "(crm_related_subjects.py); flag off = 503.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/crm/related-subjects/names/register",
        "related-subject names registry (slice 4A) — same X-CRM-Write-Key + "
        "RELATED_SUBJECT_REGISTRY_ENABLED gate as register, checked in-router "
        "(crm_related_subjects.py); flag off = 503.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/crm/related-subjects/links/register",
        "related-subject links registry (slice 4B) — same X-CRM-Write-Key + "
        "RELATED_SUBJECT_REGISTRY_ENABLED gate as register, checked in-router "
        "(crm_related_subjects.py); flag off = 503.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/crm/related-subjects/merges/register",
        "related-subject merges registry (slice 4C) — same X-CRM-Write-Key + "
        "RELATED_SUBJECT_REGISTRY_ENABLED gate as register, checked in-router "
        "(crm_related_subjects.py); flag off = 503.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/crm/related-subjects/identifiers/detach",
        "related-subject detach registry (slice 4D) — same X-CRM-Write-Key + "
        "RELATED_SUBJECT_REGISTRY_ENABLED gate as register, checked in-router "
        "(crm_related_subjects.py); flag off = 503.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/crm/related-subjects/birth-date/register",
        "related-subject birth date registry (slice 4E) — same X-CRM-Write-Key + "
        "RELATED_SUBJECT_REGISTRY_ENABLED gate as register, checked in-router "
        "(crm_related_subjects.py); flag off = 503.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/crm/internal/clients/{client_id}/documents/upload",
        "wa-mirror intake document upload — same X-CRM-Write-Key gate as upsert-by-phone.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/crm/internal/companies/{company_uuid}/documents/upload",
        "wa-mirror intake standalone company document upload — same X-CRM-Write-Key gate as upsert-by-phone.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/crm/internal/payment-proofs/ingest",
        "WA mirror CRM write key plus a route-bound HMAC checked on the signed body.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/crm/internal/payment-proofs/suggest-amount",
        "WA mirror CRM write key plus a route-bound HMAC checked on the signed body.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/crm/internal/stay-permits/reconcile",
        "Scoped CRM write credential plus a signed request for the configured permit group.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/crm/internal/issued-evisas/reconcile",
        "WA mirror CRM write key and scope-specific HMAC checked on the signed body.",
    ),
    # ── BOT-V4 broker: dedicated WA_BROKER_KEY checked in-router ──
    IntentionalPublicMutation(
        "POST",
        "/api/wa-broker/claim",
        "Codex broker claim — require_wa_broker_key in-router (constant-time; "
        "401 when WA_BROKER_KEY unset — unconfigured = surface OFF, not open; "
        "failed auth rate-limited). Same handler-owned-auth class as "
        "X-CRM-Write-Key (wa_broker.py).",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/wa-broker/complete",
        "Codex broker complete — same require_wa_broker_key gate as claim.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/intel/lake/observations",
        "Intel Lake ingest — X-Producer-Token checked in-router (env INTEL_LAKE_PRODUCER_TOKEN).",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/intel/lake/observations-batch",
        "Same X-Producer-Token gate as observations.",
    ),
    # ── HR: per-incident token IS the auth (secrets.compare_digest) ──
    IntentionalPublicMutation(
        "POST",
        "/api/hr/late-reply/{incident_id}",
        "Late check-in reply form — per-incident token via "
        "secrets.compare_digest, no PII collected. Token IS the auth.",
    ),
    # ── Client portal: token-based, pre-account by design ──
    IntentionalPublicMutation(
        "POST",
        "/api/portal/invite/complete",
        "Client registration completion — the invite token is the "
        "credential; there is no account yet to authenticate as.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/portal/invite/enter",
        "Sign-in from the invitation link — the single-use invite token is the "
        "credential, spent in the transaction that opens the session; only a "
        "login with role client opens, and every refusal is the same 401 as an "
        "unknown token.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/portal/invite/renew",
        "A fresh sign-in link for the holder of an old invitation — it opens no "
        "session, mails only the address on the client record, under the limits "
        "of /api/auth/request-magic-link, and answers the same body to any token.",
    ),
    # ── Funnel / lead-gen: anonymous-by-design, no PII beyond session_id ──
    IntentionalPublicMutation(
        "POST",
        "/api/lead/capture",
        "Anonymous WhatsApp handoff CTA — writes lead_intents "
        "(source/context/utm/fingerprint only, no PII), 8KB cap in-router.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/public/privacy-requests",
        "A person asks about their own data (PP 33/2026 Art. 20-25): the law wants an easy "
        "channel, also for who has no account. Writes one row for the team, reads nothing back, "
        "never says who is a client; 10 per minute per address, text caps in-router. "
        "Covered by tests/routers/test_privacy_requests.py.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/funnel/session/touch",
        "Pre-auth lead cookie touch — anonymous UUID, no PII.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/analytics/funnel-event",
        "11 whitelisted funnel events (packages/core/analytics/funnel-view.ts) "
        "— session_id only, no PII.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/prime/v2/analyze",
        "PRIME NEXUS Layer 2 — explicitly declared 'public, rate-limited' "
        "investment analysis over public zone data.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/prime/v2/resolve",
        "PRIME NEXUS Layer 1 — explicitly declared public spatial "
        "resolution over public zone data.",
    ),
    # ── Anonymous product quizzes: stateless scoring / IP-hash rate limit ──
    IntentionalPublicMutation(
        "POST",
        "/api/v1/visa-oracle/recommend",
        "Anonymous visa quiz — pure scoring logic, no user data persisted.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/v1/visa-oracle/chat",
        "Anonymous visa Q&A — rate-limited by IP hash, no PII collected.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/v1/visa-oracle/handoff",
        "WhatsApp/Telegram handoff link builder — no state mutation beyond a notification.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/v1/kbli-notebook/chat",
        "KBLI Explorer — public business-classification chat, no PII.",
    ),
    # ── Visa Check v1 funnel (routers/visa_check.py): anonymous wizard,
    #    restored public 2026-07-23 (funnel dead since PR #108 — routes were
    #    mounted but never registered in PUBLIC_ENDPOINTS). The result-page
    #    hash IS the access token; per-IP rate-limited via the /api/ bucket. ──
    IntentionalPublicMutation(
        "POST",
        "/api/visa/check/start",
        "Branch selector — pure yes/no routing, nothing persisted.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/visa/clock",
        "Clock submission — anonymous overstay-timeline insert "
        "(visa_type/entry_date/client_fingerprint only, no PII).",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/visa/clock/email",
        "Clock email opt-in — schedules up to 5 checkpoint drip reminders "
        "for an existing Clock result_hash (bounded 4KB payload, zero PII logged).",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/visa/match",
        "Match submission — anonymous visa-recommendation insert "
        "(nationality/purpose/duration/budget only, no PII).",
    ),
    # ── Visa Oracle v2 evaluate read-path (W1, routers/visa_oracle_evaluate.py):
    #    anonymous by design (the v2 interview runs pre-account). Engine
    #    evaluation + SHADOW audit row; abuse controls verified in-router. ──
    IntentionalPublicMutation(
        "POST",
        "/api/visa-oracle/evaluate",
        "Visa Oracle v2 evaluate read-path (W1) — anonymous canonical-facts "
        "evaluation, mode=CURATED envelope (SHADOW era). Controls: dedicated "
        "30/min rate-limit bucket, 32KB body cap, application/json-only, "
        "contract-schema 422s (no input echo), HMAC-fingerprint-only logs, "
        "synthetic traffic_source classes rejected unless the server-side "
        "allowlist env arms them.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/visa-oracle/referral-events",
        "Pre-account interview counter. A closed, rate-limited request must match "
        "an unexpired evaluation and its stored verdict. Only the restricted routine "
        "can increment the anonymous buckets, with per-evaluation replay protection.",
    ),
    # ── Public tax calendar (routers/tax_calendar_public.py): anonymous by
    #    design (tax.balizero.com wizard, pre-account). ──
    IntentionalPublicMutation(
        "POST",
        "/api/public/tax-calendar/obligations",
        "Public tax calendar projection — stateless compute over the obligations "
        "catalog, no writes and no persistence, request body carries no PII "
        "(company type, headcount flags, fiscal year end). Controls: dedicated "
        "rate-limit bucket, extra=forbid body, and only rules a Tax Department "
        "reviewer cleared at their current fingerprint are returned.",
    ),
    # ── Marketing: explicit registry rows, standard opt-in/opt-out shape ──
    IntentionalPublicMutation(
        "POST",
        "/api/blog/ask",
        "AskZantara widget on public blog articles — public Q&A feature, "
        "explicit registry row (shadowed by the broader /api/blog/ prefix "
        "match, but the specific row documents deliberate intent).",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/blog/newsletter/subscribe",
        "Public marketing opt-in — explicit registry row.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/blog/newsletter/confirm",
        "Double opt-in confirmation — DOES check a real confirmation_token "
        "column server-side (newsletter.py ~line 304-320), unlike its "
        "unsubscribe sibling below.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/blog/newsletter/unsubscribe",
        "Opt-out — legal requirement to stay reachable without a session. "
        "CLOSED 2026-11-16 (RT-01): handler now enforces constant-time "
        "secrets.compare_digest verification of HMAC subscriber token (or DB "
        "confirmation_token / owner-or-admin auth), rejecting bare email/id "
        "requests with 401/403.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/news/subscribe",
        "Same public opt-in shape as /api/blog/newsletter/subscribe "
        "(news.py) — public mailing-list opt-in.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/funnel_email/confirm/{token}",
        "Visa Clock double opt-in — the signed, address-bound, expiring (7 days) "
        "token in the path IS the credential; the handler verifies signature, type "
        "and app, and releases every held future row of the token's address digest "
        "and app. A tampered, expired or foreign token gets one generic page and "
        "changes nothing. The GET sibling only shows a button.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/news/unsubscribe",
        "Public opt-out — CLOSED 2026-11-16 (RT-02): handler enforces "
        "constant-time HMAC unsubscribe token verification (or authenticated "
        "owner/admin), rejecting bare email requests with 401/403.",
    ),
    # ── Observability: no-PII, best-effort ingestion, explicit registry row ──
    IntentionalPublicMutation(
        "POST",
        "/api/metrics/frontend",
        "Best-effort frontend browser metrics ingestion — no PII, no auth "
        "header, explicit registry row.",
    ),
    # ── Streamlit public map/KBLI dashboard: read-only compute only.
    #    These three now carry their OWN per-route entries in PUBLIC_ENDPOINTS.
    #    The `/api/dashboard/map/` PREFIX entry that used to cover them was
    #    removed on 2026-08-12 (P0): it also made `GET .../clients/geo` public,
    #    and that route answered an anonymous request with 500 client rows.
    #    "Covered in spirit by the prefix reason" was the whole problem — a
    #    reason string describing four routes cannot gate a fifth one. ──
    IntentionalPublicMutation(
        "POST",
        "/api/dashboard/map/validate-property",
        "Stateless KBLI compliance check (dashboard.py:747) — no DB write, "
        "returns an audit verdict only. Matches the registry reason "
        "verbatim ('KBLI validation').",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/dashboard/map/gistaru-zone",
        "Stateless GISTARU RDTR zone lookup (dashboard.py:778) — no DB "
        "write, read-only geo compute. Matches registry reason "
        "('client geo').",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/dashboard/map/analyze-investment",
        "Stateless BATARA+KBLI+ROI compute (dashboard.py:994, verified: no "
        "INSERT/UPDATE in the handler) — matches registry reason "
        "('risk zones, stats').",
    ),
    # REMOVED 2026-08-12 — `POST /api/dashboard/map/analytics/log-lookup` is no
    # longer public, so leaving the row here would fail the anti-decay gate
    # (test_no_stale_justified_entries). Its justification was also wrong on its
    # own terms: "no PII beyond an optional user_email field the caller supplies
    # voluntarily" describes an EMAIL — an identifier — as not-PII, and
    # "voluntarily" is doing the work of "unverifiably", since an anonymous
    # caller supplying the acting identity is forgeable attribution, not
    # telemetry. It is now gated by Depends(get_current_user) and takes the
    # email from the principal. The comparison to /api/metrics/frontend never
    # held: that endpoint names no person.
    # ── Admin mutations that are PUBLIC at the middleware layer but are
    #    INDEPENDENTLY re-gated inside the router via a real Depends() that
    #    does not rely on request.state.user — verified 2026-07-17 by reading
    #    the dependency chain, not assumed from the docstring. ──
    IntentionalPublicMutation(
        "POST",
        "/api/knowledge/visa/",
        "Docstring says 'ADMIN ONLY' — VERIFIED: Depends(get_admin_user) -> "
        "Depends(get_current_user) (backend/app/deps/auth.py:29) falls back "
        "to independently validating the Authorization Bearer JWT itself "
        "when request.state.user is unset (which it is here, since the "
        "middleware skips auth for public paths) — an unauthenticated "
        "caller still gets 401 from the router. Fragile pattern (breaks "
        "cookie-only browser admin sessions, no CSRF check runs), NOT an "
        "open authz hole. Flagged as a MEDIUM finding in the ledger, not a "
        "PENDING-ARMS security hole.",
    ),
    IntentionalPublicMutation(
        "PUT",
        "/api/knowledge/visa/{visa_id}",
        "Same Depends(get_admin_user) verified chain as POST /api/knowledge/visa/.",
    ),
    # ── GARUDA VOA L2/L3 (PR #4946 allowlist additions) — reviewed 2026-08-26,
    #    against the handlers in garuda_voa_public.py / garuda_orders_router.py,
    #    NOT copied from either module's own docstrings. ──
    IntentionalPublicMutation(
        "POST",
        "/api/visa/voa/eligibility-checks",
        "GARUDA VOA public eligibility-check creation "
        "(garuda_voa_public.py::create_eligibility_check) — the anonymous "
        "eligibility-funnel entrypoint the product exists to serve; the "
        "module's own docstring names this one of the three operations this "
        "lane owns. No credential can be required here because none exists "
        "yet — same 'must be reachable before a credential exists' category "
        "as /api/auth/request-magic-link above. Verified 2026-08-26: requires "
        "a caller-supplied Idempotency-Key matching `_IDEMPOTENCY_KEY_PATTERN` "
        "(400 IDEMPOTENCY_KEY_REQUIRED otherwise) and an explicit "
        "`retention_notice_acknowledged=True` (422 otherwise); a replay under "
        "the same key with a different payload raises IdempotencyConflict "
        "rather than silently re-running eligibility/pricing logic. The "
        "result is bound to a freshly-minted, server-only `session_secret` "
        "delivered EXCLUSIVELY via an httponly Set-Cookie to the creator "
        "(`_set_result_session_cookie`) — that secret is the sole credential "
        "the GET/DELETE routes below accept, so this call is the root of "
        "trust the rest of the funnel is built on, not an unprotected write. "
        "Feature-flagged off by default (`GARUDA_PUBLIC_ENABLED`) and behind "
        "the app's shared rate-limit middleware.",
    ),
    IntentionalPublicMutation(
        "DELETE",
        "/api/visa/voa/eligibility-checks/{result_id}",
        "GARUDA VOA eligibility-check self-deletion "
        "(garuda_voa_public.py::delete_eligibility_result). Verified "
        "2026-08-26 against the store (`check_store.py::delete`, ~line 263): "
        "a row is erased ONLY when the caller's `garuda_result_session` "
        "cookie hashes (`_hash_secret`) to the SAME `session_secret_hash` "
        "stored at creation — a missing, mismatched, or malformed-result_id "
        "cookie makes the router pass `session_secret=None`, and the store "
        "then skips the DELETE entirely (`deleted=False`) without ever "
        "touching the row. The route still answers 204 either way (contract, "
        "verbatim: 'the response reveals no existence oracle'), so a caller "
        "without the secret cannot even distinguish 'not yours' from 'does "
        "not exist'. The session secret is server-minted and never exposed "
        "except as an httponly cookie to the original creator — same "
        "self-service-with-unforgeable-bearer-secret shape as the magic-link "
        "exchange row above, not an open hole. Also requires a valid "
        "Idempotency-Key (double-submit guard against replay).",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/visa/voa/orders",
        "GARUDA VOA order creation from a completed eligibility check "
        "(garuda_orders_router.py::create_order_from_check). Public per "
        "PUBLIC_ENDPOINTS/HybridAuthMiddleware, but independently re-gated "
        "in-router by `_require_magic_session_actor` (verified 2026-08-26): "
        "the dependency reads the `garuda_session` cookie and awaits "
        "`app.state.garuda_magic_session_verifier`, raising 401 "
        "SESSION_REQUIRED before any mutation runs if either is missing or "
        "the cookie fails to resolve to a session. This is REAL, LIVE auth "
        "in production, not a theoretical gate: `service_initializer.py` "
        "wires `app.state.garuda_magic_session_verifier = "
        "garuda_magic_link_store.verify_session` whenever `db_pool is not "
        "None` (~line 1352), which it is on every deployed instance — a "
        "caller reaches this route only by first obtaining a valid magic-link "
        "session (see the `/api/visa/voa/auth/sessions` row above). The "
        "verified session's own `result_id` becomes `actor`, and the handler "
        "additionally requires the request body's `result_id` to equal "
        "`actor` — a session for one eligibility check cannot open an order "
        "against a different one; a mismatch collapses to the same 404 "
        "RESULT_NOT_FOUND used for 'no such result' (non-enumerating, per "
        "`ResultNotFound`'s own docstring). (If `db_pool` were ever None the "
        "slot is never set and the route degrades to 401 for everyone — a "
        "degradation path, not the normal state, per the wiring site's own "
        "'non-critical: fail-closed exactly as with no adapter at all' "
        "comment.) Same class of middleware-invisible, real in-router auth "
        "Depends as the existing `/api/knowledge/visa/` rows above.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/visa/voa/orders/{order_id}/browser-return-observations",
        "Twin of the /api/visa/voa/orders row above — same "
        "`_require_magic_session_actor` in-router gate "
        "(garuda_orders_router.py::observe_payment_browser_return, verified "
        "2026-08-26), live and wired in production per the same "
        "`service_initializer.py` (~line 1352) `db_pool is not None` check. "
        "The mutation itself (recording a one-time `return_nonce`) is "
        "additionally scoped to the caller's own `order_id` via "
        "`record_browser_return_observation(order_id=..., result_id=actor, "
        "...)`; an order that is not the caller's raises `OrderNotFound` -> "
        "404, never written.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/visa/voa/orders/{order_id}/checkout-session",
        "Tracker 'Pay now' (garuda_orders_router.py::resume_order_checkout). "
        "Same `_require_magic_session_actor` in-router gate as the two "
        "/api/visa/voa/orders rows above, and the same ownership scope: "
        "`repository.resume_checkout(order_id=..., result_id=actor)` raises "
        "`OrderNotFound` -> 404 for an order that is not the caller's. POST "
        "by contract, but it mutates nothing: it reads the order's own "
        "provider session and returns its URL in this response only. No "
        "order, journal, outbox or idempotency row is written and no "
        "provider session is ever created.",
    ),
    IntentionalPublicMutation(
        "POST",
        "/api/visa/voa/webhooks/payment",
        "Xendit Invoices payment-callback webhook "
        "(garuda_orders_router.py::receive_payment_webhook). A provider "
        "callback, not a user action — identity is proven by a signature, "
        "the same category this registry already grants `/webhook/whatsapp` "
        "and `/webhook/instagram` above. Verified 2026-08-26, and verified "
        "STRICTER than those two siblings: `provider.verify_signature()` "
        "(`XenditPaymentProvider.verify_signature`, xendit.py:164-175) runs "
        "and can raise `WebhookSignatureInvalid` -> 401 BEFORE `parse_event()` "
        "or any of the three `repository.handle_*_event()` mutation calls — "
        "no code path reaches persistence without a valid token. The check "
        "is a constant-time `hmac.compare_digest` against "
        "`GARUDA_XENDIT_CALLBACK_TOKEN` (wired in "
        "`service_initializer.py:1490-1493`) and is fail-closed even if that "
        'env var is left unset: `compare_digest(received, "")` only '
        "succeeds for `received == ''`, and an empty/missing header is "
        "already rejected by the preceding `if not received` branch — so a "
        "misconfiguration cannot silently open this route the way the "
        "WhatsApp entry's missing-secret fail-open can. (An earlier draft of "
        "the frozen contract required an `Idempotency-Key` header here too; "
        "that broke real Xendit callbacks, which never send one, and 400'd "
        "them before signature verification ran — the contract's own `$ref` "
        "is the orchestrator's fix, this router no longer requires it.)",
    ),
)


# ── Declared, owned holes: public + ZERO in-router auth (the real findings) ──
# These are NOT justified-safe. Each is a genuine authz hole surfaced by the
# 2026-07-17 sweep, recorded here (repo-native ROUTE_RISKS pattern) so the gate
# can merge and arm while the FIX is Zero's decision, not a blind night edit.
# 6 -> 0 trajectory: delete a row when its route is really gated (an anti-decay
# test below FAILS if a row's route gains an auth Depends or stops being public,
# forcing the delete). Full detail + severity: the ledger PENDING-ARMS lines.
# 6 -> 0 trajectory COMPLETED 2026-11-16 (RT-01 + RT-02): all 6 previously
# ungated public mutations (POST /api/news, POST /api/news/bulk,
# POST /api/news/{news_id}/image, PATCH /api/news/{news_id}/status,
# POST /api/blog/newsletter/log, PATCH /api/blog/newsletter/preferences) are
# now closed via narrowed PUBLIC_ENDPOINTS + in-router Depends(get_admin_user) /
# HMAC subscriber token verification.
KNOWN_UNGATED_PUBLIC_MUTATIONS: tuple[KnownUngatedMutation, ...] = ()


_JUSTIFIED_INDEX: dict[tuple[str, str], IntentionalPublicMutation] = {
    (e.method, e.path): e for e in INTENTIONALLY_PUBLIC_MUTATIONS
}
_KNOWN_UNGATED_INDEX: dict[tuple[str, str], KnownUngatedMutation] = {
    (e.method, e.path): e for e in KNOWN_UNGATED_PUBLIC_MUTATIONS
}
# A public mutating route is "accounted for" if it is in EITHER registry.
_ACCOUNTED: frozenset[tuple[str, str]] = frozenset(_JUSTIFIED_INDEX) | frozenset(
    _KNOWN_UNGATED_INDEX
)

# Structural heuristic for an auth-principal dependency name (subset of the
# live inventory used by test_route_authz_coverage.py). Used ONLY by the
# KNOWN_UNGATED anti-decay guard: if a declared hole has SINCE gained a matching
# auth Depends, the entry is stale and must be deleted (the route got gated).
_AUTH_DEP_RE = re.compile(
    r"(?:^|_|\.)(?:verify|require|get_current|authenticate|admin)"
    r"|_user(?:$|_)|_key(?:$|_)|_token(?:$|_)|_auth(?:$|_)|signature|security",
    re.IGNORECASE,
)


def _unaccounted(rows: Iterable[tuple[str, str, bool]]) -> list[str]:
    """Pure core, guilt+innocence-testable without booting the real app.

    ``rows`` are (method, path, is_public) triples. Returns "METHOD path"
    strings for every PUBLIC row present in NEITHER registry. A non-public row
    is NEVER flagged, regardless of registry membership — hybrid_auth already
    demands a credential for it; this test only polices the middleware-bypass
    surface.
    """
    return [
        f"{method} {path}"
        for method, path, is_public in rows
        if is_public and (method, path) not in _ACCOUNTED
    ]


def _dep_qualnames(dependant) -> list[str]:
    """Runtime dependency-tree walk → list of the callable names (cheap, no AST)."""
    out: list[str] = []

    def walk(d) -> None:
        call = getattr(d, "call", None)
        if call is not None:
            out.append(getattr(call, "__qualname__", getattr(call, "__name__", str(call))))
        for sub in getattr(d, "dependencies", []):
            walk(sub)

    if dependant is not None:
        walk(dependant)
    return out


def _route_has_auth_dep(route) -> bool:
    """True if this route's SUB-dependency tree contains an auth-principal Depends.

    Deliberately skips the endpoint function itself (``dependant.call``) — a
    handler merely *named* e.g. ``verify_*`` is not an auth gate; only a
    ``Depends(...)`` on an auth principal is. So we scan ``dependant.dependencies``.
    """
    dependant = getattr(route, "dependant", None)
    for sub in getattr(dependant, "dependencies", []):
        for name in _dep_qualnames(sub):
            if _AUTH_DEP_RE.search(name.split(".")[-1]):
                return True
    return False


def _iter_mutating(app: FastAPI) -> Iterator[tuple[str, str, object]]:
    """Every unique (method, path, route) triple for a mutating verb on the app.

    Uses ``iter_leaf_routes`` (NOT raw ``app.routes``) — fastapi>=0.137 turned
    ``router.routes`` into a tree of opaque ``_IncludedRouter`` nodes; a flat
    walk goes silently blind and sees only the ~4 app-level docs routes (the
    exact family-#2 "green != working" trap this repo has a tripwire for in
    ``test_route_walk_blind_guard.py``).
    """
    seen: set[tuple[str, str]] = set()
    for route in iter_leaf_routes(app):
        methods = getattr(route, "methods", None)
        path = getattr(route, "path", None)
        if not methods or not path:
            continue
        for m in sorted(methods & MUTATING):
            key = (m, path)
            if key not in seen:
                seen.add(key)
                yield m, path, route


@pytest.fixture(scope="module")
def app() -> FastAPI:
    a = FastAPI()
    include_routers(a)
    return a


class TestPureCoreGuiltAndInnocence:
    """Guard-over-match antidote (cicatrix family #3): no guard/gate ships
    without a colpevolezza (guilt) AND innocenza (innocence) test."""

    def test_guilt_unaccounted_public_mutation_is_flagged(self) -> None:
        flagged = _unaccounted([("POST", "/api/totally-fake/new-mutation", True)])
        assert flagged == ["POST /api/totally-fake/new-mutation"]

    def test_innocence_justified_public_mutation_passes(self) -> None:
        # Use a REAL justified entry so this also breaks if that list is ever
        # emptied by mistake, not just a synthetic fixture.
        sample_method, sample_path = next(iter(_JUSTIFIED_INDEX))
        flagged = _unaccounted([(sample_method, sample_path, True)])
        assert flagged == []

    def test_innocence_known_ungated_public_mutation_passes(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A DECLARED hole is 'accounted for' (recorded owned debt), so it does
        NOT fail the build — that is what keeps the gate mergeable/armable."""
        if not _KNOWN_UNGATED_INDEX:
            # 6 -> 0 ratchet complete: patch module _ACCOUNTED and call the REAL
            # _unaccounted() helper directly (guilt + innocence, non-tautological).
            sample = KnownUngatedMutation(
                "POST",
                "/api/synthetic/declared-hole",
                "operator[test]",
                "ledger:SYNTHETIC",
                "Synthetic fixture verifying _unaccounted() against _ACCOUNTED at zero debt.",
            )
            monkeypatch.setattr(
                sys.modules[__name__],
                "_ACCOUNTED",
                _ACCOUNTED | {(sample.method, sample.path)},
            )
            assert _unaccounted([(sample.method, sample.path, True)]) == []
            assert _unaccounted([("POST", "/api/synthetic/unaccounted-hole", True)]) == [
                "POST /api/synthetic/unaccounted-hole"
            ]
            return
        sample_method, sample_path = next(iter(_KNOWN_UNGATED_INDEX))
        flagged = _unaccounted([(sample_method, sample_path, True)])
        assert flagged == []

    def test_innocence_non_public_route_is_never_flagged(self) -> None:
        """A route hybrid_auth already gates (is_public=False) needs no
        entry here, regardless of registry membership — this is the guard
        against a future refactor that starts flagging EVERY mutating route
        (the over-match half of family #3)."""
        flagged = _unaccounted([("DELETE", "/api/totally-fake/protected", False)])
        assert flagged == []


def test_every_public_mutating_route_is_accounted_for(app: FastAPI) -> None:
    """GUILT (real app): a mutating route that bypasses hybrid_auth (i.e. is
    public per PUBLIC_ENDPOINTS) and is in NEITHER registry fails the build.
    This is the durable defense — a NEW mutating route added under an existing
    public prefix (or a widened PUBLIC_ENDPOINTS entry that newly covers an
    existing mutation) fails here immediately, forcing a reviewed decision:
    justified-safe, declared-hole, or narrow the prefix."""
    rows = [(m, path, find_entry(path, method=m) is not None) for m, path, _ in _iter_mutating(app)]
    unaccounted = _unaccounted(rows)
    assert not unaccounted, (
        f"{len(unaccounted)} mutating route(s) bypass HybridAuthMiddleware "
        "(reachable with ZERO credential, per PUBLIC_ENDPOINTS) and are in "
        "NEITHER INTENTIONALLY_PUBLIC_MUTATIONS (reviewed-safe) NOR "
        "KNOWN_UNGATED_PUBLIC_MUTATIONS (declared owned hole). Either the "
        "PUBLIC_ENDPOINTS prefix covering it is too broad (accidentally "
        "sweeping in this method+path), or it is a real hole — add it to the "
        "right registry with a reviewed reason / owner + PENDING-ARMS line:\n  "
        + "\n  ".join(sorted(unaccounted))
    )


def test_known_ungated_entries_are_still_live_public_and_ungated(app: FastAPI) -> None:
    """ANTI-DECAY (the 6->0 ratchet): a KNOWN_UNGATED entry is stale — and must
    be DELETED — the moment its route (a) no longer exists, (b) is no longer
    public, or (c) has gained a real auth ``Depends`` (i.e. it got fixed). This
    forbids the list from silently outliving the holes it records, so it can
    only shrink toward zero as Zero adjudicates each one."""
    live: dict[tuple[str, str], object] = {
        (m, path): route for m, path, route in _iter_mutating(app)
    }

    stale: list[str] = []
    for e in KNOWN_UNGATED_PUBLIC_MUTATIONS:
        key = (e.method, e.path)
        route = live.get(key)
        if route is None:
            stale.append(f"{e.method} {e.path} — route no longer exists (delete the entry)")
            continue
        if find_entry(e.path, method=e.method) is None:
            stale.append(
                f"{e.method} {e.path} — no longer public (prefix narrowed → delete the entry)"
            )
            continue
        if _route_has_auth_dep(route):
            stale.append(
                f"{e.method} {e.path} — now has an auth Depends (the hole was gated → delete the entry)"
            )
    assert not stale, (
        "KNOWN_UNGATED_PUBLIC_MUTATIONS entries that no longer describe a live, "
        "public, ungated route — the 6->0 ratchet says DELETE them:\n  " + "\n  ".join(stale)
    )


def test_registries_are_disjoint() -> None:
    """A route cannot be BOTH 'reviewed-safe to be public' AND 'a declared hole'
    — that contradiction would let a real hole hide behind a safe label."""
    overlap = sorted(set(_JUSTIFIED_INDEX) & set(_KNOWN_UNGATED_INDEX))
    assert not overlap, f"(method, path) in BOTH registries (resolve the contradiction): {overlap}"


def test_no_stale_justified_entries(app: FastAPI) -> None:
    """ANTI-DECAY: a justified-safe row whose route no longer exists, or is no
    longer public, is stale — delete it (mirrors route_risk_registry.py's own
    `test_no_dead_registry_entries`)."""
    live_public = {
        (m, path) for m, path, _ in _iter_mutating(app) if find_entry(path, method=m) is not None
    }
    stale = [
        f"{e.method} {e.path}"
        for e in INTENTIONALLY_PUBLIC_MUTATIONS
        if (e.method, e.path) not in live_public
    ]
    assert not stale, (
        "INTENTIONALLY_PUBLIC_MUTATIONS entries that match no LIVE public "
        "mutating route (route removed, method changed, or no longer "
        "public) — delete them:\n  " + "\n  ".join(stale)
    )


def test_justified_entries_have_real_justification() -> None:
    """ANTI-DECAY: no rubber-stamp entries (mirrors public_endpoints.py's
    own `test_every_entry_has_reason`)."""
    weak = [
        f"{e.method} {e.path}"
        for e in INTENTIONALLY_PUBLIC_MUTATIONS
        if not e.justification or len(e.justification) < 15
    ]
    assert not weak, f"Justified entries with missing/too-short justification: {weak}"


def test_known_ungated_entries_have_owner_and_pending_arms() -> None:
    """ANTI-DECAY #4 (no rubber-stamp): a declared hole with no owner or no
    PENDING-ARMS reference is theater — reject it (mirrors
    route_risk_registry.py's owner-per-entry guard)."""
    weak = [
        f"{e.method} {e.path}"
        for e in KNOWN_UNGATED_PUBLIC_MUTATIONS
        if not (e.owner and e.owner.strip())
        or not (e.pending_arms and e.pending_arms.strip())
        or len(e.note) < 15
    ]
    assert not weak, f"KNOWN_UNGATED entries missing owner / PENDING-ARMS ref / real note: {weak}"


def test_no_duplicate_entries() -> None:
    j = [(e.method, e.path) for e in INTENTIONALLY_PUBLIC_MUTATIONS]
    k = [(e.method, e.path) for e in KNOWN_UNGATED_PUBLIC_MUTATIONS]
    assert len(j) == len(set(j)), "Duplicate (method, path) rows in INTENTIONALLY_PUBLIC_MUTATIONS"
    assert len(k) == len(set(k)), "Duplicate (method, path) rows in KNOWN_UNGATED_PUBLIC_MUTATIONS"
