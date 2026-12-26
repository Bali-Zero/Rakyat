"""
Agentic RAG Tool Definitions

This module contains the essential tool class definitions used by the AgenticRAGOrchestrator.
Each tool inherits from BaseTool and implements the required interface.

Essential Tools (Dec 2025):
- VectorSearchTool: Knowledge base search (Legal, Visa, KBLI).
- PricingTool: Official Service pricing lookup (High Precision).
- TeamKnowledgeTool: Team member information.
- CalculatorTool: Safe mathematical calculations (Safe Math).
- VisionTool: Visual document analysis.
- ImageGenerationTool: AI image generation (Google Imagen / Pollinations fallback).
- WebSearchTool: Web search for topics outside KB (tourism, lifestyle, general info).

DESIGN PRINCIPLE: No hardcoded keywords, patterns, or domain knowledge.
The LLM decides which collection to search based on the tool description.
"""

import json
import logging
from pathlib import Path
from typing import Any, NamedTuple

import httpx

from backend.app.utils.tracing import set_span_attribute, set_span_status, trace_span
from backend.core import score_provenance
from backend.services.crm.client_attention import today_wita
from backend.services.crm.entity_search import escape_like
from backend.services.kbli_eye import KBLIEye
from backend.services.kbli_pma_disclosure import (
    disclose_bali,
    disclose_pma,
    sanitize_kbli_search_result,
)
from backend.services.pricing.pricing_service import get_pricing_service
from backend.services.rag.vision_rag import VisionRAGService
from backend.services.tools.definitions import BaseTool

logger = logging.getLogger(__name__)

# Module-level persistent HTTP client for agentic tools
_client: httpx.AsyncClient | None = None


def _get_client(timeout: float = 30.0) -> httpx.AsyncClient:
    """Get or create the shared async client for agentic tools."""
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(
            timeout=timeout,
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
        )
    return _client


async def close_agentic_tools_client() -> None:
    """Close the module-level async client."""
    global _client
    if _client and not _client.is_closed:
        await _client.aclose()
    logger.info("Agentic tools module HTTP client closed.")


# Available collections - NO domain mapping, NO keywords
# The LLM reads the description and decides which to use
# Note: Collections ending in _hybrid have BM25 sparse vectors for better search
AVAILABLE_COLLECTIONS = [
    "visa_oracle",
    "legal_unified",
    "kbli_2025_final",  # KBLI 2025 - 1,559 canonical BPS codes + gold editorial
    "tax_genius",
    "bali_zero_pricing_hybrid",
    "immigration_circulars",  # Kemnaker/Imigrasi circulars
    "balizero_news",  # BaliZero intel articles: immigration, tax, bali news, business regulations
]


