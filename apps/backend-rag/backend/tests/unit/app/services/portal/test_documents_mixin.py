"""Unit tests for PortalService document mixin helpers and failure paths."""

import inspect
import json
from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from backend.services.pii.violation_store import hash_subject
from backend.services.portal.portal_service import PortalService
from backend.services.portal.upload_validation import DuplicateDocumentError


class _AsyncCtx:
    async def __aenter__(self) -> None:
        return None

    async def __aexit__(self, *_args: object) -> None:
        return None


class UndefinedColumnError(Exception):
    sqlstate = "42703"


@pytest.fixture(autouse=True)
def _physical_drive_roots(monkeypatch):
    from backend.app.core.config import settings

    monkeypatch.setattr(settings, "gdrive_individuals_folder_id", "individuals")
    monkeypatch.setattr(settings, "gdrive_companies_folder_id", "companies")


def _make_service_with_fetchrow(row: dict[str, Any] | None) -> tuple[PortalService, AsyncMock]:
    mock_conn = AsyncMock()
    mock_conn.fetchrow.return_value = row
    mock_conn.transaction = MagicMock(return_value=_AsyncCtx())

    mock_pool = MagicMock()
    mock_pool.acquire.return_value.__aenter__ = AsyncMock(return_value=mock_conn)
    mock_pool.acquire.return_value.__aexit__ = AsyncMock(return_value=False)

    return PortalService(mock_pool), mock_conn


def _close_spawn(awaitable: object) -> None:
    if inspect.iscoroutine(awaitable):
        awaitable.close()


def test_classify_document_category_keywords() -> None:
    assert PortalService._classify_document_category("kitas", "permit.pdf") == "immigration"
    assert PortalService._classify_document_category("passport", "scan.pdf") == "personal"
    assert PortalService._classify_document_category("company", "akta pendirian.pdf") == "pma"
    assert PortalService._classify_document_category("tax", "spt tahunan.pdf") == "tax"
    assert (
        PortalService._classify_document_category("family", "marriage certificate.pdf") == "family"
    )
    assert PortalService._classify_document_category("misc", "notes.txt") == "other"


def test_get_drive_folder_for_category() -> None:
    assert PortalService._get_drive_folder_for_category("IMMIGRATION") == "02_Immigration"
    assert PortalService._get_drive_folder_for_category("personal") == "01_Profile"
    assert PortalService._get_drive_folder_for_category("pma") == "03_Company_and_Tax"
    assert PortalService._get_drive_folder_for_category("tax") == "03_Company_and_Tax"
    assert PortalService._get_drive_folder_for_category("family") == "01_Profile"
    assert PortalService._get_drive_folder_for_category("unknown") == "04_Archive"


def test_extract_drive_file_id_variants() -> None:
    assert PortalService._extract_drive_file_id(None) is None
    assert (
        PortalService._extract_drive_file_id("https://drive.google.com/file/d/file_123/view")
        == "file_123"
    )
    assert (
        PortalService._extract_drive_file_id("https://drive.google.com/open?id=file_456")
        == "file_456"
    )
    assert PortalService._extract_drive_file_id("https://example.com/no-drive-id") is None


@pytest.mark.asyncio
async def test_get_documents_shapes_client_visible_rows() -> None:
    created_at = datetime(2026, 5, 1, 12, 0, tzinfo=timezone.utc)
    expiry_date = datetime(2027, 5, 1, tzinfo=timezone.utc)
    mock_conn = AsyncMock()
    mock_conn.fetch.return_value = [
        {
            "id": 10,
            "document_type": "passport",
            "file_name": "passport.pdf",
            "status": "received",
            "expiry_date": expiry_date,
            "file_url": None,
            "file_id": "drive_file_10",
            "file_size_kb": 42,
            "created_at": created_at,
            "practice_id": 3,
            "practice_name": "KITAS",
            "document_purpose": "Passport for KITAS renewal",
            "can_remove": True,
        },
    ]

    mock_pool = MagicMock()
    mock_pool.acquire.return_value.__aenter__ = AsyncMock(return_value=mock_conn)
    mock_pool.acquire.return_value.__aexit__ = AsyncMock(return_value=False)

    service = PortalService(mock_pool)
    result = await service.get_documents(
        client_id=1,
        document_type="passport",
        current_user={"client_id": 1, "email": "client@example.com"},
    )

    assert result == [
        {
            "id": 10,
            "type": "passport",
            "name": "passport.pdf",
            "status": "received",
            "expiry_date": expiry_date.isoformat(),
            "size_kb": 42,
            "practice_id": 3,
            "practice_name": "KITAS",
            "downloadable": True,
            "can_remove": True,
            "created_at": created_at.isoformat(),
            "purpose": "Passport for KITAS renewal",
        },
    ]
    # FASE 5: live documents only (soft-deleted hidden) + purpose surfaced
    assert "d.deleted_at IS NULL" in mock_conn.fetch.call_args.args[0]
    assert "COALESCE(d.is_archived, FALSE) = FALSE" in mock_conn.fetch.call_args.args[0]
    assert "d.document_purpose" in mock_conn.fetch.call_args.args[0]
    assert "d.document_type = $2" in mock_conn.fetch.call_args.args[0]
    assert mock_conn.fetch.call_args.args[1:] == (1, "passport")


@pytest.mark.parametrize(
    ("detected_expiry", "expected_expiry"),
    [("2027-05-10", "2027-05-10"), ("0001-01-01", None), ("9999-12-31", None)],
)
@pytest.mark.asyncio
async def test_upload_document_stores_only_supported_expiry_dates(
    detected_expiry: str, expected_expiry: str | None
) -> None:
    service, mock_conn = _make_service_with_fetchrow(row=None)
    created_at = datetime(2026, 5, 10, 10, 0, tzinfo=timezone.utc)
    extracted_text = "Extracted passport text. " * 20
    mock_conn.fetchrow.side_effect = [
        None,
        {
            "email": "client@example.com",
            "full_name": "Client One",
            "assigned_to": "lead@example.com",
        },
        {
            "id": 88,
            "document_type": "passport",
            "file_name": "passport.pdf",
            "status": "received",
            "created_at": created_at,
            "expiry_date": None,
        },
    ]
    service._upload_to_drive = AsyncMock(
        return_value={
            "success": True,
            "file_id": "drive_file_88",
            "file_url": "https://drive.google.com/file/d/drive_file_88/view",
            "folder_path": "Zantara Portal Uploads/1_Client One/Passport",
        }
    )

    with (
        patch(
            "backend.services.portal._mixins.documents.DocumentOCR.extract_text",
            new=AsyncMock(return_value={"success": True, "text": extracted_text, "pages": 2}),
        ),
        patch(
            "backend.services.portal._mixins.documents.ExpiryDetector.detect_expiry",
            return_value={"expiry_date": detected_expiry, "confidence": 0.8},
        ),
        patch(
            "backend.services.documents.ocr_dispatcher_service.dispatch_ocr_by_folder",
            return_value=object(),
        ),
        patch(
            "backend.services.portal._mixins.documents.spawn", side_effect=_close_spawn
        ) as spawn_mock,
    ):
        result = await service.upload_document(
            client_id=1,
            file_content=b"%PDF-1.4 clean passport",
            file_name="passport.pdf",
            document_type="passport",
            mime_type="application/pdf",
            current_user={"client_id": 1, "email": "client@example.com"},
        )

    assert result["id"] == 88
    assert result["type"] == "passport"
    assert result["name"] == "passport.pdf"
    assert result["expiry_date"] == expected_expiry
    assert "processing" not in result
    assert "extracted_text_preview" not in result
    assert service._metrics["uploads_total"] == 1
    assert service._metrics["drive_uploads"] == 1
    assert service._metrics["ocr_processed"] == 1
    assert spawn_mock.call_count == 2
    # $13 category, $14 purpose, and $15 storage type are explicit.
    assert mock_conn.fetchrow.call_args_list[2].args[-3:] == (
        "personal",
        None,
        "google_drive",
    )
    assert mock_conn.fetchrow.call_args_list[2].args[10] == expected_expiry


