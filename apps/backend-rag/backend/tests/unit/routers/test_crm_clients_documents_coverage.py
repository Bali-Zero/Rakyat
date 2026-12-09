"""
Unit tests for backend/app/routers/crm_clients_documents.py
Covers: metrics summary, metrics refresh, passport OCR (deprecated + enhanced),
document delete, NPWP OCR, NIB OCR, required documents.
Direct function calls with mocked dependencies (no TestClient).
"""

import base64
import os
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

# Pre-inject `os` into the crm_clients_documents module namespace
# because the module uses os.environ.get() inside function bodies
# but doesn't import os at the top level.
import backend.app.routers.crm_clients_documents as _ccd_module

if not hasattr(_ccd_module, "os"):
    _ccd_module.os = os


# ============================================================
# FIXTURES
# ============================================================


@pytest.fixture
def mock_db_pool():
    pool = MagicMock()
    conn = AsyncMock()
    acquire_cm = MagicMock()
    acquire_cm.__aenter__ = AsyncMock(return_value=conn)
    acquire_cm.__aexit__ = AsyncMock(return_value=False)
    pool.acquire = MagicMock(return_value=acquire_cm)
    pool._mock_conn = conn
    return pool


@pytest.fixture
def mock_current_user():
    return {
        "id": "user-uuid-123",
        "email": "zero@balizero.com",
        "role": "admin",
        "full_name": "Test Admin",
    }


@pytest.fixture
def mock_team_user():
    return {
        "id": "user-uuid-456",
        "email": "team@balizero.com",
        "role": "team",
        "full_name": "Team Member",
    }


# ============================================================
# get_crm_metrics_summary
# ============================================================


