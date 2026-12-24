"""Base64 upload 500s must carry no client or company data in logs or response details.

``upload_document_base64`` logs only a fixed message, ``id_fact(client_id)`` and
``error_word(e)`` when root-folder creation, the Drive upload or the database
INSERT fails, and answers 500 with a fixed detail: Drive/DB errors on folder
creation can carry the client's folder name, and asyncpg exception text appends
DETAIL with the failing row (file name, notes). The company route follows the same rule.
"""

import logging
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import BackgroundTasks, HTTPException

ROUTER_LOGGER = "backend.app.routers.crm_enhanced_documents"

FOLDER_MARKER = "zz-marker-folder"
DRIVE_MARKER = "zz-marker-drive"
FILE_MARKER = "zz-marker-file.pdf"
NOTE_MARKER = "zz-marker-note"
DB_MARKER = f"Failing row contains ({FILE_MARKER}, {NOTE_MARKER})"
_MARKERS = (FOLDER_MARKER, DRIVE_MARKER, FILE_MARKER, NOTE_MARKER)

CLIENT_ID = 42
COMPANY_ID = 5


def _client_row(*, root_folder_id="root-folder"):
    return {
        "id": CLIENT_ID,
        "full_name": FOLDER_MARKER,
        "google_drive_folder_id": root_folder_id,
        "client_type": "individual",
        "phone": None,
        "phone_normalized": None,
        "whatsapp": None,
    }


def _drive():
    drive = AsyncMock()
    drive.get_file_metadata.return_value = {
        "id": "root-folder",
        "name": "Root",
        "mimeType": "application/vnd.google-apps.folder",
        "trashed": False,
        "parents": ["individuals"],
    }
    drive.resolve_canonical_folder.return_value = "profile-folder"
    drive.upload_file_to_folder.return_value = {
        "id": "drive-file",
        "webViewLink": "https://drive.test/doc",
    }
    return drive


async def _upload(pool, drive, current_user, *, file_name="plain.pdf", notes=None):
    from backend.app.routers.crm_enhanced_documents import (
        DocumentUploadBase64,
        upload_document_base64,
    )

    with (
        patch("backend.app.core.config.settings.gdrive_individuals_folder_id", "individuals"),
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch("backend.app.routers.crm_enhanced_documents.invalidate_cache", new=AsyncMock()),
        patch(
            "backend.app.routers.crm_enhanced_documents.ServiceAccountDriveService",
            return_value=drive,
        ),
    ):
        return await upload_document_base64(
            client_id=CLIENT_ID,
            data=DocumentUploadBase64(
                file="ZmlsZQ==",
                file_name=file_name,
                document_type="passport",
                document_category="personal",
                notes=notes,
            ),
            pool=pool,
            current_user=current_user,
            background_tasks=BackgroundTasks(),
        )


def _router_records(caplog):
    return [r for r in caplog.records if r.name == ROUTER_LOGGER]


def _assert_single_closed_error_record(records, subject_id=CLIENT_ID):
    error_records = [r for r in records if r.levelno == logging.ERROR]
    assert len(error_records) == 1
    for record in records:
        text = record.getMessage()
        args = record.args if isinstance(record.args, tuple) else (record.args,)
        for value in args:
            text += " " + str(value)
        if record.exc_text:
            text += " " + record.exc_text
        for marker in _MARKERS:
            assert marker not in text, f"{marker!r} leaked into a log record: {text}"
        assert record.exc_info is None
    assert error_records[0].args == (str(subject_id), "other")


def _assert_fixed_500(exc_info, expected_detail, cause_type):
    assert exc_info.value.status_code == 500
    assert exc_info.value.detail == expected_detail
    for marker in _MARKERS:
        assert marker not in str(exc_info.value.detail)
    assert isinstance(exc_info.value.__cause__, cause_type)


@pytest.mark.asyncio
async def test_root_folder_failure_carries_no_client_data(mock_db_pool, mock_current_user, caplog):
    conn = mock_db_pool._mock_conn
    conn.fetchrow.return_value = _client_row(root_folder_id=None)
    conn.fetchval.return_value = None
    drive = _drive()
    drive.ensure_client_folder.side_effect = RuntimeError(
        f"Drive create failed for folder {FOLDER_MARKER}"
    )

    with (
        caplog.at_level(logging.DEBUG, ROUTER_LOGGER),
        pytest.raises(HTTPException) as exc_info,
    ):
        await _upload(mock_db_pool, drive, mock_current_user)

    _assert_fixed_500(exc_info, "Failed to create root folder", RuntimeError)
    _assert_single_closed_error_record(_router_records(caplog))


