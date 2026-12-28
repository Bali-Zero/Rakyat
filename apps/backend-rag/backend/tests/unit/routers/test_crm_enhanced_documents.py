"""
Unit tests for backend/app/routers/crm_enhanced_documents.py
Covers: get_client_documents, create_document, create_documents_bulk,
update_document, archive_document, get_document_categories,
get_client_ocr_status, extract_visa_data, upload_document_base64,
delete_document.
Direct function calls with mocked dependencies; the only TestClient is
extract_visa_data's, because its body contract is FastAPI request validation.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

# ============================================================
# FIXTURES
# ============================================================


@pytest.fixture(autouse=True)
def _physical_drive_roots(monkeypatch):
    from backend.app.core.config import settings

    monkeypatch.setattr(settings, "gdrive_individuals_folder_id", "individuals")
    monkeypatch.setattr(settings, "gdrive_companies_folder_id", "companies")


class _Tx:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False


@pytest.fixture
def mock_db_pool():
    pool = MagicMock()
    conn = AsyncMock()
    acquire_cm = MagicMock()
    acquire_cm.__aenter__ = AsyncMock(return_value=conn)
    acquire_cm.__aexit__ = AsyncMock(return_value=False)
    pool.acquire = MagicMock(return_value=acquire_cm)
    # conn.transaction() must be an async CM, not a coroutine (the document
    # INSERT commits inside a TX since round-12 F12 gap 3).
    conn.transaction = MagicMock(return_value=_Tx())
    pool._mock_conn = conn
    return pool


@pytest.fixture(autouse=True)
def _no_duplicate_on_upload():
    """The upload's PR 2a dedup lookup answers "no duplicate" here, so these
    tests keep their own fetchval sequences; test_crm_upload_dedup.py covers it."""
    with patch(
        "backend.app.routers.crm_enhanced_documents._active_duplicate_document_id",
        new=AsyncMock(return_value=None),
    ):
        yield


@pytest.fixture
def mock_current_user():
    return {
        "id": "user-uuid-123",
        "email": "zero@balizero.com",
        "role": "admin",
        "full_name": "Test Admin",
    }


# ============================================================
# request-model date validation
# ============================================================


@pytest.mark.parametrize("invalid", ["0001-01-01", "9999-12-31"])
def test_document_request_models_reject_dates_outside_supported_range(invalid):
    from pydantic import ValidationError

    from backend.app.routers.crm_enhanced import DocumentCreate, DocumentUpdate

    with pytest.raises(ValidationError, match="1900-01-01"):
        DocumentCreate(document_type="passport", expiry_date=invalid)
    with pytest.raises(ValidationError, match="1900-01-01"):
        DocumentUpdate(expiry_date=invalid)


def test_document_request_models_accept_normal_expiry_date():
    from backend.app.routers.crm_enhanced import DocumentCreate, DocumentUpdate

    assert (
        DocumentCreate(document_type="passport", expiry_date="2030-01-01").expiry_date
        == "2030-01-01"
    )
    assert DocumentUpdate(expiry_date="2030-01-01").expiry_date == "2030-01-01"


# ============================================================
# get_client_documents
# ============================================================


@pytest.mark.asyncio
async def test_get_client_documents_success(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_enhanced_documents import get_client_documents

    doc_row = MagicMock()
    doc_row.__iter__ = MagicMock(
        return_value=iter(
            [
                ("id", 1),
                ("document_type", "passport"),
                ("file_name", "pass.pdf"),
            ]
        )
    )
    doc_row.keys = MagicMock(return_value=["id", "document_type", "file_name"])
    doc_row.__getitem__ = lambda self, k: {
        "id": 1,
        "document_type": "passport",
        "file_name": "pass.pdf",
    }[k]

    # Use a simple dict list since dict(d) is called
    mock_db_pool._mock_conn.fetch.return_value = [
        {"id": 1, "document_type": "passport", "file_name": "pass.pdf"},
    ]

    with patch(
        "backend.app.routers.crm_enhanced_documents.verify_client_access",
        new=AsyncMock(),
    ):
        result = await get_client_documents(
            client_id=1,
            pool=mock_db_pool,
            current_user=mock_current_user,
        )

    assert isinstance(result, list)
    assert len(result) == 1


@pytest.mark.asyncio
async def test_get_client_documents_with_category(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_enhanced_documents import get_client_documents

    mock_db_pool._mock_conn.fetch.return_value = []

    with patch(
        "backend.app.routers.crm_enhanced_documents.verify_client_access",
        new=AsyncMock(),
    ):
        result = await get_client_documents(
            client_id=1,
            category="immigration",
            include_archived=True,
            pool=mock_db_pool,
            current_user=mock_current_user,
        )

    assert result == []


# ============================================================
# create_document
# ============================================================


@pytest.mark.asyncio
async def test_create_document_success(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_enhanced_documents import create_document

    mock_doc_create = MagicMock()
    mock_doc_create.document_type = "passport"
    mock_doc_create.document_category = "immigration"
    mock_doc_create.file_name = "pass.pdf"
    mock_doc_create.file_id = "drive-file-id-123"
    mock_doc_create.file_url = "http://example.com/pass.pdf"
    mock_doc_create.google_drive_file_url = "http://drive.google.com/file"
    mock_doc_create.expiry_date = "2030-01-01"
    mock_doc_create.notes = "Test doc"
    mock_doc_create.family_member_id = None
    mock_doc_create.practice_id = None

    mock_db_pool._mock_conn.fetchval.return_value = 42
    mock_db_pool._mock_conn.execute.return_value = None

    background_tasks = MagicMock()

    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch(
            "backend.app.routers.crm_enhanced_documents.assert_drive_file_belongs_to_client",
            new=AsyncMock(),
        ) as mock_provenance,
        patch("backend.app.routers.crm_enhanced_documents.invalidate_cache", new=AsyncMock()),
        patch(
            "backend.app.routers.crm_enhanced_documents._dispatch_ocr_by_folder", new=AsyncMock()
        ),
        patch(
            "backend.services.portal.portal_notification_service.PortalNotificationService",
            side_effect=Exception("skip"),
        ),
    ):
        result = await create_document(
            client_id=1,
            data=mock_doc_create,
            background_tasks=background_tasks,
            pool=mock_db_pool,
            current_user=mock_current_user,
        )

    assert result["success"] is True
    assert result["id"] == 42
    assert result["ocr_triggered"] is True
    mock_provenance.assert_awaited_once_with("drive-file-id-123", 1, mock_db_pool._mock_conn)


@pytest.mark.asyncio
async def test_create_document_rejects_foreign_file_id(mock_db_pool, mock_current_user):
    """Guilt: a file_id that does not descend from THIS client's own Drive
    folder is refused before the row is ever inserted (PENDING-ARMS
    2026-08-01, "the registry is self-authorising for a caller who can WRITE")."""
    from backend.app.routers.crm_enhanced_documents import create_document

    mock_doc_create = MagicMock()
    mock_doc_create.document_type = "passport"
    mock_doc_create.document_category = "immigration"
    mock_doc_create.file_name = "pass.pdf"
    mock_doc_create.file_id = "someone-elses-file-id"
    mock_doc_create.file_url = None
    mock_doc_create.google_drive_file_url = None
    mock_doc_create.expiry_date = None
    mock_doc_create.notes = None
    mock_doc_create.family_member_id = None
    mock_doc_create.practice_id = None

    background_tasks = MagicMock()

    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch(
            "backend.app.routers.crm_enhanced_documents.assert_drive_file_belongs_to_client",
            new=AsyncMock(
                side_effect=HTTPException(
                    status_code=403, detail="Drive file is not in this client's own folder tree"
                )
            ),
        ),
    ):
        with pytest.raises(HTTPException) as exc_info:
            await create_document(
                client_id=1,
                data=mock_doc_create,
                background_tasks=background_tasks,
                pool=mock_db_pool,
                current_user=mock_current_user,
            )

    assert exc_info.value.status_code == 403
    # Never reached the INSERT — the row is never staged for a file that
    # failed provenance.
    mock_db_pool._mock_conn.fetchval.assert_not_called()


@pytest.mark.asyncio
async def test_create_document_no_file_id_no_ocr(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_enhanced_documents import create_document

    mock_doc_create = MagicMock()
    mock_doc_create.document_type = "other"
    mock_doc_create.document_category = None
    mock_doc_create.file_name = "doc.pdf"
    mock_doc_create.file_id = None
    mock_doc_create.file_url = None
    mock_doc_create.google_drive_file_url = None
    mock_doc_create.expiry_date = None
    mock_doc_create.notes = None
    mock_doc_create.family_member_id = None
    mock_doc_create.practice_id = None

    mock_db_pool._mock_conn.fetchval.return_value = 43

    background_tasks = MagicMock()

    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch("backend.app.routers.crm_enhanced_documents.invalidate_cache", new=AsyncMock()),
        patch(
            "backend.services.portal.portal_notification_service.PortalNotificationService",
            side_effect=Exception("skip"),
        ),
    ):
        result = await create_document(
            client_id=1,
            data=mock_doc_create,
            background_tasks=background_tasks,
            pool=mock_db_pool,
            current_user=mock_current_user,
        )

    assert result["success"] is True
    assert result["ocr_triggered"] is False


# ============================================================
# create_documents_bulk
# ============================================================


@pytest.mark.asyncio
async def test_create_documents_bulk_success(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_enhanced_documents import create_documents_bulk

    doc1 = MagicMock()
    doc1.document_type = "passport"
    doc1.document_category = "immigration"
    doc1.file_name = "pass.pdf"
    doc1.file_id = "file-1"
    doc1.file_url = None
    doc1.google_drive_file_url = None
    doc1.expiry_date = "2030-01-01"
    doc1.notes = None
    doc1.family_member_id = None
    doc1.practice_id = None

    mock_db_pool._mock_conn.fetchval.return_value = 100
    mock_db_pool._mock_conn.execute.return_value = None

    # Mock transaction context manager
    tx_cm = MagicMock()
    tx_cm.__aenter__ = AsyncMock()
    tx_cm.__aexit__ = AsyncMock(return_value=False)
    mock_db_pool._mock_conn.transaction = MagicMock(return_value=tx_cm)

    background_tasks = MagicMock()

    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch(
            "backend.app.routers.crm_enhanced_documents.assert_drive_file_belongs_to_client",
            new=AsyncMock(),
        ) as mock_provenance,
        patch("backend.app.routers.crm_enhanced_documents.invalidate_cache", new=AsyncMock()),
        patch(
            "backend.app.routers.crm_enhanced_documents._dispatch_ocr_by_folder", new=AsyncMock()
        ),
    ):
        result = await create_documents_bulk(
            client_id=1,
            documents=[doc1],
            background_tasks=background_tasks,
            pool=mock_db_pool,
            current_user=mock_current_user,
        )

    assert result["success"] is True
    assert result["inserted"] == 1
    mock_provenance.assert_awaited_once_with("file-1", 1, mock_db_pool._mock_conn)


@pytest.mark.asyncio
async def test_create_documents_bulk_rejects_foreign_file_id_as_per_item_failure(
    mock_db_pool, mock_current_user
):
    """Guilt: a foreign file_id degrades that ONE item to the batch's existing
    failed_count/continue-on-error semantics, rather than aborting the whole
    request — matches every other per-item failure in this endpoint."""
    from backend.app.routers.crm_enhanced_documents import create_documents_bulk

    doc1 = MagicMock()
    doc1.document_type = "passport"
    doc1.document_category = "immigration"
    doc1.file_name = "pass.pdf"
    doc1.file_id = "someone-elses-file-id"
    doc1.file_url = None
    doc1.google_drive_file_url = None
    doc1.expiry_date = None
    doc1.notes = None
    doc1.family_member_id = None
    doc1.practice_id = None

    tx_cm = MagicMock()
    tx_cm.__aenter__ = AsyncMock()
    tx_cm.__aexit__ = AsyncMock(return_value=False)
    mock_db_pool._mock_conn.transaction = MagicMock(return_value=tx_cm)

    background_tasks = MagicMock()

    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch(
            "backend.app.routers.crm_enhanced_documents.assert_drive_file_belongs_to_client",
            new=AsyncMock(
                side_effect=HTTPException(status_code=403, detail="not in this client's tree")
            ),
        ),
    ):
        result = await create_documents_bulk(
            client_id=1,
            documents=[doc1],
            background_tasks=background_tasks,
            pool=mock_db_pool,
            current_user=mock_current_user,
        )

    assert result["success"] is True
    assert result["inserted"] == 0
    assert result["failed"] == 1
    mock_db_pool._mock_conn.fetchval.assert_not_called()


@pytest.mark.asyncio
async def test_create_documents_bulk_empty(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_enhanced_documents import create_documents_bulk

    background_tasks = MagicMock()

    with pytest.raises(HTTPException) as exc_info:
        await create_documents_bulk(
            client_id=1,
            documents=[],
            background_tasks=background_tasks,
            pool=mock_db_pool,
            current_user=mock_current_user,
        )
    assert exc_info.value.status_code == 400


@pytest.mark.asyncio
async def test_create_documents_bulk_too_many(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_enhanced_documents import create_documents_bulk

    docs = [MagicMock() for _ in range(101)]
    background_tasks = MagicMock()

    with pytest.raises(HTTPException) as exc_info:
        await create_documents_bulk(
            client_id=1,
            documents=docs,
            background_tasks=background_tasks,
            pool=mock_db_pool,
            current_user=mock_current_user,
        )
    assert exc_info.value.status_code == 400
    assert "100" in str(exc_info.value.detail)


# ============================================================
# create_documents_bulk under PostgreSQL transaction semantics
# ============================================================


class _AbortedTransaction(Exception):
    """What PostgreSQL answers to any statement once the transaction aborted."""


class _PgFakeTx:
    """One (sub)transaction/savepoint of the fake connection."""

    def __init__(self, conn):
        self._conn = conn
        self.staged = []
        self.aborted = False

    async def __aenter__(self):
        self._conn._stack.append(self)
        return self

    async def __aexit__(self, exc_type, exc, tb):
        stack = self._conn._stack
        assert stack[-1] is self
        stack.pop()
        if exc_type is not None:
            # ROLLBACK TO SAVEPOINT: this tx's staged inserts die, and the
            # aborted state of the enclosing transaction clears.
            for tx in stack:
                tx.aborted = False
            return False
        if self.aborted:
            # COMMIT of an aborted transaction: PostgreSQL rolls it all back.
            self.staged.clear()
            if not stack:
                self._conn.events.append("rollback")
            return False
        if stack:
            stack[-1].staged.extend(self.staged)
        else:
            self._conn.committed.extend(self.staged)
            self._conn.events.append("commit")
        return False


class _PgFakeConn:
    """A connection whose transaction() models PostgreSQL: a failing statement
    aborts the whole transaction, later statements raise, a savepoint that
    exits with an exception rolls back only its own inserts, and the outer
    transaction commits what survived when it exits normally."""

    def __init__(self, *, failing_document_type):
        self._stack = []
        self.committed = []
        self.events = []
        self._next_id = 100
        self.failing_document_type = failing_document_type

    def transaction(self):
        return _PgFakeTx(self)

    def _check(self):
        if any(tx.aborted for tx in self._stack):
            raise _AbortedTransaction(
                "current transaction is aborted, commands ignored until end of transaction block"
            )

    def _statement_fails(self, error):
        for tx in self._stack:
            tx.aborted = True
        raise error

    async def fetchval(self, sql, *args):
        self._check()
        if "INSERT INTO documents" in sql:
            if args[1] == self.failing_document_type:
                self._statement_fails(ValueError("value too long for type character varying(100)"))
            doc_id = self._next_id
            self._next_id += 1
            self._stack[-1].staged.append(doc_id)
            return doc_id
        return None

    async def execute(self, sql, *args):
        self._check()
        return None


class _PgFakePool:
    def __init__(self, conn):
        self._conn = conn

    def acquire(self):
        conn = self._conn
        cm = MagicMock()
        cm.__aenter__ = AsyncMock(return_value=conn)
        cm.__aexit__ = AsyncMock(return_value=False)
        return cm


def _bulk_doc(document_type, file_id):
    doc = MagicMock()
    doc.document_type = document_type
    doc.document_category = "immigration"
    doc.file_name = f"{file_id}.pdf"
    doc.file_id = file_id
    doc.file_url = None
    doc.google_drive_file_url = None
    doc.expiry_date = None
    doc.notes = None
    doc.family_member_id = None
    doc.practice_id = None
    return doc


@pytest.mark.asyncio
async def test_create_documents_bulk_reports_only_the_documents_it_committed(mock_current_user):
    """The middle item violates a column limit: with real PostgreSQL semantics
    the items before and after it must still commit, the response must report
    exactly the committed ids, and OCR must be queued only for those ids and
    only after the commit."""
    too_long = "x" * 101  # documents.document_type is varchar(100)
    from backend.app.routers.crm_enhanced_documents import create_documents_bulk

    conn = _PgFakeConn(failing_document_type=too_long)
    pool = _PgFakePool(conn)
    documents = [
        _bulk_doc("passport", "file-a"),
        _bulk_doc(too_long, "file-b"),
        _bulk_doc("passport", "file-c"),
    ]

    ocr_for = []

    def _record_ocr(tasks, pool_, client_id, file_id, folder, name, document_id, document_type):
        conn.events.append(("ocr", document_id))
        ocr_for.append(document_id)

    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch(
            "backend.app.routers.crm_enhanced_documents.assert_drive_file_belongs_to_client",
            new=AsyncMock(),
        ),
        patch("backend.app.routers.crm_enhanced_documents.invalidate_cache", new=AsyncMock()),
        patch(
            "backend.app.routers.crm_enhanced_documents._schedule_upload_ocr",
            side_effect=_record_ocr,
        ),
    ):
        result = await create_documents_bulk(
            client_id=1,
            documents=documents,
            background_tasks=MagicMock(),
            pool=pool,
            current_user=mock_current_user,
        )

    assert result["success"] is True
    assert result["inserted"] == 2
    assert result["document_ids"] == [100, 101]
    assert result["failed"] == 1
    assert result.get("failures") == [{"index": 1, "error_type": "ValueError"}]
    assert sorted(ocr_for) == [100, 101]
    assert conn.committed == [100, 101]
    # OCR was scheduled only after the outer transaction committed.
    kinds = [e[0] if isinstance(e, tuple) else e for e in conn.events]
    assert "commit" in kinds
    commit_at = kinds.index("commit")
    ocr_events = [i for i, e in enumerate(conn.events) if isinstance(e, tuple)]
    assert ocr_events and all(commit_at < i for i in ocr_events)


# ============================================================
# update_document
# ============================================================


@pytest.mark.asyncio
async def test_update_document_success(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_enhanced_documents import update_document

    mock_update_data = MagicMock()
    mock_update_data.model_dump.return_value = {"notes": "Updated notes"}
    mock_update_data.file_id = None

    mock_db_pool._mock_conn.execute.return_value = "UPDATE 1"

    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch("backend.app.routers.crm_enhanced_documents.invalidate_cache", new=AsyncMock()),
    ):
        result = await update_document(
            client_id=1,
            doc_id=10,
            data=mock_update_data,
            pool=mock_db_pool,
            current_user=mock_current_user,
        )

    assert result["success"] is True


@pytest.mark.asyncio
async def test_update_document_not_found(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_enhanced_documents import update_document

    mock_update_data = MagicMock()
    mock_update_data.model_dump.return_value = {"notes": "test"}
    mock_update_data.file_id = None

    mock_db_pool._mock_conn.execute.return_value = "UPDATE 0"

    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch("backend.app.routers.crm_enhanced_documents.invalidate_cache", new=AsyncMock()),
        pytest.raises(HTTPException) as exc_info,
    ):
        await update_document(
            client_id=1,
            doc_id=999,
            data=mock_update_data,
            pool=mock_db_pool,
            current_user=mock_current_user,
        )
    assert exc_info.value.status_code == 404


# --- client_visible on PATCH ---------------------------------------------


def _patch_ctx():
    return (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch("backend.app.routers.crm_enhanced_documents.invalidate_cache", new=AsyncMock()),
    )


def _writes(conn, needle):
    return [c for c in conn.execute.call_args_list if needle in c.args[0]]


@pytest.mark.parametrize("role", ["Team Leader", "tax lead", " Supervisor ", "admin"])
@pytest.mark.asyncio
async def test_visibility_flip_allowed_roles_writes_and_records_timeline(mock_db_pool, role):
    from backend.app.routers.crm_enhanced import DocumentUpdate
    from backend.app.routers.crm_enhanced_documents import update_document

    conn = mock_db_pool._mock_conn
    conn.fetchrow.return_value = {"client_visible": True}
    conn.execute.return_value = "UPDATE 1"
    user = {"user_id": "u-1", "email": "someone@example.test", "role": role}

    p1, p2 = _patch_ctx()
    with p1, p2:
        result = await update_document(
            client_id=1,
            doc_id=10,
            data=DocumentUpdate(client_visible=False),
            pool=mock_db_pool,
            current_user=user,
        )

    assert result["success"] is True
    updates = _writes(conn, "UPDATE documents")
    assert len(updates) == 1 and updates[0].args[1] is False
    events = _writes(conn, "timeline_events")
    assert len(events) == 1
    sql, _client, _title, description = events[0].args
    assert "false" in sql.lower()  # staff-only entry, never client-visible
    assert "document_id=10" in description
    assert "true -> false" in description
    assert "user_id=u-1" in description
    assert f"role={role}" in description
    assert "someone@example.test" not in description


@pytest.mark.parametrize("role", ["Consultant", "Tax Manager", "Reception", "user", "", None])
@pytest.mark.asyncio
async def test_visibility_field_from_other_roles_is_403_and_writes_nothing(mock_db_pool, role):
    from backend.app.routers.crm_enhanced import DocumentUpdate
    from backend.app.routers.crm_enhanced_documents import update_document

    conn = mock_db_pool._mock_conn
    user = {"user_id": "u-2", "email": "someone@example.test", "role": role}

    p1, p2 = _patch_ctx()
    with p1, p2, pytest.raises(HTTPException) as exc_info:
        await update_document(
            client_id=1,
            doc_id=10,
            data=DocumentUpdate(client_visible=True, notes="x"),
            pool=mock_db_pool,
            current_user=user,
        )

    assert exc_info.value.status_code == 403
    conn.execute.assert_not_called()
    conn.fetchrow.assert_not_called()


@pytest.mark.asyncio
async def test_visibility_unchanged_value_records_no_timeline(mock_db_pool):
    from backend.app.routers.crm_enhanced import DocumentUpdate
    from backend.app.routers.crm_enhanced_documents import update_document

    conn = mock_db_pool._mock_conn
    conn.fetchrow.return_value = {"client_visible": False}
    conn.execute.return_value = "UPDATE 1"

    p1, p2 = _patch_ctx()
    with p1, p2:
        await update_document(
            client_id=1,
            doc_id=10,
            data=DocumentUpdate(client_visible=False),
            pool=mock_db_pool,
            current_user={"user_id": "u-1", "role": "Supervisor"},
        )

    assert _writes(conn, "timeline_events") == []


@pytest.mark.asyncio
async def test_patch_without_visibility_field_behaves_as_before_for_any_role(mock_db_pool):
    from backend.app.routers.crm_enhanced import DocumentUpdate
    from backend.app.routers.crm_enhanced_documents import update_document

    conn = mock_db_pool._mock_conn
    conn.execute.return_value = "UPDATE 1"

    p1, p2 = _patch_ctx()
    with p1, p2:
        result = await update_document(
            client_id=1,
            doc_id=10,
            data=DocumentUpdate(notes="n"),
            pool=mock_db_pool,
            current_user={"user_id": "u-3", "role": "Consultant"},
        )

    assert result["success"] is True
    assert "client_visible" not in _writes(conn, "UPDATE documents")[0].args[0]
    conn.fetchrow.assert_not_called()
    assert _writes(conn, "timeline_events") == []


@pytest.mark.asyncio
async def test_timeline_failure_does_not_undo_the_flip(mock_db_pool):
    from backend.app.routers.crm_enhanced import DocumentUpdate
    from backend.app.routers.crm_enhanced_documents import update_document

    conn = mock_db_pool._mock_conn
    conn.fetchrow.return_value = {"client_visible": True}

    async def _execute(sql, *args):
        if "timeline_events" in sql:
            raise RuntimeError("timeline down")
        return "UPDATE 1"

    conn.execute.side_effect = _execute

    p1, p2 = _patch_ctx()
    with p1, p2:
        result = await update_document(
            client_id=1,
            doc_id=10,
            data=DocumentUpdate(client_visible=False),
            pool=mock_db_pool,
            current_user={"user_id": "u-1", "role": "Team Leader"},
        )

    assert result["success"] is True


@pytest.mark.asyncio
async def test_update_document_no_fields(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_enhanced_documents import update_document

    mock_update_data = MagicMock()
    mock_update_data.model_dump.return_value = {}

    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        pytest.raises(HTTPException) as exc_info,
    ):
        await update_document(
            client_id=1,
            doc_id=10,
            data=mock_update_data,
            pool=mock_db_pool,
            current_user=mock_current_user,
        )
    assert exc_info.value.status_code == 400


@pytest.mark.asyncio
async def test_update_document_with_date_field(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_enhanced_documents import update_document

    mock_update_data = MagicMock()
    mock_update_data.model_dump.return_value = {"expiry_date": "2030-01-01"}
    mock_update_data.file_id = None

    mock_db_pool._mock_conn.execute.return_value = "UPDATE 1"

    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch("backend.app.routers.crm_enhanced_documents.invalidate_cache", new=AsyncMock()),
    ):
        result = await update_document(
            client_id=1,
            doc_id=10,
            data=mock_update_data,
            pool=mock_db_pool,
            current_user=mock_current_user,
        )

    assert result["success"] is True


@pytest.mark.asyncio
async def test_update_document_with_empty_date(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_enhanced_documents import update_document

    mock_update_data = MagicMock()
    mock_update_data.model_dump.return_value = {"expiry_date": "", "notes": "test"}
    mock_update_data.file_id = None

    mock_db_pool._mock_conn.execute.return_value = "UPDATE 1"

    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch("backend.app.routers.crm_enhanced_documents.invalidate_cache", new=AsyncMock()),
    ):
        result = await update_document(
            client_id=1,
            doc_id=10,
            data=mock_update_data,
            pool=mock_db_pool,
            current_user=mock_current_user,
        )

    assert result["success"] is True


@pytest.mark.asyncio
async def test_update_document_checks_provenance_when_file_id_changes(
    mock_db_pool, mock_current_user
):
    """Innocence: setting `file_id` on an existing document runs the SAME
    ownership check as creating one — the guard was originally wired only
    into POST, leaving PATCH `.../documents/{doc_id}` free to re-point a
    document at a Drive file belonging to another client (adversarial review
    of the write-provenance fix, 2026-08-09)."""
    from backend.app.routers.crm_enhanced_documents import update_document

    mock_update_data = MagicMock()
    mock_update_data.model_dump.return_value = {"file_id": "drive-file-id-456"}
    mock_update_data.file_id = "drive-file-id-456"

    mock_db_pool._mock_conn.execute.return_value = "UPDATE 1"

    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch(
            "backend.app.routers.crm_enhanced_documents.assert_drive_file_belongs_to_client",
            new=AsyncMock(),
        ) as mock_provenance,
        patch("backend.app.routers.crm_enhanced_documents.invalidate_cache", new=AsyncMock()),
    ):
        result = await update_document(
            client_id=1,
            doc_id=10,
            data=mock_update_data,
            pool=mock_db_pool,
            current_user=mock_current_user,
        )

    assert result["success"] is True
    mock_provenance.assert_awaited_once_with("drive-file-id-456", 1, mock_db_pool._mock_conn)


@pytest.mark.asyncio
async def test_update_document_rejects_foreign_file_id(mock_db_pool, mock_current_user):
    """Guilt: a PATCH that re-points `file_id` at a Drive file belonging to a
    different client is refused before the UPDATE runs."""
    from backend.app.routers.crm_enhanced_documents import update_document

    mock_update_data = MagicMock()
    mock_update_data.model_dump.return_value = {"file_id": "someone-elses-file-id"}
    mock_update_data.file_id = "someone-elses-file-id"

    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch(
            "backend.app.routers.crm_enhanced_documents.assert_drive_file_belongs_to_client",
            new=AsyncMock(
                side_effect=HTTPException(
                    status_code=403, detail="Drive file is not in this client's own folder tree"
                )
            ),
        ),
    ):
        with pytest.raises(HTTPException) as exc_info:
            await update_document(
                client_id=1,
                doc_id=10,
                data=mock_update_data,
                pool=mock_db_pool,
                current_user=mock_current_user,
            )

    assert exc_info.value.status_code == 403
    # Never reached the UPDATE — a rejected file_id never overwrites the row.
    mock_db_pool._mock_conn.execute.assert_not_called()


# ============================================================
# archive_document (DELETE endpoint with client_id)
# ============================================================


@pytest.mark.asyncio
async def test_archive_document_success(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_enhanced_documents import archive_document

    mock_db_pool._mock_conn.execute.return_value = "UPDATE 1"

    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch("backend.app.routers.crm_enhanced_documents.invalidate_cache", new=AsyncMock()),
    ):
        result = await archive_document(
            client_id=1,
            doc_id=10,
            permanent=False,
            pool=mock_db_pool,
            current_user=mock_current_user,
        )

    assert result["success"] is True
    assert result["action"] == "archived"


@pytest.mark.asyncio
async def test_archive_document_permanent(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_enhanced_documents import archive_document

    mock_db_pool._mock_conn.execute.return_value = "DELETE 1"

    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch("backend.app.routers.crm_enhanced_documents.invalidate_cache", new=AsyncMock()),
    ):
        result = await archive_document(
            client_id=1,
            doc_id=10,
            permanent=True,
            pool=mock_db_pool,
            current_user=mock_current_user,
        )

    assert result["success"] is True
    assert result["action"] == "deleted"


@pytest.mark.asyncio
async def test_archive_document_not_found(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_enhanced_documents import archive_document

    mock_db_pool._mock_conn.execute.return_value = "UPDATE 0"

    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        pytest.raises(HTTPException) as exc_info,
    ):
        await archive_document(
            client_id=1,
            doc_id=999,
            pool=mock_db_pool,
            current_user=mock_current_user,
        )
    assert exc_info.value.status_code == 404


# ============================================================
# get_document_categories
# ============================================================


@pytest.mark.asyncio
async def test_get_document_categories_success(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_enhanced_documents import get_document_categories

    mock_db_pool._mock_conn.fetch.return_value = [
        {
            "code": "passport",
            "name": "Passport",
            "category_group": "immigration",
            "description": "Travel doc",
            "has_expiry": True,
        },
    ]

    result = await get_document_categories(
        pool=mock_db_pool,
        _current_user=mock_current_user,
    )

    assert len(result) == 1
    assert result[0]["code"] == "passport"


# ============================================================
# get_client_ocr_status
# ============================================================


@pytest.mark.asyncio
async def test_get_client_ocr_status_success(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_enhanced_documents import get_client_ocr_status

    mock_db_pool._mock_conn.fetch.return_value = [
        {
            "id": 1,
            "document_type": "passport",
            "file_name": "pass.pdf",
            "ocr_status": "completed",
            "ocr_completed_at": None,
            "ocr_extracted_data": None,
        },
        {
            "id": 2,
            "document_type": "npwp",
            "file_name": "npwp.jpg",
            "ocr_status": "pending",
            "ocr_completed_at": None,
            "ocr_extracted_data": None,
        },
    ]

    with patch(
        "backend.app.routers.crm_enhanced_documents.verify_client_access",
        new=AsyncMock(),
    ):
        result = await get_client_ocr_status(
            client_id=1,
            pool=mock_db_pool,
            current_user=mock_current_user,
        )

    assert result["client_id"] == 1
    assert result["pending_ocr"] == 1
    assert result["completed_ocr"] == 1
    assert len(result["documents"]) == 2
    assert "_pending_ocr_count" not in result["documents"][0]
    assert "_completed_ocr_count" not in result["documents"][0]


@pytest.mark.asyncio
async def test_get_client_ocr_status_empty(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_enhanced_documents import get_client_ocr_status

    mock_db_pool._mock_conn.fetch.return_value = []

    with patch(
        "backend.app.routers.crm_enhanced_documents.verify_client_access",
        new=AsyncMock(),
    ):
        result = await get_client_ocr_status(
            client_id=1,
            pool=mock_db_pool,
            current_user=mock_current_user,
        )

    assert result["pending_ocr"] == 0
    assert result["completed_ocr"] == 0


@pytest.mark.asyncio
async def test_get_client_ocr_status_preserves_recent_poll_window(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_enhanced_documents import get_client_ocr_status

    mock_db_pool._mock_conn.fetch.return_value = [
        {
            "id": document_id,
            "document_type": "passport",
            "file_name": f"passport-{document_id}.pdf",
            "ocr_status": "completed",
            "ocr_completed_at": None,
            "ocr_extracted_data": None,
        }
        for document_id in range(1, 11)
    ]

    with patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()):
        result = await get_client_ocr_status(
            client_id=1,
            pool=mock_db_pool,
            current_user=mock_current_user,
        )

    assert (result["pending_ocr"], result["completed_ocr"]) == (0, 10)
    assert len(result["documents"]) == 10
    call = mock_db_pool._mock_conn.fetch.await_args
    assert "LIMIT 10" in call.args[0]
    assert call.args[1:] == (1, None)


@pytest.mark.asyncio
async def test_get_client_ocr_status_filters_exact_historical_document(
    mock_db_pool, mock_current_user
):
    from backend.app.routers.crm_enhanced_documents import get_client_ocr_status

    mock_db_pool._mock_conn.fetch.return_value = [
        {
            "id": 7,
            "document_type": "passport",
            "file_name": "older-passport.pdf",
            "ocr_status": "completed",
            "ocr_completed_at": None,
            "ocr_extracted_data": None,
        }
    ]

    with patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()):
        result = await get_client_ocr_status(
            client_id=1,
            pool=mock_db_pool,
            current_user=mock_current_user,
            document_id=7,
        )

    assert (result["pending_ocr"], result["completed_ocr"]) == (0, 1)
    assert result["documents"][0]["id"] == 7
    assert mock_db_pool._mock_conn.fetch.await_args.args[1:] == (1, 7)


# ============================================================
# extract_visa_data
# ============================================================


@pytest.mark.asyncio
async def test_extract_visa_data_success(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_enhanced_documents import (
        ExtractVisaRequest,
        extract_visa_data,
    )

    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch(
            "backend.app.routers.crm_enhanced_documents.assert_drive_file_belongs_to_client",
            new=AsyncMock(),
        ),
        patch(
            "backend.app.routers.crm_enhanced_documents._auto_ocr_visa",
            new=AsyncMock(return_value={"success": True, "fields_extracted": ["expiry_date"]}),
        ),
    ):
        result = await extract_visa_data(
            client_id=1,
            body=ExtractVisaRequest(file_id="drive-file-123", doc_id=42),
            pool=mock_db_pool,
            current_user=mock_current_user,
        )

    assert result["success"] is True


# The body contract is enforced by FastAPI request validation, which only runs
# on the HTTP path — these go through a TestClient, not a direct call.


@pytest.fixture
def extract_visa_client(mock_db_pool, mock_current_user):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.app.dependencies import get_current_user, get_database_pool
    from backend.app.routers.crm_enhanced_documents import router

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: mock_current_user
    app.dependency_overrides[get_database_pool] = lambda: mock_db_pool
    return TestClient(app)


@pytest.mark.parametrize(
    "payload",
    [{"doc_id": 42}, {"file_id": None, "doc_id": 42}, {"file_id": "", "doc_id": 42}],
    ids=["missing", "null", "empty"],
)
def test_extract_visa_data_rejects_absent_file_id_with_422(extract_visa_client, payload):
    """Guilt: missing / null / "" file_id were a hand-rolled 400; the typed body
    rejects them as 422 before the handler runs — no access check, no OCR."""
    verify = AsyncMock()
    ocr = AsyncMock()
    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=verify),
        patch("backend.app.routers.crm_enhanced_documents._auto_ocr_visa", new=ocr),
    ):
        response = extract_visa_client.post("/api/crm/clients/1/extract-visa", json=payload)

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "file_id"]
    verify.assert_not_awaited()
    ocr.assert_not_awaited()


def test_extract_visa_data_rejects_boolean_doc_id_with_422(extract_visa_client):
    """Guilt: a lax int would coerce `true` to 1 and OCR-write document id 1."""
    ocr = AsyncMock()
    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch("backend.app.routers.crm_enhanced_documents._auto_ocr_visa", new=ocr),
    ):
        response = extract_visa_client.post(
            "/api/crm/clients/1/extract-visa", json={"file_id": "x", "doc_id": True}
        )

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "doc_id"]
    ocr.assert_not_awaited()


@pytest.mark.parametrize(
    ("payload", "expected_doc_id"),
    [({"file_id": "drive-file-123", "doc_id": 42}, 42), ({"file_id": "drive-file-123"}, None)],
    ids=["with_doc_id", "without_doc_id"],
)
def test_extract_visa_data_accepts_valid_body(
    extract_visa_client, mock_db_pool, payload, expected_doc_id
):
    """Innocence: a valid file_id, with or without doc_id, reaches
    _auto_ocr_visa with the same arguments the dict body produced."""
    from backend.app.routers.crm_enhanced_documents import _CLIENT_DOCUMENT_OF_FILE_SQL

    ocr = AsyncMock(return_value={"success": True, "extracted": {"visa_type": "KITAS"}})
    owns = AsyncMock()
    conn = mock_db_pool._mock_conn
    conn.fetchval.return_value = 1
    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch(
            "backend.app.routers.crm_enhanced_documents.assert_drive_file_belongs_to_client",
            new=owns,
        ),
        patch("backend.app.routers.crm_enhanced_documents._auto_ocr_visa", new=ocr),
    ):
        response = extract_visa_client.post("/api/crm/clients/1/extract-visa", json=payload)

    assert response.status_code == 200
    assert response.json()["success"] is True
    ocr.assert_awaited_once_with(mock_db_pool, 1, "drive-file-123", expected_doc_id)
    owns.assert_awaited_once_with("drive-file-123", 1, conn)
    if expected_doc_id is None:
        conn.fetchval.assert_not_awaited()
    else:
        conn.fetchval.assert_awaited_once_with(
            _CLIENT_DOCUMENT_OF_FILE_SQL, expected_doc_id, 1, "drive-file-123"
        )


def test_extract_visa_refuses_a_drive_file_that_is_not_the_clients(extract_visa_client):
    """Guilt: any file the service account can read was downloaded and OCR'd for
    the caller, past the ownership guard every other document write uses."""
    ocr = AsyncMock()
    refuse = AsyncMock(side_effect=HTTPException(status_code=403, detail="not this client's"))
    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch(
            "backend.app.routers.crm_enhanced_documents.assert_drive_file_belongs_to_client",
            new=refuse,
        ),
        patch("backend.app.routers.crm_enhanced_documents._auto_ocr_visa", new=ocr),
    ):
        response = extract_visa_client.post(
            "/api/crm/clients/1/extract-visa",
            json={"file_id": "drive-file-of-client-2", "doc_id": 42},
        )

    assert response.status_code == 403
    ocr.assert_not_awaited()


@pytest.mark.parametrize("doc_id", [77, 0, -1])
def test_extract_visa_refuses_a_document_that_is_not_this_clients_record_of_the_file(
    extract_visa_client, mock_db_pool, doc_id
):
    """Guilt: doc_id alone chose the row the OCR overwrote, so another client's
    document (or another file's) was rewritten and synced onto this client."""
    ocr = AsyncMock()
    mock_db_pool._mock_conn.fetchval.return_value = None
    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch(
            "backend.app.routers.crm_enhanced_documents.assert_drive_file_belongs_to_client",
            new=AsyncMock(),
        ),
        patch("backend.app.routers.crm_enhanced_documents._auto_ocr_visa", new=ocr),
    ):
        response = extract_visa_client.post(
            "/api/crm/clients/1/extract-visa",
            json={"file_id": "drive-file-123", "doc_id": doc_id},
        )

    assert response.status_code == 404
    assert response.json()["detail"] == "Document not found"
    ocr.assert_not_awaited()


