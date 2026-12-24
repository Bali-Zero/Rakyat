"""PATCH update_document: "Belongs To" (family_member_id) is saved.

An explicit ``family_member_id`` is written to the column — a number for a
family member, null for the client in person — while an absent field leaves
the column out of the UPDATE (be-crm-h43b: the modal sent the field but
``DocumentUpdate`` dropped it). A member id that does not belong to the
client is refused 409 ``family_member_identity_unresolved`` before anything
is written. Direct handler calls with mocked pool; invented values only.
"""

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


async def _patch(mock_db_pool, data, access=None):
    with (
        patch(f"{MODULE}.verify_client_access", new=access or AsyncMock()),
        patch(f"{MODULE}.invalidate_cache", new=AsyncMock()),
    ):
        return await update_document(
            client_id=1, doc_id=10, data=data, pool=mock_db_pool, current_user=ADMIN
        )


@pytest.mark.asyncio
async def test_set_to_a_family_member_writes_the_column(mock_db_pool):
    result = await _patch(mock_db_pool, DocumentUpdate(family_member_id=7))

    assert result == {"success": True}
    assert _updated_set(mock_db_pool.conn) == {"family_member_id": 7}
    # The scope check looked the member up for THIS client.
    mock_db_pool.conn.fetchval.assert_awaited_once_with(
        "SELECT 1 FROM client_family_members WHERE id = $1 AND client_id = $2", 7, 1
    )


@pytest.mark.asyncio
async def test_null_files_the_document_back_under_the_client(mock_db_pool):
    result = await _patch(mock_db_pool, DocumentUpdate(family_member_id=None))

    assert result == {"success": True}
    assert _updated_set(mock_db_pool.conn) == {"family_member_id": None}
    # Null means "the client in person": no scope lookup needed.
    mock_db_pool.conn.fetchval.assert_not_called()


@pytest.mark.asyncio
async def test_absent_family_member_id_is_not_in_the_update(mock_db_pool):
    result = await _patch(mock_db_pool, DocumentUpdate(notes="zz notes only"))

    assert result == {"success": True}
    assert _updated_set(mock_db_pool.conn) == {"notes": "zz notes only"}
    mock_db_pool.conn.fetchval.assert_not_called()


@pytest.mark.asyncio
async def test_member_of_another_client_is_409_and_nothing_written(mock_db_pool):
    mock_db_pool.conn.fetchval.return_value = None  # no such member for this client

    with pytest.raises(HTTPException) as exc_info:
        await _patch(mock_db_pool, DocumentUpdate(family_member_id=7))

    assert exc_info.value.status_code == 409
    assert exc_info.value.detail == "family_member_identity_unresolved"
    mock_db_pool.conn.execute.assert_not_called()


@pytest.mark.asyncio
async def test_only_null_payload_is_a_valid_update(mock_db_pool):
    result = await _patch(mock_db_pool, DocumentUpdate(family_member_id=None))

    assert result == {"success": True}
    sql, *args = mock_db_pool.conn.execute.await_args.args
    assert "family_member_id = $1" in sql
    assert args == [None, 10, 1]


@pytest.mark.asyncio
async def test_other_null_fields_are_still_skipped(mock_db_pool):
    result = await _patch(mock_db_pool, DocumentUpdate(notes=None, family_member_id=7))

    assert result == {"success": True}
    assert _updated_set(mock_db_pool.conn) == {"family_member_id": 7}


@pytest.mark.asyncio
async def test_reader_without_write_access_is_refused_before_any_write(mock_db_pool):
    deny = AsyncMock(side_effect=HTTPException(status_code=403, detail="Write access required"))

    with pytest.raises(HTTPException) as exc_info:
        await _patch(mock_db_pool, DocumentUpdate(family_member_id=7), access=deny)

    assert exc_info.value.status_code == 403
    mock_db_pool.conn.execute.assert_not_called()
    mock_db_pool.conn.fetchval.assert_not_called()
