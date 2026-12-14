"""
Outbox lifecycle tests — CRIT-2.

Covers:
1. enqueue_welcome inserts a pending row.
2. enqueue_welcome is idempotent (second call → no duplicate row).
3. flush_outbox sends and marks the row sent + stamps idempotency column.
4. flush_outbox records retry on transient failure.
5. flush_outbox moves to failed_dlq after 5 attempts.
6. enqueue_commission_earned inserts a pending row for a paid commission.
7. enqueue_commission_earned is idempotent.
"""

from __future__ import annotations

import asyncio
import os
import uuid
from decimal import Decimal
from unittest.mock import patch

import asyncpg
import pytest

import backend.services.crm.partners.emails as emails_mod
from backend.services.crm.partners.emails import (
    MailNotConfiguredError,
    enqueue_commission_earned,
    enqueue_welcome,
    flush_outbox,
)
from backend.services.crm.partners.repository import PartnersRepository


@pytest.fixture(autouse=True)
def _mail_configured(monkeypatch):
    """flush_outbox checks the mail config first; _post_email itself is mocked per test."""
    monkeypatch.setenv("NOTIFICATIONS_ENDPOINT", "http://mail.test/send-email")
    monkeypatch.setenv("NOTIFICATIONS_X_API_KEY", "zz-test")


@pytest.mark.asyncio
async def test_enqueue_welcome_inserts_outbox_row(db_conn, partner_factory):
    """enqueue_welcome must insert one pending outbox row."""
    pid = await partner_factory()
    with patch(
        "backend.services.crm.partners.emails._build_pricing_services",
        return_value=[],
    ):
        await enqueue_welcome(db_conn, uuid.UUID(int=pid.int))

    row = await db_conn.fetchrow(
        "SELECT email_type, partner_id, status FROM partner_email_outbox WHERE partner_id = $1",
        uuid.UUID(int=pid.int),
    )
    assert row is not None, "Expected outbox row after enqueue_welcome"
    assert row["email_type"] == "welcome"
    assert row["status"] == "pending"


@pytest.mark.asyncio
async def test_enqueue_welcome_idempotent(db_conn, partner_factory):
    """Calling enqueue_welcome twice must produce exactly one outbox row."""
    pid = await partner_factory()
    with patch(
        "backend.services.crm.partners.emails._build_pricing_services",
        return_value=[],
    ):
        await enqueue_welcome(db_conn, uuid.UUID(int=pid.int))
        await enqueue_welcome(db_conn, uuid.UUID(int=pid.int))

    count = await db_conn.fetchval(
        "SELECT COUNT(*) FROM partner_email_outbox WHERE partner_id = $1",
        uuid.UUID(int=pid.int),
    )
    assert count == 1, f"Expected 1 outbox row, got {count} (idempotency broken)"


@pytest.mark.asyncio
async def test_flush_outbox_sends_and_marks_sent(db_conn, partner_factory, monkeypatch):
    """flush_outbox sends pending row, marks it sent, stamps welcome_email_sent_at."""
    pid = await partner_factory()
    with patch(
        "backend.services.crm.partners.emails._build_pricing_services",
        return_value=[],
    ):
        await enqueue_welcome(db_conn, uuid.UUID(int=pid.int))

    sent_calls: list[dict] = []

    async def fake_post(*, to, cc, subject, body):
        sent_calls.append({"to": to, "subject": subject})

    monkeypatch.setattr(emails_mod, "_post_email", fake_post)

    result = await flush_outbox(db_conn)
    assert result == {"sent": 1, "retried": 0, "dlq": 0}, f"Unexpected result: {result}"
    assert len(sent_calls) == 1

    status = await db_conn.fetchval(
        "SELECT status FROM partner_email_outbox WHERE partner_id = $1",
        uuid.UUID(int=pid.int),
    )
    assert status == "sent"

    # Idempotency column on the source record must be stamped
    sent_at = await db_conn.fetchval(
        "SELECT welcome_email_sent_at FROM partners WHERE id = $1",
        uuid.UUID(int=pid.int),
    )
    assert sent_at is not None, "welcome_email_sent_at must be set after flush"


