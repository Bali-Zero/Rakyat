"""Staff read of whose turn a practice is (the first reader of ``practice_summary``), the
practice at the authority: its filing, follow-ups and answer (V4, ``practice_filings``), and the
clock after delivery: the entry day and the extension (V5, ``practice_stay_dates``)."""

import logging
import sys
from datetime import date
from typing import Annotated, Any, Literal

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Path, Response
from pydantic import BaseModel, ConfigDict, StringConstraints

from backend.app.dependencies import get_database_pool
from backend.app.deps.process_access import (
    process_assignees,
    process_session,
    require_visible_process,
)
from backend.app.services.hr.hr_service import business_today
from backend.app.utils.error_handlers import handle_database_error
from backend.core.cache import invalidate_cache
from backend.services.crm import practice_filings as filings
from backend.services.crm import practice_stay as stays
from backend.services.crm.company_file_reuse import (
    company_slots_to_confirm,
    reuse_to_confirm_with_company,
)
from backend.services.crm.document_reuse import reuse_proposals_for_practice
from backend.services.crm.practice_summary import (
    DESK_COLUMNS,
    DESK_STATUSES,
    practice_desk,
    practice_summary,
)
from backend.services.crm.waits_for import waits_for_practice, waits_for_practices

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/crm/practices", tags=["crm-practices"])


@router.get("/desk")
async def get_practice_desk(
    current_user: dict = Depends(process_session),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """Every open practice the caller may see, with whose turn it is, by column of the desk. It
    sits before ``/{practice_id}`` of the practices router, which registers after this one."""
    today = business_today()
    columns: dict[str, list] = {key: [] for key in DESK_COLUMNS}
    try:
        async with db_pool.acquire() as conn:
            owners = await process_assignees(conn, current_user)
            if owners != []:
                found = await reuse_to_confirm_with_company(conn, owners, limit=sys.maxsize)
                proposed = [
                    proposal["slot_id"]
                    for practice in found["practices"]
                    for proposal in practice["proposals"]
                ]
                waits = await waits_for_practices(conn, owners, list(DESK_STATUSES))
                waiting = {
                    slot["slot_id"]: (slot["from_practice_id"], slot["from_service"])
                    for slots in waits.values()
                    for slot in slots
                }
                columns = await practice_desk(
                    conn,
                    owners,
                    today,
                    proposed_slot_ids=proposed,
                    waiting=waiting,
                    day_count=filings.working_days_after,
                )
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to read the practice desk: %s", type(e).__name__)
        raise handle_database_error(e)
    return {
        "today": today.isoformat(),
        "total": sum(len(rows) for rows in columns.values()),
        "columns": columns,
    }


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
            ids: list[int] = []
            if found:
                company = await company_slots_to_confirm(conn, owners, practice_id=practice_id)
                ids = sorted({p["slot_id"] for p in [*found["proposals"], *company]})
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


class StayEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entry_date: date


class StayConfirm(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StayExtension(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answer: Literal["open", "not_needed"]


@router.get("/{practice_id}/stay")
async def get_stay(practice_id: PracticeId, user: Staff, pool: Pool) -> dict[str, Any]:
    """The clock of a practice the caller may see, or null before Final delivery."""
    async with pool.acquire() as conn:
        await require_visible_process(conn, practice_id, user)
        return {"stay": await stays.stay_of(conn, practice_id)}


@router.post("/{practice_id}/stay/entry")
async def record_stay_entry(
    practice_id: PracticeId, request: StayEntry, user: Staff, pool: Pool
) -> dict[str, Any]:
    return await stays.record_entry(pool, practice_id, user, request.entry_date)


@router.post("/{practice_id}/stay/entry/confirm")
async def confirm_stay_entry(
    practice_id: PracticeId, request: StayConfirm, user: Staff, pool: Pool
) -> dict[str, Any]:
    return await stays.confirm_entry(pool, practice_id, user)


@router.post("/{practice_id}/stay/extension")
async def answer_stay_extension(
    practice_id: PracticeId, request: StayExtension, user: Staff, pool: Pool, response: Response
) -> dict[str, Any]:
    """Open the extension in Inquiry (201 when this request created it) or record it is not
    needed."""
    got = await stays.answer_extension(pool, practice_id, user, request.answer)
    if got["created"] is not None:
        response.status_code = 201
        for pattern in ("zantara:crm_practices_stats:*", "zantara:crm_clients_stats:*"):
            try:
                await invalidate_cache(pattern)
            except Exception as cache_error:
                logger.warning(
                    "Opened extension %s: stats cache not invalidated (%s)",
                    got["created"],
                    type(cache_error).__name__,
                )
    return got
