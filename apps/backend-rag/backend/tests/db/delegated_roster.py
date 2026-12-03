"""Shared delegated roster setup and a simulated roster change."""

import json

from backend.tests.db.query_counter import CountingConnection

CALLER = "zz-caller@example.test"
COLLEAGUE = "zz-colleague@example.test"


async def delegated_caller(db_tx, monkeypatch) -> dict:
    """A caller whose grant is their department, one active colleague in it, and practice 7
    assigned to the colleague: visible to the caller only through the roster."""
    monkeypatch.setenv("PROCESS_VIEW_GRANTS_JSON", json.dumps({CALLER: "setup"}))
    await db_tx.execute(
        "CREATE TEMP TABLE team_members (email text, role text, department text, active boolean)"
    )
    await db_tx.execute(
        "CREATE TEMP TABLE practices "
        "(id integer, status text, client_id integer, created_by text, assigned_to text)"
    )
    await db_tx.execute(
        "INSERT INTO team_members VALUES ($1, 'team', 'setup', true), ($2, 'team', 'setup', true)",
        CALLER,
        COLLEAGUE,
    )
    await db_tx.execute(
        "INSERT INTO practices VALUES (7, 'in_progress', 1, $1, $2)", CALLER, COLLEAGUE
    )
    return {"email": CALLER, "role": "team"}


class RosterChangesAfterItsFirstRead(CountingConnection):
    """What a roster change committed between two reads would do: the colleague is switched
    off as soon as the roster has been read once."""

    async def fetch(self, sql, *args, **kwargs):
        rows = await super().fetch(sql, *args, **kwargs)
        if "team_members" in sql.lower():
            # On the raw connection on purpose: through the counter this would be a second
            # statement naming the roster, and the one-roster-query assertions would count it.
            await self.conn.execute(
                "UPDATE team_members SET active = false WHERE email = $1", COLLEAGUE
            )
        return rows
