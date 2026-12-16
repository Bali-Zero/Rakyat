"""The sign-in log lines carry no address and no e-mail (be-crm-h16f).

Each of the six lines is fired through the real ``login`` route (or the real
``_auto_clockin_if_needed``) with a synthetic address and a synthetic e-mail,
and every record is scanned: rendered message, raw args, formatted traceback
and every ``extra`` value. The route answers do not change.
"""

from __future__ import annotations

import logging
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException, Response

from backend.app.routers import auth as auth_module
from backend.app.setup.logging_config import DevelopmentFormatter, StructuredFormatter
from backend.services.pii.violation_store import hash_subject

ADDR = "203.0.113.77"
EMAIL = "jane.synthetic@balizero.com"
USER_ID = "user-synthetic-001"

_RESERVED = set(vars(logging.LogRecord("", 0, "", 0, "", (), None)).keys()) | {
    "message",
    "asctime",
}


def _texts(record: logging.LogRecord) -> list[str]:
    out = [record.getMessage(), str(record.msg), str(record.args)]
    if record.exc_info:
        out.append(repr(record.exc_info[1]))
    if record.exc_text:
        out.append(record.exc_text)
    out.extend(str(v) for k, v in vars(record).items() if k not in _RESERVED)
    return out


def _assert_closed(caplog: pytest.LogCaptureFixture) -> None:
    for record in caplog.records:
        for text in _texts(record):
            assert ADDR not in text, record.getMessage()
            assert EMAIL not in text, record.getMessage()
            assert "@" not in text, record.getMessage()


def _record(caplog: pytest.LogCaptureFixture, message_start: str) -> logging.LogRecord:
    found = [r for r in caplog.records if r.getMessage().startswith(message_start)]
    assert found, [r.getMessage() for r in caplog.records]
    return found[0]


def _assert_printed_with_the_hash(record: logging.LogRecord) -> None:
    """Both configured formatters drop unknown ``extra`` fields: read what they really print."""
    assert f"ip_hash={hash_subject(ADDR)}" in record.getMessage()
    for formatter in (StructuredFormatter(), DevelopmentFormatter()):
        printed = formatter.format(record)
        assert hash_subject(ADDR) in printed
        assert "RuntimeError" in printed
        assert ADDR not in printed


class _Ctx:
    def __init__(self, conn: MagicMock) -> None:
        self._conn = conn

    async def __aenter__(self) -> MagicMock:
        return self._conn

    async def __aexit__(self, *_a: object) -> None:
        return None


def _pool(user: dict | None = None, execute_raises: Exception | None = None):
    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=user)
    conn.fetchval = AsyncMock(return_value=0)
    conn.execute = AsyncMock(
        side_effect=execute_raises, return_value=None if execute_raises else "UPDATE 1"
    )
    pool = MagicMock()
    pool.acquire = MagicMock(side_effect=lambda: _Ctx(conn))
    return pool, conn


def _user(**over: object) -> dict[str, object]:
    base = {
        "id": USER_ID,
        "email": EMAIL,
        "name": "Jane Synthetic",
        "password_hash": "hashed-pin",  # pragma: allowlist secret - invented value
        "role": "admin",
        "status": "active",
        "metadata": None,
        "language_preference": "en",
        "active": True,
        "avatar": None,
        "linked_client_id": None,
        "portal_access": False,
    }
    base.update(over)
    return base


def _detector(**over: AsyncMock) -> MagicMock:
    detector = MagicMock()
    detector.is_blocked = AsyncMock(return_value=False)
    detector.record_failure = AsyncMock()
    detector.clear_on_success = AsyncMock()
    for name, value in over.items():
        setattr(detector, name, value)
    return detector


async def _login(pool, detector, *, pin_ok: bool = True):
    """Drive the real route; return (status, spawned coroutines)."""
    audit = MagicMock()
    audit.pool = object()
    audit.connect = AsyncMock()
    audit.log_auth_event = AsyncMock()
    redis_manager = MagicMock()
    redis_manager.get_async_client.return_value = AsyncMock()
    req = MagicMock()
    req.client.host = ADDR
    req.headers.get.return_value = "synthetic-agent"
    spawned: list = []
    request = auth_module.LoginRequest(email=EMAIL, pin="123456")
    status = 200
    with (
        patch("backend.services.monitoring.audit_service.get_audit_service", return_value=audit),
        patch("backend.services.security.brute_force.BruteForceDetector", return_value=detector),
        patch("backend.core.redis_manager.RedisManager.get_instance", return_value=redis_manager),
        patch.object(auth_module, "verify_password", return_value=pin_ok),
        patch.object(auth_module, "record_signin"),
        patch.object(
            auth_module, "spawn", side_effect=lambda coro, name=None: spawned.append(coro)
        ),
    ):
        try:
            await auth_module.login(request, req, Response(), pool)
        except HTTPException as exc:
            status = exc.status_code
    return status, spawned


