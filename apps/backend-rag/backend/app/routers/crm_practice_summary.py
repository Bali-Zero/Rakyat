"""Staff read of whose turn a practice is (the first reader of ``practice_summary``), and the
practice at the authority: its filing, follow-ups and answer (V4, ``practice_filings``)."""

import logging
from datetime import date
from typing import Annotated, Any, Literal

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel, ConfigDict, StringConstraints

from backend.app.dependencies import get_database_pool
from backend.app.deps.process_access import (
    process_assignees,
    process_session,
    require_visible_process,
)
from backend.app.utils.error_handlers import handle_database_error
from backend.services.crm import practice_filings as filings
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


PracticeId = Annotated[int, Path(gt=0, le=2**31 - 1)]
Staff = Annotated[dict, Depends(process_session)]
Pool = Annotated[asyncpg.Pool, Depends(get_database_pool)]


class Filing(BaseModel):
    model_config = ConfigDict(extra="forbid")
    filed_on: date
    authority_reference: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
        | None
    ) = None


class FilingFollowup(BaseModel):
    model_config = ConfigDict(extra="forbid")
    noted_on: date
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class FilingAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answered_on: date
    answer: Literal["issued", "refused", "more_documents"]


@router.get("/{practice_id}/filing")
async def get_filing(practice_id: PracticeId, user: Staff, pool: Pool) -> dict[str, Any]:
    """The filing of a practice the caller may see: the one waiting for an answer, else the last."""
    async with pool.acquire() as conn:
        await require_visible_process(conn, practice_id, user)
        return {"filing": await filings.filing_of(conn, practice_id)}


@router.post("/{practice_id}/filing")
async def record_filing(
    practice_id: PracticeId, request: Filing, user: Staff, pool: Pool
) -> dict[str, Any]:
    return await filings.record_filing(
        pool, practice_id, user, request.filed_on, request.authority_reference
    )


@router.post("/{practice_id}/filing/followups")
async def add_filing_followup(
    practice_id: PracticeId, request: FilingFollowup, user: Staff, pool: Pool
) -> dict[str, Any]:
    return await filings.add_followup(pool, practice_id, user, request.noted_on, request.note)


@router.post("/{practice_id}/filing/answer")
async def record_filing_answer(
    practice_id: PracticeId, request: FilingAnswer, user: Staff, pool: Pool
) -> dict[str, Any]:
    return await filings.record_answer(pool, practice_id, user, request.answered_on, request.answer)
