"""
Agentic RAG API Router

Integrates A/B testing for retrieval strategy comparison.
Experiments:
- hybrid_vs_dense: Hybrid search vs dense-only
- reranking_on_off: Cross-encoder reranking enabled/disabled
- query_expansion: Query expansion enabled/disabled
"""

import hashlib
import json
import logging
import os
import re
import time
import traceback
import uuid
from dataclasses import replace
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from backend.app.core.config import settings
from backend.app.dependencies import (
    get_current_user,
    get_current_user_optional,
    get_optional_database_pool,
    get_orchestrator,
)
from backend.app.utils.service_accounts import is_human_team_member
from backend.app.utils.tracing import add_span_event, set_span_status, trace_span
from backend.core.observability import init_observability, start_traced_span
from backend.core.observability import is_enabled as _lf_enabled
from backend.db.repositories.conversation_repository import ConversationRepository
from backend.security.pii_log_identifier import redact_identifier_for_log
from backend.services.agents.team_agent_config import (
    ROLE_ADMIN,
    AgentRole,
    build_agent_context,
    get_agent_role,
)
from backend.services.rag.agentic import AgenticRAGOrchestrator
from backend.services.rag.agentic._memory_identity import derive_wa_memory_subject
from backend.services.rag.agentic.lex_scope import scoped_stream
from backend.services.rag.evaluation import ABTestManager, MetricsTracker
from backend.services.whatsapp_identity import resolve_sender_identity

logger = logging.getLogger(__name__)

# Global A/B testing components (lazy initialization)
_ab_test_manager: ABTestManager | None = None
_metrics_tracker: MetricsTracker | None = None


def get_ab_test_manager() -> ABTestManager:
    """Get or create global ABTestManager instance."""
    global _ab_test_manager
    if _ab_test_manager is None:
        _metrics_tracker_instance = get_metrics_tracker()
        _ab_test_manager = ABTestManager(metrics_tracker=_metrics_tracker_instance)
    return _ab_test_manager


def get_metrics_tracker() -> MetricsTracker:
    """Get or create global MetricsTracker instance."""
    global _metrics_tracker
    if _metrics_tracker is None:
        _metrics_tracker = MetricsTracker()
    return _metrics_tracker


def clean_image_generation_response(text: str) -> str:
    """
    Post-process AI response to remove ugly URLs from image generation.
    Uses line-by-line filtering for robustness.

    This is the SINGLE SOURCE OF TRUTH for image response cleaning.
    Removes pollinations URLs, markdown images, version numbers, and other artifacts
    from AI-generated image responses.

    Features:
    - Removes pollinations.ai URLs and subdomains
    - Filters markdown image syntax
    - Removes version numbers and intro/outro lines
    - Handles URL-encoded content
    - Provides fallback message if too much content is removed

    Note: Processes text only if it contains "pollinations" OR has image-related patterns
    to avoid unnecessary processing of normal text.
    """
    if not text:
        return text

    # Early exit: if no pollinations and no image-related patterns, return unchanged
    text_lower = text.lower()
    has_pollinations = "pollinations" in text_lower
    has_image_patterns = (
        "![[" in text
        or "](" in text
        or "[visualizza" in text_lower
        or re.search(r"versione\s*\d", text_lower)
        or re.search(r"^\s*\d+\.\s*\*{0,2}(versione|prima|seconda|opzione)", text_lower)
    )

    if not has_pollinations and not has_image_patterns:
        return text

    # Process line by line for better control
    lines = text.split("\n")
    cleaned_lines = []

    for line in lines:
        line_lower = line.lower()
        should_skip = False

        # Skip lines with pollinations URLs (any subdomain)
        if (
            "pollinations" in line_lower
            or ("image" in line_lower and "http" in line_lower)
            or re.search(r"!\[.*?\]\(.*?\)", line, re.IGNORECASE)
            or "![" in line
            or ("](" in line and "http" in line)
            or line.strip().startswith("[Visualizza")
            or re.search(
                r"^\s*\d+\.\s*\*{0,2}(Versione|Prima|Seconda|Opzione)",
                line,
                re.IGNORECASE,
            )
            or re.search(
                r"^\s*[\*\-]\s*\*{0,2}(Versione|Prima|Seconda|Opzione)",
                line,
                re.IGNORECASE,
            )
            or re.search(r"^\s*\*{0,2}Versione\s*\d", line, re.IGNORECASE)
            or re.search(
                r"ecco le (opzioni|immagini)|ho (elaborato|generato|creato) (due|le)|ti propongo|due varianti|ecco i risultati|queste versioni",
                line_lower,
            )
            or re.search(
                r"spero che queste|se hai bisogno di|vadano bene per|sembra che queste",
                line_lower,
            )
            or line.strip().startswith("(http")
            or re.search(r"^https?://", line.strip(), re.IGNORECASE)
            or re.search(r"%20.*%20.*%20", line)
            or re.search(r"alta risoluzione|atmosfera tradizionale|luce dorata", line_lower)
        ):
            should_skip = True

        if not should_skip:
            cleaned_lines.append(line)

    text = "\n".join(cleaned_lines)

    # Clean up multiple newlines and spaces
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"  +", " ", text)
    text = text.strip()

    # If almost everything was removed, provide a default response
    # Using threshold of 30 (aligned with frontend) for consistency
    if len(text) < 30:
        text = "Ecco l'immagine che hai richiesto! 🎨"

    return text


router = APIRouter(
    prefix="/api/agentic-rag",
    tags=["agentic-rag"],
    responses={404: {"description": "Not found"}},
)


async def _process_query_traced(
    *,
    orchestrator: "AgenticRAGOrchestrator",
    query_kwargs: dict,
    authenticated_user_id: str | None,
    session_id: str | None,
    query_id: str,
    ab_variants: dict,
):
    """Run orchestrator.process_query under a Langfuse span (no-op if disabled).

    Kept as a thin wrapper so the trace boundary is visible from the route
    body without cluttering it. Anthropic calls inside are auto-instrumented
    via OpenInference — this span becomes their parent.
    """
    if not _lf_enabled():
        return await orchestrator.process_query(**query_kwargs)
    try:
        from langfuse import get_client
    except Exception:
        return await orchestrator.process_query(**query_kwargs)
    lf = get_client()
    if lf is None:
        return await orchestrator.process_query(**query_kwargs)

    # PII-safe span input: hash + length only. Raw query / retrieved docs
    # / answer content never cross the Langfuse boundary. See README.md
    # "Langfuse POC" for the full UU PDP compliance note.
    query_str = str(query_kwargs.get("query", ""))
    query_hash = hashlib.sha256(query_str.encode("utf-8")).hexdigest()[:16]
    with start_traced_span(
        lf,
        name="agentic_rag.query",
        input={"query_hash": query_hash, "query_length": len(query_str)},
        metadata={
            "user_id_hash": redact_identifier_for_log(authenticated_user_id),
            "session_id": redact_identifier_for_log(session_id),
            "query_id": query_id,
            "ab_variants": ab_variants,
            "route": "/api/agentic-rag/query",
        },
    ) as span:
        result = await orchestrator.process_query(**query_kwargs)
        if span is not None:
            try:
                span.update(
                    output={
                        "route_used": getattr(result, "route_used", None),
                        "document_count": getattr(result, "document_count", None),
                        "model_used": getattr(result, "model_used", None),
                        "abstain": getattr(result, "abstain", False),
                        "evidence_score": getattr(result, "evidence_score", None),
                        # No answer text — may contain PII from RAG retrieval.
                    },
                )
            except Exception:
                # Never let observability break the request
                pass
        return result


class ConversationMessageInput(BaseModel):
    """Single message in conversation history from frontend"""

    role: str
    content: str


class ImageInput(BaseModel):
    """Image attachment from frontend"""

    base64: str  # Base64 encoded image data (with data:image/... prefix)
    name: str  # Original filename


