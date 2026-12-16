"""Two openings at once on the period links (B3-5), against a real Postgres.

These cases need committed rows and real connections: a scratch schema of its own is built, committed and
dropped when the case ends (run this file once at a time, the schema name is fixed). Invented names only.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from uuid import uuid4

import asyncpg
import pytest
from fastapi import HTTPException, Response

from backend.app.routers import crm_duties
from backend.services.crm import period_links
from backend.tests.db.test_link_openings_pg import ME
from backend.tests.db.test_period_links_pg import link_company, open_, practice, world
from backend.tests.db.test_situation_write_pg import _url

CONC_SCHEMA = "zz_period_links_conc"
WAIT = 10


@asynccontextmanager
async def committed_world(monkeypatch):
    setup = await asyncpg.connect(_url())
    pool = None
    try:
        await setup.execute(f"DROP SCHEMA IF EXISTS {CONC_SCHEMA} CASCADE")
        w = await world(setup, monkeypatch, committed=True, schema=CONC_SCHEMA)
        w["client_b"] = await setup.fetchval(
            "INSERT INTO clients (full_name) VALUES ('Second Client') RETURNING id"
        )
        await link_company(setup, w["client_b"], w["E"])
        w["source_b"] = await practice(setup, w, client=w["client_b"], about=w["E"])
        pool = await asyncpg.create_pool(
            _url(),
            min_size=1,
            max_size=4,
            server_settings={"search_path": f"{CONC_SCHEMA},public"},
        )
        yield setup, pool, w
    finally:
        if pool is not None:
            await pool.close()
        await setup.execute(f"DROP SCHEMA IF EXISTS {CONC_SCHEMA} CASCADE")
        await setup.close()


def meet(monkeypatch) -> None:
    """Both openings have created their practice before either claims, and each waits a moment after its
    first claim for the other's: with the claims in two different orders they would then deadlock."""
    real = period_links.claim_period
    start = asyncio.Barrier(2)
    started: set[int] = set()
    claimed: set[int] = set()
    both = asyncio.Event()

    async def claim_period(conn, practice_id, *args, **kwargs):
        first = practice_id not in started
        started.add(practice_id)
        if first:
            await start.wait()
        result = await real(conn, practice_id, *args, **kwargs)
        if first:
            claimed.add(practice_id)
            if len(claimed) == 2:
                both.set()
            try:
                await asyncio.wait_for(both.wait(), 1)
            except TimeoutError:
                pass
        return result

    monkeypatch.setattr(period_links, "claim_period", claim_period)


async def together(*clicks):
    return await asyncio.wait_for(asyncio.gather(*clicks, return_exceptions=True), WAIT)


def split(outcomes) -> tuple[tuple[int, dict], HTTPException]:
    done = [o for o in outcomes if not isinstance(o, BaseException)]
    lost = [o for o in outcomes if isinstance(o, BaseException)]
    assert len(done) == 1 and len(lost) == 1, outcomes
    assert isinstance(lost[0], HTTPException) and lost[0].status_code == 409, lost
    return done[0], lost[0]


async def left_by_the_openings(setup) -> tuple:
    return (
        await setup.fetchval(
            "SELECT count(*) FROM practices p JOIN practice_types t ON t.id = p.practice_type_id "
            "WHERE t.code IN ('zz_annual', 'zz_lkpm')"
        ),
        await setup.fetchval("SELECT count(*) FROM practice_link_openings"),
        await setup.fetchval("SELECT count(*) FROM practice_periods WHERE released_at IS NULL"),
    )


@pytest.mark.asyncio
async def test_two_openings_that_ask_the_same_quarters_in_reverse_order_do_not_deadlock(
    monkeypatch,
) -> None:
    async with committed_world(monkeypatch) as (setup, pool, w):
        meet(monkeypatch)
        quarter = {"link_name": "quarter", "type_key": "zz_lkpm", "pool": pool}
        outcomes = await together(
            open_(None, w, periods=["2027-Q1", "2027-Q2"], **quarter),
            open_(None, w, source=w["source_b"], periods=["2027-Q2", "2027-Q1"], **quarter),
        )
        (status, answer), lost = split(outcomes)
        assert (status, answer["claimed"]) == (201, ["2027-Q1", "2027-Q2"])
        assert lost.detail["code"] == "periods_already_claimed"
        winner = {"practice_id": answer["practice_id"]}
        assert lost.detail["already_claimed"] == [
            {"period_key": "2027-Q1", "held_by": winner},
            {"period_key": "2027-Q2", "held_by": winner},
        ]
        assert await left_by_the_openings(setup) == (1, 1, 2)


@pytest.mark.asyncio
async def test_one_period_asked_by_two_clients_of_one_company_is_claimed_once(
    monkeypatch,
) -> None:
    async with committed_world(monkeypatch) as (setup, pool, w):
        meet(monkeypatch)
        outcomes = await together(
            open_(None, w, periods=["FY2027"], pool=pool),
            open_(None, w, source=w["source_b"], periods=["FY2027"], pool=pool),
        )
        (status, answer), lost = split(outcomes)
        assert status == 201
        assert lost.detail["already_claimed"] == [
            {"period_key": "FY2027", "held_by": {"practice_id": answer["practice_id"]}}
        ]
        assert await left_by_the_openings(setup) == (1, 1, 1)


@pytest.mark.asyncio
@pytest.mark.parametrize("source_key", ["source", "source_b"])
async def test_the_desk_and_a_period_link_at_once_claim_the_period_once(
    monkeypatch, source_key
) -> None:
    """With another client only the unique index is shared. With the same client the creation of either side
    also updates the client row, so the link's opening may be told ``client_busy`` instead."""
    async with committed_world(monkeypatch) as (setup, pool, w):
        desk = crm_duties.open_duty_period(
            response=Response(),
            payload=crm_duties.DutyOpening(
                client_id=w["client"],
                company_id=w["E"],
                duty_key="zz_year",
                period_key="FY2027",
                practice_type_id=w["types"]["zz_annual"],
                request_id=uuid4(),
            ),
            session_user=ME,
            db_pool=pool,
        )
        outcomes = await together(
            desk, open_(None, w, source=w[source_key], periods=["FY2027"], pool=pool)
        )
        _, lost = split(outcomes)
        refusals = {"period_already_claimed", "periods_already_claimed"}
        if source_key == "source":
            refusals.add("client_busy")
        assert lost.detail["code"] in refusals
        assert (
            await setup.fetchval("SELECT count(*) FROM practice_periods WHERE released_at IS NULL")
            == 1
        )
        assert (
            await setup.fetchval(
                "SELECT count(*) FROM practices WHERE practice_type_id = $1",
                w["types"]["zz_annual"],
            )
            == 1
        )
