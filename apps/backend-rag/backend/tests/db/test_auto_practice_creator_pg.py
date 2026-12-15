"""KITAS extension auto-practice window, dedupe rules and locking on real PostgreSQL (Q24/Q25).

Uses a per-test schema on TEST_DATABASE_URL with minimal synthetic tables: the window
query, the three duplicate rules, the advisory lock and the transaction are exercised
against real PostgreSQL rather than mocks.
"""

from __future__ import annotations

import asyncio
import os
from datetime import date, datetime, timedelta, timezone
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio
from structlog.testing import capture_logs

from backend.core.pg_json_codec import init_asyncpg_connection
from backend.jobs import auto_practice_creator as apc
from backend.jobs.auto_practice_creator import run_auto_practice_creator

_SCHEMA_SQL = """
CREATE TABLE practice_types (
    id SERIAL PRIMARY KEY,
    code VARCHAR NOT NULL UNIQUE,
    name VARCHAR NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT true
);
CREATE TABLE clients (
    id SERIAL PRIMARY KEY,
    full_name VARCHAR NOT NULL,
    email VARCHAR,
    assigned_to VARCHAR,
    status VARCHAR NOT NULL DEFAULT 'active'
);
CREATE TABLE visa_records (
    id SERIAL PRIMARY KEY,
    client_id INTEGER NOT NULL REFERENCES clients(id),
    visa_type VARCHAR NOT NULL,
    visa_number VARCHAR,
    expiry_date DATE NOT NULL,
    status VARCHAR NOT NULL DEFAULT 'active'
);
CREATE TABLE practices (
    id SERIAL PRIMARY KEY,
    uuid UUID,
    client_id INTEGER NOT NULL REFERENCES clients(id) ON DELETE CASCADE,
    practice_type_id INTEGER REFERENCES practice_types(id),
    status VARCHAR(100) DEFAULT 'inquiry',
    priority VARCHAR(50) NOT NULL,
    assigned_to VARCHAR(255),
    inquiry_date TIMESTAMPTZ,
    expiry_date DATE,
    notes TEXT,
    internal_notes TEXT,
    custom_fields JSONB,
    created_by VARCHAR(255),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- Column rules follow the repo's gate schema (scripts/qa/synthetic_gate_schema.sql:97-113)
-- for the columns it declares: clients FK with ON DELETE CASCADE, nullable
-- practice_type_id (migration 353), status VARCHAR(100) DEFAULT 'inquiry'.
-- The gate schema does not declare assigned_to, priority, inquiry_date,
-- internal_notes, custom_fields, created_by or uuid, and production is looser
-- than this test table: status is nullable in production (hence
-- COALESCE(status, 'inquiry') for legacy NULL-status rows), priority is
-- nullable (NOT NULL here so a missing priority fails loudly), and some column
-- lengths differ. practices.assigned_to is nullable in production (migration
-- 085b CHECK allows NULL; migration 101 indexes WHERE assigned_to IS NOT NULL),
-- so a client without an assignee gets assigned_to NULL.
CREATE TABLE timeline_events (
    id SERIAL PRIMARY KEY,
    client_id INTEGER NOT NULL REFERENCES clients(id) ON DELETE CASCADE,
    practice_id INTEGER REFERENCES practices(id) ON DELETE SET NULL,
    event_type VARCHAR(100) NOT NULL,
    title VARCHAR(255) NOT NULL,
    description TEXT,
    event_date TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    client_visible BOOLEAN NOT NULL DEFAULT TRUE,
    color VARCHAR(50) DEFAULT 'info',
    CONSTRAINT chk_timeline_event_type CHECK (
        event_type IN (
            'deadline', 'milestone', 'document_request', 'document_received',
            'status_change', 'payment_due', 'appointment', 'reminder', 'completion'
        )
    ),
    CONSTRAINT chk_timeline_color CHECK (
        color IN ('info', 'warning', 'success', 'error')
    )
);
"""

_PRACTICE_TYPES = [
    ("kitas_working_extend", True),
    ("kitas_investor_2yr_extend", True),
    ("kitas_retirement_extend", True),
    ("kitas_remote_worker_extend", True),
    ("kitas_spouse_1yr_extend", True),
    ("kitas_spouse_2yr_extend", True),
    ("kitas_dependent_1yr_extend", True),
    ("kitas_dependent_2yr_extend", True),
    ("extension_kitas", False),
    ("extension_visa", False),
    ("kitas", False),
    ("kitas_application", False),
]