def _boom() -> AsyncMock:
    return AsyncMock(side_effect=RuntimeError(f"limiter down for {ADDR} and {EMAIL}"))


@pytest.mark.asyncio
async def test_clockin_success_line_names_the_user_id_only(caplog) -> None:
    caplog.set_level(logging.DEBUG)
    pool, _conn = _pool()
    assert await auth_module._auto_clockin_if_needed(pool, USER_ID, EMAIL, "team") is True
    record = _record(caplog, "🟢 Auto clock-in")
    assert USER_ID in record.getMessage()
    _assert_closed(caplog)


@pytest.mark.asyncio
async def test_clockin_failure_line_names_the_user_id_and_the_type_only(caplog) -> None:
    caplog.set_level(logging.DEBUG)
    pool, _conn = _pool(execute_raises=RuntimeError(f"insert failed for {EMAIL}"))
    assert await auth_module._auto_clockin_if_needed(pool, USER_ID, EMAIL, "team") is False
    record = _record(caplog, "⚠️ Auto clock-in failed")
    assert USER_ID in record.getMessage()
    assert "RuntimeError" in record.getMessage()
    assert "insert failed" not in record.getMessage()
    _assert_closed(caplog)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "user,pin_ok",
    [
        (None, True),  # user not found
        (_user(active=False), True),  # account inactive
        (_user(), False),  # invalid PIN
    ],
    ids=["user-not-found", "account-inactive", "invalid-pin"],
)
async def test_record_failure_warning_carries_the_hash_not_the_address(
    caplog, user, pin_ok
) -> None:
    caplog.set_level(logging.DEBUG)
    pool, _conn = _pool(user)
    status, _ = await _login(pool, _detector(record_failure=_boom()), pin_ok=pin_ok)
    assert status == 401
    record = _record(caplog, "auth.brute_force_record_failed")
    _assert_printed_with_the_hash(record)
    assert not hasattr(record, "client_ip")
    _assert_closed(caplog)


@pytest.mark.asyncio
async def test_clear_failure_warning_carries_the_hash_not_the_address(caplog) -> None:
    caplog.set_level(logging.DEBUG)
    pool, _conn = _pool(_user())
    status, spawned = await _login(pool, _detector(clear_on_success=_boom()))
    assert status == 200
    for coro in spawned:
        coro.close()
    record = _record(caplog, "auth.brute_force_clear_failed")
    _assert_printed_with_the_hash(record)
    assert not hasattr(record, "client_ip")
    _assert_closed(caplog)


@pytest.mark.asyncio
async def test_background_clock_in_line_names_the_user_id_only(caplog) -> None:
    caplog.set_level(logging.DEBUG)
    pool, _conn = _pool(_user())
    status, spawned = await _login(pool, _detector())
    assert status == 200
    assert len(spawned) == 1
    assert await spawned[0] is True
    assert _record(caplog, "🟢 Auto clock-in").getMessage().count(USER_ID) == 1
    _assert_closed(caplog)


@pytest.mark.asyncio
@pytest.mark.parametrize("fails", [False, True], ids=["written", "failed"])
async def test_clock_in_line_hashes_a_user_id_that_has_the_shape_of_an_address(
    caplog, fails
) -> None:
    caplog.set_level(logging.DEBUG)
    pool, conn = _pool(execute_raises=RuntimeError("insert failed") if fails else None)
    assert await auth_module._auto_clockin_if_needed(pool, EMAIL, EMAIL, "team") is not fails
    record = _record(caplog, "⚠️ Auto clock-in failed" if fails else "🟢 Auto clock-in")
    assert f"user_id={hash_subject(EMAIL)}" in record.getMessage()
    # The row itself keeps the real id: only the log line changes.
    assert conn.execute.await_args.args[1] == EMAIL
    _assert_closed(caplog)