class VectorSearchTool(BaseTool):
    """
    Tool for vector search in knowledge base.

    NO pattern matching. NO keyword routing.
    The LLM decides which collection to search based on the description.
    If no collection specified, searches ALL collections (federated).
    """

    def __init__(self, retriever, user_level: int = 1) -> None:
        self.retriever = retriever
        self.user_level = user_level

    @property
    def name(self) -> str:
        """Return tool name."""
        return "vector_search"

    @property
    def description(self) -> str:
        """Description."""
        return (
            "Search the knowledge base for verified information.\n\n"
            "**DEFAULT: FEDERATED SEARCH** - Omit 'collection' to search ALL collections at once.\n"
            "This is recommended for complex questions that may span multiple topics.\n\n"
            "**OPTIONALLY specify a collection** ONLY for focused single-topic queries:\n"
            "- visa_oracle: Visas, KITAS, KITAP, immigration, stay permits\n"
            "- legal_unified: Full text of primary Indonesian laws and ministerial regulations "
            "- immigration (UU Keimigrasian, Permenkumham/PermenImipas on visa and izin tinggal, "
            "visa-free country lists), tax (PMK), labour (PP, THR), company law (PT, CV, Firma), "
            "KUHP, and regional Bali (Perda) regulations\n"
            "- kbli_2025_final: Business classification codes (KBLI 2025, BPS 7/2025 + PP28/2025), 1,559 codes with licensing detail, PMA status\n"
            "- tax_genius: Taxes, PPh, PPN, NPWP, fiscal matters\n"
            "- bali_zero_pricing_hybrid: Official Bali Zero service pricing and costs\n"
            "- immigration_circulars: Circulars, SE, and policy-update announcements on immigration "
            "(NOT the statutory text itself - for the laws/regulations, use legal_unified)\n"
            "- balizero_news: Latest news, intel articles, regulation updates, business news from BaliZero\n\n"
            "Example: 'PT PMA requirements' → federated (legal + visa + tax)\n"
            "Example: 'PPh 21 rates' → collection='tax_genius'\n"
            "Example: 'Quanto costa D12?' → collection='bali_zero_pricing_hybrid'"
        )

    @property
    def parameters_schema(self) -> dict:
        """Parameters schema."""
        return {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "The search query in natural language"},
                "collection": {
                    "type": "string",
                    "enum": AVAILABLE_COLLECTIONS,
                    "description": "The collection to search. Choose based on query topic. Omit to search all.",
                },
                "top_k": {
                    "type": "integer",
                    "description": "Number of results to return (default: 8)",
                },
            },
            "required": ["query"],
        }

    async def execute(self, query: str, collection: str = None, top_k: int = 8, **kwargs) -> str:
        """
        Execute vector search.

        If collection is specified: search only that collection.
        If collection is None: federated search across ALL collections.
        """
        with trace_span(
            "tool.vector_search",
            {
                "query_length": len(query),
                "requested_collection": collection or "federated_all",
                "top_k": top_k,
            },
        ):
            top_k = int(top_k) if top_k else 8

            # Determine which collections to search
            if collection:
                # LLM specified a collection - trust its judgment
                target_collections = [collection]
                logger.info("🔍 [Vector Search] LLM selected collection: %s", collection)
            else:
                # No collection specified - search ALL (federated)
                target_collections = AVAILABLE_COLLECTIONS.copy()
                logger.info(
                    f"🌐 [Federated Search] Searching all {len(target_collections)} collections",
                )

            set_span_attribute("collections_searched", str(target_collections))

            all_chunks = []
            seen_content = set()

            # Execute search across target collections in parallel for better performance
            import asyncio

            # Determine search method based on feature flags
            from backend.app.core.config import settings as _settings

            use_hybrid = getattr(_settings, "enable_hybrid_search", False)

            failed_cols: list[str] = []

            async def _search_collection(target_col) -> Any:
                try:
                    per_col_limit = 5 if len(target_collections) > 1 else top_k
                    # Per-collection timeout to prevent one slow collection from blocking everything
                    async with asyncio.timeout(15.0 if use_hybrid else 10.0):
                        if use_hybrid and hasattr(self.retriever, "hybrid_search_with_reranking"):
                            # Full pipeline: BM25 + Dense + RRF + CrossEncoder reranking
                            res = await self.retriever.hybrid_search_with_reranking(
                                query=query,
                                user_level=self.user_level,
                                limit=per_col_limit,
                                collection_override=target_col,
                            )
                        elif hasattr(self.retriever, "search_with_reranking"):
                            res = await self.retriever.search_with_reranking(
                                query=query,
                                user_level=self.user_level,
                                limit=per_col_limit,
                                collection_override=target_col,
                            )
                        else:
                            res = await self.retriever.search(
                                query=query,
                                user_level=self.user_level,
                                limit=per_col_limit,
                                collection_override=target_col,
                            )
                        return target_col, res.get("results", [])
                except asyncio.TimeoutError:
                    logger.warning("⏱️ Search timeout for collection %s", target_col)
                    failed_cols.append(target_col)
                    return target_col, []
                except Exception as e:
                    logger.warning("Search failed for %s: %s", target_col, e)
                    failed_cols.append(target_col)
                    return target_col, []

            if use_hybrid:
                logger.info("🔀 [Hybrid Search] Using BM25+Dense+RRF+CrossEncoder pipeline")

            from backend.core.collection_registry import canonicalize_collection_name
            from backend.services.rag.agentic import lex_scope

            lex_on = lex_scope.lex_allowed() and any(
                canonicalize_collection_name(c) == "legal_unified" for c in target_collections
            )
            lex_single = len(target_collections) == 1
            share_rule = lex_on and not lex_single and lex_scope.federated_rule() == "share"

            # Structured concurrency (Python 3.11+); _search_collection swallows exceptions.
            async with asyncio.TaskGroup() as tg:
                col_tasks = [tg.create_task(_search_collection(col)) for col in target_collections]
                # fetch() turns every failure into a fallback, so it cannot cancel the siblings.
                lex_task = (
                    tg.create_task(
                        lex_scope.fetch(query, lex_scope.fetch_limit(lex_single, top_k, share_rule))
                    )
                    if lex_on
                    else None
                )
            search_results = [t.result() for t in col_tasks]
            if failed_cols and len(failed_cols) == len(target_collections):
                logger.error(
                    "vector search degraded: all %d legacy collections failed",
                    len(target_collections),
                )
            lex_hits, lex_fallback, lex_old = [], "none", frozenset()
            share = False
            if lex_task is not None:
                lex_hits, lex_fallback = lex_task.result()
                for hit in lex_hits:
                    hit["_source_collection"] = "legal_lex_v1"
                if lex_hits:
                    lex_old = await lex_scope.old_copy_ids(lex_hits)
                    share = share_rule
                    if not lex_single and not share:
                        search_results.append(("legal_lex_v1", lex_hits))

            # Process and deduplicate results
            lex_dropped = 0
            for target_col, chunks_res in search_results:
                for chunk in chunks_res:
                    # Under `share` nothing is dropped here: share_positions skips old copies.
                    if lex_old and not share and isinstance(chunk, dict):
                        # Old copies leave BEFORE the dedupe, so one never hides a lex hit.
                        chunk["_source_collection"] = target_col
                        if lex_scope.is_old_copy(chunk, lex_old):
                            lex_dropped += 1
                            continue
                    text = (
                        chunk.get("text", "")
                        if isinstance(chunk, dict)
                        else getattr(chunk, "text", "")
                    )
                    # Deduplicate by first 100 chars
                    if text[:100] not in seen_content:
                        seen_content.add(text[:100])
                        if isinstance(chunk, dict):
                            chunk["_source_collection"] = target_col
                        all_chunks.append(chunk)

            # Sort by score and take top results
            all_chunks.sort(
                key=lambda x: x.get("score", 0) if isinstance(x, dict) else 0,
                reverse=True,
            )
            if lex_hits and lex_single:
                front, front_seen = [], set()
                for hit in lex_hits:
                    if hit["text"][:100] not in front_seen:
                        front_seen.add(hit["text"][:100])
                        front.append(hit)
                all_chunks = front + [
                    c
                    for c in all_chunks
                    if (c.get("text", "") if isinstance(c, dict) else getattr(c, "text", ""))[:100]
                    not in front_seen
                ]
            share_slots = None
            if share and failed_cols and not all_chunks:
                # An empty list after a failed collection is an outage, not "nothing matched".
                chunks, share_slots = [], 0
                lex_fallback = "upstream_error"
            elif share:
                chunks, share_slots, lex_dropped = lex_scope.share_positions(
                    all_chunks, top_k, lex_hits, lex_old, lex_scope.share_extra()
                )
            else:
                chunks = all_chunks[:top_k]
            if lex_on:
                lex_scope.log_attempt(
                    scope="share" if share else ("single" if lex_single else "federated"),
                    hits=len(lex_hits),
                    dropped=lex_dropped,
                    chunks=chunks,
                    fallback=lex_fallback,
                    slots=share_slots,
                )

            if _settings.voyage_shadow_observe:
                from backend.services.rag.agentic.voyage_scope import (
                    accepts_query,
                    record_observation,
                )

                if accepts_query(query):
                    from backend.services.rag.voyage_observer import observe_legal_search

                    summary = await observe_legal_search(
                        query, target_collections, chunks, top_k, _settings
                    )
                    record_observation(query, summary)

            if not chunks:
                set_span_status("ok")
                return json.dumps({"content": "No relevant documents found.", "sources": []})

            # Format output
            formatted_texts = []
            sources_metadata = []

            for i, chunk in enumerate(chunks):
                text = (
                    chunk.get("text", "")
                    if isinstance(chunk, dict)
                    else getattr(chunk, "text", str(chunk))
                )
                source_col = chunk.get("_source_collection", "unknown")
                metadata = chunk.get("metadata", {}) if isinstance(chunk, dict) else {}
                text, metadata = sanitize_kbli_search_result(source_col, text, metadata)
                title = metadata.get("title") or "Document"

                doc_id = (
                    metadata.get("chapter_id")
                    or metadata.get("document_id")
                    or metadata.get("id", "")
                )

                # Include document ID in formatted text if available
                id_prefix = f"ID: {doc_id}\n" if doc_id else ""
                formatted_texts.append(
                    f"[{i + 1}] Source: {source_col} | Title: {title}\n{id_prefix}{text}",
                )

                sources_metadata.append(
                    {
                        "id": i + 1,
                        "title": title,
                        "url": metadata.get("url", ""),
                        "score": chunk.get("score", 0.0) if isinstance(chunk, dict) else 0.0,
                        # B1.1: carry the chunk's declared score_kind/score_raw
                        # through this projection (UNKNOWN/None when the
                        # chunk declared none) — never guessed from "score".
                        "score_kind": score_provenance.kind_of(chunk),
                        "score_raw": score_provenance.raw_of(chunk),
                        "collection": source_col,
                        "doc_id": doc_id,
                        "snippet": text[:500],
                    },
                )

            content_str = "\n\n".join(formatted_texts)
            set_span_status("ok")
            return json.dumps({"content": content_str, "sources": sources_metadata})


