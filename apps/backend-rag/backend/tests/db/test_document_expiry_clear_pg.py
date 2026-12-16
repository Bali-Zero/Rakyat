"""PATCH document expiry_date clears to NULL on a real Postgres.

Drives ``update_document`` through ``db_tx``: an explicit ``expiry_date=None``
sets the stored 2030-01-31 to NULL, while a malformed string is refused with
422 (be-crm-h43, owner Q26 2026-12-15) and leaves the stored date untouched.
Invented values only; the outer ``db_tx`` transaction rolls everything back at
teardown.
"""

from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from backend.app.routers.crm_enhanced import DocumentUpdate
from backend.app.routers.crm_enhanced_documents import update_document

MODULE = "backend.app.routers.crm_enhanced_documents"
STAFF = {"email": "staff@example.test", "role": "admin"}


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
async def test_patch_null_expiry_clears_the_column_and_malformed_is_422(db_tx):
    client_id = await db_tx.fetchval(
        "INSERT INTO clients (full_name) VALUES ('zz expiry clear client') RETURNING id"
    )
    doc_id = await db_tx.fetchval(
        """
        INSERT INTO documents (client_id, document_type, file_name, expiry_date)
        VALUES ($1, 'passport', 'zz-expiry-clear.pdf', $2)
        RETURNING id
        """,
        client_id,
        date(2030, 1, 31),
    )

    with (
        patch(f"{MODULE}.verify_client_access", new=AsyncMock()),
        patch(f"{MODULE}.invalidate_cache", new=AsyncMock()),
    ):
        result = await update_document(
            client_id=client_id,
            doc_id=doc_id,
            data=DocumentUpdate(expiry_date=None),
            pool=_Pool(db_tx),
            current_user=STAFF,
        )

        assert result == {"success": True}
        cleared = await db_tx.fetchval("SELECT expiry_date FROM documents WHERE id = $1", doc_id)
        assert cleared is None

        await db_tx.execute(
            "UPDATE documents SET expiry_date = $1 WHERE id = $2",
            date(2030, 1, 31),
            doc_id,
        )
        with pytest.raises(HTTPException) as exc_info:
            await update_document(
                client_id=client_id,
                doc_id=doc_id,
                data=DocumentUpdate(expiry_date="31/12/2027"),
                pool=_Pool(db_tx),
                current_user=STAFF,
            )
        assert exc_info.value.status_code == 422
        assert exc_info.value.detail["code"] == "invalid_expiry_date"
        assert "31/12/2027" not in str(exc_info.value.detail)

    unchanged = await db_tx.fetchval("SELECT expiry_date FROM documents WHERE id = $1", doc_id)
    assert unchanged == date(2030, 1, 31)
