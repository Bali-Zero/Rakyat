"""Migration 514: the 2027 price of the EPO on practice_types.

The first half reads the file and compares it with the price sheet and the site copy; the second runs it on a real Postgres,
inside ``db_tx``, which rolls back, on a temporary table that hides the real one.
"""

from __future__ import annotations

import json

import pytest

from backend.tests.db.test_visa_corrections_504_507_sql import _FOLDER, _SHEET, MARKER, updates

FORWARD, ROLLBACK = (_FOLDER / "514_epo_price_2027.sql").read_text(encoding="utf-8").split(MARKER)
_SITE = _SHEET.parents[4] / "apps" / "mouth" / "data" / "bali-zero-prices.json"
OLD, NEW = 700_000, 800_000
KEY = "EPO (Exit Permit Only)"


def test_the_sheet_and_the_site_copy_say_the_new_price() -> None:
    for path, group in ((_SHEET, "services"), (_SITE, "services_by_category")):
        row = json.loads(path.read_text(encoding="utf-8"))[group]["other_process"][KEY]
        assert int(row["price"].removesuffix(" IDR").replace(".", "")) == NEW, path.name


def test_one_guarded_row_and_the_rollback_mirrors_it() -> None:
    forward, rollback = updates(FORWARD), updates(ROLLBACK)
    assert set(forward) == set(rollback) == {"other_epo"}
    assert forward["other_epo"]["table"] == rollback["other_epo"]["table"] == "practice_types"
    assert forward["other_epo"]["set"] == rollback["other_epo"]["guard"] == {"base_price": str(NEW)}
    assert forward["other_epo"]["guard"] == rollback["other_epo"]["set"] == {"base_price": str(OLD)}


async def _seed(conn, price: int) -> list[str]:
    notices: list[str] = []
    conn.add_log_listener(lambda _conn, message: notices.append(message.message))
    await conn.execute(
        "CREATE TEMP TABLE practice_types (code varchar, base_price numeric,"
        " updated_at timestamptz DEFAULT '2020-01-01') ON COMMIT DROP"
    )
    await conn.execute(
        "INSERT INTO practice_types (code, base_price) VALUES ('other_epo', $1), ('other_erp', $2)",
        price,
        OLD,
    )
    return notices


async def _prices(conn) -> dict[str, int]:
    return {
        r["code"]: int(r["base_price"]) for r in await conn.fetch("SELECT * FROM practice_types")
    }


@pytest.mark.asyncio
async def test_apply_twice_and_roll_back(db_tx) -> None:
    notices = await _seed(db_tx, OLD)
    for section, price in ((FORWARD, NEW), (FORWARD, NEW), (ROLLBACK, OLD)):
        await db_tx.execute(section)
        assert await _prices(db_tx) == {"other_epo": price, "other_erp": OLD}
    assert [n for n in notices if "changed" in n] == [
        "514 forward: 1 of 1 rows changed",
        "514 forward: 0 of 1 rows changed",
        "514 rollback: 1 of 1 rows changed",
    ]


@pytest.mark.asyncio
async def test_a_price_edited_by_hand_stays(db_tx) -> None:
    notices = await _seed(db_tx, 750_000)
    await db_tx.execute(FORWARD)
    assert (await _prices(db_tx))["other_epo"] == 750_000
    assert "514 forward: 0 of 1 rows changed" in notices
