"""A stalled read never holds its case, and no deadline ever wraps a send (D1, D2).

Synthetic data only; fakes, no network, no database.
"""

import asyncio
import contextlib
import json
import logging
from unittest.mock import AsyncMock, MagicMock, patch

import asyncpg
import pytest

from backend.services.crm import automation
from backend.services.crm import practice_status_listener as mod


@pytest.fixture(autouse=True)
def _client_not_told_yet(monkeypatch):
    """No earlier payment email: the pools here are doubles and cannot answer the check
    (test_payment_mail_not_repeated_integration.py reads a real log)."""
    monkeypatch.setattr(mod, "client_told_today", AsyncMock(return_value=False))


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
        assert any(
            "practice=41" in m
            and "the 0.05s budget of the change ran out" in m
            and "checked by hand" in m
            for m in errors
        )
        # the same practice's next change takes its turn and is handled
        _case(listener)
        await asyncio.wait_for(listener._handle_notification(_payment(41)), 2)
    assert listener._send_logged.await_count == 2  # client and team emails of the second change


@pytest.mark.asyncio
async def test_the_check_of_an_earlier_email_that_hangs_ends_at_the_budget_too(caplog):
    listener = _listener()
    _case(listener)
    listener._send_logged = AsyncMock()

    async def never(*_a):
        await asyncio.Event().wait()

    with (
        patch.object(mod, "_READ_BUDGET_S", 0.05),
        patch.object(mod, "client_told_today", never),
        caplog.at_level(logging.ERROR),
    ):
        await asyncio.wait_for(listener._handle_notification(_payment(43)), 2)
    listener._send_logged.assert_not_awaited()
    assert "practice=43" in caplog.text and "checked by hand" in caplog.text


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


# ── what #1761's last signer left: a read that fails, the wording, the case, the pool, the checks ──


def _yielding_case(listener):
    """The practice and the client, read as a real read is: it yields to the loop."""
    svc = listener._process_svc
    calls = []

    async def practice(_id):
        calls.append("practice")
        await asyncio.sleep(0.001)
        return {"client_id": 3, "practice_type_name": "C1", "assigned_to": "t@example.invalid"}

    async def client(_id):
        await asyncio.sleep(0.001)
        return {"full_name": "CLIENT", "email": ADDR}

    svc._fetch_practice_data = practice
    svc._fetch_client_data = client
    return calls


def _paid_and(status):
    return json.dumps(
        {
            "practice_id": 61,
            "old_status": "on_process",
            "new_status": status,
            "old_payment": "unpaid",
            "new_payment": "paid",
        }
    )


async def _run_with_slow_payment_sends(listener, payload, caplog):
    done = []

    async def slow_send(*_a, **_k):
        await asyncio.sleep(
            0.08
        )  # longer than the budget: the milestone must read nothing after it
        done.append(1)

    listener._send_via_internal_api = slow_send
    with (
        patch.object(mod, "_READ_BUDGET_S", 0.05),
        patch.object(mod, "log_email_attempt", AsyncMock(return_value=7)),
        patch.object(mod, "record_email_result", AsyncMock()),
        caplog.at_level(logging.ERROR),
    ):
        await asyncio.wait_for(listener._handle_notification(payload), 5)
    return done


@pytest.mark.asyncio
async def test_a_paid_and_completed_change_reads_the_wording_before_its_slow_payment_sends(caplog):
    listener = _listener()
    _yielding_case(listener)
    wording_reads = []

    async def wording(_id):
        wording_reads.append(1)
        await asyncio.sleep(0.001)
        return mod.NEUTRAL

    listener._completion_wording = wording
    done = await _run_with_slow_payment_sends(listener, _paid_and("completed"), caplog)
    assert len(done) == 3  # payment client, payment team, completion
    assert wording_reads == [1]
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR]


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["approved", "completed"])
async def test_a_paid_change_with_a_milestone_does_not_read_the_case_again(status, caplog):
    listener = _listener()
    case_reads = _yielding_case(listener)

    async def wording(_id):
        await asyncio.sleep(0.001)
        return mod.NEUTRAL

    listener._completion_wording = wording
    done = await _run_with_slow_payment_sends(listener, _paid_and(status), caplog)
    assert len(done) == 3
    assert case_reads == ["practice"]  # one read of the case, for both handlers
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR]


@pytest.mark.asyncio
async def test_the_service_pool_recovers_after_one_wait_that_timed_out():
    pool = _SeqPool({0})
    listener = mod.PracticeStatusListener("unused", pool)
    paid = ({"payment_status": "paid"}, {"id": 1, "email": ADDR, "full_name": "C"})
    first = await asyncio.wait_for(
        listener._process_svc.trigger_on_process_start(5, "t", prefetched=paid), 2
    )
    assert first["success"] is False
    second = await asyncio.wait_for(
        listener._process_svc.trigger_on_process_start(5, "t", prefetched=paid), 2
    )
    assert pool.timeouts == [mod._AUDIT_WAIT_S, mod._AUDIT_WAIT_S]  # the second one asked again
    assert second.get("success") is not False


