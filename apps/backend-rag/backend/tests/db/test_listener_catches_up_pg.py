"""The client's mail of a change made while the listener was down goes out once.

Real Postgres: the tables of the application copied into a schema of the test, with the real
trigger function on the practices, so events_outbox gets the rows production gets. The mails are
recorded, never sent. Two machines are two listeners. All data is invented.
"""

from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from unittest.mock import patch
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

from backend.services.crm import practice_status_listener as mod
from backend.services.crm.practice_status_listener import PracticeStatusListener
from backend.tests.db.test_payment_emails_once_pg import (  # noqa: F401  (posts is a fixture)
    CLIENT,
    TEAM,
    _kinds,
    posts,
)

DSN = os.environ.get("TEST_DATABASE_URL", "postgresql://nuzantara@localhost:5432/nuzantara_test")
TABLES = ("clients", "practice_types", "practices", "email_send_log", "events_outbox")
PAID = "payment_status = 'paid'"
DONE = "status = 'completed'"


@pytest_asyncio.fixture
async def pool():
    try:
        admin = await asyncpg.connect(DSN)
    except (OSError, asyncpg.PostgresError) as exc:
        pytest.skip(f"no test database ({type(exc).__name__})")
    schema = f"catch_up_{uuid4().hex}"
    created = None
    try:
        await admin.execute(f'CREATE SCHEMA "{schema}"')
        created = await asyncpg.create_pool(
            DSN, min_size=1, max_size=6, server_settings={"search_path": f"{schema}, public"}
        )
        for table in TABLES:
            await created.execute(
                f'CREATE TABLE "{schema}".{table} (LIKE public.{table} INCLUDING ALL)'
            )
        await created.execute(
            "CREATE TRIGGER changed AFTER UPDATE ON practices"
            " FOR EACH ROW EXECUTE FUNCTION public.notify_practice_change()"
        )
        yield created
    finally:
        if created is not None:
            created.terminate()  # at once, whatever a failed test left open
        await admin.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await admin.close()


@pytest_asyncio.fixture
async def practice(pool):
    kind = await pool.fetchval(
        "INSERT INTO practice_types (code, name) VALUES ('CODE_X', 'Service') RETURNING id"
    )
    client = await pool.fetchval(
        "INSERT INTO clients (full_name, email) VALUES ('Placeholder', $1) RETURNING id", CLIENT
    )
    return await pool.fetchval(
        "INSERT INTO practices (client_id, practice_type_id, assigned_to, status, payment_status)"
        " VALUES ($1, $2, $3, 'sending_invoice', 'unpaid') RETURNING id",
        client,
        kind,
        TEAM,
    )


async def _change(pool: asyncpg.Pool, practice: int, what: str, minutes_ago: float = 0) -> str:
    """Change the practice as kita does; returns the notification the trigger made."""
    await pool.execute(f"UPDATE practices SET {what} WHERE id = $1", practice)
    return await pool.fetchval(
        "UPDATE events_outbox SET created_at = created_at - $1 * interval '1 minute',"
        " payload = payload || jsonb_build_object("
        "  'ts', extract(epoch FROM created_at - $1 * interval '1 minute'))"
        " WHERE id = (SELECT max(id) FROM events_outbox) RETURNING payload::text",
        minutes_ago,
    )


def _machine(pool: asyncpg.Pool) -> PracticeStatusListener:
    return PracticeStatusListener(db_dsn=DSN, db_pool=pool)


async def _starts(pool: asyncpg.Pool, machines: int = 1) -> None:
    """What a new connection does with the changes it did not hear."""
    async with asyncio.timeout(10), asyncio.TaskGroup() as group:
        for _ in range(machines):
            group.create_task(_machine(pool)._catch_up())


async def _on_record(pool: asyncpg.Pool) -> list[tuple[str, str]]:
    rows = await pool.fetch("SELECT email_type, status FROM email_send_log ORDER BY id")
    return [tuple(row) for row in rows]


async def test_a_real_start_sends_what_was_missed_and_a_second_start_sends_nothing(
    pool, practice, posts, caplog
):
    caplog.set_level(logging.INFO)
    await _change(pool, practice, PAID)

    async def run() -> None:
        caplog.clear()
        machine = _machine(pool)
        catch_up, channels = machine._catch_up, []

        async def look_then_catch_up() -> None:
            channels.extend(await machine._conn.fetch("SELECT pg_listening_channels()"))
            await catch_up()

        with patch.object(machine, "_catch_up", look_then_catch_up):
            await machine.start()
            async with asyncio.timeout(10):
                while "caught up with" not in caplog.text:
                    await asyncio.sleep(0.01)
            await machine.stop()
        assert [c[0] for c in channels] == ["practice_changed"]  # nothing falls between the two

    await run()
    assert _kinds(posts) == ["pay_client"]  # the client's, not the team's
    assert posts.sent[0]["to"] == CLIENT
    assert "missed while the listener was down went out now" in caplog.text

    await _change(pool, practice, DONE)
    await run()
    await run()
    assert await _on_record(pool) == [("payment_client", "sent"), ("completion_client", "sent")]
    assert len(posts.sent) == 2


