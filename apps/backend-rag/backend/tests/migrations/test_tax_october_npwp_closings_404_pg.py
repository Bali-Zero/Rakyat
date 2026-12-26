"""Migration 404 opens the two October 2026 NPWP closings in Final delivery (real Postgres).

Same disposable schema and helpers as the 403 test module (imported, not copied); 404's own seed is added on top.
Synthetic emails only. The two rows are read from the migration itself.
"""

from __future__ import annotations

import asyncio
import json
import re
from datetime import UTC, date, datetime
from pathlib import Path

import asyncpg
import pytest
from fastapi import BackgroundTasks

from backend.app.services.hr import delivery_bonus as bonus
from backend.db.migration_base import extract_dependencies, split_migration_sql
from backend.services.crm import practice_delivery as service
from backend.services.invoicing.invoice_company import link_lock_key
from backend.tests.db.test_kita_document_delivery_pg import final_file, pool  # noqa: F401
from backend.tests.migrations.test_tax_october_processes_403_pg import (
    CHILDREN,
    FILE_403,
    OPENED,
    _email,
    _forward,
    _prepare,
    _seed,
    _state,
)

pytestmark = pytest.mark.integration

FILE_404 = (
    Path(__file__).resolve().parents[2]
    / "db"
    / "migrations_v2"
    / "404_tax_october_2026_npwp_closings.sql"
)
KEY4 = "manual-tax:2026-10:close:%"
CODE = "tax_close_pma_company"


def _batch() -> list[list]:
    text = FILE_404.read_text(encoding="utf-8")
    return json.loads(
        re.search(r"batch CONSTANT jsonb := '(\[.*?\])'::jsonb;", text, re.S).group(1)
    )


BATCH = _batch()
LINKS = json.loads(
    re.search(
        r"links CONSTANT jsonb := '(\[.*?\])'::jsonb;", FILE_404.read_text(encoding="utf-8"), re.S
    ).group(1)
)
MARKER = "Commissioner per the company deed; linked by migration 404 (owner order 2026-11-30)"
NEW_CLIENT, NEW_COMPANY = LINKS[0][0], LINKS[0][1]
FILES = {"403": FILE_403, "404": FILE_404}


def _split(number: str) -> tuple[str, str]:
    forward, rollback = split_migration_sql(FILES[number].read_text(encoding="utf-8"))
    assert rollback
    return forward, rollback


async def _seed4(conn) -> None:
    """403's seed (members, employees, types, rates) plus the closing type, its rate and 404's clients."""
    await _seed(conn)
    await conn.execute(
        """ALTER TABLE clients ADD COLUMN IF NOT EXISTS deleted_at timestamptz;
        ALTER TABLE client_company_links
            ADD COLUMN role text, ADD COLUMN ownership_percentage numeric, ADD COLUMN status text,
            ADD COLUMN notes text, ADD UNIQUE (client_id, company_id)"""
    )
    await conn.execute(
        "INSERT INTO practice_types(id,code,name,category) VALUES(90,$1,'Close PMA company','tax')",
        CODE,
    )
    await conn.execute(
        "INSERT INTO hr_bonus_rates(practice_type_code,is_active,effective_from,amount_idr)"
        " VALUES($1,true,'2026-11-01',100000) ON CONFLICT (practice_type_code) DO UPDATE"
        " SET is_active=true, effective_from='2026-11-01', effective_to=NULL, amount_idr=100000",
        CODE,
    )
    for client_id, company_id, *_ in BATCH:
        await conn.execute("INSERT INTO clients VALUES($1) ON CONFLICT DO NOTHING", client_id)
        await conn.execute("INSERT INTO companies VALUES($1) ON CONFLICT DO NOTHING", company_id)
        if [client_id, company_id] != [
            NEW_CLIENT,
            NEW_COMPANY,
        ]:  # that link is the one the block creates
            await conn.execute(
                "INSERT INTO client_company_links(company_id,client_id) VALUES($1,$2)",
                company_id,
                client_id,
            )


async def _rows(conn, pattern: str = KEY4) -> list[asyncpg.Record]:
    return await conn.fetch(
        "SELECT p.*, pt.code FROM practices p JOIN practice_types pt ON pt.id=p.practice_type_id"
        " WHERE p.source_idempotency_key LIKE $1 ORDER BY p.client_id",
        pattern,
    )


