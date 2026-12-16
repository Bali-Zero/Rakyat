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
import logging
import os
import re
import threading
import uuid
from collections.abc import AsyncIterator
from datetime import date, datetime, timedelta, timezone

import asyncpg
import pytest
import pytest_asyncio

from backend.app.routers import funnel_email as funnel_email_router
from backend.services.notifications.funnel_email import scheduler
from backend.services.notifications.funnel_email.confirmation import _address_digest
from backend.services.notifications.funnel_email.repository import (
    MISSED_KEY,
    PENDING_KEY,
    EmailSubscriptionRepository,
    context_hash,
)
from backend.tests.fixtures.prod_shaped_pool import init_prod_shaped_connection

_DSN = os.environ.get("TEST_DATABASE_URL", "postgresql://test:test@localhost:5433/test")
ADDR = "person@example.test"
MAX_LATE = scheduler.MAX_LATE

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
        # The pool carries the production jsonb codec: a jsonb value comes back decoded
        # and a text-bound parameter is the only way to store an object.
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


@pytest_asyncio.fixture
async def plain_pool() -> AsyncIterator[asyncpg.Pool]:
    """The same throwaway schema on a pool WITHOUT the codec (the old test shape)."""
    try:
        admin = await asyncpg.connect(_DSN)
    except Exception:
        pytest.skip("isolated test Postgres is not reachable")
    schema = f"firedue_p_{uuid.uuid4().hex[:12]}"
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
                $4, $5, $6::text::jsonb)
        RETURNING id, next_fire_at
        """,
        email,
        trigger,
        due_minutes,
        unsubscribed,
        uuid.uuid4().hex[:28],
        json.dumps(payload if payload is not None else _PAYLOAD),
    )  # bound as text: the codec of the pool must not encode it a second time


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
    assert (
        await repo.claim_fire(
            row["id"], expected_next_fire_at=row["next_fire_at"], max_late=MAX_LATE
        )
        is True
    )
    assert (
        await repo.claim_fire(
            row["id"], expected_next_fire_at=row["next_fire_at"], max_late=MAX_LATE
        )
        is False
    )
    after = await pool.fetchrow(
        "SELECT next_fire_at, fired_count FROM email_subscriptions WHERE id = $1", row["id"]
    )
    assert after["next_fire_at"] is None and after["fired_count"] == 1

    opted_out = await _insert_row(pool, due_minutes=1, email="optedout@example.test")
    await pool.execute(
        "UPDATE email_subscriptions SET unsubscribed = TRUE WHERE id = $1", opted_out["id"]
    )
    assert (
        await repo.claim_fire(
            opted_out["id"], expected_next_fire_at=opted_out["next_fire_at"], max_late=MAX_LATE
        )
        is False
    )
    left = await pool.fetchrow(
        "SELECT fired_count FROM email_subscriptions WHERE id = $1", opted_out["id"]
    )
    assert left["fired_count"] == 0

    stale = await _insert_row(pool, due_minutes=1, email="stale@example.test")
    wrong_read = stale["next_fire_at"] + timedelta(seconds=1)
    assert (
        await repo.claim_fire(stale["id"], expected_next_fire_at=wrong_read, max_late=MAX_LATE)
        is False
    )


async def test_control_one_due_row_one_run_sends_one_mail(pool, recorded_mail):
    row = await _insert_row(pool, due_minutes=1)
    result = await scheduler.fire_due(pool=pool)
    assert result == {"due": 1, "sent": 1, "skipped_render": 0, "failed": 0, "missed": 0}
    assert len(recorded_mail) == 1 and recorded_mail[0]["to"] == ADDR
    after = await pool.fetchrow(
        "SELECT next_fire_at, fired_count FROM email_subscriptions WHERE id = $1", row["id"]
    )
    assert after["next_fire_at"] is None and after["fired_count"] == 1


async def test_control_future_and_unsubscribed_rows_are_never_mailed(pool, recorded_mail):
    await _insert_row(pool, due_minutes=-1440, email="future@example.test")
    await _insert_row(pool, due_minutes=1, unsubscribed=True, email="out@example.test")
    result = await scheduler.fire_due(pool=pool)
    assert result == {"due": 0, "sent": 0, "skipped_render": 0, "failed": 0, "missed": 0}
    assert recorded_mail == []


async def test_control_a_row_whose_render_raises_is_skipped_with_no_db_write(pool, recorded_mail):
    row = await _insert_row(pool, due_minutes=1, trigger="no_such_trigger", payload={})
    result = await scheduler.fire_due(pool=pool)
    assert result == {"due": 1, "sent": 0, "skipped_render": 1, "failed": 0, "missed": 0}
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


# ---------------------------------------------------------------------------
# A reminder that is late is not mailed (MAX_LATE), a failed send is not "sent"
# ---------------------------------------------------------------------------

LATE_OK = 14 * 60 + 50  # minutes: still inside the window
LATE_TOO = 15 * 60 + 10  # minutes: past it


async def _state(pool, row_id):
    return await pool.fetchrow(
        "SELECT next_fire_at, fired_count, unsubscribed, payload FROM email_subscriptions"
        " WHERE id = $1",
        row_id,
    )


async def test_14h50_late_is_mailed_and_15h10_late_is_missed_once(pool, recorded_mail):
    ok = await _insert_row(pool, due_minutes=LATE_OK, email="ok@example.test")
    late = await _insert_row(pool, due_minutes=LATE_TOO, email="late@example.test")
    result = await scheduler.fire_due(pool=pool)
    assert result == {"due": 1, "sent": 1, "skipped_render": 0, "failed": 0, "missed": 1}
    assert [m["to"] for m in recorded_mail] == ["ok@example.test"]
    after = await _state(pool, late["id"])
    assert after["next_fire_at"] is None and after["fired_count"] == 0
    kept = after["payload"]
    assert datetime.fromisoformat(kept[MISSED_KEY]) == late["next_fire_at"]
    assert kept[MISSED_KEY].endswith("+00:00")  # ISO text in UTC
    assert {k: v for k, v in kept.items() if k != MISSED_KEY} == _PAYLOAD
    assert (await _state(pool, ok["id"]))["fired_count"] == 1

    again = await scheduler.fire_due(pool=pool)
    assert again == {"due": 0, "sent": 0, "skipped_render": 0, "failed": 0, "missed": 0}
    assert len(recorded_mail) == 1


async def test_three_late_reminders_of_one_person_and_one_of_today_send_one_mail(
    pool, recorded_mail
):
    for trig, days in (("visa_clock_d30", 4), ("visa_clock_d14", 3), ("visa_clock_d7", 2)):
        await _insert_row(pool, trigger=trig, due_minutes=days * 24 * 60)
    today = await _insert_row(pool, trigger="visa_clock_d1", due_minutes=30)
    result = await scheduler.fire_due(pool=pool)
    assert result == {"due": 1, "sent": 1, "skipped_render": 0, "failed": 0, "missed": 3}
    assert len(recorded_mail) == 1 and recorded_mail[0]["to"] == ADDR
    assert (
        "d1" in recorded_mail[0]["log_context"]
        or "visa_clock_d1" in recorded_mail[0]["log_context"]
    )
    assert (await _state(pool, today["id"]))["fired_count"] == 1


async def test_an_opted_out_late_row_is_left_exactly_as_it_was(pool, recorded_mail):
    row = await _insert_row(pool, due_minutes=LATE_TOO, unsubscribed=True)
    before = dict(await _state(pool, row["id"]))
    result = await scheduler.fire_due(pool=pool)
    assert result["missed"] == 0 and result["sent"] == 0
    assert dict(await _state(pool, row["id"])) == before
    assert recorded_mail == []


async def test_a_row_whose_render_fails_stays_due_that_day_and_is_missed_after(pool, recorded_mail):
    row = await _insert_row(pool, due_minutes=60, trigger="no_such_trigger", payload={})
    first = await scheduler.fire_due(pool=pool)
    assert first["due"] == 1 and first["skipped_render"] == 1 and first["missed"] == 0
    assert (await _state(pool, row["id"]))["next_fire_at"] == row["next_fire_at"]

    await pool.execute(
        "UPDATE email_subscriptions SET next_fire_at = NOW() - make_interval(mins => $2)"
        " WHERE id = $1",
        row["id"],
        LATE_TOO,
    )
    second = await scheduler.fire_due(pool=pool)
    assert second == {"due": 0, "sent": 0, "skipped_render": 0, "failed": 0, "missed": 1}
    after = await _state(pool, row["id"])
    assert after["next_fire_at"] is None and after["fired_count"] == 0
    assert MISSED_KEY in after["payload"]
    assert recorded_mail == []


async def test_two_runs_that_both_read_the_row_before_either_claims_send_one_mail(
    pool, recorded_mail, monkeypatch
):
    await _insert_row(pool, due_minutes=1)
    real_fetch = EmailSubscriptionRepository.fetch_due
    arrived = 0
    both_read = asyncio.Event()

    async def held_fetch(self, *a, **kw):
        nonlocal arrived
        rows = await real_fetch(self, *a, **kw)
        arrived += 1
        if arrived == 2:
            both_read.set()
        await asyncio.wait_for(both_read.wait(), timeout=10)  # neither claims before both read
        return rows

    monkeypatch.setattr(EmailSubscriptionRepository, "fetch_due", held_fetch)
    first, second = await asyncio.gather(
        scheduler.fire_due(pool=pool), scheduler.fire_due(pool=pool)
    )
    assert first["due"] == 1 and second["due"] == 1  # both saw the same row
    assert len(recorded_mail) == 1
    assert first["sent"] + second["sent"] == 1


async def test_a_sender_that_returns_false_is_failed_not_sent_and_not_retried(
    pool, recorded_mail, monkeypatch, caplog
):
    row = await _insert_row(pool, due_minutes=1)

    async def refuses(**kw):
        recorded_mail.append(kw)
        return False

    monkeypatch.setattr(scheduler, "send_internal_email", refuses)
    with caplog.at_level(logging.DEBUG):
        result = await scheduler.fire_due(pool=pool)
    assert result == {"due": 1, "sent": 0, "skipped_render": 0, "failed": 1, "missed": 0}
    after = await _state(pool, row["id"])
    assert after["next_fire_at"] is None and after["fired_count"] == 1  # claim stays
    assert ADDR not in caplog.text and "example.test" not in caplog.text
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert (
        str(row["id"]) in warnings[0].getMessage() and "visa_clock_d7" in warnings[0].getMessage()
    )
    again = await scheduler.fire_due(pool=pool)
    assert again["due"] == 0 and len(recorded_mail) == 1


async def test_the_send_keeps_the_fallback_providers(pool, recorded_mail):
    """A keyed mail goes to one provider only, so a reminder carries no key."""
    await _insert_row(pool, due_minutes=1)
    await scheduler.fire_due(pool=pool)
    assert not recorded_mail[0].get("idempotency_key")


async def test_every_reminder_fires_at_0100_utc_so_the_window_ends_at_midnight_wita(
    pool, recorded_mail
):
    wita = timezone(timedelta(hours=8))
    await scheduler.subscribe_visa_clock(
        email=ADDR, visa_type="C1", entry_date=date(2099, 1, 1), expiry_date=date(2099, 6, 30),
        result_hash="h9", whatsapp_url="https://example.test/wa", pool=pool,
    )  # fmt: skip
    await scheduler.subscribe_visa_match_prearrival(
        email=ADDR, recommended_visa="B211", arrival_date=date(2099, 9, 15),
        pre_arrival_steps=[], result_hash="h9", whatsapp_url="https://example.test/wa", pool=pool,
    )  # fmt: skip
    rows = await pool.fetch("SELECT trigger_type, next_fire_at, payload FROM email_subscriptions")
    times = []
    for r in rows:
        held = r["payload"].get(PENDING_KEY)
        times.append((r["trigger_type"], r["next_fire_at"] or datetime.fromisoformat(held)))
    assert len(times) == 6
    assert {t for t, _ in times} == {
        "visa_clock_d60", "visa_clock_d30", "visa_clock_d14", "visa_clock_d7", "visa_clock_d1",
        "visa_match_prearrival_d7",
    }  # fmt: skip
    for trigger, at in times:
        assert (at.hour, at.minute, at.second) == (1, 0, 0), trigger
        end = (at + scheduler.MAX_LATE).astimezone(wita)
        assert end.time().isoformat() == "00:00:00", trigger  # midnight WITA ...
        assert end.date() == at.astimezone(wita).date() + timedelta(days=1), (
            trigger
        )  # ... of that day


async def test_a_missed_row_behaves_like_a_sent_one_for_a_later_subscribe(pool, recorded_mail):
    repo = EmailSubscriptionRepository(pool)
    held = await repo.upsert(
        email=ADDR, app="visa_clock", trigger_type="visa_clock_d7", payload=_PAYLOAD,
        next_fire_at=None, pending_fire_at=datetime.now(timezone.utc) + timedelta(days=5),
    )  # fmt: skip
    digest = _address_digest(ADDR)
    assert await repo.confirm_address(address_digest=digest, app="visa_clock") == 1
    await pool.execute(
        "UPDATE email_subscriptions SET next_fire_at = NOW() - make_interval(mins => $2)"
        " WHERE id = $1",
        held.id,
        LATE_TOO,
    )
    assert await repo.expire_late(max_late=scheduler.MAX_LATE) == 1
    missed = await _state(pool, held.id)
    again = await repo.upsert(
        email=ADDR, app="visa_clock", trigger_type="visa_clock_d7", payload=_PAYLOAD,
        next_fire_at=None, pending_fire_at=datetime.now(timezone.utc) + timedelta(days=5),
    )  # fmt: skip
    assert again.id == held.id and again.next_fire_at is None
    assert PENDING_KEY not in again.payload  # not held again: no reason for a second confirmation
    assert dict(await _state(pool, held.id)) == dict(missed)
    now = datetime.now(timezone.utc)
    assert (
        await repo.claim_confirmation(held.id, now=now, not_before=now - timedelta(days=7)) is False
    )
    assert await repo.confirm_address(address_digest=digest, app="visa_clock") == 0
    assert await pool.fetchval("SELECT COUNT(*) FROM email_subscriptions") == 1
    assert await repo.fetch_due(max_late=scheduler.MAX_LATE) == []


async def test_fetch_due_alone_stops_at_the_window_and_orders_by_time_then_id(pool):
    repo = EmailSubscriptionRepository(pool)
    too_late = await _insert_row(pool, due_minutes=LATE_TOO, email="a@example.test")
    newer = await _insert_row(pool, due_minutes=10, email="b@example.test")
    older = await _insert_row(pool, due_minutes=LATE_OK, email="c@example.test")
    await _insert_row(pool, due_minutes=-60, email="future@example.test")
    due = await repo.fetch_due(max_late=scheduler.MAX_LATE)
    assert [s.id for s in due] == [older["id"], newer["id"]]
    assert too_late["id"] not in [s.id for s in due]
    # the same instant: the lower id first
    same = await pool.fetchval("SELECT NOW() - INTERVAL '5 minutes'")
    ids = [
        (
            await pool.fetchrow(
                "INSERT INTO email_subscriptions (email, app, context_hash, trigger_type,"
                " next_fire_at, unsubscribe_token, payload) VALUES ($1, 'visa_clock', 'h1',"
                " 'visa_clock_d1', $2, $3, '{}'::jsonb) RETURNING id",
                f"tie{i}@example.test",
                same,
                uuid.uuid4().hex[:28],
            )
        )["id"]
        for i in range(3)
    ]
    tied = [s.id for s in await repo.fetch_due(max_late=scheduler.MAX_LATE) if s.id in ids]
    assert tied == sorted(ids)


# ---------------------------------------------------------------------------
# The pool carries the production jsonb codec: the payload must be stored as an
# OBJECT (jsonb_typeof 'object'), never as a JSON string.
# ---------------------------------------------------------------------------

_CLOCK_KW = {
    "email": ADDR,
    "visa_type": "C1",
    "entry_date": date.today(),
    "expiry_date": date.today() + timedelta(days=400),  # all five checkpoints are in the future
    "result_hash": "h1",
    "whatsapp_url": "https://example.test/wa",
}


async def _types(pool) -> list[str]:
    return [
        r["t"]
        for r in await pool.fetch("SELECT jsonb_typeof(payload) AS t FROM email_subscriptions")
    ]


def _confirm_token(mail: dict) -> str:
    match = re.search(r"/api/funnel_email/confirm/([^\"'\s<]+)", mail["body"])
    assert match, "the confirmation mail carries no link"
    return match.group(1)


async def test_whole_path_subscribe_confirm_release_and_fire_on_the_prod_shaped_pool(
    pool, recorded_mail, monkeypatch
):
    monkeypatch.setenv("INTERNAL_CRON_KEY", "synthetic-cron-key")
    first = await scheduler.subscribe_visa_clock(pool=pool, **_CLOCK_KW)
    assert first.confirmation == scheduler.CONFIRMATION_SENT
    assert first.held_count == 5 and len(first) == 5
    assert len(recorded_mail) == 1 and recorded_mail[0]["to"] == ADDR  # ONE confirmation mail
    assert await _types(pool) == ["object"] * 5
    held = await pool.fetch("SELECT next_fire_at, payload FROM email_subscriptions")
    assert all(r["next_fire_at"] is None and PENDING_KEY in r["payload"] for r in held)

    page = await funnel_email_router.confirm_submit(
        token=_confirm_token(recorded_mail[0]), db_pool=pool
    )
    assert b"Reminders confirmed" in page.body
    released = await pool.fetch("SELECT next_fire_at, payload FROM email_subscriptions")
    assert len(released) == 5
    assert all(r["next_fire_at"] is not None for r in released)  # each has its date
    assert all(PENDING_KEY not in r["payload"] for r in released)
    assert await _types(pool) == ["object"] * 5

    # a second subscribe of the same result sends no second confirmation
    again = await scheduler.subscribe_visa_clock(pool=pool, **_CLOCK_KW)
    assert again.confirmation == scheduler.NOTHING_TO_CONFIRM and len(recorded_mail) == 1

    # one row becomes due (the test moves its time), and is mailed once
    due_id = await pool.fetchval(
        "UPDATE email_subscriptions SET next_fire_at = NOW() - INTERVAL '1 minute'"
        " WHERE trigger_type = 'visa_clock_d7' RETURNING id"
    )
    answer = await funnel_email_router.cron_fire_due(
        db_pool=pool, x_internal_key="synthetic-cron-key"
    )
    assert answer.model_dump() == {
        "due": 1,
        "sent": 1,
        "skipped_render": 0,
        "failed": 0,
        "missed": 0,
    }
    assert len(recorded_mail) == 2 and f"sub_id={due_id}" in recorded_mail[1]["log_context"]
    again_run = await scheduler.fire_due(pool=pool)
    assert again_run["due"] == 0 and again_run["sent"] == 0 and len(recorded_mail) == 2
    assert await _types(pool) == ["object"] * 5


async def test_the_same_insert_on_a_pool_without_the_codec_also_stores_an_object(plain_pool):
    repo = EmailSubscriptionRepository(plain_pool)
    held = await repo.upsert(
        email=ADDR, app="visa_clock", trigger_type="visa_clock_d7", payload=_PAYLOAD,
        next_fire_at=None, pending_fire_at=datetime.now(timezone.utc) + timedelta(days=5),
    )  # fmt: skip
    plain = await repo.upsert(
        email="b@example.test", app="visa_match", trigger_type="visa_match_prearrival_d7",
        payload={"pre_arrival_steps": ["a", "b"]},
        next_fire_at=datetime.now(timezone.utc) + timedelta(days=5),
    )  # fmt: skip
    assert await _types(plain_pool) == ["object", "object"]
    assert PENDING_KEY in held.payload and plain.payload == {"pre_arrival_steps": ["a", "b"]}


async def test_the_insert_stores_an_object_on_the_prod_shaped_pool(pool):
    repo = EmailSubscriptionRepository(pool)
    sub = await repo.upsert(
        email=ADDR, app="visa_match", trigger_type="visa_match_prearrival_d7",
        payload={"pre_arrival_steps": ["a", "b"], "n": 1},
        next_fire_at=datetime.now(timezone.utc) + timedelta(days=5),
    )  # fmt: skip
    assert await _types(pool) == ["object"]
    assert sub.payload == {"pre_arrival_steps": ["a", "b"], "n": 1}


# ---------------------------------------------------------------------------
# An old row whose payload is a JSON STRING (the shape the defect left): no
# statement of the repository raises on it, and each does what is asserted.
# ---------------------------------------------------------------------------


async def _insert_string_row(pool, *, email, trigger, due_minutes=None, unsubscribed=False):
    """A row as the defect stored it: the payload is a jsonb STRING holding JSON text."""
    text = json.dumps({**_PAYLOAD, PENDING_KEY: "2030-01-01T01:00:00+00:00"})
    return await pool.fetchrow(
        """
        INSERT INTO email_subscriptions
            (email, app, context_hash, trigger_type, next_fire_at,
             unsubscribed, unsubscribe_token, payload)
        VALUES ($1, 'visa_clock', $5, $2,
                CASE WHEN $3::int IS NULL THEN NULL ELSE NOW() - make_interval(mins => $3) END,
                $4, $6, to_jsonb($7::text))
        RETURNING id, next_fire_at, unsubscribe_token
        """,
        email,
        trigger,
        due_minutes,
        unsubscribed,
        context_hash(_PAYLOAD),
        uuid.uuid4().hex[:28],
        text,
    )


async def _raw(pool, row_id):
    return await pool.fetchrow(
        "SELECT jsonb_typeof(payload) AS t, payload, next_fire_at, unsubscribed, fired_count"
        " FROM email_subscriptions WHERE id = $1",
        row_id,
    )


async def test_no_statement_raises_on_a_row_whose_payload_is_a_json_string(pool):
    repo = EmailSubscriptionRepository(pool)
    now = datetime.now(timezone.utc)
    window = now - timedelta(days=7)
    row = await _insert_string_row(pool, email=ADDR, trigger="visa_clock_d7")
    assert (await _raw(pool, row["id"]))["t"] == "string"
    before = dict(await _raw(pool, row["id"]))

    # subscribe again (the same tuple): dedup returns the row, the payload parsed from the string
    dup = await repo.upsert(
        email=ADDR, app="visa_clock", trigger_type="visa_clock_d7", payload=_PAYLOAD,
        next_fire_at=None, pending_fire_at=now + timedelta(days=5),
    )  # fmt: skip
    assert dup.id == row["id"] and dup.payload[PENDING_KEY] == "2030-01-01T01:00:00+00:00"
    assert await pool.fetchval("SELECT COUNT(*) FROM email_subscriptions") == 1
    assert dict(await _raw(pool, row["id"])) == before

    # claim_confirmation: `payload ? key` is false on a string, so the claim is refused
    assert await repo.claim_confirmation(row["id"], now=now, not_before=window) is False
    assert dict(await _raw(pool, row["id"])) == before

    # release_confirmation: no row matches, nothing changes
    await repo.release_confirmation(row["id"], stamp=now)
    assert dict(await _raw(pool, row["id"])) == before

    # confirm_address: the address exists and is not opted out, but nothing is released
    assert await repo.confirm_address(address_digest=_address_digest(ADDR), app="visa_clock") == 0
    assert dict(await _raw(pool, row["id"])) == before

    # expire_late: a late row with a string payload is retired; the string is not an
    # object, so `||` makes an array [string, {missed_fire_at}] and the row is never due again
    late = await _insert_string_row(pool, email="late@example.test", trigger="visa_clock_d1",
                                    due_minutes=LATE_TOO)  # fmt: skip
    assert await repo.expire_late(max_late=scheduler.MAX_LATE) == 1
    after = await _raw(pool, late["id"])
    assert after["next_fire_at"] is None and after["fired_count"] == 0
    assert after["t"] == "array" and MISSED_KEY in after["payload"][1]
    assert dict(await _raw(pool, row["id"])) == before  # the other row is untouched

    # unsubscribe_by_token: flips the flag, does not look at the payload
    assert await repo.unsubscribe_by_token(row["unsubscribe_token"]) == 1
    out = await _raw(pool, row["id"])
    assert (
        out["unsubscribed"] is True and out["t"] == "string" and out["payload"] == before["payload"]
    )

    # and fire_due on such a row (due, string payload): the read parses it, the render runs
    due = await _insert_string_row(pool, email="due@example.test", trigger="visa_clock_d1",
                                   due_minutes=5)  # fmt: skip
    result = await scheduler.fire_due(pool=pool)
    assert result["due"] == 1 and result["failed"] == 0
    assert (await _raw(pool, due["id"]))["fired_count"] == 1


# ---------------------------------------------------------------------------
# claim_fire refuses a row that crossed the limit between the read and the claim
# ---------------------------------------------------------------------------


async def test_claim_fire_refuses_a_row_past_the_limit_even_as_it_was_read(pool):
    repo = EmailSubscriptionRepository(pool)
    row = await _insert_row(pool, due_minutes=10)
    read = row["next_fire_at"]  # the time as fetch_due read it
    # the limit is smaller than the age of the row now: it is refused, and stays as it is
    assert (
        await repo.claim_fire(row["id"], expected_next_fire_at=read, max_late=timedelta(minutes=5))
        is False
    )
    kept = await _state(pool, row["id"])
    assert kept["next_fire_at"] == read and kept["fired_count"] == 0
    # inside the limit the same call takes it
    assert (
        await repo.claim_fire(row["id"], expected_next_fire_at=read, max_late=timedelta(minutes=20))
        is True
    )
    assert (await _state(pool, row["id"]))["fired_count"] == 1


async def test_a_batch_that_crosses_the_limit_while_sending_mails_no_late_reminder(
    pool, recorded_mail, monkeypatch
):
    monkeypatch.setattr(scheduler, "MAX_LATE", timedelta(seconds=3))
    older = await _insert_row(pool, due_minutes=1, email="older@example.test")
    newer = await _insert_row(pool, due_minutes=1, email="newer@example.test")
    await pool.execute(
        "UPDATE email_subscriptions SET next_fire_at = NOW() - INTERVAL '1500 milliseconds'"
        " WHERE id = $1",
        older["id"],
    )
    await pool.execute(
        "UPDATE email_subscriptions SET next_fire_at = NOW() - INTERVAL '1 second' WHERE id = $1",
        newer["id"],
    )

    async def slow(**kw):
        await asyncio.sleep(2.6)  # the second row is past the limit when its claim comes
        recorded_mail.append(kw)
        return True

    monkeypatch.setattr(scheduler, "send_internal_email", slow)
    result = await scheduler.fire_due(pool=pool)
    assert result == {"due": 2, "sent": 1, "skipped_render": 0, "failed": 0, "missed": 0}
    assert [m["to"] for m in recorded_mail] == ["older@example.test"]
    left = await _state(pool, newer["id"])
    assert left["fired_count"] == 0 and left["next_fire_at"] is not None  # it stays

    again = await scheduler.fire_due(pool=pool)  # the next run counts it as missed
    assert again == {"due": 0, "sent": 0, "skipped_render": 0, "failed": 0, "missed": 1}
    assert len(recorded_mail) == 1


async def test_equal_time_is_read_in_id_order_even_when_the_heap_order_differs(pool):
    repo = EmailSubscriptionRepository(pool)
    same = await pool.fetchval("SELECT NOW() - INTERVAL '5 minutes'")
    ids = []
    for i in range(6):
        ids.append(
            await pool.fetchval(
                "INSERT INTO email_subscriptions (email, app, context_hash, trigger_type,"
                " next_fire_at, unsubscribe_token, payload) VALUES ($1, 'visa_clock', 'h1',"
                " 'visa_clock_d1', $2, $3, '{}'::jsonb) RETURNING id",
                f"tie{i}@example.test",
                same,
                uuid.uuid4().hex[:28],
            )
        )
    # Move the time of the first rows away and back: their new versions (and, because the
    # indexed time changes, their new index entries) go after the others, so neither the heap
    # order nor the index order of the tied rows is the id order any more.
    for rid in ids[:3]:
        await pool.execute(
            "UPDATE email_subscriptions SET next_fire_at = $2 WHERE id = $1",
            rid,
            same - timedelta(hours=1),
        )
        await pool.execute(
            "UPDATE email_subscriptions SET next_fire_at = $2 WHERE id = $1", rid, same
        )
    got = [s.id for s in await repo.fetch_due(max_late=scheduler.MAX_LATE)]
    assert got == sorted(ids)
    assert [s.id for s in await repo.fetch_due(limit=2, max_late=scheduler.MAX_LATE)] == sorted(
        ids
    )[:2]


async def test_the_route_answers_the_five_counts_failed_and_missed_included(
    pool, recorded_mail, monkeypatch
):
    monkeypatch.setenv("INTERNAL_CRON_KEY", "synthetic-cron-key")
    await _insert_row(pool, due_minutes=1, email="a@example.test")
    await _insert_row(pool, due_minutes=LATE_TOO, email="late@example.test")
    await _insert_row(
        pool, due_minutes=1, trigger="no_such_trigger", payload={}, email="r@example.test"
    )

    async def refuses(**kw):
        return False

    monkeypatch.setattr(scheduler, "send_internal_email", refuses)
    answer = await funnel_email_router.cron_fire_due(
        db_pool=pool, x_internal_key="synthetic-cron-key"
    )
    assert answer.model_dump() == {
        "due": 2,
        "sent": 0,
        "skipped_render": 1,
        "failed": 1,
        "missed": 1,
    }
