"""Real-Postgres tests: the client expiry mail switch, through every way out.

Off (the default): no provider call from any of the four ways in, and the rows
become `suppressed`, never `failed` and never left `pending`.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from datetime import datetime, timedelta, timezone
from typing import Any
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

try:  # the venv of a seat may lack apscheduler: the switch does not need the real one
    import apscheduler  # noqa: F401
except ImportError:  # pragma: no cover
    import sys
    import types

    for _name in (
        "apscheduler",
        "apscheduler.schedulers",
        "apscheduler.schedulers.asyncio",
        "apscheduler.triggers",
        "apscheduler.triggers.cron",
    ):
        sys.modules.setdefault(_name, types.ModuleType(_name))
    sys.modules["apscheduler.schedulers.asyncio"].AsyncIOScheduler = object
    sys.modules["apscheduler.triggers.cron"].CronTrigger = object

from backend.app.modules.notifications import admin_router, router, scheduler  # noqa: E402
from backend.app.modules.notifications import service as svc  # noqa: E402
from backend.app.modules.notifications.models import AlertType, ClientAlert  # noqa: E402
from backend.migrations.migration_071_notification_alerts import UPGRADE_SQL  # noqa: E402

pytestmark = pytest.mark.integration


class _Pool:
    def __init__(self, conn: asyncpg.Connection) -> None:
        self._conn = conn

    def acquire(self) -> Any:
        conn = self._conn

        class _Ctx:
            async def __aenter__(self_inner):
                return conn

            async def __aexit__(self_inner, *exc):
                return False

        return _Ctx()


@pytest_asyncio.fixture
async def conn() -> AsyncIterator[asyncpg.Connection]:
    expected = os.environ.get("NUZ_UNIVERSAL_PG_SYSTEM_ID")
    dsn = os.environ.get("NUZ_UNIVERSAL_PG_DSN")
    if not expected or not dsn:
        pytest.skip("Requires mandate-owned disposable PostgreSQL")
    connection = await asyncpg.connect(dsn)
    schema = "expiry_switch_" + uuid4().hex
    try:
        identity = await connection.fetchrow(
            "SELECT current_database() AS db, system_identifier::text AS system_id "
            "FROM pg_control_system()"
        )
        if dict(identity) != {"db": "universal_db_test", "system_id": expected}:
            pytest.fail("Refusing a database outside this disposable test cluster")
        await connection.execute(f'CREATE SCHEMA "{schema}"')
        await connection.execute(f'SET search_path TO "{schema}"')
        await connection.execute(
            "CREATE TABLE clients (id serial PRIMARY KEY, full_name text, email text)"
        )
        await connection.execute(UPGRADE_SQL)
        yield connection
    finally:
        await connection.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await connection.close()


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch) -> Mock:
    sender = Mock()
    sender.send_email = AsyncMock(return_value=True)
    monkeypatch.setattr(svc.NotificationService, "_create_provider", Mock(return_value=sender))
    monkeypatch.setattr(
        svc.NotificationService, "_get_team_leader_email", AsyncMock(return_value=None)
    )
    return sender


@pytest.fixture(autouse=True)
def _off_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(svc.CLIENT_EXPIRY_EMAILS_ENV, raising=False)


async def _client(conn: asyncpg.Connection) -> int:
    return await conn.fetchval(
        "INSERT INTO clients (full_name, email) VALUES ('Test Client', 'switch@example.com') RETURNING id"
    )


async def _alert(
    conn: asyncpg.Connection,
    client_id: int,
    *,
    status: str = "pending",
    days_ago: int = 0,
    alert_type: str = "visa_warning",
) -> int:
    created = datetime.now(timezone.utc) - timedelta(days=days_ago, minutes=1)
    return await conn.fetchval(
        """
        INSERT INTO notification_alerts
            (client_id, alert_type, status, message, email_subject, email_body, created_at)
        VALUES ($1, $4, $2, 'm', 's', '<p>b</p>', $3) RETURNING id
        """,
        client_id,
        status,
        created,
        alert_type,
    )


async def _row(conn: asyncpg.Connection, alert_id: int) -> asyncpg.Record:
    return await conn.fetchrow(
        "SELECT status, error_message, sent_at FROM notification_alerts WHERE id = $1", alert_id
    )


def _fresh_alert(client_id: int) -> ClientAlert:
    return ClientAlert(
        client_id=client_id,
        alert_type=AlertType.VISA_WARNING,
        message="m",
        email_subject="s",
        email_body="<p>b</p>",
        created_at=datetime.now(timezone.utc),
    )


async def _daily_check(conn: asyncpg.Connection, client_id: int, mp: pytest.MonkeyPatch) -> None:
    checker = Mock()
    checker.check_all_clients = Mock(return_value=[_fresh_alert(client_id)])
    mp.setattr(scheduler, "get_clients_from_db", AsyncMock(return_value=[object()]))
    mp.setattr(scheduler, "ExpiryChecker", Mock(return_value=checker))
    await scheduler.NotificationScheduler(db_pool=_Pool(conn))._daily_check()


async def _hourly_send(conn: asyncpg.Connection, client_id: int, mp: pytest.MonkeyPatch) -> None:
    await scheduler.NotificationScheduler(db_pool=_Pool(conn))._send_pending_alerts()


async def _send_pending_route(
    conn: asyncpg.Connection, client_id: int, mp: pytest.MonkeyPatch
) -> None:
    mp.setattr(router, "is_crm_admin", lambda _u: True)
    await router.send_pending_alerts(current_user={}, pool=_Pool(conn))


async def _admin_retry_route(
    conn: asyncpg.Connection, client_id: int, mp: pytest.MonkeyPatch
) -> None:
    mp.setattr(admin_router, "is_crm_admin", lambda _u: True)
    await admin_router.retry_failed_alerts(
        request=admin_router.RetryRequest(), current_user={}, pool=_Pool(conn)
    )


_WAYS = [
    pytest.param(_daily_check, "pending", id="daily_check"),
    pytest.param(_hourly_send, "pending", id="hourly_send"),
    pytest.param(_send_pending_route, "pending", id="send_pending_route"),
    pytest.param(_admin_retry_route, "failed", id="admin_retry_route"),
]


@pytest.mark.asyncio
@pytest.mark.parametrize(("way", "seed_status"), _WAYS)
async def test_off_every_way_in_sends_nothing_and_suppresses(
    conn: asyncpg.Connection,
    provider: Mock,
    monkeypatch: pytest.MonkeyPatch,
    way: Any,
    seed_status: str,
) -> None:
    cid = await _client(conn)
    seeded = await _alert(conn, cid, status=seed_status)

    await way(conn, cid, monkeypatch)

    provider.send_email.assert_not_called()
    rows = await conn.fetch("SELECT status, error_message FROM notification_alerts")
    assert rows
    assert {r["status"] for r in rows} == {"suppressed"}
    assert {r["error_message"] for r in rows} == {svc.EMAILS_OFF_REASON}
    assert (await _row(conn, seeded))["sent_at"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize(("way", "seed_status"), _WAYS)
async def test_on_every_way_in_sends_as_before(
    conn: asyncpg.Connection,
    provider: Mock,
    monkeypatch: pytest.MonkeyPatch,
    way: Any,
    seed_status: str,
) -> None:
    monkeypatch.setenv(svc.CLIENT_EXPIRY_EMAILS_ENV, "true")
    cid = await _client(conn)
    seeded = await _alert(conn, cid, status=seed_status)

    await way(conn, cid, monkeypatch)

    provider.send_email.assert_awaited()
    assert (await _row(conn, seeded))["status"] == "sent"


@pytest.mark.asyncio
async def test_the_daily_row_is_still_written_once_per_client_type_and_day(
    conn: asyncpg.Connection, provider: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    cid = await _client(conn)

    await _daily_check(conn, cid, monkeypatch)
    await _daily_check(conn, cid, monkeypatch)

    count = await conn.fetchval(
        "SELECT COUNT(*) FROM notification_alerts WHERE client_id = $1", cid
    )
    assert count == 1


@pytest.mark.asyncio
async def test_a_suppressed_or_failed_row_is_not_picked_up_after_the_switch_goes_on(
    conn: asyncpg.Connection, provider: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    cid = await _client(conn)
    await _alert(conn, cid, status="suppressed")
    await _alert(conn, cid, status="failed", alert_type="visa_critical")
    monkeypatch.setenv(svc.CLIENT_EXPIRY_EMAILS_ENV, "true")

    pending = await svc.NotificationService(
        _Pool(conn), email_provider=provider
    ).get_pending_alerts()

    assert pending == []


@pytest.mark.asyncio
async def test_only_alerts_created_today_in_bali_can_leave_when_the_switch_goes_on(
    conn: asyncpg.Connection, provider: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    cid = await _client(conn)
    await _alert(conn, cid, days_ago=2, alert_type="visa_critical")
    today = await _alert(conn, cid, days_ago=0)
    monkeypatch.setenv(svc.CLIENT_EXPIRY_EMAILS_ENV, "true")

    pending = await svc.NotificationService(
        _Pool(conn), email_provider=provider
    ).get_pending_alerts()

    assert [a.id for a in pending] == [today]


@pytest.mark.asyncio
async def test_the_team_dashboard_still_lists_a_suppressed_row(
    conn: asyncpg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    cid = await _client(conn)
    seeded = await _alert(conn, cid, status="suppressed")
    monkeypatch.setattr(admin_router, "is_crm_admin", lambda _u: True)

    data = await admin_router.get_dashboard(current_user={}, pool=_Pool(conn))

    assert [a.id for a in data.recent_alerts] == [seeded]
    assert data.recent_alerts[0].status == "suppressed"
    assert data.stats.alerts_by_status == {"suppressed": 1}
