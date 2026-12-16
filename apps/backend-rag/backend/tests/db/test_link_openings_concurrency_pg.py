"""Two clicks at once on the opening of a linked service (D5b-B), against a real Postgres.

These cases need committed rows and real connections: a scratch schema of its own is built, committed
and dropped when the case ends (run this file once at a time, the schema name is fixed). A case that
needs a given interleaving holds a lock from another connection until the server shows the click
waiting on it (``pg_stat_activity``, read from a connection of its own), so no scheduling decides the
outcome. The route is called as a function with a real pool. Invented names only.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from uuid import uuid4

import asyncpg
import pytest
from fastapi import HTTPException

from backend.app.routers import crm_practices
from backend.services.crm.practice_cases import join_case
from backend.tests.db.test_link_openings_pg import (
    ME_EMAIL,
    case_of,
    everyone,
    footprint,
    open_,
    practice,
    world,
)
from backend.tests.db.test_situation_write_pg import _url

CONC_SCHEMA = "zz_link_openings_conc"
WAIT = 15


@asynccontextmanager
async def committed_world(monkeypatch, pool_size: int = 4):
    """Yields ``(setup, watch, pool, w)``: a connection that writes, one that only looks at the
    server, a pool whose connections have the scratch schema first, and the world."""
    setup = await asyncpg.connect(_url())
    watch = await asyncpg.connect(_url())
    pool = None
    try:
        await setup.execute(f"DROP SCHEMA IF EXISTS {CONC_SCHEMA} CASCADE")
        w = await world(setup, monkeypatch, committed=True, schema=CONC_SCHEMA)
        pool = await asyncpg.create_pool(
            _url(),
            min_size=1,
            max_size=pool_size,
            server_settings={"search_path": f"{CONC_SCHEMA},public"},
        )
        yield setup, watch, pool, w
    finally:
        if pool is not None:
            await pool.close()
        await setup.execute(f"DROP SCHEMA IF EXISTS {CONC_SCHEMA} CASCADE")
        await watch.close()
        await setup.close()


async def holder():
    """Another session, with the scratch schema first on its search path."""
    conn = await asyncpg.connect(_url())
    await conn.execute(f"SET search_path TO {CONC_SCHEMA}, public")
    return conn


async def waits_for_a_lock(watch, task, like: str) -> None:
    """Until a backend waits on a lock inside a statement like ``like``; fail if the click ends first."""
    for _ in range(300):
        if task.done():
            raise AssertionError("the click ended without waiting for the lock it must wait for")
        await watch.execute("SELECT pg_stat_clear_snapshot()")
        waiting = await watch.fetchval(
            "SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock' "
            "AND datname = current_database() AND pid <> pg_backend_pid() AND query ILIKE $1",
            like,
        )
        if waiting:
            return
        await asyncio.sleep(0.05)
    raise AssertionError(f"nothing ever waited on a lock in a statement like {like}")


def click(pool, w: dict, *args, **kwargs):
    return asyncio.create_task(open_(None, w, *args, pool=pool, **kwargs))


async def settled(*tasks):
    return await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), WAIT)


async def created(setup, w: dict) -> list[int]:
    rows = await setup.fetch(
        "SELECT id FROM practices WHERE practice_type_id = $1 ORDER BY id", w["to_a"]
    )
    return [r["id"] for r in rows]


def refused_with(outcome) -> str:
    assert isinstance(outcome, HTTPException), outcome
    assert outcome.status_code == 409
    return outcome.detail["code"]


LOCK_OF_PRACTICES = "%FROM practices p%FOR UPDATE%"
LOCK_OF_THE_CASE = "SELECT id FROM practice_cases WHERE id = $1 FOR UPDATE%"
INSERT_OF_THE_ROW = "%INSERT INTO practice_link_openings%"


@pytest.mark.asyncio
async def test_the_same_request_id_twice_at_once_makes_one_practice(monkeypatch) -> None:
    async with committed_world(monkeypatch) as (setup, _watch, pool, w):
        await setup.execute("UPDATE service_links SET one_per = 'person' WHERE id = $1", w["link"])
        request = uuid4()
        first, second = await settled(
            click(pool, w, request_id=request), click(pool, w, request_id=request)
        )
        assert sorted([first[0], second[0]]) == [200, 201]
        assert first[1]["practice_id"] == second[1]["practice_id"]
        assert [first[1]["already"], second[1]["already"]].count(True) == 1
        assert len(await created(setup, w)) == 1
        assert await setup.fetchval("SELECT count(*) FROM practice_link_openings") == 1


@pytest.mark.asyncio
async def test_the_same_request_id_for_two_sources_makes_one_practice_and_leaves_nothing_else(
    monkeypatch,
) -> None:
    async with committed_world(monkeypatch) as (setup, _watch, pool, w):
        other_client = await setup.fetchval(
            "INSERT INTO clients (full_name) VALUES ('Second Client') RETURNING id"
        )
        second_source = await practice(setup, w, client=other_client)
        request = uuid4()
        outcomes = await settled(
            click(pool, w, request_id=request),
            click(pool, w, second_source, request_id=request),
        )
        done = [o for o in outcomes if not isinstance(o, BaseException)]
        refused = [o for o in outcomes if isinstance(o, BaseException)]
        assert len(done) == 1 and done[0][0] == 201
        assert [refused_with(o) for o in refused] == ["request_id_reused"]
        assert len(await created(setup, w)) == 1
        assert await setup.fetchval("SELECT count(*) FROM practice_link_openings") == 1
        assert await setup.fetchval("SELECT count(*) FROM timeline_events") == 1
        assert await setup.fetchval("SELECT count(*) FROM activity_log") == 1


@pytest.mark.asyncio
async def test_a_request_id_taken_by_an_uncommitted_opening_ends_the_click_and_leaves_nothing(
    monkeypatch,
) -> None:
    async with committed_world(monkeypatch) as (setup, watch, pool, w):
        other_client = await setup.fetchval(
            "INSERT INTO clients (full_name) VALUES ('Second Client') RETURNING id"
        )
        second_source = await practice(setup, w, client=other_client)
        request = uuid4()
        other = await holder()
        try:
            tx = other.transaction()
            await tx.start()
            opened = await practice(other, w, type_of=w["to_a"])
            await other.execute(
                "INSERT INTO practice_link_openings "
                "(practice_id, link_id, request_id, opened_practice_id, opened_by) "
                "VALUES ($1, $2, $3, $4, $5)",
                w["source"],
                w["link"],
                request,
                opened,
                ME_EMAIL,
            )
            task = click(pool, w, second_source, request_id=request)
            await waits_for_a_lock(watch, task, INSERT_OF_THE_ROW)
            await tx.commit()
        finally:
            await other.close()
        (outcome,) = await settled(task)
        assert refused_with(outcome) == "request_id_reused"
        assert await created(setup, w) == [opened]
        assert await setup.fetchval("SELECT count(*) FROM practice_link_openings") == 1
        assert await setup.fetchval("SELECT count(*) FROM timeline_events") == 0


@pytest.mark.asyncio
async def test_two_request_ids_for_one_per_case_link_from_one_practice_make_one_practice(
    monkeypatch,
) -> None:
    async with committed_world(monkeypatch) as (setup, _watch, pool, w):
        first, second = await settled(click(pool, w), click(pool, w))
        assert sorted([first[0], second[0]]) == [200, 201]
        assert first[1]["practice_id"] == second[1]["practice_id"]
        assert len(await created(setup, w)) == 1


@pytest.mark.asyncio
async def test_two_request_ids_from_two_practices_of_one_case_make_one_practice(
    monkeypatch,
) -> None:
    async with committed_world(monkeypatch) as (setup, _watch, pool, w):
        sibling = await practice(setup, w)
        await case_of(setup, w["source"], sibling)
        first, second = await settled(click(pool, w), click(pool, w, sibling))
        assert sorted([first[0], second[0]]) == [200, 201]
        assert first[1]["practice_id"] == second[1]["practice_id"]
        assert len(await created(setup, w)) == 1


@pytest.mark.asyncio
async def test_a_click_waits_for_the_lock_of_every_practice_of_the_case(monkeypatch) -> None:
    async with committed_world(monkeypatch) as (setup, watch, pool, w):
        sibling = await practice(setup, w)
        await case_of(setup, w["source"], sibling)
        other = await holder()
        try:
            tx = other.transaction()
            await tx.start()
            await other.fetchval("SELECT id FROM practices WHERE id = $1 FOR UPDATE", sibling)
            task = click(pool, w)
            await waits_for_a_lock(watch, task, LOCK_OF_PRACTICES)
            await tx.commit()
        finally:
            await other.close()
        ((status, _),) = await settled(task)
        assert status == 201


@pytest.mark.asyncio
async def test_a_click_waits_for_the_lock_of_the_case_itself(monkeypatch) -> None:
    async with committed_world(monkeypatch) as (setup, watch, pool, w):
        case_id = await case_of(setup, w["source"])
        other = await holder()
        try:
            tx = other.transaction()
            await tx.start()
            await other.fetchval("SELECT id FROM practice_cases WHERE id = $1 FOR UPDATE", case_id)
            task = click(pool, w)
            await waits_for_a_lock(watch, task, LOCK_OF_THE_CASE)
            await tx.commit()
        finally:
            await other.close()
        ((status, answer),) = await settled(task)
        assert status == 201 and answer["case"] == "joined"


@pytest.mark.asyncio
async def test_a_practice_that_joins_the_case_between_the_first_read_and_the_lock_restarts_it(
    monkeypatch,
) -> None:
    async with committed_world(monkeypatch) as (setup, watch, pool, w):
        sibling = await practice(setup, w)
        case_id = await case_of(setup, w["source"], sibling)
        newcomer = await practice(setup, w)
        attempts: list[int] = []
        real = crm_practices._open_once

        async def counting(*args, **kwargs):
            attempts.append(1)
            return await real(*args, **kwargs)

        monkeypatch.setattr(crm_practices, "_open_once", counting)
        other = await holder()
        try:
            tx = other.transaction()
            await tx.start()
            await other.fetchval("SELECT id FROM practices WHERE id = $1 FOR UPDATE", sibling)
            task = click(pool, w)
            await waits_for_a_lock(watch, task, LOCK_OF_PRACTICES)
            await setup.execute(
                "INSERT INTO practice_case_members (case_id, practice_id, added_by) "
                "VALUES ($1, $2, 'x')",
                case_id,
                newcomer,
            )
            await tx.commit()
        finally:
            await other.close()
        ((status, answer),) = await settled(task)
        assert (status, answer["case"]) == (201, "joined")
        assert len(attempts) == 2
        members = {
            r["practice_id"]
            for r in await setup.fetch(
                "SELECT practice_id FROM practice_case_members WHERE case_id = $1", case_id
            )
        }
        assert members == {w["source"], sibling, newcomer, answer["practice_id"]}


@pytest.mark.asyncio
async def test_the_third_move_of_the_case_ends_the_click_with_case_changed(monkeypatch) -> None:
    async with committed_world(monkeypatch) as (setup, _watch, pool, w):
        await case_of(setup, w["source"])
        calls: list[int] = []

        async def always_moved(*_args, **_kwargs):
            calls.append(1)
            raise crm_practices._CaseMoved

        monkeypatch.setattr(crm_practices, "_open_once", always_moved)
        (outcome,) = await settled(click(pool, w))
        assert refused_with(outcome) == "case_changed" and len(calls) == 3
        assert await footprint(setup) == (1, 0, 0, 0, 1, 1, 0, 0, 0)


@pytest.mark.asyncio
async def test_the_clients_row_held_by_another_session_ends_the_click_without_waiting(
    monkeypatch,
) -> None:
    async with committed_world(monkeypatch) as (setup, _watch, pool, w):
        before = await footprint(setup)
        request = uuid4()
        other = await holder()
        try:
            tx = other.transaction()
            await tx.start()
            await other.fetchval("SELECT id FROM clients WHERE id = $1 FOR UPDATE", w["client"])
            (outcome,) = await settled(click(pool, w, request_id=request))
            assert refused_with(outcome) == "client_busy"
            assert await footprint(setup) == before
            # the other session is unharmed and still holds its lock, and it commits
            assert await other.fetchval("SELECT 1") == 1
            await tx.commit()
        finally:
            await other.close()
        ((status, _),) = await settled(click(pool, w, request_id=request))
        assert status == 201


@pytest.mark.asyncio
async def test_a_practice_cannot_join_the_case_while_an_opening_from_the_case_is_in_flight(
    monkeypatch,
) -> None:
    async with committed_world(monkeypatch) as (setup, watch, pool, w):
        sibling = await practice(setup, w)
        case_id = await case_of(setup, w["source"], sibling)
        newcomer = await practice(setup, w)
        elsewhere = await practice(setup, w)  # the other opening's source: no lock in common
        request = uuid4()
        other = await holder()
        try:
            tx = other.transaction()
            await tx.start()
            taken = await practice(other, w, type_of=w["to_a"])
            await other.execute(
                "INSERT INTO practice_link_openings "
                "(practice_id, link_id, request_id, opened_practice_id, opened_by) "
                "VALUES ($1, $2, $3, $4, $5)",
                elsewhere,
                w["link"],
                request,
                taken,
                ME_EMAIL,
            )
            # The opening now waits on the unique index, holding everything it locked before it.
            opening = click(pool, w, request_id=request)
            await waits_for_a_lock(watch, opening, INSERT_OF_THE_ROW)

            async def join() -> dict:
                async with pool.acquire() as conn:
                    async with conn.transaction():
                        return await join_case(conn, newcomer, case_id, ME_EMAIL, everyone())

            joining = asyncio.create_task(join())
            await waits_for_a_lock(watch, joining, LOCK_OF_THE_CASE)
            await tx.commit()
        finally:
            await other.close()
        refused, joined = await settled(opening, joining)
        assert refused_with(refused) == "request_id_reused"
        assert not isinstance(joined, BaseException), joined
        assert (
            await setup.fetchval(
                "SELECT count(*) FROM practice_case_members WHERE case_id = $1", case_id
            )
            == 3
        )


@pytest.mark.asyncio
async def test_a_source_without_a_client_is_refused_before_the_clients_lock_is_tried(
    monkeypatch,
) -> None:
    async with committed_world(monkeypatch) as (setup, _watch, pool, w):
        await setup.execute("UPDATE practices SET client_id = NULL WHERE id = $1", w["source"])
        other = await holder()
        try:
            tx = other.transaction()
            await tx.start()
            await other.fetchval("SELECT id FROM clients WHERE id = $1 FOR UPDATE", w["client"])
            (outcome,) = await settled(click(pool, w))
            assert refused_with(outcome) == "practice_without_client"
            await tx.commit()
        finally:
            await other.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("move", ["leave", "move"])
async def test_source_leaving_or_moving_case_between_read_and_lock_restarts_it(
    monkeypatch, move
) -> None:
    async with committed_world(monkeypatch) as (setup, watch, pool, w):
        sibling = await practice(setup, w)
        first_case = await case_of(setup, w["source"], sibling)
        second_case = None
        if move == "move":
            other_member = await practice(setup, w)
            second_case = await case_of(setup, other_member)
        attempts: list[int] = []
        real = crm_practices._open_once

        async def counting(*args, **kwargs):
            attempts.append(1)
            return await real(*args, **kwargs)

        monkeypatch.setattr(crm_practices, "_open_once", counting)
        other = await holder()
        try:
            tx = other.transaction()
            await tx.start()
            await other.fetchval("SELECT id FROM practices WHERE id = $1 FOR UPDATE", sibling)
            task = click(pool, w)
            await waits_for_a_lock(watch, task, LOCK_OF_PRACTICES)
            if move == "leave":
                await setup.execute(
                    "DELETE FROM practice_case_members WHERE practice_id = $1", w["source"]
                )
            else:
                await setup.execute(
                    "UPDATE practice_case_members SET case_id = $1 WHERE practice_id = $2",
                    second_case,
                    w["source"],
                )
            await tx.commit()
        finally:
            await other.close()
        ((status, answer),) = await settled(task)
        assert status == 201
        assert answer["case"] == ("none" if move == "leave" else "joined")
        assert len(attempts) == 2
        first_members = {
            r["practice_id"]
            for r in await setup.fetch(
                "SELECT practice_id FROM practice_case_members WHERE case_id = $1", first_case
            )
        }
        assert first_members == {sibling}
        assert len(await created(setup, w)) == 1
        if move == "move":
            second_members = {
                r["practice_id"]
                for r in await setup.fetch(
                    "SELECT practice_id FROM practice_case_members WHERE case_id = $1", second_case
                )
            }
            assert answer["practice_id"] in second_members
            assert answer["practice_id"] not in first_members


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("statement", "busy"),
    [
        pytest.param(
            "UPDATE clients SET full_name = full_name WHERE id = $1", True, id="plain-update"
        ),
        pytest.param("SELECT id FROM clients WHERE id = $1 FOR SHARE", True, id="for-share"),
        pytest.param(
            "SELECT id FROM clients WHERE id = $1 FOR KEY SHARE", False, id="for-key-share"
        ),
    ],
)
async def test_client_row_lock_modes_during_opening(monkeypatch, statement, busy) -> None:
    async with committed_world(monkeypatch) as (setup, _watch, pool, w):
        before = await footprint(setup)
        request = uuid4()
        other = await holder()
        try:
            tx = other.transaction()
            await tx.start()
            await other.execute(statement, w["client"])
            (outcome,) = await settled(click(pool, w, request_id=request))
            if busy:
                assert refused_with(outcome) == "client_busy"
                assert await footprint(setup) == before
            else:
                # the lock a referencing insert takes does not make the client busy
                assert outcome[0] == 201
                assert len(await created(setup, w)) == 1
            assert await other.fetchval("SELECT 1") == 1
            await tx.commit()
        finally:
            await other.close()
        if busy:
            ((status, _),) = await settled(click(pool, w, request_id=request))
            assert status == 201
