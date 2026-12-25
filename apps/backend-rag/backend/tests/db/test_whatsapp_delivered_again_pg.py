"""A WhatsApp delivery stored by half is answered once, whoever comes back first.

The real webhook, ledger and recovery worker on a real Postgres. The first call
loses the database after its first message and answers 503; then Meta sends the
same delivery again: before the recovery worker, after it, or at the same moment.
Two connections and committed rows are the point: on one connection the worker
cannot wait for itself. The errors are raised by the server.
Invented numbers and texts; only the rows of the test are removed at the end.
"""

from __future__ import annotations

import asyncio
import json
import os
from contextlib import contextmanager
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import asyncpg
import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI

from backend.app.routers import whatsapp_chat as wa
from backend.services.channels import inbound_webhook_repo
from backend.services.channels.webhook_processor import WebhookProcessor

DB_URL = os.environ.get("TEST_DATABASE_URL", "postgresql://nuzantara@localhost:5432/nuzantara_test")
MEDIA = "channel = 'whatsapp_media_pending' AND payload->>'from_phone' = $1"
THREAD = "thread_id IN (SELECT thread_id FROM meta_inbox_threads WHERE counterpart_phone = $1)"


class Delivery:
    """One text and one photo of the same person, in one payload."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self.pool = pool
        mark = uuid4()
        self.phone = f"999{mark.int % 10**12:012d}"
        self.ids = [f"wamid.{mark.hex}.{n}" for n in (1, 2)]
        common = {"from": self.phone, "timestamp": "1798150000"}
        self.messages = [
            {**common, "id": self.ids[0], "type": "text", "text": {"body": "hello"}},
            {
                **common,
                "id": self.ids[1],
                "type": "image",
                "image": {"id": f"media-{mark.hex}", "mime_type": "image/jpeg"},
            },
        ]
        value = {
            "messaging_product": "whatsapp",
            "metadata": {"phone_number_id": min(wa.META_INBOX_PHONE_NUMBER_IDS)},
            "contacts": [{"profile": {"name": "Example"}, "wa_id": self.phone}],
            "messages": self.messages,
        }
        entry = {"id": "1", "changes": [{"field": "messages", "value": value}]}
        self.payload = {"object": "whatsapp_business_account", "entry": [entry]}

    async def send(self, body: bytes | None = None) -> int:
        app = FastAPI()
        app.include_router(wa.router)
        app.state.db_pool = self.pool
        transport = httpx.ASGITransport(app=app)
        body = body or json.dumps(self.payload).encode()
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            return (await http.post(wa.router.prefix, content=body)).status_code

    async def send_and_fail(
        self, sqlstate: str = "08006", *, stored: bool = False, message: int = 1
    ) -> int:
        """The first message is stored; the server answers the second with this error."""
        store = inbound_webhook_repo.persist

        async def persist(pool, **row):
            if row["dedup_key"] == self.ids[message]:
                if stored:
                    await store(pool, **row)
                await pool.execute(
                    f"DO $$ BEGIN RAISE EXCEPTION USING ERRCODE='{sqlstate}'; END $$"
                )
            return await store(pool, **row)

        with patch.object(inbound_webhook_repo, "persist", persist):
            return await self.send()

    async def make_due(self) -> None:
        await self.pool.execute(
            "UPDATE inbound_webhooks SET next_retry_at = NOW() WHERE dedup_key = ANY($1)", self.ids
        )

    async def recover(self) -> None:
        """The worker's pass, once the row is due (30 seconds after the failed call)."""

        async def whatsapp(payload: dict) -> str | None:
            return await wa.route_whatsapp_recovery(
                payload, db_pool=self.pool, legacy_route=pytest.fail
            )

        await self.make_due()
        worker = WebhookProcessor(self.pool, {"whatsapp": whatsapp})
        await asyncio.wait_for(worker.drain_pending(), timeout=10)

    async def found(self) -> dict[str, int]:
        rows = "FROM inbound_webhooks WHERE dedup_key = ANY($1)"
        count = self.pool.fetchval
        return {
            "stored": await count(f"SELECT count(*) {rows}", self.ids),
            "failed or open": await count(
                f"SELECT count(*) {rows} AND (processed_at IS NULL OR attempts > 0)", self.ids
            ),
            "in the inbox": await count(
                "SELECT count(*) FROM meta_inbox_messages WHERE meta_message_id = ANY($1)", self.ids
            ),
            "replies": await count(f"SELECT count(*) FROM wa_outbox WHERE {THREAD}", self.phone),
            "media": await count(f"SELECT count(*) FROM events_outbox WHERE {MEDIA}", self.phone),
        }