@pytest.mark.asyncio
async def test_upload_document_persists_document_purpose() -> None:
    """FASE 5: a client-provided purpose note is stored as the last INSERT arg."""
    service, mock_conn = _make_service_with_fetchrow(row=None)
    created_at = datetime(2026, 5, 10, 10, 0, tzinfo=timezone.utc)
    mock_conn.fetchrow.side_effect = [
        None,
        {"email": "client@example.com", "full_name": "Client One", "assigned_to": None},
        {
            "id": 90,
            "document_type": "passport",
            "file_name": "passport.pdf",
            "status": "received",
            "created_at": created_at,
            "expiry_date": None,
        },
    ]
    service._upload_to_drive = AsyncMock(
        return_value={
            "success": True,
            "file_id": "drive_file_90",
            "file_url": "https://drive.google.com/file/d/drive_file_90/view",
            "folder_path": "Zantara Portal Uploads/1_Client One/Passport",
        }
    )

    with (
        patch(
            "backend.services.portal._mixins.documents.DocumentOCR.extract_text",
            new=AsyncMock(return_value={"success": True, "text": "txt", "pages": 1}),
        ),
        patch(
            "backend.services.portal._mixins.documents.ExpiryDetector.detect_expiry",
            return_value={"expiry_date": None, "confidence": 0.0},
        ),
        patch(
            "backend.services.documents.ocr_dispatcher_service.dispatch_ocr_by_folder",
            return_value=object(),
        ),
        patch("backend.services.portal._mixins.documents.spawn", side_effect=_close_spawn),
    ):
        result = await service.upload_document(
            client_id=1,
            file_content=b"%PDF-1.4 clean passport",
            file_name="passport.pdf",
            document_type="passport",
            mime_type="application/pdf",
            document_purpose="Required for KITAS renewal",
            current_user={"client_id": 1, "email": "client@example.com"},
        )

    assert result["id"] == 90
    # document_purpose is $14; storage_type is $15.
    assert mock_conn.fetchrow.call_args_list[2].args[-2:] == (
        "Required for KITAS renewal",
        "google_drive",
    )


@pytest.mark.asyncio
async def test_soft_delete_document_marks_deleted_and_returns_summary() -> None:
    """FASE 5: soft-delete sets deleted_at/deleted_by and records a timeline event."""
    service, mock_conn = _make_service_with_fetchrow(
        {"id": 10, "file_name": "passport.pdf", "document_type": "passport"}
    )

    with patch("backend.services.portal._mixins.documents.logger") as mock_logger:
        result = await service.soft_delete_document(
            client_id=1,
            document_id=10,
            current_user={"client_id": 1, "email": "client@example.com"},
        )

    assert result == {
        "id": 10,
        "name": "passport.pdf",
        "type": "passport",
        "deleted": True,
    }
    update_sql = mock_conn.fetchrow.call_args.args[0]
    assert "UPDATE documents" in update_sql
    assert "deleted_at = NOW()" in update_sql
    assert "deleted_at IS NULL" in update_sql  # idempotent: only live rows
    assert "COALESCE(is_archived, FALSE) = FALSE" in update_sql
    # actor + ids passed through
    assert mock_conn.fetchrow.call_args.args[1:] == (10, 1, "client@example.com")
    # timeline event recorded with a CONSTRAINT-VALID event_type (Bug D).
    # 'document_removed' violates chk_timeline_event_type; must be 'status_change'.
    assert mock_conn.execute.await_count == 1
    assert "'status_change'" in mock_conn.execute.call_args.args[0]
    assert "document_removed" not in mock_conn.execute.call_args.args[0]
    log_call = mock_logger.info.call_args
    rendered_log = log_call.args[0] % log_call.args[1:]
    assert "client@example.com" not in rendered_log
    assert hash_subject("client@example.com") in rendered_log


@pytest.mark.asyncio
async def test_soft_delete_document_returns_none_when_not_found() -> None:
    service, mock_conn = _make_service_with_fetchrow(row=None)

    result = await service.soft_delete_document(
        client_id=1,
        document_id=404,
        current_user={"client_id": 1, "email": "client@example.com"},
    )

    assert result is None
    # no timeline event when nothing was deleted
    assert mock_conn.execute.await_count == 0


@pytest.mark.asyncio
async def test_restore_document_clears_deleted_and_returns_summary() -> None:
    service, mock_conn = _make_service_with_fetchrow(
        {"id": 11, "file_name": "kitas.pdf", "document_type": "kitas"}
    )

    with patch("backend.services.portal._mixins.documents.logger") as mock_logger:
        result = await service.restore_document(
            client_id=1,
            document_id=11,
            current_user={"client_id": 1, "email": "client@example.com"},
        )

    assert result == {
        "id": 11,
        "name": "kitas.pdf",
        "type": "kitas",
        "deleted": False,
    }
    update_sql = mock_conn.fetchrow.call_args.args[0]
    assert "deleted_at = NULL" in update_sql
    assert "deleted_at IS NOT NULL" in update_sql  # only restore actually-deleted rows
    assert "COALESCE(is_archived, FALSE) = FALSE" in update_sql
    assert mock_conn.fetchrow.call_args.args[1:] == (11, 1)
    assert mock_conn.execute.await_count == 1
    # Bug D: 'document_restored' violates chk_timeline_event_type; must be 'status_change'.
    assert "'status_change'" in mock_conn.execute.call_args.args[0]
    assert "document_restored" not in mock_conn.execute.call_args.args[0]
    log_call = mock_logger.info.call_args
    rendered_log = log_call.args[0] % log_call.args[1:]
    assert "client@example.com" not in rendered_log
    assert hash_subject("client@example.com") in rendered_log


@pytest.mark.asyncio
async def test_restore_document_returns_none_when_not_deleted() -> None:
    service, mock_conn = _make_service_with_fetchrow(row=None)

    result = await service.restore_document(
        client_id=1,
        document_id=11,
        current_user={"client_id": 1, "email": "client@example.com"},
    )

    assert result is None
    assert mock_conn.execute.await_count == 0


@pytest.mark.asyncio
async def test_upload_document_rejects_recent_duplicate() -> None:
    service, mock_conn = _make_service_with_fetchrow(
        {
            "id": 10,
            "file_name": "passport.pdf",
            "created_at": datetime(2026, 5, 10, 10, 0, tzinfo=timezone.utc),
        }
    )

    with pytest.raises(DuplicateDocumentError, match="File already uploaded recently"):
        await service.upload_document(
            client_id=1,
            file_content=b"%PDF-1.4 clean passport",
            file_name="passport.pdf",
            document_type="passport",
            mime_type="application/pdf",
            current_user={"client_id": 1, "email": "client@example.com"},
        )

    assert mock_conn.fetchrow.await_count == 1
    # The typed error is still a ValueError: every pre-existing
    # `except ValueError` around upload_document keeps its behaviour.
    assert issubclass(DuplicateDocumentError, ValueError)


@pytest.mark.asyncio
async def test_upload_document_duplicate_check_ignores_soft_deleted_rows() -> None:
    """Re-uploading a file the client just REMOVED must not be a duplicate.

    Born 2026-09-11 on my.balizero.com: upload -> Remove -> upload again of
    the same file came back 404 "Client not found". The duplicate query
    matched the soft-deleted row (same name, < 1 hour), raised ValueError,
    and the router's generic ValueError branch renamed it. The predicate
    must exclude `deleted_at IS NOT NULL` rows, and it must be the FIRST
    fetchrow (the duplicate check runs before the practice/client lookups).
    """
    service, mock_conn = _make_service_with_fetchrow(row=None)
    # duplicate check -> None, client lookup -> None (stops there, no Drive)
    mock_conn.fetchrow.side_effect = [None, None]

    with pytest.raises(ValueError, match="Client 1 not found"):
        await service.upload_document(
            client_id=1,
            file_content=b"%PDF-1.4 clean passport",
            file_name="passport.pdf",
            document_type="passport",
            mime_type="application/pdf",
            current_user={"client_id": 1, "email": "client@example.com"},
        )

    duplicate_sql = mock_conn.fetchrow.await_args_list[0].args[0]
    assert "FROM documents" in duplicate_sql
    assert "deleted_at IS NULL" in duplicate_sql
    assert "INTERVAL '1 hour'" in duplicate_sql


@pytest.mark.asyncio
async def test_upload_document_rejects_inaccessible_practice() -> None:
    service, mock_conn = _make_service_with_fetchrow(row=None)
    mock_conn.fetchrow.side_effect = [None, None]

    with pytest.raises(ValueError, match="Practice not found or not accessible"):
        await service.upload_document(
            client_id=1,
            file_content=b"%PDF-1.4 clean passport",
            file_name="passport.pdf",
            document_type="passport",
            mime_type="application/pdf",
            practice_id=99,
            current_user={"client_id": 1, "email": "client@example.com"},
        )


@pytest.mark.asyncio
async def test_upload_document_rejects_missing_client() -> None:
    service, mock_conn = _make_service_with_fetchrow(row=None)
    mock_conn.fetchrow.side_effect = [None, None]

    with pytest.raises(ValueError, match="Client 1 not found"):
        await service.upload_document(
            client_id=1,
            file_content=b"%PDF-1.4 clean passport",
            file_name="passport.pdf",
            document_type="passport",
            mime_type="application/pdf",
            current_user={"client_id": 1, "email": "client@example.com"},
        )


