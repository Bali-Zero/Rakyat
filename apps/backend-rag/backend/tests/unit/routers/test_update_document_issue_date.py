"""PATCH update_document: staff can set a document's issue date by hand.

``DocumentUpdate`` used to drop ``issue_date``, so a visa whose scan was not
read stayed "Not recorded" on the client card. The field follows the
``expiry_date`` contract: an ISO date is stored, null or "" clears, anything
else is a 422 that never echoes the value. Direct handler calls with mocked
pool; invented values only.
"""

import json
from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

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
def conn():
    conn = AsyncMock()
    conn.transaction = MagicMock(return_value=_Tx())
    conn.execute.return_value = "UPDATE 1"
    return conn


async def _patch(conn, data):
    acquire_cm = MagicMock()
    acquire_cm.__aenter__ = AsyncMock(return_value=conn)
    acquire_cm.__aexit__ = AsyncMock(return_value=False)
    pool = MagicMock()
    pool.acquire = MagicMock(return_value=acquire_cm)
    with (
        patch(f"{MODULE}.verify_client_access", new=AsyncMock()),
        patch(f"{MODULE}.invalidate_cache", new=AsyncMock()),
    ):
        return await update_document(
            client_id=1, doc_id=10, data=data, pool=pool, current_user=ADMIN
        )


@pytest.mark.asyncio
async def test_iso_issue_date_is_stored(conn):
    assert await _patch(conn, DocumentUpdate(issue_date="2026-11-10")) == {"success": True}
    sql, *args = conn.execute.await_args.args
    assert "issue_date = $1" in sql
    assert "expiry_date" not in sql
    assert args[0] == date(2026, 11, 10)


@pytest.mark.asyncio
@pytest.mark.parametrize("empty", [None, ""], ids=["null", "empty-string"])
async def test_explicit_null_or_empty_clears(conn, empty):
    assert await _patch(conn, DocumentUpdate(issue_date=empty)) == {"success": True}
    sql, *args = conn.execute.await_args.args
    assert "issue_date = $1" in sql
    assert args[0] is None


@pytest.mark.asyncio
async def test_absent_issue_date_is_untouched(conn):
    await _patch(conn, DocumentUpdate(expiry_date="2027-12-31"))
    assert "issue_date" not in conn.execute.await_args.args[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", ["31/12/2026", "2026-13-01", "not-a-date"])
async def test_malformed_issue_date_is_refused_and_nothing_is_written(conn, bad):
    with pytest.raises(HTTPException) as exc_info:
        await _patch(conn, DocumentUpdate(issue_date=bad, notes="zz kept"))
    assert exc_info.value.status_code == 422
    detail = exc_info.value.detail
    assert detail["code"] == "invalid_issue_date"
    assert detail["field"] == "issue_date"
    assert bad not in json.dumps(detail)
    conn.execute.assert_not_called()


@pytest.mark.parametrize("bad", ["0001-01-01", "9999-12-31"])
def test_out_of_range_issue_date_is_refused_by_the_model(bad):
    with pytest.raises(ValidationError):
        DocumentUpdate(issue_date=bad)