class AgenticQueryRequest(BaseModel):
    query: str
    user_id: str | None = "anonymous"
    enable_vision: bool | None = False
    images: list[ImageInput] | None = None  # Attached images for vision
    session_id: str | None = None
    conversation_id: int | None = None
    conversation_history: list[ConversationMessageInput] | None = (
        None  # Direct history from frontend
    )
    channel: str | None = None  # Channel overlay: "website", "webapp", "whatsapp", etc.
    # NOTE (P0-ID containment, 2026-07-24, hardened same day after
    # adversarial review): there used to be a `profile` field here that let
    # a caller declare its own WA sender persona (creator/team), trusted
    # whenever `current_user.role == "internal"` AND this `channel` field
    # said "whatsapp". Both gates were forgeable by ANY holder of the shared
    # `X-Internal-Key` simply by setting body fields. A first fix removed
    # `profile`/`channel` from the decision and re-derived the sender from a
    # phone parsed out of `user_id` instead — but `user_id` is ITSELF a
    # client-settable body field, and the owner's WA number is documented-
    # public (see `whatsapp_identity.py`), so that was the identical bug
    # relocated, not closed: any shared-key holder could still send
    # `user_id="whatsapp_<public owner number>"`. Real fix: profile
    # resolution now requires a SECOND secret exclusive to wa_inbox_bot.py
    # (`X-WA-Bot-Profile-Key`, see `_verify_wa_inbox_bot_profile_key` below)
    # — no request body field can influence the outcome at all; only that
    # dedicated credential plus real `team_members`/env-roster data can.
    # `channel` stays (still used for the WA prompt overlay elsewhere) but
    # never participates in any trust decision.
    # Latency knob (additive, optional): a caller expecting a fast reply
    # (e.g. the WhatsApp bot, see research/operations/2026-07-20-wa-bot-latency.md)
    # may request a lower ReAct step cap. Never allowed to RAISE the cap —
    # OrchestratorCore clamps this to min(max_steps, AgentState default), so
    # this field can only ever cut latency, never grant deeper reasoning to
    # an untrusted caller. None remains a complete no-op for every existing
    # caller.
    max_steps: int | None = Field(default=None, ge=1)


_WHATSAPP_USER_ID_RE = re.compile(r"^whatsapp_(?P<phone>.+)$")


def _extract_whatsapp_phone(user_id: str | None) -> str | None:
    """Pull the phone out of a `whatsapp_<phone>` user_id, else None."""
    if not user_id:
        return None
    match = _WHATSAPP_USER_ID_RE.match(user_id)
    return match.group("phone") if match else None


async def _verify_wa_inbox_bot_profile_key(request: Request) -> bool:
    """True only if this request carries wa_inbox_bot.py's OWN dedicated
    secret (`X-WA-Bot-Profile-Key`, `settings.wa_inbox_bot_profile_key`,
    Fly secret `WA_INBOX_BOT_PROFILE_KEY`).

    P0-ID hardening (2026-07-24, second pass after adversarial review): the
    generic `X-Internal-Key` → `role="internal"` (`hybrid_auth.py`) is a
    SHARED secret held by more than just the WA bot (e.g. Pro-side scripts
    like wa-mirror-auto-promote-leads hitting `crm_clients.py`) — gating
    profile resolution on that role alone (as an earlier version of this fix
    did, combined with a phone parsed out of the client-settable `user_id`
    field) meant ANY holder of the shared key could send
    `user_id="whatsapp_<owner's public WA number>"` and forge the creator
    persona. This dependency checks a SECOND, narrower secret that ONLY
    wa_inbox_bot.py is provisioned with — no request body field, and no
    other internal-key holder, can satisfy it.

    Deliberately a soft boolean, never an HTTPException: a missing/wrong key
    just means "no profile override" (identical to any other non-WA
    caller), not an auth failure for the query itself — every other caller
    of this endpoint (JWT web users, anonymous, other internal scripts)
    is completely unaffected and never sends this header at all.
    """
    configured = getattr(settings, "wa_inbox_bot_profile_key", None)
    if not configured:
        return False
    provided = request.headers.get("X-WA-Bot-Profile-Key")
    return bool(provided and provided == configured)


async def _resolve_trusted_wa_profile(
    is_wa_inbox_bot: bool,
    user_id: str | None,
    db_pool: Any | None,
) -> dict[str, Any] | None:
    """Server-derived WA sender profile (P0-ID containment, 2026-07-24).

    Replaces the old client-supplied `profile` request field. Trust is
    gated on `is_wa_inbox_bot` (see `_verify_wa_inbox_bot_profile_key`) —
    the caller's OWN dedicated secret, never a body field. Once trusted,
    the server independently RE-RESOLVES the sender from the phone number
    embedded in `user_id` (`whatsapp_<phone>`, the same shape
    `wa_inbox_bot.py` has always sent) via `resolve_sender_identity` — the
    exact DB/env lookup `wa_inbox_bot.py` itself uses.

    Returns None (no override — the pre-existing, still-correct behavior)
    unless the caller holds the dedicated WA-bot secret AND `user_id` is
    WA-shaped AND that phone resolves to `owner` or `team`.
    """
    if not is_wa_inbox_bot:
        return None
    phone = _extract_whatsapp_phone(user_id)
    if phone is None:
        return None
    identity = await resolve_sender_identity(phone, db_pool)
    role = identity.get("role")
    if role == "owner":
        return {"role": "creator"}
    if role == "team":
        profile: dict[str, Any] = {"role": "team"}
        if identity.get("team_member"):
            profile["name"] = identity["team_member"]
        if identity.get("team_member_email"):
            profile["email"] = identity["team_member_email"]
        return profile
    return None  # client / unknown → no privileged override


def _derive_wa_memory_subject_for_request(
    is_wa_inbox_bot: bool,
    user_id: str | None,
) -> str | None:
    """Per-sender pseudonymous memory subject for THIS request, or None.

    W-1 follow-up to P0-MEM (#3036), 2026-07-27. Deliberately independent of
    `_resolve_trusted_wa_profile` / `resolve_sender_identity`: that path
    exists to grant the owner/team PERSONA override and returns None for
    "client / unknown" on purpose — clients must never get that persona.
    Memory is the opposite case. Containment (#3036) removed long-term
    memory from every WhatsApp sender alike, clients included — they are
    the ones this item restores it for — so this function does not gate on
    role at all, only on the same trust check every WA-only override uses
    (the caller holds `X-WA-Bot-Profile-Key`) plus the salt being
    provisioned. No DB round-trip: unlike the persona override, a memory
    subject needs nothing beyond the phone number and the server secret.
    """
    phone = _extract_whatsapp_phone(user_id)
    return derive_wa_memory_subject(
        is_trusted_wa_bot=is_wa_inbox_bot,
        phone=phone,
        salt=getattr(settings, "wa_memory_subject_salt", None),
    )


def _derive_wa_agent_role(trusted_profile: dict[str, Any] | None) -> AgentRole | None:
    """Map the server-resolved WA profile onto a `team_agent_config.AgentRole`
    (T4, spec `research/operations/2026-07-24-zantara-bot-consultant-assistant-spec.md`
    §5 item T4 — "two parallel auth systems").

    Read-only over `trusted_profile`. That dict is ITSELF only ever produced
    by `_resolve_trusted_wa_profile`, which is gated on the dedicated
    `X-WA-Bot-Profile-Key` secret and re-derives the sender server-side from
    `whatsapp_identity.resolve_sender_identity` — never from any request-body
    field (`profile`, `agent_role`, `agent_email`, or otherwise; see that
    function's docstring / the P0-ID containment note on
    `AgenticQueryRequest`). This function adds no new trust surface: it is a
    pure mapping from an already-trusted identity to the existing VASSAL role
    catalogue — the SAME `is_tool_allowed` gate the JWT-authenticated
    workspace-stream endpoint already enforces via `ToolAuthorizer`.

    Mapping:
    - `role == "creator"` (the WA owner persona) → `ROLE_ADMIN`, the exact
      admin principal `team_agent_config.TEAM_AGENTS["zero@balizero.com"]`
      already uses for the JWT path. Owner is not a new privilege tier —
      it reuses the existing admin config entry by reference.
    - `role == "team"` AND an `email` is present (only the DB-resolved
      branch of `resolve_sender_identity` carries one — see its docstring)
      AND that email is registered in `TEAM_AGENTS` → that member's own
      `AgentRole`, so a team sender gets their own real scope, never
      admin-equivalent.
    - Anything else — no `trusted_profile` (not a bot-key-verified WA
      sender, or a client/unknown phone), an env-resolved team sender with
      no email, or an email not registered in `TEAM_AGENTS` — returns
      `None`. `None` is byte-identical to today's behavior (the authorizer's
      legacy backward-compat passthrough). The two degrade branches are
      logged distinguishably (role + boolean only — never a phone or
      email, per UU PDP) so the roster gap stays measurable rather than
      silently swallowed.
    """
    if not trusted_profile:
        return None
    role = trusted_profile.get("role")
    if role == "creator":
        return ROLE_ADMIN
    if role == "team":
        email = trusted_profile.get("email")
        if not email:
            logger.info(
                "wa_agent_role degrade=no_email team_sender=True email_present=False",
            )
            return None
        agent_role = get_agent_role(email)
        if agent_role is None:
            logger.info(
                "wa_agent_role degrade=unregistered_email team_sender=True email_present=True",
            )
            return None
        return agent_role
    return None


