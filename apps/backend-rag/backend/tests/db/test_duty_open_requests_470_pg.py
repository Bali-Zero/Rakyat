"""Migration 470 (the desk's openings and the year end a claim was made under, B3-4) executed on a real Postgres.

The first cases read the migrated public schema; the backfill cases run migrations 428 and 468 forward in a scratch
schema first on the search path (inside the rolled-back transaction), insert claims, then run 470 itself, with
``companies.custom_fields`` as jsonb and as json (the SQLModel type). Invented names only.
"""

from __future__ import annotations

import json
from pathlib import Path

import asyncpg
import pytest

from backend.db.migration_base import split_migration_sql
from backend.services.compliance.obligations_register import profile_inputs

BACKEND = Path(__file__).resolve().parents[2]
MIGRATIONS = BACKEND / "db" / "migrations_v2"
SQL_470 = (MIGRATIONS / "470_duty_open_requests.sql").read_text(encoding="utf-8")
FORWARD, ROLLBACK = split_migration_sql(SQL_470)
_BEFORE = tuple(
    split_migration_sql((MIGRATIONS / name).read_text(encoding="utf-8"))
    for name in ("428_practice_subject_company.sql", "468_practice_periods.sql")
)
SCHEMA = "zz_open_requests_470"
DDL = """
CREATE TABLE practice_types (id serial PRIMARY KEY, code varchar UNIQUE, category text);
CREATE TABLE service_groups (key varchar(40) PRIMARY KEY, label text NOT NULL);
CREATE TABLE service_group_members (
    group_key varchar(40) NOT NULL REFERENCES service_groups(key),
    practice_type_id integer NOT NULL REFERENCES practice_types(id),
    PRIMARY KEY (group_key, practice_type_id)
);
CREATE TABLE clients (id serial PRIMARY KEY);
CREATE TABLE companies (id serial PRIMARY KEY, company_name text, custom_fields {kind});
CREATE TABLE practices (
    id serial PRIMARY KEY,
    practice_type_id integer REFERENCES practice_types(id),
    client_id integer REFERENCES clients(id),
    status varchar(50) NOT NULL DEFAULT 'in_progress',
    created_by varchar(255),
    assigned_to varchar(255),
    invoice_company_id integer REFERENCES companies(id),
    metadata jsonb NOT NULL DEFAULT '{{}}'
);
INSERT INTO service_groups (key, label) VALUES
    ('monthly_tax', 'Monthly tax'), ('investment_report', 'Investment activity report (LKPM)'),
    ('annual_company_tax', 'Annual company tax');
"""
CASES = [
    ("{}", False),
    ('{"fiscal_year_end": "03-31"}', False),
    ('{"fiscal_year_end": "02-30"}', False),
    ('{"fiscal_year_end": "3-31"}', False),
    ("null", False),
    ('"{\\"fiscal_year_end\\": \\"03-31\\"}"', True),  # a JSON string that itself encodes an object
]
GOOD = ("01-31", "02-29", "04-30", "12-31")
BAD = ("02-30", "04-31", "13-01", "00-10", "3-31", " 03-31", "03/31", "03-31\n")


async def _scratch(conn: asyncpg.Connection, kind: str = "jsonb") -> None:
    await conn.execute(f"CREATE SCHEMA {SCHEMA}")
    await conn.execute(f"SET LOCAL search_path TO {SCHEMA}, public")
    await conn.execute(DDL.format(kind=kind))
    for forward, _ in _BEFORE:
        await conn.execute(forward)


def test_the_migration_is_numbered_470_after_468() -> None:
    assert SQL_470.startswith("-- depends: 468\n")
    undo = [ln for ln in ROLLBACK.splitlines() if ln.strip() and not ln.lstrip().startswith("--")]
    assert undo == [
        "ALTER TABLE practice_periods DROP COLUMN fiscal_year_end_at_claim;",
        "DROP TABLE duty_open_requests;",
    ]


@pytest.mark.asyncio
async def test_the_table_and_the_column_on_the_migrated_schema(db_tx) -> None:
    columns = {
        r["column_name"]: (r["data_type"], r["is_nullable"])
        for r in await db_tx.fetch(
            "SELECT column_name, data_type, is_nullable FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = 'duty_open_requests'"
        )
    }
    assert columns == {
        "request_id": ("uuid", "NO"),
        "practice_id": ("integer", "NO"),
        "requested_by": ("text", "NO"),
        "requested_at": ("timestamp with time zone", "NO"),
    }
    assert (
        await db_tx.fetchval(
            "SELECT a.attname FROM pg_index i JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY (i.indkey) "
            "WHERE i.indrelid = 'public.duty_open_requests'::regclass AND i.indisprimary"
        )
        == "request_id"
    )
    assert (
        await db_tx.fetchval(
            "SELECT confdeltype::text FROM pg_constraint WHERE conrelid = 'public.duty_open_requests'::regclass "
            "AND contype = 'f' AND confrelid = 'public.practices'::regclass"
        )
        == "c"
    )
    column = await db_tx.fetchrow(
        "SELECT data_type, is_nullable FROM information_schema.columns WHERE table_schema = 'public' "
        "AND table_name = 'practice_periods' AND column_name = 'fiscal_year_end_at_claim'"
    )
    assert (column["data_type"], column["is_nullable"]) == ("text", "YES")


