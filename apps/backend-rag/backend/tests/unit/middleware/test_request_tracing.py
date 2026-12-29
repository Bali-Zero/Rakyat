"""
Unit tests for middleware/request_tracing.py
Target: >95% coverage
"""

import re
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

backend_path = Path(__file__).parent.parent.parent.parent.parent / "backend"
if str(backend_path) not in sys.path:
    sys.path.insert(0, str(backend_path))

from middleware.request_tracing import (
    RequestTracingMiddleware,
    _add_server_timing,
    get_correlation_id,
)


class TestRequestTracingMiddleware:
    """Tests for RequestTracingMiddleware"""

    @pytest.fixture
    def mock_app(self):
        """Create a mock FastAPI app"""
        app = MagicMock()
        return app

    @pytest.fixture
    def middleware(self, mock_app):
        """Create middleware instance"""
        return RequestTracingMiddleware(mock_app, max_traces=10)

    @pytest.mark.asyncio
    async def test_dispatch_success(self, middleware):
        """Test successful request dispatch"""
        mock_request = MagicMock()
        mock_request.headers.get.return_value = None
        mock_request.state = MagicMock()
        mock_request.method = "GET"
        mock_request.url.path = "/test"
        mock_request.query_params = {}

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.headers = {}

        async def call_next(request):
            return mock_response

        result = await middleware.dispatch(mock_request, call_next)

        assert result == mock_response
        assert "X-Correlation-ID" in result.headers
        assert "X-Request-ID" in result.headers

    @pytest.mark.asyncio
    async def test_dispatch_with_existing_correlation_id(self, middleware):
        """Test dispatch with existing correlation ID"""
        mock_request = MagicMock()
        mock_request.headers.get.return_value = "existing-correlation-id"
        mock_request.state = MagicMock()
        mock_request.state.request_id = "existing-request-id"
        mock_request.method = "GET"
        mock_request.url.path = "/test"
        mock_request.query_params = {}

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.headers = {}

        async def call_next(request):
            return mock_response

        result = await middleware.dispatch(mock_request, call_next)

        assert result.headers["X-Correlation-ID"] == "existing-correlation-id"
        assert result.headers["X-Request-ID"] == "existing-request-id"

    @pytest.mark.asyncio
    async def test_dispatch_redacts_magic_link_token_from_trace(self, middleware):
        """Credential-bearing route parameters must not enter stored traces."""
        raw_token = "synthetic-magic-link-token"
        mock_request = MagicMock()
        mock_request.headers.get.return_value = "magic-link-correlation"
        mock_request.state = MagicMock()
        mock_request.method = "GET"
        mock_request.url.path = f"/api/auth/verify-magic/{raw_token}"
        mock_request.query_params = {}

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.headers = {}

        result = await middleware.dispatch(mock_request, AsyncMock(return_value=mock_response))
        trace = RequestTracingMiddleware.get_trace("magic-link-correlation")

        assert result == mock_response
        assert trace is not None
        assert trace["path"] == "/api/auth/verify-magic/[REDACTED]"
        assert raw_token not in str(trace)

    @pytest.mark.asyncio
    async def test_dispatch_with_exception(self, middleware):
        """Test dispatch with exception"""
        mock_request = MagicMock()
        mock_request.headers.get.return_value = None
        mock_request.state = MagicMock()
        mock_request.method = "GET"
        mock_request.url.path = "/test"
        mock_request.query_params = {}

        async def call_next(request):
            raise ValueError("Test error")

        with pytest.raises(ValueError):
            await middleware.dispatch(mock_request, call_next)

        # Trace should be stored with error
        correlation_id = mock_request.state.correlation_id
        trace = RequestTracingMiddleware.get_trace(correlation_id)
        assert trace is not None
        assert trace["error"] is not None
        assert trace["status_code"] == 500

    @pytest.mark.asyncio
    async def test_search_values_never_reach_the_trace(self, middleware):
        mock_request = MagicMock()
        mock_request.headers.get.return_value = None
        mock_request.state = MagicMock()
        mock_request.method = "GET"
        mock_request.url.path = "/api/crm/practices"
        mock_request.query_params = {
            "search": "uji-nonpii-name",
            "Q": "uji-nonpii-q",
            "month": "2026-11",
            "code": "uji-nonpii-grant",
            "state": "uji-nonpii-nonce",
        }
        response = MagicMock(status_code=200, headers={})

        async def call_next(_request):
            return response

        result = await middleware.dispatch(mock_request, call_next)
        trace = RequestTracingMiddleware.get_trace(result.headers["X-Correlation-ID"])
        assert trace["query_params"] == {
            "search": "***",
            "Q": "***",
            "month": "2026-11",
            "code": "***",
            "state": "***",
        }
        assert "uji-nonpii" not in repr(trace)

    @pytest.mark.asyncio
    async def test_private_visa_trace_ignores_caller_ids_and_query_values(self, middleware):
        mock_request = MagicMock()
        mock_request.headers.get.side_effect = lambda name: {
            "X-Request-Id": "passport-raw-request-id",
            "X-Correlation-ID": "family-raw-correlation-id",
        }.get(name)
        mock_request.state = MagicMock()
        mock_request.method = "POST"
        mock_request.url.path = "/api/visa-oracle/evaluate"
        mock_request.query_params = {"request_category": "diaspora"}
        response = MagicMock(status_code=200, headers={})

        async def call_next(_request):
            return response

        result = await middleware.dispatch(mock_request, call_next)

        generated_id = result.headers["X-Request-ID"]
        assert generated_id not in {
            "passport-raw-request-id",
            "family-raw-correlation-id",
        }
        trace = RequestTracingMiddleware.get_trace(generated_id)
        assert trace is not None
        assert trace["query_params"] == {}
        assert "diaspora" not in repr(trace)

    @pytest.mark.asyncio
    async def test_private_visa_trace_drops_exception_message(self, middleware):
        mock_request = MagicMock()
        mock_request.headers.get.return_value = "caller-id"
        mock_request.state = MagicMock()
        mock_request.method = "POST"
        mock_request.url.path = "/api/visa-oracle/evaluate"
        mock_request.query_params = {"request_category": "family"}

        async def raise_sensitive(_request):
            raise ValueError("passport GN family payload")

        with pytest.raises(ValueError, match="passport GN"):
            await middleware.dispatch(mock_request, raise_sensitive)

        trace = RequestTracingMiddleware.get_trace(mock_request.state.request_id)
        assert trace is not None
        assert trace["error"] == {"type": "ValueError"}
        assert "passport" not in repr(trace)

    def test_store_trace(self, middleware):
        """Test storing trace"""
        correlation_id = "test-correlation-id"
        trace = {
            "correlation_id": correlation_id,
            "method": "GET",
            "path": "/test",
        }

        middleware._store_trace(correlation_id, trace)

        stored = RequestTracingMiddleware.get_trace(correlation_id)
        assert stored == trace

    def test_store_trace_max_capacity(self, middleware):
        """Test storing trace when at max capacity"""
        # Fill up to max capacity
        for i in range(10):
            correlation_id = f"test-{i}"
            trace = {"correlation_id": correlation_id}
            middleware._store_trace(correlation_id, trace)

        # Add one more - should remove oldest
        correlation_id = "test-new"
        trace = {"correlation_id": correlation_id}
        middleware._store_trace(correlation_id, trace)

        # Oldest should be removed
        oldest = RequestTracingMiddleware.get_trace("test-0")
        assert oldest is None

        # New one should be present
        new_one = RequestTracingMiddleware.get_trace("test-new")
        assert new_one is not None

    def test_add_step(self, middleware):
        """Test adding step to trace"""
        correlation_id = "test-correlation-id"
        trace = {
            "correlation_id": correlation_id,
            "steps": [],
        }
        middleware._store_trace(correlation_id, trace)

        RequestTracingMiddleware.add_step(correlation_id, "step1", 10.5, extra="data")

        stored = RequestTracingMiddleware.get_trace(correlation_id)
        assert len(stored["steps"]) == 1
        assert stored["steps"][0]["name"] == "step1"
        assert stored["steps"][0]["duration_ms"] == 10.5
        assert stored["steps"][0]["extra"] == "data"

    def test_add_step_no_trace(self, middleware):
        """Test adding step when trace doesn't exist"""
        RequestTracingMiddleware.add_step("non-existent", "step1", 10.5)
        assert RequestTracingMiddleware.get_trace("non-existent") is None

        assert RequestTracingMiddleware.get_trace("non-existent") is None

    def test_get_trace(self, middleware):
        """Test getting trace"""
        correlation_id = "test-correlation-id"
        trace = {"correlation_id": correlation_id}
        middleware._store_trace(correlation_id, trace)

        retrieved = RequestTracingMiddleware.get_trace(correlation_id)
        assert retrieved == trace

    def test_get_trace_not_found(self, middleware):
        """Test getting non-existent trace"""
        retrieved = RequestTracingMiddleware.get_trace("non-existent")
        assert retrieved is None

    def test_get_recent_traces(self, middleware):
        """Test getting recent traces"""
        # Clear existing traces
        RequestTracingMiddleware.clear_traces()

        # Add multiple traces
        for i in range(5):
            correlation_id = f"test-{i}"
            trace = {"correlation_id": correlation_id}
            middleware._store_trace(correlation_id, trace)

        recent = RequestTracingMiddleware.get_recent_traces(limit=3)
        assert len(recent) == 3
        # Should return most recent ones
        assert recent[-1]["correlation_id"] == "test-4"

    def test_clear_traces(self, middleware):
        """Test clearing traces"""
        # Add some traces
        for i in range(5):
            correlation_id = f"test-{i}"
            trace = {"correlation_id": correlation_id}
            middleware._store_trace(correlation_id, trace)

        count = RequestTracingMiddleware.clear_traces()
        assert count == 5

        # All traces should be gone
        retrieved = RequestTracingMiddleware.get_trace("test-0")
        assert retrieved is None

    def test_get_correlation_id_from_state(self):
        """Test getting correlation ID from request state"""
        mock_request = MagicMock()
        mock_request.state.correlation_id = "test-correlation-id"

        result = get_correlation_id(mock_request)
        assert result == "test-correlation-id"

    def test_get_correlation_id_from_request_id(self):
        """Test getting correlation ID from request_id"""
        mock_request = MagicMock()
        mock_request.state.correlation_id = None
        mock_request.state.request_id = "test-request-id"

        result = get_correlation_id(mock_request)
        assert result == "test-request-id"

    def test_get_correlation_id_generate_new(self):
        """Test generating new correlation ID"""
        mock_request = MagicMock()
        mock_request.state.correlation_id = None
        mock_request.state.request_id = None

        result = get_correlation_id(mock_request)
        assert result is not None
        assert isinstance(result, str)
        assert len(result) > 0