@pytest.mark.asyncio
async def test_upload_document_falls_back_when_insert_columns_are_missing() -> None:
    service, mock_conn = _make_service_with_fetchrow(row=None)
    created_at = datetime(2026, 5, 10, 10, 0, tzinfo=timezone.utc)
    mock_conn.fetchrow.side_effect = [
        None,
        {"email": "client@example.com", "full_name": "Client One", "assigned_to": None},
        UndefinedColumnError("document_category missing"),
        {
            "id": 89,
            "document_type": "passport",
            "file_name": "passport.pdf",
            "status": "received",
            "created_at": created_at,
            "expiry_date": None,
        },
    ]
    service._upload_to_drive = AsyncMock(
        return_value={
            "success": True,
            "file_id": "drive_file_89",
            "file_url": "https://drive.google.com/file/d/drive_file_89/view",
            "folder_path": "Zantara Portal Uploads/1_Client One/Passport",
        }
    )

    with (
        patch(
            "backend.services.portal._mixins.documents.DocumentOCR.extract_text",
            new=AsyncMock(
                return_value={"success": False, "text": "", "pages": 0, "error": "OCR disabled"}
            ),
        ),
        patch(
            "backend.services.portal._mixins.documents.ExpiryDetector.detect_expiry",
            return_value={"expiry_date": None, "confidence": 0.0},
        ),
        patch("backend.services.portal._mixins.documents.spawn", side_effect=_close_spawn),
    ):
        result = await service.upload_document(
            client_id=1,
            file_content=b"%PDF-1.4 clean passport",
            file_name="passport.pdf",
            document_type="passport",
            mime_type="application/pdf",
            current_user={"client_id": 1, "email": "client@example.com"},
        )

    assert result["id"] == 89
    assert "processing" not in result
    assert "extracted_text_preview" not in result
    assert service._metrics["uploads_total"] == 1
    assert service._metrics["drive_uploads"] == 1
    assert service._metrics["ocr_processed"] == 0
    assert mock_conn.fetchrow.call_args_list[3].args[-1] == "google_drive"


@pytest.mark.asyncio
async def test_upload_document_fails_before_database_when_storage_fails() -> None:
    service, mock_conn = _make_service_with_fetchrow(row=None)
    mock_conn.fetchrow.side_effect = [
        None,
        {"email": "client@example.com", "full_name": "Client One", "assigned_to": None},
    ]
    service._upload_to_drive = AsyncMock(
        return_value={
            "success": False,
            "file_id": None,
            "file_url": None,
            "folder_path": "",
            "error": "No Drive authentication available",
        }
    )

    with pytest.raises(RuntimeError, match="Document storage is unavailable"):
        await service.upload_document(
            client_id=1,
            file_content=b"%PDF-1.4 clean passport",
            file_name="passport.pdf",
            document_type="passport",
            mime_type="application/pdf",
            current_user={"client_id": 1, "email": "client@example.com"},
        )

    assert mock_conn.fetchrow.await_count == 2
    assert mock_conn.execute.await_count == 0
    assert service._metrics["uploads_total"] == 0


@pytest.mark.asyncio
async def test_gate_upload_skips_external_effects_without_explicit_gate_notice() -> None:
    service, mock_conn = _make_service_with_fetchrow(row=None)
    created_at = datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc)
    mock_conn.fetchrow.side_effect = [
        None,
        {
            "email": "portal-active@example.com",
            "full_name": "Synthetic Portal Active",
            "assigned_to": None,
        },
        {
            "id": 91,
            "document_type": "other",
            "file_name": "synthetic-portal-upload-chromium.pdf",
            "status": "received",
            "created_at": created_at,
            "expiry_date": None,
        },
    ]
    qa_sink = MagicMock()
    qa_sink.upload = AsyncMock(
        return_value={
            "success": True,
            "file_id": "synthetic_document_file_id_0000000001",
            "file_url": None,
            "folder_path": "gate-upload",
            "error": None,
        }
    )
    service._upload_to_drive = AsyncMock()

    with (
        patch(
            "backend.services.portal._mixins.documents.GateUploadClient.from_environment",
            return_value=qa_sink,
        ),
        patch(
            "backend.services.portal._mixins.documents.GateNoticeClient.from_environment",
            return_value=None,
        ),
        patch(
            "backend.services.portal._mixins.documents.DocumentOCR.extract_text",
            new=AsyncMock(),
        ) as ocr_mock,
        patch(
            "backend.services.portal._mixins.documents.ExpiryDetector.detect_expiry",
            return_value={"expiry_date": None, "confidence": 0.0},
        ),
        patch("backend.services.portal._mixins.documents.spawn") as spawn_mock,
    ):
        result = await service.upload_document(
            client_id=1,
            file_content=b"%PDF-1.4 synthetic portal QA",
            file_name="synthetic-portal-upload-chromium.pdf",
            document_type="other",
            mime_type="application/pdf",
            current_user={"client_id": 1, "email": "portal-active@example.com"},
        )

    qa_sink.validate_synthetic_upload.assert_called_once_with(
        email="portal-active@example.com",
        file_name="synthetic-portal-upload-chromium.pdf",
        mime_type="application/pdf",
    )
    qa_sink.upload.assert_awaited_once()
    service._upload_to_drive.assert_not_awaited()
    ocr_mock.assert_not_awaited()
    spawn_mock.assert_not_called()
    assert mock_conn.fetchrow.call_args_list[2].args[-1] == "qa_sink"
    assert "processing" not in result


@pytest.mark.asyncio
async def test_gate_upload_awaits_explicit_gate_notice_without_spawn() -> None:
    service, mock_conn = _make_service_with_fetchrow(row=None)
    created_at = datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc)
    client_row = {
        "email": "portal-active@example.com",
        "full_name": "Synthetic Active Portal Client",
        "assigned_to": "portal-support@example.com",
    }
    mock_conn.fetchrow.side_effect = [
        None,
        client_row,
        {
            "id": 92,
            "document_type": "other",
            "file_name": "synthetic-portal-upload-chromium.pdf",
            "status": "received",
            "created_at": created_at,
            "expiry_date": None,
        },
        client_row,
    ]
    gate_upload_adapter = MagicMock()
    gate_upload_adapter.upload = AsyncMock(
        return_value={
            "success": True,
            "file_id": "synthetic_document_file_id_0000000002",
            "file_url": None,
            "folder_path": "gate-upload",
            "error": None,
        }
    )
    gate_notice_adapter = MagicMock()
    gate_notice_adapter.send_document_notification = AsyncMock()

    with (
        patch(
            "backend.services.portal._mixins.documents.GateUploadClient.from_environment",
            return_value=gate_upload_adapter,
        ),
        patch(
            "backend.services.portal._mixins.documents.GateNoticeClient.from_environment",
            return_value=gate_notice_adapter,
        ),
        patch(
            "backend.services.portal._mixins.documents.ExpiryDetector.detect_expiry",
            return_value={"expiry_date": None, "confidence": 0.0},
        ),
        patch("backend.services.portal._mixins.documents.spawn") as spawn_mock,
    ):
        result = await service.upload_document(
            client_id=1,
            file_content=b"%PDF-1.4 synthetic portal QA",
            file_name="synthetic-portal-upload-chromium.pdf",
            document_type="other",
            mime_type="application/pdf",
            current_user={"client_id": 1, "email": "portal-active@example.com"},
        )

    gate_notice_adapter.send_document_notification.assert_awaited_once()
    notification = gate_notice_adapter.send_document_notification.call_args.kwargs
    assert notification["recipient"] == "portal-support@example.com"
    assert notification["subject"] == ("📄 New Document Uploaded - Synthetic Active Portal Client")
    assert "synthetic-portal-upload-chromium.pdf" in notification["html_body"]
    assert "https://kita.balizero.com/clients/1" in notification["html_body"]
    spawn_mock.assert_not_called()
    assert result["id"] == 92


@pytest.mark.asyncio
async def test_gate_notice_failure_never_falls_back_to_external_provider() -> None:
    service, _mock_conn = _make_service_with_fetchrow(
        {
            "full_name": "Synthetic Active Portal Client",
            "assigned_to": "portal-support@example.com",
        }
    )
    gate_notice_adapter = MagicMock()
    gate_notice_adapter.send_document_notification = AsyncMock(
        side_effect=RuntimeError("Synthetic sink rejected the notification")
    )

    with patch("backend.services.integrations.zoho_email_service.ZohoEmailService") as zoho_service:
        await service._notify_lead_about_document(
            client_id=1,
            document_name="synthetic-portal-upload-chromium.pdf",
            document_type="other",
            gate_notice_adapter=gate_notice_adapter,
        )

    gate_notice_adapter.send_document_notification.assert_awaited_once()
    zoho_service.assert_not_called()


