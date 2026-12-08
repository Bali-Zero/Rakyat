"""Migration 469 (the decisions on a company's recurring duty, B3-3) executed on a real Postgres: migrations 428 and
468 forward in a scratch schema first on the search path, inside the rolled-back transaction, then 469 itself.
The table, its checks and keys, the latest-decision index, the guarded grant, the refusals, the cascade, the
rollback half and a second forward. Invented names only; nothing public is touched.
"""

from __future__ import annotations

import uuid
from pathlib import Path

import asyncpg
import pytest

from backend.db.migration_base import split_migration_sql

BACKEND = Path(__file__).resolve().parents[2]
MIGRATIONS = BACKEND / "db" / "migrations_v2"
SQL_469 = (MIGRATIONS / "469_company_duty_decisions.sql").read_text(encoding="utf-8")
FORWARD, ROLLBACK = split_migration_sql(SQL_469)
FORWARDS_BEFORE = tuple(
    split_migration_sql((MIGRATIONS / name).read_text(encoding="utf-8"))[0]
    for name in ("428_practice_subject_company.sql", "468_practice_periods.sql")
)
SCHEMA = "zz_decisions_469"
DDL = """
CREATE TABLE practice_types (id serial PRIMARY KEY, code varchar UNIQUE, category text);
CREATE TABLE service_groups (key varchar(40) PRIMARY KEY, label text NOT NULL);
CREATE TABLE service_group_members (
    group_key varchar(40) NOT NULL REFERENCES service_groups(key),
    practice_type_id integer NOT NULL REFERENCES practice_types(id),
    PRIMARY KEY (group_key, practice_type_id)
);
CREATE TABLE clients (id serial PRIMARY KEY);
CREATE TABLE companies (id serial PRIMARY KEY, company_name text);
CREATE TABLE practices (
    id serial PRIMARY KEY,
    practice_type_id integer REFERENCES practice_types(id),
    client_id integer REFERENCES clients(id),
    status varchar(50) NOT NULL DEFAULT 'in_progress',
    created_by varchar(255),
    assigned_to varchar(255),
    invoice_company_id integer REFERENCES companies(id),
    metadata jsonb NOT NULL DEFAULT '{}'
);
INSERT INTO service_groups (key, label) VALUES
    ('monthly_tax', 'Monthly tax'), ('investment_report', 'Investment activity report (LKPM)'),
    ('annual_company_tax', 'Annual company tax');
"""
INSERT = (
    "INSERT INTO company_duty_decisions (company_id, duty_key, period_key, decision, reason, decided_by, request_id) "
    "VALUES ($1, $2, $3, $4, $5, 'me@example.test', $6)"
)


async def _world(conn: asyncpg.Connection, *, forward: bool = True) -> int:
    await conn.execute(f"CREATE SCHEMA {SCHEMA}")
    await conn.execute(f"SET LOCAL search_path TO {SCHEMA}, public")
    await conn.execute(DDL)
    for sql in FORWARDS_BEFORE:
        await conn.execute(sql)
    if forward:
        await conn.execute(FORWARD)
    return await conn.fetchval(
        "INSERT INTO companies (company_name) VALUES ('Test Company A') RETURNING id"
    )


async def _refused(conn: asyncpg.Connection, exc: type[Exception], *args) -> None:
    await conn.execute("SAVEPOINT attempt")
    with pytest.raises(exc):
        await conn.execute(INSERT, *args)
    await conn.execute("ROLLBACK TO SAVEPOINT attempt")


async def _count(conn: asyncpg.Connection) -> int:
    return await conn.fetchval("SELECT count(*) FROM company_duty_decisions")


def test_the_migration_is_numbered_469_after_468_and_leaves_existing_tables_alone() -> None:
    assert SQL_469.startswith("-- depends: 468\n")
    code = "\n".join(line for line in FORWARD.splitlines() if not line.lstrip().startswith("--"))
    assert "ALTER TABLE" not in code.upper()
    undo = [
        line
        for line in ROLLBACK.splitlines()
        if line.strip() and not line.lstrip().startswith("--")
    ]
    assert undo == ["DROP TABLE company_duty_decisions;"]


