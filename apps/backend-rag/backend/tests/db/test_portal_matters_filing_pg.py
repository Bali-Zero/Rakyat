"""The client's matters carry the filing that waits for the authority's answer (V4c), on a real
PostgreSQL.

Each test owns a disposable schema: the two tables the statements read, then migration 459. The
routes are called as functions with the client and the pool they depend on, so the statements
under test are the very ``MATTERS_SQL`` and ``MATTER_SQL`` they send. Invented names only.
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

CLIENT = {"client_id": 31}
SQL = """
CREATE TABLE practice_types (id int PRIMARY KEY, name text, category text, code text);
CREATE TABLE practices (id int PRIMARY KEY, client_id int, client_visible boolean, status text,
    missing_documents text, expiry_date timestamptz, updated_at timestamptz, practice_type_id int, created_by text);
INSERT INTO practice_types VALUES (1, 'Zz Visit Visa', 'visa');
INSERT INTO practices VALUES
    (1, 31, true, 'on_process', NULL, NULL, '2026-12-01', 1),
    (2, 31, true, 'on_process', NULL, NULL, '2026-12-02', 1),
    (3, 31, NULL, 'on_process', NULL, NULL, '2026-12-03', 1),
    (4, 31, true, 'submitted_to_gov', NULL, NULL, '2026-12-04', 1),
    (5, 31, true, 'completed', NULL, NULL, '2026-12-05', 1),
    (6, 31, false, 'on_process', NULL, NULL, '2026-12-06', 1),
    (7, 32, true, 'on_process', NULL, NULL, '2026-12-07', 1),
    (8, 31, true, 'waiting_documents', NULL, NULL, '2026-12-08', 1);
"""
FILINGS = """
INSERT INTO practice_filings
    (practice_id, filed_on, authority_reference, usual_days_min, usual_days_max, expected_by,
     answered_on, answer, recorded_by, answered_by)
VALUES
    (1, '2026-10-01', 'ZZ-OLD', 6, 8, '2026-10-09', '2026-10-10', 'more_documents',
     'zz@example.test', 'zz@example.test'),
    (1, '2026-11-20', 'ZZ-REF', 6, 8, '2026-12-02', NULL, NULL, 'zz@example.test', NULL),
    (2, '2026-10-01', NULL, 6, 8, '2026-10-09', '2026-10-12', 'issued',
     'zz@example.test', 'zz@example.test'),
    (3, '2026-11-25', NULL, NULL, NULL, NULL, NULL, NULL, 'zz@example.test', NULL),
    (4, '2026-11-26', NULL, 7, 10, '2026-12-10', NULL, NULL, 'zz@example.test', NULL),
    (5, '2026-11-27', NULL, 6, 8, '2026-12-09', NULL, NULL, 'zz@example.test', NULL),
    (6, '2026-11-28', NULL, 6, 8, '2026-12-10', NULL, NULL, 'zz@example.test', NULL),
    (7, '2026-11-29', NULL, 6, 8, '2026-12-11', NULL, NULL, 'zz@example.test', NULL);
"""


@pytest_asyncio.fixture
async def pool(monkeypatch):
    dsn = os.environ.get("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    if not dsn or url.hostname not in {"localhost", "127.0.0.1", "::1"} or "test" not in url.path:
        pytest.skip("Requires a local test database, provided by the backend CI shard")
    schema = "matters_" + uuid4().hex
    admin = await asyncpg.connect(dsn)
    await admin.execute(f"CREATE SCHEMA {schema}")
    db = None
    try:
        db = await asyncpg.create_pool(
            dsn, min_size=1, max_size=2, server_settings={"search_path": schema}
        )
        migration = (
            Path(__file__).resolve().parents[2] / "db/migrations_v2/459_practice_filings.sql"
        )
        async with db.acquire() as conn:
            await conn.execute(SQL)
            await conn.execute(split_migration_sql(migration.read_text(encoding="utf-8"))[0])
            await conn.execute(FILINGS)
        monkeypatch.setattr(module, "documents_pending", AsyncMock(return_value=None))
        yield db
    finally:
        if db is not None:
            await db.close()
        await admin.execute(f"DROP SCHEMA {schema} CASCADE")
        await admin.close()


async def listed(pool):
    got = await module.list_matters(client=CLIENT, pool=pool)
    return {m["id"]: m for m in got["matters"]}


async def detail(pool, matter_id):
    return (await module.get_matter_detail(matter_id, client=CLIENT, pool=pool))["matter"]


@pytest.mark.asyncio
async def test_the_list_carries_the_waiting_filing_once_and_only_its_days(pool):
    matters = await listed(pool)

    assert sorted(matters) == [1, 2, 3, 4, 5, 8]
    assert matters[1]["filing"] == {"filed_on": "2026-11-20", "expected_by": "2026-12-02"}
    assert matters[1]["next_step"] == "Wait for the authority's answer"
    assert matters[3]["filing"] == {"filed_on": "2026-11-25", "expected_by": None}
    assert matters[4]["filing"] == {"filed_on": "2026-11-26", "expected_by": "2026-12-10"}


@pytest.mark.asyncio
async def test_the_list_shows_no_filing_once_answered_or_off_on_process(pool):
    matters = await listed(pool)

    assert matters[2]["filing"] is None
    assert matters[2]["next_step"] == "Team is processing this matter"
    assert matters[5]["filing"] is None
    assert matters[5]["next_step"] == "Completed"
    assert matters[8]["filing"] is None
    assert matters[8]["next_step"] == "Upload requested documents"


@pytest.mark.asyncio
async def test_the_list_keeps_its_order(pool):
    got = await module.list_matters(client=CLIENT, pool=pool)

    assert [m["id"] for m in got["matters"]] == [8, 5, 4, 3, 2, 1]


@pytest.mark.asyncio
async def test_the_detail_says_when_it_was_submitted_and_when_an_answer_usually_comes(pool):
    matter = await detail(pool, 1)

    assert matter["filing"] == {"filed_on": "2026-11-20", "expected_by": "2026-12-02"}
    assert matter["status_label"] == "In progress"
    assert matter["description"] == (
        "Submitted to the authority on 20 Nov 2026. An answer usually comes by 2 Dec 2026."
    )
    assert matter["next_step"] == "Wait for the authority's answer"
    assert "ZZ-REF" not in str(matter)
    assert "example.test" not in str(matter)


@pytest.mark.asyncio
async def test_the_detail_without_an_expected_day_says_only_the_day_it_was_submitted(pool):
    matter = await detail(pool, 3)

    assert matter["description"] == "Submitted to the authority on 25 Nov 2026."


@pytest.mark.asyncio
async def test_the_detail_of_an_answered_or_completed_practice_keeps_its_text(pool):
    answered = await detail(pool, 2)
    completed = await detail(pool, 5)

    assert answered["filing"] is None
    assert answered["description"] == "We are working on this now."
    assert completed["filing"] is None
    assert completed["description"] == "This matter is complete."


@pytest.mark.asyncio
@pytest.mark.parametrize("matter_id", [6, 7])
async def test_a_hidden_practice_or_another_clients_is_not_found(pool, matter_id):
    with pytest.raises(HTTPException) as caught:
        await detail(pool, matter_id)

    assert caught.value.status_code == 404


@pytest.mark.asyncio
async def test_manual_voa_matters_need_no_garuda_tables(pool):
    await pool.execute("UPDATE practice_types SET code='ext_b1_voa' WHERE id=1")
    for matter in ((await listed(pool))[1], await detail(pool, 1)):
        assert "voa_stage" not in matter and "created_by" not in matter
