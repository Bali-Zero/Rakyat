"""Signed Pro -> Rakyat doors: store a payment proof as it arrived, then keep one suggested amount beside it.

Neither reads the file or touches a payment state.
"""

from __future__ import annotations

import asyncio
import hmac
from typing import Annotated, Any

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import ValidationError

from backend.app.core.config import settings
from backend.app.dependencies import get_database_pool
from backend.app.deps.crm_service_write import verify_crm_write_key
from backend.services.accounting import payment_proofs as proofs
from backend.services.crm import issued_visa_delivery as signed

router = APIRouter()
Pool = Annotated[asyncpg.Pool, Depends(get_database_pool)]


async def get_proofs_drive_service() -> Any:
    from backend.services.integrations.service_account_drive_service import (
        ServiceAccountDriveService,
    )

    return await asyncio.to_thread(
        ServiceAccountDriveService,
        root_folder_id=settings.accounting_proofs_drive_folder_id.strip(),
        delegated_user=settings.accounting_proofs_drive_subject.strip() or None,
        validate_folders=False,
    )


@router.post("/api/crm/internal/payment-proofs/ingest", include_in_schema=False)
async def ingest_payment_proof(
    request: Request, pool: Pool, actor: Annotated[str, Depends(verify_crm_write_key)]
) -> dict[str, Any]:
    body = await signed.signed_body(request, proofs.AUDIENCE, proofs.MAX_BODY)
    parsed = proofs.parse(body)
    if parsed is None:
        raise HTTPException(422, "Invalid payment proof")
    proof, data = parsed
    group_key = next(
        (k for h, k in proofs.GROUPS.items() if hmac.compare_digest(h, proof.group_hash)), None
    )
    if group_key is None:
        raise HTTPException(403, "Group not granted")
    folder = settings.accounting_proofs_drive_folder_id.strip()
    if not folder:
        raise HTTPException(503, "Proof store not configured")
    try:
        return await proofs.ingest(pool, get_proofs_drive_service, folder, proof, data, group_key)
    except proofs.Conflict:
        raise HTTPException(409, {"code": "proof_conflict"}) from None
    except proofs.Unavailable:
        raise HTTPException(503, "Proof store unavailable") from None


@router.post("/api/crm/internal/payment-proofs/suggest-amount", include_in_schema=False)
async def suggest_payment_proof_amount(
    request: Request, pool: Pool, actor: Annotated[str, Depends(verify_crm_write_key)]
) -> dict[str, Any]:
    body = await signed.signed_body(request, proofs.SUGGEST_AUDIENCE, proofs.MAX_SUGGEST_BODY)
    try:
        suggestion = proofs.Suggestion.model_validate_json(body)
    except ValidationError:
        raise HTTPException(422, "Invalid suggestion") from None
    try:
        async with pool.acquire() as conn:
            return await proofs.suggest_amount(conn, suggestion)
    except proofs.SuggestionRefused as refusal:
        status = 404 if refusal.code == "proof_not_stored" else 409
        raise HTTPException(status, {"code": refusal.code}) from None
