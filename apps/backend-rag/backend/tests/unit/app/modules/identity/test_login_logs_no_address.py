"""The team login path logs closed facts only (be-crm-h16 follow-up).

Every log record emitted on the sign-in path — through the route, with the
real service and a fake connection — is scanned: the rendered message, the
raw arguments, any formatted traceback and every extra value must not carry
the submitted address, a "@", the staff name, bcrypt material ("$2b$"), the
PIN or the session id. The route answers are unchanged; only the logs close.
"""

from __future__ import annotations

import logging
import sys
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi import HTTPException

import backend.app.modules.identity.router as _identity_router  # noqa: F401  # registers the real module in sys.modules (the package __init__ shadows it)
from backend.app.modules.identity.service import IdentityService

# The package __init__ re-exports the APIRouter as ``router``, shadowing the
# submodule; patch targets need the real module object.
identity_module = sys.modules["backend.app.modules.identity.router"]
team_login = identity_module.team_login
LoginRequest = identity_module.LoginRequest

TEAM_EMAIL = "jane.synthetic@example.test"
# The worst case: some accounts have their own address as their id.
TEAM_ID = TEAM_EMAIL
TEAM_NAME = "Jane Synthetic"
TEAM_PIN = "2468"

# One real bcrypt hash for the PIN: it must never surface in a log record.
PIN_HASH = IdentityService().get_password_hash(TEAM_PIN)
assert PIN_HASH.startswith("$2b$")

# The closed lines this path is allowed to log (new facts after the fix).
CLOSED_PREFIXES = (
    "Team login refused",
    "Team login: authenticated",
    "Team login successful",
    "Team login error",
    "Bcrypt verification failed",
    "auth.brute_force_check_failed",
    "auth.brute_force_record_failed",
    "auth.brute_force_clear_failed",
)

# Attributes every LogRecord carries; anything else on the record is an
# `extra=` value injected by the caller and must be scanned too.
_RESERVED = set(vars(logging.LogRecord("", 0, "", 0, "", (), None)).keys()) | {
    "message",
    "asctime",
}


class _Conn:
    """Fake asyncpg connection; ``rows`` are handed out by fetchrow in order."""

    def __init__(self, rows=(), fetch_error: Exception | None = None):
        self.rows = list(rows)
        self.fetch_error = fetch_error
        self.sql: list[str] = []

    async def fetchrow(self, sql, *a):
        self.sql.append(sql)
        if self.fetch_error is not None:
            raise self.fetch_error
        return self.rows.pop(0) if self.rows else None

    async def execute(self, sql, *a):
        self.sql.append(sql)

    async def close(self):
        return None


def _row(**over):
    base = {
        "id": TEAM_ID,
        "name": TEAM_NAME,
        "email": TEAM_EMAIL,
        "pin_hash": PIN_HASH,
        "role": "Tax Care",
        "department": "tax",
        "language": "en",
        "personalized_response": False,
        "is_active": True,
        "last_login": None,
        "failed_attempts": 0,
        "locked_until": None,
        "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "updated_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
    }
    base.update(over)
    return base


def _detector(**over):
    detector = MagicMock()
    detector.is_blocked = AsyncMock(return_value=False)
    detector.record_failure = AsyncMock()
    detector.clear_on_success = AsyncMock()
    for name, value in over.items():
        setattr(detector, name, value)
    return detector


@contextmanager
def _route(conn=None, conn_error: Exception | None = None, detector=None):
    """Drive the real route and service against the fake connection.

    Yields an async ``call(email=..., pin=...)`` answering
    ``(status, result_or_None, detector)``.
    """
    if detector is None:
        detector = _detector()
    service = IdentityService()
    get_conn = (
        AsyncMock(side_effect=conn_error)
        if conn_error is not None
        else AsyncMock(return_value=conn)
    )
    with (
        patch.object(identity_module, "get_identity_service", return_value=service),
        patch.object(identity_module, "init_login_detector", AsyncMock(return_value=detector)),
        patch.object(service, "get_db_connection", get_conn),
    ):

        async def call(email=TEAM_EMAIL, pin=TEAM_PIN):
            # model_construct: the route reads only .email/.pin and the
            # synthetic .test address is rejected by EmailStr validation.
            request = LoginRequest.model_construct(email=email, pin=pin)
            req = MagicMock()
            req.client.host = "127.0.0.1"
            try:
                result = await team_login(request, req, MagicMock())
            except HTTPException as exc:
                return exc.status_code, None, detector
            return 200, result, detector

        yield call


