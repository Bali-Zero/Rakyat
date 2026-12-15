"""be-crm-h43 (owner decision Q26, 2026-12-15): a malformed document expiry
date is refused, never stored as no-expiry.

A document ``expiry_date`` that is not ``YYYY-MM-DD`` — or is refused by
``validate_client_document_date`` — gets a 422 with code
``invalid_expiry_date`` at every single-document door (create, PATCH, client
upload, company upload); the submitted value is never echoed back. The bulk
door fails only the offending item and still inserts every valid one.
``None``/``""`` keep meaning "no expiry" (stored as NULL). Direct handler
calls with mocked pool; invented values only.
"""

import json
from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import BackgroundTasks, HTTPException

from backend.app.routers.crm_enhanced import DocumentCreate, DocumentUpdate

MODULE = "backend.app.routers.crm_enhanced_documents"
ADMIN = {"id": "user-zz-1", "email": "staff@example.test", "role": "admin"}

MALFORMED = ["31/12/2027", "2027-13-01", "abc", "not-a-date"]
OUT_OF_RANGE = ["0001-01-01", "9999-12-31"]  # refused by validate_client_document_date
INVALID = MALFORMED + OUT_OF_RANGE


class _Tx:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False


def _pool(conn=None):
    conn = conn or AsyncMock()
    acquire_cm = MagicMock()
    acquire_cm.__aenter__ = AsyncMock(return_value=conn)
    acquire_cm.__aexit__ = AsyncMock(return_value=False)
    pool = MagicMock()
    pool.acquire = MagicMock(return_value=acquire_cm)
    conn.transaction = MagicMock(return_value=_Tx())
    pool._mock_conn = conn
    return pool


def _assert_422(exc_info, submitted):
    assert exc_info.value.status_code == 422
    detail = exc_info.value.detail
    assert detail["code"] == "invalid_expiry_date"
    assert detail["field"] == "expiry_date"
    assert submitted not in json.dumps(detail)


@pytest.fixture(autouse=True)
def _physical_drive_roots(monkeypatch):
    from backend.app.core.config import settings

    monkeypatch.setattr(settings, "gdrive_individuals_folder_id", "individuals")
    monkeypatch.setattr(settings, "gdrive_companies_folder_id", "companies")


# ============================================================
# The shared helper
# ============================================================


@pytest.mark.parametrize("empty", [None, "", "   "], ids=["none", "empty", "blank"])
def test_parse_expiry_or_422_none_or_blank_means_no_expiry(empty):
    from backend.app.routers.crm_enhanced_documents import _parse_expiry_or_422

    assert _parse_expiry_or_422(empty) is None


def test_parse_expiry_or_422_accepts_iso_date():
    from backend.app.routers.crm_enhanced_documents import _parse_expiry_or_422

    assert _parse_expiry_or_422("2027-12-31") == date(2027, 12, 31)


@pytest.mark.parametrize("bad", INVALID)
def test_parse_expiry_or_422_refuses_anything_else(bad):
    from backend.app.routers.crm_enhanced_documents import _parse_expiry_or_422

    with pytest.raises(HTTPException) as exc_info:
        _parse_expiry_or_422(bad)
    _assert_422(exc_info, bad)


# ============================================================
# create_document
# ============================================================


def _mock_create_payload(expiry):
    # A MagicMock, not the pydantic model: the request validator already
    # refuses out-of-range dates before the door, and the door itself must
    # refuse them too.
    data = MagicMock()
    data.document_type = "passport"
    data.document_category = "immigration"
    data.file_name = "zz-pass.pdf"
    data.file_id = None
    data.file_url = None
    data.google_drive_file_url = None
    data.expiry_date = expiry
    data.notes = None
    data.family_member_id = None
    data.practice_id = None
    return data


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", INVALID)
async def test_create_document_refuses_malformed_expiry_before_insert(bad):
    from backend.app.routers.crm_enhanced_documents import create_document

    pool = _pool()
    with (
        patch(f"{MODULE}.verify_client_access", new=AsyncMock()),
        pytest.raises(HTTPException) as exc_info,
    ):
        await create_document(
            client_id=1,
            data=_mock_create_payload(bad),
            background_tasks=MagicMock(),
            pool=pool,
            current_user=ADMIN,
        )
    _assert_422(exc_info, bad)
    pool._mock_conn.fetchval.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("empty", [None, ""], ids=["none", "empty"])
