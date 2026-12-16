"""The duty reads (B3-3): what is due on the desk, and the duties of a client's companies.

Two reads and two writes. The desk is a read of the whole company book, scoped to what the viewer may see (the
practice-assignment scope of process_access); a viewer with no staff grant gets a 404 and never learns the routes
exist. The writes (B3-4) open one period of a company's duty from the
desk and record a decision on it; each is one transaction and answers a replayed request id with its first answer.
"""

import logging
from typing import Annotated, Any, Literal
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Body, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

from backend.app.dependencies import get_database_pool
from backend.app.deps.process_access import (
    MAX_PRACTICE_ID,
    process_assignees,
    process_session,
    process_view_grant,
)
from backend.app.utils.error_handlers import handle_database_error
from backend.core.cache import invalidate_cache
from backend.services.crm.duty_reads import company_duties, due_desk, today_wita
from backend.services.crm.duty_writes import Creator, DutyRefused, decide_duty, open_duty
from backend.services.crm.practice_periods import write_unit_of

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/crm/duties", tags=["crm-duties"])

PERIOD_KEY = r"^([0-9]{4}-(0[1-9]|1[0-2])|[0-9]{4}-Q[1-4]|FY[0-9]{4})$"  # as PracticePeriodClaim


def _period_key(value: str) -> str:
    """The pattern's shape plus the write doors' year band: a key of year outside 1900-9997 is refused
    like a malformed one, because its period would raise on a read (below the band the register
    keys would not match it; above it the next period's due dates fall in year 10000)."""
    if write_unit_of(value) is None:
        raise ValueError("the period key is not a writable period")
    return value


def _no_nul(value: str | None, info: ValidationInfo) -> str | None:
    """Postgres cannot store U+0000 in a text: refuse it in the body, not as a database error."""
    if value is not None and "\x00" in value:
        raise ValueError(f"the {info.field_name.replace('_', ' ')} cannot contain a NUL character")
    return value


class DutyOpening(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_id: Annotated[int, Field(strict=True, gt=0, le=MAX_PRACTICE_ID)]
    company_id: Annotated[int, Field(strict=True, gt=0, le=MAX_PRACTICE_ID)]
    duty_key: Annotated[str, Field(strict=True, min_length=1, max_length=40)]
    period_key: Annotated[str, Field(strict=True, pattern=PERIOD_KEY)]
    practice_type_id: Annotated[int, Field(strict=True, gt=0, le=MAX_PRACTICE_ID)]
    assigned_to: Annotated[str, Field(strict=True, min_length=3, max_length=255)] | None = None
    request_id: UUID

    _nul = field_validator("duty_key", "assigned_to")(_no_nul)
    _key = field_validator("period_key")(_period_key)


class DutyDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_id: Annotated[int, Field(strict=True, gt=0, le=MAX_PRACTICE_ID)]
    duty_key: Annotated[str, Field(strict=True, min_length=1, max_length=40)]
    period_key: Annotated[str, Field(strict=True, pattern=PERIOD_KEY)]
    decision: Literal["not_needed", "stop_from", "resume"]
    reason: Annotated[str, Field(strict=True)]
    request_id: UUID

    _nul = field_validator("duty_key")(_no_nul)
    _key = field_validator("period_key")(_period_key)

    @field_validator("reason")
    @classmethod
    def _reason(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("the reason cannot contain a NUL character")
        value = value.strip()
        if not 1 <= len(value) <= 500:
            raise ValueError("a reason of 1 to 500 characters is required")
        return value


def _creator(user: dict) -> Creator:
    async def create(
        conn: asyncpg.Connection, client_id: int, code: str, assigned_to: str | None
    ) -> int:
        # Imported here: crm_practices is a module of the rag process's routers (router_manifest.py:173); importing it
        # mounts nothing. accounting.py (an _API router) imports from it the same way.
        from backend.app.routers.crm_practices import PracticeCreate, create_practice_on

        row = await create_practice_on(
            conn,
            PracticeCreate(client_id=client_id, practice_type_code=code, assigned_to=assigned_to),
            user,
            inherit_assignee=False,
        )
        return row["id"]

    return create


def _refusal(refused: DutyRefused) -> HTTPException:
    if refused.code == "not_found":
        return HTTPException(status_code=404, detail="Not found")
    detail: dict[str, Any] = {"code": refused.code, "message": refused.message}
    if refused.holder is not None:
        detail["holder"] = refused.holder
    return HTTPException(status_code=409, detail=detail)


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


@router.post("/open")
async def open_duty_period(
    response: Response,
    payload: DutyOpening = Body(...),
    session_user: dict = Depends(process_session),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """Open one period of a company's duty from the desk: a practice, its subject and its claim, in one transaction.
    201 when this request created it, 200 when the answer is the first answer of the same request id."""
    grant = process_view_grant(session_user)
    if grant == "none":
        raise HTTPException(status_code=404, detail="Not found")
    actor = (session_user.get("email") or "").strip().lower()
    try:
        async with db_pool.acquire() as conn:
            async with conn.transaction():
                owners = await process_assignees(conn, session_user)
                answer, created = await open_duty(
                    conn,
                    owners=owners,
                    grant=grant,
                    actor=actor,
                    create=_creator(session_user),
                    **payload.model_dump(),
                )
    except DutyRefused as refused:
        raise _refusal(refused) from None
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to open a duty period: %s", type(e).__name__)
        raise handle_database_error(e)
    response.status_code = 201 if created else 200
    if created:
        for pattern in ("zantara:crm_practices_stats:*", "zantara:crm_clients_stats:*"):
            try:
                await invalidate_cache(pattern)
            except Exception as cache_error:
                logger.warning(
                    "Duty opening: stats cache not invalidated (%s)", type(cache_error).__name__
                )
        logger.info("Practice %s opened from the duty desk", answer["practice_id"])
    return answer


@router.post("/decisions")
async def record_duty_decision(
    response: Response,
    payload: DutyDecision = Body(...),
    session_user: dict = Depends(process_session),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """Record one decision (not needed, stop from, resume) on a company's duty. Decisions are appended, never edited.
    201 when this request recorded it, 200 when the answer is the first answer of the same request id."""
    grant = process_view_grant(session_user)
    if grant == "none":
        raise HTTPException(status_code=404, detail="Not found")
    actor = (session_user.get("email") or "").strip().lower()
    try:
        async with db_pool.acquire() as conn:
            async with conn.transaction():
                owners = await process_assignees(conn, session_user)
                answer, created = await decide_duty(
                    conn, owners=owners, grant=grant, actor=actor, **payload.model_dump()
                )
    except DutyRefused as refused:
        raise _refusal(refused) from None
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to record a duty decision: %s", type(e).__name__)
        raise handle_database_error(e)
    response.status_code = 201 if created else 200
    if created:
        logger.info("Duty decision %s recorded", answer["id"])
    return answer
