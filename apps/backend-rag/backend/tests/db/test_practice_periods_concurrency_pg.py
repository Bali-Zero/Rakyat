"""Two claims of one period at once (B3-2), against a real Postgres.

These cases need committed rows and real connections: a scratch schema of its own is built, committed and
dropped when the case ends (run this file once at a time, the schema name is fixed). The case of a key held by
a cancelled practice holds the old claim's row from another connection until the server shows both claimers
waiting on it (``pg_stat_activity``, read from a connection of its own), so no scheduling decides the outcome.
Invented names only.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

import asyncpg
import pytest

from backend.services.crm.practice_periods import PeriodRefused, claim_period
from backend.tests.db.test_practice_periods_pg import MONTHLY, build, co, p
from backend.tests.db.test_situation_write_pg import _url

SCHEMA = "zz_periods_conc"
WAIT = 15
ME = "me@example.test"


@asynccontextmanager
async def committed_world():
    """Yields ``(setup, watch, pool)``: a connection that writes, one that only looks at the server and a pool
    whose connections have the scratch schema first."""
    setup = await asyncpg.connect(_url())
    watch = await asyncpg.connect(_url())
    pool = None
    try:
        await setup.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
        await setup.execute(f"CREATE SCHEMA {SCHEMA}")
        await setup.execute(f"SET search_path TO {SCHEMA}, public")
        await build(setup)
        pool = await asyncpg.create_pool(
            _url(), min_size=1, max_size=4, server_settings={"search_path": f"{SCHEMA},public"}
        )
        yield setup, watch, pool
    finally:
        if pool is not None:
            await pool.close()
        await setup.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
        await watch.close()
        await setup.close()


def click(pool, practice: int, key: str = "2026-11"):
    async def go():
        async with pool.acquire() as conn:
            async with conn.transaction():
                return await claim_period(conn, practice, "monthly_tax", key, ME)

    return asyncio.create_task(go())


async def settled(*tasks):
    return await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), WAIT)


async def two_wait_for_the_claim_row(watch, tasks) -> None:
    for _ in range(300):
        if any(t.done() for t in tasks):
            raise AssertionError("a claim ended without waiting for the row it must wait for")
        await watch.execute("SELECT pg_stat_clear_snapshot()")
        waiting = await watch.fetchval(
            "SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock' "
            "AND datname = current_database() AND pid <> pg_backend_pid() AND query ILIKE '%FOR UPDATE OF pp%'"
        )
        if waiting >= 2:
            return
        await asyncio.sleep(0.05)
    raise AssertionError("the two claims never both waited on the row")


@pytest.mark.asyncio
async def test_two_practices_claiming_one_key_at_once_leave_one_live_claim_and_one_refusal() -> (
    None
):
    async with committed_world() as (setup, _watch, pool):
        company = await co(setup)
        first, second = await p(setup, subject=company), await p(setup, subject=company)
        outcomes = await settled(click(pool, first), click(pool, second))
        done = [o for o in outcomes if not isinstance(o, BaseException)]
        refused = [o for o in outcomes if isinstance(o, BaseException)]
        assert len(done) == 1
        assert [type(r) for r in refused] == [PeriodRefused] and refused[
            0
        ].code == "period_already_claimed"
        rows = await setup.fetch(
            "SELECT practice_id FROM practice_periods WHERE released_at IS NULL"
        )
        assert len(rows) == 1 and rows[0]["practice_id"] in (first, second)
        assert await setup.fetchval("SELECT count(*) FROM practice_periods") == 1


@pytest.mark.asyncio
async def test_two_claimers_of_a_key_held_by_a_cancelled_practice_make_one_winner_and_one_live_row() -> (
    None
):
    async with committed_world() as (setup, watch, pool):
        company = await co(setup)
        old = await p(setup, subject=company)
        first, second = await p(setup, subject=company), await p(setup, subject=company)
        async with pool.acquire() as conn:
            async with conn.transaction():
                await claim_period(conn, old, "monthly_tax", "2026-11", ME)
        await setup.execute("UPDATE practices SET status = 'cancelled' WHERE id = $1", old)
        other = await asyncpg.connect(_url())
        try:
            await other.execute(f"SET search_path TO {SCHEMA}, public")
            tx = other.transaction()
            await tx.start()
            await other.fetchval(
                "SELECT id FROM practice_periods WHERE practice_id = $1 FOR UPDATE", old
            )
            tasks = [click(pool, first), click(pool, second)]
            await two_wait_for_the_claim_row(watch, tasks)
            await tx.commit()
        finally:
            await other.close()
        outcomes = await settled(*tasks)
        done = [o for o in outcomes if not isinstance(o, BaseException)]
        refused = [o for o in outcomes if isinstance(o, BaseException)]
        assert len(done) == 1 and len(refused) == 1
        assert isinstance(refused[0], PeriodRefused) and refused[0].code == "period_already_claimed"
        live = await setup.fetch(
            "SELECT practice_id FROM practice_periods WHERE released_at IS NULL"
        )
        assert len(live) == 1 and live[0]["practice_id"] in (first, second)
        assert await setup.fetchval(
            "SELECT released_at IS NOT NULL FROM practice_periods WHERE practice_id = $1", old
        )


@pytest.mark.asyncio
async def test_the_same_practice_claiming_twice_at_once_leaves_one_claim() -> None:
    async with committed_world() as (setup, _watch, pool):
        company = await co(setup)
        practice = await p(setup, MONTHLY, subject=company)
        outcomes = await settled(click(pool, practice), click(pool, practice))
        assert all(not isinstance(o, BaseException) for o in outcomes), outcomes
        assert await setup.fetchval("SELECT count(*) FROM practice_periods") == 1
