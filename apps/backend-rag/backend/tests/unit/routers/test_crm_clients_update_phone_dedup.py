"""PATCH /api/crm/clients/{client_id} duplicate-phone gate (Q11).

Editing a client's phone or whatsapp to a number another live client owns is
blocked with the same 409 duplicate_phone detail as create, unless the caller
confirms with allow_duplicate_phone=True. Resubmitting a number the row already
holds (in any formatting) is not a change and passes without a dedup lookup.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from backend.app.routers.crm_clients import ClientUpdate, update_client
from backend.db.repositories.client_repository import DUP_OWNER_SQL

MOD = "backend.app.routers.crm_clients"
CURRENT_ROW = {
    "phone": "081100000001",
    "phone_normalized": "81100000001",
    "whatsapp": "+62 811-0000-0001",
}
OTHER_OWNER = {
    "id": 11654,
    "full_name": "Synthetic Existing Owner",
    "assigned_to": "owner@example.test",
}
NEW_PHONE = "+6282200000002"


@pytest.fixture
def sample_client_row() -> dict[str, Any]:
    now = datetime.now(tz=timezone.utc)
    return {
        "id": 1,
        "uuid": str(uuid.uuid4()),
        "full_name": "Synthetic Target Client",
        "email": "target@example.test",
        "phone": CURRENT_ROW["phone"],
        "whatsapp": CURRENT_ROW["whatsapp"],
        "status": "active",
        "client_type": "individual",
        "assigned_to": "staff@example.test",
        "created_at": now,
        "updated_at": now,
    }


def _fetchrow_router(
    *,
    current_row: dict[str, Any] | None,
    dup_row: dict[str, Any] | None,
    updated_row: dict[str, Any],
):
    async def _fetchrow(sql: str, *args: Any) -> Any:
        if "SELECT phone, phone_normalized, whatsapp" in sql:
            return current_row
        if sql == DUP_OWNER_SQL:
            return dup_row
        if sql.lstrip().startswith("UPDATE clients"):
            return updated_row
        return None

    return _fetchrow


async def _run_update(
    mock_db_pool: MagicMock,
    mock_current_user: dict[str, Any],
    sample_client_row: dict[str, Any],
    updates: ClientUpdate,
    *,
    current_row: dict[str, Any] | None = CURRENT_ROW,
    dup_row: dict[str, Any] | None = OTHER_OWNER,
) -> Any:
    conn = mock_db_pool._mock_conn
    updated_row = {**sample_client_row, **updates.dict(exclude_unset=True)}
    updated_row.pop("allow_duplicate_phone", None)
    conn.fetchrow.side_effect = _fetchrow_router(
        current_row=current_row,
        dup_row=dup_row,
        updated_row=updated_row,
    )
    conn.execute.return_value = None
    with (
        patch(f"{MOD}.verify_client_access", new=AsyncMock()),
        patch(f"{MOD}.invalidate_cache", new=AsyncMock()),
        patch(
            "backend.services.portal.portal_notification_service.PortalNotificationService",
            side_effect=Exception("skip"),
        ),
    ):
        return await update_client(
            updates=updates,
            client_id=sample_client_row["id"],
            db_pool=mock_db_pool,
            current_user=mock_current_user,
        )


def _update_sqls(conn: AsyncMock) -> list[str]:
    return [
        call.args[0]
        for call in conn.fetchrow.await_args_list
        if call.args[0].lstrip().startswith("UPDATE clients")
    ]


def _dup_calls(conn: AsyncMock) -> list[Any]:
    return [call for call in conn.fetchrow.await_args_list if call.args[0] == DUP_OWNER_SQL]


@pytest.mark.asyncio
async def test_update_client_blocks_new_phone_owned_by_another_live_client(
    mock_db_pool, mock_current_user, sample_client_row, caplog
):
    with (
        caplog.at_level(logging.INFO, logger=MOD),
        pytest.raises(HTTPException) as exc_info,
    ):
        await _run_update(
            mock_db_pool,
            mock_current_user,
            sample_client_row,
            ClientUpdate(phone=NEW_PHONE),
        )

    assert exc_info.value.status_code == 409
    assert exc_info.value.detail == {
        "error": "duplicate_phone",
        "message": (
            "A client with this phone already exists. Open the "
            "existing record, or resend with allow_duplicate_phone "
            "to add a separate person on a shared number."
        ),
        "existing_client_id": OTHER_OWNER["id"],
        "existing_full_name": OTHER_OWNER["full_name"],
        "existing_assigned_to": OTHER_OWNER["assigned_to"],
    }
    conn = mock_db_pool._mock_conn
    assert _update_sqls(conn) == []
    assert len(_dup_calls(conn)) == 1
    assert _dup_calls(conn)[0].args[1] == ["82200000002"]
    assert "81100000001" not in caplog.text
    assert "82200000002" not in caplog.text
    assert str(OTHER_OWNER["id"]) in caplog.text


@pytest.mark.asyncio
async def test_update_client_allows_new_owned_phone_when_confirmed(
    mock_db_pool, mock_current_user, sample_client_row
):
    result = await _run_update(
        mock_db_pool,
        mock_current_user,
        sample_client_row,
        ClientUpdate(phone=NEW_PHONE, allow_duplicate_phone=True),
    )

    assert result.id == sample_client_row["id"]
    assert result.phone == NEW_PHONE
    assert len(_update_sqls(mock_db_pool._mock_conn)) == 1


@pytest.mark.asyncio
async def test_update_client_resubmits_unchanged_number_in_other_format_untouched(
    mock_db_pool, mock_current_user, sample_client_row
):
    """Full-form edit resubmits 0811… as +62811…: the core is already on the row,
    so even when another live client shares it (the existing shared groups),
    no dedup lookup runs and the save passes."""
    result = await _run_update(
        mock_db_pool,
        mock_current_user,
        sample_client_row,
        ClientUpdate(phone="+62 811-0000-0001", whatsapp="081100000001"),
    )

    assert result.id == sample_client_row["id"]
    assert _dup_calls(mock_db_pool._mock_conn) == []
    assert len(_update_sqls(mock_db_pool._mock_conn)) == 1


@pytest.mark.asyncio
async def test_update_client_blocks_whatsapp_only_change_to_owned_number(
    mock_db_pool, mock_current_user, sample_client_row
):
    with pytest.raises(HTTPException) as exc_info:
        await _run_update(
            mock_db_pool,
            mock_current_user,
            sample_client_row,
            ClientUpdate(whatsapp=NEW_PHONE),
            current_row={**CURRENT_ROW, "whatsapp": None},
        )

    assert exc_info.value.status_code == 409
    assert exc_info.value.detail["error"] == "duplicate_phone"
    assert exc_info.value.detail["existing_client_id"] == OTHER_OWNER["id"]
    conn = mock_db_pool._mock_conn
    assert _update_sqls(conn) == []
    assert _dup_calls(conn)[0].args[1] == ["82200000002"]


@pytest.mark.asyncio
async def test_update_client_without_phone_or_whatsapp_never_queries_owners(
    mock_db_pool, mock_current_user, sample_client_row
):
    result = await _run_update(
        mock_db_pool,
        mock_current_user,
        sample_client_row,
        ClientUpdate(full_name="Synthetic Renamed Client"),
    )

    assert result.id == sample_client_row["id"]
    conn = mock_db_pool._mock_conn
    assert _dup_calls(conn) == []
    assert not any(
        "SELECT phone, phone_normalized, whatsapp" in call.args[0]
        for call in conn.fetchrow.await_args_list
    )


@pytest.mark.asyncio
async def test_allow_duplicate_phone_never_reaches_set_clause_or_activity_text(
    mock_db_pool, mock_current_user, sample_client_row
):
    updates = ClientUpdate(phone=NEW_PHONE, allow_duplicate_phone=True)
    assert updates.allow_duplicate_phone is True
    assert "allow_duplicate_phone" in updates.model_fields_set

    await _run_update(
        mock_db_pool,
        mock_current_user,
        sample_client_row,
        updates,
    )

    conn = mock_db_pool._mock_conn
    update_sql = _update_sqls(conn)[0]
    assert "allow_duplicate_phone" not in update_sql
    assert True not in conn.fetchrow.await_args_list[-1].args[1:-1]
    activity = [
        call for call in conn.execute.await_args_list if "INSERT INTO activity_log" in call.args[0]
    ]
    assert len(activity) == 1
    assert activity[0].args[5] == "Updated fields: phone"

    with pytest.raises(HTTPException) as exc_info:
        await _run_update(
            mock_db_pool,
            mock_current_user,
            sample_client_row,
            ClientUpdate(allow_duplicate_phone=True),
        )
    assert exc_info.value.status_code == 400
    assert exc_info.value.detail == "No fields to update"