def _assert_closed_logs(caplog, *, session_id: str | None = None) -> None:
    """No forbidden material anywhere; at least one closed line logged."""
    forbidden = [TEAM_EMAIL, "@", TEAM_NAME, "$2b$", TEAM_PIN]
    if session_id:
        forbidden.append(session_id)
    texts: list[str] = []
    for record in caplog.records:
        texts.append(record.getMessage())
        if record.args:
            texts.append(str(record.args))
        if record.exc_info:
            texts.append(logging.Formatter().formatException(record.exc_info))
        for value in (v for k, v in record.__dict__.items() if k not in _RESERVED):
            texts.append(str(value))
    for text in texts:
        for needle in forbidden:
            assert needle not in text, f"{needle!r} leaked into a log record: {text!r}"
    logged = [record.getMessage() for record in caplog.records]
    assert any(message.startswith(CLOSED_PREFIXES) for message in logged), (
        f"no closed log line recorded, got: {logged}"
    )


async def test_right_pin_logs_only_closed_facts(caplog):
    caplog.set_level(logging.DEBUG)
    conn = _Conn([_row()])
    with _route(conn=conn) as call:
        status, result, detector = await call()

    assert status == 200
    assert result.user["email"] == TEAM_EMAIL  # HTTP answer is unchanged
    assert result.sessionId  # the id exists but must stay out of the logs
    assert any("UPDATE team_members" in sql and "failed_attempts = 0" in sql for sql in conn.sql)
    detector.clear_on_success.assert_awaited_once()
    messages = [record.getMessage() for record in caplog.records]
    assert any(m.startswith("Team login: authenticated") for m in messages)
    assert any(m.startswith("Team login successful: member_hash=") for m in messages)
    assert not any(result.sessionId in m for m in messages)
    _assert_closed_logs(caplog, session_id=result.sessionId)


async def test_wrong_pin_is_a_closed_refusal(caplog):
    caplog.set_level(logging.DEBUG)
    conn = _Conn([_row()])
    with _route(conn=conn) as call:
        status, _, detector = await call(pin="1357")

    assert status == 401
    assert any("failed_attempts = failed_attempts + 1" in sql for sql in conn.sql)
    detector.record_failure.assert_awaited_once()
    assert any(
        record.getMessage().startswith("Team login refused: bad_pin") for record in caplog.records
    )
    _assert_closed_logs(caplog)


async def test_malformed_pin_is_a_closed_refusal(caplog):
    caplog.set_level(logging.DEBUG)
    conn = _Conn([_row()])
    with _route(conn=conn) as call:
        status, _, detector = await call(pin="24ab")

    assert status == 400
    detector.record_failure.assert_awaited_once()
    # The route answers before the service runs; the service-side format
    # door is exercised on the same record stream.
    service = IdentityService()
    assert await service.authenticate_user(TEAM_EMAIL, "24ab") is None
    assert any(
        record.getMessage() == "Team login refused: bad_pin_format" for record in caplog.records
    )
    _assert_closed_logs(caplog)


async def test_unknown_address_is_a_closed_refusal(caplog):
    caplog.set_level(logging.DEBUG)
    conn = _Conn([])
    with _route(conn=conn) as call:
        status, _, detector = await call(email="nobody.synthetic@example.test")

    assert status == 401
    detector.record_failure.assert_awaited_once()
    assert any(
        record.getMessage() == "Team login refused: user_not_found_or_inactive"
        for record in caplog.records
    )
    _assert_closed_logs(caplog)


