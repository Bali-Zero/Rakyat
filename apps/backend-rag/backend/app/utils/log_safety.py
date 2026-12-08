"""What a failed send may say in a public log.

A provider's exception text can quote the recipient, the subject or a response body back
(an SMTP bounce, a 4xx JSON error), and every string an exception class carries (__name__,
__module__, __qualname__) is writable, so none of them can be trusted either. A production
log line therefore carries only a FIXED literal chosen by class IDENTITY from a frozen table
of known classes (first match along the MRO), else "OtherError"; plus the HTTP status when it
is exactly an int in 100..599. It never carries a message or a traceback. This helper must
never raise: it runs inside except blocks whose callers keep answering.
"""

from __future__ import annotations

import asyncio
import email.errors
import smtplib
import ssl

import asyncpg
import asyncpg.exceptions as _pgx
import httpx

_FALLBACK = "OtherError"

_ENTRIES: list[tuple[type, str]] = [
    (httpx.ConnectTimeout, "httpx.ConnectTimeout"),
    (httpx.ReadTimeout, "httpx.ReadTimeout"),
    (httpx.WriteTimeout, "httpx.WriteTimeout"),
    (httpx.PoolTimeout, "httpx.PoolTimeout"),
    (httpx.TimeoutException, "httpx.TimeoutException"),
    (httpx.ConnectError, "httpx.ConnectError"),
    (httpx.ReadError, "httpx.ReadError"),
    (httpx.WriteError, "httpx.WriteError"),
    (httpx.RemoteProtocolError, "httpx.RemoteProtocolError"),
    (httpx.TransportError, "httpx.TransportError"),
    (httpx.HTTPStatusError, "httpx.HTTPStatusError"),
    (httpx.RequestError, "httpx.RequestError"),
    (httpx.HTTPError, "httpx.HTTPError"),
    (_pgx.UniqueViolationError, "asyncpg.UniqueViolationError"),
    (_pgx.IntegrityConstraintViolationError, "asyncpg.IntegrityConstraintViolationError"),
    (_pgx.QueryCanceledError, "asyncpg.QueryCanceledError"),
    (_pgx.ConnectionDoesNotExistError, "asyncpg.ConnectionDoesNotExistError"),
    (_pgx.PostgresConnectionError, "asyncpg.PostgresConnectionError"),
    (asyncpg.PostgresError, "asyncpg.PostgresError"),
    (asyncpg.InterfaceError, "asyncpg.InterfaceError"),
    (smtplib.SMTPResponseException, "smtplib.SMTPResponseException"),
    (smtplib.SMTPException, "smtplib.SMTPException"),
    (ssl.SSLError, "ssl.SSLError"),
    (email.errors.HeaderParseError, "email.errors.HeaderParseError"),
    (email.errors.HeaderWriteError, "email.errors.HeaderWriteError"),
    (email.errors.MessageError, "email.errors.MessageError"),
    (asyncio.CancelledError, "asyncio.CancelledError"),
    (TimeoutError, "TimeoutError"),  # also asyncio.TimeoutError and socket.timeout
    (ConnectionError, "ConnectionError"),
    (OSError, "OSError"),
    (ValueError, "ValueError"),
    (KeyError, "KeyError"),
    (TypeError, "TypeError"),
    (AttributeError, "AttributeError"),
    (RuntimeError, "RuntimeError"),
]
try:  # optional transports of the send path
    import aiosmtplib

    _ENTRIES.append((aiosmtplib.SMTPException, "aiosmtplib.SMTPException"))
except Exception:  # pragma: no cover
    pass
try:
    import aiohttp

    _ENTRIES.append((aiohttp.ClientError, "aiohttp.ClientError"))
except Exception:  # pragma: no cover
    pass

_TABLE: tuple[tuple[type, str], ...] = tuple(_ENTRIES)
_APP_TABLE: tuple[tuple[type, str], ...] | None = None


def _app_table() -> tuple[tuple[type, str], ...]:
    """The app's own send-path exceptions, resolved on first use (import cycle otherwise)."""
    global _APP_TABLE
    if _APP_TABLE is None:
        from backend.app.services import internal_email as ie
        from backend.services.notifications import email_audit as ea

        _APP_TABLE = (
            (ie.EmailProviderRejected, "EmailProviderRejected"),
            (ie.EmailDeliveryUncertain, "EmailDeliveryUncertain"),
            (ie.InternalEmailNotDeliveredError, "InternalEmailNotDeliveredError"),
            (ea.EmailNotDelivered, "EmailNotDelivered"),
        )
    return _APP_TABLE


def _known_label(exc: BaseException) -> str:
    # type.__dict__["__mro__"] is the interpreter's own slot, immune to a metaclass that
    # shadows __mro__; "is" never calls a planted __eq__.
    mro = type.__dict__["__mro__"].__get__(type(exc))
    try:
        tables = _TABLE + _app_table()
    except Exception:
        tables = _TABLE
    for cls in mro:
        for known, label in tables:
            if cls is known:
                return label
    return _FALLBACK


def describe_error(exc: BaseException) -> str:
    """Fixed label for the first known class along the MRO, plus a plain-int HTTP status."""
    try:
        name = _known_label(exc)
    except Exception:
        return _FALLBACK
    try:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        if type(status) is int and 100 <= status <= 599:
            return f"{name} status={int.__repr__(status)}"
    except Exception:
        pass
    return name
