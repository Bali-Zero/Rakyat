"""Real-Postgres coverage for the 90 days that the visa privacy pages promise: sessions and saved visa checks."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Any

import asyncpg
import pytest

pytestmark = pytest.mark.integration


class _SingleConnectionPool:
    """Yield the fixture transaction so purge writes remain rollback-scoped."""

    def __init__(self, conn: asyncpg.Connection) -> None:
        self._conn = conn

    def acquire(self) -> Any:
        conn = self._conn

        class _Ctx:
            async def __aenter__(self_inner) -> asyncpg.Connection:
                return conn

            async def __aexit__(self_inner, *exc: object) -> bool:
                return False

        return _Ctx()


_MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "db"
    / "migrations_v2"
    / "317_visa_oracle_sessions_retention_30d.sql"
)
_TABLE_HEAD = "CREATE TABLE IF NOT EXISTS public.visa_oracle_sessions"


async def _create_sessions_table(conn: asyncpg.Connection) -> None:
    """A transaction-local copy of the migration's own table: no shared row is touched."""
    sql = _MIGRATION.read_text(encoding="utf-8")
    start = sql.index(_TABLE_HEAD)
    end = sql.index(");", start) + 1
    ddl = sql[start:end].replace(_TABLE_HEAD, "CREATE TEMP TABLE visa_oracle_sessions", 1)
    await conn.execute(ddl + " ON COMMIT DROP")


async def _session_ids(conn: asyncpg.Connection) -> set[str]:
    rows = await conn.fetch("SELECT session_id FROM visa_oracle_sessions")
    return {row["session_id"] for row in rows}


@pytest.mark.asyncio
async def test_purge_keeps_expired_handed_off_and_unexpired_sessions(
    db_tx: asyncpg.Connection,
) -> None:
    """Guilt: expired FALSE and NULL rows must purge, but TRUE must remain."""
    from backend.app.routers import visa_oracle as mod

    await _create_sessions_table(db_tx)
    await db_tx.executemany(
        """
        INSERT INTO visa_oracle_sessions (session_id, handoff_triggered, expires_at)
        VALUES ($1, $2, NOW() + $3)
        """,
        [
            ("test-expired-handed-off", True, timedelta(hours=-1)),
            ("test-expired-not-handed-off", False, timedelta(hours=-1)),
            ("test-expired-null-handoff", None, timedelta(hours=-1)),
            ("test-live-not-handed-off", False, timedelta(hours=1)),
            ("test-live-null-handoff", None, timedelta(hours=1)),
        ],
    )

    deleted = await mod._purge_expired_sessions(_SingleConnectionPool(db_tx))

    assert deleted == 2
    assert await _session_ids(db_tx) == {
        "test-expired-handed-off",
        "test-live-not-handed-off",
        "test-live-null-handoff",
    }


@pytest.mark.asyncio
async def test_purge_honours_limit_across_repeated_calls(
    db_tx: asyncpg.Connection,
) -> None:
    """Guilt: a bounded call removes only one eligible expired row."""
    from backend.app.routers import visa_oracle as mod

    await _create_sessions_table(db_tx)
    await db_tx.executemany(
        """
        INSERT INTO visa_oracle_sessions (session_id, handoff_triggered, expires_at)
        VALUES ($1, FALSE, NOW() - INTERVAL '1 hour')
        """,
        [("test-limited-expired-1",), ("test-limited-expired-2",), ("test-limited-expired-3",)],
    )
    pool = _SingleConnectionPool(db_tx)

    assert await mod._purge_expired_sessions(pool, limit=1) == 1
    assert len(await _session_ids(db_tx)) == 2
    assert await mod._purge_expired_sessions(pool, limit=1) == 1
    assert await mod._purge_expired_sessions(pool, limit=1) == 1
    assert await _session_ids(db_tx) == set()


@pytest.mark.asyncio
async def test_purge_returns_zero_when_no_session_is_expired(
    db_tx: asyncpg.Connection,
) -> None:
    """Innocence: live sessions are left untouched and report no deletion."""
    from backend.app.routers import visa_oracle as mod

    await _create_sessions_table(db_tx)
    await db_tx.executemany(
        """
        INSERT INTO visa_oracle_sessions (session_id, handoff_triggered, expires_at)
        VALUES ($1, $2, NOW() + INTERVAL '1 hour')
        """,
        [("test-live-false", False), ("test-live-null", None)],
    )

    deleted = await mod._purge_expired_sessions(_SingleConnectionPool(db_tx))

    assert deleted == 0
    assert await _session_ids(db_tx) == {"test-live-false", "test-live-null"}


