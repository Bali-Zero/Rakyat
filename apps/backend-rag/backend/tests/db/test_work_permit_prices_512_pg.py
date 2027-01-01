"""Migration 512: the owner's 2027 price list, in force from 2027-01-01, on practice_types and on the E23 card.

The first half reads the file; the second runs it on a real Postgres, inside ``db_tx``, which rolls back, on temporary tables
that hide the real ones. The old and new values are written here by hand; the price sheet is compared with them.
"""

from __future__ import annotations

import json
import re

import pytest

from backend.tests.db.test_visa_corrections_504_507_sql import (
    _FOLDER,
    _SHEET,
    MARKER,
    _code_of,
    updates,
)

_TEXT = (_FOLDER / "512_work_permit_prices_2027.sql").read_text(encoding="utf-8")
FORWARD, ROLLBACK = _TEXT.split(MARKER)

#: code -> (stored price, new price, row of the price sheet)
PRICES = {
    "kitas_working_offshore": (34_500_000, 36_500_000, "Working KITAS (Offshore)"),
    "kitas_working_extend": (31_500_000, 33_500_000, "Working KITAS (Extend)"),
    "kitas_working_onshore": (36_500_000, 38_500_000, "Working KITAS (Altus/Onshore)"),
    "kitas_freelance_offshore": (25_800_000, 26_500_000, "Freelance E23 (Offshore)"),
    "kitas_freelance_onshore": (27_500_000, 28_500_000, "Freelance E23 (Altus/Onshore)"),
    "ext_d12": (3_750_000, 3_500_000, "D12 Extension"),
}
E23_OLD, E23_NEW = "25.800.000 - 36.500.000 IDR", "26.500.000 - 38.500.000 IDR"


def test_the_sheet_says_the_new_prices() -> None:
    services = json.loads(_SHEET.read_text(encoding="utf-8"))["services"]
    sheet = {name: row for group in services.values() for name, row in group.items()}
    for _old, new, key in PRICES.values():
        assert int(sheet[key]["price"].removesuffix(" IDR").replace(".", "")) == new
        assert sheet[key]["verified_on"] == "2026-12-31"
    assert E23_NEW == (
        f"{sheet['Freelance E23 (Offshore)']['price'].removesuffix(' IDR')} - "
        f"{sheet['Working KITAS (Altus/Onshore)']['price']}"
    )


def test_seven_guarded_rows_and_the_rollback_mirrors_them() -> None:
    forward, rollback = updates(FORWARD), updates(ROLLBACK)
    assert set(forward) == set(rollback) == set(PRICES) | {"E23"}
    for code, (old, new, _key) in PRICES.items():
        assert forward[code]["table"] == "practice_types"
        assert forward[code]["guard"] == {"base_price": str(old)}
        assert forward[code]["set"] == {"base_price": str(new)}
    assert forward["E23"]["table"] == "visa_types"
    assert forward["E23"]["guard"] == {"cost_visa": f"'{E23_OLD}'"}
    assert forward["E23"]["set"] == {"cost_visa": f"'{E23_NEW}'"}
    for code, row in forward.items():
        assert (rollback[code]["set"], rollback[code]["guard"]) == (row["guard"], row["set"])
    for section in (FORWARD, ROLLBACK):
        code_only = _code_of(section)
        assert code_only.count("UPDATE ") == code_only.count("GET DIAGNOSTICS n = ROW_COUNT;") == 7
        assert not re.search(
            r"\b(DELETE|DROP|TRUNCATE|INSERT|MERGE|ALTER|CREATE|GRANT|EXCEPTION|EXECUTE)\b",
            code_only,
        )


async def _seed(conn, edited: str | None = None) -> list[str]:
    notices: list[str] = []
    conn.add_log_listener(lambda _conn, message: notices.append(message.message))
    await conn.execute(
        "CREATE TEMP TABLE practice_types (code varchar, base_price numeric,"
        " updated_at timestamptz DEFAULT '2020-01-01') ON COMMIT DROP"
    )
    await conn.execute(
        "CREATE TEMP TABLE visa_types (code varchar, cost_visa text,"
        " last_updated timestamptz DEFAULT '2020-01-01') ON COMMIT DROP"
    )
    for code, (old, _new, _key) in PRICES.items():
        await conn.execute(
            "INSERT INTO practice_types (code, base_price) VALUES ($1, $2)",
            code,
            1 if code == edited else old,
        )
    await conn.execute("INSERT INTO visa_types (code, cost_visa) VALUES ('E23', $1)", E23_OLD)
    return notices


async def _state(conn) -> dict[str, object]:
    rows = await conn.fetch("SELECT code, base_price FROM practice_types")
    state: dict[str, object] = {r["code"]: int(r["base_price"]) for r in rows}
    state["E23"] = await conn.fetchval("SELECT cost_visa FROM visa_types WHERE code = 'E23'")
    return state


@pytest.mark.asyncio
async def test_apply_twice_and_roll_back(db_tx) -> None:
    notices = await _seed(db_tx)
    before = await _state(db_tx)
    await db_tx.execute(FORWARD)
    after = await _state(db_tx)
    assert after == {code: new for code, (_, new, _k) in PRICES.items()} | {"E23": E23_NEW}
    await db_tx.execute(FORWARD)
    assert await _state(db_tx) == after
    await db_tx.execute(ROLLBACK)
    assert await _state(db_tx) == before
    assert [n for n in notices if "changed" in n] == [
        "512 forward: 7 of 7 rows changed",
        "512 forward: 0 of 7 rows changed",
        "512 rollback: 7 of 7 rows changed",
    ]


@pytest.mark.asyncio
async def test_a_price_edited_by_hand_stays(db_tx) -> None:
    notices = await _seed(db_tx, "kitas_working_onshore")
    await db_tx.execute(FORWARD)
    assert (await _state(db_tx))["kitas_working_onshore"] == 1
    assert "512 forward: 6 of 7 rows changed" in notices
