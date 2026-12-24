"""A WhatsApp delivery stored by half is answered once, whoever comes back first.

The real webhook, ledger and recovery worker on a real Postgres. The first call
loses the database after its first message and answers 503; then Meta sends the
same delivery again: before the recovery worker, after it, or at the same moment.
Two connections and committed rows are the point: on one connection the worker
cannot wait for itself. The errors are raised by the server or by the driver.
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
        self.taken = f"taken-{mark.hex}"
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

    async def send(self) -> int:
        app = FastAPI()
        app.include_router(wa.router)
        app.state.db_pool = self.pool
        transport = httpx.ASGITransport(app=app)
        body = json.dumps(self.payload).encode()  # as Meta writes it: half an emoji is \\ud83d
        with patch.object(wa, "_verify_whatsapp_signature", return_value=True):
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
                return (await http.post(wa.router.prefix, content=body)).status_code

    async def send_and_fail(self, sqlstate: str = "08006", *, stored: bool = False) -> int:
        """The first message is stored; the server answers the second with this error."""
        store = inbound_webhook_repo.persist

        async def persist(pool, **row):
            if row["dedup_key"] == self.ids[1]:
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
async def delivery():
    try:
        pool = await asyncpg.create_pool(DB_URL, min_size=1, max_size=5)
    except (OSError, asyncpg.PostgresError) as exc:
        pytest.skip(f"no test database ({type(exc).__name__})")
    sent = Delivery(pool)
    yield sent
    for table, where, value in (
        ("wa_outbox", THREAD, sent.phone),
        ("meta_inbox_messages", THREAD, sent.phone),
        ("meta_inbox_threads", "counterpart_phone = $1", sent.phone),
        ("wa_reply_claims", "wamid = ANY($1)", sent.ids),
        ("events_outbox", MEDIA, sent.phone),
        ("events_outbox", "payload->>'dedup_key' = ANY($1)", sent.ids),
        ("inbound_webhooks", "dedup_key = ANY($1)", [*sent.ids, sent.taken]),
    ):
        await pool.execute(f"DELETE FROM {table} WHERE {where}", value)
    await pool.close()


ONCE = {"stored": 2, "failed or open": 0, "in the inbox": 2, "replies": 2, "media": 1}


HALF = {"stored": 1, "failed or open": 1, "in the inbox": 0, "replies": 0, "media": 0}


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
    """The answer of the database is lost after the commit."""
    assert await delivery.send_and_fail(stored=True) == 503
    assert await delivery.found() == {**HALF, "stored": 2, "failed or open": 2}
    assert await delivery.send() == 200
    assert await delivery.found() == ONCE


@pytest.mark.parametrize(
    "sqlstate",
    [
        "40P01",  # deadlock
        "40001",  # serialization failure
        "53100",  # disk full
        "53300",  # too many connections
        "57014",  # statement cancelled
        "23505",  # unique violation: only of the row id, the message id cannot raise it
        "2200H",  # sequence exhausted: same family as a refused content, but it can be cured
        "54001",  # statement too complex: the same
        "42P01",  # a missing table: a defect of ours, cured by a deploy
        "P0001",  # an error nobody foresaw
    ],
)
async def test_any_other_error_is_asked_again(delivery, sqlstate):
    assert await delivery.send_and_fail(sqlstate) == 503


def _text(body: object):
    return lambda message: message["text"].update(body=body)


REFUSED = {
    "22P05": _text("a zero byte \x00"),
    "22000": _text("half an emoji \ud83d"),
    "22P02": _text(float("nan")),
    "22021": lambda message: message.update(id=f"{message['id']}\x00"),
    "54000": lambda message: message.update(id="".join(uuid4().hex for _ in range(400))),
}


def test_every_final_error_has_a_payload_that_raises_it():
    assert set(REFUSED) == set(wa._CONTENT_REFUSED)


@pytest.mark.parametrize("sqlstate", REFUSED)
async def test_a_content_that_can_never_be_stored_is_not_asked_again(delivery, sqlstate):
    """The payload itself makes the server, or the driver, refuse it."""
    REFUSED[sqlstate](delivery.messages[0])
    store, seen = inbound_webhook_repo.persist, []

    async def persist(pool, **row):
        try:
            return await store(pool, **row)
        except asyncpg.PostgresError as exc:
            seen.append(exc.sqlstate)
            raise

    with patch.object(inbound_webhook_repo, "persist", persist):
        assert await delivery.send() == 200
    assert seen[0] == sqlstate


async def test_a_taken_row_id_passes_at_the_next_delivery(delivery):
    """The sequence is behind the table: the row id is refused once, not the message."""
    now = await delivery.pool.fetchval(
        "SELECT nextval(pg_get_serial_sequence('inbound_webhooks', 'id'))"
    )
    await delivery.pool.execute(
        "INSERT INTO inbound_webhooks (id, channel, payload, dedup_key, processed_at) "
        "VALUES ($1, 'test', '{}', $2, NOW())",
        now + 1,
        delivery.taken,
    )
    assert await delivery.send() == 503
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
    ["SELECT 1/0", "ROLLBACK", "SELECT pg_terminate_backend(pg_backend_pid())"],
    ids=["fails", "ends its transaction", "loses the connection"],
)
async def test_a_failed_wake_up_does_not_undo_the_stored_message(delivery, sql):
    """The message is committed before it: whatever the wake-up does, 200 is true."""
    with _wake_up(lambda conn: conn.execute(sql)):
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
