"""Staff read of whose turn a practice is (the first reader of ``practice_summary``)."""

import logging
from typing import Any

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Path

from backend.app.dependencies import get_database_pool
from backend.app.deps.process_access import (
    process_assignees,
    process_session,
    require_visible_process,
)
from backend.app.utils.error_handlers import handle_database_error
from backend.services.crm.document_reuse import reuse_proposals_for_practice
from backend.services.crm.practice_summary import practice_summary
from backend.services.crm.waits_for import waits_for_practice

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/crm/practices", tags=["crm-practices"])


@router.get("/{practice_id}/summary")
async def get_practice_summary(
    practice_id: int = Path(..., gt=0),
    current_user: dict = Depends(process_session),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """Whose turn the practice is, for a practice the caller may see."""
    try:
        async with db_pool.acquire() as conn:
            owners = await process_assignees(conn, current_user)
            await require_visible_process(conn, practice_id, current_user, owners=owners)
            found = await reuse_proposals_for_practice(conn, practice_id, owners)
            ids = [proposal["slot_id"] for proposal in found["proposals"]] if found else []
            waits = await waits_for_practice(conn, practice_id, owners)
            waiting = {
                slot["slot_id"]: (slot["from_practice_id"], slot["from_service"])
                for slot in (waits["slots"] if waits else [])
            }
            # With no slot waiting, the call is the one of before D4d.
            extra = {"waiting": waiting} if waiting else {}
            summary = await practice_summary(
                conn, practice_id, "staff", proposed_slot_ids=ids, **extra
            )
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to read the practice summary: %s", type(e).__name__)
        raise handle_database_error(e)
    if summary is None:
        raise HTTPException(404, "Practice not found")
    return summary
