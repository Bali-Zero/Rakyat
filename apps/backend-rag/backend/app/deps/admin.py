"""Admin-only gate for write routes that automation also calls with a key.

People need admin authority (``is_crm_admin``: the admin allowlist or an
admin-level role). A caller that authenticated with ``X-API-Key`` or
``X-Debug-Key`` is a server-side tool, not a member of staff, and keeps the
access it already had: the MCP tools write sheets and prune agent memory
through these routes with an API key whose role is the default ``user``.

The exemption reads ``auth_method``, which the authentication layer sets from
the credential it verified. It is never taken from a token claim or a role, so
a staff session cannot present itself as a service.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import Depends, HTTPException

from backend.app.deps.auth import get_current_user
from backend.app.utils.crm_utils import is_crm_admin
from backend.app.utils.service_accounts import normalize_role

logger = logging.getLogger(__name__)

SERVICE_KEY_AUTH_METHODS: frozenset[str] = frozenset({"api_key", "admin_key"})

__all__ = ["SERVICE_KEY_AUTH_METHODS", "require_admin_or_service_key"]


def require_admin_or_service_key(
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Refuse a signed-in person who is not an admin.

    Raises:
        HTTPException 401: if the request carries no valid credential
        HTTPException 403: if the caller is a person without admin authority
    """
    if user.get("auth_method") in SERVICE_KEY_AUTH_METHODS or is_crm_admin(user):
        return user
    logger.warning(
        "Admin-only write refused",
        extra={"role": normalize_role(user.get("role")) or "<empty>"},
    )
    raise HTTPException(status_code=403, detail="Admin access required")