async def _ready(conn) -> list[asyncpg.Record]:
    await _prepare(conn)
    await _seed4(conn)
    await _forward(conn, _split("404")[0])
    return await _rows(conn)


@pytest.mark.asyncio
async def test_1_an_empty_database_inserts_nothing_and_passes(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _prepare(conn)
        notices = await _forward(conn, _split("404")[0])
        assert await _rows(conn) == []
        assert await conn.fetchval("SELECT count(*) FROM practices") == 2  # the fixture's own two
    assert any("none of the 2 clients exists" in n for n in notices)


@pytest.mark.asyncio
async def test_2_the_two_rows_have_the_shape_and_a_second_run_adds_nothing(pool) -> None:  # noqa: F811
    assert len(BATCH) == 2
    async with pool.acquire() as conn:
        rows = await _ready(conn)
        assert len(rows) == 2
        by_client = {row[0]: row for row in BATCH}
        for r in rows:
            client_id, company_id, code, member, fee = by_client[r["client_id"]]
            assert (r["code"], r["status"], r["priority"], r["payment_status"]) == (
                CODE, "on_process", "normal", "paid",
            )  # fmt: skip
            assert float(r["quoted_price"]) == fee and r["actual_price"] is None
            assert r["paid_amount"] == 0 and r["created_by"] is None
            assert r["assigned_to"] == _email(member)
            assert r["notes"] == "NPWP closing, October 2026"
            assert r["start_date"] == date(2026, 11, 30)
            assert r["created_at"] == OPENED and r["inquiry_date"] == OPENED
            assert r["invoice_company_id"] == company_id
            assert (
                r["source_idempotency_key"] == f"manual-tax:2026-10:close:{client_id}:{company_id}"
            )
            meta = json.loads(r["metadata"]) if isinstance(r["metadata"], str) else r["metadata"]
            assert meta["manual_tax_process"]["fiscal_month"] == "2026-10"
            assert meta["manual_tax_process"]["migration"] == 404
        literal = {  # written out here, not derived from the migration's batch
            523: (2631, 6_000_000, "4db68732-1f66-420e-93f7-cedcad404779"),
            12289: (1587, 6_000_000, "5d63fe86-4b88-4ee0-be9b-18bf5996ee91"),
        }
        assert {r["client_id"] for r in rows} == set(literal)
        for r in rows:
            company, fee, member = literal[r["client_id"]]
            assert (r["code"], r["invoice_company_id"], float(r["quoted_price"])) == (
                "tax_close_pma_company", company, fee,
            )  # fmt: skip
            assert r["assigned_to"] == _email(member)
        for table in ("invoices", "practice_status_log", "activity_log", "hr_bonus_ledger"):
            assert await conn.fetchval(f"SELECT count(*) FROM {table}") == 0, table
        again = await _forward(conn, _split("404")[0])
        assert len(await _rows(conn)) == 2
        assert any("0 of 2 practices inserted" in n for n in again)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "broken",
    [
        "DELETE FROM client_company_links WHERE client_id = {c}",
        "DELETE FROM companies WHERE id = {k}",
        "UPDATE practice_types SET is_active = false WHERE code = '{t}'",
        "UPDATE team_members SET active = false WHERE id = '{m}'",
        "UPDATE team_members SET department = 'setup' WHERE id = '{m}'",
        "UPDATE team_members SET email = ' ' WHERE id = '{m}'",
        "DELETE FROM clients WHERE id = {c}",
    ],
)
async def test_3_one_broken_precondition_raises_and_inserts_nothing(pool, broken) -> None:  # noqa: F811
    c, k, t, m, _ = BATCH[0]
    async with pool.acquire() as conn:
        await _prepare(conn)
        await _seed4(conn)
        if broken.startswith("DELETE FROM companies"):
            await conn.execute("DELETE FROM client_company_links WHERE company_id = $1", k)
        await conn.execute(broken.format(c=c, k=k, t=t, m=m))
        with pytest.raises(asyncpg.RaiseError, match="nothing inserted"):
            await _forward(conn, _split("404")[0])
        assert await _rows(conn) == []