# ============================================================
# delete_document (standalone, by doc_id only)
# ============================================================


@pytest.mark.asyncio
async def test_delete_document_soft(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_enhanced_documents import delete_document

    mock_db_pool._mock_conn.fetchrow.return_value = {"client_id": 1}
    mock_db_pool._mock_conn.execute.return_value = "UPDATE 1"

    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch("backend.app.routers.crm_enhanced_documents.invalidate_cache", new=AsyncMock()),
    ):
        result = await delete_document(
            doc_id=10,
            permanent=False,
            pool=mock_db_pool,
            current_user=mock_current_user,
        )

    assert result["success"] is True
    assert result["action"] == "archived"


@pytest.mark.asyncio
async def test_delete_document_permanent(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_enhanced_documents import delete_document

    mock_db_pool._mock_conn.fetchrow.return_value = {"client_id": 1}
    mock_db_pool._mock_conn.execute.return_value = "DELETE 1"

    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch("backend.app.routers.crm_enhanced_documents.invalidate_cache", new=AsyncMock()),
    ):
        result = await delete_document(
            doc_id=10,
            permanent=True,
            pool=mock_db_pool,
            current_user=mock_current_user,
        )

    assert result["success"] is True
    assert result["action"] == "deleted"


@pytest.mark.asyncio
async def test_delete_document_not_found(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_enhanced_documents import delete_document

    mock_db_pool._mock_conn.fetchrow.return_value = {"client_id": 1}
    mock_db_pool._mock_conn.execute.return_value = "DELETE 0"

    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        pytest.raises(HTTPException) as exc_info,
    ):
        await delete_document(
            doc_id=999,
            permanent=True,
            pool=mock_db_pool,
            current_user=mock_current_user,
        )
    assert exc_info.value.status_code == 404