SERVER_TIMING_RE = re.compile(r"app;dur=\d+(\.\d)?")


def _server_timing_client() -> TestClient:
    """A real app behind the tracing middleware, so headers go through Starlette."""
    app = FastAPI()
    app.add_middleware(RequestTracingMiddleware)

    @app.get("/ok")
    async def ok():
        return {"ok": True}

    @app.get("/denied")
    async def denied():
        raise HTTPException(status_code=403, detail="nope")

    @app.get("/timed")
    async def timed():
        return JSONResponse({"ok": True}, headers={"Server-Timing": "db;dur=1.5"})

    return TestClient(app)


class TestServerTimingHeader:
    """Every response carries the app's own duration, and nothing else."""

    def test_success_response_has_server_timing(self):
        response = _server_timing_client().get("/ok")

        assert response.status_code == 200
        assert SERVER_TIMING_RE.fullmatch(response.headers["Server-Timing"])
        assert response.json() == {"ok": True}

    def test_4xx_response_has_server_timing(self):
        client = _server_timing_client()

        for path, status in (("/denied", 403), ("/missing", 404)):
            response = client.get(path)
            assert response.status_code == status
            assert SERVER_TIMING_RE.fullmatch(response.headers["Server-Timing"])

    def test_existing_server_timing_metric_is_kept(self):
        response = _server_timing_client().get("/timed")

        first, app_metric = response.headers["Server-Timing"].split(", ")
        assert first == "db;dur=1.5"
        assert SERVER_TIMING_RE.fullmatch(app_metric)

    def test_server_timing_carries_only_the_duration(self):
        response = _server_timing_client().get("/ok?search=uji-nonpii-name")

        value = response.headers["Server-Timing"]
        assert "/ok" not in value
        assert "uji-nonpii" not in value
        assert value.count(";") == 1

    def test_negative_duration_is_clamped_to_zero(self):
        response = MagicMock(headers={})

        _add_server_timing(response, -3.2)

        assert response.headers["Server-Timing"] == "app;dur=0.0"
