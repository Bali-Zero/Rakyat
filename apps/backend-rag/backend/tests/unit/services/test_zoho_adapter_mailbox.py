"""The intake reader of mail attachments opens the system mailbox and nobody else's."""

from __future__ import annotations

import os
import subprocess
import sys
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.services.intake import zoho_adapter
from backend.services.integrations.zoho_oauth_service import SYSTEM_MAILBOX


def test_the_reader_and_the_service_name_the_same_system_mailbox() -> None:
    assert zoho_adapter._SYSTEM_MAILBOX == SYSTEM_MAILBOX


def test_the_reader_starts_without_the_secrets_of_the_web_application() -> None:
    code = "import sys, backend.services.intake.zoho_adapter; print('backend.app.core.config' in sys.modules)"
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "PYTHONPATH", "HOME")}
    done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)
    assert (done.returncode, done.stdout.strip()) == (0, "False"), done.stderr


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