# 2026-12-14 17:00 UTC is 2026-12-15 01:00 in Asia/Makassar (WITA, UTC+8).
_FIXED_UTC_NOW = datetime(2026, 12, 14, 17, 0, tzinfo=timezone.utc)
_BALI_TODAY = date(2026, 12, 15)


class _FixedDateTime(datetime):
    @classmethod
    def now(cls, tz=None):
        if tz is None:
            return _FIXED_UTC_NOW.replace(tzinfo=None)
        return _FIXED_UTC_NOW.astimezone(tz)


def _is_local_test_dsn(dsn: str) -> bool:
    if not dsn:
        return False
    parsed = urlsplit(dsn)
    host = parse_qs(parsed.query).get("host", [parsed.hostname or ""])[0]
    local_host = host in {"localhost", "127.0.0.1", "::1"} or host.startswith("/")
    return local_host and "test" in parsed.path


@pytest.fixture(autouse=True)
def _enable_practice_auto_create(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("PRACTICE_AUTO_CREATE_ENABLED", "1")


@pytest_asyncio.fixture
async def pool(monkeypatch: pytest.MonkeyPatch):
    """A per-test schema on TEST_DATABASE_URL (CI shard or pgrun.sh disposable cluster)."""
    dsn = os.environ.get("TEST_DATABASE_URL", "")
    if not _is_local_test_dsn(dsn):
        pytest.skip("Requires a local test database (CI shard or pgrun.sh)")
    schema = "auto_practice_creator_" + uuid4().hex
    admin = await asyncpg.connect(dsn)
    await admin.execute(f"CREATE SCHEMA {schema}")
    db = None
    try:
        db = await asyncpg.create_pool(
            dsn,
            min_size=1,
            max_size=4,
            server_settings={"search_path": schema},
            # The production codec: without it a double-encoded custom_fields looks right here.
            init=init_asyncpg_connection,
        )
        await db.execute(_SCHEMA_SQL)
        for code, is_active in _PRACTICE_TYPES:
            await db.execute(
                "INSERT INTO practice_types (code, name, is_active) VALUES ($1, $2, $3)",
                code,
                code.replace("_", " ").title(),
                is_active,
            )
        monkeypatch.setattr(apc, "datetime", _FixedDateTime)
        yield db
    finally:
        if db is not None:
            await db.close()
        await admin.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        await admin.close()


async def _insert_client(
    pool: asyncpg.Pool,
    name: str,
    *,
    assigned_to: str | None = None,
    status: str = "active",
) -> int:
    return await pool.fetchval(
        "INSERT INTO clients (full_name, email, assigned_to, status) VALUES ($1, $2, $3, $4) RETURNING id",
        name,
        f"{name.lower().replace(' ', '.')}@example.invalid",
        assigned_to,
        status,
    )


async def _insert_visa(
    pool: asyncpg.Pool,
    client_id: int,
    visa_type: str,
    expiry_date: date,
    *,
    status: str = "active",
) -> int:
    return await pool.fetchval(
        """INSERT INTO visa_records (client_id, visa_type, visa_number, expiry_date, status)
           VALUES ($1, $2, $3, $4, $5) RETURNING id""",
        client_id,
        visa_type,
        f"SYNTH-{visa_type}-{client_id}",
        expiry_date,
        status,
    )


async def _insert_practice(
    pool: asyncpg.Pool,
    client_id: int,
    practice_code: str,
    *,
    status: str | None,
    created_at: datetime,
    source_visa_record_id: int | None = None,
) -> int:
    custom_fields = (
        {"source_visa_record_id": source_visa_record_id, "auto_created": False}
        if source_visa_record_id is not None
        else {}
    )
    return await pool.fetchval(
        """INSERT INTO practices (
               client_id, practice_type_id, status, priority, custom_fields, created_at, created_by
           )
           SELECT $1, id, $3, 'normal', $4::jsonb, $5, 'synthetic.operator'
           FROM practice_types WHERE code = $2
           RETURNING id""",
        client_id,
        practice_code,
        status,
        custom_fields,
        created_at,
    )


@pytest.mark.asyncio
async def test_window_is_0_to_60_days_in_bali_time_and_second_run_skips_all(pool: asyncpg.Pool):
    consultant = "synthetic.consultant@example.invalid"
    client_a = await _insert_client(pool, "Synthetic Alpha", assigned_to=consultant)
    client_b = await _insert_client(pool, "Synthetic Beta", assigned_to=None)
    inactive_client = await _insert_client(pool, "Synthetic Inactive", status="inactive")

    await _insert_visa(pool, client_a, "E33F", _BALI_TODAY - timedelta(days=1))  # yesterday: out
    v_today = await _insert_visa(pool, client_a, "E33F", _BALI_TODAY)  # today: in, high
    v_29 = await _insert_visa(pool, client_b, "E33E", _BALI_TODAY + timedelta(days=29))  # in, high
    v_30 = await _insert_visa(
        pool, client_b, "E33G", _BALI_TODAY + timedelta(days=30)
    )  # in, normal
    v_60 = await _insert_visa(
        pool, client_a, "E28A", _BALI_TODAY + timedelta(days=60)
    )  # in, normal
    await _insert_visa(pool, client_a, "E28A", _BALI_TODAY + timedelta(days=61))  # +61: out
    await _insert_visa(pool, client_a, "C1", _BALI_TODAY + timedelta(days=10))  # unmapped: out
    await _insert_visa(pool, inactive_client, "E33E", _BALI_TODAY + timedelta(days=10))
    await _insert_visa(pool, client_a, "E33E", _BALI_TODAY + timedelta(days=10), status="expired")

    first = await run_auto_practice_creator(pool)

    assert first == {
        "visas_checked": 4,
        "practices_created": 4,
        "practices_skipped": 0,
        "errors": 0,
        "enabled": True,
    }
    rows = await pool.fetch(
        """SELECT p.client_id, p.status, p.priority, p.assigned_to, p.expiry_date,
                  p.custom_fields, p.created_by, pt.code AS practice_code
           FROM practices p
           JOIN practice_types pt ON pt.id = p.practice_type_id
           ORDER BY p.expiry_date, p.id"""
    )
    assert [r["expiry_date"] for r in rows] == [
        _BALI_TODAY,
        _BALI_TODAY + timedelta(days=29),
        _BALI_TODAY + timedelta(days=30),
        _BALI_TODAY + timedelta(days=60),
    ]
    assert [r["priority"] for r in rows] == ["high", "high", "normal", "normal"]
    assert [r["practice_code"] for r in rows] == [
        "kitas_retirement_extend",
        "kitas_retirement_extend",
        "kitas_remote_worker_extend",
        "kitas_investor_2yr_extend",
    ]
    assert [r["assigned_to"] for r in rows] == [
        consultant,
        None,
        None,
        consultant,
    ]
    custom_fields = [r["custom_fields"] for r in rows]
    assert [cf["source_visa_record_id"] for cf in custom_fields] == [
        v_today,
        v_29,
        v_30,
        v_60,
    ]
    assert [cf["created_at_days_before_expiry"] for cf in custom_fields] == [0, 29, 30, 60]
    assert all(cf["auto_created"] is True for cf in custom_fields)
    assert all(r["status"] == "inquiry" for r in rows)
    assert all(r["created_by"] == "system_auto_practice_creator" for r in rows)

    timeline = await pool.fetch(
        "SELECT event_type, color, client_visible FROM timeline_events ORDER BY id"
    )
    assert [r["event_type"] for r in timeline] == ["milestone"] * 4
    assert all(r["color"] == "info" and r["client_visible"] is True for r in timeline)

    second = await run_auto_practice_creator(pool)

    assert second == {
        "visas_checked": 4,
        "practices_created": 0,
        "practices_skipped": 4,
        "errors": 0,
        "enabled": True,
    }

    # An operator cancels them all: the job reads its own source_visa_record_id back and
    # does not open them again.
    await pool.execute("UPDATE practices SET status = 'cancelled'")
    assert await run_auto_practice_creator(pool) == second
    assert await pool.fetchval("SELECT COUNT(*) FROM practices") == 4
    assert await pool.fetchval("SELECT COUNT(*) FROM timeline_events") == 4


@pytest.mark.asyncio
async def test_three_duplicate_rules_on_real_postgres(pool: asyncpg.Pool):
    # The 120-day rule compares with the database clock, so the fixtures are dated from it.
    now = await pool.fetchval("SELECT NOW()")
    c_open = await _insert_client(pool, "Synthetic Open")
    c_null_open = await _insert_client(pool, "Synthetic Null Open")
    c_recent_done = await _insert_client(pool, "Synthetic Recent Done")
    c_old_done = await _insert_client(pool, "Synthetic Old Done")
    c_cancelled = await _insert_client(pool, "Synthetic Cancelled")

    # (b) Open practice of the same type, 400 days old -> blocks E33G, not E33E.
    await _insert_practice(
        pool,
        c_open,
        "kitas_remote_worker_extend",
        status="on_process",
        created_at=now - timedelta(days=400),
    )
    await _insert_visa(pool, c_open, "E33G", _BALI_TODAY + timedelta(days=10))
    v_open_other_type = await _insert_visa(pool, c_open, "E33E", _BALI_TODAY + timedelta(days=10))

    # (b) NULL status is treated as open ('inquiry') via COALESCE.
    await _insert_practice(
        pool,
        c_null_open,
        "kitas_retirement_extend",
        status=None,
        created_at=now - timedelta(days=5),
    )
    await _insert_visa(pool, c_null_open, "E33F", _BALI_TODAY + timedelta(days=10))

    # (c) Completed 119 days ago -> blocks; completed 121 days ago -> does not block.
    await _insert_practice(
        pool,
        c_recent_done,
        "kitas_investor_2yr_extend",
        status="completed",
        created_at=now - timedelta(days=119),
    )
    await _insert_visa(pool, c_recent_done, "E28A", _BALI_TODAY + timedelta(days=10))
    await _insert_practice(
        pool,
        c_old_done,
        "kitas_investor_2yr_extend",
        status="completed",
        created_at=now - timedelta(days=121),
    )
    v_old_done = await _insert_visa(pool, c_old_done, "E28A", _BALI_TODAY + timedelta(days=10))

    # (a) Cancelled practice carrying this source_visa_record_id -> blocks forever.
    v_cancelled = await _insert_visa(pool, c_cancelled, "E33G", _BALI_TODAY + timedelta(days=10))
    await _insert_practice(
        pool,
        c_cancelled,
        "kitas_remote_worker_extend",
        status="cancelled",
        created_at=now - timedelta(days=2),
        source_visa_record_id=v_cancelled,
    )

    stats = await run_auto_practice_creator(pool)

    assert stats == {
        "visas_checked": 6,
        "practices_created": 2,
        "practices_skipped": 4,
        "errors": 0,
        "enabled": True,
    }
    created_sources = {
        r["custom_fields"]["source_visa_record_id"]
        for r in await pool.fetch(
            "SELECT custom_fields FROM practices WHERE created_by = $1",
            "system_auto_practice_creator",
        )
    }
    assert created_sources == {v_open_other_type, v_old_done}


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["on_process", "cancelled", "completed"])
@pytest.mark.parametrize("change", ["no_type", "other_type", "other_client"])
async def test_a_practice_born_from_the_visa_always_blocks_a_second_one(
    pool: asyncpg.Pool, change: str, status: str
):
    client_id = await _insert_client(pool, "Synthetic Same Visa")
    other_client = await _insert_client(pool, "Synthetic Other")
    visa_id = await _insert_visa(pool, client_id, "E33G", _BALI_TODAY + timedelta(days=10))
    practice_id = await _insert_practice(
        pool,
        other_client if change == "other_client" else client_id,
        "kitas_investor_2yr_extend" if change == "other_type" else "kitas_remote_worker_extend",
        status=status,
        created_at=await pool.fetchval("SELECT NOW() - INTERVAL '400 days'"),
        source_visa_record_id=visa_id,
    )
    if change == "no_type":
        await pool.execute(
            "UPDATE practices SET practice_type_id = NULL WHERE id = $1", practice_id
        )

    stats = await run_auto_practice_creator(pool)

    assert (stats["practices_created"], stats["practices_skipped"]) == (0, 1)
    assert stats["errors"] == 0
    assert await pool.fetchval("SELECT COUNT(*) FROM practices") == 1
    assert await pool.fetchval("SELECT COUNT(*) FROM timeline_events") == 0


