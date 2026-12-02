"""Two writers on the cases of practices (D3a) on a real Postgres.

These cases need committed rows: a scratch schema is built, committed, and dropped when the case ends.
Each case holds a lock from a third connection until the server shows the writers blocked on a
``FOR UPDATE`` of their own lock query (polled on ``pg_stat_activity`` after
``pg_stat_clear_snapshot()``), so no scheduling decides the outcome. Run this file once at a time:
the schema name is fixed. Invented names only.
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Any

import asyncpg
import pytest
from fastapi import HTTPException

from backend.app.routers.crm_practices import PracticeCaseWrite, post_practice_case
from backend.services.crm.practice_cases import (
    CaseRefused,
    Viewer,
    create_case,
    join_case,
    leave_case,
)

MIGRATION = (
    Path(__file__).resolve().parents[2] / "db" / "migrations_v2" / "424_practice_cases.sql"
).read_text(encoding="utf-8")
FORWARD = MIGRATION.split("-- === ROLLBACK ===")[0]
SCHEMA = "zz_cases_conc"
ME = "me@example.test"
PEER = "peer@example.test"
STRANGER = "stranger@example.test"
DDL = """
CREATE TABLE practice_types (id serial PRIMARY KEY, name text);
CREATE TABLE client_family_members (id serial PRIMARY KEY, full_name text);
CREATE TABLE practices (
    id serial PRIMARY KEY,
    client_id integer,
    status varchar(50) NOT NULL DEFAULT 'in_progress',
    practice_type_id integer REFERENCES practice_types(id),
    family_member_id integer REFERENCES client_family_members(id),
    created_by varchar(255),
    assigned_to varchar(255)
);
"""


def _url() -> str:
    return os.environ.get(
        "TEST_DATABASE_URL", "postgresql://nuzantara@localhost:5432/nuzantara_test"
    )


def _viewer() -> Viewer:
    return Viewer(
        owners=[ME], can_change=lambda created_by, assigned_to: ME in (created_by, assigned_to)
    )


async def _build(conn: asyncpg.Connection, practices: int) -> list[int]:
    await conn.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
    await conn.execute(f"CREATE SCHEMA {SCHEMA}")
    await conn.execute(f"SET search_path TO {SCHEMA}, public")
    await conn.execute(DDL)
    await conn.execute(FORWARD)
    await conn.execute("INSERT INTO practice_types (name) VALUES ('Example permit')")
    return [
        await conn.fetchval(
            "INSERT INTO practices (client_id, practice_type_id, created_by, assigned_to) "
            "VALUES (1, 1, $1, $1) RETURNING id",
            ME,
        )
        for _ in range(practices)
    ]


async def _connect() -> asyncpg.Connection:
    conn = await asyncpg.connect(_url())
    await conn.execute(f"SET search_path TO {SCHEMA}, public")
    return conn


async def _wait_blocked(setup: asyncpg.Connection, pids: list[int], tasks: list) -> None:
    """Wait (bounded) until every backend waits on a lock inside a ``FOR UPDATE`` query; fail if a
    writer ended first (it did not wait for the lock)."""
    for _ in range(200):
        if any(task.done() for task in tasks):
            raise AssertionError("a write ended without waiting for the lock")
        await setup.execute("SELECT pg_stat_clear_snapshot()")
        waiting = await setup.fetchval(
            "SELECT count(*) FROM pg_stat_activity "
            "WHERE pid = ANY($1::int[]) AND wait_event_type = 'Lock' AND query LIKE '%FOR UPDATE%'",
            pids,
        )
        if waiting == len(pids):
            return
        await asyncio.sleep(0.05)
    raise AssertionError("the writers never all waited on a FOR UPDATE")


async def _while_locked(setup, lock_sql: str, lock_id: int, writers: list, conns: list) -> list:
    """Hold the lock, start the writers, wait until all are blocked, release, return the outcomes."""
    holder = setup.transaction()
    await holder.start()
    tasks: list = []
    try:
        await setup.fetchval(lock_sql, lock_id)
        tasks = [
            asyncio.create_task(writer(conn)) for writer, conn in zip(writers, conns, strict=True)
        ]
        await _wait_blocked(setup, [c.get_server_pid() for c in conns], tasks)
    finally:
        await holder.commit()
        outcomes = await asyncio.gather(*tasks, return_exceptions=True)
    return outcomes


LOCK_PRACTICE = "SELECT id FROM practices WHERE id = $1 FOR UPDATE"
LOCK_CASE = "SELECT id FROM practice_cases WHERE id = $1 FOR UPDATE"


@pytest.mark.parametrize(
    ("shape", "code"),
    [
        ("shared as another", "not_available"),
        ("shared as the practice", "already_in_a_case"),
        ("crossed", "already_in_a_case"),
    ],
)
@pytest.mark.asyncio
async def test_two_creates_that_share_a_practice_end_with_it_in_exactly_one_case(
    shape: str, code: str
) -> None:
    setup = await asyncpg.connect(_url())
    first = second = None
    try:
        one, two, three = await _build(setup, 3)
        first, second = await _connect(), await _connect()
        if shape == "shared as another":
            shared, calls = two, [(one, [two]), (three, [two])]
        elif shape == "shared as the practice":
            shared, calls = one, [(one, [two]), (one, [three])]
        else:
            shared, calls = one, [(two, [one]), (one, [two])]
        writers = [
            (lambda conn, c=call: create_case(conn, c[0], "Example case", c[1], ME, _viewer()))
            for call in calls
        ]
        outcomes = await _while_locked(setup, LOCK_PRACTICE, shared, writers, [first, second])
        refused = [o for o in outcomes if isinstance(o, CaseRefused)]
        done = [o for o in outcomes if isinstance(o, dict)]
        assert [r.code for r in refused] == [code], outcomes
        assert len(done) == 1, outcomes
        assert (
            await setup.fetchval(
                "SELECT count(*) FROM practice_case_members WHERE practice_id = $1", shared
            )
            == 1
        )
        assert await setup.fetchval("SELECT count(*) FROM practice_cases") == 1
        assert await setup.fetchval("SELECT count(*) FROM practice_case_members") == 2
        assert done[0]["case"]["total"] == 2
    finally:
        for conn in (first, second):
            if conn is not None:
                await conn.close()
        await setup.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
        await setup.close()


def _member() -> dict[str, Any]:
    return {
        "id": "id-a",
        "email": ME,
        "role": "team",
        "full_name": "Fixture",
        "auth_method": "jwt_header",
    }


async def _post_while_locked(reassign: str | None, reassigned_is_other: bool):
    setup = await asyncpg.connect(_url())
    pool = None
    holder = None
    try:
        one, two = await _build(setup, 2)
        pool = await asyncpg.create_pool(
            _url(),
            min_size=1,
            max_size=1,
            server_settings={"search_path": f"{SCHEMA},public"},
        )
        async with pool.acquire() as probe:
            pid = probe.get_server_pid()
        target = two if reassigned_is_other else one
        member = _member()
        holder = setup.transaction()
        await holder.start()
        await setup.fetchval(LOCK_PRACTICE, one)
        task = asyncio.create_task(
            post_practice_case(
                practice_id=one,
                payload=PracticeCaseWrite(title="Example case", practice_ids=[two]),
                current_user=member,
                session_user=member,
                db_pool=pool,
            )
        )
        try:
            await _wait_blocked(setup, [pid], [task])
            if reassign:
                await setup.execute(
                    "UPDATE practices SET assigned_to = $2, created_by = $2 WHERE id = $1",
                    target,
                    reassign,
                )
        finally:
            await holder.commit()
            holder = None
            outcome = (await asyncio.gather(task, return_exceptions=True))[0]
        counts = [
            await setup.fetchval(f"SELECT count(*) FROM {table}")
            for table in ("practice_cases", "practice_case_members", "practice_case_declines")
        ]
        return outcome, counts
    finally:
        if holder is not None:
            await holder.rollback()
        if pool is not None:
            await pool.close()
        await setup.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
        await setup.close()


@pytest.mark.asyncio
async def test_a_practice_reassigned_while_the_create_waits_is_refused_and_nothing_is_written() -> (
    None
):
    outcome, counts = await _post_while_locked(STRANGER, reassigned_is_other=False)
    # With the default personal scope the visibility asked again under the lock answers first:
    # the practice is no longer the caller's, so it is a 404 (the ownership check would say 403).
    assert isinstance(outcome, HTTPException), outcome
    assert outcome.status_code == 404
    assert counts == [0, 0, 0]


@pytest.mark.asyncio
async def test_another_practice_reassigned_while_the_create_waits_is_not_available() -> None:
    outcome, counts = await _post_while_locked(STRANGER, reassigned_is_other=True)
    assert isinstance(outcome, HTTPException), outcome
    assert outcome.status_code == 409
    assert outcome.detail["code"] == "not_available"
    assert counts == [0, 0, 0]


@pytest.mark.asyncio
async def test_the_same_create_goes_through_when_nothing_was_reassigned() -> None:
    outcome, counts = await _post_while_locked(None, reassigned_is_other=False)
    assert not isinstance(outcome, BaseException), outcome
    assert outcome["case"]["total"] == 2 and outcome["case"]["title"] == "Example case"
    assert counts == [1, 2, 0]


@pytest.mark.asyncio
async def test_crossed_creates_ten_times_never_deadlock_and_one_makes_the_case() -> None:
    """A names (low, [high]) and B names (high, [low]), started together through the real route.
    The loser's own practice is already in the winner's case, so its refusal is ``already_in_a_case``."""
    setup = await asyncpg.connect(_url())
    pool = None
    try:
        ids = await _build(setup, 20)
        pool = await asyncpg.create_pool(
            _url(), min_size=2, max_size=2, server_settings={"search_path": f"{SCHEMA},public"}
        )
        member = _member()

        def call(practice: int, others: list[int]):
            return post_practice_case(
                practice_id=practice,
                payload=PracticeCaseWrite(title="Example case", practice_ids=others),
                current_user=member,
                session_user=member,
                db_pool=pool,
            )

        async with pool.acquire() as first, pool.acquire() as second:
            pids = [first.get_server_pid(), second.get_server_pid()]
        for i in range(10):
            low, high = ids[2 * i], ids[2 * i + 1]
            # A third connection holds the LOWER practice; both creates start and the round goes on
            # only when the server shows both blocked on a FOR UPDATE, then the lock is released.
            holder = setup.transaction()
            await holder.start()
            tasks: list = []
            try:
                await setup.fetchval(LOCK_PRACTICE, low)
                tasks = [
                    asyncio.create_task(call(low, [high])),
                    asyncio.create_task(call(high, [low])),
                ]
                await _wait_blocked(setup, pids, tasks)
            finally:
                await holder.commit()
                outcomes = await asyncio.gather(*tasks, return_exceptions=True)
            done = [o for o in outcomes if isinstance(o, dict)]
            refused = [o for o in outcomes if isinstance(o, HTTPException)]
            assert len(done) == 1 and len(refused) == 1, (i, outcomes)
            assert refused[0].status_code == 409, (i, refused[0].status_code, refused[0].detail)
            assert refused[0].detail["code"] == "already_in_a_case", (i, refused[0].detail)
            held = await setup.fetch(
                "SELECT case_id FROM practice_case_members WHERE practice_id = ANY($1::int[])",
                [low, high],
            )
            assert len(held) == 2 and held[0]["case_id"] == held[1]["case_id"], i
    finally:
        if pool is not None:
            await pool.close()
        await setup.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
        await setup.close()


@pytest.mark.asyncio
async def test_a_leave_of_the_last_member_racing_a_join_ends_consistent() -> None:
    setup = await asyncpg.connect(_url())
    first = second = None
    try:
        one, two, joiner = await _build(setup, 3)
        await create_case(setup, one, "Example case", [two], ME, _viewer())
        await leave_case(setup, two)
        case = await setup.fetchval("SELECT id FROM practice_cases")
        assert await setup.fetchval("SELECT count(*) FROM practice_case_members") == 1
        first, second = await _connect(), await _connect()
        writers = [
            lambda conn: leave_case(conn, one),
            lambda conn: join_case(conn, joiner, case, ME, _viewer()),
        ]
        leave, join = await _while_locked(setup, LOCK_CASE, case, writers, [first, second])
        assert not isinstance(leave, BaseException), leave
        orphans = await setup.fetchval(
            "SELECT count(*) FROM practice_cases c "
            "WHERE NOT EXISTS (SELECT 1 FROM practice_case_members m WHERE m.case_id = c.id)"
        )
        assert orphans == 0
        assert (
            await setup.fetchval(
                "SELECT count(*) FROM practice_case_members WHERE practice_id = $1", one
            )
            == 0
        )
        if isinstance(join, CaseRefused):
            assert join.code == "case_not_available"
            assert leave == {"left": True, "case_deleted": True}
            assert await setup.fetchval("SELECT count(*) FROM practice_cases") == 0
            assert await setup.fetchval("SELECT count(*) FROM practice_case_members") == 0
        else:
            assert not isinstance(join, BaseException), join
            assert leave == {"left": True, "case_deleted": False}
            assert joiner in [m["practice_id"] for m in join["case"]["members"]]
            assert await setup.fetchval("SELECT count(*) FROM practice_cases") == 1
            left = await setup.fetch("SELECT practice_id FROM practice_case_members")
            assert [r["practice_id"] for r in left] == [joiner]
    finally:
        for conn in (first, second):
            if conn is not None:
                await conn.close()
        await setup.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
        await setup.close()