@pytest.mark.asyncio
async def test_delete_document_no_doc_row(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_enhanced_documents import delete_document

    # Document not found in DB — fetchrow returns None
    mock_db_pool._mock_conn.fetchrow.return_value = None
    mock_db_pool._mock_conn.execute.return_value = "UPDATE 0"

    with (
        patch("backend.app.routers.crm_enhanced_documents.invalidate_cache", new=AsyncMock()),
        pytest.raises(HTTPException) as exc_info,
    ):
        await delete_document(
            doc_id=999,
            permanent=False,
            pool=mock_db_pool,
            current_user=mock_current_user,
        )
    assert exc_info.value.status_code == 404


# ============================================================
# DocumentUploadBase64 model
# ============================================================


def test_document_upload_base64_model():
    from backend.app.routers.crm_enhanced_documents import DocumentUploadBase64

    d = DocumentUploadBase64(
        file="base64data",
        file_name="test.pdf",
        document_type="passport",
        company_id=10,
        practice_id=20,
    )
    assert d.file == "base64data"
    assert d.mime_type is None
    assert d.subfolder_hint is None
    assert d.family_member_id is None
    assert d.company_id == 10
    assert d.practice_id == 20


@pytest.mark.asyncio
async def test_upload_document_base64_can_use_preverified_client_access(
    mock_db_pool,
    mock_current_user,
):
    from backend.app.routers.crm_enhanced_documents import (
        DocumentUploadBase64,
        upload_document_base64,
    )

    verify_client_access = AsyncMock()

    with patch(
        "backend.app.routers.crm_enhanced_documents.verify_client_access",
        new=verify_client_access,
    ):
        with pytest.raises(HTTPException) as exc_info:
            await upload_document_base64(
                client_id=1,
                data=DocumentUploadBase64(
                    file="not-base64",
                    file_name="passport.pdf",
                    document_type="passport",
                ),
                pool=mock_db_pool,
                current_user=mock_current_user,
                access_already_verified=True,
            )

    assert exc_info.value.status_code == 400
    verify_client_access.assert_not_awaited()


@pytest.mark.asyncio
async def test_upload_document_base64_mirrors_company_upload_to_company_documents(
    mock_db_pool,
    mock_current_user,
):
    from fastapi import BackgroundTasks

    from backend.app.routers.crm_enhanced_documents import (
        DocumentUploadBase64,
        upload_document_base64,
    )

    conn = mock_db_pool._mock_conn
    conn.fetchrow.side_effect = [
        {
            "id": 1,
            "full_name": "Client One",
            "google_drive_folder_id": "client-root-folder",
            "client_type": "individual",
        },
        {"company_id": 10},
    ]
    conn.fetchval.side_effect = [
        701,  # documents.id
        None,  # no existing company_documents row for this Drive file
        301,  # company_documents.id
    ]

    drive_service = AsyncMock()
    drive_service.get_file_metadata.side_effect = lambda fid: {
        "id": fid,
        "name": "Root",
        "mimeType": "application/vnd.google-apps.folder",
        "trashed": False,
        "parents": ["individuals"],
    }

    drive_service.get_folder_structure.return_value = {
        "folders": [{"id": "company-folder", "name": "02_Company"}],
    }
    drive_service.upload_file_to_folder.return_value = {
        "id": "drive-file-company",
        "webViewLink": "https://drive.test/company-doc",
    }

    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch("backend.app.routers.crm_enhanced_documents.invalidate_cache", new=AsyncMock()),
        patch(
            "backend.app.routers.crm_enhanced_documents.ServiceAccountDriveService",
            return_value=drive_service,
        ),
    ):
        result = await upload_document_base64(
            client_id=1,
            data=DocumentUploadBase64(
                file="ZmlsZQ==",
                file_name="nib.pdf",
                document_type="nib",
                document_category="pma",
                mime_type="application/pdf",
                company_id=10,
            ),
            pool=mock_db_pool,
            current_user=mock_current_user,
            background_tasks=BackgroundTasks(),
        )

    assert result["success"] is True
    assert result["company_document_id"] == 301
    assert any(
        "INSERT INTO company_documents" in call.args[0] for call in conn.fetchval.await_args_list
    )


