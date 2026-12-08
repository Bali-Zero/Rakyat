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
import re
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
_SMTP_RESPONSE: type | None = None  # the aiosmtplib family that carries a reply code
try:  # optional transports of the send path
    import aiosmtplib

    # Each failure kind has its own fixed label, chosen by the identity of the class itself
    # (an unmapped subclass keeps the label of the nearest mapped ancestor). The names below
    # are only looked up on the library, never compared.
    for _smtp_name in (
        "SMTPAuthenticationError",
        "SMTPConnectResponseError",
        "SMTPConnectTimeoutError",
        "SMTPConnectError",
        "SMTPReadTimeoutError",
        "SMTPTimeoutError",
        "SMTPRecipientRefused",
        "SMTPRecipientsRefused",
        "SMTPSenderRefused",
        "SMTPDataError",
        "SMTPHeloError",
        "SMTPNotSupported",
        "SMTPServerDisconnected",
        "SMTPResponseException",
        "SMTPException",
    ):
        _smtp_cls = getattr(aiosmtplib, _smtp_name, None)
        if isinstance(_smtp_cls, type):
            _ENTRIES.append((_smtp_cls, f"aiosmtplib.{_smtp_name}"))
    _smtp_response = getattr(aiosmtplib, "SMTPResponseException", None)
    if isinstance(_smtp_response, type):
        _SMTP_RESPONSE = _smtp_response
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


def _mro_of(exc: BaseException) -> tuple[type, ...]:
    # type.__dict__["__mro__"] is the interpreter's own slot, immune to a metaclass that
    # shadows __mro__.
    return type.__dict__["__mro__"].__get__(type(exc))


def _known_label(exc: BaseException) -> str:
    mro = _mro_of(exc)
    try:
        tables = _TABLE + _app_table()
    except Exception:
        tables = _TABLE
    for cls in mro:  # "is" never calls a planted __eq__
        for known, label in tables:
            if cls is known:
                return label
    return _FALLBACK


def _read(obj: object, name: str) -> object:
    """One attribute read that cannot escape: a getter may raise anything, a CancelledError
    included. Only this read is guarded; the caller's own cancellation is never swallowed."""
    try:
        return getattr(obj, name, None)
    except (KeyboardInterrupt, SystemExit):
        raise
    except BaseException:
        return None


def describe_error(exc: BaseException) -> str:
    """Fixed label for the first known class along the MRO, plus a plain-int HTTP status and,
    for an aiosmtplib reply error, a plain-int SMTP code."""
    try:
        name = _known_label(exc)
    except Exception:
        return _FALLBACK
    try:
        status = _read(_read(exc, "response"), "status_code")
        if type(status) is int and 100 <= status <= 599:
            name = f"{name} status={int.__repr__(status)}"
    except Exception:
        pass
    try:
        if _SMTP_RESPONSE is not None and any(c is _SMTP_RESPONSE for c in _mro_of(exc)):
            code = _read(exc, "code")
            if type(code) is int:
                name = f"{name} code={int.__repr__(code)}"
    except Exception:
        pass
    return name


_SAFE_PATH = re.compile(r"[A-Za-z0-9_./-]{1,200}")
_SAFE_EXT = re.compile(r"\.[A-Za-z0-9]{1,8}")


def error_location(exc: BaseException) -> str:
    """Where the exception was raised: the innermost frame as file:line, the path relative to
    the backend package (or to site-packages). No message, no locals. Never raises."""
    try:
        tb = _read(exc, "__traceback__")
        last = None
        for _ in range(10_000):
            if tb is None:
                break
            last, tb = tb, tb.tb_next
        if last is None:
            return "unknown"
        path = last.tb_frame.f_code.co_filename
        line = last.tb_lineno
        if type(path) is not str or type(line) is not int:
            return "unknown"
        path = path.replace("\\", "/")
        for marker in ("/site-packages/", "/backend/"):
            if marker in path:
                path = path.split(marker, 1)[1]
                break
        else:
            path = path.rsplit("/", 1)[-1]
        if _SAFE_PATH.fullmatch(path) is None:
            return "unknown"
        return f"{path}:{int.__repr__(line)}"
    except Exception:
        return "unknown"


def extension_for_log(filename: object) -> str:
    """The extension of a file name and nothing else of it: a client's file name can carry a
    name or a document number. Anything that is not a plain short extension is "none"."""
    try:
        if type(filename) is not str:
            return "none"
        ext = filename[filename.rfind(".") :] if "." in filename else ""
        return ext.lower() if _SAFE_EXT.fullmatch(ext) else "none"
    except Exception:
        return "none"