class WorkspaceQueryRequest(BaseModel):
    """
    Request schema for the authenticated workspace agent endpoint.

    Subset of AgenticQueryRequest. Identity (user_id, agent_role, agent_email,
    agent_name) is derived server-side from the JWT — never trust client metadata.
    The `channel` field is forced to "workspace" to make the audit log actor
    unambiguous regardless of what the client sends.
    """

    query: str
    enable_vision: bool | None = False
    images: list[ImageInput] | None = None
    session_id: str | None = None
    conversation_id: int | None = None
    conversation_history: list[ConversationMessageInput] | None = None
    workspace_page: str | None = None  # Page path the user is on (Cmd+J context)


class AgenticQueryResponse(BaseModel):
    answer: str
    sources: list[Any]
    context_length: int
    execution_time: float
    route_used: str | None
    tools_called: int = 0
    # The NAMES behind that count. `CoreResult.tools_called` has been a
    # `list[str]` all along (schema.py) and orchestrator_response.py fills it
    # from the ReAct steps' `action.tool_name` — this response model was the
    # only place the names died, collapsed by `len()` one line below.
    #
    # Not cosmetic. On 2026-08-11 an ordinary question ("quanto costa aprire una
    # PT PMA e quanto tempo ci vuole?") answered correctly in 4 of 6 identical
    # runs and returned `abstain` in 2 — the abstaining run carrying the RIGHT
    # number in its answer, and abstain is RAISED on the WhatsApp path
    # (wa_inbox_bot.py), so the client gets silence. The runs differed only in
    # `tools_called`: 1 on the abstains, 2-4 on the answers. Which tool that
    # single call was could not be named from outside — a count cannot be
    # cross-checked against `_TRUSTED_TOOL_NAMES`, and three probes were spent
    # inferring it. This field is what makes the next such question answerable.
    #
    # ADDED, never a change of meaning: `tools_called` keeps its int type and
    # its name, because live consumers read it as a number
    # (backend/scripts/stress_test_zantara.py). A shared field re-typed from one
    # side is exactly the drift family this repo keeps paying for.
    tools_used: list[str] = Field(default_factory=list)
    total_steps: int = 0
    debug_info: dict | None = None
    ab_test: dict | None = None  # A/B test variant info
    # ABSTAIN handling
    abstain: bool = False  # True when system refused to answer
    abstain_reason: str | None = None  # Reason for abstaining
    evidence_score: float = 0.0  # Evidence confidence score
    # KG LangGraph outputs (Phase 3)
    workflow: dict | None = None  # Synthesized workflow from KG LangGraph
    reasoning: str | None = None  # Reasoning chain from KG exploration
    detected_entities: list[dict] | None = None  # Entities detected from query


