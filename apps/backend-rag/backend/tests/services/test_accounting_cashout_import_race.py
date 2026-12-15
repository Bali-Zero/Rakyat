"""Two uploads of one cashout worksheet at once end with ONE copy of each week (real PostgreSQL).

persist_cashout_rows replaces a week with DELETE then INSERT. Without a lock both uploads
DELETE (neither sees the other's uncommitted rows) and both INSERT: the week is doubled.
The race is fixed in place: the connection wrapper makes both uploads reach their first
DELETE before either goes on; with the per-week lock the second is still waiting for it and
the meeting times out. Skipped when no PostgreSQL is reachable. Synthetic values only.
"""

from __future__ import annotations

import asyncio
from datetime import date

import asyncpg
import pytest

from backend.services.accounting import cashout_import_service
from backend.services.accounting.cashout_import_service import persist_cashout_rows
from backend.tests.services.test_accounting_bank_import_integration import (
    _create_db,
    _drop_db,
    _dsn,
)


def _row(week: str, n: int) -> dict:
    return {
        "movement_date": date(2026, 1, 5),
        "week_label": week,
        "direction": "in",
        "type": "cashout_worksheet",
        "amount_idr": 1000 * n,
        "pnbp_idr": 0,
        "urgent_idr": 0,
        "rptka_imta_idr": 0,
        "margin_idr": 0,
        "final_price_idr": 1000 * n,
        "category": None,
        "description": f"client-{n}",
        "counterparty": None,
    }


def _rows(*weeks: str) -> list[dict]:
    return [_row(w, i + 1) for w in weeks for i in range(2)]


@pytest.fixture
async def db():
    conn, name = await _create_db()
    try:
        yield conn, name
    finally:
        await _drop_db(conn, name)


class _Meeting:
    def __init__(self) -> None:
        self.arrived = 0
        self.both = asyncio.Event()


class _MeetAtTheDelete:
    def __init__(self, conn, meeting: _Meeting) -> None:
        self._conn = conn
        self._meeting = meeting

    def __getattr__(self, name):
        return getattr(self._conn, name)

    async def execute(self, query, *args):
        if "DELETE FROM weekly_cashout" in query:
            self._meeting.arrived += 1
            if self._meeting.arrived >= 2:
                self._meeting.both.set()
            try:
                await asyncio.wait_for(self._meeting.both.wait(), timeout=1.0)
            except TimeoutError:
                pass
        return await self._conn.execute(query, *args)


async def _count(conn, week: str | None = None) -> int:
    if week is None:
        return await conn.fetchval("SELECT count(*) FROM weekly_cashout")
    return await conn.fetchval("SELECT count(*) FROM weekly_cashout WHERE week_label = $1", week)


async def _persist(conn, rows, **kw):
    return await asyncio.wait_for(
        persist_cashout_rows(conn, rows, imported_by="tester", **kw), timeout=15
    )


async def test_two_concurrent_imports_of_one_week_leave_one_copy(db) -> None:
    conn, name = db
    c1 = await asyncpg.connect(_dsn(), database=name)
    c2 = await asyncpg.connect(_dsn(), database=name)
    meeting = _Meeting()
    try:
        rows = _rows("W1")
        await asyncio.gather(
            _persist(_MeetAtTheDelete(c1, meeting), rows),
            _persist(_MeetAtTheDelete(c2, meeting), rows),
        )
    finally:
        await asyncio.gather(c1.close(), c2.close())
    assert await _count(conn, "W1") == 2  # two rows per upload, one upload's worth


async def test_two_concurrent_imports_of_overlapping_weeks_do_not_deadlock(db) -> None:
    conn, name = db
    c1 = await asyncpg.connect(_dsn(), database=name)
    c2 = await asyncpg.connect(_dsn(), database=name)
    meeting = _Meeting()
    try:
        await asyncio.gather(
            _persist(_MeetAtTheDelete(c1, meeting), _rows("W1", "W2")),
            _persist(_MeetAtTheDelete(c2, meeting), _rows("W2", "W1")),
        )
    finally:
        await asyncio.gather(c1.close(), c2.close())
    assert await _count(conn, "W1") == 2
    assert await _count(conn, "W2") == 2


async def test_a_held_week_does_not_block_a_different_week(db) -> None:
    conn, name = db
    holder = await asyncpg.connect(_dsn(), database=name)
    try:
        tx = holder.transaction()
        await tx.start()
        await holder.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended($1, $2))",
            "weekly_cashout:W1",
            cashout_import_service._WEEK_LOCK_SEED,
        )
        result = await _persist(conn, _rows("W2"))
        assert result["imported"] == 2
        await tx.rollback()
    finally:
        await holder.close()


async def test_a_sequential_reimport_still_replaces_the_week(db) -> None:
    conn, _ = db
    first = await _persist(conn, _rows("W1"))
    assert first["deleted"] == 0
    second = await _persist(conn, _rows("W1", "W2"))
    assert second["deleted"] == 2
    assert await _count(conn, "W1") == 2
    assert await _count(conn, "W2") == 2
    assert await _count(conn) == 4