@pytest.mark.asyncio
async def test_internal_upload_reuses_base64_upload_with_preverified_access(mock_db_pool):
    from fastapi import BackgroundTasks

    from backend.app.routers import crm_enhanced_documents
    from backend.app.routers.crm_enhanced_documents import (
        DocumentUploadBase64,
        upload_document_base64_internal,
    )

    upload = AsyncMock(return_value={"success": True, "document_id": 99})
    data = DocumentUploadBase64(
        file="ZmlsZQ==",
        file_name="passport.pdf",
        document_type="passport",
        document_category="immigration",
    )

    with patch.object(crm_enhanced_documents, "upload_document_base64", new=upload):
        result = await upload_document_base64_internal(
            client_id=1,
            data=data,
            pool=mock_db_pool,
            actor="wa-mirror-crm-writer@balizero.com",
            background_tasks=BackgroundTasks(),
        )

    assert result == {"success": True, "document_id": 99}
    upload.assert_awaited_once()
    kwargs = upload.await_args.kwargs
    assert kwargs["client_id"] == 1
    assert kwargs["data"] is data
    assert kwargs["pool"] is mock_db_pool
    assert kwargs["access_already_verified"] is True
    assert kwargs["current_user"]["email"] == "wa-mirror-crm-writer@balizero.com"


