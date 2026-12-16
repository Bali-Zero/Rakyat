"""Real-Postgres tests for ``email_audit.record_email_result``.

The UPDATE used ONE parameter for both the ``status`` assignment
(``character varying``) and ``CASE WHEN $2 = 'sent'`` (``text``). Postgres
refuses to PREPARE a parameter whose uses deduce two types, and
``record_email_result`` swallows the error, so every audited email stayed
``'sending'`` — then ``check_stale_sendings`` failed it and the retry worker
mailed a ``[RETRY]`` notice for mail that had been delivered. A fake
connection runs the broken SQL as happily as the fixed one; only a real
PREPARE shows the defect, so these tests use ``db_tx`` (see ``conftest.py``).
``email_send_log`` is migration ``126`` in ``migrations_v2``, so it exists in
the test template.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import asyncpg
import pytest

from backend.services.notifications.email_audit import (
    _RETRY_BACKOFF,
    NON_RESURRECTABLE_EMAIL_TYPES,
    log_email_attempt,
    record_email_result,
)
from backend.services.notifications.email_health_monitor import EmailHealthMonitor

pytestmark = pytest.mark.integration


class _SingleConnectionPool:
    """Every ``acquire()`` yields the same ``db_tx`` connection, so rows the
    code under test writes are visible to the assertions and still vanish at
    rollback."""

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


async def _sending_row(pool: _SingleConnectionPool, email_type: str) -> int:
    row_id = await log_email_attempt(
        pool,  # type: ignore[arg-type]
        email_type=email_type,
        to_email="recipient@example.test",
        subject="subject",
    )
    assert row_id is not None
    return row_id


@pytest.mark.asyncio
async def test_sent_result_leaves_sending_and_stamps_sent_at(db_tx: asyncpg.Connection) -> None:
    pool = _SingleConnectionPool(db_tx)
    row_id = await _sending_row(pool, "welcome")

    await record_email_result(pool, row_id, status="sent", provider="brevo")  # type: ignore[arg-type]

    row = await db_tx.fetchrow(
        "SELECT status, provider, sent_at, retry_after FROM email_send_log WHERE id = $1",
        row_id,
    )
    assert row["status"] == "sent"
    assert row["provider"] == "brevo"
    assert row["sent_at"] is not None
    assert row["retry_after"] is None


@pytest.mark.asyncio
async def test_failed_result_schedules_a_retry_without_sent_at(db_tx: asyncpg.Connection) -> None:
    pool = _SingleConnectionPool(db_tx)
    row_id = await _sending_row(pool, "hr_bonus")

    await record_email_result(  # type: ignore[arg-type]
        pool, row_id, status="failed", provider="brevo", error_message="HTTP 500"
    )

    row = await db_tx.fetchrow(
        "SELECT status, sent_at, retry_after, error_message FROM email_send_log WHERE id = $1",
        row_id,
    )
    assert row["status"] == "failed"
    assert row["sent_at"] is None
    assert row["retry_after"] is not None
    assert row["error_message"] == "HTTP 500"


@pytest.mark.asyncio
async def test_escalated_result_stays_escalated_and_is_not_paged_again(
    db_tx: asyncpg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    pool = _SingleConnectionPool(db_tx)
    # Rows other tests left in the shared database must not be paged here; the rollback
    # undoes this.
    await db_tx.execute("UPDATE email_send_log SET status = 'superseded' WHERE status = 'failed'")
    row_id = await _sending_row(pool, "welcome")
    pages: list[str] = []
    monkeypatch.setattr(
        "backend.services.notifications.email_health_monitor._post_telegram",
        lambda message: pages.append(message),
    )
    await record_email_result(pool, row_id, status="escalated")  # type: ignore[arg-type]
    row = await db_tx.fetchrow(
        "SELECT status, retry_after FROM email_send_log WHERE id = $1", row_id
    )
    assert row["status"] == "escalated"
    assert row["retry_after"] is None
    assert await EmailHealthMonitor(pool).escalate_unrecoverable() == {"escalated": 0}  # type: ignore[arg-type]
    assert pages == []


@pytest.mark.asyncio
async def test_a_failed_welcome_row_is_still_paged_by_the_monitor(
    db_tx: asyncpg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    pool = _SingleConnectionPool(db_tx)
    await db_tx.execute("UPDATE email_send_log SET status = 'superseded' WHERE status = 'failed'")
    row_id = await _sending_row(pool, "welcome")
    pages: list[str] = []
    monkeypatch.setattr(
        "backend.services.notifications.email_health_monitor._post_telegram",
        lambda message: pages.append(message),
    )
    await record_email_result(pool, row_id, status="failed")  # type: ignore[arg-type]
    assert await EmailHealthMonitor(pool).escalate_unrecoverable() == {"escalated": 1}  # type: ignore[arg-type]
    assert len(pages) == 1


@pytest.mark.asyncio
async def test_one_parameter_as_varchar_and_text_still_fails_to_prepare(
    db_tx: asyncpg.Connection,
) -> None:
    """GUILT, kept independent of the code under test: the statement shape
    the fix removed is still refused by Postgres, so the two-parameter form
    is load-bearing and must not be 'simplified' back."""
    with pytest.raises(asyncpg.exceptions.AmbiguousParameterError):
        await db_tx.prepare(
            """
            UPDATE email_send_log
               SET status = $2,
                   sent_at = CASE WHEN $2 = 'sent' THEN NOW() ELSE sent_at END
             WHERE id = $1
            """
        )


async def _row_at(db_tx: asyncpg.Connection, row_id: int, attempt: int) -> None:
    await db_tx.execute(
        "UPDATE email_send_log SET attempt_number = $2 WHERE id = $1", row_id, attempt
    )


def _expected_retry_after(status: str, email_type: str, attempt: int) -> timedelta | None:
    """What the two-step code wrote when its lookup succeeded, as a backoff or None."""
    if status != "failed" or email_type in NON_RESURRECTABLE_EMAIL_TYPES:
        return None
    if attempt <= len(_RETRY_BACKOFF):
        return _RETRY_BACKOFF[attempt - 1]
    return None


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["sent", "failed", "escalated", "skipped_idempotent"])
@pytest.mark.parametrize("email_type", ["payment_team", "hr_bonus", "payment_client", "welcome"])
# attempt_number is NOT NULL and CHECK >= 1 in the table, so NULL and 0 cannot exist.
@pytest.mark.parametrize("attempt", [1, 2, 3, 4])
async def test_the_written_row_is_what_the_lookup_then_update_wrote(
    db_tx: asyncpg.Connection, status: str, email_type: str, attempt: int
) -> None:
    pool = _SingleConnectionPool(db_tx)
    row_id = await _sending_row(pool, email_type)
    await _row_at(db_tx, row_id, attempt)

    await record_email_result(  # type: ignore[arg-type]
        pool, row_id, status=status, provider="brevo", error_message="boom"
    )

    row = await db_tx.fetchrow(
        "SELECT status, provider, error_message, sent_at, retry_after, NOW() AS now"
        "  FROM email_send_log WHERE id = $1",
        row_id,
    )
    assert row["status"] == status
    assert row["provider"] == "brevo"
    assert row["error_message"] == "boom"
    assert (row["sent_at"] is not None) == (status == "sent")
    expected = _expected_retry_after(status, email_type, attempt)
    if expected is None:
        assert row["retry_after"] is None
    else:
        assert row["retry_after"] == row["now"] + expected


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("email_type", "attempt", "backoff"),
    [
        ("payment_team", 1, timedelta(hours=1)),
        ("payment_team", 2, timedelta(hours=4)),
        ("payment_team", 3, None),
        ("payment_client", 1, None),
    ],
)
async def test_a_failed_payment_row_is_retried_or_escalated_by_its_type_and_attempt(
    db_tx: asyncpg.Connection, email_type: str, attempt: int, backoff: timedelta | None
) -> None:
    pool = _SingleConnectionPool(db_tx)
    row_id = await _sending_row(pool, email_type)
    await _row_at(db_tx, row_id, attempt)

    await record_email_result(pool, row_id, status="failed", provider="brevo")  # type: ignore[arg-type]

    row = await db_tx.fetchrow(
        "SELECT retry_after, NOW() AS now FROM email_send_log WHERE id = $1", row_id
    )
    if backoff is None:
        assert row["retry_after"] is None
    else:
        assert row["retry_after"] == row["now"] + backoff


@pytest.mark.asyncio
async def test_a_missing_row_touches_nothing(db_tx: asyncpg.Connection) -> None:
    pool = _SingleConnectionPool(db_tx)
    row_id = await _sending_row(pool, "payment_team")
    before = await db_tx.fetch("SELECT * FROM email_send_log ORDER BY id")

    await record_email_result(pool, row_id + 1_000_000, status="failed")  # type: ignore[arg-type]

    assert await db_tx.fetch("SELECT * FROM email_send_log ORDER BY id") == before


class _CountingConnection:
    """Wraps a connection and counts every statement sent through it."""

    def __init__(self, conn: asyncpg.Connection) -> None:
        self._conn = conn
        self.statements = 0

    def __getattr__(self, name: str) -> Any:
        attr = getattr(self._conn, name)
        if name in {"execute", "fetch", "fetchrow", "fetchval", "executemany"}:

            async def counted(*args: Any, **kwargs: Any) -> Any:
                self.statements += 1
                return await attr(*args, **kwargs)

            return counted
        return attr


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["sent", "failed", "escalated"])
async def test_a_result_is_one_acquisition_and_one_statement(
    db_tx: asyncpg.Connection, status: str
) -> None:
    row_id = await _sending_row(_SingleConnectionPool(db_tx), "payment_team")
    counting = _CountingConnection(db_tx)
    acquisitions = 0

    class _CountingPool(_SingleConnectionPool):
        def acquire(self) -> Any:
            nonlocal acquisitions
            acquisitions += 1
            return super().acquire()

    pool = _CountingPool(counting)  # type: ignore[arg-type]
    await record_email_result(pool, row_id, status=status)  # type: ignore[arg-type]

    assert acquisitions == 1
    assert counting.statements == 1