@router.post("/query", response_model=AgenticQueryResponse)
async def query_agentic_rag(
    request: AgenticQueryRequest,
    current_user: dict | None = Depends(get_current_user_optional),
    orchestrator: AgenticRAGOrchestrator = Depends(get_orchestrator),
    db_pool: Any | None = Depends(get_optional_database_pool),
    is_wa_inbox_bot: bool = Depends(_verify_wa_inbox_bot_profile_key),
) -> AgenticQueryResponse:
    """
    Esegue una query usando il sistema Agentic RAG completo.

    **AUTHENTICATION OPTIONAL**: Supports both logged-in and anonymous users.
    For anonymous users, uses session_id for tracking.

    **A/B TESTING**: Automatically assigns users to retrieval strategy variants
    and records performance metrics for comparison.
    """
    trusted_profile = await _resolve_trusted_wa_profile(is_wa_inbox_bot, request.user_id, db_pool)

    # W-1 follow-up to P0-MEM (#3036), 2026-07-27: per-sender pseudonymous
    # memory subject for the trusted WA bot. Independent of `trusted_profile`
    # above — see `_derive_wa_memory_subject_for_request` docstring for why
    # this does not gate on role. None unless BOTH the caller holds the
    # dedicated WA-bot secret AND `wa_memory_subject_salt` is provisioned —
    # unset salt is a complete no-op (today's containment behaviour).
    wa_memory_subject = _derive_wa_memory_subject_for_request(is_wa_inbox_bot, request.user_id)

    # T4 unified principal (flag-gated, default OFF — see config.py
    # `wa_bot_agent_role_enabled`). Byte-identical to today when the flag
    # is off: `wa_agent_role` stays None, and `agent_role` is simply never
    # added to `query_kwargs` below (same as before this change existed).
    wa_agent_role: AgentRole | None = None
    if settings.wa_bot_agent_role_enabled:
        wa_agent_role = _derive_wa_agent_role(trusted_profile)

    # SECURITY: Use authenticated user if available, otherwise session-based
    if current_user:
        authenticated_user_id = current_user.get("email") or current_user.get("user_id")
    else:
        authenticated_user_id = (
            f"anonymous_{request.session_id[:12] if request.session_id else 'guest'}"
        )

    # DIAGNOSTIC: Log identity info
    logger.info(
        f"🔍 Sync query: user={redact_identifier_for_log(authenticated_user_id)} (authenticated: {current_user is not None})",
    )

    # A/B TESTING: Assign variants and get configurations
    ab_manager = get_ab_test_manager()
    query_id = str(uuid.uuid4())

    # Assign variants for each experiment
    ab_variants = {
        "hybrid_vs_dense": ab_manager.assign_variant(authenticated_user_id, "hybrid_vs_dense"),
        "reranking_on_off": ab_manager.assign_variant(authenticated_user_id, "reranking_on_off"),
        "query_expansion": ab_manager.assign_variant(authenticated_user_id, "query_expansion"),
    }

    # Get variant configurations
    hybrid_config = ab_manager.get_variant_config("hybrid_vs_dense", ab_variants["hybrid_vs_dense"])
    rerank_config = ab_manager.get_variant_config(
        "reranking_on_off",
        ab_variants["reranking_on_off"],
    )
    expansion_config = ab_manager.get_variant_config(
        "query_expansion",
        ab_variants["query_expansion"],
    )

    logger.info(
        f"🧪 A/B Test variants for {redact_identifier_for_log(authenticated_user_id)}: "
        f"hybrid={ab_variants['hybrid_vs_dense']}, "
        f"rerank={ab_variants['reranking_on_off']}, "
        f"expansion={ab_variants['query_expansion']}",
    )

    # Langfuse POC: idempotent init, no-op when disabled or keys missing.
    # See backend/core/observability.py + apps/backend-rag/README.md (Langfuse POC).
    if _lf_enabled():
        init_observability(service_name="nuzantara-rag")

    try:
        query_start_time = time.time()

        # Priority 1: Use conversation_history from frontend if provided
        conversation_history: list[dict] = []

        if request.conversation_history and len(request.conversation_history) > 0:
            conversation_history = [
                {"role": msg.role, "content": msg.content} for msg in request.conversation_history
            ]
            logger.info(
                f"💬 Using {len(conversation_history)} messages from frontend conversation_history (DB-independent)",
            )

        # Priority 2: Try to retrieve from database if no frontend history
        elif authenticated_user_id and (request.conversation_id or request.session_id):
            logger.info(
                f"🔍 Retrieving conversation history from DB: conversation_id={request.conversation_id}, "
                f"session_id={redact_identifier_for_log(request.session_id)}, "
                f"user_id={redact_identifier_for_log(authenticated_user_id)}",
            )
            conversation_history = await get_conversation_history_for_agentic(
                conversation_id=request.conversation_id,
                session_id=request.session_id,
                user_id=authenticated_user_id,
                db_pool=db_pool,
            )
            logger.info(f"💬 Retrieved {len(conversation_history)} messages from database")

        query_kwargs = {
            "query": request.query,
            "user_id": authenticated_user_id,  # SECURITY: Use authenticated user_id
            "session_id": request.session_id,
        }
        if conversation_history:
            query_kwargs["conversation_history"] = conversation_history
        if trusted_profile is not None:
            # WA team-assistant V1 — already gated above (`_resolve_trusted_wa_profile`
            # returns None for anyone but a request holding `X-WA-Bot-Profile-Key`).
            query_kwargs["profile"] = trusted_profile
        if wa_agent_role is not None:
            # T4 unified principal — same server-derived, flag-gated value
            # computed above. Threaded through OrchestratorCore.process_query_core
            # onto AgentState.agent_role, the exact field tool_authorizer.py
            # already reads for the JWT workspace-stream path.
            query_kwargs["agent_role"] = wa_agent_role
        if request.max_steps is not None:
            query_kwargs["max_steps"] = request.max_steps
        if wa_memory_subject is not None:
            # W-1 follow-up to P0-MEM (#3036) — server-derived, never a
            # request field. Threaded through OrchestratorCore to key the
            # FACTS read and the memory-save dispatch on the per-sender
            # subject instead of the shared wa-mirror-internal identity.
            query_kwargs["memory_subject"] = wa_memory_subject
        if request.channel is not None:
            # The comment on `AgenticQueryRequest.channel` above says it is
            # "still used for the WA prompt overlay elsewhere". That was true
            # of `/stream` (line ~1041) and FALSE here — and here is where the
            # WhatsApp inbox bot actually lands, sending `"channel":
            # "whatsapp"` on every call. Its 150-word budget was declared and
            # dropped; measured on the live worker the same question answers
            # ~611-875 chars with the overlay against ~1900-1964 without.
            # Safe to take from the body despite being client-settable:
            # `build_channel_context` is a closed lookup over CHANNEL_CONFIGS
            # and returns "" for anything it does not know, so no caller text
            # can reach the system prompt through this field. It still
            # participates in NO trust decision (see the note above).
            query_kwargs["channel"] = request.channel

        # Langfuse POC: wrap the heavy orchestrator call. Anthropic SDK calls
        # made inside are auto-traced via OpenInference instrumentation, so
        # this span becomes the parent of the full LLM chain.
        from backend.services.rag.agentic.lex_scope import lex_request
        from backend.services.rag.agentic.voyage_scope import canary_request

        with canary_request(
            request.query, enabled=settings.voyage_shadow_observe, current_user=current_user,
            session_id=request.session_id,
        ) as voyage_witness, lex_request(current_user):
            result = await _process_query_traced(
                orchestrator=orchestrator,
                query_kwargs=query_kwargs,
                authenticated_user_id=authenticated_user_id,
                session_id=request.session_id,
                query_id=query_id,
                ab_variants=ab_variants,
            )

        # Calculate response time
        response_time = time.time() - query_start_time

        # A/B TESTING: Record metrics
        metrics_to_record = {
            "response_time": response_time,
            "evidence_score": result.confidence_score
            if hasattr(result, "confidence_score")
            else 0.0,
        }

        # Record metrics for each experiment
        await ab_manager.metrics_tracker.record_query_metrics(
            query_id=query_id,
            user_id=authenticated_user_id,
            experiment="hybrid_vs_dense",
            variant=ab_variants["hybrid_vs_dense"],
            metrics=metrics_to_record,
            metadata={
                "query": request.query[:100],
                "route_used": result.route_used,
                "document_count": result.document_count,
            },
        )

        # CoreResult is a Pydantic model, access via attributes
        # Prepare detected entities for response
        detected_entities_list = []
        if result.entities:
            for entity_type, entities in result.entities.items():
                if isinstance(entities, list):
                    for entity in entities:
                        detected_entities_list.append({"type": entity_type, "value": entity})

        return AgenticQueryResponse(
            answer=result.answer,
            sources=result.sources,
            context_length=result.document_count,  # context_used -> document_count
            execution_time=result.timings.get("total", 0.0),
            route_used=result.route_used,
            tools_called=len(result.tools_called),
            tools_used=[t for t in (result.tools_called or []) if isinstance(t, str)],
            # HONESTY FIX (2026-08-10): this was `len(result.tools_called)` —
            # the same number as the line above, under a name promising the
            # ReAct step count. Both read 0 on the main path (nothing populated
            # `tools_called` there), so the two fields a person reaches for to
            # ask "did the loop run out of budget?" were identical AND empty on
            # healthy and degenerate responses alike.
            total_steps=result.steps_taken,
            debug_info={
                "model": result.model_used,
                "cache_hit": result.cache_hit,
                **({"voyage_shadow": {
                    **voyage_witness,
                    "worker_build_sha": os.getenv("GIT_SHA", "unknown"),
                    "request_id": query_id,
                    "probe_nonce_sha256": hashlib.sha256(request.session_id.encode()).hexdigest(),
                }} if voyage_witness and result.cache_hit is False else {}),
                "ab_config": {
                    "hybrid": hybrid_config,
                    # HONESTY FIX (2026-07-18): `rerank_config` is the A/B
                    # experiment's INTENDED variant (e.g. "with_rerank" ->
                    # {"use_reranking": True}) from a random per-user split —
                    # it is never actually wired into orchestrator.process_query
                    # and does NOT reflect whether reranking really ran.
                    # search_service._init_reranker() used to hardcode
                    # enabled=True regardless of settings.enable_reranker,
                    # so a query could show "with_rerank" here while the
                    # cross-encoder silently failed to import and returned
                    # zero scores. `reranker_actually_enabled` is the real,
                    # global on/off switch (see settings.enable_reranker).
                    "rerank": {
                        **rerank_config,
                        "reranker_actually_enabled": settings.enable_reranker,
                    },
                    "expansion": expansion_config,
                },
            },
            ab_test={
                "query_id": query_id,
                "variants": ab_variants,
            },
            # ABSTAIN fields
            abstain=result.abstain,
            abstain_reason=result.abstain_reason,
            evidence_score=result.evidence_score,
            # KG LangGraph outputs (Phase 3)
            workflow=result.workflow,
            reasoning=result.reasoning,
            detected_entities=detected_entities_list if detected_entities_list else None,
        )
    except Exception as e:
        # Frames only: the exception message is left out because it can carry row values.
        frames = "".join(traceback.format_tb(e.__traceback__))
        logger.error("❌ Error in query_agentic_rag: %s\n%s", type(e).__name__, frames)
        # Temporarily include traceback in response for debugging
        # Generic error message for production
        raise HTTPException(
            status_code=500,
            detail="Internal Server Error: The request could not be processed.",
        ) from e


async def get_conversation_history_for_agentic(
    conversation_id: int | None,
    session_id: str | None,
    user_id: str | None,
    db_pool: Any | None = None,
) -> list[dict]:
    """
    Retrieve conversation history for agentic RAG context awareness

    Args:
        conversation_id: Optional conversation ID
        session_id: Optional session ID
        user_id: User ID (can be email or ID) - will be used to find user email
        db_pool: Database connection pool

    Returns:
        List of conversation messages (role, content)
    """
    if not db_pool or not user_id:
        logger.debug(
            f"⚠️ Cannot retrieve conversation history: db_pool={db_pool is not None}, user_id_present={bool(user_id)}",
        )
        return []

    try:
        async with db_pool.acquire() as conn:
            # Convert user_id to email if needed
            user_email = str(user_id)

            # If user_id doesn't look like an email, try to get email from team_members
            if "@" not in user_email:
                logger.debug("🔍 user_id doesn't look like email, trying to find email...")
                email_row = await conn.fetchrow(
                    """
                    SELECT email FROM user_profiles
                    WHERE id::text = $1 OR email = $1
                    LIMIT 1
                    """,
                    user_email,
                )
                if email_row and email_row.get("email"):
                    user_email = email_row["email"]
                    logger.info(
                        "✅ Resolved email for non-email user_id (%s)",
                        redact_identifier_for_log(user_id),
                    )
                else:
                    logger.warning(
                        "⚠️ Could not find email for user_id (%s), using as-is",
                        redact_identifier_for_log(user_id),
                    )

            # Try conversation_id first, then session_id, then most recent
            if conversation_id:
                row = await conn.fetchrow(
                    """
                    SELECT messages
                    FROM conversations
                    WHERE id = $1 AND user_id = $2
                    ORDER BY created_at DESC
                    LIMIT 1
                    """,
                    conversation_id,
                    user_email,
                )
            elif session_id:
                row = await conn.fetchrow(
                    """
                    SELECT messages
                    FROM conversations
                    WHERE session_id = $1 AND lower(user_id) = lower($2)
                    ORDER BY created_at DESC
                    LIMIT 1
                    """,
                    session_id,
                    user_email,
                )
            else:
                # Get most recent conversation
                row = await conn.fetchrow(
                    """
                    SELECT messages
                    FROM conversations
                    WHERE user_id = $1
                    ORDER BY created_at DESC
                    LIMIT 1
                    """,
                    user_email,
                )

            if row and row.get("messages"):
                messages = row["messages"]
                if isinstance(messages, str):
                    messages = json.loads(messages)
                logger.info(f"📚 Retrieved {len(messages)} messages from conversation history")
                return messages
            logger.debug("📚 No conversation history found")
            return []

    except Exception as e:
        logger.warning("⚠️ Failed to retrieve conversation history: %s", type(e).__name__)
        return []


