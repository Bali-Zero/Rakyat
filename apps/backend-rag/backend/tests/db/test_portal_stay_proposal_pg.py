"""The client proposes the entry day (V5c-2), on a real PostgreSQL.

Each test owns a disposable schema: the tables the route and the clock read, then migrations 459
and 461. The route is called as a function with the client and the pool it depends on, so the
statements under test are the very ones it sends. Invented names only.
"""

from __future__ import annotations

import asyncio
import os
from datetime import date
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

CLIENT = {
    "client_id": 31,
    "user_id": "zz-user-31",
    "email": "zz.client@example.test",
    "name": "Zz Client",
    "impersonating": False,
}
STAFF = {"email": "consultant@example.test", "role": "consultant"}
MIGRATIONS = Path(__file__).resolve().parents[2] / "db/migrations_v2"
SQL = """
CREATE TABLE practice_types (id int PRIMARY KEY, code text, name text, category text,
    is_active boolean);
CREATE TABLE practices (id int PRIMARY KEY, client_id int, family_member_id int, assigned_to text,
    client_visible boolean, status text, missing_documents text, expiry_date timestamptz,
    updated_at timestamptz, created_at timestamptz, practice_type_id int, payment_status text, created_by text);
CREATE TABLE service_cards (practice_type_id integer PRIMARY KEY, visa_type_code text, stage text,
    active boolean);
CREATE TABLE visa_types (code text PRIMARY KEY, verification_status text, superseded_by text,
    valid_from date, valid_until date, initial_stay_days integer, extendable boolean);
CREATE TABLE practice_delivery_completions (practice_id integer PRIMARY KEY);
CREATE TABLE client_family_members (id int PRIMARY KEY, client_id int, full_name text);
INSERT INTO client_family_members VALUES (5, 31, 'Zz Child');
INSERT INTO practice_types VALUES
    (1, 'zz_c1', 'Zz C1 Tourism', 'visa', true),
    (2, 'zz_c1_ext', 'Zz C1 Extension', 'visa', true);
INSERT INTO service_cards VALUES (1, 'C1', 'new', true), (2, 'C1', 'extension', true);
INSERT INTO visa_types VALUES ('C1', 'VERIFIED', NULL, NULL, NULL, 60, true);
INSERT INTO practices VALUES
    (1, 31, NULL, NULL, true, 'completed', NULL, NULL, '2026-12-01', '2026-11-20', 1),
    (3, 32, NULL, NULL, true, 'completed', NULL, NULL, '2026-12-03', '2026-11-20', 1),
    (4, 31, NULL, NULL, false, 'completed', NULL, NULL, '2026-12-04', '2026-11-20', 1),
    (5, 31, NULL, NULL, true, 'on_process', NULL, NULL, '2026-12-05', '2026-11-20', 1),
    (6, 31, NULL, NULL, true, 'completed', NULL, NULL, '2026-12-06', '2026-11-20', 1),
    (7, 31, 5, NULL, true, 'completed', NULL, NULL, '2026-12-07', '2026-11-20', 1),
    (8, 31, NULL, NULL, true, 'cancelled', NULL, NULL, '2026-12-08', '2026-11-20', 1);
INSERT INTO practice_delivery_completions VALUES (1), (3), (4), (5), (7), (8);
UPDATE practices SET assigned_to = 'consultant@example.test';
"""
DAY = date(2026, 12, 12)
LATER = date(2026, 12, 20)


