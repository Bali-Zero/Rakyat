"""The messages waiting for the signed-in lead, ready to be read, corrected and sent.

Sending and setting aside stay in ``crm_client_drafts`` (``approve-send`` with ``by_email``, and
``dismiss``). This router only reads: nothing here can reach a client.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Literal

import asyncpg
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.routers.crm_client_drafts import (
    _get_zoho_email_service,
    active_staff,
    bali_today,
)
from backend.app.utils.crm_utils import is_crm_admin
from backend.app.utils.error_handlers import handle_database_error
from backend.app.utils.service_accounts import is_human_team_member
from backend.services.crm.client_messages import (
    FACTS_SQL,
    is_tax_service,
    kind_now,
    lead_of,
    may_send_for,
    message_key,
    supervisor_of,
    write_message,
)

router = APIRouter(prefix="/api/crm/client-messages", tags=["crm-client-messages"])

#: A send that has not come back after this long is treated as uncertain.
_STALE_SEND = timedelta(minutes=5)


class ClientMessage(BaseModel):
    draft_id: int
    client_id: int
    practice_id: int | None
    client_name: str
    to: str | None
    cc: str
    kind: Literal["invoice", "documents", "progress", "inquiry", "expiry"] | None
    #: Handed back on Send (``message_key``); empty while a send is under way or left to settle.
    facts: str
    service: str | None
    subject: str
    body: str
    language: str
    lead: str
    lead_name: str
    mine: bool
    #: "sending": a send is under way, whoever started it and wherever; it ends as gone (it left),
    #: "ready" (it did not) or "check": it may have left, the lead looks in Sent before anything else.
    state: Literal["ready", "sending", "check"]


class ClientMessagesOut(BaseModel):
    sender: str
    mailbox: Literal["ready", "missing", "other"]
    #: False until the team's Zoho app exists: the page then says so instead of offering a dead link.
    can_connect: bool
    messages: list[ClientMessage]


@router.get("", response_model=ClientMessagesOut)
async def list_client_messages(
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> ClientMessagesOut:
    """The caller's messages first, then the team's for a supervisor or a CRM admin."""
    if not is_human_team_member(current_user.get("role")):
        raise HTTPException(status_code=403, detail="Team members only")
    email = str(current_user.get("email") or "").strip().lower()
    user_id = str(current_user.get("user_id") or current_user.get("id") or "")
    admin = is_crm_admin(current_user)
    try:
        async with db_pool.acquire() as conn:
            rows = await conn.fetch(FACTS_SQL, None)
            staff = await active_staff(conn)
        oauth = _get_zoho_email_service(db_pool).oauth_service
        mailbox = await oauth.own_mailbox_state(user_id, email)
    except HTTPException:
        raise
    except Exception as e:
        raise handle_database_error(e) from e

    today, now = bali_today(), datetime.now(timezone.utc)
    messages = []
    for row in rows:
        tax = is_tax_service(row["category"], row["owner_team"])
        lead = lead_of(
            row["case_lead"], row["client_lead"], tax_service=tax, active_staff=frozenset(staff)
        )
        if not (admin or may_send_for(email, lead, tax_service=tax)):
            continue
        kind = kind_now(row, today)
        uncertain = row["status"] == "needs_reconciliation" or (
            row["status"] == "approved_sending" and row["updated_at"] < now - _STALE_SEND
        )
        sending = row["status"] == "approved_sending" and not uncertain
        if kind is None and not (uncertain or sending):
            continue
        copied = supervisor_of(email, tax_service=tax)
        if kind and not sending:
            subject, body = write_message(kind, row["language"], row, staff.get(email, ""))
            facts = message_key(row, kind, sender=email, copied=copied)
        else:
            # What is leaving, or may have left, to find it in Sent. Without a key it cannot be sent.
            subject, body, facts = row["subject"] or "", row["body"], ""
        address = (row["client_email"] or "").strip()
        messages.append(
            ClientMessage(
                draft_id=row["id"],
                client_id=row["client_id"],
                practice_id=row["practice_id"],
                client_name=row["client_name"] or "",
                to=address or None,
                cc=copied,
                kind=kind,
                facts=facts,
                service=row["service"],
                subject=subject,
                body=body,
                language=row["language"],
                lead=lead,
                lead_name=staff.get(lead) or lead,
                mine=lead == email,
                state="check" if uncertain else "sending" if sending else "ready",
            )
        )
    messages.sort(key=lambda m: not m.mine)
    return ClientMessagesOut(
        sender=email, mailbox=mailbox, can_connect=oauth.can_connect(email), messages=messages
    )
