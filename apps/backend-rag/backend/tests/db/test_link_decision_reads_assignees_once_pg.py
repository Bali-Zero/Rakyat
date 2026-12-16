"""Link decision locks share one delegated roster snapshot with visibility."""

import pytest
from fastapi import HTTPException

from backend.app.routers.crm_practices import _practice_locked_with_owners
from backend.tests.db.delegated_roster import (
    CALLER,
    COLLEAGUE,
    RosterChangesAfterItsFirstRead,
    delegated_caller,
)
from backend.tests.db.query_counter import CountingConnection


@pytest.mark.asyncio
async def test_link_lock_reads_delegated_roster_once(db_tx, monkeypatch) -> None:
    user = await delegated_caller(db_tx, monkeypatch)
    conn = CountingConnection(db_tx)
    async with _practice_locked_with_owners(conn, 7, user, user, "denied") as (_, owners):
        assert owners == [CALLER, COLLEAGUE]
    assert len([sql for _, sql in conn.queries if "team_members" in sql.lower()]) == 1


@pytest.mark.asyncio
async def test_link_lock_keeps_roster_after_change(db_tx, monkeypatch) -> None:
    user = await delegated_caller(db_tx, monkeypatch)
    conn = RosterChangesAfterItsFirstRead(db_tx)
    async with _practice_locked_with_owners(conn, 7, user, user, "denied") as (_, owners):
        assert owners == [CALLER, COLLEAGUE]
    assert len([sql for _, sql in conn.queries if "team_members" in sql.lower()]) == 1
    assert (
        await db_tx.fetchval("SELECT active FROM team_members WHERE email = $1", COLLEAGUE) is False
    )


@pytest.mark.asyncio
async def test_link_lock_outside_department_is_404(db_tx, monkeypatch) -> None:
    user = await delegated_caller(db_tx, monkeypatch)
    await db_tx.execute(
        "UPDATE practices SET assigned_to = 'zz-outsider@example.test' WHERE id = 7"
    )
    with pytest.raises(HTTPException) as exc:
        async with _practice_locked_with_owners(CountingConnection(db_tx), 7, user, user, "denied"):
            pytest.fail("outside practice entered block")
    assert exc.value.status_code == 404