@pytest.mark.asyncio
async def test_drive_upload_failure_carries_no_client_data(mock_db_pool, mock_current_user, caplog):
    conn = mock_db_pool._mock_conn
    conn.fetchrow.return_value = _client_row()
    conn.fetchval.return_value = None
    drive = _drive()
    drive.upload_file_to_folder.side_effect = RuntimeError(
        f"Drive upload failed for {DRIVE_MARKER}"
    )

    with (
        caplog.at_level(logging.DEBUG, ROUTER_LOGGER),
        pytest.raises(HTTPException) as exc_info,
    ):
        await _upload(mock_db_pool, drive, mock_current_user)

    _assert_fixed_500(exc_info, "Failed to upload to drive", RuntimeError)
    _assert_single_closed_error_record(_router_records(caplog))


@pytest.mark.asyncio
async def test_insert_failure_carries_no_failing_row_data(mock_db_pool, mock_current_user, caplog):
    conn = mock_db_pool._mock_conn
    conn.fetchrow.return_value = _client_row()

    async def fetchval(sql, *args):
        if "INSERT INTO documents" in sql:
            raise RuntimeError(DB_MARKER)
        return None

    conn.fetchval.side_effect = fetchval
    drive = _drive()

    with (
        caplog.at_level(logging.DEBUG, ROUTER_LOGGER),
        pytest.raises(HTTPException) as exc_info,
    ):
        await _upload(
            mock_db_pool,
            drive,
            mock_current_user,
            file_name=FILE_MARKER,
            notes=NOTE_MARKER,
        )

    _assert_fixed_500(exc_info, "Upload failed", RuntimeError)
    _assert_single_closed_error_record(_router_records(caplog))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("root_folder_id", "failing_step", "detail"),
    [
        (None, "ensure_company_folder", "Failed to create company root folder"),
        ("company-root", "upload_file_to_folder", "Failed to upload to drive"),
    ],
)
async def test_company_upload_failures_carry_no_company_data(
    mock_db_pool, caplog, root_folder_id, failing_step, detail
):
    from backend.app.routers.crm_enhanced_documents import (
        CompanyDocumentUploadBase64,
        _upload_company_document_impl,
    )

    mock_db_pool._mock_conn.fetchrow.return_value = {
        "id": COMPANY_ID,
        "uuid": "00000000-0000-0000-0000-000000000005",
        "company_name": FOLDER_MARKER,
        "google_drive_folder_id": root_folder_id,
        "status": "active",
    }
    drive = _drive()
    getattr(drive, failing_step).side_effect = RuntimeError(
        f"Drive failed for {FOLDER_MARKER} {DRIVE_MARKER} {FILE_MARKER}"
    )

    with (
        caplog.at_level(logging.DEBUG, ROUTER_LOGGER),
        patch(
            "backend.app.routers.crm_enhanced_documents._company_documents_columns",
            new=AsyncMock(return_value={"client_visible"}),
        ),
        patch(
            "backend.app.routers.crm_enhanced_documents.ServiceAccountDriveService",
            return_value=drive,
        ),
        pytest.raises(HTTPException) as exc_info,
    ):
        await _upload_company_document_impl(
            company_ref=COMPANY_ID,
            data=CompanyDocumentUploadBase64(
                file="ZmlsZQ==", file_name=FILE_MARKER, document_type="nib"
            ),
            pool=mock_db_pool,
            current_user={"email": "zz-admin@example.com", "role": "admin"},
        )

    _assert_fixed_500(exc_info, detail, RuntimeError)
    _assert_single_closed_error_record(_router_records(caplog), COMPANY_ID)


@pytest.mark.asyncio
async def test_a_visibility_event_that_fails_logs_no_row_data(mock_db_pool, caplog):
    from backend.app.routers.crm_enhanced_documents import _record_visibility_timeline_event

    mock_db_pool._mock_conn.execute.side_effect = RuntimeError(DB_MARKER)
    with caplog.at_level(logging.DEBUG, ROUTER_LOGGER):
        await _record_visibility_timeline_event(
            mock_db_pool, CLIENT_ID, 7, True, False, {"role": "admin", "user_id": "1"}
        )

    (record,) = _router_records(caplog)
    assert record.args == (7, "other")
