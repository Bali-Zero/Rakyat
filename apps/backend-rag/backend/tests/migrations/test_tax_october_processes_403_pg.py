"""Migration 403 opens the tax team's October 2026 monthly processes in Final delivery (real Postgres).

Runs on the delivery suite's disposable schema (real 310, 383-393 migrations, the real delivery service); this file
adds the columns and tables 403 reads. Synthetic emails only. The 23 rows are read from the migration itself.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, date, datetime
from pathlib import Path

import asyncpg
import pytest
from fastapi import BackgroundTasks

from backend.app.services.hr.delivery_bonus import payroll_award_date
from backend.db.migration_base import extract_dependencies, split_migration_sql
from backend.services.crm import practice_delivery as service
from backend.tests.db.test_kita_document_delivery_pg import final_file, pool  # noqa: F401

pytestmark = pytest.mark.integration

FILE_403 = (
    Path(__file__).resolve().parents[2]
    / "db"
    / "migrations_v2"
    / "403_tax_october_2026_processes.sql"
)
KEY = "manual-tax:2026-10:%"
OPENED = datetime(2026, 11, 30, 10, 15, tzinfo=UTC)  # 18:15 Bali


def _batch() -> list[list]:
    text = FILE_403.read_text(encoding="utf-8")
    return json.loads(
        re.search(r"batch CONSTANT jsonb := '(\[.*?\])'::jsonb;", text, re.S).group(1)
    )


BATCH = _batch()
MEMBERS = sorted({row[3] for row in BATCH})
CODES = sorted({row[2] for row in BATCH})


def _email(member_id: str) -> str:
    return f"tax-{MEMBERS.index(member_id)}@example.test"


def _parts() -> tuple[str, str]:
    forward, rollback = split_migration_sql(FILE_403.read_text(encoding="utf-8"))
    assert rollback
    return forward, rollback


async def _prepare(conn) -> None:
    """The columns and tables 403 reads or writes, on top of the delivery fixture's practices."""
    await conn.execute(
        """
        CREATE SEQUENCE practice_ids START 1000;
        ALTER TABLE practices ALTER COLUMN id SET DEFAULT nextval('practice_ids'),
            ADD COLUMN priority text, ADD COLUMN notes text, ADD COLUMN start_date date,
            ADD COLUMN inquiry_date timestamptz, ADD COLUMN paid_amount numeric DEFAULT 0,
            ADD COLUMN actual_price numeric, ADD COLUMN invoice_company_id int,
            ADD COLUMN source_idempotency_key text, ADD COLUMN metadata jsonb, ADD COLUMN created_by text;
        CREATE UNIQUE INDEX uq_practices_source_idempotency_key ON practices (source_idempotency_key)
            WHERE source_idempotency_key IS NOT NULL;
        ALTER TABLE practice_types ADD COLUMN is_active boolean DEFAULT true;
        ALTER TABLE team_members ADD COLUMN department text;
        CREATE TABLE clients (id int primary key);
        """
    )


async def _seed(conn, *, skip_link: int | None = None) -> None:
    for i, member in enumerate(MEMBERS):
        await conn.execute(
            "INSERT INTO team_members VALUES($1,$2,'consultant',true,'tax')", member, _email(member)
        )
        await conn.execute(
            "INSERT INTO hr_employees VALUES($1,$2,true,'{}'::jsonb)", 10 + i, member
        )
    for i, code in enumerate(CODES):
        await conn.execute(
            "INSERT INTO practice_types(id,code,name,category) VALUES($1,$2,'Monthly tax','tax')",
            30 + i,
            code,
        )
        await conn.execute(
            "INSERT INTO hr_bonus_rates(practice_type_code,is_active,effective_from,amount_idr)"
            " VALUES($1,true,'2026-11-01',100000)",
            code,
        )
    for client_id, company_id, *_ in BATCH:
        await conn.execute("INSERT INTO clients VALUES($1)", client_id)
        await conn.execute("INSERT INTO companies VALUES($1) ON CONFLICT DO NOTHING", company_id)
        if client_id != skip_link:
            await conn.execute(
                "INSERT INTO client_company_links VALUES($1,$2)", company_id, client_id
            )


async def _forward(conn, sql: str | None = None) -> list[str]:
    notices: list[str] = []

    def listen(_c: object, msg: object) -> None:
        notices.append(msg.message)

    conn.add_log_listener(listen)
    try:
        await conn.execute(sql or _parts()[0])
    finally:
        conn.remove_log_listener(listen)
    return notices


async def _rows(conn) -> list[asyncpg.Record]:
    return await conn.fetch(
        "SELECT p.*, pt.code FROM practices p JOIN practice_types pt ON pt.id=p.practice_type_id"
        " WHERE p.source_idempotency_key LIKE $1 ORDER BY p.client_id",
        KEY,
    )