@pytest.mark.asyncio
async def test_the_table_its_columns_and_its_keys(db_tx) -> None:
    await _world(db_tx)
    columns = {
        r["column_name"]: (r["data_type"], r["is_nullable"])
        for r in await db_tx.fetch(
            "SELECT column_name, data_type, is_nullable FROM information_schema.columns "
            "WHERE table_schema = $1 AND table_name = 'company_duty_decisions'",
            SCHEMA,
        )
    }
    assert columns == {
        "id": ("bigint", "NO"),
        "company_id": ("integer", "NO"),
        "duty_key": ("character varying", "NO"),
        "period_key": ("text", "NO"),
        "decision": ("text", "NO"),
        "reason": ("text", "NO"),
        "request_id": ("uuid", "YES"),
        "decided_by": ("text", "NO"),
        "decided_at": ("timestamp with time zone", "NO"),
    }
    kinds = [
        r["contype"]
        for r in await db_tx.fetch(
            "SELECT contype::text AS contype FROM pg_constraint WHERE conrelid = 'company_duty_decisions'::regclass ORDER BY 1"
        )
    ]
    assert kinds == ["c", "c", "c", "f", "f", "p", "u"]
    foreign = {
        r["conkey_name"]: (r["target"], r["confdeltype"])
        for r in await db_tx.fetch(
            "SELECT a.attname AS conkey_name, c.confrelid::regclass::text AS target, c.confdeltype::text AS confdeltype "
            "FROM pg_constraint c JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY (c.conkey) "
            "WHERE c.conrelid = 'company_duty_decisions'::regclass AND c.contype = 'f'"
        )
    }
    assert foreign == {
        "company_id": ("companies", "c"),  # ON DELETE CASCADE
        "duty_key": ("duty_kinds", "a"),  # no action
    }


@pytest.mark.asyncio
async def test_the_latest_decision_index_has_its_column_order_and_its_descending_flags(
    db_tx,
) -> None:
    await _world(db_tx)
    indexes = {
        r["indexname"]: r["indexdef"]
        for r in await db_tx.fetch(
            "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = $1 AND tablename = 'company_duty_decisions'",
            SCHEMA,
        )
    }
    assert sorted(indexes) == [
        "company_duty_decisions_latest",
        "company_duty_decisions_pkey",
        "company_duty_decisions_request_id_key",
    ]
    assert indexes["company_duty_decisions_latest"].endswith(
        "USING btree (company_id, duty_key, decided_at DESC, id DESC)"
    )


@pytest.mark.asyncio
async def test_the_grant_is_guarded_and_read_only_consumers_see_the_table(db_tx) -> None:
    assert "IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nuzantara_readonly')" in FORWARD
    assert "GRANT SELECT ON TABLE company_duty_decisions TO nuzantara_readonly" in FORWARD
    await _world(db_tx)  # runs without the grant failing, whether or not the role exists here
    if await db_tx.fetchval("SELECT 1 FROM pg_roles WHERE rolname = 'nuzantara_readonly'"):
        assert await db_tx.fetchval(
            "SELECT has_table_privilege('nuzantara_readonly', 'company_duty_decisions', 'SELECT')"
        )


