"""The client's matters carry the clock after delivery (V5c-1), on a real PostgreSQL.

Each test owns a disposable schema: the tables the statements and the clock read, then migrations
459 and 461. The routes are called as functions with the client and the pool they depend on, so
the statements under test are the very ones they send. Invented names only.
"""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import AsyncMock
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio
from fastapi import HTTPException

from backend.app.routers import portal_matters as module
from backend.db.migration_base import split_migration_sql
from backend.services.crm import practice_stay

CLIENT = {"client_id": 31}
MIGRATIONS = Path(__file__).resolve().parents[2] / "db/migrations_v2"
SQL = """
CREATE TABLE practice_types (id int PRIMARY KEY, code text, name text, category text,
    is_active boolean);
CREATE TABLE practices (id int PRIMARY KEY, client_id int, family_member_id int, assigned_to text,
    client_visible boolean, status text, missing_documents text, expiry_date timestamptz,
    updated_at timestamptz, created_at timestamptz, practice_type_id int, created_by text);
CREATE TABLE service_cards (practice_type_id integer PRIMARY KEY, visa_type_code text, stage text,
    active boolean);
CREATE TABLE visa_types (code text PRIMARY KEY, verification_status text, superseded_by text,
    valid_from date, valid_until date, initial_stay_days integer, extendable boolean);
CREATE TABLE practice_delivery_completions (practice_id integer PRIMARY KEY);
INSERT INTO practice_types VALUES
    (1, 'zz_c1', 'Zz C1 Tourism', 'visa', true),
    (2, 'zz_c1_ext', 'Zz C1 Extension', 'visa', true);
INSERT INTO service_cards VALUES (1, 'C1', 'new', true), (2, 'C1', 'extension', true);
INSERT INTO visa_types VALUES ('C1', 'VERIFIED', NULL, NULL, NULL, 60, true);
INSERT INTO practices VALUES
    (1, 31, NULL, NULL, true, 'completed', NULL, NULL, '2026-12-01', '2026-11-20', 1),
    (2, 31, NULL, NULL, NULL, 'completed', NULL, NULL, '2026-12-02', '2026-11-20', 1),
    (3, 32, NULL, NULL, true, 'completed', NULL, NULL, '2026-12-03', '2026-11-20', 1),
    (4, 31, NULL, NULL, false, 'completed', NULL, NULL, '2026-12-04', '2026-11-20', 1),
    (5, 31, NULL, NULL, true, 'on_process', NULL, NULL, '2026-12-05', '2026-11-20', 1),
    (6, 31, NULL, NULL, true, 'completed', NULL, NULL, '2026-12-06', '2026-11-20', 1),
    (7, 31, 5, NULL, true, 'completed', NULL, NULL, '2026-12-07', '2026-11-20', 1);
INSERT INTO practice_delivery_completions VALUES (1), (2), (3), (4), (5), (7);
"""
ENTRY = """
INSERT INTO practice_stay_dates (practice_id, entry_date, entry_source, written_by, confirmed_by,
    confirmed_at)
VALUES (2, '2026-12-12', 'confirmed', 'zz@example.test', 'zz@example.test', now());
INSERT INTO practice_stay_dates (practice_id, entry_date, entry_source, written_by)
VALUES (3, '2026-12-13', 'proposed', 'zz@example.test');
"""
CLOCK = {
    "entry_date": None,
    "entry_confirmed": None,
    "stay_days": 60,
    "end_of_stay": None,
    "extension": {"from": None, "service": "Zz C1 Extension", "answer": None},
}


