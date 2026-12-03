"""Migration 451: out-of-range dates become NULL, then CHECK on the four date columns.

Runs against a THROWAWAY database created next to ``TEST_DATABASE_URL`` with
synthetic ``clients`` / ``documents`` tables; nothing in the DSN's own
database is touched. Skipped when the role cannot create a database.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import AsyncIterator
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import asyncpg
import pytest

from backend.db.migration_base import split_migration_sql

pytestmark = pytest.mark.integration

MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "db" / "migrations_v2"
MIGRATION = "451_client_document_date_range_check.sql"
CONSTRAINTS = {
    "clients_passport_expiry_range_chk",
    "clients_visa_expiry_date_range_chk",
    "clients_kitas_expiry_date_range_chk",
    "documents_expiry_date_range_chk",
}
DDL = """
CREATE TABLE public.clients (
    id integer PRIMARY KEY,
    passport_expiry date,
    visa_expiry_date date,
    kitas_expiry_date date,
    date_of_birth date
);
CREATE TABLE public.documents (
    id integer PRIMARY KEY,
    client_id integer,
    document_type varchar,
    expiry_date date,
    issue_date date,
    created_at timestamptz NOT NULL DEFAULT now(),
    deleted_at timestamptz
);
"""


def _dsn() -> str:
    return os.environ.get(
        "TEST_DATABASE_URL", "postgresql://nuzantara@localhost:5432/nuzantara_test"
    )


def _forward() -> str:
    forward, _ = split_migration_sql((MIGRATIONS_DIR / MIGRATION).read_text(encoding="utf-8"))
    return forward


@pytest.fixture
async def db() -> AsyncIterator[asyncpg.Connection]:
    parts = urlsplit(_dsn())
    admin = await asyncpg.connect(urlunsplit(parts._replace(path="/postgres")))
    name = f"mig451_{uuid.uuid4().hex[:12]}"
    try:
        await admin.execute(f'CREATE DATABASE "{name}"')
    except asyncpg.PostgresError as exc:
        await admin.close()
        pytest.skip(f"cannot create a scratch database: {exc}")
    conn = await asyncpg.connect(urlunsplit(parts._replace(path=f"/{name}")))
    try:
        await conn.execute(DDL)
        yield conn
    finally:
        await conn.close()
        await admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        await admin.close()


COLUMNS = (
    ("clients", "passport_expiry"),
    ("clients", "visa_expiry_date"),
    ("clients", "kitas_expiry_date"),
    ("documents", "expiry_date"),
)
BAD = ("-infinity", "infinity", "1899-12-31", "2101-01-01")


async def test_repair_nulls_out_of_range_in_each_column(db: asyncpg.Connection) -> None:
    for i, bad in enumerate(BAD):
        await db.execute(
            "INSERT INTO clients (id, passport_expiry, visa_expiry_date, kitas_expiry_date) "
            f"VALUES ({i + 1}, '{bad}', '{bad}', '{bad}')"
        )
        await db.execute(
            f"INSERT INTO documents (id, client_id, expiry_date) VALUES ({i + 1}, {i + 1}, '{bad}')"
        )
    await db.execute(_forward())
    for table, column in COLUMNS:
        assert await db.fetchval(f"SELECT count(*) FROM {table} WHERE {column} IS NOT NULL") == 0


async def test_repair_leaves_valid_and_out_of_scope_rows_unchanged(db: asyncpg.Connection) -> None:
    await db.execute(
        """
        INSERT INTO clients (id, passport_expiry, visa_expiry_date, kitas_expiry_date, date_of_birth)
        VALUES
          (1, '2030-05-05', '2031-06-06', '2032-07-07', '1980-01-01'),
          (2, '1900-01-01', '1900-01-01', '1900-01-01', NULL),
          (3, '2100-12-31', '2100-12-31', '2100-12-31', NULL),
          (4, NULL, NULL, NULL, NULL),
          (5, '2030-01-01', NULL, NULL, '1014-01-01'),
          (6, '-infinity', NULL, NULL, NULL)
        """
    )
    await db.execute(
        """
        INSERT INTO documents (id, client_id, document_type, expiry_date, issue_date, created_at)
        VALUES
          (10, 1, 'passport', '2027-01-01', '2020-01-01', '2026-01-01'),
          (11, 2, 'passport', '1900-01-01', NULL, '2026-01-02'),
          (12, 3, 'passport', '2100-12-31', NULL, '2026-01-03'),
          (13, 4, 'other', NULL, NULL, '2026-01-04'),
          (14, 5, 'other', '2035-05-05', '1014-02-02', '2026-01-05'),
          (15, 6, 'passport', '2029-09-09', '1899-01-01', '2026-01-06'),
          (16, 6, 'passport', 'infinity', '2101-02-02', '2026-01-07')
        """
    )
    before_docs = {r["id"]: tuple(r) for r in await db.fetch("SELECT * FROM documents ORDER BY id")}
    before_clients = {
        r["id"]: tuple(r) for r in await db.fetch("SELECT * FROM clients ORDER BY id")
    }
    await db.execute(_forward())
    after_docs = {r["id"]: tuple(r) for r in await db.fetch("SELECT * FROM documents ORDER BY id")}
    after_clients = {r["id"]: tuple(r) for r in await db.fetch("SELECT * FROM clients ORDER BY id")}
    # in-range values, both boundaries, NULLs and out-of-scope columns: untouched
    for cid in (1, 2, 3, 4, 5):
        assert after_clients[cid] == before_clients[cid]
    for did in (10, 11, 12, 13, 14, 15):
        assert after_docs[did] == before_docs[did]
    assert after_clients[5][4] == date(1014, 1, 1)  # date_of_birth out of scope
    assert after_docs[14][4] == date(1014, 2, 2) and after_docs[15][4] == date(1899, 1, 1)
    # a client with an out-of-range passport_expiry ends NULL even though a live,
    # in-range passport document exists: the repair never copies a date
    assert after_clients[6][1] is None
    assert after_docs[15] == before_docs[15]
    assert after_docs[15][3] == date(2029, 9, 9)
    # the out-of-range document row keeps every column but expiry_date
    assert after_docs[16][3] is None
    assert after_docs[16][:3] == before_docs[16][:3] and after_docs[16][4:] == before_docs[16][4:]


async def test_constraints_exist_validated_and_refuse_non_finite(db: asyncpg.Connection) -> None:
    await db.execute(_forward())
    rows = await db.fetch(
        "SELECT conname, convalidated FROM pg_constraint "
        "WHERE contype = 'c' AND conname = ANY($1::text[])",
        sorted(CONSTRAINTS),
    )
    assert {r["conname"] for r in rows} == CONSTRAINTS
    assert all(r["convalidated"] for r in rows)
    for column in ("passport_expiry", "visa_expiry_date", "kitas_expiry_date"):
        for bad in ("-infinity", "infinity", "1899-12-31", "2101-01-01"):
            with pytest.raises(asyncpg.CheckViolationError):
                await db.execute(f"INSERT INTO clients (id, {column}) VALUES (100, '{bad}')")
    for bad in ("-infinity", "infinity", "1899-12-31", "2101-01-01"):
        with pytest.raises(asyncpg.CheckViolationError):
            await db.execute(f"INSERT INTO documents (id, expiry_date) VALUES (100, '{bad}')")
    # boundaries and NULL stay legal
    await db.execute("INSERT INTO clients (id, passport_expiry) VALUES (101, '1900-01-01')")
    await db.execute("INSERT INTO clients (id, passport_expiry) VALUES (102, '2100-12-31')")
    await db.execute("INSERT INTO clients (id, passport_expiry) VALUES (103, NULL)")


async def test_forward_twice_is_idempotent(db: asyncpg.Connection) -> None:
    await db.execute(_forward())
    await db.execute(_forward())
    count = await db.fetchval(
        "SELECT count(*) FROM pg_constraint WHERE conname = ANY($1::text[])", sorted(CONSTRAINTS)
    )
    assert count == 4


async def test_skips_when_tables_absent(db: asyncpg.Connection) -> None:
    await db.execute("DROP TABLE documents; DROP TABLE clients;")
    await db.execute(_forward())


def test_split_forward_and_rollback_of_real_file() -> None:
    full = (MIGRATIONS_DIR / MIGRATION).read_text(encoding="utf-8")
    forward, rollback = split_migration_sql(full)
    assert "VALIDATE CONSTRAINT" in forward and "NOT VALID" in forward
    assert "DROP CONSTRAINT" not in forward
    assert rollback.count("DROP CONSTRAINT IF EXISTS") == 4
    assert "UPDATE" not in rollback


async def test_ci_shaped_clients_without_visa_and_kitas_columns(db: asyncpg.Connection) -> None:
    """The CI bootstrap schema has no visa/kitas columns on clients: guard per column."""
    await db.execute("ALTER TABLE clients DROP COLUMN visa_expiry_date")
    await db.execute("ALTER TABLE clients DROP COLUMN kitas_expiry_date")
    await db.execute("INSERT INTO clients (id, passport_expiry) VALUES (1, '-infinity')")
    await db.execute(
        "INSERT INTO documents (id, client_id, document_type, expiry_date) "
        "VALUES (10, 1, 'passport', '2028-02-02')"
    )
    await db.execute(_forward())
    assert await db.fetchval("SELECT passport_expiry FROM clients WHERE id = 1") is None
    assert await db.fetchval("SELECT expiry_date FROM documents WHERE id = 10") == date(2028, 2, 2)
    names = {
        r["conname"]
        for r in await db.fetch(
            "SELECT conname FROM pg_constraint WHERE conname = ANY($1::text[]) AND convalidated",
            sorted(CONSTRAINTS),
        )
    }
    assert names == {"clients_passport_expiry_range_chk", "documents_expiry_date_range_chk"}
