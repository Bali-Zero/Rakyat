"""A birthday greeting reaches a client at most once a day (real Postgres).

The claim is one SQL statement (daily unique index OR a claim in the last 36 hours), so a mock
cannot see it. The table is the one migration 071 creates (generated UTC ``created_date``,
unique index, FK to clients). Synthetic data only; the HTTP endpoint and Zoho are fakes.

Requires the mandate-owned disposable PostgreSQL (``NUZ_UNIVERSAL_PG_SYSTEM_ID`` /
``NUZ_UNIVERSAL_PG_DSN``); skipped otherwise.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import asyncpg
import httpx
import pytest
import pytest_asyncio

from backend.migrations.migration_071_notification_alerts import UPGRADE_SQL
from backend.services.crm import birthday_notifier_service as birthday_module

_CLIENTS_SQL = """
CREATE TABLE clients (
    id serial PRIMARY KEY, full_name text, email text, status text,
    date_of_birth date, birthplace text, nationality text, custom_fields jsonb
);
"""
_NOW = datetime(2026, 12, 16, 10, 0, tzinfo=UTC)
_ADDRESS = "person.one@example.test"


class _FixedDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return _NOW


@pytest_asyncio.fixture
async def pool() -> AsyncIterator[asyncpg.Pool]:
    expected = os.environ.get("NUZ_UNIVERSAL_PG_SYSTEM_ID")
    dsn = os.environ.get("NUZ_UNIVERSAL_PG_DSN")
    if not expected or not dsn:
        pytest.skip("Requires mandate-owned disposable PostgreSQL")
    admin = await asyncpg.connect(dsn)
    schema = "birthday_claim_" + uuid4().hex
    created = None
    try:
        identity = await admin.fetchrow(
            "SELECT current_database() AS db, system_identifier::text AS system_id "
            "FROM pg_control_system()"
        )
        if dict(identity) != {"db": "universal_db_test", "system_id": expected}:
            pytest.fail("Refusing a database outside this disposable test cluster")
        await admin.execute(f'CREATE SCHEMA "{schema}"')
        created = await asyncpg.create_pool(
            dsn, min_size=1, max_size=4, server_settings={"search_path": schema}
        )
        await created.execute(_CLIENTS_SQL)
        await created.execute(UPGRADE_SQL)
        yield created
    finally:
        if created is not None:
            await created.close()
        await admin.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await admin.close()


class _Endpoint:
    """Counts every POST to the send endpoint; optionally raises instead of answering."""

    def __init__(self) -> None:
        self.posts = 0
        self.error: Exception | None = None

    def client_cls(self):
        endpoint = self

        class _Response:
            def raise_for_status(self):
                return None

            def json(self):
                return {"success": True}

        class _Client:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def post(self, *args, **kwargs):
                endpoint.posts += 1
                if endpoint.error is not None:
                    raise endpoint.error
                return _Response()

        return _Client


@pytest.fixture
def endpoint(monkeypatch) -> _Endpoint:
    fake = _Endpoint()
    monkeypatch.setattr(birthday_module.httpx, "AsyncClient", fake.client_cls())
    monkeypatch.setattr(birthday_module.asyncio, "sleep", AsyncMock())
    monkeypatch.setattr(birthday_module, "datetime", _FixedDatetime)
    return fake


@pytest.fixture
def zoho(monkeypatch) -> MagicMock:
    service = MagicMock()
    service.send_email = AsyncMock()
    monkeypatch.setattr(birthday_module, "ZohoEmailService", lambda *a, **k: service)
    return service


async def _seed(pool: asyncpg.Pool) -> int:
    client_id = await pool.fetchval(
        "INSERT INTO clients (full_name, email, status, date_of_birth)"
        " VALUES ('Person One', $1, 'active', DATE '1990-12-16') RETURNING id",
        _ADDRESS,
    )
    await pool.execute(
        "INSERT INTO clients (full_name, email, status, date_of_birth)"
        " VALUES ('Person Two', 'person.two@example.test', 'active', DATE '1990-03-05')"
    )
    return client_id


async def _rows(pool: asyncpg.Pool) -> list[tuple[str, str]]:
    records = await pool.fetch("SELECT alert_type, status FROM notification_alerts ORDER BY id")
    return [(r["alert_type"], r["status"]) for r in records]


@pytest.mark.asyncio
async def test_a_second_run_of_the_day_mails_nobody(pool, endpoint, zoho):
    await _seed(pool)
    service = birthday_module.BirthdayNotifierService(pool)

    first = await service.run_birthday_notifications()
    second = await service.run_birthday_notifications()

    assert (first["birthdays_found"], first["sent"], first["skipped_already_greeted"]) == (1, 1, 0)
    assert (second["sent"], second["failed"], second["skipped_already_greeted"]) == (0, 0, 1)
    assert endpoint.posts == 1
    zoho.send_email.assert_not_awaited()
    assert await _rows(pool) == [("birthday_email_sent", "sent")]
    subject = await pool.fetchval("SELECT email_subject FROM notification_alerts")
    assert subject and subject.strip()


@pytest.mark.asyncio
async def test_an_ambiguous_send_is_recorded_failed_and_not_repeated(pool, endpoint, zoho):
    await _seed(pool)
    service = birthday_module.BirthdayNotifierService(pool)
    endpoint.error = httpx.ReadTimeout("slow")

    first = await service.run_birthday_notifications()
    endpoint.error = None
    second = await service.run_birthday_notifications()

    assert (first["sent"], first["failed"]) == (0, 1)
    assert (second["sent"], second["skipped_already_greeted"]) == (0, 1)
    assert endpoint.posts == 1  # only the ambiguous one; the second run did not post
    zoho.send_email.assert_not_awaited()
    assert await _rows(pool) == [("birthday_email_sent", "failed")]


@pytest.mark.asyncio
async def test_a_claim_of_the_previous_utc_date_still_refuses_the_same_office_day(
    pool, endpoint, zoho
):
    client_id = await _seed(pool)
    # The office works in WITA (UTC+8): a run before and a run after 08:00 fall on two UTC
    # dates. Claim made one hour before the start of the current UTC date.
    await pool.execute(
        "INSERT INTO notification_alerts (client_id, alert_type, status, created_at)"
        " VALUES ($1, 'birthday_email_sent', 'sent',"
        " date_trunc('day', NOW() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC' - INTERVAL '1 hour')",
        client_id,
    )
    dates = await pool.fetchrow(
        "SELECT created_date, (NOW() AT TIME ZONE 'UTC')::date AS today FROM notification_alerts"
    )
    assert dates["created_date"] != dates["today"]  # the unique index alone would let it pass

    stats = await birthday_module.BirthdayNotifierService(pool).run_birthday_notifications()

    assert (stats["sent"], stats["skipped_already_greeted"]) == (0, 1)
    assert endpoint.posts == 0
    assert await pool.fetchval("SELECT count(*) FROM notification_alerts") == 1


@pytest.mark.asyncio
async def test_a_claim_a_year_old_does_not_refuse_this_years_greeting(pool, endpoint, zoho):
    client_id = await _seed(pool)
    await pool.execute(
        "INSERT INTO notification_alerts (client_id, alert_type, status, created_at)"
        " VALUES ($1, 'birthday_email_sent', 'sent', NOW() - INTERVAL '365 days')",
        client_id,
    )

    stats = await birthday_module.BirthdayNotifierService(pool).run_birthday_notifications()

    assert (stats["sent"], stats["skipped_already_greeted"]) == (1, 0)
    assert endpoint.posts == 1
    assert await _rows(pool) == [("birthday_email_sent", "sent"), ("birthday_email_sent", "sent")]
