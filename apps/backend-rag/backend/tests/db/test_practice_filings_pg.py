"""``practice_filings`` on a real PostgreSQL: record a filing, its follow-ups and its answer.

Each test owns a disposable schema (the tables the writes read, then migration 459). Bali's
today is fixed per test; the window comes from the committed processing-time snapshot and the
expected day from the decreed holidays (24 and 25 December 2026, 1 and 5 January 2027).
Invented names and ``example.test`` addresses only.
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
from fastapi import HTTPException

from backend.db.migration_base import split_migration_sql
from backend.services.crm import practice_filings as module

STAFF = {"email": "consultant@example.test", "role": "consultant"}
OTHER = {"email": "other@example.test", "role": "consultant"}
TODAY = date(2026, 12, 10)
SQL = """
CREATE TABLE practice_types (id int PRIMARY KEY, code text, name text, category text);
CREATE TABLE client_family_members (id int PRIMARY KEY, client_id int);
CREATE TABLE practices (id int PRIMARY KEY, client_id int, family_member_id int, assigned_to text,
    client_visible boolean, status text, payment_status text, practice_type_id int);
CREATE TABLE service_cards (practice_type_id int, visa_type_code text, active boolean);
INSERT INTO practice_types VALUES (1, 'zz_c1', 'Zz C1', 'visa'), (2, 'zz_nocode', 'Zz none', 'visa'),
    (3, 'zz_unknown', 'Zz unknown', 'visa'), (4, 'zz_off', 'Zz off', 'visa');
INSERT INTO service_cards VALUES (1, 'C1', true), (2, NULL, true), (3, 'ZZ9', true), (4, 'C1', false);
INSERT INTO practices VALUES
    (7, 31, NULL, 'consultant@example.test', true, 'on_process', 'paid', 1),
    (8, 31, NULL, 'consultant@example.test', true, 'on_process', 'paid', 2),
    (9, 31, NULL, 'consultant@example.test', true, 'on_process', 'paid', 3),
    (10, 31, NULL, 'consultant@example.test', true, 'on_process', 'paid', 4),
    (11, 31, NULL, 'consultant@example.test', true, 'waiting_documents', 'paid', 1),
    (12, 31, NULL, 'consultant@example.test', true, 'completed', 'paid', 1),
    (13, 31, NULL, 'consultant@example.test', true, 'submitted_to_gov', 'paid', 1);
