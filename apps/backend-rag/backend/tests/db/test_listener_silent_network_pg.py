"""A network that goes silent in the middle of a read of the practice listener, on a real database.

The connections of the pool pass through a TCP proxy that can stop passing bytes without closing
anything, as a lost route does. All data is invented; the mails are caught at the transport.
"""

from __future__ import annotations

import asyncio
import contextlib
from urllib.parse import urlsplit

import asyncpg
import pytest

from backend.core.pg_json_codec import init_asyncpg_connection
from backend.services.crm import practice_status_listener as mod
from backend.tests.db.test_client_mail_events_pg import (  # noqa: F401 - case is a fixture
    CLIENT,
    DONE,
    DSN,
    PAID,
    START,
    TEAM,
    _event,
    case,
)


class _Wire:
    """A TCP proxy to the test database. cut() silences the connections open at that moment."""

    def __init__(self) -> None:
        self.flowing = asyncio.Event()
        self.flowing.set()
        self.pipes: set[asyncio.Task] = set()

    def cut(self) -> None:
        self.flowing.clear()
        self.flowing = asyncio.Event()  # the next connections have an event of their own
        self.flowing.set()

    async def accept(self, reader, writer) -> None:
        database = urlsplit(DSN)
        there, back = await asyncio.open_connection(database.hostname, database.port or 5432)
        for source, target in ((reader, back), (there, writer)):
            pipe = asyncio.create_task(self._pipe(source, target, self.flowing))
            self.pipes.add(pipe)

    @staticmethod
    async def _pipe(source, target, flowing) -> None:
        with contextlib.suppress(OSError):
            while data := await source.read(65536):
                await flowing.wait()
                target.write(data)
                await target.drain()
        target.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("silent_under", "payment", "what"),
    [
        ("recorded_without_notifications", "unpaid", PAID),
        ("client_told_today", "unpaid", PAID),
        ("linked_with_emails", "paid", START),
        ("_log_activity", "paid", START),
    ],
)
async def test_a_silent_network_under_one_change_does_not_hold_the_next_for_ever(  # noqa: F811
    case, monkeypatch, silent_under, payment, what
):
    """The server answers, the answer is lost: only the limit on giving the connection back ends it."""
    practice = await case.practice(payment=payment)
    lost, next_one = await case.change(practice, what), await case.change(practice, DONE)
    wire = _Wire()
    server = await asyncio.start_server(wire.accept, "127.0.0.1", 0)
    pool = await asyncpg.create_pool(
        DSN,
        host="127.0.0.1",
        port=server.sockets[0].getsockname()[1],
        min_size=1,
        max_size=3,
        command_timeout=2,
        server_settings={"search_path": await case.admin.fetchval("SELECT current_schema()")},
        init=init_asyncpg_connection,
    )
    real, calls = getattr(mod, silent_under), []

    async def silent_the_first_time(*args):
        calls.append(args)
        if len(calls) == 1:
            wire.cut()
        return await real(*args)

    monkeypatch.setattr(mod, silent_under, silent_the_first_time)
    monkeypatch.setattr(mod, "_READ_BUDGET_S", 2)
    monkeypatch.setattr(mod, "_AUDIT_WAIT_S", 2)
    case.listener = mod.PracticeStatusListener(DSN, pool)
    try:
        # At once, as the database announces them: the second waits for the practice's turn.
        await asyncio.wait_for(asyncio.gather(case.handle(lost), case.handle(next_one)), 15)
        assert calls
        assert [(mail["to"], mail["cc"]) for mail in case.sent] == [(CLIENT, TEAM)]
        assert [audit[:2] for audit in await case.audits()] == [
            ("completion_client", _event(next_one))
        ]
        await asyncio.wait_for(pool.close(), 5)  # every connection was given back
    finally:
        pool.terminate()
        server.close()
        for pipe in wire.pipes:
            pipe.cancel()
