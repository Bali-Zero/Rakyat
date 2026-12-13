"""PII log hygiene for the omnichannel router's thread-update line.

Class B of the 2026-11-04 PII-log window. ``update_thread`` logged the acting staff
member's email and the whole update body (whose ``assigned_to`` is another email) at
INFO. The line now carries the redacted actor and the NAMES of the changed fields.
GUILT: no email or note reaches a log record, even when the request body carries an
extra free-text field. INNOCENCE: the line is still emitted with the thread id, the
redacted actor and the field names. (The outbound-reply lines went away with
``_send_via_channel``, which delivered nothing.)
"""

from __future__ import annotations

import logging
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from backend.app.routers import omnichannel
from backend.security.pii_log_identifier import redact_identifier_for_log

_LOGGER = "backend.app.routers.omnichannel"
_ACTOR = "actor.probe@example.com"
_ASSIGNEE = "assignee.probe@example.com"
_NOTE = "SENTINELNOTE the client said their passport expires soon"


def _messages(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == _LOGGER]


@pytest.mark.asyncio
async def test_thread_update_line_carries_field_names_not_values(
    caplog: pytest.LogCaptureFixture,
) -> None:
    thread_id = uuid4()
    body = omnichannel.ThreadUpdateRequest.model_validate({"assigned_to": _ASSIGNEE, "note": _NOTE})
    manager = MagicMock()
    manager.update_thread = AsyncMock(return_value=True)
    with (
        patch.object(omnichannel, "_get_db", return_value=MagicMock()),
        patch.object(omnichannel, "can_view_all_clients", return_value=True),
        patch.object(omnichannel, "_get_thread_manager", return_value=manager),
        patch.object(omnichannel, "_emit_thread_event", new=AsyncMock()),
        patch.object(omnichannel, "invalidate_cache", new=AsyncMock()),
        caplog.at_level(logging.DEBUG, logger=_LOGGER),
    ):
        caplog.clear()
        result = await omnichannel.update_thread(
            MagicMock(), thread_id=thread_id, body=body, user={"email": _ACTOR}
        )

    assert result == {"status": "updated", "thread_id": str(thread_id)}
    lines = _messages(caplog)
    blob = "\n".join(lines)
    for needle in (_ACTOR, _ASSIGNEE, "SENTINELNOTE", "@example.com", "note"):
        assert needle not in blob
    assert lines == [
        f"Thread {thread_id} updated by {redact_identifier_for_log(_ACTOR)}: fields=['assigned_to']"
    ]
    manager.update_thread.assert_awaited_once()
    assert manager.update_thread.await_args.kwargs["assigned_to"] == _ASSIGNEE