"""


@pytest_asyncio.fixture
async def pool(monkeypatch):
    dsn = os.environ.get("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    if not dsn or url.hostname not in {"localhost", "127.0.0.1", "::1"} or "test" not in url.path:
        pytest.skip("Requires a local test database, provided by the backend CI shard")
    schema = "filings_" + uuid4().hex
    admin = await asyncpg.connect(dsn)
    await admin.execute(f"CREATE SCHEMA {schema}")
    db = None
    try:
        db = await asyncpg.create_pool(
            dsn, min_size=1, max_size=4, server_settings={"search_path": schema}
        )
        migration = (
            Path(__file__).resolve().parents[2] / "db/migrations_v2/459_practice_filings.sql"
        )
        async with db.acquire() as conn:
            await conn.execute(SQL)
            await conn.execute(split_migration_sql(migration.read_text(encoding="utf-8"))[0])
        monkeypatch.setattr(module, "business_today", lambda: TODAY)
        yield db
    finally:
        if db is not None:
            await db.close()
        await admin.execute(f"DROP SCHEMA {schema} CASCADE")
        await admin.close()


def today(monkeypatch, day):
    monkeypatch.setattr(module, "business_today", lambda: day)


async def read(pool, practice_id):
    async with pool.acquire() as conn:
        return await module.filing_of(conn, practice_id)


async def refused(call, status, text):
    with pytest.raises(HTTPException) as caught:
        await call
    assert caught.value.status_code == status
    assert text in caught.value.detail


@pytest.mark.asyncio
async def test_a_filing_takes_the_window_of_its_card_and_the_last_day_of_it(pool):
    got = await module.record_filing(pool, 7, STAFF, TODAY, "ZZ-REF-1")

    assert got == {
        "filing": {
            "filed_on": "2026-12-10",
            "authority_reference": "ZZ-REF-1",
            "usual_days": {"min": 6, "max": 8},
            "expected_by": "2026-12-22",
            "working_days_since": 0,
            "answered_on": None,
            "answer": None,
            "followups": [],
        }
    }
    async with pool.acquire() as conn:
        assert await conn.fetchval("SELECT recorded_by FROM practice_filings") == STAFF["email"]


@pytest.mark.asyncio
async def test_the_expected_day_skips_weekends_and_decreed_holidays(pool, monkeypatch):
    today(monkeypatch, date(2026, 12, 21))
    got = (await module.record_filing(pool, 7, STAFF, date(2026, 12, 21), None))["filing"]

    assert got["expected_by"] == "2027-01-06"
    assert got["authority_reference"] is None


@pytest.mark.asyncio
async def test_a_window_that_reaches_a_year_not_decreed_gives_no_expected_day(pool, monkeypatch):
    today(monkeypatch, date(2027, 12, 28))
    got = (await module.record_filing(pool, 7, STAFF, date(2027, 12, 28), None))["filing"]

    assert got["usual_days"] == {"min": 6, "max": 8}
    assert got["expected_by"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "practice_id", [8, 9, 10], ids=["no-code", "code-not-in-snapshot", "card-off"]
)
async def test_a_card_that_names_no_window_gives_none(pool, practice_id):
    got = (await module.record_filing(pool, practice_id, STAFF, TODAY, None))["filing"]

    assert got["usual_days"] is None
    assert got["expected_by"] is None


@pytest.mark.asyncio
async def test_the_working_days_since_count_up_to_bali_today(pool, monkeypatch):
    await module.record_filing(pool, 7, STAFF, TODAY, None)
    today(monkeypatch, date(2026, 12, 17))

    assert (await read(pool, 7))["working_days_since"] == 5


@pytest.mark.asyncio
async def test_a_legacy_name_of_on_process_is_accepted(pool):
    assert (await module.record_filing(pool, 13, STAFF, TODAY, None))["filing"] is not None


@pytest.mark.asyncio
@pytest.mark.parametrize("practice_id", [11, 12], ids=["waiting-documents", "completed"])
async def test_a_practice_not_on_process_is_refused(pool, practice_id):
    await refused(module.record_filing(pool, practice_id, STAFF, TODAY, None), 409, "On Process")
    assert await read(pool, practice_id) is None


@pytest.mark.asyncio
async def test_a_second_filing_waits_for_the_first_answer(pool):
    await module.record_filing(pool, 7, STAFF, TODAY, None)
    await refused(module.record_filing(pool, 7, STAFF, TODAY, None), 409, "already has a filing")

    await module.record_answer(pool, 7, STAFF, TODAY, "more_documents")
    got = (await module.record_filing(pool, 7, STAFF, TODAY, "ZZ-REF-2"))["filing"]
    assert (got["authority_reference"], got["answer"]) == ("ZZ-REF-2", None)


@pytest.mark.asyncio
async def test_a_filing_day_after_bali_today_is_refused(pool):
    await refused(
        module.record_filing(pool, 7, STAFF, date(2026, 12, 11), None), 422, "later than today"
    )


@pytest.mark.asyncio
async def test_a_caller_who_cannot_manage_the_practice_sees_no_practice(pool):
    await refused(module.record_filing(pool, 7, OTHER, TODAY, None), 404, "not found")
    await module.record_filing(pool, 7, STAFF, TODAY, None)
    await refused(module.add_followup(pool, 7, OTHER, TODAY, "Called"), 404, "not found")
    await refused(module.record_answer(pool, 7, OTHER, TODAY, "issued"), 404, "not found")
    assert (await read(pool, 7))["followups"] == []


@pytest.mark.asyncio
async def test_a_machine_caller_is_refused(pool):
    machine = {"email": "service@example.test", "role": "service"}
    await refused(module.record_filing(pool, 7, machine, TODAY, None), 403, "Staff access")


@pytest.mark.asyncio
async def test_follow_ups_are_read_oldest_first(pool, monkeypatch):
    await module.record_filing(pool, 7, STAFF, TODAY, None)
    today(monkeypatch, date(2026, 12, 14))
    await module.add_followup(pool, 7, STAFF, date(2026, 12, 14), "Second call")
    got = (await module.add_followup(pool, 7, STAFF, date(2026, 12, 11), "First call"))["filing"]

    assert got["followups"] == [
        {"noted_on": "2026-12-11", "note": "First call"},
        {"noted_on": "2026-12-14", "note": "Second call"},
    ]


@pytest.mark.asyncio
async def test_a_follow_up_needs_a_filing_waiting_and_a_day_inside_it(pool):
    await refused(module.add_followup(pool, 7, STAFF, TODAY, "Called"), 409, "no filing")
    await module.record_filing(pool, 7, STAFF, date(2026, 12, 9), None)
    await refused(
        module.add_followup(pool, 7, STAFF, date(2026, 12, 8), "Called"), 422, "earlier than"
    )
    await module.add_followup(pool, 7, STAFF, date(2026, 12, 9), "Called on the filing day")
    await refused(
        module.add_followup(pool, 7, STAFF, date(2026, 12, 11), "Called"), 422, "later than today"
    )
    await module.record_answer(pool, 7, STAFF, TODAY, "issued")
    await refused(module.add_followup(pool, 7, STAFF, TODAY, "Called"), 409, "no filing")


@pytest.mark.asyncio
@pytest.mark.parametrize("answer", ["issued", "refused", "more_documents"])
async def test_an_answer_closes_the_filing(pool, answer):
    await module.record_filing(pool, 7, STAFF, date(2026, 12, 8), None)
    got = (await module.record_answer(pool, 7, STAFF, TODAY, answer))["filing"]

    assert (got["answered_on"], got["answer"], got["working_days_since"]) == (
        "2026-12-10",
        answer,
        None,
    )
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT answered_by FROM practice_filings")
        status = await conn.fetchval("SELECT status FROM practices WHERE id = 7")
    assert row["answered_by"] == STAFF["email"]
    assert status == "on_process"


@pytest.mark.asyncio
async def test_an_answer_needs_a_filing_waiting_a_known_word_and_a_day_inside_it(pool):
    await refused(module.record_answer(pool, 7, STAFF, TODAY, "issued"), 409, "no filing")
    await module.record_filing(pool, 7, STAFF, date(2026, 12, 9), None)
    await refused(module.record_answer(pool, 7, STAFF, TODAY, "approved"), 422, "Unknown")
    await refused(
        module.record_answer(pool, 7, STAFF, date(2026, 12, 8), "issued"), 422, "earlier than"
    )
    await refused(
        module.record_answer(pool, 7, STAFF, date(2026, 12, 11), "issued"), 422, "later than today"
    )
    assert (await read(pool, 7))["answer"] is None


@pytest.mark.asyncio
async def test_the_filing_waiting_is_read_before_a_later_answered_one(pool):
    await module.record_filing(pool, 7, STAFF, date(2026, 12, 9), "ZZ-LATE")
    await module.record_answer(pool, 7, STAFF, TODAY, "more_documents")
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO practice_filings (practice_id, filed_on, recorded_by)"
            " VALUES (7, '2026-12-01', 'consultant@example.test')"
        )
    assert (await read(pool, 7))["filed_on"] == "2026-12-01"

    await module.record_answer(pool, 7, STAFF, TODAY, "issued")
    assert (await read(pool, 7))["authority_reference"] == "ZZ-LATE"


@pytest.mark.asyncio
async def test_a_new_filing_reads_only_its_own_follow_ups(pool):
    await module.record_filing(pool, 7, STAFF, date(2026, 12, 8), None)
    await module.add_followup(pool, 7, STAFF, date(2026, 12, 8), "First filing call")
    await module.record_answer(pool, 7, STAFF, date(2026, 12, 9), "more_documents")
    await module.record_filing(pool, 8, STAFF, date(2026, 12, 9), None)
    await module.add_followup(pool, 8, STAFF, date(2026, 12, 9), "Another practice call")

    got = (await module.record_filing(pool, 7, STAFF, TODAY, None))["filing"]
    assert got["followups"] == []
    got = (await module.add_followup(pool, 7, STAFF, TODAY, "Second filing call"))["filing"]
    assert got["followups"] == [{"noted_on": "2026-12-10", "note": "Second filing call"}]


@pytest.mark.asyncio
async def test_a_practice_with_no_filing_reads_none(pool):
    assert await read(pool, 7) is None


@pytest.mark.parametrize(
    "start, end, days",
    [
        (date(2026, 12, 10), date(2026, 12, 10), 0),
        (date(2026, 12, 10), date(2026, 12, 9), 0),
        (date(2026, 12, 23), date(2026, 12, 28), 1),
        (date(2026, 12, 31), date(2027, 1, 6), 2),
        (date(2027, 12, 30), date(2028, 1, 3), None),
    ],
    ids=["same-day", "end-before", "christmas", "new-year", "year-not-decreed"],
)
def test_working_days_after(start, end, days):
    assert module.working_days_after(start, end) == days