@router.post("/stream")
async def stream_agentic_rag(
    request_body: AgenticQueryRequest,
    http_request: Request,
    current_user: dict | None = Depends(get_current_user_optional),
    orchestrator: AgenticRAGOrchestrator = Depends(get_orchestrator),
    db_pool: Any | None = Depends(get_optional_database_pool),
) -> Any:
    """
    Stream the Agentic RAG process (SSE).

    **AUTHENTICATION OPTIONAL**: Supports both logged-in and anonymous users.
    For anonymous users, uses session_id for tracking.

    Supports conversation history via:
    1. Direct conversation_history from frontend (preferred - works even if DB is down)
    2. conversation_id or session_id lookup from database (fallback)
    """
    # SECURITY: Use authenticated user if available, otherwise fallback to session-based identity
    if current_user:
        authenticated_user_id = current_user.get("email") or current_user.get("user_id")
    else:
        # For anonymous users, we use a session-based virtual ID
        # This allows context awareness within the same session
        authenticated_user_id = (
            f"anonymous_{request_body.session_id[:12] if request_body.session_id else 'guest'}"
        )

    logger.info(
        f"📡 Chat Stream: user={redact_identifier_for_log(authenticated_user_id)} (authenticated: {current_user is not None})",
    )
    # Get correlation ID from request state (set by RequestTracingMiddleware)
    correlation_id = (
        getattr(http_request.state, "correlation_id", None)
        or getattr(http_request.state, "request_id", None)
        or http_request.headers.get("X-Correlation-ID", "unknown")
    )

    # Safe query hash for logging (hash + length only, never any query text)
    query_hash = hashlib.sha256(
        request_body.query.encode() if request_body.query else b"",
    ).hexdigest()[:8]

    # Log request start
    start_time = time.time()
    logger.info(
        f"📥 SSE stream request started: correlation_id={correlation_id}, "
        f"query_hash={query_hash}, "
        f"query_length={len(request_body.query) if request_body.query else 0}, "
        f"user_id={redact_identifier_for_log(authenticated_user_id)}, "
        f"session_id={redact_identifier_for_log(request_body.session_id)}",
    )

    # TRACING: Record span for streaming request (completes before response streams)
    # This ensures traces are sent even for long-running SSE connections
    with trace_span(
        "agentic_rag.stream",
        {
            "user_id": redact_identifier_for_log(authenticated_user_id or "anonymous"),
            "query_length": len(request_body.query) if request_body.query else 0,
            "query_hash": query_hash,
            "session_id": redact_identifier_for_log(request_body.session_id)
            if request_body.session_id
            else "none",
            "correlation_id": correlation_id,
            "has_conversation_history": bool(request_body.conversation_history),
            "endpoint": "/api/agentic-rag/stream",
        },
    ):
        add_span_event(
            "stream_request_received",
            {
                "query_length": len(request_body.query) if request_body.query else 0,
            },
        )

        # Validate query is not empty
        if not request_body.query or not request_body.query.strip():
            logger.warning("⚠️ Empty query received - rejecting (correlation_id=%s)", correlation_id)
            set_span_status("error", "Empty query")
            raise HTTPException(status_code=400, detail="Query cannot be empty")

        set_span_status("ok", "Stream initiated")

    async def event_generator() -> Any:
        events_yielded = 0
        tokens_sent = 0
        events_by_type: dict[str, int] = {}
        final_answer_received = False
        error_count = 0
        max_errors = 5

        full_answer = ""
        conversation_id: int | None = None
        persisted = False

        try:
            # Yield initial status
            initial_status = {
                "type": "status",
                "data": {
                    "status": "processing",
                    "correlation_id": correlation_id,
                },
            }
            yield f"data: {json.dumps(initial_status)}\n\n"
            events_yielded += 1

            # Priority 1: Use conversation_history from frontend if provided
            conversation_history: list[dict] = []

            if request_body.conversation_history and len(request_body.conversation_history) > 0:
                # Frontend sent conversation history directly - use it (DB-independent!)
                conversation_history = [
                    {"role": msg.role, "content": msg.content}
                    for msg in request_body.conversation_history
                ]
                logger.info(
                    f"💬 Using {len(conversation_history)} messages from frontend conversation_history (DB-independent) "
                    f"(correlation_id={correlation_id})",
                )

            # Priority 2: Try to retrieve from database if no frontend history
            elif authenticated_user_id and (
                request_body.conversation_id or request_body.session_id
            ):
                logger.info(
                    f"🔍 Retrieving conversation history from DB: conversation_id={request_body.conversation_id}, "
                    f"session_id={redact_identifier_for_log(request_body.session_id)}, "
                    f"user_id={redact_identifier_for_log(authenticated_user_id)} "
                    f"(correlation_id={correlation_id})",
                )
                try:
                    conversation_history = await get_conversation_history_for_agentic(
                        conversation_id=request_body.conversation_id,
                        session_id=request_body.session_id,
                        user_id=authenticated_user_id,
                        db_pool=db_pool,
                    )
                    logger.info(
                        f"💬 Retrieved {len(conversation_history)} messages from database "
                        f"(correlation_id={correlation_id})",
                    )
                except Exception as e:
                    logger.warning(
                        "Failed to load history: %s (correlation_id=%s)",
                        type(e).__name__,
                        correlation_id,
                    )
                    # Yield error but continue
                    error_event = {
                        "type": "error",
                        "data": {
                            "error_type": "history_load_failed",
                            "message": "Could not load conversation history",
                            "non_fatal": True,
                            "correlation_id": correlation_id,
                        },
                    }
                    yield f"data: {json.dumps(error_event)}\n\n"
                    events_yielded += 1

            # Check for client disconnect before starting stream
            if await http_request.is_disconnected():
                logger.warning(
                    "⚠️ Client disconnected before stream start (correlation_id=%s)",
                    correlation_id,
                )
                return

            # Stream query with disconnect detection
            # SECURITY: Use authenticated_user_id from JWT, not from request body
            # Prepare images for vision if provided
            images_for_vision = None
            if request_body.images and request_body.enable_vision:
                images_for_vision = [
                    {"base64": img.base64, "name": img.name} for img in request_body.images
                ]
                logger.info(
                    f"🖼️ Vision enabled with {len(images_for_vision)} images (correlation_id={correlation_id})",
                )

            async for event in scoped_stream(
                orchestrator.stream_query(
                    query=request_body.query,
                    user_id=authenticated_user_id,
                    conversation_history=conversation_history if conversation_history else None,
                    session_id=request_body.session_id,
                    images=images_for_vision,
                    channel=request_body.channel,
                ),
                current_user,
            ):
                try:
                    # Validate event
                    if event is None:
                        error_count += 1
                        if error_count >= max_errors:
                            error_event = {
                                "type": "error",
                                "data": {
                                    "error_type": "too_many_errors",
                                    "message": "Stream aborted due to too many errors",
                                    "fatal": True,
                                    "correlation_id": correlation_id,
                                },
                            }
                            yield f"data: {json.dumps(error_event)}\n\n"
                            break
                        continue

                    if not isinstance(event, dict):
                        error_count += 1
                        if error_count >= max_errors:
                            error_event = {
                                "type": "error",
                                "data": {
                                    "error_type": "too_many_errors",
                                    "message": "Stream aborted due to too many errors",
                                    "fatal": True,
                                    "correlation_id": correlation_id,
                                },
                            }
                            yield f"data: {json.dumps(error_event)}\n\n"
                            break
                        continue

                    # Post-process token events to clean image generation URLs
                    if event.get("type") == "token" and isinstance(event.get("data"), str):
                        event["data"] = clean_image_generation_response(event["data"])

                    # Serialize and yield
                    try:
                        event_json = json.dumps(event)
                    except (TypeError, ValueError) as serialization_error:
                        error_count += 1
                        logger.error(
                            "JSON serialization failed: %s (correlation_id=%s)",
                            type(serialization_error).__name__,
                            correlation_id,
                        )
                        serialization_event = {
                            "type": "error",
                            "data": {
                                "error_type": "serialization_error",
                                "message": "Failed to serialize event",
                                "non_fatal": error_count < max_errors,
                                "fatal": error_count >= max_errors,
                                "correlation_id": correlation_id,
                            },
                        }
                        yield f"data: {json.dumps(serialization_event)}\n\n"
                        events_yielded += 1
                        if error_count >= max_errors:
                            break
                        continue
                    yield f"data: {event_json}\n\n"
                    events_yielded += 1

                    # Reset error count on success
                    error_count = 0

                    # Check for client disconnect
                    if await http_request.is_disconnected():
                        logger.info("Client disconnected: %s", correlation_id)
                        break

                    # Track event type and tokens
                    event_type = event.get("type", "unknown")
                    events_by_type[event_type] = events_by_type.get(event_type, 0) + 1

                    # Count tokens from token events and collect full answer
                    if event_type == "token":
                        token_content = event.get("data", "")
                        # Fix: Handle None explicitly (event.get("data") can return None)
                        if token_content is None:
                            token_content = ""
                        if isinstance(token_content, str):
                            full_answer += token_content
                            # Approximate token count (rough estimate: 1 token ≈ 4 chars)
                            tokens_sent += max(1, len(token_content) // 4)
                        else:
                            tokens_sent += 1

                    # Collect sources (logged for diagnostics)
                    elif event_type == "sources":
                        pass

                    # Check if final answer was received
                    if event_type == "done" or (
                        event_type == "status" and event.get("data") == "[DONE]"
                    ):
                        final_answer_received = True

                except Exception as e:
                    error_count += 1
                    logger.error(
                        "Error processing stream event: %s (correlation_id=%s)\n%s",
                        type(e).__name__,
                        correlation_id,
                        "".join(traceback.format_tb(e.__traceback__)),
                    )
                    error_event = {
                        "type": "error",
                        "data": {
                            "error_type": "processing_error",
                            "message": "Failed to process stream event",
                            "non_fatal": error_count < max_errors,
                            "fatal": error_count >= max_errors,
                            "correlation_id": correlation_id,
                        },
                    }
                    yield f"data: {json.dumps(error_event)}\n\n"
                    events_yielded += 1

                    if error_count >= max_errors:
                        break

            # Yield final status; an abort at the error limit is not a completion.
            if error_count < max_errors:
                final_status = {
                    "type": "status",
                    "data": {
                        "status": "completed",
                        "correlation_id": correlation_id,
                    },
                }
                yield f"data: {json.dumps(final_status)}\n\n"
                events_yielded += 1

        except Exception as e:
            logger.error(
                "Fatal error in stream: %s (correlation_id=%s)\n%s",
                type(e).__name__,
                correlation_id,
                "".join(traceback.format_tb(e.__traceback__)),
            )
            fatal_error_event = {
                "type": "error",
                "data": {
                    "error_type": "fatal_error",
                    "message": f"Stream failed: {e!s}",
                    "fatal": True,
                    "correlation_id": correlation_id,
                },
            }
            yield f"data: {json.dumps(fatal_error_event)}\n\n"
            events_yielded += 1
        finally:
            # Log final statistics regardless of success or error
            end_time = time.time()
            duration = end_time - start_time

            # Persist conversation to database if we have a complete answer
            if db_pool and full_answer and request_body.session_id:
                try:
                    repo = ConversationRepository(db_pool)
                    new_messages = [
                        {
                            "role": "user",
                            "content": request_body.query,
                            "timestamp": datetime.now(tz=timezone.utc).isoformat(),
                        },
                        {
                            "role": "assistant",
                            "content": full_answer,
                            "timestamp": datetime.now(tz=timezone.utc).isoformat(),
                        },
                    ]
                    conversation_metadata = {
                        "source": "agentic_rag_stream",
                        "correlation_id": correlation_id,
                        "execution_time": duration,
                        "tokens_sent": tokens_sent,
                        "events_by_type": events_by_type,
                        "streamed": True,
                    }
                    conversation_id = await repo.save_messages(
                        session_id=request_body.session_id,
                        user_id=authenticated_user_id,
                        messages=new_messages,
                        metadata=conversation_metadata,
                    )
                    persisted = conversation_id is not None
                    if persisted:
                        logger.info(
                            f"💾 Conversation persisted: conversation_id={conversation_id}, "
                            f"session_id={redact_identifier_for_log(request_body.session_id)}",
                        )
                except Exception as persist_error:
                    logger.warning(
                        "⚠️ Failed to persist conversation: %s (correlation_id=%s)",
                        type(persist_error).__name__,
                        correlation_id,
                    )
                    persisted = False

            # Yield final metadata with persistence info
            if request_body.session_id:
                persistence_event = {
                    "type": "metadata",
                    "data": {
                        "conversation_id": conversation_id,
                        "persisted": persisted,
                        "execution_time": duration,
                        "session_id": request_body.session_id,
                    },
                }
                yield f"data: {json.dumps(persistence_event)}\n\n"
                events_yielded += 1

            # Log completion statistics
            logger.info(
                f"✅ SSE stream completed: correlation_id={correlation_id}, "
                f"duration={duration:.2f}s, events_yielded={events_yielded}, "
                f"tokens_sent={tokens_sent}, final_answer_received={final_answer_received}, "
                f"events_by_type={events_by_type}, persisted={persisted}",
            )

            # Warning if stream was interrupted prematurely
            if not final_answer_received and events_yielded > 0:
                logger.warning(
                    f"⚠️ SSE stream interrupted: correlation_id={correlation_id}, "
                    f"events_yielded={events_yielded}, tokens_sent={tokens_sent}, "
                    f"duration={duration:.2f}s, events_by_type={events_by_type}",
                )

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
            "X-Correlation-ID": correlation_id,
        },
    )