async def test_create_document_none_or_empty_stores_null(empty):
    from backend.app.routers.crm_enhanced_documents import create_document

    pool = _pool()
    pool._mock_conn.fetchval.return_value = 42
    with (
        patch(f"{MODULE}.verify_client_access", new=AsyncMock()),
        patch(f"{MODULE}.invalidate_cache", new=AsyncMock()),
        patch(
            "backend.services.portal.portal_notification_service.PortalNotificationService",
            side_effect=Exception("skip"),
        ),
    ):
        result = await create_document(
            client_id=1,
            data=DocumentCreate(document_type="passport", expiry_date=empty),
            background_tasks=MagicMock(),
            pool=pool,
            current_user=ADMIN,
        )
    assert result["success"] is True
    insert = pool._mock_conn.fetchval.await_args
    assert insert.args[8] is None  # expiry_date binding


@pytest.mark.asyncio
async def test_create_document_iso_expiry_is_stored():
    from backend.app.routers.crm_enhanced_documents import create_document

    pool = _pool()
    pool._mock_conn.fetchval.return_value = 42
    with (
        patch(f"{MODULE}.verify_client_access", new=AsyncMock()),
        patch(f"{MODULE}.invalidate_cache", new=AsyncMock()),
        patch(
            "backend.services.portal.portal_notification_service.PortalNotificationService",
            side_effect=Exception("skip"),
        ),
    ):
        result = await create_document(
            client_id=1,
            data=DocumentCreate(document_type="passport", expiry_date="2027-12-31"),
            background_tasks=MagicMock(),
            pool=pool,
            current_user=ADMIN,
        )
    assert result["success"] is True
    insert = pool._mock_conn.fetchval.await_args
    assert insert.args[8] == date(2027, 12, 31)


# ============================================================
# update_document (PATCH)
# ============================================================


async def _patch(pool, data):
    from backend.app.routers.crm_enhanced_documents import update_document

    with (
        patch(f"{MODULE}.verify_client_access", new=AsyncMock()),
        patch(f"{MODULE}.invalidate_cache", new=AsyncMock()),
    ):
        return await update_document(
            client_id=1, doc_id=10, data=data, pool=pool, current_user=ADMIN
        )


def _mock_update_payload(expiry):
    # MagicMock, not the pydantic model: the request validator already
    # refuses out-of-range dates before the door, and the door itself must
    # refuse them too.
    data = MagicMock()
    data.model_dump.return_value = {"expiry_date": expiry, "notes": "zz kept"}
    data.file_id = None
    return data


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", MALFORMED)
async def test_patch_refuses_malformed_expiry_and_writes_nothing(bad):
    pool = _pool()
    pool._mock_conn.execute.return_value = "UPDATE 1"
    with pytest.raises(HTTPException) as exc_info:
        await _patch(pool, DocumentUpdate(expiry_date=bad, notes="zz kept"))
    _assert_422(exc_info, bad)
    pool._mock_conn.execute.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", OUT_OF_RANGE)
async def test_patch_refuses_out_of_range_expiry_and_writes_nothing(bad):
    pool = _pool()
    pool._mock_conn.execute.return_value = "UPDATE 1"
    with pytest.raises(HTTPException) as exc_info:
        await _patch(pool, _mock_update_payload(bad))
    _assert_422(exc_info, bad)
    pool._mock_conn.execute.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("empty", [None, ""], ids=["null", "empty-string"])
async def test_patch_explicit_null_or_empty_still_clears(empty):
    pool = _pool()
    pool._mock_conn.execute.return_value = "UPDATE 1"
    result = await _patch(pool, DocumentUpdate(expiry_date=empty))
    assert result == {"success": True}
    sql, *args = pool._mock_conn.execute.await_args.args
    assert "expiry_date = $1" in sql
    assert args[0] is None


@pytest.mark.asyncio
async def test_patch_iso_expiry_is_stored():
    pool = _pool()
    pool._mock_conn.execute.return_value = "UPDATE 1"
    result = await _patch(pool, DocumentUpdate(expiry_date="2027-12-31"))
    assert result == {"success": True}
    sql, *args = pool._mock_conn.execute.await_args.args
    assert "expiry_date = $1" in sql
    assert args[0] == date(2027, 12, 31)