@pytest.mark.asyncio
async def test_concurrent_runs_create_only_one_practice_and_timeline(pool: asyncpg.Pool):
    runs, clients = 10, 4
    for n in range(clients):
        client_id = await _insert_client(pool, f"Synthetic Race {n}")
        await _insert_visa(pool, client_id, "E33G", _BALI_TODAY + timedelta(days=5 + n))

    results = await asyncio.gather(*(run_auto_practice_creator(pool) for _ in range(runs)))

    assert sum(r["visas_checked"] for r in results) == runs * clients
    assert sum(r["practices_created"] for r in results) == clients
    assert sum(r["practices_skipped"] for r in results) == (runs - 1) * clients
    assert sum(r["errors"] for r in results) == 0
    assert await pool.fetchval("SELECT COUNT(*) FROM practices") == clients
    assert await pool.fetchval("SELECT COUNT(DISTINCT client_id) FROM practices") == clients
    assert await pool.fetchval("SELECT COUNT(*) FROM timeline_events") == clients
    assert await pool.fetchval("SELECT DISTINCT event_type FROM timeline_events") == "milestone"


@pytest.mark.asyncio
async def test_a_run_needs_only_one_free_connection(pool: asyncpg.Pool):
    client_id = await _insert_client(pool, "Synthetic Busy Pool")
    await _insert_visa(pool, client_id, "E33G", _BALI_TODAY + timedelta(days=5))

    held = [await pool.acquire() for _ in range(pool.get_max_size() - 1)]
    try:
        stats = await asyncio.wait_for(run_auto_practice_creator(pool), timeout=10)
    finally:
        for conn in held:
            await pool.release(conn)

    assert stats["practices_created"] == 1
    assert stats["errors"] == 0


