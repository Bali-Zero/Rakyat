"""The listener's stop() (Rakyat #1652 follow-up c, and what the reviewers of #1665 left).

stop() closes the connection, lets the notifications asyncpg already queued create their
handlers, stops accepting, gives the handlers in flight _DRAIN_TIMEOUT_S (cut to what its
_STOP_DEADLINE_S leaves), cancels the rest, names their practices and waits _CANCEL_GRACE_S for
them to unwind, also when stop() itself is cut short.
All data is invented.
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


async def _forever(*_args) -> None:
    await asyncio.Event().wait()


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
    cancelled: list[int] = []

    async def dispatch(data, _payload):
        try:
            await asyncio.Event().wait()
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
async def test_a_stop_cut_short_by_the_shutdown_budget_finishes_its_cleanup(listener):
    listener._dispatch = AsyncMock(side_effect=_forever)
    _deliver(listener, 7)
    await _settle()
    (handler,) = listener._handler_tasks

    with patch.object(mod, "logger") as log, pytest.raises(asyncio.TimeoutError):
        await asyncio.wait_for(listener.stop(), 0.05)
    assert handler.cancelled()  # already unwound when stop() gave up, not later
    log.error.assert_called_once()
    assert log.error.call_args.args[2] == "practice_changed: practice=7"


@pytest.mark.asyncio
async def test_a_stop_cancelled_while_closing_the_connection_still_drains(listener):
    close_cut: list[bool] = []

    async def blocking_close(*_args, **_kwargs):
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            close_cut.append(True)
            raise

    listener._dispatch = AsyncMock(side_effect=_forever)
    listener._close_conn = AsyncMock(side_effect=blocking_close)
    _deliver(listener, 7)
    await _settle()
    (handler,) = listener._handler_tasks

    with (
        patch.object(mod, "_DRAIN_TIMEOUT_S", 0.05),
        patch.object(mod, "logger") as log,
        pytest.raises(asyncio.TimeoutError),
    ):
        await asyncio.wait_for(listener.stop(), 0.05)
    listener._close_conn.assert_awaited_once_with(graceful=True)
    assert close_cut == [True]  # the cancel came inside the close, not before it
    assert handler.cancelled()
    assert log.error.call_args.args[2] == "practice_changed: practice=7"


@pytest.mark.asyncio
async def test_a_stop_cut_short_during_the_grace_has_already_named_the_practices(listener):
    async def dispatch(_data, _payload):
        try:
            await asyncio.Event().wait()
        finally:
            await asyncio.sleep(10)  # an unwinding that outlasts the grace (a pool release)

    listener._dispatch = AsyncMock(side_effect=dispatch)
    _deliver(listener, 7)
    await _settle()
    (handler,) = listener._handler_tasks

    with (
        patch.object(mod, "_DRAIN_TIMEOUT_S", 0.01),
        patch.object(mod, "logger") as log,
        pytest.raises(asyncio.TimeoutError),
    ):
        await asyncio.wait_for(listener.stop(), 0.2)  # cut during the 1 s grace
    log.error.assert_called_once()
    assert log.error.call_args.args[2] == "practice_changed: practice=7"
    handler.cancel()
    await asyncio.wait({handler}, timeout=1)


@pytest.mark.asyncio
async def test_a_slow_close_shortens_the_drain_and_the_stop_keeps_its_deadline(listener):
    async def slow_close(*_args, **_kwargs):
        await asyncio.sleep(0.5)

    async def dispatch(_data, _payload):
        try:
            await asyncio.Event().wait()
        finally:
            await asyncio.sleep(10)  # its unwinding takes the whole grace

    listener._dispatch = AsyncMock(side_effect=dispatch)
    listener._close_conn = AsyncMock(side_effect=slow_close)
    _deliver(listener, 7)
    await _settle()
    (handler,) = listener._handler_tasks

    loop = asyncio.get_running_loop()
    with (
        patch.object(mod, "_STOP_DEADLINE_S", 1.1),
        patch.object(mod, "_CANCEL_GRACE_S", 0.5),
        patch.object(mod, "logger") as log,
    ):
        started = loop.time()
        await listener.stop()
        elapsed = loop.time() - started
    # close 0.5 s, then the 3 s drain cut to 0.1 s so the 0.5 s grace still ends at the 1.1 s
    # deadline. A drain that keeps no time for the grace, or a deadline taken after the close,
    # ends stop() 0.5 s late: the bound sits halfway, 0.25 s from each.
    assert elapsed < 1.35
    assert log.error.call_args.args[2] == "practice_changed: practice=7"
    handler.cancel()
    await asyncio.wait({handler}, timeout=1)


@pytest.mark.asyncio
async def test_the_drain_keeps_the_whole_time_the_deadline_leaves_it(listener):
    finished: list[int] = []

    async def slow_close(*_args, **_kwargs):
        await asyncio.sleep(0.3)

    async def dispatch(data, _payload):
        await asyncio.sleep(0.85)
        finished.append(data["practice_id"])

    listener._dispatch = AsyncMock(side_effect=dispatch)
    listener._close_conn = AsyncMock(side_effect=slow_close)
    _deliver(listener, 7)
    await _settle()
    (handler,) = listener._handler_tasks

    with (
        patch.object(mod, "_STOP_DEADLINE_S", 1.6),
        patch.object(mod, "_CANCEL_GRACE_S", 0.5),
        patch.object(mod, "logger") as log,
    ):
        await listener.stop()
    # close 0.3 s, so the drain runs from 0.3 s to 1.1 s (the 1.6 s deadline less the 0.5 s
    # grace). The handler ends at 0.85 s: 0.25 s inside that drain, and 0.25 s after the 0.6 s
    # a drain that subtracts the grace twice would end at.
    assert finished == [7]
    assert handler.done() and not handler.cancelled()
    log.error.assert_not_called()


@pytest.mark.asyncio
async def test_a_drain_cut_short_names_only_the_changes_still_running(listener):
    release = asyncio.Event()

    async def dispatch(data, _payload):
        if data["practice_id"] == 7:
            await release.wait()
        else:
            await asyncio.Event().wait()

    listener._dispatch = AsyncMock(side_effect=dispatch)
    _deliver(listener, 7)
    _deliver(listener, 8)
    await _settle()

    with patch.object(mod, "logger") as log:
        stopping = asyncio.create_task(listener.stop())
        await _settle()  # stop() waits in the drain
        release.set()
        await _settle()  # practice 7 finishes during it
        assert [task.get_name() for task in listener._handler_tasks] == [
            "practice_changed: practice=8"
        ]
        stopping.cancel()
        with pytest.raises(asyncio.CancelledError):
            await stopping
    log.error.assert_called_once()
    assert log.error.call_args.args[1:] == (1, "practice_changed: practice=8")


@pytest.mark.asyncio
async def test_a_notification_queued_before_the_close_is_drained(listener):
    listener._dispatch = AsyncMock()
    asyncio.get_running_loop().call_soon(
        listener._on_notification, None, 1, "practice_changed", _change(7)
    )
    with patch.object(mod, "logger") as log:
        await listener.stop()
    listener._dispatch.assert_awaited_once()
    log.error.assert_not_called()


@pytest.mark.asyncio
async def test_a_notification_after_stop_is_named_and_not_handled(listener):
    listener._dispatch = AsyncMock()
    await listener.stop()
    with patch.object(mod, "logger") as log:
        _deliver(listener, 9)
    await _settle()
    assert listener._handler_tasks == set()
    listener._dispatch.assert_not_awaited()
    assert log.error.call_args.args[1] == "9"  # an int id, as text


@pytest.mark.parametrize("payload", ["not json{", "[1, 2]", json.dumps({"x": 1})])
def test_a_payload_without_a_readable_practice_is_named_with_a_question_mark(payload):
    assert mod._practice_of(payload) == "?"


def test_the_whole_stop_fits_the_default_kill_timeout():
    assert mod._STOP_DEADLINE_S < 5  # Fly's default kill_timeout
    assert mod.STOP_BUDGET_S > mod._STOP_DEADLINE_S  # the lifespan never cuts it first
    # a close that takes its whole timeout still leaves the grace and the log line in time
    assert mod._CLOSE_TIMEOUT_S + mod._CANCEL_GRACE_S <= mod._STOP_DEADLINE_S
