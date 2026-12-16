"""fire_due claims each due row before sending it (at most once) — real PostgreSQL.

Rows are synthetic (example.test addresses). The sender is replaced by a
recording double in every test and the real ``send_internal_email`` is made
to raise; each test ends by asserting the recorded list. Runs against a
throwaway schema cloned from the migrated test database, like the clock
confirmation test in this folder; skips when the isolated test Postgres is
not reachable.
"""

from __future__ import annotations

import asyncio
import json
import os
import threading
import uuid
from collections.abc import AsyncIterator
from datetime import timedelta

import asyncpg
import pytest
import pytest_asyncio

from backend.services.notifications.funnel_email import scheduler
from backend.services.notifications.funnel_email.repository import EmailSubscriptionRepository

_DSN = os.environ.get("TEST_DATABASE_URL", "postgresql://test:test@localhost:5433/test")
ADDR = "person@example.test"

_PAYLOAD = {
    "result_hash": "h1",
    "visa_type": "C1",
    "expiry_date": "2030-01-01",
    "whatsapp_url": "https://example.test/wa",
}

# Set by the pool fixture so a synchronous helper (the render wrapper in the
# opt-out test) can open a second connection on the same throwaway schema.
_CURRENT_SCHEMA: str | None = None


@pytest_asyncio.fixture
async def pool() -> AsyncIterator[asyncpg.Pool]:
    global _CURRENT_SCHEMA  # noqa: PLW0603
    try:
        admin = await asyncpg.connect(_DSN)
    except Exception:
        pytest.skip("isolated test Postgres is not reachable")
    schema = f"firedue_t_{uuid.uuid4().hex[:12]}"
    _CURRENT_SCHEMA = schema
    try:
        await admin.execute(f"CREATE SCHEMA {schema}")
        await admin.execute(
            f"SET search_path = {schema};"
            " CREATE TABLE email_subscriptions"
            " (LIKE public.email_subscriptions INCLUDING ALL);"
        )
        p = await asyncpg.create_pool(
            _DSN, min_size=1, max_size=2, server_settings={"search_path": schema}
        )
        try:
            yield p
        finally:
            await p.close()
    finally:
        await admin.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        await admin.close()


@pytest.fixture(autouse=True)
def recorded_mail(monkeypatch):
    """Recording double for the sender; the real sender must never be reached."""
    mails: list[dict] = []

    async def recorder(**kw):
        mails.append(kw)
        return True

    async def boom(**kw):
        raise AssertionError("real sender reached")

    monkeypatch.setattr(scheduler, "send_internal_email", recorder)
    monkeypatch.setattr("backend.app.services.internal_email.send_internal_email", boom)
    return mails


async def _insert_row(
    pool,
    *,
    email=ADDR,
    trigger="visa_clock_d7",
    due_minutes=1,
    unsubscribed=False,
    payload=None,
):
    """Insert a row. ``due_minutes`` in the past = due now; negative = future."""
    return await pool.fetchrow(
        """
        INSERT INTO email_subscriptions
            (email, app, context_hash, trigger_type, next_fire_at,
             unsubscribed, unsubscribe_token, payload)
        VALUES ($1, 'visa_clock', 'h1', $2, NOW() - make_interval(mins => $3),
                $4, $5, $6::jsonb)
        RETURNING id, next_fire_at
        """,
        email,
        trigger,
        due_minutes,
        unsubscribed,
        uuid.uuid4().hex[:28],
        json.dumps(payload if payload is not None else _PAYLOAD),
    )


def _run_update_in_thread(sql: str, *args) -> None:
    """Run one UPDATE from a sync context (inside ``_render``), on this schema."""

    async def _u():
        conn = await asyncpg.connect(_DSN, server_settings={"search_path": _CURRENT_SCHEMA})
        try:
            await conn.execute(sql, *args)
        finally:
            await conn.close()

    t = threading.Thread(target=lambda: asyncio.run(_u()))
    t.start()
    t.join()


async def test_overlapping_runs_send_exactly_one_mail(pool, recorded_mail, monkeypatch):
    row = await _insert_row(pool, due_minutes=1)

    async def slow_recorder(**kw):
        await asyncio.sleep(0.3)  # hold the send so the second run overlaps it
        recorded_mail.append(kw)
        return True

    async def boom(**kw):
        raise AssertionError("real sender reached")

    monkeypatch.setattr(scheduler, "send_internal_email", slow_recorder)
    monkeypatch.setattr("backend.app.services.internal_email.send_internal_email", boom)

    async def delayed():
        await asyncio.sleep(0.1)
        return await scheduler.fire_due(pool=pool)

    first, second = await asyncio.gather(scheduler.fire_due(pool=pool), delayed())
    assert len(recorded_mail) == 1 and recorded_mail[0]["to"] == ADDR
    after = await pool.fetchrow(
        "SELECT next_fire_at, fired_count FROM email_subscriptions WHERE id = $1", row["id"]
    )
    assert after["next_fire_at"] is None and after["fired_count"] == 1
    assert first["sent"] + second["sent"] == 1


