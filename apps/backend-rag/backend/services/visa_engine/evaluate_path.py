"""Visa Oracle v2 deterministic evaluate read-path (RECOMMEND surface).

Backing service for the public ``POST /api/visa-oracle/evaluate`` endpoint
(``app/routers/visa_oracle_evaluate.py``): canonical ``ApplicantFacts`` in,
the Kimi-spec B.2 envelope out — ``{mode, decision, sources, display}``
(``research/visa/2026-07-19-kimi-uiux-adaptation-spec.md`` §A.4.1/B.2) —
and a privacy-preserving ``visa_decisions`` audit row persisted for completed
evaluations only under an explicit retention policy (migrations
252/255/256/257/264).

Spec: ``research/visa/2026-07-23-w1-evidence-machinery-brief.md`` Item 2.

Relationship to ``shadow.py`` (STEP-6c/6d): same fail-closed pack binding,
same crypto posture, same PII boundary — different surface. ``shadow.py``
is the fire-and-forget MATCH-surface audit twin whose response is never
rendered; THIS module is the RECOMMEND-surface read-path whose response may
become the product authority in ``ENFORCE`` mode. The private
helpers are IMPORTED from ``shadow.py`` read-only — the file itself is not
touched — rather than triplicated: the pack-binding SQL and the 255
candidate/grounding/citation writers have exactly one home each
(``shadow.py``), the same single-home trade-off ``shadow.py`` itself
documented when it mirrored ``repository.py``.

Mode discipline (mirrors ``shadow.resolve_match_shadow_enabled``):

- ``VISA_ENGINE_EVALUATE_MODE`` — OFF (default) | SHADOW | ENFORCE. OFF is
  a disabled surface: the endpoint responds with the TEMPORARILY_UNAVAILABLE
  shape (``retryable=true``, HTTP 200) and persists NOTHING. SHADOW runs the
  evaluation and persists the audit row best-effort while returning
  ``mode="CURATED"``. ENFORCE returns ``mode="ENGINE"`` and fails closed if
  decision persistence cannot be proven. Both modes abstain before RulePack
  resolution unless a Zero-approved retention policy covers the evaluation
  clock; no SHADOW exemption exists for retained pseudonymous audit data.
- ``VISA_ENGINE_EVALUATE_ENVIRONMENT`` — which rule-pack environment the
  bitemporal binding resolves against. Defaults to PRODUCTION (the v2 UI's
  audience is production traffic; SHADOW audits what the engine *would*
  have said against the production pack).
- ``VISA_ENGINE_EVALUATE_ALLOW_SYNTHETIC_SOURCES`` — comma-separated
  allowlist drawn from migration 256's synthetic ``traffic_source``
  classes (``synthetic_gold``, ``synthetic_driver``). Anonymous callers may
  NEVER self-label synthetic: a request asking for a synthetic class that
  is not allowlisted here is rejected by the router (400). Default unset —
  only ``real`` is accepted. This is how the W4 gold-corpus replay driver
  labels its rows on an operator-armed deployment, without opening the
  label to the public.
- ``VISA_ENGINE_DRIVER_TOKEN`` — the shared secret backing the
  ``X-Visa-Driver-Token`` header. Arming the allowlist alone would let ANY
  anonymous caller self-label synthetic (Gemini adversarial pass
  2026-07-24, adjudicated HIGH), so a synthetic class is accepted only
  when BOTH the class is allowlisted AND the presented token matches this
  secret (constant-time compare). Unset: synthetic is always rejected
  (fail-closed). This token IS the W4 driver credential.
- ``VISA_ENGINE_EVALUATE_CANARY_TOKEN`` — the shared secret backing the
  per-request CANARY mode override (``X-Visa-Canary-Mode`` +
  ``X-Visa-Canary-Token``, wired by the router). It is the rollout lever
  the ASSEMBLY-LINE dark -> 5% -> 100% ruling requires and that this
  surface did not have: before it, the ONLY way to try ENFORCE was to flip
  the deployment-wide env, taking every live visitor from 0% to 100% in one
  gesture. Three properties are load-bearing and each has a guilt AND an
  innocence test:

  1. **Absent by default means byte-identical behaviour.** The override
     lives in a ``ContextVar`` whose default is ``None``;
     ``resolve_evaluate_mode`` falls through to the env exactly as before.
     Provisioning the secret alone changes NOTHING — a request must also
     carry the header. (Arming a lever and arming a request are different
     acts: the allowlist bullet above is the scar that taught this.)
  2. **Not reachable from a guessable public parameter.** It is a header
     bearing a shared secret compared in constant time, never a query
     param, cookie, or body field, and it fails closed on an unset env —
     the same posture as the driver credential, for the same reason.
  3. **The row says it was a canary.** A canary request is forced to
     ``traffic_source='synthetic_driver'`` server-side (the router
     overwrites whatever the caller asked for), so a decision born under
     the canary can never be counted as real production traffic.

  DECLARED LIMIT of property 3: ``visa_decisions`` has no column that
  separates a canary row from a W4 replay-driver row, and adding one is a
  migration this PR deliberately does not carry. Today the pair
  (``synthetic_driver``, ``engine_mode='ENFORCE'``) is unique to the canary
  because the deployment is globally SHADOW; the moment ENFORCE is armed
  deployment-wide, a driver row is also ENFORCE and the pair stops
  identifying anything. A dedicated column must land BEFORE global ENFORCE
  — tracked in ``.claude/skills/modus/PENDING-ARMS.md``.

PII boundary (SYMBIOSIS Law 2 / UU PDP): applicant facts are NEVER logged
and never persisted — the audit row carries only engine identifiers, reason
codes, source-record UUIDs, the derived category, and the HMAC
facts-fingerprint (the STEP-6d identity provider's output, reused as this
surface's request correlator: keyed, non-reversible, 32 bytes — the same
granularity the G-a "distinct requests" counter needs, and strictly
stronger than ``shadow.py``'s plain SHA-256 of the match token, which the
MATCH surface uses only because it never sees the facts at all).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import secrets
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from types import MappingProxyType
from typing import TypeAlias
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import asyncpg

from backend.services.pricing.pricing_service import get_pricing_service
from backend.services.visa_engine.api_models import (
    DisclosedReviewFlag,
    SourceApplicabilityStatus,
    SourceFreshnessDTO,
    SourceFreshnessStatus,
    VisaOracleEvaluateRequest,
    VisaOracleEvaluateResponse,
)
from backend.services.visa_engine.ast import UnknownFact
from backend.services.visa_engine.bundle import StaticTrustStore, verify_rule_pack
from backend.services.visa_engine.compiler import CompiledRulePack, build_compiled_pack
from backend.services.visa_engine.crypto import (
    resolve_engine_hmac_keyring,
    resolve_identity_provider,
)
from backend.services.visa_engine.decision_seal import seal_decision
from backend.services.visa_engine.documentation_catalog import documentation_for
from backend.services.visa_engine.enums import (
    DecisionState,
    EngineMode,
    EngineSurface,
    Environment,
    FactPath,
    SourceAuthorityType,
    SourceStatus,
    StayPolicyKind,
    VisaPurpose,
)
from backend.services.visa_engine.errors import (
    FactsFingerprintKeyError,
    FactsFingerprintKeyUnavailableError,
    PlaceholderIdentityNotAllowedError,
    RulePackCompilationError,
    RulePackVerificationError,
)
from backend.services.visa_engine.evaluator import evaluate_with_trace, merge_reasons_by_code
from backend.services.visa_engine.fact_registry import DEFAULT_FACT_REGISTRY
from backend.services.visa_engine.idempotency import (
    IdempotencyConflictError,
    hash_idempotency_key,
)
from backend.services.visa_engine.idempotency import (
    complete as complete_idempotency,
)
from backend.services.visa_engine.idempotency import (
    reserve as reserve_idempotency,
)
from backend.services.visa_engine.law_projection import verified_entry
from backend.services.visa_engine.models import (
    ApplicantFacts,
    Decision,
    ExtensionPolicy,
    Reason,
    SourceFreshnessPolicy,
    SourceFreshnessUntilSuperseded,
    SourceRecord,
    StayPolicy,
    VisaProductVersion,
)
from backend.services.visa_engine.pricing_adapter import (
    ExactPricingCatalog,
    UnavailablePricingCatalog,
    build_price_quote,
    resolve_candidate_pricing,
    resolve_channel_pricing_key,
    resolve_pricing_key,
    select_duration_option,
)
from backend.services.visa_engine.processing_times import estimate, typical_window
from backend.services.visa_engine.retention import (
    active_policy_available as active_retention_policy_available,
)
from backend.services.visa_engine.shadow import (
    ENGINE_VERSION,
    _build_candidate_summary,
    _build_grounding_summary,
    _collect_citations,
    _resolve_active_pack_binding,
)
from backend.services.visa_engine.shadow_evidence import (
    SYNTHETIC_TRAFFIC_SOURCES,
)
from backend.services.visa_engine.sold_durations import sold_duration_days

logger = logging.getLogger(__name__)

_WITA = ZoneInfo("Asia/Makassar")

#: A raw, JSON-safe value. Defined locally — no importable shared home in
#: this package (same convention as ``shadow.py``/``bundle.py``/
#: ``repository.py``: every module duplicates this alias rather than
#: inventing a shared one).
JsonValue: TypeAlias = None | bool | int | float | str | list["JsonValue"] | dict[str, "JsonValue"]

#: Evaluate-surface engine mode gate (OFF|SHADOW|ENFORCE; any other/missing
#: value resolves to OFF). Re-read fresh on every call — never cached at
#: import time — so a live config flip (or ``monkeypatch.setenv`` in tests)
#: takes effect immediately, matching ``shadow.resolve_match_shadow_enabled``'s
#: own contract.
EVALUATE_MODE_ENV = "VISA_ENGINE_EVALUATE_MODE"

#: Display-only Law overlay (off|on; any other/missing value is off). Re-read on
#: every call like ``EVALUATE_MODE_ENV``. On, a candidate whose code has a VERIFIED
#: Law card shows the Law's official name and stay; the signed decision is untouched.
LAW_OVERLAY_ENV = "VISA_ORACLE_LAW_OVERLAY"

#: Which rule-pack environment the evaluate read-path resolves against.
#: Defaults to PRODUCTION (mirrors ``shadow.MATCH_ENVIRONMENT_ENV``'s own
#: default and rationale).
EVALUATE_ENVIRONMENT_ENV = "VISA_ENGINE_EVALUATE_ENVIRONMENT"
_DEFAULT_EVALUATE_ENVIRONMENT = "PRODUCTION"

#: Comma-separated server-side allowlist of synthetic ``traffic_source``
#: classes this deployment accepts from callers (migration 256's CHECK
#: classes minus ``real``). Default unset: only ``real`` is accepted.
ALLOW_SYNTHETIC_SOURCES_ENV = "VISA_ENGINE_EVALUATE_ALLOW_SYNTHETIC_SOURCES"

#: The shared secret a caller must present (via the router's
#: ``X-Visa-Driver-Token`` header) to use an allowlisted synthetic class —
#: the W4 gold-corpus replay driver credential (see module docstring).
DRIVER_TOKEN_ENV = "VISA_ENGINE_DRIVER_TOKEN"

#: The shared secret backing the per-request CANARY mode override (see the
#: module docstring). Unset: the canary can never engage, for any caller.
CANARY_TOKEN_ENV = "VISA_ENGINE_EVALUATE_CANARY_TOKEN"

#: The modes a canary request may ask for. ``OFF`` is deliberately absent:
#: the canary exists to try an authority a deployment has NOT yet armed,
#: and a request that disables its own surface is indistinguishable from
#: sending no request at all.
_CANARY_SELECTABLE_MODES: frozenset[str] = frozenset(
    {EngineMode.SHADOW.value, EngineMode.ENFORCE.value}
)

#: Per-request authority override, set by the router ONLY after the canary
#: credential verifies. Default ``None`` — and that default is the whole
#: safety argument: with nothing set, ``resolve_evaluate_mode`` reads the
#: env exactly as it did before this lever existed.
#:
#: A ContextVar (rather than threading a parameter through six call sites)
#: is what makes the override TOTAL: ``resolve_evaluate_mode`` is consulted
#: independently by ``run_evaluation``, ``run_public_evaluation``,
#: ``_replay_authority_matches`` and ``resolve_response_mode``, and a lever
#: that reached only some of them would produce a request whose response
#: envelope and whose persisted row disagreed about who decided.
#:
#: Isolation: asyncio gives every request task its own context, and a task
#: spawned during the request inherits a COPY taken at creation — so the
#: override covers the evaluation it belongs to and cannot reach a
#: concurrent request. ``test_canary_override_does_not_leak_to_a_concurrent_request``
#: is the guilt test for exactly that claim.
_CANARY_MODE_OVERRIDE: ContextVar[EngineMode | None] = ContextVar(
    "visa_engine_evaluate_canary_mode", default=None
)

#: The engine surface every persisted row and every log line of this module
#: belongs to (migration 252's ``engine_surface`` CHECK admits it verbatim).
_SURFACE = EngineSurface.RECOMMEND

#: ``visa_engine.enums.VisaPurpose`` (the engine's closed purpose vocabulary,
#: carried by a KNOWN ``intent.purposes`` fact) -> ``request_category``
#: (migration 257's 10-value CHECK). This is the W1 brief Item 3 tile->enum
#: table with the tile step composed away (the v2 interview's tiles bind to
#: these purposes): TOURISM->long_tourism, EMPLOYMENT->work_employee,
#: REMOTE_WORK->work_remote, INVESTMENT->investor,
#: BUSINESS_MEETINGS->business, FAMILY->family, RETIREMENT->retirement,
#: STUDY->student. Purposes with no tile (SECOND_HOME, TRANSIT, MEDICAL,
#: OTHER) deliberately have NO entry — they derive to ``other`` (W1 brief:
#: "unmapped -> other"), never guessed into a neighboring category.
_VISA_PURPOSE_TO_REQUEST_CATEGORY: MappingProxyType[VisaPurpose, str] = MappingProxyType(
    {
        VisaPurpose.TOURISM: "long_tourism",
        VisaPurpose.EMPLOYMENT: "work_employee",
        VisaPurpose.REMOTE_WORK: "work_remote",
        VisaPurpose.INVESTMENT: "investor",
        VisaPurpose.BUSINESS_MEETINGS: "business",
        VisaPurpose.FAMILY: "family",
        VisaPurpose.RETIREMENT: "retirement",
        VisaPurpose.STUDY: "student",
    }
)


def resolve_law_overlay_enabled() -> bool:
    """True only for an explicit ``on``; unknown values fail closed to off."""

    return os.environ.get(LAW_OVERLAY_ENV, "off").strip().lower() == "on"


def resolve_evaluate_mode() -> EngineMode:
    """Resolve the public authority lever; unknown values fail closed to OFF.

    A per-request canary override (set only by the router, only after the
    canary credential verified — see ``canary_mode_override``) wins over the
    deployment env for the duration of that one request. With no override in
    context this is byte-for-byte the pre-canary behaviour.
    """

    override = _CANARY_MODE_OVERRIDE.get()
    if override is not None:
        return override
    raw = os.environ.get(EVALUATE_MODE_ENV, EngineMode.OFF.value).strip().upper()
    try:
        return EngineMode(raw)
    except ValueError:
        return EngineMode.OFF


def parse_canary_mode(raw: str | None) -> EngineMode | None:
    """The ``EngineMode`` a canary header asks for, or ``None`` if it asks
    for nothing this lever may grant.

    Closed vocabulary (``SHADOW``/``ENFORCE``, case-insensitive after
    strip). ``None``, empty, ``OFF``, and anything unrecognised all return
    ``None`` — the caller treats that as "not a valid canary request" and
    rejects, rather than silently evaluating under the deployment default.
    """

    if raw is None:
        return None
    candidate = raw.strip().upper()
    if candidate not in _CANARY_SELECTABLE_MODES:
        return None
    return EngineMode(candidate)


def verify_canary_token(presented: str | None) -> bool:
    """Constant-time check of the canary credential.

    True iff ``CANARY_TOKEN_ENV`` is provisioned (non-empty after strip)
    AND ``presented`` matches it under ``secrets.compare_digest``. Every
    other shape — unset/empty env, missing header, mismatched token, a
    non-ASCII header value — is False. Deliberately a verbatim twin of
    ``verify_driver_token``: same fail-closed posture, same
    re-read-never-cache convention, and a separate secret so holding the
    replay-driver credential does NOT confer the authority to change mode.
    """

    expected = os.environ.get(CANARY_TOKEN_ENV, "").strip()
    if not expected or not presented:
        return False
    try:
        return secrets.compare_digest(presented, expected)
    except TypeError:
        return False


@contextmanager
def canary_mode_override(mode: EngineMode) -> Iterator[None]:
    """Bind ``mode`` as this request's authority, restoring on exit.

    Restores via the ``ContextVar`` token rather than resetting to ``None``,
    so a nested use cannot silently clear an outer binding.
    """

    token = _CANARY_MODE_OVERRIDE.set(mode)
    try:
        yield
    finally:
        _CANARY_MODE_OVERRIDE.reset(token)


def resolve_evaluate_shadow_enabled() -> bool:
    """Re-read ``EVALUATE_MODE_ENV`` fresh on every call.

    True iff the resolved mode is ``SHADOW`` or ``ENFORCE``; anything else
    resolves to ``False``. Authority and persistence semantics are handled by
    :func:`run_evaluation`, which resolves the same lever once per request.
    """

    return resolve_evaluate_mode() in (EngineMode.SHADOW, EngineMode.ENFORCE)


def resolve_response_mode(mode: EngineMode | None = None) -> str:
    """Map the authority lever to the public response contract.

    SHADOW is comparison-only and therefore CURATED. ENFORCE is authoritative
    and therefore ENGINE, but only after the durable decision write succeeds;
    :func:`run_evaluation` fail-closes a failed ENFORCE write to an ENGINE-mode
    TEMPORARILY_UNAVAILABLE response.
    """

    resolved = mode or resolve_evaluate_mode()
    return "ENGINE" if resolved is EngineMode.ENFORCE else "CURATED"


def resolve_allowed_synthetic_sources() -> frozenset[str]:
    """The synthetic ``traffic_source`` classes currently allowed from
    callers, parsed fresh from ``ALLOW_SYNTHETIC_SOURCES_ENV`` on every call
    (never cached at import).

    Comma-separated; each entry is stripped and kept only if it is one of
    migration 256's two synthetic CHECK classes — anything else (including
    ``real``, which needs no allowlist, and arbitrary garbage) is ignored,
    so a malformed env var can never widen the accepted set.
    """

    raw = os.environ.get(ALLOW_SYNTHETIC_SOURCES_ENV, "")
    return frozenset(
        entry
        for entry in (part.strip() for part in raw.split(","))
        if entry in SYNTHETIC_TRAFFIC_SOURCES
    )


def _resolve_evaluate_environment() -> str:
    raw = os.environ.get(EVALUATE_ENVIRONMENT_ENV, _DEFAULT_EVALUATE_ENVIRONMENT).strip()
    return raw or _DEFAULT_EVALUATE_ENVIRONMENT


async def _retention_gate_allows_persistence(
    db_pool: asyncpg.Pool,
    *,
    environment: str,
    evaluated_at: datetime,
    request_trace: str,
) -> bool:
    """Fail durable decision processing closed without a Zero policy."""

    try:
        available = await active_retention_policy_available(
            db_pool,
            environment=environment,
            evaluated_at=evaluated_at,
        )
    except Exception as exc:
        logger.warning(
            "evaluate path: retention policy check failed: %s (trace=%s)",
            type(exc).__name__,
            request_trace,
        )
        return False
    if not available:
        logger.warning(
            "evaluate path: no Zero-approved decision retention policy "
            "for environment=%s (trace=%s)",
            environment,
            request_trace,
        )
    return available


_ReplayPackIdentity: TypeAlias = tuple[uuid.UUID, int, str, str]


async def _current_replay_pack_identity(
    db_pool: asyncpg.Pool,
    *,
    environment: str,
    moment: datetime,
) -> _ReplayPackIdentity | None:
    """Resolve and cryptographically verify the authority active *now*."""

    binding = await _resolve_active_pack_binding(
        db_pool,
        environment=environment,
        effective_at=moment,
        observed_at=moment,
    )
    if binding is None:
        return None
    verified = verify_rule_pack(
        binding.raw_envelope,
        trust_store=StaticTrustStore.from_env(),
        observed_at=moment,
    )
    payload = verified.pack.payload
    if binding.rule_pack_id != payload.rule_pack_id:
        return None
    return (
        payload.rule_pack_id,
        payload.sequence,
        payload.version,
        verified.payload_sha256.hex(),
    )


async def _replay_authority_matches(
    db_pool: asyncpg.Pool,
    *,
    response: VisaOracleEvaluateResponse,
    expected_environment: str,
    request_trace: str,
) -> tuple[bool, EngineMode]:
    """Double-check mode and active RulePack immediately before replay.

    Two snapshots make a concurrent activation flip observable. An evaluated
    replay is valid only while its signed RulePack remains the current active
    authority. A TEMP replay has no legal claim, but its response mode must
    still match the live mode.
    """

    expected_pack: _ReplayPackIdentity | None = None
    if response.decision.state is not DecisionState.TEMPORARILY_UNAVAILABLE:
        rule_pack = response.decision.rule_pack
        if rule_pack is None:  # pragma: no cover - Decision invariant
            return False, resolve_evaluate_mode()
        expected_pack = (
            rule_pack.rule_pack_id,
            rule_pack.sequence,
            rule_pack.version,
            rule_pack.payload_sha256,
        )

    previous_snapshot: tuple[EngineMode, str, _ReplayPackIdentity | None] | None = None
    for _ in range(2):
        mode = resolve_evaluate_mode()
        environment = _resolve_evaluate_environment()
        moment = datetime.now(timezone.utc)
        if mode is EngineMode.OFF:
            return False, mode
        if environment != expected_environment or response.mode.value != resolve_response_mode(
            mode
        ):
            return False, mode
        if not await _retention_gate_allows_persistence(
            db_pool,
            environment=environment,
            evaluated_at=moment,
            request_trace=request_trace,
        ):
            return False, mode
        try:
            active_pack = (
                None
                if expected_pack is None
                else await _current_replay_pack_identity(
                    db_pool,
                    environment=environment,
                    moment=moment,
                )
            )
        except Exception as exc:
            logger.warning(
                "evaluate path: replay authority check failed: %s (trace=%s)",
                type(exc).__name__,
                request_trace,
            )
            return False, mode
        snapshot = (mode, environment, active_pack)
        if expected_pack is not None and active_pack != expected_pack:
            return False, mode
        if previous_snapshot is not None and snapshot != previous_snapshot:
            return False, mode
        previous_snapshot = snapshot
    return True, previous_snapshot[0]


def _replay_rejection_response(*, mode: EngineMode, now: datetime) -> VisaOracleEvaluateResponse:
    code = (
        "EVALUATE_SURFACE_DISABLED"
        if mode is EngineMode.OFF
        else "IDEMPOTENCY_REPLAY_AUTHORITY_CHANGED"
    )
    return VisaOracleEvaluateResponse.model_validate(
        build_temp_unavailable_body(now=now, code=code, mode=mode)
    )


def verify_driver_token(presented: str | None) -> bool:
    """Constant-time check of the W4 driver credential.

    True iff ``DRIVER_TOKEN_ENV`` is provisioned (non-empty after strip)
    AND ``presented`` matches it under ``secrets.compare_digest``. Every
    other shape — unset/empty env, missing header, mismatched token, a
    non-ASCII header value — is False (fail-closed). The env is re-read on
    every call, never cached at import (same convention as the allowlist).
    """

    expected = os.environ.get(DRIVER_TOKEN_ENV, "").strip()
    if not expected or not presented:
        return False
    try:
        return secrets.compare_digest(presented, expected)
    except TypeError:
        return False


def derive_request_category(facts: ApplicantFacts, hint: str | None) -> str:
    """The ``request_category`` for this evaluation (migration 257's CHECK).

    Facts speak first; the hint is honored ONLY when facts derive
    ``other`` (Gemini adversarial pass 2026-07-24, adjudicated MEDIUM — an
    unconditional hint would let any caller relabel a mappable evaluation
    and game the G-a-vol category counts). Resolution order:

    1. Facts-derived — a KNOWN ``intent.purposes`` fact holding EXACTLY
       ONE purpose maps via ``_VISA_PURPOSE_TO_REQUEST_CATEGORY``. A
       mappable single purpose always wins over any hint.
    2. ``hint`` — the v2 interview's tile, supplied by the caller and
       ALREADY validated against the 10-value enum by the router. Honored
       only in the cases facts cannot express: UNKNOWN purposes,
       multi-purpose facts (no honest primary tile), and purposes with no
       v2 tile (SECOND_HOME/TRANSIT/MEDICAL/OTHER). This is the only path
       that can ever produce ``diaspora``: the engine's closed
       ``VisaPurpose`` vocabulary has no diaspora value (W1 brief Item 3 —
       rejecting the hint would silently miscount diaspora demand as
       ``other``, the exact outcome Fable rejected).
    3. ``other`` — the floor, never guessed.
    """

    derived = "other"
    purposes_fact = facts.facts.intent_purposes
    if purposes_fact.status == "KNOWN":
        values = purposes_fact.value
        if len(values) == 1:
            derived = _VISA_PURPOSE_TO_REQUEST_CATEGORY.get(values[0], "other")
    if derived != "other":
        return derived
    return hint if hint is not None else "other"


def build_temp_unavailable_body(
    *,
    now: datetime,
    code: str,
    mode: EngineMode | None = None,
) -> dict[str, JsonValue]:
    """The TEMPORARILY_UNAVAILABLE-shaped envelope body (HTTP 200).

    Returned — with no successful decision claimed — whenever evaluation cannot run:
    surface disabled (OFF), no active pack, pack verification/compilation
    failure, or the crypto/evaluation layer fail-closing. ``mode`` is still
    ``resolve_response_mode()`` so callers can distinguish comparison-only
    SHADOW responses from authoritative ENFORCE responses.

    ``facts_fingerprint`` is null because no evaluation happened; fabricating
    an HMAC tag over unevaluated facts would be a dishonest integrity claim.
    """

    iso_now = now.astimezone(timezone.utc).isoformat()
    return {
        "mode": resolve_response_mode(mode),
        "decision": {
            "schema_version": "1.0.0",
            "decision_id": None,
            "public_id": None,
            "state": "TEMPORARILY_UNAVAILABLE",
            "effective_at": iso_now,
            "observed_at": iso_now,
            "evaluated_at": iso_now,
            "rule_pack": None,
            "facts_fingerprint": None,
            "candidates": [],
            "missing_facts": [],
            "review_reasons": [],
            "no_path_reasons": [],
            "outage": {"code": code, "retryable": True},
            "quotes": [],
            "notices": [],
            "trace_sha256": None,
            "decision_integrity": None,
        },
        "sources": [],
        "display": {"candidates": []},
    }


def _source_applicability_status(
    *,
    source_status: SourceStatus,
    legal_from: datetime,
    legal_to: datetime | None,
    recorded_from: datetime,
    recorded_to: datetime | None,
    effective_at: datetime,
    observed_at: datetime,
) -> SourceApplicabilityStatus:
    """Classify only applicability facts in the signed bitemporal record.

    This deliberately makes no external freshness assertion. A signed
    legal/system period can establish applicability, never that the source
    was re-verified recently enough for a decision.
    """

    status_map = {
        SourceStatus.SUPERSEDED: SourceApplicabilityStatus.SUPERSEDED,
        SourceStatus.REVOKED: SourceApplicabilityStatus.REVOKED,
        SourceStatus.UNAVAILABLE: SourceApplicabilityStatus.UNAVAILABLE,
    }
    mapped = status_map.get(source_status)
    if mapped is not None:
        return mapped
    if effective_at < legal_from:
        return SourceApplicabilityStatus.NOT_YET_EFFECTIVE
    if legal_to is not None and effective_at >= legal_to:
        return SourceApplicabilityStatus.EXPIRED
    if observed_at < recorded_from or (recorded_to is not None and observed_at >= recorded_to):
        return SourceApplicabilityStatus.UNKNOWN
    return SourceApplicabilityStatus.APPLICABLE


def _evaluate_source_freshness(
    source: SourceRecord,
    *,
    evaluated_at: datetime,
) -> SourceFreshnessDTO:
    """Evaluate a signed source policy against the decision observation clock.

    The boundary is inclusive: a source is CURRENT through exactly
    ``verified_at + max_age_seconds`` and STALE after it.  Integer timedelta
    components avoid floating-point rounding and support the model's complete
    positive-integer domain without constructing an overflowing timedelta.
    """

    policy = source.freshness_policy
    max_age_seconds = policy.max_age_seconds if isinstance(policy, SourceFreshnessPolicy) else None
    if source.verified_at > evaluated_at:
        return SourceFreshnessDTO(
            status=SourceFreshnessStatus.UNKNOWN,
            reason_code="SOURCE_VERIFIED_AT_IN_FUTURE",
            evaluated_at=evaluated_at,
            verified_at=source.verified_at,
            max_age_seconds=max_age_seconds,
        )
    if isinstance(policy, SourceFreshnessUntilSuperseded):
        # Owner ruling 2026-10-12: no calendar expiry.  Applicability (status,
        # legal_period, recorded_period) is judged separately by
        # _source_applicability_status and is NOT bypassed by this branch.
        return SourceFreshnessDTO(
            status=SourceFreshnessStatus.CURRENT,
            reason_code="SOURCE_FRESHNESS_NOT_TIME_BOUNDED",
            evaluated_at=evaluated_at,
            verified_at=source.verified_at,
            max_age_seconds=None,
        )
    if policy is None:
        return SourceFreshnessDTO(
            status=SourceFreshnessStatus.UNKNOWN,
            reason_code="FRESHNESS_POLICY_NOT_DEFINED",
            evaluated_at=evaluated_at,
            verified_at=source.verified_at,
            max_age_seconds=None,
        )

    age = evaluated_at - source.verified_at
    age_whole_seconds = age.days * 86_400 + age.seconds
    within_policy = age_whole_seconds < policy.max_age_seconds or (
        age_whole_seconds == policy.max_age_seconds and age.microseconds == 0
    )
    status = SourceFreshnessStatus.CURRENT if within_policy else SourceFreshnessStatus.STALE
    return SourceFreshnessDTO(
        status=status,
        reason_code=(
            "SOURCE_FRESHNESS_CURRENT"
            if status is SourceFreshnessStatus.CURRENT
            else "SOURCE_FRESHNESS_STALE"
        ),
        evaluated_at=evaluated_at,
        verified_at=source.verified_at,
        max_age_seconds=policy.max_age_seconds,
    )


_PRIMARY_AUTHORITY_TYPES = frozenset(
    {
        SourceAuthorityType.PRIMARY_LAW,
        SourceAuthorityType.IMPLEMENTING_REGULATION,
        SourceAuthorityType.OFFICIAL_PORTAL,
        SourceAuthorityType.OFFICIAL_CIRCULAR,
    }
)

_OFFICIAL_SOURCE_HOSTS = frozenset(
    {
        "www.imigrasi.go.id",
        "evisa.imigrasi.go.id",
        "peraturan.bpk.go.id",
        "kemenimipas.go.id",
        "www.peraturan.go.id",
    }
)


def _has_official_source_url(canonical_url: str) -> bool:
    """Accept only pinned HTTPS authority hosts, without credential/port tricks."""

    try:
        parsed = urlsplit(canonical_url)
        port = parsed.port
    except ValueError:
        return False
    return (
        parsed.scheme.lower() == "https"
        and parsed.hostname is not None
        and parsed.hostname.lower() in _OFFICIAL_SOURCE_HOSTS
        and parsed.username is None
        and parsed.password is None
        and port is None
    )


def _source_is_authoritative_and_applicable(
    source: SourceRecord,
    *,
    decision: Decision,
    compiled: CompiledRulePack,
) -> bool:
    """Validate signed authority, bitemporal, and provenance-clock integrity."""

    applicability = _source_applicability_status(
        source_status=source.status,
        legal_from=source.legal_period.from_,
        legal_to=source.legal_period.to,
        recorded_from=source.recorded_period.from_,
        recorded_to=source.recorded_period.to,
        effective_at=decision.effective_at,
        observed_at=decision.observed_at,
    )
    return (
        source.status is SourceStatus.VERIFIED
        and source.authority_type in _PRIMARY_AUTHORITY_TYPES
        and _has_official_source_url(source.canonical_url)
        and applicability is SourceApplicabilityStatus.APPLICABLE
        and source.recorded_period.from_ <= source.retrieved_at
        and source.retrieved_at <= source.verified_at
        and (source.recorded_period.to is None or source.verified_at < source.recorded_period.to)
        and source.verified_at <= compiled.source_pack.protected.signed_at
    )


def _build_sources_dto(
    decision: Decision,
    compiled: CompiledRulePack,
    *,
    request_trace: str,
) -> list[dict[str, JsonValue]]:
    """Resolve the decision's ``source_refs`` against the pack's own
    ``source_records`` — the A.4.1 wire projection (one roundtrip, the
    backend already owns the pack, the UI never does UUID-join gymnastics).

    ``source_record_id`` is included alongside A.4.1's display fields: the
    UI matches ``Decision.source_refs`` UUIDs to DTOs by it, so omitting it
    would make the projection unjoinable. First-seen reference order is
    preserved (deterministic — mirrors the decision's own candidate/reason
    ordering). A reference unresolvable against the pack is a pack-integrity
    defect: it is omitted from the DTO list and counted in a warning (the
    G-c collector independently flags the same defect from the audit row).
    """

    referenced: list[uuid.UUID] = []
    seen: set[uuid.UUID] = set()

    def collect(refs: tuple[uuid.UUID, ...]) -> None:
        for ref in refs:
            if ref not in seen:
                seen.add(ref)
                referenced.append(ref)

    for candidate in decision.candidates:
        collect(candidate.source_refs)
    for reason in (*decision.review_reasons, *decision.no_path_reasons, *decision.notices):
        collect(reason.source_refs)

    index = {
        source.source_record_id: source for source in compiled.source_pack.payload.source_records
    }
    dtos: list[dict[str, JsonValue]] = []
    unresolved = 0
    for ref in referenced:
        source = index.get(ref)
        if source is None:
            unresolved += 1
            continue
        freshness = _evaluate_source_freshness(
            source,
            evaluated_at=decision.observed_at,
        )
        dtos.append(
            {
                "source_record_id": str(source.source_record_id),
                "source_key": source.source_key,
                "title": source.title,
                "publisher": source.publisher,
                "authority_type": source.authority_type.value,
                "is_primary_authority": (
                    source.authority_type in _PRIMARY_AUTHORITY_TYPES
                    and _has_official_source_url(source.canonical_url)
                ),
                "status": source.status.value,
                "document_number": source.document_number,
                "canonical_url": source.canonical_url,
                "locators": [
                    {"kind": locator.kind.value, "value": locator.value}
                    for locator in source.locators
                ],
                "legal_period_from": source.legal_period.from_.isoformat(),
                "legal_period_to": (
                    source.legal_period.to.isoformat()
                    if source.legal_period.to is not None
                    else None
                ),
                "recorded_period_from": source.recorded_period.from_.isoformat(),
                "retrieved_at": source.retrieved_at.isoformat(),
                "verified_at": source.verified_at.isoformat(),
                "applicability": {
                    "status": _source_applicability_status(
                        source_status=source.status,
                        legal_from=source.legal_period.from_,
                        legal_to=source.legal_period.to,
                        recorded_from=source.recorded_period.from_,
                        recorded_to=source.recorded_period.to,
                        effective_at=decision.effective_at,
                        observed_at=decision.observed_at,
                    ).value,
                    "effective_at": decision.effective_at.isoformat(),
                    "observed_at": decision.observed_at.isoformat(),
                },
                "freshness": freshness.model_dump(mode="json"),
            }
        )
    if unresolved:
        logger.warning(
            "evaluate path: %d referenced source(s) unresolvable in pack (trace=%s)",
            unresolved,
            request_trace,
        )
    return dtos


def _requested_stay_days(facts: ApplicantFacts) -> int | None:
    """The applicant's stated stay length, or ``None`` when it is not a known answer."""

    fact = facts.facts.intent_stay_days
    return fact.value if fact.status == "KNOWN" else None


def _requested_application_channel(facts: ApplicantFacts) -> str | None:
    """The applicant's stated application channel, or ``None`` when it is not a known answer."""

    fact = facts.facts.process_application_channel
    if fact.status != "KNOWN":
        return None
    return fact.value.value if hasattr(fact.value, "value") else str(fact.value)


def _duration_display(
    product: VisaProductVersion,
    *,
    stay_days: int | None,
    pricing_catalog: ExactPricingCatalog,
    evaluated_at: datetime,
    application_channel: str | None = None,
) -> dict[str, JsonValue]:
    """Additive duration fields; empty for a product that offers a single length."""

    selected = select_duration_option(product, stay_days)
    if selected is None or not product.duration_options:
        return {}
    options: list[JsonValue] = []
    for option in product.duration_options:
        option_pricing_key = (
            resolve_channel_pricing_key(
                option.pricing_key,
                application_channel=application_channel,
                pricing_catalog=pricing_catalog,
            )
            or option.pricing_key
        )
        resolution = resolve_pricing_key(
            option_pricing_key, pricing_catalog=pricing_catalog, evaluated_at=evaluated_at
        )
        options.append(
            {
                "days": option.days,
                "pricing_key": option_pricing_key.model_dump(mode="json"),
                "selected": option.days == selected.days,
                "status": resolution.status,
                "reason_code": resolution.reason_code,
                "amount_idr": resolution.amount,
            }
        )
    return {
        "selected_duration_days": selected.days,
        "duration_options": options,
        "extension_required": stay_days is not None
        and stay_days > product.duration_options[-1].days,
    }


def _processing_timeline(product_code: str, decision: Decision) -> dict[str, JsonValue]:
    """Bali Zero's typical window from the anchor day, or the pending UNKNOWN object."""

    window = typical_window(product_code)
    anchor = decision.evaluated_at.astimezone(_WITA).date()
    span = estimate(anchor, window) if window is not None else None
    if window is None or span is None:
        return {
            "status": "UNKNOWN",
            "reason_code": "PROCESSING_TIMELINE_NOT_VERIFIED",
            "observed_at": decision.observed_at.isoformat(),
            "anchor_date": None,
            "estimated_completion_from": None,
            "estimated_completion_to": None,
        }
    return {
        "status": "AVAILABLE",
        "reason_code": "BALI_ZERO_TYPICAL_PROCESSING_TIME",
        "observed_at": decision.observed_at.isoformat(),
        "anchor_date": anchor.isoformat(),
        "estimated_completion_from": span[0].isoformat(),
        "estimated_completion_to": span[1].isoformat(),
        "working_days_min": window[0],
        "working_days_max": window[1],
    }


def _apply_law_overlay(entry: dict[str, JsonValue], product: VisaProductVersion) -> bool:
    """Rewrite one display entry from its VERIFIED Law card; True when applied.

    Name (Indonesian, the Law's official name) and stay length come from the card; the
    extension policy only where the Law says the stay cannot be extended (an extendable
    card carries no per-extension count, so the pack's policy stays and the Law's totals
    travel in the marker). Pricing, documentation and the decision are never touched.
    """

    law = verified_entry(str(entry["product_code"]))
    if law is None:
        return False
    stay_range = law.stay_days_range()
    stay_clamp: dict[str, JsonValue] | None = None
    law_options = law.stay_option_days()
    if law_options is not None and len(law_options) > 1 and stay_range is not None:
        # Sold-options clamp: never show a stay Bali Zero has no price key for. Nothing
        # sold in common (or no price key) leaves the pack's own stay policy on display.
        sold = sold_duration_days(product)
        shown = tuple(d for d in law_options if d in sold)
        stay_clamp = {
            "law_options_days": list(law_options),
            "sold_days": sorted(sold),
            "shown_days": list(shown),
            "clamped_days": [d for d in law_options if d not in shown],
            "fallback": not shown,
        }
        stay_range = (shown[0], shown[-1]) if shown else None
    elif entry["product_code"] == "C12" and law_options is None:
        # The card's structured field stores only the upper bound. The pack
        # preserves both initial options from the card's official text.
        stay_range = None
    stay_policy = dict(entry["stay_policy"])  # type: ignore[arg-type]
    if stay_range is not None:
        stay_policy["stay"] = StayPolicy(
            kind=StayPolicyKind.FIXED_DAYS, minimum_days=stay_range[0], maximum_days=stay_range[1]
        ).model_dump(mode="json")
    if law.extendable is False:
        stay_policy["extension"] = ExtensionPolicy(
            status="VERIFIED", allowed=False, maximum_extensions=0, days_per_extension=None
        ).model_dump(mode="json")
    # Every value is built before the first write, so a failure leaves the entry untouched.
    entry["name"] = {"id": law.official_name_id, "en": product.names.en}
    entry["stay_policy"] = stay_policy
    entry["law_overlay"] = {
        "applied": True,
        "verification_status": "VERIFIED",
        "card_sha256": law.card_sha256,
        "official_name_id": law.official_name_id,
        "extendable": law.extendable,
        "max_total_days": law.max_total_days,
        "max_total_months": law.max_total_months,
        **({} if stay_clamp is None else {"stay_clamp": stay_clamp}),
    }
    return True


#: What a product's page says when its pack policy is «extendable, count and length not stated»
#: (VERIFIED, allowed, 0 times, no days). Keyed by product code AND the sentence is sourced:
#: a product of another code in that shape gets no sentence until a source is read for it.
_EXTENSION_SENTENCE_BY_CODE: dict[str, dict[str, str]] = {
    # C12 page: «Anda dapat memperpanjang izin tinggal ini beberapa kali hingga maksimal 12 bulan».
    "C12": {
        "en": "It can be extended several times, up to 12 months in all.",
        "id": "Izin tinggal ini dapat diperpanjang beberapa kali, hingga paling lama 12 bulan.",
    },
    # E30A, E30B pages: «Izin Tinggal ini dapat diperpanjang dan dapat dialihkan ...».
    "E30A": {
        "en": "This permit can be extended.",
        "id": "Izin tinggal ini dapat diperpanjang.",
    },
    "E30B": {
        "en": "This permit can be extended.",
        "id": "Izin tinggal ini dapat diperpanjang.",
    },
}


def _extension_not_stated_sentence(product: VisaProductVersion) -> dict[str, str] | None:
    policy = product.extension_policy
    if not (
        policy.status == "VERIFIED"
        and policy.allowed
        and policy.maximum_extensions == 0
        and policy.days_per_extension is None
    ):
        return None
    return _EXTENSION_SENTENCE_BY_CODE.get(product.product_code)


def _candidate_tagline(
    product: VisaProductVersion, stay_days: int | None
) -> dict[str, JsonValue] | None:
    """The tagline of a candidate: C12 initial stays, and the extension sentence a source backs."""
    extension = _extension_not_stated_sentence(product)
    if product.product_code != "C12":
        if extension is None:
            return None
        return {"en": extension["en"], "id": extension["id"]}
    short = product.stay_policy.minimum_days
    long = product.stay_policy.maximum_days
    if short is None or long is None or short >= long:
        return None
    en = f"The single-entry C12 offers initial stays of {short} or {long} days."
    id_text = (
        f"C12 berlaku untuk satu kali masuk, dengan masa tinggal awal {short} atau {long} hari."
    )
    if extension is not None and stay_days is not None and stay_days > long:
        # Over the first stay (the C12 rule bound is 360 days since the C12 page allows
        # extensions up to 12 months in all): say how the visit is made, never as one stay of
        # more than ``long`` days. This sentence replaces the one on the initial stays (it says
        # the same, and each text is capped at 256 characters).
        en = (
            f"For your {stay_days}-day visit, the first stay is at most {long} days."
            " A longer visit needs extensions, up to 12 months in all."
        )
        id_text = (
            f"Untuk kunjungan {stay_days} hari, masa tinggal awal paling lama {long} hari."
            " Kunjungan yang lebih lama memerlukan perpanjangan,"
            " hingga paling lama 12 bulan secara keseluruhan."
        )
    elif stay_days is not None and short < stay_days <= long:
        en += f" For your {stay_days}-day visit, your sponsor can request the {long}-day option without an extension."
        id_text += f" Untuk kunjungan {stay_days} hari, penjamin dapat mengajukan opsi {long} hari tanpa perpanjangan."
    elif extension is not None:
        # Not added next to the visit sentence above: that one already answers the client, and
        # the two together overrun the 256 characters a text may hold.
        en += f" {extension['en']}"
        id_text += f" {extension['id']}"
    return {
        "en": en + " Immigration decides the application.",
        "id": id_text + " Imigrasi memutuskan permohonan Anda.",
    }


def _build_display(
    decision: Decision,
    compiled: CompiledRulePack,
    *,
    request_trace: str,
    pricing_catalog: ExactPricingCatalog,
    stay_days: int | None = None,
    application_channel: str | None = None,
) -> dict[str, JsonValue]:
    """The B.2 ``display`` block — pack-backed candidate display data.

    Product names and stay/extension policy come from the signed RulePack, unless
    ``VISA_ORACLE_LAW_OVERLAY=on`` overlays them from a VERIFIED Law card
    (``_apply_law_overlay``; display-only, marked ``law_overlay`` on the entry).
    The processing timeline comes from the committed Bali Zero catalogue
    snapshot (UNKNOWN when a product has no window or the working-day walk
    leaves a decreed holiday year). Documentation comes from the committed
    source-stamped catalogue (AVAILABLE only for the products it verifies,
    explicit UNKNOWN for every other); pricing comes
    only from the exact-key PricingTool adapter and never invents an amount.
    """

    products = {
        product.product_version_id: product for product in compiled.source_pack.payload.products
    }
    entries: list[dict[str, JsonValue]] = []
    unresolved = 0
    law_overlay = resolve_law_overlay_enabled()
    overlaid = 0
    for candidate in decision.candidates:
        product = products.get(candidate.product_version_id)
        if product is None:
            unresolved += 1
            continue
        pricing = resolve_candidate_pricing(
            product,
            pricing_catalog=pricing_catalog,
            evaluated_at=decision.evaluated_at,
            stay_days=stay_days,
            application_channel=application_channel,
        )
        entries.append(
            {
                "product_code": str(candidate.product_code),
                "product_version_id": str(candidate.product_version_id),
                "rank": candidate.rank,
                "name": {"id": product.names.id, "en": product.names.en},
                "tagline": _candidate_tagline(product, stay_days),
                "stay_policy": {
                    "stay": product.stay_policy.model_dump(mode="json"),
                    "extension": product.extension_policy.model_dump(mode="json"),
                },
                "documentation": documentation_for(
                    str(candidate.product_code), decision.observed_at.isoformat()
                ),
                "processing_timeline": _processing_timeline(str(candidate.product_code), decision),
                "prohibited_activities": [str(a) for a in product.prohibited_activities],
                "availability": {
                    "legal_eligibility": "SUPPORTED",
                    "operational_availability": {
                        "status": "UNKNOWN",
                        "reason_code": "OPERATIONAL_AVAILABILITY_NOT_EVALUATED",
                        "observed_at": decision.observed_at.isoformat(),
                        "source_refs": [],
                    },
                    "bali_zero_service_availability": {
                        "status": "UNKNOWN",
                        "reason_code": "BALI_ZERO_SERVICE_AVAILABILITY_NOT_EVALUATED",
                        "observed_at": decision.observed_at.isoformat(),
                        "source_refs": [],
                    },
                },
                "pricing": pricing.as_json(),
                **_duration_display(
                    product,
                    stay_days=stay_days,
                    pricing_catalog=pricing_catalog,
                    evaluated_at=decision.evaluated_at,
                    application_channel=application_channel,
                ),
            }
        )
        if law_overlay:
            try:
                overlaid += _apply_law_overlay(entries[-1], product)
            except Exception as exc:
                # A broken Law projection must never cost the answer: the pack display stays.
                logger.warning(
                    "evaluate path: law overlay skipped: %s (trace=%s)",
                    type(exc).__name__,
                    request_trace,
                )
                law_overlay = False
    if overlaid:
        logger.info(
            "evaluate path: law_overlay=true on %d candidate(s) (trace=%s)", overlaid, request_trace
        )
    if unresolved:
        logger.warning(
            "evaluate path: %d candidate(s) with no product in pack (trace=%s)",
            unresolved,
            request_trace,
        )
    return {"candidates": entries}


def _attach_price_quotes(
    decision: Decision,
    compiled: CompiledRulePack,
    *,
    pricing_catalog: ExactPricingCatalog,
    stay_days: int | None = None,
    application_channel: str | None = None,
) -> Decision:
    """Attach exact-key PricingTool quotes before decision sealing/persistence."""

    if decision.state is not DecisionState.SUPPORTED_CANDIDATES:
        return decision
    if decision.decision_id is None:  # pragma: no cover - evaluated-state invariant
        return decision
    products = {
        product.product_version_id: product for product in compiled.source_pack.payload.products
    }
    quotes = []
    for candidate in decision.candidates:
        product = products.get(candidate.product_version_id)
        if product is None:
            continue
        resolution = resolve_candidate_pricing(
            product,
            pricing_catalog=pricing_catalog,
            evaluated_at=decision.evaluated_at,
            stay_days=stay_days,
            application_channel=application_channel,
        )
        quote = build_price_quote(
            product,
            resolution,
            decision_id=decision.decision_id,
            stay_days=stay_days,
            application_channel=application_channel,
            pricing_catalog=pricing_catalog,
        )
        if quote is not None:
            quotes.append(quote)
    payload = decision.model_dump(mode="python")
    payload["quotes"] = tuple(quotes)
    return Decision.model_validate(payload)


#: The disclosures that force a human hold (owner ruling 2026-09-13 —
#: memory `decision-oracle-human-review-only-for-criminal-matters-ceremony-
#: roles-authorized-2026-09-13`, narrowed/amended by explicit owner order
#: 2026-11-16 on NC-03 / P30 & P30b: "aggiungi BLACKLIST_ENTRY e
#: IMMIGRATION_INVESTIGATION a HOLDING_DISCLOSED_FLAGS in evaluate_path.py
#: insieme alle chiavi _REVIEW corrispondenti in REVIEW_REASON_COPY
#: (engine-adapter.ts)"): ``CRIMINAL_RECORD`` plus active statutory entry ban
#: ``BLACKLIST_ENTRY`` (Penangkalan / cekal, UU 6/2011 Pasal 13(1)(a), 102)
#: and active pro-justitia immigration investigation
#: ``IMMIGRATION_INVESTIGATION`` (Penyidikan Keimigrasian / tindakan
#: administratif, UU 6/2011 Pasal 75, Bab X Pasal 104–112). This is the floor
#: value ``_resolve_holding_flags`` falls back to when
#: ``VISA_ORACLE_HOLDING_FLAGS`` is unset — see that function for the
#: fleet-wide kill switch that can widen this set without a redeploy.
#:
#: ``ACTIVITY_BOUNDARY`` LEFT this set in Slice A3'-B (PLAN
#: VISA-ORACLE-DW-20260919): it is the flag `fact-mapper.ts` raises for what
#: the signed pack CANNOT decide — the seven undecidable `other_purpose`
#: values (OD-2) and `diaspora_connection = dual` (OD-3) — and PLAN's own
#: OD-2/OD-3 defaults name a dead end, not a condition, for exactly this
#: reason. Slice A3 sub-classified the raise in `fact-mapper.ts` into named
#: dead ends, so this adapter can now tell "undecidable by design" apart
#: from "decided but disclosed" and no longer needs to hold the whole flag —
#: see ``DEAD_END_DISCLOSED_FLAGS`` below for where it lives now. The
#: fleet-wide kill switch can still widen the hold to include it explicitly
#: (``_resolve_holding_flags``).
HOLDING_DISCLOSED_FLAGS: frozenset[DisclosedReviewFlag] = frozenset(
    {
        DisclosedReviewFlag.CRIMINAL_RECORD,
        DisclosedReviewFlag.BLACKLIST_ENTRY,
        DisclosedReviewFlag.IMMIGRATION_INVESTIGATION,
    }
)

#: Env override for ``HOLDING_DISCLOSED_FLAGS`` — a comma-separated list of
#: ``DisclosedReviewFlag`` names, read fresh on every evaluation (never
#: memoised at import time) so ``fly secrets set`` takes effect on the next
#: request, no redeploy needed. See ``_resolve_holding_flags``.
_HOLDING_FLAGS_ENV_VAR = "VISA_ORACLE_HOLDING_FLAGS"

_ALL_DISCLOSED_REVIEW_FLAGS: frozenset[DisclosedReviewFlag] = frozenset(DisclosedReviewFlag)

#: Cap on the raw ``VISA_ORACLE_HOLDING_FLAGS`` value's length, checked
#: BEFORE any parsing (gate vo-gate-a1, OBS-2 HIGH). The longest legal value
#: — all eleven flag names, comma-joined, no padding — is 341 characters
#: (``CONFLICTING_IMMIGRATION_STATUS`` is the longest single name at 31);
#: 512 leaves headroom for padding/quoting without letting an oversized or
#: flood-style operator typo (thousands of unknown names) reach the parser.
_HOLDING_FLAGS_ENV_MAX_LEN = 512


def _resolve_holding_flags() -> frozenset[DisclosedReviewFlag]:
    """Resolve the set of disclosures that still force a human hold.

    Fail-CLOSED kill switch (gate vo-gate-a1, OBS-2 HIGH — cured): every
    malformed shape holds ALL eleven flags, never a silent subset or a
    silent no-op:

    - unset or blank -> the shipped default, ``HOLDING_DISCLOSED_FLAGS``.
    - oversized (over ``_HOLDING_FLAGS_ENV_MAX_LEN`` chars, checked before
      the value is even split) -> all eleven.
    - an empty entry from a stray/trailing/doubled comma -> all eleven.
    - every comma-separated token is ``.strip().upper()``-normalised before
      matching, so ``health_concern``/``Health_Concern`` DO resolve (that
      flag holds) — but a value with a separator other than a comma
      (``;``, whitespace), quotes, ``*``, ``ALL``, JSON-ish brackets, or any
      other shape that normalises to zero recognised tokens -> all eleven.
    - one or more tokens recognised alongside one or more NOT recognised
      -> all eleven (an operator typo must never silently become a partial
      kill switch — this is intentionally stricter than "keep what parsed").
    - every token recognised -> exactly that set.

    ``HOLDING_DISCLOSED_FLAGS`` (``CRIMINAL_RECORD``, ``BLACKLIST_ENTRY``
    and ``IMMIGRATION_INVESTIGATION``) is unioned into every return path
    below — no env value, malformed or not, can ever release those three
    floor disclosures. ``ACTIVITY_BOUNDARY`` is no
    longer in that floor (Slice A3'-B): by default it resolves to a named
    dead end, not a hold (see ``DEAD_END_DISCLOSED_FLAGS``), but the kill
    switch can still widen the hold to include it explicitly, and every
    fail-closed shape above holds it along with every other flag. The raw
    env value is never logged (only a count), even though it is
    operator-controlled and not applicant data, to keep this adapter's
    "nothing sensitive in a log line" posture uniform — at most one WARNING
    per evaluation.
    """

    raw = os.environ.get(_HOLDING_FLAGS_ENV_VAR)
    if raw is None or raw.strip() == "":
        return HOLDING_DISCLOSED_FLAGS

    fail_closed = _ALL_DISCLOSED_REVIEW_FLAGS | HOLDING_DISCLOSED_FLAGS

    if len(raw) > _HOLDING_FLAGS_ENV_MAX_LEN:
        logger.warning(
            "%s exceeds %d characters; failing closed to every disclosure flag",
            _HOLDING_FLAGS_ENV_VAR,
            _HOLDING_FLAGS_ENV_MAX_LEN,
        )
        return fail_closed

    tokens = [token.strip().upper() for token in raw.split(",")]
    if any(token == "" for token in tokens):
        logger.warning(
            "%s is malformed (empty entry in the comma-separated list); "
            "failing closed to every disclosure flag",
            _HOLDING_FLAGS_ENV_VAR,
        )
        return fail_closed

    known_values = {flag.value for flag in DisclosedReviewFlag}
    unknown = [token for token in tokens if token not in known_values]
    recognized = frozenset(DisclosedReviewFlag(token) for token in tokens if token in known_values)

    if not recognized:
        logger.warning(
            "%s names zero recognized flags (%d token(s) given); failing "
            "closed to every disclosure flag",
            _HOLDING_FLAGS_ENV_VAR,
            len(tokens),
        )
        return fail_closed

    if unknown:
        logger.warning(
            "%s names %d unrecognized flag(s) alongside %d recognized "
            "one(s); failing closed to every disclosure flag rather than a "
            "silent partial",
            _HOLDING_FLAGS_ENV_VAR,
            len(unknown),
            len(recognized),
        )
        return fail_closed

    return recognized | HOLDING_DISCLOSED_FLAGS


_DISCLOSED_REVIEW_REASON_CODES: MappingProxyType[DisclosedReviewFlag, str] = MappingProxyType(
    {
        DisclosedReviewFlag.CRIMINAL_RECORD: "DISCLOSED_CRIMINAL_RECORD_REVIEW",
        DisclosedReviewFlag.HEALTH_CONCERN: "DISCLOSED_HEALTH_CONCERN_REVIEW",
        DisclosedReviewFlag.PRIOR_VISA_REFUSAL: "DISCLOSED_PRIOR_VISA_REFUSAL_REVIEW",
        DisclosedReviewFlag.NOT_CERTAIN: "DISCLOSED_UNCERTAINTY_REVIEW",
        DisclosedReviewFlag.PEP_OR_SANCTIONS: "DISCLOSED_PEP_OR_SANCTIONS_REVIEW",
        DisclosedReviewFlag.SOURCE_OF_FUNDS_UNCLEAR: "DISCLOSED_SOURCE_OF_FUNDS_REVIEW",
        DisclosedReviewFlag.DIPLOMATIC_PASSPORT: "DISCLOSED_DIPLOMATIC_PASSPORT_REVIEW",
        DisclosedReviewFlag.AMBIGUOUS_SPONSOR: "DISCLOSED_AMBIGUOUS_SPONSOR_REVIEW",
        DisclosedReviewFlag.ACTIVITY_BOUNDARY: "DISCLOSED_ACTIVITY_BOUNDARY_REVIEW",
        DisclosedReviewFlag.MULTI_PURPOSE_TRIP: "DISCLOSED_MULTI_PURPOSE_TRIP_REVIEW",
        DisclosedReviewFlag.CONFLICTING_IMMIGRATION_STATUS: (
            "CONFLICTING_IMMIGRATION_STATUS_REVIEW"
        ),
        DisclosedReviewFlag.PAST_OVERSTAY: "DISCLOSED_PAST_OVERSTAY_REVIEW",
        DisclosedReviewFlag.BLACKLIST_ENTRY: "DISCLOSED_BLACKLIST_ENTRY_REVIEW",
        DisclosedReviewFlag.IMMIGRATION_INVESTIGATION: "DISCLOSED_IMMIGRATION_INVESTIGATION_REVIEW",
    }
)

#: The ten disclosures that become a named ``notices`` condition on the
#: pack's own kept candidate instead of a hold (owner ruling 2026-09-13,
#: OD-5 of `VISA-ORACLE-DW-20260919/PLAN.md`; ``CRIMINAL_RECORD``,
#: ``BLACKLIST_ENTRY`` and ``IMMIGRATION_INVESTIGATION`` are absent — they
#: only hold, never condition, while in ``HOLDING_DISCLOSED_FLAGS``).
#: Every code matches ``ReasonCode``'s open pattern (``models.py:95``), so
#: this needs no schema bump and no pack re-sign. ``ACTIVITY_BOUNDARY`` is
#: also absent, for a different reason since Slice A3'-B: it neither holds
#: nor conditions — it names a dead end (``DEAD_END_DISCLOSED_FLAGS`` below).
_DISCLOSED_CONDITION_REASON_CODES: MappingProxyType[DisclosedReviewFlag, str] = MappingProxyType(
    {
        DisclosedReviewFlag.HEALTH_CONCERN: "DISCLOSED_HEALTH_CONCERN_CONDITION",
        DisclosedReviewFlag.PRIOR_VISA_REFUSAL: "DISCLOSED_PRIOR_VISA_REFUSAL_CONDITION",
        DisclosedReviewFlag.NOT_CERTAIN: "DISCLOSED_UNCERTAINTY_CONDITION",
        DisclosedReviewFlag.PEP_OR_SANCTIONS: "DISCLOSED_PEP_OR_SANCTIONS_CONDITION",
        DisclosedReviewFlag.SOURCE_OF_FUNDS_UNCLEAR: "DISCLOSED_SOURCE_OF_FUNDS_CONDITION",
        DisclosedReviewFlag.DIPLOMATIC_PASSPORT: "DISCLOSED_DIPLOMATIC_PASSPORT_CONDITION",
        DisclosedReviewFlag.AMBIGUOUS_SPONSOR: "DISCLOSED_AMBIGUOUS_SPONSOR_CONDITION",
        DisclosedReviewFlag.MULTI_PURPOSE_TRIP: "DISCLOSED_MULTI_PURPOSE_TRIP_CONDITION",
        DisclosedReviewFlag.CONFLICTING_IMMIGRATION_STATUS: (
            "CONFLICTING_IMMIGRATION_STATUS_CONDITION"
        ),
        DisclosedReviewFlag.PAST_OVERSTAY: "DISCLOSED_PAST_OVERSTAY_CONDITION",
    }
)

#: The one disclosure that names a dead end instead of either a hold or a
#: condition (Slice A3'-B, PLAN VISA-ORACLE-DW-20260919): unlike
#: ``HOLDING_DISCLOSED_FLAGS`` (still forces ``HUMAN_REVIEW_REQUIRED``) or
#: ``_DISCLOSED_CONDITION_REASON_CODES`` above (adds a notice to the pack's
#: own kept candidate), ``ACTIVITY_BOUNDARY`` is the flag `fact-mapper.ts`
#: raises for what the signed pack CANNOT decide at all — it has no
#: eligibility answer to abstain from, so on a base the pack otherwise
#: supported it names a dead end instead of borrowing that base's candidate.
DEAD_END_DISCLOSED_FLAGS: frozenset[DisclosedReviewFlag] = frozenset(
    {DisclosedReviewFlag.ACTIVITY_BOUNDARY}
)

#: The dead-end reason code for each ``DEAD_END_DISCLOSED_FLAGS`` member —
#: the mirror of ``_DISCLOSED_REVIEW_REASON_CODES``/
#: ``_DISCLOSED_CONDITION_REASON_CODES`` for this third outcome. Every code
#: matches ``SOURCELESS_NO_PATH_CODES`` on the mouth side
#: (``engine-adapter.ts``), so a sourceless no-path reason renders without a
#: citation.
_DISCLOSED_NO_PATH_REASON_CODES: MappingProxyType[DisclosedReviewFlag, str] = MappingProxyType(
    {
        DisclosedReviewFlag.ACTIVITY_BOUNDARY: "DISCLOSED_ACTIVITY_BOUNDARY_NO_PATH",
    }
)

#: Declaration order of ``DisclosedReviewFlag`` — the canonical sort key
#: for ``notices`` (gate vo-gate-a1, OBS-5 LOW): two requests differing only
#: in ``disclosed_review_flags`` order must yield an identical ``notices``
#: tuple, since they share the same ``decision_id``/``public_id`` on the
#: released path (neither is re-seeded there).
_DISCLOSED_FLAG_DECLARATION_ORDER: MappingProxyType[DisclosedReviewFlag, int] = MappingProxyType(
    {flag: index for index, flag in enumerate(DisclosedReviewFlag)}
)


#: The minor-privacy hold's review code, lifted out of
#: `_apply_minor_privacy_hold`'s body (PLAN VISA-ORACLE-DW-20260919 slice A0)
#: so `review_hold_inventory.py` can import the code the adapter actually
#: emits instead of duplicating the string literal — the inventory would
#: otherwise drift the moment this string changed here and not there.
MINOR_GUARDIAN_PRIVACY_REVIEW_CODE = "MINOR_GUARDIAN_PRIVACY_REVIEW"


def _apply_minor_privacy_hold(decision: Decision, facts: ApplicantFacts) -> Decision:
    """Apply Privacy Policy V1's non-eligibility guardian safety boundary.

    The public evaluation contract now carries one guardian-consent
    assertion (``person.guardian_consent``, Slice A7-B) but still no
    guardian-identity fact, so a known minor who declares no guardian can
    never prove that an automated supported outcome is safe. This
    deterministic adapter may only abstain: it cannot create, retain or
    reorder a candidate. Empty citations are intentional because this is a
    product/privacy workflow control, not a claim of legal visa ineligibility.
    """

    if decision.state is DecisionState.TEMPORARILY_UNAVAILABLE:
        return decision
    snapshot = DEFAULT_FACT_REGISTRY.derive(facts, effective_at=decision.effective_at)
    minor_fact = snapshot.values[FactPath.DERIVED_IS_MINOR]
    if isinstance(minor_fact, UnknownFact):
        if decision.state is DecisionState.HUMAN_REVIEW_REQUIRED:
            return decision
        missing = tuple(
            sorted(
                {*decision.missing_facts, FactPath.PERSON_BIRTH_DATE},
                key=lambda path: path.value,
            )
        )
        payload = decision.model_dump(mode="python")
        payload.update(
            {
                "state": "NEEDS_INPUT",
                "candidates": (),
                "missing_facts": missing,
                "review_reasons": (),
                "no_path_reasons": (),
                "outage": None,
                "quotes": (),
                "decision_integrity": None,
            }
        )
        return Decision.model_validate(payload)
    if minor_fact.value is not True:
        return decision

    guardian_fact = snapshot.values[FactPath.PERSON_GUARDIAN_CONSENT]
    if isinstance(guardian_fact, UnknownFact):
        if decision.state is DecisionState.HUMAN_REVIEW_REQUIRED:
            return decision
        missing = tuple(
            sorted(
                {*decision.missing_facts, FactPath.PERSON_GUARDIAN_CONSENT},
                key=lambda path: path.value,
            )
        )
        payload = decision.model_dump(mode="python")
        payload.update(
            {
                "state": "NEEDS_INPUT",
                "candidates": (),
                "missing_facts": missing,
                "review_reasons": (),
                "no_path_reasons": (),
                "outage": None,
                "quotes": (),
                "decision_integrity": None,
            }
        )
        return Decision.model_validate(payload)
    if guardian_fact.value is True:
        return decision
    if decision.state is DecisionState.HUMAN_REVIEW_REQUIRED:
        return decision

    reason = Reason(
        code=MINOR_GUARDIAN_PRIVACY_REVIEW_CODE,
        rule_ids=("system.privacy.minor-guardian-review",),
        source_refs=(),
    )
    payload = decision.model_dump(mode="python")
    payload.update(
        {
            "state": "HUMAN_REVIEW_REQUIRED",
            "candidates": (),
            "missing_facts": (),
            "review_reasons": (reason,),
            "no_path_reasons": (),
            "outage": None,
            "quotes": (),
            "decision_integrity": None,
        }
    )
    return Decision.model_validate(payload)


def _apply_decisive_source_authority_hold(
    decision: Decision,
    compiled: CompiledRulePack,
) -> Decision:
    """Abstain unless every decisive citation is authoritative at both clocks.

    This runs after deterministic evaluation but before sealing/persistence.
    It is deliberately independent of ``Rule.safety_critical``: no supported
    candidate or definitive no-path result may rely on a secondary, revoked,
    superseded, unavailable, legally inapplicable, system-time-inapplicable,
    or non-current source.
    """

    if decision.state not in (
        DecisionState.SUPPORTED_CANDIDATES,
        DecisionState.NO_SUPPORTED_PATH,
    ):
        return decision

    rule_ids: set[str] = set()
    decisive_refs: set[uuid.UUID] = set()
    if decision.state is DecisionState.SUPPORTED_CANDIDATES:
        for candidate in decision.candidates:
            rule_ids.update(candidate.support_rule_ids)
            decisive_refs.update(candidate.source_refs)
    else:
        for reason in decision.no_path_reasons:
            rule_ids.update(reason.rule_ids)
            decisive_refs.update(reason.source_refs)

    source_index = {
        source.source_record_id: source for source in compiled.source_pack.payload.source_records
    }
    invalid_refs: set[uuid.UUID] = set()
    freshness_stale_refs: set[uuid.UUID] = set()
    freshness_unknown_refs: set[uuid.UUID] = set()
    for source_ref in decisive_refs:
        source = source_index.get(source_ref)
        if source is None:
            invalid_refs.add(source_ref)
            continue
        if not _source_is_authoritative_and_applicable(
            source,
            decision=decision,
            compiled=compiled,
        ):
            invalid_refs.add(source_ref)
            continue

        freshness = _evaluate_source_freshness(
            source,
            evaluated_at=decision.observed_at,
        )
        if freshness.status is SourceFreshnessStatus.STALE:
            freshness_stale_refs.add(source_ref)
        elif freshness.status is not SourceFreshnessStatus.CURRENT:
            freshness_unknown_refs.add(source_ref)

    reasons: list[Reason] = []
    stable_rule_ids = tuple(sorted(rule_ids)) or ("system.decisive-source-gate",)
    if not decisive_refs or invalid_refs:
        reasons.append(
            Reason(
                code="DECISIVE_PRIMARY_SOURCE_NOT_APPLICABLE",
                rule_ids=stable_rule_ids,
                source_refs=tuple(sorted(invalid_refs, key=str)),
            )
        )
    if freshness_unknown_refs:
        reasons.append(
            Reason(
                code="DECISIVE_SOURCE_FRESHNESS_UNKNOWN",
                rule_ids=stable_rule_ids,
                source_refs=tuple(sorted(freshness_unknown_refs, key=str)),
            )
        )
    if freshness_stale_refs:
        reasons.append(
            Reason(
                code="DECISIVE_SOURCE_STALE",
                rule_ids=stable_rule_ids,
                source_refs=tuple(sorted(freshness_stale_refs, key=str)),
            )
        )
    if not reasons:
        return decision

    payload = decision.model_dump(mode="python")
    payload.update(
        {
            "state": "HUMAN_REVIEW_REQUIRED",
            "candidates": (),
            "missing_facts": (),
            "review_reasons": tuple(reasons),
            "no_path_reasons": (),
            "outage": None,
            "quotes": (),
            "trace_sha256": decision.trace_sha256,
            "decision_integrity": None,
        }
    )
    return Decision.model_validate(payload)


def _apply_safety_critical_source_hold(
    decision: Decision,
    compiled: CompiledRulePack,
) -> Decision:
    """Abstain unless every active safety-critical source is CURRENT.

    The hold is global for an otherwise conclusive decision. This also covers
    authoritative-list omissions that the rule condition itself cannot detect
    (for example, a country missing from a stale list).
    """

    # Freshness cannot outrank an infrastructure outage, cannot consume facts
    # that the evaluator still needs, and must not replace a more specific
    # review already raised by the signed rules. It is an abstention adapter
    # only for otherwise conclusive legal outcomes.
    if decision.state not in (
        DecisionState.SUPPORTED_CANDIDATES,
        DecisionState.NO_SUPPORTED_PATH,
    ):
        return decision

    rule_ids: list[str] = []
    source_refs: set[uuid.UUID] = set()
    for rule in compiled.active_rules(effective_at=decision.effective_at):
        if not rule.source_rule.safety_critical:
            continue
        rule_ids.append(rule.rule_id)
        source_refs.update(rule.source_rule.source_refs)
    if not source_refs:
        return decision

    source_index = {
        source.source_record_id: source for source in compiled.source_pack.payload.source_records
    }
    invalid_refs: set[uuid.UUID] = set()
    stale_refs: set[uuid.UUID] = set()
    unknown_refs: set[uuid.UUID] = set()
    for source_ref in source_refs:
        source = source_index.get(source_ref)
        if source is None:
            invalid_refs.add(source_ref)
            continue
        if not _source_is_authoritative_and_applicable(
            source,
            decision=decision,
            compiled=compiled,
        ):
            invalid_refs.add(source_ref)
            continue
        freshness = _evaluate_source_freshness(
            source,
            evaluated_at=decision.observed_at,
        )
        if freshness.status is SourceFreshnessStatus.STALE:
            stale_refs.add(source_ref)
        elif freshness.status is not SourceFreshnessStatus.CURRENT:
            unknown_refs.add(source_ref)
    if not invalid_refs and not stale_refs and not unknown_refs:
        return decision

    stable_rule_ids = tuple(sorted(set(rule_ids)))
    reasons: list[Reason] = []
    if invalid_refs:
        reasons.append(
            Reason(
                code="SAFETY_CRITICAL_PRIMARY_SOURCE_NOT_APPLICABLE",
                rule_ids=stable_rule_ids,
                source_refs=tuple(sorted(invalid_refs, key=str)),
            )
        )
    if unknown_refs:
        reasons.append(
            Reason(
                code="SAFETY_CRITICAL_SOURCE_FRESHNESS_UNKNOWN",
                rule_ids=stable_rule_ids,
                source_refs=tuple(sorted(unknown_refs, key=str)),
            )
        )
    if stale_refs:
        reasons.append(
            Reason(
                code="SAFETY_CRITICAL_SOURCE_STALE",
                rule_ids=stable_rule_ids,
                source_refs=tuple(sorted(stale_refs, key=str)),
            )
        )
    payload = decision.model_dump(mode="python")
    payload.update(
        {
            "state": "HUMAN_REVIEW_REQUIRED",
            "candidates": (),
            "missing_facts": (),
            "review_reasons": tuple(reasons),
            "no_path_reasons": (),
            "outage": None,
            "quotes": (),
            "trace_sha256": decision.trace_sha256,
            "decision_integrity": None,
        }
    )
    return Decision.model_validate(payload)


_ELIGIBILITY_CAPABILITY_GUARD_CODE = "ELIGIBILITY_CHECKS_UNAVAILABLE"
_REVIEWED_ELIGIBILITY_RULES: MappingProxyType[str, frozenset[str]] = MappingProxyType(
    {
        "E33G": frozenset({"hf.e33g.no-foreign-employment-agreement"}),
        "E31E": frozenset(
            {
                "hf.e31e.golden-sponsor",
                "hf.e31e.family-reunification-sponsor",
                "hf.e31e.unconfirmed-family-support",
            }
        ),
        "E31H": frozenset(
            {
                "hf.e31h.golden-sponsor",
                "hf.e31h.family-reunification-sponsor",
                "hf.e31h.unconfirmed-family-support",
            }
        ),
    }
)


def _apply_eligibility_capability_guard(
    decision: Decision,
    compiled: CompiledRulePack,
) -> Decision:
    """Abstain if a production successor no longer carries reviewed checks.

    This is a capability check over the *active compiled pack*, not a second
    Python implementation of visa law.  It deliberately covers a successor
    that drops rollback metadata as well as an explicit rollback.  Historical
    replays remain reproducible because the boundary is production sequence
    35, where these reviewed controls became required.
    """

    if (
        decision.state is not DecisionState.SUPPORTED_CANDIDATES
        or compiled.environment is not Environment.PRODUCTION
        or compiled.sequence < 35
        # A later pack is not the active production policy in a historical
        # replay before it was created; its own bitemporal rules answer there.
        or decision.effective_at < compiled.source_pack.payload.created_at
    ):
        return decision

    products = {product.product_version_id: product for product in compiled.products}
    unavailable: set[str] = set()
    for candidate in decision.candidates:
        required = _REVIEWED_ELIGIBILITY_RULES.get(candidate.product_code)
        if required is None:
            continue
        product = products.get(candidate.product_version_id)
        active_rule_ids = (
            set()
            if product is None
            else {
                rule.rule_id
                for rule in compiled.rules_for(product, effective_at=decision.effective_at)
            }
        )
        if not required <= active_rule_ids:
            unavailable.add(candidate.product_code)

    retained = tuple(
        candidate.model_copy(update={"rank": index})
        for index, candidate in enumerate(
            (
                candidate
                for candidate in decision.candidates
                if candidate.product_code not in unavailable
            ),
            start=1,
        )
    )
    if len(retained) == len(decision.candidates):
        return decision

    payload = decision.model_dump(mode="python")
    notices = tuple(
        reason
        for reason in decision.notices
        if reason.code
        not in {
            "FAMILY_STAY_SPONSOR_STATUS_UNCONFIRMED",
            "FAMILY_SPONSOR_PERMIT_BASIS_CONFLICT",
        }
    )
    reason = Reason(
        code=_ELIGIBILITY_CAPABILITY_GUARD_CODE,
        rule_ids=("system.eligibility-capability-guard",),
        source_refs=(),
    )
    if retained:
        retained_ids = {candidate.product_version_id for candidate in retained}
        payload.update(
            {
                "candidates": retained,
                "quotes": tuple(
                    quote for quote in decision.quotes if quote.product_version_id in retained_ids
                ),
                "notices": (*notices, reason),
                "decision_integrity": None,
            }
        )
        return Decision.model_validate(payload)

    payload.update(
        {
            "state": "HUMAN_REVIEW_REQUIRED",
            "candidates": (),
            "missing_facts": (),
            "review_reasons": (reason,),
            "no_path_reasons": (),
            "notices": notices,
            "outage": None,
            "quotes": (),
            "decision_integrity": None,
        }
    )
    return Decision.model_validate(payload)


def _apply_disclosed_review_flags(
    decision: Decision,
    flags: tuple[DisclosedReviewFlag, ...],
) -> Decision:
    """Split disclosures into a hold, a named dead end, and named conditions.

    Monotone abstention adapter for review disclosures outside the pack:
    it cannot create or retain candidates for a flag that holds or dead-ends,
    and a conditioning flag may only ADD a notice — it can never create,
    reorder or remove a candidate, and never lowers the state. Empty
    ``source_refs`` is intentional throughout: these codes describe an
    applicant disclosure, not a legal eligibility claim, so they must not
    borrow a regulatory citation that the signed RulePack did not declare.

    Only the flags in ``_resolve_holding_flags()`` (``HOLDING_DISCLOSED_FLAGS``
    — ``CRIMINAL_RECORD``, ``BLACKLIST_ENTRY`` and
    ``IMMIGRATION_INVESTIGATION`` — always, plus whatever
    ``VISA_ORACLE_HOLDING_FLAGS`` restores) rewrite the decision to a hold on
    their own — this ALWAYS takes priority over the dead-end branch below, on
    any pack state, per the 2026-09-13 ruling as amended by the 2026-11-16
    owner order on NC-03 (see ``HOLDING_DISCLOSED_FLAGS`` above). A flag in
    ``DEAD_END_DISCLOSED_FLAGS`` (``ACTIVITY_BOUNDARY`` by default — Slice
    A3'-B) that is disclosed ALONGSIDE a holding flag, or that reaches a
    pack already at ``HUMAN_REVIEW_REQUIRED``, joins that same hold instead
    of dead-ending: there is no dead end to name once the outcome is
    already a human review, so the dead-end flag is named by its own
    ``_REVIEW`` code and folded into the hold's seed — byte-identical to
    when ``ACTIVITY_BOUNDARY`` is itself held via ``VISA_ORACLE_HOLDING_FLAGS``
    (gate-a3p-b rework HIGH-1; see ``test_activity_boundary_oracle_innocence``,
    B3).

    A dead-end flag that is NOT held and does NOT reach an
    already-``HUMAN_REVIEW_REQUIRED`` pack names a dead end instead: on a
    pack base that reached ``SUPPORTED_CANDIDATES`` or ``NEEDS_INPUT``, it
    rewrites the decision to ``NO_SUPPORTED_PATH`` with only the dead-end
    reason(s) — there is no pack verdict to abstain from. On a pack base
    already at ``NO_SUPPORTED_PATH``, the dead-end reason(s) are appended
    after the pack's own. On every other pack state (``TEMPORARILY_
    UNAVAILABLE``) — or when no dead-end flag is present — the pack's own
    decision is kept verbatim, today's path.

    Every other disclosed flag becomes a named ``notices`` condition on the
    decision the pack already reached, per the 2026-09-13 ruling. Holding,
    dead-end and conditioning flags are all sorted into ``DisclosedReviewFlag``'s
    own declaration order before their seeds and reasons are built (gate
    vo-gate-a1 OBS-5 LOW + PR #359 gate F4), so two requests naming the same
    flags in a different order produce byte-identical output.
    """

    if not flags:
        return decision
    if decision.decision_id is None or decision.public_id is None:
        return decision

    holding_flags = _resolve_holding_flags()
    _raw_holding = tuple(
        sorted(
            (flag for flag in flags if flag in holding_flags),
            key=lambda flag: _DISCLOSED_FLAG_DECLARATION_ORDER[flag],
        )
    )
    # A dead-end flag (``ACTIVITY_BOUNDARY`` by default) only actually
    # dead-ends when it would otherwise be the thing deciding the outcome.
    # The moment a real holding flag is ALSO disclosed, or the pack is
    # ALREADY at ``HUMAN_REVIEW_REQUIRED``, the request is going to a human
    # review regardless of the dead-end flag — before Slice A3'-B moved
    # ``ACTIVITY_BOUNDARY`` out of ``HOLDING_DISCLOSED_FLAGS``, it rode
    # along in ``holding`` in exactly these two situations (gate-a3p-b
    # rework HIGH-1), and this branch reproduces that byte-for-byte: the
    # dead-end flag(s) join ``holding`` — named by their ``_REVIEW`` code,
    # not their no-path code — instead of being dropped or overridden.
    if _raw_holding or decision.state is DecisionState.HUMAN_REVIEW_REQUIRED:
        holding = tuple(
            sorted(
                (
                    flag
                    for flag in flags
                    if flag in holding_flags or flag in DEAD_END_DISCLOSED_FLAGS
                ),
                key=lambda flag: _DISCLOSED_FLAG_DECLARATION_ORDER[flag],
            )
        )
    else:
        holding = _raw_holding
    dead_end = tuple(
        sorted(
            (
                flag
                for flag in flags
                if flag in DEAD_END_DISCLOSED_FLAGS and flag not in holding_flags
            ),
            key=lambda flag: _DISCLOSED_FLAG_DECLARATION_ORDER[flag],
        )
    )
    conditioning = tuple(
        sorted(
            (
                flag
                for flag in flags
                if flag not in holding_flags and flag not in DEAD_END_DISCLOSED_FLAGS
            ),
            key=lambda flag: _DISCLOSED_FLAG_DECLARATION_ORDER[flag],
        )
    )

    condition_notices = tuple(
        Reason(
            code=_DISCLOSED_CONDITION_REASON_CODES[flag],
            rule_ids=(f"system.disclosed-condition.{flag.value.lower().replace('_', '-')}",),
            source_refs=(),
        )
        for flag in conditioning
    )

    if not holding:
        dead_end_reasons = tuple(
            Reason(
                code=_DISCLOSED_NO_PATH_REASON_CODES[flag],
                rule_ids=(f"system.disclosed-no-path.{flag.value.lower().replace('_', '-')}",),
                source_refs=(),
            )
            for flag in dead_end
        )
        # ``"no-path:"`` prefixes the seed so a dead-end id can never
        # collide with the kill-switch hold's id for the SAME flag set —
        # `_apply_disclosed_review_flags` can reach either outcome for
        # ACTIVITY_BOUNDARY depending on ``VISA_ORACLE_HOLDING_FLAGS``, and
        # the two must be distinguishable idempotency keys.
        dead_end_seed = ",".join(flag.value for flag in dead_end)
        dead_end_decision_id = (
            uuid.uuid5(decision.decision_id, f"no-path:{dead_end_seed}") if dead_end else None
        )
        dead_end_public_id = (
            hashlib.sha256(f"{decision.public_id}:no-path:{dead_end_seed}".encode()).hexdigest()[
                :20
            ]
            if dead_end
            else None
        )
        if dead_end and decision.state in (
            DecisionState.SUPPORTED_CANDIDATES,
            DecisionState.NEEDS_INPUT,
        ):
            # The pack reached a candidate or asked a question — but a
            # dead-end flag means the pack cannot decide this applicant at
            # all, so there is no verdict to abstain from: it becomes the
            # decision, not an addition to it.
            payload = decision.model_dump(mode="python")
            payload.update(
                {
                    "decision_id": dead_end_decision_id,
                    "public_id": dead_end_public_id,
                    "state": "NO_SUPPORTED_PATH",
                    "candidates": (),
                    "missing_facts": (),
                    "no_path_reasons": dead_end_reasons,
                    "outage": None,
                    "quotes": (),
                    "notices": (*decision.notices, *condition_notices),
                    "trace_sha256": decision.trace_sha256,
                    "decision_integrity": None,
                }
            )
            return Decision.model_validate(payload)
        if dead_end and decision.state is DecisionState.NO_SUPPORTED_PATH:
            # The pack already named its own dead end(s); ours are appended,
            # never replacing what the pack itself proved.
            payload = decision.model_dump(mode="python")
            payload.update(
                {
                    "decision_id": dead_end_decision_id,
                    "public_id": dead_end_public_id,
                    "no_path_reasons": (*decision.no_path_reasons, *dead_end_reasons),
                    "notices": (*decision.notices, *condition_notices),
                    "trace_sha256": decision.trace_sha256,
                    "decision_integrity": None,
                }
            )
            return Decision.model_validate(payload)
        # No holding flag survived the split, and either no dead-end flag
        # applies or the pack state is one a dead end cannot touch (already
        # HUMAN_REVIEW_REQUIRED, or TEMPORARILY_UNAVAILABLE): the pack's own
        # decision is kept verbatim — state, candidates, missing_facts,
        # no_path_reasons and quotes all as the pack decided — with only the
        # condition notices appended. decision_id/public_id are NOT
        # re-seeded here: this decision did not change, so re-seeding would
        # break the idempotency binding for an identical decision.
        # ``decision_integrity`` is nulled defensively (gate vo-gate-a1,
        # OBS-6 LOW): this adapter is documented to run strictly before
        # ``seal_decision``, so the incoming value is always already
        # ``None`` — nulling it here closes the latent trap if that
        # ordering is ever changed upstream, rather than relying on a
        # contract this function cannot itself enforce.
        payload = decision.model_dump(mode="python")
        payload["notices"] = (*decision.notices, *condition_notices)
        payload["decision_integrity"] = None
        return Decision.model_validate(payload)

    flag_seed = ",".join(flag.value for flag in holding)
    decision_id = uuid.uuid5(decision.decision_id, flag_seed)
    public_id = hashlib.sha256(f"{decision.public_id}:{flag_seed}".encode()).hexdigest()[:20]
    disclosed_reasons = tuple(
        Reason(
            code=_DISCLOSED_REVIEW_REASON_CODES[flag],
            rule_ids=(f"system.disclosed-review.{flag.value.lower().replace('_', '-')}",),
            source_refs=(),
        )
        for flag in holding
    )
    existing_reasons = (
        decision.review_reasons if decision.state.value == "HUMAN_REVIEW_REQUIRED" else ()
    )
    payload = decision.model_dump(mode="python")
    payload.update(
        {
            "decision_id": decision_id,
            "public_id": public_id,
            "state": "HUMAN_REVIEW_REQUIRED",
            "candidates": (),
            "missing_facts": (),
            "review_reasons": (*existing_reasons, *disclosed_reasons),
            "no_path_reasons": (),
            "outage": None,
            "quotes": (),
            # A holding flag still carries any co-disclosed conditioning
            # flag's notice (e.g. criminal + health): naming both causes.
            "notices": (*decision.notices, *condition_notices),
            "trace_sha256": decision.trace_sha256,
            "decision_integrity": None,
        }
    )
    return Decision.model_validate(payload)


_PublicPolicyAdapter: TypeAlias = Callable[
    [Decision, ApplicantFacts, CompiledRulePack, tuple[DisclosedReviewFlag, ...]],
    Decision,
]


def _minor_privacy_policy_adapter(
    decision: Decision,
    facts: ApplicantFacts,
    _compiled: CompiledRulePack,
    _disclosed_review_flags: tuple[DisclosedReviewFlag, ...],
) -> Decision:
    return _apply_minor_privacy_hold(decision, facts)


def _eligibility_capability_policy_adapter(
    decision: Decision,
    _facts: ApplicantFacts,
    compiled: CompiledRulePack,
    _disclosed_review_flags: tuple[DisclosedReviewFlag, ...],
) -> Decision:
    return _apply_eligibility_capability_guard(decision, compiled)


def _decisive_source_policy_adapter(
    decision: Decision,
    _facts: ApplicantFacts,
    compiled: CompiledRulePack,
    _disclosed_review_flags: tuple[DisclosedReviewFlag, ...],
) -> Decision:
    return _apply_decisive_source_authority_hold(decision, compiled)


def _safety_critical_source_policy_adapter(
    decision: Decision,
    _facts: ApplicantFacts,
    compiled: CompiledRulePack,
    _disclosed_review_flags: tuple[DisclosedReviewFlag, ...],
) -> Decision:
    return _apply_safety_critical_source_hold(decision, compiled)


def _disclosed_review_policy_adapter(
    decision: Decision,
    _facts: ApplicantFacts,
    _compiled: CompiledRulePack,
    disclosed_review_flags: tuple[DisclosedReviewFlag, ...],
) -> Decision:
    return _apply_disclosed_review_flags(decision, disclosed_review_flags)


# This ordered registry is both the executable chain and report provenance.
# Adding, removing, or reordering a public adapter therefore changes behavior
# and the offline evidence manifest in the same diff.
_PUBLIC_POLICY_ADAPTERS: tuple[tuple[str, _PublicPolicyAdapter], ...] = (
    ("_apply_minor_privacy_hold", _minor_privacy_policy_adapter),
    ("_apply_decisive_source_authority_hold", _decisive_source_policy_adapter),
    ("_apply_safety_critical_source_hold", _safety_critical_source_policy_adapter),
    ("_apply_eligibility_capability_guard", _eligibility_capability_policy_adapter),
    ("_apply_disclosed_review_flags", _disclosed_review_policy_adapter),
)
PUBLIC_POLICY_ADAPTER_NAMES: tuple[str, ...] = tuple(
    name for name, _adapter in _PUBLIC_POLICY_ADAPTERS
)


def _collapse_reader_reasons(decision: Decision) -> Decision:
    """One entry per reason CODE on the applicant-facing lists, citations
    UNIONED — the public-shaping half of the 2026-09-06 decisiveness reorder.

    The reorder made ``NO_SUPPORTED_PATH`` reachable (0 of the 43 interview
    walks before it, 10 after), and with it a defect that had never been
    visible: two DIFFERENT rules on two different products can carry the same
    reason code, and ``engine-adapter.ts`` maps the list 1:1 through copy keyed
    by CODE ALONE, so the applicant is told the same thing twice. Measured on
    seq-20: six walks rendered ``['AGE_BELOW_55', 'AGE_BELOW_55']``, one entry
    for ``hf.e33e.age-below-55`` and one for ``hf.e33f.age-below-55``.

    This is the PUBLIC boundary and not the engine on purpose. ``evaluate``
    keeps one proof per rule, so the trace, the gold harness and anything
    reading the raw engine output still see that two distinct rules fired; only
    the payload a person reads is collapsed. The merge UNIONS ``rule_ids`` and
    ``source_refs``, so the underlying provenance survives the collapse and
    ``requireDecisiveRefs`` validates more refs, never fewer.

    Applied to both reader-facing lists, but the two halves have DIFFERENT
    standing and the difference is stated rather than blurred:

    * ``no_path_reasons`` — a MEASURED cure. Six real walks rendered
      ``AGE_BELOW_55`` twice.
    * ``review_reasons`` — DEFENSIVE only, on seq-20. No duplicate is reachable
      on this surface today, and the reason is structural, not incidental.

    Scanning ``rulepack-prod-020.source.json``: nine reason codes are emitted
    by more than one rule, so the shape is a general property of the pack and
    not an ``AGE_BELOW_55`` quirk. Seven are ``SUPPORT`` codes, which feed no
    reader-facing list. The only ``REQUIRE_REVIEW`` one is
    ``GOVT_INVITATION_REQUIRED``, from ``review.e33a`` (E33A) and
    ``review.e33c`` (E33C) — and those two CANNOT CO-FIRE. Each conjoins
    ``{"op": "eq", "fact": "intent.requested_product_code"}`` against its own
    product code, and that fact is a ``StringFact`` (scalar), so it cannot be
    both ``"E33A"`` and ``"E33C"`` for one applicant. They also cite the SAME
    source record, so even hypothetically the union would merge rule ids and
    rescue no citation.

    The review half therefore ships as a symmetry guard: it costs one call,
    it cannot change today's output, and it means a future pack that puts two
    co-firable rules on one review code does not reintroduce the defect. It is
    pinned by a hand-built-pack test and must NOT be described as a cure for
    anything users are hitting.

    State, candidates and missing facts are untouched by construction: only the
    two reason tuples are rebuilt, and a merge cannot empty a non-empty list,
    so ``Decision``'s per-state non-empty invariants still hold.
    """

    merged_no_path = merge_reasons_by_code(decision.no_path_reasons)
    merged_review = merge_reasons_by_code(decision.review_reasons)
    if merged_no_path == decision.no_path_reasons and merged_review == decision.review_reasons:
        return decision
    payload = decision.model_dump(mode="python")
    payload.update({"no_path_reasons": merged_no_path, "review_reasons": merged_review})
    return Decision.model_validate(payload)


def apply_public_policy_adapters(
    decision: Decision,
    facts: ApplicantFacts,
    compiled: CompiledRulePack,
    *,
    disclosed_review_flags: tuple[DisclosedReviewFlag, ...] = (),
) -> Decision:
    """Apply every deterministic abstention adapter used by the public path.

    Keeping the ordering in one pure helper prevents offline evidence tools
    from silently drifting away from the endpoint. Runtime-only operations
    such as binding resolution, retention, pricing, sealing, and persistence
    remain outside this helper.

    After the abstention chain, one presentation collapse runs: reasons that
    render as the same SENTENCE are merged. See ``_collapse_reader_reasons``.
    It is deliberately NOT a member of ``_PUBLIC_POLICY_ADAPTERS`` — that
    registry means "deterministic ABSTENTION adapter" and doubles as the
    offline evidence manifest's ``policy_adapters`` list, and this changes no
    state, creates no hold and retires no candidate. Running it after the loop
    also means it sees whatever reasons an abstention adapter itself produced.
    """

    for _name, adapter in _PUBLIC_POLICY_ADAPTERS:
        decision = adapter(decision, facts, compiled, disclosed_review_flags)
    if decision.state is not DecisionState.SUPPORTED_CANDIDATES:
        # These notices explain a withdrawn stay alongside a retained candidate.
        # After a hold or a dead end there is no retained candidate to explain.
        notices = tuple(
            reason
            for reason in decision.notices
            if reason.code
            not in {
                "FAMILY_STAY_SPONSOR_STATUS_UNCONFIRMED",
                "FAMILY_SPONSOR_PERMIT_BASIS_CONFLICT",
                _ELIGIBILITY_CAPABILITY_GUARD_CODE,
            }
        )
        if notices != decision.notices:
            decision = Decision.model_validate({**decision.model_dump(), "notices": notices})
    return _collapse_reader_reasons(decision)


async def _save_evaluate_decision(
    db_pool: asyncpg.Pool,
    *,
    decision: Decision,
    rule_pack_db_id: uuid.UUID,
    ruleset_activation_id: uuid.UUID,
    environment: str,
    engine_mode: EngineMode,
    request_fingerprint: bytes,
    request_category: str,
    traffic_source: str,
) -> None:
    """INSERT one ``visa_decisions`` row for an evaluate-path ``Decision``.

    A documented mirror of ``shadow._save_shadow_decision`` with RECOMMEND
    surface metadata. A decision-id collision is accepted only when its
    immutable replay identity matches; otherwise persistence fails closed.

    - ``engine_surface`` is ``RECOMMEND`` (this module's surface), never
      ``MATCH`` — an audit row must never claim a surface it did not serve;
    - ``request_category`` is a plain validated ``str`` (migration 257's
      10-value space — ``shadow.py``'s own writer is typed to the 8-value
      ``Purpose`` enum and cannot express ``business``/``diaspora``);
    - ``traffic_source`` (migration 256) is always set explicitly — this
      endpoint is the first writer of the column (256's own header:
      "labeling lands with ... the read-path wiring in later PRs").
    """

    rule_pack_sha256 = (
        bytes.fromhex(decision.rule_pack.payload_sha256) if decision.rule_pack is not None else None
    )
    if decision.trace_sha256 is None or decision.decision_integrity is None:
        raise ValueError(
            "evaluated decisions must be trace-bound and authenticated before persistence"
        )
    trace_sha256 = bytes.fromhex(decision.trace_sha256)
    decision_hmac = bytes.fromhex(decision.decision_integrity.digest)
    decision_hmac_key_id = decision.decision_integrity.key_id
    candidate_summary = _build_candidate_summary(decision)
    grounding_summary = _build_grounding_summary(decision)
    citations = _collect_citations(grounding_summary)

    async with db_pool.acquire() as conn:
        async with conn.transaction():
            inserted = await conn.fetchrow(
                """
            INSERT INTO visa_decisions (
                decision_id, environment, engine_surface, engine_mode,
                rule_pack_id, ruleset_activation_id, rule_pack_sha256, verdict,
                citations, engine_version, effective_at, observed_at, evaluated_at,
                request_fingerprint, request_category, candidate_summary,
                grounding_summary, traffic_source, trace_sha256,
                decision_hmac, decision_hmac_key_id
            ) VALUES (
                $1, $2, $3, $4, $5, $6, $7, $8, $9::text::jsonb, $10, $11, $12, $13,
                $14, $15, $16::text::jsonb, $17::text::jsonb, $18, $19, $20, $21
            )
            ON CONFLICT (decision_id) DO NOTHING
            RETURNING decision_id
            """,
                decision.decision_id,
                environment,
                _SURFACE.value,
                engine_mode.value,
                rule_pack_db_id,
                ruleset_activation_id,
                rule_pack_sha256,
                decision.state.value,
                json.dumps(citations),
                ENGINE_VERSION,
                decision.effective_at,
                decision.observed_at,
                decision.evaluated_at,
                request_fingerprint,
                request_category,
                json.dumps(candidate_summary),
                json.dumps(grounding_summary),
                traffic_source,
                trace_sha256,
                decision_hmac,
                decision_hmac_key_id,
            )
            if inserted is not None:
                return
            existing = await conn.fetchrow(
                """
                SELECT request_fingerprint, rule_pack_sha256, verdict,
                       effective_at, engine_mode, trace_sha256,
                       decision_hmac, decision_hmac_key_id
                FROM visa_decisions
                WHERE decision_id = $1
                """,
                decision.decision_id,
            )
            if existing is None:  # pragma: no cover - ON CONFLICT visibility invariant
                raise RuntimeError("conflicting decision row disappeared")
            expected = (
                request_fingerprint,
                rule_pack_sha256,
                decision.state.value,
                decision.effective_at,
                engine_mode.value,
                trace_sha256,
                decision_hmac,
                decision_hmac_key_id,
            )
            actual = (
                bytes(existing["request_fingerprint"]),
                (
                    None
                    if existing["rule_pack_sha256"] is None
                    else bytes(existing["rule_pack_sha256"])
                ),
                str(existing["verdict"]),
                existing["effective_at"],
                str(existing["engine_mode"]),
                (None if existing["trace_sha256"] is None else bytes(existing["trace_sha256"])),
                (None if existing["decision_hmac"] is None else bytes(existing["decision_hmac"])),
                (
                    None
                    if existing["decision_hmac_key_id"] is None
                    else str(existing["decision_hmac_key_id"])
                ),
            )
            if actual != expected:
                raise RuntimeError(
                    "existing decision row is incompatible with deterministic replay"
                )


async def run_evaluation(
    db_pool: asyncpg.Pool,
    *,
    facts: ApplicantFacts,
    traffic_source: str,
    request_category_hint: str | None,
    request_trace: str,
    disclosed_review_flags: tuple[DisclosedReviewFlag, ...] = (),
    evaluation_time: datetime | None = None,
) -> dict[str, JsonValue]:
    """Run one evaluate-path evaluation and build the B.2 envelope body.

    Pack and engine failures degrade to TEMPORARILY_UNAVAILABLE. Persistence
    is best-effort in SHADOW mode because the visible response stays CURATED;
    ENFORCE fails closed to TEMPORARILY_UNAVAILABLE when durable persistence
    cannot be proven. ``traffic_source`` MUST already be allowlist-checked by the
    router (this function trusts it; the synthetic-class gate is the
    router's job, one layer up, next to the other request validations).

    NEVER logs applicant facts — every log line carries only the caller-
    supplied ``request_trace`` (a random, PII-independent identifier), the
    resolved environment, the verdict, and counts.
    """

    now = evaluation_time or datetime.now(timezone.utc)
    engine_mode = resolve_evaluate_mode()

    if engine_mode is EngineMode.OFF:
        return build_temp_unavailable_body(
            now=now,
            code="EVALUATE_SURFACE_DISABLED",
            mode=engine_mode,
        )

    environment = _resolve_evaluate_environment()

    if not await _retention_gate_allows_persistence(
        db_pool,
        environment=environment,
        evaluated_at=now,
        request_trace=request_trace,
    ):
        return build_temp_unavailable_body(
            now=now,
            code="RETENTION_POLICY_UNAVAILABLE",
            mode=engine_mode,
        )

    try:
        binding = await _resolve_active_pack_binding(
            db_pool,
            environment=environment,
            effective_at=now,
            observed_at=now,
        )
    except (asyncpg.PostgresError, asyncpg.InterfaceError):
        logger.warning(
            "evaluate path: pack binding query failed (trace=%s)", request_trace, exc_info=True
        )
        return build_temp_unavailable_body(now=now, code="RULE_PACK_UNAVAILABLE", mode=engine_mode)
    if binding is None:
        logger.info(
            "evaluate path: no active rule pack for environment=%s, unavailable (trace=%s)",
            environment,
            request_trace,
        )
        return build_temp_unavailable_body(now=now, code="RULE_PACK_UNAVAILABLE", mode=engine_mode)

    try:
        verified = verify_rule_pack(
            binding.raw_envelope,
            trust_store=StaticTrustStore.from_env(),
            observed_at=now,
        )
    except RulePackVerificationError as exc:
        logger.warning("evaluate path: rule pack verification failed: %s", exc)
        return build_temp_unavailable_body(now=now, code="RULE_PACK_UNAVAILABLE", mode=engine_mode)

    try:
        compiled = build_compiled_pack(verified.pack)
    except RulePackCompilationError as exc:
        logger.warning("evaluate path: rule pack compilation failed: %s", exc)
        return build_temp_unavailable_body(now=now, code="RULE_PACK_UNAVAILABLE", mode=engine_mode)

    try:
        pricing_catalog: ExactPricingCatalog = await asyncio.to_thread(get_pricing_service)
    except Exception as exc:
        # Pricing availability cannot overwrite a legal decision. Log only the
        # exception class; adapter exceptions may include catalog payloads or paths.
        logger.warning(
            "evaluate path: pricing catalog acquisition failed: %s (trace=%s)",
            type(exc).__name__,
            request_trace,
        )
        pricing_catalog = UnavailablePricingCatalog()

    try:
        identity_provider = resolve_identity_provider()
        evaluation = evaluate_with_trace(
            facts,
            compiled,
            effective_at=now,
            observed_at=now,
            identity_provider=identity_provider,
        )
        decision = apply_public_policy_adapters(
            evaluation.decision,
            facts,
            compiled,
            disclosed_review_flags=disclosed_review_flags,
        )
        try:
            decision = _attach_price_quotes(
                decision,
                compiled,
                pricing_catalog=pricing_catalog,
                stay_days=_requested_stay_days(facts),
                application_channel=_requested_application_channel(facts),
            )
        except Exception as exc:
            logger.warning(
                "evaluate path: price quote projection failed: %s (trace=%s)",
                type(exc).__name__,
                request_trace,
            )
            pricing_catalog = UnavailablePricingCatalog()
        keyring = resolve_engine_hmac_keyring(compiled.environment, now)
        decision = seal_decision(
            decision,
            key=keyring.minting_key,
            trace=evaluation.trace,
        )
    except (PlaceholderIdentityNotAllowedError, FactsFingerprintKeyUnavailableError):
        logger.warning(
            "evaluate path: active pack environment=%s needs a real crypto "
            "identity_provider (STEP-6d) / a provisioned facts-fingerprint "
            "key, unavailable (trace=%s)",
            environment,
            request_trace,
        )
        return build_temp_unavailable_body(now=now, code="EVALUATION_UNAVAILABLE", mode=engine_mode)
    except FactsFingerprintKeyError:
        logger.warning(
            "evaluate path: malformed facts-fingerprint key config "
            "(VISA_ENGINE_FACTS_FINGERPRINT_KEYS_JSON), unavailable (trace=%s)",
            request_trace,
        )
        return build_temp_unavailable_body(now=now, code="EVALUATION_UNAVAILABLE", mode=engine_mode)
    except Exception as exc:  # defense-in-depth — evaluate() is documented pure/total
        # Log the exception TYPE only, never str(exc): evaluate() runs over
        # ApplicantFacts, and a stray ValidationError/KeyError message could
        # echo a raw fact value — this module must never log facts (Law 2).
        logger.warning("evaluate path: evaluate() failed: %s", type(exc).__name__)
        return build_temp_unavailable_body(now=now, code="EVALUATION_UNAVAILABLE", mode=engine_mode)

    request_category = derive_request_category(facts, request_category_hint)
    # The request correlator IS the STEP-6d facts fingerprint (see module
    # docstring): keyed HMAC, non-reversible, exactly the G-a "distinct
    # requests" granularity.
    if decision.facts_fingerprint is None:  # pragma: no cover - evaluated-state invariant
        return build_temp_unavailable_body(now=now, code="EVALUATION_UNAVAILABLE", mode=engine_mode)
    request_fingerprint = bytes.fromhex(decision.facts_fingerprint.digest)

    try:
        await _save_evaluate_decision(
            db_pool,
            decision=decision,
            rule_pack_db_id=binding.rule_pack_id,
            ruleset_activation_id=binding.ruleset_activation_id,
            environment=environment,
            engine_mode=engine_mode,
            request_fingerprint=request_fingerprint,
            request_category=request_category,
            traffic_source=traffic_source,
        )
    except Exception as exc:
        # The audit trail must never break the product response: the caller's
        # decision is already computed and valid. Logged loudly (type only,
        # never the exception text — a driver error could embed statement
        # parameters) for the ops channel; the G-a collector sees the gap.
        logger.warning(
            "evaluate path: decision persistence failed: %s (trace=%s)",
            type(exc).__name__,
            request_trace,
            exc_info=True,
        )
        if engine_mode is EngineMode.ENFORCE:
            return build_temp_unavailable_body(
                now=now,
                code="DECISION_PERSISTENCE_UNAVAILABLE",
                mode=engine_mode,
            )

    try:
        envelope = {
            "mode": resolve_response_mode(engine_mode),
            "decision": decision.model_dump(mode="json"),
        }
        envelope["sources"] = _build_sources_dto(
            decision,
            compiled,
            request_trace=request_trace,
        )
        envelope["display"] = _build_display(
            decision,
            compiled,
            request_trace=request_trace,
            pricing_catalog=pricing_catalog,
            stay_days=_requested_stay_days(facts),
            application_channel=_requested_application_channel(facts),
        )
        validated = VisaOracleEvaluateResponse.model_validate(envelope)
    except Exception as exc:
        # Projection defects (unresolved source/product, malformed quote, or
        # response-contract drift) must never escape as a 500 or a partial,
        # fabricated result. Log type and trace only; never the payload/error
        # text because validation messages can include applicant-derived data.
        logger.error(
            "evaluate path: public projection failed: %s (trace=%s)",
            type(exc).__name__,
            request_trace,
        )
        return build_temp_unavailable_body(
            now=now,
            code="PUBLIC_PROJECTION_UNAVAILABLE",
            mode=engine_mode,
        )

    logger.info(
        "evaluate path decision ready: trace=%s verdict=%s candidates=%d",
        request_trace,
        decision.state.value,
        len(decision.candidates),
    )
    return validated.model_dump(mode="json")


async def run_public_evaluation(
    db_pool: asyncpg.Pool,
    *,
    request: VisaOracleEvaluateRequest,
    traffic_source: str,
    request_category_hint: str | None,
    request_trace: str,
    canonical_request: bytes,
    idempotency_key: str | None,
) -> VisaOracleEvaluateResponse:
    """Run the typed public contract, optionally with durable replay.

    A supplied idempotency key is never best-effort: inability to reserve or
    complete its durable record returns TEMPORARILY_UNAVAILABLE instead of a
    non-replayable successful decision.
    """

    facts = request.applicant_facts()
    entry_mode = resolve_evaluate_mode()
    if idempotency_key is not None and entry_mode is EngineMode.OFF:
        return _replay_rejection_response(mode=entry_mode, now=datetime.now(timezone.utc))
    if idempotency_key is None:
        try:
            body = await run_evaluation(
                db_pool,
                facts=facts,
                traffic_source=traffic_source,
                request_category_hint=request_category_hint,
                request_trace=request_trace,
                disclosed_review_flags=request.effective_review_flags(),
            )
            return VisaOracleEvaluateResponse.model_validate(body)
        except Exception as exc:
            logger.error(
                "evaluate path: public response validation failed: %s (trace=%s)",
                type(exc).__name__,
                request_trace,
            )
            return VisaOracleEvaluateResponse.model_validate(
                build_temp_unavailable_body(
                    now=datetime.now(timezone.utc),
                    code="PUBLIC_PROJECTION_UNAVAILABLE",
                )
            )

    entry_environment = _resolve_evaluate_environment()
    retention_moment = datetime.now(timezone.utc)
    if not await _retention_gate_allows_persistence(
        db_pool,
        environment=entry_environment,
        evaluated_at=retention_moment,
        request_trace=request_trace,
    ):
        return VisaOracleEvaluateResponse.model_validate(
            build_temp_unavailable_body(
                now=retention_moment,
                code="RETENTION_POLICY_UNAVAILABLE",
                mode=entry_mode,
            )
        )

    key_sha256 = hash_idempotency_key(idempotency_key)
    key_moment = datetime.now(timezone.utc)
    try:
        environment = Environment(_resolve_evaluate_environment())
        keyring = resolve_engine_hmac_keyring(environment, key_moment)
    except (ValueError, FactsFingerprintKeyError, FactsFingerprintKeyUnavailableError):
        logger.warning("evaluate path: idempotency HMAC unavailable (trace=%s)", request_trace)
        return VisaOracleEvaluateResponse.model_validate(
            build_temp_unavailable_body(now=key_moment, code="IDEMPOTENCY_UNAVAILABLE")
        )
    mode_before_reserve = resolve_evaluate_mode()
    if mode_before_reserve is EngineMode.OFF:
        return _replay_rejection_response(mode=mode_before_reserve, now=datetime.now(timezone.utc))
    try:
        reservation = await reserve_idempotency(
            db_pool,
            key_sha256=key_sha256,
            canonical_request=canonical_request,
            environment=environment.value,
            minting_key=keyring.minting_key,
            verification_keys=keyring.verification_keys,
        )
    except IdempotencyConflictError:
        raise
    except Exception as exc:
        logger.warning(
            "evaluate path: idempotency reservation unavailable: %s (trace=%s)",
            type(exc).__name__,
            request_trace,
        )
        return VisaOracleEvaluateResponse.model_validate(
            build_temp_unavailable_body(
                now=datetime.now(timezone.utc), code="IDEMPOTENCY_UNAVAILABLE"
            )
        )
    if reservation.response is not None:
        replay_allowed, current_mode = await _replay_authority_matches(
            db_pool,
            response=reservation.response,
            expected_environment=environment.value,
            request_trace=request_trace,
        )
        if not replay_allowed:
            return _replay_rejection_response(
                mode=current_mode,
                now=datetime.now(timezone.utc),
            )
        return reservation.response

    try:
        body = await run_evaluation(
            db_pool,
            facts=facts,
            traffic_source=traffic_source,
            request_category_hint=request_category_hint,
            request_trace=request_trace,
            disclosed_review_flags=request.effective_review_flags(),
            evaluation_time=reservation.reserved_at,
        )
        response = VisaOracleEvaluateResponse.model_validate(body)
    except Exception as exc:
        logger.error(
            "evaluate path: idempotent response validation failed: %s (trace=%s)",
            type(exc).__name__,
            request_trace,
        )
        response = VisaOracleEvaluateResponse.model_validate(
            build_temp_unavailable_body(
                now=reservation.reserved_at,
                code="PUBLIC_PROJECTION_UNAVAILABLE",
            )
        )
    # A reserved row intentionally remains incomplete when the surface or its
    # signed authority changes while the evaluator is running.  This is a
    # fail-closed tombstone until its Zero-approved policy deadline reclaims it; it
    # contains no response body or authentication material.  Configuration is
    # process-local rather than DB-transactional, so this double snapshot
    # narrows (but cannot make atomic) the final completion boundary.
    if (
        response.decision.state is DecisionState.TEMPORARILY_UNAVAILABLE
        and response.decision.outage is not None
        and response.decision.outage.code == "EVALUATE_SURFACE_DISABLED"
    ):
        return response
    completion_allowed, current_mode = await _replay_authority_matches(
        db_pool,
        response=response,
        expected_environment=environment.value,
        request_trace=request_trace,
    )
    if not completion_allowed:
        return _replay_rejection_response(
            mode=current_mode,
            now=datetime.now(timezone.utc),
        )
    try:
        completed = await complete_idempotency(
            db_pool,
            reservation=reservation,
            response=response,
            response_signing_key=keyring.minting_key,
            verification_keys=keyring.verification_keys,
        )
        replay_allowed, current_mode = await _replay_authority_matches(
            db_pool,
            response=completed,
            expected_environment=environment.value,
            request_trace=request_trace,
        )
        if not replay_allowed:
            return _replay_rejection_response(
                mode=current_mode,
                now=datetime.now(timezone.utc),
            )
        return completed
    except Exception as exc:
        logger.warning(
            "evaluate path: idempotency completion unavailable: %s (trace=%s)",
            type(exc).__name__,
            request_trace,
        )
        return VisaOracleEvaluateResponse.model_validate(
            build_temp_unavailable_body(now=reservation.reserved_at, code="IDEMPOTENCY_UNAVAILABLE")
        )


__all__ = [
    "ALLOW_SYNTHETIC_SOURCES_ENV",
    "CANARY_TOKEN_ENV",
    "DRIVER_TOKEN_ENV",
    "EVALUATE_ENVIRONMENT_ENV",
    "EVALUATE_MODE_ENV",
    "PUBLIC_POLICY_ADAPTER_NAMES",
    "apply_public_policy_adapters",
    "build_temp_unavailable_body",
    "canary_mode_override",
    "derive_request_category",
    "parse_canary_mode",
    "resolve_allowed_synthetic_sources",
    "resolve_evaluate_mode",
    "resolve_evaluate_shadow_enabled",
    "resolve_response_mode",
    "run_evaluation",
    "run_public_evaluation",
    "verify_canary_token",
    "verify_driver_token",
]