@pytest.mark.asyncio
async def test_flush_outbox_retries_on_transient_failure(db_conn, partner_factory, monkeypatch):
    """flush_outbox must record the error and schedule a retry on failure."""
    pid = await partner_factory()
    with patch(
        "backend.services.crm.partners.emails._build_pricing_services",
        return_value=[],
    ):
        await enqueue_welcome(db_conn, uuid.UUID(int=pid.int))

    async def fake_post(*, to, cc, subject, body):
        raise RuntimeError("brevo unreachable")

    monkeypatch.setattr(emails_mod, "_post_email", fake_post)

    result = await flush_outbox(db_conn)
    assert result["retried"] == 1
    assert result["sent"] == 0
    assert result["dlq"] == 0

    row = await db_conn.fetchrow(
        "SELECT status, attempts, last_error FROM partner_email_outbox WHERE partner_id = $1",
        uuid.UUID(int=pid.int),
    )
    assert row["status"] == "pending", "Should remain pending after first failure"
    assert row["attempts"] == 1
    assert "brevo unreachable" in row["last_error"]


@pytest.mark.asyncio
async def test_flush_outbox_dlq_after_5_attempts(db_conn, partner_factory, monkeypatch):
    """After 5 flush failures the row must move to failed_dlq."""
    pid = await partner_factory()
    with patch(
        "backend.services.crm.partners.emails._build_pricing_services",
        return_value=[],
    ):
        await enqueue_welcome(db_conn, uuid.UUID(int=pid.int))

    async def fake_post(*, to, cc, subject, body):
        raise RuntimeError("permanent failure")

    monkeypatch.setattr(emails_mod, "_post_email", fake_post)

    for _ in range(5):
        # Reset next_retry_at so the row is picked up each iteration
        await db_conn.execute(
            "UPDATE partner_email_outbox "
            "SET next_retry_at = now() - interval '1 minute' "
            "WHERE partner_id = $1",
            uuid.UUID(int=pid.int),
        )
        await flush_outbox(db_conn)

    row = await db_conn.fetchrow(
        "SELECT status, attempts FROM partner_email_outbox WHERE partner_id = $1",
        uuid.UUID(int=pid.int),
    )
    assert row["status"] == "failed_dlq", f"Expected failed_dlq, got {row['status']}"
    assert row["attempts"] >= 5


@pytest.mark.asyncio
async def test_enqueue_commission_earned_inserts_outbox_row(
    db_conn, partner_factory, commission_factory
):
    """enqueue_commission_earned must insert one pending outbox row for a paid commission."""
    pid = await partner_factory()
    cid = await commission_factory(
        partner_id=pid,
        status="paid",
        net_amount_idr=Decimal("500000"),
    )
    await enqueue_commission_earned(db_conn, uuid.UUID(int=cid.int))

    row = await db_conn.fetchrow(
        "SELECT email_type, commission_id, status FROM partner_email_outbox "
        "WHERE commission_id = $1",
        uuid.UUID(int=cid.int),
    )
    assert row is not None, "Expected outbox row after enqueue_commission_earned"
    assert row["email_type"] == "commission_earned"
    assert row["status"] == "pending"


@pytest.mark.asyncio
async def test_enqueue_commission_earned_idempotent(db_conn, partner_factory, commission_factory):
    """Calling enqueue_commission_earned twice must produce exactly one outbox row."""
    pid = await partner_factory()
    cid = await commission_factory(
        partner_id=pid,
        status="paid",
        net_amount_idr=Decimal("500000"),
    )
    await enqueue_commission_earned(db_conn, uuid.UUID(int=cid.int))
    await enqueue_commission_earned(db_conn, uuid.UUID(int=cid.int))

    count = await db_conn.fetchval(
        "SELECT COUNT(*) FROM partner_email_outbox WHERE commission_id = $1",
        uuid.UUID(int=cid.int),
    )
    assert count == 1, f"Expected 1 outbox row, got {count} (idempotency broken)"


async def _queued(db_conn, partner_factory) -> uuid.UUID:
    pid = uuid.UUID(int=(await partner_factory()).int)
    with patch(
        "backend.services.crm.partners.emails._build_pricing_services",
        return_value=[],
    ):
        await enqueue_welcome(db_conn, pid)
    return pid


async def _outbox(db_conn, pid) -> dict:
    return dict(
        await db_conn.fetchrow(
            "SELECT id, status, attempts, last_error FROM partner_email_outbox "
            "WHERE partner_id = $1",
            pid,
        )
    )


