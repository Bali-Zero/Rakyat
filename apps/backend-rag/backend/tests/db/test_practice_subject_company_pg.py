"""The subject company of a practice (D3c-a) on a real Postgres: migration 428 executed in a scratch schema
first on the search path, inside the rolled-back transaction, and the service that reads and writes it.
Two writers on one practice are the last case: it needs committed rows, so it builds its own scratch schema,
commits it and drops it when it ends.

The clients, practices, companies and links are scratch tables with only the columns the service reads.
Nothing here touches the public tables. A refusal is proved three ways: it is the one code, it issued no
write statement at all (a spy on the connection, so a rollback cannot hide a write), and the rows of the
table are the same afterwards. Invented names only.
"""

from __future__ import annotations

import asyncio
import os
import re
from datetime import date
from pathlib import Path
from typing import Any

import asyncpg
import pytest

from backend.services.crm.practice_subject_company import (
    SubjectRefused,
    clear_subject,
    set_subject,
    subject_of_practice,
)
from backend.tests.db.required_slots_ddl import PAPERS_DDL, SLOTS_DDL

MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "db"
    / "migrations_v2"
    / "428_practice_subject_company.sql"
).read_text(encoding="utf-8")
FORWARD = MIGRATION.split("-- === ROLLBACK ===")[0]
FORWARD += (
    (
        Path(__file__).resolve().parents[2]
        / "db"
        / "migrations_v2"
        / "473_company_document_reuse.sql"
    )
    .read_text(encoding="utf-8")
    .split("-- === ROLLBACK ===")[0]
)
SCHEMA = "zz_subject_service"
CONC_SCHEMA = "zz_subject_conc"
ME = "me@example.test"
PEER = "peer@example.test"
DDL = """
CREATE TABLE clients (id serial PRIMARY KEY);
CREATE TABLE companies (id serial PRIMARY KEY, company_name text);
CREATE TABLE client_company_links (
    id serial PRIMARY KEY,
    client_id integer NOT NULL REFERENCES clients(id),
    company_id integer NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    role text,
    status text,
    end_date date
);
CREATE TABLE practices (
    id serial PRIMARY KEY,
    client_id integer REFERENCES clients(id),
    status varchar(50) NOT NULL DEFAULT 'in_progress',
    created_by varchar(255),
    assigned_to varchar(255),
    invoice_company_id integer REFERENCES companies(id)
);
INSERT INTO clients DEFAULT VALUES;
INSERT INTO clients DEFAULT VALUES;
INSERT INTO clients DEFAULT VALUES;
CREATE TABLE practice_periods (
    id bigserial PRIMARY KEY,
    practice_id integer NOT NULL REFERENCES practices(id) ON DELETE CASCADE,
    company_id integer NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    released_at timestamptz
);
"""
WRITE = re.compile(r"^\s*(insert|update|delete)\b", re.IGNORECASE)


class Spy:
    """The connection, recording every statement that writes."""

    def __init__(self, conn: asyncpg.Connection) -> None:
        self._conn = conn
        self.writes: list[str] = []

    def __getattr__(self, name: str) -> Any:
        return getattr(self._conn, name)

    def _note(self, sql: str) -> None:
        if WRITE.match(sql):
            self.writes.append(sql)

    async def execute(self, sql: str, *args: Any) -> Any:
        self._note(sql)
        return await self._conn.execute(sql, *args)

    async def fetch(self, sql: str, *args: Any) -> Any:
        self._note(sql)
        return await self._conn.fetch(sql, *args)

    async def fetchrow(self, sql: str, *args: Any) -> Any:
        self._note(sql)
        return await self._conn.fetchrow(sql, *args)

    async def fetchval(self, sql: str, *args: Any) -> Any:
        self._note(sql)
        return await self._conn.fetchval(sql, *args)


async def _world(conn: asyncpg.Connection) -> None:
    await conn.execute(f"CREATE SCHEMA {SCHEMA}")
    await conn.execute(f"SET LOCAL search_path TO {SCHEMA}, public")
    await conn.execute(DDL + SLOTS_DDL + PAPERS_DDL)
    await conn.execute(FORWARD)


async def _co(conn: asyncpg.Connection, name: str = "Example Co") -> int:
    return await conn.fetchval(
        "INSERT INTO companies (company_name) VALUES ($1) RETURNING id", name
    )


async def _link(
    conn: asyncpg.Connection,
    company: int,
    client: int = 1,
    *,
    role: str | None = "owner",
    status: str | None = None,
    end_date: date | None = None,
) -> int:
    return await conn.fetchval(
        "INSERT INTO client_company_links (client_id, company_id, role, status, end_date) "
        "VALUES ($1, $2, $3, $4, $5) RETURNING id",
        client,
        company,
        role,
        status,
        end_date,
    )