@pytest_asyncio.fixture
async def delivery(monkeypatch):
    monkeypatch.setattr(wa, "_verify_whatsapp_signature", lambda *_args: True)
    monkeypatch.setattr(wa, "_TOLD", {})
    try:
        pool = await asyncpg.create_pool(DB_URL, min_size=1, max_size=5, command_timeout=10)
    except (OSError, asyncpg.PostgresError) as exc:
        pytest.skip(f"no test database ({type(exc).__name__})")
    sent = Delivery(pool)
    yield sent
    try:
        async with asyncio.timeout(10):
            for table, where, value in (
                ("wa_outbox", THREAD, sent.phone),
                ("meta_inbox_messages", THREAD, sent.phone),
                ("meta_inbox_threads", "counterpart_phone = $1", sent.phone),
                ("wa_reply_claims", "wamid = ANY($1)", sent.ids),
                ("events_outbox", MEDIA, sent.phone),
                ("events_outbox", "payload->>'dedup_key' = ANY($1)", sent.ids),
                ("inbound_webhooks", "dedup_key = ANY($1)", sent.ids),
            ):
                await pool.execute(f"DELETE FROM {table} WHERE {where}", value)
    finally:
        pool.terminate()  # at once, whatever a failed test left open


ONCE = {"stored": 2, "failed or open": 0, "in the inbox": 2, "replies": 2, "media": 1}


HALF = {"stored": 1, "failed or open": 1, "in the inbox": 0, "replies": 0, "media": 0}


async def test_a_delivery_needs_one_connection_at_a_time(delivery):
    """One that asks for a second while it holds the first stops for good as soon as as many
    deliveries as the pool has places come together."""
    shared, delivery.pool = delivery.pool, await asyncpg.create_pool(DB_URL, min_size=1, max_size=1)
    try:
        async with asyncio.timeout(10):
            assert await delivery.send() == 200
    finally:
        delivery.pool.terminate()
        delivery.pool = shared
    assert await delivery.found() == ONCE


async def test_a_connection_lost_before_the_row_is_closed_is_recovered_once(delivery):
    """The row is closed on the connection of the message: both are lost together."""
    handle = wa._handle_meta_inbox_message

    async def handled_then_lost(conn, *args, **kwargs) -> None:
        await handle(conn, *args, **kwargs)
        conn.terminate()

    with patch.object(wa, "_handle_meta_inbox_message", handled_then_lost):
        assert await delivery.send() == 200
    assert await delivery.found() == {**ONCE, "failed or open": 2, "in the inbox": 1, "replies": 1}
    await delivery.recover()
    assert await delivery.found() == ONCE


async def test_nothing_starts_until_the_whole_delivery_is_stored(delivery):
    assert await delivery.send_and_fail() == 503
    assert await delivery.found() == HALF


async def test_meta_comes_back_before_the_recovery(delivery):
    await delivery.send_and_fail()
    assert await delivery.send() == 200
    assert await delivery.found() == ONCE
    await delivery.recover()
    assert await delivery.found() == ONCE


async def test_the_recovery_comes_before_meta(delivery):
    await delivery.send_and_fail()
    await delivery.recover()
    # The row holds the whole delivery: both messages have their reply already.
    assert await delivery.found() == {**ONCE, "stored": 1, "media": 0}
    assert await delivery.send() == 200
    assert await delivery.found() == ONCE


async def test_meta_and_the_recovery_come_at_the_same_moment(delivery):
    await delivery.send_and_fail()
    claim, both = wa._claim_wamid_reply, asyncio.Barrier(2)
    met = []

    async def claim_together(*args) -> bool:
        if len(met) < 2:  # the first message, once for Meta and once for the worker
            met.append(args[1])
            await both.wait()
        return await claim(*args)

    with patch.object(wa, "_claim_wamid_reply", claim_together):
        async with asyncio.timeout(10), asyncio.TaskGroup() as group:  # one fails, both end
            meta = group.create_task(delivery.send())
            group.create_task(delivery.recover())
    assert met == [delivery.ids[0]] * 2
    assert meta.result() == 200
    assert await delivery.found() == ONCE


async def test_a_message_stored_but_said_to_have_failed_is_answered_once(delivery):
    """Simulated: the write is committed, then an error is raised in place of its answer."""
    assert await delivery.send_and_fail(stored=True) == 503
    assert await delivery.found() == {**HALF, "stored": 2, "failed or open": 2}
    assert await delivery.send() == 200
    assert await delivery.found() == ONCE


