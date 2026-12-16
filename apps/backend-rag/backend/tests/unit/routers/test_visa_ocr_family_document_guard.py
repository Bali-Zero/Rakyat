"""The visa OCR client sync carries the family-member guard in its own statement.

Behaviour on real tables is in
`tests/app/routers/test_visa_ocr_family_document_keeps_client_visa_pg.py`; this
unit test pins the statement shape where no database is available: the
`UPDATE clients` binds the document id and skips a family member's document.
Synthetic values only.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.tests.unit.routers.visa_ocr_fixture import visa_read

_OCR = {
    "visa_type": "ITK",
    "permit_kind": "itk",
    "visa_index": "D122B15",
    "visa_number": "SYN-0001",
    "expiry_date": "2027-12-31",
    "issue_date": "2026-11-01",
    "passport_number": "X1234567",
}


async def _client_sync_call(
    mock_db_pool: MagicMock, mock_db_conn: AsyncMock, doc_id: int | None
) -> Any:
    from backend.app.routers.crm_enhanced import _auto_ocr_visa

    mock_db_conn.execute = AsyncMock(return_value="UPDATE 1")
    with visa_read(mock_db_pool, _OCR, passport="X1234567"):
        result = await _auto_ocr_visa(mock_db_pool, 42, "synthetic-file", doc_id)
    assert result["success"] is True
    syncs = [c for c in mock_db_conn.execute.await_args_list if "UPDATE clients" in c.args[0]]
    assert len(syncs) == 1, "the client sync runs exactly one statement"
    return syncs[0]


@pytest.mark.asyncio
async def test_client_sync_skips_a_family_member_document(
    mock_db_pool: MagicMock, mock_db_conn: AsyncMock
) -> None:
    call = await _client_sync_call(mock_db_pool, mock_db_conn, doc_id=5)
    sql = " ".join(call.args[0].split())

    assert "EXISTS (SELECT 1 FROM documents WHERE id=$5 AND family_member_id IS NULL" in sql
    assert "AND client_id=$4 AND lower(btrim(coalesce(subfolder,'')))<>'previous visa'" in sql
    assert "AND crm_visa_ocr_candidate(documents)" in sql
    assert call.args[4:6] == (42, 5)


@pytest.mark.asyncio
async def test_client_sync_still_writes_the_client_visa_fields(
    mock_db_pool: MagicMock, mock_db_conn: AsyncMock
) -> None:
    call = await _client_sync_call(mock_db_pool, mock_db_conn, doc_id=None)
    sql = call.args[0]

    assert "SET visa_expiry_date=$1,current_visa_type=$2" in sql
    assert "D12" in call.args and "X1234567" in call.args and 42 in call.args
