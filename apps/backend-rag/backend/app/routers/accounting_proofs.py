"""The accountant sees the payment proofs, opens them, and attaches each by hand (evidence only: no money moves)."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Path, Query
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.routers.accounting import _require_accounting_access
from backend.app.routers.payment_proofs_internal import get_proofs_drive_service
from backend.services.accounting import payment_proofs as proofs
from backend.services.accounting.invoice_evidence import invoice_evidence, paid_invoice_review

router = APIRouter(prefix="/api/crm/accounting", tags=["crm-accounting"])
Pool = Annotated[asyncpg.Pool, Depends(get_database_pool)]
User = Annotated[dict[str, Any], Depends(get_current_user)]


@router.get("/paid-invoice-review")
async def get_paid_invoice_review(
    pool: Pool, user: User, response: Response
) -> list[dict[str, Any]]:
    _require_accounting_access(user)
    response.headers["Cache-Control"] = "private, no-store"
    async with pool.acquire() as conn:
        async with conn.transaction(readonly=True):
            return await paid_invoice_review(conn)


@router.get("/in-process-payment-review")
async def get_in_process_payment_review(
    pool: Pool, user: User, response: Response
) -> list[dict[str, Any]]:
    _require_accounting_access(user)
    response.headers["Cache-Control"] = "private, no-store"
    async with pool.acquire() as conn:
        async with conn.transaction(readonly=True):
            return await paid_invoice_review(conn, in_process=True)


@router.get("/invoice-evidence/{invoice_id}")
async def get_invoice_evidence(
    invoice_id: Annotated[int, Path(ge=1, lt=2**31)], pool: Pool, user: User, response: Response
) -> dict[str, Any]:
    _require_accounting_access(user)
    response.headers["Cache-Control"] = "private, no-store"
    async with pool.acquire() as conn:
        async with conn.transaction(isolation="repeatable_read", readonly=True):
            evidence = await invoice_evidence(conn, invoice_id)
    if evidence is None:
        raise HTTPException(404, "Invoice unavailable")
    return evidence


@router.get("/payment-proofs")
async def list_payment_proofs(
    pool: Pool, user: User, state: Literal["to_link", "linked", "other"] = Query("to_link")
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


# --- Attaching by hand: evidence only. These routes call nothing that moves money. ---
MAX_DAYS = 62


class LinkBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    invoice_id: int | None = Field(None, gt=0, lt=2**63)
    bank_txn_id: int | None = Field(None, gt=0, lt=2**63)
    version: int = Field(ge=0, lt=2**31)


class UnlinkBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    what: Literal["invoice", "bank_txn"]
    version: int = Field(ge=0, lt=2**31)


def _actor(user: dict[str, Any]) -> str:
    return (user.get("email") or "unknown").lower()


def _refuse(exc: Exception) -> HTTPException:
    if isinstance(exc, proofs.ProofNotFound):
        return HTTPException(404, "That item could not be found. Reload the page and try again.")
    if isinstance(exc, proofs.ProofChanged):
        return HTTPException(
            409, "This proof was just changed by someone else. The page has refreshed it."
        )
    if str(exc) == "not_a_credit":
        return HTTPException(422, "Only money received can be chosen here.")
    return HTTPException(422, "Choose an invoice or a bank transfer to attach it to.")


@router.get("/payment-proofs/invoices")
async def search_invoices_for_proof(
    pool: Pool, user: User, q: Annotated[str, Query(min_length=2, max_length=80)]
) -> list[dict[str, Any]]:
    _require_accounting_access(user)
    async with pool.acquire() as conn:
        return await proofs.search_invoices(conn, q)


@router.get("/payment-proofs/credits")
async def search_credits_for_proof(
    pool: Pool,
    user: User,
    day_from: date,
    day_to: date,
    amount_idr: Annotated[int | None, Query(ge=1, lt=2**62)] = None,
) -> list[dict[str, Any]]:
    _require_accounting_access(user)
    if day_to < day_from or (day_to - day_from).days > MAX_DAYS:
        raise HTTPException(422, "Choose a shorter range of days.")
    async with pool.acquire() as conn:
        return await proofs.search_credits(conn, day_from, day_to, amount_idr)


@router.get("/payment-proofs/movement-span")
async def get_movement_span(pool: Pool, user: User) -> list[dict[str, Any]]:
    _require_accounting_access(user)
    async with pool.acquire() as conn:
        return await proofs.movement_span(conn)


@router.get("/payment-proofs/for-transfer/{txn_id}")
async def get_proofs_of_transfer(txn_id: int, pool: Pool, user: User) -> list[dict[str, Any]]:
    _require_accounting_access(user)
    async with pool.acquire() as conn:
        return await proofs.proofs_for_transfer(conn, txn_id)


@router.post("/payment-proofs/{proof_id}/link")
async def link_payment_proof(
    proof_id: int, body: LinkBody, pool: Pool, user: User
) -> dict[str, Any]:
    _require_accounting_access(user)
    try:
        async with pool.acquire() as conn:
            return await proofs.link_proof(
                conn, proof_id, body.invoice_id, body.bank_txn_id, body.version, _actor(user)
            )
    except (proofs.ProofNotFound, proofs.ProofChanged, proofs.AttachRefused) as exc:
        raise _refuse(exc) from None


@router.post("/payment-proofs/{proof_id}/unlink")
async def unlink_payment_proof(
    proof_id: int, body: UnlinkBody, pool: Pool, user: User
) -> dict[str, Any]:
    _require_accounting_access(user)
    try:
        async with pool.acquire() as conn:
            return await proofs.unlink_proof(conn, proof_id, body.what, body.version, _actor(user))
    except (proofs.ProofNotFound, proofs.ProofChanged) as exc:
        raise _refuse(exc) from None