@pytest.mark.parametrize(
    "sqlstate",
    [
        "08006",  # connection failure
        "53300",  # too many connections
        "57P01",  # the server is stopping
        "57P02",  # it crashed
        "57P03",  # it is starting
        "57014",  # its time limit for a statement
        "55P03",  # its time limit for a lock
        "53100",  # the disk is full
        "40P01",  # a deadlock
        "23505",  # the row's own number is taken
        "54000",  # no transaction numbers left, or a text too long: the same code
        "22P05",  # a character it cannot take
        "XX000",  # something it did not expect
    ],
)
async def test_whatever_the_error_the_message_is_asked_again(delivery, sqlstate):
    assert await delivery.send_and_fail(sqlstate) == 503
    assert await delivery.found() == HALF
    assert await delivery.send() == 200
    assert await delivery.found() == ONCE


@pytest.mark.parametrize(("sqlstate", "stored"), [("54000", 1), ("08006", 0)])
async def test_the_others_of_the_delivery_are_stored_unless_the_database_is_away(
    delivery, sqlstate, stored
):
    """The first message fails: the second does not wait for it, for up to seven days."""
    assert await delivery.send_and_fail(sqlstate, message=0) == 503
    assert await delivery.found() == {**HALF, "stored": stored, "failed or open": stored}


async def test_the_same_delivery_again_is_no_error(delivery):
    for _ in range(3):
        assert await delivery.send() == 200
    # As before, the photo is handed over each time.
    assert await delivery.found() == {**ONCE, "media": 3}


TEXTS = [
    (r'"He\u0000llo"', "Hello"),
    (r'"Hello \ud83d"', "Hello \ufffd"),
    (r'"Hello \ude00\ud83d"', "Hello \ufffd\ufffd"),
    (r'"Hello \ud83d\ude00"', "Hello \U0001f600"),
    (r'"C:\\u0000"', r"C:\u0000"),
]
VALUES = [
    ("NaN", None),
    ("-Infinity", None),
    ("1e999", None),
    ("1.5", 1.5),
    (r'[{"a\u0000b": ["\u0000"]}, 1e999]', [{"ab": [""]}, None]),
    (r'{"id\u0000": 2, "id": 1, "i\u0000d": 3}', {"id": 1}),
]


@pytest.mark.parametrize(
    ("place", "json_text", "kept"),
    [(place, *text) for place in ("text", "name") for text in TEXTS]
    + [("beside", *value) for value in VALUES],
)
async def test_a_character_the_database_refuses_does_not_lose_the_delivery(
    delivery, place, json_text, kept
):
    value = delivery.payload["entry"][0]["changes"][0]["value"]
    if place == "text":
        delivery.messages[0]["text"]["body"] = "MARK"
    elif place == "name":
        value["contacts"][0]["profile"]["name"] = "MARK"
    else:
        value["new_from_meta"] = "MARK"
    body = json.dumps(delivery.payload).replace('"MARK"', json_text).encode()
    assert await delivery.send(body) == 200
    assert await delivery.found() == ONCE
    row = json.loads(
        await delivery.pool.fetchval(
            "SELECT payload FROM inbound_webhooks WHERE dedup_key = $1", delivery.ids[0]
        )
    )["entry"][0]["changes"][0]["value"]
    found = {
        "text": row["messages"][0]["text"]["body"],
        "name": row["contacts"][0]["profile"]["name"],
        "beside": row.get("new_from_meta"),
    }
    assert found[place] == kept


async def test_a_message_that_comes_back_for_days_does_not_stop_the_others(delivery, caplog):
    """Its id is too long for the table's index: 503 each time. The pool has one connection."""
    bad = Delivery(delivery.pool)
    bad.messages[:] = [{**bad.messages[0], "id": "".join(uuid4().hex for _ in range(200))}]
    bad.ids = [bad.messages[0]["id"]]
    shared = delivery.pool
    bad.pool = delivery.pool = await asyncpg.create_pool(DB_URL, min_size=1, max_size=1)
    try:
        async with asyncio.timeout(20), asyncio.TaskGroup() as group:
            returns = [group.create_task(bad.send()) for _ in range(5)]
            good = group.create_task(delivery.send())
            returns += [group.create_task(bad.send()) for _ in range(5)]
    finally:
        delivery.pool.terminate()
        bad.pool = delivery.pool = shared
    assert good.result() == 200
    assert await delivery.found() == ONCE
    assert [task.result() for task in returns] == [503] * 10
    assert (await bad.found())["stored"] == 0
    said = [r.levelname for r in caplog.records if "message not stored" in r.getMessage()]
    assert said == ["ERROR"] + ["WARNING"] * 9


