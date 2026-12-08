"""The listener's payload warnings carry a length or a type, never the payload; its unexpected-error
lines carry the innermost frame (file:line) and no message. Every record is rendered through the
production JSON formatter (and its whole __dict__)."""

import asyncio
import inspect
import logging
import re
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.app.setup.logging_config import StructuredFormatter
from backend.services.crm import practice_status_listener as psl
from backend.services.crm.practice_status_listener import PracticeStatusListener

NAME = "Zorbin Quillfeather"
PASSPORT = "XQ9981734"
LEAK = f"holder {NAME} document {PASSPORT}"


@pytest.fixture
def listener():
    with (
        patch.object(psl, "ProcessAutomationService", MagicMock()),
        patch.object(psl, "log_email_attempt", AsyncMock(return_value=7)),
        patch.object(psl, "record_email_result", AsyncMock()),
        patch.object(psl, "notify_email_failure_critical", MagicMock()),
    ):
        yield PracticeStatusListener(db_dsn="postgres://fake:5432/test", db_pool=AsyncMock())


def _render(records) -> str:
    fmt = StructuredFormatter()
    return "\n".join(fmt.format(r) + "\n" + repr(vars(r)) for r in records)


def _mine(caplog):
    return [r for r in caplog.records if r.name == psl.logger.name]


def _assert_clean(records) -> None:
    assert records
    out = _render(records)
    assert NAME not in out and PASSPORT not in out and "holder" not in out
    assert all(r.exc_info is None for r in records)


# ── g1: the invalid-JSON warning ──────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_an_invalid_json_payload_logs_its_length_only(listener, caplog):
    payload = "{not json " + LEAK
    with caplog.at_level(logging.WARNING, logger=psl.logger.name):
        await listener._handle_notification(payload)
    records = _mine(caplog)
    assert f"invalid JSON payload ({len(payload)} characters)" in _render(records)
    _assert_clean(records)


# ── g2: a payload whose practice_id cannot be a key ───────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "practice_id,kind",
    [({"n": LEAK}, "dict"), ([LEAK], "list")],
    ids=["dict", "list"],
)
async def test_an_unhashable_practice_id_is_rejected_before_the_task_is_named(
    listener, caplog, practice_id, kind
):
    import json

    listener._dispatch = AsyncMock()
    payload = json.dumps({"practice_id": practice_id})
    task = asyncio.get_running_loop().create_task(
        listener._handle_notification(payload), name="practice_changed"
    )
    with caplog.at_level(logging.WARNING, logger=psl.logger.name):
        await task
    assert task.exception() is None
    assert task.get_name() == "practice_changed"  # the value never reached the name
    listener._dispatch.assert_not_called()
    records = _mine(caplog)
    assert f"its practice_id is a {kind}" in _render(records)
    _assert_clean(records)


@pytest.mark.asyncio
async def test_a_plain_practice_id_still_dispatches(listener):
    listener._dispatch = AsyncMock()
    await listener._handle_notification('{"practice_id": 42}')
    listener._dispatch.assert_awaited_once()


# ── g3: the unexpected-error lines keep their code location ───────────────────────────────────


async def _boom(*_a, **_k):
    raise RuntimeError(LEAK)


_BOOM_LINE = inspect.getsourcelines(_boom)[1] + 1  # the raise


async def _run_loop(lst):
    async def stop_sleeping(_delay):
        lst._running = False

    lst._running = True
    lst._connect_and_listen = _boom
    lst._close_conn = AsyncMock()
    with patch.object(psl.asyncio, "sleep", stop_sleeping):
        await lst._run_loop()


async def _m4_handler(lst):
    lst._send_payment_emails = _boom
    await lst._on_payment_received(42, {})


async def _m5_handler(lst):
    lst._send_milestone_email = _boom
    await lst._on_status_changed(42, "approved", {})


@pytest.mark.asyncio
@pytest.mark.parametrize("site", [_run_loop, _m4_handler, _m5_handler], ids=lambda s: s.__name__)
async def test_an_unexpected_error_line_names_the_class_and_the_innermost_frame(
    listener, caplog, site
):
    with caplog.at_level(logging.WARNING, logger=psl.logger.name):
        await site(listener)
    records = _mine(caplog)
    out = _render(records)
    assert "RuntimeError at " in out
    found = re.search(r"RuntimeError at (\S+?):(\d+)", out)
    assert found, out
    assert found.group(1).endswith("test_listener_payload_and_location_logs.py")
    assert not found.group(1).startswith("/")
    assert int(found.group(2)) == _BOOM_LINE
    _assert_clean(records)


# ── F5: ids and statuses repeated from a payload ──────────────────────────────────────────────


@pytest.mark.parametrize(
    "practice_id,shown",
    [
        (42, "practice=42"),
        ("123", "practice=123"),
        (LEAK, "practice=<str>"),
        ("Budi", "practice=<str>"),
        ({"n": LEAK}, "practice=<dict>"),
        ("1234567890123", "practice=<str>"),
        (3171234567890001, "practice=int(len=16)"),
    ],
    ids=["int", "digits", "text", "short-name", "dict", "too-long", "long-int"],
)
def test_the_stopping_line_logs_an_id_only_when_it_is_one(listener, caplog, practice_id, shown):
    import json

    listener._accepting = False
    with caplog.at_level(logging.WARNING, logger=psl.logger.name):
        listener._on_notification(
            None, 1, "practice_changed", json.dumps({"practice_id": practice_id})
        )
    records = _mine(caplog)
    assert shown in _render(records)
    _assert_clean(records)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error", [ValueError(LEAK), RuntimeError(LEAK)], ids=["failed", "unexpected"]
)
async def test_the_m5_lines_log_an_unknown_practice_id_and_status_as_their_type(
    listener, caplog, error
):
    listener._send_milestone_email = AsyncMock(side_effect=error)
    with caplog.at_level(logging.WARNING, logger=psl.logger.name):
        await listener._on_status_changed(LEAK, LEAK, {})
        await listener._on_status_changed(42, "approved", {})
    records = _mine(caplog)
    out = _render(records)
    assert "practice <str> new_status=<str>" in out
    assert "practice 42 new_status=approved" in out
    _assert_clean(records)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "practice_id", [LEAK, "Budi", 3171234567890001], ids=["text", "name", "long"]
)
async def test_the_m4_unexpected_line_logs_an_id_only_when_it_is_one(listener, caplog, practice_id):
    listener._send_payment_emails = AsyncMock(side_effect=RuntimeError(LEAK))
    with caplog.at_level(logging.WARNING, logger=psl.logger.name):
        await listener._on_payment_received(practice_id, {})
    out = _render(_mine(caplog))
    assert "unexpected error for practice <str>:" in out or "practice int(len=16):" in out
    assert "Budi" not in out and "3171234567890001" not in out
    _assert_clean(_mine(caplog))