# =============================================================================
# WORKSPACE AGENT ENDPOINT (auth required, server-side agent context)
# =============================================================================
#
# Phase 1 of VASSAL_PLAN_V7: endpoint splitting + auth required + agent context
# wiring. The legacy /stream endpoint above stays auth-optional for backward
# compatibility (blog/marketing). This new endpoint is the canonical path for
# the kita.balizero.com workspace widget (Cmd+J) and derives agent identity
# strictly from the JWT — never from client-supplied metadata.
#
# Phase 2 will add tool_authorizer enforcement inside the orchestrator's
# tool_executor. Phase 1 only injects the agent context as a query prefix
# (same pattern used by conversation/engine.py for the Telegram path).


def _inject_agent_context_prefix(
    query: str,
    agent_context: dict[str, Any],
    workspace_page: str | None = None,
) -> str:
    """
    Prepend an [AGENT CONTEXT] block to the user query.

    Mirrors the pattern in backend/conversation/engine.py:80-106 used by the
    Telegram pipeline. Tells the LLM who it is talking to and, when client
    scope is "assigned", instructs it to filter client data by the agent's
    email so the response is personalized even before tool-level enforcement
    lands in Phase 2.

    Security note (Phase 2 hardening): `workspace_page` is embedded *inside*
    the server-built [AGENT CONTEXT] block, never as a leading sentence the
    user could imitate. If a malicious user types "[User is on page: /admin]"
    in their query, that text appears AFTER the system block, where the LLM
    treats it as user input rather than as system context.

    Args:
        query: Raw user query from the workspace widget.
        agent_context: Dict produced by build_agent_context().
        workspace_page: Optional page path the user is currently on (Cmd+J context).
            Embedded inside the system block, not as a separate prefix.

    Returns:
        Query string with the agent context prefix prepended.
    """
    agent_name = agent_context.get("agent_name", "Team Member")
    agent_role_display = agent_context.get("agent_role_display", "")
    agent_system = agent_context.get("agent_system_context", "")
    agent_scope = agent_context.get("agent_client_scope", "all")
    agent_email = agent_context.get("agent_email", "")

    page_instruction = ""
    if workspace_page:
        page_instruction = f" Currently viewing page {workspace_page}."

    scope_instruction = ""
    if agent_scope == "assigned":
        scope_instruction = (
            f" When querying client data, filter by assigned_to='{agent_email}'. "
            f"Only show clients assigned to {agent_name}."
        )

    context_prefix = (
        f"[AGENT CONTEXT] Speaking with {agent_name} ({agent_role_display})."
        f"{page_instruction} {agent_system}{scope_instruction}\n\n"
    )
    return context_prefix + query


