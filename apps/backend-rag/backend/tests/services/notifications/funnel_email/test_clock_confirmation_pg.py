"""The confirmation claim and release SQL against a real PostgreSQL.

Rows are synthetic (example.test addresses). Runs against a throwaway schema cloned
from the migrated test database, like the lead-intents purge test; skips when the
isolated test Postgres is not reachable.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import AsyncIterator
from datetime import date, datetime, timedelta, timezone

import asyncpg
import pytest
import pytest_asyncio

from backend.services.notifications.funnel_email.confirmation import _address_digest
from backend.services.notifications.funnel_email.repository import (
    CONFIRMATION_SENT_KEY,
    PENDING_KEY,
    EmailSubscriptionRepository,
)
from backend.services.notifications.funnel_email.scheduler import MAX_LATE
from backend.tests.fixtures.prod_shaped_pool import init_prod_shaped_connection

_DSN = os.environ.get("TEST_DATABASE_URL", "postgresql://test:test@localhost:5433/test")
ADDR = "person@example.test"


def _dg(email: str) -> str:
    return _address_digest(email)


@pytest_asyncio.fixture
async def pool() -> AsyncIterator[asyncpg.Pool]:
    try:
        admin = await asyncpg.connect(_DSN)
    except Exception:
        pytest.skip("isolated test Postgres is not reachable")
    schema = f"clockconf_t_{uuid.uuid4().hex[:12]}"
    try:
        await admin.execute(f"CREATE SCHEMA {schema}")
        await admin.execute(
            f"SET search_path = {schema};"
            " CREATE TABLE email_subscriptions"
            " (LIKE public.email_subscriptions INCLUDING ALL);"
        )
        # production jsonb codec on the pool, private schema kept
        p = await asyncpg.create_pool(
            _DSN,
            min_size=1,
            max_size=2,
            server_settings={"search_path": schema},
            init=init_prod_shaped_connection,
        )
        try:
            yield p
        finally:
            await p.close()
    finally:
        await admin.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        await admin.close()


async def _hold(repo: EmailSubscriptionRepository, trigger: str, days: int, email: str = ADDR):
    return await repo.upsert(
        email=email,
        app="visa_clock",
        trigger_type=trigger,
        payload={"result_hash": "h1", "expiry_date": date.today().isoformat()},
        next_fire_at=None,
        pending_fire_at=datetime.now(timezone.utc) + timedelta(days=days),
    )


async def test_held_rows_are_never_due_until_confirmed(pool):
    repo = EmailSubscriptionRepository(pool)
    a = await _hold(repo, "visa_clock_d60", 60)
    await _hold(repo, "visa_clock_d30", 30)
    other = await _hold(repo, "visa_clock_d60", 60, email="other@example.test")
    assert a.next_fire_at is None and PENDING_KEY in a.payload
    assert await repo.fetch_due(max_late=MAX_LATE) == []

    assert (
        await repo.confirm_address(address_digest=_dg(ADDR), app="visa_clock") == 2
    )  # only this address, both rows
    again = await repo.get_by_id(a.id)
    assert again.next_fire_at is not None
    assert PENDING_KEY not in again.payload
    still_held = await repo.get_by_id(other.id)
    assert still_held.next_fire_at is None and PENDING_KEY in still_held.payload
    assert await repo.confirm_address(address_digest=_dg(ADDR), app="visa_clock") == 0  # idempotent


async def test_confirmed_row_becomes_due_when_its_time_comes(pool):
    repo = EmailSubscriptionRepository(pool)
    a = await _hold(repo, "visa_clock_d1", 1)
    await repo.confirm_address(address_digest=_dg(ADDR), app="visa_clock")
    await pool.execute(
        "UPDATE email_subscriptions SET next_fire_at = NOW() - INTERVAL '1 minute' WHERE id = $1",
        a.id,
    )
    assert [s.id for s in await repo.fetch_due(max_late=MAX_LATE)] == [a.id]


async def test_claim_is_taken_once_then_expires_and_can_be_released(pool):
    repo = EmailSubscriptionRepository(pool)
    a = await _hold(repo, "visa_clock_d60", 60)
    now = datetime.now(timezone.utc)
    window = now - timedelta(days=7)
    assert await repo.claim_confirmation(a.id, now=now, not_before=window) is True
    assert await repo.claim_confirmation(a.id, now=now, not_before=window) is False

    await repo.release_confirmation(a.id, stamp=now)
    assert await repo.claim_confirmation(a.id, now=now, not_before=window) is True

    later = now + timedelta(days=8)  # the earlier claim is older than the window
    assert await repo.claim_confirmation(a.id, now=later, not_before=later - timedelta(days=7))


async def test_no_claim_for_unsubscribed_confirmed_or_unknown(pool):
    repo = EmailSubscriptionRepository(pool)
    now = datetime.now(timezone.utc)
    window = now - timedelta(days=7)
    a = await _hold(repo, "visa_clock_d60", 60)
    await pool.execute("UPDATE email_subscriptions SET unsubscribed = TRUE WHERE id = $1", a.id)
    assert await repo.claim_confirmation(a.id, now=now, not_before=window) is False
    assert await repo.confirm_address(address_digest=_dg(ADDR), app="visa_clock") is None

    b = await _hold(repo, "visa_clock_d30", 30, email="b@example.test")
    await repo.confirm_address(address_digest=_dg("b@example.test"), app="visa_clock")
    assert await repo.claim_confirmation(b.id, now=now, not_before=window) is False
    assert await repo.claim_confirmation(999999, now=now, not_before=window) is False


async def test_a_passed_time_stays_held_on_confirm(pool):
    repo = EmailSubscriptionRepository(pool)
    a = await _hold(repo, "visa_clock_d1", -1)
    assert await repo.confirm_address(address_digest=_dg(ADDR), app="visa_clock") == 0
    assert (await repo.get_by_id(a.id)).next_fire_at is None


async def test_claim_limit_is_per_address_across_hashes_and_checkpoints(pool):
    repo = EmailSubscriptionRepository(pool)
    now = datetime.now(timezone.utc)
    window = now - timedelta(days=7)
    first = await _hold(repo, "visa_clock_d60", 60)
    later_row = await _hold(repo, "visa_clock_d30", 30)  # another checkpoint, same address
    assert await repo.claim_confirmation(first.id, now=now, not_before=window) is True
    assert await repo.claim_confirmation(later_row.id, now=now, not_before=window) is False

    other_hash = await repo.upsert(
        email=ADDR,
        app="visa_clock",
        trigger_type="visa_clock_d60",
        payload={"result_hash": "h2"},
        next_fire_at=None,
        pending_fire_at=now + timedelta(days=60),
    )
    assert await repo.claim_confirmation(other_hash.id, now=now, not_before=window) is False

    other_person = await _hold(repo, "visa_clock_d60", 60, email="other@example.test")
    assert await repo.claim_confirmation(other_person.id, now=now, not_before=window) is True

    later = now + timedelta(days=8)
    assert await repo.claim_confirmation(
        later_row.id, now=later, not_before=later - timedelta(days=7)
    )


async def test_the_sent_stamp_survives_confirm_and_a_new_hash_cannot_claim(pool):
    """GUILT (r2): confirm used to strip the stamp, so a new hash mailed at once."""
    repo = EmailSubscriptionRepository(pool)
    now = datetime.now(timezone.utc)
    window = now - timedelta(days=7)
    first = await _hold(repo, "visa_clock_d60", 60)
    assert await repo.claim_confirmation(first.id, now=now, not_before=window) is True
    assert await repo.confirm_address(address_digest=_dg(ADDR), app="visa_clock") == 1
    assert CONFIRMATION_SENT_KEY in (await repo.get_by_id(first.id)).payload

    h2 = await repo.upsert(
        email=ADDR,
        app="visa_clock",
        trigger_type="visa_clock_d60",
        payload={"result_hash": "h2"},
        next_fire_at=None,
        pending_fire_at=now + timedelta(days=60),
    )
    assert await repo.claim_confirmation(h2.id, now=now, not_before=window) is False
    assert h2.next_fire_at is None and PENDING_KEY in h2.payload
    # the same link (the address digest) releases the later request's future rows
    assert await repo.confirm_address(address_digest=_dg(ADDR), app="visa_clock") == 1
    assert (await repo.get_by_id(h2.id)).next_fire_at is not None


async def test_confirm_address_never_crosses_address_or_app_and_opted_out_releases_nothing(pool):
    repo = EmailSubscriptionRepository(pool)
    a = await _hold(repo, "visa_clock_d60", 60)
    b = await _hold(repo, "visa_clock_d60", 60, email="b@example.test")
    assert await repo.confirm_address(address_digest=_dg(ADDR), app="visa_match") is None
    assert await repo.confirm_address(address_digest="0" * 32, app="visa_clock") is None
    assert await repo.confirm_address(address_digest=_dg(ADDR), app="visa_clock") == 1
    assert (await repo.get_by_id(b.id)).next_fire_at is None  # B untouched
    await pool.execute("UPDATE email_subscriptions SET unsubscribed = TRUE WHERE id = $1", b.id)
    assert (
        await repo.confirm_address(address_digest=_dg("b@example.test"), app="visa_clock") is None
    )
    assert a.id != b.id


async def test_release_removes_only_its_own_stamp_and_unsubscribe_keeps_it(pool):
    repo = EmailSubscriptionRepository(pool)
    now = datetime.now(timezone.utc)
    a = await _hold(repo, "visa_clock_d60", 60)
    assert await repo.claim_confirmation(a.id, now=now, not_before=now - timedelta(days=7))
    await repo.release_confirmation(a.id, stamp=now - timedelta(seconds=1))
    assert CONFIRMATION_SENT_KEY in (await repo.get_by_id(a.id)).payload
    token = a.unsubscribe_token
    assert await repo.unsubscribe_by_token(token) == 1
    assert CONFIRMATION_SENT_KEY in (await repo.get_by_id(a.id)).payload
    again = await _hold(repo, "visa_clock_d60", 60)  # dedup returns the unsubscribed row
    assert again.id == a.id and CONFIRMATION_SENT_KEY in again.payload
    await repo.release_confirmation(a.id, stamp=now)
    assert CONFIRMATION_SENT_KEY not in (await repo.get_by_id(a.id)).payload


async def test_nothing_to_confirm_end_to_end_on_real_rows(pool, monkeypatch):
    """A confirmed address re-subscribing the same result stores no held row."""
    from backend.services.notifications.funnel_email import scheduler

    sent = []

    async def _send(**kw):
        sent.append(kw)
        return True

    monkeypatch.setattr(scheduler, "send_internal_email", _send)
    kw = {
        "email": ADDR, "visa_type": "C1", "entry_date": date.today(),
        "expiry_date": date.today() + timedelta(days=400), "result_hash": "h1",
        "whatsapp_url": "https://example.test/wa", "pool": pool,
    }  # fmt: skip
    first = await scheduler.subscribe_visa_clock(**kw)
    assert first.confirmation == scheduler.CONFIRMATION_SENT and len(sent) == 1
    repo = EmailSubscriptionRepository(pool)
    assert await repo.confirm_address(address_digest=_dg(ADDR), app="visa_clock") == 5
    again = await scheduler.subscribe_visa_clock(**kw)
    assert again.confirmation == scheduler.NOTHING_TO_CONFIRM and len(sent) == 1
