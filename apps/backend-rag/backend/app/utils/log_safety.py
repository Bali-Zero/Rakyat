"""What a failed send may say in a public log.

A provider's exception text can quote the recipient, the subject or a response body back
(an SMTP bounce, a 4xx JSON error), and even a class name or a status object can be made to
carry text. So a production log line carries a class name only from a known library or this
app's own send-path exceptions, a plain integer HTTP status, and never a message or traceback.
This helper must never raise: it runs inside except blocks whose callers keep answering.
"""

from __future__ import annotations

_SAFE_ROOTS = frozenset(
    {
        "builtins",
        "asyncio",
        "httpx",
        "httpcore",
        "asyncpg",
        "smtplib",
        "ssl",
        "socket",
        "requests",
        "sendgrid",
        "python_http_client",
        "aiosmtplib",
        "aiohttp",
    }
)
_SAFE_APP_MODULES = frozenset(
    {
        "backend.app.services.internal_email",
        "backend.services.notifications.email_audit",
    }
)
_FALLBACK = "OtherError"


def _safe_class_name(exc: BaseException) -> str:
    cls = type(exc)
    module = cls.__module__
    name = cls.__name__
    if type(module) is not str or type(name) is not str:
        return _FALLBACK
    if module in _SAFE_APP_MODULES or module.split(".", 1)[0] in _SAFE_ROOTS:
        return name
    return _FALLBACK


def describe_error(exc: BaseException) -> str:
    """Allowlisted class name plus the HTTP status when it is a plain int in 100..599."""
    try:
        name = _safe_class_name(exc)
    except Exception:
        return _FALLBACK
    try:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        if type(status) is int and 100 <= status <= 599:
            return f"{name} status={int.__repr__(status)}"
    except Exception:
        pass
    return name
