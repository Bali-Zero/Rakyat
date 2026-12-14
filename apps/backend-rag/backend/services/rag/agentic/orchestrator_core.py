"""
Orchestrator Core - Main Query Processing Coordination

Responsabilità singola: Coordinamento del flusso principale di query processing.
Include:
- Orchestrazione dei moduli specializzati (context, routing, metrics, response)
- Coordinamento ReAct loop execution
- Cache checking
- Entity extraction e KG retrieval
- System prompt building

Questo modulo è il "conductor" che coordina tutti i moduli specializzati.
Mantiene il flusso principale pulito e leggibile (target: 300-400 righe).
"""

import asyncio
import logging
import os
import time
import uuid
from collections.abc import Callable
from dataclasses import replace
from typing import Any

from langsmith import traceable

from backend.app.utils.tracing import set_span_attribute, set_span_status, trace_span
from backend.db.repositories.query_analytics_repository import QueryAnalyticsRepository
from backend.db.repositories.workflow_analytics_repository import WorkflowAnalyticsRepository
from backend.prompts.channel_overlays import apply_channel_overlay
from backend.security.pii_log_identifier import redact_identifier_for_log
from backend.services.common.background import spawn
from backend.services.llm_clients.pricing import TokenUsage
from backend.services.rag.agentic._memory_identity import is_non_personal_memory_identity
from backend.services.rag.agentic.entity_extractor import EntityExtractionService
from backend.services.rag.agentic.fast_answer import try_fast_answer
from backend.services.rag.agentic.llm_gateway import LLMGateway
from backend.services.rag.agentic.memory_handler import MemoryHandler
from backend.services.rag.agentic.orchestrator_context import OrchestratorContextManager
from backend.services.rag.agentic.orchestrator_finalization import (
    FinalizationContext,
    classify_result_origin,
    finalize_core_result,
    is_canonically_finalized,
)
from backend.services.rag.agentic.orchestrator_metrics import OrchestratorMetricsManager
from backend.services.rag.agentic.orchestrator_response import OrchestratorResponseBuilder
from backend.services.rag.agentic.orchestrator_routing import OrchestratorRoutingManager
from backend.services.rag.agentic.prompt_builder import SystemPromptBuilder
from backend.services.rag.agentic.query_gates import QueryGates
from backend.services.rag.agentic.query_helpers import wrap_query_with_language_instruction
from backend.services.rag.agentic.query_planner import QueryPlanner  # GraphRAG v6.0
from backend.services.rag.agentic.reasoning import ReasoningEngine
from backend.services.rag.agentic.schema import (
    AnalyticsReceiptStatus,
    CoreResult,
    ProducerOrigin,
    TrustedBypassReason,
)
from backend.services.rag.agentic.team_crm_tools import is_team_or_creator_profile
from backend.services.rag.crag_router import CRAGRouter
from backend.services.rag.grading import (
    AnswerGrader,
    GradingContext,
    HallucinationGrader,
    PricingGrader,
    ReasoningGrader,
    ReasoningStep,
    RetrievedDoc,
    contains_pricing,
)
from backend.services.rag.grading.hallucination_grader import grade_with_llm_verification
from backend.services.rag.kg_auto_expansion import KGAutoExpansion
from backend.services.rag.kg_enhanced_retrieval import KGEnhancedRetrieval
from backend.services.rag.multi_agent_coordinator import MultiAgentCoordinator, requires_multi_agent
from backend.services.search.semantic_cache import SemanticCache
from backend.services.tools.definitions import AgentState
from backend.services.visa_check.e33_claim_guard import (
    apply_guard_enforcement,
    guard_e33_answer_detailed,
)

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)  # Info level for core orchestration

# Feature flag: USE_QUERY_PLANNER (shadow mode — logs plan but doesn't route)

_USE_QUERY_PLANNER = os.getenv("USE_QUERY_PLANNER", "false").lower() in ("true", "1", "yes")

# Feature flag: ENABLE_GRADING_GATES (GraphRAG 2.0 quality gates)
# When false, graders still run but only LOG results (shadow mode).
# When true, graders can trigger retry/fail-fast actions.
_ENABLE_GRADING_GATES = os.getenv("ENABLE_GRADING_GATES", "false").lower() in ("true", "1", "yes")

# ── SOTA 2026 Multi-Tier Feature Flags ──
_ENABLE_SELF_RAG = os.getenv("ENABLE_SELF_RAG", "false").lower() in ("true", "1", "yes")
_ENABLE_CRAG_ROUTER = os.getenv("ENABLE_CRAG_ROUTER", "false").lower() in ("true", "1", "yes")
_ENABLE_HYDE = os.getenv("ENABLE_HYDE", "false").lower() in ("true", "1", "yes")
# R5 Phase 6: _ENABLE_NLM_ORCHESTRATOR removed — NLM routing decommissioned, Qdrant+KG canonical
_ENABLE_DEEP_RESEARCH = os.getenv("ENABLE_DEEP_RESEARCH", "false").lower() in ("true", "1", "yes")

# E33 Second Home claim-guard enforcement kill-switch (default OFF = today's
# behaviour: violations are logged + a safe fallback note is appended, the
# answer is otherwise untouched). When armed, a violation ALSO sets
# `CoreResult.abstain` — the SAME field the evidence-score label gate uses —
# which routes the answer into the existing abstain/HUMAN_REVIEW path
# (e.g. `wa_inbox_bot.py::generate_bot_reply` parks it for operator
# takeover instead of auto-sending). Deliberately NOT a hard block/rewrite:
# .claude/rules/cicatrix-superscar.md #3 documents eight consecutive guard
# over-match bugs in this repo — a false positive here must degrade to
# "parked for a human", never to a mangled or refused answer. Arm with:
# `fly secrets set E33_CLAIM_GUARD_ENFORCE=true -a nuzantara-rag`.
_E33_CLAIM_GUARD_ENFORCE = os.getenv("E33_CLAIM_GUARD_ENFORCE", "false").lower() in (
    "true",
    "1",
    "yes",
)


def _kg_expansion_allowed(user_id: str | None) -> bool:
    """Whether this turn may feed KG auto-expansion at all.

    Expansion stages entities in the SHARED knowledge graph. Two of its inputs
    can carry the asker's own words: the raw query (its fallback when a turn
    has no source chunks) and tool output that echoes the query back, such as
    the KG tool's "no entity found for <term>", which arrives as a source
    chunk. For an identity that stands for many people (the anonymous blog
    visitor, ``anonymous``, the WA mirror) either one turns one person's words
    into staged global facts that can reach everyone else after promotion.
    Found by the cross-family gates on Rakyat #542 and #545 (2026-11-21).
    A shared identity's turn therefore stages nothing; personal identities
    keep today's behaviour.
    """
    return not is_non_personal_memory_identity(user_id)


def _apply_e33_claim_guard(result: CoreResult) -> None:
    """Wire the E33 claim guard onto ``result`` in place.

    Always: scan, log, and append the safe fallback note on violation (never
    rewrites or removes the model's original text). Additionally, when
    ``_E33_CLAIM_GUARD_ENFORCE`` is armed and a violation fired, route the
    answer into the existing abstain/HUMAN_REVIEW path via ``CoreResult``'s
    own ``abstain``/``abstain_reason`` fields — the same fields the
    evidence-score label gate uses (``orchestrator_response.py``), so
    downstream consumers that already respect ``abstain`` (e.g.
    ``wa_inbox_bot.py::generate_bot_reply``) get real protection for free.

    Extracted as a module-level function (not inlined in
    ``process_query_core``) so it is unit-testable against a bare
    ``CoreResult`` without constructing an ``OrchestratorCore``/``AgentState``
    — see ``test_e33_claim_guard.py::TestApplyE33ClaimGuardCallSite``.
    """
    guard_outcome = guard_e33_answer_detailed(result.answer)
    result.answer = guard_outcome.answer
    new_abstain_reason = apply_guard_enforcement(
        has_violation=guard_outcome.has_violation,
        enforce=_E33_CLAIM_GUARD_ENFORCE,
        existing_abstain_reason=result.abstain_reason,
    )
    if new_abstain_reason is not None:
        result.abstain = True
        result.abstain_reason = new_abstain_reason
        logger.warning(
            "[E33Guard] enforcement armed — routing answer to abstain/HUMAN_REVIEW "
            "(%d violation(s)): %s",
            len(guard_outcome.violations),
            [v.pattern_id for v in guard_outcome.violations],
        )


# SPEC v2 D3-L2 (F1b, 2026-07-17): curated_qa grounding injection.
# NOT verbatim serving — a hit is prepended to the ReAct system context as
# high-priority evidence; the LLM still answers the real question and the
# abstain gate still runs downstream. Default ON, env-flagged off-switch.
_CURATED_QA_INJECTION_ENABLED = os.getenv("CURATED_QA_INJECTION_ENABLED", "true").lower() in (
    "true",
    "1",
    "yes",
)
_CURATED_QA_COLLECTION_NAME = "curated_qa"
_CURATED_QA_TOP_K = 2
# 0.90 raw cosine was calibrated against near-verbatim question matches; real
# paraphrased visa queries score 0.46-0.74 against the stored questions, so
# the gate almost never fired in prod. 0.58 is the calibrated within-domain
# threshold — safe only because injection is now domain-filtered (below).
_CURATED_QA_SCORE_THRESHOLD = float(os.getenv("CURATED_QA_SCORE_THRESHOLD", "0.58"))

# Phase-6 multi-agent coordination — DEFAULT OFF since 2026-07-27.
#
# The branch it guards (see `requires_multi_agent` below in process_query_core)
# returns a CoreResult with a hardcoded `sources=[]`, and returns it BEFORE the
# abstain gate and before the only `_log_query_analytics` call. So its answers
# carry no citations, cannot abstain, and are invisible to `query_analytics` —
# which holds 6771 rows and not one `multi-agent-coordinator` (that measures the
# blindness, not the rarity: the row is never written).
#
# Measured live in prod on 2026-07-27, asking the cost AND timeline of an E23
# KITAS — the exact shape `requires_multi_agent` is built to catch: the reply
# came back `sources=[] context_length=0 evidence_score=0 abstain=false` and
# asserted a government fee reaching "IDR 1.2 billion" beside the real
# PricingTool figure, split the all-inclusive price against the 2026-07-17
# ruling, and invented a 38-60 day phase breakdown matching TimelineAgent's
# prompt template ("1. Document preparation: X days") line for line. With an
# empty grounding block `_synthesize_outputs` degrades to "be specific" and
# nothing on the path can answer "I don't know".
#
# REJECTED ALTERNATIVE (adversarial review, 2026-07-27): gating the branch on a
# non-empty curated_qa hit instead of a flag. It reads as a safety gate but is
# a silent deletion — `research/operations/2026-07-17-full-domain-cache-design.md`
# makes price-adjacent questions ("how much does X cost") explicitly OUT of
# scope for that corpus, so for this branch's own trigger population a curated
# hit is structurally unlikely. Disabling a feature honestly beats disabling it
# by side effect while claiming behaviour is preserved.
#
# Turning this back on is not a flag flip alone: the branch first needs to
# carry a real evidence bundle (its own sources) and pass through the same
# finalization as every other answer, so it can be scored, can abstain, and
# gets logged. Until then the queries fall through to the ReAct loop, which
# retrieves, abstains, and is measured. Set MULTI_AGENT_COORDINATOR_ENABLED=true
# to restore the old behaviour verbatim.
_MULTI_AGENT_COORDINATOR_ENABLED = os.getenv(
    "MULTI_AGENT_COORDINATOR_ENABLED",
    "false",
).strip().lower() in (
    "1",
    "true",
    "yes",
)


