"""Migration 461: the clock after delivery, one row per practice.

Each test owns a disposable schema holding a minimal ``practices`` table and the forward part of
the migration; the rollback is run against it too. Invented values only.
"""

from __future__ import annotations

import os
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

from backend.db.migration_base import split_migration_sql

pytestmark = pytest.mark.integration

PATH = Path(__file__).resolve().parents[2] / "db/migrations_v2/461_practice_stay_dates.sql"
FORWARD, ROLLBACK = split_migration_sql(PATH.read_text(encoding="utf-8"))
WHO = "consultant@example.test"
AT = datetime(2026, 12, 12, 3, 0, tzinfo=timezone.utc)
ROW = {
    "practice_id": 1,
    "entry_date": date(2026, 12, 12),
    "entry_source": "confirmed",
    "written_by": WHO,
    "confirmed_by": WHO,
    "confirmed_at": AT,
    "extension": None,
    "extension_practice_id": None,
    "extension_by": None,
    "extension_at": None,
}
OPENED = {
    "extension": "opened",
    "extension_practice_id": 2,
    "extension_by": WHO,
    "extension_at": AT,
}


@pytest_asyncio.fixture
async def conn():
    dsn = os.environ.get("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    if not dsn or url.hostname not in {"localhost", "127.0.0.1", "::1"} or "test" not in url.path:
        pytest.skip("Requires a local test database, provided by the backend CI shard")
    schema = "stay_461_" + uuid4().hex
    db = await asyncpg.connect(dsn)
    await db.execute(f"CREATE SCHEMA {schema}")
    try:
        await db.execute(f"SET search_path TO {schema}")
        await db.execute("CREATE TABLE practices (id integer PRIMARY KEY)")
        await db.execute("INSERT INTO practices VALUES (1), (2), (3), (4)")
        await db.execute(FORWARD)
        yield db
    finally:
        await db.execute(f"DROP SCHEMA {schema} CASCADE")
        await db.close()


async def insert(conn, **over):
    row = {**ROW, **over}
    await conn.execute(
        f"INSERT INTO practice_stay_dates ({', '.join(row)})"
        f" VALUES ({', '.join(f'${i}' for i in range(1, len(row) + 1))})",
        *row.values(),
    )


@pytest.mark.asyncio
async def test_a_confirmed_day_a_proposed_one_and_both_extension_answers_are_accepted(conn):
    await insert(conn)
    await insert(
        conn,
        practice_id=2,
        entry_source="proposed",
        written_by="client",
        confirmed_by=None,
        confirmed_at=None,
    )
    await insert(conn, practice_id=3, **OPENED)
    await insert(conn, practice_id=4, extension="not_needed", extension_by=WHO, extension_at=AT)
    assert await conn.fetchval("SELECT count(*) FROM practice_stay_dates") == 4
    assert await conn.fetchval(
        "SELECT written_at IS NOT NULL FROM practice_stay_dates WHERE practice_id = 1"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "over",
    [
        {"entry_source": "guessed"},
        {"entry_source": "guessed", "confirmed_by": None, "confirmed_at": None},
        {"entry_source": "proposed"},
        {"confirmed_by": None},
        {"confirmed_at": None},
        {"entry_source": "proposed", "confirmed_by": None},
        {"written_by": "  "},
        {"extension": "maybe", "extension_by": WHO, "extension_at": AT},
        {"extension": "opened"},
        {"extension": "opened", "extension_by": WHO},
        {"extension_by": WHO, "extension_at": AT},
        {"extension_practice_id": 2},
        {
            "extension": "not_needed",
            "extension_by": WHO,
            "extension_at": AT,
            "extension_practice_id": 2,
        },
        {**OPENED, "extension_practice_id": 1},
    ],
    ids=[
        "unknown-source",
        "unknown-source-unconfirmed",
        "proposed-but-confirmed-by",
        "confirmed-without-who",
        "confirmed-without-when",
        "proposed-with-a-when",
        "blank-writer",
        "unknown-extension-answer",
        "answer-without-who",
        "answer-without-when",
        "who-without-answer",
        "practice-without-answer",
        "not-needed-with-a-practice",
        "extension-is-itself",
    ],
)
async def test_a_row_that_breaks_one_rule_is_refused(conn, over):
    with pytest.raises(asyncpg.CheckViolationError):
        await insert(conn, **over)


@pytest.mark.asyncio
async def test_one_row_per_practice_and_one_opening_per_extension_practice(conn):
    await insert(conn, **OPENED)
    with pytest.raises(asyncpg.UniqueViolationError):
        await insert(conn)
    with pytest.raises(asyncpg.UniqueViolationError):
        await insert(conn, practice_id=3, **OPENED)


@pytest.mark.asyncio
async def test_no_practice_no_row_and_the_links_follow_the_practices(conn):
    with pytest.raises(asyncpg.ForeignKeyViolationError):
        await insert(conn, practice_id=9)
    with pytest.raises(asyncpg.ForeignKeyViolationError):
        await insert(conn, **{**OPENED, "extension_practice_id": 9})
    await insert(conn, **OPENED)
    await conn.execute("DELETE FROM practices WHERE id = 2")
    assert await conn.fetchrow(
        "SELECT extension, extension_practice_id FROM practice_stay_dates WHERE practice_id = 1"
    ) == ("opened", None)
    await conn.execute("DELETE FROM practices WHERE id = 1")
    assert await conn.fetchval("SELECT count(*) FROM practice_stay_dates") == 0


@pytest.mark.asyncio
async def test_the_rollback_keeps_a_recorded_day_and_drops_an_empty_table(conn):
    await insert(conn)
    with pytest.raises(asyncpg.RaiseError, match="Stay dates exist"):
        async with conn.transaction():
            await conn.execute(ROLLBACK)
    assert await conn.fetchval("SELECT count(*) FROM practice_stay_dates") == 1
    await conn.execute("DELETE FROM practice_stay_dates")
    async with conn.transaction():
        await conn.execute(ROLLBACK)
    assert await conn.fetchval("SELECT to_regclass('practice_stay_dates')") is None