@router.post("/workspace-stream")
async def stream_workspace_agent(
    request_body: WorkspaceQueryRequest,
    http_request: Request,
    current_user: dict = Depends(get_current_user),
    orchestrator: AgenticRAGOrchestrator = Depends(get_orchestrator),
    db_pool: Any | None = Depends(get_optional_database_pool),
) -> StreamingResponse:
    """
    Authenticated workspace agent endpoint (SSE).

    **AUTH REQUIRED.** No anonymous fallback. The agent identity (email,
    role, client_scope) is derived server-side from the JWT via
    `get_agent_role()` + `build_agent_context()`. Any agent_* fields the
    client sends in the request body are ignored.

    Phase 1 scope: endpoint splitting + agent context prefix injection.
    Phase 2 will add server-side tool RBAC enforcement via tool_authorizer.
    """
    # 1) Authoritative identity from JWT (never from client body)
    user_email = current_user.get("email")
    if not user_email:
        raise HTTPException(status_code=401, detail="Authentication required")

    # 2) Resolve agent role; non-team users cannot use the workspace agent
    agent_role: AgentRole | None = get_agent_role(user_email)
    if not agent_role:
        logger.warning(
            "🚫 workspace-stream denied: %s is not a registered team agent",
            redact_identifier_for_log(user_email),
        )
        raise HTTPException(
            status_code=403,
            detail="User is not registered as a team agent",
        )
    # The role of this desk session rides on a copy of the principal made for this
    # request: the registry's object is shared by every request and is never changed.
    agent_role = replace(agent_role, desk_role=str(current_user.get("role") or ""))

    # 3) Build agent context server-side (no client metadata trusted)
    agent_context = build_agent_context(email=user_email, full_name=user_email)
    if not agent_context:
        # Defensive: get_agent_role above already returned non-None
        raise HTTPException(status_code=403, detail="Agent context unavailable")

    # 4) Validate query
    if not request_body.query or not request_body.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty")

    # 5) Inject context prefix (Phase 2 hardening: workspace_page is embedded
    # inside the server-built [AGENT CONTEXT] block via the helper, NOT
    # concatenated to the user-facing query. This prevents prompt injection
    # where a user could write "[User is on page: /admin]" to spoof page
    # context. The user's raw query is appended UNCHANGED after the system
    # block, where the LLM treats user-supplied [User is on page: ...] as
    # untrusted input rather than authoritative system context.
    enriched_query = _inject_agent_context_prefix(
        query=request_body.query,
        agent_context=agent_context,
        workspace_page=request_body.workspace_page,
    )

    # 6) Correlation + logging
    correlation_id = (
        getattr(http_request.state, "correlation_id", None)
        or getattr(http_request.state, "request_id", None)
        or http_request.headers.get("X-Correlation-ID", str(uuid.uuid4()))
    )
    query_hash = hashlib.sha256(request_body.query.encode()).hexdigest()[:8]
    start_time = time.time()
    logger.info(
        f"📡 Workspace agent stream: user={redact_identifier_for_log(user_email)} role={agent_role.role_id} "
        f"scope={agent_role.client_scope} correlation_id={correlation_id} "
        f"query_hash={query_hash}",
    )

    # 7) Session id default — namespace by email so each agent has own thread
    session_id = request_body.session_id or f"ws_{user_email.replace('@', '_')}"

    # 8) Conversation history (frontend-supplied or DB lookup, mirrors /stream)
    async def event_generator() -> Any:
        events_yielded = 0
        full_answer = ""
        conversation_id_persisted: int | None = None
        persisted = False
        final_answer_received = False

        try:
            # Initial status
            yield (
                f"data: {json.dumps({'type': 'status', 'data': {'status': 'processing', 'correlation_id': correlation_id}})}\n\n"
            )
            events_yielded += 1

            conversation_history: list[dict] = []
            if request_body.conversation_history and len(request_body.conversation_history) > 0:
                conversation_history = [
                    {"role": msg.role, "content": msg.content}
                    for msg in request_body.conversation_history
                ]
            elif request_body.conversation_id or request_body.session_id:
                try:
                    conversation_history = await get_conversation_history_for_agentic(
                        conversation_id=request_body.conversation_id,
                        session_id=request_body.session_id,
                        user_id=user_email,
                        db_pool=db_pool,
                    )
                except Exception as e:
                    logger.warning(
                        "workspace-stream: failed to load history: %s (correlation_id=%s)",
                        type(e).__name__,
                        correlation_id,
                    )

            if await http_request.is_disconnected():
                logger.warning(
                    "workspace-stream: client disconnected before stream start (correlation_id=%s)",
                    correlation_id,
                )
                return

            images_for_vision = None
            if request_body.images and request_body.enable_vision:
                images_for_vision = [
                    {"base64": img.base64, "name": img.name} for img in request_body.images
                ]

            async for event in scoped_stream(
                orchestrator.stream_query(
                    query=enriched_query,
                    user_id=user_email,
                    conversation_history=conversation_history or None,
                    session_id=session_id,
                    images=images_for_vision,
                    channel="workspace",
                    # VASSAL Phase 2: forward the JWT-derived AgentRole so the
                    # downstream tool_authorizer (called from reasoning.py via
                    # tool_executor.execute_tool) enforces per-role tool RBAC.
                    # agent_role is non-None here because we 403'd above for
                    # users not in TEAM_AGENTS.
                    agent_role=agent_role,
                ),
                current_user,
            ):
                if event is None or not isinstance(event, dict):
                    continue

                if event.get("type") == "token" and isinstance(event.get("data"), str):
                    event["data"] = clean_image_generation_response(event["data"])

                yield f"data: {json.dumps(event)}\n\n"
                events_yielded += 1

                event_type = event.get("type", "unknown")
                if event_type == "token":
                    token_content = event.get("data", "") or ""
                    if isinstance(token_content, str):
                        full_answer += token_content
                if event_type == "done" or (
                    event_type == "status" and event.get("data") == "[DONE]"
                ):
                    final_answer_received = True

                if await http_request.is_disconnected():
                    logger.info(
                        "workspace-stream: client disconnected mid-stream (correlation_id=%s)",
                        correlation_id,
                    )
                    break

            # Final status
            yield (
                f"data: {json.dumps({'type': 'status', 'data': {'status': 'completed', 'correlation_id': correlation_id}})}\n\n"
            )
            events_yielded += 1

        except Exception as e:
            logger.error(
                "workspace-stream fatal error: %s (correlation_id=%s)\n%s",
                type(e).__name__,
                correlation_id,
                "".join(traceback.format_tb(e.__traceback__)),
            )
            yield (
                f"data: {json.dumps({'type': 'error', 'data': {'error_type': 'fatal_error', 'message': str(e), 'fatal': True, 'correlation_id': correlation_id}})}\n\n"
            )
            events_yielded += 1
        finally:
            duration = time.time() - start_time

            # Persist conversation (same pattern as legacy /stream)
            if db_pool and full_answer and session_id:
                try:
                    repo = ConversationRepository(db_pool)
                    new_messages = [
                        {
                            "role": "user",
                            "content": request_body.query,
                            "timestamp": datetime.now(tz=timezone.utc).isoformat(),
                        },
                        {
                            "role": "assistant",
                            "content": full_answer,
                            "timestamp": datetime.now(tz=timezone.utc).isoformat(),
                        },
                    ]
                    conversation_metadata = {
                        "source": "agentic_rag_workspace_stream",
                        "correlation_id": correlation_id,
                        "execution_time": duration,
                        "agent_role": agent_role.role_id,
                        "agent_email": user_email,
                        "streamed": True,
                    }
                    conversation_id_persisted = await repo.save_messages(
                        session_id=session_id,
                        user_id=user_email,
                        messages=new_messages,
                        metadata=conversation_metadata,
                    )
                    persisted = conversation_id_persisted is not None
                except Exception as persist_error:
                    logger.warning(
                        "workspace-stream: failed to persist conversation: %s (correlation_id=%s)",
                        type(persist_error).__name__,
                        correlation_id,
                    )
                    persisted = False

                if persisted:
                    yield (
                        f"data: {json.dumps({'type': 'metadata', 'data': {'conversation_id': conversation_id_persisted, 'persisted': True, 'execution_time': duration, 'session_id': session_id}})}\n\n"
                    )
                    events_yielded += 1

            logger.info(
                f"✅ workspace-stream done: user={redact_identifier_for_log(user_email)} role={agent_role.role_id} "
                f"duration={duration:.2f}s events_yielded={events_yielded} "
                f"final_answer_received={final_answer_received} persisted={persisted}",
            )

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
            "X-Correlation-ID": correlation_id,
        },
    )


# ─────────────────────────────────────────────────────────────────────────
# VASSAL Phase 3 — Confirmation gate endpoint
# ─────────────────────────────────────────────────────────────────────────


class ConfirmationDecisionRequest(BaseModel):
    """Body for POST /api/agentic-rag/confirm."""

    request_id: str
    decision: Literal["approve", "reject"]