async def _p(
    conn: asyncpg.Connection,
    client: int | None = 1,
    *,
    status: str = "in_progress",
    invoice_company: int | None = None,
) -> int:
    return await conn.fetchval(
        "INSERT INTO practices (client_id, status, created_by, assigned_to, invoice_company_id) "
        "VALUES ($1, $2, $3, $3, $4) RETURNING id",
        client,
        status,
        ME,
        invoice_company,
    )


async def _snapshot(conn: asyncpg.Connection) -> list[tuple]:
    return [
        tuple(r.values())
        for r in await conn.fetch("SELECT * FROM practice_subject_company ORDER BY practice_id")
    ]


MESSAGES = {
    "practice_not_found": "Practice not found",
    "practice_closed": "This practice is closed: its subject company cannot be changed.",
    "company_not_found": "Company not found",
    "company_not_linked": "This company is not linked to the client of this practice.",
}


async def _refusal(conn: asyncpg.Connection, call, *args: Any) -> str:
    """The code of the refusal, whose message is the one the page shows; a refusal issues no write
    statement and leaves the rows as they were."""
    before = await _snapshot(conn)
    spy = Spy(conn)
    with pytest.raises(SubjectRefused) as info:
        await call(spy, *args)
    assert spy.writes == []
    assert await _snapshot(conn) == before
    assert info.value.message == MESSAGES[info.value.code]
    return info.value.code


def _ids(read: dict) -> list[int]:
    return [c["company_id"] for c in read["candidates"]]


# ------------------------------------------------------------------ 6. the read


@pytest.mark.asyncio
async def test_a_practice_without_a_subject_lists_the_active_links_of_its_client_in_order(
    db_tx,
) -> None:
    await _world(db_tx)
    zeta, alpha, beta = (
        await _co(db_tx, "Zeta Co"),
        await _co(db_tx, "Alpha Co"),
        await _co(db_tx, "Beta Co"),
    )
    twin_low, twin_high = await _co(db_tx, "Alpha Co"), await _co(db_tx, "Alpha Co")
    explicit, inactive, ended, other = (
        await _co(db_tx, "Explicit Co"),
        await _co(db_tx, "Inactive Co"),
        await _co(db_tx, "Ended Co"),
        await _co(db_tx, "Other Co"),
    )
    twice = await _co(db_tx, "Twice Co")
    await _link(db_tx, zeta, role="director")
    await _link(db_tx, alpha, role="owner")
    await _link(db_tx, beta, role=None)
    await _link(db_tx, twin_high)
    await _link(db_tx, twin_low)
    await _link(db_tx, explicit, status="active")
    await _link(db_tx, inactive, status="inactive")
    await _link(db_tx, ended, end_date=date(2020, 1, 1))
    await _link(db_tx, other, client=2)
    await _link(db_tx, twice, role="first")
    await _link(db_tx, twice, role="second")
    await _link(db_tx, twice, status="inactive", role="third")
    practice = await _p(db_tx)
    read = await subject_of_practice(db_tx, practice)
    assert read["subject"] is None
    ordered = sorted([alpha, twin_low, twin_high])
    assert _ids(read) == [*ordered, beta, explicit, twice, zeta]
    assert not {inactive, ended, other} & set(_ids(read))
    assert len(_ids(read)) == len(set(_ids(read)))
    by_id = {c["company_id"]: c for c in read["candidates"]}
    assert by_id[twice] == {
        "company_id": twice,
        "company_name": "Twice Co",
        "role": "first",
        "is_subject": False,
    }
    assert by_id[beta]["role"] is None
    assert by_id[zeta]["role"] == "director"
    assert all(c["is_subject"] is False for c in read["candidates"])


@pytest.mark.asyncio
async def test_unknown_practice_is_none_and_a_practice_without_a_client_has_no_candidates(
    db_tx,
) -> None:
    await _world(db_tx)
    practice = await _p(db_tx, client=None)
    assert await subject_of_practice(db_tx, practice + 1000) is None
    assert await subject_of_practice(db_tx, practice) == {"subject": None, "candidates": []}


@pytest.mark.asyncio
async def test_the_read_of_a_closed_practice_is_never_refused(db_tx) -> None:
    await _world(db_tx)
    company = await _co(db_tx)
    await _link(db_tx, company)
    done, cancelled = await _p(db_tx, status="completed"), await _p(db_tx, status="Cancelled")
    for practice in (done, cancelled):
        assert _ids(await subject_of_practice(db_tx, practice)) == [company]


