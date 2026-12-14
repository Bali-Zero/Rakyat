"""Two duty writes at once (B3-4), against a real Postgres.

These cases need committed rows and real connections: a scratch schema of its own (the duty reads world) is built,
committed and dropped when the case ends (run this file once at a time, the schema name is fixed). A write is held
inside its transaction, after the company lock, until the server shows the other one waiting for that lock (read
from a connection of its own), so no scheduling decides the outcome. Invented names only.
"""

from __future__ import annotations

import asyncio
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import asyncpg
import pytest

from backend.services.crm.duty_writes import DutyRefused, decide_duty, open_duty
from backend.services.crm.practice_periods import claim_period
from backend.tests.db.required_slots_ddl import PAPERS_DDL, SLOTS_DDL
from backend.tests.db.test_duty_reads_pg import DDL, FORWARDS, MONTHLY, A, co, prac
from backend.tests.db.test_duty_writes_pg import Creator
from backend.tests.db.test_situation_write_pg import _url

M473 = (
    (
        Path(__file__).resolve().parents[2]
        / "db"
        / "migrations_v2"
        / "473_company_document_reuse.sql"
    )
    .read_text(encoding="utf-8")
    .split("-- === ROLLBACK ===")[0]
)

SCHEMA = "zz_duty_writes_conc"
WAIT = 15
ACTOR = "actor@example.test"


@asynccontextmanager
async def committed_world():
    setup = await asyncpg.connect(_url())
    watch = await asyncpg.connect(_url())
    pool = None
    try:
        await setup.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
        await setup.execute(f"CREATE SCHEMA {SCHEMA}")
        await setup.execute(f"SET search_path TO {SCHEMA}, public")
        await setup.execute(DDL)
        for forward in (SLOTS_DDL, PAPERS_DDL, *FORWARDS, M473):
            await setup.execute(forward)
        pool = await asyncpg.create_pool(
            _url(), min_size=1, max_size=5, server_settings={"search_path": f"{SCHEMA},public"}
        )
        yield setup, watch, pool
    finally:
        if pool is not None:
            await pool.close()
        await setup.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
        await watch.close()
        await setup.close()


class HeldCreator(Creator):
    """Creates like Creator, but only after ``release`` is set; ``reached`` says it got there."""

    def __init__(self) -> None:
        super().__init__()
        self.reached, self.release = asyncio.Event(), asyncio.Event()

    async def __call__(self, conn, client_id, code, assigned_to):
        self.reached.set()
        await asyncio.wait_for(self.release.wait(), WAIT)
        return await super().__call__(conn, client_id, code, assigned_to)


def args(company: int, creator, **over):
    base = {
        "owners": None,
        "grant": "all",
        "actor": ACTOR,
        "client_id": 1,
        "company_id": company,
        "duty_key": "monthly_tax",
        "period_key": "2026-11",
        "practice_type_id": 1,
        "assigned_to": None,
        "request_id": uuid.uuid4(),
        "create": creator,
    }
    base.update(over)
    return base


def run_open(pool, **kwargs):
    async def go():
        async with pool.acquire() as conn:
            async with conn.transaction():
                return await open_duty(conn, **kwargs)

    return asyncio.create_task(go())


async def waits_for_the_company_lock(watch, tasks) -> None:
    for _ in range(300):
        if any(t.done() for t in tasks):
            raise AssertionError("a write ended without waiting for the company lock")
        await watch.execute("SELECT pg_stat_clear_snapshot()")
        waiting = await watch.fetchval(
            "SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock' "
            "AND datname = current_database() AND pid <> pg_backend_pid() AND query ILIKE '%FOR NO KEY UPDATE%'"
        )
        if waiting >= 1:
            return
        await asyncio.sleep(0.05)
    raise AssertionError("the second write never waited on the company lock")


async def type_id(conn) -> int:
    return await conn.fetchval("SELECT id FROM practice_types WHERE code = $1", MONTHLY)


