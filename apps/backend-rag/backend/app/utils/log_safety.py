"""What a failed send may say in a public log.

A provider's exception text can quote the recipient, the subject or a response body back
(an SMTP bounce, a 4xx JSON error), so a production log line carries the exception's class
and, when it has one, the HTTP status code, and never its message or traceback.
"""

from __future__ import annotations


def describe_error(exc: BaseException) -> str:
    """Class name plus the HTTP status code when the exception carries a response."""
    status = getattr(getattr(exc, "response", None), "status_code", None)
    name = type(exc).__name__
    return f"{name} status={status}" if isinstance(status, int) else name
