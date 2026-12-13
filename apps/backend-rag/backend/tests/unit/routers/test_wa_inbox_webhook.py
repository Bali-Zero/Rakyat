"""Webhook-side tests for the WA Meta Inbox ledger persistence.

Exercises the helper functions in whatsapp_chat.py that the background task
calls, against a recording mock asyncpg connection. Asserts the panel-required
invariants (spec sezione 3):

  - inbound dedup: ON CONFLICT(meta_message_id) DO NOTHING → no bot enqueue
    on a duplicate Meta retry.
  - new inbound + bot-handled thread → bot reply enqueued (queued ledger row +
    wa_outbox needs_generation=true). Bot text NOT generated in the webhook.
  - new inbound + human_handling=true → NO bot enqueue.
  - status callback NEVER touches last_customer_at (24h window integrity).
  - orphan status (unknown wamid) → staged in wa_status_pending.
  - scope: the background task ignores changes for other phone_number_ids.
  - item C5 (read receipt): a genuinely NEW inbound message marks itself read
    via whatsapp_service.mark_message_read(wamid) AFTER the transaction
    commits; a duplicate (Meta retry) never does; a mark-read failure never
    propagates (ingestion must survive it).

Arming contract (gate review 2026-07-25): C5 is gated by the SAME dedicated
WA_OUTBOX_MANNERS_ENABLED kill-switch as C3/C4 in wa_outbox_worker.py,
DEFAULT OFF in production (unset today). Every "guilt" test above explicitly
ARMS it via monkeypatch — this file is specifically about exercising the C5
behavior, so tests opt IN to the real production default (off) only where
that default is itself under test (see
test_read_receipt_disabled_by_default_flag_off /
test_read_receipt_disabled_by_default_flag_explicit_false).
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.app.routers import whatsapp_chat
from backend.services.integrations.wa_outbox_worker import META_INBOX_PHONE_NUMBER_ID

OTHER_PHONE_NUMBER_ID = "9999999999999"


class RecordingConn:
    """Mock asyncpg connection that records execute/fetchrow SQL + args.

    fetchrow returns values from a scripted queue (one per call, in order);
    fetchval returns from its own queue. transaction() is a no-op async CM.
    """

    def __init__(
        self,
        fetchrow_results: list[Any] | None = None,
        fetchval_results: list[Any] | None = None,
    ) -> None:
        self.executed: list[tuple[str, tuple[Any, ...]]] = []
        self.fetchrow_calls: list[tuple[str, tuple[Any, ...]]] = []
        self._fetchrow_results = list(fetchrow_results or [])
        self._fetchval_results = list(fetchval_results or [])

    async def execute(self, sql: str, *args: Any) -> str:
        self.executed.append((sql, args))
        return "UPDATE 1"

    async def fetchrow(self, sql: str, *args: Any) -> Any:
        self.fetchrow_calls.append((sql, args))
        if self._fetchrow_results:
            return self._fetchrow_results.pop(0)
        return None

    async def fetchval(self, sql: str, *args: Any) -> Any:
        if self._fetchval_results:
            return self._fetchval_results.pop(0)
        return None

    def transaction(self) -> Any:
        @asynccontextmanager
        async def _cm():
            yield

        return _cm()

    def all_sql(self) -> str:
        joined = " ".join(sql for sql, _ in self.executed)
        joined += " ".join(sql for sql, _ in self.fetchrow_calls)
        return joined


def _msg(wamid: str = "wamid.A", body: str = "hello", phone: str = "628111") -> dict[str, Any]:
    return {
        "id": wamid,
        "from": phone,
        "type": "text",
        "timestamp": "1717400000",
        "text": {"body": body},
    }


@pytest.mark.asyncio
async def test_new_inbound_bot_handled_enqueues_bot_reply() -> None:
    conn = RecordingConn(
        fetchrow_results=[
            {"thread_id": 7, "human_handling": False},  # thread upsert
            {"id": 100},  # inbound ledger insert (new)
            {"id": 101},  # bot queued ledger insert
        ],
        fetchval_results=[whatsapp_chat.WAMID_CLAIMANT_META_INBOX],  # wins the claim
    )
    await whatsapp_chat._handle_meta_inbox_message(conn, _msg(), "Mario", webhook_id=5)

    sql = conn.all_sql()
    assert "INSERT INTO meta_inbox_threads" in sql
    assert "GREATEST" in sql  # last_customer_at via GREATEST
    # partial-index arbiter — the WHERE predicate is load-bearing (without it
    # Postgres can't match uq_meta_inbox_messages_wamid and the INSERT raises).
    assert "ON CONFLICT (meta_message_id) WHERE meta_message_id IS NOT NULL" in sql
    assert "DO NOTHING" in sql
    assert "INSERT INTO wa_outbox" in sql
    # bot ledger row inserted as queued/bot, needs_generation enqueued
    assert any("'bot'" in s and "queued" in s for s, _ in conn.fetchrow_calls)
    assert any("needs_generation, status" in s for s, _ in conn.executed)


@pytest.mark.asyncio
async def test_duplicate_inbound_does_not_enqueue_bot() -> None:
    conn = RecordingConn(
        fetchrow_results=[
            {"thread_id": 7, "human_handling": False},  # thread upsert
            None,  # inbound insert → ON CONFLICT DO NOTHING → no row
        ],
        fetchval_results=[whatsapp_chat.WAMID_CLAIMANT_META_INBOX],  # wins the claim
    )
    await whatsapp_chat._handle_meta_inbox_message(conn, _msg(), "Mario", webhook_id=5)

    # No wa_outbox enqueue, no bot ledger row.
    assert not any("INSERT INTO wa_outbox" in s for s, _ in conn.executed)
    assert not any("'bot'" in s for s, _ in conn.fetchrow_calls[1:])


@pytest.mark.asyncio
async def test_new_inbound_human_handling_no_bot() -> None:
    conn = RecordingConn(
        fetchrow_results=[
            {"thread_id": 7, "human_handling": True},  # thread upsert (human owns it)
            {"id": 100},  # inbound ledger insert (new)
        ],
        fetchval_results=[whatsapp_chat.WAMID_CLAIMANT_META_INBOX],  # wins the claim
    )
    await whatsapp_chat._handle_meta_inbox_message(conn, _msg(), "Mario", webhook_id=5)

    assert not any("INSERT INTO wa_outbox" in s for s, _ in conn.executed)


@pytest.mark.asyncio
async def test_status_callback_never_touches_last_customer_at() -> None:
    conn = RecordingConn(
        fetchrow_results=[
            {"id": 100, "status": "sent"},  # existing ledger row lookup
        ]
    )
    await whatsapp_chat._apply_status_callback(
        conn, {"id": "wamid.A", "status": "delivered"}
    )

    # Status advanced to delivered on the ledger row...
    assert any(
        "UPDATE meta_inbox_messages SET status" in s and "delivered" in str(a)
        for s, a in conn.executed
    )
    # ...and NOTHING wrote last_customer_at / meta_inbox_threads.
    assert not any("last_customer_at" in s for s, _ in conn.executed)
    assert not any("meta_inbox_threads" in s for s, _ in conn.executed)


@pytest.mark.asyncio
async def test_status_callback_does_not_regress() -> None:
    """A 'sent' receipt arriving after 'read' must NOT downgrade the row."""
    conn = RecordingConn(fetchrow_results=[{"id": 100, "status": "read"}])
    await whatsapp_chat._apply_status_callback(conn, {"id": "wamid.A", "status": "sent"})

    assert not any("UPDATE meta_inbox_messages SET status" in s for s, _ in conn.executed)


@pytest.mark.asyncio
async def test_orphan_status_staged_in_pending() -> None:
    conn = RecordingConn(fetchrow_results=[None])  # ledger lookup → unknown wamid
    await whatsapp_chat._apply_status_callback(
        conn, {"id": "wamid.ORPHAN", "status": "read"}
    )

    assert any("INSERT INTO wa_status_pending" in s for s, _ in conn.executed)
    assert not any("UPDATE meta_inbox_messages" in s for s, _ in conn.executed)


@pytest.mark.asyncio
async def test_failed_status_records_error() -> None:
    conn = RecordingConn(fetchrow_results=[{"id": 100, "status": "sent"}])
    await whatsapp_chat._apply_status_callback(
        conn,
        {
            "id": "wamid.A",
            "status": "failed",
            "errors": [{"title": "Message undeliverable"}],
        },
    )
    assert any(
        "status = 'failed'" in s and "Message undeliverable" in str(a)
        for s, a in conn.executed
    )


@pytest.mark.asyncio
async def test_new_inbound_marks_message_read(monkeypatch: pytest.MonkeyPatch) -> None:
    """Item C5: a genuinely new inbound customer message is marked read via
    the Graph API, using the exact wamid, AFTER the DB transaction commits.

    Arming contract (gate review 2026-07-25): WA_OUTBOX_MANNERS_ENABLED
    defaults to OFF in production (unset today) — this "guilt" test opts IN
    to the real canary-armed state; the production default itself is
    exercised separately by test_read_receipt_disabled_by_default_*."""
    monkeypatch.setenv("WA_OUTBOX_MANNERS_ENABLED", "true")
    conn = RecordingConn(
        fetchrow_results=[
            {"thread_id": 7, "human_handling": False},  # thread upsert
            {"id": 100},  # inbound ledger insert (new)
            {"id": 101},  # bot queued ledger insert
        ],
        fetchval_results=[whatsapp_chat.WAMID_CLAIMANT_META_INBOX],  # wins the claim
    )
    mark_read = AsyncMock(return_value=True)
    monkeypatch.setattr(whatsapp_chat.whatsapp_service, "mark_message_read", mark_read)

    await whatsapp_chat._handle_meta_inbox_message(
        conn, _msg(wamid="wamid.READ.1"), "Mario", webhook_id=5
    )

    mark_read.assert_awaited_once_with("wamid.READ.1")


@pytest.mark.asyncio
async def test_new_inbound_human_handling_still_marks_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """C5 is about acknowledging receipt of the customer's message, not about
    who answers it — it must fire even when a human already owns the thread."""
    monkeypatch.setenv("WA_OUTBOX_MANNERS_ENABLED", "true")
    conn = RecordingConn(
        fetchrow_results=[
            {"thread_id": 7, "human_handling": True},  # human owns the thread
            {"id": 100},  # inbound ledger insert (new)
        ],
        fetchval_results=[whatsapp_chat.WAMID_CLAIMANT_META_INBOX],  # wins the claim
    )
    mark_read = AsyncMock(return_value=True)
    monkeypatch.setattr(whatsapp_chat.whatsapp_service, "mark_message_read", mark_read)

    await whatsapp_chat._handle_meta_inbox_message(
        conn, _msg(wamid="wamid.READ.2"), "Mario", webhook_id=5
    )

    mark_read.assert_awaited_once_with("wamid.READ.2")


@pytest.mark.asyncio
async def test_duplicate_inbound_does_not_mark_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A Meta retry of an already-ledgered wamid must NOT re-ack — the first
    delivery already did (and the dedup already skips the bot enqueue). Flag
    ARMED so this proves the dedup logic itself, not the default-off gate."""
    monkeypatch.setenv("WA_OUTBOX_MANNERS_ENABLED", "true")
    conn = RecordingConn(
        fetchrow_results=[
            {"thread_id": 7, "human_handling": False},  # thread upsert
            None,  # inbound insert → ON CONFLICT DO NOTHING → no row
        ],
        fetchval_results=[whatsapp_chat.WAMID_CLAIMANT_META_INBOX],  # wins the claim
    )
    mark_read = AsyncMock(return_value=True)
    monkeypatch.setattr(whatsapp_chat.whatsapp_service, "mark_message_read", mark_read)

    await whatsapp_chat._handle_meta_inbox_message(conn, _msg(), "Mario", webhook_id=5)

    mark_read.assert_not_awaited()


