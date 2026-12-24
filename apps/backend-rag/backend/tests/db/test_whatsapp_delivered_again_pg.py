"""A WhatsApp delivery stored by half is answered once, whoever comes back first.

The real webhook, ledger and recovery worker on a real Postgres. The first call
loses the database after its first message and answers 503; then Meta sends the
same delivery again, before or after the recovery worker. Two connections and
committed rows are the point: on one connection the worker cannot wait for itself.
Invented numbers and texts; only the rows of the test are removed at the end.
"""

from __future__ import annotations

import asyncio
import os
from unittest.mock import patch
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
        messages = [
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
            "messages": messages,
        }
        entry = {"id": "1", "changes": [{"field": "messages", "value": value}]}
        self.payload = {"object": "whatsapp_business_account", "entry": [entry]}

    async def send(self) -> int:
        app = FastAPI()
        app.include_router(wa.router)
        app.state.db_pool = self.pool
        transport = httpx.ASGITransport(app=app)
        with patch.object(wa, "_verify_whatsapp_signature", return_value=True):
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
                return (await http.post(wa.router.prefix, json=self.payload)).status_code

    async def send_and_lose_the_database(self) -> int:
        """The first message is stored, then the connection is gone."""
        store = inbound_webhook_repo.persist

        async def persist(pool, **row):
            if row["dedup_key"] == self.ids[1]:
                raise asyncpg.ConnectionDoesNotExistError("gone")
            return await store(pool, **row)

        with patch.object(inbound_webhook_repo, "persist", persist):
            return await self.send()

    async def recover(self) -> None:
        """The worker's pass, once the row is due (30 seconds after the failed call)."""

        async def whatsapp(payload: dict) -> str | None:
            return await wa.route_whatsapp_recovery(
                payload, db_pool=self.pool, legacy_route=pytest.fail
            )

        await self.pool.execute(
            "UPDATE inbound_webhooks SET next_retry_at = NOW() WHERE dedup_key = ANY($1)", self.ids
        )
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
        ("inbound_webhooks", "dedup_key = ANY($1)", sent.ids),
    ):
        await pool.execute(f"DELETE FROM {table} WHERE {where}", value)
    await pool.close()


ONCE = {"stored": 2, "failed or open": 0, "in the inbox": 2, "replies": 2, "media": 1}


async def test_nothing_starts_until_the_whole_delivery_is_stored(delivery):
    assert await delivery.send_and_lose_the_database() == 503
    assert await delivery.found() == {
        "stored": 1,
        "failed or open": 1,
        "in the inbox": 0,
        "replies": 0,
        "media": 0,
    }


async def test_meta_comes_back_before_the_recovery(delivery):
    await delivery.send_and_lose_the_database()
    assert await delivery.send() == 200
    assert await delivery.found() == ONCE
    await delivery.recover()
    assert await delivery.found() == ONCE


async def test_the_recovery_comes_before_meta(delivery):
    await delivery.send_and_lose_the_database()
    await delivery.recover()
    # The row holds the whole delivery: both messages have their reply already.
    assert await delivery.found() == {**ONCE, "stored": 1, "media": 0}
    assert await delivery.send() == 200
    assert await delivery.found() == ONCE


async def test_two_workers_do_not_take_the_same_row(delivery):
    await delivery.send_and_lose_the_database()
    await delivery.pool.execute(
        "UPDATE inbound_webhooks SET next_retry_at = NOW() WHERE dedup_key = ANY($1)", delivery.ids
    )
    taken: list[str] = []
    both_looked = asyncio.Event()

    async def handler(payload: dict) -> None:
        taken.append(payload["entry"][0]["changes"][0]["value"]["messages"][0]["id"])
        if len(taken) == 1:  # the first worker holds its row while the second one looks
            await both_looked.wait()

    workers = [WebhookProcessor(delivery.pool, {"whatsapp": handler}) for _ in range(2)]
    first = asyncio.create_task(workers[0].drain_pending())
    while not taken:
        await asyncio.sleep(0.01)
    try:
        await asyncio.wait_for(workers[1].drain_pending(), timeout=10)
    finally:
        both_looked.set()
        await first
    assert taken.count(delivery.ids[0]) == 1
