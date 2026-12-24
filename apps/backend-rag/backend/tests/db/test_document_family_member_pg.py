"""PATCH document family_member_id on a real Postgres.

Drives ``update_document`` through ``db_tx``: the column really changes to
the family member, then back to NULL (the client in person); a member of
another client is refused 409 ``family_member_identity_unresolved`` and the
row is unchanged (be-crm-h43b). Invented values only; the outer ``db_tx``
transaction rolls everything back at teardown.
"""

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
async def test_patch_family_member_roundtrip_and_foreign_member_409(db_tx):
    client_id = await db_tx.fetchval(
        "INSERT INTO clients (full_name) VALUES ('zz belongs-to client') RETURNING id"
    )
    # The hosted schema has this table (ci_bootstrap_schema.py). A partial local
    # one may not: created here, rolled back, with the same NOT NULL columns.
    await db_tx.execute(
        "CREATE TABLE IF NOT EXISTS client_family_members "
        "(id serial PRIMARY KEY, client_id integer NOT NULL, "
        "full_name varchar(255) NOT NULL, relationship varchar(50) NOT NULL)"
    )
    member_id = await db_tx.fetchval(
        "INSERT INTO client_family_members (client_id, full_name, relationship) "
        "VALUES ($1, 'zz member', 'child') RETURNING id",
        client_id,
    )
    other_client_id = await db_tx.fetchval(
        "INSERT INTO clients (full_name) VALUES ('zz other client') RETURNING id"
    )
    other_member_id = await db_tx.fetchval(
        "INSERT INTO client_family_members (client_id, full_name, relationship) "
        "VALUES ($1, 'zz stranger', 'child') RETURNING id",
        other_client_id,
    )
    doc_id = await db_tx.fetchval(
        """
        INSERT INTO documents (client_id, document_type, file_name)
        VALUES ($1, 'passport', 'zz-belongs-to.pdf')
        RETURNING id
        """,
        client_id,
    )

    with (
        patch(f"{MODULE}.verify_client_access", new=AsyncMock()),
        patch(f"{MODULE}.invalidate_cache", new=AsyncMock()),
    ):
        result = await update_document(
            client_id=client_id,
            doc_id=doc_id,
            data=DocumentUpdate(family_member_id=member_id),
            pool=_Pool(db_tx),
            current_user=STAFF,
        )
        assert result == {"success": True}
        stored = await db_tx.fetchval(
            "SELECT family_member_id FROM documents WHERE id = $1", doc_id
        )
        assert stored == member_id

        result = await update_document(
            client_id=client_id,
            doc_id=doc_id,
            data=DocumentUpdate(family_member_id=None),
            pool=_Pool(db_tx),
            current_user=STAFF,
        )
        assert result == {"success": True}
        stored = await db_tx.fetchval(
            "SELECT family_member_id FROM documents WHERE id = $1", doc_id
        )
        assert stored is None

        await db_tx.execute(
            "UPDATE documents SET family_member_id = $1 WHERE id = $2",
            member_id,
            doc_id,
        )
        with pytest.raises(HTTPException) as exc_info:
            await update_document(
                client_id=client_id,
                doc_id=doc_id,
                data=DocumentUpdate(family_member_id=other_member_id),
                pool=_Pool(db_tx),
                current_user=STAFF,
            )
        assert exc_info.value.status_code == 409
        assert exc_info.value.detail == "family_member_identity_unresolved"

    unchanged = await db_tx.fetchval("SELECT family_member_id FROM documents WHERE id = $1", doc_id)
    assert unchanged == member_id