_FinalizationAnalyticsClaim = Callable[[], bool]


def _workflow_prose_in_answer(channel: str | None) -> bool:
    """Whether the KG workflow prose may be appended to ``result.answer``.

    Red-team 2026-11-20: 6 of 36 public blog answers ended with the internal
    "## SUGGESTED WORKFLOW (from <subgraph>, confidence: N%)" scaffold. The
    AskZantara widget renders the answer as plain text (whitespace-pre-wrap), so
    visitors saw raw markdown and an internal label. The blog channel therefore
    never gets the prose; the structured ``workflow`` field is unchanged and every
    other channel (and ``channel=None``) keeps the append exactly as before.
    """
    return channel != "blog"


class OrchestratorCore:
    """
    Core orchestrator che coordina il flusso principale di query processing.

    Responsabilità:
    - Coordina context loading
    - Gestisce query gates
    - Coordina routing e ReAct loop
    - Gestisce metrics e response building
    """

    def __init__(
        self,
        llm_gateway: LLMGateway,
        reasoning_engine: ReasoningEngine,
        prompt_builder: SystemPromptBuilder,
        query_gates: QueryGates,
        memory_handler: MemoryHandler,
        context_window_manager: Any,  # ContextWindowManager
        entity_extractor: EntityExtractionService,
        kg_retrieval: KGEnhancedRetrieval | None,
        semantic_cache: SemanticCache | None,
        faq_cache: Any = None,  # NotebookLMCacheService
        db_pool: Any = None,
        kg_langgraph_orchestrator: Any = None,  # KGLangGraphOrchestrator
        nlm_enrichment_service: Any = None,  # R5 Phase 6: DEPRECATED — kept for signature compat
        retriever: Any = None,  # SearchService — used for embedding-based semantic cache
        specialized_service_router: Any = None,  # SpecializedServiceRouter
        nlm_orchestrator: Any = None,  # NLMOrchestrator (SOTA 2026)
        deep_research_dispatcher: Any = None,  # DeepResearchDispatcher (SOTA 2026)
    ) -> None:
        """
        Inizializza OrchestratorCore.

        Args:
            llm_gateway: LLM Gateway per model interactions
            reasoning_engine: ReasoningEngine per ReAct loop
            prompt_builder: SystemPromptBuilder per prompt construction
            query_gates: QueryGates per pre-processing gates
            memory_handler: MemoryHandler per memory operations
            context_window_manager: ContextWindowManager per history management
            entity_extractor: EntityExtractionService per entity extraction
            kg_retrieval: Optional KGEnhancedRetrieval per KG context (legacy)
            semantic_cache: Optional SemanticCache per caching
            faq_cache: Optional NotebookLMCacheService per FAQ caching (exact match)
            db_pool: Optional database pool
            kg_langgraph_orchestrator: Optional KGLangGraphOrchestrator (Phase 3)
            nlm_enrichment_service: Optional NLMEnrichmentService for CAUTIOUS-zone enrichment
            specialized_service_router: Optional SpecializedServiceRouter for complex query routing
        """
        self.llm_gateway = llm_gateway
        self.reasoning_engine = reasoning_engine
        self.prompt_builder = prompt_builder
        self.query_gates = query_gates
        self.entity_extractor = entity_extractor
        self.kg_retrieval = kg_retrieval
        self.semantic_cache = semantic_cache
        self.faq_cache = faq_cache  # FAQ cache (exact match, < 1ms)
        self.kg_langgraph_orchestrator = kg_langgraph_orchestrator  # Phase 3: LangGraph KG
        # R5 Phase 6: nlm_enrichment_service deprecated — arg accepted for compat, not stored
        self.db_pool = db_pool  # Store for later use
        self.retriever = retriever  # SearchService — for embedding-based semantic cache lookup
        self._specialized_router = specialized_service_router  # Complex query fast-path
        self._nlm_orchestrator = nlm_orchestrator  # SOTA 2026: NLM Orchestrator
        self._deep_research_dispatcher = deep_research_dispatcher  # SOTA 2026: Deep Research

        # Initialize specialized managers
        self.context_manager = OrchestratorContextManager(
            memory_handler=memory_handler,
            context_window_manager=context_window_manager,
            db_pool=db_pool,
        )
        self.routing_manager = OrchestratorRoutingManager()
        self.metrics_manager = OrchestratorMetricsManager()
        self.response_builder = OrchestratorResponseBuilder(entity_extractor=entity_extractor)

        # GraphRAG v6.0: Unified Query Planner (shadow mode)
        self._query_planner = QueryPlanner()

        # GraphRAG v6.0: KG Auto-Expansion (quarantine pattern)
        self._kg_auto_expansion: KGAutoExpansion | None = None
        if db_pool:
            try:
                self._kg_auto_expansion = KGAutoExpansion(db_pool=db_pool)
                logger.info("✅ [GraphRAG v6] KGAutoExpansion ready (quarantine pattern)")
            except Exception as e:
                logger.warning("⚠️ [GraphRAG v6] KGAutoExpansion init skipped: %s", e)

        # Phase 6: Multi-Agent Coordinator (lazy-initialized)
        self._multi_agent_coordinator: MultiAgentCoordinator | None = None
        if db_pool or kg_retrieval:
            try:
                self._multi_agent_coordinator = MultiAgentCoordinator(
                    kg_retrieval=kg_retrieval,
                    db_pool=db_pool,
                )
                logger.info("✅ [Phase 6] MultiAgentCoordinator ready")
            except Exception as e:
                logger.warning("⚠️ [Phase 6] MultiAgentCoordinator init skipped: %s", e)

        # R5 Phase 5: SurfaceRouter KG fast-path
        # Post-init injectable (service_initializer sets core._surface_router = surface_router).
        # None = shadow mode: KG routing disabled, falls through to ReAct loop.
        self._surface_router: Any = None

    async def check_faq_cache(
        self,
        query: str,
        extracted_entities: dict[str, Any],
        start_time: float,
    ) -> CoreResult | None:
        """
        Check FAQ cache for exact question match (Redis hash lookup < 1ms).

        FAQ cache is faster than semantic cache (exact match vs vector similarity).
        Covers ~60-80% of common questions with pre-calculated answers.

        DOMAIN-SCOPED (Phase-0 safety rail, FATAL 1 —
        research/operations/2026-07-17-full-domain-cache-design.md §8): the
        harvester now writes FAQ entries under a domain-scoped key
        (notebook_id=domain_scope_id(domain)). Lookup here mirrors that:

        1. Classify the query's domain from `extracted_entities` (same field
           `_inject_curated_qa_grounding` already uses). If the query has no
           concrete domain (missing or DOMAIN_GENERAL), the FAQ cache is
           SKIPPED entirely — there is no domain to scope the key by, and
           generic phrasings ("how long does this take") are exactly the
           near-certain cross-domain collision case FATAL 1 exists to close.
        2. Try the domain-scoped key first.
        3. MIGRATION BRIDGE: if that misses, fall back to the legacy
           UNSCOPED key (pre-Phase-0 entries — e.g. the 216 E33 rows already
           live in prod Redis under the old scheme become unreachable
           otherwise: cold, not wrong). A legacy-key hit is only served when
           its OWN stored `metadata.domain` matches the classified query
           domain; a mismatch is treated as a MISS, logged, and counted —
           never served cross-domain.

        Args:
            query: Query string
            extracted_entities: Entities estratte
            start_time: Timestamp di inizio

        Returns:
            CoreResult se cache hit, None altrimenti
        """
        if not self.faq_cache:
            return None

        domain = (extracted_entities or {}).get("domain")
        classified_domain = (
            domain if domain and domain != EntityExtractionService.DOMAIN_GENERAL else None
        )

        # No classified domain -> no safe key scope to check against. Skip
        # the FAQ cache entirely rather than risk an unscoped cross-domain
        # hit (mirrors the identical precedent in
        # _inject_curated_qa_grounding: "if not domain ... return").
        if classified_domain is None:
            logger.debug('FAQ Cache SKIPPED (no classified domain)')
            from backend.app.metrics import faq_cache_misses_total

            faq_cache_misses_total.inc()
            return None

        try:
            from backend.services.caching.notebooklm_cache_service import domain_scope_id

            cached = await self.faq_cache.get(
                query,
                notebook_id=domain_scope_id(classified_domain),
            )

            if cached is None:
                # Migration bridge: legacy unscoped key (pre-Phase-0 writes).
                legacy = await self.faq_cache.get(query)
                if legacy is not None:
                    stored_domain = legacy.get("metadata", {}).get("domain")
                    if stored_domain == classified_domain:
                        cached = legacy
                    else:
                        logger.warning('FAQ Cache domain-mismatch averted: classified=%r stored=%r; treating as MISS', classified_domain, stored_domain)
                        try:
                            from backend.app.metrics import (
                                faq_cache_domain_mismatch_averted_total,
                            )

                            faq_cache_domain_mismatch_averted_total.labels(
                                classified_domain=classified_domain,
                                stored_domain=stored_domain or "unknown",
                            ).inc()
                        except ImportError:
                            pass

            if cached:
                # Cache HIT! Return instant response
                logger.info('FAQ Cache HIT (< 1ms)')

                # Record metrics
                from backend.app.metrics import faq_cache_hits_total

                faq_cache_hits_total.labels(
                    domain=cached.get("metadata", {}).get("domain", "unknown"),
                ).inc()

                return CoreResult(
                    answer=cached["answer"],
                    sources=[
                        {
                            "type": "faq_cache",
                            "source": cached.get("metadata", {}).get("source", "team_qa"),
                            "domain": cached.get("metadata", {}).get("domain", "unknown"),
                        },
                    ],
                    model_used="faq_cache",
                    entities=extracted_entities,
                    timings={"total": time.time() - start_time, "faq_cache_lookup": 0.001},
                    tools_called=[],
                )
            # Cache MISS - continue to semantic cache / full processing
            logger.debug('FAQ Cache MISS')

            # Record metrics
            from backend.app.metrics import faq_cache_misses_total

            faq_cache_misses_total.inc()

            return None

        except Exception as e:
            logger.warning('⚠️ FAQ Cache error: %s', type(e).__name__)

            # Record error metric
            try:
                from backend.app.metrics import faq_cache_errors_total

                faq_cache_errors_total.inc()
            except ImportError:
                pass

            return None  # Graceful degradation

    async def check_semantic_cache(
        self,
        query: str,
        extracted_entities: dict[str, Any],
        start_time: float,
    ) -> CoreResult | None:
        """
        Check semantic cache per query.

        QW2: Now passes query embedding to enable similarity-based cache lookup
        in addition to exact-match. Embedding is computed via retriever.embedder
        (uses the SearchService LRU embedding cache — no extra OpenAI call if
        the same query was already expanded during this request).

        Args:
            query: Query string
            extracted_entities: Entities estratte
            start_time: Timestamp di inizio

        Returns:
            CoreResult se cache hit, None altrimenti
        """
        if not self.semantic_cache:
            return None

        with trace_span('cache.semantic_check', {'cache_enabled': True}, safe_diagnostics=True):
            try:
                # Compute embedding for similarity-based lookup (uses LRU cache in SearchService)
                query_embedding = None
                if self.retriever and hasattr(self.retriever, "embedder"):
                    try:
                        import numpy as np

                        raw = await self.retriever.embedder.generate_query_embedding(query)
                        if raw:
                            query_embedding = np.array(raw, dtype=np.float32)
                    except Exception as emb_err:
                        logger.debug('Embedding for semantic cache skipped: %s', type(emb_err).__name__)

                cached = await self.semantic_cache.get_cached_result(query, query_embedding)
                if cached:
                    logger.info("✅ [Cache Hit] Returning cached result for query")
                    set_span_attribute("cache_hit", "true")
                    set_span_status("ok")

                    from backend.app.metrics import semantic_cache_hits_total

                    semantic_cache_hits_total.labels(
                        match_type=cached.get("cache_hit", "unknown"),
                    ).inc()

                    cached_result = cached.get("result", cached)
                    answer = cached_result.get("answer", "")
                    sources = cached_result.get("sources", [])

                    return CoreResult(
                        answer=answer,
                        sources=sources,
                        model_used="cache",
                        cache_hit=True,
                        timings={"total": time.time() - start_time},
                        entities=extracted_entities,
                        document_count=len(sources),
                    )
                set_span_attribute("cache_hit", "false")

                from backend.app.metrics import semantic_cache_misses_total

                semantic_cache_misses_total.inc()
            except (KeyError, ValueError, RuntimeError) as e:
                logger.warning('Cache lookup failed: %s', type(e).__name__)
                set_span_status('error', type(e).__name__)

                from backend.app.metrics import semantic_cache_errors_total

                semantic_cache_errors_total.inc()

        return None

    async def _inject_curated_qa_grounding(
        self,
        query: str,
        extracted_entities: dict[str, Any] | None = None,
    ) -> str:
        """D3-L2 (SPEC v2, F1b): grounding injection from the curated_qa collection.

        This is NOT verbatim serving. On a high-confidence hit (score >=
        _CURATED_QA_SCORE_THRESHOLD) the pre-vetted answer is formatted as a
        tagged evidence block and returned for the CALLER to prepend to the
        ReAct system context — the LLM still reasons over and answers the
        real question, and the abstain gate still runs on its output. This
        method never returns an answer directly and never short-circuits the
        query pipeline.

        Injection is DOMAIN-GATED: with the score threshold alone, cosine
        similarity overlaps enough across domains that a query in one domain
        (e.g. "register a PT PMA company") can score above threshold against a
        curated_qa entry from an unrelated domain (e.g. a visa Q&A) — polluting
        the answer with irrelevant evidence. So we only inject when the query
        has a concrete, classified domain AND each retrieved hit's own `domain`
        tag matches it (the per-hit recheck below). The gate is applied on the
        retrieved hits rather than as a Qdrant `filter` argument on purpose —
        see the search_collection call for why passing a filter there is a trap.

        Injection is also STALENESS-GATED (Phase-0 safety rail, MAJOR 7/8):
        each hit's `active` metadata field is rechecked per-hit alongside
        the domain tag — a point flagged `active=False` (TTL-expired at
        harvest time, or quarantined by curated_qa_regen_trigger.py after a
        regulatory-delta match) is excluded even if it clears score AND
        domain. Missing `active` (a point written before this rail existed)
        defaults to included, never silently dropped.

        Defensive by design: any failure (Qdrant down, malformed payload,
        missing retriever) is logged and degrades to "" (no injection) —
        this step must never break the main query path.

        Args:
            query: The user's query (embedded and searched verbatim against
                the curated_qa collection).
            extracted_entities: Output of EntityExtractionService.extract_entities()
                for this query, used to read the classified `domain`.

        Returns:
            A formatted evidence-block string ready to append to
            `system_context_for_prompt`, or "" if disabled/no domain/no
            qualifying hit/error.
        """
        if not _CURATED_QA_INJECTION_ENABLED or not self.retriever:
            return ""

        domain = (extracted_entities or {}).get("domain")
        # Never inject cross-domain: an unclassified/general query has no
        # curated_qa domain to filter on, and all-domain cosine overlap at
        # the calibrated threshold would pollute unrelated answers.
        if not domain or domain == EntityExtractionService.DOMAIN_GENERAL:
            return ""

        try:
            # NO Qdrant-level domain filter here (root-caused 2026-07-18):
            # search_collection() feeds `filter` through SearchService ->
            # _convert_filter_to_qdrant_format, which expects the SIMPLIFIED
            # {field: value} shape and re-wraps anything else. A Qdrant-native
            # {"must": [{"key": "domain", ...}]} filter got mangled into a
            # condition on a field literally named "must" -> Qdrant HTTP 400
            # ("Expected some form of condition"); even the simplified
            # {"domain": domain} form emits an unindexed `metadata.domain` term
            # -> HTTP 400. Either way the whole search died, so curated_qa
            # injection NEVER fired in prod (dead since F1b/#2588; #2684's
            # "domain filter" only reinforced the trap). The per-hit
            # `hit_domain != domain` recheck below is the real, sufficient
            # domain gate: every curated_qa point carries a top-level `domain`,
            # so an off-domain query retrieves only same-store hits and discards
            # any whose tag doesn't match -> "" (no cross-domain pollution).
            search_result = await self.retriever.search_collection(
                query=query,
                collection_name=_CURATED_QA_COLLECTION_NAME,
                limit=_CURATED_QA_TOP_K,
            )
            if not isinstance(search_result, dict):
                # Defensive: search_collection's real contract returns a plain
                # dict ({"results": [...], ...}); anything else (including a
                # not-yet-awaited object from an under-specced test double) is
                # treated as a miss rather than risking a sync .get() call on
                # something that expects to be awaited.
                return ""

            blocks: list[str] = []
            injected_refs: list[str] = []
            for hit in search_result.get("results", []):
                if not isinstance(hit, dict):
                    continue
                if hit.get("score", 0.0) < _CURATED_QA_SCORE_THRESHOLD:
                    continue
                metadata = hit.get("metadata") or {}
                # PRIMARY domain gate (there is no Qdrant-level filter — see the
                # search_collection call above): inject a hit ONLY when its own
                # `domain` tag equals the query's classified domain. This is what
                # prevents cross-domain pollution (scar family #3). A hit with a
                # missing/blank/mismatched domain tag is skipped conservatively —
                # every real curated_qa point carries an explicit domain.
                hit_domain = metadata.get("domain")
                if hit_domain != domain:
                    continue
                # Staleness rail (Phase-0 safety rail, MAJOR 7/8): a row
                # written before its TTL expired is still "active" in
                # Qdrant (points are never auto-expired the way Redis keys
                # are), and curated_qa_regen_trigger.py flips this to False
                # on a regulatory-delta match — folding that quarantine
                # signal into the SAME field the class-based-TTL rail
                # writes (rather than a second regulatory_flagged
                # special-case here). Default True (missing field = a
                # pre-Phase-0 point written before this rail existed —
                # treated as active, not silently dropped).
                if metadata.get("active", True) is False:
                    continue
                answer = metadata.get("answer")
                if not answer:
                    # Question-only seeds (prewarm/golden) must never reach
                    # here (the harvester skips them for the Qdrant sink too),
                    # but skip defensively rather than inject an empty block.
                    continue
                # `source_ref` is INTERNAL PROVENANCE and deliberately does NOT
                # go into the prompt. It used to: the label read
                # `[CURATED {source_ref} {source_date}]`, and since
                # `zantara_core.py` orders the model to cite its source
                # ("📜 Sumber: [Nama Peraturan], Pasal [X]"), the model
                # obediently cited what it had been handed. Measured live on
                # 2026-08-11: four of eight probed answers printed
                # `📜 Sumber: … ; CURATED FINAL-v2.md#Q7` to the client — an
                # internal repo artifact offered as a legal source.
                #
                # It is not a corner case. Scrolled the whole live collection:
                # **808 of 808** points carry an internal-looking `source_ref`
                # (`FINAL.md#Q1` … `#Q14`, 456 distinct) and ZERO carry a
                # citable regulation name. So there is nothing here a client
                # may ever see, and removing it loses no citation — the
                # regulation the answer rests on is named inside `answer`
                # itself, which is what the model should cite.
                #
                # It goes to the log instead, where provenance actually gets
                # used (debugging "which vetted row produced this answer").
                source_ref = metadata.get("source_ref", "unknown")
                source_date = metadata.get("source_date", "unknown")
                injected_refs.append(str(source_ref))
                blocks.append(f"[CURATED · vetted {source_date}]\n{answer}")

            if not blocks:
                return ""

            try:
                from backend.app.metrics import curated_qa_injections_total

                curated_qa_injections_total.inc()
            except ImportError:
                pass

            logger.info(
                "✅ [CuratedQA] Injected %d curated evidence block(s) for query (refs: %s)",
                len(blocks),
                ", ".join(injected_refs),
            )
            return (
                "\n\n--- CURATED KNOWLEDGE (high-priority, pre-vetted evidence) ---\n"
                # Second line of defence, and the reason it is phrased as a
                # prohibition rather than a description: the blocks below no
                # longer CONTAIN an internal identifier, so the only thing left
                # for the model to mistake for a source is the `[CURATED …]`
                # marker itself. Say so once here rather than per block.
                "These are internal pre-vetted answers, not published sources. "
                "Never cite this section, the word CURATED, or any marker from "
                "it — cite only the regulation named inside the text.\n"
                + "\n\n".join(blocks)
            )
        except Exception as e:
            logger.warning('⚠️ [CuratedQA] Grounding injection failed (continuing without): %s', type(e).__name__)
            return ""

    async def curated_qa_grounding_block(
        self,
        query: str,
        extracted_entities: dict[str, Any] | None = None,
    ) -> str:
        """Public passthrough to `_inject_curated_qa_grounding` (BOT-V4 S2, D3).

        Exists so the WA codex-route package builder
        (`wa_package_builder.build_context_package`) reuses the SAME
        domain-gated, staleness-gated curated_qa injection logic instead of a
        drifting copy — a caller outside this class cannot reach the
        underscore-prefixed method directly. Behavior-neutral: this does not
        touch `_inject_curated_qa_grounding` itself.
        """
        return await self._inject_curated_qa_grounding(query, extracted_entities)

    async def extract_entities_and_kg_context(
        self,
        query: str,
        user_context: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any], str, dict | None]:
        """
        Estrae entities e KG context per query.

        OPTIMIZED (Phase 1.2): Entity extraction e KG retrieval sono eseguiti in PARALLEL
        usando asyncio.gather per ~100-200ms latency reduction.

        Phase 3: Added KGLangGraphOrchestrator as optional third parallel task.

        Args:
            query: Query string
            user_context: Optional user context (for KGLangGraph)

        Returns:
            Tuple di (extracted_entities, system_context_for_prompt, langgraph_workflow_or_none)
        """
        start_time = time.time()

        # 🚀 PARALLEL EXECUTION: Entity Extraction + KG Retrieval + LangGraph (Phase 3)
        # These three operations are independent and can run concurrently
        async def _extract_entities_task() -> Any:
            """Entity extraction task"""
            with trace_span('entity.extraction', {'query_length': len(query)}, safe_diagnostics=True):
                entities = await self.entity_extractor.extract_entities(query)
                if any(entities.values()):
                    logger.info('Entity extraction completed')
                set_span_status("ok")
                return entities

        async def _fetch_kg_context_task() -> None:
            """KG retrieval task (legacy)"""
            if not self.kg_retrieval:
                return None

            try:
                kg_context = await self.kg_retrieval.get_context_for_query(query, max_depth=1)
                if kg_context and kg_context.graph_summary:
                    logger.info(
                        f"🔗 [KG Legacy] Added {len(kg_context.entities_found)} entities, "
                        f"{len(kg_context.relationships)} relationships to context",
                    )
                return kg_context
            except Exception as e:
                logger.warning('⚠️ [KG Legacy] Failed to get graph context: %s', type(e).__name__)
                return None

        async def _fetch_langgraph_workflow_task() -> None:
            """KGLangGraphOrchestrator task (Phase 3)"""
            if not self.kg_langgraph_orchestrator:
                logger.warning(
                    "🔀 [KG LangGraph] DISABLED: Orchestrator not initialized (ENABLE_KG_LANGGRAPH=false or db_pool missing)",
                )
                return None
            logger.info("🔀 [KG LangGraph] ENABLED: Starting workflow synthesis...")

            try:
                with trace_span('kg.langgraph', {'query_length': len(query)}, safe_diagnostics=True):
                    # Initialize orchestrator if needed
                    if (
                        not hasattr(self.kg_langgraph_orchestrator, "app")
                        or self.kg_langgraph_orchestrator.app is None
                    ):
                        await self.kg_langgraph_orchestrator.initialize()

                    # Execute LangGraph workflow
                    result = await self.kg_langgraph_orchestrator.query(
                        query=query,
                        user_context=user_context or {},
                    )

                    if result and result.get("workflow"):
                        workflow = result["workflow"]
                        logger.info('KG LangGraph workflow synthesized (%s steps)', len(workflow.get('steps', [])))
                        set_span_attribute("workflow_steps", len(workflow.get("steps", [])))
                        set_span_status("ok")

                    return result
            except Exception as e:
                logger.warning('⚠️ [KG LangGraph] Failed to synthesize workflow: %s', type(e).__name__)
                set_span_status('error', type(e).__name__)
                return None

        # Execute all three tasks in parallel
        entity_start = time.time()
        kg_start = time.time()
        langgraph_start = time.time()

        extracted_entities, kg_context, langgraph_result = await asyncio.gather(
            _extract_entities_task(),
            _fetch_kg_context_task(),
            _fetch_langgraph_workflow_task(),
            return_exceptions=True,  # Don't fail if one task fails
        )

        parallel_time = time.time() - start_time

        # Handle entity extraction result
        if isinstance(extracted_entities, Exception):
            logger.error('Entity extraction failed: %s', type(extracted_entities).__name__)
            extracted_entities = {}
        else:
            entity_time = time.time() - entity_start
            logger.info(f"⏱️  [Orchestrator] Entity extraction: {entity_time:.3f}s")

        # Handle KG context result (legacy)
        if isinstance(kg_context, Exception):
            logger.error('KG retrieval failed: %s', type(kg_context).__name__)
            kg_context = None
        elif kg_context:
            kg_time = time.time() - kg_start
            logger.info(f"⏱️  [Orchestrator] KG retrieval: {kg_time:.3f}s")

        # Handle LangGraph result (Phase 3)
        if isinstance(langgraph_result, Exception):
            logger.error('KG LangGraph failed: %s', type(langgraph_result).__name__)
            langgraph_result = None
        elif langgraph_result:
            langgraph_time = time.time() - langgraph_start
            logger.info(f"⏱️  [Orchestrator] KG LangGraph: {langgraph_time:.3f}s")

        # Build system context with entities
        system_context_for_prompt = ""
        if any(extracted_entities.values()):
            system_context_for_prompt = (
                f"\nKNOWN ENTITIES (Use strict filtering if possible): {extracted_entities}"
            )

        # Add KG context if available (legacy)
        if kg_context and kg_context.graph_summary:
            system_context_for_prompt += "\n" + kg_context.graph_summary

        # Add LangGraph workflow if available (Phase 3)
        if langgraph_result and langgraph_result.get("workflow"):
            workflow = langgraph_result["workflow"]
            workflow_str = self._format_workflow_for_prompt(workflow)
            system_context_for_prompt += "\n" + workflow_str

            # Phase 4: Track workflow generation (fire-and-forget)
            spawn(
                self._track_workflow(
                    query=query,
                    workflow=workflow,
                    execution_time_ms=int((time.time() - langgraph_start) * 1000),
                ),
                name="orchestrator_track_workflow",
            )

        total_time = time.time() - start_time

        # Log parallel execution summary
        if (
            not isinstance(extracted_entities, Exception)
            and not isinstance(kg_context, Exception)
            and not isinstance(langgraph_result, Exception)
        ):
            entity_time_actual = time.time() - entity_start
            kg_time_actual = time.time() - kg_start if kg_context else 0.0
            langgraph_time_actual = time.time() - langgraph_start if langgraph_result else 0.0
            estimated_sequential_time = entity_time_actual + kg_time_actual + langgraph_time_actual
            speedup = max(0, estimated_sequential_time - parallel_time)
            logger.info(
                f"⚡ [Orchestrator] PARALLEL Entity+KG+LangGraph completed in {total_time:.3f}s "
                f"(Entity: {entity_time_actual:.3f}s, KG: {kg_time_actual:.3f}s, LangGraph: {langgraph_time_actual:.3f}s, "
                f"speedup: ~{speedup:.3f}s vs sequential ~{estimated_sequential_time:.3f}s)",
            )

        # Extract workflow dict for direct answer injection
        workflow_result = None
        if (
            langgraph_result
            and isinstance(langgraph_result, dict)
            and langgraph_result.get("workflow")
        ):
            workflow_result = langgraph_result["workflow"]

        return extracted_entities, system_context_for_prompt, workflow_result

    def _format_workflow_for_prompt(self, workflow: dict) -> str:
        """
        Format LangGraph workflow for system prompt.

        Includes confidence breakdown when available (Phase 2).

        Args:
            workflow: Workflow dict from KGLangGraphOrchestrator

        Returns:
            Formatted workflow string for prompt
        """
        workflow_type = workflow.get("type", "workflow")
        workflow_name = workflow.get("name", "Unknown Workflow")
        steps = workflow.get("steps", [])
        source = workflow.get("source", "unknown")
        confidence = workflow.get("confidence", 0.0)
        breakdown = workflow.get("confidence_breakdown")

        formatted = f"\n## SUGGESTED WORKFLOW (from {source}, confidence: {confidence:.0%})"
        formatted += f"\n**{workflow_name}** ({workflow_type}):\n"

        for step_data in steps:
            step_num = step_data.get("step", "?")
            action = step_data.get("action", "Unknown action")

            formatted += f"\n{step_num}. {action}"

            # Add details if available
            details = step_data.get("details")
            if details and isinstance(details, dict):
                if "requirement" in details:
                    formatted += f" ({details['requirement']})"
                elif "location" in details:
                    formatted += f" (Location: {details['location']})"
                elif "processing_time" in details:
                    formatted += f" (Processing: {details['processing_time']})"

        # Phase 2: Confidence breakdown
        if breakdown:
            warning_level = breakdown.get("warning_level", "unknown")
            warning_message = breakdown.get("warning_message", "")
            source_count = breakdown.get("unique_source_count", 0)
            rel_strength = breakdown.get("relationship_strength_avg", 0.0)

            formatted += f"\n\n**Confidence**: {warning_level} — {source_count} source(s), relationship strength {rel_strength:.0%}"

            if warning_level in ("low", "very_low"):
                formatted += f"\nWARNING: {warning_message}"

        formatted += "\n\nIMPORTANT: This is a suggested workflow. Always verify current requirements with the user."

        return formatted

    async def _track_workflow(
        self,
        query: str,
        workflow: dict,
        execution_time_ms: int | None = None,
        user_email: str | None = None,
    ) -> None:
        """
        Track workflow generation to workflow_analytics (fire-and-forget).

        Args:
            query: Original user query
            workflow: Workflow dict from KGLangGraphOrchestrator
            execution_time_ms: Time taken to generate workflow
            user_email: Optional user email
        """
        if not self.db_pool:
            return

        try:
            repo = WorkflowAnalyticsRepository(self.db_pool)
            steps = workflow.get("steps", [])
            workflow_id = f"wf-{uuid.uuid4().hex[:12]}"

            await repo.log_workflow(
                workflow_id=workflow_id,
                query=query,
                user_email=user_email,
                workflow_type=workflow.get("type"),
                workflow_name=workflow.get("name"),
                steps_count=len(steps),
                steps_json=steps,
                source=workflow.get("source", "kg_langgraph"),
                confidence=workflow.get("confidence", 0.0),
                execution_time_ms=execution_time_ms,
            )
        except Exception as e:
            logger.warning('Failed to track workflow analytics: %s', type(e).__name__)

    # ------------------------------------------------------------------
    # R5 Phase 5: KG fast-path
    # ------------------------------------------------------------------

    async def _try_kg_fast_path(
        self,
        query: str,
        user_context: dict[str, Any],
        extracted_entities: dict[str, Any],
        start_time: float,
    ) -> CoreResult | None:
        """Route to KGLangGraphOrchestrator when SurfaceRouter decides KG surface.

        Return a graph answer on a hit. A miss continues through document search.
        Failures degrade gracefully (return None) per Symbiosis Law 4.
        """
        if self._surface_router is None or self.kg_langgraph_orchestrator is None:
            return None

        try:
            decision = self._surface_router.decide(query)
        except Exception as exc:
            logger.warning('⚠️ [R5 KG] SurfaceRouter.decide failed: %s', type(exc).__name__)
            return None

        if not decision.is_kg_surface:
            return None

        logger.info(
            "🔀 [R5 KG] Fast-path activated: surface=kg, confidence=%.2f",
            decision.confidence,
        )

        try:
            if (
                not hasattr(self.kg_langgraph_orchestrator, "app")
                or self.kg_langgraph_orchestrator.app is None
            ):
                await self.kg_langgraph_orchestrator.initialize()

            kg_result = await self.kg_langgraph_orchestrator.query(
                query=query,
                user_context=user_context,
            )
        except Exception as exc:
            logger.warning('⚠️ [R5 KG] KGLangGraphOrchestrator.query failed: %s — falling through to ReAct', type(exc).__name__)
            return None

        # A completed traversal can return a nonempty state with no answer.
        # Only render a workflow if it actually has actions for the user.
        if not isinstance(kg_result, dict) or kg_result.get("error"):
            return None

        answer_parts: list[str] = []
        workflow = kg_result.get("workflow")
        steps = workflow.get("steps") if isinstance(workflow, dict) else None
        if (
            isinstance(steps, list)
            and steps
            and all(
                isinstance(step, dict)
                and isinstance(step.get("action"), str)
                and step["action"].strip()
                for step in steps
            )
        ):
            try:
                answer_parts.append(self._format_workflow_for_prompt(workflow))
            except (AttributeError, TypeError, ValueError):
                logger.warning("KG workflow could not be rendered, falling back to document search")
                return None
        reasoning = kg_result.get("reasoning")
        if isinstance(reasoning, str) and reasoning.strip():
            answer_parts.append(reasoning)
        if not answer_parts:
            return None
        answer = "\n\n".join(answer_parts)

        sources = [
            {
                "type": "kg",
                "source": "neo4j_knowledge_graph",
                "domain": "kg",
                "surface": "kg",
            }
        ]
        if kg_result.get("evidence"):
            for ev in kg_result["evidence"]:
                sources.append({"type": "kg", "source": "neo4j_kg_entity", **ev})

        return CoreResult(
            answer=answer,
            sources=sources,
            model_used="kg_langgraph",
            entities=extracted_entities,
            timings={"total": time.time() - start_time, "kg_fast_path": time.time() - start_time},
            tools_called=["kg_langgraph"],
        )

    @traceable(run_type="chain", name="ReAct Loop", tags=["nuzantara", "react"])
    async def execute_react_loop(
        self,
        state: AgentState,
        chat: Any,
        system_prompt: str,
        query: str,
        user_id: str,
        model_tier: str,
        tool_execution_counter: dict[str, int],
    ) -> tuple[AgentState, str, TokenUsage, float]:
        """
        Esegue ReAct loop per query processing.

        Args:
            state: AgentState inizializzato
            chat: Chat session
            system_prompt: System prompt completo
            query: Query originale
            user_id: User ID
            model_tier: Model tier selezionato
            tool_execution_counter: Counter per tool executions

        Returns:
            Tuple di (state, model_used_name, token_usage, reasoning_duration)
        """
        with trace_span('react.loop', {'model_tier': model_tier, 'user_id': redact_identifier_for_log(user_id), 'query_length': len(query)}, safe_diagnostics=True):
            try:
                loop_start = time.time()
                (
                    state,
                    model_used_name,
                    _conversation_messages,
                    token_usage,
                ) = await self.reasoning_engine.execute_react_loop(
                    state=state,
                    llm_gateway=self.llm_gateway,
                    chat=chat,
                    initial_prompt=wrap_query_with_language_instruction(query),
                    system_prompt=system_prompt,
                    query=query,
                    user_id=user_id,
                    model_tier=model_tier,
                    tool_execution_counter=tool_execution_counter,
                )
                loop_duration = time.time() - loop_start

                set_span_attribute("model_used", model_used_name)
                set_span_attribute("steps_count", len(state.steps))
                set_span_attribute("tools_executed", tool_execution_counter["count"])
                set_span_status("ok")

                return state, model_used_name, token_usage, loop_duration
            except (RuntimeError, ValueError, TimeoutError) as react_error:
                # Specific error types from ReAct loop execution
                logger.error('❌ ReAct loop failed: %s', type(react_error).__name__)
                set_span_status('error', type(react_error).__name__)
                raise
            except Exception as unexpected_error:
                # Catch-all for unexpected errors with detailed logging
                logger.critical('🚨 Unexpected error in ReAct loop: %s', type(unexpected_error).__name__, extra={'error_type': type(unexpected_error).__name__})
                set_span_status("error", f"unexpected:{type(unexpected_error).__name__}")
                raise RuntimeError('ReAct loop failed.') from unexpected_error

    async def finalize_result(
        self,
        result: CoreResult,
    ) -> CoreResult:
        """Purely recompute shadow metadata; never perform or schedule I/O."""
        if is_canonically_finalized(result):
            return result
        producer_origin, trusted_bypass_reason = classify_result_origin(result)

        return finalize_core_result(
            result,
            producer_origin=producer_origin,
            trusted_bypass_reason=trusted_bypass_reason,
            analytics_receipt=AnalyticsReceiptStatus.SKIPPED,
        )

    def _claim_execution_analytics_receipt(
        self,
        context: FinalizationContext,
        *,
        query: str,
        user_id: str | None,
        session_id: str | None,
        claim_analytics: _FinalizationAnalyticsClaim,
    ) -> AnalyticsReceiptStatus:
        """Consume one invocation-local capability and return its receipt."""
        if not claim_analytics():
            raise RuntimeError("finalization analytics capability already consumed or invalid")

        # ReAct and fast-answer already awaited the canonical repository call. Their receipt is
        # accepted only from the matching private producer context, never public
        # model fields or another producer. A missing/impossible scheduled
        # state is fail-visible and never triggers a second write.
        if context.producer_origin in {
            ProducerOrigin.REACT_PIPELINE,
            ProducerOrigin.FAST_ANSWER,
        }:
            if isinstance(
                context.analytics_receipt, AnalyticsReceiptStatus
            ) and context.analytics_receipt in {
                AnalyticsReceiptStatus.WRITTEN,
                AnalyticsReceiptStatus.SKIPPED,
                AnalyticsReceiptStatus.FAILED,
            }:
                return context.analytics_receipt
            return AnalyticsReceiptStatus.FAILED

        if not self.db_pool:
            return AnalyticsReceiptStatus.SKIPPED

        result = context.result
        try:
            sources = list(result.sources)
            timings = dict(result.timings)
            collections_used = {
                str(source.get("collection") or source.get("source"))
                for source in sources
                if isinstance(source, dict) and (source.get("collection") or source.get("source"))
            }
            token_usage = TokenUsage(
                prompt_tokens=result.prompt_tokens,
                completion_tokens=result.completion_tokens,
                model=result.model_used or "unknown",
                cost_usd=result.cost_usd,
            )
            analytics_work = self._log_query_analytics(
                query=query,
                user_id=user_id,
                session_id=session_id,
                collections_used=collections_used,
                sources=sources,
                model_used=result.model_used or "unknown",
                token_usage=token_usage,
                timings=timings,
                response_generated=bool(result.answer) and not result.abstain,
                response_text=result.answer,
            )
            try:
                spawn(
                    analytics_work,
                    name="orchestrator_finalization_analytics",
                )
            except Exception:
                analytics_work.close()
                raise
        except Exception:
            logger.warning('Finalization analytics scheduling failed before background execution')
            return AnalyticsReceiptStatus.FAILED
        return AnalyticsReceiptStatus.SCHEDULED

    def _finalize_process_context(
        self,
        context: FinalizationContext,
        *,
        query: str,
        user_id: str | None,
        session_id: str | None,
        claim_analytics: _FinalizationAnalyticsClaim,
    ) -> CoreResult:
        """Finalize one canonical execution with its single-use authority."""
        analytics_receipt = self._claim_execution_analytics_receipt(
            context,
            query=query,
            user_id=user_id,
            session_id=session_id,
            claim_analytics=claim_analytics,
        )
        return finalize_core_result(
            context.result,
            producer_origin=context.producer_origin,
            trusted_bypass_reason=context.trusted_bypass_reason,
            analytics_receipt=analytics_receipt,
        )

    @traceable(run_type="chain", name="Agentic RAG Query", tags=["nuzantara", "rag", "production"])
    async def process_query_core(
        self,
        query: str,
        user_id: str | None,
        conversation_history: list[dict] | None,
        start_time: float,
        session_id: str | None = None,
        tool_execution_counter: dict[str, int] | None = None,
        profile: dict[str, Any] | None = None,
        max_steps: int | None = None,
        agent_role: Any | None = None,
        memory_subject: str | None = None,
        channel: str | None = None,
    ) -> CoreResult:
        """Run the core pipeline and cross the shared finalization boundary."""
        analytics_claimed = False

        def _claim_finalization_analytics_once() -> bool:
            # This lexical capability cannot be reconstructed by copying or
            # serialization: function copies share this invocation's cell and
            # local closures are deliberately not pickleable.
            nonlocal analytics_claimed
            if analytics_claimed:
                return False
            analytics_claimed = True
            return True

        context = await self._process_query_core_unfinalized(
            query=query,
            user_id=user_id,
            conversation_history=conversation_history,
            start_time=start_time,
            session_id=session_id,
            tool_execution_counter=tool_execution_counter,
            profile=profile,
            max_steps=max_steps,
            agent_role=agent_role,
            memory_subject=memory_subject,
            channel=channel,
        )
        return self._finalize_process_context(
            context,
            query=query,
            user_id=user_id,
            session_id=session_id,
            claim_analytics=_claim_finalization_analytics_once,
        )

    async def _process_query_core_unfinalized(
        self,
        query: str,
        user_id: str | None,
        conversation_history: list[dict] | None,
        start_time: float,
        session_id: str | None = None,
        tool_execution_counter: dict[str, int] | None = None,
        profile: dict[str, Any] | None = None,
        max_steps: int | None = None,
        agent_role: Any | None = None,
        memory_subject: str | None = None,
        channel: str | None = None,
    ) -> FinalizationContext:
        """
        Unfinalized implementation; only ``process_query_core`` may call it.

        Questo è il metodo principale che orchestra tutto il flusso:
        1. Load context + Extract Entities/KG (PARALLEL)
        2. Check gates
        3. Check cache
        4. Route query
        5. Execute ReAct loop
        6. Build response
        7. Record metrics

        Args:
            query: Query string
            user_id: User ID (può essere None)
            conversation_history: Optional conversation history
            start_time: Timestamp di inizio
            session_id: Optional session ID
            tool_execution_counter: Optional tool execution counter
            profile: Optional caller-supplied profile override (WA
                team-assistant V1). Merged on top of whatever
                prepare_query_context()'s DB-keyed lookup found — the
                caller's fields win on key conflicts. None (every caller
                except the WA bot today) is a complete no-op.
            agent_role: T4 unified principal (2026-07-25). The caller's
                `AgentRole` (from `team_agent_config`), stamped onto
                `state.agent_role` below — the SAME field
                `_prepare_react_loop` already stamps for the
                workspace-stream path, and the only field
                `tool_authorizer.py` reads for RBAC. None (every caller
                except an authenticated/trusted principal) is a complete
                no-op — the authorizer's own backward-compat passthrough
                fires exactly as before this parameter existed.
            memory_subject: W-1 follow-up to P0-MEM (2026-07-27). Server-
                derived per-sender pseudonymous subject for the trusted
                WhatsApp bot (`_memory_identity.derive_wa_memory_subject`).
                Forwarded to `prepare_query_context` for the FACTS read, and
                further down to the memory SAVE at the end of this method —
                one value, two chokepoints, never re-derived. None (every
                caller except the trusted WA bot with the salt provisioned)
                is a complete no-op.

        Returns:
            CoreResult completo
        """
        if tool_execution_counter is None:
            tool_execution_counter = {"count": 0}

        # 1. Load context and Extract Entities/KG in PARALLEL
        # This reduces TTFT by overlapping DB calls with NLP/Graph calls
        (
            user_context,
            optimized_history,
            extracted_entities,
            system_context_for_prompt,
            langgraph_workflow,
        ) = await self.prepare_query_context(
            query=query,
            user_id=user_id,
            conversation_history=conversation_history,
            session_id=session_id,
            memory_subject=memory_subject,
        )

        # 1a2. WA team-assistant V1: merge a caller-supplied profile override
        # on top of the DB-keyed profile lookup above. For WA senders,
        # user_id is "whatsapp_<phone>" — prepare_query_context's DB lookup
        # never finds a row for that key, so this is normally a full
        # replacement, not a partial merge; written as a merge so a future
        # caller with a *real* user_id and a partial override still gets
        # sane behavior (override fields win).
        if profile:
            user_context["profile"] = {**(user_context.get("profile") or {}), **profile}

        # 1b. [GraphRAG v6 → SOTA 2026] QueryPlanner
        # Active mode: produces QueryPlan consumed by CRAG Router.
        # Shadow mode: logs plan but doesn't route (backward-compatible).
        query_plan = None
        if self._query_planner:
            if _USE_QUERY_PLANNER:
                query_plan = self._query_planner.plan(query, user_context)
                # 1c. [SOTA 2026] CRAG Router — conditional tier activation
                if _ENABLE_CRAG_ROUTER and query_plan:
                    _crag_router = CRAGRouter(
                        enable_hyde=_ENABLE_HYDE,
                        enable_nlm_orchestrator=False,  # R5 Phase 6: NLM decommissioned
                        enable_deep_research=_ENABLE_DEEP_RESEARCH,
                    )
                    _crag_router.route(query_plan)
            else:
                spawn(
                    self._run_query_planner_shadow(query, user_context),
                    name="orchestrator_query_planner_shadow",
                )

        # 2. Check gates (security, greeting, etc.)
        gate_result = self.query_gates.run_all_gates(
            query=query,
            user_context=user_context,
            conversation_history=optimized_history,
        )
        if gate_result.triggered:
            return FinalizationContext(
                result=self.query_gates.gate_result_to_core_result(
                    gate_result,
                    start_time,
                    extracted_entities=extracted_entities,
                ),
                producer_origin=ProducerOrigin.QUERY_GATE,
                trusted_bypass_reason=TrustedBypassReason.DETERMINISTIC_QUERY_GATE,
            )

        # WA team-assistant Phase 2 (2026-07-20 ruling): team/creator
        # senders' answers must NEVER be read from or written to a shared
        # cache (per-member, PII-bearing). This orchestrator has no live
        # cache-WRITE call site today (FAQ cache is populated offline by
        # scripts/curated_qa_harvest.py from curated JSONL, not from live
        # requests — see spec §Cache discipline), so the enforceable half
        # of "skip cache read AND write" is the READ below; both checks are
        # skipped outright for a team/creator sender rather than merely
        # excluded from a write that doesn't happen inline here.
        _team_mode = is_team_or_creator_profile(user_context.get("profile"))

        # 3. Check FAQ cache (exact match, < 1ms)
        faq_cached_result = (
            None
            if _team_mode
            else await self.check_faq_cache(
                query=query,
                extracted_entities=extracted_entities,
                start_time=start_time,
            )
        )
        if faq_cached_result:
            return FinalizationContext(
                result=faq_cached_result,
                producer_origin=ProducerOrigin.FAQ_CACHE,
            )

        # 3b. Check semantic cache (vector similarity, ~50ms)
        # (Already have entities from parallel step 1)
        cached_result = (
            None
            if _team_mode
            else await self.check_semantic_cache(
                query=query,
                extracted_entities=extracted_entities,
                start_time=start_time,
            )
        )
        if cached_result:
            return FinalizationContext(
                result=cached_result,
                producer_origin=ProducerOrigin.SEMANTIC_CACHE,
            )

        # 3c. [SPEC v2 D3-L2] Curated QA grounding injection — NOT verbatim
        # serving: on a high-confidence curated_qa hit, prepend it as
        # high-priority evidence to the system context. The query still goes
        # through the full ReAct loop + abstain gate below; this only shapes
        # the evidence the LLM reasons over. Defensive by design (see
        # _inject_curated_qa_grounding docstring) — never raises.
        curated_qa_context = await self._inject_curated_qa_grounding(query, extracted_entities)
        if curated_qa_context:
            system_context_for_prompt += curated_qa_context

        # 3b. Phase 6: Check if multi-agent coordination is needed.
        # OFF by default — see _MULTI_AGENT_COORDINATOR_ENABLED for why (it
        # answered with no sources, could not abstain, and fabricated a fee in
        # prod). When enabled, everything below is unchanged.
        if (
            _MULTI_AGENT_COORDINATOR_ENABLED
            and self._multi_agent_coordinator
            and requires_multi_agent(query)
        ):
            try:
                logger.info("🔀 [Phase 6] Multi-agent query detected, delegating to coordinator")
                ma_result = await self._multi_agent_coordinator.process(
                    query=query,
                    user_context={"extracted_entities": extracted_entities},
                    grounding_context=system_context_for_prompt,
                )
                if ma_result.get("final_answer"):
                    return FinalizationContext(
                        result=CoreResult(
                            answer=ma_result["final_answer"],
                            sources=[],
                            model_used="multi-agent-coordinator",
                            entities=extracted_entities,
                            timings={"total": time.time() - start_time},
                            tools_called=["legal_agent", "financial_agent", "timeline_agent"],
                        ),
                        producer_origin=ProducerOrigin.MULTI_AGENT_COORDINATOR,
                    )
            except Exception as e:
                logger.warning('⚠️ [Phase 6] Multi-agent failed, falling back to ReAct: %s', type(e).__name__)

        # 3b.5. SpecializedServiceRouter — complex query fast-path
        # Routes to AutonomousResearch, CrossOracleSynthesis, or ClientJourney
        # before entering the heavy ReAct pipeline.
        if self._specialized_router:
            intent_category = extracted_entities.get("intent_category", "")
            ssr_result = None
            if self._specialized_router.detect_autonomous_research(query, intent_category):
                ssr_result = await self._specialized_router.route_autonomous_research(query)
            elif self._specialized_router.detect_cross_oracle(query, intent_category):
                ssr_result = await self._specialized_router.route_cross_oracle(query)
            elif self._specialized_router.detect_client_journey(query, intent_category):
                ssr_result = await self._specialized_router.route_client_journey(
                    query,
                    user_id or "anonymous",
                )
            if ssr_result and ssr_result.get("response"):
                return FinalizationContext(
                    result=CoreResult(
                        answer=ssr_result["response"],
                        sources=[],
                        model_used=ssr_result.get("model", "specialized-router"),
                        entities=extracted_entities,
                        timings={"total": time.time() - start_time},
                        tools_called=[ssr_result.get("category", "specialized_service")],
                    ),
                    producer_origin=ProducerOrigin.SPECIALIZED_SERVICE_ROUTER,
                )

        # 3b.6. R5 Phase 5: KG fast-path — entity/relationship queries bypass Qdrant ReAct loop
        # The fast-path answer IS the workflow prose, so a channel that must not
        # show that prose (the public blog widget) skips it and gets a normal answer.
        kg_fast_result = (
            await self._try_kg_fast_path(
                query=query,
                user_context=user_context,
                extracted_entities=extracted_entities,
                start_time=start_time,
            )
            if _workflow_prose_in_answer(channel)
            else None
        )
        if kg_fast_result:
            logger.info("✅ [R5 KG] Fast-path returned answer (skipping ReAct loop)")
            return FinalizationContext(
                result=kg_fast_result,
                producer_origin=ProducerOrigin.KNOWLEDGE_GRAPH,
            )

        vector_tool = (
            getattr(getattr(self, "reasoning_engine", None), "tool_map", None) or {}
        ).get("vector_search")
        fast_result = await try_fast_answer(
            query=query,
            conversation_history=optimized_history,
            vector_tool=vector_tool,
            start_time=start_time,
            channel=channel,
            agent_role=agent_role,
            profile=user_context.get("profile") or profile,
        )
        if fast_result:
            _apply_e33_claim_guard(fast_result)
            collections_used = {
                str(source["collection"])
                for source in fast_result.sources
                if isinstance(source, dict) and source.get("collection")
            }
            # Estimated only; complete_async records real usage in llm_cost_events.
            token_usage = TokenUsage(
                prompt_tokens=max(1, fast_result.context_used // 4),
                completion_tokens=max(1, len(fast_result.answer) // 4),
                model=fast_result.model_used or "unknown",
            )
            analytics_receipt = await self._log_query_analytics(
                query=query,
                user_id=user_id,
                session_id=session_id,
                collections_used=collections_used,
                sources=fast_result.sources,
                model_used=fast_result.model_used or "unknown",
                token_usage=token_usage,
                timings=fast_result.timings,
                response_generated=bool(fast_result.answer) and not fast_result.abstain,
                response_text=fast_result.answer,
            )
            return FinalizationContext(
                result=fast_result,
                producer_origin=ProducerOrigin.FAST_ANSWER,
                analytics_receipt=analytics_receipt,
            )

        # 4. Route query (intent classification + tier selection)
        model_tier, _deep_think_mode, state = await self.routing_manager.route_query(query)

        # Latency knob: only ever LOWER the ReAct step cap, never raise it —
        # an untrusted caller cannot use this to force deeper (costlier)
        # reasoning than the route already assigned. Floor of 1: the
        # Pydantic `ge=1` on AgenticQueryRequest.max_steps only guards the
        # HTTP path — an in-process caller (e.g. whatsapp_chat.py) can call
        # orchestrator.process_query() directly with an unvalidated int, and
        # 0/negative would otherwise disable the ReAct loop entirely
        # (`while state.current_step < state.max_steps` never fires) instead
        # of just cutting latency (Kimi K3 adversarial review, 2026-07-20).
        if max_steps is not None:
            state.max_steps = max(1, min(max_steps, state.max_steps))

        # WA team-assistant Phase 2 (2026-07-20): carry the resolved caller
        # profile on the fresh AgentState the same way VASSAL carries
        # agent_role — read by reasoning.py at each execute_tool call site
        # and forwarded as `_caller_profile` so team_crm_tools.py's tools
        # can self-scope. None for every caller except the WA bot's
        # team/creator senders (complete no-op elsewhere).
        state.caller_profile = user_context.get("profile")

        # T4 unified principal (2026-07-25): stamp the request-scoped
        # AgentRole onto the state the same way `_prepare_react_loop` does
        # for the workspace-stream path. reasoning.py reads this via
        # `getattr(state, "agent_role", None)` at every execute_tool call
        # site regardless of which caller set it — so this sync-path stamp
        # and the streaming-path stamp share the exact same downstream
        # RBAC enforcement. None (the parameter's default, and every
        # caller's value until T4 is explicitly derived and armed) is a
        # complete no-op — `state.agent_role` stays None exactly as before
        # this line existed.
        state.agent_role = agent_role

        # 5. Build system prompt
        system_prompt = self.prompt_builder.build_system_prompt(
            user_id=user_id or "anonymous",
            context=user_context,
            query=query,
            additional_context=system_context_for_prompt,
            conversation_history=optimized_history,
        )

        # Channel overlay — the streaming twin has done this since it was
        # written; this path never did, so `"channel": "whatsapp"` (which the
        # WhatsApp inbox bot sends on every call, and which only reaches the
        # backend through THIS endpoint) was accepted and dropped. See
        # `apply_channel_overlay` for the measurement.
        #
        # NO `or "webapp"` default here, unlike the streaming twin: this path
        # has never applied any overlay, so defaulting would silently reshape
        # every existing non-streaming caller's answers. A caller that declares
        # nothing keeps exactly today's prompt; a caller that declares a channel
        # gets it honoured. The asymmetry is the conservative choice, not an
        # oversight — do not "tidy" the two defaults into agreement without
        # measuring what it does to the undeclared callers.
        system_prompt = apply_channel_overlay(system_prompt, channel)

        # 6. Create chat session
        chat = self.llm_gateway.create_chat_with_history(
            history_to_use=optimized_history,
            model_tier=model_tier,
            system_instruction=system_prompt,
        )

        # 7. Execute ReAct loop
        logger.info("🚀 [AgenticRAG] Processing query with ReAct loop (Model tier: %s)", model_tier)
        state, model_used_name, token_usage, reasoning_duration = await self.execute_react_loop(
            state=state,
            chat=chat,
            system_prompt=system_prompt,
            query=query,
            user_id=user_id or "anonymous",
            model_tier=model_tier,
            tool_execution_counter=tool_execution_counter,
        )

        # 7b. [GraphRAG 2.0] Grading gates — quality checks on ReAct output
        await self._run_grading_gates(
            state=state,
            start_time=start_time,
            extracted_entities=extracted_entities,
        )

        # 8. Extract metrics data
        timings = self.metrics_manager.extract_timings_from_state(
            state=state,
            reasoning_duration=reasoning_duration,
            start_time=start_time,
        )
        collections_used = self.metrics_manager.extract_collections_from_state(state)
        sources = self.metrics_manager.extract_sources_from_state(state)
        context_used = self.metrics_manager.calculate_context_used(state)

        # Retrieval debug logging
        logger.info("📚 [Retrieval] Collections interrogated: %s", collections_used)
        source_collections = (
            list(
                {
                    s.get("collection", s.get("source", "unknown"))
                    if isinstance(s, dict)
                    else str(s)
                    for s in sources
                },
            )
            if sources
            else []
        )
        logger.info(
            f"\U0001f4c4 [Retrieval] Chunks retrieved: {len(sources)} from {source_collections}",
        )

        # 9. Record metrics
        self.metrics_manager.record_rag_metrics(
            state=state,
            collections_used=collections_used,
            tool_execution_count=tool_execution_counter["count"],
            context_used=context_used,
            execution_time=timings["total"],
            sources=sources,
        )
        self.metrics_manager.record_token_usage(
            model_used=model_used_name,
            token_usage=token_usage,
        )
        self.metrics_manager.log_query_completion(
            user_id=user_id,
            query=query,
            model_used=model_used_name,
            execution_time=timings["total"],
            state=state,
            collections_used=collections_used,
            tool_execution_count=tool_execution_counter["count"],
            token_usage=token_usage,
        )

        # 11. Build and return response (with KG LangGraph workflow if available)
        # Extract reasoning from langgraph_result if available
        langgraph_reasoning = None
        if langgraph_workflow and isinstance(langgraph_workflow, dict):
            # Try to get reasoning from the workflow or the original langgraph result
            langgraph_reasoning = langgraph_workflow.get("reasoning")

        result = self.response_builder.build_core_result(
            state=state,
            sources=sources,
            extracted_entities=extracted_entities,
            model_used=model_used_name,
            token_usage=token_usage,
            timings=timings,
            start_time=start_time,
            workflow=langgraph_workflow,
            reasoning=langgraph_reasoning,
        )

        # 12b. E33 Second Home claim guard: flags registry-forbidden E33
        # claims in the generated answer and appends a safe fallback note.
        # The note-append is unconditional and non-blocking — never rewrites
        # or removes the model's text. Additionally routing the answer to
        # abstain/HUMAN_REVIEW is gated by _E33_CLAIM_GUARD_ENFORCE (see
        # flag definition above for the full rationale).
        _apply_e33_claim_guard(result)

        # 12c. KG LangGraph workflow prose — appended for visibility, but NEVER
        # onto a refusal (2026-07-27).
        #
        # This append used to sit at step 12 and run unconditionally, so a reply
        # that had just abstained still carried a confident workflow underneath
        # it. Measured live, asking (in Italian) what to do after an E23 KITAS
        # was REJECTED: abstain=true, abstain_reason="no_relevant_context",
        # sources=[], the correct refusal — and then "## SUGGESTED WORKFLOW
        # (from visa_subgraph, confidence: 78%)" listing the normal APPLICATION
        # steps to someone whose application had been refused, closing with
        # "Always verify current requirements with the user", a line addressed
        # to the model rather than the client (the helper is, as its name says,
        # `_format_workflow_for_prompt`).
        #
        # It lives HERE, after `_apply_e33_claim_guard`, and reads `result.abstain`
        # — the decision itself — rather than recomputing a refusal from the
        # evidence score. Two reasons, both from adversarial review:
        #   * the E33 guard above can still turn an answer into an abstention,
        #     so anything deciding earlier decides on stale state;
        #   * `evidence_score == 0.0` does NOT mean "refused": trusted-tool and
        #     pricing bypasses (and skip_rag) can authorise an answer without
        #     ever updating the score, so gating on the score would strip the
        #     workflow from replies the system chose to deliver.
        #
        # Deliberately NOT claimed: that nothing is lost. The structured
        # `workflow` field is returned by the API, but the web chat and Prime
        # adapters forward only `answer` and `sources`, and blog/Oracle drop it —
        # so for those surfaces this prose IS the workflow. That is precisely why
        # the withholding is scoped to refusals, where the prose contradicts the
        # very sentence above it, and not widened to evidenced answers.
        #
        # Still open, deliberately out of scope here: the KG fast-path builds its
        # answer FROM this prose (so it cannot simply be dropped there), the
        # streaming path emits the workflow as metadata unconditionally and
        # before reading any score, and `whatsapp_chat.py` sends `result.answer`
        # without honouring `abstain` at all.
        if langgraph_workflow and not result.abstain and _workflow_prose_in_answer(channel):
            workflow_text = self._format_workflow_for_prompt(langgraph_workflow)
            result.answer = result.answer.rstrip() + "\n\n" + workflow_text
            logger.info('KG LangGraph workflow included in response')
        elif langgraph_workflow:
            logger.info('KG LangGraph workflow prose withheld (abstention or blog channel); structured workflow still returned')

        # 13. R5 Phase 6: NLM Enrichment merge removed — nlm_task/nlm_domain always None
        evidence_score = getattr(state, "evidence_score", None)

        # 14. [GraphRAG v6] KG Auto-Expansion (fire-and-forget)
        # Extract from SOURCE CHUNKS, not from LLM response — avoids feedback loop.
        evidence_score_val = getattr(state, "evidence_score", evidence_score)
        if (
            self._kg_auto_expansion
            and _kg_expansion_allowed(user_id)
            and evidence_score_val
            and evidence_score_val > 0.6
        ):
            # Collect source chunk texts from tool results
            source_chunks_text = self._extract_source_chunks_text(state)
            source_chunk_ids = [
                s.get("chunk_id", s.get("id", "")) for s in sources if isinstance(s, dict)
            ]
            spawn(
                self._kg_auto_expansion.expand_from_response(
                    response_text=result.answer,  # NOT used for extraction
                    evidence_score=evidence_score_val,
                    source_chunks_text=source_chunks_text,
                    source_chunk_ids=source_chunk_ids,
                    query=query,
                ),
            )

        # Canonical ReAct analytics write. This predates the finalization
        # spine and remains awaited; recording it after the response policy
        # makes ``response_generated`` reflect the actual abstain decision.
        analytics_receipt = await self._log_query_analytics(
            query=query,
            user_id=user_id,
            session_id=session_id,
            collections_used=collections_used,
            sources=sources,
            model_used=model_used_name,
            token_usage=token_usage,
            timings=timings,
            response_generated=bool(result.answer) and not result.abstain,
            response_text=result.answer,
        )

        return FinalizationContext(
            result=result,
            producer_origin=ProducerOrigin.REACT_PIPELINE,
            analytics_receipt=analytics_receipt,
        )

    async def _run_query_planner_shadow(
        self,
        query: str,
        user_context: dict[str, Any] | None = None,
    ) -> None:
        """
        Run QueryPlanner in shadow mode (async fire-and-forget).

        Logs the plan but does NOT use it for routing.
        Used to collect planner_match_rate metrics before switching.
        """
        try:
            plan = self._query_planner.plan(query, user_context)
            logger.info(
                f"📋 [GraphRAG v6 SHADOW] Plan: domain={plan.domain.value}, "
                f"collections={plan.collections}, kg={plan.kg_strategy.value}, "
                f"complexity={plan.complexity.value}",
            )
            if _ENABLE_CRAG_ROUTER:
                crag_router = CRAGRouter(
                    enable_hyde=_ENABLE_HYDE,
                    enable_nlm_orchestrator=False,  # R5 Phase 6: NLM decommissioned
                    enable_deep_research=_ENABLE_DEEP_RESEARCH,
                )
                decision = crag_router.route(plan)
                logger.info(
                    "📋 [CRAG SHADOW] Decision: qdrant=%s kg=%s hyde=%s "
                    "reranker=%s nlm=%s/%s deep_research=%s skip_rag=%s "
                    "collections=%s",
                    decision.use_qdrant,
                    decision.use_kg,
                    decision.use_hyde,
                    decision.use_reranker,
                    decision.use_nlm_verify,
                    decision.use_nlm_orchestrator,
                    decision.use_deep_research,
                    decision.skip_rag,
                    decision.collections,
                )
        except Exception as e:
            logger.debug('⚠️ [GraphRAG v6 SHADOW] Planner error: %s', type(e).__name__)

    async def _run_grading_gates(
        self,
        state: AgentState,
        start_time: float,
        extracted_entities: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        [GraphRAG 2.0] Run quality grading gates on ReAct loop output.

        Graders always run and log results. When ENABLE_GRADING_GATES=true,
        failed grades can modify the state (e.g., mark answer as low-confidence).

        Returns dict with grading results for metrics.
        """
        results: dict[str, Any] = {}

        try:
            answer = state.final_answer or ""
            logger.info(
                "[GraphRAG 2.0] Grading gate entry: final_answer=%d chars, steps=%d, active=%s",
                len(answer),
                len(state.steps),
                _ENABLE_GRADING_GATES,
            )
            if not answer:
                logger.info("[Grading] No answer to grade, skipping")
                return results

            # Build grading context from AgentState
            docs = []
            price_docs = []
            has_prices = contains_pricing(answer)
            reasoning_steps = []
            sources_list: list[dict[str, Any]] = []
            for step in state.steps:
                if step.thought:
                    reasoning_steps.append(
                        ReasoningStep(step_type="thought", content=step.thought),
                    )
                if step.observation:
                    reasoning_steps.append(
                        ReasoningStep(step_type="observation", content=step.observation),
                    )
                    # Extract source docs from tool results
                    tool_name = step.action.tool_name if step.action else ""
                    if tool_name == "vector_search" and step.observation:
                        doc = RetrievedDoc(
                            content=step.observation[:2000],
                            score=0.7,
                            source=tool_name,
                        )
                        docs.append(doc)
                        if has_prices:
                            # Complete a cut amount only for the local price check.
                            excerpt = PricingGrader.source_excerpt(
                                step.observation, len(doc.content)
                            )
                            price_docs.append(replace(doc, content=excerpt))
                        sources_list.append(
                            {"source": tool_name, "content": step.observation[:500]}
                        )

            ctx = GradingContext(
                answer=answer,
                sources=sources_list,
                confidence_overall=state.evidence_score or 0.5,
                retrieved_documents=docs,
                reasoning_steps=reasoning_steps,
                kg_entities=[],
            )

            # --- Gate 1: Answer quality ---
            answer_grade = AnswerGrader().grade(ctx)
            results["answer"] = {
                "decision": answer_grade.decision.value,
                "score": answer_grade.score,
            }

            # --- Gate 2: Hallucination check ---
            if docs:
                hallucination_grade = HallucinationGrader().grade(ctx)
                results["hallucination"] = {
                    "decision": hallucination_grade.decision.value,
                    "score": hallucination_grade.score,
                }

                # LLM verify for borderline scores (async, only if gateway available)
                if (
                    _ENABLE_GRADING_GATES
                    and 0.50 <= hallucination_grade.score <= 0.80
                    and hasattr(self, "llm_gateway")
                ):
                    try:
                        verified = await grade_with_llm_verification(
                            ctx,
                            llm_gateway=self.llm_gateway,
                        )
                        results["hallucination_llm"] = {
                            "decision": verified.decision.value,
                            "score": verified.score,
                        }
                    except Exception as e:
                        logger.debug('[Grading] LLM hallucination verify failed: %s', type(e).__name__)

            # --- Gate 3: Pricing check (strict, only if pricing in answer) ---
            if has_prices:
                pricing_grade = PricingGrader().grade(replace(ctx, retrieved_documents=price_docs))
                results["pricing"] = {
                    "decision": pricing_grade.decision.value,
                    "score": pricing_grade.score,
                }

            # --- Gate 4: Reasoning quality (if steps available) ---
            if reasoning_steps:
                reasoning_grade = ReasoningGrader().grade(ctx)
                results["reasoning"] = {
                    "decision": reasoning_grade.decision.value,
                    "score": reasoning_grade.score,
                }

            # Log all grades
            logger.info(
                "[GraphRAG 2.0] Grading gates: %s (active=%s)",
                {k: f"{v['decision']}({v['score']:.2f})" for k, v in results.items()},
                _ENABLE_GRADING_GATES,
            )

            # Active mode: apply consequences
            if _ENABLE_GRADING_GATES:
                # If answer grade is FAIL and we have no trusted tools, mark as low confidence
                if (
                    results.get("answer", {}).get("decision") == "fail"
                    and not state.trusted_tools_used
                ):
                    logger.warning(
                        "[Grading ACTIVE] Answer grade FAIL — marking low confidence",
                    )
                    state.evidence_score = min(state.evidence_score or 0.5, 0.14)

                # If hallucination LLM-verified as FAIL, add warning
                hlm = results.get("hallucination_llm", results.get("hallucination", {}))
                if hlm.get("decision") == "fail" and not state.trusted_tools_used:
                    logger.warning(
                        "[Grading ACTIVE] Hallucination FAIL — adding warning",
                    )
                    state.evidence_score = min(state.evidence_score or 0.5, 0.14)

        except Exception as e:
            logger.warning('[Grading] Gate execution error (non-blocking): %s', type(e).__name__)

        return results

    def _extract_source_chunks_text(self, state: AgentState) -> list[str]:
        """
        Extract source chunk texts from tool results in AgentState.

        Used by KG auto-expansion to extract from GROUND TRUTH documents,
        not from LLM-generated response text.
        """
        chunks: list[str] = []
        steps = getattr(state, "steps", [])
        if not steps:
            return chunks

        for step in steps:
            observation = getattr(step, "observation", None) or (
                step.get("observation") if isinstance(step, dict) else None
            )
            if not observation:
                continue

            # Vector search results typically have 'content' or 'text' fields
            if isinstance(observation, list):
                for item in observation:
                    if isinstance(item, dict):
                        text = item.get("content") or item.get("text") or ""
                        if text and len(text) > 50:  # Skip tiny fragments
                            chunks.append(text)
            elif isinstance(observation, str) and len(observation) > 50:
                chunks.append(observation)

        return chunks[:10]  # Max 10 chunks per response

    async def _log_query_analytics(
        self,
        query: str,
        user_id: str | None,
        session_id: str | None,
        collections_used: set[str],
        sources: list[Any],
        model_used: str,
        token_usage: TokenUsage,
        timings: dict[str, float],
        response_generated: bool,
        error_message: str | None = None,
        response_text: str | None = None,
    ) -> AnalyticsReceiptStatus:
        """
        Persist query execution data to query_analytics table.
        Return a closed, non-PII receipt; failures never block the response.

        `response_text` is the answer itself. It was in hand at every call
        site — `response_generated` is literally computed from it — and was
        dropped on the floor until 2026-08-11, which left the table asserting
        that an answer existed while keeping nothing of it. See the comment
        in `QueryAnalyticsRepository.log_query`.
        """
        if not self.db_pool:
            return AnalyticsReceiptStatus.SKIPPED

        try:
            repo = QueryAnalyticsRepository(self.db_pool)
            query_id = await repo.log_query(
                query_text=query,
                user_id=user_id,
                session_id=session_id,
                collections_queried=list(collections_used) if collections_used else [],
                chunks_retrieved_count=len(sources),
                response_generated=response_generated,
                model_used=model_used,
                execution_time_ms=int(timings.get("total", 0) * 1000),
                token_usage_total=token_usage.total_tokens,
                cost_usd=token_usage.cost_usd,
                error_message=error_message,
                response_text=response_text,
                stage_timings=timings,
            )
            if query_id is None:
                logger.warning("Query analytics returned no receipt (non-critical)")
                return AnalyticsReceiptStatus.FAILED
            return AnalyticsReceiptStatus.WRITTEN
        except Exception as e:
            logger.warning('Failed to log query analytics (non-critical): %s', type(e).__name__)
            return AnalyticsReceiptStatus.FAILED

    # ========== COMMON METHODS FOR STREAMING AND NON-STREAMING ==========

    async def prepare_query_context(
        self,
        query: str,
        user_id: str | None,
        conversation_history: list[dict] | None,
        session_id: str | None = None,
        memory_subject: str | None = None,
    ) -> tuple[dict[str, Any], list[dict], dict[str, Any], str, dict | None]:
        """
        Common context preparation for both streaming and non-streaming.
        Executes Context Loading and Entity/KG Extraction in PARALLEL.

        Args:
            memory_subject: W-1 follow-up to P0-MEM (2026-07-27). Forwarded to
                ``context_manager.get_full_context`` for the FACTS read. See
                ``context_manager.get_user_context`` docstring for the full
                rationale. ``None`` is a complete no-op.

        Returns:
            Tuple of (user_context, optimized_history, extracted_entities, kg_context_str, workflow)
        """

        # Definisci i task da eseguire in parallelo
        async def _load_context() -> Any:
            return await self.context_manager.get_full_context(
                user_id=user_id,
                query=query,
                conversation_history=conversation_history,
                session_id=session_id,
                memory_subject=memory_subject,
            )

        # First load context to get user_context for LangGraph
        try:
            user_context, optimized_history = await _load_context()
        except Exception as e:
            logger.error('❌ Context loading failed: %s', type(e).__name__)
            user_context = {}
            optimized_history = []

        # Then run entity/KG extraction with user_context
        async def _extract_entities_kg_with_context() -> Any:
            return await self.extract_entities_and_kg_context(query, user_context=user_context)

        workflow = None
        try:
            (
                extracted_entities,
                system_context_for_prompt,
                workflow,
            ) = await _extract_entities_kg_with_context()
        except Exception as e:
            logger.error('❌ KG extraction failed: %s', type(e).__name__)
            extracted_entities = {}
            system_context_for_prompt = ""

        return (
            user_context,
            optimized_history,
            extracted_entities,
            system_context_for_prompt,
            workflow,
        )

    async def check_gates_and_cache(
        self,
        query: str,
        user_context: dict[str, Any],
        history: list[dict],
        extracted_entities: dict[str, Any],
        start_time: float,
    ) -> CoreResult | None:
        """
        Common gate checking and cache lookup.

        Returns:
            CoreResult if gate triggered or cache hit, None otherwise
        """
        # Check gates
        gate_result = self.query_gates.run_all_gates(
            query=query,
            user_context=user_context,
            conversation_history=history,
        )
        if gate_result.triggered:
            logger.debug("Gate triggered, returning gate response")
            return self.query_gates.gate_result_to_core_result(
                gate_result=gate_result,
                extracted_entities=extracted_entities,
                start_time=start_time,
            )

        # Check semantic cache
        cached_result = await self.check_semantic_cache(
            query=query,
            extracted_entities=extracted_entities,
            start_time=start_time,
        )
        if cached_result:
            return cached_result

        return None

    async def _prepare_react_loop(
        self,
        query: str,
        user_context: dict[str, Any],
        history: list[dict],
        extracted_entities: dict[str, Any],
        deep_think_mode: bool = False,
        kg_context_str: str = "",  # New argument to pass pre-fetched KG context
        channel: str | None = None,  # Channel overlay for response formatting
        agent_role: Any | None = None,  # VASSAL Phase 2: AgentRole | None
    ) -> tuple[str, bool, AgentState, str]:
        """
        Common ReAct loop preparation.

        VASSAL Phase 2: when `agent_role` is provided (workspace-stream
        endpoint), it is stored on `state.agent_role` so that the
        downstream tool_authorizer (called from reasoning.py via
        execute_tool) can enforce per-role tool RBAC. None for legacy
        /stream and any non-workspace caller — handled by the authorizer's
        backward-compat passthrough.

        Returns:
            Tuple of (model_tier, deep_think_mode, state, system_prompt)
        """
        # Route query (intent classification + tier selection)
        model_tier, deep_think_mode, state = await self.routing_manager.route_query(query)

        # Override deep_think_mode if explicitly provided
        if deep_think_mode:
            state.deep_think_mode = True

        # VASSAL Phase 2: stamp the request-scoped AgentRole onto the state.
        # reasoning.py reads this via `getattr(state, "agent_role", None)`
        # at every execute_tool call site and forwards it to the authorizer.
        state.agent_role = agent_role

        # Use pre-fetched KG context if available, otherwise fetch it (fallback)
        system_context_for_prompt = kg_context_str
        if not system_context_for_prompt:
            _, system_context_for_prompt, _ = await self.extract_entities_and_kg_context(query)

        # Build system prompt - handle None user_context
        safe_user_context = user_context or {}
        user_id = (safe_user_context.get("profile") or {}).get("id") or "anonymous"

        system_prompt = self.prompt_builder.build_system_prompt(
            user_id=user_id,
            context=safe_user_context,
            query=query,
            deep_think_mode=deep_think_mode,
            additional_context=system_context_for_prompt,
            conversation_history=history,
        )

        # Inject channel overlay (website, webapp, whatsapp, etc.).
        #
        # The `or "webapp"` default is this path's and is DELIBERATELY not
        # shared with the non-streaming twin below — see the note at that call
        # site. Behaviour here is unchanged from before `apply_channel_overlay`
        # existed.
        system_prompt = apply_channel_overlay(system_prompt, channel or "webapp")

        # 🔍 DEBUG: Log full context breakdown
        logger.debug("🔍 [ORCHESTRATOR DEBUG] ===== CONTEXT BREAKDOWN =====")
        logger.debug("🔍 Query: %s", query)
        logger.debug(f"🔍 System prompt length: {len(system_prompt)} chars")
        logger.debug(f"🔍 KG context length: {len(system_context_for_prompt)} chars")
        logger.debug(f"🔍 User context facts: {len(safe_user_context.get('facts', []))} facts")
        logger.debug(f"🔍 Conversation history: {len(history)} messages")
        logger.debug("🔍 Deep think mode: %s", deep_think_mode)
        logger.debug(f"🔍 First 1000 chars of KG context:\n{system_context_for_prompt[:1000]}...")
        logger.debug("🔍 ===== END CONTEXT BREAKDOWN =====")

        return model_tier, deep_think_mode, state, system_prompt

    async def prepare_react_execution(
        self,
        query: str,
        user_context: dict[str, Any],
        history: list[dict],
        extracted_entities: dict[str, Any],
        deep_think_mode: bool = False,
        kg_context_str: str = "",
        channel: str | None = None,
        agent_role: Any | None = None,  # VASSAL Phase 2
    ) -> tuple[str, bool, AgentState, str]:
        """
        Prepare ReAct execution (alias for _prepare_react_loop for streaming compatibility).

        Returns:
            Tuple of (model_tier, deep_think_mode, state, system_prompt)
        """
        return await self._prepare_react_loop(
            query=query,
            user_context=user_context,
            history=history,
            extracted_entities=extracted_entities,
            deep_think_mode=deep_think_mode,
            kg_context_str=kg_context_str,
            channel=channel,
            agent_role=agent_role,
        )
