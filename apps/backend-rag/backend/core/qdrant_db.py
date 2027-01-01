"""
ZANTARA RAG - Vector Database (Qdrant)
Async Qdrant client wrapper for embeddings storage and retrieval
# Cache bust: 2026-01-01 15:20 UTC

Uses httpx for async HTTP requests with connection pooling.
All operations are async to avoid blocking the event loop.
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from enum import Enum
from types import TracebackType
from typing import TYPE_CHECKING, Any, TypeVar

import httpx

from backend.core.old_article_copy import COPY_FIELD, COPY_VALUE, NEWS_COLLECTION
from backend.core.refused_examples import EXAMPLES_COLLECTION

if TYPE_CHECKING:
    from backend.app.core.config import Settings

try:
    from backend.app.core.config import settings
except ImportError:
    settings: "Settings | None" = None  # type: ignore[no-redef]  # standalone-execution fallback; backend.app.core.config always resolves in the real deploy path

try:
    from backend.core.collection_registry import canonicalize_collection_name
except ImportError:

    def canonicalize_collection_name(collection_name: str) -> str:
        return collection_name


try:
    from backend.core.exceptions import (
        QdrantConnectionError,
        QdrantServerError,
        QdrantTimeoutError,
    )
except ImportError:
    # Fallback for standalone execution
    class QdrantServerError(Exception):  # type: ignore[no-redef]  # standalone-execution fallback; backend.core.exceptions always resolves in the real deploy path
        def __init__(
            self, message: str, status_code: int, response_text: str | None = None
        ) -> None:
            super().__init__(message)
            self.status_code = status_code
            self.response_text = response_text

    class QdrantConnectionError(Exception):  # type: ignore[no-redef]  # standalone-execution fallback; see above
        pass

    class QdrantTimeoutError(Exception):  # type: ignore[no-redef]  # standalone-execution fallback; see above
        pass


try:
    from backend.app.utils.tracing import set_span_attribute, set_span_status, trace_span
except ImportError:
    # Fallback if tracing not available
    from contextlib import contextmanager

    @contextmanager
    def trace_span(
        span_name: str, attributes: dict[str, Any] | None = None, *, safe_diagnostics: bool = False
    ) -> Any:
        yield

    def set_span_attribute(key: str, value: Any) -> None:
        pass

    def set_span_status(status: str, description: str | None = None) -> None:
        pass


logger = logging.getLogger(__name__)

_RetryResultT = TypeVar("_RetryResultT")

# Constants
DEFAULT_OPENAI_DIMENSIONS = 1536
DEFAULT_SENTENCE_TRANSFORMERS_DIMENSIONS = 384
MAX_RETRIES = 3
# Backoff: 0.2s → 0.4s → 0.8s = 1.4s max wait (fits within 3s total timeout budget)
# NB-1 correction: original 1s-2s-4s=7s minimum would exceed 3s request timeout
RETRY_BASE_DELAY = 0.2  # seconds


def _valid_optional_str(value: Any) -> str | None:
    """Return string settings only; tests may inject MagicMock placeholders."""
    return value if isinstance(value, str) and value else None


def _valid_timeout(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


class QdrantErrorType(Enum):
    """Qdrant error types."""

    RETRYABLE = "retryable"  # Can retry
    NON_RETRYABLE = "non_retryable"  # Don't retry
    CLIENT_ERROR = "client_error"  # Bad request
    SERVER_ERROR = "server_error"  # Server issue
    TIMEOUT = "timeout"  # Timeout
    CONNECTION = "connection"  # Connection issue


class QdrantErrorClassifier:
    """Classify Qdrant errors."""

    RETRYABLE_STATUS_CODES = {500, 502, 503, 504}  # Server errors
    NON_RETRYABLE_STATUS_CODES = {400, 401, 403, 404, 422}  # Client errors

    def classify(self, error: Exception) -> tuple[QdrantErrorType, bool]:
        """Classify error and return (error_type, retryable)."""
        if isinstance(error, httpx.TimeoutException):
            return QdrantErrorType.TIMEOUT, True

        if isinstance(error, httpx.ConnectError):
            return QdrantErrorType.CONNECTION, True

        if isinstance(error, httpx.HTTPStatusError):
            status_code = error.response.status_code

            if status_code in self.RETRYABLE_STATUS_CODES:
                return QdrantErrorType.SERVER_ERROR, True
            if status_code in self.NON_RETRYABLE_STATUS_CODES:
                return QdrantErrorType.CLIENT_ERROR, False
            # Unknown status code - be conservative
            return QdrantErrorType.SERVER_ERROR, False

        # Unknown error - don't retry by default
        return QdrantErrorType.NON_RETRYABLE, False


# Connection pool limits
MAX_KEEPALIVE_CONNECTIONS = 10
MAX_CONNECTIONS = 20
CONNECT_TIMEOUT = 10.0  # seconds

# Metrics tracking
_qdrant_metrics = {
    "search_calls": 0,
    "search_total_time": 0.0,
    "upsert_calls": 0,
    "upsert_total_time": 0.0,
    "upsert_documents_total": 0,
    "retry_count": 0,
    "errors": 0,
    "refused_searches": 0,  # of the old examples, which no search reads
}

# The stores, by URL and collection, where this process has made sure of the index for the article copy.
_copy_field_indexed: set[tuple[str, str]] = set()


def get_qdrant_metrics() -> dict[str, Any]:
    """
    Get Qdrant operation metrics for monitoring.

    Returns:
        Dictionary with operation metrics including averages
    """
    metrics = _qdrant_metrics.copy()
    if metrics["search_calls"] > 0:
        metrics["search_avg_time_ms"] = (
            metrics["search_total_time"] / metrics["search_calls"]
        ) * 1000
    else:
        metrics["search_avg_time_ms"] = 0.0

    if metrics["upsert_calls"] > 0:
        metrics["upsert_avg_time_ms"] = (
            metrics["upsert_total_time"] / metrics["upsert_calls"]
        ) * 1000
        metrics["upsert_avg_docs_per_call"] = (
            metrics["upsert_documents_total"] / metrics["upsert_calls"]
        )
    else:
        metrics["upsert_avg_time_ms"] = 0.0
        metrics["upsert_avg_docs_per_call"] = 0.0

    return metrics


def _build_point_payload(
    *,
    text: str,
    metadata: dict[str, Any],
    flatten_payload: bool,
) -> dict[str, Any]:
    """Build a Qdrant payload, optionally keeping metadata at top level."""
    if not flatten_payload:
        return {"text": text, "metadata": metadata}

    flat_metadata = {key: value for key, value in metadata.items() if key != "metadata"}
    return {**flat_metadata, "text": text}


def _extract_point_metadata(payload: dict[str, Any]) -> dict[str, Any]:
    """Extract metadata from nested legacy payloads or flat legal payloads."""
    nested_metadata = payload.get("metadata")
    if isinstance(nested_metadata, dict):
        return nested_metadata
    return {key: value for key, value in payload.items() if key not in {"text", "metadata"}}


async def _retry_with_backoff(
    func: Callable[[], Awaitable[_RetryResultT]],
    max_retries: int = MAX_RETRIES,
    base_delay: float = RETRY_BASE_DELAY,
) -> _RetryResultT:
    """
    Retry function with exponential backoff.

    Args:
        func: Async function to retry
        max_retries: Maximum number of retries
        base_delay: Base delay in seconds for exponential backoff

    Returns:
        Function result

    Raises:
        Exception: If all retries fail
    """
    last_exception: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            return await func()
        except Exception as e:
            last_exception = e
            if attempt < max_retries:
                delay = base_delay * (2**attempt)
                _qdrant_metrics["retry_count"] += 1
                logger.warning(
                    f"Qdrant retry {attempt + 1}/{max_retries} after {delay:.1f}s: {str(e)[:100]}",
                )
                await asyncio.sleep(delay)
            else:
                # NOTE: do NOT increment _qdrant_metrics["errors"] here.
                # The outer except block in search() already increments it after
                # _retry_with_backoff raises. Incrementing here too causes double-counting.
                raise last_exception from e
    # Unreachable in practice: range(max_retries + 1) always iterates at least once
    # (max_retries defaults to a non-negative constant), so the loop above always
    # either returns or raises. Satisfies mypy's exhaustiveness check.
    raise RuntimeError(
        "_retry_with_backoff exhausted retries without capturing an exception"
    ) from last_exception


class QdrantScrollBoundExceeded(RuntimeError):
    """A strict scroll matched more points than its `max_points` bound allows."""


class QdrantClient:
    """
    Async Qdrant vector database client with connection pooling.

    Uses httpx.AsyncClient with connection pooling for efficient async operations.
    All methods are async to avoid blocking the event loop.

    Usage:
        async with QdrantClient(url=settings.qdrant_default_url) as client:
            results = await client.search(embedding, limit=10)

    Or without context manager:
        client = QdrantClient(url=settings.qdrant_default_url)
        results = await client.search(embedding, limit=10)
        await client.close()  # Clean up connections
    """

    def __init__(
        self,
        qdrant_url: str | None = None,
        collection_name: str | None = None,
        api_key: str | None = None,
        timeout: float | None = None,
    ) -> None:
        """
        Initialize Qdrant client.

        Args:
            qdrant_url: Qdrant server URL (default from env/settings)
            collection_name: Name of collection to use
            api_key: Qdrant API key for authentication (default from settings)
            timeout: Request timeout in seconds (default from settings or 30)
        """
        # Get Qdrant URL from settings
        self.qdrant_url = qdrant_url or (
            settings.qdrant_url if settings else settings.qdrant_default_url
        )
        self.collection_name = collection_name or "knowledge_base"

        # Get API key from settings or parameter
        settings_api_key = getattr(settings, "qdrant_api_key", None) if settings else None
        self.api_key = _valid_optional_str(api_key) or _valid_optional_str(settings_api_key)

        # Get timeout from settings or parameter (default 30s)
        settings_timeout = getattr(settings, "qdrant_timeout", None) if settings else None
        self.timeout = _valid_timeout(timeout) or _valid_timeout(settings_timeout) or 30.0

        # Remove trailing slash
        self.qdrant_url = self.qdrant_url.rstrip("/")

        # Initialize error classifier
        self._error_classifier = QdrantErrorClassifier()

        # Initialize HTTP client (lazy initialization with connection pooling)
        self._http_client: httpx.AsyncClient | None = None

        logger.info(
            f"Qdrant client initialized: collection='{self.collection_name}', "
            f"url='{self.qdrant_url}', api_key_configured={bool(self.api_key)}, "
            f"timeout={self.timeout}s",
        )

    async def _get_client(self) -> httpx.AsyncClient:
        """
        Get or create async HTTP client with connection pooling.

        Returns:
            httpx.AsyncClient instance with connection pool configured
        """
        if self._http_client is None or self._http_client.is_closed:
            # Create async client with connection pooling
            self._http_client = httpx.AsyncClient(
                base_url=self.qdrant_url,
                headers=self._get_headers(),
                timeout=httpx.Timeout(
                    self.timeout,
                    connect=CONNECT_TIMEOUT,
                ),
                limits=httpx.Limits(
                    max_keepalive_connections=MAX_KEEPALIVE_CONNECTIONS,
                    max_connections=MAX_CONNECTIONS,
                ),
                http2=True,  # HTTP/2 support for better performance
            )
            logger.debug(f"✅ Created Qdrant HTTP client with connection pool: {self.qdrant_url}")
        return self._http_client

    async def close(self) -> None:
        """
        Close HTTP client and connection pool.

        Should be called when done with the client to free resources.
        """
        if self._http_client:
            await self._http_client.aclose()
            self._http_client = None
            logger.debug("✅ Closed Qdrant HTTP client")

    async def __aenter__(self) -> "QdrantClient":
        """
        Async context manager entry.

        Returns:
            Self for use in async with statement
        """
        await self._get_client()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        """
        Async context manager exit.

        Automatically closes HTTP client when exiting context.
        """
        await self.close()

    def _get_headers(self) -> dict[str, str]:
        """
        Get headers for API requests including API key if configured.

        Returns:
            Dictionary with headers including API key if available
        """
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["api-key"] = self.api_key
        return headers

    def _convert_filter_to_qdrant_format(
        self,
        filter_dict: dict[str, Any] | None,
        *,
        include_flat_payload: bool = False,
    ) -> dict[str, Any] | None:
        """
        Convert simplified filter format to Qdrant filter format.

        Supports:
        - {"tier": {"$in": ["S", "A"]}} -> must match any of these values
        - {"status_vigensi": {"$ne": "dicabut"}} -> must_not match this value
        - {"status_vigensi": "berlaku"} -> must match this value

        Args:
            filter_dict: Simplified filter dictionary

        Returns:
            Qdrant filter format or None if filter is empty/invalid
        """
        if not filter_dict:
            return None

        must_conditions: list[dict[str, Any]] = []
        must_not_conditions: list[dict[str, Any]] = []

        def _match_condition(key: str, match: dict[str, Any]) -> dict[str, Any]:
            nested = {"key": f"metadata.{key}", "match": match}
            if not include_flat_payload:
                return nested
            return {
                "should": [
                    nested,
                    {"key": key, "match": match},
                ]
            }

        def _must_not_conditions(key: str, match: dict[str, Any]) -> list[dict[str, Any]]:
            conditions = [{"key": f"metadata.{key}", "match": match}]
            if include_flat_payload:
                conditions.append({"key": key, "match": match})
            return conditions

        for key, value in filter_dict.items():
            if isinstance(value, dict):
                # Handle operators like $in, $ne, etc.
                if "$in" in value:
                    # Match any of the values
                    match_values = value["$in"]
                    if match_values:
                        must_conditions.append(
                            _match_condition(key, {"any": match_values}),
                        )
                elif "$ne" in value:
                    # Must NOT match this value
                    must_not_conditions.extend(
                        _must_not_conditions(key, {"value": value["$ne"]}),
                    )
                elif "$nin" in value:
                    # Must NOT match any of these values
                    for excluded_value in value["$nin"]:
                        must_not_conditions.extend(
                            _must_not_conditions(key, {"value": excluded_value}),
                        )
            else:
                # Direct value match
                must_conditions.append(_match_condition(key, {"value": value}))

        result = {}
        if must_conditions:
            result["must"] = must_conditions
        if must_not_conditions:
            result["must_not"] = must_not_conditions

        return result if result else None

    # Collections whose payload puts metadata fields at the TOP LEVEL (flat),
    # not nested under a "metadata" key — filters against these must also try
    # the bare key (see _convert_filter_to_qdrant_format's include_flat_payload).
    _FLAT_PAYLOAD_COLLECTIONS: frozenset[str] = frozenset(
        {
            "legal_unified",
            # The legal ingestion pipeline also writes tax regulations through
            # HierarchicalIndexer with flatten_payload=True.
            "tax_genius",
            # SPEC v2 D3 (F1b): curated_qa is written via upsert_documents(...,
            # flatten_payload=True) — domain/source_ref/etc. sit at top level.
            "curated_qa",
        },
    )

    def _include_flat_payload_filters(self) -> bool:
        """Return True for collections that may contain top-level metadata fields."""
        return canonicalize_collection_name(self.collection_name) in self._FLAT_PAYLOAD_COLLECTIONS

    def _holds_old_examples(self) -> bool:
        """True for the collection that no search reads; the call is counted."""
        if canonicalize_collection_name(self.collection_name) != EXAMPLES_COLLECTION:
            return False
        _qdrant_metrics["refused_searches"] += 1
        return True

    async def _without_article_copy(self, filter: dict[str, Any] | None) -> dict[str, Any] | None:
        """The filter of a search; in the news collection it also leaves out the old copy of our articles."""
        if self.collection_name != NEWS_COLLECTION:
            return filter
        store = (self.qdrant_url, self.collection_name)
        if store not in _copy_field_indexed:
            # The store refuses a filter on a field without an index. If the index cannot be made, the search
            # is refused and finds nothing: old prices never come back in its place.
            try:
                await self.ensure_keyword_payload_index(f"metadata.{COPY_FIELD}")
                _copy_field_indexed.add(store)
            except httpx.HTTPError as e:
                logger.error("No index for the article copy in %s: %s", self.collection_name, e)
        return {**(filter or {}), COPY_FIELD: {"$ne": COPY_VALUE}}

    @staticmethod
    def _no_passages() -> dict[str, Any]:
        """The result of a search that found nothing."""
        lists = ("ids", "documents", "metadatas", "distances", "scores")
        return {**{key: [] for key in lists}, "total_found": 0}

    async def search(
        self,
        query_embedding: list[float],
        filter: dict[str, Any] | None = None,
        limit: int = 5,
        vector_name: str | None = None,
        *,
        raise_on_error: bool = False,
    ) -> dict[str, Any]:
        """
        Search for similar documents.

        Args:
            query_embedding: Query embedding vector
            filter: Metadata filter (simplified format, converted to Qdrant format)
            limit: Maximum number of results
            vector_name: Named vector to use (e.g., "dense" for hybrid collections)
            raise_on_error: When True, a request the store refuses (4xx) and a search
                that still fails after its retries raise instead of returning an
                empty result, so the caller can tell "no hit" from "no answer".

        Returns:
            Dictionary with search results (compatible with Qdrant format)
        """
        # Validate input
        if not query_embedding:
            raise ValueError("query_embedding cannot be empty")
        if not isinstance(query_embedding[0], (int, float)):
            raise TypeError("query_embedding must be list of numbers")

        if self._holds_old_examples():
            return self._no_passages()
        filter = await self._without_article_copy(filter)

        # A refusal the store answered (4xx) is not retried; with raise_on_error it is
        # kept here and raised once the retry helper returns.
        refused: list[Exception] = []

        async def _do_search() -> dict[str, Any]:
            client = await self._get_client()
            url = f"/collections/{self.collection_name}/points/search"

            # Use named vector if specified, otherwise use default format
            if vector_name:
                payload = {
                    "vector": {"name": vector_name, "vector": query_embedding},
                    "limit": limit,
                    "with_payload": True,
                }
            else:
                payload = {"vector": query_embedding, "limit": limit, "with_payload": True}

            # Add filter if provided (Qdrant filter format)
            if filter:
                qdrant_filter = self._convert_filter_to_qdrant_format(
                    filter,
                    include_flat_payload=self._include_flat_payload_filters(),
                )
                if qdrant_filter:
                    payload["filter"] = qdrant_filter

            try:
                response = await client.post(url, json=payload)
                response.raise_for_status()

                data = response.json()
                results = data.get("result", [])

                # Transform Qdrant results to Qdrant-compatible format
                formatted_results = {
                    "ids": [str(r["id"]) for r in results],
                    "documents": [r["payload"].get("text", "") for r in results],
                    "metadatas": [_extract_point_metadata(r["payload"]) for r in results],
                    "distances": [
                        1.0 - r["score"] for r in results
                    ],  # Convert similarity to distance
                    "scores": [r["score"] for r in results],  # Raw similarity scores
                    "total_found": len(results),
                }

                logger.debug(
                    f"Qdrant search: collection={self.collection_name}, found {len(results)} results",
                )
                return formatted_results

            except httpx.TimeoutException as e:
                error_type, retryable = self._error_classifier.classify(e)
                logger.error(
                    "Qdrant search timeout",
                    extra={
                        "error_type": error_type.value,
                        "retryable": retryable,
                        "timeout": self.timeout,
                    },
                )
                try:
                    from backend.app.metrics import qdrant_timeout_total

                    qdrant_timeout_total.labels(error_type=error_type.value).inc()
                except ImportError:
                    pass
                raise QdrantTimeoutError(f"Qdrant request timeout after {self.timeout}s")
            except httpx.HTTPStatusError as e:
                error_type, retryable = self._error_classifier.classify(e)
                error_text = e.response.text if hasattr(e.response, "text") else str(e.response)

                logger.error(
                    f"Qdrant HTTP error: {e.response.status_code}",
                    extra={
                        "status_code": e.response.status_code,
                        "error_type": error_type.value,
                        "retryable": retryable,
                        "response_text": error_text[:200] if error_text else None,
                    },
                )

                try:
                    from backend.app.metrics import qdrant_http_error_total

                    qdrant_http_error_total.labels(
                        status_code=e.response.status_code,
                        error_type=error_type.value,
                    ).inc()
                except ImportError:
                    pass

                # Raise exception for retryable server errors to trigger retry
                if error_type == QdrantErrorType.SERVER_ERROR and retryable:
                    raise QdrantServerError(
                        f"Qdrant server error {e.response.status_code}",
                        status_code=e.response.status_code,
                        response_text=error_text,
                    )
                # Auto-retry with named vector if collection uses named vectors
                if (
                    e.response.status_code == 400
                    and "Vector params for" in error_text
                    and not vector_name
                ):
                    logger.info("Collection uses named vectors, retrying with 'dense'")
                    # Retry with named vector
                    payload["vector"] = {"name": "dense", "vector": query_embedding}
                    try:
                        response = await client.post(url, json=payload)
                        response.raise_for_status()
                        data = response.json()
                        results = data.get("result", [])
                        return {
                            "ids": [str(r["id"]) for r in results],
                            "documents": [r["payload"].get("text", "") for r in results],
                            "metadatas": [_extract_point_metadata(r["payload"]) for r in results],
                            "distances": [1.0 - r["score"] for r in results],
                            "scores": [r["score"] for r in results],
                            "total_found": len(results),
                        }
                    except Exception as retry_err:
                        logger.error("Retry with named vector failed: %s", retry_err)
                        if raise_on_error:
                            refused.append(retry_err)
                # For 4xx errors (client errors), return empty results
                logger.error(f"Qdrant search failed: {e.response.status_code} - {error_text}")
                if raise_on_error and not refused:
                    refused.append(e)
                return {
                    "ids": [],
                    "documents": [],
                    "metadatas": [],
                    "distances": [],
                    "scores": [],
                    "total_found": 0,
                }
            except Exception as e:
                logger.error("Qdrant request error: %s", e)
                raise QdrantConnectionError(f"Qdrant connection error: {e}") from e

        start_time = time.time()
        # 🔍 TRACING: Span for Qdrant search
        with trace_span(
            "qdrant.search",
            {
                "collection": self.collection_name,
                "limit": limit,
                "has_filter": bool(filter),
                "vector_name": vector_name or "default",
            },
        ):
            try:
                result = await _retry_with_backoff(_do_search)
                if raise_on_error and refused:
                    raise refused[-1]
                # Track metrics
                elapsed = time.time() - start_time
                _qdrant_metrics["search_calls"] += 1
                _qdrant_metrics["search_total_time"] += elapsed
                set_span_attribute("results_count", result.get("total_found", 0))
                set_span_attribute("latency_ms", int(elapsed * 1000))
                set_span_status("ok")
                logger.debug(f"Qdrant search completed in {elapsed * 1000:.2f}ms")
                return result
            except Exception as e:
                elapsed = time.time() - start_time
                _qdrant_metrics["errors"] += 1
                set_span_status("error", str(e))
                logger.error("Qdrant search error after retries: %s", e, exc_info=True)
                if raise_on_error:
                    raise
                return {
                    "ids": [],
                    "documents": [],
                    "metadatas": [],
                    "distances": [],
                    "total_found": 0,
                }

    async def get_stats(self) -> dict[str, Any]:
        """
        Get statistics about the collection.

        Returns:
            Dictionary with collection statistics
        """
        try:
            client = await self._get_client()
            url = f"/collections/{self.collection_name}"

            try:
                response = await client.get(url)
                response.raise_for_status()

                data = response.json().get("result", {})
                points_count = data.get("points_count", 0)

                return {
                    "collection_name": self.collection_name,
                    "total_documents": points_count,
                    "vector_size": data.get("config", {})
                    .get("params", {})
                    .get("vectors", {})
                    .get("size", DEFAULT_OPENAI_DIMENSIONS),
                    "distance": data.get("config", {})
                    .get("params", {})
                    .get("vectors", {})
                    .get("distance", "Cosine"),
                    "status": data.get("status", "unknown"),
                }
            except httpx.HTTPStatusError as e:
                logger.error(f"Failed to get collection stats: {e.response.status_code}")
                return {
                    "collection_name": self.collection_name,
                    "error": f"HTTP {e.response.status_code}",
                }
            except Exception as e:
                logger.error("Qdrant request error getting stats: %s", e)
                return {"collection_name": self.collection_name, "error": str(e)}

        except Exception as e:
            logger.error("Error getting Qdrant stats: %s", e)
            return {"collection_name": self.collection_name, "error": str(e)}

    async def create_collection(
        self,
        vector_size: int = DEFAULT_OPENAI_DIMENSIONS,
        distance: str = "Cosine",
        on_disk_payload: bool | None = None,
        enable_sparse: bool = False,
    ) -> bool:
        """
        Create a new collection with optional sparse vector support.

        Args:
            vector_size: Size of the dense vectors (default 1536 for OpenAI)
            distance: Distance metric (Cosine, Euclidean, Dot)
            on_disk_payload: Whether to store payload on disk (optional)
            enable_sparse: Enable BM25 sparse vector support for hybrid search

        Returns:
            True if successful
        """
        try:
            client = await self._get_client()
            url = f"/collections/{self.collection_name}"

            # Use named vectors for hybrid search compatibility
            if enable_sparse:
                payload = {
                    "vectors": {"dense": {"size": vector_size, "distance": distance}},
                    "sparse_vectors": {"bm25": {"index": {"on_disk": False}}},
                }
                logger.info("Creating collection with sparse vector support (BM25)")
            else:
                payload = {"vectors": {"size": vector_size, "distance": distance}}

            if on_disk_payload is not None:
                payload["on_disk_payload"] = on_disk_payload

            try:
                response = await client.put(url, json=payload)
                response.raise_for_status()

                logger.info(f"Created collection '{self.collection_name}'")
                return True
            except httpx.HTTPStatusError as e:
                logger.error(
                    f"Failed to create collection: {e.response.status_code} - {e.response.text}",
                )
                return False
            except Exception as e:
                logger.error("Qdrant request error creating collection: %s", e)
                return False

        except Exception as e:
            logger.error("Error creating collection: %s", e)
            return False

    async def upsert_documents(
        self,
        chunks: list[str],
        embeddings: list[list[float]],
        metadatas: list[dict[str, Any]],
        ids: list[str] | None = None,
        batch_size: int = 500,
        flatten_payload: bool = False,
    ) -> dict[str, Any]:
        """
        Insert or update documents in the collection.
        Automatically batches large uploads to avoid timeout/memory issues.

        Args:
            chunks: List of text chunks
            embeddings: List of embedding vectors
            metadatas: List of metadata dictionaries
            ids: Optional list of document IDs (auto-generated if not provided)
            batch_size: Number of documents per batch (default: 500)
            flatten_payload: Put metadata fields at top level instead of nested under "metadata"

        Returns:
            Dictionary with operation results

        Raises:
            ValueError: If input lengths don't match
            Exception: If upsert fails after retries
        """
        start_time = time.time()
        try:
            client = await self._get_client()
            url = f"/collections/{self.collection_name}/points"

            # Generate IDs if not provided
            if not ids:
                import uuid

                ids = [str(uuid.uuid4()) for _ in range(len(chunks))]

            # Validate input lengths
            if not (len(chunks) == len(embeddings) == len(metadatas) == len(ids)):
                raise ValueError("chunks, embeddings, metadatas, and ids must have same length")

            # Batch processing for large uploads
            total = len(chunks)
            total_added = 0
            errors = []

            for i in range(0, total, batch_size):
                batch_chunks = chunks[i : i + batch_size]
                batch_embeddings = embeddings[i : i + batch_size]
                batch_metadatas = metadatas[i : i + batch_size]
                batch_ids = ids[i : i + batch_size]

                # Build points array for this batch
                # Try to detect if collection uses named vectors
                points = []

                for j in range(len(batch_chunks)):
                    # Default: simple vector format
                    point = {
                        "id": batch_ids[j],
                        "vector": batch_embeddings[j],
                        "payload": _build_point_payload(
                            text=batch_chunks[j],
                            metadata=batch_metadatas[j],
                            flatten_payload=flatten_payload,
                        ),
                    }
                    points.append(point)

                # Upsert batch via REST API
                payload = {"points": points}
                try:
                    response = await client.put(url, json=payload, params={"wait": "true"})
                    response.raise_for_status()

                    total_added += len(batch_chunks)
                    logger.info(
                        f"Upserted batch {i // batch_size + 1}: {len(batch_chunks)}/{total} documents "
                        f"to Qdrant collection '{self.collection_name}'",
                    )
                except httpx.HTTPStatusError as e:
                    # Check if error is about named vectors
                    error_text = e.response.text if hasattr(e.response, "text") else ""
                    if (
                        "Not existing vector name" in error_text
                        or "vector name" in error_text.lower()
                    ):
                        # Retry with named vector format
                        logger.info(
                            "Collection uses named vectors, retrying with 'dense' vector name",
                        )
                        points = []
                        for j in range(len(batch_chunks)):
                            point = {
                                "id": batch_ids[j],
                                "vector": {"dense": batch_embeddings[j]},
                                "payload": _build_point_payload(
                                    text=batch_chunks[j],
                                    metadata=batch_metadatas[j],
                                    flatten_payload=flatten_payload,
                                ),
                            }
                            points.append(point)

                        payload = {"points": points}
                        try:
                            response = await client.put(url, json=payload, params={"wait": "true"})
                            response.raise_for_status()
                            total_added += len(batch_chunks)
                            logger.info(
                                f"Upserted batch {i // batch_size + 1}: {len(batch_chunks)}/{total} documents "
                                f"to Qdrant collection '{self.collection_name}' (with named vectors)",
                            )
                        except Exception:
                            error_msg = f"HTTP {e.response.status_code}"
                            if hasattr(e.response, "text"):
                                error_msg += f": {e.response.text}"
                            errors.append(error_msg)
                            logger.error(
                                "Qdrant upsert batch failed even with named vectors: %s",
                                error_msg,
                            )
                    else:
                        error_msg = f"HTTP {e.response.status_code}"
                        if hasattr(e.response, "text"):
                            error_msg += f": {e.response.text}"
                        errors.append(error_msg)
                        logger.error("Qdrant upsert batch failed: %s", error_msg)
                except Exception as e:
                    error_msg = f"Request error: {e}"
                    errors.append(error_msg)
                    logger.error("Qdrant upsert batch request error: %s", error_msg)

            if errors:
                return {
                    "success": False,
                    "error": f"Some batches failed: {errors}",
                    "documents_added": total_added,
                    "collection": self.collection_name,
                }

            logger.info(
                f"Successfully upserted {total_added} documents to Qdrant collection '{self.collection_name}'",
            )
            # Track metrics
            elapsed = time.time() - start_time
            _qdrant_metrics["upsert_calls"] += 1
            _qdrant_metrics["upsert_total_time"] += elapsed
            _qdrant_metrics["upsert_documents_total"] += total_added
            logger.debug(f"Qdrant upsert completed in {elapsed * 1000:.2f}ms ({total_added} docs)")
            return {
                "success": True,
                "documents_added": total_added,
                "collection": self.collection_name,
            }

        except Exception as e:
            logger.error("Error upserting to Qdrant: %s", e, exc_info=True)
            raise

    def collection(self) -> Any:
        """
        Property to provide Qdrant-compatible collection interface.
        Returns self for direct method access.
        """
        return self

    async def get(self, ids: list[str], include: list[str] | None = None) -> dict[str, Any]:
        """
        Retrieve points by IDs (Qdrant-compatible interface).

        Args:
            ids: List of point IDs to retrieve
            include: List of fields to include (e.g., ["embeddings", "payload"])

        Returns:
            Dictionary with Qdrant-compatible format
        """
        try:
            client = await self._get_client()
            url = f"/collections/{self.collection_name}/points"

            # Qdrant retrieve endpoint (POST /collections/{name}/points).
            # BUG FIX (2026-07-19, verified live task #22): with_payload/with_vector
            # are JSON BODY fields on this endpoint, NOT query params — Qdrant's
            # REST API silently ignores them when sent as query params, so any
            # caller passing include=[...] got 200 OK with the flags dropped
            # (empty payload/vectors, scar family #2 "green but not working").
            # Ref: https://api.qdrant.tech/api-reference/points/get-points
            # (PointRequest schema: ids / with_payload / with_vector — singular
            # "with_vector", not "with_vectors").
            payload: dict[str, Any] = {"ids": ids}
            if include:
                # Map Qdrant-compatible include to Qdrant with_payload/with_vector
                with_payload = "payload" in include or "metadatas" in include
                with_vector = "embeddings" in include
                if with_payload:
                    payload["with_payload"] = True
                if with_vector:
                    payload["with_vector"] = True
            else:
                payload["with_payload"] = True
                payload["with_vector"] = True

            try:
                response = await client.post(url, json=payload)
                response.raise_for_status()

                results = response.json().get("result", [])

                # Transform to Qdrant format
                formatted: dict[str, list[Any]] = {
                    "ids": [],
                    "embeddings": [],
                    "documents": [],
                    "metadatas": [],
                }

                for point in results:
                    formatted["ids"].append(str(point["id"]))
                    if "vector" in point:
                        formatted["embeddings"].append(point["vector"])
                    else:
                        formatted["embeddings"].append(None)

                    payload_data = point.get("payload", {})
                    formatted["documents"].append(payload_data.get("text", ""))
                    formatted["metadatas"].append(_extract_point_metadata(payload_data))

                return formatted
            except httpx.HTTPStatusError as e:
                logger.error(f"Qdrant get failed: {e.response.status_code} - {e.response.text}")
                return {"ids": [], "embeddings": [], "documents": [], "metadatas": []}
            except Exception as e:
                logger.error("Qdrant get request error: %s", e)
                return {"ids": [], "embeddings": [], "documents": [], "metadatas": []}

        except Exception as e:
            logger.error("Qdrant get error: %s", e)
            return {"ids": [], "embeddings": [], "documents": [], "metadatas": []}

    async def set_payload(self, ids: list[str], payload: dict[str, Any]) -> dict[str, Any]:
        """Merge payload fields into existing points without replacing provenance."""
        if not ids:
            raise ValueError("ids cannot be empty")
        if not payload:
            raise ValueError("payload cannot be empty")

        client = await self._get_client()
        response = await client.post(
            f"/collections/{self.collection_name}/points/payload",
            json={"points": ids, "payload": payload},
            params={"wait": "true"},
        )
        response.raise_for_status()
        return {
            "success": True,
            "updated": len(ids),
            "collection": self.collection_name,
        }

    async def set_payload_by_filter(
        self,
        *,
        metadata_filter: dict[str, Any],
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        """Atomically merge payload into every point matching a strict filter."""
        if not metadata_filter:
            raise ValueError("metadata_filter cannot be empty")
        if not payload:
            raise ValueError("payload cannot be empty")
        qdrant_filter = self._convert_filter_to_qdrant_format(
            metadata_filter,
            include_flat_payload=self._include_flat_payload_filters(),
        )
        if not qdrant_filter:
            raise ValueError("metadata_filter did not produce a Qdrant filter")

        client = await self._get_client()
        response = await client.post(
            f"/collections/{self.collection_name}/points/payload",
            json={"filter": qdrant_filter, "payload": payload},
            params={"wait": "true"},
        )
        response.raise_for_status()
        return {"success": True, "collection": self.collection_name}

    async def delete_by_filter(
        self,
        *,
        metadata_filter: dict[str, Any],
    ) -> dict[str, Any]:
        """Delete every point matching a strict metadata filter or raise."""
        if not metadata_filter:
            raise ValueError("metadata_filter cannot be empty")
        qdrant_filter = self._convert_filter_to_qdrant_format(
            metadata_filter,
            include_flat_payload=self._include_flat_payload_filters(),
        )
        if not qdrant_filter:
            raise ValueError("metadata_filter did not produce a Qdrant filter")

        client = await self._get_client()
        response = await client.post(
            f"/collections/{self.collection_name}/points/delete",
            json={"filter": qdrant_filter},
            params={"wait": "true"},
        )
        response.raise_for_status()
        return {"success": True, "collection": self.collection_name}

    async def delete(
        self,
        ids: list[str],
    ) -> dict[str, Any]:
        """
        Delete points by IDs (Qdrant-compatible interface).

        Args:
            ids: List of point IDs to delete

        Returns:
            Dictionary with operation results

        Raises:
            Exception: If delete fails
        """
        try:
            client = await self._get_client()
            url = f"/collections/{self.collection_name}/points/delete"

            payload = {"points": ids}
            try:
                response = await client.post(url, json=payload, params={"wait": "true"})
                response.raise_for_status()

                logger.info(
                    f"Deleted {len(ids)} points from Qdrant collection '{self.collection_name}'",
                )
                return {"success": True, "deleted_count": len(ids)}
            except httpx.HTTPStatusError as e:
                logger.error(f"Qdrant delete failed: {e.response.status_code} - {e.response.text}")
                return {"success": False, "error": f"HTTP {e.response.status_code}"}
            except Exception as e:
                logger.error("Qdrant delete request error: %s", e)
                raise QdrantConnectionError(f"Qdrant connection error: {e}") from e
        except Exception as e:
            logger.error("Error deleting from Qdrant: %s", e)
            raise

    async def ensure_keyword_payload_index(self, field_name: str) -> dict[str, Any]:
        """Create the indexed keyword field required by a fail-closed filter."""
        client = await self._get_client()
        response = await client.put(
            f"/collections/{self.collection_name}/index",
            params={"wait": "true"},
            json={"field_name": field_name, "field_schema": "keyword"},
        )
        response.raise_for_status()
        return {"success": True, "field_name": field_name}

    async def scroll(
        self,
        limit: int = 10,
        metadata_filter: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """
        Scroll through points in the collection with optional filtering.

        Args:
            limit: Maximum number of points to return
            metadata_filter: Optional filter dict (e.g., {"agent": "main"})

        Returns:
            List of points with id and payload: [{"id": "...", "payload": {...}}, ...]
        """
        try:
            client = await self._get_client()
            url = f"/collections/{self.collection_name}/points/scroll"

            payload: dict[str, Any] = {
                "limit": limit,
                "with_payload": True,
                "with_vectors": False,
            }

            # Add filter if provided
            if metadata_filter:
                qdrant_filter = self._convert_filter_to_qdrant_format(
                    metadata_filter,
                    include_flat_payload=self._include_flat_payload_filters(),
                )
                if qdrant_filter:
                    payload["filter"] = qdrant_filter

            try:
                response = await client.post(url, json=payload)
                response.raise_for_status()

                data = response.json().get("result", {})
                points = data.get("points", [])

                # Return list of points with id and payload
                return [{"id": str(p["id"]), "payload": p.get("payload", {})} for p in points]

            except httpx.HTTPStatusError as e:
                logger.error(f"Qdrant scroll failed: {e.response.status_code}")
                return []
            except Exception as e:
                logger.error("Qdrant scroll request error: %s", e)
                return []

        except Exception as e:
            logger.error("Error scrolling Qdrant collection: %s", e)
            return []

    async def scroll_strict(
        self,
        *,
        metadata_filter: dict[str, Any],
        page_size: int = 256,
        max_points: int = 10_000,
    ) -> list[dict[str, Any]]:
        """Return all matching points or raise; intended for safety invariants."""
        if not metadata_filter:
            raise ValueError("metadata_filter cannot be empty")
        if page_size <= 0 or max_points <= 0:
            raise ValueError("page_size and max_points must be positive")

        qdrant_filter = self._convert_filter_to_qdrant_format(
            metadata_filter,
            include_flat_payload=self._include_flat_payload_filters(),
        )
        if not qdrant_filter:
            raise ValueError("metadata_filter did not produce a Qdrant filter")

        client = await self._get_client()
        url = f"/collections/{self.collection_name}/points/scroll"
        points: list[dict[str, Any]] = []
        offset: Any | None = None

        while True:
            remaining = max_points - len(points)
            if remaining <= 0:
                raise QdrantScrollBoundExceeded("Qdrant strict scroll exceeded max_points")
            payload: dict[str, Any] = {
                "limit": min(page_size, remaining),
                "with_payload": True,
                "with_vectors": False,
                "filter": qdrant_filter,
            }
            if offset is not None:
                payload["offset"] = offset

            response = await client.post(url, json=payload)
            response.raise_for_status()
            result = response.json().get("result", {})
            batch = result.get("points", [])
            points.extend(
                {"id": str(point["id"]), "payload": point.get("payload", {})} for point in batch
            )
            offset = result.get("next_page_offset")
            if offset is None:
                return points

    async def peek(
        self,
        limit: int = 10,
    ) -> dict[str, Any]:
        """
        Peek at points in the collection (Qdrant-compatible interface).

        Args:
            limit: Maximum number of points to return

        Returns:
            Dictionary with sample points in Qdrant format
        """
        try:
            client = await self._get_client()
            url = f"/collections/{self.collection_name}/points/scroll"

            payload = {"limit": limit, "with_payload": True, "with_vectors": False}
            try:
                response = await client.post(url, json=payload)
                response.raise_for_status()

                data = response.json().get("result", {})
                points = data.get("points", [])

                # Transform to Qdrant format
                return {
                    "ids": [str(p["id"]) for p in points],
                    "documents": [p.get("payload", {}).get("text", "") for p in points],
                    "metadatas": [_extract_point_metadata(p.get("payload", {})) for p in points],
                }

            except httpx.HTTPStatusError as e:
                logger.error(f"Qdrant peek failed: {e.response.status_code}")
                return {"ids": [], "documents": [], "metadatas": []}
            except Exception as e:
                logger.error("Qdrant peek request error: %s", e)
                return {"ids": [], "documents": [], "metadatas": []}

        except Exception as e:
            logger.error("Error peeking Qdrant collection: %s", e)
            return {"ids": [], "documents": [], "metadatas": []}

    async def hybrid_search(
        self,
        query_embedding: list[float],
        query_sparse: dict[str, Any] | None = None,
        filter: dict[str, Any] | None = None,
        limit: int = 5,
        prefetch_limit: int = 20,
    ) -> dict[str, Any]:
        """
        Hybrid search combining dense and sparse (BM25) vectors with RRF fusion.

        Uses Qdrant's prefetch + fusion API for optimal hybrid search.

        Args:
            query_embedding: Dense query embedding vector (1536 dims)
            query_sparse: Sparse query vector {"indices": [...], "values": [...]}
            filter: Metadata filter (simplified format)
            limit: Maximum number of final results
            prefetch_limit: Number of candidates to prefetch from each vector type

        Returns:
            Dictionary with search results in standard format
        """
        # If no sparse vector provided, fall back to dense-only search
        if not query_sparse or not query_sparse.get("indices"):
            return await self.search(query_embedding, filter=filter, limit=limit)

        if self._holds_old_examples():
            return {**self._no_passages(), "search_type": "hybrid_rrf"}
        filter = await self._without_article_copy(filter)

        async def _do_hybrid_search() -> dict[str, Any]:
            client = await self._get_client()
            url = f"/collections/{self.collection_name}/points/query"

            # Build prefetch queries for both dense and sparse
            prefetch = [
                {
                    "query": query_embedding,
                    "using": "dense",
                    "limit": prefetch_limit,
                },
                {
                    "query": {
                        "indices": query_sparse["indices"],
                        "values": query_sparse["values"],
                    },
                    "using": "bm25",
                    "limit": prefetch_limit,
                },
            ]

            # Main query with RRF fusion
            payload = {
                "prefetch": prefetch,
                "query": {"fusion": "rrf"},  # Reciprocal Rank Fusion
                "limit": limit,
                "with_payload": True,
            }

            # Add filter if provided
            if filter:
                qdrant_filter = self._convert_filter_to_qdrant_format(
                    filter,
                    include_flat_payload=self._include_flat_payload_filters(),
                )
                if qdrant_filter:
                    payload["filter"] = qdrant_filter

            try:
                response = await client.post(url, json=payload)
                response.raise_for_status()

                data = response.json()
                results = data.get("result", {}).get("points", [])

                # Transform results to standard format
                formatted_results = {
                    "ids": [str(r["id"]) for r in results],
                    "documents": [r["payload"].get("text", "") for r in results],
                    "metadatas": [_extract_point_metadata(r["payload"]) for r in results],
                    "distances": [1.0 - r.get("score", 0) for r in results],
                    "scores": [r.get("score", 0) for r in results],
                    "total_found": len(results),
                    "search_type": "hybrid_rrf",
                }

                logger.debug(
                    f"Hybrid search: collection={self.collection_name}, "
                    f"found {len(results)} results (RRF fusion)",
                )
                return formatted_results

            except httpx.HTTPStatusError as e:
                error_text = e.response.text if hasattr(e.response, "text") else str(e.response)
                error_lower = error_text.lower()
                # If hybrid search fails (e.g., collection doesn't have sparse/named vectors),
                # fall back to dense-only search
                # Covers: "sparse" errors, "dense" errors, "Vector params" errors
                if e.response.status_code == 400 and (
                    "sparse" in error_lower
                    or "dense" in error_lower
                    or "vector params" in error_lower
                ):
                    logger.warning(
                        f"Hybrid search not available for {self.collection_name}, "
                        "falling back to dense search",
                    )
                    return await self.search(query_embedding, filter=filter, limit=limit)
                logger.error(
                    f"Qdrant hybrid search failed: {e.response.status_code} - {error_text}",
                )
                return {
                    "ids": [],
                    "documents": [],
                    "metadatas": [],
                    "distances": [],
                    "scores": [],
                    "total_found": 0,
                    "search_type": "hybrid_rrf",
                    "error": error_text,
                }
            except Exception as e:
                logger.error("Qdrant hybrid search request error: %s", e)
                raise QdrantConnectionError(f"Qdrant connection error: {e}") from e

        start_time = time.time()
        # 🔍 TRACING: Span for Qdrant hybrid search
        with trace_span(
            "qdrant.hybrid_search",
            {
                "collection": self.collection_name,
                "limit": limit,
                "prefetch_limit": prefetch_limit,
                "has_filter": bool(filter),
                "search_type": "hybrid_rrf",
            },
        ):
            try:
                result = await _retry_with_backoff(_do_hybrid_search)
                elapsed = time.time() - start_time
                _qdrant_metrics["search_calls"] += 1
                _qdrant_metrics["search_total_time"] += elapsed
                set_span_attribute("results_count", result.get("total_found", 0))
                set_span_attribute("latency_ms", int(elapsed * 1000))
                set_span_status("ok")
                logger.debug(f"Qdrant hybrid search completed in {elapsed * 1000:.2f}ms")
                return result
            except Exception as e:
                elapsed = time.time() - start_time
                _qdrant_metrics["errors"] += 1
                set_span_status("error", str(e))
                logger.error("Qdrant hybrid search error after retries: %s", e, exc_info=True)
                # Fall back to dense search on error
                return await self.search(query_embedding, filter=filter, limit=limit)

    async def upsert_documents_with_sparse(
        self,
        chunks: list[str],
        embeddings: list[list[float]],
        sparse_vectors: list[dict[str, Any]],
        metadatas: list[dict[str, Any]],
        ids: list[str] | None = None,
        batch_size: int = 500,
        flatten_payload: bool = False,
    ) -> dict[str, Any]:
        """
        Insert or update documents with both dense and sparse vectors.

        Args:
            chunks: List of text chunks
            embeddings: List of dense embedding vectors
            sparse_vectors: List of sparse vectors [{"indices": [...], "values": [...]}]
            metadatas: List of metadata dictionaries
            ids: Optional list of document IDs
            batch_size: Number of documents per batch
            flatten_payload: Put metadata fields at top level instead of nested under "metadata"

        Returns:
            Dictionary with operation results
        """
        start_time = time.time()
        try:
            client = await self._get_client()
            url = f"/collections/{self.collection_name}/points"

            # Generate IDs if not provided
            if not ids:
                import uuid

                ids = [str(uuid.uuid4()) for _ in range(len(chunks))]

            # Validate input lengths
            if not (
                len(chunks) == len(embeddings) == len(sparse_vectors) == len(metadatas) == len(ids)
            ):
                raise ValueError(
                    "chunks, embeddings, sparse_vectors, metadatas, and ids must have same length",
                )

            total = len(chunks)
            total_added = 0
            errors = []

            for i in range(0, total, batch_size):
                batch_chunks = chunks[i : i + batch_size]
                batch_embeddings = embeddings[i : i + batch_size]
                batch_sparse = sparse_vectors[i : i + batch_size]
                batch_metadatas = metadatas[i : i + batch_size]
                batch_ids = ids[i : i + batch_size]

                # Build points array with named vectors
                points = []
                for j in range(len(batch_chunks)):
                    point = {
                        "id": batch_ids[j],
                        "vector": {
                            "dense": batch_embeddings[j],
                            "bm25": batch_sparse[j],
                        },
                        "payload": _build_point_payload(
                            text=batch_chunks[j],
                            metadata=batch_metadatas[j],
                            flatten_payload=flatten_payload,
                        ),
                    }
                    points.append(point)

                payload = {"points": points}
                try:
                    response = await client.put(url, json=payload, params={"wait": "true"})
                    response.raise_for_status()

                    total_added += len(batch_chunks)
                    logger.info(
                        f"Upserted batch {i // batch_size + 1}: {len(batch_chunks)}/{total} documents "
                        f"with sparse vectors to '{self.collection_name}'",
                    )
                except httpx.HTTPStatusError as e:
                    error_msg = f"HTTP {e.response.status_code}"
                    if hasattr(e.response, "text"):
                        error_msg += f": {e.response.text}"
                    errors.append(error_msg)
                    logger.error("Qdrant upsert batch failed: %s", error_msg)
                except Exception as e:
                    error_msg = f"Request error: {e}"
                    errors.append(error_msg)
                    logger.error("Qdrant upsert batch request error: %s", error_msg)

            if errors:
                return {
                    "success": False,
                    "error": f"Some batches failed: {errors}",
                    "documents_added": total_added,
                    "collection": self.collection_name,
                }

            logger.info(
                f"Successfully upserted {total_added} documents with sparse vectors to '{self.collection_name}'",
            )
            elapsed = time.time() - start_time
            _qdrant_metrics["upsert_calls"] += 1
            _qdrant_metrics["upsert_total_time"] += elapsed
            _qdrant_metrics["upsert_documents_total"] += total_added
            return {
                "success": True,
                "documents_added": total_added,
                "collection": self.collection_name,
                "has_sparse_vectors": True,
            }

        except Exception as e:
            logger.error("Error upserting with sparse vectors: %s", e, exc_info=True)
            raise
