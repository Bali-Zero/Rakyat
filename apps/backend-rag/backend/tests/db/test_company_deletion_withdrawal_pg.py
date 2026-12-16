"""``DELETE /companies/{id}`` ends the company-file confirmations of the company it deletes (473).

The route is called on a real Postgres, on committed rows in the scratch schema of the 473 tests, with
the two foreign keys production has on companies and does not cascade: links and papers. Invented
names only.
"""

from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager

import asyncpg
import pytest
from fastapi import HTTPException

from backend.app.modules.crm.company_router import delete_company
from backend.services.crm.company_file_reuse import confirm_company_reuse
from backend.services.crm.practice_cases import lock_practices
from backend.services.crm.practice_subject_company import set_subject
from backend.tests.db.test_company_file_reuse_473_pg import (
    DEED,
    NIB,
    WHO,
    Race,
    W,
    _lock_practice,
    _subject_job,
    _url,
    build,
    company,
    confirm,
    link,
    paper,
    practice,
    rows,
    slot,
    slot_row,
)

ADMIN = {"email": WHO, "role": "admin"}
GONE = 999999


async def prod_keys(conn: asyncpg.Connection) -> None:
    for table in ("client_company_links", "company_documents"):
        key = f"{table}_company_id_fkey"
        await conn.execute(f"ALTER TABLE {table} DROP CONSTRAINT {key}")
        await conn.execute(
            f"ALTER TABLE {table} ADD CONSTRAINT {key} "
            "FOREIGN KEY (company_id) REFERENCES companies(id)"
        )


@pytest.fixture
async def w(monkeypatch):
    conn = await asyncpg.connect(_url())
    schema = f"zz_company_delete_{os.getpid()}"
    try:
        world = await build(conn, monkeypatch, schema)
        await prod_keys(conn)
        yield world
    finally:
        await conn.execute("RESET search_path")
        await conn.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        await conn.close()


async def delete(conn: asyncpg.Connection, company_id: int) -> dict:
    class Pool:
        @asynccontextmanager
        async def acquire(self):
            yield conn

    return await delete_company(request=None, company_id=company_id, db=Pool(), current_user=ADMIN)


async def empty_file(conn: asyncpg.Connection, company_id: int) -> None:
    """What staff must do before a company can be deleted: its papers and client links go."""
    await conn.execute("DELETE FROM company_documents WHERE company_id = $1", company_id)
    await conn.execute("DELETE FROM client_company_links WHERE company_id = $1", company_id)


async def exists(conn: asyncpg.Connection, company_id: int) -> bool:
    return bool(await conn.fetchval("SELECT 1 FROM companies WHERE id = $1", company_id))


async def subject(w: W) -> int | None:
    return await w.conn.fetchval(
        "SELECT company_id FROM practice_subject_company WHERE practice_id = $1", w.p
    )


async def status(w: W, slot_id: int) -> str:
    return (await slot_row(w.conn, slot_id))["status"]


@pytest.mark.asyncio
async def test_deleting_the_subject_company_puts_the_confirmed_slot_back_to_pending(w) -> None:
    await confirm(w, w.nib_a)
    await empty_file(w.conn, w.a)
    assert await delete(w.conn, w.a) == {"message": "Company deleted successfully"}
    assert await status(w, w.slot_nib) == "pending"
    withdrawn = await rows(w.conn, "withdrawn")
    assert [(r["practice_id"], r["company_id"]) for r in withdrawn] == [(w.p, w.a)]
    assert [r["decided_by"] for r in withdrawn] == ["subject_change"]
    assert await subject(w) is None
    assert not await exists(w.conn, w.a)


@pytest.mark.asyncio
async def test_a_slot_that_holds_a_file_by_now_stays_as_it_is(w) -> None:
    await confirm(w, w.nib_a)
    doc = await w.conn.fetchval("INSERT INTO documents (status) VALUES ('active') RETURNING id")
    await w.conn.execute(
        "UPDATE practice_required_documents SET status = 'uploaded', uploaded_file_id = $2 "
        "WHERE id = $1",
        w.slot_nib,
        doc,
    )
    before = await slot_row(w.conn, w.slot_nib)
    await empty_file(w.conn, w.a)
    await delete(w.conn, w.a)
    assert await slot_row(w.conn, w.slot_nib) == before
    assert len(await rows(w.conn, "withdrawn")) == 1


@pytest.mark.asyncio
async def test_a_company_nobody_confirmed_is_deleted_and_nothing_is_written(w) -> None:
    await confirm(w, w.nib_a)
    # an orphan of an earlier deletion: another company's, with no subject left on its practice
    await w.conn.execute(
        "UPDATE practice_company_document_reuse_decisions SET company_id = $1", GONE
    )
    await w.conn.execute("DELETE FROM practice_subject_company")
    b = await company(w.conn, "Zz Beta")
    await delete(w.conn, b)
    assert not await exists(w.conn, b)
    assert len(await rows(w.conn)) == 1
    assert await status(w, w.slot_nib) == "verified"


