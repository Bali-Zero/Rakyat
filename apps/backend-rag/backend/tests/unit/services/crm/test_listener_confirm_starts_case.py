"""The listener and a confirmation that starts the case (owner rule a).

A live confirmation paid in full moves a case from sending_invoice to on_process in the same
statement as the payment. The listener receives ONE change carrying both: it is not historical
(its status moved), it sends the payment emails once, then reaches the on_process milestone,
whose start emails the automation skips for a paid case.
"""

import asyncio
import json
from unittest.mock import ANY, AsyncMock, patch

import pytest

from backend.services.crm.practice_status_listener import PracticeStatusListener


@pytest.fixture
def listener():
    with patch("backend.services.crm.practice_status_listener.ProcessAutomationService") as pas:
        pas.return_value = AsyncMock()
        listener = PracticeStatusListener(db_dsn="postgres://fake:5432/test", db_pool=AsyncMock())
        listener._prefetch = AsyncMock()  # the reads are not under test here, the routing is
        return listener


@pytest.mark.asyncio
async def test_one_change_with_payment_and_start_runs_both_handlers_once_in_order(listener):
    calls: list[str] = []
    listener._on_payment_received = AsyncMock(side_effect=lambda *a, **k: calls.append("payment"))
    listener._on_status_changed = AsyncMock(side_effect=lambda *a, **k: calls.append("status"))
    historical = AsyncMock(return_value=True)
    payload = json.dumps(
        {
            "practice_id": 7,
            "old_status": "sending_invoice",
            "new_status": "on_process",
            "old_payment": "unpaid",
            "new_payment": "paid",
            "ts": "1782345600.123456",
        }
    )
    with patch(
        "backend.services.crm.practice_status_listener.recorded_without_notifications", historical
    ):
        await listener._handle_notification(payload)

    historical.assert_not_awaited()  # a moved status is never a historical change
    assert calls == ["payment", "status"]
    listener._on_status_changed.assert_awaited_once()
    assert listener._on_status_changed.await_args.args[:2] == (7, "on_process")


@pytest.mark.asyncio
async def test_the_start_milestone_hands_a_paid_case_to_the_automation(listener):
    """The automation decides (trigger_on_process_start skips the start emails when paid)."""
    case = ({"payment_status": "paid"}, {"email": "client@example.test"})
    with patch(
        "backend.services.crm.practice_status_listener._fetch_practice_with_client",
        AsyncMock(return_value=case),
    ):
        await listener._on_status_changed(7, "on_process", {"assigned_to": "staff@example.test"})
    listener._process_svc.trigger_on_process_start.assert_awaited_once_with(
        practice_id=7, triggered_by="staff@example.test", prefetched=case
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("old_status", "new_status", "old_payment", "new_payment"),
    [
        ("on_process", "sending_invoice", "paid", "unpaid"),  # undo of a confirm that started it
        ("on_process", "on_process", "paid", "partial"),  # undo of the last part
        ("on_process", "on_process", "partial", "unpaid"),  # undo of a first part
    ],
)
async def test_an_undone_confirmation_sends_nothing(
    listener, old_status, new_status, old_payment, new_payment
):
    """Owner rule (b): the change an undo makes is neither a payment becoming paid nor a status
    entering a client milestone, so no handler runs."""
    listener._on_payment_received = AsyncMock()
    listener._on_status_changed = AsyncMock()
    historical = AsyncMock(return_value=False)
    payload = json.dumps(
        {
            "practice_id": 7,
            "old_status": old_status,
            "new_status": new_status,
            "old_payment": old_payment,
            "new_payment": new_payment,
            "ts": "1782345600.123456",
        }
    )
    with patch(
        "backend.services.crm.practice_status_listener.recorded_without_notifications", historical
    ):
        await listener._handle_notification(payload)
    listener._on_payment_received.assert_not_awaited()
    listener._on_status_changed.assert_not_awaited()


@pytest.mark.asyncio
async def test_an_undo_that_gives_back_paid_is_recognised_and_sends_nothing(listener):
    """partial -> paid with the status unchanged would be a payment arriving; recognised as
    recorded without notifications (an undo's log row), no handler runs."""
    listener._on_payment_received = AsyncMock()
    listener._on_status_changed = AsyncMock()
    recognised = AsyncMock(return_value=True)
    payload = json.dumps(
        {
            "practice_id": 7,
            "old_status": "on_process",
            "new_status": "on_process",
            "old_payment": "partial",
            "new_payment": "paid",
            "ts": "1782345600.123456",
        }
    )
    with patch(
        "backend.services.crm.practice_status_listener.recorded_without_notifications", recognised
    ):
        await listener._handle_notification(payload)
    assert recognised.await_args.args[1:] == (7, "1782345600.123456", "partial", "paid")
    listener._on_payment_received.assert_not_awaited()
    listener._on_status_changed.assert_not_awaited()


