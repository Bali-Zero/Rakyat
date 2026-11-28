"""Staff read of whose turn a practice is (the first reader of ``practice_summary``)."""

import logging
from typing import Any

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Path

from backend.app.dependencies import get_database_pool
from backend.app.deps.process_access import process_session, require_visible_process
from backend.app.utils.error_handlers import handle_database_error
from backend.services.crm.practice_summary import practice_summary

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
            await require_visible_process(conn, practice_id, current_user)
            summary = await practice_summary(conn, practice_id, "staff")
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to read the practice summary: %s", type(e).__name__)
        raise handle_database_error(e)
    if summary is None:
        raise HTTPException(404, "Practice not found")
    return summary