@pytest.mark.asyncio
async def test_download_document_reads_gate_upload_without_drive() -> None:
    service, _mock_conn = _make_service_with_fetchrow(
        {
            "id": 91,
            "file_name": "synthetic-portal-upload-chromium.pdf",
            "file_id": "synthetic_document_file_id_0000000001",
            "file_url": None,
            "mime_type": "application/pdf",
            "status": "received",
            "storage_type": "qa_sink",
        }
    )
    qa_sink = MagicMock()
    qa_sink.download = AsyncMock(return_value=b"%PDF-1.4 synthetic portal QA")

    with (
        patch(
            "backend.services.portal._mixins.documents.GateUploadClient.from_environment",
            return_value=qa_sink,
        ),
        patch("backend.services.integrations.google_drive_service.GoogleDriveService") as drive_cls,
    ):
        result = await service.download_document(
            client_id=1,
            document_id=91,
            current_user={"client_id": 1, "email": "portal-active@example.com"},
        )

    qa_sink.download.assert_awaited_once_with("synthetic_document_file_id_0000000001")
    drive_cls.assert_not_called()
    assert result == {
        "content": b"%PDF-1.4 synthetic portal QA",
        "file_name": "synthetic-portal-upload-chromium.pdf",
        "mime_type": "application/pdf",
    }


@pytest.mark.asyncio
async def test_download_document_returns_none_when_missing() -> None:
    service, _mock_conn = _make_service_with_fetchrow(row=None)

    result = await service.download_document(
        client_id=1,
        document_id=404,
        current_user={"client_id": 1, "email": "client@example.com"},
    )

    assert result is None


@pytest.mark.asyncio
async def test_download_document_returns_none_without_drive_file_id() -> None:
    service, _mock_conn = _make_service_with_fetchrow(
        {
            "id": 10,
            "file_name": "passport.pdf",
            "file_id": None,
            "file_url": "https://example.com/no-drive-id",
            "mime_type": "application/pdf",
            "status": "received",
        }
    )

    result = await service.download_document(
        client_id=1,
        document_id=10,
        current_user={"client_id": 1, "email": "client@example.com"},
    )

    assert result is None


# =============================================================================
# F-01 (2026-09-11 portal live audit) — every portal download proxy asked
# GoogleDriveService for the SYSTEM OAuth token, which `_refresh_token`
# returns None for BY DESIGN since 2026-05-10 ("OAuth SYSTEM disabled — Drive
# operations use ServiceAccountDriveService"). So the vault DOWNLOAD button
# 500'd on every click, for every document, since that date.
#
# The tests that guarded this path passed by mocking `get_valid_token` to
# return "access-token" — a value production could not obtain. That is
# superscar #2 (esiste≠armato) inside the test suite: green, and guarding
# nothing. They are replaced, not extended.
# =============================================================================


class _DriveHttpError(Exception):
    """The shape of googleapiclient.errors.HttpError that matters here."""

    def __init__(self, status: int) -> None:
        super().__init__(f"drive returned {status}")
        self.resp = MagicMock(status=status)


def _sa_drive_mock(
    *,
    metadata: Any,
    content: Any = b"PDF_BYTES",
) -> MagicMock:
    def _mock(value: Any) -> AsyncMock:
        if isinstance(value, Exception):
            return AsyncMock(side_effect=value)
        return AsyncMock(return_value=value)

    sa = MagicMock()
    sa.get_file_metadata = _mock(metadata)
    sa.download_file_content = _mock(content)
    return sa


def _download_row() -> dict[str, Any]:
    return {
        "id": 10,
        "file_name": "passport.pdf",
        "file_id": "drive_file_10",
        "file_url": None,
        "mime_type": "application/pdf",
        "status": "received",
    }


@pytest.mark.asyncio
async def test_download_document_never_consults_the_dead_oauth_token() -> None:
    """Guilt-proof: restore `get_valid_token(SYSTEM)` as the credential and
    this fails — production always gets None there, which is the 500."""
    service, _mock_conn = _make_service_with_fetchrow(_download_row())
    sa = _sa_drive_mock(metadata={"name": "passport.pdf", "mimeType": "application/pdf"})

    with (
        patch(
            "backend.services.integrations.service_account_drive_service.ServiceAccountDriveService",
            return_value=sa,
        ),
        patch("backend.services.integrations.google_drive_service.GoogleDriveService") as oauth_cls,
    ):
        oauth_cls.SYSTEM_USER_ID = "SYSTEM"
        oauth_cls.return_value.get_valid_token = AsyncMock(return_value=None)

        result = await service.download_document(
            client_id=1,
            document_id=10,
            current_user={"client_id": 1, "email": "client@example.com"},
        )

    assert result is not None
    oauth_cls.return_value.get_valid_token.assert_not_awaited()


@pytest.mark.asyncio
async def test_download_document_streams_drive_file() -> None:
    service, mock_conn = _make_service_with_fetchrow(_download_row())
    sa = _sa_drive_mock(
        metadata={"name": "passport-renamed.pdf", "mimeType": "application/pdf"},
        content=b"PDF_BYTES",
    )

    with patch(
        "backend.services.integrations.service_account_drive_service.ServiceAccountDriveService",
        return_value=sa,
    ):
        result = await service.download_document(
            client_id=1,
            document_id=10,
            current_user={"client_id": 1, "email": "client@example.com"},
        )

    assert result == {
        "content": b"PDF_BYTES",
        "file_name": "passport-renamed.pdf",
        "mime_type": "application/pdf",
    }
    sa.download_file_content.assert_awaited_once_with("drive_file_10")
    fetch_sql = mock_conn.fetchrow.call_args.args[0]
    assert "deleted_at IS NULL" in fetch_sql
    assert "COALESCE(is_archived, FALSE) = FALSE" in fetch_sql


@pytest.mark.asyncio
async def test_download_document_falls_back_to_stored_name_and_mime() -> None:
    service, _mock_conn = _make_service_with_fetchrow(_download_row())
    sa = _sa_drive_mock(metadata={}, content=b"BYTES")

    with patch(
        "backend.services.integrations.service_account_drive_service.ServiceAccountDriveService",
        return_value=sa,
    ):
        result = await service.download_document(
            client_id=1,
            document_id=10,
            current_user={"client_id": 1, "email": "client@example.com"},
        )

    assert result == {
        "content": b"BYTES",
        "file_name": "passport.pdf",
        "mime_type": "application/pdf",
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("metadata", "content", "expected_error"),
    [
        ("__404_META__", b"", None),
        ("__503_META__", b"", "Failed to fetch document metadata"),
        ("__OK_META__", "__404_MEDIA__", None),
        ("__OK_META__", "__500_MEDIA__", "Failed to download document"),
    ],
)
async def test_download_document_handles_drive_failures(
    metadata: str,
    content: Any,
    expected_error: str | None,
) -> None:
    """A missing file is a 404 for the client; anything else must stay a
    failure — never a silent "your document does not exist"."""
    resolved_meta: Any = {"name": "p.pdf", "mimeType": "application/pdf"}
    if metadata == "__404_META__":
        resolved_meta = _DriveHttpError(404)
    elif metadata == "__503_META__":
        resolved_meta = _DriveHttpError(503)

    resolved_content: Any = content
    if content == "__404_MEDIA__":
        resolved_content = _DriveHttpError(404)
    elif content == "__500_MEDIA__":
        resolved_content = _DriveHttpError(500)

    service, _mock_conn = _make_service_with_fetchrow(_download_row())
    sa = _sa_drive_mock(metadata=resolved_meta, content=resolved_content)

    with patch(
        "backend.services.integrations.service_account_drive_service.ServiceAccountDriveService",
        return_value=sa,
    ):
        if expected_error:
            with pytest.raises(RuntimeError, match=expected_error):
                await service.download_document(
                    client_id=1,
                    document_id=10,
                    current_user={"client_id": 1, "email": "client@example.com"},
                )
        else:
            result = await service.download_document(
                client_id=1,
                document_id=10,
                current_user={"client_id": 1, "email": "client@example.com"},
            )
            assert result is None


@pytest.mark.asyncio
async def test_get_or_create_drive_folder_returns_existing_folder() -> None:
    service, _mock_conn = _make_service_with_fetchrow(row=None)
    drive_service = MagicMock()
    drive_service.list_files = AsyncMock(
        return_value={
            "files": [
                {
                    "id": "folder_1",
                    "name": "Client Folder",
                    "mimeType": "application/vnd.google-apps.folder",
                },
            ],
        }
    )

    result = await service._get_or_create_drive_folder(
        drive_service,
        user_id="SYSTEM",
        folder_name="Client Folder",
        parent_id="root",
    )

    assert result == "folder_1"
    drive_service.create_folder.assert_not_called()


