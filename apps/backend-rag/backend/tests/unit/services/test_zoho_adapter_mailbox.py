"""The intake reader of mail attachments opens the system mailbox and nobody else's."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.services.intake import zoho_adapter
from backend.services.integrations.zoho_oauth_service import SYSTEM_MAILBOX


@pytest.mark.asyncio
async def test_a_colleague_connected_a_minute_ago_is_not_read() -> None:
    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=None)
    pool = MagicMock()
    pool.acquire.return_value.__aenter__ = AsyncMock(return_value=conn)
    pool.acquire.return_value.__aexit__ = AsyncMock(return_value=False)

    assert await zoho_adapter._load_token(pool) is None

    sql, *args = conn.fetchrow.await_args.args
    assert "WHERE LOWER(email_address) = $1" in sql
    assert args == [SYSTEM_MAILBOX]