@pytest.mark.asyncio
async def test_the_year_end_check_accepts_valid_dates_and_null_and_refuses_the_rest(db_tx) -> None:
    await _scratch(db_tx)
    await db_tx.execute(FORWARD)
    company = await db_tx.fetchval(
        "INSERT INTO companies (company_name) VALUES ('Test Company A') RETURNING id"
    )
    practice = await db_tx.fetchval("INSERT INTO practices DEFAULT VALUES RETURNING id")
    n = 0

    async def insert(value: str | None) -> None:
        nonlocal n
        n += 1
        await db_tx.execute(
            "INSERT INTO practice_periods (practice_id, company_id, duty_key, period_key, recorded_by, "
            "fiscal_year_end_at_claim) VALUES ($1, $2, 'monthly_tax', $3, 'x', $4)",
            practice,
            company,
            f"2026-{n:02d}" if n < 13 else f"2027-{n - 12:02d}",
            value,
        )

    for value in (*GOOD, None):
        await insert(value)
    for value in BAD:
        await db_tx.execute("SAVEPOINT attempt")
        with pytest.raises(asyncpg.CheckViolationError):
            await insert(value)
        await db_tx.execute("ROLLBACK TO SAVEPOINT attempt")


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["jsonb", "json"])
async def test_the_backfill_gives_every_claim_its_companys_year_end_of_today(
    db_tx, kind: str
) -> None:
    await _scratch(db_tx, kind)
    expected: dict[int, str] = {}
    for n, (custom, _string_encoded) in enumerate(CASES):
        company = await db_tx.fetchval(
            f"INSERT INTO companies (company_name, custom_fields) VALUES ('Test Company {n}', $1::{kind}) RETURNING id",
            custom,
        )
        practice = await db_tx.fetchval("INSERT INTO practices DEFAULT VALUES RETURNING id")
        await db_tx.execute(
            "INSERT INTO practice_periods (practice_id, company_id, duty_key, period_key, recorded_by) "
            "VALUES ($1, $2, 'annual_company_tax', 'FY2026', 'x')",
            practice,
            company,
        )
        expected[company] = profile_inputs(
            None, {"custom_fields": json.loads(custom)}
        ).profile.fiscal_year_end
    none = await db_tx.fetchval(
        "INSERT INTO companies (company_name) VALUES ('Test Company N') RETURNING id"
    )
    practice = await db_tx.fetchval("INSERT INTO practices DEFAULT VALUES RETURNING id")
    await db_tx.execute(
        "INSERT INTO practice_periods (practice_id, company_id, duty_key, period_key, recorded_by) "
        "VALUES ($1, $2, 'annual_company_tax', 'FY2026', 'x')",
        practice,
        none,
    )
    await db_tx.execute(FORWARD)
    got = {
        r["company_id"]: r["fiscal_year_end_at_claim"]
        for r in await db_tx.fetch(
            "SELECT company_id, fiscal_year_end_at_claim FROM practice_periods"
        )
    }
    assert got[none] == "12-31"
    by_case = [got[c] for c in expected]
    assert by_case == ["12-31", "03-31", "12-31", "12-31", "12-31", "12-31"]
    # for every case but the string-encoded object the value equals the engine's own reading
    assert [got[c] for c in list(expected)[:5]] == list(expected.values())[:5]


@pytest.mark.asyncio
async def test_the_rollback_leaves_neither_table_nor_column_and_the_earlier_rollback_runs_clean(
    db_tx,
) -> None:
    await _scratch(db_tx)
    await db_tx.execute(FORWARD)
    await db_tx.execute(ROLLBACK)
    assert await db_tx.fetchval(f"SELECT to_regclass('{SCHEMA}.duty_open_requests') IS NULL")
    assert not await db_tx.fetchval(
        "SELECT count(*) FROM information_schema.columns WHERE table_schema = $1 "
        "AND table_name = 'practice_periods' AND column_name = 'fiscal_year_end_at_claim'",
        SCHEMA,
    )
    await db_tx.execute(_BEFORE[1][1])  # 468's rollback
    assert await db_tx.fetchval(f"SELECT to_regclass('{SCHEMA}.practice_periods') IS NULL")


@pytest.mark.asyncio
async def test_the_grant_is_guarded_and_read_only_consumers_see_the_table(db_tx) -> None:
    assert "IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nuzantara_readonly')" in FORWARD
    assert "GRANT SELECT ON TABLE duty_open_requests TO nuzantara_readonly" in FORWARD
    await _scratch(db_tx)
    await db_tx.execute(FORWARD)  # runs whether or not the role exists here
    if await db_tx.fetchval("SELECT 1 FROM pg_roles WHERE rolname = 'nuzantara_readonly'"):
        assert await db_tx.fetchval(
            f"SELECT has_table_privilege('nuzantara_readonly', '{SCHEMA}.duty_open_requests', 'SELECT')"
        )