@pytest_asyncio.fixture
async def pool(monkeypatch):
    dsn = os.environ.get("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    if not dsn or url.hostname not in {"localhost", "127.0.0.1", "::1"} or "test" not in url.path:
        pytest.skip("Requires a local test database, provided by the backend CI shard")
    schema = "stay_proposal_" + uuid4().hex
    admin = await asyncpg.connect(dsn)
    await admin.execute(f"CREATE SCHEMA {schema}")
    db = None
    try:
        db = await asyncpg.create_pool(
            dsn, min_size=3, max_size=3, server_settings={"search_path": schema}
        )
        async with db.acquire() as conn:
            await conn.execute(SQL)
            for name in ("459_practice_filings.sql", "461_practice_stay_dates.sql"):
                text = (MIGRATIONS / name).read_text(encoding="utf-8")
                await conn.execute(split_migration_sql(text)[0])
        monkeypatch.setattr(module, "documents_pending", AsyncMock(return_value=None))
        yield db
    finally:
        if db is not None:
            await db.close()
        await admin.execute(f"DROP SCHEMA {schema} CASCADE")
        await admin.close()


async def propose(pool, matter_id, day=DAY):
    body = module.EntryDayBody(entry_date=day)
    return await module.propose_entry_day(matter_id, body, client=CLIENT, pool=pool)


async def row_of(pool, practice_id):
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM practice_stay_dates WHERE practice_id = $1", practice_id
        )
    return None if row is None else dict(row)


async def refused(pool, matter_id, day=DAY):
    with pytest.raises(HTTPException) as caught:
        await propose(pool, matter_id, day)
    return caught.value


@pytest.mark.asyncio
async def test_a_first_proposal_writes_a_proposed_row_and_the_client_reads_it_unconfirmed(pool):
    answer = await propose(pool, 1)

    assert answer["stay"]["entry_date"] == "2026-12-12"
    assert answer["stay"]["entry_confirmed"] is False
    assert answer["stay"]["end_of_stay"] == "2027-02-09"
    row = await row_of(pool, 1)
    assert row["entry_source"] == "proposed"
    assert row["written_by"] == "client:31"
    assert row["entry_date"] == DAY
    assert row["confirmed_by"] is None
    assert row["confirmed_at"] is None
    detail = (await module.get_matter_detail(1, client=CLIENT, pool=pool))["matter"]
    assert detail["stay"] == answer["stay"]
    listed = {m["id"]: m for m in (await module.list_matters(client=CLIENT, pool=pool))["matters"]}
    assert listed[1]["stay"]["entry_confirmed"] is False


@pytest.mark.asyncio
async def test_a_second_proposal_replaces_the_first(pool):
    await propose(pool, 1)
    answer = await propose(pool, 1, LATER)

    assert answer["stay"]["entry_date"] == "2026-12-20"
    row = await row_of(pool, 1)
    assert row["entry_date"] == LATER
    assert row["entry_source"] == "proposed"
    assert row["confirmed_by"] is None
    async with pool.acquire() as conn:
        assert await conn.fetchval("SELECT count(*) FROM practice_stay_dates") == 1


@pytest.mark.asyncio
async def test_staff_confirm_turns_the_proposal_confirmed(pool):
    await propose(pool, 1)
    done = await practice_stay.confirm_entry(pool, 1, STAFF)

    assert done["stay"]["entry_source"] == "confirmed"
    row = await row_of(pool, 1)
    assert row["entry_source"] == "confirmed"
    assert row["confirmed_by"] == "consultant@example.test"
    detail = (await module.get_matter_detail(1, client=CLIENT, pool=pool))["matter"]
    assert detail["stay"]["entry_confirmed"] is True


@pytest.mark.asyncio
async def test_a_proposal_after_the_confirmation_is_a_409_and_the_row_is_unchanged(pool):
    await propose(pool, 1)
    await practice_stay.confirm_entry(pool, 1, STAFF)
    before = await row_of(pool, 1)

    caught = await refused(pool, 1, LATER)

    assert caught.status_code == 409
    assert caught.detail == "The entry day is already confirmed"
    assert await row_of(pool, 1) == before