@pytest.mark.parametrize("stop", ["pg_terminate_backend", "pg_cancel_backend"])
async def test_a_write_stopped_by_the_server_is_asked_again(delivery, stop):
    """The write waits for another one of the same message; then the server ends its
    connection, or only the statement, as a time limit does."""
    waiting = (
        "SELECT pid FROM pg_stat_activity WHERE wait_event_type = 'Lock' "
        "AND query LIKE '%INSERT INTO inbound_webhooks%' AND $1 = ANY(pg_blocking_pids(pid))"
    )
    async with asyncio.timeout(10), delivery.pool.acquire() as other:
        write = other.transaction()
        await write.start()
        await other.execute(
            "INSERT INTO inbound_webhooks (channel, payload, dedup_key) "
            "VALUES ('whatsapp', '{}', $1)",
            delivery.ids[0],
        )
        async with asyncio.TaskGroup() as group:
            call = group.create_task(delivery.send())
            while not (pid := await delivery.pool.fetchval(waiting, other.get_server_pid())):
                await asyncio.sleep(0.01)
            await delivery.pool.execute(f"SELECT {stop}($1)", pid)
        await write.rollback()
    assert call.result() == 503
    assert (await delivery.found())["stored"] == 0
    assert await delivery.send() == 200
    assert await delivery.found() == ONCE


@contextmanager
def _wake_up(instead):
    """Replace the wake-up of a stored message; a photo handed over still leaves."""
    real = inbound_webhook_repo.events_outbox.publish

    async def publish(conn, channel, payload):
        if channel == inbound_webhook_repo.NOTIFY_CHANNEL:
            return await instead(conn)
        return await real(conn, channel, payload)

    with patch.object(inbound_webhook_repo.events_outbox, "publish", publish):
        yield


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT 1/0",
        "ROLLBACK",
        "SELECT pg_terminate_backend(pg_backend_pid())",
        "SELECT pg_sleep(9)",
    ],
    ids=["fails", "ends its transaction", "loses the connection", "runs out of time"],
)
async def test_a_failed_wake_up_does_not_undo_the_stored_message(delivery, sql):
    """The message is committed before it: whatever the wake-up does, 200 is true."""
    with _wake_up(lambda conn: conn.execute(sql, timeout=0.2)):
        assert await delivery.send() == 200
    assert await delivery.found() == ONCE


async def test_a_wake_up_that_is_rolled_back_is_not_acknowledged(delivery):
    async def written_then_lost(conn) -> int:
        conn.terminate()
        return 777

    acknowledge = AsyncMock()
    with (
        _wake_up(written_then_lost),
        patch.object(inbound_webhook_repo.events_outbox, "acknowledge", acknowledge),
    ):
        assert await delivery.send() == 200
    acknowledge.assert_not_awaited()
    assert await delivery.found() == ONCE


async def test_a_stop_between_the_message_and_its_wake_up_is_recovered(delivery):
    """No answer to Meta, no background task, no wake-up: the row alone is enough."""
    stored = asyncio.Event()

    async def never_ends(_conn) -> None:
        stored.set()
        await asyncio.Event().wait()

    with _wake_up(never_ends):
        async with asyncio.timeout(10), asyncio.TaskGroup() as group:
            call = group.create_task(delivery.send())
            await stored.wait()
            call.cancel()
    assert await delivery.found() == HALF
    await delivery.recover()
    assert await delivery.found() == {**ONCE, "stored": 1, "media": 0}


async def test_two_workers_do_not_take_the_same_row(delivery):
    await delivery.send_and_fail()
    await delivery.make_due()
    taken: list[str] = []
    first_has_it, second_looked = asyncio.Event(), asyncio.Event()

    async def handler(payload: dict) -> None:
        taken.append(payload["entry"][0]["changes"][0]["value"]["messages"][0]["id"])
        first_has_it.set()
        if len(taken) == 1:  # the first worker holds its row while the second one looks
            await second_looked.wait()

    async def second() -> None:
        await first_has_it.wait()
        try:
            await workers[1].drain_pending()
        finally:
            second_looked.set()

    workers = [WebhookProcessor(delivery.pool, {"whatsapp": handler}) for _ in range(2)]
    async with asyncio.timeout(10), asyncio.TaskGroup() as both:  # a failed worker ends the test
        both.create_task(workers[0].drain_pending())
        both.create_task(second())
    assert taken.count(delivery.ids[0]) == 1