@pytest.mark.asyncio
async def test_mark_read_failure_does_not_raise(monkeypatch: pytest.MonkeyPatch) -> None:
    """A broken/raising mark_message_read must never break ingestion — the
    ledger writes above have already committed by the time this runs."""
    monkeypatch.setenv("WA_OUTBOX_MANNERS_ENABLED", "true")
    conn = RecordingConn(
        fetchrow_results=[
            {"thread_id": 7, "human_handling": False},
            {"id": 100},
            {"id": 101},
        ],
        fetchval_results=[whatsapp_chat.WAMID_CLAIMANT_META_INBOX],  # wins the claim
    )
    mark_read = AsyncMock(side_effect=RuntimeError("graph down"))
    monkeypatch.setattr(whatsapp_chat.whatsapp_service, "mark_message_read", mark_read)

    # Must not raise.
    await whatsapp_chat._handle_meta_inbox_message(conn, _msg(), "Mario", webhook_id=5)

    mark_read.assert_awaited_once()


@pytest.mark.asyncio
async def test_read_receipt_disabled_by_default_flag_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Arming contract (gate review 2026-07-25): WA_OUTBOX_MANNERS_ENABLED
    defaults to OFF in production (unset today) — the SAME dedicated
    kill-switch as C3/C4 in wa_outbox_worker.py also gates C5. With it
    unset, a genuinely new inbound message is still ledgered (ingestion is
    unaffected) but the Graph API read-receipt call must never fire."""
    monkeypatch.delenv("WA_OUTBOX_MANNERS_ENABLED", raising=False)
    conn = RecordingConn(
        fetchrow_results=[
            {"thread_id": 7, "human_handling": False},
            {"id": 100},
            {"id": 101},
        ],
        fetchval_results=[whatsapp_chat.WAMID_CLAIMANT_META_INBOX],  # wins the claim
    )
    mark_read = AsyncMock(return_value=True)
    monkeypatch.setattr(whatsapp_chat.whatsapp_service, "mark_message_read", mark_read)

    await whatsapp_chat._handle_meta_inbox_message(
        conn, _msg(wamid="wamid.READ.OFF"), "Mario", webhook_id=5
    )

    mark_read.assert_not_awaited()


@pytest.mark.asyncio
async def test_read_receipt_disabled_by_default_flag_explicit_false(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Same contract, explicit 'false' value rather than unset — the two
    must behave identically (default-safe, not just absence-safe)."""
    monkeypatch.setenv("WA_OUTBOX_MANNERS_ENABLED", "false")
    conn = RecordingConn(
        fetchrow_results=[
            {"thread_id": 7, "human_handling": False},
            {"id": 100},
            {"id": 101},
        ],
        fetchval_results=[whatsapp_chat.WAMID_CLAIMANT_META_INBOX],  # wins the claim
    )
    mark_read = AsyncMock(return_value=True)
    monkeypatch.setattr(whatsapp_chat.whatsapp_service, "mark_message_read", mark_read)

    await whatsapp_chat._handle_meta_inbox_message(
        conn, _msg(wamid="wamid.READ.OFF2"), "Mario", webhook_id=5
    )

    mark_read.assert_not_awaited()