@router.post("/confirm")
async def resolve_confirmation(
    body: ConfirmationDecisionRequest,
    current_user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    """
    Resolve a pending tool confirmation request.

    VASSAL Phase 3: called by the frontend WorkspaceAssistant (Phase 3B)
    or by `curl` during manual testing. The user must be authenticated
    (same JWT middleware as workspace-stream) and must be the same user
    who triggered the request (ownership verified inside the service).

    Returns 200 with ``{resolved: true}`` on success, or 404 if the
    request_id is unknown, expired, or owned by another user.
    """
    user_email = current_user.get("email")
    if not user_email:
        raise HTTPException(status_code=401, detail="Authentication required")

    # Lazy import to avoid circular deps at module load time.
    # The ConfirmationService singleton lives in tool_executor's module
    # scope, populated by service_initializer at startup.
    from backend.services.rag.agentic.tool_executor import _confirmation_service

    if _confirmation_service is None:
        raise HTTPException(
            status_code=503,
            detail="Confirmation service not available",
        )

    resolved = await _confirmation_service.resolve_confirmation(
        request_id=body.request_id,
        decision=body.decision,
        user_email=user_email,
    )
    if not resolved:
        raise HTTPException(
            status_code=404,
            detail="Confirmation request not found, expired, or unauthorized",
        )

    logger.info(
        "confirmation_resolved request_id=%s decision=%s user=%s",
        body.request_id,
        body.decision,
        redact_identifier_for_log(user_email),
    )
    return {"resolved": True, "request_id": body.request_id}


class ProactiveTriggerRequest(BaseModel):
    """Request to trigger proactive AI behavior based on system events"""

    event_type: str  # e.g. "USER_LOGIN", "PAGE_VISIT", "IDLE"
    user_id: str | None = None  # Optional override, defaults to Auth User
    context_data: dict[str, Any] | None = None


@router.post("/proactive-trigger")
async def trigger_proactivity(
    request_body: ProactiveTriggerRequest,
    http_request: Request,
    current_user: dict = Depends(get_current_user),
    orchestrator: AgenticRAGOrchestrator = Depends(get_orchestrator),
) -> StreamingResponse:
    """
    Trigger a proactive AI event (Zero-Shot Proactivity).
    The AI will analyze the user's context/memory and decide whether to speak.
    """
    # Security: Use Auth User unless Admin (simplified: just use Auth User for now)
    authenticated_user_id = current_user.get("email") or current_user.get("user_id")
    target_user_id = authenticated_user_id

    # Allow override only if needed (future: RBAC)
    if request_body.user_id and request_body.user_id != authenticated_user_id:
        # Check permissions? For now, strictly verify it matches or is system call.
        # Let's enforce authenticated user for safety unless it's a specific system token (not impl yet).
        logger.warning(
            f"⚠️ Proactive trigger mismatch: Auth={redact_identifier_for_log(authenticated_user_id)}, "
            f"Req={redact_identifier_for_log(request_body.user_id)}. Forcing Auth ID.",
        )
        target_user_id = authenticated_user_id

    correlation_id = getattr(
        http_request.state,
        "correlation_id",
        None,
    ) or http_request.headers.get("X-Correlation-ID", str(uuid.uuid4()))

    logger.info(
        "⚡ [Proactive] Trigger received: %s for %s",
        request_body.event_type,
        redact_identifier_for_log(target_user_id),
    )

    async def event_generator() -> None:
        # Yield initial status
        yield f"data: {json.dumps({'type': 'status', 'data': {'status': 'analyzing_context', 'correlation_id': correlation_id}})}\n\n"

        try:
            async for event in orchestrator.stream_proactive_event(
                user_id=target_user_id,
                event_type=request_body.event_type,
                context_data=request_body.context_data or {},
            ):
                event_json = json.dumps(event)
                yield f"data: {event_json}\n\n"
        except Exception as e:
            logger.error("❌ [Proactive] Stream Error: %s", type(e).__name__)
            yield f"data: {json.dumps({'type': 'error', 'data': {'message': str(e)}})}\n\n"

        yield f"data: {json.dumps({'type': 'done', 'data': None})}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Correlation-ID": correlation_id,
        },
    )


# =============================================================================
# A/B TESTING ENDPOINTS
# =============================================================================


class ABTestFeedbackRequest(BaseModel):
    """Request to record user feedback for A/B testing."""

    query_id: str
    experiment: str
    variant: str
    feedback_type: str  # "thumbs_up", "thumbs_down", "click", "dismiss"
    metadata: dict[str, Any] | None = None


@router.post("/ab-test/feedback")
async def record_ab_test_feedback(
    request: ABTestFeedbackRequest,
    current_user: dict | None = Depends(get_current_user_optional),
) -> dict[str, Any]:
    """
    Record user feedback for A/B testing metrics.

    This endpoint allows the frontend to report user interactions
    (thumbs up/down, clicks) for measuring experiment success.
    """
    user_id = (
        current_user.get("email") or current_user.get("user_id") if current_user else "anonymous"
    )

    ab_manager = get_ab_test_manager()

    # Map feedback type to metric value
    metric_values = {
        "thumbs_up": 1.0,
        "thumbs_down": 0.0,
        "click": 1.0,
        "dismiss": 0.0,
    }

    metric_name = "satisfaction" if request.feedback_type in ["thumbs_up", "thumbs_down"] else "ctr"
    value = metric_values.get(request.feedback_type, 0.0)

    await ab_manager.record_metric(
        experiment=request.experiment,
        variant=request.variant,
        metric=metric_name,
        value=value,
        user_id=user_id,
        query_id=request.query_id,
        metadata=request.metadata,
    )

    return {
        "status": "recorded",
        "query_id": request.query_id,
        "experiment": request.experiment,
        "variant": request.variant,
        "metric": metric_name,
        "value": value,
    }


@router.get("/ab-test/results/{experiment}")
async def get_ab_test_results(
    experiment: str,
    _current_user: dict = Depends(get_current_user),
) -> Any:
    """
    Get A/B test results for a specific experiment.

    Requires authentication. Returns aggregated metrics and
    statistical significance analysis.
    """
    ab_manager = get_ab_test_manager()

    results = await ab_manager.get_experiment_results(experiment)

    if "error" in results:
        raise HTTPException(status_code=404, detail=results["error"])

    return results


@router.get("/ab-test/dashboard")
async def get_ab_test_dashboard(
    _current_user: dict = Depends(get_current_user),
) -> Any:
    """
    Get A/B testing dashboard data.

    Returns overview of all experiments with current status,
    sample sizes, and significance results.
    """
    ab_manager = get_ab_test_manager()

    return await ab_manager.get_dashboard_data()


@router.get("/ab-test/experiments")
async def list_ab_test_experiments(
    _current_user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    """
    List all available A/B test experiments.

    Returns experiment configurations without detailed results.
    """
    ab_manager = get_ab_test_manager()

    return {
        "experiments": ab_manager.list_experiments(),
    }


class ABTestControlRequest(BaseModel):
    """Request to enable/disable an experiment."""

    enabled: bool


@router.post("/ab-test/experiments/{experiment}/control")
async def control_ab_test_experiment(
    experiment: str,
    request: ABTestControlRequest,
    current_user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    """
    Enable or disable an A/B test experiment.

    Requires team member access. Allows starting/stopping experiments.
    """
    # Check if user is a real team member (neither a client nor a service account)
    if not is_human_team_member(current_user.get("role")):
        raise HTTPException(
            status_code=403,
            detail="Only team members can control experiments",
        )

    ab_manager = get_ab_test_manager()

    if request.enabled:
        success = ab_manager.enable_experiment(experiment)
    else:
        success = ab_manager.disable_experiment(experiment)

    if not success:
        raise HTTPException(status_code=404, detail=f"Experiment '{experiment}' not found")

    return {
        "experiment": experiment,
        "enabled": request.enabled,
        "status": "updated",
    }


@router.get("/ab-test/user/{user_id}/exposure")
async def get_user_exposure(
    user_id: str,
    current_user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    """
    Get experiment exposure history for a specific user.

    Useful for debugging and support.
    """
    # Only allow real team members to check other users' exposure
    if not is_human_team_member(current_user.get("role")) and user_id != current_user.get("email"):
        raise HTTPException(
            status_code=403,
            detail="Can only view your own exposure history",
        )

    tracker = get_metrics_tracker()
    exposure = await tracker.get_user_exposure(user_id)

    return {
        "user_id": user_id,
        "exposure": exposure,
    }
