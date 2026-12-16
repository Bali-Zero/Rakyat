"""Pre-read assignment scopes for practice visibility."""

from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException

from backend.app.deps import process_access

USER = {"email": "zz-caller@example.test", "role": "team"}


class Conn:
    def __init__(self, result: Any = 1) -> None:
        self.fetchval = AsyncMock(return_value=result)


@pytest.mark.asyncio
@pytest.mark.parametrize("owners", [["zz-first@example.test"], None, []])
async def test_given_owners_are_used_without_reading_them(owners: list[str] | None) -> None:
    conn = Conn(result=None if owners == [] else 1)
    with patch.object(process_access, "process_assignees", new_callable=AsyncMock) as read:
        read.side_effect = AssertionError("assignees must not be read")
        if owners == []:
            with pytest.raises(HTTPException) as exc:
                await process_access.require_visible_process(conn, 7, USER, owners=owners)
            assert exc.value.status_code == 404
            assert exc.value.detail == "Practice not found"
        else:
            await process_access.require_visible_process(conn, 7, USER, owners=owners)
        read.assert_not_awaited()
    sql = "SELECT 1 FROM practices p WHERE p.id=$1"
    args: tuple[Any, ...] = (7,)
    if owners is not None:
        sql += " AND LOWER(BTRIM(p.assigned_to)) = ANY($2::text[])"
        args += (owners,)
    conn.fetchval.assert_awaited_once_with(sql, *args)


@pytest.mark.asyncio
async def test_omitted_owners_are_read_once() -> None:
    conn = Conn()
    owners = ["zz-first@example.test"]
    with patch.object(process_access, "process_assignees", new_callable=AsyncMock) as read:
        read.return_value = owners
        await process_access.require_visible_process(conn, 7, USER)
        read.assert_awaited_once_with(conn, USER)
    conn.fetchval.assert_awaited_once_with(
        "SELECT 1 FROM practices p WHERE p.id=$1 AND LOWER(BTRIM(p.assigned_to)) = ANY($2::text[])",
        7,
        owners,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("practice_id", [0, -1, 2**31, 2**63])
async def test_given_owners_do_not_bypass_id_bound(practice_id: int) -> None:
    conn = Conn()
    with patch.object(process_access, "process_assignees", new_callable=AsyncMock) as read:
        read.side_effect = AssertionError("assignees must not be read")
        with pytest.raises(HTTPException) as exc:
            await process_access.require_visible_process(conn, practice_id, USER, owners=None)
        assert exc.value.status_code == 404
        assert exc.value.detail == "Practice not found"
        read.assert_not_awaited()
    conn.fetchval.assert_not_awaited()


@pytest.mark.asyncio
async def test_owners_cannot_be_given_positionally() -> None:
    conn = Conn()
    with patch.object(process_access, "process_assignees", new_callable=AsyncMock) as read:
        with pytest.raises(TypeError):
            await process_access.require_visible_process(conn, 7, USER, None)
        read.assert_not_awaited()
    conn.fetchval.assert_not_awaited()
