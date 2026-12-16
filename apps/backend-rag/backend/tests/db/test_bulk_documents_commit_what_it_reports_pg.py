"""The bulk document upload commits exactly what it reports, on a real Postgres.

Three items go through ``create_documents_bulk`` against ``db_tx``; the middle
one violates the ``documents.document_type`` varchar(100) limit. Without a
savepoint per item, PostgreSQL would abort the whole transaction and roll back
the first item too, while the handler still reported it as inserted. With the
savepoint, the table must hold exactly the ids the response reports, and the
OCR scheduling must name exactly those ids. Invented names only; the outer
``db_tx`` transaction rolls everything back at teardown.
"""

from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import BackgroundTasks

from backend.app.routers.crm_enhanced import DocumentCreate
from backend.app.routers.crm_enhanced_documents import create_documents_bulk

MODULE = "backend.app.routers.crm_enhanced_documents"

TOO_LONG = "x" * 101  # documents.document_type is varchar(100)


class _Pool:
    """The acquire() double the route expects, around the db_tx connection."""

    def __init__(self, conn):
        self._conn = conn

    def acquire(self):
        conn = self._conn
        cm = MagicMock()
        cm.__aenter__ = AsyncMock(return_value=conn)
        cm.__aexit__ = AsyncMock(return_value=False)
        return cm


@pytest.mark.asyncio
async def test_bulk_documents_commit_exactly_what_the_response_reports(db_tx):
    # Migration 061 shape; the local scratch DBs that predate it lack the column.
    await db_tx.execute(
        "ALTER TABLE documents ADD COLUMN IF NOT EXISTS ocr_status VARCHAR(20) DEFAULT NULL"
    )
    client_id = await db_tx.fetchval(
        "INSERT INTO clients (full_name) VALUES ('zz bulk commit docs') RETURNING id"
    )
    documents = [
        DocumentCreate(
            document_type="passport", file_name="zz-bulk-a.pdf", file_id="zz-bulk-file-a"
        ),
        DocumentCreate(document_type=TOO_LONG, file_name="zz-bulk-b.pdf", file_id="zz-bulk-file-b"),
        DocumentCreate(
            document_type="passport", file_name="zz-bulk-c.pdf", file_id="zz-bulk-file-c"
        ),
    ]

    with (
        patch(f"{MODULE}.verify_client_access", new=AsyncMock()),
        patch(
            f"{MODULE}.assert_drive_file_belongs_to_client",
            new=AsyncMock(),
        ),
        patch(f"{MODULE}.invalidate_cache", new=AsyncMock()),
        patch(f"{MODULE}._schedule_upload_ocr") as schedule_ocr,
    ):
        result = await create_documents_bulk(
            client_id=client_id,
            documents=documents,
            background_tasks=BackgroundTasks(),
            pool=_Pool(db_tx),
            current_user={"email": "staff@example.test", "role": "admin"},
        )

    assert result["success"] is True
    assert result["inserted"] == 2
    assert result["failed"] == 1
    assert result["failures"][0]["index"] == 1
    assert isinstance(result["failures"][0]["error_type"], str)

    reported = sorted(result["document_ids"])
    assert len(reported) == 2
    in_table = sorted(
        [
            row["id"]
            for row in await db_tx.fetch(
                "SELECT id FROM documents WHERE client_id = $1 ORDER BY id", client_id
            )
        ]
    )
    assert in_table == reported

    # OCR is scheduled only for the ids that really committed.
    scheduled = {call.args[6] for call in schedule_ocr.call_args_list}
    assert scheduled == set(reported)


@pytest.mark.asyncio
async def test_bulk_invalid_expiry_fails_only_that_item_pg(db_tx):
    # Migration 061 shape; the local scratch DBs that predate it lack the column.
    await db_tx.execute(
        "ALTER TABLE documents ADD COLUMN IF NOT EXISTS ocr_status VARCHAR(20) DEFAULT NULL"
    )
    client_id = await db_tx.fetchval(
        "INSERT INTO clients (full_name) VALUES ('zz bulk expiry docs') RETURNING id"
    )
    documents = [
        DocumentCreate(
            document_type="passport",
            file_name="zz-bulk-exp-a.pdf",
            file_id="zz-bulk-exp-file-a",
            expiry_date="2027-12-31",
        ),
        DocumentCreate(
            document_type="passport",
            file_name="zz-bulk-exp-b.pdf",
            file_id="zz-bulk-exp-file-b",
            expiry_date="31/12/2027",
        ),
        DocumentCreate(
            document_type="passport",
            file_name="zz-bulk-exp-c.pdf",
            file_id="zz-bulk-exp-file-c",
            expiry_date=None,
        ),
    ]

    with (
        patch(f"{MODULE}.verify_client_access", new=AsyncMock()),
        patch(
            f"{MODULE}.assert_drive_file_belongs_to_client",
            new=AsyncMock(),
        ),
        patch(f"{MODULE}.invalidate_cache", new=AsyncMock()),
        patch(f"{MODULE}._schedule_upload_ocr") as schedule_ocr,
    ):
        result = await create_documents_bulk(
            client_id=client_id,
            documents=documents,
            background_tasks=BackgroundTasks(),
            pool=_Pool(db_tx),
            current_user={"email": "staff@example.test", "role": "admin"},
        )

    assert result["success"] is True
    assert result["inserted"] == 2
    assert result["failed"] == 1
    assert result["failures"] == [
        {"index": 1, "error_type": "invalid_expiry_date", "reason": "invalid_expiry_date"}
    ]
    assert "31/12/2027" not in str(result)

    rows = await db_tx.fetch(
        "SELECT file_name, expiry_date FROM documents WHERE client_id = $1 ORDER BY id",
        client_id,
    )
    assert [r["file_name"] for r in rows] == ["zz-bulk-exp-a.pdf", "zz-bulk-exp-c.pdf"]
    assert rows[0]["expiry_date"] == date(2027, 12, 31)
    assert rows[1]["expiry_date"] is None

    scheduled = {call.args[6] for call in schedule_ocr.call_args_list}
    assert scheduled == set(result["document_ids"])
