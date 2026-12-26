"""Migration 511: the card of the E33 says about work, study and length of stay what Immigration says, in both directions.

The first half reads the file; the second runs it on a real Postgres, inside ``db_tx``, which rolls back, on a temporary table
that hides the real one. The values are written here by hand: the old ones as production held them on 2026-12-25, the new ones
as they were decided. None is read from the file.
"""

from __future__ import annotations

import re

import pytest

from backend.services.visa_check.e33_claim_guard import check_e33_claims
from backend.tests.db.test_visa_corrections_504_507_sql import _FOLDER, _UPDATE_RE, MARKER, _code_of

_TEXT = (_FOLDER / "511_visa_types_e33_work_after_reporting.sql").read_text(encoding="utf-8")
FORWARD, ROLLBACK = _TEXT.split(MARKER)
_CHANGE_RE = re.compile(r"\s*(\w+) = (ARRAY\[.*\]::text\[\]),\n\s*last_updated = CURRENT_TIMESTAMP")
_WHERE_RE = re.compile(r"code = 'E33'\n\s*AND (\w+) IS NOT DISTINCT FROM (ARRAY\[.*\]::text\[\])")


def _changes(section: str) -> dict[str, tuple[str, str]]:
    """column -> (stored value, new value)"""
    found = {}
    for table, body, where in _UPDATE_RE.findall(section):
        column, new = _CHANGE_RE.fullmatch(body).groups()
        guarded, old = _WHERE_RE.fullmatch(where).groups()
        assert (table, guarded) == ("visa_types", column)
        found[column] = (old, new)
    return found


def _items(array: str) -> list[str]:
    return re.findall(r"'([^']*)'", array)


CHANGES = _changes(FORWARD)
_DEPOSIT = (
    "Second Home tanpa penjamin, dengan Jaminan Keimigrasian: komitmen menyimpan dana paling sedikit US$130.000 atau setara "
    "pada rekening atas nama sendiri di bank milik negara, atau membeli properti berupa rumah susun atau apartemen di "
    "Indonesia senilai paling sedikit US$1.000.000 atau setara"
)
_NO_SALES = (
    "Dilarang menjual barang atau jasa; pengecualian hanya setelah kasusnya diperiksa bersama kami"
)
#: column -> (what production held, what the card says now)
EXPECTED = {
    "restrictions": (
        ["Dilarang bekerja tanpa izin", _NO_SALES],
        [
            "Bekerja, menempuh pendidikan atau kegiatan tambahan lainnya hanya setelah melakukan pelaporan rangkap kegiatan "
            "ke kantor imigrasi yang menerbitkan izin tinggal",
            "Sebelum kegiatan berbayar, kasusnya diperiksa bersama kami",
            _NO_SALES,
        ],
    ),
    "allowed_activities": (
        [_DEPOSIT, "Tinggal 5-10 tahun"],
        [
            _DEPOSIT,
            "Izin tinggal pertama paling lama 5 tahun, dapat diperpanjang; keseluruhan izin tinggal tidak lebih dari 10 tahun",
        ],
    ),
}


def test_two_columns_of_the_e33_and_nothing_else() -> None:
    assert sorted(CHANGES) == ["allowed_activities", "restrictions"]
    assert _changes(ROLLBACK) == {column: (new, old) for column, (old, new) in CHANGES.items()}
    for section in (FORWARD, ROLLBACK):
        code = _code_of(section)
        assert code.count("UPDATE ") == code.count("GET DIAGNOSTICS n = ROW_COUNT;") == 2
        assert not re.search(
            r"\b(DELETE|DROP|TRUNCATE|INSERT|MERGE|ALTER|CREATE|GRANT|EXCEPTION|EXECUTE)\b", code
        )


def test_each_text_is_the_one_read_in_production_and_the_one_decided() -> None:
    assert {column: tuple(map(_items, pair)) for column, pair in CHANGES.items()} == EXPECTED
    for _old, new in EXPECTED.values():
        assert check_e33_claims("E33 Second Home. " + ". ".join(new)) == []


async def _seed(conn, edited: str | None = None) -> list[str]:
    notices: list[str] = []
    conn.add_log_listener(lambda _conn, message: notices.append(message.message))
    await conn.execute(
        "CREATE TEMP TABLE visa_types (code varchar, restrictions text[], allowed_activities text[],"
        " last_updated timestamptz DEFAULT '2020-01-01') ON COMMIT DROP"
    )
    old = {column: ["by hand"] if column == edited else EXPECTED[column][0] for column in EXPECTED}
    for code in ("E33", "E33E", "E33F"):
        await conn.execute(
            "INSERT INTO visa_types (code, restrictions, allowed_activities) VALUES ($1, $2, $3)",
            code,
            old["restrictions"],
            old["allowed_activities"],
        )
    return notices


async def _state(conn) -> dict[str, dict[str, list[str]]]:
    rows = await conn.fetch("SELECT code, restrictions, allowed_activities FROM visa_types")
    return {
        r["code"]: {c: list(r[c]) for c in ("restrictions", "allowed_activities")} for r in rows
    }


@pytest.mark.asyncio
async def test_apply_twice_and_roll_back(db_tx) -> None:
    notices = await _seed(db_tx)
    before = await _state(db_tx)
    await db_tx.execute(FORWARD)
    after = await _state(db_tx)
    assert after == before | {"E33": {column: new for column, (_, new) in EXPECTED.items()}}
    await db_tx.execute(FORWARD)
    assert await _state(db_tx) == after
    await db_tx.execute(ROLLBACK)
    assert await _state(db_tx) == before
    assert [n for n in notices if "changed" in n] == [
        "511 forward: 2 of 2 rows changed",
        "511 forward: 0 of 2 rows changed",
        "511 rollback: 2 of 2 rows changed",
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("edited", sorted(CHANGES))
async def test_a_column_edited_by_hand_stays_and_an_empty_table_does_not_stop_the_deploy(
    db_tx, edited: str
) -> None:
    notices = await _seed(db_tx, edited)
    await db_tx.execute(FORWARD)
    assert (await _state(db_tx))["E33"][edited] == ["by hand"]
    await db_tx.execute("DELETE FROM visa_types")
    await db_tx.execute(FORWARD)
    assert [n for n in notices if "changed" in n] == [
        "511 forward: 1 of 2 rows changed",
        "511 forward: 0 of 2 rows changed",
    ]
