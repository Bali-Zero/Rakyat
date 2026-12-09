"""The accountant sees the payment proofs and opens them (read-only; the attach unit comes after)."""

from __future__ import annotations

from typing import Annotated, Any, Literal

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.routers.accounting import _require_accounting_access
from backend.app.routers.payment_proofs_internal import get_proofs_drive_service
from backend.services.accounting import payment_proofs as proofs

router = APIRouter(prefix="/api/crm/accounting", tags=["crm-accounting"])
Pool = Annotated[asyncpg.Pool, Depends(get_database_pool)]
User = Annotated[dict[str, Any], Depends(get_current_user)]


@router.get("/payment-proofs")
async def list_payment_proofs(
    pool: Pool, user: User, state: Literal["to_link", "linked"] = Query("to_link")
) -> list[dict[str, Any]]:
    _require_accounting_access(user)
    async with pool.acquire() as conn:
        return await proofs.list_proofs(conn, state)


@router.get("/payment-proofs/{proof_id}/file")
async def get_payment_proof_file(proof_id: int, pool: Pool, user: User) -> Response:
    _require_accounting_access(user)
    async with pool.acquire() as conn:
        found = await proofs.read_file(conn, get_proofs_drive_service, proof_id)
    if found is None:
        raise HTTPException(404, "File not available")
    data, mime = found
    return Response(
        content=data,
        media_type=mime,
        headers={
            "Content-Disposition": "inline",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, max-age=3600",
        },
    )