@pytest.mark.asyncio
@pytest.mark.parametrize("left", ["company_documents", "client_company_links"])
async def test_a_deletion_refused_by_a_foreign_key_withdraws_nothing(w, left) -> None:
    await confirm(w, w.nib_a)
    other = "client_company_links" if left == "company_documents" else "company_documents"
    await w.conn.execute(f"DELETE FROM {other} WHERE company_id = $1", w.a)
    with pytest.raises(asyncpg.ForeignKeyViolationError):
        await delete(w.conn, w.a)
    assert await rows(w.conn, "withdrawn") == []
    assert await status(w, w.slot_nib) == "verified"
    assert await subject(w) == w.a
    assert await exists(w.conn, w.a)


@pytest.mark.asyncio
async def test_an_unknown_company_is_404_and_nothing_is_written(w) -> None:
    await confirm(w, w.nib_a)
    await w.conn.execute(
        "UPDATE practice_company_document_reuse_decisions SET company_id = $1", GONE
    )
    with pytest.raises(HTTPException) as caught:
        await delete(w.conn, GONE)
    assert (caught.value.status_code, caught.value.detail) == (404, "Company not found")
    assert len(await rows(w.conn)) == 1
    assert await status(w, w.slot_nib) == "verified"


@pytest.mark.asyncio
async def test_the_confirmation_of_the_current_subject_survives(w) -> None:
    """A subject row edited by hand leaves A's confirmation unended under subject B."""
    await confirm(w, w.nib_a)
    b = await company(w.conn, "Zz Beta")
    await link(w.conn, b)
    await w.conn.execute("UPDATE practice_subject_company SET company_id = $1", b)
    await confirm(w, await paper(w.conn, b, "akta_pendirian"), company_id=b, key=DEED)
    other = await practice(w.conn, w.typ)
    await slot(w.conn, other, NIB)
    await empty_file(w.conn, w.a)
    await delete(w.conn, w.a)
    assert await status(w, w.slot_nib) == "pending"
    assert await status(w, w.slot_deed) == "verified"
    assert [r["company_id"] for r in await rows(w.conn, "withdrawn")] == [w.a]
    assert await subject(w) == b


@pytest.mark.asyncio
async def test_a_practice_whose_confirmation_already_ended_is_not_locked(w) -> None:
    await confirm(w, w.nib_a)
    b = await company(w.conn, "Zz Beta")
    await link(w.conn, b)
    await set_subject(w.conn, w.p, b, WHO)
    await empty_file(w.conn, w.a)
    path = await w.conn.fetchval("SHOW search_path")
    other = await asyncpg.connect(_url())
    try:
        await other.execute(f"SET search_path TO {path}")
        async with w.conn.transaction():
            await w.conn.execute("SELECT id FROM practices WHERE id = $1 FOR UPDATE", w.p)
            await asyncio.wait_for(delete(other, w.a), 5)
    finally:
        await other.close()
    assert not await exists(w.conn, w.a)


@pytest.mark.asyncio
async def test_a_deletion_waits_its_turn_behind_a_change_of_subject(monkeypatch) -> None:
    async with Race(monkeypatch) as r:
        await prod_keys(r.setup)
        await confirm(r.w, r.w.nib_a)
        await empty_file(r.setup, r.w.a)

        async def deletion(conn):
            return await delete(conn, r.w.a)

        outcomes = await r.run(_lock_practice(r), _subject_job(r, r.b), deletion)
        assert [o for o in outcomes if isinstance(o, BaseException)] == []
        assert len(await rows(r.setup, "withdrawn")) == 1
        assert await subject(r.w) == r.b
        assert await status(r.w, r.w.slot_nib) == "pending"
        assert not await exists(r.setup, r.w.a)


@pytest.mark.asyncio
async def test_a_deletion_locks_its_practices_in_ascending_id(monkeypatch) -> None:
    async with Race(monkeypatch) as r:
        await prod_keys(r.setup)
        await confirm(r.w, r.w.nib_a)
        other = await practice(r.setup, r.w.typ)
        await r.setup.execute(
            "INSERT INTO practice_subject_company (practice_id, company_id, set_by) "
            "VALUES ($1, $2, $3)",
            other,
            r.w.a,
            WHO,
        )
        other_slot = await slot(r.setup, other, NIB)
        await confirm_company_reuse(r.setup, other, NIB, r.w.a, r.w.nib_a, None, WHO)
        await empty_file(r.setup, r.w.a)
        assert r.w.p < other

        async def writer(conn):
            async with conn.transaction():
                await lock_practices(conn, [r.w.p, other])

        async def deletion(conn):
            return await delete(conn, r.w.a)

        # the writer is first in line for the lower practice: a deletion that took the higher one
        # before asking for it would deadlock with the writer
        outcomes = await r.run(_lock_practice(r), writer, deletion)
        assert [o for o in outcomes if isinstance(o, BaseException)] == []
        assert [x["practice_id"] for x in await rows(r.setup, "withdrawn")] == [r.w.p, other]
        assert await status(r.w, r.w.slot_nib) == "pending"
        assert (await slot_row(r.setup, other_slot))["status"] == "pending"
        assert not await exists(r.setup, r.w.a)