@pytest.mark.asyncio
async def test_no_session_outlives_the_promise_handed_off_or_not(
    db_tx: asyncpg.Connection,
) -> None:
    """At 89 days every session goes, whatever its expiry says; a day before, a handed-off one is still there."""
    from backend.app.routers import visa_oracle as mod

    await _create_sessions_table(db_tx)
    await db_tx.executemany(
        """
        INSERT INTO visa_oracle_sessions (session_id, handoff_triggered, created_at, expires_at)
        VALUES ($1, $2, NOW() - make_interval(days => $3), NOW() + make_interval(days => $4))
        """,
        [
            ("test-handed-off-day-90", True, 90, -60),
            ("test-handed-off-day-88", True, 88, -58),
            ("test-renewed-day-90", False, 90, 5),
            ("test-renewed-day-88", False, 88, 5),
        ],
    )

    assert await mod._purge_expired_sessions(_SingleConnectionPool(db_tx)) == 2
    assert await _session_ids(db_tx) == {"test-handed-off-day-88", "test-renewed-day-88"}


@pytest.mark.asyncio
async def test_old_visa_checks_go_in_bounded_turns_and_a_live_reminder_stays_until_its_date(
    db_tx: asyncpg.Connection,
) -> None:
    """A reminder goes the day after its visa date, never on it; without a date it has the 90 days of every check."""
    from backend.services.visa_check.repository import purge_old_visa_checks

    await db_tx.execute(
        "CREATE TEMP TABLE visa_checks (LIKE public.visa_checks INCLUDING ALL) ON COMMIT DROP"
    )
    await db_tx.executemany(
        """
        INSERT INTO visa_checks (hash, branch, created_at, expiry_date)
        VALUES ($1, $2, NOW() - make_interval(days => $3), CURRENT_DATE + $4::int)
        """,
        [
            ("test-match-day-90", "match", 90, None),
            ("test-match-day-88", "match", 88, None),
            ("test-no-date-day-90", "clock", 90, None),
            ("test-no-date-day-88", "clock", 88, None),
            ("test-ended-yesterday", "clock", 90, -1),
            ("test-ends-today", "clock", 90, 0),
            ("test-ends-tomorrow", "clock", 90, 1),
            ("test-ends-in-a-year", "clock", 400, 365),
            ("test-ended-recent", "clock", 10, -5),
        ],
    )
    pool = _SingleConnectionPool(db_tx)

    assert await purge_old_visa_checks(pool, limit=1) == 1
    assert await purge_old_visa_checks(pool) == 2
    assert await purge_old_visa_checks(pool) == 0
    rows = await db_tx.fetch("SELECT hash FROM visa_checks")
    assert {row["hash"] for row in rows} == {
        "test-match-day-88",
        "test-no-date-day-88",
        "test-ends-today",
        "test-ends-tomorrow",
        "test-ends-in-a-year",
        "test-ended-recent",
    }

    # the visa of the first one is over: it goes with the next turn
    await db_tx.execute(
        "UPDATE visa_checks SET expiry_date = CURRENT_DATE - 1 WHERE hash = 'test-ends-today'"
    )
    assert await purge_old_visa_checks(pool) == 1


@pytest.mark.asyncio
async def test_a_reminder_stays_until_the_date_its_page_shows_for_every_visa(
    db_tx: asyncpg.Connection,
) -> None:
    """The page counts the date again with the durations of today: the saved date, here always the wrong one, is silent."""
    from backend.services.visa_check.catalogue import VisaType
    from backend.services.visa_check.clock import clock_timeline
    from backend.services.visa_check.repository import purge_old_visa_checks

    await db_tx.execute(
        "CREATE TEMP TABLE visa_checks (LIKE public.visa_checks INCLUDING ALL) ON COMMIT DROP"
    )
    today: date = await db_tx.fetchval("SELECT CURRENT_DATE")
    for visa in VisaType:
        length = clock_timeline(visa_type=visa, entry_date=today).expiry_date - today
        for name, ends, saved in (("on", 0, -30), ("over", -1, 30)):
            await db_tx.execute(
                """
                INSERT INTO visa_checks (hash, branch, created_at, visa_type, entry_date, expiry_date)
                VALUES ($1, 'clock', NOW() - INTERVAL '90 days', $2, $3, CURRENT_DATE + $4::int)
                """,
                f"{name}-{visa.value}"[:20],
                visa.value,
                today - length + timedelta(days=ends),
                saved,
            )

    assert await purge_old_visa_checks(_SingleConnectionPool(db_tx)) == len(VisaType)
    rows = await db_tx.fetch("SELECT hash FROM visa_checks")
    assert {row["hash"] for row in rows} == {f"on-{visa.value}"[:20] for visa in VisaType}


@pytest.mark.asyncio
async def test_a_failed_checks_purge_is_logged_by_class_name_and_not_raised(
    caplog: pytest.LogCaptureFixture,
) -> None:
    from backend.services.visa_check.repository import purge_old_visa_checks

    class _Broken:
        def acquire(self) -> Any:
            raise RuntimeError("hash=abc123")

    assert await purge_old_visa_checks(_Broken()) == 0
    assert "RuntimeError" in caplog.text
    assert "abc123" not in caplog.text
