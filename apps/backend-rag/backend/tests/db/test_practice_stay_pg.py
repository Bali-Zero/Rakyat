"""The clock after delivery (V5) on a real PostgreSQL: when a practice has one, the end of stay and
the extension day, the entry day written and confirmed, and the extension opened or not needed.

A scratch schema first on the search path, inside the rolled-back test transaction, holds the
tables the creation core touches (those of ``test_create_practice_on_pg``), the few columns of the
cards, visas and Final delivery the clock reads, and migration 461. The service runs on a pool
double that hands out the test's connection. Bali's today is fixed. Invented names and
``example.test`` addresses only.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest
from fastapi import HTTPException

from backend.app.core.config import settings
from backend.app.routers import crm_practices
from backend.db.migration_base import split_migration_sql
from backend.services.crm import practice_stay as module
from backend.tests.db.test_create_practice_on_pg import DDL, PoolDouble

SCHEMA = "zz_practice_stay"
STAFF = {"email": "consultant@example.test", "role": "consultant"}
LEAD = {"email": "lead@example.test", "role": "admin"}
VIEWER = {"email": "viewer@example.test", "role": "consultant"}
KEEPER = "keeper@example.test"
TODAY = date(2026, 12, 10)
MIGRATION = Path(__file__).resolve().parents[2] / "db/migrations_v2/461_practice_stay_dates.sql"
CLOCK_DDL = """
CREATE TABLE service_cards (practice_type_id integer PRIMARY KEY, visa_type_code text, stage text,
    active boolean);
CREATE TABLE visa_types (code text PRIMARY KEY, verification_status text, superseded_by text,
    valid_from date, valid_until date, initial_stay_days integer, extendable boolean);
CREATE TABLE practice_delivery_completions (practice_id integer PRIMARY KEY);
CREATE TABLE team_members (email text, role text, department text, active boolean);
INSERT INTO team_members VALUES ('lead@example.test', 'admin', NULL, true),
    ('viewer@example.test', 'consultant', NULL, true);
INSERT INTO practice_types (id, code, name, category, is_active) VALUES
    (1, 'zz_c1', 'Zz C1 Tourism', 'visa', true),
    (2, 'zz_c1_ext', 'Zz C1 Extension', 'visa', true),
    (3, 'zz_d12', 'Zz D12', 'visa', true),
    (4, 'zz_kitas', 'Zz KITAS', 'visa', true),
    (5, 'zz_kitas_ext', 'Zz KITAS Extension', 'visa', true),
    (6, 'zz_spouse', 'Zz Spouse', 'visa', true),
    (7, 'zz_c18', 'Zz C18', 'visa', true),
    (8, 'zz_b1', 'Zz B1', 'visa', true),
    (9, 'zz_b1_ext_a', 'Zz B1 Extension A', 'visa', true),
    (10, 'zz_b1_ext_b', 'Zz B1 Extension B', 'visa', true),
    (11, 'zz_draft', 'Zz Draft', 'visa', true),
    (12, 'zz_old', 'Zz Old', 'visa', true),
    (13, 'zz_c1_off', 'Zz C1 card off', 'visa', true),
    (14, 'zz_ended', 'Zz Ended', 'visa', true),
    (15, 'zz_c2', 'Zz C2', 'visa', true),
    (16, 'zz_c2_ext', 'Zz C2 Extension retired', 'visa', false),
    (17, 'zz_d12_ext', 'Zz D12 Extension card off', 'visa', true),
    (18, 'zz_future', 'Zz Future', 'visa', true);
SELECT setval(pg_get_serial_sequence('practice_types', 'id'), 100);
INSERT INTO service_cards VALUES
    (1, 'C1', 'new', true), (2, 'C1', 'extension', true), (3, 'D12', 'new', true),
    (4, 'E23', 'new', true), (5, 'E23', 'extension', true), (6, NULL, 'new', true),
    (7, 'C18', 'new', true), (8, 'B1', 'new', true), (9, 'B1', 'extension', true),
    (10, 'B1', 'extension', true), (11, 'ZZD', 'new', true), (12, 'ZZO', 'new', true),
    (13, 'C1', 'new', false), (14, 'ZZE', 'new', true), (15, 'C2', 'new', true),
    (16, 'C2', 'extension', true), (17, 'D12', 'extension', false),
    (18, 'ZZF', 'new', true);