@pytest.mark.asyncio
async def test_a_confirm_that_lands_after_the_read_still_refuses_the_proposal(pool):
    """The conditional update is the last word: a day confirmed between the read and the write."""
    await propose(pool, 1)
    real = practice_stay.CLOCK_SQL

    class Racing:
        def __init__(self, inner):
            self.inner = inner
            self.fired = False

        def transaction(self):
            return self.inner.transaction()

        async def fetchrow(self, sql, *args):
            row = await self.inner.fetchrow(sql, *args)
            if sql == real and not self.fired:
                self.fired = True
                await asyncio.wait_for(
                    pool.execute(
                        """UPDATE practice_stay_dates SET entry_source = 'confirmed',
                               confirmed_by = 'zz@example.test', confirmed_at = now()"""
                    ),
                    timeout=10,
                )
            return row

        def __getattr__(self, name):
            return getattr(self.inner, name)

    class RacingPool:
        def acquire(self):
            outer = pool.acquire()

            class Ctx:
                async def __aenter__(self_inner):
                    return Racing(await outer.__aenter__())

                async def __aexit__(self_inner, *exc):
                    return await outer.__aexit__(*exc)

            return Ctx()

    async def in_scope(conn):
        return await conn.fetchrow(module.MATTER_SQL, 1, CLIENT["client_id"])

    with pytest.raises(HTTPException) as caught:
        await practice_stay.propose_entry(RacingPool(), 1, "client:31", LATER, in_scope)

    assert caught.value.status_code == 409
    row = await row_of(pool, 1)
    assert row["entry_source"] == "confirmed"
    assert row["entry_date"] == DAY


@pytest.mark.asyncio
@pytest.mark.parametrize("matter_id", [5, 6])
async def test_a_practice_without_a_clock_is_a_409_and_writes_no_row(pool, matter_id):
    caught = await refused(pool, matter_id)

    assert caught.status_code == 409
    assert caught.detail == "The clock starts after Final delivery"
    assert await row_of(pool, matter_id) is None


@pytest.mark.asyncio
async def test_a_day_before_the_practice_is_a_422_and_writes_no_row(pool):
    caught = await refused(pool, 1, date(2026, 11, 19))

    assert caught.status_code == 422
    assert caught.detail == "The entry day cannot be earlier than the practice"
    assert await row_of(pool, 1) is None


@pytest.mark.asyncio
async def test_a_day_more_than_a_year_ahead_is_a_422_and_writes_no_row(pool):
    caught = await refused(pool, 1, date(2099, 1, 1))

    assert caught.status_code == 422
    assert await row_of(pool, 1) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("matter_id", [3, 4, 8, 99])
async def test_another_clients_hidden_or_cancelled_practice_is_a_404_and_writes_no_row(
    pool, matter_id
):
    caught = await refused(pool, matter_id)

    assert caught.status_code == 404
    assert caught.detail == "Matter not found"
    assert await row_of(pool, matter_id) is None


@pytest.mark.asyncio
async def test_a_family_members_practice_takes_the_proposal(pool):
    answer = await propose(pool, 7)

    assert answer["stay"]["entry_confirmed"] is False
    row = await row_of(pool, 7)
    assert row["written_by"] == "client:31"
    assert row["entry_source"] == "proposed"


@pytest.mark.asyncio
async def test_a_confirmed_day_is_refused_before_the_bounds_are_read(pool):
    await propose(pool, 1)
    await practice_stay.confirm_entry(pool, 1, STAFF)

    caught = await refused(pool, 1, date(2026, 11, 19))

    assert caught.status_code == 409
    assert caught.detail == "The entry day is already confirmed"


async def wait_until_blocked_by(pool, holder, task, seconds=10):
    """Poll, from a third connection (its own snapshot of pg_stat_activity each time), until a
    backend waits on a lock the holder's backend holds."""
    holder_pid = await holder.fetchval("SELECT pg_backend_pid()")
    for _ in range(int(seconds / 0.05)):
        if task.done():
            pytest.fail(f"the contender ended early: {task.exception()!r}")
        blocked = await pool.fetchval(
            """SELECT count(*) FROM pg_stat_activity
               WHERE datname = current_database() AND $1 = ANY(pg_blocking_pids(pid))""",
            holder_pid,
        )
        if blocked:
            return
        await asyncio.sleep(0.05)
    pytest.fail("the proposal never waited on the practice lock")