@pytest.mark.asyncio
async def test_two_openings_of_one_key_make_one_practice_and_the_second_is_refused_with_the_first_as_holder() -> (
    None
):
    async with committed_world() as (setup, watch, pool):
        company = await co(setup)
        tid = await type_id(setup)
        first_creator, second_creator = HeldCreator(), Creator()
        first = run_open(pool, **args(company, first_creator, practice_type_id=tid))
        await asyncio.wait_for(first_creator.reached.wait(), WAIT)
        second = run_open(pool, **args(company, second_creator, practice_type_id=tid))
        await waits_for_the_company_lock(watch, [first, second])
        first_creator.release.set()
        done = await asyncio.wait_for(asyncio.gather(first, second, return_exceptions=True), WAIT)
        answer, created = done[0]
        assert created is True
        assert isinstance(done[1], DutyRefused) and done[1].code == "period_already_claimed"
        assert done[1].holder == {"practice_id": answer["practice_id"]}
        assert second_creator.calls == [] and len(first_creator.calls) == 1
        assert await setup.fetchval("SELECT count(*) FROM practices") == 1
        assert await setup.fetchval("SELECT count(*) FROM practice_periods") == 1
        assert await setup.fetchval("SELECT count(*) FROM duty_open_requests") == 1


@pytest.mark.asyncio
async def test_one_request_id_sent_twice_at_once_makes_one_practice_and_the_second_answer_is_the_first() -> (
    None
):
    async with committed_world() as (setup, watch, pool):
        company = await co(setup)
        tid = await type_id(setup)
        request = uuid.uuid4()
        first_creator, second_creator = HeldCreator(), Creator()
        first = run_open(
            pool, **args(company, first_creator, practice_type_id=tid, request_id=request)
        )
        await asyncio.wait_for(first_creator.reached.wait(), WAIT)
        second = run_open(
            pool, **args(company, second_creator, practice_type_id=tid, request_id=request)
        )
        await waits_for_the_company_lock(watch, [first, second])
        first_creator.release.set()
        (one, created_one), (two, created_two) = await asyncio.wait_for(
            asyncio.gather(first, second), WAIT
        )
        assert (created_one, created_two) == (True, False)
        assert two == {**one, "already": True} and second_creator.calls == []
        assert await setup.fetchval("SELECT count(*) FROM practices") == 1


@pytest.mark.asyncio
async def test_an_opening_that_loses_to_a_claim_on_an_existing_practice_is_rolled_back_whole() -> (
    None
):
    async with committed_world() as (setup, _watch, pool):
        company = await co(setup)
        tid = await type_id(setup)
        existing = await prac(setup, subject=company, assigned=A)
        creator = HeldCreator()
        opening = run_open(pool, **args(company, creator, practice_type_id=tid))
        await asyncio.wait_for(creator.reached.wait(), WAIT)
        # a B3-2 claim of the same key takes no company lock: it commits while the opening is held
        async with pool.acquire() as conn:
            async with conn.transaction():
                await claim_period(conn, existing, "monthly_tax", "2026-11", ACTOR)
        creator.release.set()
        (outcome,) = await asyncio.wait_for(asyncio.gather(opening, return_exceptions=True), WAIT)
        assert isinstance(outcome, DutyRefused) and outcome.code == "period_already_claimed"
        assert await setup.fetchval("SELECT count(*) FROM practices") == 1  # only the existing one
        assert await setup.fetchval("SELECT count(*) FROM duty_open_requests") == 0
        rows = await setup.fetch(
            "SELECT practice_id FROM practice_periods WHERE released_at IS NULL"
        )
        assert [r["practice_id"] for r in rows] == [existing]


@pytest.mark.asyncio
async def test_two_decisions_with_one_request_id_at_once_make_one_row_and_both_answers_carry_its_id() -> (
    None
):
    async with committed_world() as (setup, _watch, pool):
        company = await co(setup)
        request = uuid.uuid4()

        async def go():
            async with pool.acquire() as conn:
                async with conn.transaction():
                    return await decide_duty(
                        conn,
                        owners=None,
                        grant="all",
                        actor=ACTOR,
                        company_id=company,
                        duty_key="monthly_tax",
                        period_key="2026-12",
                        decision="not_needed",
                        reason="no activity",
                        request_id=request,
                    )

        (one, created_one), (two, created_two) = await asyncio.wait_for(
            asyncio.gather(go(), go()), WAIT
        )
        assert sorted([created_one, created_two]) == [False, True]
        assert one["id"] == two["id"]
        assert await setup.fetchval("SELECT count(*) FROM company_duty_decisions") == 1
