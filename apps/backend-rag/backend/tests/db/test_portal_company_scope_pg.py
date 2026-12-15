"""B2-5: the company page of the portal lists the practices of its own company, on a CI-built database (the real
tables and constraints). Every name is invented."""

from __future__ import annotations

import json
from datetime import date

import asyncpg
import pytest
import pytest_asyncio

from backend.services.portal.portal_service import PortalService
from backend.tests.db.conftest import _DEFAULT_DB_URL as _DB_URL

CTX = {"email": "person.one@example.test"}


class Pool:
    def __init__(self, conn):
        self.conn = conn

    def acquire(self):
        return self

    async def __aenter__(self):
        return self.conn

    async def __aexit__(self, *args):
        pass


def svc(conn) -> PortalService:
    return PortalService(Pool(conn))


@pytest_asyncio.fixture
async def world(db_tx):
    """Production has practices.client_visible; the CI-built schema lacks it, so it is added to the throwaway
    database outside the rolled-back transaction."""
    admin = await asyncpg.connect(_DB_URL)
    try:
        await admin.execute(
            "ALTER TABLE practices ADD COLUMN IF NOT EXISTS client_visible BOOLEAN DEFAULT TRUE"
        )
    finally:
        await admin.close()
    return db_tx


async def client(c, name) -> int:
    return await c.fetchval("INSERT INTO clients (full_name) VALUES ($1) RETURNING id", name)


async def company(c, name) -> int:
    return await c.fetchval(
        "INSERT INTO companies (company_name, company_type, status, custom_fields) "
        "VALUES ($1, 'PT PMA', 'active', $2::jsonb) RETURNING id",
        name,
        json.dumps({}),
    )


async def link(c, client_id, company_id, end_date=None) -> None:
    await c.execute(
        "INSERT INTO client_company_links (client_id, company_id, status, end_date, is_primary) "
        "VALUES ($1, $2, 'active', $3, false)",
        client_id,
        company_id,
        end_date,
    )


async def practice(c, client_id, subject=None, visible=True) -> int:
    pid = await c.fetchval(
        "INSERT INTO practices (client_id, practice_type_id, status, client_visible) "
        "VALUES ($1, (SELECT id FROM practice_types WHERE category = 'company' ORDER BY id LIMIT 1), "
        "'in_progress', $2) RETURNING id",
        client_id,
        visible,
    )
    if subject is not None:
        await set_subject(c, pid, subject)
    return pid


async def set_subject(c, practice_id, company_id) -> None:
    await c.execute(
        "INSERT INTO practice_subject_company (practice_id, company_id, set_by) VALUES ($1, $2, 'zz@example.test') "
        "ON CONFLICT (practice_id) DO UPDATE SET company_id = EXCLUDED.company_id",
        practice_id,
        company_id,
    )


async def document(
    c, client_id, practice_id, name, *, archived=False, visible=True, deleted=False
) -> int:
    return await c.fetchval(
        "INSERT INTO documents (client_id, practice_id, document_type, file_name, is_archived, client_visible, "
        "deleted_at, file_url) VALUES ($1, $2, 'permit', $3, $4, $5, "
        "CASE WHEN $6 THEN now() ELSE NULL END, 'https://files.example.test/x') RETURNING id",
        client_id,
        practice_id,
        name,
        archived,
        visible,
        deleted,
    )


async def page(c, client_id, company_id) -> dict:
    return await svc(c).get_company_detail(
        client_id, company_id, current_user={"client_id": client_id, **CTX}
    )


def licenses(result) -> dict[int, bool]:
    return {row["id"]: row["tied_to_company"] for row in result["licenses"]}


def doc_names(result) -> set[str]:
    return {row["name"] for row in result["documents"]}


@pytest.mark.asyncio
async def test_each_company_page_lists_its_own_practices_and_the_untied_ones(world):
    c = world
    one, two = await client(c, "Test Client One"), await client(c, "Test Client Two")
    a, b = await company(c, "PT Alpha Example"), await company(c, "PT Beta Example")
    for cl, co in ((one, a), (one, b), (two, a)):
        await link(c, cl, co)
    p1 = await practice(c, one, subject=a)
    p2 = await practice(c, one, subject=b)
    p3 = await practice(c, one)
    p4 = await practice(c, one, subject=a, visible=False)
    p5 = await practice(c, two, subject=a)

    assert licenses(await page(c, one, a)) == {p1: True, p3: False}
    assert licenses(await page(c, one, b)) == {p2: True, p3: False}
    assert licenses(await page(c, two, a)) == {p5: True}
    assert p4 not in licenses(await page(c, one, a))