def _documents_insert_values(conn: MagicMock) -> dict:
    """Map each column of the ``INSERT INTO documents`` call to the value it got."""
    call = next(c for c in conn.fetchval.await_args_list if "INSERT INTO documents" in c.args[0])
    sql = call.args[0]
    cols = [
        c.strip() for c in sql.split("INSERT INTO documents (", 1)[1].split(")", 1)[0].split(",")
    ]
    vals = [v.strip() for v in sql.split("VALUES (", 1)[1].split(")", 1)[0].split(",")]
    return {
        col: call.args[int(val[1:])] if val.startswith("$") else val.strip("'")
        for col, val in zip(cols, vals, strict=True)
    }


async def _upload_passport(mock_db_pool, current_user, **source_kwargs) -> dict:
    from fastapi import BackgroundTasks

    from backend.app.routers.crm_enhanced_documents import (
        DocumentUploadBase64,
        upload_document_base64,
    )

    conn = mock_db_pool._mock_conn
    conn.fetchrow.side_effect = [
        {
            "id": 1,
            "full_name": "Client One",
            "google_drive_folder_id": "root",
            "client_type": "individual",
            "phone": None,
            "phone_normalized": None,
        },
        {"id": 7},  # Canonical practice owner pre-check.
        {"id": 7},  # Locked owner re-check before insertion.
    ]
    conn.fetchval.side_effect = [701]
    drive_service = AsyncMock()
    drive_service.get_file_metadata.side_effect = lambda fid: {
        "id": fid,
        "name": "Root",
        "mimeType": "application/vnd.google-apps.folder",
        "trashed": False,
        "parents": ["individuals"],
    }

    drive_service.get_folder_structure.return_value = {
        "folders": [{"id": "profile", "name": "00_Profile"}],
    }
    drive_service.upload_file_to_folder.return_value = {
        "id": "drive-file",
        "webViewLink": "https://drive.test/doc",
    }

    with (
        patch("backend.app.routers.crm_enhanced_documents.invalidate_cache", new=AsyncMock()),
        patch(
            "backend.app.routers.crm_enhanced_documents.ServiceAccountDriveService",
            return_value=drive_service,
        ),
    ):
        result = await upload_document_base64(
            client_id=1,
            data=DocumentUploadBase64(
                file="ZmlsZQ==",
                file_name="scan.pdf",
                document_type="passport",
                document_category="personal",
                practice_id=7,
            ),
            pool=mock_db_pool,
            current_user=current_user,
            background_tasks=BackgroundTasks(),
            access_already_verified=True,
            **source_kwargs,
        )

    assert result["success"] is True
    return _documents_insert_values(conn)


@pytest.mark.asyncio
async def test_upload_records_client_source_and_the_uploader(mock_db_pool):
    client_user = {"email": "client-1@example.test", "user_id": "u-1", "role": "client"}

    values = await _upload_passport(mock_db_pool, client_user, uploaded_source="client")

    assert values["uploaded_source"] == "client"
    assert values["uploaded_by"] == "client-1@example.test"
    assert values["practice_id"] == 7
    assert values["document_category"] == "personal"


@pytest.mark.asyncio
async def test_upload_without_an_explicit_source_is_team(mock_db_pool, mock_current_user):
    """A direct call that omits the kwarg receives the unresolved Depends marker;
    only the literal 'client' may opt out of 'team'."""
    values = await _upload_passport(mock_db_pool, mock_current_user)

    assert values["uploaded_source"] == "team"
    assert values["uploaded_by"] == mock_current_user["email"]


def test_upload_endpoint_does_not_let_the_caller_choose_the_source():
    """uploaded_source drives Champion Round 2 scoring: no request field may set it.

    Judged on the public OpenAPI contract, not FastAPI internals (which moved
    between releases)."""
    from fastapi import FastAPI

    from backend.app.routers.crm_enhanced_documents import router

    app = FastAPI()
    app.include_router(router)
    schema = app.openapi()
    path = next(
        p
        for p in schema["paths"]
        if p.endswith("/clients/{client_id}/documents/upload") and "/internal/" not in p
    )
    operation = schema["paths"][path]["post"]
    assert "uploaded_source" not in {p["name"] for p in operation.get("parameters", [])}
    body_ref = operation["requestBody"]["content"]["application/json"]["schema"]["$ref"]
    body = schema["components"]["schemas"][body_ref.rsplit("/", 1)[-1]]
    assert "file_name" in body["properties"]
    assert "uploaded_source" not in body["properties"]


# ============================================================
# Round-12 F12 gap 3 — expected_phone_core ownership token
# ============================================================


@pytest.mark.asyncio
async def test_upload_refuses_when_expected_phone_core_not_owned(
    mock_db_pool,
    mock_current_user,
):
    """Guilt (pre-check): the caller resolved the client BY PHONE; if the row
    no longer owns that core the upload must 409 BEFORE any Drive work."""
    from backend.app.routers.crm_enhanced_documents import (
        DocumentUploadBase64,
        upload_document_base64,
    )

    conn = mock_db_pool._mock_conn
    conn.fetchrow.return_value = {
        "id": 1,
        "full_name": "Client One",
        "google_drive_folder_id": "root",
        "client_type": "individual",
        "phone": "+62 840-0022-0000",
        "phone_normalized": "6284000220000",
    }
    drive_ctor = MagicMock()

    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch(
            "backend.app.routers.crm_enhanced_documents.ServiceAccountDriveService",
            new=drive_ctor,
        ),
    ):
        with pytest.raises(HTTPException) as exc_info:
            await upload_document_base64(
                client_id=1,
                data=DocumentUploadBase64(
                    file="ZmlsZQ==",
                    file_name="passport.pdf",
                    document_type="passport",
                    expected_phone_core="99000000106",  # NOT this row's core
                ),
                pool=mock_db_pool,
                current_user=mock_current_user,
                access_already_verified=True,
            )

    assert exc_info.value.status_code == 409
    assert "phone_ownership_changed" in exc_info.value.detail
    drive_ctor.assert_not_called()  # refused before any Drive work


@pytest.mark.asyncio
async def test_upload_recheck_under_lock_catches_midflight_phone_move(
    mock_db_pool,
    mock_current_user,
):
    """Guilt (atomic re-check): ownership held at the pre-check but the phone
    moved during the Drive upload — the locked re-read must 409 and the
    documents INSERT must never run."""
    from fastapi import BackgroundTasks

    from backend.app.routers.crm_enhanced_documents import (
        DocumentUploadBase64,
        upload_document_base64,
    )

    conn = mock_db_pool._mock_conn
    conn.fetchrow.side_effect = [
        {  # initial read: row owns the expected core
            "id": 1,
            "full_name": "Client One",
            "google_drive_folder_id": "root",
            "client_type": "individual",
            "phone": "+62 840-0022-0000",
            "phone_normalized": "6284000220000",
        },
        {  # locked re-read: ownership moved mid-flight
            "phone": "+62 840-0047-000",
            "phone_normalized": "628400047000",
        },
    ]
    conn.fetch.return_value = [{"id": 1}]  # sole-owner set (F18) stays clean

    drive_service = AsyncMock()
    drive_service.get_file_metadata.side_effect = lambda fid: {
        "id": fid,
        "name": "Root",
        "mimeType": "application/vnd.google-apps.folder",
        "trashed": False,
        "parents": ["individuals"],
    }

    drive_service.get_folder_structure.return_value = {
        "folders": [{"id": "cat", "name": "01_Immigration"}],
    }
    drive_service.upload_file_to_folder.return_value = {
        "id": "drive-file",
        "webViewLink": "https://drive.test/doc",
    }

    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch("backend.app.routers.crm_enhanced_documents.invalidate_cache", new=AsyncMock()),
        patch(
            "backend.app.routers.crm_enhanced_documents.ServiceAccountDriveService",
            return_value=drive_service,
        ),
    ):
        with pytest.raises(HTTPException) as exc_info:
            await upload_document_base64(
                client_id=1,
                data=DocumentUploadBase64(
                    file="ZmlsZQ==",
                    file_name="passport.pdf",
                    document_type="passport",
                    document_category="immigration",
                    expected_phone_core="84000220000",
                ),
                pool=mock_db_pool,
                current_user=mock_current_user,
                background_tasks=BackgroundTasks(),
            )

    assert exc_info.value.status_code == 409
    assert "phone_ownership_changed" in exc_info.value.detail
    # The INSERT never ran.
    for call in conn.fetchval.await_args_list:
        assert "INSERT INTO documents" not in call.args[0]


