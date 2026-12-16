"""Migration 493 on a real Postgres: the events of removed client cards follow their practice.

Everything runs inside ``db_tx``, which rolls back. The rows are made here from the list in the
file itself; no name and no client data is involved.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import pytest_asyncio

from backend.db.migration_base import split_migration_sql

pytestmark = pytest.mark.integration

_FILE = (
    Path(__file__).parents[2] / "db" / "migrations_v2" / "493_timeline_events_of_removed_cards.sql"
)
FORWARD_TEXT, ROLLBACK_TEXT = split_migration_sql(_FILE.read_text())
_ROW = re.compile(r"\((\d+), (\d+), (\d+), (\d+)\)")


def _rows(text):
    return [tuple(map(int, m)) for m in _ROW.findall(text)]


ROWS = _rows(FORWARD_TEXT)
OLD = {event: removed for event, _practice, removed, _kept in ROWS}
NEW = {event: kept for event, _practice, _removed, kept in ROWS}

_TABLES = """
CREATE TABLE clients (id integer PRIMARY KEY, full_name varchar NOT NULL, deleted_at timestamptz);
CREATE TABLE practices (id integer PRIMARY KEY, client_id integer REFERENCES clients(id));
CREATE TABLE timeline_events (
    id integer PRIMARY KEY, client_id integer NOT NULL REFERENCES clients(id),
    practice_id integer REFERENCES practices(id), event_type varchar NOT NULL,
    title varchar NOT NULL, event_date timestamptz NOT NULL, client_visible boolean DEFAULT true
);
"""


@pytest_asyncio.fixture
async def seeded(db_tx):
    if await db_tx.fetchval("SELECT to_regclass('public.timeline_events')") is None:
        await db_tx.execute(_TABLES)  # an empty scratch database; db_tx takes them away again
    removed = sorted(set(OLD.values()))
    kept = sorted(set(NEW.values()))
    for client, gone in [(c, True) for c in removed] + [(c, False) for c in kept]:
        await db_tx.execute(
            "INSERT INTO clients (id, full_name, deleted_at) "
            "VALUES ($1, $2, CASE WHEN $3 THEN now() END)",
            client,
            f"Synthetic {client}",
            gone,
        )
    for practice, client in sorted({(p, k) for _e, p, _r, k in ROWS}):
        await db_tx.execute(
            "INSERT INTO practices (id, client_id) VALUES ($1, $2)", practice, client
        )
    await db_tx.executemany(
        "INSERT INTO timeline_events (id, client_id, practice_id, event_type, title, event_date) "
        "VALUES ($1, $2, $3, 'milestone', 'Synthetic', now())",
        [(e, r, p) for e, p, r, _k in ROWS],
    )
    said = []
    db_tx.add_log_listener(lambda _conn, msg: said.append((msg.severity, msg.message)))
    return db_tx, said


async def _clients(conn):
    found = await conn.fetch(
        "SELECT id, client_id FROM timeline_events WHERE id = ANY($1::int[])", list(OLD)
    )
    return {r["id"]: r["client_id"] for r in found}


def test_the_list_is_the_declared_one_and_the_same_in_both_sections():
    assert len(ROWS) == len(OLD) == 175
    assert _rows(ROLLBACK_TEXT) == ROWS
    assert not set(OLD.values()) & set(NEW.values())
    assert len({(p, k) for _e, p, _r, k in ROWS}) == len({p for _e, p, _r, _k in ROWS})


@pytest.mark.asyncio
async def test_all_move_a_second_run_moves_none_and_the_rollback_restores(seeded):
    conn, said = seeded
    other = OLD[min(OLD)]
    extra = await conn.fetchval("SELECT max(id) + 1 FROM timeline_events")
    await conn.execute(
        "INSERT INTO timeline_events (id, client_id, event_type, title, event_date) "
        "VALUES ($1, $2, 'milestone', 'Synthetic', now())",
        extra,
        other,
    )
    await conn.execute(FORWARD_TEXT)
    assert await _clients(conn) == NEW
    assert ("NOTICE", "493 forward: 175 of 175 events moved") in said
    await conn.execute(FORWARD_TEXT)
    assert await _clients(conn) == NEW
    assert ("NOTICE", "493 forward: 0 of 175 events to move") in said
    # An event that is not in the list stays where it is.
    assert (
        await conn.fetchval("SELECT client_id FROM timeline_events WHERE id = $1", extra) == other
    )
    await conn.execute(ROLLBACK_TEXT)
    assert await _clients(conn) == OLD
    assert ("NOTICE", "493 rollback: 175 of 175 events moved back") in said


_FIRST = ROWS[0]
_CHANGES = {
    "the event is gone": ("DELETE FROM timeline_events WHERE id = $1", _FIRST[0]),
    "the event lost its practice": (
        "UPDATE timeline_events SET practice_id = NULL WHERE id = $1",
        _FIRST[0],
    ),
    "the practice has another client": (
        "UPDATE practices SET client_id = NULL WHERE id = $1",
        _FIRST[1],
    ),
    "the removed card is back": ("UPDATE clients SET deleted_at = NULL WHERE id = $1", _FIRST[2]),
    "the card that stays is removed": (
        "UPDATE clients SET deleted_at = now() WHERE id = $1",
        _FIRST[3],
    ),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("change", sorted(_CHANGES))
async def test_any_other_number_changes_nothing(seeded, change):
    conn, said = seeded
    await conn.execute(*_CHANGES[change])
    before = await _clients(conn)
    await conn.execute(FORWARD_TEXT)
    assert await _clients(conn) == before
    warnings = [m for severity, m in said if severity == "WARNING"]
    assert len(warnings) == 1
    assert "175 declared: nothing changed" in warnings[0]


@pytest.mark.asyncio
async def test_an_empty_database_is_left_alone(db_tx):
    if await db_tx.fetchval("SELECT to_regclass('public.timeline_events')") is None:
        await db_tx.execute(_TABLES)
    before = await db_tx.fetchval("SELECT count(*) FROM timeline_events")
    await db_tx.execute(FORWARD_TEXT)
    assert await db_tx.fetchval("SELECT count(*) FROM timeline_events") == before