def _default_kbli_dataset_path() -> Path:
    """Resolve the canonical KBLI dataset in local and Fly layouts."""
    module_path = Path(__file__).resolve()
    for parent in module_path.parents:
        for relative_path in (
            Path("source_documents/KBLI_2025_FINAL_CLEAN.json"),
            Path("data/source_documents/KBLI_2025_FINAL_CLEAN.json"),
        ):
            candidate = parent / relative_path
            if candidate.is_file():
                return candidate
    # KBLIEye will log the missing-dataset failure and return an explicit
    # DATABASE_NOT_LOADED state. Keep the expected Fly path in that log,
    # without indexing beyond the shallower /app container hierarchy.
    return Path("/app/source_documents/KBLI_2025_FINAL_CLEAN.json")


class KBLICanonicalLookupTool(BaseTool):
    """Exact lookup against the versioned KBLI 2025 canonical dataset.

    Semantic search remains useful for discovering codes from a business
    description. It is the wrong primitive once a five-digit code is already
    present: a near neighbour can outrank the requested record. This tool is
    deliberately exact and returns a compact subset of the canonical record
    needed for ownership, risk, and Bali-moratorium answers.
    """

    def __init__(self, dataset_path: str | Path | None = None) -> None:
        resolved_path = (
            Path(dataset_path) if dataset_path is not None else _default_kbli_dataset_path()
        )
        self._eye = KBLIEye(db_path=str(resolved_path.resolve()))

    @property
    def name(self) -> str:
        return "kbli_lookup"

    @property
    def description(self) -> str:
        return (
            "Look up one exact five-digit code in the canonical KBLI 2025 catalogue. "
            "ALWAYS use this before vector_search when the user supplies a specific "
            "five-digit KBLI code. Returns PMA ownership fields only when their complete "
            "official evidence tuple is located, otherwise NOT_VERIFIED; also returns "
            "large-scale OSS risk and Bali-side moratorium fields. If found=false, do not "
            "invent or silently map the code to a semantic neighbour."
        )

    @property
    def parameters_schema(self) -> dict:
        return {
            "type": "object",
            "properties": {
                "code": {
                    "type": "string",
                    "description": "Exact five-digit KBLI 2025 code, for example 51101",
                }
            },
            "required": ["code"],
        }

    async def execute(self, code: str, **kwargs) -> str:
        clean_code = str(code or "").strip()
        source = {"dataset": "KBLI_2025_FINAL_CLEAN.json"}
        if len(clean_code) != 5 or not clean_code.isdigit():
            return json.dumps(
                {
                    "found": False,
                    "code": clean_code,
                    "reason": "INVALID_KBLI_CODE_FORMAT",
                    "source": source,
                }
            )

        if not self._eye.data:
            return json.dumps(
                {
                    "found": False,
                    "code": clean_code,
                    "error": "DATASET_UNAVAILABLE",
                    "source": source,
                }
            )

        record = next(
            (
                item
                for item in self._eye.data
                if str(item.get("kode_kbli_2025", "")).strip() == clean_code
            ),
            None,
        )
        if record is None:
            return json.dumps(
                {
                    "found": False,
                    "code": clean_code,
                    "reason": "CODE_NOT_IN_KBLI_2025_CANONICAL",
                    "source": source,
                }
            )

        large_scale_risks: set[str] = set()
        for scope in record.get("per_skala", []) or []:
            if not isinstance(scope, dict):
                continue
            scales = scope.get("skala_usaha") or []
            if isinstance(scales, str):
                scales = [scales]
            elif not isinstance(scales, (list, tuple, set)):
                scales = [scales]
            risk = scope.get("kategori_risiko")
            if "Besar" in scales and risk:
                large_scale_risks.add(str(risk))
        disclosed = disclose_pma(record)
        bali_disclosure = disclose_bali(record)
        bali: dict[str, Any] = {}
        if bali_disclosure["has_bali_l4"]:
            # The source object carries internal working fields.  The model
            # boundary is an explicit allowlist, never "all except known".
            bali = {
                "status": bali_disclosure["bali_status"],
                "blocked": bali_disclosure["bali_blocked"],
                "needs_review": bali_disclosure["bali_needs_review"],
                "reason": bali_disclosure["bali_reason"],
                # A sourced Bali closure carries its own source, its scope
                # (hotels: under 6,000 m²) and whether it is a conservative
                # reading — the raw confidence token stays internal.
                "closure_url": bali_disclosure["bali_closure_url"],
                "closure_scope": bali_disclosure["bali_closure_scope"],
                "conservative_reading": bali_disclosure["bali_confidence"] != "HIGH",
            }

        payload = {
            "found": True,
            "code": clean_code,
            "title": record.get("judul"),
            "pma": {
                "status": disclosed["pma_status"],
                "max_foreign_ownership_percent": disclosed["pma_max_asing"],
                "condition": disclosed["pma_kondisi"],
                "verification_status": disclosed["pma_verification_status"],
                "official_basis": disclosed["pma_official_basis"],
                "source_vintage": disclosed["pma_source_vintage"],
                "cap_special": disclosed["pma_cap_special"],
                "cap_verified": disclosed["pma_cap_verified"],
            },
            "risk_at_large_scale": sorted(large_scale_risks),
            "bali": bali,
            "source": source,
        }
        return json.dumps(payload, ensure_ascii=False)


class CalculatorTool(BaseTool):
    """Tool for safe mathematical calculations"""

    @property
    def name(self) -> str:
        """Name."""
        return "calculator"

    @property
    def description(self) -> str:
        """Description."""
        return "Perform mathematical calculations. Use for taxes, fees, currency conversions, or any numerical computation."

    @property
    def parameters_schema(self) -> dict:
        """Parameters schema."""
        return {
            "type": "object",
            "properties": {
                "expression": {
                    "type": "string",
                    "description": "Math expression (e.g. '1000 * 0.22' or '15000000 / 15500')",
                },
            },
            "required": ["expression"],
        }

    async def execute(self, expression: str, **kwargs) -> str:
        try:
            from backend.app.utils.safe_math import SafeMathError, safe_evaluate

            try:
                result = safe_evaluate(expression)
            except SafeMathError as e:
                return f"Error in mathematical expression: {e}"

            # Format nicely
            if isinstance(result, float):
                result = int(result) if result == int(result) else round(result, 2)

            return (
                f"Result: {result:,}" if isinstance(result, (int, float)) else f"Result: {result}"
            )

        except Exception as e:
            return f"Calculation error: {e}"


