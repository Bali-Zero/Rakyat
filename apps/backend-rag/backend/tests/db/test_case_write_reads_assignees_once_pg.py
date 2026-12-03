"""A case write reads the caller's roster once on PostgreSQL, and a roster change that lands
after that read reaches neither the visibility check nor the viewer."""

import pytest
from fastapi import HTTPException

from backend.app.routers.crm_practices import _lock_for_case_write
from backend.tests.db.delegated_roster import (
    CALLER,
    COLLEAGUE,
    RosterChangesAfterItsFirstRead,
    delegated_caller,
)
from backend.tests.db.query_counter import CountingConnection


@pytest.mark.asyncio
async def test_case_write_reads_delegated_roster_once(db_tx, monkeypatch) -> None:
    user = await delegated_caller(db_tx, monkeypatch)
    conn = CountingConnection(db_tx)

    viewer = await _lock_for_case_write(conn, 7, [7], user, user)

    assert viewer.owners == [CALLER, COLLEAGUE]
    assert len([sql for _, sql in conn.queries if "team_members" in sql.lower()]) == 1


@pytest.mark.asyncio
async def test_a_roster_change_after_the_read_does_not_reach_the_viewer(db_tx, monkeypatch) -> None:
    user = await delegated_caller(db_tx, monkeypatch)
    conn = RosterChangesAfterItsFirstRead(db_tx)

    viewer = await _lock_for_case_write(conn, 7, [7], user, user)

    # The check judged with both mailboxes: the viewer carries the same two, not today's roster.
    assert viewer.owners == [CALLER, COLLEAGUE]
    active = await db_tx.fetchval("SELECT active FROM team_members WHERE email = $1", COLLEAGUE)
    assert active is False
    assert len([sql for _, sql in conn.queries if "team_members" in sql.lower()]) == 1


@pytest.mark.asyncio
async def test_a_practice_outside_the_roster_is_a_404_under_the_lock(db_tx, monkeypatch) -> None:
    user = await delegated_caller(db_tx, monkeypatch)
    # The caller created it, but it is assigned to nobody of the caller's department.
    await db_tx.execute(
        "UPDATE practices SET assigned_to = 'zz-outsider@example.test' WHERE id = 7"
    )

    with pytest.raises(HTTPException) as exc:
        await _lock_for_case_write(CountingConnection(db_tx), 7, [7], user, user)

    assert exc.value.status_code == 404
