"""Migration 480 (manual-bonus idempotency key): SQL contract as text, and the real
index plus the service's replay rule on Postgres.

The text tests run everywhere. The integration tests work in their own schema
(`hrbonus480`) against TEST_DATABASE_URL like the other tests in this directory.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import AsyncIterator
from datetime import date
from pathlib import Path

import asyncpg
import pytest

from backend.db.migration_base import split_migration_sql

MIGRATIONS = Path(__file__).resolve().parents[2] / "db" / "migrations_v2"
MIGRATION = MIGRATIONS / "480_hr_bonus_client_request_id.sql"
SCHEMA = "hrbonus480"


def _parts() -> tuple[str, str]:
    forward, rollback = split_migration_sql(MIGRATION.read_text(encoding="utf-8"))[:2]
    return forward, rollback


def test_forward_sql_contract():
    forward, rollback = _parts()
    assert "ALTER TABLE hr_bonus_ledger ADD COLUMN IF NOT EXISTS client_request_id UUID" in forward
    assert "CREATE UNIQUE INDEX IF NOT EXISTS uq_hr_bonus_client_request_id" in forward
    # Partial: rows without a key never collide, so old clients keep working.
    assert "WHERE client_request_id IS NOT NULL" in forward
    assert "COMMENT ON COLUMN hr_bonus_ledger.client_request_id" in forward
    # No data change: nothing is UPDATEd or backfilled.
    assert "UPDATE" not in forward
    # Rollback drops exactly what the forward added.
    assert "DROP INDEX IF EXISTS uq_hr_bonus_client_request_id" in rollback
    assert "DROP COLUMN IF EXISTS client_request_id" in rollback


def _dsn() -> str:
    return os.environ.get(
        "TEST_DATABASE_URL", "postgresql://nuzantara@localhost:5432/nuzantara_test"
    )


# The minimal ledger: hr_bonus_ledger mirrors its legacy 068 shape like the 357
# test, and 357's forward runs first because create_manual_bonus writes
# source/reason/created_by. team_members carries the columns payroll_set_sql()
# reads (active, role, email); hr_employees carries profile (on_payroll jsonb).
_DDL = """
CREATE TABLE team_members (
    id VARCHAR(36) PRIMARY KEY, avatar TEXT, full_name TEXT,
    email TEXT, role TEXT, department TEXT, active BOOLEAN NOT NULL DEFAULT TRUE);
CREATE TABLE clients (id SERIAL PRIMARY KEY, full_name TEXT);
CREATE TABLE practices (id SERIAL PRIMARY KEY, status TEXT, client_id INTEGER);
CREATE TABLE hr_employees (id SERIAL PRIMARY KEY, is_active BOOLEAN NOT NULL DEFAULT TRUE,
    profile JSONB,
    team_member_id VARCHAR(36) REFERENCES team_members(id));
CREATE TABLE hr_bonus_ledger (
    id BIGSERIAL PRIMARY KEY,
    practice_id INTEGER NOT NULL REFERENCES practices(id) ON DELETE RESTRICT,
    employee_id INTEGER NOT NULL REFERENCES hr_employees(id) ON DELETE RESTRICT,
    practice_type_code VARCHAR(50) NOT NULL,
    amount_idr BIGINT NOT NULL CHECK (amount_idr >= 0),
    status VARCHAR(20) NOT NULL DEFAULT 'pending',
    awarded_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    approved_by VARCHAR(36), approved_at TIMESTAMPTZ, notes TEXT,
    CONSTRAINT uq_hr_bonus_practice_emp UNIQUE (practice_id, employee_id));
CREATE FUNCTION hr_validate_completed_practice() RETURNS TRIGGER AS $$
BEGIN
    RETURN NEW;
END; $$ LANGUAGE plpgsql;
-- The month gate create_manual_bonus consults; its own behaviour is tested
-- with migration 393. Here the month is always open.
CREATE FUNCTION hr_bonus_month_closed(first_day date) RETURNS boolean AS $$
    SELECT false;
$$ LANGUAGE sql;
INSERT INTO team_members (id, full_name, email, role) VALUES
    ('tm-1', 'Fake Member', 'fake.member@example.com', 'member');