class VisionTool(BaseTool):
    """Tool for visual document analysis"""

    def __init__(self) -> None:
        self.vision_service = VisionRAGService()

    @property
    def name(self) -> str:
        """Name."""
        return "vision_analysis"

    @property
    def description(self) -> str:
        """Description."""
        return "Analyze visual elements in documents (PDFs, images). Extract text, tables, or analyze document structure."

    @property
    def parameters_schema(self) -> dict:
        """Parameters schema."""
        return {
            "type": "object",
            "properties": {
                "file_path": {"type": "string", "description": "Path to the file to analyze"},
                "query": {"type": "string", "description": "What to look for in the document"},
            },
            "required": ["file_path", "query"],
        }

    async def execute(self, file_path: str, query: str, **kwargs) -> str:
        try:
            # Security: validate file path to prevent path traversal
            from pathlib import Path

            from backend.app.core.config import settings

            resolved = Path(file_path).resolve()
            allowed_dirs = [Path(d).resolve() for d in settings.get_vision_allowed_dirs]

            # Use is_relative_to for robust path checking (Python 3.9+)
            is_allowed = False
            for allowed_dir in allowed_dirs:
                try:
                    if resolved.is_relative_to(allowed_dir):
                        is_allowed = True
                        break
                except ValueError:
                    continue

            if not is_allowed:
                logger.warning("🛡️ VisionTool path traversal blocked: %s", file_path)
                return (
                    "Error: Access denied. File must be in one of the following directories: "
                    + ", ".join(settings.get_vision_allowed_dirs)
                )

            # Validate file extension
            allowed_extensions = {".pdf", ".png", ".jpg", ".jpeg", ".webp"}
            if resolved.suffix.lower() not in allowed_extensions:
                logger.warning(f"🛡️ VisionTool invalid extension blocked: {resolved.suffix}")
                return f"Error: File type {resolved.suffix} not supported. Allowed types: {', '.join(allowed_extensions)}"

            doc = await self.vision_service.process_pdf(str(resolved))
            result = await self.vision_service.query_with_vision(query, [doc], include_images=True)
            return f"Analysis result: {result['answer']}"
        except Exception as e:
            logger.error("Vision analysis failed: %s", e)
            return f"Vision analysis error: {e}"


class PricingTool(BaseTool):
    """Tool for official service pricing lookup"""

    def __init__(self, pricing_service=None) -> None:
        self.pricing_service = pricing_service or get_pricing_service()

    @property
    def name(self) -> str:
        """Name."""
        return "get_pricing"

    @property
    def description(self) -> str:
        """Description."""
        return (
            "🚨 MANDATORY for ALL Bali Zero service price questions. "
            "Get OFFICIAL pricing from Bali Zero database (NO AI generation, NO memory). "
            "USE THIS when user asks: 'quanto costa', 'price', 'prezzo', 'costo', 'harga', 'berapa', 'cost', 'pricing'. "
            "Returns EXACT current prices from official pricing database. "
            "NEVER guess prices - ALWAYS call this tool first for price questions."
        )

    @property
    def parameters_schema(self) -> dict:
        """Parameters schema."""
        return {
            "type": "object",
            "properties": {
                "service_type": {
                    "type": "string",
                    "enum": ["visa", "kitas", "business_setup", "tax_consulting", "legal", "all"],
                    "description": "Category of service",
                },
                "query": {
                    "type": "string",
                    "description": "Specific service to search for",
                },
            },
            "required": ["service_type"],
        }

    async def execute(self, service_type: str = "all", query: str = None, **kwargs) -> str:
        try:
            if not self.pricing_service.loaded:
                return str(
                    {
                        "error": True,
                        "message": "Pricing service unavailable — prices not loaded",
                        "action": "Redirect client to support: info@balizero.com",
                    }
                )
            if query:
                result = self.pricing_service.search_service(query)
            else:
                result = self.pricing_service.get_pricing_for_clients(service_type)
            return str(result)
        except Exception as e:
            logger.error("Pricing lookup failed: %s", e)
            return str(
                {
                    "error": True,
                    "message": f"Pricing lookup failed: {e}",
                    "action": "DO NOT guess prices — redirect to support",
                }
            )


class TeamKnowledgeTool(BaseTool):
    """Tool for team member information lookup"""

    def __init__(self, db_pool=None) -> None:
        self.db_pool = db_pool
        self._team_data = None

    def _load_team_data(self) -> list[dict[str, Any]]:
        if self._team_data is None:
            from backend.core.team_roster import load_team_roster, team_roster_source

            try:
                self._team_data = load_team_roster()
            except ValueError as e:
                logger.error(f"[{self.name}] Team roster unusable: {e}")
                self._team_data = []
            if not self._team_data:
                logger.error(
                    f"[{self.name}] CRITICAL: team roster not found (source={team_roster_source()}).",
                )
        return self._team_data

    @property
    def name(self) -> str:
        """Name."""
        return "team_knowledge"

    @property
    def description(self) -> str:
        """Description."""
        return "Get information about team members, their roles, departments, and contact info."

    @property
    def parameters_schema(self) -> dict:
        """Parameters schema."""
        return {
            "type": "object",
            "properties": {
                "query_type": {
                    "type": "string",
                    "enum": ["list_all", "search_by_role", "search_by_name", "search_by_email"],
                    "description": "Type of query to perform",
                },
                "search_term": {
                    "type": "string",
                    "description": "Term to search for (name, role, or email)",
                },
            },
            "required": ["query_type"],
        }

    async def execute(self, query_type: str = "list_all", search_term: str = "", **kwargs) -> str:
        try:
            team_data = self._load_team_data()
            if not team_data:
                return json.dumps({"error": "Team data not available"})

            search_term = search_term.lower().strip() if search_term else ""

            if query_type == "list_all":
                return json.dumps(
                    [{"name": m.get("name"), "role": m.get("role")} for m in team_data],
                )

            # Search logic
            matches = [m for m in team_data if search_term in json.dumps(m).lower()]
            return json.dumps({"matches": matches, "count": len(matches)})

        except Exception as e:
            logger.error("Team knowledge lookup failed: %s", e)
            return json.dumps({"error": str(e)})