# ============================================================
# upload_document_base64 (client path, and the company mirror)
# ============================================================


def _upload_payload(expiry):
    from backend.app.routers.crm_enhanced_documents import DocumentUploadBase64

    return DocumentUploadBase64(
        file="ZmlsZQ==",
        file_name="zz-passport.pdf",
        document_type="passport",
        document_category="immigration",
        expiry_date=expiry,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", INVALID)
async def test_client_upload_refuses_malformed_expiry_before_any_work(bad):
    from backend.app.routers.crm_enhanced_documents import upload_document_base64

    pool = _pool()
    with pytest.raises(HTTPException) as exc_info:
        await upload_document_base64(
            client_id=1,
            data=_upload_payload(bad),
            pool=pool,
            current_user=ADMIN,
            background_tasks=BackgroundTasks(),
            access_already_verified=True,
        )
    _assert_422(exc_info, bad)
    # Refused before any DB or Drive work.
    pool.acquire.assert_not_called()


async def _client_upload(pool, expiry):
    from backend.app.routers.crm_enhanced_documents import upload_document_base64

    conn = pool._mock_conn
    conn.fetchrow.return_value = {
        "id": 1,
        "full_name": "ZZ Client",
        "google_drive_folder_id": "client-root-folder",
        "client_type": "individual",
        "phone": None,
        "phone_normalized": None,
        "whatsapp": None,
    }
    conn.fetchval.return_value = 55
    drive_service = AsyncMock()
    drive_service.get_file_metadata.return_value = {
        "id": "client-root-folder",
        "name": "Root",
        "mimeType": "application/vnd.google-apps.folder",
        "trashed": False,
        "parents": ["individuals"],
    }
    drive_service.resolve_canonical_folder.return_value = "immigration-folder"
    drive_service.upload_file_to_folder.return_value = {
        "id": "drive-file-1",
        "webViewLink": "https://drive.test/doc",
    }
    with (
        patch(f"{MODULE}.verify_client_access", new=AsyncMock()),
        patch(f"{MODULE}.invalidate_cache", new=AsyncMock()),
        patch(f"{MODULE}._active_duplicate_document_id", new=AsyncMock(return_value=None)),
        patch(f"{MODULE}._schedule_upload_ocr", new=MagicMock()),
        patch(f"{MODULE}.ServiceAccountDriveService", return_value=drive_service),
    ):
        return await upload_document_base64(
            client_id=1,
            data=_upload_payload(expiry),
            pool=pool,
            current_user=ADMIN,
            background_tasks=BackgroundTasks(),
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("expiry", "stored"),
    [(None, None), ("", None), ("2027-12-31", date(2027, 12, 31))],
    ids=["none", "empty", "iso"],
)
async def test_client_upload_stores_parsed_expiry(expiry, stored):
    pool = _pool()
    result = await _client_upload(pool, expiry)
    assert result["success"] is True
    insert = next(
        c for c in pool._mock_conn.fetchval.await_args_list if "INSERT INTO documents" in c.args[0]
    )
    # insert_args: (sql, …, notes $9, subfolder $10, expiry_date $11, …)
    assert insert.args[10] == stored


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", INVALID)
async def test_company_upload_refuses_malformed_expiry_before_any_work(bad):
    from backend.app.routers.crm_enhanced_documents import (
        CompanyDocumentUploadBase64,
        _upload_company_document_impl,
    )

    pool = _pool()
    with pytest.raises(HTTPException) as exc_info:
        await _upload_company_document_impl(
            company_ref=5,
            data=CompanyDocumentUploadBase64(
                file="ZmlsZQ==",
                file_name="zz-nib.pdf",
                document_type="nib",
                expiry_date=bad,
            ),
            pool=pool,
            current_user=ADMIN,
        )
    _assert_422(exc_info, bad)
    pool.acquire.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("expiry", "stored"),
    [(None, None), ("", None), ("2027-12-31", date(2027, 12, 31))],
    ids=["none", "empty", "iso"],
)
async def test_company_upload_stores_parsed_expiry(expiry, stored):
    from backend.app.routers.crm_enhanced_documents import (
        CompanyDocumentUploadBase64,
        _upload_company_document_impl,
    )

    pool = _pool()
    conn = pool._mock_conn
    conn.fetchrow.side_effect = [
        {
            "id": 5,
            "uuid": "00000000-0000-0000-0000-000000000005",
            "company_name": "ZZ Co",
            "google_drive_folder_id": "co-root",
            "status": "active",
        },
        {"id": 5, "status": "active"},  # FOR SHARE recheck inside the TX
    ]
    conn.fetch.return_value = [{"column_name": name} for name in ("expiry_date",)]
    conn.fetchval.side_effect = [None, 77]  # no duplicate by file id, then INSERT id
    drive_service = AsyncMock()
    drive_service.resolve_canonical_folder.return_value = "co-folder"
    drive_service.upload_file_to_folder.return_value = {
        "id": "drive-file-9",
        "webViewLink": "https://drive.test/co-doc",
        "size": "2048",
    }
    with (
        patch(f"{MODULE}.invalidate_cache", new=AsyncMock()),
        patch(f"{MODULE}.ServiceAccountDriveService", return_value=drive_service),
    ):
        result = await _upload_company_document_impl(
            company_ref=5,
            data=CompanyDocumentUploadBase64(
                file="ZmlsZQ==",
                file_name="zz-nib.pdf",
                document_type="nib",
                expiry_date=expiry,
            ),
            pool=pool,
            current_user=ADMIN,
        )
    assert result["success"] is True
    insert = next(
        c for c in conn.fetchval.await_args_list if "INSERT INTO company_documents" in c.args[0]
    )
    sql = insert.args[0]
    columns = sql.split("(", 1)[1].split(")", 1)[0].split(",")
    columns = [c.strip() for c in columns]
    bound = dict(zip(columns, insert.args[1:], strict=True))
    if expiry is None:
        # Absent key: the INSERT does not name the column at all.
        assert "expiry_date" not in columns
    else:
        # "" clears to NULL; an ISO date is stored parsed.
        assert bound["expiry_date"] == stored