INSERT INTO hr_employees (team_member_id) VALUES ('tm-1');
"""


@pytest.fixture
async def conn() -> AsyncIterator[asyncpg.Connection]:
    c = await asyncpg.connect(_dsn())
    try:
        await c.execute("SELECT pg_advisory_lock(hashtext('r2-migration-480-test'))")
        await c.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE; CREATE SCHEMA {SCHEMA};")
        await c.execute(f"SET search_path TO {SCHEMA}")
        await c.execute(_DDL)
        forward_357, _ = split_migration_sql(
            (MIGRATIONS / "357_hr_bonus_manual.sql").read_text(encoding="utf-8")
        )[:2]
        await c.execute(forward_357)
        forward, _ = _parts()
        await c.execute(forward)
        yield c
    finally:
        await c.execute("RESET search_path")
        await c.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
        await c.execute("SELECT pg_advisory_unlock(hashtext('r2-migration-480-test'))")
        await c.close()


@pytest.mark.integration
@pytest.mark.asyncio
async def test_index_is_unique_partial_and_idempotent(conn: asyncpg.Connection) -> None:
    forward, rollback = _parts()
    await conn.execute(forward)  # idempotent re-apply
    key = uuid.uuid4()
    await conn.execute(
        "INSERT INTO hr_bonus_ledger (employee_id, practice_type_code, amount_idr, "
        "source, reason, client_request_id) VALUES (1, 'manual', 50, 'manual', 'why', $1)",
        key,
    )
    # The same key cannot name a second row.
    with pytest.raises(asyncpg.UniqueViolationError):
        await conn.execute(
            "INSERT INTO hr_bonus_ledger (employee_id, practice_type_code, amount_idr, "
            "source, reason, client_request_id) VALUES (1, 'manual', 50, 'manual', 'why', $1)",
            key,
        )
    # NULL keys never collide: rows without a key (old clients) insert freely.
    for _ in range(2):
        await conn.execute(
            "INSERT INTO hr_bonus_ledger (employee_id, practice_type_code, amount_idr, "
            "source, reason) VALUES (1, 'manual', 50, 'manual', 'no key')"
        )
    # The ON CONFLICT form the service uses loses silently instead of erroring.
    loser = await conn.fetchrow(
        "INSERT INTO hr_bonus_ledger (employee_id, practice_type_code, amount_idr, "
        "source, reason, client_request_id) VALUES (1, 'manual', 99, 'manual', 'why', $1) "
        "ON CONFLICT (client_request_id) WHERE client_request_id IS NOT NULL DO NOTHING "
        "RETURNING id",
        key,
    )
    assert loser is None
    assert (
        await conn.fetchval(
            "SELECT count(*) FROM hr_bonus_ledger WHERE client_request_id = $1", key
        )
        == 1
    )

    await conn.execute(rollback)
    assert not await conn.fetchval(
        "SELECT EXISTS (SELECT 1 FROM information_schema.columns "
        "WHERE table_schema = $1 AND table_name = 'hr_bonus_ledger' "
        "AND column_name = 'client_request_id')",
        SCHEMA,
    )
    assert not await conn.fetchval(
        "SELECT EXISTS (SELECT 1 FROM pg_indexes "
        "WHERE schemaname = $1 AND indexname = 'uq_hr_bonus_client_request_id')",
        SCHEMA,
    )


class _OneConnectionPool:
    """Just enough pool for HRService: acquire() yields the fixture's connection."""

    def __init__(self, conn: asyncpg.Connection) -> None:
        self._conn = conn

    def acquire(self) -> _OneConnectionPool:
        return self

    async def __aenter__(self) -> asyncpg.Connection:
        return self._conn

    async def __aexit__(self, *exc: object) -> bool:
        return False


def _kwargs(key: uuid.UUID | None, **over: object) -> dict:
    base: dict = {
        "employee_id": 1,
        "amount_idr": 250_000,
        "reason": "Extra filing weekend",
        "practice_type_code": None,
        "awarded_on": date(2026, 11, 10),
        "created_by": "fake.admin@example.com",
        "client_request_id": key,
    }
    base.update(over)
    return base


@pytest.mark.integration
@pytest.mark.asyncio
async def test_create_manual_bonus_replay_conflict_and_no_key(
    conn: asyncpg.Connection,
) -> None:
    from backend.app.services.hr.hr_service import (
        BonusClientRequestReuseError,
        HRService,
    )

    svc = HRService(_OneConnectionPool(conn))  # type: ignore[arg-type]

    # Same request twice with the same key: one row, the same bonus both times,
    # and the key never leaves the service in a response.
    key = uuid.uuid4()
    first = await svc.create_manual_bonus(**_kwargs(key))
    second = await svc.create_manual_bonus(**_kwargs(key))
    assert first["id"] == second["id"]
    assert "client_request_id" not in first and "client_request_id" not in second
    assert (
        await conn.fetchval(
            "SELECT count(*) FROM hr_bonus_ledger WHERE client_request_id = $1", key
        )
        == 1
    )

    # The same key under a different amount is a refusal, not a second row.
    with pytest.raises(BonusClientRequestReuseError, match="different bonus"):
        await svc.create_manual_bonus(**_kwargs(key, amount_idr=300_000))
    assert (
        await conn.fetchval(
            "SELECT count(*) FROM hr_bonus_ledger WHERE client_request_id = $1", key
        )
        == 1
    )

    # No key: two calls create two rows (unchanged behaviour of old clients).
    one = await svc.create_manual_bonus(**_kwargs(None))
    two = await svc.create_manual_bonus(**_kwargs(None))
    assert one["id"] != two["id"]
    assert (
        await conn.fetchval("SELECT count(*) FROM hr_bonus_ledger WHERE client_request_id IS NULL")
        == 2
    )

    # The admin bonus list never carries the key either.
    listed = await svc.list_bonuses(employee_id=1)
    assert listed and all("client_request_id" not in row for row in listed)