class ImageGenerationTool(BaseTool):
    """Tool for generating images from text prompts using Pollinations.ai (free)."""

    @property
    def name(self) -> str:
        """Name."""
        return "generate_image"

    @property
    def description(self) -> str:
        """Description."""
        return (
            "Generate images from text descriptions. Use this when the user asks to "
            "create, generate, draw, or make an image/picture. Returns a URL to the generated image. "
            "Prompt should be descriptive (e.g., 'a blue lotus flower in digital art style')."
        )

    @property
    def parameters_schema(self) -> dict:
        """Parameters schema."""
        return {
            "type": "object",
            "properties": {
                "prompt": {
                    "type": "string",
                    "description": "Detailed text description of the image to generate",
                },
                "aspect_ratio": {
                    "type": "string",
                    "enum": ["1:1", "16:9", "9:16", "4:3", "3:4"],
                    "description": "Aspect ratio of the image (default: 1:1)",
                },
            },
            "required": ["prompt"],
        }

    async def execute(self, prompt: str, aspect_ratio: str = "1:1", **kwargs) -> str:
        """Generate an image using Pollinations.ai (free, no API key)."""
        from urllib.parse import quote

        with trace_span("tool.generate_image", {"prompt_length": len(prompt)}):
            try:
                aspect_params = {
                    "1:1": "width=1024&height=1024",
                    "16:9": "width=1024&height=576",
                    "9:16": "width=576&height=1024",
                    "4:3": "width=1024&height=768",
                    "3:4": "width=768&height=1024",
                }
                params = aspect_params.get(aspect_ratio, "width=1024&height=1024")
                image_url = (
                    f"https://image.pollinations.ai/prompt/{quote(prompt)}?{params}&nologo=true"
                )

                logger.info(f"[ImageGen] Generating image: {prompt[:50]}...")
                set_span_attribute("success", True)

                return json.dumps(
                    {
                        "success": True,
                        "image_url": image_url,
                        "service": "pollinations",
                        "message": f"Generated image for: {prompt}",
                    },
                )

            except Exception as e:
                logger.error("[ImageGen] Failed: %s", e)
                set_span_status("error", str(e))
                return json.dumps(
                    {"success": False, "error": f"Image generation failed: {e}"},
                )


class WebSearchTool(BaseTool):
    """
    Tool for searching the web when information is not available in the knowledge base.

    Supports two providers:
    - Tavily (preferred): AI-optimized search with 1,000 free queries/month
    - Brave (fallback): Independent search index with 2,000 free queries/month

    Use this tool ONLY when:
    1. The user asks about topics outside Bali Zero's core services (tourism, lifestyle, general info)
    2. The vector_search tool returns no relevant results
    3. The user explicitly asks for current/latest information from the web

    IMPORTANT: Results from this tool are NOT verified by Bali Zero's knowledge base.
    Always include the disclaimer when presenting web search results to users.
    """

    # Standard disclaimer for web results - append to all responses
    WEB_DISCLAIMER = (
        "\n\n---\n"
        "*Note: This information was sourced from the web and has not been verified "
        "by Bali Zero's official knowledge base. For visa, legal, tax, or business setup "
        "questions, please refer to our verified documentation or contact our team directly.*"
    )

    def __init__(self) -> None:
        self._tavily_key = None
        self._brave_key = None

    def _get_keys(self) -> tuple[str | None, str | None]:
        """Lazy load API keys from settings."""
        if self._tavily_key is None and self._brave_key is None:
            from backend.app.core.config import settings

            self._tavily_key = settings.tavily_api_key
            self._brave_key = settings.brave_api_key
        return self._tavily_key, self._brave_key

    @property
    def name(self) -> str:
        """Name."""
        return "web_search"

    @property
    def description(self) -> str:
        """Description."""
        return (
            "Search the web for information NOT available in the knowledge base.\n\n"
            "**USE CASES:**\n"
            "1. Tourism, restaurants, lifestyle, current events, general knowledge\n"
            "2. **LOCAL CONTEXT ENRICHMENT**: When user asks about opening a business in a specific "
            "location (e.g., 'restaurant in Canggu', 'hotel in Dago'), use this to find "
            "local competitors, market atmosphere, and scene description. This helps clients "
            "'breathe the atmosphere' of the area.\n\n"
            "**DO NOT use for:** visas, KITAS, PT PMA, taxes, legal - use vector_search instead.\n"
            "Web results are NOT verified and will include a disclaimer."
        )

    @property
    def parameters_schema(self) -> dict:
        """Parameters schema."""
        return {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "The search query in natural language"},
                "num_results": {
                    "type": "integer",
                    "description": "Number of results to return (default: 5, max: 10)",
                },
            },
            "required": ["query"],
        }

    async def _search_tavily(self, query: str, num_results: int, api_key: str) -> dict[str, Any]:
        """Search using Tavily API (AI-optimized)."""
        url = "https://api.tavily.com/search"
        headers = {
            "Content-Type": "application/json",
        }
        payload = {
            "api_key": api_key,
            "query": query,
            "max_results": num_results,
            "search_depth": "basic",
            "include_answer": True,
        }

        client = _get_client()
        response = await client.post(url, headers=headers, json=payload, timeout=15.0)
        response.raise_for_status()
        return response.json()

    async def _search_brave(self, query: str, num_results: int, api_key: str) -> dict[str, Any]:
        """Search using Brave Search API (fallback)."""
        url = "https://api.search.brave.com/res/v1/web/search"
        headers = {
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
            "X-Subscription-Token": api_key,
        }
        params = {
            "q": query,
            "count": num_results,
            "text_decorations": False,
            "search_lang": "en",
        }

        client = _get_client()
        response = await client.get(url, headers=headers, params=params, timeout=15.0)
        response.raise_for_status()
        return response.json()

    async def execute(self, query: str, num_results: int = 5, **kwargs) -> str:
        """
        Execute web search using Tavily (primary) or Brave (fallback).

        Returns formatted results with source URLs and the standard disclaimer.
        """
        import httpx

        with trace_span(
            "tool.web_search",
            {
                "query_length": len(query),
                "num_results": num_results,
            },
        ):
            tavily_key, brave_key = self._get_keys()

            if not tavily_key and not brave_key:
                logger.warning(
                    "⚠️ [WebSearch] No API keys configured (TAVILY_API_KEY or BRAVE_API_KEY)",
                )
                return json.dumps(
                    {
                        "success": False,
                        "error": "Web search not configured. Please contact support.",
                        "disclaimer": self.WEB_DISCLAIMER,
                    },
                )

            # Clamp num_results
            num_results = min(max(1, int(num_results) if num_results else 5), 10)

            try:
                provider = None
                results = []
                ai_answer = None

                # Try Tavily first (AI-optimized)
                if tavily_key:
                    try:
                        logger.info(f"🌐 [WebSearch] Searching Tavily: {query[:50]}...")
                        data = await self._search_tavily(query, num_results, tavily_key)
                        provider = "tavily"
                        results = data.get("results", [])
                        ai_answer = data.get("answer")  # Tavily provides AI-generated answer
                    except Exception as e:
                        logger.warning("⚠️ [WebSearch] Tavily failed: %s, trying Brave...", e)

                # Fallback to Brave
                if not results and brave_key:
                    try:
                        logger.info(f"🌐 [WebSearch] Searching Brave: {query[:50]}...")
                        data = await self._search_brave(query, num_results, brave_key)
                        provider = "brave"
                        results = data.get("web", {}).get("results", [])
                    except Exception as e:
                        logger.error("❌ [WebSearch] Brave also failed: %s", e)
                        raise

                if not results:
                    set_span_status("ok")
                    return json.dumps(
                        {
                            "success": True,
                            "content": "No relevant web results found for this query.",
                            "sources": [],
                            "disclaimer": self.WEB_DISCLAIMER,
                        },
                    )

                # Format results based on provider
                formatted_results = []
                sources = []

                # Add AI answer if available (Tavily)
                if ai_answer:
                    formatted_results.append(f"**Summary:** {ai_answer}\n")

                for i, result in enumerate(results[:num_results]):
                    if provider == "tavily":
                        title = result.get("title", "Untitled")
                        content = result.get("content", "No content available")
                        url = result.get("url", "")
                    else:  # brave
                        title = result.get("title", "Untitled")
                        content = result.get("description", "No description available")
                        content = content.replace("<strong>", "").replace("</strong>", "")
                        url = result.get("url", "")

                    formatted_results.append(
                        f"[{i + 1}] **{title}**\n   {content[:300]}...\n   Source: {url}",
                    )

                    sources.append(
                        {
                            "id": i + 1,
                            "title": title,
                            "url": url,
                            "content": content[:200],
                            "verified": False,
                        },
                    )

                content = "\n\n".join(formatted_results)
                content_with_disclaimer = content + self.WEB_DISCLAIMER

                logger.info(f"✅ [WebSearch] Found {len(sources)} results via {provider}")
                set_span_status("ok")

                return json.dumps(
                    {
                        "success": True,
                        "content": content_with_disclaimer,
                        "sources": sources,
                        "source_type": "web_search",
                        "provider": provider,
                        "disclaimer": self.WEB_DISCLAIMER,
                        "query": query,
                    },
                )

            except httpx.HTTPStatusError as e:
                logger.error(f"❌ [WebSearch] HTTP error: {e.response.status_code}")
                set_span_status("error", str(e))
                return json.dumps(
                    {
                        "success": False,
                        "error": f"Web search failed: HTTP {e.response.status_code}",
                        "disclaimer": self.WEB_DISCLAIMER,
                    },
                )
            except Exception as e:
                logger.error("❌ [WebSearch] Error: %s", e)
                set_span_status("error", str(e))
                return json.dumps(
                    {
                        "success": False,
                        "error": f"Web search error: {e!s}",
                        "disclaimer": self.WEB_DISCLAIMER,
                    },
                )


