"""The renewals list in Kita: one place for every stay that ends, with the next action."""

from datetime import date
from typing import Any

import asyncpg
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from backend.app.dependencies import get_database_pool
from backend.app.deps.crm_access import get_crm_user_filter
from backend.app.deps.process_access import process_session, process_view_grant
from backend.app.routers.crm_client_drafts import active_staff
from backend.app.utils.client_pools import ensure_client_pools_validated
from backend.app.utils.error_handlers import handle_database_error
from backend.services.crm.client_attention import today_wita
from backend.services.crm.renewals import WINDOW_DAYS, Action, draft_for, fetch_renewals

router = APIRouter(prefix="/api/crm/renewals", tags=["crm-renewals"])


class RenewalCase(BaseModel):
    id: int
    status: str
    name: str


class RenewalMessage(BaseModel):
    subject: str
    body: str


class Renewal(BaseModel):
    client_id: int
    client_name: str
    #: The relative of the client whose stay it is. None: the client's own.
    relative_id: int | None
    relative_name: str | None
    owner: str | None
    owner_name: str | None
    action: Action
    #: The day the stay ends. None: no date is true today, and ``old_date`` may say what it was.
    date: date | None
    days_left: int | None
    old_date: date | None
    permit: str | None
    #: The paper behind the date, or the one to open. None: the client card, or no paper.
    document_id: int | None
    #: The day written in the name of that paper: a person opens it and confirms.
    suggested_date: date | None
    #: On ``find_date`` only: that paper's file, so that the day is typed on the paper that was read.
    document_name: str | None
    document_url: str | None
    case: RenewalCase | None
    #: Words ready to be read and copied by a person; nothing is sent from here.
    message: RenewalMessage | None


class RenewalsOut(BaseModel):
    today: date
    window_days: int
    rows: list[Renewal]


@router.get("", response_model=RenewalsOut)
async def list_renewals(
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(process_session),
) -> RenewalsOut:
    """Team members only, each for the clients they may open."""
    if process_view_grant(current_user) == "none":
        raise HTTPException(status_code=403, detail="Team members only")
    today = today_wita()
    email = str(current_user.get("email") or "").strip().lower()
    try:
        async with db_pool.acquire() as conn:
            await ensure_client_pools_validated(conn)
            rows = await fetch_renewals(conn, get_crm_user_filter(current_user), today=today)
            staff = await active_staff(conn)
    except HTTPException:
        raise
    except Exception as e:
        raise handle_database_error(e) from e
    for row in rows:
        row["owner_name"] = staff.get(row["owner"] or "")
        row["message"] = (
            draft_for(row["client_name"], row["date"], staff.get(email, ""), row["relative_name"])
            if row["action"] == "contact" and row["date"] is not None
            else None
        )
    return RenewalsOut(today=today, window_days=WINDOW_DAYS, rows=rows)
