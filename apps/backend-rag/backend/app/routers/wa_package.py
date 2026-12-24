"""
WA codex-route package-build endpoint (BOT-V4 S2, D2).

Eligible channel follow-ups may request extra public sources in parallel.
The optional model controls only which read-only tools and search terms
to try. The deterministic builder still owns primary evidence and sealing.

``POST /api/wa-package/build`` — internal-only, RAG process group. Builds
the deterministic ``ContextPackage`` (D1, ``wa_package_builder.py``) for one
WA turn, or reports the query as unbuildable so the caller routes it to the
Gemini leg (spec §2.2, "unclassifiable -> Gemini leg").

Auth: two layers, neither invented here (S2 cross-family review, finding 7).
``HybridAuthMiddleware`` (``backend/middleware/hybrid_auth.py``) fail-closed
rejects any request without a recognized credential before it reaches this
router, and this path is deliberately NOT in ``PUBLIC_ENDPOINTS``. On top of
that, ``require_internal_caller`` below enforces the per-endpoint SCOPE the
middleware alone cannot: authentication is not authorization, and a portal
user's valid JWT must not be able to drive this internal builder (embedding
+ Qdrant cost on every call). Only the middleware's ``internal`` service
identity (X-Internal-Key) or an ``admin`` may call it.
"""

from __future__ import annotations

import asyncio
import logging
import re
from functools import partial
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import AfterValidator, BaseModel, Field