_TIMESHEET_NO_IDENTITY = "Timesheet actions need a signed-in team member"
_TIMESHEET_NOT_YOURS = "A timesheet action can only be done for yourself"


def _timesheet_caller(trusted: dict[str, Any]) -> str | None:
    """The address of the person the executor's trusted arguments name, or None.

    A desk session names its signed-in user. With no desk user, a trusted WhatsApp team
    profile names its sender. Nothing else names anyone: ``_user_id`` is the transport's
    principal (on the WhatsApp path, the bot's), and the creator profile carries no
    address. No one acts for someone else here, an admin included.
    """
    desk_user = trusted.get("_desk_user")
    if desk_user is not None:
        email = desk_user.get("email") if isinstance(desk_user, dict) else None
        if not isinstance(email, str) or "@" not in email.strip():
            return None
        return email.strip().lower()
    profile = trusted.get("_caller_profile")
    if isinstance(profile, dict) and str(profile.get("role") or "").strip().lower() == "team":
        email = profile.get("email")
        if isinstance(email, str) and "@" in email.strip():
            return email.strip().lower()
    return None


class TimeSheetTool(BaseTool):
    """Tool for team timesheet management (clock-in, clock-out, status)"""

    def __init__(self) -> None:
        self._team_data = None

    @property
    def name(self) -> str:
        """Name."""
        return "timesheet"

    @property
    def description(self) -> str:
        """Description."""
        return (
            "Manage work timesheet. Use this to clock in, clock out, or check work status. "
            "REQUIRED: User email address. It acts only for the signed-in user, so the "
            "email must be that user's own address. "
            "Actions: clock_in, clock_out, status"
        )

    @property
    def parameters_schema(self) -> dict:
        """Parameters schema."""
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["clock_in", "clock_out", "status"],
                    "description": "Action to perform",
                },
                "email": {
                    "type": "string",
                    "description": "User email address (required)",
                },
            },
            "required": ["action", "email"],
        }

    def _get_user_id_by_email(self, email: str) -> str | None:
        try:
            from backend.core.team_roster import load_team_roster

            for m in load_team_roster():
                if m.get("email", "").lower() == email.lower():
                    return m.get("id")
        except Exception as e:
            logger.debug("[TimeSheetTool] Failed to lookup user by email %s: %s", email, e)
        return None

    async def execute(self, action: str, email: str, **kwargs) -> str:
        try:
            caller = _timesheet_caller(kwargs)
            if caller is None:
                return json.dumps({"error": _TIMESHEET_NO_IDENTITY})
            if not isinstance(email, str) or email.strip().lower() != caller:
                return json.dumps({"error": _TIMESHEET_NOT_YOURS})
            email = caller

            from backend.services.analytics.team_timesheet_service import get_timesheet_service

            service = get_timesheet_service()
            if not service:
                return json.dumps({"error": "Timesheet service unavailable"})

            user_id = self._get_user_id_by_email(email)
            if not user_id:
                return json.dumps({"error": f"User ID not found for email {email}"})

            if action == "clock_in":
                res = await service.clock_in(user_id, email, metadata={"source": "agent"})
                return json.dumps(res)
            if action == "clock_out":
                res = await service.clock_out(user_id, email, metadata={"source": "agent"})
                return json.dumps(res)
            if action == "status":
                res = await service.get_my_status(user_id)
                return json.dumps(res)
            return json.dumps({"error": f"Unknown action {action}"})

        except Exception as e:
            return json.dumps({"error": str(e)})


# W0 safety pre-arm (S1, 2026-07-25): defensive bounds for the LLM-supplied
# `limit`/`days_ahead` kwargs CRMTool.execute() feeds straight into `LIMIT $N`
# SQL. An LLM can be induced (or can simply hallucinate) into requesting an
# unbounded row count — mirrors the identical pattern already hardened in
# team_crm_tools.py's `_clamp_limit`/`_clamp_days` (same constants shape,
# kept as separate module-local functions here since CRMTool predates and is
# broader-scoped than the WA team-assistant tools).
_CRM_DEFAULT_LIMIT = 20
_CRM_MAX_LIMIT = 50
_CRM_DEFAULT_DAYS_AHEAD = 30
_CRM_MAX_DAYS_AHEAD = 365