@pytest.mark.asyncio
async def test_a_practice_hidden_while_the_proposal_waits_for_the_lock_is_a_404_and_writes_no_row(
    pool,
):
    """The right to write is checked under the practice lock, not before it."""
    holder = await pool.acquire()
    tx = holder.transaction()
    await tx.start()
    task = None
    try:
        await holder.fetchrow("SELECT id FROM practices WHERE id = 1 FOR UPDATE")
        task = asyncio.ensure_future(propose(pool, 1))
        await wait_until_blocked_by(pool, holder, task)
        assert not task.done()
        await holder.execute("UPDATE practices SET client_visible = false WHERE id = 1")
        await tx.commit()
        with pytest.raises(HTTPException) as caught:
            await asyncio.wait_for(task, timeout=10)
    finally:
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        await pool.release(holder)

    assert caught.value.status_code == 404
    assert caught.value.detail == "Matter not found"
    assert await row_of(pool, 1) is None


class Held:
    """A pool double that hands out one connection, already inside the test's transaction."""

    def __init__(self, conn):
        self.conn = conn

    def acquire(self):
        conn = self.conn

        class Ctx:
            async def __aenter__(self_inner):
                return conn

            async def __aexit__(self_inner, *exc):
                return False

        return Ctx()


async def in_client_scope(conn):
    return await conn.fetchrow(module.MATTER_SQL, 1, CLIENT["client_id"])


@pytest.mark.asyncio
async def test_the_practice_lock_is_held_while_the_scope_is_checked_and_the_row_written(pool):
    seen = []

    async def in_scope(conn):
        async with pool.acquire() as other:
            await other.execute("SET lock_timeout = '1s'")
            try:
                await other.execute("UPDATE practices SET client_visible = false WHERE id = 1")
            except asyncpg.exceptions.LockNotAvailableError:
                seen.append("locked")
            finally:
                await other.execute("RESET lock_timeout")
        return await in_client_scope(conn)

    answer = await practice_stay.propose_entry(pool, 1, "client:31", DAY, in_scope)

    assert seen == ["locked"]
    assert answer["stay"]["entry_date"] == "2026-12-12"
    async with pool.acquire() as conn:
        assert await conn.fetchval("SELECT client_visible FROM practices WHERE id = 1") is True


@pytest.mark.asyncio
async def test_a_proposal_waits_for_a_staff_confirmation_and_then_is_refused(pool):
    """The real staff lock (writable_practice) and the proposal serialise on the practice row."""
    await propose(pool, 1)
    holder = await pool.acquire()
    tx = holder.transaction()
    await tx.start()
    task = None
    try:
        await practice_stay.confirm_entry(Held(holder), 1, STAFF)
        task = asyncio.ensure_future(propose(pool, 1, LATER))
        await wait_until_blocked_by(pool, holder, task)
        await tx.commit()
        with pytest.raises(HTTPException) as caught:
            await asyncio.wait_for(task, timeout=10)
    finally:
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        await pool.release(holder)

    assert caught.value.status_code == 409
    row = await row_of(pool, 1)
    assert row["entry_source"] == "confirmed"
    assert row["entry_date"] == DAY
    assert row["confirmed_by"] == "consultant@example.test"


@pytest.mark.asyncio
async def test_a_staff_confirmation_waits_for_a_proposal_and_confirms_it(pool):
    holder = await pool.acquire()
    tx = holder.transaction()
    await tx.start()
    task = None
    try:
        await practice_stay.propose_entry(Held(holder), 1, "client:31", DAY, in_client_scope)
        task = asyncio.ensure_future(practice_stay.confirm_entry(pool, 1, STAFF))
        await wait_until_blocked_by(pool, holder, task)
        await tx.commit()
        done = await asyncio.wait_for(task, timeout=10)
    finally:
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        await pool.release(holder)

    assert done["stay"]["entry_source"] == "confirmed"
    row = await row_of(pool, 1)
    assert row["entry_source"] == "confirmed"
    assert row["entry_date"] == DAY
    assert row["written_by"] == "client:31"
    assert row["confirmed_by"] == "consultant@example.test"
