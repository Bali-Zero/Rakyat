"""POST /api/crm/practices/{id}/documents/add and the documents guard of PATCH (be-crm-5).

Synthetic data only. Mocked connection, the style of TestAddDocument in test_crm_practices.py.
"""

import json
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from backend.app.routers import crm_practices
from backend.app.routers.crm_practices import add_document_to_practice

DRIVE_ID = "1AbCdEfGhIjKlMn"
OWNER = {"email": "  Synthetic.Owner@Example.INVALID ", "role": "team"}
COLLEAGUE = "synthetic.colleague@example.invalid"


def _row(documents: Any, owner: str = "synthetic.owner@example.invalid") -> dict:
    return {"documents": documents, "created_by": owner, "assigned_to": owner}


async def _add(pool, user=OWNER, name="Passport Copy", drive=DRIVE_ID, uploaded_by=COLLEAGUE):
    with patch.object(crm_practices, "invalidate_cache", new=AsyncMock()):
        return await add_document_to_practice(
            request=MagicMock(),
            practice_id=1,
            document_name=name,
            drive_file_id=drive,
            uploaded_by=uploaded_by,
            db_pool=pool,
            current_user=user,
        )


def _stored(conn: AsyncMock) -> list:
    conn.execute.assert_awaited_once()
    sql, payload, practice_id = conn.execute.await_args.args
    assert "$1::text::jsonb" in sql and practice_id == 1
    assert isinstance(payload, str)
    return json.loads(payload)


@pytest.mark.asyncio
async def test_uploaded_by_is_the_session_user_never_the_query(mock_db_pool, mock_db_conn):
    mock_db_conn.fetchrow = AsyncMock(return_value=_row([]))
    result = await _add(mock_db_pool, uploaded_by=COLLEAGUE)
    assert result["document"]["uploaded_by"] == "synthetic.owner@example.invalid"
    stored = _stored(mock_db_conn)
    assert [d["uploaded_by"] for d in stored] == ["synthetic.owner@example.invalid"]
    assert result["total_documents"] == 1


@pytest.mark.asyncio
async def test_the_row_is_read_locked_inside_a_transaction(mock_db_pool, mock_db_conn):
    mock_db_conn.fetchrow = AsyncMock(return_value=_row([]))
    await _add(mock_db_pool)
    assert "FOR UPDATE" in mock_db_conn.fetchrow.await_args.args[0]
    mock_db_conn.transaction.assert_called_once()


@pytest.mark.parametrize(
    "bad_id", ["has space1234", "with/slash1234", "a" * 9, "a" * 257, "dot.dot.dot12", ""]
)
@pytest.mark.asyncio
async def test_invalid_drive_id_is_422_before_any_database_access(
    mock_db_pool, mock_db_conn, bad_id
):
    with pytest.raises(HTTPException) as caught:
        await _add(mock_db_pool, drive=bad_id)
    assert caught.value.status_code == 422
    assert caught.value.detail == "drive_file_id is not a valid Drive file id"
    mock_db_pool.acquire.assert_not_called()
    mock_db_conn.fetchrow.assert_not_awaited()
    mock_db_conn.execute.assert_not_awaited()


@pytest.mark.parametrize("bad_name", ["", "   ", "\t\n", "n" * 201])
@pytest.mark.asyncio
async def test_empty_or_long_document_name_is_422_before_any_database_access(
    mock_db_pool, mock_db_conn, bad_name
):
    with pytest.raises(HTTPException) as caught:
        await _add(mock_db_pool, name=bad_name)
    assert caught.value.status_code == 422
    mock_db_pool.acquire.assert_not_called()
    mock_db_conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_document_name_is_stripped_and_a_200_character_name_passes(
    mock_db_pool, mock_db_conn
):
    mock_db_conn.fetchrow = AsyncMock(return_value=_row([]))
    await _add(mock_db_pool, name="  " + "n" * 200 + "  ")
    assert _stored(mock_db_conn)[0]["name"] == "n" * 200


@pytest.mark.parametrize(
    "stored",
    [
        {"invoice": {"number": "INV-SYNTH-1", "total": 1000}},
        json.dumps({"invoice": {"number": "INV-SYNTH-1"}}),
        json.dumps(json.dumps({"invoice": {"number": "INV-SYNTH-1"}})),
        json.dumps("a string scalar"),
    ],
)
@pytest.mark.asyncio
async def test_documents_holding_the_invoice_record_is_409_and_nothing_is_written(
    mock_db_pool, mock_db_conn, stored
):
    mock_db_conn.fetchrow = AsyncMock(return_value=_row(stored))
    with pytest.raises(HTTPException) as caught:
        await _add(mock_db_pool)
    assert caught.value.status_code == 409
    assert caught.value.detail["code"] == "documents_hold_invoice_record"
    assert "document intake" in caught.value.detail["message"]
    mock_db_conn.execute.assert_not_awaited()


@pytest.mark.parametrize("empty", [None, [], "[]"])
@pytest.mark.asyncio
async def test_none_and_empty_list_work(mock_db_pool, mock_db_conn, empty):
    mock_db_conn.fetchrow = AsyncMock(return_value=_row(empty))
    result = await _add(mock_db_pool)
    assert result["success"] is True and result["total_documents"] == 1
    assert [d["drive_file_id"] for d in _stored(mock_db_conn)] == [DRIVE_ID]


@pytest.mark.asyncio
async def test_an_existing_list_is_appended_to_not_replaced(mock_db_pool, mock_db_conn):
    first = {"name": "Earlier", "drive_file_id": "0123456789", "status": "received"}
    mock_db_conn.fetchrow = AsyncMock(return_value=_row(json.dumps([first])))
    result = await _add(mock_db_pool)
    stored = _stored(mock_db_conn)
    assert stored[0] == first and stored[1]["status"] == "received"
    assert result["total_documents"] == 2


@pytest.mark.asyncio
async def test_a_non_owner_is_still_403_and_nothing_is_written(mock_db_pool, mock_db_conn):
    mock_db_conn.fetchrow = AsyncMock(return_value=_row([], owner=COLLEAGUE))
    with pytest.raises(HTTPException) as caught:
        await _add(mock_db_pool)
    assert caught.value.status_code == 403
    mock_db_conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_missing_practice_is_404(mock_db_pool, mock_db_conn):
    mock_db_conn.fetchrow = AsyncMock(return_value=None)
    with pytest.raises(HTTPException) as caught:
        await _add(mock_db_pool)
    assert caught.value.status_code == 404


def test_the_http_layer_declares_the_limits_and_ignores_uploaded_by():
    import inspect

    params = inspect.signature(add_document_to_practice).parameters
    name, drive, by = (params[k].default for k in ("document_name", "drive_file_id", "uploaded_by"))
    assert [m.max_length for m in name.metadata if hasattr(m, "max_length")] == [200]
    assert [m.min_length for m in drive.metadata if hasattr(m, "min_length")] == [10]
    assert [m.max_length for m in drive.metadata if hasattr(m, "max_length")] == [256]
    assert by.default is None and by.deprecated is True


@pytest.mark.parametrize(
    "raw, holds",
    [
        (None, False),
        ([], False),
        ("[]", False),
        ([{"name": "x"}], False),
        ({"invoice": {}}, True),
        ('{"invoice": {}}', True),
        ('"{\\"invoice\\": {}}"', True),
    ],
)
def test_the_shape_test_shared_by_add_and_patch(raw, holds):
    assert crm_practices._documents_hold_invoice_record(raw) is holds