def _clamp_crm_limit(limit: Any) -> int:
    """Coerce+clamp a caller-supplied `limit` to [1, _CRM_MAX_LIMIT].

    Non-numeric / missing input degrades to the documented default (20)
    rather than raising — an LLM can pass a string, None, or a list instead
    of an int, and CRMTool.execute() must never crash on that.
    """
    try:
        n = int(limit)
    except (TypeError, ValueError):
        return _CRM_DEFAULT_LIMIT
    return max(1, min(n, _CRM_MAX_LIMIT))


def _clamp_crm_days_ahead(days_ahead: Any) -> int:
    """Coerce+clamp a caller-supplied `days_ahead` to [1, _CRM_MAX_DAYS_AHEAD].

    Same non-numeric fallback contract as `_clamp_crm_limit`.
    """
    try:
        n = int(days_ahead)
    except (TypeError, ValueError):
        return _CRM_DEFAULT_DAYS_AHEAD
    return max(1, min(n, _CRM_MAX_DAYS_AHEAD))


_CRM_NO_IDENTITY = "CRM access needs a signed-in team member"


class _CrmScope(NamedTuple):
    """Whose rows one crm_query call may read. ``None`` owners are the whole book."""

    desk: bool  # True: the desk's rule. False: the WhatsApp rule.
    client_owners: list[str] | None
    practice_owners: list[str] | None


def _crm_scope_of(trusted: dict[str, Any]) -> _CrmScope | None:
    """The scope of the caller the executor's trusted arguments name, or None to refuse.

    A desk user (the e-mail and role of the signed-in session) is given what the desk's
    own filters give that same dict. With no desk user, a trusted WhatsApp profile is
    given the scope of the sibling WhatsApp tools. Anything else is refused: ``_user_id``
    alone names nobody's book.
    """
    desk_user = trusted.get("_desk_user")
    if desk_user is not None:
        if not isinstance(desk_user, dict):
            return None
        email = desk_user.get("email")
        role = desk_user.get("role")
        if not isinstance(email, str) or "@" not in email.strip():
            return None
        # Lazy: the desk's dependencies import the application's auth layer.
        from backend.app.deps.crm_access import get_crm_user_filter, get_practices_user_filter

        user = {"email": email.strip(), "role": role if isinstance(role, str) else None}
        return _CrmScope(True, get_crm_user_filter(user), get_practices_user_filter(user))

    profile = trusted.get("_caller_profile")
    if isinstance(profile, dict):
        from backend.services.rag.agentic.team_crm_tools import (
            _scope_peers,
            resolve_team_crm_scope,
        )

        scope = resolve_team_crm_scope(profile)
        if scope is None:
            return None
        if scope.is_admin:
            return _CrmScope(False, None, None)
        if not scope.email:
            return None
        peers = sorted(_scope_peers(scope))
        return _CrmScope(False, peers, peers)
    return None


def _crm_client_filter(scope: _CrmScope, params: list[Any], alias: str = "") -> str:
    """SQL that keeps a client row inside ``scope``; its owners are appended to ``params``."""
    col = f"{alias}." if alias else ""
    sql = f"{col}deleted_at IS NULL"
    if scope.client_owners is not None:
        params.append(scope.client_owners)
        owners = f"${len(params)}::text[]"
        if scope.desk:
            sql += f" AND ({col}assigned_to = ANY({owners}) OR {col}tax_consultant = ANY({owners}))"
        else:
            sql += f" AND LOWER({col}assigned_to) = ANY({owners})"
    return sql


def _crm_practice_filter(scope: _CrmScope, params: list[Any]) -> tuple[str, str]:
    """``(join, where)`` that keep a practice row ``p`` inside ``scope``.

    The desk counts practices by their own assignee and does not look at the client, as
    its practice routes do. The WhatsApp path holds a practice through its client's
    assignee, as the sibling WhatsApp tools do.
    """
    if scope.desk:
        if scope.practice_owners is None:
            return "", "TRUE"
        params.append(scope.practice_owners)
        return "", f"p.assigned_to = ANY(${len(params)}::text[])"
    return " JOIN clients c ON c.id = p.client_id", _crm_client_filter(scope, params, "c")


