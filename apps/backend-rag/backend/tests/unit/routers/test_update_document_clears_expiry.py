"""PATCH update_document: an explicit empty expiry_date clears the stored date.

An explicit ``expiry_date=None`` or ``expiry_date=""`` writes ``expiry_date = NULL``
(and counts as a field to update), while a malformed string or one refused by
``validate_client_document_date`` is refused with 422 (be-crm-h43, owner Q26
2026-12-15) so it can never be stored as no-expiry or silently ignored.
Direct handler calls with mocked pool; invented values only.
"""

from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from backend.app.routers.crm_enhanced import DocumentUpdate
from backend.app.routers.crm_enhanced_documents import update_document

MODULE = "backend.app.routers.crm_enhanced_documents"
ADMIN = {"id": "user-zz-1", "email": "staff@example.test", "role": "admin"}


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
    conn.transaction = MagicMock(return_value=_Tx())
    conn.execute.return_value = "UPDATE 1"
    pool.conn = conn
    return pool


def _updated_set(conn):
    """Map each ``col = $n`` assignment of the UPDATE to its bound value."""
    sql, *args = conn.execute.await_args.args
    pairs = [
        p.strip().split(" = ", 1) for p in sql.split("SET", 1)[1].split("WHERE", 1)[0].split(",")
    ]
    return {c: args[int(s[1:]) - 1] for c, s in pairs if s.startswith("$")}


async def _patch(mock_db_pool, data):
    with (
        patch(f"{MODULE}.verify_client_access", new=AsyncMock()),
        patch(f"{MODULE}.invalidate_cache", new=AsyncMock()),
    ):
        return await update_document(
            client_id=1, doc_id=10, data=data, pool=mock_db_pool, current_user=ADMIN
        )


@pytest.mark.parametrize("empty", [None, ""], ids=["null", "empty-string"])
@pytest.mark.asyncio
async def test_explicit_empty_expiry_alone_sets_null_without_400(mock_db_pool, empty):
    result = await _patch(mock_db_pool, DocumentUpdate(expiry_date=empty))

    assert result == {"success": True}
    assert _updated_set(mock_db_pool.conn) == {"expiry_date": None}


@pytest.mark.asyncio
async def test_explicit_empty_expiry_with_another_field_keeps_parameter_order(mock_db_pool):
    result = await _patch(mock_db_pool, DocumentUpdate(expiry_date="", notes="zz cleared expiry"))

    assert result == {"success": True}
    sql, *args = mock_db_pool.conn.execute.await_args.args
    assert "expiry_date = $1" in sql
    assert "notes = $2" in sql
    assert args == [None, "zz cleared expiry", 10, 1]


@pytest.mark.asyncio
async def test_malformed_expiry_alone_is_refused_422(mock_db_pool):
    with pytest.raises(HTTPException) as exc_info:
        await _patch(mock_db_pool, DocumentUpdate(expiry_date="31/12/2027"))

    assert exc_info.value.status_code == 422
    assert exc_info.value.detail["code"] == "invalid_expiry_date"
    assert "31/12/2027" not in str(exc_info.value.detail)
    mock_db_pool.conn.execute.assert_not_called()


@pytest.mark.asyncio
async def test_malformed_expiry_with_another_field_is_refused_422(mock_db_pool):
    with pytest.raises(HTTPException) as exc_info:
        await _patch(mock_db_pool, DocumentUpdate(expiry_date="31/12/2027", notes="zz kept"))

    assert exc_info.value.status_code == 422
    assert exc_info.value.detail["code"] == "invalid_expiry_date"
    mock_db_pool.conn.execute.assert_not_called()


@pytest.mark.asyncio
async def test_expiry_refused_by_validate_client_document_date_is_422(mock_db_pool):
    mock_data = MagicMock()
    mock_data.model_dump.return_value = {"expiry_date": "0001-01-01", "notes": "zz kept"}
    mock_data.file_id = None

    with pytest.raises(HTTPException) as exc_info:
        await _patch(mock_db_pool, mock_data)

    assert exc_info.value.status_code == 422
    assert exc_info.value.detail["code"] == "invalid_expiry_date"
    mock_db_pool.conn.execute.assert_not_called()


@pytest.mark.asyncio
async def test_valid_expiry_binds_a_date(mock_db_pool):
    result = await _patch(mock_db_pool, DocumentUpdate(expiry_date="2030-01-31"))

    assert result == {"success": True}
    bound = _updated_set(mock_db_pool.conn)
    assert bound == {"expiry_date": date(2030, 1, 31)}
    assert type(bound["expiry_date"]) is date


@pytest.mark.asyncio
async def test_omitted_expiry_is_not_in_the_set(mock_db_pool):
    result = await _patch(mock_db_pool, DocumentUpdate(notes="zz notes only"))

    assert result == {"success": True}
    assert _updated_set(mock_db_pool.conn) == {"notes": "zz notes only"}


@pytest.mark.asyncio
async def test_none_for_another_field_is_still_skipped(mock_db_pool):
    with pytest.raises(HTTPException) as exc_info:
        await _patch(mock_db_pool, DocumentUpdate(notes=None))

    assert exc_info.value.status_code == 400
    assert exc_info.value.detail == "No fields to update"
    mock_db_pool.conn.execute.assert_not_called()
