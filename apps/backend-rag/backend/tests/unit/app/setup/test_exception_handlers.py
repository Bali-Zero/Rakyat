"""
Unit tests for exception handlers
Target: >95% coverage
"""

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import asyncpg
import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient
from starlette.exceptions import HTTPException as StarletteHTTPException

backend_path = Path(__file__).parent.parent.parent.parent.parent / "backend"
if str(backend_path) not in sys.path:
    sys.path.insert(0, str(backend_path))

from backend.app.setup.exception_handlers import (
    general_exception_handler,
    http_exception_handler,
    sanitize_detail,
    starlette_http_exception_handler,
)


@pytest.fixture
def mock_request():
    """Mock FastAPI request"""
    request = MagicMock(spec=Request)
    request.state = MagicMock()
    request.method = "GET"
    request.url.path = "/test"
    return request


class TestSanitizeDetail:
    """Tests for sanitize_detail function"""

    def test_sanitize_string(self):
        """Test sanitizing string detail"""
        result = sanitize_detail("Test error")
        assert result == "Test error"

    def test_sanitize_dict(self):
        """Test sanitizing dict detail"""
        detail = {"error": "test", "code": 123}
        result = sanitize_detail(detail)
        assert result == {"error": "test", "code": 123}

    def test_sanitize_dict_with_list(self):
        """Test sanitizing dict with list"""
        detail = {"errors": ["error1", "error2"]}
        result = sanitize_detail(detail)
        assert result == {"errors": ["error1", "error2"]}

    def test_sanitize_dict_with_non_serializable(self):
        """Test sanitizing dict with non-serializable object"""
        non_serializable = object()
        detail = {"error": non_serializable}
        result = sanitize_detail(detail)
        assert isinstance(result["error"], str)

    def test_sanitize_non_serializable_object(self):
        """Test sanitizing non-serializable object"""
        non_serializable = object()
        result = sanitize_detail(non_serializable)
        assert isinstance(result, str)


class TestHTTPExceptionHandler:
    """Tests for http_exception_handler"""

    @pytest.mark.asyncio
    async def test_http_exception_handler_with_string_detail(self, mock_request):
        """Test handling HTTPException with string detail"""
        exc = HTTPException(status_code=400, detail="Bad request")
        mock_request.state.correlation_id = "test-id"

        response = await http_exception_handler(mock_request, exc)

        assert response.status_code == 400
        assert hasattr(response, "status_code")

    @pytest.mark.asyncio
    async def test_http_exception_handler_with_dict_detail(self, mock_request):
        """Test handling HTTPException with dict detail"""
        exc = HTTPException(status_code=400, detail={"error": "Bad request"})
        mock_request.state.correlation_id = None
        mock_request.state.request_id = "request-id"

        response = await http_exception_handler(mock_request, exc)

        assert response.status_code == 400

    @pytest.mark.asyncio
    async def test_http_exception_handler_without_correlation_id(self, mock_request):
        """Test handling HTTPException without correlation ID"""
        exc = HTTPException(status_code=500, detail="Internal error")
        mock_request.state.correlation_id = None
        mock_request.state.request_id = None

        response = await http_exception_handler(mock_request, exc)

        assert response.status_code == 500

    @pytest.mark.asyncio
    async def test_http_exception_log_redacts_magic_link_token(self, mock_request):
        raw_token = "synthetic-magic-link-token"
        mock_request.url.path = f"/api/auth/verify-magic/{raw_token}"
        mock_request.state.correlation_id = "test-id"
        exc = HTTPException(status_code=400, detail="Bad request")

        with patch("backend.app.setup.exception_handlers.logger") as mock_logger:
            response = await http_exception_handler(mock_request, exc)

        assert response.status_code == 400
        assert "/api/auth/verify-magic/[REDACTED]" in str(mock_logger.warning.call_args)
        assert raw_token not in str(mock_logger.warning.call_args)


class TestStarletteHTTPExceptionHandler:
    """Tests for starlette_http_exception_handler"""

    @pytest.mark.asyncio
    async def test_starlette_http_exception_handler(self, mock_request):
        """Test handling StarletteHTTPException"""
        exc = StarletteHTTPException(status_code=404, detail="Not found")
        mock_request.state.correlation_id = "test-id"

        response = await starlette_http_exception_handler(mock_request, exc)

        assert response.status_code == 404
        assert hasattr(response, "status_code")


class Unprintable(Exception):
    def __str__(self) -> str:
        raise RuntimeError("MARK")


class TestGeneralExceptionHandler:
    """Tests for general_exception_handler"""

    @pytest.mark.parametrize(
        "exc",
        [
            ValueError("synthetic value 0000-MARK"),
            Exception("Key (email)=(MARK@example.test) already exists"),
            Exception("Pool MARK is closed"),
            Exception("MARK" * 100),
            asyncpg.UniqueViolationError("MARK"),
            Unprintable(),
        ],
        ids=["short", "row value", "pool", "long", "database", "no text"],
    )
    def test_the_caller_reads_the_class_and_the_id_never_the_text(self, exc):
        app = FastAPI()
        app.add_exception_handler(Exception, general_exception_handler)

        @app.get("/boom")
        async def boom(request: Request):
            request.state.correlation_id = "test-id"
            raise exc

        response = TestClient(app, raise_server_exceptions=False).get("/boom")

        assert response.status_code == 500
        assert response.headers["X-Correlation-ID"] == "test-id"
        assert response.json() == {
            "detail": "Internal server error",
            "correlation_id": "test-id",
            "error_type": type(exc).__name__,
        }

    @pytest.mark.asyncio
    async def test_without_an_id_the_answer_says_unknown(self, mock_request):
        mock_request.state = SimpleNamespace()
        response = await general_exception_handler(mock_request, ValueError("MARK"))
        assert response.status_code == 500
        assert response.headers["X-Correlation-ID"] == "unknown"
        assert b"MARK" not in response.body
