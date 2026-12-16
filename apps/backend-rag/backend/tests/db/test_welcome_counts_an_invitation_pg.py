"""A portal invitation was logged as a welcome until now: for the welcome mail it still counts.

Real PostgreSQL (``db_tx``): the three reads of the audit trail in the welcome service (the
attempt limit before a requeue, the "already sent" check, the attempt limit before a send) must
count a ``portal_invitation`` row as they count a ``welcome`` row, so the two go on excluding
each other. Synthetic data only; no mail is posted (the audit insert is doubled where a send
would follow).
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

import backend.services.crm.welcome.welcome_email_service as welcome

pytestmark = pytest.mark.integration

_AUDIT_TABLE = Path(__file__).parents[2] / "db" / "migrations_v2" / "126_email_send_log.sql"


class _Pool:
    """The acquire() double the service expects, around the db_tx connection."""

    def __init__(self, conn):
        self._conn = conn

    def acquire(self):
        conn = self._conn
        cm = MagicMock()
        cm.__aenter__ = AsyncMock(return_value=conn)
        cm.__aexit__ = AsyncMock(return_value=False)
        return cm


async def _client(conn) -> int:
    # The scratch template may predate these tables; the shapes are the minimum the service
    # reads, and the rollback of db_tx removes whatever is created here.
    await conn.execute(_AUDIT_TABLE.read_text().split("-- === ROLLBACK ===")[0])
    await conn.execute(
        "CREATE TABLE IF NOT EXISTS clients (id SERIAL PRIMARY KEY, full_name TEXT, email TEXT, "
        "nationality TEXT, assigned_to TEXT)"
    )
    await conn.execute(
        "CREATE TABLE IF NOT EXISTS notification_alerts (id SERIAL PRIMARY KEY, "
        "client_id INTEGER, alert_type TEXT)"
    )
    await conn.execute(
        "CREATE TABLE IF NOT EXISTS welcome_email_queue (id SERIAL PRIMARY KEY, "
        "client_id INTEGER UNIQUE, scheduled_at TIMESTAMPTZ, created_at TIMESTAMPTZ)"
    )
    return await conn.fetchval(
        "INSERT INTO clients (full_name, email) VALUES ('zz welcome count', 'zz@example.test') "
        "RETURNING id"
    )


async def _rows(conn, client_id: int, email_type: str, status: str, count: int = 1) -> None:
    for _ in range(count):
        await conn.execute(
            "INSERT INTO email_send_log (email_type, client_id, to_email, subject, status) "
            "VALUES ($1, $2, 'zz@example.test', 's', $3)",
            email_type,
            client_id,
            status,
        )


async def _queued(conn, client_id: int) -> bool:
    return bool(
        await conn.fetchval("SELECT 1 FROM welcome_email_queue WHERE client_id = $1", client_id)
    )


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    class _Refusing:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def get(self, *a, **k):
            raise OSError("no network in this test")

    monkeypatch.setattr(welcome.httpx, "AsyncClient", _Refusing)


async def _send(pool, client_id, monkeypatch):
    # A client that reaches the audit insert is the one that gets its welcome: the insert is
    # doubled to answer "no row", which stops the send before any post.
    monkeypatch.setattr(welcome, "log_email_attempt", AsyncMock(return_value=None))
    return await welcome._send_client_welcome_impl(client_id, pool)


@pytest.mark.asyncio
async def test_a_sent_invitation_means_no_welcome(db_tx, monkeypatch):
    pool, client_id = _Pool(db_tx), await _client(db_tx)
    await _rows(db_tx, client_id, "portal_invitation", "sent")
    assert await _send(pool, client_id, monkeypatch) is welcome.WelcomeOutcome.SKIPPED


@pytest.mark.asyncio
async def test_a_sent_welcome_still_means_no_welcome(db_tx, monkeypatch):
    pool, client_id = _Pool(db_tx), await _client(db_tx)
    await _rows(db_tx, client_id, "welcome", "sent")
    assert await _send(pool, client_id, monkeypatch) is welcome.WelcomeOutcome.SKIPPED


@pytest.mark.asyncio
async def test_a_client_with_no_such_row_still_gets_the_welcome(db_tx, monkeypatch):
    pool, client_id = _Pool(db_tx), await _client(db_tx)
    await _rows(db_tx, client_id, "invoice_client", "sent", 5)
    assert await _send(pool, client_id, monkeypatch) is welcome.WelcomeOutcome.NOT_ATTEMPTED


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["failed", "escalated", "sending"])
async def test_invitation_rows_reach_the_same_limit_before_a_send(db_tx, monkeypatch, status):
    pool, client_id = _Pool(db_tx), await _client(db_tx)
    await _rows(db_tx, client_id, "portal_invitation", status, welcome.WELCOME_MAX_FAILED_ATTEMPTS)
    assert await _send(pool, client_id, monkeypatch) is welcome.WelcomeOutcome.CAPPED


@pytest.mark.asyncio
async def test_one_below_the_limit_is_still_sent(db_tx, monkeypatch):
    pool, client_id = _Pool(db_tx), await _client(db_tx)
    await _rows(db_tx, client_id, "portal_invitation", "failed", 1)
    await _rows(db_tx, client_id, "welcome", "failed", welcome.WELCOME_MAX_FAILED_ATTEMPTS - 2)
    assert await _send(pool, client_id, monkeypatch) is welcome.WelcomeOutcome.NOT_ATTEMPTED


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["failed", "escalated", "sending"])
async def test_invitation_rows_reach_the_same_limit_before_a_requeue(db_tx, status):
    pool, client_id = _Pool(db_tx), await _client(db_tx)
    await _rows(db_tx, client_id, "portal_invitation", status, welcome.WELCOME_MAX_FAILED_ATTEMPTS)
    await welcome._requeue_welcome(client_id, pool)
    assert not await _queued(db_tx, client_id)


@pytest.mark.asyncio
async def test_a_client_below_the_limit_is_requeued(db_tx):
    pool, client_id = _Pool(db_tx), await _client(db_tx)
    await _rows(db_tx, client_id, "portal_invitation", "failed", 1)
    await _rows(db_tx, client_id, "welcome", "failed", welcome.WELCOME_MAX_FAILED_ATTEMPTS - 2)
    await welcome._requeue_welcome(client_id, pool)
    assert await _queued(db_tx, client_id)


@pytest.mark.asyncio
async def test_a_client_with_neither_is_requeued(db_tx):
    pool, client_id = _Pool(db_tx), await _client(db_tx)
    await welcome._requeue_welcome(client_id, pool)
    assert await _queued(db_tx, client_id)
