"""Bulk document upload logs must carry no client-supplied text.

The per-item failure and invalid-expiry log calls of ``create_documents_bulk``
may log only the batch index, the client id via ``id_fact`` and one
``error_word`` — never a file name, a note or a typed value: asyncpg exception
text appends DETAIL, which for a CHECK violation can contain the failing row.
"""

import logging
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

ROUTER_LOGGER = "backend.app.routers.crm_enhanced_documents"

FILE_MARKER = "zz-marker-file.pdf"
NOTE_MARKER = "zz-marker-note"
DATE_MARKER = "zz-marker-date"
_MARKERS = (FILE_MARKER, NOTE_MARKER, DATE_MARKER)


class _Savepoint:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class _BulkFakeConn:
    """Fails the INSERT for one file_name, like a CHECK violation whose
    DETAIL names the failing row (file name, notes)."""

    def __init__(self, failing_file_name):
        self._failing_file_name = failing_file_name
        self._next_id = 100

    def transaction(self):
        return _Savepoint()

    async def fetchval(self, sql, *args):
        if "INSERT INTO documents" in sql:
            if args[3] == self._failing_file_name:
                raise ValueError(
                    "new row for relation documents violates check constraint: "
                    f"(file_name={args[3]}, notes={args[8]})"
                )
            self._next_id += 1
            return self._next_id
        return None

    async def execute(self, sql, *args):
        return None


def _pool(conn):
    acquire_cm = MagicMock()
    acquire_cm.__aenter__ = AsyncMock(return_value=conn)
    acquire_cm.__aexit__ = AsyncMock(return_value=False)
    pool = MagicMock()
    pool.acquire = MagicMock(return_value=acquire_cm)
    return pool


def _doc(**overrides):
    doc = MagicMock()
    doc.document_type = "passport"
    doc.document_category = "immigration"
    doc.file_name = "plain-file.pdf"
    doc.file_id = None
    doc.file_url = None
    doc.google_drive_file_url = None
    doc.expiry_date = None
    doc.notes = None
    doc.family_member_id = None
    doc.practice_id = None
    for key, value in overrides.items():
        setattr(doc, key, value)
    return doc


async def _run_bulk(conn, documents):
    from backend.app.routers.crm_enhanced_documents import create_documents_bulk

    with (
        patch("backend.app.routers.crm_enhanced_documents.verify_client_access", new=AsyncMock()),
        patch("backend.app.routers.crm_enhanced_documents.invalidate_cache", new=AsyncMock()),
        patch("backend.app.routers.crm_enhanced_documents._schedule_upload_ocr", new=MagicMock()),
    ):
        return await create_documents_bulk(
            client_id=1,
            documents=documents,
            background_tasks=MagicMock(),
            pool=_pool(conn),
            current_user={"email": "staff@example.test", "role": "admin"},
        )


def _assert_no_markers(records):
    for record in records:
        text = record.getMessage()
        args = record.args if isinstance(record.args, tuple) else (record.args,)
        for value in args:
            text += " " + str(value)
        for marker in _MARKERS:
            assert marker not in text, f"{marker!r} leaked into a log record: {text}"


def _router_records(caplog):
    records = [r for r in caplog.records if r.name == ROUTER_LOGGER]
    assert records, "no log records captured for the router's logger"
    return records


@pytest.mark.asyncio
async def test_failed_insert_log_carries_index_and_error_word_only(caplog):
    conn = _BulkFakeConn(failing_file_name=FILE_MARKER)
    documents = [
        _doc(file_name=FILE_MARKER, notes=NOTE_MARKER),
        _doc(file_name="ok-file.pdf"),
    ]

    with caplog.at_level(logging.DEBUG, ROUTER_LOGGER):
        result = await _run_bulk(conn, documents)

    assert result["inserted"] == 1
    assert result["failed"] == 1
    assert result["failures"] == [{"index": 0, "error_type": "ValueError"}]

    records = _router_records(caplog)
    _assert_no_markers(records)
    error_records = [r for r in records if r.levelno == logging.ERROR]
    assert len(error_records) == 1
    assert error_records[0].args == (0, "1", "value")


@pytest.mark.asyncio
async def test_invalid_expiry_fails_the_item_and_logs_no_typed_value(caplog):
    conn = _BulkFakeConn(failing_file_name=None)
    documents = [_doc(file_name=DATE_MARKER, expiry_date=DATE_MARKER)]

    with caplog.at_level(logging.DEBUG, ROUTER_LOGGER):
        result = await _run_bulk(conn, documents)

    assert result["inserted"] == 0
    assert result["failed"] == 1
    assert result["failures"] == [
        {"index": 0, "error_type": "invalid_expiry_date", "reason": "invalid_expiry_date"}
    ]

    records = _router_records(caplog)
    _assert_no_markers(records)
    warning_records = [r for r in records if r.levelno == logging.WARNING]
    assert len(warning_records) == 1
    assert warning_records[0].args == (0, "1")