@pytest.mark.asyncio
async def test_upload_with_owned_expected_core_proceeds(
    mock_db_pool,
    mock_current_user,
):
    """Innocence: a matching, stable ownership token lets the upload complete
    normally (the gate never blocks the legitimate path)."""
    from fastapi import BackgroundTasks

    from backend.app.routers.crm_enhanced_documents import (
        DocumentUploadBase64,
        upload_document_base64,
    )

    row = {
        "id": 1,
        "full_name": "Client One",
        "google_drive_folder_id": "root",
        "client_type": "individual",
        "phone": "+62 840-0022-0000",
        "phone_normalized": "6284000220000",
    }
    conn = mock_db_pool._mock_conn
    conn.fetchrow.side_effect = [
        row,
        {"phone": row["phone"], "phone_normalized": row["phone_normalized"]},
    ]
    conn.fetch.return_value = [{"id": 1}]  # sole owner (F18)
    conn.fetchval.side_effect = [701]  # documents.id

    drive_service = AsyncMock()
    drive_service.get_file_metadata.side_effect = lambda fid: {
        "id": fid,
        "name": "Root",
        "mimeType": "application/vnd.google-apps.folder",
        "trashed": False,
        "parents": ["individuals"],
    }

    drive_service.get_folder_structure.return_value = {
        "folders": [{"id": "cat", "name": "01_Immigration"}],
    }
    drive_service.upload_file_to_folder.return_value = {
        "id": "drive-file",
        "webViewLink": "https://drive.test/doc",
    }

    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch("backend.app.routers.crm_enhanced_documents.invalidate_cache", new=AsyncMock()),
        patch(
            "backend.app.routers.crm_enhanced_documents.ServiceAccountDriveService",
            return_value=drive_service,
        ),
    ):
        result = await upload_document_base64(
            client_id=1,
            data=DocumentUploadBase64(
                file="ZmlsZQ==",
                file_name="passport.pdf",
                document_type="passport",
                document_category="immigration",
                expected_phone_core="84000220000",
            ),
            pool=mock_db_pool,
            current_user=mock_current_user,
            background_tasks=BackgroundTasks(),
        )

    assert result["success"] is True


@pytest.mark.asyncio
async def test_upload_refuses_diverged_phone_columns_even_if_expected_matches_one(
    mock_db_pool,
    mock_current_user,
):
    """Round-13 F12g3 guilt: ownership is column CONSISTENCY, not membership.
    A row whose phone and phone_normalized collapse to DIFFERENT cores is the
    same stale/ambiguous state the delivery gate fails closed on — the token
    matching ONE of the two must still refuse."""
    from backend.app.routers.crm_enhanced_documents import (
        DocumentUploadBase64,
        upload_document_base64,
    )

    conn = mock_db_pool._mock_conn
    conn.fetchrow.return_value = {
        "id": 1,
        "full_name": "Client One",
        "google_drive_folder_id": "root",
        "client_type": "individual",
        "phone": "+62 840-0022-0000",  # core 84000220000
        "phone_normalized": "628400047000",  # core 8400047000 — DIVERGED
    }
    drive_ctor = MagicMock()

    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch(
            "backend.app.routers.crm_enhanced_documents.ServiceAccountDriveService",
            new=drive_ctor,
        ),
    ):
        with pytest.raises(HTTPException) as exc_info:
            await upload_document_base64(
                client_id=1,
                data=DocumentUploadBase64(
                    file="ZmlsZQ==",
                    file_name="passport.pdf",
                    document_type="passport",
                    expected_phone_core="84000220000",  # matches phone only
                ),
                pool=mock_db_pool,
                current_user=mock_current_user,
                access_already_verified=True,
            )

    assert exc_info.value.status_code == 409
    drive_ctor.assert_not_called()


@pytest.mark.asyncio
async def test_upload_recheck_locks_client_row_for_update(
    mock_db_pool,
    mock_current_user,
):
    """Round-13 F12g3: the pre-INSERT re-check must take the ROW lock —
    advisory locks stop only cooperative writers; FOR UPDATE makes the check
    atomic against direct writers too."""
    from fastapi import BackgroundTasks

    from backend.app.routers.crm_enhanced_documents import (
        DocumentUploadBase64,
        upload_document_base64,
    )

    row = {
        "id": 1,
        "full_name": "Client One",
        "google_drive_folder_id": "root",
        "client_type": "individual",
        "phone": "+62 840-0022-0000",
        "phone_normalized": "6284000220000",
    }
    conn = mock_db_pool._mock_conn
    conn.fetchrow.side_effect = [
        row,
        {"phone": row["phone"], "phone_normalized": row["phone_normalized"]},
    ]
    conn.fetch.return_value = [{"id": 1}]  # sole owner (F18)
    conn.fetchval.side_effect = [701]

    drive_service = AsyncMock()
    drive_service.get_file_metadata.side_effect = lambda fid: {
        "id": fid,
        "name": "Root",
        "mimeType": "application/vnd.google-apps.folder",
        "trashed": False,
        "parents": ["individuals"],
    }

    drive_service.get_folder_structure.return_value = {
        "folders": [{"id": "cat", "name": "01_Immigration"}],
    }
    drive_service.upload_file_to_folder.return_value = {
        "id": "drive-file",
        "webViewLink": "https://drive.test/doc",
    }

    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch("backend.app.routers.crm_enhanced_documents.invalidate_cache", new=AsyncMock()),
        patch(
            "backend.app.routers.crm_enhanced_documents.ServiceAccountDriveService",
            return_value=drive_service,
        ),
    ):
        await upload_document_base64(
            client_id=1,
            data=DocumentUploadBase64(
                file="ZmlsZQ==",
                file_name="passport.pdf",
                document_type="passport",
                document_category="immigration",
                expected_phone_core="84000220000",
            ),
            pool=mock_db_pool,
            current_user=mock_current_user,
            background_tasks=BackgroundTasks(),
        )

    recheck_sql = conn.fetchrow.call_args_list[1][0][0]
    assert "FOR UPDATE" in recheck_sql


# ---------------------------------------------------------------------------
# Round-14 F18 — sole ownership (a second legitimate owner must refuse)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_upload_refuses_when_core_has_second_owner_precheck(
    mock_db_pool,
    mock_current_user,
):
    """F18 guilt (pre-check): the resolved row still owns the core, but an
    allow_duplicate_phone create added a SECOND owner since the resolve — a
    fresh resolve would be ambiguous, so the upload must refuse BEFORE any
    Drive work."""
    from backend.app.routers.crm_enhanced_documents import (
        DocumentUploadBase64,
        upload_document_base64,
    )

    conn = mock_db_pool._mock_conn
    conn.fetchrow.return_value = {
        "id": 1,
        "full_name": "Client One",
        "google_drive_folder_id": "root",
        "client_type": "individual",
        "phone": "+62 840-0022-0000",
        "phone_normalized": "6284000220000",
    }
    conn.fetch.return_value = [{"id": 1}, {"id": 2}]  # second owner appeared
    drive_ctor = MagicMock()

    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch(
            "backend.app.routers.crm_enhanced_documents.ServiceAccountDriveService",
            new=drive_ctor,
        ),
    ):
        with pytest.raises(HTTPException) as exc_info:
            await upload_document_base64(
                client_id=1,
                data=DocumentUploadBase64(
                    file="ZmlsZQ==",
                    file_name="passport.pdf",
                    document_type="passport",
                    expected_phone_core="84000220000",
                ),
                pool=mock_db_pool,
                current_user=mock_current_user,
                access_already_verified=True,
            )

    assert exc_info.value.status_code == 409
    assert "phone_ownership_ambiguous" in exc_info.value.detail
    drive_ctor.assert_not_called()


@pytest.mark.asyncio
async def test_upload_refuses_when_second_owner_appears_mid_flight(
    mock_db_pool,
    mock_current_user,
):
    """F18 guilt (atomic re-check): sole owner at the pre-check, second owner
    committed during the Drive upload — the in-TX re-check must 409 and the
    documents INSERT must never run."""
    from fastapi import BackgroundTasks

    from backend.app.routers.crm_enhanced_documents import (
        DocumentUploadBase64,
        upload_document_base64,
    )

    row = {
        "id": 1,
        "full_name": "Client One",
        "google_drive_folder_id": "root",
        "client_type": "individual",
        "phone": "+62 840-0022-0000",
        "phone_normalized": "6284000220000",
    }
    conn = mock_db_pool._mock_conn
    conn.fetchrow.side_effect = [
        row,
        {"phone": row["phone"], "phone_normalized": row["phone_normalized"]},
    ]
    conn.fetch.side_effect = [
        [{"id": 1}],  # pre-check: sole owner
        [{"id": 1}, {"id": 2}],  # re-check: second owner landed mid-flight
    ]

    drive_service = AsyncMock()
    drive_service.get_file_metadata.side_effect = lambda fid: {
        "id": fid,
        "name": "Root",
        "mimeType": "application/vnd.google-apps.folder",
        "trashed": False,
        "parents": ["individuals"],
    }

    drive_service.get_folder_structure.return_value = {
        "folders": [{"id": "cat", "name": "01_Immigration"}],
    }
    drive_service.upload_file_to_folder.return_value = {
        "id": "drive-file",
        "webViewLink": "https://drive.test/doc",
    }

    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch("backend.app.routers.crm_enhanced_documents.invalidate_cache", new=AsyncMock()),
        patch(
            "backend.app.routers.crm_enhanced_documents.ServiceAccountDriveService",
            return_value=drive_service,
        ),
    ):
        with pytest.raises(HTTPException) as exc_info:
            await upload_document_base64(
                client_id=1,
                data=DocumentUploadBase64(
                    file="ZmlsZQ==",
                    file_name="passport.pdf",
                    document_type="passport",
                    document_category="immigration",
                    expected_phone_core="84000220000",
                ),
                pool=mock_db_pool,
                current_user=mock_current_user,
                background_tasks=BackgroundTasks(),
            )

    assert exc_info.value.status_code == 409
    for call in conn.fetchval.await_args_list:
        assert "INSERT INTO documents" not in call.args[0]