class CRMTool(BaseTool):
    """Tool for querying the CRM database — client counts, search, practice status."""

    def __init__(self, db_pool=None) -> None:
        self.db_pool = db_pool

    @property
    def name(self) -> str:
        return "crm_query"

    @property
    def description(self) -> str:
        return (
            "REQUIRED for ANY question about clients, practices, or business data. "
            "Queries the LIVE CRM database (PostgreSQL) and returns real numbers.\n\n"
            "ALWAYS use this tool FIRST when the user asks:\n"
            "- 'How many clients?' → use query_type='client_stats'\n"
            "- 'Find client X' → use query_type='search_clients'\n"
            "- 'Expiring passports/visas/KITAS/documents' (within days_ahead days) → use query_type='expiring_documents'\n"
            "- 'Breakdown by service' → use query_type='practice_stats'\n"
            "- 'Recent/new clients' → use query_type='recent_clients'\n\n"
            "This is the ONLY tool that can give real client counts and practice data. "
            "Do NOT answer client questions without calling this tool first."
        )

    @property
    def parameters_schema(self) -> dict:
        return {
            "type": "object",
            "properties": {
                "query_type": {
                    "type": "string",
                    "enum": [
                        "client_stats",
                        "search_clients",
                        "expiring_documents",
                        "practice_stats",
                        "recent_clients",
                    ],
                    "description": "Type of CRM query to run.",
                },
                "search_term": {
                    "type": "string",
                    "description": "Search term for client name, email, or passport (used with search_clients).",
                },
                "days_ahead": {
                    "type": "integer",
                    "description": "Number of days ahead to check for expirations (default 30).",
                },
                "limit": {
                    "type": "integer",
                    "description": "Max results to return (default 20).",
                },
            },
            "required": ["query_type"],
        }

    async def execute(
        self,
        query_type: str = "client_stats",
        search_term: str = "",
        days_ahead: int = 30,
        limit: int = 20,
        **kwargs,
    ) -> str:
        if not self.db_pool:
            return json.dumps({"error": "CRM database not available"})

        # Whose book this call reads, decided before the pool is touched: a call that
        # names nobody reads nothing.
        scope = _crm_scope_of(kwargs)
        if scope is None:
            return json.dumps({"error": _CRM_NO_IDENTITY})

        # W0 S1: clamp BEFORE any branch below builds a query — every
        # branch that feeds `limit` into `LIMIT $N` (search_clients,
        # expiring_documents, practice_stats, recent_clients) shares this
        # single clamped value, so a fix here covers the whole class in one
        # place instead of one call site at a time.
        limit = _clamp_crm_limit(limit)
        days_ahead = _clamp_crm_days_ahead(days_ahead)

        # Every statement below is built from fixed fragments; values travel as parameters.
        try:
            async with self.db_pool.acquire() as conn:
                params: list[Any]
                if query_type == "client_stats":
                    params = []
                    row = await conn.fetchrow(
                        f"""
                        SELECT
                            COUNT(*) FILTER (WHERE status = 'active') AS active_clients,
                            COUNT(*) FILTER (WHERE status = 'lead') AS leads,
                            COUNT(*) FILTER (WHERE status = 'inactive') AS inactive,
                            COUNT(*) AS total
                        FROM clients
                        WHERE {_crm_client_filter(scope, params)}
                    """,
                        *params,
                    )
                    params = []
                    join, inside = _crm_practice_filter(scope, params)
                    practice_row = await conn.fetchrow(
                        f"""
                        SELECT
                            COUNT(*) FILTER (WHERE p.status = 'on_process') AS on_process,
                            COUNT(*) FILTER (WHERE p.status = 'completed') AS completed,
                            COUNT(*) FILTER (WHERE p.status = 'sending_invoice') AS sending_invoice,
                            COUNT(*) FILTER (WHERE p.status = 'waiting_documents') AS waiting_documents,
                            COUNT(*) FILTER (WHERE p.status = 'inquiry') AS inquiry,
                            COUNT(*) FILTER (WHERE p.status = 'cancelled') AS cancelled,
                            COUNT(*) AS total
                        FROM practices p{join}
                        WHERE {inside}
                    """,
                        *params,
                    )
                    return json.dumps(
                        {
                            "clients": dict(row) if row else {},
                            "practices": dict(practice_row) if practice_row else {},
                        },
                        default=str,
                    )

                elif query_type == "search_clients":
                    if not search_term:
                        return json.dumps({"error": "search_term required"})
                    params = []
                    inside = _crm_client_filter(scope, params)
                    # The term is matched as typed: `%`, `_` and `\` are not wildcards.
                    params += [f"%{escape_like(search_term)}%", limit]
                    term = f"${len(params) - 1}"
                    rows = await conn.fetch(
                        f"""
                        SELECT id, full_name, email, nationality, status, phone
                        FROM clients
                        WHERE {inside}
                          AND (full_name ILIKE {term} OR email ILIKE {term}
                               OR passport_number ILIKE {term})
                        ORDER BY updated_at DESC
                        LIMIT ${len(params)}
                    """,
                        *params,
                    )
                    return json.dumps([dict(r) for r in rows], default=str)

                elif query_type == "expiring_documents":
                    # The expiry dates of record, as the desk's expiry alerts read them:
                    # the passports of clients and family members, the visas of family
                    # members and the documents' own expiry dates. A row counts when it
                    # expires today, the day in Bali, or within days_ahead days, soonest
                    # first. The view counts its days in UTC, so they are counted here.
                    params = [days_ahead, today_wita()]
                    if scope.desk:
                        # The desk's expiry alerts hold a row by its client's assignee,
                        # under the practices list rule; a deleted client is left out.
                        inside = "c.deleted_at IS NULL"
                        if scope.practice_owners is not None:
                            params.append(scope.practice_owners)
                            inside += f" AND v.assigned_to = ANY(${len(params)}::text[])"
                    else:
                        inside = _crm_client_filter(scope, params, "c")
                    params.append(limit)
                    rows = await conn.fetch(
                        f"""
                        SELECT v.client_id, v.client_name, v.entity_type, v.entity_name,
                               v.document_type, v.expiry_date,
                               v.expiry_date - $2::date AS days_until_expiry
                        FROM client_expiry_alerts_view v
                        JOIN clients c ON c.id = v.client_id
                        WHERE v.expiry_date >= $2::date
                          AND v.expiry_date <= $2::date + make_interval(days => $1::int)
                          AND {inside}
                        ORDER BY v.expiry_date, v.client_id, v.entity_type, v.entity_id,
                                 v.document_type
                        LIMIT ${len(params)}
                    """,
                        *params,
                    )
                    return json.dumps([dict(r) for r in rows], default=str)

                elif query_type == "practice_stats":
                    params = []
                    join, inside = _crm_practice_filter(scope, params)
                    params.append(limit)
                    rows = await conn.fetch(
                        f"""
                        SELECT
                            COALESCE(pt.name, 'Unknown') AS service_type,
                            COUNT(*) AS count,
                            COUNT(*) FILTER (WHERE p.status = 'on_process') AS on_process,
                            COUNT(*) FILTER (WHERE p.status = 'completed') AS completed
                        FROM practices p
                        LEFT JOIN practice_types pt ON pt.id = p.practice_type_id{join}
                        WHERE {inside}
                        GROUP BY pt.name
                        ORDER BY count DESC
                        LIMIT ${len(params)}
                    """,
                        *params,
                    )
                    return json.dumps([dict(r) for r in rows], default=str)

                elif query_type == "recent_clients":
                    params = []
                    inside = _crm_client_filter(scope, params)
                    params.append(limit)
                    rows = await conn.fetch(
                        f"""
                        SELECT id, full_name, email, nationality, status, created_at
                        FROM clients
                        WHERE {inside} AND status = 'active'
                        ORDER BY created_at DESC
                        LIMIT ${len(params)}
                    """,
                        *params,
                    )
                    return json.dumps([dict(r) for r in rows], default=str)

                else:
                    return json.dumps({"error": f"Unknown query_type: {query_type}"})

        except Exception as e:
            logger.error("[CRMTool] Query failed: %s", e)
            return json.dumps({"error": f"CRM query failed: {e!s}"})


def create_default_tools(search_service: Any = None) -> list[BaseTool]:
    """
    Create default tool set for AgenticRAGOrchestrator.

    This is used as a fallback when creating a minimal orchestrator
    for channel routing when the main orchestrator is not initialized.

    Args:
        search_service: Optional SearchService instance for VectorSearchTool

    Returns:
        List of BaseTool instances with essential tools
    """
    tools = []

    # 1. VectorSearchTool (if search_service available)
    if search_service:
        tools.append(VectorSearchTool(retriever=search_service))

    # 2. PricingTool (essential for pricing queries)
    pricing_service = get_pricing_service()
    tools.append(PricingTool(pricing_service=pricing_service))

    # 3. CalculatorTool (always available)
    tools.append(CalculatorTool())

    # 4. TeamKnowledgeTool (always available)
    tools.append(TeamKnowledgeTool())

    logger.info(f"Created {len(tools)} default tools for orchestrator")
    return tools