# ============================================================
# create_documents_bulk: one bad item, not a refused batch
# ============================================================


def _bulk_doc(file_name, expiry):
    doc = MagicMock()
    doc.document_type = "passport"
    doc.document_category = "immigration"
    doc.file_name = file_name
    doc.file_id = None
    doc.file_url = None
    doc.google_drive_file_url = None
    doc.expiry_date = expiry
    doc.notes = None
    doc.family_member_id = None
    doc.practice_id = None
    return doc


@pytest.mark.asyncio
async def test_bulk_invalid_expiry_fails_only_that_item():
    from backend.app.routers.crm_enhanced_documents import create_documents_bulk

    pool = _pool()
    conn = pool._mock_conn
    conn.fetchval.side_effect = [101, 103]
    documents = [
        _bulk_doc("zz-one.pdf", "2027-12-31"),
        _bulk_doc("zz-two.pdf", "31/12/2027"),
        _bulk_doc("zz-three.pdf", None),
    ]
    with (
        patch(f"{MODULE}.verify_client_access", new=AsyncMock()),
        patch(f"{MODULE}.invalidate_cache", new=AsyncMock()),
        patch(f"{MODULE}._schedule_upload_ocr", new=MagicMock()),
    ):
        result = await create_documents_bulk(
            client_id=1,
            documents=documents,
            background_tasks=BackgroundTasks(),
            pool=pool,
            current_user=ADMIN,
        )

    assert result["success"] is True
    assert result["inserted"] == 2
    assert result["failed"] == 1
    assert result["failures"] == [
        {"index": 1, "error_type": "invalid_expiry_date", "reason": "invalid_expiry_date"}
    ]
    assert "31/12/2027" not in json.dumps(result)

    inserts = [c for c in conn.fetchval.await_args_list if "INSERT INTO documents" in c.args[0]]
    assert len(inserts) == 2
    # Nothing was stored for the malformed middle item.
    assert all(c.args[4] != "zz-two.pdf" for c in inserts)
    # Items 1 and 3 keep their parsed expiry (NULL for the absent one).
    assert inserts[0].args[8] == date(2027, 12, 31)
    assert inserts[1].args[8] is None
