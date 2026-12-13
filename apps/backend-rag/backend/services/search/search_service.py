"""
ZANTARA RAG - Search Service
Core search functionality with tier-based access control

REFACTORED: Split into focused services following Single Responsibility Principle.
- Collection management → CollectionManager
- Conflict resolution → ConflictResolver
- Cultural insights → CulturalInsightsService
- Query routing → QueryRouterIntegration
- Health monitoring → CollectionHealthService
- Collection warmup → CollectionWarmupService

This service now handles ONLY core search logic with proper delegation.
"""

import asyncio
import logging
import time
from collections import OrderedDict
from functools import cached_property
from typing import TYPE_CHECKING, Any
from weakref import WeakValueDictionary

import httpx
from qdrant_client.http import exceptions as qdrant_exceptions

from backend.app.core.config import settings
from backend.app.models import TierLevel
from backend.core import score_provenance
from backend.core.cache import cached
from backend.core.collection_registry import canonicalize_collection_name
from backend.services.ingestion.collection_manager import CollectionManager
from backend.services.ingestion.collection_warmup_service import CollectionWarmupService
from backend.services.misc.cultural_insights_service import CulturalInsightsService
from backend.services.misc.result_formatter import format_search_results
from backend.services.routing.conflict_resolver import ConflictResolver
from backend.services.search.log_safety import exc_summary
from backend.services.search.query_expander import QueryExpander
from backend.services.search.search_filters import build_search_filter

if TYPE_CHECKING:
    pass

logger = logging.getLogger(__name__)

# Performance metrics (Phase 1 fixes)
try:
    from backend.app.metrics import (
        metrics_collector,
        rag_early_exit_total,
        rag_embedding_duration,
        rag_parallel_searches,
        rag_pipeline_duration,
        rag_reranking_duration,
        rag_vector_search_duration,
    )

    METRICS_AVAILABLE = True
except ImportError:
    METRICS_AVAILABLE = False
    logger.warning("Performance metrics not available")
    metrics_collector = None

# from backend.services.routing.query_router_integration import QueryRouterIntegration

# Collections that use named vectors ("dense" + "bm25") instead of unnamed vectors.
# When doing dense-only fallback, these require vector_name="dense".
NAMED_VECTOR_COLLECTIONS = {
    "legal_unified",
    "legal_unified_2026",
    "tax_genius",
    "tax_genius_hybrid",
    "training_conversations_hybrid",
    "legal_unified_hybrid",
    "legal_unified_hybrid_hybrid",
    "kbli_2025_final",
    "kbli_2025_final_hybrid",
    "visa_oracle",
}


def _uses_named_vectors(collection_name: str) -> bool:
    """Check if a collection uses named vectors (requires vector_name='dense')."""
    return collection_name in NAMED_VECTOR_COLLECTIONS or collection_name.endswith("_hybrid")


