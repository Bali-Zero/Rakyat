"""The client's mail of a change made while nobody listened goes out once, or not at all.

A local test database only. Each test has a schema of its own: the application's tables copied
with sequences of their own and the trigger function of the migrations, nothing of the public
schema in reach.
The mails are counted at the transport, never sent. Two machines are two listeners. All data is
invented.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

from backend.core.pg_json_codec import init_asyncpg_connection
from backend.services.accounting.reconcile_service import HISTORICAL_NOTE
from backend.services.crm import missed_client_mails as mod
from backend.services.crm import practice_status_listener as live
from backend.services.crm.stale_practice_notifier import StalePracticeNotifier
from backend.tests.db.test_auto_practice_creator_pg import _is_local_test_dsn
from backend.tests.db.test_payment_emails_once_pg import (  # noqa: F401  (posts is a fixture)
    CLIENT,
    TEAM,
    _kinds,
    posts,
)

DSN = os.environ.get("TEST_DATABASE_URL", "")
TABLES = (
    "clients practice_types practices email_send_log events_outbox reconciliation_log"
    " documents practice_delivery_titles practice_delivery_slots"
).split()
# The function of the practices' trigger as its last migration defines it.
_MIGRATION = Path(__file__).parents[2] / "db/migrations_v2/444_issued_visa_receipts.sql"
TRIGGER_FUNCTION = re.search(
    r"CREATE OR REPLACE FUNCTION notify_practice_change.*?LANGUAGE plpgsql;",
    _MIGRATION.read_text(),
    re.DOTALL,
)[0]
PAID = "payment_status = 'paid'"
UNDONE = "payment_status = 'unpaid'"
DONE = "status = 'completed'"
REOPENED = "status = 'on_process'"


@pytest_asyncio.fixture
async def pool(monkeypatch):
    if not _is_local_test_dsn(DSN):
        pytest.skip("Requires a local test database (CI shard or pgrun.sh)")
    monkeypatch.setattr(mod, "_SETTLE_S", 0)
    schema = f"catch_up_{uuid4().hex}"
    admin = await asyncpg.connect(DSN, server_settings={"search_path": schema})
    created = None
    try:
        await admin.execute(f"CREATE SCHEMA {schema}")
        for table in TABLES:
            await admin.execute(f"CREATE TABLE {table} (LIKE public.{table} INCLUDING ALL)")
        for table, column in await admin.fetch(
            "SELECT table_name, column_name FROM information_schema.columns"
            " WHERE table_schema = $1 AND column_default LIKE 'nextval(%'",
            schema,
        ):
            await admin.execute(
                f"CREATE SEQUENCE own_{table}_{column} START 1000;"
                f"ALTER TABLE {table} ALTER {column}"
                f" SET DEFAULT nextval('{schema}.own_{table}_{column}')"
            )
        await admin.execute(TRIGGER_FUNCTION)
        await admin.execute(
            "CREATE TRIGGER changed AFTER UPDATE ON practices"
            " FOR EACH ROW EXECUTE FUNCTION notify_practice_change()"
        )
        created = await asyncpg.create_pool(
            DSN,
            min_size=1,
            max_size=6,
            server_settings={"search_path": schema},
            init=init_asyncpg_connection,
        )
        yield created
    finally:
        if created is not None:
            created.terminate()  # at once, whatever a failed test left open
        await admin.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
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


async def _change(
    pool, practice: int, what: str, *, minutes_ago: float = 0, silent=False, historical=False
) -> dict:
    """Change the practice as kita does; returns what the trigger notified."""
    async with pool.acquire() as conn, conn.transaction():
        if silent:
            await conn.execute("SET LOCAL nuzantara.issued_visa_silent = 'on'")
        await conn.execute(f"UPDATE practices SET {what} WHERE id = $1", practice)
        change = await conn.fetchrow(
            "UPDATE events_outbox SET created_at = created_at - $1 * interval '1 minute',"
            " payload = payload || jsonb_build_object("
            "  'ts', extract(epoch FROM created_at - $1 * interval '1 minute'))"
            " WHERE id = (SELECT max(id) FROM events_outbox) RETURNING created_at, payload",
            minutes_ago,
        )
        if historical:
            await conn.execute(
                "INSERT INTO reconciliation_log"
                " (practice_id, note, confirmed_at, status_before, status_after, confirmed_by)"
                " VALUES ($1, $2, $3, 'unpaid', 'paid', 'someone')",
                practice,
                HISTORICAL_NOTE,
                change["created_at"],
            )
    return change["payload"]


async def _starts(pool, machines: int = 1) -> None:
    """What a new connection does with the changes it did not hear."""
    async with asyncio.timeout(10), asyncio.TaskGroup() as group:
        for _ in range(machines):
            group.create_task(mod.MissedClientMails(pool).run())


async def _on_record(pool) -> list[tuple[str, str]]:
    rows = await pool.fetch("SELECT email_type, status FROM email_send_log ORDER BY id")
    return [tuple(row) for row in rows]


async def _mail_on_record(pool, practice: int, kind: str, status: str, ago: str) -> None:
    await pool.execute(
        "INSERT INTO email_send_log (email_type, practice_id, to_email, status, created_at)"
        f" VALUES ($1, $2, $3, $4, now() - interval '{ago}')",
        kind,
        practice,
        CLIENT,
        status,
    )


@asynccontextmanager
async def _machine(pool):
    """The listener of the application, started and stopped as the application does."""
    listener = live.PracticeStatusListener(db_dsn=DSN, db_pool=pool)
    await listener.start()
    try:
        yield listener
    finally:
        await listener.stop()


async def _until(condition) -> None:
    async with asyncio.timeout(10):
        while not condition():
            await asyncio.sleep(0.01)


async def test_a_real_start_sends_what_was_missed_and_two_more_send_nothing(
    pool, practice, posts, caplog
):
    caplog.set_level(logging.INFO)
    await _change(pool, practice, f"{PAID}, status = 'on_process'")
    for _ in range(3):
        caplog.clear()
        async with _machine(pool) as listener:
            await _until(lambda: "missed client mails: looked at" in caplog.text)
            channels = await listener._conn.fetch("SELECT pg_listening_channels()")
        assert [c[0] for c in channels] == ["practice_changed"]
        assert _kinds(posts) == ["pay_client"]  # the client's, not the team's nor the start's
    assert posts.sent[0]["to"] == CLIENT and posts.sent[0]["idempotency_key"]
    assert await _on_record(pool) == [("payment_client", "sent")]


async def test_what_is_heard_live_is_not_sent_again(pool, practice, posts, caplog):
    caplog.set_level(logging.INFO)
    async with _machine(pool):
        await _until(lambda: "missed client mails: looked at" in caplog.text)
        await pool.execute(f"UPDATE practices SET {PAID} WHERE id = $1", practice)
        await _until(lambda: len(posts.sent) == 2)
    assert _kinds(posts) == ["pay_client", "pay_team"]
    await _starts(pool)
    assert len(posts.sent) == 2


@pytest.mark.parametrize(("minutes", "mails"), [(59, 1), (61, 0)])
async def test_only_the_last_hour_is_looked_at(pool, practice, posts, minutes, mails):
    payload = await _change(pool, practice, PAID, minutes_ago=minutes)
    # Neither another practice, its mail nor a row of another channel says anything about this one.
    await _mail_on_record(pool, practice + 1, "payment_client", "sent", "0 minutes")
    await pool.execute(
        "INSERT INTO events_outbox (channel, payload) VALUES ('practice_changed', $1)",
        {**payload, "practice_id": practice + 1, "new_payment": "partial"},
    )
    await pool.execute(
        "INSERT INTO events_outbox (channel, payload) VALUES ('another_channel', $1)", payload
    )
    await _starts(pool)
    assert len(posts.sent) == mails


async def test_whoever_heard_the_change_gets_the_time_to_write_its_row(
    pool, practice, posts, monkeypatch
):
    """The change is heard by another machine, which is still at work when this one starts."""
    monkeypatch.setattr(mod, "_SETTLE_S", 0.3)
    await _change(pool, practice, DONE)
    looking = asyncio.create_task(mod.MissedClientMails(pool).run())
    await asyncio.sleep(0.1)
    await _mail_on_record(pool, practice, "completion_client", "sending", "0 minutes")
    await looking
    assert posts.sent == []


@pytest.mark.parametrize("status", ["sending", "sent", "failed"])
async def test_an_older_mail_of_the_kind_in_any_state_stops_it(pool, practice, posts, status):
    await _mail_on_record(pool, practice, "payment_client", status, "40 days")
    await _change(pool, practice, PAID)
    await _starts(pool)
    assert posts.sent == []


@pytest.mark.parametrize(
    ("changes", "mails"),
    [
        ([(PAID, {}), (UNDONE, {}), (PAID, {})], 1),
        ([(PAID, {}), (UNDONE, {}), (PAID, {"historical": True})], 0),
        (  # the clock of a long transaction says otherwise: the id decides
            [
                (PAID, {"minutes_ago": 5}),
                (UNDONE, {"minutes_ago": 8}),
                (PAID, {"minutes_ago": 10, "historical": True}),
            ],
            0,
        ),
        ([(DONE, {}), (REOPENED, {}), (DONE, {})], 1),
        ([(DONE, {}), (REOPENED, {}), (DONE, {"silent": True})], 0),
        ([(PAID, {"historical": True})], 0),
        ([(PAID, {}), (UNDONE, {})], 0),
        ([(PAID, {}), ("status = 'on_process'", {})], 0),  # not the last: in the night summary
        ([("status = 'on_process'", {})], 0),  # the mails of a start have their own sender
        ([("client_visible = false, " + PAID, {})], 0),
        ([("client_visible = false, " + DONE, {})], 0),
    ],
)
async def test_only_the_last_change_speaks_and_only_when_nothing_was_kept_silent(
    pool, practice, posts, changes, mails
):
    for what, how in changes:
        await _change(pool, practice, what, **how)
    await _starts(pool)
    assert len(posts.sent) == mails


async def test_a_practice_that_no_longer_says_so_sends_nothing(pool, practice, posts):
    await _change(pool, practice, PAID)
    await pool.execute("ALTER TABLE practices DISABLE TRIGGER changed")
    await pool.execute(f"UPDATE practices SET {UNDONE}")  # and no change was notified
    await _starts(pool)
    assert posts.sent == []


async def test_two_machines_that_start_together_send_one_mail(pool, practice, posts):
    await _change(pool, practice, PAID)
    await _starts(pool, machines=4)
    assert _kinds(posts) == ["pay_client"]


@pytest.mark.parametrize("other", ["another machine", "a colleague"])
async def test_the_claim_waits_for_who_holds_the_practice(pool, practice, posts, other):
    await _change(pool, practice, PAID)
    async with asyncio.timeout(10), pool.acquire() as conn:
        held = conn.transaction()
        await held.start()
        if other == "a colleague":
            await conn.execute(f"UPDATE practices SET {UNDONE} WHERE id = $1", practice)
        else:
            await conn.execute("SELECT 1 FROM practices WHERE id = $1 FOR NO KEY UPDATE", practice)
            await conn.execute(
                "INSERT INTO email_send_log (email_type, practice_id, to_email, status)"
                " VALUES ('payment_client', $1, $2, 'sending')",
                practice,
                CLIENT,
            )
        start = asyncio.create_task(_starts(pool))
        blocked = "SELECT count(*) FROM pg_stat_activity WHERE $1 = ANY(pg_blocking_pids(pid))"
        while not await pool.fetchval(blocked, conn.get_server_pid()):
            assert not start.done(), "it did not wait"
            await asyncio.sleep(0.01)
        await held.commit()
        await start
    assert posts.sent == []


@pytest.mark.parametrize(
    ("where", "transported"), [("before the send", 0), ("after the send", 1), ("result", 1)]
)
async def test_a_stop_in_the_middle_is_never_sent_a_second_time(
    pool, practice, posts, where, transported
):
    """The application stops for real while the mail is in hand; then it starts twice."""
    await _change(pool, practice, PAID)
    reached = asyncio.Event()
    send, result = mod.MissedClientMails._send_via_internal_api, "_record_result"

    async def stop_here(*_args, **_kwargs):
        reached.set()
        await asyncio.Event().wait()

    async def sent_then_stop(self, *args, **kwargs):
        await send(self, *args, **kwargs)
        await stop_here()

    name, step = {
        "before the send": ("_send_via_internal_api", stop_here),
        "after the send": ("_send_via_internal_api", sent_then_stop),
        "result": (result, stop_here),
    }[where]
    with patch.object(mod.MissedClientMails, name, step):
        async with _machine(pool) as listener, asyncio.timeout(10):
            await reached.wait()
        await asyncio.wait({listener._missed}, timeout=5)
    assert listener._missed.cancelled()
    for _ in range(2):
        await _starts(pool)
    assert len(posts.sent) == transported
    assert await _on_record(pool) == [("payment_client", "sending")]


async def test_a_claim_whose_answer_is_lost_sends_nothing(pool, practice, posts):
    """The row is committed, then the connection goes away before it can say so."""
    await _change(pool, practice, PAID)

    class AnswerLost(live._BoundedWaitPool):
        @asynccontextmanager
        async def acquire(self):
            async with super().acquire() as conn:
                yield conn
                claimed = await conn.fetchval("SELECT count(*) FROM email_send_log")
            if claimed:
                raise asyncpg.ConnectionDoesNotExistError("gone")

    with patch.object(live, "_BoundedWaitPool", AnswerLost):
        await _starts(pool)
    await _starts(pool)
    assert posts.sent == []
    assert await _on_record(pool) == [("payment_client", "sending")]


async def test_a_send_that_fails_is_not_tried_again(pool, practice, posts):
    await _change(pool, practice, DONE)
    posts.fail = True
    await _starts(pool)
    posts.fail = False
    await _starts(pool)
    assert len(posts.sent) == 1
    assert await _on_record(pool) == [("completion_client", "failed")]


async def test_one_look_at_a_time_and_it_ends_with_the_connection(pool, monkeypatch, caplog):
    monkeypatch.setattr(mod, "_SETTLE_S", 60)
    async with _machine(pool) as listener:
        await _until(lambda: listener._missed is not None)
        first = listener._missed
        await listener._close_conn()  # what a lost connection does before the next one
        await asyncio.wait({first}, timeout=5)
        assert first.cancelled()
    assert "missed" not in caplog.text and "stopped before" not in caplog.text


async def test_changes_that_cannot_be_read_are_said(caplog):
    broken = AsyncMock()
    broken.fetchval.side_effect = asyncpg.InterfaceError("closed")
    await mod.MissedClientMails(broken).run()
    assert "missed client mails: not looked for (InterfaceError" in caplog.text


# ── The line of the night summary ────────────────────────────────────────────


@pytest.mark.parametrize(
    ("changes", "named"),
    [
        ([(PAID, {})], True),
        ([(DONE + ", " + PAID, {})], True),
        ([(PAID, {}), ("status = 'on_process'", {})], True),
        ([("payment_status = 'paid'", {}), (DONE, {})], True),
        ([(PAID, {"historical": True})], False),
        ([(PAID, {}), (UNDONE, {})], False),
        ([("client_visible = false, " + PAID, {})], False),
        ([(PAID, {"historical": True}), (DONE, {"silent": True})], False),
        ([("status = 'on_process'", {})], False),
    ],
)
async def test_the_summary_names_what_is_left_out(pool, practice, changes, named):
    for what, how in changes:
        await _change(pool, practice, what, minutes_ago=30, **how)
    assert await mod.client_mails_perhaps_not_sent(pool) == (f"#{practice}" if named else "")


@pytest.mark.parametrize(
    ("status", "ago", "minutes", "named"),
    [
        ("sent", "10 minutes", 30, False),
        ("sending", "10 minutes", 30, True),
        ("failed", "10 minutes", 30, True),
        ("sent", "20 hours", 30, False),  # told the day before: withheld on purpose
        ("sent", "40 days", 30, True),
        ("failed", "10 minutes", 5, False),  # too fresh: still being handled
        ("failed", "10 minutes", 25 * 60, False),  # the night before told it
    ],
)
async def test_the_summary_looks_for_a_mail_marked_as_sent(
    pool, practice, status, ago, minutes, named
):
    await _mail_on_record(pool, practice, "payment_client", status, ago)
    await _change(pool, practice, PAID, minutes_ago=minutes)
    assert await mod.client_mails_perhaps_not_sent(pool) == (f"#{practice}" if named else "")


async def test_the_summary_does_not_take_one_kind_for_the_other(pool, practice):
    await _change(pool, practice, PAID, minutes_ago=60)
    await _mail_on_record(pool, practice, "payment_client", "sent", "59 minutes")
    await _change(pool, practice, DONE, minutes_ago=30)
    assert await mod.client_mails_perhaps_not_sent(pool) == f"#{practice}"


@pytest.mark.parametrize("unsent", ["#1, #2", "could not be checked tonight", ""])
async def test_the_owner_reads_it_even_when_no_practice_is_waiting(posts, unsent):
    pool = AsyncMock()
    if unsent.startswith("#"):
        pool.fetch.return_value = [{"id": i, "ts": None, "before": "unpaid"} for i in (1, 2, 1)]
    elif unsent:
        pool.fetch.side_effect = asyncpg.InterfaceError("closed")
    else:
        pool.fetch.return_value = []
    notifier = StalePracticeNotifier(pool)
    with (
        patch.object(notifier, "_get_stale_practices", return_value=[]),
        patch("httpx.AsyncClient", posts.client_cls()),
    ):
        result = await notifier.check_and_notify()
    assert result["errors"] == [] and len(posts.sent) == bool(unsent)
    if unsent:
        assert f"last 24 hours): {unsent}</p>" in json.dumps(posts.sent[0]["body"])