@pytest_asyncio.fixture
async def pool(monkeypatch):
    dsn = os.environ.get("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    if not dsn or url.hostname not in {"localhost", "127.0.0.1", "::1"} or "test" not in url.path:
        pytest.skip("Requires a local test database, provided by the backend CI shard")
    schema = "matters_stay_" + uuid4().hex
    admin = await asyncpg.connect(dsn)
    await admin.execute(f"CREATE SCHEMA {schema}")
    db = None
    try:
        db = await asyncpg.create_pool(
            dsn, min_size=1, max_size=2, server_settings={"search_path": schema}
        )
        async with db.acquire() as conn:
            await conn.execute(SQL)
            for name in ("459_practice_filings.sql", "461_practice_stay_dates.sql"):
                text = (MIGRATIONS / name).read_text(encoding="utf-8")
                await conn.execute(split_migration_sql(text)[0])
            await conn.execute(ENTRY)
        monkeypatch.setattr(module, "documents_pending", AsyncMock(return_value=None))
        yield db
    finally:
        if db is not None:
            await db.close()
        await admin.execute(f"DROP SCHEMA {schema} CASCADE")
        await admin.close()


@pytest.fixture
def read(monkeypatch):
    """The practices whose clock the routes read."""
    ids: list[int] = []

    async def spy(conn, practice_id):
        ids.append(practice_id)
        return await practice_stay.stay_of(conn, practice_id)

    monkeypatch.setattr(module, "stay_of", spy)
    return ids


async def listed(pool):
    got = await module.list_matters(client=CLIENT, pool=pool)
    return {m["id"]: m for m in got["matters"]}


async def detail(pool, matter_id):
    return (await module.get_matter_detail(matter_id, client=CLIENT, pool=pool))["matter"]


@pytest.mark.asyncio
async def test_the_list_carries_the_clock_of_a_delivered_completed_practice(pool, read):
    matters = await listed(pool)

    assert sorted(matters) == [1, 2, 5, 6, 7]
    assert matters[1]["stay"] == CLOCK
    assert matters[2]["stay"] == {
        "entry_date": "2026-12-12",
        "entry_confirmed": True,
        "stay_days": 60,
        "end_of_stay": "2027-02-09",
        "extension": {"from": "2027-01-26", "service": "Zz C1 Extension", "answer": None},
    }
    assert "zz_c1_ext" not in str(matters)
    assert "example.test" not in str(matters)


@pytest.mark.asyncio
async def test_the_clock_of_a_family_members_practice_reaches_the_client(pool, read):
    matters = await listed(pool)

    assert matters[7]["stay"] == CLOCK
    assert (await detail(pool, 7))["stay"] == CLOCK


@pytest.mark.asyncio
async def test_the_list_gives_no_clock_to_an_open_or_undelivered_practice(pool, read):
    matters = await listed(pool)

    assert matters[5]["stay"] is None
    assert matters[6]["stay"] is None


@pytest.mark.asyncio
async def test_the_list_reads_only_the_completed_practices_of_the_client(pool, read):
    await listed(pool)

    assert sorted(read) == [1, 2, 6, 7]


@pytest.mark.asyncio
async def test_the_detail_carries_the_clock(pool, read):
    matter = await detail(pool, 2)

    assert matter["stay"]["end_of_stay"] == "2027-02-09"
    assert matter["stay"]["entry_confirmed"] is True
    assert matter["description"] == "This matter is complete."
    assert read == [2]


@pytest.mark.asyncio
async def test_the_detail_of_an_open_practice_has_no_clock_and_reads_none(pool, read):
    matter = await detail(pool, 5)

    assert matter["stay"] is None
    assert read == []


@pytest.mark.asyncio
@pytest.mark.parametrize("matter_id", [3, 4])
async def test_another_clients_practice_or_a_hidden_one_is_not_read(pool, read, matter_id):
    with pytest.raises(HTTPException) as caught:
        await detail(pool, matter_id)

    assert caught.value.status_code == 404
    assert read == []


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["cancelled", "rejected"])
async def test_a_cancelled_or_rejected_practice_with_a_stay_row_is_not_listed_or_read(
    pool, read, status
):
    async with pool.acquire() as conn:
        await conn.execute("UPDATE practices SET status = $1 WHERE id = 2", status)

    matters = await listed(pool)

    assert 2 not in matters
    assert 2 not in read
    with pytest.raises(HTTPException) as caught:
        await detail(pool, 2)
    assert caught.value.status_code == 404
    assert 2 not in read


@pytest.mark.asyncio
async def test_an_opened_extension_reads_opened_without_the_practice_it_opened(pool, read):
    async with pool.acquire() as conn:
        await conn.execute(
            """UPDATE practice_stay_dates SET extension = 'opened', extension_practice_id = 6,
                   extension_by = 'zz@example.test', extension_at = now() WHERE practice_id = 2"""
        )

    stay = (await detail(pool, 2))["stay"]

    assert stay["extension"] == {
        "from": "2027-01-26",
        "service": "Zz C1 Extension",
        "answer": "opened",
    }
    assert "practice_id" not in stay["extension"]
    assert "zz_c1_ext" not in str(stay)


async def _opened_from_2(pool, extension_practice, flag="unchanged"):
    async with pool.acquire() as conn:
        if flag != "unchanged":
            await conn.execute(
                "UPDATE practices SET client_visible = $1 WHERE id = $2", flag, extension_practice
            )
        await conn.execute(
            """UPDATE practice_stay_dates SET extension = 'opened', extension_practice_id = $1,
                   extension_by = 'zz@example.test', extension_at = now() WHERE practice_id = 2""",
            extension_practice,
        )


@pytest.mark.asyncio
async def test_an_extension_opened_as_a_hidden_practice_has_no_line_on_the_list_and_detail(
    pool, read
):
    await _opened_from_2(pool, 6, False)

    listed_stay = (await listed(pool))[2]["stay"]
    detail_stay = (await detail(pool, 2))["stay"]

    for stay in (listed_stay, detail_stay):
        assert stay["extension"] is None
        assert stay["entry_date"] == "2026-12-12"
        assert stay["end_of_stay"] == "2027-02-09"
        assert stay["stay_days"] == 60


@pytest.mark.asyncio
@pytest.mark.parametrize("flag", [True, None])
async def test_an_extension_opened_as_a_visible_or_unset_practice_keeps_its_line(pool, read, flag):
    await _opened_from_2(pool, 6, flag)

    for stay in ((await listed(pool))[2]["stay"], (await detail(pool, 2))["stay"]):
        assert stay["extension"] == {
            "from": "2027-01-26",
            "service": "Zz C1 Extension",
            "answer": "opened",
        }


@pytest.mark.asyncio
async def test_an_extension_with_no_practice_keeps_its_offer(pool, read):
    async with pool.acquire() as conn:
        await conn.execute(
            """UPDATE practice_stay_dates SET extension = 'not_needed', extension_by = 'zz@example.test',
                   extension_at = now() WHERE practice_id = 2"""
        )

    stay = (await detail(pool, 2))["stay"]

    assert stay["extension"] is not None and stay["extension"]["answer"] == "not_needed"