INSERT INTO visa_types VALUES
    ('C1', 'VERIFIED', NULL, NULL, NULL, 60, true),
    ('D12', 'VERIFIED', NULL, NULL, NULL, 180, true),
    ('E23', 'VERIFIED', NULL, NULL, NULL, NULL, true),
    ('C18', 'VERIFIED', NULL, NULL, NULL, 90, false),
    ('B1', 'VERIFIED', NULL, NULL, NULL, 30, true),
    ('ZZD', 'DRAFT', NULL, NULL, NULL, 60, true),
    ('ZZO', 'VERIFIED', 'C1', NULL, NULL, 60, true),
    ('ZZE', 'VERIFIED', NULL, NULL, '2020-01-01', 60, true),
    ('C2', 'VERIFIED', NULL, NULL, NULL, 60, true),
    ('ZZF', 'VERIFIED', NULL, '2099-01-01', NULL, 60, true);
INSERT INTO clients (id, full_name, assigned_to) VALUES (1, 'Zz Client', NULL),
    (2, 'Zz Other Client', NULL), (3, 'Zz Kept Client', 'keeper@example.test');
INSERT INTO client_family_members (id, client_id, full_name) VALUES (5, 1, 'Zz Child');
"""
# id, client, family member, assignee, status, type, delivered
PRACTICES = [
    (101, 1, None, STAFF["email"], "completed", 1, True),
    (102, 1, None, STAFF["email"], "completed", 1, False),
    (103, 1, None, STAFF["email"], "on_process", 1, True),
    (104, 1, None, STAFF["email"], "completed", 2, True),
    (105, 1, None, STAFF["email"], "completed", 3, True),
    (106, 1, None, STAFF["email"], "completed", 4, True),
    (107, 1, None, STAFF["email"], "completed", 6, True),
    (108, 1, None, STAFF["email"], "completed", 7, True),
    (109, 1, None, STAFF["email"], "completed", 8, True),
    (110, 1, None, STAFF["email"], "completed", 11, True),
    (111, 1, None, STAFF["email"], "completed", 12, True),
    (112, 1, None, STAFF["email"], "completed", 13, True),
    (113, 1, None, STAFF["email"], "completed", 14, True),
    (114, 1, 5, STAFF["email"], "completed", 1, True),
    (115, 1, None, "peer@example.test", "completed", 1, True),
    (116, None, None, STAFF["email"], "completed", 1, True),
    (117, 1, None, STAFF["email"], "completed", 15, True),
    (118, 1, None, STAFF["email"], "completed", 1, True),
    (119, 1, None, None, "completed", 1, True),
    (120, 3, None, None, "completed", 1, True),
    (121, 1, None, STAFF["email"], "completed", 1, True),
    (122, 1, None, STAFF["email"], "completed", 18, True),
]
C1_EXTENSION = {"code": "zz_c1_ext", "name": "Zz C1 Extension"}


@pytest.fixture
async def pool(db_tx, monkeypatch):
    await db_tx.execute(f"CREATE SCHEMA {SCHEMA}")
    await db_tx.execute(f"SET LOCAL search_path TO {SCHEMA}, public")
    await db_tx.execute(DDL)
    await db_tx.execute(CLOCK_DDL)
    await db_tx.execute(split_migration_sql(MIGRATION.read_text(encoding="utf-8"))[0])
    for pid, client, member, assignee, status, type_id, delivered in PRACTICES:
        await db_tx.execute(
            "INSERT INTO practices (id, client_id, family_member_id, assigned_to, status,"
            " practice_type_id, created_at) VALUES ($1, $2, $3, $4, $5, $6, '2026-11-20 02:00+00')",
            pid,
            client,
            member,
            assignee,
            status,
            type_id,
        )
        if delivered:
            await db_tx.execute("INSERT INTO practice_delivery_completions VALUES ($1)", pid)
    monkeypatch.setattr(module, "business_today", lambda: TODAY)
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "")

    async def no_cache(*_args: object, **_kwargs: object) -> int:
        return 0

    monkeypatch.setattr(crm_practices, "invalidate_cache", no_cache)
    return PoolDouble(db_tx)


async def clock(pool, practice_id):
    async with pool.acquire() as conn:
        return await module.stay_of(conn, practice_id)


async def refused(call, status, text):
    with pytest.raises(HTTPException) as caught:
        await call
    assert caught.value.status_code == status
    assert text in caught.value.detail


async def propose(pool, practice_id, day):
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO practice_stay_dates (practice_id, entry_date, entry_source, written_by)"
            " VALUES ($1, $2, 'proposed', 'client')",
            practice_id,
            day,
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "practice_id",
    [102, 103, 104, 112],
    ids=["no-final-delivery", "not-completed", "extension-card", "card-off"],
)
async def test_no_clock_and_no_write_before_final_delivery_or_off_a_new_card(pool, practice_id):
    assert await clock(pool, practice_id) is None
    await refused(module.record_entry(pool, practice_id, STAFF, TODAY), 409, "after Final delivery")


@pytest.mark.asyncio
async def test_a_delivered_practice_has_a_clock_with_no_entry_day_yet(pool):
    assert await clock(pool, 101) == {
        "entry_date": None,
        "entry_source": None,
        "stay_days": 60,
        "end_of_stay": None,
        "extension": {"from": None, "service": C1_EXTENSION, "answer": None, "practice_id": None},
    }


@pytest.mark.asyncio
async def test_the_entry_day_gives_the_end_of_stay_and_the_day_kita_proposes_the_extension(pool):
    got = await module.record_entry(pool, 101, STAFF, date(2026, 12, 12))

    assert got == {
        "stay": {
            "entry_date": "2026-12-12",
            "entry_source": "confirmed",
            "stay_days": 60,
            "end_of_stay": "2027-02-09",
            "extension": {
                "from": "2027-01-26",
                "service": C1_EXTENSION,
                "answer": None,
                "practice_id": None,
            },
        }
    }
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT written_by, confirmed_by, confirmed_at IS NOT NULL AS at"
            " FROM practice_stay_dates WHERE practice_id = 101"
        )
    assert tuple(row) == (STAFF["email"], STAFF["email"], True)


@pytest.mark.asyncio
async def test_a_new_entry_day_replaces_the_one_before(pool):
    await propose(pool, 101, date(2026, 12, 20))
    got = (await module.record_entry(pool, 101, STAFF, date(2027, 1, 3)))["stay"]

    assert (got["entry_date"], got["entry_source"], got["end_of_stay"]) == (
        "2027-01-03",
        "confirmed",
        "2027-03-03",
    )
    async with pool.acquire() as conn:
        assert await conn.fetchval("SELECT count(*) FROM practice_stay_dates") == 1


@pytest.mark.asyncio
async def test_a_proposed_entry_day_is_confirmed_once(pool):
    await refused(module.confirm_entry(pool, 101, STAFF), 409, "No entry day is proposed")
    await propose(pool, 101, date(2026, 12, 20))
    assert (await clock(pool, 101))["entry_source"] == "proposed"

    got = (await module.confirm_entry(pool, 101, STAFF))["stay"]

    assert (got["entry_date"], got["entry_source"]) == ("2026-12-20", "confirmed")
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT written_by, confirmed_by FROM practice_stay_dates WHERE practice_id = 101"
        )
    assert tuple(row) == ("client", STAFF["email"])
    await refused(module.confirm_entry(pool, 101, STAFF), 409, "already confirmed")


@pytest.mark.asyncio
async def test_the_entry_day_is_not_before_the_practice_nor_more_than_a_year_ahead(pool):
    await refused(
        module.record_entry(pool, 101, STAFF, date(2026, 11, 19)), 422, "earlier than the practice"
    )
    await refused(
        module.record_entry(pool, 101, STAFF, date(2027, 12, 11)), 422, "more than a year ahead"
    )
    await module.record_entry(pool, 101, STAFF, date(2026, 11, 20))
    await module.record_entry(pool, 101, STAFF, date(2027, 12, 10))
    await propose(pool, 118, date(2026, 11, 1))
    await refused(module.confirm_entry(pool, 118, STAFF), 422, "earlier than the practice")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("practice_id", "stay_days", "end"),
    [
        (105, 180, "2027-06-09"),
        (106, None, None),
        (107, None, None),
        (108, 90, "2027-03-11"),
        (109, 30, "2027-01-10"),
        (110, None, None),
        (111, None, None),
        (113, None, None),
        (117, 60, "2027-02-09"),
        (122, None, None),
    ],
    ids=[
        "d12-extendable-but-its-extension-card-off",
        "permit-in-years",
        "card-without-a-visa-code",
        "not-extendable",
        "two-extension-cards",
        "visa-row-not-verified",
        "visa-row-superseded",
        "visa-row-ended",
        "extension-type-retired",
        "visa-row-not-yet-in-force",
    ],
)
async def test_what_each_card_gives_and_when_no_extension_is_offered(
    pool, practice_id, stay_days, end
):
    got = (await module.record_entry(pool, practice_id, STAFF, date(2026, 12, 12)))["stay"]

    assert (got["stay_days"], got["end_of_stay"], got["extension"]) == (stay_days, end, None)
    await refused(
        module.answer_extension(pool, practice_id, STAFF, "open"), 409, "offers no extension"
    )


@pytest.mark.asyncio
async def test_opening_the_extension_creates_one_practice_in_inquiry_for_the_same_person(pool):
    await refused(module.answer_extension(pool, 114, STAFF, "open"), 409, "entry day first")
    await module.record_entry(pool, 114, STAFF, date(2026, 12, 12))

    got = await module.answer_extension(pool, 114, STAFF, "open")

    new_id = got["created"]
    assert new_id is not None
    assert got["stay"]["extension"] == {
        "from": "2027-01-26",
        "service": C1_EXTENSION,
        "answer": "opened",
        "practice_id": new_id,
    }
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT p.client_id, p.family_member_id, p.assigned_to, p.status, t.code, p.created_by"
            " FROM practices p JOIN practice_types t ON t.id = p.practice_type_id WHERE p.id = $1",
            new_id,
        )
        assert tuple(row) == (1, 5, STAFF["email"], "inquiry", "zz_c1_ext", STAFF["email"])
        count = await conn.fetchval("SELECT count(*) FROM practices")
        stamp = await conn.fetchrow(
            "SELECT extension_by, extension_at IS NOT NULL AS at FROM practice_stay_dates"
            " WHERE practice_id = 114"
        )
    assert tuple(stamp) == (STAFF["email"], True)

    again = await module.answer_extension(pool, 114, STAFF, "open")

    assert again["created"] is None
    assert again["stay"]["extension"]["practice_id"] == new_id
    async with pool.acquire() as conn:
        assert await conn.fetchval("SELECT count(*) FROM practices") == count
    await refused(module.answer_extension(pool, 114, STAFF, "not_needed"), 409, "already answered")
    assert (await clock(pool, new_id)) is None


@pytest.mark.asyncio
async def test_not_needed_is_recorded_and_opening_is_then_refused(pool):
    await module.record_entry(pool, 101, STAFF, date(2026, 12, 12))

    got = await module.answer_extension(pool, 101, STAFF, "not_needed")

    assert got["created"] is None
    assert got["stay"]["extension"]["answer"] == "not_needed"
    assert got["stay"]["extension"]["practice_id"] is None
    again = await module.answer_extension(pool, 101, STAFF, "not_needed")
    assert again["stay"]["extension"]["answer"] == "not_needed"
    await refused(module.answer_extension(pool, 101, STAFF, "open"), 409, "already answered")


@pytest.mark.asyncio
async def test_a_caller_who_may_not_manage_the_delivery_gets_not_found(pool):
    await refused(module.record_entry(pool, 115, STAFF, TODAY), 404, "not found")
    await refused(module.confirm_entry(pool, 115, STAFF), 404, "not found")
    await refused(module.answer_extension(pool, 115, STAFF, "open"), 404, "not found")


@pytest.mark.asyncio
async def test_a_practice_without_a_client_opens_nothing_and_records_nothing(pool):
    await module.record_entry(pool, 116, STAFF, date(2026, 12, 12))
    await refused(module.answer_extension(pool, 116, STAFF, "open"), 409, "no client")

    assert (await clock(pool, 116))["extension"]["answer"] is None


@pytest.mark.asyncio
async def test_a_refused_creation_leaves_the_answer_unrecorded(pool, monkeypatch):
    await module.record_entry(pool, 101, STAFF, date(2026, 12, 12))

    async def refuse(*_args, **_kwargs):
        raise HTTPException(404, "Practice type not found or retired")

    monkeypatch.setattr(crm_practices, "create_practice_on", refuse)
    await refused(module.answer_extension(pool, 101, STAFF, "open"), 404, "retired")

    assert (await clock(pool, 101))["extension"]["answer"] is None
    async with pool.acquire() as conn:
        assert await conn.fetchval("SELECT count(*) FROM practices") == len(PRACTICES)


@pytest.mark.asyncio
async def test_an_admin_opens_the_extension_of_a_colleagues_practice_for_its_assignee(
    pool, monkeypatch
):
    monkeypatch.setenv("PROCESS_VIEW_GRANTS_JSON", json.dumps({LEAD["email"]: "all"}))
    await module.record_entry(pool, 115, LEAD, date(2026, 12, 12))

    new_id = (await module.answer_extension(pool, 115, LEAD, "open"))["created"]

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT assigned_to, created_by FROM practices WHERE id = $1", new_id
        )
    assert tuple(row) == ("peer@example.test", LEAD["email"])


@pytest.mark.asyncio
async def test_the_first_day_is_the_bali_day_the_practice_was_created(pool):
    async with pool.acquire() as conn:
        await conn.execute("UPDATE practices SET created_at = '2026-11-19 17:00+00' WHERE id = 121")
    await refused(
        module.record_entry(pool, 121, STAFF, date(2026, 11, 19)), 422, "earlier than the practice"
    )
    got = (await module.record_entry(pool, 121, STAFF, date(2026, 11, 20)))["stay"]
    assert got["entry_date"] == "2026-11-20"


@pytest.mark.asyncio
async def test_a_colleague_who_sees_the_practice_but_may_not_manage_it_writes_nothing(
    pool, monkeypatch
):
    monkeypatch.setenv("PROCESS_VIEW_GRANTS_JSON", json.dumps({VIEWER["email"]: "all"}))
    async with pool.acquire() as conn:
        seen = await module.writable_practice(conn, 115, VIEWER, read_only=True)
    assert (seen["id"], seen["assigned_to"]) == (115, "peer@example.test")

    await refused(module.record_entry(pool, 115, VIEWER, TODAY), 404, "not found")
    await refused(module.answer_extension(pool, 115, VIEWER, "not_needed"), 404, "not found")

    async with pool.acquire() as conn:
        assert await conn.fetchval("SELECT count(*) FROM practice_stay_dates") == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("practice_id", "assignee"),
    [(120, KEEPER), (119, LEAD["email"])],
    ids=["the-clients-consultant", "else-the-one-who-opens-it"],
)
async def test_the_extension_of_an_unassigned_practice_is_assigned_as_any_new_practice(
    pool, monkeypatch, practice_id, assignee
):
    monkeypatch.setenv("PROCESS_VIEW_GRANTS_JSON", json.dumps({LEAD["email"]: "all"}))
    await module.record_entry(pool, practice_id, LEAD, date(2026, 12, 12))

    new_id = (await module.answer_extension(pool, practice_id, LEAD, "open"))["created"]

    async with pool.acquire() as conn:
        got = await conn.fetchval("SELECT assigned_to FROM practices WHERE id = $1", new_id)
    assert got == assignee


@pytest.mark.asyncio
async def test_a_failure_after_the_creation_leaves_no_practice_and_no_answer(pool, monkeypatch):
    await module.record_entry(pool, 101, STAFF, date(2026, 12, 12))

    async def broken(*_args, **_kwargs):
        raise RuntimeError("read failed after the writes")

    monkeypatch.setattr(module, "stay_of", broken)
    with pytest.raises(RuntimeError):
        await module.answer_extension(pool, 101, STAFF, "open")
    monkeypatch.undo()

    async with pool.acquire() as conn:
        assert await conn.fetchval("SELECT count(*) FROM practices") == len(PRACTICES)
        assert (
            await conn.fetchval("SELECT extension FROM practice_stay_dates WHERE practice_id = 101")
            is None
        )


@pytest.mark.asyncio
async def test_an_opened_extension_whose_practice_was_deleted_stays_answered(pool):
    await module.record_entry(pool, 101, STAFF, date(2026, 12, 12))
    new_id = (await module.answer_extension(pool, 101, STAFF, "open"))["created"]
    async with pool.acquire() as conn:
        await conn.execute("DELETE FROM practices WHERE id = $1", new_id)

    again = await module.answer_extension(pool, 101, STAFF, "open")

    assert again["created"] is None
    assert (again["stay"]["extension"]["answer"], again["stay"]["extension"]["practice_id"]) == (
        "opened",
        None,
    )
    async with pool.acquire() as conn:
        assert await conn.fetchval("SELECT count(*) FROM practices") == len(PRACTICES)