# ------------------------------------------------------------------ 7. set and replace


@pytest.mark.asyncio
async def test_set_reads_back_the_name_the_link_the_actor_and_the_time(db_tx) -> None:
    await _world(db_tx)
    first, second = await _co(db_tx, "First Co"), await _co(db_tx, "Second Co")
    await _link(db_tx, first)
    await _link(db_tx, second, role="director")
    practice = await _p(db_tx)
    read = await set_subject(db_tx, practice, first, ME)
    subject = read["subject"]
    assert subject["company_id"] == first and subject["company_name"] == "First Co"
    assert subject["linked"] is True and subject["set_by"] == ME
    assert isinstance(subject["set_at"], str)
    assert (
        subject["set_at"]
        == (await db_tx.fetchval("SELECT set_at FROM practice_subject_company")).isoformat()
    )
    assert [(c["company_id"], c["is_subject"]) for c in read["candidates"]] == [
        (first, True),
        (second, False),
    ]
    assert read == await subject_of_practice(db_tx, practice)


@pytest.mark.asyncio
async def test_replace_keeps_one_row_with_the_new_company_and_the_new_actor(db_tx) -> None:
    await _world(db_tx)
    first, second = await _co(db_tx, "First Co"), await _co(db_tx, "Second Co")
    await _link(db_tx, first)
    await _link(db_tx, second)
    practice = await _p(db_tx)
    await set_subject(db_tx, practice, first, ME)
    read = await set_subject(db_tx, practice, second, PEER)
    assert read["subject"]["company_id"] == second and read["subject"]["set_by"] == PEER
    assert [(c["company_id"], c["is_subject"]) for c in read["candidates"]] == [
        (first, False),
        (second, True),
    ]
    assert await db_tx.fetchval("SELECT count(*) FROM practice_subject_company") == 1


@pytest.mark.asyncio
async def test_setting_the_same_company_again_is_not_an_error_and_refreshes_actor_and_time(
    db_tx,
) -> None:
    await _world(db_tx)
    company = await _co(db_tx)
    await _link(db_tx, company)
    practice = await _p(db_tx)
    await set_subject(db_tx, practice, company, ME)
    await db_tx.execute("UPDATE practice_subject_company SET set_at = '2020-01-01T00:00:00+00'")
    read = await set_subject(db_tx, practice, company, PEER)
    assert read["subject"]["set_by"] == PEER
    assert read["subject"]["set_at"] > "2021"
    assert await db_tx.fetchval("SELECT count(*) FROM practice_subject_company") == 1


# ------------------------------------------------------------------ 8. clear


@pytest.mark.asyncio
async def test_clear_removes_the_row_and_clearing_twice_is_not_an_error(db_tx) -> None:
    await _world(db_tx)
    company = await _co(db_tx)
    await _link(db_tx, company)
    practice = await _p(db_tx)
    await set_subject(db_tx, practice, company, ME)
    expected = {
        "subject": None,
        "candidates": [
            {
                "company_id": company,
                "company_name": "Example Co",
                "role": "owner",
                "is_subject": False,
            }
        ],
    }
    assert await clear_subject(db_tx, practice) == expected
    assert await db_tx.fetchval("SELECT count(*) FROM practice_subject_company") == 0
    assert await clear_subject(db_tx, practice) == expected
    assert await subject_of_practice(db_tx, practice) == expected


@pytest.mark.asyncio
async def test_clear_touches_only_the_row_of_its_practice(db_tx) -> None:
    await _world(db_tx)
    company = await _co(db_tx)
    await _link(db_tx, company)
    one, two = await _p(db_tx), await _p(db_tx)
    await set_subject(db_tx, one, company, ME)
    await set_subject(db_tx, two, company, ME)
    await clear_subject(db_tx, one)
    assert [r[0] for r in await _snapshot(db_tx)] == [two]


# ------------------------------------------------------------------ 9. refusals write nothing