@pytest.mark.asyncio
async def test_3d_a_row_that_cannot_be_inserted_raises_and_leaves_nothing(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _prepare(conn)
        await _seed4(conn)
        await conn.execute(
            f"""CREATE FUNCTION skip_one() RETURNS trigger LANGUAGE plpgsql AS $$
                BEGIN IF NEW.client_id = {BATCH[-1][0]} THEN RETURN NULL; END IF; RETURN NEW; END $$;
                CREATE TRIGGER skip_one BEFORE INSERT ON practices
                    FOR EACH ROW EXECUTE FUNCTION skip_one()"""
        )
        with pytest.raises(asyncpg.RaiseError, match="only 1 of 2"):
            await _forward(conn, _split("404")[0])
        assert await _rows(conn) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("client_id", [523, 12289])
async def test_4_the_first_proof_completes_and_books_the_receipt_with_no_invoice(
    pool, client_id
) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        row = next(r for r in await _ready(conn) if r["client_id"] == client_id)
    user = {"email": row["assigned_to"], "role": "consultant"}
    opened = await _state(pool, row["id"], user)
    assert len(opened["slots"]) == 1  # the tax closure asks for the tax confirmation only
    assert opened["status"] == "on_process" and opened["proof_ready"] is False
    done = await service.upload(
        pool, row["id"], opened["slots"][0]["key"], user, final_file("deed"), BackgroundTasks()
    )
    assert done["status"] == "completed"
    async with pool.acquire() as conn:
        events = await conn.fetch(
            "SELECT event_kind FROM hr_delivery_bonus_events WHERE practice_id=$1", row["id"]
        )
        assert [e["event_kind"] for e in events] == ["service_delivered"]
        assert (
            await conn.fetchval(
                "SELECT count(*) FROM hr_bonus_ledger WHERE practice_id=$1", row["id"]
            )
            == 1
        )
        assert await conn.fetchval("SELECT count(*) FROM invoices") == 0


@pytest.mark.asyncio
async def test_4b_the_stored_award_month_follows_the_opening_date(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        rows = await _ready(conn)
        cases = [
            (rows[0], datetime(2026, 12, 2, 4, tzinfo=UTC), "2026-11"),
            (rows[1], datetime(2026, 12, 6, 4, tzinfo=UTC), "2026-12"),
        ]
        for row, instant, month in cases:
            async with conn.transaction():
                await conn.execute("UPDATE practices SET status='completed' WHERE id=$1", row["id"])
                await conn.fetchrow("SELECT id FROM practices WHERE id=$1 FOR UPDATE", row["id"])
                await bonus.record_delivery_bonus(
                    conn, row["id"], row["code"], row["assigned_to"], "service_delivered",
                    earned_at=instant,
                )  # fmt: skip
            stored = await conn.fetchrow(
                """SELECT to_char(e.awarded_at AT TIME ZONE 'Asia/Makassar','YYYY-MM') AS event_month,
                          to_char(l.awarded_at AT TIME ZONE 'Asia/Makassar','YYYY-MM') AS ledger_month,
                          l.id AS ledger_id
                   FROM hr_delivery_bonus_events e LEFT JOIN hr_bonus_ledger l ON l.practice_id=e.practice_id
                   WHERE e.practice_id=$1""",
                row["id"],
            )
            assert stored["ledger_id"] is not None
            assert (stored["event_month"], stored["ledger_month"]) == (month, month)


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", sorted(CHILDREN))
async def test_5_a_row_with_only_one_child_record_survives_the_rollback(pool, kind) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        plain, guarded = await _ready(conn)
        await conn.execute("ALTER TABLE hr_bonus_ledger DISABLE TRIGGER USER")
        await conn.execute(CHILDREN[kind], guarded["id"], guarded["code"])
        await conn.execute(_split("404")[1])
        assert [r["id"] for r in await _rows(conn)] == [guarded["id"]], kind
        assert plain["id"] not in [r["id"] for r in await _rows(conn)]


@pytest.mark.asyncio
@pytest.mark.parametrize("number", ["403", "404"])
async def test_5b_a_row_that_differs_only_by_its_status_survives_its_rollback(pool, number) -> None:  # noqa: F811
    """No child record at all: the status guard alone keeps the row (pinned for each migration's rollback)."""
    async with pool.acquire() as conn:
        await _prepare(conn)
        await _seed4(conn)
        await _forward(conn, _split(number)[0])
        pattern = "manual-tax:2026-10:%" if number == "403" else KEY4
        rows = [
            r
            for r in await _rows(conn, pattern)
            if number == "404" or ":close:" not in r["source_idempotency_key"]
        ]
        plain, other = rows[0], rows[1]
        await conn.execute("UPDATE practices SET status='cancelled' WHERE id=$1", other["id"])
        await conn.execute(_split(number)[1])
        left = [r["id"] for r in await _rows(conn, pattern)]
        assert left == [other["id"]]
        assert plain["id"] not in left


@pytest.mark.asyncio
async def test_5d_a_waiver_in_flight_survives_the_rollback(pool) -> None:  # noqa: F811
    """The writer holds the practice and inserts a slot; the rollback must wait for it and then keep the row."""
    async with pool.acquire() as setup_conn:
        target = (await _ready(setup_conn))[0]
    holder, rolling = await pool.acquire(), await pool.acquire()
    tx = holder.transaction()
    task = None
    try:
        await tx.start()
        await holder.fetchrow("SELECT id FROM practices WHERE id=$1 FOR UPDATE", target["id"])
        await holder.execute(CHILDREN["slot"], target["id"], target["code"])
        backend = await rolling.fetchval("SELECT pg_backend_pid()")
        task = asyncio.create_task(rolling.execute(_split("404")[1]))
        for _ in range(200):  # bounded: the rollback is blocked on the practice row lock
            waiting = await pool.fetchval(
                "SELECT wait_event_type FROM pg_stat_activity WHERE pid=$1", backend
            )
            if waiting == "Lock":
                break
            await asyncio.sleep(0.05)
        else:
            pytest.fail("the rollback never waited on the practice lock")
        await tx.commit()
        await asyncio.wait_for(task, 10)
    finally:
        if task is not None and not task.done():
            task.cancel()
        await pool.release(holder)
        await pool.release(rolling)
    async with pool.acquire() as conn:
        assert [r["id"] for r in await _rows(conn)] == [target["id"]]
        assert (
            await conn.fetchval(
                "SELECT count(*) FROM practice_delivery_slots WHERE practice_id=$1", target["id"]
            )
            == 1
        )


async def _link(conn, client_id: int = NEW_CLIENT, company_id: int = NEW_COMPANY):
    return await conn.fetchrow(
        "SELECT to_jsonb(k) AS j, k.* FROM client_company_links k WHERE client_id=$1 AND company_id=$2",
        client_id,
        company_id,
    )


@pytest.mark.asyncio
async def test_7a_the_missing_link_is_created_with_role_percentage_status_and_marker(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _prepare(conn)
        await _seed4(conn)
        assert await _link(conn) is None
        await _forward(conn, _split("404")[0])
        link = await _link(conn)
        assert (link["role"], float(link["ownership_percentage"]), link["status"], link["notes"]) == (
            "commissioner", 50.0, "active", MARKER,
        )  # fmt: skip
        assert (await _rows(conn))[1]["client_id"] == NEW_CLIENT


@pytest.mark.asyncio
async def test_7b_an_existing_link_of_any_status_is_left_byte_identical(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _prepare(conn)
        await _seed4(conn)
        await conn.execute(
            "INSERT INTO client_company_links(company_id,client_id,role,ownership_percentage,status,notes)"
            " VALUES($1,$2,'director',10,'inactive','kept')",
            NEW_COMPANY,
            NEW_CLIENT,
        )
        before = (await _link(conn))["j"]
        await _forward(conn, _split("404")[0])
        assert (await _link(conn))["j"] == before
        assert len(await _rows(conn)) == 2


@pytest.mark.asyncio
async def test_7c_a_soft_deleted_client_raises_and_leaves_no_practice_and_no_link(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _prepare(conn)
        await _seed4(conn)
        await conn.execute("UPDATE clients SET deleted_at = now() WHERE id=$1", NEW_CLIENT)
        with pytest.raises(asyncpg.RaiseError, match="client missing or deleted"):
            await _forward(conn, _split("404")[0])
        assert await _rows(conn) == [] and await _link(conn) is None


@pytest.mark.asyncio
async def test_7d_a_later_validation_failing_leaves_no_link_behind(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _prepare(conn)
        await _seed4(conn)
        await conn.execute("UPDATE team_members SET active=false WHERE id=$1", BATCH[-1][3])
        with pytest.raises(asyncpg.RaiseError, match="nothing inserted"):
            await _forward(conn, _split("404")[0])
        assert await _rows(conn) == [] and await _link(conn) is None


@pytest.mark.asyncio
async def test_7e_a_second_run_adds_neither_a_practice_nor_a_link(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _ready(conn)
        links = await conn.fetchval("SELECT count(*) FROM client_company_links")
        await _forward(conn, _split("404")[0])
        assert len(await _rows(conn)) == 2
        assert await conn.fetchval("SELECT count(*) FROM client_company_links") == links


@pytest.mark.asyncio
async def test_8_the_rollback_removes_the_practices_and_never_the_link(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _ready(conn)
        before = (await _link(conn))["j"]
        await conn.execute(_split("404")[1])
        assert await _rows(conn) == []
        assert (await _link(conn))["j"] == before


@pytest.mark.asyncio
async def test_9a_the_block_waits_for_the_link_lock_the_product_writers_take(pool) -> None:  # noqa: F811
    async with pool.acquire() as setup_conn:
        await _prepare(setup_conn)
        await _seed4(setup_conn)
    holder, runner = await pool.acquire(), await pool.acquire()
    tx = holder.transaction()
    task = None
    try:
        await tx.start()
        await holder.execute(
            "SELECT pg_advisory_xact_lock(hashtext($1))", link_lock_key(NEW_CLIENT, NEW_COMPANY)
        )
        backend = await runner.fetchval("SELECT pg_backend_pid()")
        task = asyncio.create_task(runner.execute(_split("404")[0]))
        for _ in range(200):  # bounded
            waiting = await pool.fetchrow(
                "SELECT wait_event_type, wait_event FROM pg_stat_activity WHERE pid=$1", backend
            )
            if (waiting["wait_event_type"], waiting["wait_event"]) == ("Lock", "advisory"):
                break
            await asyncio.sleep(0.05)
        else:
            pytest.fail("the migration never waited on the link advisory lock")
        await tx.commit()
        await asyncio.wait_for(task, 10)
    finally:
        if task is not None and not task.done():
            task.cancel()
        await pool.release(holder)
        await pool.release(runner)
    async with pool.acquire() as conn:
        assert len(await _rows(conn)) == 2
        assert (await _link(conn))["notes"] == MARKER


def test_9b_the_lock_key_in_the_sql_is_the_one_link_lock_key_builds() -> None:
    text = FILE_404.read_text(encoding="utf-8")
    found = re.search(
        r"pg_advisory_xact_lock\(hashtext\('([^']+)' \|\| r\.client_id \|\| '([^']*)' \|\| r\.company_id\)\)",
        text,
    )
    assert found, "the advisory lock call of the link INSERT is missing"
    assert f"{found.group(1)}1{found.group(2)}2" == link_lock_key(1, 2)


@pytest.mark.asyncio
async def test_5c_each_rollback_leaves_the_rows_of_the_other_migration(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _prepare(conn)
        await _seed4(conn)
        await _forward(conn, _split("403")[0])
        await _forward(conn, _split("404")[0])
        assert len(await _rows(conn, "manual-tax:2026-10:%")) == 25
        await conn.execute(_split("404")[1])
        left = await _rows(conn, "manual-tax:2026-10:%")
        assert len(left) == 23 and all(":close:" not in r["source_idempotency_key"] for r in left)
        await _forward(conn, _split("404")[0])
        await conn.execute(_split("403")[1])
        left = await _rows(conn, "manual-tax:2026-10:%")
        assert len(left) == 2 and all(":close:" in r["source_idempotency_key"] for r in left)


def test_6_the_runner_sees_the_dependency_and_the_rollback_marker() -> None:
    assert extract_dependencies(FILE_404.read_text(encoding="utf-8")) == [403]
    forward, rollback = _split("404")
    assert "DELETE FROM practices" not in forward and "DELETE FROM practices" in rollback