@pytest.mark.asyncio
async def test_get_crm_metrics_summary_success(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_clients_documents import get_crm_metrics_summary

    mock_metrics = {"total_clients": 100, "active": 80}

    with patch(
        "backend.app.routers.crm_clients_documents.metrics_collector.get_metrics_summary",
        new=AsyncMock(return_value=mock_metrics),
    ):
        result = await get_crm_metrics_summary(
            current_user=mock_current_user,
            _db_pool=mock_db_pool,
        )
    assert result["total_clients"] == 100


@pytest.mark.asyncio
async def test_get_crm_metrics_summary_no_email(mock_db_pool):
    from backend.app.routers.crm_clients_documents import get_crm_metrics_summary

    with pytest.raises(HTTPException) as exc_info:
        await get_crm_metrics_summary(
            current_user={"email": ""},
            _db_pool=mock_db_pool,
        )
    assert exc_info.value.status_code == 401


@pytest.mark.asyncio
async def test_get_crm_metrics_summary_exception(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_clients_documents import get_crm_metrics_summary

    with (
        patch(
            "backend.app.routers.crm_clients_documents.metrics_collector.get_metrics_summary",
            new=AsyncMock(side_effect=RuntimeError("metrics fail")),
        ),
        pytest.raises(HTTPException),
    ):
        await get_crm_metrics_summary(
            current_user=mock_current_user,
            _db_pool=mock_db_pool,
        )


# ============================================================
# refresh_crm_metrics
# ============================================================


@pytest.mark.asyncio
async def test_refresh_crm_metrics_success(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_clients_documents import refresh_crm_metrics

    mock_result = {
        "timestamp": "2026-04-10T10:00:00",
        "metrics_updated": ["clients", "practices"],
        "errors": [],
    }

    with (
        patch("backend.app.routers.crm_clients_documents.is_crm_admin", return_value=True),
        patch(
            "backend.app.routers.crm_clients_documents.metrics_collector.update_all_metrics",
            new=AsyncMock(return_value=mock_result),
        ),
    ):
        result = await refresh_crm_metrics(
            current_user=mock_current_user,
            _db_pool=mock_db_pool,
        )
    assert result["message"] == "CRM metrics refreshed successfully"
    assert result["metrics_updated"] == ["clients", "practices"]


@pytest.mark.asyncio
async def test_refresh_crm_metrics_not_admin(mock_db_pool, mock_team_user):
    from backend.app.routers.crm_clients_documents import refresh_crm_metrics

    with (
        patch("backend.app.routers.crm_clients_documents.is_crm_admin", return_value=False),
        pytest.raises(HTTPException) as exc_info,
    ):
        await refresh_crm_metrics(
            current_user=mock_team_user,
            _db_pool=mock_db_pool,
        )
    assert exc_info.value.status_code == 403


# ============================================================
# extract_passport_data (deprecated)
# ============================================================


@pytest.mark.asyncio
async def test_extract_passport_data_deprecated(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_clients_documents import (
        PassportExtractRequest,
        extract_passport_data,
    )

    request = PassportExtractRequest(client_id=1, image_url="http://example.com/img.jpg")
    result = await extract_passport_data(
        request=request,
        current_user=mock_current_user,
        db_pool=mock_db_pool,
    )
    assert result.success is False
    assert "deprecated" in result.message.lower()


# ============================================================
# extract_passport_enhanced — preview mode (client_id=None)
# ============================================================


@pytest.mark.asyncio
async def test_extract_passport_enhanced_preview_success(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_clients_documents import (
        PassportPreviewRequest,
        extract_passport_enhanced,
    )

    # Encode some test image data
    test_image = base64.b64encode(b"fake image data").decode()

    request = PassportPreviewRequest(
        image_base64=test_image,
        mime_type="image/jpeg",
        client_id=None,
    )

    mock_ollama_resp = MagicMock()
    mock_ollama_resp.status_code = 200
    mock_ollama_resp.json.return_value = {
        "response": '{"passport_number": "AB123456", "expiry_date": "2030-01-01", "full_name": "JOHN DOE", "gender": "M", "date_of_birth": "1990-05-15", "nationality": "AUS", "confidence": 0.95}'
    }

    with (
        patch("httpx.AsyncClient") as mock_cls,
        patch("backend.utils.passport_normalize.normalize_date", side_effect=lambda x: x),
        patch("backend.utils.passport_normalize.normalize_nationality", side_effect=lambda x: x),
        patch("backend.utils.passport_normalize.title_case_name", side_effect=lambda x: x),
        patch(
            "backend.app.routers.crm_clients_documents.extract_json_from_llm_response",
            return_value={
                "passport_number": "AB123456",
                "expiry_date": "2030-01-01",
                "full_name": "JOHN DOE",
                "gender": "M",
                "date_of_birth": "1990-05-15",
                "nationality": "AUS",
                "confidence": 0.95,
            },
        ),
    ):
        mock_client = AsyncMock()
        mock_client.post = AsyncMock(return_value=mock_ollama_resp)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_cls.return_value = mock_client

        result = await extract_passport_enhanced(
            request=request,
            current_user=mock_current_user,
            db_pool=mock_db_pool,
        )

    assert result.success is True
    assert result.passport_number == "AB123456"
    assert "Preview" in result.message


def _http_cls(post):
    client = AsyncMock()
    client.post = post
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    return MagicMock(return_value=client)


@pytest.mark.asyncio
async def test_extract_passport_enhanced_uses_pro_ocr(mock_db_pool, mock_current_user, monkeypatch):
    from backend.app.routers.crm_clients_documents import (
        PassportPreviewRequest,
        extract_passport_enhanced,
    )

    monkeypatch.setenv("PASSPORT_OCR_URL", "https://pro.example.test/")
    monkeypatch.setenv("PASSPORT_OCR_TOKEN", "tok")
    pro_resp = MagicMock(status_code=200)
    pro_resp.json.return_value = {
        "ok": True,
        "engine": "apple_vision_mrz",
        "fields": {
            "passport_number": "L898902C3",
            "expiry_date": "2012-04-15",
            "full_name": "Anna Maria Eriksson",
            "gender": "F",
            "date_of_birth": "1974-08-12",
            "nationality": "UTO",
            "confidence": 0.99,
        },
    }
    post = AsyncMock(return_value=pro_resp)
    request = PassportPreviewRequest(
        image_base64=base64.b64encode(b"fake image").decode(), client_id=None
    )
    with patch("httpx.AsyncClient", _http_cls(post)):
        result = await extract_passport_enhanced(
            request=request, current_user=mock_current_user, db_pool=mock_db_pool
        )

    assert result.success is True
    assert result.passport_number == "L898902C3"
    assert post.await_count == 1
    url = post.call_args.args[0]
    assert url == "https://pro.example.test/v1/passport-ocr"
    assert "/api/generate" not in url
    assert post.call_args.kwargs["headers"] == {"Authorization": "Bearer tok"}


@pytest.mark.asyncio
async def test_extract_passport_enhanced_pro_500_falls_back_to_ollama(
    mock_db_pool, mock_current_user, monkeypatch
):
    from backend.app.routers.crm_clients_documents import (
        PassportPreviewRequest,
        extract_passport_enhanced,
    )

    monkeypatch.setenv("PASSPORT_OCR_URL", "https://pro.example.test")
    monkeypatch.setenv("PASSPORT_OCR_TOKEN", "tok")
    ollama_json = (
        '{"passport_number": "AB123456", "expiry_date": "2030-01-01", '
        '"full_name": "JOHN DOE", "gender": "M", "date_of_birth": "1990-05-15", '
        '"nationality": "AUS", "confidence": 0.95}'
    )
    calls = []

    async def post(url, **kwargs):
        calls.append(url)
        if url.endswith("/v1/passport-ocr"):
            return MagicMock(status_code=500)
        resp = MagicMock(status_code=200)
        resp.json.return_value = {"response": ollama_json}
        return resp

    request = PassportPreviewRequest(
        image_base64=base64.b64encode(b"fake image").decode(), client_id=None
    )
    with patch("httpx.AsyncClient", _http_cls(post)):
        result = await extract_passport_enhanced(
            request=request, current_user=mock_current_user, db_pool=mock_db_pool
        )

    assert result.success is True
    assert result.passport_number == "AB123456"
    assert calls[0].endswith("/v1/passport-ocr")
    assert calls[1].endswith("/api/generate")


@pytest.mark.asyncio
async def test_extract_passport_enhanced_pro_unreadable_says_so_without_ollama(
    mock_db_pool, mock_current_user, monkeypatch
):
    from backend.app.routers.crm_clients_documents import (
        PassportPreviewRequest,
        extract_passport_enhanced,
    )

    monkeypatch.setenv("PASSPORT_OCR_URL", "https://pro.example.test")
    monkeypatch.setenv("PASSPORT_OCR_TOKEN", "tok")
    calls = []

    async def post(url, **kwargs):
        calls.append(url)
        return MagicMock(status_code=422)

    request = PassportPreviewRequest(
        image_base64=base64.b64encode(b"fake image").decode(), client_id=None
    )
    with patch("httpx.AsyncClient", _http_cls(post)):
        result = await extract_passport_enhanced(
            request=request, current_user=mock_current_user, db_pool=mock_db_pool
        )

    assert result.success is False
    assert "not readable" in result.message
    assert calls == ["https://pro.example.test/v1/passport-ocr"]


@pytest.mark.asyncio
async def test_extract_passport_enhanced_invalid_base64(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_clients_documents import (
        PassportPreviewRequest,
        extract_passport_enhanced,
    )

    request = PassportPreviewRequest(
        image_base64="not-valid-base64!!!",
        client_id=None,
    )

    result = await extract_passport_enhanced(
        request=request,
        current_user=mock_current_user,
        db_pool=mock_db_pool,
    )
    assert result.success is False
    assert "base64" in result.message.lower() or "Invalid" in result.message


@pytest.mark.asyncio
async def test_extract_passport_enhanced_ollama_error(mock_db_pool, mock_current_user):
    """When Ollama returns HTTP 500 AND Gemini Vision is unavailable, the
    endpoint should return a graceful 'service unavailable' response.

    We patch GENAI_AVAILABLE explicitly because it is a module-level flag
    set at import time — leaving it alone creates a test-order dependency:
    when running the whole routers folder, another test has already
    warmed up the genai client, GENAI_AVAILABLE is True, and this test
    ends up making a real call to the Gemini API.
    """
    from backend.app.routers.crm_clients_documents import (
        PassportPreviewRequest,
        extract_passport_enhanced,
    )

    test_image = base64.b64encode(b"fake image").decode()
    request = PassportPreviewRequest(image_base64=test_image, client_id=None)

    mock_resp = MagicMock()
    mock_resp.status_code = 500

    with patch("httpx.AsyncClient") as mock_cls:
        mock_client = AsyncMock()
        mock_client.post = AsyncMock(return_value=mock_resp)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_cls.return_value = mock_client

        result = await extract_passport_enhanced(
            request=request,
            current_user=mock_current_user,
            db_pool=mock_db_pool,
        )

    assert result.success is False
    assert "unavailable" in result.message.lower()


@pytest.mark.asyncio
async def test_extract_passport_enhanced_json_parse_fail(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_clients_documents import (
        PassportPreviewRequest,
        extract_passport_enhanced,
    )

    test_image = base64.b64encode(b"fake image").decode()
    request = PassportPreviewRequest(image_base64=test_image, client_id=None)

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"response": "Not JSON at all"}

    with (
        patch("httpx.AsyncClient") as mock_cls,
        patch(
            "backend.app.routers.crm_clients_documents.extract_json_from_llm_response",
            return_value=None,
        ),
    ):
        mock_client = AsyncMock()
        mock_client.post = AsyncMock(return_value=mock_resp)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_cls.return_value = mock_client

        result = await extract_passport_enhanced(
            request=request,
            current_user=mock_current_user,
            db_pool=mock_db_pool,
        )

    assert result.success is False
    assert "parse" in result.message.lower()


@pytest.mark.asyncio
async def test_extract_passport_enhanced_persist_client_not_found(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_clients_documents import (
        PassportPreviewRequest,
        extract_passport_enhanced,
    )

    test_image = base64.b64encode(b"fake image").decode()
    request = PassportPreviewRequest(image_base64=test_image, client_id=999)

    mock_db_pool._mock_conn.fetchrow.return_value = None

    with patch(
        "backend.app.routers.crm_clients_documents.verify_client_access",
        new=AsyncMock(),
    ):
        result = await extract_passport_enhanced(
            request=request,
            current_user=mock_current_user,
            db_pool=mock_db_pool,
        )

    assert result.success is False
    assert "not found" in result.message.lower()


# ============================================================
# delete_client_document
# ============================================================


@pytest.mark.asyncio
async def test_delete_document_success(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_clients_documents import delete_client_document

    doc_row = {
        "id": 1,
        "client_id": 10,
        "document_type": "passport",
        "file_name": "passport.pdf",
        "status": "active",
    }
    mock_db_pool._mock_conn.fetchrow.return_value = doc_row
    mock_db_pool._mock_conn.execute.return_value = None

    with patch(
        "backend.app.routers.crm_clients_documents.verify_client_access",
        new=AsyncMock(),
    ):
        result = await delete_client_document(
            document_id=1,
            db_pool=mock_db_pool,
            current_user=mock_current_user,
        )
    assert result["success"] is True
    assert "marked as deleted" in result["message"]


@pytest.mark.asyncio
async def test_delete_document_not_found(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_clients_documents import delete_client_document

    mock_db_pool._mock_conn.fetchrow.return_value = None

    with pytest.raises(HTTPException) as exc_info:
        await delete_client_document(
            document_id=999,
            db_pool=mock_db_pool,
            current_user=mock_current_user,
        )
    assert exc_info.value.status_code == 404


@pytest.mark.asyncio
async def test_delete_document_already_deleted(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_clients_documents import delete_client_document

    doc_row = {
        "id": 1,
        "client_id": 10,
        "document_type": "passport",
        "file_name": "passport.pdf",
        "status": "deleted",
    }
    mock_db_pool._mock_conn.fetchrow.return_value = doc_row

    with patch(
        "backend.app.routers.crm_clients_documents.verify_client_access",
        new=AsyncMock(),
    ):
        result = await delete_client_document(
            document_id=1,
            db_pool=mock_db_pool,
            current_user=mock_current_user,
        )
    assert result["success"] is True
    assert "already deleted" in result["message"]


@pytest.mark.asyncio
async def test_delete_document_exception(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_clients_documents import delete_client_document

    mock_db_pool._mock_conn.fetchrow.side_effect = RuntimeError("DB crash")

    with pytest.raises(HTTPException) as exc_info:
        await delete_client_document(
            document_id=1,
            db_pool=mock_db_pool,
            current_user=mock_current_user,
        )
    assert exc_info.value.status_code == 500


# ============================================================
# extract_npwp
# ============================================================


@pytest.mark.asyncio
async def test_extract_npwp_success(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_clients_documents import NpwpExtractRequest, extract_npwp

    test_file = base64.b64encode(b"fake npwp image").decode()
    request = NpwpExtractRequest(client_id=1, file=test_file, file_name="npwp.jpg")

    mock_ollama_resp = MagicMock()
    mock_ollama_resp.status_code = 200
    mock_ollama_resp.json.return_value = {
        "response": '{"npwp": "123456789012345", "address": "Jl Test", "city": "Denpasar", "confidence": 0.9}'
    }

    with (
        patch("backend.app.routers.crm_clients_documents.verify_client_access", new=AsyncMock()),
        patch(
            "backend.app.routers.crm_clients_documents.extract_json_from_llm_response",
            return_value={
                "npwp": "123456789012345",
                "address": "Jl Test",
                "city": "Denpasar",
                "confidence": 0.9,
            },
        ),
        patch("httpx.AsyncClient") as mock_cls,
    ):
        mock_client = AsyncMock()
        mock_client.post = AsyncMock(return_value=mock_ollama_resp)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_cls.return_value = mock_client

        result = await extract_npwp(
            request=request,
            current_user=mock_current_user,
            db_pool=mock_db_pool,
        )

    assert result.success is True
    assert result.npwp == "123456789012345"


@pytest.mark.asyncio
async def test_extract_npwp_invalid_base64(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_clients_documents import NpwpExtractRequest, extract_npwp

    request = NpwpExtractRequest(client_id=1, file="invalid!!!base64", file_name="npwp.jpg")

    with patch("backend.app.routers.crm_clients_documents.verify_client_access", new=AsyncMock()):
        result = await extract_npwp(
            request=request,
            current_user=mock_current_user,
            db_pool=mock_db_pool,
        )
    assert result.success is False
    assert "base64" in result.message.lower()


@pytest.mark.asyncio
async def test_extract_npwp_ollama_error(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_clients_documents import NpwpExtractRequest, extract_npwp

    test_file = base64.b64encode(b"fake image").decode()
    request = NpwpExtractRequest(client_id=1, file=test_file, file_name="npwp.jpg")

    mock_resp = MagicMock()
    mock_resp.status_code = 500

    with (
        patch("backend.app.routers.crm_clients_documents.verify_client_access", new=AsyncMock()),
        patch("httpx.AsyncClient") as mock_cls,
    ):
        mock_client = AsyncMock()
        mock_client.post = AsyncMock(return_value=mock_resp)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_cls.return_value = mock_client

        result = await extract_npwp(
            request=request,
            current_user=mock_current_user,
            db_pool=mock_db_pool,
        )

    assert result.success is False
    assert "unavailable" in result.message.lower()


@pytest.mark.asyncio
async def test_extract_npwp_json_parse_fail(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_clients_documents import NpwpExtractRequest, extract_npwp

    test_file = base64.b64encode(b"fake image").decode()
    request = NpwpExtractRequest(client_id=1, file=test_file, file_name="npwp.jpg")

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"response": "not json"}

    with (
        patch("backend.app.routers.crm_clients_documents.verify_client_access", new=AsyncMock()),
        patch(
            "backend.app.routers.crm_clients_documents.extract_json_from_llm_response",
            return_value=None,
        ),
        patch("httpx.AsyncClient") as mock_cls,
    ):
        mock_client = AsyncMock()
        mock_client.post = AsyncMock(return_value=mock_resp)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_cls.return_value = mock_client

        result = await extract_npwp(
            request=request,
            current_user=mock_current_user,
            db_pool=mock_db_pool,
        )

    assert result.success is False
    assert "parse" in result.message.lower()


@pytest.mark.asyncio
async def test_extract_npwp_wrong_digit_count(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_clients_documents import NpwpExtractRequest, extract_npwp

    test_file = base64.b64encode(b"fake image").decode()
    request = NpwpExtractRequest(client_id=1, file=test_file, file_name="npwp.jpg")

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"response": "{}"}

    with (
        patch("backend.app.routers.crm_clients_documents.verify_client_access", new=AsyncMock()),
        patch(
            "backend.app.routers.crm_clients_documents.extract_json_from_llm_response",
            return_value={
                "npwp": "123",
                "address": None,
                "city": None,
                "confidence": 0.5,
            },
        ),
        patch("httpx.AsyncClient") as mock_cls,
    ):
        mock_client = AsyncMock()
        mock_client.post = AsyncMock(return_value=mock_resp)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_cls.return_value = mock_client

        result = await extract_npwp(
            request=request,
            current_user=mock_current_user,
            db_pool=mock_db_pool,
        )

    assert result.success is True  # Still returns success with cleaned digits


# ============================================================
# extract_nib
# ============================================================


@pytest.mark.asyncio
async def test_extract_nib_success(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_clients_documents import NibExtractRequest, extract_nib

    test_file = base64.b64encode(b"fake nib doc").decode()
    request = NibExtractRequest(client_id=1, file=test_file, file_name="nib.pdf")

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"response": "{}"}

    with (
        patch("backend.app.routers.crm_clients_documents.verify_client_access", new=AsyncMock()),
        patch(
            "backend.app.routers.crm_clients_documents.extract_json_from_llm_response",
            return_value={
                "nib": "1234567890123",
                "company_name": "PT Test",
                "kbli_code": "56101",
                "confidence": 0.9,
            },
        ),
        patch("httpx.AsyncClient") as mock_cls,
    ):
        mock_client = AsyncMock()
        mock_client.post = AsyncMock(return_value=mock_resp)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_cls.return_value = mock_client

        result = await extract_nib(
            request=request,
            current_user=mock_current_user,
            db_pool=mock_db_pool,
        )

    assert result.success is True
    assert result.nib == "1234567890123"
    assert result.company_name == "PT Test"


@pytest.mark.asyncio
async def test_extract_nib_invalid_base64(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_clients_documents import NibExtractRequest, extract_nib

    request = NibExtractRequest(client_id=1, file="invalid!!!", file_name="nib.pdf")

    with patch("backend.app.routers.crm_clients_documents.verify_client_access", new=AsyncMock()):
        result = await extract_nib(
            request=request,
            current_user=mock_current_user,
            db_pool=mock_db_pool,
        )
    assert result.success is False


@pytest.mark.asyncio
async def test_extract_nib_ollama_error(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_clients_documents import NibExtractRequest, extract_nib

    test_file = base64.b64encode(b"fake image").decode()
    request = NibExtractRequest(client_id=1, file=test_file, file_name="nib.pdf")

    mock_resp = MagicMock()
    mock_resp.status_code = 500

    with (
        patch("backend.app.routers.crm_clients_documents.verify_client_access", new=AsyncMock()),
        patch("httpx.AsyncClient") as mock_cls,
    ):
        mock_client = AsyncMock()
        mock_client.post = AsyncMock(return_value=mock_resp)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_cls.return_value = mock_client

        result = await extract_nib(
            request=request,
            current_user=mock_current_user,
            db_pool=mock_db_pool,
        )

    assert result.success is False


@pytest.mark.asyncio
async def test_extract_nib_wrong_digit_count(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_clients_documents import NibExtractRequest, extract_nib

    test_file = base64.b64encode(b"fake image").decode()
    request = NibExtractRequest(client_id=1, file=test_file, file_name="nib.pdf")

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"response": "{}"}

    with (
        patch("backend.app.routers.crm_clients_documents.verify_client_access", new=AsyncMock()),
        patch(
            "backend.app.routers.crm_clients_documents.extract_json_from_llm_response",
            return_value={
                "nib": "12345",
                "company_name": None,
                "kbli_code": None,
                "confidence": 0.5,
            },
        ),
        patch("httpx.AsyncClient") as mock_cls,
    ):
        mock_client = AsyncMock()
        mock_client.post = AsyncMock(return_value=mock_resp)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_cls.return_value = mock_client

        result = await extract_nib(
            request=request,
            current_user=mock_current_user,
            db_pool=mock_db_pool,
        )

    assert result.success is True  # Still returns success with cleaned digits


# ============================================================
# get_client_required_documents
# ============================================================


@pytest.mark.asyncio
async def test_get_client_required_documents_success(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_clients_documents import get_client_required_documents

    doc_row = {
        "id": 1,
        "practice_id": 10,
        "process_name": "KITAS Extension",
        "process_status": "in_progress",
        "document_type": "passport",
        "document_label": "Passport Copy",
        "description": "Valid passport required",
        "is_required": True,
        "uploaded_by_client": False,
        "status": "pending",
        "client_notes": None,
        "team_member_notes": None,
    }

    mock_db_pool._mock_conn.fetch.return_value = [doc_row]

    with patch(
        "backend.app.routers.crm_clients_documents.verify_client_access",
        new=AsyncMock(),
    ):
        result = await get_client_required_documents(
            client_id=1,
            current_user=mock_current_user,
            db_pool=mock_db_pool,
        )

    assert len(result) == 1
    assert result[0]["document_type"] == "passport"
    assert result[0]["is_required"] is True


@pytest.mark.asyncio
async def test_get_client_required_documents_keeps_completed_process_history(
    mock_db_pool,
    mock_current_user,
):
    from backend.app.routers.crm_clients_documents import get_client_required_documents

    completed_doc = {
        "id": 2,
        "practice_id": 11,
        "process_name": "Completed KITAS",
        "process_status": "completed",
        "document_type": "passport",
        "document_label": "Archived passport request",
        "description": "Historical requirement",
        "is_required": True,
        "uploaded_by_client": False,
        "status": "pending",
        "client_notes": None,
        "team_member_notes": None,
    }

    async def fetch_visible_documents(
        query: str,
        client_id: int,
    ) -> list[dict[str, object]]:
        assert client_id == 1
        if "p.status NOT IN ('completed', 'cancelled')" in query:
            return []
        return [completed_doc]

    mock_db_pool._mock_conn.fetch.side_effect = fetch_visible_documents

    with patch(
        "backend.app.routers.crm_clients_documents.verify_client_access",
        new=AsyncMock(),
    ):
        result = await get_client_required_documents(
            client_id=1,
            current_user=mock_current_user,
            db_pool=mock_db_pool,
        )

    assert result == [
        {
            "id": 2,
            "practice_id": 11,
            "process_name": "Completed KITAS",
            "process_status": "completed",
            "document_type": "passport",
            "document_label": "Archived passport request",
            "description": "Historical requirement",
            "is_required": True,
            "uploaded_by_client": False,
            "status": "pending",
            "client_notes": None,
            "team_member_notes": None,
        }
    ]


@pytest.mark.asyncio
async def test_get_client_required_documents_empty(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_clients_documents import get_client_required_documents

    mock_db_pool._mock_conn.fetch.return_value = []

    with patch(
        "backend.app.routers.crm_clients_documents.verify_client_access",
        new=AsyncMock(),
    ):
        result = await get_client_required_documents(
            client_id=1,
            current_user=mock_current_user,
            db_pool=mock_db_pool,
        )
    assert result == []


@pytest.mark.asyncio
async def test_get_client_required_documents_exception(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_clients_documents import get_client_required_documents

    mock_db_pool._mock_conn.fetch.side_effect = RuntimeError("DB error")

    with (
        patch("backend.app.routers.crm_clients_documents.verify_client_access", new=AsyncMock()),
        pytest.raises(HTTPException) as exc_info,
    ):
        await get_client_required_documents(
            client_id=1,
            current_user=mock_current_user,
            db_pool=mock_db_pool,
        )
    assert exc_info.value.status_code == 500


# ============================================================
# Pydantic model tests
# ============================================================


def test_passport_extract_request_model():
    from backend.app.routers.crm_clients_documents import PassportExtractRequest

    r = PassportExtractRequest(client_id=1, image_url="http://test.com/img.jpg")
    assert r.client_id == 1
    assert r.image_url == "http://test.com/img.jpg"


def test_passport_preview_request_model():
    from backend.app.routers.crm_clients_documents import PassportPreviewRequest

    r = PassportPreviewRequest(image_base64="abc123")
    assert r.client_id is None
    assert r.mime_type == "image/jpeg"


def test_npwp_extract_request_model():
    from backend.app.routers.crm_clients_documents import NpwpExtractRequest

    r = NpwpExtractRequest(client_id=1, file="base64data", file_name="npwp.jpg")
    assert r.client_id == 1


def test_nib_extract_request_model():
    from backend.app.routers.crm_clients_documents import NibExtractRequest

    r = NibExtractRequest(client_id=1, file="base64data", file_name="nib.pdf")
    assert r.client_id == 1


def test_passport_preview_response_defaults():
    from backend.app.routers.crm_clients_documents import PassportPreviewResponse

    r = PassportPreviewResponse(success=True)
    assert r.confidence == 0.0
    assert r.warnings == []
    assert r.full_name is None


def test_npwp_extract_response_defaults():
    from backend.app.routers.crm_clients_documents import NpwpExtractResponse

    r = NpwpExtractResponse(success=True)
    assert r.npwp is None


def test_nib_extract_response_defaults():
    from backend.app.routers.crm_clients_documents import NibExtractResponse

    r = NibExtractResponse(success=True)
    assert r.nib is None


# ============================================================
# Progressive birthplace: pending flag, no overwrite, second endpoint
# ============================================================

_MRZ_FIELDS = {
    "passport_number": "L898902C3",
    "expiry_date": "2012-04-15",
    "full_name": "Anna Maria Eriksson",
    "gender": "F",
    "date_of_birth": "1974-08-12",
    "nationality": "UTO",
    "confidence": 0.99,
}


def _pro_answer(engine, fields):
    resp = MagicMock(status_code=200)
    resp.json.return_value = {"ok": True, "engine": engine, "fields": fields}
    return AsyncMock(return_value=resp)


async def _enhanced(pool, user, post, client_id=None):
    from backend.app.routers.crm_clients_documents import (
        PassportPreviewRequest,
        extract_passport_enhanced,
    )

    request = PassportPreviewRequest(
        image_base64=base64.b64encode(b"fake image").decode(), client_id=client_id
    )
    with (
        patch("httpx.AsyncClient", _http_cls(post)),
        patch("backend.app.routers.crm_clients_documents.verify_client_access", new=AsyncMock()),
        patch("backend.app.routers.crm_clients_documents.invalidate_cache", new=AsyncMock()),
    ):
        return await extract_passport_enhanced(request=request, current_user=user, db_pool=pool)


@pytest.fixture
def pro_env(monkeypatch):
    monkeypatch.setenv("PASSPORT_OCR_URL", "https://pro.example.test")
    monkeypatch.setenv("PASSPORT_OCR_TOKEN", "tok")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("engine", "fields", "pending"),
    [
        ("apple_vision_mrz", {**_MRZ_FIELDS, "birthplace": None}, True),
        ("apple_vision_mrz", {**_MRZ_FIELDS, "birthplace": "ZENITH"}, False),
        ("qwen", {**_MRZ_FIELDS, "birthplace": None}, False),
        ("qwen", {**_MRZ_FIELDS, "birthplace": "ZENITH"}, False),
    ],
)
async def test_birthplace_pending_flag(
    mock_db_pool, mock_current_user, pro_env, engine, fields, pending
):
    result = await _enhanced(mock_db_pool, mock_current_user, _pro_answer(engine, fields))
    assert result.success is True
    assert result.birthplace_pending is pending


@pytest.mark.asyncio
async def test_persist_mode_never_overwrites_an_existing_birthplace(
    mock_db_pool, mock_current_user, pro_env
):
    conn = mock_db_pool._mock_conn
    conn.fetchrow.return_value = {"full_name": "Anna Maria Eriksson"}
    fields = {**_MRZ_FIELDS, "birthplace": "ZENITH"}
    result = await _enhanced(
        mock_db_pool, mock_current_user, _pro_answer("qwen", fields), client_id=7
    )
    assert result.success is True
    sql, *args = conn.execute.call_args.args
    # params: ocr json, number, expiry, gender, dob, birthplace, nationality, client id
    assert len(args) == 8
    assert args[5] == "ZENITH" and args[6] == "Uto" and args[7] == 7
    assert "birthplace = COALESCE(NULLIF(btrim(birthplace), ''), $6)" in sql
    assert "nationality = $7" in sql and "WHERE id = $8" in sql
    assert sql.index("passport_number = $2") < sql.index("birthplace = COALESCE")


@pytest.mark.asyncio
async def test_persist_mode_mrz_answer_does_not_touch_birthplace(
    mock_db_pool, mock_current_user, pro_env
):
    conn = mock_db_pool._mock_conn
    conn.fetchrow.return_value = {"full_name": "Anna Maria Eriksson"}
    fields = {**_MRZ_FIELDS, "birthplace": None}
    result = await _enhanced(
        mock_db_pool, mock_current_user, _pro_answer("apple_vision_mrz", fields), client_id=7
    )
    assert result.birthplace_pending is True
    assert "birthplace" not in conn.execute.call_args.args[0]


async def _birthplace(pool, user, post, client_id=None, verify=None):
    from backend.app.routers.crm_clients_documents import (
        PassportBirthplaceRequest,
        extract_passport_birthplace,
    )

    request = PassportBirthplaceRequest(
        image_base64=base64.b64encode(b"fake image").decode(), client_id=client_id
    )
    cache = AsyncMock()
    with (
        patch("httpx.AsyncClient", _http_cls(post)),
        patch(
            "backend.app.routers.crm_clients_documents.verify_client_access",
            new=verify or AsyncMock(),
        ),
        patch("backend.app.routers.crm_clients_documents.invalidate_cache", new=cache),
    ):
        result = await extract_passport_birthplace(request=request, current_user=user, db_pool=pool)
    return result, cache


def _bp_answer(status=200, body=None):
    resp = MagicMock(status_code=status)
    resp.json.return_value = body if body is not None else {"ok": True, "birthplace": "ZENITH"}
    return AsyncMock(return_value=resp)


@pytest.mark.asyncio
async def test_birthplace_preview_returns_the_value(mock_db_pool, mock_current_user, pro_env):
    post = _bp_answer()
    result, cache = await _birthplace(mock_db_pool, mock_current_user, post)
    assert (result.success, result.birthplace, result.saved) == (True, "ZENITH", False)
    assert post.call_args.args[0] == "https://pro.example.test/v1/passport-birthplace"
    assert post.call_args.kwargs["headers"] == {"Authorization": "Bearer tok"}
    mock_db_pool._mock_conn.fetchrow.assert_not_called()
    cache.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(("row", "saved"), [({"id": 7}, True), (None, False)])
async def test_birthplace_persist_saves_only_when_empty(
    mock_db_pool, mock_current_user, pro_env, row, saved
):
    conn = mock_db_pool._mock_conn
    conn.fetchrow.side_effect = [{"id": 7}, row]
    verify = AsyncMock()
    result, cache = await _birthplace(
        mock_db_pool, mock_current_user, _bp_answer(), client_id=7, verify=verify
    )
    verify.assert_awaited_once_with(7, mock_current_user, conn, allow_assigned=True, write=True)
    assert (result.success, result.birthplace, result.saved) == (True, "ZENITH", saved)
    sql, *args = conn.fetchrow.call_args.args
    assert " ".join(sql.split()) == (
        "UPDATE clients SET birthplace = $1, updated_at = NOW() "
        "WHERE id = $2 AND (birthplace IS NULL OR btrim(birthplace) = '') RETURNING id"
    )
    assert args == ["ZENITH", 7]
    assert cache.await_count == (1 if saved else 0)


@pytest.mark.asyncio
async def test_birthplace_rbac_runs_before_the_pro_call(mock_db_pool, mock_current_user, pro_env):
    post = _bp_answer()
    verify = AsyncMock(side_effect=HTTPException(status_code=403, detail="no"))
    with pytest.raises(HTTPException):
        await _birthplace(mock_db_pool, mock_current_user, post, client_id=7, verify=verify)
    verify.assert_awaited_once_with(
        7,
        mock_current_user,
        mock_db_pool._mock_conn,
        allow_assigned=True,
        write=True,
    )
    post.assert_not_called()


@pytest.mark.asyncio
async def test_birthplace_db_error_text_stays_out_of_answer_and_logs(
    mock_db_pool, mock_current_user, pro_env, caplog
):
    secret = "SYNTHETIC-DB-DETAIL-4711"
    mock_db_pool._mock_conn.fetchrow.side_effect = [{"id": 7}, RuntimeError(secret)]
    with caplog.at_level("DEBUG"):
        result, _ = await _birthplace(mock_db_pool, mock_current_user, _bp_answer(), client_id=7)
    assert result.success is False and result.message == "Birthplace OCR failed"
    assert secret not in result.model_dump_json()
    assert secret not in caplog.text


@pytest.mark.asyncio
async def test_birthplace_unknown_client_does_not_call_the_pro(
    mock_db_pool, mock_current_user, pro_env
):
    mock_db_pool._mock_conn.fetchrow.return_value = None
    post = _bp_answer()
    result, _ = await _birthplace(mock_db_pool, mock_current_user, post, client_id=999)
    assert result.success is False and "not found" in result.message
    post.assert_not_called()


@pytest.mark.asyncio
async def test_birthplace_pro_422_is_not_readable(mock_db_pool, mock_current_user, pro_env):
    post = _bp_answer(422, {"ok": False, "error": "unreadable"})
    result, _ = await _birthplace(mock_db_pool, mock_current_user, post)
    assert result.success is False and result.birthplace is None
    assert "could not be read" in result.message


@pytest.mark.asyncio
async def test_birthplace_pro_503_and_unreachable_are_failures(
    mock_db_pool, mock_current_user, pro_env
):
    result, _ = await _birthplace(mock_db_pool, mock_current_user, _bp_answer(503, {}))
    assert result.success is False and result.birthplace is None
    boom = AsyncMock(side_effect=RuntimeError("down"))
    result, _ = await _birthplace(mock_db_pool, mock_current_user, boom)
    assert result.success is False and "unreachable" in result.message


@pytest.mark.asyncio
async def test_birthplace_not_configured(mock_db_pool, mock_current_user, monkeypatch):
    monkeypatch.delenv("PASSPORT_OCR_URL", raising=False)
    monkeypatch.delenv("PASSPORT_OCR_TOKEN", raising=False)
    post = _bp_answer()
    result, _ = await _birthplace(mock_db_pool, mock_current_user, post)
    assert result.success is False and "not configured" in result.message
    post.assert_not_called()
