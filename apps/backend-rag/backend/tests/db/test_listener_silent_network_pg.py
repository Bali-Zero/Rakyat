"""A network that goes silent under one change of the practice listener, on a real database.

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
        self.tasks: set[asyncio.Task] = set()

    async def __aenter__(self) -> _Wire:
        self.server = await asyncio.start_server(self._accept, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]
        return self

    async def __aexit__(self, *_) -> None:
        self.server.close()
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        await self.server.wait_closed()

    def cut(self) -> None:
        self.flowing.clear()
        self.flowing = asyncio.Event()  # the next connections have an event of their own
        self.flowing.set()

    async def _accept(self, reader, writer) -> None:
        self.tasks.add(asyncio.current_task())
        flowing, database = self.flowing, urlsplit(DSN)
        with contextlib.suppress(OSError, asyncio.CancelledError):
            there, back = await asyncio.open_connection(database.hostname, database.port or 5432)
            await asyncio.gather(
                self._pipe(reader, back, flowing),
                self._pipe(there, writer, flowing),
                return_exceptions=True,  # one that fails does not leave the other alone
            )
        writer.close()

    @staticmethod
    async def _pipe(source, target, flowing) -> None:
        try:
            while data := await source.read(65536):
                await flowing.wait()
                target.write(data)
                await target.drain()
        finally:
            target.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("silent_under", "payment", "what", "command_timeout"),
    [
        # A read is cancelled by the change's budget, long before the pool's command_timeout.
        ("recorded_without_notifications", "unpaid", PAID, 60),
        ("client_told_today", "unpaid", PAID, 60),
        ("linked_with_emails", "paid", START, 60),
        # The activity row has no budget: the pool's command_timeout stops its statement.
        ("_log_activity", "paid", START, 3),
    ],
    ids=["historical check", "told today", "link check", "activity row"],
)
async def test_a_silent_network_under_one_change_does_not_hold_the_next(  # noqa: F811
    case, monkeypatch, silent_under, payment, what, command_timeout
):
    """The connection stays open and no byte passes any more, either way: only a limit on giving
    it back ends the first change."""
    practice = await case.practice(payment=payment)
    lost, next_one = await case.change(practice, what), await case.change(practice, DONE)
    real, stopped_by = getattr(mod, silent_under), []

    async with _Wire() as wire:

        async def silent_the_first_time(*args):
            if stopped_by:
                return await real(*args)
            stopped_by.append(None)
            wire.cut()
            try:
                return await real(*args)
            finally:
                stopped_by[0] = "the budget" if asyncio.current_task().cancelling() else "the pool"

        monkeypatch.setattr(mod, silent_under, silent_the_first_time)
        monkeypatch.setattr(mod, "_READ_BUDGET_S", 3)
        monkeypatch.setattr(mod, "_AUDIT_WAIT_S", 3)
        pool = await asyncpg.create_pool(
            DSN,
            host="127.0.0.1",
            port=wire.port,
            min_size=1,
            max_size=3,
            command_timeout=command_timeout,
            server_settings={"search_path": await case.admin.fetchval("SELECT current_schema()")},
            init=init_asyncpg_connection,
        )
        try:
            case.listener = mod.PracticeStatusListener(DSN, pool)
            # At once, as the database announces them: the second waits for the practice's turn.
            await asyncio.wait_for(asyncio.gather(case.handle(lost), case.handle(next_one)), 20)
            assert stopped_by == ["the pool" if command_timeout == 3 else "the budget"]
            assert [(mail["to"], mail["cc"]) for mail in case.sent] == [(CLIENT, TEAM)]
            assert [audit[:2] for audit in await case.audits()] == [
                ("completion_client", _event(next_one))
            ]
            await asyncio.wait_for(pool.close(), 5)  # every connection was given back
        finally:
            pool.terminate()