@pytest.mark.asyncio
async def test_scope_other_phone_number_id_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    """The background task must ignore changes for non-target phone_number_ids."""
    handled: list[dict[str, Any]] = []

    async def _fake_handle(conn, msg, sender_name, webhook_id, **kwargs):  # type: ignore[no-untyped-def]
        handled.append(msg)

    monkeypatch.setattr(whatsapp_chat, "_handle_meta_inbox_message", _fake_handle)

    status_applied: list[dict[str, Any]] = []

    async def _fake_status(conn, status_obj):  # type: ignore[no-untyped-def]
        status_applied.append(status_obj)

    monkeypatch.setattr(whatsapp_chat, "_apply_status_callback", _fake_status)

    # Build a pool whose acquire() yields a dummy conn.
    conn = RecordingConn()
    pool = MagicMock()
    acquire_cm = MagicMock()
    acquire_cm.__aenter__ = AsyncMock(return_value=conn)
    acquire_cm.__aexit__ = AsyncMock(return_value=False)
    pool.acquire = MagicMock(return_value=acquire_cm)

    request = MagicMock()
    request.app.state.db_pool = pool
    monkeypatch.setattr(whatsapp_chat, "_get_db_pool", lambda r: pool)

    payload = {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "WABA",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "metadata": {"phone_number_id": OTHER_PHONE_NUMBER_ID},
                            "messages": [_msg(wamid="wamid.OTHER")],
                        },
                    }
                ],
            }
        ],
    }

    await whatsapp_chat.process_meta_inbox_payload(payload, request)

    assert handled == []  # other number → not handled by meta-inbox
    assert status_applied == []


