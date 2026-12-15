"""Inbox replies that cannot be delivered must be refused, not stored as sent.

GUILT: a non-note reply (outbound) gets HTTP 409 before anything is written: no INSERT,
no thread preview update, no WebSocket event, no cache invalidation.
INNOCENCE: an internal note is stored with direction 'internal' and the unchanged body.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from fastapi import HTTPException

from backend.app.routers import omnichannel

_USER = {"email": "staff.probe@example.com", "full_name": "Staff Probe"}


def _pool() -> MagicMock:
    pool = MagicMock()
    pool.fetchrow = AsyncMock(
        return_value={"id": uuid4(), "client_id": 7, "channels": ["whatsapp"]}
    )
    pool.fetchval = AsyncMock(return_value=42)
    pool.execute = AsyncMock()
    return pool


async def _post(body: omnichannel.SendMessageRequest, pool: MagicMock):
    manager = MagicMock()
    manager.add_message_to_thread = AsyncMock()
    emit = AsyncMock()
    invalidate = AsyncMock()
    with (
        patch.object(omnichannel, "_get_db", return_value=pool),
        patch.object(omnichannel, "_get_thread_manager", return_value=manager),
        patch.object(omnichannel, "_emit_thread_event", new=emit),
        patch.object(omnichannel, "invalidate_cache", new=invalidate),
    ):
        try:
            result = await omnichannel.send_thread_message(
                MagicMock(), thread_id=uuid4(), body=body, user=_USER
            )
            error = None
        except HTTPException as exc:
            result, error = None, exc
    return result, error, manager, emit, invalidate


@pytest.mark.asyncio
@pytest.mark.parametrize("channel", ["whatsapp", None])
async def test_outbound_reply_is_refused_and_nothing_is_written(channel) -> None:
    pool = _pool()
    body = omnichannel.SendMessageRequest(content="reply probe", channel=channel)
    result, error, manager, emit, invalidate = await _post(body, pool)

    assert result is None
    assert error is not None and error.status_code == 409
    assert error.detail["code"] == "inbox_reply_not_sent"
    assert "not sent from this inbox" in error.detail["message"]
    assert "original channel" in error.detail["message"]
    pool.fetchval.assert_not_awaited()  # the INSERT ... RETURNING id
    pool.execute.assert_not_awaited()
    manager.add_message_to_thread.assert_not_awaited()
    emit.assert_not_awaited()
    invalidate.assert_not_awaited()


@pytest.mark.asyncio
async def test_internal_note_is_stored_as_before() -> None:
    pool = _pool()
    body = omnichannel.SendMessageRequest(content="note probe", is_internal_note=True)
    result, error, manager, emit, invalidate = await _post(body, pool)

    assert error is None
    assert result == {"status": "sent", "message_id": 42, "direction": "internal"}
    pool.fetchval.assert_awaited_once()
    insert_args = pool.fetchval.await_args.args
    assert "INSERT INTO conversation_messages" in insert_args[0]
    assert insert_args[3] == "internal"  # direction
    manager.add_message_to_thread.assert_awaited_once()
    assert manager.add_message_to_thread.await_args.kwargs["direction"] == "internal"
    emit.assert_awaited_once()
    invalidate.assert_awaited_once()


@pytest.mark.asyncio
async def test_unknown_thread_is_still_404_before_the_refusal() -> None:
    pool = _pool()
    pool.fetchrow = AsyncMock(return_value=None)
    body = omnichannel.SendMessageRequest(content="reply probe", channel="whatsapp")
    result, error, *_ = await _post(body, pool)

    assert result is None
    assert error is not None and error.status_code == 404


def test_send_route_still_requires_a_signed_in_user() -> None:
    route = next(
        r
        for r in omnichannel.router.routes
        if getattr(r, "path", "").endswith("/threads/{thread_id}/messages")
        and "POST" in getattr(r, "methods", set())
    )
    calls = [d.call for d in route.dependant.dependencies]
    assert omnichannel.get_current_user in calls
