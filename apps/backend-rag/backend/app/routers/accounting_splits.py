"""The confidential price and split list: the owner saves it, the owner and the accountant read it."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from backend.app.dependencies import get_database_pool
from backend.app.deps.owner import require_margin_reader, require_owner
from backend.services.accounting.split_lists import (
    SplitList,
    UnknownServiceCodes,
    read_split_list,
    save_split_list,
)

router = APIRouter(prefix="/api/crm/accounting/splits", tags=["crm-accounting"])
Pool = Annotated[asyncpg.Pool, Depends(get_database_pool)]


@router.get("")
async def get_splits(
    pool: Pool,
    response: Response,
    _user: Annotated[dict[str, Any], Depends(require_margin_reader)],
    valid_from: date | None = Query(None),
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "private, no-store"
    async with pool.acquire() as conn:
        return await read_split_list(conn, valid_from)


@router.post("", status_code=201)
async def save_splits(
    payload: SplitList,
    pool: Pool,
    user: Annotated[dict[str, Any], Depends(require_owner)],
) -> dict[str, Any]:
    async with pool.acquire() as conn:
        try:
            await save_split_list(conn, payload, saved_by=str(user["email"]))
        except UnknownServiceCodes as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"valid_from": payload.valid_from, "services": len(payload.rows)}