@pytest.mark.asyncio
async def test_a_refused_timeline_row_undoes_the_practice_and_logs_no_row_values(
    pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch
):
    last_run = Mock()
    monkeypatch.setattr(apc, "job_last_run", last_run)
    client_id = await _insert_client(
        pool, "Synthetic Refused", assigned_to="synthetic.consultant@example.invalid"
    )
    await _insert_visa(pool, client_id, "E33G", _BALI_TODAY + timedelta(days=5))
    await pool.execute(
        "ALTER TABLE timeline_events ADD CONSTRAINT synthetic_refusal CHECK (client_id < 0)"
    )

    with capture_logs() as refused:
        stats = await run_auto_practice_creator(pool)

    assert (stats["practices_created"], stats["errors"]) == (0, 1)
    assert await pool.fetchval("SELECT COUNT(*) FROM practices") == 0
    last_run.set.assert_not_called()
    failure = next(e for e in refused if e["event"] == "Failed to create renewal practice")
    assert failure["constraint_name"] == "synthetic_refusal"
    assert "Failing row" not in str(refused)

    await pool.execute("ALTER TABLE timeline_events DROP CONSTRAINT synthetic_refusal")
    with capture_logs() as created:
        stats = await run_auto_practice_creator(pool)

    assert (stats["practices_created"], stats["errors"]) == (1, 0)
    last_run.set.assert_called_once()
    assert "@" not in str(refused + created)