@pytest.mark.asyncio
async def test_a_check_that_never_returns_for_a_payment_withholds_at_the_budget(caplog):
    listener = _listener()
    _yielding_case(listener)
    hang = asyncio.Event()

    async def never(*_a):
        await hang.wait()

    listener._send_logged = AsyncMock()
    with (
        patch.object(mod, "_READ_BUDGET_S", 0.05),
        patch.object(mod, "recorded_without_notifications", never),
        caplog.at_level(logging.ERROR),
    ):
        await asyncio.wait_for(listener._handle_notification(_payment(62)), 2)
    listener._send_logged.assert_not_awaited()
    assert any(
        "practice=62" in r.getMessage() and "withheld" in r.getMessage()
        for r in caplog.records
        if r.levelno == logging.ERROR
    )


@pytest.mark.asyncio
async def test_a_link_check_that_never_returns_ends_at_the_budget_and_sends_nothing(caplog):
    listener = _listener()
    _yielding_case(listener)
    hang = asyncio.Event()

    async def never(*_a):
        await hang.wait()

    async def start(_id):
        await asyncio.sleep(0.001)
        return {"payment_status": "paid"}, {"email": ADDR}

    listener._fetch_start = start
    listener._process_svc.trigger_on_process_start = AsyncMock()
    listener._send_logged = AsyncMock()
    change = json.dumps(
        {
            "practice_id": 63,
            "old_status": "sending_invoice",
            "new_status": "on_process",
            "old_payment": "paid",
            "new_payment": "paid",
            "ts": "1.5",
        }
    )
    with (
        patch.object(mod, "_READ_BUDGET_S", 0.05),
        patch.object(mod, "linked_with_emails", never),
        caplog.at_level(logging.ERROR),
    ):
        await asyncio.wait_for(listener._handle_notification(change), 2)
    listener._send_logged.assert_not_awaited()
    listener._process_svc.trigger_on_process_start.assert_not_awaited()
    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert any("practice=63" in m and "withheld" in m for m in errors)


@pytest.mark.asyncio
async def test_a_read_that_fails_is_told_at_once_sends_nothing_and_the_next_change_goes_on(caplog):
    listener = _listener()
    svc = listener._process_svc
    svc._fetch_practice_data = AsyncMock(side_effect=asyncpg.PostgresError("boom"))
    listener._send_logged = AsyncMock()
    with (
        caplog.at_level(logging.ERROR),
    ):
        await asyncio.wait_for(listener._handle_notification(_payment(64)), 2)  # returns, no raise
        errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
        assert any(
            "practice=64" in m and "a read failed" in m and "checked by hand" in m for m in errors
        )
        listener._send_logged.assert_not_awaited()
        _case(listener)
        await asyncio.wait_for(listener._handle_notification(_payment(64)), 2)
    assert listener._send_logged.await_count == 2


@pytest.mark.asyncio
async def test_a_cancelled_read_is_never_swallowed():
    listener = _listener()

    async def cancelled():
        raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        await listener._read(65, cancelled())


@pytest.mark.asyncio
async def test_the_budget_error_is_true_for_a_single_connection_wait_that_gave_up(caplog):
    listener = _listener()
    listener._db_pool = pool = _SeqPool({0})
    with caplog.at_level(logging.ERROR), pytest.raises(mod._ReadsStalled):
        await listener._read(66, listener._fetch_start(66))  # goes through the 10 s wrapper
    assert pool.timeouts == [mod._AUDIT_WAIT_S]
    message = next(r.getMessage() for r in caplog.records if r.levelno == logging.ERROR)
    assert "its reads did not finish" in message
    assert f"one wait of {mod._AUDIT_WAIT_S}s for a pool connection" in message


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("make_failure", "expected"),
    [
        (asyncpg.InsufficientPrivilegeError, "InsufficientPrivilegeError sqlstate=42501"),
        (ValueError, "ValueError)"),
        (asyncpg.DataError, "DataError sqlstate=22000"),
    ],
)
async def test_a_failed_read_logs_its_class_and_sqlstate_and_no_text_of_the_error(
    make_failure, expected, caplog
):
    listener = _listener()
    invented_name, invented_doc = "Zorblax Quimby", "Q9876543Z"
    text = f"Key (full_name)=({invented_name}) passport {invented_doc}"
    failure = make_failure(text)
    failure.detail = f"Failing row contains ({invented_name}, {invented_doc})"
    listener._process_svc._fetch_practice_data = AsyncMock(side_effect=failure)
    listener._send_logged = AsyncMock()
    with caplog.at_level(logging.ERROR):
        await listener._handle_notification(_payment(67))
    records = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert records
    rendered = "|".join(logging.Formatter("%(message)s").format(r) for r in records)
    assert "practice=67" in rendered and expected in rendered
    assert invented_name not in rendered and invented_doc not in rendered
    assert not any(r.exc_info or r.exc_text or r.stack_info for r in records)


@pytest.mark.asyncio
@pytest.mark.parametrize("payload", [_combined(68), _paid_and("approved")])
async def test_a_failed_read_of_a_combined_change_runs_neither_sender_nor_the_start(
    payload, caplog
):
    listener = _listener()
    listener._process_svc._fetch_practice_data = AsyncMock(side_effect=asyncpg.PostgresError("x"))

    async def start(_id):
        return {"payment_status": "paid"}, {"email": ADDR}

    listener._fetch_start = start
    listener._process_svc.trigger_on_process_start = AsyncMock()
    listener._send_logged = AsyncMock()
    with caplog.at_level(logging.ERROR):
        await listener._handle_notification(payload)
    listener._send_logged.assert_not_awaited()
    listener._process_svc.trigger_on_process_start.assert_not_awaited()
    assert any("a read failed" in r.getMessage() for r in caplog.records)
