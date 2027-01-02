"""Owner-only access dependency, and the narrower-than-admin gate on margins.

Only zero@balizero.com and antonellosiano@balizero.com (alias of zero)
are allowed by `require_owner`. All other admins (asya, adit, etc.) receive 403.

`can_read_margins` adds the accountant and nobody else: a margin is confidential
even to the other admins (owner, 2026-12-31).
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import Depends, HTTPException

from backend.app.deps.auth import get_current_user
from backend.security.pii_log_identifier import redact_identifier_for_log

logger = logging.getLogger(__name__)

OWNER_EMAILS: frozenset[str] = frozenset(
    {
        "zero@balizero.com",
        "antonellosiano@balizero.com",
    }
)


async def require_owner(
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Gate an endpoint to owner-only access.

    Raises:
        HTTPException 403: if caller is not an owner
    """
    email = user.get("email")
    if email not in OWNER_EMAILS:
        logger.warning(
            "Owner-only access denied email=%s role=%s",
            redact_identifier_for_log(email),
            user.get("role"),
        )
        raise HTTPException(
            status_code=403,
            detail="Owner access required",
        )
    return user


MARGIN_READER_EMAILS: frozenset[str] = OWNER_EMAILS | {"asya@balizero.com"}


def can_read_margins(user: dict[str, Any] | None) -> bool:
    """The owner and the accountant. By email only: no role or admin list opens it."""
    email = str((user or {}).get("email") or "").strip().lower()
    return email in MARGIN_READER_EMAILS


async def require_margin_reader(
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Gate an endpoint that shows a margin. 403 for everyone else, other admins included."""
    if not can_read_margins(user):
        logger.warning("Margin access denied role=%s", user.get("role"))
        raise HTTPException(status_code=403, detail="This page is not available to you")
    return user