@pytest.mark.asyncio
async def test_get_or_create_drive_folder_creates_missing_folder() -> None:
    service, _mock_conn = _make_service_with_fetchrow(row=None)
    drive_service = MagicMock()
    drive_service.list_files = AsyncMock(return_value={"files": []})
    drive_service.create_folder = AsyncMock(return_value={"id": "folder_new"})

    result = await service._get_or_create_drive_folder(
        drive_service,
        user_id="SYSTEM",
        folder_name="Client Folder",
        parent_id="root",
    )

    assert result == "folder_new"
    drive_service.create_folder.assert_awaited_once_with(
        user_id="SYSTEM",
        name="Client Folder",
        parent_id="root",
    )


@pytest.mark.asyncio
async def test_get_or_create_drive_folder_returns_none_on_error() -> None:
    service, _mock_conn = _make_service_with_fetchrow(row=None)
    drive_service = MagicMock()
    drive_service.list_files = AsyncMock(side_effect=RuntimeError("drive down"))

    result = await service._get_or_create_drive_folder(
        drive_service,
        user_id="SYSTEM",
        folder_name="Client Folder",
        parent_id="root",
    )

    assert result is None


@pytest.mark.asyncio
async def test_upload_to_drive_returns_error_when_no_auth_available() -> None:
    service, _mock_conn = _make_service_with_fetchrow(row=None)
    result: dict[str, Any] = {}

    with (
        patch("backend.services.integrations.google_drive_service.GoogleDriveService") as drive_cls,
        patch("backend.services.integrations.team_drive_service.TeamDriveService") as team_cls,
    ):
        drive_cls.return_value.is_configured.return_value = False
        team_cls.return_value.service_account_available = False

        result = await service._upload_to_drive(
            conn=AsyncMock(),
            client_id=1,
            client_name="Client One",
            document_type="passport",
            file_content=b"PDF",
            file_name="passport.pdf",
            mime_type="application/pdf",
        )

    assert result["success"] is False
    assert result["error"] == "No Drive authentication available"


@pytest.mark.asyncio
async def test_upload_to_drive_falls_back_when_oauth_token_missing() -> None:
    service, _mock_conn = _make_service_with_fetchrow(row=None)

    with (
        patch("backend.services.integrations.google_drive_service.GoogleDriveService") as drive_cls,
        patch("backend.services.integrations.team_drive_service.TeamDriveService") as team_cls,
    ):
        drive_cls.return_value.is_configured.return_value = True
        drive_cls.return_value.get_valid_token = AsyncMock(return_value=None)
        team_cls.return_value.service_account_available = False

        result = await service._upload_to_drive(
            conn=AsyncMock(),
            client_id=1,
            client_name="Client One",
            document_type="passport",
            file_content=b"PDF",
            file_name="passport.pdf",
            mime_type="application/pdf",
        )

    assert result["success"] is False
    assert result["error"] == "No Drive authentication available"


@pytest.mark.asyncio
async def test_upload_to_drive_uses_service_account_fallback() -> None:
    service, _mock_conn = _make_service_with_fetchrow(row=None)
    expected = {"success": True, "method": "service_account"}
    service._upload_with_service_account = AsyncMock(return_value=expected)

    with (
        patch("backend.services.integrations.google_drive_service.GoogleDriveService") as drive_cls,
        patch("backend.services.integrations.team_drive_service.TeamDriveService") as team_cls,
    ):
        drive_cls.return_value.is_configured.return_value = False
        team_cls.return_value.service_account_available = True

        result = await service._upload_to_drive(
            conn=AsyncMock(),
            client_id=1,
            client_name="Client One",
            document_type="passport",
            file_content=b"PDF",
            file_name="passport.pdf",
            mime_type="application/pdf",
        )

    assert result == expected
    service._upload_with_service_account.assert_awaited_once()


# =============================================================================
# BUG C REGRESSION — _upload_with_service_account never had a working Drive
# client (drive-sa-upload-attr worktree). team_drive.drive_service does not
# exist on TeamDriveService; every prior test of this branch mocked
# _upload_with_service_account itself (see test_upload_to_drive_uses_
# service_account_fallback above), so the branch's own body had never
# actually executed, in production or in a test. These exercise the real
# method — only the external Google Drive API boundary
# (ServiceAccountDriveService) is mocked, not the method's own control flow.
# =============================================================================


@pytest.mark.asyncio
async def test_upload_with_service_account_routes_through_service_account_drive_service() -> None:
    """Guilt-proof: restore `team_drive.drive_service.files()...execute()`
    (the old body) and this fails — result["success"] stays False with
    "...has no attribute 'drive_service'" in result["error"], because nothing
    in that old code path can reach ServiceAccountDriveService at all.
    """
    service = PortalService(MagicMock())
    result: dict[str, Any] = {
        "success": False,
        "file_id": None,
        "file_url": None,
        "folder_path": "",
        "error": None,
    }

    mock_sa_instance = MagicMock()
    mock_sa_instance.get_file_metadata = AsyncMock(
        side_effect=lambda fid: {
            "id": fid,
            "name": "01_Profile",
            "mimeType": "application/vnd.google-apps.folder",
            "trashed": False,
            "parents": ["individuals"],
        }
    )
    mock_sa_instance.resolve_canonical_folder = AsyncMock(return_value="profile_subfolder_1")
    mock_sa_instance.upload_file_to_folder = AsyncMock(
        return_value={
            "id": "sa_file_1",
            "name": "20260910_000000_passport.pdf",
            "webViewLink": "https://drive.google.com/file/d/sa_file_1/view",
        }
    )

    mock_conn = AsyncMock()
    # client already has its CRM root folder; 00_Profile subfolder id is in
    # client_drive_subfolders, so no Drive list call is needed
    mock_conn.fetchrow.return_value = {
        "google_drive_folder_id": "crm_root_1",
        "client_type": "individual",
    }
    mock_conn.fetchval.return_value = "profile_subfolder_1"

    with patch(
        "backend.services.integrations.service_account_drive_service.ServiceAccountDriveService",
        return_value=mock_sa_instance,
    ) as sa_cls:
        out = await service._upload_with_service_account(
            conn=mock_conn,
            client_id=1,
            client_name="Client One!",
            document_type="passport_scan",
            file_content=b"PDF",
            file_name="passport.pdf",
            mime_type="application/pdf",
            result=result,
        )

    sa_cls.assert_called_once()
    mock_sa_instance.upload_file_to_folder.assert_awaited_once()
    call_kwargs = mock_sa_instance.upload_file_to_folder.call_args.kwargs
    assert call_kwargs["file_content"] == b"PDF"
    assert call_kwargs["file_name"].endswith("_passport.pdf")
    assert call_kwargs["mime_type"] == "application/pdf"
    # THE finding: the file lands in the client's own category subfolder,
    # never in the global root the old body passed.
    assert call_kwargs["folder_id"] == "profile_subfolder_1"

    assert out["success"] is True
    assert out["file_id"] == "sa_file_1"
    assert out["file_url"] == "https://drive.google.com/file/d/sa_file_1/view"
    assert out["method"] == "service_account"
    assert out["folder_path"] == "1_Client One!/01_Profile"


@pytest.mark.asyncio
async def test_upload_with_service_account_surfaces_drive_errors_without_raising() -> None:
    """A real Drive-side failure (bad/expired credential, API error) must
    still return an error dict, never raise — the method's own error
    contract, now actually exercised end to end instead of asserted in the
    abstract."""
    service = PortalService(MagicMock())
    result: dict[str, Any] = {
        "success": False,
        "file_id": None,
        "file_url": None,
        "folder_path": "",
        "error": None,
    }

    with patch(
        "backend.services.integrations.service_account_drive_service.ServiceAccountDriveService",
        side_effect=ValueError("GOOGLE_SERVICE_ACCOUNT_JSON not configured in settings"),
    ):
        out = await service._upload_with_service_account(
            conn=AsyncMock(),
            client_id=1,
            client_name="Client One",
            document_type="passport",
            file_content=b"PDF",
            file_name="passport.pdf",
            mime_type="application/pdf",
            result=result,
        )

    assert out["success"] is False
    assert "Service Account upload failed" in out["error"]
    assert "GOOGLE_SERVICE_ACCOUNT_JSON" in out["error"]


# =============================================================================
# F2 (2026-09-11 portal↔CRM bridge audit) — the live Service Account branch
# uploaded flat into settings.google_drive_root_folder_id, the global root
# shared by EVERY client, so no portal upload was ever visible from the
# client's Drive folder in the CRM. These pin the per-client destination.
# =============================================================================