@pytest.mark.asyncio
async def test_two_concurrent_flushes_send_each_mail_once(db_conn, partner_factory, monkeypatch):
    """A row leased by one flush is invisible to a flush on another connection."""
    await _queued(db_conn, partner_factory)
    search_path = await db_conn.fetchval("SHOW search_path")
    other = await asyncpg.connect(
        os.environ.get("TEST_DATABASE_URL", "postgresql://nuzantara@localhost:5432/nuzantara_test")
    )
    first = None
    try:
        await other.execute(f"SET search_path TO {search_path}")
        sends: list[str] = []
        gate = asyncio.Event()

        async def slow_post(*, to, cc, subject, body):
            sends.append(subject)
            if len(sends) == 1:  # only the first sender is held mid-send
                await asyncio.wait_for(gate.wait(), timeout=10)

        monkeypatch.setattr(emails_mod, "_post_email", slow_post)
        first = asyncio.create_task(flush_outbox(db_conn))
        for _ in range(500):  # bounded poll: 5 s
            if sends:
                break
            await asyncio.sleep(0.01)
        assert sends, "the first flush never reached its send"
        # first one is mid-send, its row is leased
        second = await asyncio.wait_for(flush_outbox(other), timeout=10)
        gate.set()
        first_result = await asyncio.wait_for(first, timeout=10)
    finally:
        if first is not None and not first.done():
            first.cancel()
        await other.close()

    assert second == {"sent": 0, "retried": 0, "dlq": 0}
    assert first_result == {"sent": 1, "retried": 0, "dlq": 0}
    assert len(sends) == 1


@pytest.mark.asyncio
async def test_a_failed_mark_sent_after_a_send_does_not_requeue(
    db_conn, partner_factory, monkeypatch
):
    pid = await _queued(db_conn, partner_factory)

    async def ok_post(*, to, cc, subject, body):
        return None

    async def boom(self, outbox_id):
        raise RuntimeError("db blip")

    retries: list[object] = []

    async def spy_retry(self, outbox_id, error):
        retries.append(outbox_id)

    monkeypatch.setattr(emails_mod, "_post_email", ok_post)
    monkeypatch.setattr(PartnersRepository, "mark_outbox_sent", boom)
    monkeypatch.setattr(PartnersRepository, "mark_outbox_retry", spy_retry)

    result = await flush_outbox(db_conn)

    assert result == {"sent": 1, "retried": 0, "dlq": 0}
    assert retries == []
    assert (await _outbox(db_conn, pid))["attempts"] == 0


@pytest.mark.asyncio
async def test_status_guards_leave_a_sent_row_alone(db_conn, partner_factory):
    pid = await _queued(db_conn, partner_factory)
    repo = PartnersRepository(db_conn)
    row = await _outbox(db_conn, pid)
    await repo.mark_outbox_sent(row["id"])
    await repo.mark_outbox_retry(row["id"], "late failure")
    after = await _outbox(db_conn, pid)
    assert after["status"] == "sent"
    assert after["attempts"] == 0
    assert after["last_error"] is None


@pytest.mark.asyncio
async def test_missing_mail_config_touches_no_row(db_conn, partner_factory, monkeypatch):
    pid = await _queued(db_conn, partner_factory)
    before = await db_conn.fetchrow(
        "SELECT attempts, next_retry_at FROM partner_email_outbox WHERE partner_id = $1", pid
    )
    monkeypatch.delenv("NOTIFICATIONS_ENDPOINT")

    with pytest.raises(MailNotConfiguredError):
        await flush_outbox(db_conn)

    after = await db_conn.fetchrow(
        "SELECT attempts, next_retry_at FROM partner_email_outbox WHERE partner_id = $1", pid
    )
    assert dict(after) == dict(before)
    assert (await _outbox(db_conn, pid))["status"] == "pending"


@pytest.mark.asyncio
async def test_dlq_requeue_works_and_is_idempotent(db_conn, partner_factory, monkeypatch):
    pid = await _queued(db_conn, partner_factory)
    repo = PartnersRepository(db_conn)
    row = await _outbox(db_conn, pid)
    assert await repo.requeue_failed_outbox(row["id"]) is False  # still pending

    await db_conn.execute(
        "UPDATE partner_email_outbox SET status='failed_dlq', attempts=5, "
        "last_error='x' WHERE id = $1",
        row["id"],
    )
    assert await repo.requeue_failed_outbox(row["id"]) is True
    assert await repo.requeue_failed_outbox(row["id"]) is False
    after = await _outbox(db_conn, pid)
    assert after["status"] == "pending"
    assert after["attempts"] == 0

    async def ok_post(*, to, cc, subject, body):
        return None

    monkeypatch.setattr(emails_mod, "_post_email", ok_post)
    assert await flush_outbox(db_conn) == {"sent": 1, "retried": 0, "dlq": 0}
