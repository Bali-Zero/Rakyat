"""Double opt-in for the Visa Clock reminders.

A subscribe holds the reminders back; one neutral e-mail carries a signed link
and the reminders are released only when that link is used. The token is a
short-lived JWT of the same family as the visa funnel token, signed with the
app secret. It confirms an ADDRESS for an app, not one subscription: it carries
a digest of the address and the app, and expires after 7 days (the e-mail limit
window). A valid POST releases every held, still-future row of that address and
app, whatever its result hash.
"""

from __future__ import annotations

import hashlib
import os
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt

from backend.app.core.config import settings
from backend.app.utils.jwt_decode import decode_jwt
from backend.services.notifications.funnel_email.repository import (
    EmailSubscription,
    EmailSubscriptionRepository,
)

CONFIRM_TOKEN_TTL = timedelta(days=7)
_TOKEN_TYPE = "visa_clock_confirm"


def _public_host() -> str:
    return os.getenv("PUBLIC_HOST", "https://balizero.com").rstrip("/")


def _address_digest(email: str) -> str:
    return hashlib.sha256(email.strip().lower().encode("utf-8")).hexdigest()[:32]


def issue_confirmation_token(sub: EmailSubscription) -> str:
    """The token confirms the ADDRESS for the app, not one subscription."""
    now = datetime.now(timezone.utc)
    claims = {
        "type": _TOKEN_TYPE,
        "eh": _address_digest(sub.email),
        "app": sub.app,
        "iat": now,
        "exp": now + CONFIRM_TOKEN_TTL,
    }
    return jwt.encode(claims, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def confirmation_url(token: str) -> str:
    return f"{_public_host()}/api/funnel_email/confirm/{token}"


def _read_token(token: str) -> tuple[str, str] | None:
    try:
        claims: dict[str, Any] = decode_jwt(
            token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm]
        )
        if claims["type"] != _TOKEN_TYPE:
            return None
        return str(claims["eh"]), str(claims["app"])
    except (jwt.PyJWTError, KeyError, ValueError, TypeError):
        return None


async def confirm_reminders(*, pool: Any, token: str) -> int | None:
    """Rows released (0 when none is left to send), or None for a token that is not valid.

    A valid token releases every held, still-future row of its address and app,
    whatever the result hash, including rows created after the e-mail went out.

    Every other case (tampered, expired, wrong type or app, unknown or
    opted-out address) is the same None: nothing is released.
    """
    parsed = _read_token(token)
    if parsed is None:
        return None
    digest, app = parsed
    if app != "visa_clock":
        return None
    return await EmailSubscriptionRepository(pool).confirm_address(address_digest=digest, app=app)