from backend.app.dependencies import get_orchestrator
from backend.services.integrations.wa_agent import Style
from backend.services.integrations.wa_greeting import match_greeting
from backend.services.integrations.wa_human_handoff import match_human_request
from backend.services.integrations.wa_identity import match_identity_question
from backend.services.rag.agentic import wa_tool_planner
from backend.services.rag.agentic.query_planner import QueryPlanner
from backend.services.rag.agentic.wa_package_builder import (
    PackageUnbuildable,
    build_context_package,
    effective_domain,
    retrieval_query,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/wa-package", tags=["channels", "wa-broker"])


def require_internal_caller(request: Request) -> None:
    """Per-endpoint scope on top of HybridAuthMiddleware's authentication.

    The middleware stores the authenticated identity on ``request.state.user``
    (``hybrid_auth.py``: X-Internal-Key -> role "internal"). Fail-closed: a
    missing/unshaped state (middleware disabled, unexpected wiring) is a 403,
    never a pass.
    """
    user = getattr(request.state, "user", None)
    role = user.get("role") if isinstance(user, dict) else None
    if role not in ("internal", "admin"):
        raise HTTPException(status_code=403, detail="internal callers only")


# The WhatsApp mark for italics. "_" is a letter for a regular expression, so in "_KITAS_" or "_how much is the D12_"
# nobody below found the word: not the price search, not the domain, not the redaction of a passport number. The other
# marks (* ~ `) are not letters. A pair around text only: "file_name", "a_b_c" and "____" stay as they are.
_ITALIC = re.compile(r"(?<![\w@/.])_(?=[^\s_])([^_\n]*(?<!\s))_(?![\w@])")


def _without_italics(text: str) -> str:
    return _ITALIC.sub(r"\1", text)


class WaPackageHistoryMessage(BaseModel):
    # Bounded at the transport (S2 cross-family review, finding 8): an
    # annotation caps nothing — 24 unbounded contents would be parsed,
    # hashed and re-serialized in full. 4096 matches the WA message ceiling.
    role: str = Field(..., max_length=32)
    content: Annotated[str, AfterValidator(_without_italics)] = Field(..., max_length=4096)


class WaPackageBuildRequest(BaseModel):
    query: Annotated[str, AfterValidator(_without_italics)] = Field(
        ..., min_length=1, max_length=4096
    )
    history: list[WaPackageHistoryMessage] = Field(default_factory=list, max_length=24)
    thread_epoch: int
    # Non-authorizing style only. Neither user ids nor contact fields cross this boundary.
    conversation_style: Style | None = None
    confirmed_choice: Literal["onshore", "offshore", "renewal", "work", "investor"] | None = None
    # G-P3 DLP gate: redact history/chunks free-text fields before the
    # package is sealed. Default False preserves the pre-G-P3 contract for
    # any other caller; the codex-bound leg (the only caller today, see
    # wa_codex_leg.py) sends True.
    dlp: bool = False


class WaPackageBuildResponse(BaseModel):
    """Exactly one of `package_wire` / `unbuildable` is populated.

    HTTP 200 either way: an unbuildable intent is a ROUTE decision for the
    worker (send this row to the Gemini leg), not a server error — see
    ``PackageUnbuildable``'s docstring.

    ``package_wire`` is the SEALED ENVELOPE — verbatim the bytes
    ``package_hash`` covers (``ContextPackage.wire_text()``), which is what
    ``offer_job`` must store and the broker verifies. The earlier draft
    returned ``to_payload()`` here, whose own docstring says it is NOT the
    wire format (its 7-key view includes package_hash itself): a consumer
    re-serializing that dict would produce bytes the hash does not cover
    and every broker-side verification would reject a valid package.
    EXACTLY one representation of the sealed fact crosses this contract —
    the wire plus its hash, nothing else. An earlier draft also returned a
    top-level ``evidence_inputs`` copy; the S2 adversarial gate (round 2)
    struck it: an unsealed copy can diverge from the sealed one inside the
    wire and steer the consumer's frozen-evidence abstain verdict with
    values the hash never covered. Consumers parse evidence_inputs OUT OF
    the wire.

    ``reversal_map`` (G-P3) travels ALONGSIDE the sealed wire, never inside
    it: placeholder -> original PII value, populated only when the request
    asked for ``dlp=True`` and the package actually redacted something.
    Absent (None) on every unbuildable response and on any dlp=False build.
    The caller is trusted to keep this local and never persist/log it (see
    `wa_codex_leg._attempt`, the only caller today) — this endpoint does
    not log it either.
    """

    package_wire: str | None = None
    package_hash: str | None = None
    unbuildable: str | None = None
    reversal_map: dict[str, str] | None = None


async def _verified_bot(request: Request) -> bool:
    from backend.app.routers.agentic_rag import _verify_wa_inbox_bot_profile_key

    return await _verify_wa_inbox_bot_profile_key(request)


async def _channel_client(request: Request) -> Any:
    # Reuse the existing ZantaraAIClient for channel routing.
    return getattr(request.app.state, "ai_client", None)


@router.post(
    "/build",
    response_model=WaPackageBuildResponse,
    dependencies=[Depends(require_internal_caller)],
)
async def build_wa_package(
    request: WaPackageBuildRequest,
    orchestrator: Any = Depends(get_orchestrator),
    verified_bot: bool = Depends(_verified_bot),
    planner_client: Any = Depends(_channel_client),
) -> WaPackageBuildResponse:
    """Build the deterministic context package for one WA codex-route turn."""
    optional_deadline = asyncio.get_running_loop().time() + wa_tool_planner.TOTAL_BUDGET
    history = [{"role": m.role, "content": m.content} for m in request.history]
    style = request.conversation_style if verified_bot is True and request.dlp else None
    if request.confirmed_choice and not style:
        raise HTTPException(status_code=403, detail="A verified channel is required")
    # Domain lookup for the curated-QA gate (D3) is a second, cheap call to
    # the same pure heuristic `build_context_package` runs internally — no
    # I/O, <50ms, deterministic for a given query. Duplicating the plan()
    # call here (rather than threading a precomputed plan through
    # `build_context_package`) keeps the domain metadata used below owned
    # by the same heuristic the builder itself runs.
    lookup = retrieval_query(request.query, history)
    plan = QueryPlanner().plan(lookup)

    # Cost guard, not a routing decision (S2 cross-family review, finding
    # 9): a scripted greeting is about to be declared unbuildable by the
    # builder's own gate — prefetching curated-QA for it would spend an
    # embedding + a Qdrant search per "ciao". `match_greeting` — not
    # `plan.domain` — is the authority for that verdict (B2.5 PR-3, ruling
    # d): the planner's cheap keyword heuristic calls some real questions
    # GREETING too (e.g. too long, or under-specified content), and those
    # are NOT unbuildable any more — they build with GENERAL's collections,
    # so skipping their curated-QA prefetch here would silently starve a
    # query the builder is about to answer for real. Same pure function,
    # same query, so this can never disagree with the builder's verdict.
    #
    # Round-1 review cure (Codex + Gemini, converged): the domain passed to
    # `curated_qa_grounding_block` must be `effective_domain` — the SAME
    # single authority `build_context_package` uses to decide what it
    # actually builds with — not the planner's raw (possibly stale)
    # `plan.domain`. For a planner/matcher disagreement, `plan.domain` is
    # still `"greeting"`, which does NOT short-circuit
    # `_inject_curated_qa_grounding` (only `"general"`/falsy do) — passing
    # it spent an embedding + Qdrant search whose hits were then always
    # discarded downstream by that same gate.
    #
    # `match_human_request` (B2.5-2) is the same cost guard, third
    # authority, same order as everywhere else (greeting, then human
    # request, then identity): a human-handoff request is about to be
    # declared unbuildable("human_handoff_domain") below, so prefetching
    # curated-QA evidence for it would spend an embedding + Qdrant search on
    # hits the builder can never use.
    #
    # `match_identity_question` (B2.5-1b) is the same cost guard, same
    # order: an identity question is about to be declared
    # unbuildable("identity_domain") below, so prefetching curated-QA
    # evidence for it would spend an embedding + Qdrant search on hits the
    # builder can never use.
    curated_qa_block: Any = ""
    inputs = None
    if (
        not request.confirmed_choice
        and match_greeting(request.query) is None
        and match_human_request(request.query) is None
        and match_identity_question(request.query) is None
    ):
        domain = effective_domain(lookup, plan).value
        vetted = partial(orchestrator.core.curated_qa_grounding_block, lookup, {"domain": domain})
        # The general gate is local. For a verified specialist query start
        # the vetted lookup alongside the indexes and any optional plan.
        curated_qa_block = vetted if style and domain != "general" else await vetted()
        if (
            style
            and lookup == request.query
            and callable(getattr(planner_client, "chat_async", None))
        ):
            try:
                inputs = wa_tool_planner.planning_input(request.query, history, plan)
            except Exception:
                logger.info("wa_agent: skipping optional routing")

    try:
        kwargs = {
            "query": request.query,
            "history": history,
            "thread_epoch": request.thread_epoch,
            "retriever": orchestrator.core.retriever,
            "curated_qa_block": curated_qa_block,
            "dlp": request.dlp,
            "conversation_style": style,
        }
        if request.confirmed_choice:
            kwargs["confirmed_choice"] = request.confirmed_choice
        if inputs:
            package = await wa_tool_planner.with_tools(
                planner_client, orchestrator.core, inputs, optional_deadline, **kwargs
            )
        else:
            package = await build_context_package(**kwargs)
    except PackageUnbuildable as exc:
        logger.info("wa_package: unbuildable reason=%s", exc.reason)
        return WaPackageBuildResponse(unbuildable=exc.reason)

    return WaPackageBuildResponse(
        package_wire=package.wire_text(),
        package_hash=package.package_hash,
        reversal_map=package.reversal_map or None,
    )
