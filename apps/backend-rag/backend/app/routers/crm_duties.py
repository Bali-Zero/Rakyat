"""The duty reads (B3-3): what is due on the desk, and the duties of a client's companies.

Two read-only routes. The desk is a read of the whole company book, scoped to what the viewer may see (the
practice-assignment scope of process_access); a viewer with no staff grant gets a 404 and never learns the routes
exist. The writes (open, decide) are B3-4 and join this router.
"""

import logging
from typing import Annotated, Any

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query

from backend.app.dependencies import get_database_pool
from backend.app.deps.process_access import (
    MAX_PRACTICE_ID,
    process_assignees,
    process_session,
    process_view_grant,
)
from backend.app.utils.error_handlers import handle_database_error
from backend.services.crm.duty_reads import company_duties, due_desk, today_wita

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/crm/duties", tags=["crm-duties"])


@router.get("/due")
async def get_due_desk(
    consultant: Annotated[str | None, Query(min_length=3, max_length=255)] = None,
    client_id: Annotated[int | None, Query(gt=0, le=MAX_PRACTICE_ID)] = None,
    company_id: Annotated[int | None, Query(gt=0, le=MAX_PRACTICE_ID)] = None,
    session_user: dict = Depends(process_session),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """The duties that are due: the proposals to open, and the practices that need a person."""
    grant = process_view_grant(session_user)
    if grant == "none":
        raise HTTPException(status_code=404, detail="Not found")
    try:
        async with db_pool.acquire() as conn:
            async with conn.transaction(isolation="repeatable_read", readonly=True):
                owners = await process_assignees(conn, session_user)
                return await due_desk(
                    conn,
                    owners=owners,
                    grant=grant,
                    today=today_wita(),
                    consultant=consultant,
                    client_id=client_id,
                    company_id=company_id,
                )
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to read the duty desk: %s", type(e).__name__)
        raise handle_database_error(e)


@router.get("/companies")
async def get_company_duties(
    client_id: Annotated[int, Query(gt=0, le=MAX_PRACTICE_ID)],
    session_user: dict = Depends(process_session),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """The duties of the companies actively linked to a client: claims, decisions and the next period due."""
    if process_view_grant(session_user) == "none":
        raise HTTPException(status_code=404, detail="Not found")
    try:
        async with db_pool.acquire() as conn:
            async with conn.transaction(isolation="repeatable_read", readonly=True):
                owners = await process_assignees(conn, session_user)
                return await company_duties(conn, client_id, owners=owners, today=today_wita())
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to read the company duties: %s", type(e).__name__)
        raise handle_database_error(e)
