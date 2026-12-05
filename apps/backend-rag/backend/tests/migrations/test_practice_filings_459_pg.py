"""Migration 459: the filing of a practice with the authority, and its follow-ups.

Each test owns a disposable schema holding a minimal ``practices`` table and the forward part of
the migration; the rollback is run against it too. Invented values only.
"""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

from backend.db.migration_base import split_migration_sql

pytestmark = pytest.mark.integration

PATH = Path(__file__).resolve().parents[2] / "db/migrations_v2/459_practice_filings.sql"
FORWARD, ROLLBACK = split_migration_sql(PATH.read_text(encoding="utf-8"))
FILED = date(2026, 12, 10)
ROW = {
    "practice_id": 1,
    "filed_on": FILED,
    "authority_reference": "ZZ-REF-1",
    "usual_days_min": 6,
    "usual_days_max": 8,
    "expected_by": date(2026, 12, 22),
    "answered_on": None,
    "answer": None,
    "recorded_by": "consultant@example.test",
    "answered_by": None,
}


@pytest_asyncio.fixture
async def conn():
    dsn = os.environ.get("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    if not dsn or url.hostname not in {"localhost", "127.0.0.1", "::1"} or "test" not in url.path:
        pytest.skip("Requires a local test database, provided by the backend CI shard")
    schema = "filings_459_" + uuid4().hex
    db = await asyncpg.connect(dsn)
    await db.execute(f"CREATE SCHEMA {schema}")
    try:
        await db.execute(f"SET search_path TO {schema}")
        await db.execute("CREATE TABLE practices (id integer PRIMARY KEY)")
        await db.execute("INSERT INTO practices VALUES (1), (2)")
        await db.execute(FORWARD)
        yield db
    finally:
        await db.execute(f"DROP SCHEMA {schema} CASCADE")
        await db.close()


async def insert(conn, **over):
    row = {**ROW, **over}
    return await conn.fetchval(
        f"INSERT INTO practice_filings ({', '.join(row)})"
        f" VALUES ({', '.join(f'${i}' for i in range(1, len(row) + 1))}) RETURNING id",
        *row.values(),
    )


@pytest.mark.asyncio
async def test_a_filing_waiting_and_an_answered_one_are_accepted(conn):
    await insert(conn)
    await insert(
        conn,
        answered_on=FILED,
        answer="issued",
        answered_by="consultant@example.test",
        authority_reference=None,
        usual_days_min=None,
        usual_days_max=None,
        expected_by=None,
    )
    assert await conn.fetchval("SELECT count(*) FROM practice_filings") == 2


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "over",
    [
        {"usual_days_min": None},
        {"usual_days_max": None},
        {"usual_days_min": 9},
        {"usual_days_min": -1, "usual_days_max": 0},
        {"expected_by": date(2026, 12, 9)},
        {"answer": "issued", "answered_by": "consultant@example.test"},
        {"answered_on": FILED, "answered_by": "consultant@example.test"},
        {"answered_on": FILED, "answer": "issued"},
        {"answered_by": "consultant@example.test"},
        {"answered_on": FILED, "answer": "approved", "answered_by": "consultant@example.test"},
        {
            "answered_on": date(2026, 12, 9),
            "answer": "refused",
            "answered_by": "consultant@example.test",
        },
        {"authority_reference": "  "},
        {"authority_reference": ""},
    ],
    ids=[
        "min-without-max",
        "max-without-min",
        "min-above-max",
        "negative-min",
        "expected-before-filing",
        "answer-without-day",
        "day-without-answer",
        "answer-without-who",
        "who-without-answer",
        "unknown-answer",
        "answered-before-filing",
        "blank-reference",
        "empty-reference",
    ],
)
async def test_a_row_that_breaks_one_rule_is_refused(conn, over):
    with pytest.raises(asyncpg.CheckViolationError):
        await insert(conn, **over)


@pytest.mark.asyncio
async def test_each_of_the_three_answers_is_accepted(conn):
    for answer in ("issued", "refused", "more_documents"):
        await insert(conn, answered_on=FILED, answer=answer, answered_by="consultant@example.test")


@pytest.mark.asyncio
async def test_a_practice_has_one_filing_waiting_for_an_answer(conn):
    await insert(conn)
    await insert(conn, practice_id=2)
    with pytest.raises(asyncpg.UniqueViolationError):
        await insert(conn)
    await conn.execute(
        "UPDATE practice_filings SET answered_on = filed_on, answer = 'more_documents',"
        " answered_by = recorded_by WHERE practice_id = 1"
    )
    await insert(conn)


@pytest.mark.asyncio
async def test_a_blank_follow_up_is_refused_and_a_filing_takes_its_follow_ups_away(conn):
    filing = await insert(conn)
    sql = (
        "INSERT INTO practice_filing_followups (filing_id, noted_on, note, noted_by)"
        " VALUES ($1, $2, $3, 'consultant@example.test')"
    )
    await conn.execute(sql, filing, FILED, "Called the office")
    with pytest.raises(asyncpg.CheckViolationError):
        await conn.execute(sql, filing, FILED, "   ")
    with pytest.raises(asyncpg.ForeignKeyViolationError):
        await conn.execute(sql, filing + 1000, FILED, "No such filing")
    await conn.execute("DELETE FROM practices WHERE id = 1")
    assert await conn.fetchval("SELECT count(*) FROM practice_filings") == 0
    assert await conn.fetchval("SELECT count(*) FROM practice_filing_followups") == 0


@pytest.mark.asyncio
async def test_a_filing_of_no_practice_is_refused(conn):
    with pytest.raises(asyncpg.ForeignKeyViolationError):
        await insert(conn, practice_id=3)


@pytest.mark.asyncio
async def test_the_rollback_keeps_a_recorded_filing_and_drops_empty_tables(conn):
    await insert(conn)
    with pytest.raises(asyncpg.RaiseError, match="Filings exist"):
        async with conn.transaction():
            await conn.execute(ROLLBACK)
    assert await conn.fetchval("SELECT count(*) FROM practice_filings") == 1
    await conn.execute("DELETE FROM practice_filings")
    async with conn.transaction():
        await conn.execute(ROLLBACK)
    assert await conn.fetchval("SELECT to_regclass('practice_filings')") is None
    assert await conn.fetchval("SELECT to_regclass('practice_filing_followups')") is None
