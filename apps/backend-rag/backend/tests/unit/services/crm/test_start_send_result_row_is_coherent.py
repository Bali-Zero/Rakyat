"""One audited start send writes its result row in one statement, or not at all.

record_email_result used to look the attempt up (to decide retry_after) in one pool acquisition and
update in a second. A lookup that failed was swallowed and the update still wrote 'failed' with
retry_after NULL, so a retry-safe team start email was escalated instead of retried. The result
is now ONE acquisition and ONE UPDATE that computes retry_after from the row itself, so a lost wait
for it leaves the row 'sending' for the stale monitor, for both start emails. No email goes out
twice: the send has already happened (or failed) before the result is written, and a lost write
changes whether the row is written, never whether a mail is sent.
"""

from __future__ import annotations

import contextlib
from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.services.crm.automation import ProcessAutomationService
from backend.services.crm.practice_status_listener import PracticeStatusListener

_ADDR = "someone.probe@example.com"
_PRACTICE = {"id": 11, "client_id": 22, "practice_type_name": "Invented Service"}


class _ScriptedPool:
    """acquire() follows a script: 'lose' raises TimeoutError, 'win' yields the connection."""

    def __init__(self, script: list[str]) -> None:
        self._script = list(script)
        self.conn = AsyncMock()
        self.acquires = 0

    @contextlib.asynccontextmanager
    async def acquire(self, *args, **kwargs):
        self.acquires += 1
        step = self._script.pop(0) if self._script else "win"
        if step == "lose":
            raise TimeoutError("timed out waiting for a connection")
        yield self.conn


def _failing_http_client() -> MagicMock:
    client = AsyncMock()
    client.__aenter__.return_value = client
    client.__aexit__.return_value = False
    client.post = AsyncMock(side_effect=RuntimeError("provider refused"))
    return client


async def _failed_start(pool: _ScriptedPool, email_type: str) -> tuple[MagicMock, MagicMock]:
    """Run one failed start send; returns (the http client, the critical-failure notifier)."""
    client = _failing_http_client()
    notifier = MagicMock()
    service = ProcessAutomationService(pool)  # type: ignore[arg-type]
    with (
        patch("backend.services.crm.automation.httpx.AsyncClient", return_value=client),
        patch(
            "backend.services.crm.automation.log_email_attempt",
            new=AsyncMock(return_value=7),
        ),
        patch("backend.services.crm.automation.notify_email_failure_critical", new=notifier),
        pytest.raises(RuntimeError),
    ):
        if email_type == "process_start_team":
            await service._send_team_leader_notification(_ADDR, "Invented Client", _PRACTICE)
        else:
            await service._send_client_process_start_email(_ADDR, "Invented Client", _PRACTICE)
    return client, notifier


@pytest.mark.asyncio
@pytest.mark.parametrize("email_type", ["process_start_team", "process_start_client"])
async def test_a_lost_wait_for_the_result_write_writes_nothing_and_sends_nothing_twice(
    email_type: str,
) -> None:
    pool = _ScriptedPool(["lose"])
    client, notifier = await _failed_start(pool, email_type)
    assert client.post.await_count == 1
    assert notifier.call_count == 1
    assert pool.acquires == 1
    assert pool.conn.execute.await_count == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("email_type", ["process_start_team", "process_start_client"])
async def test_a_won_write_is_one_coherent_update(email_type: str) -> None:
    pool = _ScriptedPool(["win"])
    client, notifier = await _failed_start(pool, email_type)
    assert client.post.await_count == 1
    assert notifier.call_count == 1
    assert pool.acquires == 1
    assert pool.conn.execute.await_count == 1
    assert pool.conn.fetchrow.await_count == 0
    args = pool.conn.execute.await_args.args
    assert args[1] == 7
    assert args[2] == "failed"
    assert args[3] == "brevo"
    assert args[5] == "failed"
    # The set and the backoff travel as parameters, built from the module constants.
    assert "process_start_client" in args[6]
    assert args[7] == [timedelta(hours=1), timedelta(hours=4)]


def test_the_listener_hands_automation_a_non_sticky_pool():
    listener = PracticeStatusListener("postgresql://invented/db", MagicMock())
    pool = listener._process_svc.db_pool
    assert pool._sticky is False
