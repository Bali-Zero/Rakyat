"""The "New document" portal message follows practices.client_visible (owner rule Q16).

Only false hides: NULL, true, an unknown practice and no practice at all send as before. A
lookup that fails sends nothing and raises nothing, so the team's upload is never broken.
"""

from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.services.portal.portal_notification_service import PortalNotificationService

MESSAGE_ID = 77


def _service(flag=None, message_id=None):
    """A service whose connection answers by the SQL it receives, not by call order: the
    visibility lookup (``SELECT client_visible``) gets ``flag`` (an exception is raised), the
    insert gets ``message_id``, and any other statement is a test failure."""
    conn = AsyncMock()

    async def fetchval(sql, *args):
        if "SELECT client_visible FROM practices" in sql:
            if isinstance(flag, Exception):
                raise flag
            return flag
        if "INSERT INTO portal_messages" in sql:
            return message_id
        raise AssertionError(f"unexpected statement: {sql}")

    conn.fetchval.side_effect = fetchval
    pool = MagicMock()
    pool.acquire.return_value.__aenter__ = AsyncMock(return_value=conn)
    pool.acquire.return_value.__aexit__ = AsyncMock(return_value=False)
    return PortalNotificationService(pool), conn


async def _notify(service, practice_id):
    return await service.notify_document_uploaded(
        client_id=42, document_type="passport", sent_by="team@balizero.com", practice_id=practice_id
    )


def _inserted(conn) -> bool:
    return any("INSERT INTO portal_messages" in c.args[0] for c in conn.fetchval.call_args_list)


@pytest.mark.asyncio
async def test_a_hidden_practice_gets_no_document_message():
    service, conn = _service(False, MESSAGE_ID)

    assert await _notify(service, 10) is None
    assert not _inserted(conn)


@pytest.mark.asyncio
@pytest.mark.parametrize("flag", [True, None])
async def test_a_visible_or_unset_practice_gets_the_document_message(flag):
    service, conn = _service(flag, MESSAGE_ID)

    assert await _notify(service, 10) == MESSAGE_ID
    assert _inserted(conn)


@pytest.mark.asyncio
async def test_a_practice_that_does_not_exist_gets_the_document_message():
    # fetchval answers None for a missing row, exactly like a NULL flag
    service, conn = _service(None, MESSAGE_ID)

    assert await _notify(service, 123456) == MESSAGE_ID


@pytest.mark.asyncio
async def test_no_practice_means_no_lookup_and_the_message_as_before():
    service, conn = _service(None, MESSAGE_ID)

    assert await _notify(service, None) == MESSAGE_ID
    assert conn.fetchval.call_count == 1
    assert _inserted(conn)


@pytest.mark.asyncio
async def test_a_failing_lookup_sends_nothing_and_raises_nothing():
    service, conn = _service(RuntimeError("lookup failed"), MESSAGE_ID)

    assert await _notify(service, 10) is None
    assert not _inserted(conn)