def _sa_service_and_conn(
    *,
    root: str | None,
    subfolder_row: str | None,
) -> tuple[PortalService, AsyncMock, MagicMock]:
    service = PortalService(MagicMock())
    mock_conn = AsyncMock()
    mock_conn.fetchrow.return_value = (
        {"google_drive_folder_id": root, "client_type": "individual"} if root is not None else None
    )
    mock_conn.fetchval.return_value = subfolder_row

    sa = MagicMock()
    sa.upload_file_to_folder = AsyncMock(
        return_value={"id": "sa_file_2", "webViewLink": "https://drive.google.com/x"}
    )
    sa.ensure_client_folder = AsyncMock(return_value={"root_folder_id": "made_root_9"})
    sa.get_file_metadata = AsyncMock(
        side_effect=lambda fid: {
            "id": fid,
            "name": (
                "Root"
                if fid in (root, "made_root_9")
                else sa.resolve_canonical_folder.call_args.args[0]
            ),
            "mimeType": "application/vnd.google-apps.folder",
            "trashed": False,
            "parents": ["individuals"],
        }
    )
    sa.resolve_canonical_folder = AsyncMock(return_value="made_subfolder_9")
    sa.find_folder = AsyncMock(return_value=None)
    sa.create_folder = AsyncMock(return_value={"id": "made_subfolder_9"})
    return service, mock_conn, sa


def _blank_result() -> dict[str, Any]:
    return {
        "success": False,
        "file_id": None,
        "file_url": None,
        "folder_path": "",
        "error": None,
    }


@pytest.mark.asyncio
async def test_service_account_upload_creates_client_root_and_category_subfolder() -> None:
    """No root on the client row and no persisted subfolder: go through the
    idempotent ensure_client_folder chokepoint, then create the category
    subfolder under THAT root — not under the global one."""
    service, mock_conn, sa = _sa_service_and_conn(root=None, subfolder_row=None)

    with patch(
        "backend.services.integrations.service_account_drive_service.ServiceAccountDriveService",
        return_value=sa,
    ):
        out = await service._upload_with_service_account(
            conn=mock_conn,
            client_id=42,
            client_name="Client Two",
            document_type="kitas",
            file_content=b"PDF",
            file_name="kitas.pdf",
            mime_type="application/pdf",
            result=_blank_result(),
        )

    sa.ensure_client_folder.assert_awaited_once()
    assert sa.ensure_client_folder.call_args.kwargs["client_id"] == 42
    sa.resolve_canonical_folder.assert_awaited_once_with(
        "02_Immigration", "made_root_9", None, conn=mock_conn
    )
    assert sa.upload_file_to_folder.call_args.kwargs["folder_id"] == "made_subfolder_9"
    assert out["success"] is True
    assert out["folder_path"] == "42_Client Two/02_Immigration"


@pytest.mark.asyncio
async def test_service_account_upload_reuses_existing_category_subfolder_from_drive() -> None:
    """Root known, no client_drive_subfolders row, but the folder exists in
    Drive: reuse it instead of creating a twin."""
    service, mock_conn, sa = _sa_service_and_conn(root="crm_root_7", subfolder_row=None)
    sa.resolve_canonical_folder = AsyncMock(return_value="found_tax_7")

    with patch(
        "backend.services.integrations.service_account_drive_service.ServiceAccountDriveService",
        return_value=sa,
    ):
        out = await service._upload_with_service_account(
            conn=mock_conn,
            client_id=7,
            client_name="Client Three",
            document_type="spt_tahunan",
            file_content=b"PDF",
            file_name="spt.pdf",
            mime_type="application/pdf",
            result=_blank_result(),
        )

    sa.ensure_client_folder.assert_not_awaited()
    sa.create_folder.assert_not_awaited()
    assert sa.upload_file_to_folder.call_args.kwargs["folder_id"] == "found_tax_7"
    assert out["folder_path"] == "7_Client Three/03_Company_and_Tax"


@pytest.mark.asyncio
async def test_service_account_upload_fails_closed_when_folder_unresolvable() -> None:
    """Guilt-proof for the regression shape: if the client folder cannot be
    resolved, REFUSE — never fall back to the shared global root, which is
    what silently swallowed every portal upload before this fix. The caller
    turns an unsuccessful drive_result into 'Document storage is
    unavailable', so the client is told rather than misled."""
    service, mock_conn, sa = _sa_service_and_conn(root=None, subfolder_row=None)
    sa.ensure_client_folder = AsyncMock(side_effect=RuntimeError("Drive 404"))

    with patch(
        "backend.services.integrations.service_account_drive_service.ServiceAccountDriveService",
        return_value=sa,
    ):
        out = await service._upload_with_service_account(
            conn=mock_conn,
            client_id=8,
            client_name="Client Four",
            document_type="passport",
            file_content=b"PDF",
            file_name="p.pdf",
            mime_type="application/pdf",
            result=_blank_result(),
        )

    sa.upload_file_to_folder.assert_not_awaited()
    assert out["success"] is False
    assert "Drive 404" in out["error"]


@pytest.mark.asyncio
async def test_upload_to_drive_oauth_uses_verified_canonical_client_folder() -> None:
    service, _ = _make_service_with_fetchrow(row=None)
    conn = AsyncMock()
    conn.fetchrow.return_value = {"google_drive_folder_id": "crm_root", "client_type": "individual"}
    conn.fetchval.return_value = "canonical_profile"
    drive = MagicMock()
    drive.is_configured.return_value = True
    drive.get_valid_token = AsyncMock(return_value="synthetic-token")
    root = {
        "id": "crm_root",
        "parents": ["individuals"],
        "name": "root",
        "mimeType": "application/vnd.google-apps.folder",
        "trashed": False,
    }
    folder = {
        "id": "canonical_profile",
        "name": "01_Profile",
        "mimeType": "application/vnd.google-apps.folder",
        "parents": ["crm_root"],
        "trashed": False,
    }
    drive.get_file = AsyncMock(
        side_effect=lambda _user, file_id: root if file_id == "crm_root" else folder
    )
    drive.list_files = AsyncMock(return_value={"files": [folder], "next_page_token": None})
    drive.upload_file_to_folder = AsyncMock(return_value={"id": "oauth_file"})
    service._upload_with_service_account = AsyncMock()
    with patch(
        "backend.services.integrations.google_drive_service.GoogleDriveService", return_value=drive
    ):
        result = await service._upload_to_drive(
            conn=conn,
            client_id=1,
            client_name="Client One",
            document_type="passport",
            file_content=b"PDF",
            file_name="passport.pdf",
            mime_type="application/pdf",
        )
    assert result["success"] is True
    assert result["folder_path"] == "1_Client One/01_Profile"
    drive.list_files.assert_awaited_once_with(
        "SYSTEM", folder_id="crm_root", page_token=None, page_size=1000
    )
    assert drive.upload_file_to_folder.await_args.kwargs["folder_id"] == "canonical_profile"
    service._upload_with_service_account.assert_not_awaited()


@pytest.mark.asyncio
async def test_oauth_upload_rejects_duplicate_canonical_folders():
    service, _ = _make_service_with_fetchrow(row=None)
    conn = AsyncMock()
    conn.fetchrow.return_value = {"google_drive_folder_id": "crm_root", "client_type": "individual"}
    conn.fetchval.return_value = None
    drive = MagicMock()
    drive.is_configured.return_value = True
    drive.get_valid_token = AsyncMock(return_value="synthetic-token")
    drive.get_file = AsyncMock(
        return_value={
            "id": "crm_root",
            "parents": ["individuals"],
            "mimeType": "application/vnd.google-apps.folder",
            "trashed": False,
        }
    )
    drive.list_files = AsyncMock(
        return_value={
            "files": [
                {
                    "id": "one",
                    "name": "01_Profile",
                    "mimeType": "application/vnd.google-apps.folder",
                },
                {
                    "id": "two",
                    "name": "01_Profile",
                    "mimeType": "application/vnd.google-apps.folder",
                },
            ],
            "next_page_token": None,
        }
    )
    drive.upload_file_to_folder = AsyncMock()
    with patch(
        "backend.services.integrations.google_drive_service.GoogleDriveService", return_value=drive
    ):
        result = await service._upload_to_drive(
            conn=conn,
            client_id=1,
            client_name="Client One",
            document_type="passport",
            file_content=b"PDF",
            file_name="passport.pdf",
            mime_type="application/pdf",
        )
    assert result["success"] is False
    drive.upload_file_to_folder.assert_not_awaited()


# =============================================================================
# BUG B REGRESSION — TeamDriveService.service_account_available (Bug-A worktree)
# =============================================================================


