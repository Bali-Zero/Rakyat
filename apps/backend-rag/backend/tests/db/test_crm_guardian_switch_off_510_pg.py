"""Migration 510 (crm_guardian_enabled off) on a real Postgres: one row, twice, already off, edited, missing; going back switches nothing on.

The table is a temporary one that hides the real one, inside ``db_tx``, which rolls back.
"""

from __future__ import annotations

from pathlib import Path

import pytest

_FILE = Path(__file__).resolve().parents[2] / "db" / "migrations_v2" / "510_crm_guardian_merge_switch_off.sql"
_KEY = "crm_guardian_enabled"
#: a key that starts the same way, and a switch that is on: neither may move
_OTHERS = {"crm_guardian_enabled_note": "true", "another_switch": "true"}


def _sections() -> tuple[str, str]:
    forward, rollback = _FILE.read_text(encoding="utf-8").split("-- === ROLLBACK ===")
    return forward, rollback


async def _seed(conn, value: str | None) -> list[str]:
    notices: list[str] = []
    conn.add_log_listener(lambda _conn, message: notices.append(message.message))
    await conn.execute(
        "CREATE TEMP TABLE system_settings (key varchar PRIMARY KEY, value text NOT NULL,"
        " updated_at timestamptz DEFAULT '2020-01-01') ON COMMIT DROP"
    )
    rows = dict(_OTHERS) if value is None else {_KEY: value, **_OTHERS}
    await conn.executemany("INSERT INTO system_settings (key, value) VALUES ($1, $2)", list(rows.items()))
    return notices


async def _values(conn) -> dict[str, str]:
    return {r["key"]: r["value"] for r in await conn.fetch("SELECT key, value FROM system_settings")}


@pytest.mark.asyncio
async def test_the_switch_goes_off_once_and_going_back_leaves_it_off(db_tx) -> None:
    notices = await _seed(db_tx, "true")
    forward, rollback = _sections()
    await db_tx.execute(forward)
    assert await _values(db_tx) == {_KEY: "false", **_OTHERS}
    assert "510 forward: 1 of 1 rows changed" in notices
    stamped = await db_tx.fetch("SELECT key FROM system_settings WHERE updated_at > '2020-01-01'")
    assert [r["key"] for r in stamped] == [_KEY]
    await db_tx.execute(forward)
    assert notices[-1] == "510 forward: 0 of 1 rows changed"
    await db_tx.execute(rollback)
    assert await _values(db_tx) == {_KEY: "false", **_OTHERS}
    assert notices[-1] == "510 rollback: crm_guardian_enabled is left as it is"


@pytest.mark.asyncio
@pytest.mark.parametrize("value", ["false", "paused", None])
async def test_a_row_already_off_edited_or_missing_does_not_stop_the_deploy(db_tx, value: str | None) -> None:
    notices = await _seed(db_tx, value)
    before = await _values(db_tx)
    forward, rollback = _sections()
    await db_tx.execute(forward)
    assert await _values(db_tx) == before
    assert notices[-1] == "510 forward: 0 of 1 rows changed"
    await db_tx.execute(rollback)
    assert await _values(db_tx) == before