@pytest.mark.parametrize(("minutes", "mails"), [(59, 1), (61, 0)])
async def test_only_the_last_hour_is_looked_at(pool, practice, posts, minutes, mails):
    await pool.execute(  # another practice's mail says nothing about this one
        "INSERT INTO email_send_log (email_type, practice_id, to_email, status)"
        " VALUES ('payment_client', $1, $2, 'sent')",
        practice + 1,
        CLIENT,
    )
    payload = await _change(pool, practice, PAID, minutes_ago=minutes)
    await pool.execute(  # nor is a row of another channel a change of this one
        "INSERT INTO events_outbox (channel, payload) VALUES ('another_channel', $1::jsonb)",
        payload,
    )
    await _starts(pool)
    assert len(posts.sent) == mails


@pytest.mark.parametrize("status", ["sending", "sent", "failed"])
async def test_a_mail_on_record_is_never_sent_again(pool, practice, posts, status):
    """'sending' is what a machine stopped in the middle of a send leaves behind."""
    await pool.execute(
        "INSERT INTO email_send_log (email_type, practice_id, to_email, status, created_at)"
        " VALUES ('payment_client', $1, $2, $3, now() - interval '40 days')",
        practice,
        CLIENT,
        status,
    )
    await _change(pool, practice, PAID)
    await _starts(pool)
    assert posts.sent == []


@asynccontextmanager
async def _together(parties: int):
    """Everybody reaches the claim before anybody makes it."""
    claim, everybody = mod.claim_email_once, asyncio.Barrier(parties)

    async def claim_together(*args, **kwargs):
        await everybody.wait()
        return await claim(*args, **kwargs)

    with patch.object(mod, "claim_email_once", claim_together):
        yield


async def test_two_machines_that_start_together_send_one_mail(pool, practice, posts):
    await _change(pool, practice, PAID)
    async with _together(2):
        await _starts(pool, machines=2)
    assert _kinds(posts) == ["pay_client"]


async def test_one_machine_hears_the_change_that_another_one_catches_up(
    pool, practice, posts, caplog
):
    heard = await _change(pool, practice, DONE)
    async with _together(2), asyncio.timeout(10), asyncio.TaskGroup() as group:
        group.create_task(_machine(pool)._handle_notification(heard))
        group.create_task(_machine(pool)._catch_up())
    assert await _on_record(pool) == [("completion_client", "sent")]
    assert len(posts.sent) == 1
    assert "without its claim" not in caplog.text


async def test_a_change_heard_after_another_machine_sent_its_mail_sends_nothing(
    pool, practice, posts
):
    heard = await _change(pool, practice, PAID)
    await _starts(pool)
    with patch.object(mod.PracticeStatusListener, "_client_told", return_value=False):
        await _machine(pool)._handle_notification(heard)
    assert _kinds(posts) == ["pay_client", "pay_team"]


async def test_a_new_change_heard_live_still_sends_its_mail(pool, practice, posts, caplog):
    """An older mail of the same kind stops the catch-up, never a change that is heard."""
    await pool.execute(
        "INSERT INTO email_send_log (email_type, practice_id, to_email, status, created_at)"
        " VALUES ('completion_client', $1, $2, 'sent', now() - interval '1 minute')",
        practice,
        CLIENT,
    )
    await _machine(pool)._handle_notification(await _change(pool, practice, DONE))
    assert len(posts.sent) == 1
    assert "without its claim" not in caplog.text


@pytest.mark.parametrize(
    ("changes", "mails"),
    [
        ([PAID, "payment_status = 'unpaid'", PAID], 1),
        ([PAID, "payment_status = 'unpaid'"], 0),
        ([DONE, "status = 'on_process'"], 0),
        (["status = 'on_process'"], 0),  # the mails of a start have their own sender
        (["client_visible = false", PAID], 0),
        (["client_visible = false", "status = 'approved'"], 0),  # nor the notice to the team
    ],
)
async def test_only_what_is_still_true_is_told_and_only_to_the_client(
    pool, practice, posts, changes, mails
):
    for what in changes:
        await _change(pool, practice, what)
    await _starts(pool)
    assert len(posts.sent) == mails


@pytest.mark.parametrize(("heard", "mails"), [(True, 1), (False, 0)])
async def test_a_claim_that_fails_stops_only_the_catch_up(
    pool, practice, posts, caplog, heard, mails
):
    payload = await _change(pool, practice, DONE)
    with patch.object(mod, "claim_email_once", side_effect=asyncpg.LockNotAvailableError("x")):
        if heard:
            await _machine(pool)._handle_notification(payload)
        else:
            await _starts(pool)
    assert len(posts.sent) == mails
    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1 - mails
    assert heard or ("NOT sent" in errors[0] and str(practice) in errors[0])


async def test_changes_that_cannot_be_read_are_said_and_do_not_stop_the_listener(caplog):
    closed = await asyncpg.create_pool(DSN, min_size=0)
    await closed.close()
    await _machine(closed)._catch_up()
    assert "could not be read (InterfaceError)" in caplog.text


async def test_a_machine_that_stops_leaves_the_rest_to_the_next_one(pool, practice, posts):
    await _change(pool, practice, PAID)
    machine = _machine(pool)
    machine._accepting = False
    await machine._catch_up()
    assert posts.sent == []
    await _starts(pool)
    assert _kinds(posts) == ["pay_client"]