@pytest.mark.asyncio
async def test_documents_follow_the_scope_and_keep_their_own_visibility(world):
    c = world
    one = await client(c, "Test Client One")
    a, b = await company(c, "PT Alpha Example"), await company(c, "PT Beta Example")
    await link(c, one, a)
    await link(c, one, b)
    p1 = await practice(c, one, subject=a)
    p2 = await practice(c, one, subject=b)
    p3 = await practice(c, one)
    await document(c, one, p1, "p1-visible.pdf")
    await document(c, one, p1, "p1-hidden.pdf", visible=False)
    await document(c, one, p1, "p1-archived.pdf", archived=True)
    await document(c, one, p1, "p1-deleted.pdf", deleted=True)
    await document(c, one, p2, "p2-visible.pdf")
    await document(c, one, p3, "p3-visible.pdf")
    await document(c, one, p3, "p3-hidden.pdf", visible=False)

    assert doc_names(await page(c, one, a)) == {"p1-visible.pdf", "p3-visible.pdf"}
    assert doc_names(await page(c, one, b)) == {"p2-visible.pdf", "p3-visible.pdf"}


@pytest.mark.asyncio
async def test_an_ended_link_still_refuses_the_page(world):
    c = world
    one = await client(c, "Test Client One")
    a = await company(c, "PT Alpha Example")
    await link(c, one, a, end_date=date(2026, 1, 1))
    await practice(c, one, subject=a)

    with pytest.raises(ValueError):
        await page(c, one, a)


@pytest.mark.asyncio
async def test_changing_the_subject_moves_the_practice_between_pages(world):
    c = world
    one = await client(c, "Test Client One")
    a, b = await company(c, "PT Alpha Example"), await company(c, "PT Beta Example")
    await link(c, one, a)
    await link(c, one, b)
    p1 = await practice(c, one, subject=a)
    assert licenses(await page(c, one, a)) == {p1: True}
    assert licenses(await page(c, one, b)) == {}

    await set_subject(c, p1, b)

    assert licenses(await page(c, one, a)) == {}
    assert licenses(await page(c, one, b)) == {p1: True}


async def practice_with_status(c, client_id, status, visible=True) -> int:
    pid = await practice(c, client_id, visible=visible)
    await c.execute("UPDATE practices SET status = $2 WHERE id = $1", pid, status)
    return pid


LISTED = ("completed", "on_process", None)
LEFT_OUT = ("cancelled", "canceled", " Cancelled ", "rejected", "REJECTED")


async def one_practice_per_status(c) -> tuple[int, int, set[int]]:
    one = await client(c, "Test Client One")
    a = await company(c, "PT Alpha Example")
    await link(c, one, a)
    # practices.status is nullable in production (migration 310) and NOT NULL in the CI-built schema.
    await c.execute("ALTER TABLE practices ALTER COLUMN status DROP NOT NULL")
    listed = {await practice_with_status(c, one, status) for status in LISTED}
    for status in LEFT_OUT:
        await practice_with_status(c, one, status)
    return one, a, listed


@pytest.mark.asyncio
async def test_cancelled_and_rejected_practices_are_not_licenses(world):
    c = world
    one, a, listed = await one_practice_per_status(c)

    assert set(licenses(await page(c, one, a))) == listed


@pytest.mark.asyncio
async def test_a_paper_of_a_cancelled_practice_is_still_listed_as_a_document(world):
    c = world
    one = await client(c, "Test Client One")
    a = await company(c, "PT Alpha Example")
    await link(c, one, a)
    cancelled = await practice_with_status(c, one, "cancelled")
    live = await practice_with_status(c, one, "on_process")
    await document(c, one, cancelled, "cancelled-paper.pdf")
    await document(c, one, live, "live-paper.pdf")

    result = await page(c, one, a)

    assert set(licenses(result)) == {live}
    assert doc_names(result) == {"cancelled-paper.pdf", "live-paper.pdf"}


@pytest.mark.asyncio
async def test_a_practice_with_no_visibility_flag_is_listed_and_a_hidden_one_is_not(world):
    c = world
    one = await client(c, "Test Client One")
    a = await company(c, "PT Alpha Example")
    await link(c, one, a)
    unset = await practice(c, one, visible=None)
    await practice(c, one, visible=False)

    assert set(licenses(await page(c, one, a))) == {unset}


class SavepointConn:
    """A failed statement aborts a PostgreSQL transaction. The service reads in autocommit and goes on after
    the undefined column, so each read gets its own savepoint inside the test's rolled-back transaction."""

    def __init__(self, conn):
        self.conn = conn
        self.answered: list[str] = []

    async def _run(self, method, sql, *args):
        async with self.conn.transaction():
            result = await getattr(self.conn, method)(sql, *args)
        self.answered.append(sql)
        return result

    async def fetch(self, sql, *args):
        return await self._run("fetch", sql, *args)

    async def fetchrow(self, sql, *args):
        return await self._run("fetchrow", sql, *args)


@pytest.mark.asyncio
async def test_without_the_visibility_column_the_fallback_keeps_the_scope_and_status_rule(world):
    c = world
    one, a, listed = await one_practice_per_status(c)
    b = await company(c, "PT Beta Example")
    await link(c, one, b)
    await practice(c, one, subject=b)
    await c.execute("ALTER TABLE practices DROP COLUMN client_visible")
    conn = SavepointConn(c)

    assert set(licenses(await page(conn, one, a))) == listed

    (query,) = [sql for sql in conn.answered if "p.completion_date" in sql]
    assert "client_visible" not in query