async def test_group_staff_is_a_closed_refusal(caplog):
    caplog.set_level(logging.DEBUG)
    conn = _Conn([_row(role="group_staff", pin_hash="x")])
    with _route(conn=conn) as call:
        status, _, detector = await call()

    assert status == 401
    detector.record_failure.assert_awaited_once()
    assert not any("UPDATE team_members" in sql for sql in conn.sql)
    assert any(
        record.getMessage().startswith("Team login refused: group_staff member_hash=")
        for record in caplog.records
    )
    _assert_closed_logs(caplog)


async def test_locked_account_is_a_closed_refusal(caplog):
    caplog.set_level(logging.DEBUG)
    locked_until = datetime.now(timezone.utc) + timedelta(minutes=5)
    conn = _Conn([_row(locked_until=locked_until)])
    with _route(conn=conn) as call:
        status, _, detector = await call()

    assert status == 401
    detector.record_failure.assert_awaited_once()
    assert any(
        record.getMessage().startswith("Team login refused: locked member_hash=")
        for record in caplog.records
    )
    _assert_closed_logs(caplog)


async def test_null_pin_hash_is_a_wrong_pin_not_a_crash(caplog):
    caplog.set_level(logging.DEBUG)
    conn = _Conn([_row(pin_hash=None)])
    with _route(conn=conn) as call:
        status, _, detector = await call()

    assert status == 401
    detector.record_failure.assert_awaited_once()
    assert any("failed_attempts = failed_attempts + 1" in sql for sql in conn.sql)
    messages = [record.getMessage() for record in caplog.records]
    assert any(m.startswith("Team login refused: bad_pin") for m in messages)
    # verify_password answers False on a NULL hash; the class name is logged, never the text.
    assert any(m.startswith("Bcrypt verification failed: ") for m in messages)
    _assert_closed_logs(caplog)


async def test_connection_error_names_no_one_and_is_not_counted(caplog):
    caplog.set_level(logging.DEBUG)
    boom = RuntimeError(f"cannot connect for {TEAM_EMAIL} ({TEAM_NAME})")
    with _route(conn_error=boom) as call:
        status, _, detector = await call()

    assert status == 500
    detector.record_failure.assert_not_awaited()
    assert any(
        record.getMessage() == "Team login error: type=RuntimeError" for record in caplog.records
    )
    _assert_closed_logs(caplog)


async def test_fetch_error_names_no_one_and_is_not_counted(caplog):
    caplog.set_level(logging.DEBUG)
    boom = RuntimeError(f"fetchrow blew up for {TEAM_EMAIL} ({TEAM_NAME})")
    conn = _Conn(fetch_error=boom)
    with _route(conn=conn) as call:
        status, _, detector = await call()

    assert status == 500
    detector.record_failure.assert_not_awaited()
    _assert_closed_logs(caplog)


async def test_raising_limiter_never_prints_the_address(caplog):
    caplog.set_level(logging.DEBUG)
    detector = _detector(
        is_blocked=AsyncMock(side_effect=RuntimeError(f"is_blocked boom for {TEAM_EMAIL}")),
        clear_on_success=AsyncMock(side_effect=RuntimeError(f"clear boom for {TEAM_EMAIL}")),
    )
    conn = _Conn([_row()])
    with _route(conn=conn, detector=detector) as call:
        status, result, _ = await call()

    assert status == 200
    assert result.success is True
    detector.record_failure.assert_not_awaited()
    messages = [record.getMessage() for record in caplog.records]
    assert any(m == "auth.brute_force_check_failed" for m in messages)
    assert any(m == "auth.brute_force_clear_failed" for m in messages)
    _assert_closed_logs(caplog, session_id=result.sessionId)


async def test_raising_limiter_on_a_refusal_never_prints_the_address(caplog):
    caplog.set_level(logging.DEBUG)
    detector = _detector(
        record_failure=AsyncMock(side_effect=RuntimeError(f"record boom for {TEAM_EMAIL}")),
    )
    conn = _Conn([])
    with _route(conn=conn, detector=detector) as call:
        status, _, _ = await call()

    assert status == 401
    assert any(record.getMessage() == "auth.brute_force_record_failed" for record in caplog.records)
    _assert_closed_logs(caplog)