def test_team_drive_service_has_service_account_available_attribute() -> None:
    """TeamDriveService must expose service_account_available without raising.

    Before the fix, accessing team_drive.service_account_available raised
    AttributeError → the upload transaction was aborted → 500 on every request
    that fell through to the service-account path.
    """
    from unittest.mock import MagicMock

    from backend.services.integrations.team_drive_service import TeamDriveService

    # Constructing TeamDriveService requires a db_pool but we only test the
    # property, so we stub the internal managers to avoid real I/O.
    with (
        patch("backend.services.integrations.team_drive_service.DriveAuthManager") as auth_cls,
        patch("backend.services.integrations.team_drive_service.DriveOperationsManager"),
        patch("backend.services.integrations.team_drive_service.DrivePermissionsManager"),
        patch("backend.services.integrations.team_drive_service.DriveAuditLogger"),
        patch("httpx.AsyncClient"),
    ):
        service = TeamDriveService(db_pool=MagicMock())

        # Case 1: auth manager has no service_account_available attr → False
        auth_cls.return_value = MagicMock(spec=[])  # no extra attrs
        service.auth = auth_cls.return_value
        assert service.service_account_available is False

        # Case 2: auth manager exposes service_account_available = True
        auth_manager_with_sa = MagicMock()
        auth_manager_with_sa.service_account_available = True
        service.auth = auth_manager_with_sa
        assert service.service_account_available is True

        # Case 3: auth manager exposes service_account_available = False
        auth_manager_without_sa = MagicMock()
        auth_manager_without_sa.service_account_available = False
        service.auth = auth_manager_without_sa
        assert service.service_account_available is False

        # Case 4: auth is None → safe fallback
        service.auth = None
        assert service.service_account_available is False


def test_service_account_available_reflects_a_real_credential() -> None:
    """Effect guard, not shape: True only when a usable SA credential exists.

    The test above (BUG B) mocked `auth.service_account_available` directly,
    so it stayed green even though `DriveAuthManager` never defined that
    attribute at all — `getattr(auth, "service_account_available", False)`
    silently fell through to `False` forever, on every real deploy, no matter
    how valid the configured credential was. This is BUG C: the fallback in
    `_upload_to_drive` could never engage despite `ServiceAccountDriveService`
    constructing fine from the exact same credential.

    Guilt-proof: revert `DriveAuthManager.service_account_available` (the
    `@property` added in drive_auth.py) and this test fails — the True-branch
    assertions below observe `False` instead.
    """
    from backend.app.core.config import settings
    from backend.services.integrations.drive.drive_auth import DriveAuthManager
    from backend.services.integrations.team_drive_service import TeamDriveService

    valid_sa_json = json.dumps(
        {
            "type": "service_account",
            "project_id": "test-project",
            "private_key_id": "abc123",
            "private_key": "-----BEGIN PRIVATE KEY-----\nfake\n-----END PRIVATE KEY-----\n",
            "client_email": "test@test-project.iam.gserviceaccount.com",
        }
    )
    original = settings.google_credentials_json
    try:
        # Present + structurally valid → the auth manager itself must report True.
        settings.google_credentials_json = valid_sa_json
        auth = DriveAuthManager(db_pool=MagicMock(), http_client=MagicMock())
        assert auth.service_account_available is True

        # The facade `_upload_to_drive` actually reads must agree — real auth
        # manager, not a mock standing in for it.
        with (
            patch("backend.services.integrations.team_drive_service.DriveOperationsManager"),
            patch("backend.services.integrations.team_drive_service.DrivePermissionsManager"),
            patch("backend.services.integrations.team_drive_service.DriveAuditLogger"),
            patch("httpx.AsyncClient"),
        ):
            team_drive = TeamDriveService(db_pool=MagicMock())
            assert team_drive.service_account_available is True

        # Absent credential → no fallback, must stay False.
        settings.google_credentials_json = None
        auth_no_cred = DriveAuthManager(db_pool=MagicMock(), http_client=MagicMock())
        assert auth_no_cred.service_account_available is False

        # Malformed JSON → False, never raises.
        settings.google_credentials_json = "{not json"
        auth_bad_json = DriveAuthManager(db_pool=MagicMock(), http_client=MagicMock())
        assert auth_bad_json.service_account_available is False
    finally:
        settings.google_credentials_json = original


@pytest.mark.asyncio
async def test_upload_to_drive_no_auth_does_not_raise_attribute_error() -> None:
    """_upload_to_drive must return an error dict, never raise AttributeError.

    The AttributeError was triggered by accessing team_drive.service_account_available
    before the property was added.  This test guards against the regression.
    """
    service, _mock_conn = _make_service_with_fetchrow(row=None)

    with (
        patch("backend.services.integrations.google_drive_service.GoogleDriveService") as drive_cls,
        patch("backend.services.integrations.team_drive_service.TeamDriveService") as team_cls,
    ):
        drive_cls.return_value.is_configured.return_value = False
        # Critically: ensure service_account_available is defined and False
        team_cls.return_value.service_account_available = False

        # Must NOT raise — must return a well-formed error dict
        result = await service._upload_to_drive(
            conn=AsyncMock(),
            client_id=1,
            client_name="Client One",
            document_type="passport",
            file_content=b"PDF",
            file_name="passport.pdf",
            mime_type="application/pdf",
        )

    assert result["success"] is False
    assert result["error"] == "No Drive authentication available"
    assert result["file_id"] is None
    assert result["file_url"] is None


# ---------------------------------------------------------------------------
# Bug D — soft-delete must NOT share a transaction with the timeline INSERT, and
# the timeline event_type must be a value allowed by chk_timeline_event_type.
# Previously soft_delete_document INSERTed event_type='document_removed' inside the
# SAME conn.transaction() as the UPDATE; the CHECK violation aborted the txn and
# silently rolled the soft-delete back while returning 200 "deleted: true".
# ---------------------------------------------------------------------------


def _make_two_conn_service(row: dict[str, Any] | None):
    """Service whose pool hands out a DISTINCT conn on each acquire(), so we can
    assert the UPDATE and the timeline INSERT run on SEPARATE connections."""
    update_conn = AsyncMock()
    update_conn.fetchrow.return_value = row
    update_conn.transaction = MagicMock(return_value=_AsyncCtx())

    audit_conn = AsyncMock()
    audit_conn.transaction = MagicMock(return_value=_AsyncCtx())

    conns = iter([update_conn, audit_conn])

    def _acquire(*_a: object, **_k: object):
        ctx = MagicMock()
        chosen = next(conns)
        ctx.__aenter__ = AsyncMock(return_value=chosen)
        ctx.__aexit__ = AsyncMock(return_value=False)
        return ctx

    mock_pool = MagicMock()
    mock_pool.acquire.side_effect = _acquire
    return PortalService(mock_pool), update_conn, audit_conn


@pytest.mark.asyncio
async def test_soft_delete_uses_valid_event_type_on_separate_conn() -> None:
    row = {"id": 7, "file_name": "akta.pdf", "document_type": "company"}
    service, update_conn, audit_conn = _make_two_conn_service(row)

    result = await service.soft_delete_document(
        client_id=1, document_id=7, current_user={"client_id": 1, "email": "c@x.com"}
    )

    assert result is not None and result["deleted"] is True
    # The UPDATE ran inside a transaction on the first connection.
    update_conn.transaction.assert_called_once()
    # The timeline INSERT ran on a DIFFERENT connection (audit_conn) and was NOT
    # wrapped in update_conn's transaction — so it can never roll back the delete.
    audit_conn.execute.assert_awaited_once()
    sql = audit_conn.execute.call_args.args[0]
    assert "'status_change'" in sql, "timeline event_type must be the allowed value"
    assert "document_removed" not in sql, "must not use the constraint-violating value"
    # The delete connection must NOT have run the timeline INSERT.
    for call in update_conn.execute.await_args_list:
        assert "timeline_events" not in (call.args[0] if call.args else "")


@pytest.mark.asyncio
async def test_restore_uses_valid_event_type_on_separate_conn() -> None:
    row = {"id": 7, "file_name": "akta.pdf", "document_type": "company"}
    service, update_conn, audit_conn = _make_two_conn_service(row)

    result = await service.restore_document(
        client_id=1, document_id=7, current_user={"client_id": 1, "email": "c@x.com"}
    )

    assert result is not None and result["deleted"] is False
    audit_conn.execute.assert_awaited_once()
    sql = audit_conn.execute.call_args.args[0]
    assert "'status_change'" in sql
    assert "document_restored" not in sql


