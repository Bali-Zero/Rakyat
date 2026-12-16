"""Shared client pools: staff groups whose members hold each other's client ownership."""

from __future__ import annotations

import logging
import time
from collections.abc import Iterable, Mapping
from typing import Any

from backend.app.utils.service_accounts import is_human_team_member
from backend.core.env_lists import crm_client_pools

logger = logging.getLogger(__name__)

#: Pools that passed entity validation. ``None`` = not validated yet, or validation failed:
#: no pools apply (fail closed, today's behaviour). The environment is immutable for a
#: process (Fly restarts machines on a secrets change), so one successful run is final.
_VALIDATED: tuple[frozenset[str], ...] | None = None
_LAST_ATTEMPT: float | None = None
_RETRY_SECONDS = 60.0


async def validate_client_pools(conn: Any) -> None:
    """Accept the configured pools only if EVERY entry is an active human ``team_members`` row.

    One invalid entry anywhere refuses the whole config (the warning carries the variable
    name and a count, never a value). A DB error leaves the state at ``None`` (no pools).
    """
    global _VALIDATED
    pools = crm_client_pools()
    if not pools:
        _VALIDATED = ()
        return
    entries = sorted({email for pool in pools for email in pool})
    try:
        rows = await conn.fetch(
            "SELECT lower(email) AS email, role FROM team_members "
            "WHERE active AND lower(email) = ANY($1::text[])",
            entries,
        )
    except Exception as exc:
        _VALIDATED = None
        logger.warning(
            "CRM_CLIENT_POOLS_JSON validation failed (%s) - no pools", type(exc).__name__
        )
        return
    valid = {row["email"] for row in rows if is_human_team_member(row["role"])}
    invalid = [email for email in entries if email not in valid]
    if invalid:
        _VALIDATED = ()
        logger.warning(
            "CRM_CLIENT_POOLS_JSON has %d entries that are not active human staff - no pools",
            len(invalid),
        )
        return
    _VALIDATED = pools


async def validate_client_pools_on_pool(db_pool: Any) -> None:
    """Startup hook: validate with a connection from ``db_pool``; never raises."""
    try:
        async with db_pool.acquire() as conn:
            await validate_client_pools(conn)
    except Exception as exc:
        logger.warning(
            "CRM_CLIENT_POOLS_JSON validation skipped (%s) - no pools", type(exc).__name__
        )


async def ensure_client_pools_validated(conn: Any) -> None:
    """Lazy retry for a failed or missed startup validation: at most once per 60 s."""
    global _LAST_ATTEMPT
    if _VALIDATED is not None:
        return
    now = time.monotonic()
    if _LAST_ATTEMPT is not None and now - _LAST_ATTEMPT < _RETRY_SECONDS:
        return
    _LAST_ATTEMPT = now
    await validate_client_pools(conn)


def client_pool_peers(email: str | None) -> frozenset[str]:
    """Emails whose ownership ``email`` holds: itself plus every pool member sharing a pool."""
    own = (email or "").strip().lower()
    peers = {own}
    if own:
        for pool in _VALIDATED or ():
            if own in pool:
                peers |= pool
    return frozenset(peers)


def caller_pool_peers(current_user: dict[str, Any] | None) -> frozenset[str]:
    """Peers of the caller: pools expand only for a human team member; machines keep {own}."""
    user = current_user or {}
    if is_human_team_member(user.get("role")):
        return client_pool_peers(user.get("email"))
    return frozenset({(user.get("email") or "").strip().lower()})


def can_write_client(
    current_user: dict[str, Any], assigned_to: str | None, created_by: str | None
) -> bool:
    """Write rule for a client: admin, or the caller's peer set holds an owner (assigned_to / created_by)."""
    from backend.app.utils.crm_utils import is_crm_admin

    if is_crm_admin(current_user):
        return True
    owners = {(assigned_to or "").strip().lower(), (created_by or "").strip().lower()}
    owners.discard("")
    return bool(owners & caller_pool_peers(current_user))


#: Neutral replacement (Q35) for the summary/content of a ``whatsapp_message`` row when
#: the caller is outside the Q15 rule: the caller keeps the row and its metadata, not
#: the message text.
WHATSAPP_SUMMARY_PLACEHOLDER = "WhatsApp message"