@pytest.mark.asyncio
async def test_1_an_empty_database_inserts_nothing_and_passes(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _prepare(conn)
        notices = await _forward(conn)
        assert await _rows(conn) == []
        assert await conn.fetchval("SELECT count(*) FROM practices") == 2  # the fixture's own two
    assert any("none of the 23 clients exists" in n for n in notices)


@pytest.mark.asyncio
async def test_2_the_23_rows_have_the_shape_and_a_second_run_adds_nothing(pool) -> None:  # noqa: F811
    assert len(BATCH) == 23
    async with pool.acquire() as conn:
        await _prepare(conn)
        await _seed(conn)
        await _forward(conn)
        rows = await _rows(conn)
        assert len(rows) == 23
        by_client = {row[0]: row for row in BATCH}
        for r in rows:
            client_id, company_id, code, member, fee = by_client[r["client_id"]]
            assert (r["code"], r["status"], r["priority"], r["payment_status"]) == (
                code, "on_process", "normal", "paid",
            )  # fmt: skip
            assert float(r["quoted_price"]) == fee and r["actual_price"] is None
            assert r["paid_amount"] == 0 and r["created_by"] is None
            assert r["assigned_to"] == _email(member)
            assert r["notes"] == "Monthly Tax Report October 2026"
            assert r["start_date"] == date(2026, 11, 30)
            assert r["created_at"] == OPENED and r["inquiry_date"] == OPENED
            assert r["invoice_company_id"] == company_id
            assert r["source_idempotency_key"] == f"manual-tax:2026-10:{client_id}:{company_id}"
            meta = json.loads(r["metadata"]) if isinstance(r["metadata"], str) else r["metadata"]
            assert meta["manual_tax_process"]["fiscal_month"] == "2026-10"
            assert meta["manual_tax_process"]["migration"] == 403
        # nothing else moved: no invoice, no status log, no activity, no bonus row
        for table in ("invoices", "practice_status_log", "activity_log", "hr_bonus_ledger"):
            assert await conn.fetchval(f"SELECT count(*) FROM {table}") == 0, table
        again = await _forward(conn)
        assert len(await _rows(conn)) == 23
        assert any("0 of 23 practices inserted" in n for n in again)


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
    c, k, t, m, _ = BATCH[-1]
    async with pool.acquire() as conn:
        await _prepare(conn)
        await _seed(conn)
        if broken.startswith("DELETE FROM companies"):
            await conn.execute("DELETE FROM client_company_links WHERE company_id = $1", k)
        await conn.execute(broken.format(c=c, k=k, t=t, m=m))
        with pytest.raises(asyncpg.RaiseError, match="nothing inserted"):
            await _forward(conn)
        assert await _rows(conn) == []


@pytest.mark.asyncio
async def test_4_the_first_proof_completes_and_books_the_bonus_in_the_right_month(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _prepare(conn)
        await _seed(conn)
        await _forward(conn)
        row = (await _rows(conn))[0]
    user = {"email": row["assigned_to"], "role": "consultant"}
    opened = await _state(pool, row["id"], user)
    slot = opened["slots"][0]["key"]
    assert opened["status"] == "on_process" and opened["proof_ready"] is False
    tasks = BackgroundTasks()
    done = await service.upload(pool, row["id"], slot, user, final_file("monthly-report"), tasks)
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
    # the award month follows created_at (2026-11-30 18:15 Bali) under the proof-grace rule
    wita = payroll_award_date(datetime(2026, 12, 2, 4, tzinfo=UTC), row["created_at"])
    assert wita.isoformat() == "2026-11-30T23:59:59+08:00"
    after = payroll_award_date(datetime(2026, 12, 6, 4, tzinfo=UTC), row["created_at"])
    assert (after.year, after.month, after.day) == (2026, 12, 6)


@pytest.mark.asyncio
async def test_5_the_rollback_removes_untouched_rows_and_keeps_one_with_a_completion(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _prepare(conn)
        await _seed(conn)
        await _forward(conn)
        row = (await _rows(conn))[0]
    user = {"email": row["assigned_to"], "role": "consultant"}
    slot = (await _state(pool, row["id"], user))["slots"][0]["key"]
    await service.upload(
        pool, row["id"], slot, user, final_file("monthly-report"), BackgroundTasks()
    )
    async with pool.acquire() as conn:
        await conn.execute(_parts()[1])
        left = await _rows(conn)
        assert [r["id"] for r in left] == [row["id"]]
        assert left[0]["status"] == "completed"
        assert await conn.fetchval("SELECT count(*) FROM practices WHERE id IN (7, 8)") == 2


async def _state(pool, practice_id: int, user: dict) -> dict:
    async with pool.acquire() as conn:
        return await service.state(conn, await service.practice(conn, practice_id, user), user)


def test_6_the_runner_sees_the_dependency_and_the_rollback_marker() -> None:
    text = FILE_403.read_text(encoding="utf-8")
    assert extract_dependencies(text) == [402]
    forward, rollback = _parts()
    assert "DELETE FROM practices" not in forward and "DELETE FROM practices" in rollback