@pytest.mark.asyncio
async def test_disabled_job_with_eligible_visa_writes_no_practice_and_no_timeline(
    pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.delenv("PRACTICE_AUTO_CREATE_ENABLED", raising=False)
    client_id = await _insert_client(pool, "Synthetic Disabled")
    await _insert_visa(pool, client_id, "E33G", _BALI_TODAY + timedelta(days=10))

    stats = await run_auto_practice_creator(pool)

    assert stats == {
        "visas_checked": 0,
        "practices_created": 0,
        "practices_skipped": 0,
        "errors": 0,
        "enabled": False,
    }
    assert await pool.fetchval("SELECT COUNT(*) FROM practices") == 0
    assert await pool.fetchval("SELECT COUNT(*) FROM timeline_events") == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("no_assignee", [None, "", "  "])
async def test_unassigned_client_gets_null_assignee_and_timeline_while_assigned_keeps_assignee(
    pool: asyncpg.Pool, no_assignee: str | None
):
    consultant = "synthetic.consultant@example.invalid"
    unassigned_client = await _insert_client(pool, "Synthetic Unassigned", assigned_to=no_assignee)
    assigned_client = await _insert_client(pool, "Synthetic Assigned", assigned_to=consultant)
    await _insert_visa(pool, unassigned_client, "E33G", _BALI_TODAY + timedelta(days=10))
    await _insert_visa(pool, assigned_client, "E33E", _BALI_TODAY + timedelta(days=20))

    stats = await run_auto_practice_creator(pool)

    assert stats == {
        "visas_checked": 2,
        "practices_created": 2,
        "practices_skipped": 0,
        "errors": 0,
        "enabled": True,
    }
    rows = await pool.fetch(
        """SELECT p.client_id, p.assigned_to, p.created_by,
                  t.event_type, t.client_visible, t.title
           FROM practices p
           LEFT JOIN timeline_events t ON t.practice_id = p.id AND t.client_id = p.client_id
           ORDER BY p.client_id"""
    )
    assert len(rows) == 2
    by_client = {r["client_id"]: r for r in rows}
    unassigned_row = by_client[unassigned_client]
    assert unassigned_row["assigned_to"] is None
    assert unassigned_row["created_by"] == "system_auto_practice_creator"
    assert unassigned_row["event_type"] == "milestone"
    assert unassigned_row["client_visible"] is True
    assert unassigned_row["title"] == "Visa Renewal Practice Created: E33G"

    assigned_row = by_client[assigned_client]
    assert assigned_row["assigned_to"] == consultant
    assert assigned_row["created_by"] == "system_auto_practice_creator"
    assert assigned_row["event_type"] == "milestone"
    assert assigned_row["client_visible"] is True
    assert assigned_row["title"] == "Visa Renewal Practice Created: E33E"