def redact_interaction_details(
    interactions: Iterable[Mapping[str, Any]],
    current_user: dict[str, Any],
    assigned_to: str | None,
    created_by: str | None,
) -> list[dict[str, Any]]:
    """Null full_content, extracted_entities and action_items outside the Q15 rule.

    Everyone who can open the client keeps the interaction metadata. The three detail
    fields stay only for the client's owner (``can_write_client``) or the row's author /
    a pool peer of the author (``team_member in caller_pool_peers``). For a
    ``whatsapp_message`` row the same scope also replaces ``summary`` and ``content``
    (when present) with ``WHATSAPP_SUMMARY_PLACEHOLDER``: the stored summary IS the
    message text, so leaving it would leak the row one key away from full_content.
    """
    can_read_full_client = can_write_client(current_user, assigned_to, created_by)
    peers = caller_pool_peers(current_user)
    redacted = []
    for row in interactions:
        item = dict(row)
        if not can_read_full_client and (item["team_member"] or "").lower() not in peers:
            item["full_content"] = None
            item["extracted_entities"] = None
            item["action_items"] = None
            if item.get("interaction_type") == "whatsapp_message":
                if "summary" in item:
                    item["summary"] = WHATSAPP_SUMMARY_PLACEHOLDER
                if "content" in item:
                    item["content"] = WHATSAPP_SUMMARY_PLACEHOLDER
        redacted.append(item)
    return redacted


def neutral_last_summary(
    current_user: dict[str, Any],
    assigned_to: str | None,
    created_by: str | None,
    interaction_type: str | None,
    team_member: str | None,
    summary: str | None,
) -> str | None:
    """Q35 scope for a caller-facing ``summary`` of one interaction row.

    Same predicate as ``redact_interaction_details``: the client's owner
    (``can_write_client``) or the row's author / a pool peer of the author keeps the
    text. Anyone else gets ``WHATSAPP_SUMMARY_PLACEHOLDER`` for a ``whatsapp_message``
    row; every other type (and rows without ``interaction_type``) keeps the summary
    unchanged. Pure function, no I/O.
    """
    if interaction_type != "whatsapp_message":
        return summary
    if can_write_client(current_user, assigned_to, created_by):
        return summary
    if (team_member or "").strip().lower() in caller_pool_peers(current_user):
        return summary
    return WHATSAPP_SUMMARY_PLACEHOLDER


def caller_in_client_pool(current_user: dict[str, Any] | None) -> bool:
    """True for a human team member whose email sits in a validated pool of two or more."""
    return len(caller_pool_peers(current_user)) > 1


def can_edit_company(
    current_user: dict[str, Any],
    company_created_by: str | None,
    linked_client_owners: Any,
) -> bool:
    """Edit rule for a company: admin exactly as ``_require_crm_admin``, else the caller's peers manage it.

    CRM admins: any identity ``is_crm_admin`` accepts, unchanged from before this rule. The
    human-only rule below applies to everyone else.

    Managing = the company's ``created_by``, or any ACTIVE-linked client's
    ``assigned_to`` / ``created_by`` / ``tax_consultant`` (see
    ``ACTIVE_LINK_SQL``: a link that ended counts on no surface), is the
    caller or one of the caller's pool peers. Machine principals never edit.
    """
    from backend.app.utils.crm_utils import is_crm_admin

    if is_crm_admin(current_user):
        return True
    if not is_human_team_member((current_user or {}).get("role")):
        return False
    owners = {(company_created_by or "").strip().lower()}
    for row in linked_client_owners or ():
        for key in ("assigned_to", "created_by", "tax_consultant"):
            owners.add((row[key] or "").strip().lower())
    owners.discard("")
    return bool(owners & caller_pool_peers(current_user))


#: Auth methods issued only to interactive human JWT sessions (never machine keys).
HUMAN_SESSION_AUTH_METHODS: frozenset[str] = frozenset(
    {"jwt_header", "jwt_cookie", "jwt_stateless"}
)


def can_manage_client_tax_documents(
    current_user: dict[str, Any],
    assigned_to: str | None,
    created_by: str | None,
    tax_consultant: str | None,
) -> bool:
    """Write rule for a client's Tax Documents (Drive): human CRM admin or associated human team member.

    Associated = the caller or one of their validated client-pool peers is the client's
    ``assigned_to`` (Setup), ``tax_consultant``, or ``created_by``. Machine principals
    (``admin_key``, ``internal_key``, ``api_key``, ``public``), service roles
    (``monitoring``, ``internal``), and portal/external roles (``client``, ``partner``)
    never manage tax documents, even if their email matches an admin allowlist.
    """
    from backend.app.utils.crm_utils import is_crm_admin

    if not current_user:
        return False
    auth_method = current_user.get("auth_method")
    if (
        auth_method is not None
        and str(auth_method).strip().lower() not in HUMAN_SESSION_AUTH_METHODS
    ):
        return False
    if not is_human_team_member(current_user.get("role")):
        return False
    if is_crm_admin(current_user):
        return True
    owners = {
        (assigned_to or "").strip().lower(),
        (created_by or "").strip().lower(),
        (tax_consultant or "").strip().lower(),
    }
    owners.discard("")
    return bool(owners & caller_pool_peers(current_user))
