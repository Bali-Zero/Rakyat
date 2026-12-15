"""Who may link a client to an EXISTING company (Q37, both doors).

The link route and the practice form's invoice company resolve to an existing
company, and an active link hands the caller edit rights on the company and
write access to its Drive folders. So writing a NEW link to a company that is
already followed requires the same right as editing it (``can_edit_company``),
unless the company is free: nobody created it and no client is ACTIVE-linked to
it. An import label (``company_extract_import``) in ``created_by`` is not somebody:
only an e-mail address counts as a creator here. An existing link row (any status)
means nothing new is written and nothing is checked.

Every refusal leaves exactly one countable log line (``company_link_refused``)
with the door, the company id and a hashed actor: no e-mail, no name, no
company name, no client id.
"""

from __future__ import annotations

import hashlib
import logging

import asyncpg

from backend.app.utils.client_pools import can_edit_company, ensure_client_pools_validated
from backend.app.utils.crm_utils import is_crm_admin
from backend.services.crm.practice_subject_company import ACTIVE_LINK_SQL
from backend.services.notifications.practice_contact import is_email_address

logger = logging.getLogger(__name__)

# The owners that admit an editor, counted the one way an ACTIVE link is defined
# (``ACTIVE_LINK_SQL``): a link that ended (status other than 'active', or any
# end date) no longer admits anyone. The link table is aliased ``l``.
COMPANY_OWNERS_SQL = (
    "SELECT c.assigned_to, c.created_by, c.tax_consultant "
    "FROM client_company_links l JOIN clients c ON c.id = l.client_id "
    f"WHERE l.company_id = $1 AND c.deleted_at IS NULL AND {ACTIVE_LINK_SQL}"
)

# Fixed refusal texts, one per door: a role to turn to, never a name or an address.
# They state the rule and not why THIS company is closed: it may have a creator and no
# client, or clients nobody follows, so "followed by other colleagues" could be false.
LINK_REFUSAL = {
    "company_link_route": (
        "Only an admin, or a colleague who already manages this company, "
        "can link a new client to it. Ask an admin to link this client."
    ),
    "practice_invoice_company": (
        "This company is not linked to this client yet, and only an admin, or a "
        "colleague who already manages the company, can link it. Ask an admin to "
        "link it to this client, or choose another company."
    ),
}


class CompanyLinkRefused(Exception):
    """A new link to an owned company was refused; ``detail`` is the fixed door text."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


def _actor_ref(user_email: str | None) -> str:
    # Same shape as backend/app/services/crm/audit_logger.py:28-31.
    digest = hashlib.sha256((user_email or "").strip().lower().encode()).hexdigest()
    return f"actor:{digest[:10]}"


async def require_company_link_right(
    conn: asyncpg.Connection,
    company_id: int,
    client_id: int,
    current_user: dict,
    *,
    door: str,
) -> None:
    """Refuse a NEW (client, company) link the caller has no right to write.

    Order: pool validation, then admins, then an existing link row (any status:
    nothing new would be written), then the free-company reading and
    ``can_edit_company``. A missing company row returns: the callers already
    answered 404 before this runs.
    """
    await ensure_client_pools_validated(conn)
    if is_crm_admin(current_user):
        return
    if await conn.fetchrow(
        "SELECT 1 FROM client_company_links WHERE client_id = $1 AND company_id = $2",
        client_id,
        company_id,
    ):
        return
    company = await conn.fetchrow("SELECT created_by FROM companies WHERE id = $1", company_id)
    if company is None:
        return
    created_by = company["created_by"]
    owners = await conn.fetch(COMPANY_OWNERS_SQL, company_id)
    if not is_email_address((created_by or "").strip()) and not owners:
        return  # free: nobody created it (an import label is not a person), no ACTIVE-linked client
    if can_edit_company(current_user, created_by, owners):
        return
    logger.info(
        "company_link_refused",
        extra={
            "context": {
                "event": "company_link_refused",
                "door": door,
                "company_id": company_id,
                "actor": _actor_ref(current_user.get("email")),
            }
        },
    )
    raise CompanyLinkRefused(LINK_REFUSAL[door])