async def test_opt_out_between_read_and_send_sends_nothing(pool, recorded_mail, monkeypatch):
    row = await _insert_row(pool, due_minutes=1)
    real_render = scheduler._render

    def render_and_opt_out(sub):
        # the owner unsubscribes while the batch is rendering: still before the claim
        _run_update_in_thread(
            "UPDATE email_subscriptions SET unsubscribed = TRUE WHERE id = $1", row["id"]
        )
        return real_render(sub)

    monkeypatch.setattr(scheduler, "_render", render_and_opt_out)
    result = await scheduler.fire_due(pool=pool)
    assert recorded_mail == []
    assert result["sent"] == 0
    after = await pool.fetchrow(
        "SELECT fired_count, unsubscribed FROM email_subscriptions WHERE id = $1", row["id"]
    )
    assert after["fired_count"] == 0 and after["unsubscribed"] is True


async def test_claim_fire_true_once_then_false_and_honours_opt_out_and_stale_read(pool):
    repo = EmailSubscriptionRepository(pool)

    row = await _insert_row(pool, due_minutes=1)
    assert await repo.claim_fire(row["id"], expected_next_fire_at=row["next_fire_at"]) is True
    assert await repo.claim_fire(row["id"], expected_next_fire_at=row["next_fire_at"]) is False
    after = await pool.fetchrow(
        "SELECT next_fire_at, fired_count FROM email_subscriptions WHERE id = $1", row["id"]
    )
    assert after["next_fire_at"] is None and after["fired_count"] == 1

    opted_out = await _insert_row(pool, due_minutes=1, email="optedout@example.test")
    await pool.execute(
        "UPDATE email_subscriptions SET unsubscribed = TRUE WHERE id = $1", opted_out["id"]
    )
    assert (
        await repo.claim_fire(opted_out["id"], expected_next_fire_at=opted_out["next_fire_at"])
        is False
    )
    left = await pool.fetchrow(
        "SELECT fired_count FROM email_subscriptions WHERE id = $1", opted_out["id"]
    )
    assert left["fired_count"] == 0

    stale = await _insert_row(pool, due_minutes=1, email="stale@example.test")
    wrong_read = stale["next_fire_at"] + timedelta(seconds=1)
    assert await repo.claim_fire(stale["id"], expected_next_fire_at=wrong_read) is False


async def test_control_one_due_row_one_run_sends_one_mail(pool, recorded_mail):
    row = await _insert_row(pool, due_minutes=1)
    result = await scheduler.fire_due(pool=pool)
    assert result == {"due": 1, "sent": 1, "skipped_render": 0}
    assert len(recorded_mail) == 1 and recorded_mail[0]["to"] == ADDR
    after = await pool.fetchrow(
        "SELECT next_fire_at, fired_count FROM email_subscriptions WHERE id = $1", row["id"]
    )
    assert after["next_fire_at"] is None and after["fired_count"] == 1


async def test_control_future_and_unsubscribed_rows_are_never_mailed(pool, recorded_mail):
    await _insert_row(pool, due_minutes=-1440, email="future@example.test")
    await _insert_row(pool, due_minutes=1, unsubscribed=True, email="out@example.test")
    result = await scheduler.fire_due(pool=pool)
    assert result == {"due": 0, "sent": 0, "skipped_render": 0}
    assert recorded_mail == []


async def test_control_a_row_whose_render_raises_is_skipped_with_no_db_write(pool, recorded_mail):
    row = await _insert_row(pool, due_minutes=1, trigger="no_such_trigger", payload={})
    result = await scheduler.fire_due(pool=pool)
    assert result == {"due": 1, "sent": 0, "skipped_render": 1}
    assert recorded_mail == []
    after = await pool.fetchrow(
        "SELECT next_fire_at, fired_count FROM email_subscriptions WHERE id = $1", row["id"]
    )
    assert after["fired_count"] == 0 and after["next_fire_at"] is not None  # still due


async def test_a_crash_between_claim_and_send_loses_that_one_reminder(
    pool, recorded_mail, monkeypatch
):
    """Q-C1 (at most once): the claim survives a crash, so the row is never resent."""
    row = await _insert_row(pool, due_minutes=1)

    async def raiser(**kw):
        raise RuntimeError("process died after the claim, before the send")

    monkeypatch.setattr(scheduler, "send_internal_email", raiser)
    with pytest.raises(RuntimeError):
        await scheduler.fire_due(pool=pool)

    after = await pool.fetchrow(
        "SELECT next_fire_at, fired_count FROM email_subscriptions WHERE id = $1", row["id"]
    )
    assert after["fired_count"] == 1 and after["next_fire_at"] is None  # claimed, stays claimed

    async def recorder(**kw):
        recorded_mail.append(kw)
        return True

    monkeypatch.setattr(scheduler, "send_internal_email", recorder)
    again = await scheduler.fire_due(pool=pool)
    assert again["due"] == 0 and again["sent"] == 0
    assert recorded_mail == []  # the crash did not resend the reminder