def _start_by_link(**over) -> str:
    return json.dumps(
        {
            "practice_id": 7,
            "old_status": "sending_invoice",
            "new_status": "on_process",
            "old_payment": "paid",
            "new_payment": "paid",
            "ts": "1782345600.123456",
            **over,
        }
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("link_requested_emails", [False, True])
async def test_already_paid_start_keeps_activity_and_no_start_email_after_undo(
    listener, link_requested_emails
):
    listener._on_payment_received = AsyncMock()
    listener._fetch_start = AsyncMock(return_value=({"payment_status": "unpaid"}, {"id": 1}))
    with (
        patch(
            "backend.services.crm.practice_status_listener.linked_with_emails",
            AsyncMock(return_value=link_requested_emails),
        ),
        patch("backend.services.crm.practice_status_listener._log_activity", AsyncMock()) as log,
    ):
        await listener._handle_notification(_start_by_link())
    if link_requested_emails:
        listener._on_payment_received.assert_awaited_once()
    else:
        listener._on_payment_received.assert_not_awaited()
    listener._process_svc.trigger_on_process_start.assert_not_awaited()
    log.assert_awaited_once_with(
        ANY,  # the pool with a limit: test_listener_silent_network_pg.py
        7,
        "system",
        "process_started",
        "Process started - no start emails (payment was already recorded)",
    )


@pytest.mark.asyncio
async def test_a_start_by_a_link_answered_yes_sends_the_payment_emails_then_the_start(listener):
    """Owner 2026-12-06: the link's start (paid -> paid) sends the emails a confirmation's would."""
    calls: list[str] = []
    listener._on_payment_received = AsyncMock(side_effect=lambda *a, **k: calls.append("payment"))
    listener._on_status_changed = AsyncMock(side_effect=lambda *a, **k: calls.append("status"))
    asked = AsyncMock(return_value=True)
    with patch("backend.services.crm.practice_status_listener.linked_with_emails", asked):
        await listener._handle_notification(_start_by_link())
    assert asked.await_args.args[1:] == (7, "1782345600.123456")
    assert calls == ["payment", "status"]


@pytest.mark.asyncio
async def test_a_start_by_a_link_that_did_not_ask_for_them_sends_no_payment_email(listener):
    listener._on_payment_received = AsyncMock()
    listener._on_status_changed = AsyncMock()
    with patch(
        "backend.services.crm.practice_status_listener.linked_with_emails",
        AsyncMock(return_value=False),
    ):
        await listener._handle_notification(_start_by_link())
    listener._on_payment_received.assert_not_awaited()
    listener._on_status_changed.assert_awaited_once()


@pytest.mark.asyncio
async def test_when_the_link_cannot_be_read_no_payment_email_is_sent(listener):
    """Emails can be sent by hand; one sent twice cannot be taken back."""
    listener._on_payment_received = AsyncMock()
    listener._on_status_changed = AsyncMock()
    with patch(
        "backend.services.crm.practice_status_listener.linked_with_emails",
        AsyncMock(side_effect=OSError("database unreachable")),
    ):
        await listener._handle_notification(_start_by_link())
    listener._on_payment_received.assert_not_awaited()
    listener._on_status_changed.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "over",
    [
        {"old_payment": "unpaid"},  # a payment arriving: the M4 path, asked nothing more
        {"old_status": "waiting_documents"},  # not a case waiting for its payment
        {"new_status": "submitted"},  # another milestone
        {"old_payment": "partial", "new_payment": "partial"},  # nothing is paid
        {"old_status": "on_process"},  # no start
    ],
)
async def test_only_the_start_of_a_paid_waiting_case_asks_about_a_link(listener, over):
    listener._on_payment_received = AsyncMock()
    listener._on_status_changed = AsyncMock()
    asked = AsyncMock(return_value=True)
    with (
        patch("backend.services.crm.practice_status_listener.linked_with_emails", asked),
        patch(
            "backend.services.crm.practice_status_listener.recorded_without_notifications",
            AsyncMock(return_value=False),
        ),
    ):
        await listener._handle_notification(_start_by_link(**over))
    asked.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_practice_waits_only_for_its_own_earlier_changes(listener):
    """One practice's notifications run one at a time, in delivery order; another practice's
    run beside them; nothing is kept once a practice's queue is empty."""
    gate = asyncio.Event()
    order: list[tuple[str, int]] = []

    async def payment(practice_id, _data):
        order.append(("start", practice_id))
        if practice_id == 7 and not gate.is_set():
            await gate.wait()
        order.append(("end", practice_id))

    listener._on_payment_received = AsyncMock(side_effect=payment)
    listener._on_status_changed = AsyncMock()

    def paid(practice_id: int) -> str:
        return json.dumps(
            {
                "practice_id": practice_id,
                "old_status": "on_process",
                "new_status": "on_process",
                "old_payment": "unpaid",
                "new_payment": "paid",
                "ts": "1782345600.123456",
            }
        )

    with patch(
        "backend.services.crm.practice_status_listener.recorded_without_notifications",
        AsyncMock(return_value=False),
    ):
        first = asyncio.create_task(listener._handle_notification(paid(7)))
        second = asyncio.create_task(listener._handle_notification(paid(7)))
        other = asyncio.create_task(listener._handle_notification(paid(8)))
        await asyncio.sleep(0.05)
        assert order == [("start", 7), ("start", 8), ("end", 8)]
        gate.set()
        await asyncio.gather(first, second, other)
    assert order[3:] == [("end", 7), ("start", 7), ("end", 7)]
    assert listener._practice_turns == {}