# ---------------------------------------------------------------------------
# Round-14 F19 — present-but-unusable phone column must fail closed
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_upload_refuses_unusable_raw_phone_even_if_normalized_matches(
    mock_db_pool,
    mock_current_user,
):
    """F19 guilt: phone present but unusable (too short → core None) with a
    matching phone_normalized. Dropping the None would let a stale-but-valid
    normalized column pass uncross-checked — the same unusable-vs-absent
    distinction crm_delivery fails closed on. Must refuse."""
    from backend.app.routers.crm_enhanced_documents import (
        DocumentUploadBase64,
        upload_document_base64,
    )

    conn = mock_db_pool._mock_conn
    conn.fetchrow.return_value = {
        "id": 1,
        "full_name": "Client One",
        "google_drive_folder_id": "root",
        "client_type": "individual",
        "phone": "12345",  # present but core=None (unusable)
        "phone_normalized": "6284000220000",  # matches the token
    }
    conn.fetch.return_value = [{"id": 1}]
    drive_ctor = MagicMock()

    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch(
            "backend.app.routers.crm_enhanced_documents.ServiceAccountDriveService",
            new=drive_ctor,
        ),
    ):
        with pytest.raises(HTTPException) as exc_info:
            await upload_document_base64(
                client_id=1,
                data=DocumentUploadBase64(
                    file="ZmlsZQ==",
                    file_name="passport.pdf",
                    document_type="passport",
                    expected_phone_core="84000220000",
                ),
                pool=mock_db_pool,
                current_user=mock_current_user,
                access_already_verified=True,
            )

    assert exc_info.value.status_code == 409
    assert "phone_ownership_changed" in exc_info.value.detail
    drive_ctor.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("stored_phone", [None, "n/a"])
async def test_upload_allows_absent_raw_phone_with_matching_normalized(
    mock_db_pool,
    mock_current_user,
    stored_phone,
):
    """F19 innocence: a genuinely EMPTY phone column (absence, not garbage)
    with a matching phone_normalized is legitimate single-column ownership —
    the fail-closed rule must not over-refuse it.

    F23 companion (round 15): the parametrized 'n/a' case proves digit-FREE
    free-text garbage is classified as ABSENCE too — same shared
    phone_value_state primitive as the delivery gate, so the two surfaces
    cannot drift on what 'absent' means."""
    from fastapi import BackgroundTasks

    from backend.app.routers.crm_enhanced_documents import (
        DocumentUploadBase64,
        upload_document_base64,
    )

    row = {
        "id": 1,
        "full_name": "Client One",
        "google_drive_folder_id": "root",
        "client_type": "individual",
        "phone": stored_phone,  # absent: NULL, or digit-free free-text
        "phone_normalized": "6284000220000",
    }
    conn = mock_db_pool._mock_conn
    conn.fetchrow.side_effect = [
        row,
        {"phone": row["phone"], "phone_normalized": row["phone_normalized"]},
    ]
    conn.fetch.return_value = [{"id": 1}]
    conn.fetchval.side_effect = [701]

    drive_service = AsyncMock()
    drive_service.get_file_metadata.side_effect = lambda fid: {
        "id": fid,
        "name": "Root",
        "mimeType": "application/vnd.google-apps.folder",
        "trashed": False,
        "parents": ["individuals"],
    }

    drive_service.get_folder_structure.return_value = {
        "folders": [{"id": "cat", "name": "01_Immigration"}],
    }
    drive_service.upload_file_to_folder.return_value = {
        "id": "drive-file",
        "webViewLink": "https://drive.test/doc",
    }

    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch("backend.app.routers.crm_enhanced_documents.invalidate_cache", new=AsyncMock()),
        patch(
            "backend.app.routers.crm_enhanced_documents.ServiceAccountDriveService",
            return_value=drive_service,
        ),
    ):
        result = await upload_document_base64(
            client_id=1,
            data=DocumentUploadBase64(
                file="ZmlsZQ==",
                file_name="passport.pdf",
                document_type="passport",
                document_category="immigration",
                expected_phone_core="84000220000",
            ),
            pool=mock_db_pool,
            current_user=mock_current_user,
            background_tasks=BackgroundTasks(),
        )

    assert result["success"] is True


@pytest.mark.asyncio
async def test_upload_succeeds_for_whatsapp_only_owner(
    mock_db_pool,
    mock_current_user,
):
    """Round-16 F25: the resolver's whatsapp arm finds whatsapp-only owners,
    so the upload ownership proof must be able to COMPLETE that same case —
    a row whose only phone-ish value is whatsapp, matching the expected
    core, is consistent single-column ownership, not a refusal."""
    from fastapi import BackgroundTasks

    from backend.app.routers.crm_enhanced_documents import (
        DocumentUploadBase64,
        upload_document_base64,
    )

    row = {
        "id": 1,
        "full_name": "Client One",
        "google_drive_folder_id": "root",
        "client_type": "individual",
        "phone": None,
        "phone_normalized": None,
        "whatsapp": "+62 840 0022 0000",  # the ONLY ownership value
    }
    conn = mock_db_pool._mock_conn
    conn.fetchrow.side_effect = [
        row,
        {
            "phone": row["phone"],
            "phone_normalized": row["phone_normalized"],
            "whatsapp": row["whatsapp"],
        },
    ]
    conn.fetch.return_value = [{"id": 1}]
    conn.fetchval.side_effect = [703]

    drive_service = AsyncMock()
    drive_service.get_file_metadata.side_effect = lambda fid: {
        "id": fid,
        "name": "Root",
        "mimeType": "application/vnd.google-apps.folder",
        "trashed": False,
        "parents": ["individuals"],
    }

    drive_service.get_folder_structure.return_value = {
        "folders": [{"id": "cat", "name": "01_Immigration"}],
    }
    drive_service.upload_file_to_folder.return_value = {
        "id": "drive-file",
        "webViewLink": "https://drive.test/doc",
    }

    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch("backend.app.routers.crm_enhanced_documents.invalidate_cache", new=AsyncMock()),
        patch(
            "backend.app.routers.crm_enhanced_documents.ServiceAccountDriveService",
            return_value=drive_service,
        ),
    ):
        result = await upload_document_base64(
            client_id=1,
            data=DocumentUploadBase64(
                file="ZmlsZQ==",
                file_name="passport.pdf",
                document_type="passport",
                document_category="immigration",
                expected_phone_core="84000220000",
            ),
            pool=mock_db_pool,
            current_user=mock_current_user,
            background_tasks=BackgroundTasks(),
        )

    assert result["success"] is True  # the resolver arm's defining case completes


def _db_honouring_projection(rows):
    """A fetch() that returns only the `d.<column>` names the SELECT projects."""
    import re

    async def _fetch(sql, *_args):
        projected = set(re.findall(r"\bd\.(\w+)", sql.split("FROM documents")[0]))
        return [{k: v for k, v in row.items() if k in projected} for row in rows]

    return _fetch


@pytest.mark.asyncio
async def test_client_documents_list_returns_stored_client_visible(mock_db_pool, mock_current_user):
    from backend.app.routers.crm_enhanced_documents import get_client_documents

    rows = [
        {"id": 1, "client_id": 1, "client_visible": True},
        {"id": 2, "client_id": 1, "client_visible": False},
    ]
    mock_db_pool._mock_conn.fetch.side_effect = _db_honouring_projection(rows)

    with patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()):
        result = await get_client_documents(
            client_id=1,
            category=None,
            include_archived=False,
            pool=mock_db_pool,
            current_user=mock_current_user,
        )

    assert {d["id"]: d["client_visible"] for d in result} == {1: True, 2: False}
    assert {d["client_id"] for d in result} == {1}


@pytest.mark.asyncio
async def test_timeline_actor_is_never_an_email(mock_db_pool):
    from backend.app.routers.crm_enhanced import DocumentUpdate
    from backend.app.routers.crm_enhanced_documents import update_document

    conn = mock_db_pool._mock_conn
    conn.fetchrow.return_value = {"client_visible": False}
    conn.execute.return_value = "UPDATE 1"
    # the auth dependency falls back to the email when it has no id
    user = {"user_id": "someone@example.test", "email": "someone@example.test", "role": "Tax Lead"}

    p1, p2 = _patch_ctx()
    with p1, p2:
        await update_document(
            client_id=1,
            doc_id=10,
            data=DocumentUpdate(client_visible=True),
            pool=mock_db_pool,
            current_user=user,
        )

    description = _writes(conn, "timeline_events")[0].args[3]
    assert "someone@example.test" not in description
    assert "user_id=unresolved" in description


# ============================================================
# ik: intake key needs an attestation on the public upload routes
# ============================================================

_WRITE_KEY = "zz-test-write-key"


@pytest.fixture
def _write_key(monkeypatch):
    from backend.app.core.config import settings

    monkeypatch.setattr(settings, "wa_mirror_crm_write_key", _WRITE_KEY, raising=False)


async def _public_upload(role="admin", key=None, attestation=None, client_id=1):
    from backend.app.routers.crm_enhanced_documents import (
        DocumentUploadBase64,
        upload_document_base64,
    )

    return await upload_document_base64(
        client_id=client_id,
        data=DocumentUploadBase64(
            file="not-base64",
            file_name="passport.pdf",
            document_type="passport",
            intake_idempotency_key=key,
        ),
        pool=MagicMock(),
        current_user={"email": "zz@example.test", "role": role},
        access_already_verified=True,
        intake_attestation=attestation,
    )


async def _status(coro):
    with pytest.raises(HTTPException) as exc_info:
        await coro
    return exc_info.value.status_code, exc_info.value.detail


def _att(kind, scope, key):
    from backend.app.deps.crm_service_write import intake_attestation

    return intake_attestation(_WRITE_KEY, kind, scope, key)


@pytest.mark.asyncio
async def test_public_upload_ik_key_without_attestation_is_403(_write_key):
    got = await _status(_public_upload(key="ik:abc"))
    assert got == (403, "intake_key_requires_attestation")


@pytest.mark.asyncio
async def test_public_upload_ik_key_with_valid_attestation_proceeds(_write_key):
    got = await _status(_public_upload(key="ik:abc", attestation=_att("client", 1, "ik:abc")))
    assert got[0] == 400  # past the check: the dummy file fails to decode


@pytest.mark.asyncio
async def test_public_upload_attestation_for_another_client_or_key_is_403(_write_key):
    other_client = await _status(
        _public_upload(key="ik:abc", attestation=_att("client", 2, "ik:abc"))
    )
    other_key = await _status(_public_upload(key="ik:abc", attestation=_att("client", 1, "ik:zzz")))
    assert other_client == other_key == (403, "intake_key_requires_attestation")


@pytest.mark.asyncio
async def test_public_upload_other_prefix_or_no_key_is_unchanged(_write_key):
    delivery = await _status(_public_upload(key="case-delivery:1:0:slot:abc"))
    nokey = await _status(_public_upload(key=None))
    assert delivery[0] == nokey[0] == 400


@pytest.mark.asyncio
async def test_service_role_ik_key_needs_no_attestation(_write_key):
    got = await _status(_public_upload(role="service", key="ik:abc"))
    assert got[0] == 400


@pytest.mark.asyncio
async def test_public_upload_ik_key_refused_when_no_write_key_configured(monkeypatch):
    from backend.app.core.config import settings

    monkeypatch.setattr(settings, "wa_mirror_crm_write_key", None, raising=False)
    got = await _status(_public_upload(key="ik:abc", attestation=_att("client", 1, "ik:abc")))
    assert got == (403, "intake_key_requires_attestation")


