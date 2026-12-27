"""The listener's ERROR/WARNING logs name the practice and what was not done, never the text or
traceback of the exception that stopped it (Rakyat's production logs carry no client data: the
message, detail or response body of an error can repeat a row's values)."""

import logging
from unittest.mock import AsyncMock, MagicMock, patch

import asyncpg
import httpx
import pytest

from backend.services.crm import practice_status_listener as psl
from backend.services.crm.practice_status_listener import PracticeStatusListener

NAME = "Zorbin Quillfeather"
PASSPORT = "XQ9981734"
LEAK = f"holder {NAME} document {PASSPORT}"


def _value_error() -> Exception:
    return ValueError(LEAK)


def _data_error() -> Exception:
    return asyncpg.DataError(LEAK)


def _httpx_error() -> Exception:
    request = httpx.Request("POST", "https://send.invalid/mail")
    response = httpx.Response(400, text=LEAK, request=request)
    return httpx.HTTPStatusError(LEAK, request=request, response=response)


def _other_error() -> Exception:
    return RuntimeError(LEAK)


ERRORS = [_value_error, _data_error, _httpx_error, _other_error]

PRACTICE = {
    "client_id": 5,
    "practice_type_name": "Test Service",
    "assigned_to": "team@example.invalid",
}
CLIENT = {"full_name": "Test Client", "email": "client@example.invalid"}
CHANGE = (
    '{"old_status": "new", "new_status": "new", "old_payment": "unpaid", "new_payment": "paid"}'
)


@pytest.fixture
def listener():
    with (
        patch.object(psl, "ProcessAutomationService", MagicMock()),
        patch.object(psl, "log_email_attempt", AsyncMock(return_value=7)),
        patch.object(psl, "record_email_result", AsyncMock()),
        patch.object(psl, "notify_email_failure_critical", MagicMock()),
    ):
        yield PracticeStatusListener(db_dsn="postgres://fake:5432/test", db_pool=AsyncMock())


async def _run_loop(lst, exc):
    async def stop_sleeping(_delay):
        lst._running = False

    lst._running = True
    lst._connect_and_listen = AsyncMock(side_effect=exc)
    lst._close_conn = AsyncMock()
    with patch.object(psl.asyncio, "sleep", stop_sleeping):
        await lst._run_loop()


async def _close_failed(lst, exc):
    conn = MagicMock()
    conn.is_closed.return_value = False
    conn.terminate.side_effect = exc
    lst._conn = conn
    lst._graceful_close = AsyncMock(side_effect=exc)
    await lst._close_conn(graceful=True)


async def _recorded(lst, exc):
    with patch.object(psl, "recorded_without_notifications", AsyncMock(side_effect=exc)):
        await lst._recorded_without_notifications(42, CHANGE)


async def _linked(lst, exc):
    with patch.object(psl, "linked_with_emails", AsyncMock(side_effect=exc)):
        await lst._linked_with_emails(42, CHANGE)


async def _m4_handler(lst, exc):
    lst._send_payment_emails = AsyncMock(side_effect=exc)
    await lst._on_payment_received(42, {})


async def _m5_handler(lst, exc):
    lst._send_milestone_email = AsyncMock(side_effect=exc)
    await lst._on_status_changed(42, "approved", {})


async def _m4_sends(lst, exc):
    lst._db_pool = MagicMock()  # no earlier payment mail today
    connection = lst._db_pool.acquire.return_value.__aenter__.return_value
    connection.fetchval = AsyncMock(return_value=False)
    lst._case = AsyncMock(return_value=(PRACTICE, CLIENT))
    lst._send_via_internal_api = AsyncMock(side_effect=exc)
    await lst._send_payment_emails(42, triggered_by="team@example.invalid")


async def _m5_send(lst, exc):
    lst._case = AsyncMock(return_value=(PRACTICE, CLIENT))
    lst._send_via_internal_api = AsyncMock(side_effect=exc)
    await lst._send_milestone_email(42, "approved", "team@example.invalid")


async def _wording(lst, exc):
    lst._db_pool = MagicMock()
    lst._db_pool.acquire.side_effect = exc
    await lst._completion_wording(42)


SITES = [
    _run_loop,
    _close_failed,
    _recorded,
    _linked,
    _m4_handler,
    _m5_handler,
    _m4_sends,
    _m5_send,
    _wording,
]


def _render(record: logging.LogRecord) -> str:
    text = logging.Formatter().format(record)  # message, exc_text, stack_info
    return " | ".join([text, str(record.exc_text), str(record.stack_info), repr(vars(record))])


@pytest.mark.asyncio
@pytest.mark.parametrize("site", SITES, ids=lambda s: s.__name__.strip("_"))
@pytest.mark.parametrize("make_error", ERRORS, ids=lambda f: f.__name__.strip("_"))
async def test_error_logs_carry_no_exception_text(listener, caplog, site, make_error):
    exc = make_error()
    with caplog.at_level(logging.WARNING, logger=psl.logger.name):
        await site(listener, exc)

    records = [r for r in caplog.records if r.name == psl.logger.name]
    assert records, f"{site.__name__} logged nothing"
    for record in records:
        rendered = _render(record)
        assert NAME not in rendered
        assert PASSPORT not in rendered
        assert record.exc_info is None
    assert any(type(exc).__name__ in _render(r) for r in records)
