"""A stalled read never holds its case, and no deadline ever wraps a send (D1, D2).

Synthetic data only; fakes, no network, no database.
"""

import asyncio
import contextlib
import json
import logging
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.services.crm import practice_status_listener as mod

ADDR = "gate.synthetic@example.invalid"


def _listener() -> mod.PracticeStatusListener:
    with patch.object(mod, "ProcessAutomationService"):
        return mod.PracticeStatusListener("unused", MagicMock())


def _case(listener, *, client_read=None):
    svc = listener._process_svc
    svc._fetch_practice_data = AsyncMock(
        return_value={
            "client_id": 3,
            "practice_type_name": "C1",
            "assigned_to": "t@example.invalid",
        }
    )
    svc._fetch_client_data = client_read or AsyncMock(
        return_value={"full_name": "CLIENT", "email": ADDR}
    )


def _payment(practice_id):
    return json.dumps(
        {
            "practice_id": practice_id,
            "old_status": "on_process",
            "new_status": "on_process",
            "old_payment": "unpaid",
            "new_payment": "paid",
        }
    )


@pytest.mark.asyncio
async def test_a_read_that_never_returns_ends_at_the_budget_and_the_next_change_goes_on(caplog):
    listener = _listener()
    hang = asyncio.Event()

    async def never(_client_id):
        await hang.wait()

    _case(listener, client_read=never)
    listener._send_logged = AsyncMock()
    with patch.object(mod, "_READ_BUDGET_S", 0.05), caplog.at_level(logging.ERROR):
        await asyncio.wait_for(listener._handle_notification(_payment(41)), 2)
        listener._send_logged.assert_not_awaited()
        errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
        assert any("practice=41" in m and "checked by hand" in m for m in errors)
        # the same practice's next change takes its turn and is handled
        _case(listener)
        await asyncio.wait_for(listener._handle_notification(_payment(41)), 2)
    assert listener._send_logged.await_count == 2  # client and team emails of the second change


@pytest.mark.asyncio
async def test_a_send_slower_than_the_read_budget_completes_and_is_never_cancelled():
    listener = _listener()
    _case(listener)
    done = []

    async def slow_send(*_a, **_k):
        await asyncio.sleep(0.15)
        done.append(1)

    listener._send_via_internal_api = slow_send
    with (
        patch.object(mod, "_READ_BUDGET_S", 0.05),
        patch.object(mod, "log_email_attempt", AsyncMock(return_value=7)),
        patch.object(mod, "record_email_result", AsyncMock()) as result,
    ):
        await listener._handle_notification(_payment(42))
    assert len(done) == 2
    assert [c.kwargs["status"] for c in result.await_args_list] == ["sent", "sent"]


class _Pool:
    """A pool whose acquire() waits for ever (exhausted) or hands out a connection."""

    def __init__(self, exhausted: bool) -> None:
        self.exhausted = exhausted
        self.timeouts: list[float] = []

    @contextlib.asynccontextmanager
    async def acquire(self, timeout=None):
        self.timeouts.append(timeout)
        if self.exhausted:
            raise TimeoutError
        yield MagicMock(fetchval=AsyncMock(return_value=9), execute=AsyncMock())


@pytest.mark.asyncio
async def test_an_audit_insert_that_times_out_withholds_a_payment_send(caplog):
    listener = _listener()
    listener._db_pool = pool = _Pool(exhausted=True)
    listener._send_via_internal_api = AsyncMock()
    with caplog.at_level(logging.ERROR), pytest.raises(mod.PaymentEmailNotAudited):
        await listener._send_logged("payment_team", 43, 1, ADDR, "s", "b")
    listener._send_via_internal_api.assert_not_awaited()
    assert pool.timeouts == [mod._AUDIT_WAIT_S]
    assert any("practice 43" in r.getMessage() for r in caplog.records)


@pytest.mark.asyncio
async def test_a_result_update_that_times_out_leaves_the_send_done_and_says_so(caplog):
    listener = _listener()
    listener._db_pool = pool = _Pool(exhausted=False)
    listener._send_via_internal_api = AsyncMock(return_value="brevo")

    # the insert gets its connection; every later wait for one times out
    real = pool.acquire
    calls = []

    def acquire(timeout=None):
        calls.append(timeout)
        pool.exhausted = len(calls) > 1
        return real(timeout=timeout)

    pool.acquire = acquire
    with caplog.at_level(logging.ERROR):
        await listener._send_logged("payment_team", 44, 1, ADDR, "s", "b")
    listener._send_via_internal_api.assert_awaited_once()
    assert calls == [mod._AUDIT_WAIT_S, mod._AUDIT_WAIT_S]
    assert any(
        "practice=44" in r.getMessage() and "stays 'sending'" in r.getMessage()
        for r in caplog.records
    )
