"""The listener's stop() and the deadline of a practice's turn (Rakyat #1652 follow-up c).

stop() lets the changes already received finish within _DRAIN_TIMEOUT_S, cancels the rest and
names their practices; a turn that stalls past _TURN_TIMEOUT_S is stopped and the practice's
next change goes on, in delivery order. All data is invented.
"""

import asyncio
import json
from unittest.mock import AsyncMock, patch

import pytest

from backend.services.crm import practice_status_listener as mod
from backend.services.crm.practice_status_listener import PracticeStatusListener


@pytest.fixture
def listener():
    with patch("backend.services.crm.practice_status_listener.ProcessAutomationService"):
        return PracticeStatusListener(db_dsn="postgres://fake:5432/test", db_pool=AsyncMock())


def _change(practice_id: int) -> str:
    return json.dumps(
        {
            "practice_id": practice_id,
            "old_status": "on_process",
            "new_status": "on_process",
            "old_payment": "unpaid",
            "new_payment": "paid",
        }
    )


def _deliver(listener: PracticeStatusListener, practice_id: int) -> None:
    """What asyncpg does on a NOTIFY: a synchronous call on the event loop."""
    listener._on_notification(None, 1, "practice_changed", _change(practice_id))


async def _settle() -> None:
    for _ in range(5):
        await asyncio.sleep(0)


@pytest.mark.asyncio
async def test_stop_lets_a_change_already_received_finish(listener):
    release = asyncio.Event()
    finished: list[int] = []

    async def dispatch(data, _payload):
        await release.wait()
        finished.append(data["practice_id"])

    listener._dispatch = AsyncMock(side_effect=dispatch)
    _deliver(listener, 7)
    await _settle()

    stopping = asyncio.create_task(listener.stop())
    await _settle()
    assert not stopping.done()  # it waits for the change in flight
    release.set()
    with patch.object(mod, "logger") as log:
        await stopping
    assert finished == [7]
    log.error.assert_not_called()
    assert listener._handler_tasks == set()


@pytest.mark.asyncio
async def test_stop_cancels_what_still_runs_after_the_drain_and_names_the_practices(listener):
    never = asyncio.Event()
    cancelled: list[int] = []

    async def dispatch(data, _payload):
        try:
            await never.wait()
        except asyncio.CancelledError:
            cancelled.append(data["practice_id"])
            raise

    listener._dispatch = AsyncMock(side_effect=dispatch)
    _deliver(listener, 7)
    _deliver(listener, 7)  # waits behind the first in the practice's turn
    _deliver(listener, 8)
    await _settle()

    with patch.object(mod, "_DRAIN_TIMEOUT_S", 0.05), patch.object(mod, "logger") as log:
        await listener.stop()

    assert sorted(cancelled) == [7, 8]  # the waiting change never started
    assert listener._handler_tasks == set()
    assert listener._practice_turns == {}
    log.error.assert_called_once()
    args = log.error.call_args.args
    assert args[1] == 3
    assert args[2] == (
        "practice_changed: practice=7, practice_changed: practice=7, practice_changed: practice=8"
    )


@pytest.mark.asyncio
async def test_a_stop_cut_short_by_the_shutdown_budget_still_cancels_the_handlers(listener):
    async def dispatch(_data, _payload):
        await asyncio.Event().wait()

    listener._dispatch = AsyncMock(side_effect=dispatch)
    _deliver(listener, 7)
    await _settle()
    (handler,) = listener._handler_tasks

    with pytest.raises(asyncio.TimeoutError):
        await asyncio.wait_for(listener.stop(), 0.05)
    await asyncio.wait({handler}, timeout=1)
    assert handler.cancelled()


@pytest.mark.asyncio
async def test_a_stalled_turn_is_stopped_and_the_next_change_of_the_practice_goes_on(listener):
    order: list[str] = []

    async def dispatch(data, _payload):
        if not order:
            order.append("first started")
            await asyncio.Event().wait()  # a pool acquire that never returns
        order.append(f"next of {data['practice_id']}")

    listener._dispatch = AsyncMock(side_effect=dispatch)
    with patch.object(mod, "_TURN_TIMEOUT_S", 0.05), patch.object(mod, "logger") as log:
        first = asyncio.create_task(listener._handle_notification(_change(7)))
        second = asyncio.create_task(listener._handle_notification(_change(7)))
        await _settle()
        assert order == ["first started"]  # the next change waits for its turn
        done, _ = await asyncio.wait({first, second}, timeout=2)
    assert done == {first, second}

    assert order == ["first started", "next of 7"]
    log.error.assert_called_once()
    assert log.error.call_args.args[1:] == (7, 0.05)
    assert listener._practice_turns == {}


@pytest.mark.asyncio
async def test_a_turn_within_its_deadline_logs_no_error(listener):
    listener._dispatch = AsyncMock()
    with patch.object(mod, "logger") as log:
        await listener._handle_notification(_change(7))
    listener._dispatch.assert_awaited_once()
    log.error.assert_not_called()


def test_the_shutdown_budget_covers_the_close_and_the_drain():
    assert mod.STOP_BUDGET_S > mod._CLOSE_TIMEOUT_S + mod._DRAIN_TIMEOUT_S
    assert mod._TURN_TIMEOUT_S > 4 * 30  # four sends at their own 30 s timeouts fit in a turn