@pytest.mark.asyncio
async def test_a_good_row_is_accepted_and_every_bad_one_is_refused(db_tx) -> None:
    company = await _world(db_tx)
    good = (company, "monthly_tax", "2026-12", "not_needed", "no activity")
    await db_tx.execute(INSERT, *good, uuid.uuid4())
    for key in ("2026-Q1", "FY2026"):
        await db_tx.execute(INSERT, company, "investment_report", key, "stop_from", "closing", None)
    assert await _count(db_tx) == 3
    row = await db_tx.fetchrow(
        "SELECT decided_at, request_id FROM company_duty_decisions ORDER BY id LIMIT 1"
    )
    assert row["decided_at"] is not None and row["request_id"] is not None
    for bad in ("2026-13", "2026-00", "2026-Q5", "FY26", "2026", "", "2026-11 "):
        await _refused(
            db_tx, asyncpg.CheckViolationError, company, "monthly_tax", bad, "resume", "x", None
        )
    await _refused(
        db_tx, asyncpg.CheckViolationError, company, "monthly_tax", "2026-12", "pause", "x", None
    )
    for blank in ("", "   "):
        await _refused(
            db_tx,
            asyncpg.CheckViolationError,
            company,
            "monthly_tax",
            "2026-12",
            "resume",
            blank,
            None,
        )
    await _refused(
        db_tx,
        asyncpg.ForeignKeyViolationError,
        company,
        "no_such_duty",
        "2026-12",
        "resume",
        "x",
        None,
    )
    await _refused(
        db_tx,
        asyncpg.ForeignKeyViolationError,
        company + 999,
        "monthly_tax",
        "2026-12",
        "resume",
        "x",
        None,
    )
    assert await _count(db_tx) == 3


@pytest.mark.asyncio
async def test_a_replayed_request_id_is_refused_and_null_ids_are_not_unique(db_tx) -> None:
    company = await _world(db_tx)
    request_id = uuid.uuid4()
    await db_tx.execute(
        INSERT, company, "monthly_tax", "2026-11", "not_needed", "first", request_id
    )
    await _refused(
        db_tx,
        asyncpg.UniqueViolationError,
        company,
        "monthly_tax",
        "2026-12",
        "not_needed",
        "again",
        request_id,
    )
    for _ in range(2):  # two rows with no request id are fine
        await db_tx.execute(INSERT, company, "monthly_tax", "2026-10", "not_needed", "twice", None)
    assert await _count(db_tx) == 3


@pytest.mark.asyncio
async def test_deleting_the_company_deletes_its_decisions_and_the_duty_cannot_be_dropped_from_under_them(
    db_tx,
) -> None:
    company = await _world(db_tx)
    other = await db_tx.fetchval(
        "INSERT INTO companies (company_name) VALUES ('Test Company B') RETURNING id"
    )
    await db_tx.execute(INSERT, company, "monthly_tax", "2026-11", "not_needed", "x", None)
    await db_tx.execute(INSERT, other, "monthly_tax", "2026-11", "not_needed", "x", None)
    await db_tx.execute("DELETE FROM companies WHERE id = $1", company)
    assert await db_tx.fetchval("SELECT array_agg(company_id) FROM company_duty_decisions") == [
        other
    ]
    await db_tx.execute("SAVEPOINT attempt")
    with pytest.raises(asyncpg.DependentObjectsStillExistError):
        await db_tx.execute("DROP TABLE duty_kinds")  # 468's rollback needs 469's first
    await db_tx.execute("ROLLBACK TO SAVEPOINT attempt")


@pytest.mark.asyncio
async def test_the_rollback_drops_the_table_only_and_a_second_forward_works(db_tx) -> None:
    company = await _world(db_tx)
    await db_tx.execute(INSERT, company, "monthly_tax", "2026-11", "not_needed", "x", None)
    await db_tx.execute(ROLLBACK)
    # schema-qualified: the migrated public schema is also on the search path and has the real table
    assert await db_tx.fetchval(
        "SELECT to_regclass($1) IS NULL", f"{SCHEMA}.company_duty_decisions"
    )
    for table in ("duty_kinds", "duty_claimers", "practice_periods"):
        assert await db_tx.fetchval("SELECT to_regclass($1) IS NOT NULL", f"{SCHEMA}.{table}")
    await db_tx.execute(FORWARD)
    assert await _count(db_tx) == 0
