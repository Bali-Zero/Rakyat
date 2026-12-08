"""One audited start send writes its result row whole or not at all.

record_email_result looks the attempt up (to decide retry_after) and then updates. When the
lookup loses its wait for a pool connection and the update wins its own, the row used to be
written 'failed' with retry_after NULL: a retry-safe team start email was escalated instead of
retried. Each send now gets its own sticky pool, so the update of a send whose lookup lost is
refused too and the row stays 'sending' for the stale monitor. No email goes out twice: the
send has already happened (or failed) before the result is written, and the fix only changes
whether the row is written, never whether a mail is sent.
"""

from __future__ import annotations

import contextlib
from datetime import timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.services.crm.automation import _send_with_brevo_fallback
from backend.services.crm.practice_status_listener import PracticeStatusListener

_TEAM_ADDR = "leader.probe@example.com"


class _ScriptedPool:
    """acquire() follows a script: 'lose' raises TimeoutError, 'win' yields the connection."""

    def __init__(self, script: list[str], row: dict | None = None) -> None:
        self._script = list(script)
        self.conn = AsyncMock()
        self.conn.fetchrow = AsyncMock(return_value=row)
        self.acquires = 0

    @contextlib.asynccontextmanager
    async def acquire(self, *args, **kwargs):
        self.acquires += 1
        step = self._script.pop(0) if self._script else "win"
        if step == "lose":
            raise TimeoutError("timed out waiting for a connection")
        yield self.conn


def _http_client(fail: bool) -> MagicMock:
    client = AsyncMock()
    client.__aenter__.return_value = client
    client.__aexit__.return_value = False
    if fail:
        client.post = AsyncMock(side_effect=RuntimeError("provider refused"))
    else:
        client.post = AsyncMock(return_value=MagicMock(raise_for_status=lambda: None))
    return client


async def _failed_team_start(pool: _ScriptedPool) -> MagicMock:
    client = _http_client(fail=True)
    with (
        patch("backend.services.crm.automation.httpx.AsyncClient", return_value=client),
        patch(
            "backend.services.crm.automation.log_email_attempt",
            new=AsyncMock(return_value=7),
        ),
        patch("backend.services.crm.automation.notify_email_failure_critical", new=MagicMock()),
        pytest.raises(RuntimeError),
    ):
        await _send_with_brevo_fallback(
            pool, _TEAM_ADDR, "hi", "body", email_type="process_start_team"
        )
    return client


@pytest.mark.asyncio
async def test_lost_lookup_and_won_update_never_write_failed_without_retry_after():
    pool = _ScriptedPool(
        ["lose", "win"], row={"attempt_number": 1, "email_type": "process_start_team"}
    )
    await _failed_team_start(pool)
    # The lookup lost its wait, so the update of the same send is refused: no row is written
    # half-way ('failed' with retry_after NULL); the stale monitor owns the 'sending' row.
    assert pool.conn.execute.await_count == 0


@pytest.mark.asyncio
async def test_a_won_lookup_writes_failed_with_retry_after_for_a_retry_safe_team_email():
    pool = _ScriptedPool(
        ["win", "win"], row={"attempt_number": 1, "email_type": "process_start_team"}
    )
    await _failed_team_start(pool)
    assert pool.conn.execute.await_count == 1
    args = pool.conn.execute.await_args.args
    assert args[2] == "failed"
    retry_after = args[5]
    assert retry_after is not None and retry_after.tzinfo == timezone.utc


@pytest.mark.asyncio
async def test_each_send_has_its_own_sticky_pool_a_lost_wait_does_not_leak_to_the_next():
    pool = _ScriptedPool(
        ["lose", "win", "win", "win"],
        row={"attempt_number": 1, "email_type": "process_start_team"},
    )
    await _failed_team_start(pool)  # send 1: lookup lost, update refused
    assert pool.conn.execute.await_count == 0
    await _failed_team_start(pool)  # send 2: fresh wrapper, coherent row
    assert pool.conn.execute.await_count == 1
    assert pool.conn.execute.await_args.args[5] is not None


def test_the_listener_hands_automation_a_non_sticky_pool():
    listener = PracticeStatusListener("postgresql://invented/db", MagicMock())
    pool = listener._process_svc.db_pool
    assert pool._sticky is False