# ---------------------------------------------------------------------------
# notification_alerts ON CONFLICT — uq_notification_alert_daily is a plain
# CREATE UNIQUE INDEX (migration_071_notification_alerts.py:34), not a named
# constraint. `ON CONFLICT ON CONSTRAINT <name>` only accepts an actual
# unique/exclusion constraint, so that form raised on EVERY call and the
# operator's in-app bell never once fired for a client upload — silently
# swallowed by the except below (previously logged at DEBUG, invisible by
# construction for a 100%-failure-rate exception). The column-list form is
# the one the table's two other writers already use successfully:
# welcome_email_service.py:287 and the profile-update path pinned by
# test_portal_profile_update.py:82.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_notify_lead_alert_insert_uses_column_list_conflict_form() -> None:
    service, mock_conn = _make_service_with_fetchrow(
        {"full_name": "Client One", "assigned_to": "lead@example.com"}
    )
    gate_notice_adapter = MagicMock()
    gate_notice_adapter.send_document_notification = AsyncMock()

    await service._notify_lead_about_document(
        client_id=1,
        document_name="passport.pdf",
        document_type="passport",
        gate_notice_adapter=gate_notice_adapter,
    )

    alert_sql = mock_conn.execute.call_args.args[0]
    assert "notification_alerts" in alert_sql
    assert "ON CONFLICT (client_id, alert_type, created_date) DO NOTHING" in alert_sql
    assert "ON CONFLICT ON CONSTRAINT" not in alert_sql


@pytest.mark.asyncio
async def test_notify_lead_alert_insert_failure_logs_warning_not_debug() -> None:
    service, mock_conn = _make_service_with_fetchrow(
        {"full_name": "Client One", "assigned_to": "lead@example.com"}
    )
    mock_conn.execute.side_effect = RuntimeError(
        'constraint "uq_notification_alert_daily" for table "notification_alerts" does not exist'
    )
    gate_notice_adapter = MagicMock()
    gate_notice_adapter.send_document_notification = AsyncMock()

    with patch("backend.services.portal._mixins.documents.logger") as mock_logger:
        # Must not raise — a broken bell insert must never break the upload.
        await service._notify_lead_about_document(
            client_id=1,
            document_name="passport.pdf",
            document_type="passport",
            gate_notice_adapter=gate_notice_adapter,
        )

    mock_logger.warning.assert_called_once()
    assert "CRM alert insert failed" in mock_logger.warning.call_args.args[0]
    mock_logger.debug.assert_not_called()


@pytest.mark.asyncio
async def test_timeline_failure_does_not_break_soft_delete() -> None:
    """If the audit-log INSERT fails, the soft-delete result still succeeds —
    proving the audit log can no longer roll back the mutation."""
    row = {"id": 7, "file_name": "akta.pdf", "document_type": "company"}
    service, _update_conn, audit_conn = _make_two_conn_service(row)
    audit_conn.execute.side_effect = RuntimeError("timeline boom")

    result = await service.soft_delete_document(
        client_id=1, document_id=7, current_user={"client_id": 1, "email": "c@x.com"}
    )

    assert result is not None and result["deleted"] is True


@pytest.mark.asyncio
async def test_oauth_missing_client_root_is_persisted_under_creation_lock(monkeypatch) -> None:
    from backend.app.core.config import settings

    monkeypatch.setattr(settings, "gdrive_individuals_folder_id", "people-root")
    service, _ = _make_service_with_fetchrow(row=None)
    conn = AsyncMock()
    conn.fetchrow.return_value = {"google_drive_folder_id": None, "client_type": "individual"}
    conn.fetchval.side_effect = [None, None]
    drive = MagicMock()
    drive.is_configured.return_value = True
    drive.get_valid_token = AsyncMock(return_value="synthetic-token")
    drive.get_file = AsyncMock(
        return_value={
            "id": "client-root",
            "parents": ["people-root"],
            "mimeType": "application/vnd.google-apps.folder",
            "trashed": False,
        }
    )
    drive.upload_file_to_folder = AsyncMock(return_value={"id": "oauth-file"})
    service._resolve_oauth_folder = AsyncMock(side_effect=["client-root", "profile-folder"])
    with patch(
        "backend.services.integrations.google_drive_service.GoogleDriveService", return_value=drive
    ):
        result = await service._upload_to_drive(
            conn, 42, "Example", "passport", b"PDF", "passport.pdf"
        )
    assert result["success"] is True
    assert service._resolve_oauth_folder.await_args_list[0].args == (
        drive,
        "42_Example",
        "people-root",
    )
    operations = [(call.args[0], call.args[1:]) for call in conn.execute.await_args_list]
    assert "pg_advisory_lock" in operations[0][0]
    assert "UPDATE clients" in operations[1][0]
    assert operations[1][1] == ("client-root", 42)
    assert "pg_advisory_unlock" in operations[2][0]
    assert drive.upload_file_to_folder.await_args.kwargs["folder_id"] == "profile-folder"


@pytest.mark.asyncio
async def test_portal_final_delivery_is_locked_and_refuses_client_soft_delete():
    service, conn = _make_service_with_fetchrow(row=None)
    conn.fetchrow.side_effect = [{"id": 19}, None]
    with pytest.raises(HTTPException) as error:
        await service.soft_delete_document(
            1, 19, current_user={"client_id": 1, "email": "client@example.test"}
        )
    assert error.value.status_code == 409
    lock, write = conn.fetchrow.await_args_list
    assert "FOR UPDATE" in lock.args[0] and lock.args[1:] == (19, 1)
    assert "NOT EXISTS (SELECT 1 FROM practice_delivery_slots" in write.args[0]
    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_notice_html_body_escapes_values_from_the_client_and_the_form() -> None:
    markup_type = '<a href="https://example.invalid/x">open</a>'
    markup_name = "Zz <b>Client</b> & Co"
    markup_file = "<img src=x>.pdf"
    service, _conn = _make_service_with_fetchrow(
        {"full_name": markup_name, "assigned_to": "lead@example.com"}
    )
    notice = MagicMock()
    notice.send_document_notification = AsyncMock()

    await service._notify_lead_about_document(
        client_id=1,
        document_name=markup_file,
        document_type=markup_type,
        expiry_date="2030-01-01",
        drive_url="https://example.invalid/<s>",
        gate_notice_adapter=notice,
    )

    sent = notice.send_document_notification.call_args.kwargs
    html_body = sent["html_body"]
    for raw in ("<a ", "<b>", "<img", "<s>"):
        assert raw not in html_body
    assert "&lt;img src=x&gt;.pdf" in html_body
    assert "&lt;b&gt;Client&lt;/b&gt; &amp; Co" in html_body
    assert "&lt;A " in html_body
    assert "<br>" in html_body
    assert "\n" not in sent["subject"]


@pytest.mark.asyncio
async def test_notice_subject_carries_no_line_break_from_the_client_name() -> None:
    service, _conn = _make_service_with_fetchrow(
        {"full_name": "Zz Client\r\nBcc: other@example.com", "assigned_to": "lead@example.com"}
    )
    notice = MagicMock()
    notice.send_document_notification = AsyncMock()

    await service._notify_lead_about_document(
        client_id=1,
        document_name="passport.pdf",
        document_type="passport",
        gate_notice_adapter=notice,
    )

    subject = notice.send_document_notification.call_args.kwargs["subject"]
    assert "\n" not in subject and "\r" not in subject
    assert subject.startswith("📄 New Document Uploaded - Zz Client")


@pytest.mark.asyncio
async def test_notice_plain_text_keeps_values_as_written() -> None:
    service, _conn = _make_service_with_fetchrow(
        {"full_name": "Zz <Client>", "assigned_to": "lead@example.com"}
    )
    zoho = MagicMock()
    zoho.send_email = AsyncMock()

    with (
        patch.dict("os.environ", {"INTERNAL_EMAIL_API_URL": "http://127.0.0.1:9/x"}),
        patch("httpx.AsyncClient.post", AsyncMock(side_effect=RuntimeError("down"))),
        patch(
            "backend.services.integrations.zoho_email_service.ZohoEmailService",
            return_value=zoho,
        ),
    ):
        await service._notify_lead_about_document(
            client_id=1, document_name="a&b.pdf", document_type="passport"
        )

    text_body = zoho.send_email.call_args.kwargs["body"]
    assert "Zz <Client>" in text_body and "a&b.pdf" in text_body


@pytest.mark.asyncio
async def test_vault_stops_before_storage_when_a_voa_case_has_been_delivered() -> None:
    from backend.services.garuda_ops.adapters_pg import CREATED_BY_GARUDA

    service, conn = _make_service_with_fetchrow(None)
    conn.fetchrow.side_effect = [None, {"id": 17, "created_by": CREATED_BY_GARUDA}]
    conn.fetch.return_value = [
        {
            "id": 17,
            "status": "on_process",
            "practice_type_code": "visa_b1_voa",
            "case_type": "issuance",
            "stage": "delivered",
        }
    ]
    service._upload_to_drive = AsyncMock()
    with pytest.raises(ValueError, match="Practice not found or not accessible"):
        await service.upload_document(
            client_id=42,
            file_content=b"%PDF-1.4 synthetic",
            file_name="sample.pdf",
            document_type="passport",
            mime_type="application/pdf",
            practice_id=17,
            current_user={"client_id": 42, "email": "test@example.invalid"},
        )
    service._upload_to_drive.assert_not_awaited()