@pytest.mark.asyncio
async def test_scope_target_phone_number_id_handled(monkeypatch: pytest.MonkeyPatch) -> None:
    handled: list[dict[str, Any]] = []

    async def _fake_handle(conn, msg, sender_name, webhook_id, **kwargs):  # type: ignore[no-untyped-def]
        handled.append(msg)

    monkeypatch.setattr(whatsapp_chat, "_handle_meta_inbox_message", _fake_handle)
    monkeypatch.setattr(
        whatsapp_chat, "_resolve_webhook_id", AsyncMock(return_value=None)
    )

    conn = RecordingConn()
    pool = MagicMock()
    acquire_cm = MagicMock()
    acquire_cm.__aenter__ = AsyncMock(return_value=conn)
    acquire_cm.__aexit__ = AsyncMock(return_value=False)
    pool.acquire = MagicMock(return_value=acquire_cm)
    monkeypatch.setattr(whatsapp_chat, "_get_db_pool", lambda r: pool)

    payload = {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "WABA",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "metadata": {"phone_number_id": META_INBOX_PHONE_NUMBER_ID},
                            "messages": [_msg(wamid="wamid.TARGET")],
                        },
                    }
                ],
            }
        ],
    }

    await whatsapp_chat.process_meta_inbox_payload(payload, MagicMock())

    assert len(handled) == 1
    assert handled[0]["id"] == "wamid.TARGET"


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["new", "duplicate", "human", "rollback"])
async def test_wakeup_only_after_bot_enqueue_commit_and_before_mark_read(monkeypatch, case):
    events = (asyncio.Event(), asyncio.Event())
    conn = RecordingConn(
        fetchrow_results=[
            {"thread_id": 7, "human_handling": case == "human"},
            None if case == "duplicate" else {"id": 100},
            {"id": 101},
        ],
        fetchval_results=[whatsapp_chat.WAMID_CLAIMANT_META_INBOX],
    )
    committed = []

    @asynccontextmanager
    async def transaction():
        yield
        committed.append(tuple(event.is_set() for event in events))
        if case == "rollback":
            raise RuntimeError("commit failed")

    seen_at_read = []

    async def read(wamid):
        seen_at_read.append(tuple(event.is_set() for event in events))

    monkeypatch.setattr(conn, "transaction", transaction)
    monkeypatch.setattr(whatsapp_chat, "_manners_enabled", lambda: True)
    monkeypatch.setattr(whatsapp_chat.whatsapp_service, "mark_message_read", read)
    request = MagicMock()
    request.app.state._wa_outbox_wakeups = events
    pool = MagicMock()
    pool.acquire.return_value.__aenter__.return_value = conn
    monkeypatch.setattr(whatsapp_chat, "_resolve_webhook_id", AsyncMock(return_value=None))
    value = {"metadata": {"phone_number_id": META_INBOX_PHONE_NUMBER_ID}, "messages": [_msg()]}
    payload = {
        "object": "whatsapp_business_account",
        "entry": [{"id": "WABA", "changes": [{"field": "messages", "value": value}]}],
    }
    ok = await whatsapp_chat.process_meta_inbox_payload(
        payload, request, db_pool=pool, mark_row=False
    )
    assert ok == (case != "rollback")
    assert committed == [(False, False)]
    assert all(event.is_set() == (case == "new") for event in events)
    assert seen_at_read == {"new": [(True, True)], "human": [(False, False)]}.get(case, [])