@pytest.mark.asyncio
async def test_each_refusal_has_its_code_and_writes_nothing(db_tx) -> None:
    await _world(db_tx)
    mine = await _co(db_tx, "Mine Co")
    others_only = await _co(db_tx, "Others Co")
    inactive_only = await _co(db_tx, "Inactive Co")
    ended_only = await _co(db_tx, "Ended Co")
    await _link(db_tx, mine)
    await _link(db_tx, others_only, client=2)
    await _link(db_tx, inactive_only, status="inactive")
    await _link(db_tx, ended_only, end_date=date(2020, 1, 1))
    practice = await _p(db_tx)
    done, cancelled = await _p(db_tx, status="completed"), await _p(db_tx, status="Cancelled")
    await set_subject(db_tx, practice, mine, ME)
    await db_tx.execute(
        "INSERT INTO practice_subject_company (practice_id, company_id, set_by) VALUES ($1, $2, $3), ($4, $2, $3)",
        done,
        mine,
        ME,
        cancelled,
    )
    gone = practice + 1000
    missing = mine + 1000

    assert await _refusal(db_tx, set_subject, gone, mine, ME) == "practice_not_found"
    assert await _refusal(db_tx, set_subject, gone, missing, ME) == "practice_not_found"
    assert await _refusal(db_tx, clear_subject, gone) == "practice_not_found"
    assert await _refusal(db_tx, set_subject, done, mine, ME) == "practice_closed"
    assert await _refusal(db_tx, set_subject, cancelled, mine, ME) == "practice_closed"
    assert await _refusal(db_tx, set_subject, done, missing, ME) == "practice_closed"
    assert await _refusal(db_tx, clear_subject, done) == "practice_closed"
    assert await _refusal(db_tx, clear_subject, cancelled) == "practice_closed"
    assert await _refusal(db_tx, set_subject, practice, missing, ME) == "company_not_found"
    assert await _refusal(db_tx, set_subject, practice, others_only, ME) == "company_not_linked"
    assert await _refusal(db_tx, set_subject, practice, inactive_only, ME) == "company_not_linked"
    assert await _refusal(db_tx, set_subject, practice, ended_only, ME) == "company_not_linked"


@pytest.mark.asyncio
async def test_a_practice_without_a_client_cannot_be_given_a_subject(db_tx) -> None:
    await _world(db_tx)
    company = await _co(db_tx)
    await _link(db_tx, company)
    practice = await _p(db_tx, client=None)
    assert await _refusal(db_tx, set_subject, practice, company, ME) == "company_not_linked"


# ------------------------------------------------------------------ 10. a link that ends later


@pytest.mark.asyncio
async def test_a_subject_whose_link_goes_inactive_stays_and_is_shown_unlinked(db_tx) -> None:
    await _world(db_tx)
    company, other = await _co(db_tx, "Kept Co"), await _co(db_tx, "Other Co")
    link = await _link(db_tx, company)
    await _link(db_tx, other)
    practice = await _p(db_tx)
    await set_subject(db_tx, practice, company, ME)
    await db_tx.execute("UPDATE client_company_links SET status = 'inactive' WHERE id = $1", link)
    read = await subject_of_practice(db_tx, practice)
    assert read["subject"]["company_id"] == company and read["subject"]["linked"] is False
    assert read["subject"]["company_name"] == "Kept Co"
    assert _ids(read) == [other]
    assert await db_tx.fetchval("SELECT count(*) FROM practice_subject_company") == 1
    await db_tx.execute(
        "UPDATE client_company_links SET status = 'active', end_date = '2020-01-01' WHERE id = $1",
        link,
    )
    read = await subject_of_practice(db_tx, practice)
    assert read["subject"]["linked"] is False and _ids(read) == [other]


@pytest.mark.asyncio
async def test_a_link_of_another_client_does_not_make_the_subject_linked(db_tx) -> None:
    await _world(db_tx)
    company = await _co(db_tx)
    link = await _link(db_tx, company)
    practice = await _p(db_tx)
    await set_subject(db_tx, practice, company, ME)
    await _link(db_tx, company, client=2)
    await db_tx.execute(
        "UPDATE client_company_links SET end_date = '2020-01-01' WHERE id = $1", link
    )
    assert (await subject_of_practice(db_tx, practice))["subject"]["linked"] is False


# ------------------------------------------------------------------ 11. not the invoice company


@pytest.mark.asyncio
async def test_the_invoice_company_is_never_touched_and_can_differ_from_the_subject(db_tx) -> None:
    await _world(db_tx)
    payer, subject, spare = (
        await _co(db_tx, "Payer Co"),
        await _co(db_tx, "Subject Co"),
        await _co(db_tx, "Spare Co"),
    )
    await _link(db_tx, subject)
    await _link(db_tx, spare)
    practice = await _p(db_tx, invoice_company=payer)
    other = await _p(db_tx)

    async def invoices() -> list[tuple]:
        return [
            tuple(r.values())
            for r in await db_tx.fetch("SELECT id, invoice_company_id FROM practices ORDER BY id")
        ]

    before = await invoices()
    read = await set_subject(db_tx, practice, subject, ME)
    assert read["subject"]["company_id"] == subject and payer not in _ids(read)
    assert await invoices() == before
    await set_subject(db_tx, practice, spare, ME)
    assert await invoices() == before
    await clear_subject(db_tx, practice)
    assert await invoices() == before
    assert before == [(practice, payer), (other, None)]


