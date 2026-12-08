"""A stalled read never holds its case, and no deadline ever wraps a send (D1, D2).

Synthetic data only; fakes, no network, no database.
"""

import asyncio
import contextlib
import json
import logging
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.services.crm import automation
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


class _SeqPool:
    """acquire() times out on the calls whose index is in 'lost' (0-based); records the waits."""

    def __init__(self, lost) -> None:
        self.lost = set(lost)
        self.timeouts: list[float | None] = []
        self.conns: list[MagicMock] = []

    @contextlib.asynccontextmanager
    async def acquire(self, timeout=None):
        index = len(self.timeouts)
        self.timeouts.append(timeout)
        if index in self.lost:
            raise TimeoutError
        conn = MagicMock(
            fetchval=AsyncMock(return_value=9),
            fetchrow=AsyncMock(return_value={"attempt_number": 1, "email_type": "payment_team"}),
            execute=AsyncMock(),
        )
        self.conns.append(conn)
        yield conn


def _combined(practice_id, *, ts=None):
    """One change that moves the payment to paid AND the status to on_process (M4 and M5)."""
    data = {
        "practice_id": practice_id,
        "old_status": "sending_invoice",
        "new_status": "on_process",
        "old_payment": "unpaid",
        "new_payment": "paid",
    }
    return json.dumps(data)


@pytest.mark.asyncio
async def test_a_change_for_both_handlers_reads_for_both_before_it_sends_and_runs_both(caplog):
    listener = _listener()
    _case(listener)

    async def start(_id):
        await asyncio.sleep(0.001)  # a real read yields: a spent budget cuts it
        return {"payment_status": "paid"}, {"email": ADDR}

    listener._fetch_start = start
    listener._process_svc.trigger_on_process_start = AsyncMock()
    done = []

    async def slow_send(*_a, **_k):
        await asyncio.sleep(0.08)  # longer than the budget: M5 must not read after it
        done.append(1)

    listener._send_via_internal_api = slow_send
    with (
        patch.object(mod, "_READ_BUDGET_S", 0.05),
        patch.object(mod, "log_email_attempt", AsyncMock(return_value=7)),
        patch.object(mod, "record_email_result", AsyncMock()),
        caplog.at_level(logging.ERROR),
    ):
        await listener._handle_notification(_combined(45))
    assert len(done) == 2
    listener._process_svc.trigger_on_process_start.assert_awaited_once()
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR]


@pytest.mark.asyncio
async def test_the_reads_of_a_change_share_one_budget_and_nothing_is_sent_when_it_runs_out(caplog):
    listener = _listener()

    async def slow(value):
        await asyncio.sleep(0.03)  # each read alone fits the budget, the three together do not
        return value

    async def linked(*_a):
        return await slow(True)

    async def practice(_id):
        return await slow({"client_id": 3, "assigned_to": "t@example.invalid"})

    async def start(_id):
        return await slow(({}, {}))

    listener._process_svc._fetch_practice_data = practice
    listener._process_svc._fetch_client_data = AsyncMock(return_value={"email": ADDR})
    listener._fetch_start = start
    listener._process_svc.trigger_on_process_start = AsyncMock()
    listener._send_logged = AsyncMock()
    linked_change = json.dumps(
        {
            "practice_id": 46,
            "old_status": "sending_invoice",
            "new_status": "on_process",
            "old_payment": "paid",
            "new_payment": "paid",
            "ts": "1.5",
        }
    )
    with (
        patch.object(mod, "_READ_BUDGET_S", 0.05),
        patch.object(mod, "linked_with_emails", linked),
        caplog.at_level(logging.ERROR),
    ):
        await listener._handle_notification(linked_change)
    listener._send_logged.assert_not_awaited()
    listener._process_svc.trigger_on_process_start.assert_not_awaited()
    assert any("practice=46" in r.getMessage() for r in caplog.records)


@pytest.mark.asyncio
async def test_the_automation_uses_the_case_the_listener_read_and_reads_no_other():
    svc = mod.ProcessAutomationService(MagicMock())
    case = ({"payment_status": "paid"}, {"id": 1, "email": ADDR, "full_name": "C"})
    with (
        patch.object(
            automation,
            "_fetch_practice_with_client",
            AsyncMock(side_effect=AssertionError("read again")),
        ),
        patch.object(automation, "_log_activity", AsyncMock()),
    ):
        answer = await svc.trigger_on_process_start(5, "t", prefetched=case)
    assert answer["skipped"] == "payment_emails_cover_start"


@pytest.mark.asyncio
async def test_a_failed_send_whose_first_update_wait_times_out_writes_nothing_and_says_so(caplog):
    listener = _listener()
    # waits: 0 the audit insert, 1 the retry lookup (lost), 2 the update (must never be asked for)
    listener._db_pool = pool = _SeqPool({1})
    listener._send_via_internal_api = AsyncMock(side_effect=RuntimeError("provider down"))
    with (
        patch.object(mod, "notify_email_failure_critical"),
        caplog.at_level(logging.ERROR),
        pytest.raises(RuntimeError),
    ):
        await listener._send_logged("payment_team", 55, 1, ADDR, "s", "b")
    assert pool.timeouts == [mod._AUDIT_WAIT_S, mod._AUDIT_WAIT_S]
    assert not any(c.execute.await_count for c in pool.conns)  # retry_after never half-written
    assert any(
        "practice=55" in r.getMessage()
        and "was NOT delivered" in r.getMessage()
        and "stays 'sending'" in r.getMessage()
        for r in caplog.records
    )


@pytest.mark.asyncio
async def test_a_sent_result_update_timeout_says_the_email_went_out(caplog):
    listener = _listener()
    listener._db_pool = _SeqPool({1})
    listener._send_via_internal_api = AsyncMock(return_value="brevo")
    with caplog.at_level(logging.ERROR):
        await listener._send_logged("payment_team", 56, 1, ADDR, "s", "b")
    assert any(
        "practice=56" in r.getMessage() and "went out" in r.getMessage() for r in caplog.records
    )


@pytest.mark.asyncio
async def test_the_completion_wording_does_not_swallow_the_budget():
    listener = _listener()
    listener._db_pool = _SeqPool({0})
    with pytest.raises(TimeoutError):
        await listener._completion_wording(57)


@pytest.mark.asyncio
async def test_an_expired_deadline_does_not_leak_into_the_next_change_of_the_task():
    listener = _listener()
    listener._recorded_without_notifications = AsyncMock(return_value=True)
    with patch.object(mod, "_READ_BUDGET_S", -1):
        await listener._dispatch(json.loads(_payment(58)), _payment(58))
    assert mod._READS.get() is None


@pytest.mark.asyncio
async def test_what_the_automation_does_for_a_start_waits_for_a_connection_at_most_ten_seconds():
    pool = _SeqPool({0})
    listener = mod.PracticeStatusListener("unused", pool)
    paid = ({"payment_status": "paid"}, {"id": 1, "email": ADDR, "full_name": "C"})
    answer = await asyncio.wait_for(
        listener._process_svc.trigger_on_process_start(5, "t", prefetched=paid), 2
    )
    assert answer["success"] is False  # the activity log could not be written: said, not waited for
    assert pool.timeouts == [mod._AUDIT_WAIT_S]