async def _company_upload(role="admin", attestation=None, ref=5):
    from backend.app.routers.crm_enhanced_documents import (
        CompanyDocumentUploadBase64,
        _upload_company_document_impl,
    )

    return await _upload_company_document_impl(
        company_ref=ref,
        data=CompanyDocumentUploadBase64(
            file="not-base64",
            file_name="deed.pdf",
            document_type="deed",
            intake_idempotency_key="ik:abc",
        ),
        pool=MagicMock(),
        current_user={"email": "zz@example.test", "role": role},
        intake_attestation=attestation,
    )


@pytest.mark.asyncio
async def test_company_upload_ik_key_needs_attestation(_write_key):
    refused = await _status(_company_upload())
    wrong_scope = await _status(_company_upload(attestation=_att("company", 6, "ik:abc")))
    ok = await _status(_company_upload(attestation=_att("company", 5, "ik:abc")))
    assert refused == wrong_scope == (403, "intake_key_requires_attestation")
    assert ok[0] == 400


@pytest.mark.asyncio
async def test_attestation_is_bound_to_its_entity_kind(_write_key):
    client_att_on_company = await _status(_company_upload(attestation=_att("client", 5, "ik:abc")))
    company_att_on_client = await _status(
        _public_upload(key="ik:abc", client_id=5, attestation=_att("company", 5, "ik:abc"))
    )
    company_on_company = await _status(_company_upload(attestation=_att("company", 5, "ik:abc")))
    client_on_client = await _status(
        _public_upload(key="ik:abc", client_id=5, attestation=_att("client", 5, "ik:abc"))
    )
    assert (
        client_att_on_company == company_att_on_client == (403, "intake_key_requires_attestation")
    )
    assert company_on_company[0] == client_on_client[0] == 400


def test_the_untagged_attestation_form_is_no_longer_accepted(_write_key):
    import hashlib
    import hmac

    from backend.app.deps.crm_service_write import require_intake_attestation

    legacy = hmac.new(_WRITE_KEY.encode(), b"5:ik:abc", hashlib.sha256).hexdigest()
    with pytest.raises(HTTPException) as exc_info:
        require_intake_attestation({"role": "admin"}, "client", 5, "ik:abc", legacy)
    assert exc_info.value.status_code == 403


@pytest.mark.asyncio
async def test_company_upload_default_attestation_argument_is_refused(_write_key):
    from backend.app.routers.crm_enhanced_documents import (
        CompanyDocumentUploadBase64,
        _upload_company_document_impl,
    )

    got = await _status(
        _upload_company_document_impl(
            company_ref=5,
            data=CompanyDocumentUploadBase64(
                file="not-base64",
                file_name="deed.pdf",
                document_type="deed",
                intake_idempotency_key="ik:abc",
            ),
            pool=MagicMock(),
            current_user={"email": "zz@example.test", "role": "admin"},
        )
    )
    assert got == (403, "intake_key_requires_attestation")


@pytest.fixture
def _upload_http_client(mock_db_pool):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.app.dependencies import get_current_user, get_database_pool
    from backend.app.routers.crm_enhanced_documents import router

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "user-uuid-123",
        "email": "zz@example.test",
        "role": "admin",
    }
    app.dependency_overrides[get_database_pool] = lambda: mock_db_pool
    return TestClient(app)


_UPLOAD_ROUTES = [
    ("/api/crm/clients/5/documents/upload", "client", 5, "passport.pdf", "passport"),
    (
        "/api/crm/companies/5/documents/upload",
        "company",
        5,
        "deed.pdf",
        "deed",
    ),
]


@pytest.mark.parametrize(("path", "kind", "scope", "file_name", "doc_type"), _UPLOAD_ROUTES)
def test_http_header_alias_gates_the_ik_upload(
    _write_key, _upload_http_client, path, kind, scope, file_name, doc_type
):
    body = {
        "file": "not-base64",
        "file_name": file_name,
        "document_type": doc_type,
        "intake_idempotency_key": "ik:abc",
    }
    missing = _upload_http_client.post(path, json=body)
    empty = _upload_http_client.post(path, json=body, headers={"X-Intake-Attestation": ""})
    wrong_kind = _upload_http_client.post(
        path,
        json=body,
        headers={
            "X-Intake-Attestation": _att(
                "company" if kind == "client" else "client", scope, "ik:abc"
            )
        },
    )
    valid = _upload_http_client.post(
        path, json=body, headers={"X-Intake-Attestation": _att(kind, scope, "ik:abc")}
    )
    for refused in (missing, empty, wrong_kind):
        assert refused.status_code == 403
        assert refused.json()["detail"] == "intake_key_requires_attestation"
    assert valid.status_code != 403
    assert valid.status_code == 400
    assert valid.json()["detail"] == "Invalid base64 file content"


# ---------------------------------------------------------------------------
# be-crm-h18 / be-crm-h53 -- a document may only point at the practice or the
# family member of its own client (synthetic ids: client 1 owns practice 10 and
# family member 20, client 2 owns practice 11 and family member 21).
# ---------------------------------------------------------------------------

_OWNED = {("practices", 10, 1), ("client_family_members", 20, 1)}


def _scoped_conn(conn):
    async def fetchval(sql, *args):
        if sql.lstrip().startswith("SELECT 1 FROM"):
            table = sql.split("FROM", 1)[1].split()[0]
            return 1 if (table, args[0], args[1]) in _OWNED else None
        if "INSERT INTO documents" in sql:
            return 42
        return None

    conn.fetchval.side_effect = fetchval
    return conn


def _doc(practice_id=None, family_member_id=None):
    doc = MagicMock()
    doc.document_type = "passport"
    doc.document_category = "immigration"
    doc.file_name = "pass.pdf"
    doc.file_id = None
    doc.file_url = None
    doc.google_drive_file_url = None
    doc.expiry_date = None
    doc.notes = None
    doc.practice_id = practice_id
    doc.family_member_id = family_member_id
    return doc


def _inserts(conn):
    return [c for c in conn.fetchval.await_args_list if "INSERT INTO documents" in c.args[0]]


@pytest.mark.parametrize(
    ("practice_id", "family_member_id", "detail"),
    [
        (11, None, "practice_identity_unresolved"),
        (None, 21, "family_member_identity_unresolved"),
        (10, 21, "family_member_identity_unresolved"),
    ],
)
async def test_create_document_refuses_another_clients_scope(
    mock_db_pool, mock_current_user, practice_id, family_member_id, detail
):
    from backend.app.routers.crm_enhanced_documents import create_document

    conn = _scoped_conn(mock_db_pool._mock_conn)
    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch("backend.app.routers.crm_enhanced_documents.invalidate_cache", new=AsyncMock()),
    ):
        with pytest.raises(HTTPException) as exc:
            await create_document(
                client_id=1,
                data=_doc(practice_id, family_member_id),
                background_tasks=MagicMock(),
                pool=mock_db_pool,
                current_user=mock_current_user,
            )
    assert exc.value.status_code == 409
    assert exc.value.detail == detail
    assert _inserts(conn) == []


async def test_create_document_accepts_own_practice_and_family_member(
    mock_db_pool, mock_current_user
):
    from backend.app.routers.crm_enhanced_documents import create_document

    conn = _scoped_conn(mock_db_pool._mock_conn)
    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch("backend.app.routers.crm_enhanced_documents.invalidate_cache", new=AsyncMock()),
    ):
        result = await create_document(
            client_id=1,
            data=_doc(10, 20),
            background_tasks=MagicMock(),
            pool=mock_db_pool,
            current_user=mock_current_user,
        )
    assert result["id"] == 42
    assert len(_inserts(conn)) == 1


async def test_create_documents_bulk_fails_only_the_item_with_foreign_scope(
    mock_db_pool, mock_current_user
):
    """Same per-item semantics as a foreign file_id: the bad item counts as
    failed, the others in the batch are still inserted."""
    from backend.app.routers.crm_enhanced_documents import create_documents_bulk

    conn = _scoped_conn(mock_db_pool._mock_conn)
    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch("backend.app.routers.crm_enhanced_documents.invalidate_cache", new=AsyncMock()),
    ):
        result = await create_documents_bulk(
            client_id=1,
            documents=[_doc(11, None), _doc(None, 21), _doc(10, 20)],
            background_tasks=MagicMock(),
            pool=mock_db_pool,
            current_user=mock_current_user,
        )
    assert result["inserted"] == 1
    assert result["failed"] == 2
    assert len(_inserts(conn)) == 1


async def test_base64_upload_refuses_another_clients_family_member_before_drive():
    from backend.app.routers.crm_enhanced_documents import (
        DocumentUploadBase64,
        upload_document_base64,
    )

    conn = _scoped_conn(AsyncMock())
    conn.fetchrow.side_effect = [
        {
            "id": 1,
            "full_name": "Client One",
            "google_drive_folder_id": "root",
            "client_type": "individual",
            "phone": None,
            "phone_normalized": None,
        }
    ]
    acquire_cm = MagicMock()
    acquire_cm.__aenter__ = AsyncMock(return_value=conn)
    acquire_cm.__aexit__ = AsyncMock(return_value=False)
    pool = MagicMock()
    pool.acquire = MagicMock(return_value=acquire_cm)
    drive = AsyncMock()
    with patch(
        "backend.app.routers.crm_enhanced_documents.ServiceAccountDriveService",
        return_value=drive,
    ):
        with pytest.raises(HTTPException) as exc:
            await upload_document_base64(
                client_id=1,
                data=DocumentUploadBase64(
                    file="ZmlsZQ==",
                    file_name="scan.pdf",
                    document_type="passport",
                    document_category="personal",
                    family_member_id=21,
                ),
                pool=pool,
                current_user={"email": "staff@example.test", "role": "admin"},
                background_tasks=MagicMock(),
                access_already_verified=True,
            )
    assert exc.value.status_code == 409
    assert exc.value.detail == "family_member_identity_unresolved"
    drive.upload_file_to_folder.assert_not_called()
    assert _inserts(conn) == []


async def test_document_list_joins_family_member_inside_the_clients_scope(
    mock_db_pool, mock_current_user
):
    from backend.app.routers.crm_enhanced_documents import get_client_documents

    mock_db_pool._mock_conn.fetch.return_value = []
    with patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()):
        await get_client_documents(client_id=1, pool=mock_db_pool, current_user=mock_current_user)
    sql = " ".join(mock_db_pool._mock_conn.fetch.await_args.args[0].split())
    assert (
        "LEFT JOIN client_family_members fm ON fm.id = d.family_member_id"
        " AND fm.client_id = d.client_id" in sql
    )


# ============================================================
# reread_client_passports
# ============================================================


@pytest.mark.asyncio
async def test_reread_client_passports_needs_write_access_to_the_client(
    mock_db_pool, mock_current_user
):
    from backend.app.routers.crm_enhanced_documents import reread_client_passports

    module = "backend.app.routers.crm_enhanced_documents"
    verify = AsyncMock()
    requeue = AsyncMock(return_value=1)
    with (
        patch(f"{module}.verify_client_access", new=verify),
        patch(f"{module}.requeue_unavailable", new=requeue),
    ):
        result = await reread_client_passports(1, mock_db_pool, mock_current_user)
        assert result == {"queued": 1}
        assert verify.await_args.kwargs["write"] is True

        verify.side_effect = HTTPException(status_code=403)
        with pytest.raises(HTTPException):
            await reread_client_passports(1, mock_db_pool, mock_current_user)
    requeue.assert_awaited_once()