@pytest.mark.asyncio
async def test_a_company_that_is_only_the_invoice_company_is_not_a_candidate_nor_allowed(
    db_tx,
) -> None:
    await _world(db_tx)
    payer = await _co(db_tx, "Payer Co")
    practice = await _p(db_tx, invoice_company=payer)
    assert (await subject_of_practice(db_tx, practice))["candidates"] == []
    assert await _refusal(db_tx, set_subject, practice, payer, ME) == "company_not_linked"


# ------------------------------------------------------------------ 12. cascades


@pytest.mark.asyncio
async def test_deleting_the_practice_removes_the_row_and_deleting_the_company_removes_the_row(
    db_tx,
) -> None:
    await _world(db_tx)
    keep, drop = await _co(db_tx, "Keep Co"), await _co(db_tx, "Drop Co")
    await _link(db_tx, keep)
    await _link(db_tx, drop)
    p1, p2 = await _p(db_tx), await _p(db_tx)
    await set_subject(db_tx, p1, keep, ME)
    await set_subject(db_tx, p2, drop, ME)
    await db_tx.execute("DELETE FROM practices WHERE id = $1", p1)
    assert [r[0] for r in await _snapshot(db_tx)] == [p2]
    assert await db_tx.fetchval("SELECT count(*) FROM companies") == 2
    await db_tx.execute("DELETE FROM companies WHERE id = $1", drop)
    assert await _snapshot(db_tx) == []
    assert await db_tx.fetchval("SELECT count(*) FROM practices WHERE id = $1", p2) == 1


# ------------------------------------------------------------------ 13. two writers


def _url() -> str:
    return os.environ.get(
        "TEST_DATABASE_URL", "postgresql://nuzantara@localhost:5432/nuzantara_test"
    )


async def _connect() -> asyncpg.Connection:
    conn = await asyncpg.connect(_url())
    await conn.execute(f"SET search_path TO {CONC_SCHEMA}, public")
    return conn


async def _blocked_on_for_update(setup: asyncpg.Connection, pids: list[int], tasks: list) -> None:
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


async def _write(conn: asyncpg.Connection, practice: int, company: int, actor: str) -> dict:
    async with conn.transaction():
        return await set_subject(conn, practice, company, actor)


@pytest.mark.asyncio
async def test_two_sessions_setting_two_companies_leave_one_row_with_the_second_writers() -> None:
    setup = await asyncpg.connect(_url())
    first = second = None
    holder = None
    tasks: list = []
    try:
        await setup.execute(f"DROP SCHEMA IF EXISTS {CONC_SCHEMA} CASCADE")
        await setup.execute(f"CREATE SCHEMA {CONC_SCHEMA}")
        await setup.execute(f"SET search_path TO {CONC_SCHEMA}, public")
        await setup.execute(DDL + SLOTS_DDL + PAPERS_DDL)
        await setup.execute(FORWARD)
        one, two = await _co(setup, "One Co"), await _co(setup, "Two Co")
        await _link(setup, one)
        await _link(setup, two)
        practice = await _p(setup)
        first, second = await _connect(), await _connect()

        holder = setup.transaction()
        await holder.start()
        await setup.fetchval("SELECT id FROM practices WHERE id = $1 FOR UPDATE", practice)
        tasks.append(asyncio.create_task(_write(first, practice, one, ME)))
        await _blocked_on_for_update(setup, [first.get_server_pid()], tasks)
        tasks.append(asyncio.create_task(_write(second, practice, two, PEER)))
        await _blocked_on_for_update(
            setup, [first.get_server_pid(), second.get_server_pid()], tasks
        )
        await holder.commit()
        holder = None
        outcomes = await asyncio.gather(*tasks, return_exceptions=True)

        assert all(isinstance(o, dict) for o in outcomes), outcomes
        rows = await setup.fetch(
            "SELECT practice_id, company_id, set_by FROM practice_subject_company"
        )
        assert [(r["practice_id"], r["company_id"], r["set_by"]) for r in rows] == [
            (practice, two, PEER)
        ]
    finally:
        if holder is not None:
            await holder.rollback()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        for conn in (first, second):
            if conn is not None:
                await conn.close()
        await setup.execute(f"DROP SCHEMA IF EXISTS {CONC_SCHEMA} CASCADE")
        await setup.close()