class SearchService:
    """
    Core search service for document retrieval.

    REFACTORED: Now handles ONLY core search functionality with proper delegation.
    Uses dependency injection for all other responsibilities.

    Responsibilities:
    - Search documents in collections
    - Apply tier-based access control
    - Format search results
    - Coordinate search operations

    Properly delegates to:
    - CollectionManager: Collection access and management
    - ConflictResolver: Multi-collection conflict detection and resolution
    - CollectionHealthService: Query metrics and health monitoring
    - CulturalInsightsService: Cultural context enrichment
    - QueryRouterIntegration: Collection routing decisions
    - CollectionWarmupService: Collection pre-loading and warmup
    """

    # Access level to allowed tiers mapping
    LEVEL_TO_TIERS = {
        0: [TierLevel.S],
        1: [TierLevel.S, TierLevel.A],
        2: [TierLevel.S, TierLevel.A, TierLevel.B, TierLevel.C],
        3: [TierLevel.S, TierLevel.A, TierLevel.B, TierLevel.C, TierLevel.D],
    }

    def __init__(
        self,
        collection_manager: CollectionManager | None = None,
        conflict_resolver: ConflictResolver | None = None,
        cultural_insights: CulturalInsightsService | None = None,
        query_router: Any | None = None,
        query_expander: QueryExpander | None = None,
        surface_router: Any | None = None,
    ) -> None:
        """Initialize SearchService with dependency injection.

        Sets up the core search service with modular, composable dependencies
        following the Single Responsibility Principle. Each dependency handles
        a specific concern (collection access, conflict resolution, etc.).

        Dependencies (all optional, auto-created if None):
        - CollectionManager: Vector database collection access and lifecycle
        - ConflictResolver: Multi-collection conflict detection and resolution
        - CulturalInsightsService: Cultural context enrichment for responses
        - QueryRouterIntegration: Intelligent collection routing decisions
        - CollectionHealthService: Query metrics and health monitoring
        - CollectionWarmupService: Pre-loading for reduced cold-start latency

        Args:
            collection_manager: Collection access manager (auto-created if None)
            conflict_resolver: Conflict detection/resolution (auto-created if None)
            cultural_insights: Cultural context service (auto-created if None)
            query_router: Collection routing service (auto-created if None)

        Note:
            - Embeddings: Auto-detects provider (Vertex AI, OpenAI, etc.)
            - Qdrant URL: Uses centralized config (settings.qdrant_url)
            - Health monitor: Tracks query metrics for analytics
            - Warmup service: Initializes priority collections on startup
        """
        logger.info("🔄 SearchService initialization starting...")

        # Initialize embeddings generator using factory function
        logger.info("🔄 Loading EmbeddingsGenerator...")
        from backend.core.embeddings import create_embeddings_generator

        self.embedder = create_embeddings_generator()
        logger.info(
            f"✅ EmbeddingsGenerator ready: {self.embedder.provider} ({self.embedder.dimensions} dims)",
        )

        # Initialize BM25 vectorizer for hybrid search with retry and fallback
        self._bm25_vectorizer = None
        self._bm25_enabled = False
        self._bm25_initialization_attempts = 0
        self._max_bm25_init_attempts = 3

        # BM25 initialization will be done synchronously in __init__
        # For async retry, use initialize_bm25() method after instantiation
        if settings.enable_bm25:
            try:
                from backend.core.bm25_vectorizer import BM25Vectorizer

                self._bm25_vectorizer = BM25Vectorizer(
                    vocab_size=settings.bm25_vocab_size,
                    k1=settings.bm25_k1,
                    b=settings.bm25_b,
                )
                self._bm25_enabled = True
                logger.info("✅ BM25Vectorizer initialized successfully")
                if metrics_collector:
                    metrics_collector.bm25_initialization_success_total.inc()
            except ImportError as e:
                logger.error("❌ BM25Vectorizer import failed: %s", e)
                if metrics_collector:
                    metrics_collector.bm25_initialization_failed_total.labels(
                        error_type="import_error",
                    ).inc()
            except Exception as e:
                logger.warning("⚠️ Failed to initialize BM25Vectorizer: %s", e)
                if metrics_collector:
                    metrics_collector.bm25_initialization_failed_total.labels(
                        error_type=type(e).__name__,
                    ).inc()

        # Get Qdrant URL from centralized config
        qdrant_url = settings.qdrant_url
        logger.info("🔄 Connecting to Qdrant: %s", qdrant_url)

        # Initialize dependencies (use provided or create new)
        self.collection_manager = collection_manager or CollectionManager(qdrant_url=qdrant_url)
        self.conflict_resolver = conflict_resolver or ConflictResolver()
        if query_router:
            self.query_router = query_router
        else:
            from backend.services.routing.query_router_integration import QueryRouterIntegration

            self.query_router = QueryRouterIntegration()
        self.surface_router = surface_router

        # Initialize cultural insights service (requires embedder)
        self._cultural_insights = cultural_insights or CulturalInsightsService(
            collection_manager=self.collection_manager,
            embedder=self.embedder,
        )

        # Initialize collection health monitor
        from backend.services.ingestion.collection_health_service import CollectionHealthService

        self.health_monitor = CollectionHealthService(search_service=self)

        # Initialize collection warmup service
        self.warmup_service = CollectionWarmupService(
            collection_manager=self.collection_manager,
            embedder=self.embedder,
        )

        # Initialize query expander for multilingual support
        self.query_expander = query_expander or QueryExpander()
        logger.info("✅ QueryExpander initialized for multilingual query expansion")

        # Embedding LRU cache — avoids re-calling OpenAI for identical queries
        # within the same process lifetime (esp. federated search: same query, 8 collections)
        # Max 256 entries, no TTL (embeddings are deterministic for a given model)
        self._embedding_cache: OrderedDict[str, list[float]] = OrderedDict()
        self._embedding_cache_max = 256

        # Conflict resolution tracking (delegated to ConflictResolver)
        # Initialize with all fields for backward compatibility with tests
        self.conflict_stats = {
            "total_multi_collection_searches": 0,
            "conflicts_detected": 0,
            "conflicts_resolved": 0,
            "timestamp_resolutions": 0,
        }

        logger.info("✅ SearchService initialized with Qdrant URL: %s", qdrant_url)
        logger.info("✅ Using dependency injection for modular services")

    @staticmethod
    def _requires_current_law_guard(collection_name: str) -> bool:
        """Return whether this collection may contain current-law legal sources."""
        return canonicalize_collection_name(collection_name) in {
            "legal_unified",
            "tax_genius",
        }

    async def _route_search_query(
        self,
        query: str,
        collection_override: str | None,
        enable_fallbacks: bool,
    ) -> dict[str, Any]:
        """Route a query through SurfaceRouter when available, with safe fallback."""

        def canonicalize_collections(collections: list[str]) -> list[str]:
            canonical: list[str] = []
            for collection in collections:
                resolved = canonicalize_collection_name(collection)
                if resolved and resolved not in canonical:
                    canonical.append(resolved)
            return canonical

        def legacy_route() -> dict[str, Any]:
            routing_info = self.query_router.route_query(
                query=query,
                collection_override=collection_override,
                enable_fallbacks=enable_fallbacks,
            )
            collection_name = canonicalize_collection_name(routing_info["collection_name"])
            collections = canonicalize_collections(
                routing_info.get("collections") or [collection_name]
            )
            routing_info["collection_name"] = collection_name
            routing_info["collections"] = collections
            routing_info.setdefault("confidence", 0.0)
            routing_info.setdefault("is_pricing", False)
            routing_info.setdefault("is_multi_domain", len(collections) > 1)
            routing_info.setdefault("active_domains", [])
            return routing_info

        if collection_override:
            return legacy_route()

        surface_router = getattr(self, "surface_router", None)
        if surface_router is None:
            return legacy_route()
        if not getattr(surface_router, "enabled", False):
            return legacy_route()

        try:
            decision = await surface_router.adecide(query)
            if not decision.primary_collection or not decision.collections:
                logger.info(
                    "SurfaceRouter returned non-Qdrant surface=%s; falling back to QueryRouterIntegration",
                    decision.surface,
                )
                return legacy_route()
            primary_collection = canonicalize_collection_name(decision.primary_collection)
            collections = canonicalize_collections(
                decision.collections if enable_fallbacks else [decision.primary_collection]
            )
            if not primary_collection or not collections:
                return legacy_route()
            logger.info(
                "SurfaceRouter selected collection=%s surface=%s domain=%s confidence=%.2f layer=%s",
                primary_collection,
                decision.surface,
                decision.domain,
                decision.confidence,
                decision.layer_used,
            )
            return {
                "collection_name": primary_collection,
                "collections": collections,
                "confidence": decision.confidence,
                "is_pricing": decision.domain == "pricing",
                "is_multi_domain": len(collections) > 1,
                "active_domains": [decision.domain],
                "surface": decision.surface,
                "surface_layer": decision.layer_used,
            }
        except Exception as exc:
            logger.warning(
                "SurfaceRouter routing failed; falling back to QueryRouterIntegration: %s",
                exc_summary(exc),
            )
            return legacy_route()

    async def _init_bm25_with_retry(self) -> bool:
        """Initialize BM25 with retry and fallback."""
        if not settings.enable_bm25:
            logger.info("BM25 disabled via settings")
            return False

        for attempt in range(self._max_bm25_init_attempts):
            try:
                from backend.core.bm25_vectorizer import BM25Vectorizer

                self._bm25_vectorizer = BM25Vectorizer(
                    vocab_size=settings.bm25_vocab_size,
                    k1=settings.bm25_k1,
                    b=settings.bm25_b,
                )

                self._bm25_enabled = True
                logger.info("✅ BM25Vectorizer initialized successfully")
                if metrics_collector:
                    metrics_collector.bm25_initialization_success_total.inc()
                return True

            except ImportError as e:
                logger.error(
                    "❌ BM25Vectorizer import failed: %s",
                    e,
                    extra={
                        "attempt": attempt + 1,
                        "max_attempts": self._max_bm25_init_attempts,
                        "error_type": "import_error",
                    },
                )
                if metrics_collector:
                    metrics_collector.bm25_initialization_failed_total.labels(
                        error_type="import_error",
                    ).inc()
                # Import errors are permanent - don't retry
                return False

            except Exception as e:
                self._bm25_initialization_attempts = attempt + 1
                logger.warning(
                    f"⚠️ BM25Vectorizer initialization failed (attempt {attempt + 1}/{self._max_bm25_init_attempts}): {e}",
                    extra={
                        "attempt": attempt + 1,
                        "max_attempts": self._max_bm25_init_attempts,
                        "error_type": type(e).__name__,
                    },
                )
                if metrics_collector:
                    metrics_collector.bm25_initialization_failed_total.labels(
                        error_type=type(e).__name__,
                    ).inc()

                if attempt < self._max_bm25_init_attempts - 1:
                    # Exponential backoff
                    await asyncio.sleep(2**attempt)
                else:
                    logger.error(
                        f"❌ BM25Vectorizer initialization failed after {self._max_bm25_init_attempts} attempts. "
                        f"Falling back to dense-only search.",
                        extra={
                            "final_error": str(e),
                            "error_type": type(e).__name__,
                        },
                    )
                    # Alert on persistent failure
                    await self._alert_bm25_failure(e)
                    return False

        return False

    async def _alert_bm25_failure(self, error: Exception) -> None:
        """Alert on BM25 persistent failure."""
        # Send alert to monitoring system
        try:
            # Note: AlertService may not exist, so we just log for now
            logger.error(
                f"BM25 Initialization Failed: BM25Vectorizer failed to initialize after {self._max_bm25_init_attempts} attempts. "
                f"System falling back to dense-only search.",
                extra={
                    "error": str(error),
                    "error_type": type(error).__name__,
                },
            )
        except Exception as alert_error:
            logger.error("Failed to send BM25 failure alert: %s", alert_error)

    @property
    def cultural_insights(self) -> Any:
        """Access to CulturalInsightsService (public API)."""
        return self._cultural_insights

    @property
    def hybrid_search_service(self) -> Any:
        """
        Access to HybridSearchService for advanced hybrid search.

        Returns:
            HybridSearchService instance for BM25 + dense vector search

        Example:
            >>> hybrid_results = await search_service.hybrid_search_service.search_hybrid(
            ...     query="visa KITAS",
            ...     collection="legal_unified_hybrid",
            ...     limit=10,
            ...     alpha=0.5
            ... )
        """
        from backend.services.rag.hybrid_search import get_hybrid_search_service

        return get_hybrid_search_service()

    @cached_property
    def _embedding_locks(self) -> WeakValueDictionary[str, asyncio.Lock]:
        # A lock lives only while a caller holds or waits for it. Never
        # retain an unbounded second index of past queries alongside the LRU.
        return WeakValueDictionary()

    async def _query_embedding(self, expanded_query: str) -> list[float]:
        key = expanded_query.strip().lower()
        if key in self._embedding_cache:
            self._embedding_cache.move_to_end(key)
            return self._embedding_cache[key]

        # Parallel collection searches miss the same cold key together.
        # Recheck after acquiring it, including when the first caller failed
        # or was cancelled. Other questions and vector searches run freely.
        async with self._embedding_locks.setdefault(key, asyncio.Lock()):
            if key in self._embedding_cache:
                self._embedding_cache.move_to_end(key)
                return self._embedding_cache[key]
            embedding = await self.embedder.generate_query_embedding(expanded_query)
            if not embedding:
                raise ValueError("Failed to generate query embedding")
            if len(self._embedding_cache) >= self._embedding_cache_max:
                self._embedding_cache.popitem(last=False)
            self._embedding_cache[key] = embedding
            return embedding

    async def _prepare_search_context(
        self,
        query: str,
        user_level: int,
        tier_filter: list[TierLevel] | None,
        collection_override: str | None,
        apply_filters: bool | None,
    ) -> tuple[list[float], str, Any, dict[str, Any] | None, list[str], bool]:
        """Prepare common context for search operations (DRY helper).

        Extracts shared logic from search() and search_with_reranking():
        - Generate query embedding
        - Route to collection
        - Get vector DB client
        - Build tier/repealed filters
        - Determine allowed tier values

        Args:
            query: Search query
            user_level: User access level (0-3)
            tier_filter: Optional tier restriction
            collection_override: Force specific collection
            apply_filters: Whether to apply filters (None = default behavior)

        Returns:
            Tuple of (query_embedding, collection_name, vector_db, chroma_filter,
            tier_values, collection_substituted). ``collection_substituted`` is True
            only when the routed/requested collection has no registered vector_db
            and this helper silently fell back to ``legal_unified`` — the caller
            MUST surface it rather than let a substitution ride as if it were the
            collection actually asked for.

        Raises:
            ValueError: If query is empty or user_level is out of range
        """
        # Validate input
        if not query or not query.strip():
            raise ValueError("Query cannot be empty")

        if user_level < 0 or user_level > 3:
            raise ValueError(f"User level must be between 0 and 3, got {user_level}")

        # Expand query with keyword translations (IT/EN → EN/ID)
        # This improves embedding match with Indonesian-language documents
        from backend.services.search.keyword_translator import get_keyword_translator

        translator = get_keyword_translator()
        expanded_query = translator.translate(query)
        if expanded_query != query:
            logger.debug(
                "Query expanded for embedding: query_len=%d → expanded_len=%d",
                len(query),
                len(expanded_query),
            )

        query_embedding = await self._query_embedding(expanded_query)

        # Route to appropriate collection
        routing_info = await self._route_search_query(
            query=query,
            collection_override=collection_override,
            enable_fallbacks=False,
        )
        collection_name = routing_info["collection_name"]

        # Get vector DB client
        collection_substituted = False
        vector_db = self.collection_manager.get_collection(collection_name)
        if not vector_db:
            logger.error("❌ Unknown collection, defaulting to legal_unified")
            vector_db = self.collection_manager.get_collection("legal_unified")
            collection_name = "legal_unified"
            collection_substituted = True
            if not vector_db:
                raise ValueError("Failed to initialize default collection")

        # Determine allowed tiers
        allowed_tiers = self.LEVEL_TO_TIERS.get(user_level, [])
        if tier_filter:
            allowed_tiers = [t for t in allowed_tiers if t in tier_filter]

        # Build filter (only for zantara_books)
        tier_filter_dict = None
        if collection_name == "zantara_books" and allowed_tiers:
            tier_values = [t.value for t in allowed_tiers]
            tier_filter_dict = {"tier": {"$in": tier_values}}
        else:
            tier_values = []

        # Build combined filter
        chroma_filter = build_search_filter(
            tier_filter=tier_filter_dict,
            exclude_repealed=True,
            exclude_historical=self._requires_current_law_guard(collection_name),
        )

        # Control filter application
        if apply_filters is False:
            # Tier/repeal tuning can be intentionally disabled by internal
            # callers, but historical evidence is never eligible as current law.
            chroma_filter = (
                build_search_filter(
                    exclude_repealed=False,
                    exclude_historical=True,
                )
                if self._requires_current_law_guard(collection_name)
                else None
            )

        return query_embedding, collection_name, vector_db, chroma_filter, tier_values, collection_substituted

    async def search(
        self,
        query: str,
        user_level: int,
        limit: int = 5,
        tier_filter: list[TierLevel] = None,
        collection_override: str | None = None,
        apply_filters: bool | None = None,
    ) -> dict[str, Any]:
        """
        Semantic search with tier-based access control and intelligent collection routing.

        Args:
            query: Search query
            user_level: User access level (0-3)
            limit: Max results
            tier_filter: Optional specific tier filter
            collection_override: Force specific collection (for testing)
            apply_filters: If True, apply tier/exclude_repealed filters. If None, uses default
                          behavior (filters disabled for backward compatibility with chat path).

        Returns:
            Search results with metadata
        """
        try:
            # Multi-query expansion: generate 2-3 alternative queries, search each, RRF fusion
            if (
                getattr(settings, "enable_query_expansion", False)
                and len(query.split()) > 4
                and not collection_override  # skip for targeted single-collection searches
            ):
                try:
                    multi_result = await self._search_with_multi_expansion(
                        query=query,
                        user_level=user_level,
                        limit=limit,
                        tier_filter=tier_filter,
                        apply_filters=apply_filters,
                    )
                    if multi_result and multi_result.get("results"):
                        return multi_result
                except Exception as e:
                    logger.warning("Multi-query expansion failed, falling back: %s", exc_summary(e))

            # Query Expansion - translate to multiple languages for better matching
            expanded_query = await self.query_expander.expand(query)
            search_query = expanded_query  # Use expanded query for embedding

            # Prepare search context (DRY: shared logic with search_with_reranking)
            embedding_start = time.time() if METRICS_AVAILABLE else None
            (
                query_embedding,
                collection_name,
                vector_db,
                chroma_filter,
                tier_values,
                collection_substituted,
            ) = await self._prepare_search_context(
                search_query,
                user_level,
                tier_filter,
                collection_override,
                apply_filters,
            )
            if METRICS_AVAILABLE and embedding_start:
                rag_embedding_duration.observe(time.time() - embedding_start)

            # Debug logging (only in debug mode)
            logger.debug(
                "Query: query_len=%d, embedding_dim=%d, provider=%s",
                len(query),
                len(query_embedding),
                self.embedder.provider,
            )
            logger.debug(
                "Parameters: collection_override_set=%s, user_level=%s, limit=%s",
                collection_override is not None,
                user_level,
                limit,
            )
            logger.debug("Final collection: %s", collection_name)
            if chroma_filter:
                logger.debug("Filter applied: %s", chroma_filter)

            # Try hybrid search if BM25 available
            if self._bm25_enabled and self._bm25_vectorizer:
                try:
                    # Generate sparse vector using BM25
                    query_sparse = self._bm25_vectorizer.generate_query_sparse_vector(query)

                    # Try hybrid search if vector_db supports it
                    if query_sparse and hasattr(vector_db, "hybrid_search"):
                        raw_results = await vector_db.hybrid_search(
                            query_embedding=query_embedding,
                            query_sparse=query_sparse,
                            filter=chroma_filter,
                            limit=limit,
                            prefetch_limit=limit * 3,
                        )
                        if metrics_collector:
                            metrics_collector.search_hybrid_total.inc()
                        # B1.1 / ruling R1, same discrimination as
                        # hybrid_search():1169 — `vector_db.hybrid_search()`
                        # can degrade to dense internally
                        # (core/qdrant_db.py:1362) and that dict carries no
                        # "search_type" key. Read the key's PRESENCE, never
                        # its value.
                        declared_kind = (
                            score_provenance.HYBRID_RRF_FORMATTED
                            if "search_type" in raw_results
                            else score_provenance.DENSE_FORMATTED
                        )
                    else:
                        # Fallback to dense-only if hybrid_search not available
                        raise AttributeError("vector_db does not support hybrid_search")

                except Exception as e:
                    logger.warning(
                        "⚠️ Hybrid search failed, falling back to dense-only: %s",
                        exc_summary(e),
                        extra={
                            "query_len": len(query),
                            "collection": collection_name if collection_override is None else "<override>",
                        },
                    )
                    if metrics_collector:
                        metrics_collector.search_hybrid_failed_total.inc()
                    declared_kind = score_provenance.DENSE_FORMATTED
                    # Fall through to dense-only search
                    use_vector_name = "dense" if _uses_named_vectors(collection_name) else None
                    raw_results = await vector_db.search(
                        query_embedding=query_embedding,
                        filter=chroma_filter,
                        limit=limit,
                        vector_name=use_vector_name,
                    )
                    if metrics_collector:
                        metrics_collector.search_dense_only_total.inc()
            else:
                # Fallback: Dense-only search
                use_vector_name = "dense" if _uses_named_vectors(collection_name) else None
                raw_results = await vector_db.search(
                    query_embedding=query_embedding,
                    filter=chroma_filter,
                    limit=limit,
                    vector_name=use_vector_name,
                )
                if metrics_collector:
                    metrics_collector.search_dense_only_total.inc()
                declared_kind = score_provenance.DENSE_FORMATTED

            # Format results using helper method
            formatted_results = format_search_results(
                raw_results,
                collection_name,
                primary_collection=None,
                query=query,
                score_kind=declared_kind,
            )

            # Record query for health monitoring
            avg_score = (
                sum(r["score"] for r in formatted_results) / len(formatted_results)
                if formatted_results
                else 0.0
            )
            self.health_monitor.record_query(
                collection_name=collection_name,
                had_results=len(formatted_results) > 0,
                result_count=len(formatted_results),
                avg_score=avg_score,
            )

            return {
                "query": query,
                "results": formatted_results,
                "user_level": user_level,
                "allowed_tiers": tier_values,
                "collection_used": collection_name,  # NEW: tracking which collection was searched
                "collection_substituted": collection_substituted,
            }

        except (
            qdrant_exceptions.UnexpectedResponse,
            httpx.HTTPError,
            ValueError,
            KeyError,
        ) as search_exc:
            logger.error(
                "❌ Search failed completely: %s",
                exc_summary(search_exc),
                extra={
                    "query_len": len(query),
                    "user_level": user_level,
                    "collection_override_set": collection_override is not None,
                },
            )
            if metrics_collector:
                metrics_collector.search_failed_total.inc()

            # Return empty results instead of raising
            return {
                "query": query,
                "results": [],
                "user_level": user_level,
                "allowed_tiers": [],
                "collection_used": collection_override or "unknown",
                "error": "Search service temporarily unavailable",
            }
            raise

    async def _search_with_multi_expansion(
        self,
        query: str,
        user_level: int,
        limit: int = 5,
        tier_filter: list[TierLevel] | None = None,
        apply_filters: bool | None = None,
    ) -> dict[str, Any]:
        """
        Search with LLM-generated multi-query expansion and RRF fusion.

        Generates 2-3 alternative queries via Gemini Flash, searches each,
        then fuses results using Reciprocal Rank Fusion (RRF).

        Only activated when ENABLE_QUERY_EXPANSION=true and query > 4 words.

        Args:
            query: Original user query
            user_level: User access level (0-3)
            limit: Max final results after fusion
            tier_filter: Optional tier restriction
            apply_filters: Whether to apply filters

        Returns:
            Search results dict with fused results, or empty if expansion fails.
        """
        from backend.services.search.query_expander import get_query_expander

        expander = get_query_expander()
        alt_queries = await expander.expand_multi(query)

        if len(alt_queries) <= 1:
            # No expansion happened — fall through to normal search
            return {}

        logger.info("Multi-query expansion: query_len=%d → %d queries", len(query), len(alt_queries))

        # Search each alternative (limit=3 per query to keep cost/latency down)
        per_query_limit = max(3, limit)
        all_results: list[list[dict[str, Any]]] = []

        async def _single_search(q: str) -> list[dict[str, Any]]:
            try:
                async with asyncio.timeout(8.0):
                    res = await self._single_query_search(
                        query=q,
                        user_level=user_level,
                        limit=per_query_limit,
                        tier_filter=tier_filter,
                        apply_filters=apply_filters,
                    )
                    return res.get("results", [])
            except Exception as e:
                logger.warning("Multi-expansion sub-query failed: %s", exc_summary(e))
                return []

        # Structured concurrency (Python 3.11+); _single_search swallows exceptions.
        async with asyncio.TaskGroup() as tg:
            sub_tasks = [tg.create_task(_single_search(q)) for q in alt_queries]
        sub_results = [t.result() for t in sub_tasks]
        for sr in sub_results:
            if sr:
                all_results.append(sr)

        if not all_results:
            return {}

        # RRF fusion across result sets
        fused = self._rrf_fuse_multi(all_results, k=60)

        # Deduplicate by document ID
        seen_ids: set[str] = set()
        deduped: list[dict[str, Any]] = []
        for doc in fused:
            doc_id = doc.get("id", "")
            if doc_id and doc_id not in seen_ids:
                seen_ids.add(doc_id)
                deduped.append(doc)
            elif not doc_id:
                # No ID — dedup by first 100 chars of text
                text_key = doc.get("text", "")[:100]
                if text_key not in seen_ids:
                    seen_ids.add(text_key)
                    deduped.append(doc)

        final_results = deduped[:limit]

        return {
            "query": query,
            "results": final_results,
            "user_level": user_level,
            "allowed_tiers": [],
            "collection_used": "multi_expansion",
            "expansion_queries": len(alt_queries),
            "expansion_applied": True,
        }

    async def _single_query_search(
        self,
        query: str,
        user_level: int,
        limit: int = 5,
        tier_filter: list[TierLevel] | None = None,
        apply_filters: bool | None = None,
    ) -> dict[str, Any]:
        """Execute a single search query (no expansion, no recursion)."""
        embedding_start = time.time() if METRICS_AVAILABLE else None
        (
            query_embedding,
            collection_name,
            vector_db,
            chroma_filter,
            _tier_values,
            collection_substituted,
        ) = await self._prepare_search_context(query, user_level, tier_filter, None, apply_filters)
        if METRICS_AVAILABLE and embedding_start:
            rag_embedding_duration.observe(time.time() - embedding_start)

        # Determine vector name
        use_vector_name = "dense" if _uses_named_vectors(collection_name) else None

        search_start = time.time() if METRICS_AVAILABLE else None
        raw_results = await vector_db.search(
            query_embedding=query_embedding,
            filter=chroma_filter,
            limit=limit,
            vector_name=use_vector_name,
        )
        if METRICS_AVAILABLE and search_start:
            rag_vector_search_duration.observe(time.time() - search_start)

        formatted_results = format_search_results(
            raw_results,
            collection_name,
            primary_collection=None,
            query=query,
            # B1.1: raw_results above came from the dense path, so the kind is
            # known here and is declared rather than left to the UNKNOWN default.
            score_kind=score_provenance.DENSE_FORMATTED,
        )
        return {
            "query": query,
            "results": formatted_results,
            "collection_used": collection_name,
            "collection_substituted": collection_substituted,
        }

    @staticmethod
    def _rrf_fuse_multi(
        result_sets: list[list[dict[str, Any]]],
        k: int = 60,
    ) -> list[dict[str, Any]]:
        """
        Reciprocal Rank Fusion across multiple result sets.

        RRF score = sum(1/(k + rank_i)) for each result set containing the doc.
        """
        scores: dict[str, float] = {}
        docs: dict[str, dict[str, Any]] = {}

        for result_set in result_sets:
            for rank, doc in enumerate(result_set, start=1):
                doc_id = doc.get("id", doc.get("text", "")[:100])
                if doc_id not in docs:
                    docs[doc_id] = doc
                    scores[doc_id] = 0.0
                scores[doc_id] += 1.0 / (k + rank)

        # Sort by RRF score descending
        sorted_ids = sorted(scores.keys(), key=lambda x: scores[x], reverse=True)

        result = []
        for doc_id in sorted_ids:
            doc = docs[doc_id].copy()
            doc["rrf_score"] = round(scores[doc_id], 6)
            result.append(doc)

        return result

    def _init_reranker(self) -> Any:
        """Lazy load the re-ranker based on config.

        Checks ``settings.reranker_backend`` (env ``RERANKER_BACKEND``):
          - ``"cross-encoder"`` -> local CrossEncoderReranker (free, ~75MB model)

        When ``reranker_backend`` is ``"cross-encoder"``, the reranker is
        explicitly enabled regardless of the legacy ``enable_reranker`` flag.
        """
        if not hasattr(self, "_reranker"):
            backend: str = getattr(settings, "reranker_backend", "cross-encoder")
            # HONESTY FIX (2026-07-18): this used to hardcode enabled=True
            # regardless of settings.enable_reranker (default False — the
            # cross-encoder model is intentionally NOT bundled in the prod
            # image, saves ~5GB). That forced CrossEncoderReranker to try
            # loading sentence_transformers on every call, fail with
            # "No module named 'sentence_transformers'", and silently
            # return zero scores — while callers still believed reranking
            # ran. Respecting the setting here makes `.enabled` honest, so
            # search_with_reranking()'s `if reranker.enabled:` check
            # actually short-circuits instead of eating the failed-import
            # cost on every query.
            reranker_enabled = getattr(settings, "enable_reranker", False)
            if backend == "cross-encoder":
                from backend.services.rag.reranker import CrossEncoderReranker

                self._reranker = CrossEncoderReranker(enabled=reranker_enabled)
                logger.info(
                    f"🔧 CrossEncoderReranker initialized: enabled={self._reranker.enabled}, "
                    f"model={self._reranker.model_name}",
                )
            else:
                logger.warning(
                    "⚠️ Unknown reranker_backend '%s', falling back to cross-encoder",
                    backend,
                )
                from backend.services.rag.reranker import CrossEncoderReranker

                self._reranker = CrossEncoderReranker(enabled=reranker_enabled)
        return self._reranker

    async def search_with_reranking(
        self,
        query: str,
        user_level: int,
        limit: int = 5,
        tier_filter: list[TierLevel] = None,
        collection_override: str | None = None,
    ) -> dict[str, Any]:
        """
        Enhanced search with Semantic Re-ranking.
        Retrieves 3x candidates and re-ranks them for higher precision.

        Args:
            query: Search query
            user_level: User access level (0-3)
            limit: Max results (final count after reranking)
            tier_filter: Optional specific tier filter
            collection_override: Force specific collection (for testing)

        Returns:
            Search results with reranking metadata
        """
        pipeline_start_time = time.time() if METRICS_AVAILABLE else None

        # 1. Retrieve more candidates (Wide Funnel)
        initial_limit = limit * 3

        results = await self.search(
            query=query,
            user_level=user_level,
            limit=initial_limit,
            tier_filter=tier_filter,
            collection_override=collection_override,
            apply_filters=True,  # Enable filters for reranked search
        )

        # PERFORMANCE FIX: Early exit for high-confidence results (>0.85 score)
        # See: docs/debug/performance/rag_pipeline_report.md
        # Skip reranking if top result already has high confidence
        if results["results"] and results["results"][0].get("score", 0) > 0.85:
            logger.info(
                f"⚡ Early exit: Top result score {results['results'][0]['score']:.3f} > 0.85, "
                "skipping reranking",
            )
            if METRICS_AVAILABLE:
                rag_early_exit_total.inc()
            results["results"] = results["results"][:limit]
            results["reranked"] = False
            results["early_exit"] = True
            return results

        # 2. Re-rank (track duration)
        reranker = self._init_reranker()
        if reranker.enabled:
            logger.info(f"🔍 Re-ranking {len(results['results'])} candidates")
            rerank_start = time.time() if METRICS_AVAILABLE else None
            reranked_docs = await reranker.rerank(query, results["results"], top_k=limit)
            if METRICS_AVAILABLE and rerank_start:
                rag_reranking_duration.observe(time.time() - rerank_start)
            results["results"] = reranked_docs
            results["reranked"] = True
            results["early_exit"] = False
        else:
            logger.warning("⚠️ ReRanker disabled - skipping rerank")
            results["reranked"] = False
            results["early_exit"] = False
            results["results"] = results["results"][:limit]

        # Track total pipeline duration
        if METRICS_AVAILABLE and pipeline_start_time:
            rag_pipeline_duration.observe(time.time() - pipeline_start_time)

        return results

    async def hybrid_search(
        self,
        query: str,
        user_level: int,
        limit: int = 5,
        tier_filter: list[TierLevel] = None,
        collection_override: str | None = None,
        apply_filters: bool | None = None,
        fallback_to_plain: bool = True,
    ) -> dict[str, Any]:
        """
        Hybrid search combining dense vectors and BM25 sparse vectors.

        Uses Reciprocal Rank Fusion (RRF) to combine results from both
        dense semantic search and BM25 keyword search for optimal retrieval.

        Results are cached in Redis (TTL 1h) keyed by query+user_level+limit+collection.
        Cache reduces avg latency from ~894ms to <100ms for repeated queries.

        Args:
            query: Search query
            user_level: User access level (0-3)
            limit: Max results
            tier_filter: Optional specific tier filter
            collection_override: Force specific collection
            apply_filters: If True, apply tier/exclude_repealed filters
            fallback_to_plain: If True (default, historical behavior), any
                error in the hybrid path falls back to `self.search()` —
                which runs LLM query expansion (Gemini, via QueryExpander).
                Pass False on paths with a zero-LLM contract (the WA
                codex-route package builder, BOT-V4 S2): the error is
                re-raised so the caller degrades WITHOUT an LLM ever being
                reachable from this call.

        Returns:
            Search results with hybrid search metadata
        """
        # --- Cache lookup ---
        from backend.core.cache import get_cache_service

        cache = get_cache_service()
        cache_key = cache._generate_key(
            "hybrid_search",
            query,
            user_level=user_level,
            limit=limit,
            collection_override=collection_override or "",
        )
        cached_result = await cache.get(cache_key)
        if cached_result is not None:
            cached_result["cache_hit"] = True
            # B1.1: a cached entry written before score_provenance existed
            # (or by a legacy code path) carries no score_kind — declare it
            # UNKNOWN rather than leaving the field absent. No number moves.
            for entry in cached_result.get("results", []):
                if (
                    isinstance(entry, dict)
                    and score_provenance.SCORE_KIND_KEY not in entry
                ):
                    score_provenance.stamp(entry, score_provenance.UNKNOWN)
            return cached_result

        try:
            # Prepare search context (same as regular search)
            embedding_start = time.time() if METRICS_AVAILABLE else None
            (
                query_embedding,
                collection_name,
                vector_db,
                chroma_filter,
                _tier_values,
                collection_substituted,
            ) = await self._prepare_search_context(
                query,
                user_level,
                tier_filter,
                collection_override,
                apply_filters,
            )
            if METRICS_AVAILABLE and embedding_start:
                rag_embedding_duration.observe(time.time() - embedding_start)

            # Generate BM25 sparse vector
            query_sparse = None
            if self._bm25_vectorizer:
                query_sparse = self._bm25_vectorizer.generate_query_sparse_vector(query)
                logger.debug(
                    f"Generated BM25 sparse vector: {len(query_sparse.get('indices', []))} tokens",
                )

            # Try hybrid search if available
            search_start = time.time() if METRICS_AVAILABLE else None
            if query_sparse and hasattr(vector_db, "hybrid_search"):
                raw_results = await vector_db.hybrid_search(
                    query_embedding=query_embedding,
                    query_sparse=query_sparse,
                    filter=chroma_filter,
                    limit=limit,
                    prefetch_limit=limit * 3,  # Get more candidates for fusion
                )
                search_type = raw_results.get("search_type", "hybrid_rrf")
                # B1.1 / ruling R1: score_kind is DECLARED by this branch,
                # never derived from the (known-lossy) search_type default
                # above. `vector_db.hybrid_search()` stamps its own native
                # RRF-shaped dict with a "search_type" key on every path
                # (success and its own empty-result error path) — the ONE
                # case that key is absent is when it silently degraded to
                # `self.search()` internally (core/qdrant_db.py:1362),
                # whose dense-shaped dict never carries that key. Checking
                # the key's PRESENCE (not its value) tells hybrid from
                # dense here without touching `search_type` itself.
                declared_kind = (
                    score_provenance.HYBRID_RRF_FORMATTED
                    if "search_type" in raw_results
                    else score_provenance.DENSE_FORMATTED
                )
            else:
                # Fallback to dense-only search
                use_vector_name = "dense" if _uses_named_vectors(collection_name) else None
                raw_results = await vector_db.search(
                    query_embedding=query_embedding,
                    filter=chroma_filter,
                    limit=limit,
                    vector_name=use_vector_name,
                )
                search_type = "dense_only"
                declared_kind = score_provenance.DENSE_FORMATTED

            if METRICS_AVAILABLE and search_start:
                rag_vector_search_duration.observe(time.time() - search_start)

            # Format results
            formatted_results = format_search_results(
                raw_results,
                collection_name,
                primary_collection=None,
                query=query,
                score_kind=declared_kind,
            )

            # Record query for health monitoring
            avg_score = (
                sum(r["score"] for r in formatted_results) / len(formatted_results)
                if formatted_results
                else 0.0
            )
            self.health_monitor.record_query(
                collection_name=collection_name,
                had_results=len(formatted_results) > 0,
                result_count=len(formatted_results),
                avg_score=avg_score,
            )

            result = {
                "query": query,
                "results": formatted_results,
                "collection": collection_name,
                "total_results": len(formatted_results),
                "search_type": search_type,
                "bm25_enabled": query_sparse is not None,
                "collection_substituted": collection_substituted,
            }

            # --- Cache write (non-blocking, TTL from redis_manager config) ---
            if formatted_results:
                try:
                    await cache.set(cache_key, result)
                except Exception as cache_err:
                    logger.debug("Cache write failed (non-critical): %s", cache_err)

            return result

        except Exception as e:
            logger.error("Hybrid search error: %s", exc_summary(e))
            if not fallback_to_plain:
                # Zero-LLM contract path (BOT-V4 S2): `self.search()` runs
                # Gemini query expansion, so falling back here would put an
                # LLM call on a path that promised none. Re-raise instead —
                # the caller owns the degradation.
                raise
            # Fallback to regular search on error
            return await self.search(
                query=query,
                user_level=user_level,
                limit=limit,
                tier_filter=tier_filter,
                collection_override=collection_override,
                apply_filters=apply_filters,
            )

    async def hybrid_search_with_reranking(
        self,
        query: str,
        user_level: int,
        limit: int = 5,
        tier_filter: list[TierLevel] = None,
        collection_override: str | None = None,
    ) -> dict[str, Any]:
        """
        Full hybrid search pipeline: BM25 + Dense + RRF + reranking.

        This is the most comprehensive search method combining:
        1. Dense vector search (semantic)
        2. BM25 sparse vector search (keyword)
        3. Reciprocal Rank Fusion (combining both)
        4. CrossEncoder or Ze-Rank reranking (final precision)

        Args:
            query: Search query
            user_level: User access level (0-3)
            limit: Max results (final count after all stages)
            tier_filter: Optional specific tier filter
            collection_override: Force specific collection

        Returns:
            Search results with full pipeline metadata
        """
        pipeline_start_time = time.time() if METRICS_AVAILABLE else None

        # 1. Hybrid search with overfetch for reranking
        initial_limit = limit * 3
        results = await self.hybrid_search(
            query=query,
            user_level=user_level,
            limit=initial_limit,
            tier_filter=tier_filter,
            collection_override=collection_override,
            apply_filters=True,
        )

        # 2. Early exit for high-confidence results
        if results["results"] and results["results"][0].get("score", 0) > 0.85:
            logger.info(
                f"⚡ Early exit: Top result score {results['results'][0]['score']:.3f} > 0.85",
            )
            if METRICS_AVAILABLE:
                rag_early_exit_total.inc()
            results["results"] = results["results"][:limit]
            results["reranked"] = False
            results["early_exit"] = True
            return results

        # 3. Re-rank with Ze-Rank 2
        reranker = self._init_reranker()
        if reranker.enabled:
            logger.info(
                f"🔍 Re-ranking {len(results['results'])} hybrid candidates",
            )
            rerank_start = time.time() if METRICS_AVAILABLE else None
            reranked_docs = await reranker.rerank(query, results["results"], top_k=limit)
            if METRICS_AVAILABLE and rerank_start:
                rag_reranking_duration.observe(time.time() - rerank_start)
            results["results"] = reranked_docs
            results["reranked"] = True
            results["early_exit"] = False
        else:
            results["results"] = results["results"][:limit]
            results["reranked"] = False
            results["early_exit"] = False

        # Track total pipeline duration
        if METRICS_AVAILABLE and pipeline_start_time:
            rag_pipeline_duration.observe(time.time() - pipeline_start_time)

        reranker_label: str = getattr(settings, "reranker_backend", "cross-encoder")
        results["pipeline"] = f"hybrid_bm25_rrf_{reranker_label}"
        return results

    @cached(ttl=300, prefix="rag_multi_search")
    async def search_with_conflict_resolution(
        self,
        query: str,
        user_level: int,
        limit: int = 5,
        tier_filter: list[TierLevel] = None,
        enable_fallbacks: bool = True,
    ) -> dict[str, Any]:
        """Enhanced multi-collection search with conflict detection and resolution.

        Implements the Supreme Knowledge Architecture's conflict resolution pipeline:
        1. Intelligent routing: Classify query and determine primary collection
        2. Fallback chains: Add secondary collections based on confidence
        3. Parallel search: Query all relevant collections concurrently
        4. Conflict detection: Identify contradicting or outdated information
        5. Resolution: Apply timestamp-based and semantic deduplication
        6. Merge & rank: Combine results with score-based ordering

        Conflict Detection Algorithm:
        - Temporal conflicts: Same regulation with different timestamps
        - Semantic conflicts: Contradicting facts on same topic
        - Resolution: Prefer newer timestamps, higher scores, primary collection

        Args:
            query: Natural language search query
            user_level: User access level (0=S-tier only, 3=all tiers)
            limit: Max results PER collection (final may be 2x limit)
            tier_filter: Optional tier restriction (subset of allowed tiers)
            enable_fallbacks: If True, search fallback collections (default: True)

        Returns:
            Dict containing:
                - query (str): Original query
                - results (list[dict]): Merged, deduped results (up to 2x limit)
                - user_level (int): Access level used
                - primary_collection (str): Main collection searched
                - collections_searched (list[str]): All collections queried
                - confidence (float): Router confidence in primary selection
                - conflicts_detected (int): Number of conflicts found
                - conflicts (list[dict]): Detailed conflict reports
                - fallbacks_used (bool): Whether fallback collections were used

        Note:
            - Caching: 5-minute TTL for query deduplication
            - Pricing queries: Routed to legal_unified_hybrid + visa_oracle (Fallback)
            - Health tracking: Records metrics for all collections searched
            - Error handling: Falls back to simple search on failure
            - Performance: ~200-500ms for 3 collections (parallel execution)

        Example:
            >>> results = await search_service.search_with_conflict_resolution(
            ...     query="What is the latest E33G visa requirement?",
            ...     user_level=2,
            ...     limit=5
            ... )
            >>> logger.info(f"Primary: {results['primary_collection']}")
            >>> logger.info(f"Searched: {results['collections_searched']}")
            >>> logger.info(f"Conflicts: {results['conflicts_detected']}")
            >>> for conflict in results['conflicts']:
            ...     logger.info(f"  - {conflict['type']}: {conflict['reason']}")
        """
        try:
            self.conflict_stats["total_multi_collection_searches"] += 1

            # Generate query embedding once (reuse for all collections)
            query_embedding = await self.embedder.generate_query_embedding(query)

            # Route query with fallbacks through the same SurfaceRouter-aware path.
            routing_info = await self._route_search_query(
                query=query,
                collection_override=None,
                enable_fallbacks=enable_fallbacks,
            )
            primary_collection = routing_info["collection_name"]
            collections_to_search = routing_info["collections"]
            confidence = routing_info["confidence"]

            if routing_info["is_pricing"]:
                logger.info(
                    "💰 PRICING QUERY → Routing to Fallback (legal_unified_hybrid + visa_oracle)",
                )
            else:
                logger.info(
                    f"🎯 [Conflict Resolution] Primary: {primary_collection} "
                    f"(confidence={confidence:.2f}), "
                    f"Total collections: {len(collections_to_search)}",
                )

            # Search all collections in parallel using asyncio.gather
            async def search_single_collection(collection_name: str) -> tuple[str, list]:
                """
                Search a single collection and format results.

                Applies tier filters, searches collection, and formats results.
                """
                vector_db = self.collection_manager.get_collection(collection_name)
                if not vector_db:
                    logger.warning("⚠️ Collection not found: %s, skipping", collection_name)
                    return collection_name, []

                # Determine allowed tiers (only for zantara_books)
                allowed_tiers = self.LEVEL_TO_TIERS.get(user_level, [])
                if tier_filter:
                    allowed_tiers = [t for t in allowed_tiers if t in tier_filter]

                # Build filter (only for zantara_books)
                tier_filter_dict = None
                if collection_name == "zantara_books" and allowed_tiers:
                    tier_values = [t.value for t in allowed_tiers]
                    tier_filter_dict = {"tier": {"$in": tier_values}}

                # Build combined filter with default exclusion of repealed laws
                chroma_filter = build_search_filter(
                    tier_filter=tier_filter_dict,
                    exclude_repealed=True,
                    exclude_historical=self._requires_current_law_guard(collection_name),
                )

                # Search this collection (async) - track duration
                use_vector_name = "dense" if _uses_named_vectors(collection_name) else None
                search_start = time.time() if METRICS_AVAILABLE else None
                raw_results = await vector_db.search(
                    query_embedding=query_embedding,
                    filter=chroma_filter,
                    limit=limit,
                    vector_name=use_vector_name,
                )
                if METRICS_AVAILABLE and search_start:
                    rag_vector_search_duration.observe(time.time() - search_start)

                # Format results using helper method
                formatted_results = format_search_results(
                    raw_results,
                    collection_name,
                    primary_collection=primary_collection,
                    query=query,
                    # B1.1: raw_results above came from the dense path, so the kind is
                    # known here and is declared rather than left to the UNKNOWN default.
                    score_kind=score_provenance.DENSE_FORMATTED,
                )

                return collection_name, formatted_results

            # Execute all searches in parallel (track parallel execution)
            if METRICS_AVAILABLE:
                rag_parallel_searches.inc(len(collections_to_search))
            search_tasks = [search_single_collection(coll) for coll in collections_to_search]
            search_results = await asyncio.gather(*search_tasks, return_exceptions=True)

            # Process results and collect health metrics for batch recording
            results_by_collection = {}
            health_metrics = []

            for result in search_results:
                if isinstance(result, Exception):
                    logger.error("Search task failed: %s", result)
                    continue
                collection_name, formatted_results = result

                if formatted_results:
                    results_by_collection[collection_name] = formatted_results
                    logger.info(
                        f"   ✓ {collection_name}: {len(formatted_results)} results (top score: {formatted_results[0]['score']:.2f})",
                    )

                    # Collect health metrics for batch recording
                    avg_score = sum(r["score"] for r in formatted_results) / len(formatted_results)
                    health_metrics.append(
                        {
                            "collection_name": collection_name,
                            "had_results": True,
                            "result_count": len(formatted_results),
                            "avg_score": avg_score,
                        },
                    )
                else:
                    # Collect zero-result query metrics
                    health_metrics.append(
                        {
                            "collection_name": collection_name,
                            "had_results": False,
                            "result_count": 0,
                            "avg_score": 0.0,
                        },
                    )

            # Batch record health metrics (performance optimization)
            if health_metrics:
                self.health_monitor.record_queries_batch(health_metrics)

            # Detect conflicts (delegate to ConflictResolver)
            conflicts = self.conflict_resolver.detect_conflicts(results_by_collection)

            # Resolve conflicts if any
            conflict_reports = []
            if conflicts:
                resolved_results, conflict_reports = self.conflict_resolver.resolve_conflicts(
                    results_by_collection,
                    conflicts,
                )
            else:
                # No conflicts - just merge all results
                resolved_results = []
                for coll_results in results_by_collection.values():
                    resolved_results.extend(coll_results)

            # Sort by score (descending)
            resolved_results.sort(key=lambda x: x["score"], reverse=True)

            # Limit final results
            final_results = resolved_results[: limit * 2]  # Return up to 2x limit to show conflicts

            return {
                "query": query,
                "results": final_results,
                "user_level": user_level,
                "primary_collection": primary_collection,
                "collections_searched": list(results_by_collection.keys()),
                "confidence": confidence,
                "conflicts_detected": len(conflicts),
                "conflicts": conflict_reports,
                "fallbacks_used": len(collections_to_search) > 1,
            }

        except (
            qdrant_exceptions.UnexpectedResponse,
            httpx.HTTPError,
            ValueError,
            KeyError,
            RuntimeError,
            Exception,  # Catch route_query/embedding/etc failures for fallback
        ) as e:
            logger.error("Search with conflict resolution error: %s", exc_summary(e))
            # Fallback to simple search
            return await self.search(query, user_level, limit, tier_filter)

    def get_conflict_stats(self) -> dict:
        """Get comprehensive conflict resolution statistics.

        Aggregates metrics from ConflictResolver and SearchService to provide
        insights into multi-collection search behavior and conflict patterns.

        REFACTORED: Delegates to ConflictResolver for core metrics.

        Returns:
            Dict with conflict resolution metrics:
                - total_multi_collection_searches (int): Total multi-collection queries
                - conflicts_detected (int): Number of conflicts found
                - conflicts_resolved (int): Number successfully resolved
                - timestamp_resolutions (int): Conflicts resolved by timestamp
                - conflict_rate (str): Percentage of searches with conflicts
                - resolution_rate (str): Percentage of conflicts successfully resolved

        Note:
            - Includes both detection and resolution metrics
            - Rates calculated as percentages with 1 decimal place
            - Useful for monitoring data quality and consistency

        Example:
            >>> stats = search_service.get_conflict_stats()
            >>> logger.info(f"Conflict rate: {stats['conflict_rate']}")
            >>> logger.info(f"Resolution rate: {stats['resolution_rate']}")
        """
        resolver_stats = self.conflict_resolver.get_stats()
        total_searches = self.conflict_stats["total_multi_collection_searches"]
        conflict_rate = (
            (resolver_stats["conflicts_detected"] / total_searches * 100)
            if total_searches > 0
            else 0.0
        )

        return {
            **self.conflict_stats,
            **resolver_stats,
            "conflict_rate": f"{conflict_rate:.1f}%",
            "resolution_rate": f"{(resolver_stats['conflicts_resolved'] / resolver_stats['conflicts_detected'] * 100) if resolver_stats['conflicts_detected'] > 0 else 0:.1f}%",
        }

    async def search_collection(
        self,
        query: str,
        collection_name: str,
        limit: int = 5,
        filter: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Direct search on a specific collection (e.g., for few-shot examples).

        Args:
            query: Search query
            collection_name: Target collection
            limit: Max results
            filter: Optional filter

        Returns:
            Search results
        """
        try:
            # Generate embedding
            query_embedding = await self.embedder.generate_query_embedding(query)

            # Get client (lazy loading)
            client = self.collection_manager.get_collection(collection_name)
            if not client:
                # Create ad-hoc client for new collections like conversation_examples
                from backend.core.qdrant_db import QdrantClient

                client = QdrantClient(
                    qdrant_url=settings.qdrant_url,
                    collection_name=collection_name,
                )

            # Search (async)
            raw_results = await client.search(
                query_embedding=query_embedding,
                filter=filter,
                limit=limit,
            )

            # Format results using helper method
            formatted_results = format_search_results(
                raw_results,
                collection_name,
                primary_collection=None,
                query=query,
                # B1.1: raw_results above came from the dense path, so the kind is
                # known here and is declared rather than left to the UNKNOWN default.
                score_kind=score_provenance.DENSE_FORMATTED,
            )

            return {"query": query, "results": formatted_results, "collection": collection_name}

        except (qdrant_exceptions.UnexpectedResponse, httpx.HTTPError, ValueError, KeyError) as e:
            logger.error("Collection search failed: %s", exc_summary(e))
            return {"results": [], "error": str(e)}
