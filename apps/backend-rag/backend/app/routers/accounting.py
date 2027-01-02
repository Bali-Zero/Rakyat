"""Accounting router — cash-control endpoints for Asya (the agency accountant).

P0: read-only views (cashout log, bank transactions, cashbook summary).
P1 adds: statement upload, reconciliation matching, payment confirm.

RBAC: gated to CRM admins (asya@balizero.com is already in CRM_EXTRA_ADMIN_EMAILS)
via is_crm_admin(). Money is IDR. See migration 238_accounting_asya.sql.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
import os
import re
import tempfile
import uuid
from collections.abc import Callable, Coroutine
from datetime import date
from pathlib import Path
from typing import Annotated, Any, Literal, NoReturn

import asyncpg
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from fastapi.routing import APIRoute
from pydantic import BaseModel, Field, StrictInt, model_validator

from backend.app.core.config import settings
from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.deps.owner import can_read_margins
from backend.app.utils.crm_utils import is_crm_admin
from backend.services.accounting import (
    bank_import_service,
    cash_receipts,
    cashout_import_service,
    cashout_service,
    reconcile_service,
)
from backend.services.accounting.agent_channel_service import (
    load_agent_channel,
    parse_team_emails,
)
from backend.services.accounting.bank_import_service import BankImportError
from backend.services.accounting.bank_parser import BankParseError
from backend.services.accounting.bank_pdf_readers import parse_and_preview_statement
from backend.services.accounting.companies import (
    OTHER_KEY,
    account_key_for_account,
    company_key_for_account,
    company_key_for_issuer,
    load_companies,
)
from backend.services.accounting.done_today_service import BUSINESS_TZ, load_done_today
from backend.services.accounting.invoice_balance import (
    PAID_IDR_SQL,
    finite_int,
    invoice_balance_idr,
)
from backend.services.accounting.lights import YELLOW, _fits, classify_transfer
from backend.services.accounting.matcher import (
    CANDIDATE_LIMIT,
    DATE_WINDOW_DAYS,
    PAYER_LINE_CHARS,
    MatchCandidate,
    OpenInvoice,
    _amount_signals,
    payer_line,
    payer_line_names_client,
    payer_memory_key,
    rank_candidates,
    shown_payer_name,
)
from backend.services.accounting.outgoing_justify import (
    BATCH_LIMIT,
    OutgoingError,
    justify_outgoing,
    justify_pnbp_batch,
    undo_batch,
    undo_justification,
)
from backend.services.accounting.outgoings import load_outgoings
from backend.services.accounting.payer_memory import SenderReviews, load_payer_memory
from backend.services.accounting.period import month_condition
from backend.services.accounting.reconcile_service import (
    TRANSFER_APPLIED_SQL,
    ReconcileError,
    case_waits_for_payment,
    link_asks_emails,
    link_outcome,
)
from backend.services.invoicing.entities import ENTITIES

# 8 MB is generous for a digital cashout worksheet PDF (Asya's are < 1 MB).
_MAX_CASHOUT_PDF_BYTES = 8 * 1024 * 1024

# A full year of the real CIMB export is under 1 MB; 2 MB is twice that (spec S8).
_MAX_BANK_STATEMENT_BYTES = 2 * 1024 * 1024

logger = logging.getLogger(__name__)



class _CodedHTTPException(HTTPException):
    """A refusal that carries a stable code beside its text."""

    def __init__(self, status_code: int, detail: str, code: str) -> None:
        super().__init__(status_code=status_code, detail=detail)
        self.code = code


class _CodedRefusalRoute(APIRoute):
    """Answers a coded refusal as {"detail": <text>, "code": <code>}; an uncoded one is unchanged."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        original = super().get_route_handler()

        async def handler(request: Request) -> Response:
            try:
                return await original(request)
            except _CodedHTTPException as exc:
                return JSONResponse(
                    status_code=exc.status_code, content={"detail": exc.detail, "code": exc.code}
                )

        return handler


def _refusal(status: int, exc: Exception) -> HTTPException:
    """The HTTP refusal of a ReconcileError or OutgoingError: its text, plus its code when it has one."""
    detail = exc.detail if isinstance(exc, OutgoingError) else str(exc)
    code = getattr(exc, "code", None)
    if code:
        return _CodedHTTPException(status, detail, code)
    return HTTPException(status_code=status, detail=detail)


router = APIRouter(
    prefix="/api/crm/accounting", tags=["crm-accounting"], route_class=_CodedRefusalRoute
)


def _parse_cashout_pdf_bytes_sync(pdf_bytes: bytes) -> list[Any]:
    """Write PDF bytes to a private temp file for pdfplumber and clean up."""
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            tmp.write(pdf_bytes)
            tmp_path = Path(tmp.name)
        return cashout_import_service.parse_cashout_pdf_with_weeks(tmp_path)
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


def _require_accounting_access(current_user: dict[str, Any]) -> None:
    """Gate to CRM admins (includes Asya). Raises 403 otherwise."""
    if not is_crm_admin(current_user):
        raise HTTPException(status_code=403, detail="Accounting access denied")


def _one_period(month: date | None, since: date | None) -> None:
    if month is not None and since is not None:
        raise HTTPException(status_code=422, detail="send month or since, not both")


def _without_price_parts(row: dict[str, Any]) -> dict[str, Any]:
    """The row for an admin who may not see a margin.

    The three cost parts go with it: the price minus them IS the margin, so hiding the margin alone hides nothing.
    """
    return {**row, "pnbp_idr": 0, "urgent_idr": 0, "rptka_imta_idr": 0, "margin_idr": 0}


@router.get("/cashout")
async def get_cashout(
    week_label: str | None = Query(None, description="Filter by week label, e.g. '16 - 23 JAN 26'"),
    type_filter: str | None = Query(None, alias="type", description="Filter by movement type"),
    limit: int = Query(200, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
    month: date | None = None,
    since: date | None = None,
) -> list[dict[str, Any]]:
    """Weekly cashout rows (mirrors Asya's sheet), newest first."""
    _require_accounting_access(current_user)
    _one_period(month, since)
    async with db_pool.acquire() as conn:
        rows = await cashout_service.list_cashout(
            conn,
            week_label=week_label,
            type_filter=type_filter,
            limit=limit,
            month=month,
            since=since,
            offset=offset,
        )
    return rows if can_read_margins(current_user) else [_without_price_parts(r) for r in rows]


@router.get("/cashout/count")
async def get_cashout_count(
    week_label: str | None = Query(None, description="Filter by week label, e.g. '16 - 23 JAN 26'"),
    type_filter: str | None = Query(None, alias="type", description="Filter by movement type"),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
    month: date | None = None,
    since: date | None = None,
) -> dict[str, int]:
    """How many cashout rows the same filters reach in all pages."""
    _require_accounting_access(current_user)
    _one_period(month, since)
    async with db_pool.acquire() as conn:
        return {
            "count": await cashout_service.count_cashout(
                conn, week_label=week_label, type_filter=type_filter, month=month, since=since
            )
        }


_BANK_STATUSES = ("unmatched", "matched", "manual", "ignored", "set_aside")


@router.get("/bank-transactions")
async def get_bank_transactions(
    reconciled_status: str | None = Query(
        None, description="unmatched | matched | manual | ignored | set_aside"
    ),
    limit: int = Query(200, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
    month: date | None = None,
    since: date | None = None,
) -> list[dict[str, Any]]:
    """Parsed bank statement transactions, newest first."""
    _require_accounting_access(current_user)
    _one_period(month, since)
    if reconciled_status is not None and reconciled_status not in _BANK_STATUSES:
        raise HTTPException(status_code=422, detail="invalid reconciled_status")
    async with db_pool.acquire() as conn:
        return await cashout_service.list_bank_transactions(
            conn,
            reconciled_status=reconciled_status,
            limit=limit,
            month=month,
            since=since,
            offset=offset,
        )


@router.get("/bank-transactions/count")
async def get_bank_transactions_count(
    reconciled_status: str | None = Query(
        None, description="unmatched | matched | manual | ignored | set_aside"
    ),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
    month: date | None = None,
    since: date | None = None,
) -> dict[str, int]:
    """How many bank transactions the same filters reach in all pages."""
    _require_accounting_access(current_user)
    _one_period(month, since)
    if reconciled_status is not None and reconciled_status not in _BANK_STATUSES:
        raise HTTPException(status_code=422, detail="invalid reconciled_status")
    async with db_pool.acquire() as conn:
        return {
            "count": await cashout_service.count_bank_transactions(
                conn, reconciled_status=reconciled_status, month=month, since=since
            )
        }


@router.get("/summary")
async def get_summary(
    period_start: date | None = Query(None),
    period_end: date | None = Query(None),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Cash-basis P&L summary over the cashout log."""
    _require_accounting_access(current_user)
    async with db_pool.acquire() as conn:
        summary = await cashout_service.cashbook_summary(
            conn, period_start=period_start, period_end=period_end
        )
    if not can_read_margins(current_user):
        summary = {**summary, "margin_total_idr": 0, "pnbp_total_idr": 0}
    return summary


# ── Cashout PDF import (Asya's weekly GABUNGAN worksheet) ────────────────────


@router.post("/import-cashout")
async def import_cashout_pdf(
    file: UploadFile = File(..., description="Asya's GABUNGAN cashout worksheet PDF"),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Import a weekly cashout worksheet PDF into the cashout log.

    The file is Asya's already-processed 9-column worksheet (NAME/PROCESS/PNBP/
    URGENT/RPTKA-IMTA/MARGIN BS/FINAL PRICE/NOTE), digitally exported (parsed with
    pdfplumber — no OCR), usually stacking several weeks each opened by a
    "NEW CASHOUT DD MONTH YYYY" title row.

    Idempotent: re-uploading the same file replaces that week's prior import rows
    instead of duplicating them, and never touches reconciliation-linked rows.
    """
    _require_accounting_access(current_user)

    filename = file.filename or "upload.pdf"
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=422, detail="only .pdf cashout worksheets are accepted")

    raw_size = getattr(file, "size", None)
    if isinstance(raw_size, int) and raw_size > _MAX_CASHOUT_PDF_BYTES:
        raise HTTPException(status_code=413, detail="file too large (max 8 MB)")

    data = await file.read(_MAX_CASHOUT_PDF_BYTES + 1)
    if not data:
        raise HTTPException(status_code=422, detail="empty file")
    if len(data) > _MAX_CASHOUT_PDF_BYTES:
        raise HTTPException(status_code=413, detail="file too large (max 8 MB)")

    imported_by = (current_user.get("email") or "unknown").lower()

    try:
        rows = await asyncio.to_thread(_parse_cashout_pdf_bytes_sync, data)
    except ValueError as exc:
        # undated / non-cashout PDF — loud, not a silent empty import (superscar #2)
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if not rows:
        raise HTTPException(
            status_code=422,
            detail="no cashout rows found in the PDF (parsed 0 client rows)",
        )

    async with db_pool.acquire() as conn:
        result = await cashout_import_service.persist_cashout_rows(
            conn, rows, imported_by=imported_by, source_filename=filename
        )

    # Cashout log changed → drop the same CRM caches the confirm path drops.
    try:
        from backend.core.cache import invalidate_cache

        await invalidate_cache("zantara:crm_clients_stats:*")
    except Exception as cache_exc:  # cache failure must not fail the import
        logger.warning("accounting import-cashout cache invalidation failed: %s", cache_exc)

    return {
        "source_filename": filename,
        "imported": result["imported"],
        "weeks": result["weeks"],
        "replaced": result["deleted"],
    }


# ── Bank statements ────────────────────────────────────────────────────────

_STATEMENT_FORMATS = "IDR statements: CIMB Niaga, Mandiri or BNI CSV, Mandiri, BNI or Permata PDF"


async def _read_statement_upload(file: UploadFile) -> bytes:
    """The upload checks shared by the preview and the import handler (spec I8), in order:
    `.csv` or `.pdf` filename, read up to the limit plus one byte, empty, 413 over the limit.
    The format is then detected from the bytes, not the name. Nothing of the file or its
    name goes into an error."""
    # No default name: an empty filename is refused like any other name without the suffix.
    filename = (file.filename or "").lower()
    if not filename.endswith((".csv", ".pdf")):
        raise HTTPException(status_code=422, detail="only .csv or .pdf bank statements are accepted")

    # limit + 1 byte: enough to detect an oversized upload without loading it whole
    data = await file.read(_MAX_BANK_STATEMENT_BYTES + 1)
    if not data:
        raise HTTPException(status_code=422, detail="empty file")
    if len(data) > _MAX_BANK_STATEMENT_BYTES:
        raise HTTPException(status_code=413, detail="file too large (max 2 MB)")
    return data


@router.post("/bank-statement/preview")
async def preview_bank_statement(
    file: UploadFile = File(..., description=_STATEMENT_FORMATS),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Parse a bank statement and return a summary report. Writes nothing."""
    _require_accounting_access(current_user)
    data = await _read_statement_upload(file)

    try:
        statement, report = await asyncio.to_thread(parse_and_preview_statement, data)
    except BankParseError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    try:
        async with db_pool.acquire() as conn:
            history = await bank_import_service.preview_history(conn, statement)
    except BankImportError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:  # driver errors may include values from the file
        logger.error("accounting bank preview: history lookup failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=500, detail="bank statement history could not be checked") from None
    return {**report, **history}


@router.post("/bank-statement/import")
async def import_bank_statement(
    file: UploadFile = File(..., description=_STATEMENT_FORMATS),
    confirmed_account: str | None = Form(None, description="Confirmed IDR account for BNIdirect inquiry CSV"),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Store a bank statement: the preview report plus the import result.

    All or nothing, and a transaction is never stored twice (see bank_import_service).
    The only database write goes through `import_statement`.
    """
    _require_accounting_access(current_user)
    data = await _read_statement_upload(file)

    try:
        statement, report = await asyncio.to_thread(parse_and_preview_statement, data)
    except BankParseError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if statement.is_bni_csv and confirmed_account != statement.account_number:
        raise HTTPException(status_code=422, detail="confirm the BNI IDR account for this statement")

    try:
        async with db_pool.acquire() as conn:
            result = await bank_import_service.import_statement(
                conn,
                statement,
                uploaded_by=(current_user.get("email") or "unknown").lower(),
                source_filename=file.filename,
            )
    except BankImportError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:  # total: the driver's own text can quote the statement's values
        logger.error("accounting bank import: storing failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=500, detail="bank statement could not be stored") from None

    return {
        **report,
        "import": {
            "statement_id": result.statement_id,
            "rows_inserted": result.rows_inserted,
            "rows_duplicate": result.rows_duplicate,
            **({"balances_verified": result.balances_verified} if result.balances_verified else {}),
            "history_segments": result.history_segments,
            "nothing_new": result.nothing_new,
            "company": result.company,
            "gaps": result.gaps,
        },
    }


# ── P1: reconciliation ──────────────────────────────────────────────────────


# An invoice is OPEN while its practice's payment status is not `paid`, RECORDED once it is.
# A cancelled case is not open: its invoice is never proposed for a new payment (a NULL case
# status is not "cancelled"). Cash receipts refuse a cancelled case the same way (_COLLECTIBLE).
_OPEN_POOL_SQL = (
    "COALESCE(p.payment_status, 'unpaid') <> 'paid' AND p.status IS DISTINCT FROM 'cancelled'"
)
_RECORDED_POOL_SQL = """COALESCE(p.payment_status, 'unpaid') = 'paid'
    AND NOT EXISTS (
        SELECT 1 FROM weekly_cashout wc
        WHERE wc.linked_practice_id=p.id AND wc.direction='in' AND wc.type='invoice_payment'
          AND wc.reversed_by_id IS NULL
        GROUP BY wc.linked_practice_id
        HAVING bool_or(wc.payment_method='cash')
           AND sum(wc.amount_idr) >= i.amount_idr - COALESCE(i.pph_expected_idr, 0)
    )"""


def _iso(value: Any) -> str | None:
    """An ISO 8601 string when the stored value has `isoformat`, else None."""
    iso = getattr(value, "isoformat", None)
    return iso() if callable(iso) else None


async def _fetch_invoice_pool(conn: asyncpg.Connection, *, recorded: bool) -> list[OpenInvoice]:
    """The invoices of one pool (a SELECT; the predicate is one of the two constants above)."""
    rows = await conn.fetch(
        f"""
        SELECT i.id AS invoice_id, i.practice_id, p.client_id, p.status AS practice_status, i.amount_idr,
               i.generated_at, COALESCE(i.pph_expected_idr, 0) AS pph_expected_idr,
               c.full_name AS client_name, billed.company_name AS bill_to_company,
               i.invoice_number, pt.name AS service_name, i.issuer_entity_key,
               {PAID_IDR_SQL} AS paid_idr
        FROM invoices i
        JOIN practices p ON i.practice_id = p.id
        LEFT JOIN practice_types pt ON pt.id = p.practice_type_id
        LEFT JOIN clients c ON p.client_id = c.id
        LEFT JOIN companies billed ON billed.id = p.invoice_company_id
        WHERE {_RECORDED_POOL_SQL if recorded else _OPEN_POOL_SQL}
        """
    )
    pool = [
        OpenInvoice(
            invoice_id=r["invoice_id"],
            practice_id=r["practice_id"],
            client_id=r.get("client_id"),
            client_name=r["client_name"] or "",
            amount_idr=finite_int(r["amount_idr"]),
            generated_at=r["generated_at"].date() if r["generated_at"] else None,
            pph_expected_idr=finite_int(r["pph_expected_idr"]),
            invoice_number=r.get("invoice_number"),
            invoice_issued_at=_iso(r["generated_at"]),
            service_name=r.get("service_name"),
            issuer_entity_key=r.get("issuer_entity_key"),
            bill_to_company=r.get("bill_to_company"),
            case_waits=case_waits_for_payment(r.get("practice_status")),
            # A recorded invoice is already paid: the transfer is matched against the payment that
            # was recorded, so the whole invoice, never a balance of zero.
            paid_idr=0 if recorded else finite_int(r.get("paid_idr")),
        )
        for r in rows
    ]
    # One row per invoice (the later wins, as _other_company_candidates reads it): the paid tier
    # is chosen by invoice id, so a join that ever fans out must not count one invoice twice.
    return list({inv.invoice_id: inv for inv in pool}.values())


def _own_company(invoices: list[OpenInvoice], company_key: str | None) -> list[OpenInvoice]:
    """The invoices issued by the company that owns the receiving account (owner rule d).

    A transfer into one company's account never settles another company's invoice by proposal,
    and a transfer into an account no company owns settles none. The search shows the other
    companies' invoices too: the accountant may confirm one on her explicit word.
    """
    if company_key is None:
        return []
    return [i for i in invoices if company_key_for_issuer(i.issuer_entity_key) == company_key]


# Other companies' invoices promoted to the top of one transfer's list, at most.
MAX_PROMOTED = 3

# The inbox counts another company's promoted invoices only up to this many survivors of the
# pre-ranking checks. Above it the row is not counted (null) and the page keeps it under Pick,
# which is the cautious place: the list never claims a count it did not make. The panel
# (match-candidates) is not capped.
OTHER_COMPANY_COUNT_CAP = CANDIDATE_LIMIT


def _other_company_pool(
    invoices: list[OpenInvoice],
    company_key: str | None,
    *,
    remaining: int,
    tx: asyncpg.Record,
    limit: int | None = None,
) -> dict[int, OpenInvoice]:
    """The other companies' invoices that pass the checks needing no ranking (id-keyed).

    Empty for an account no company owns. The inbox counts the survivors before it ranks them.
    With a limit the walk stops as soon as it holds limit + 1 survivors: the inbox reads
    "more than limit" as null whatever the rest of the pool holds, so stopping early changes no
    output. The panel passes no limit and gets the whole pool.
    """
    if company_key is None:
        return {}
    others = {
        i.invoice_id: i
        for i in invoices
        if (issuer := company_key_for_issuer(i.issuer_entity_key)) in ENTITIES
        and issuer != company_key
    }
    # The three checks the loop in _rank_other_company applies after the ranking that need no
    # ranking, cheapest first (dated, amount exact or net as rank_candidates reads it, the payer
    # IS the client): the ranking, which scores every name, then runs on the invoices that pass
    # all three alone. Applied AFTER the id-keyed dict is built, so the result is the same as
    # without them for any input, duplicate invoice ids included.
    pool: dict[int, OpenInvoice] = {}
    for invoice_id, i in others.items():
        if (
            i.generated_at is not None
            and _amount_signals(remaining, i)[4] in ("exact", "net")
            and payer_line_names_client(tx["description"] or "", i.client_name)
        ):
            pool[invoice_id] = i
            if limit is not None and len(pool) > limit:
                break
    return pool


def _other_company_candidates(
    invoices: list[OpenInvoice],
    company_key: str | None,
    *,
    remaining: int,
    tx: asyncpg.Record,
) -> list[dict[str, Any]]:
    """Open invoices of the OTHER companies that this transfer plainly pays (the top of the panel).

    Added only when the matcher reads the amount as exact (or net of PPh23), the invoice is inside
    the matcher's date window, AND the bank line's payer is the client's name word for word
    (payer_line_names_client: no fuzzy score, payer memory or invoice number). At most
    MAX_PROMOTED. Never the light's input and never the suggestion: those are read from the
    receiving company's own invoices alone. Confirm still asks the other-company question.
    """
    if company_key is None:
        return []
    return _rank_other_company(
        _other_company_pool(invoices, company_key, remaining=remaining, tx=tx),
        company_key,
        remaining=remaining,
        tx=tx,
    )


def _rank_other_company(
    others: dict[int, OpenInvoice],
    company_key: str,
    *,
    remaining: int,
    tx: asyncpg.Record,
) -> list[dict[str, Any]]:
    """Rank the pool and keep the invoices the transfer plainly pays, at most MAX_PROMOTED."""
    ranked = rank_candidates(
        transfer_amount_idr=remaining,
        transfer_date=tx["txn_date"],
        payer_memo=tx["description"] or "",
        open_invoices=list(others.values()),
        limit=len(others),
    )
    items = []
    for c in ranked:
        inv = others[c.invoice_id]
        if (
            c.amount_relation not in ("exact", "net")
            or not c.in_window
            or inv.generated_at is None
            or not payer_line_names_client(tx["description"] or "", inv.client_name)
        ):
            continue
        issuer = company_key_for_issuer(inv.issuer_entity_key)
        items.append(
            {
                **_candidate_json(c),
                "bill_to_company": inv.bill_to_company,
                "issuer_company_name": ENTITIES[issuer].company_name,
                "issuer_company_key": issuer,
                "receiver_company_name": ENTITIES[company_key].company_name,
                "other_company": True,
            }
        )
    return items[:MAX_PROMOTED]


def _candidate_json(c: MatchCandidate) -> dict[str, Any]:
    return {
        "invoice_id": c.invoice_id,
        "practice_id": c.practice_id,
        "client_name": c.client_name,
        "invoice_amount_idr": c.invoice_amount_idr,
        "confidence": c.confidence,
        "reasons": c.reasons,
        "amount_delta_idr": c.amount_delta_idr,
        "likely_withheld": c.likely_withheld,
        "invoice_number": c.invoice_number,
        "invoice_issued_at": c.invoice_issued_at,
        "service_name": c.service_name,
        "paid_idr": c.paid_idr,
        "balance_idr": c.balance_idr,
        "fx_tolerance_idr": c.fx_tolerance_idr,
        "case_waits": c.case_waits,
    }


async def _matching_transfer(conn: asyncpg.Connection, txn_id: int) -> asyncpg.Record:
    tx = await conn.fetchrow(
        f"""
        SELECT bt.id, bt.txn_date, bt.amount_idr, bt.direction, bt.reconciled_status, bt.description,
               bs.account_number, {TRANSFER_APPLIED_SQL} AS applied_idr
        FROM bank_transactions bt
        LEFT JOIN bank_statements bs ON bs.id = bt.statement_id
        WHERE bt.id = $1
        """,
        txn_id,
    )
    if tx is None:
        raise HTTPException(status_code=404, detail="bank transaction not found")
    if tx["direction"] != "credit":
        raise HTTPException(status_code=422, detail="only incoming (credit) transactions are matched")
    if tx["reconciled_status"] != "unmatched":
        raise HTTPException(status_code=422, detail=f"bank transaction {txn_id} is not unmatched")
    return tx


@router.get("/match-candidates/{txn_id}")
async def match_candidates(
    txn_id: int,
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Propose invoice candidates for an incoming (credit) bank transaction.

    The accountant picks the right one and calls /confirm. Never auto-confirms.

    recorded_candidates holds at most CANDIDATE_LIMIT paid invoices: the ones the page reads
    as the same amount (exact, net or in the FX band) first, then the others, each tier in
    rank order. recorded_same_amount counts that first tier over the whole ranking, before
    the cut; recorded_cut says the ranking held more. open_same_amount is the same count for
    the company's own open invoices, read with the list: the page compares the two.
    """
    _require_accounting_access(current_user)
    async with db_pool.acquire() as conn:
        tx = await _matching_transfer(conn, txn_id)
        company_key = company_key_for_account(tx["account_number"])
        open_pool = await _fetch_invoice_pool(conn, recorded=False)
        open_invoices = _own_company(open_pool, company_key)
        recorded_invoices = _own_company(await _fetch_invoice_pool(conn, recorded=True), company_key)
        payer_memory = await load_payer_memory(conn)
        # What is left of the transfer: a partly applied one is matched on its remainder.
        remaining = int(tx["amount_idr"]) - int(tx.get("applied_idr") or 0)
        candidates = rank_candidates(
            transfer_amount_idr=remaining,
            transfer_date=tx["txn_date"],
            payer_memo=tx["description"] or "",
            open_invoices=open_invoices,
            payer_memory=payer_memory,
        )
        other_company_first = _other_company_candidates(
            open_pool, company_key, remaining=remaining, tx=tx
        )
        # The paid list has two tiers, each in rank order. First the invoices the page reads as
        # the same amount (the predicate lights.py applies with fx=True: exact, net or in the
        # FX band), so a paid invoice of the amount is cut only after every other candidate;
        # then every other candidate. The ranking scores every invoice before its cut anyway,
        # so it is asked for all of them and the cut is made here: CANDIDATE_LIMIT bounds the
        # link_outcome queries below.
        ranked_recorded = rank_candidates(
            transfer_amount_idr=remaining,
            transfer_date=tx["txn_date"],
            payer_memo=tx["description"] or "",
            open_invoices=recorded_invoices,
            payer_memory=payer_memory,
            limit=len(recorded_invoices),
        )
        same_amount_ids = {
            inv.invoice_id for inv in recorded_invoices if _fits(remaining, inv, fx=True)
        }
        recorded_same = [c for c in ranked_recorded if c.invoice_id in same_amount_ids]
        recorded_candidates = [
            *recorded_same,
            *(c for c in ranked_recorded if c.invoice_id not in same_amount_ids),
        ][:CANDIDATE_LIMIT]
        # A recorded candidate is the whole invoice, whatever is already attached to it: the
        # outcome of linking this transfer comes from the calculation link_recorded runs.
        recorded_json = []
        for c in recorded_candidates:
            item = _candidate_json(c)
            outcome = await link_outcome(
                conn, invoice_id=c.invoice_id, practice_id=c.practice_id, transfer_idr=remaining
            )
            if outcome is not None:
                item["link_allowed"] = outcome.allowed
                item["link_fx_idr"] = outcome.fx_idr
                item["link_excess_idr"] = outcome.excess_idr
                # Money already recorded on the invoice (bank links and cash), read-only: the
                # screen words a refusal with it.
                item["link_attached_idr"] = int(outcome.attached_idr + outcome.cash_idr)
                # The panel asks the 'payment received' question before this link (link_recorded
                # refuses it unanswered). A transfer with confirmations is never linked
                # (_refuse_if_applied), so it is never asked about.
                item["link_asks_emails"] = not tx.get("applied_idr") and await link_asks_emails(
                    conn,
                    practice_id=c.practice_id,
                    invoice_id=c.invoice_id,
                    transfer_idr=remaining,
                    pos=outcome,
                )
            recorded_json.append(item)
        return {
            "txn_id": txn_id,
            "transfer_amount_idr": remaining,
            # The receiving company's own candidates keep CANDIDATE_LIMIT minus the promoted ones.
            "candidates": [
                *other_company_first,
                *(_candidate_json(c) for c in candidates[: CANDIDATE_LIMIT - len(other_company_first)]),
            ],
            "recorded_candidates": recorded_json,
            # True when the ranking held more paid candidates than the list returns.
            "recorded_cut": len(ranked_recorded) > CANDIDATE_LIMIT,
            # The page says this count; it equals the paid invoices of the amount the list
            # holds unless it exceeds CANDIDATE_LIMIT (the 20 likeliest are then listed).
            "recorded_same_amount": len(recorded_same),
            # Own open invoices of the amount before the cut, by the same reading.
            "open_same_amount": sum(_fits(remaining, inv, fx=True) for inv in open_invoices),
        }


@router.get("/invoice-search")
async def invoice_search(
    txn_id: int,
    q: str,
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    _require_accounting_access(current_user)
    q = q.strip()
    if len(q) < 2:
        raise HTTPException(status_code=422, detail="type at least 2 characters")
    if len(q) > 80:
        raise HTTPException(status_code=422, detail="type at most 80 characters")
    term = q.casefold()
    async with db_pool.acquire() as conn:
        tx = await _matching_transfer(conn, txn_id)
        # Nothing left of the transfer: there is nothing an invoice could receive from it.
        remaining = int(tx["amount_idr"]) - int(tx.get("applied_idr") or 0)
        if remaining <= 0:
            return {"results": [], "more": 0}
        receiver = company_key_for_account(tx["account_number"])
        if receiver is None:
            return {"results": [], "more": 0}
        invoices = await _fetch_invoice_pool(conn, recorded=False)
        payer_memory = await load_payer_memory(conn)


    matches: list[tuple[bool, bool, OpenInvoice]] = []
    for inv in invoices:
        issuer = company_key_for_issuer(inv.issuer_entity_key)
        # The same balance the results show: nothing left to pay, net of the recorded PPh.
        owed = invoice_balance_idr(inv.amount_idr, inv.paid_idr, inv.pph_expected_idr)
        if issuer not in ENTITIES or owed <= 0:
            continue
        names = (inv.client_name.casefold(), (inv.bill_to_company or "").casefold())
        number = (inv.invoice_number or "").casefold()
        number_match = term in number or (term.isdigit() and term in number.replace("-", ""))
        if number_match or any(term in name for name in names):
            matches.append((issuer == receiver, any(name.startswith(term) for name in names), inv))
    matches.sort(
        key=lambda m: (m[0], m[1], m[2].invoice_issued_at or "", m[2].invoice_id),
        reverse=True,
    )
    page = [inv for _, _, inv in matches[:CANDIDATE_LIMIT]]
    ranked = rank_candidates(
        transfer_amount_idr=remaining,
        transfer_date=tx["txn_date"],
        payer_memo=tx["description"] or "",
        open_invoices=page,
        payer_memory=payer_memory,
        limit=len(page),
        manual_search=True,
    )
    by_id = {c.invoice_id: _candidate_json(c) for c in ranked}
    results = []
    for inv in page:
        issuer = company_key_for_issuer(inv.issuer_entity_key)
        results.append(
            {
                **by_id[inv.invoice_id],
                "bill_to_company": inv.bill_to_company,
                "issuer_company_name": ENTITIES[issuer].company_name,
                "other_company": issuer != receiver,
            }
        )
    return {"results": results, "more": len(matches) - len(page)}


class CashReceiptRequest(BaseModel):
    company_key: str = Field(min_length=1, max_length=80)
    invoice_id: int = Field(gt=0)
    amount_idr: int = Field(gt=0, le=9_007_199_254_740_991, strict=True)
    movement_date: date
    reference: str | None = Field(default=None, max_length=120)
    request_id: uuid.UUID


@router.get("/cash-invoices")
async def list_cash_invoices(
    company_key: str,
    q: str = Query("", max_length=120),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    _require_accounting_access(current_user)
    async with db_pool.acquire() as conn:
        try:
            return {"items": await cash_receipts.cash_invoices(conn, company_key, q)}
        except ReconcileError as exc:
            raise _refusal(422, exc) from exc


@router.post("/cash-receipts")
async def record_cash_receipt(
    payload: CashReceiptRequest,
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    _require_accounting_access(current_user)
    async with db_pool.acquire() as conn:
        try:
            result = await cash_receipts.record_cash(
                conn, **payload.model_dump(), confirmed_by=current_user["email"].lower(),
            )
        except ReconcileError as exc:
            raise _refusal(422, exc) from exc
    await _invalidate_payment_caches()
    return result


class PaidStartRequest(BaseModel):
    review_key: str = Field(pattern=r"^[a-f0-9]{64}$")


@router.get("/practices/{practice_id}/start-review")
async def review_paid_start(
    practice_id: int,
    response: Response,
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any] | None:
    """Show Accounting the invoice that would allow this case to start."""
    _require_accounting_access(current_user)
    response.headers["Cache-Control"] = "private, no-store"
    async with db_pool.acquire() as conn:
        try:
            return await reconcile_service.paid_start_review(conn, practice_id)
        except Exception as exc:
            _fail_action(exc)


@router.post("/practices/{practice_id}/start")
async def start_paid_case(
    practice_id: int,
    payload: PaidStartRequest,
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Start a previously settled case without touching the payment or sending mail."""
    _require_accounting_access(current_user)
    actor = (current_user.get("email") or "").strip().lower()
    if not actor:
        raise HTTPException(status_code=403, detail="An identified accountant is required.")
    async with db_pool.acquire() as conn:
        try:
            await reconcile_service.start_paid_case(conn, practice_id, payload.review_key, actor)
        except ReconcileError as exc:
            raise _refusal(409, exc) from exc
        except Exception as exc:
            _fail_action(exc)
    await _invalidate_payment_caches()
    return {"practice_id": practice_id, "status": "on_process"}


class ConfirmRequest(BaseModel):
    bank_txn_id: int | None = None
    practice_id: int
    invoice_id: int | None = None
    # What was left to pay on the invoice as the list showed it; absent (an older page, the
    # API), the confirmation is judged without it.
    seen_balance_idr: StrictInt | None = None
    amount_applied_idr: int = Field(ge=0)
    new_status: str = "paid"
    payment_method: str = "bank_transfer"
    payment_reference: str | None = None
    pph_withheld_idr: int = 0
    bank_fee_idr: int = 0
    pnbp_idr: int = 0
    urgent_idr: int = 0
    rptka_imta_idr: int = 0
    margin_idr: int = 0
    movement_date: date | None = None
    # Historical mode: a confirmation made without the 'payment received' emails. The page sends it
    # on a paid-in-full confirmation whose question the accountant answered No (an old payment
    # starts on No, a recent one on Yes); the server takes it with any new_status. The same rows
    # are written; the practice listener sends no email to the client or the team for it.
    historical: bool = False
    other_company: bool = False


_NO_TRANSFER_REFUSED = "A payment without a bank transfer is recorded as a cash receipt."
_CONFIRM_REFUSED = "The payment could not be recorded: check the values entered."


@router.post("/confirm")
async def confirm_reconciliation(
    payload: ConfirmRequest,
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Confirm a payment match. Single writer of payment_status (superscar #9).

    Paid in full, a case in sending_invoice moves to on_process in the same transaction (owner
    rule a, 2026-11-18, replacing the earlier "second explicit click"); historical
    confirmations never move it.
    """
    _require_accounting_access(current_user)
    confirmed_by = (current_user.get("email") or "unknown").lower()
    if payload.bank_txn_id is None:
        # Closed: the only writer of a payment with no transfer is the cash receipt, which keeps
        # its own request id and ceiling. The page always sends the transfer it is reviewing.
        raise _refusal(422, ReconcileError(_NO_TRANSFER_REFUSED))
    async with db_pool.acquire() as conn:
        try:
            result = await reconcile_service.confirm_payment(
                conn,
                bank_txn_id=payload.bank_txn_id,
                practice_id=payload.practice_id,
                invoice_id=payload.invoice_id,
                seen_balance_idr=payload.seen_balance_idr,
                amount_applied_idr=payload.amount_applied_idr,
                new_status=payload.new_status,
                confirmed_by=confirmed_by,
                payment_method=payload.payment_method,
                payment_reference=payload.payment_reference,
                pph_withheld_idr=payload.pph_withheld_idr,
                bank_fee_idr=payload.bank_fee_idr,
                pnbp_idr=payload.pnbp_idr,
                urgent_idr=payload.urgent_idr,
                rptka_imta_idr=payload.rptka_imta_idr,
                margin_idr=payload.margin_idr,
                movement_date=payload.movement_date,
                historical=payload.historical,
                other_company=payload.other_company,
            )
        except ReconcileError as exc:
            raise _refusal(422, exc) from exc
        except (asyncpg.DataError, asyncpg.IntegrityConstraintViolationError):
            # A value the database refuses (a CHECK, a width, a range): fixed text, never the
            # driver's own, which can quote row values.
            logger.warning("accounting confirm refused by the database")
            raise HTTPException(status_code=422, detail=_CONFIRM_REFUSED) from None
        except Exception as exc:  # total: a driver's own text can quote row values
            _fail_action(exc)

    await _invalidate_payment_caches()
    return {
        "practice_id": result.practice_id,
        "invoice_id": result.invoice_id,
        "cashout_id": result.cashout_id,
        "reconciliation_log_id": result.reconciliation_log_id,
        "status_before": result.status_before,
        "status_after": result.status_after,
        "historical": payload.historical,
    }


async def _invalidate_payment_caches() -> None:
    # Same cache keys the CRM uses (superscar #9) — payment_status changed.
    try:
        from backend.core.cache import invalidate_cache

        await invalidate_cache("zantara:crm_practices_stats:*")
        await invalidate_cache("zantara:crm_clients_stats:*")
        # actual_price can be filled by the confirm: the revenue report reads it.
        from backend.app.routers.crm_practices import REVENUE_GROWTH_CACHE_NAMESPACE

        await invalidate_cache(f"zantara:{REVENUE_GROWTH_CACHE_NAMESPACE}:*")
    except Exception as cache_exc:  # cache failure must not fail the write
        logger.warning("accounting confirm cache invalidation failed: %s", cache_exc)

# ── Lights: the reconciliation inbox and the three actions that move no money ───────────


# A token of four or more digits is a payment code, not a name: one sending bank puts
# "PY<8 digits> 261" in the BI-FAST name slot (5 inbox rows on 2026-11-22). Display only:
# the matcher reads the line as it always did.
_PAYMENT_CODE_TOKEN = re.compile(r"\d{4,}")


def _display_payer(name: str) -> str:
    """The payer name the inbox shows, or "" when the name slot carries a payment code."""
    return "" if _PAYMENT_CODE_TOKEN.search(name) else name


_RecordedCheck = tuple[dict[str, Any], tuple[MatchCandidate, ...]]


def _review_clue(
    tx: dict[str, Any],
    own_open: list[OpenInvoice],
    own_recorded: list[OpenInvoice],
    senders: SenderReviews,
) -> dict[str, str | int] | None:
    """Explain a doubt, never nominate an invoice or infer a payment from a bank label."""
    memo = tx["description"]
    if tx.get("applied_idr") or len(memo) > PAYER_LINE_CHARS:
        return None
    if tx.get("kind") == "interest" and memo == "PENDAPATAN BUNGA":
        return {"reason": "interest"}
    if re.fullmatch(r"EMPN BILLING REFUND [0-9]{15}", memo):
        return {"reason": "refund"}

    # A bank can omit the separators. Only repeat a unique, complete reference
    # already on this company's invoice. A smaller transfer may have other causes.
    line = memo.upper()
    ref = re.search(r"\bINV[ -]?([0-9]{6})[ -]?([0-9]{5})\b", line)
    if ref and line.count("INV") == 1:
        number = f"INV-{ref[1]}-{ref[2]}"
        hits = [i for pool in (own_open, own_recorded) for i in pool if i.invoice_number == number]
        if len(hits) == 1:
            inv = hits[0]
            if (
                inv.generated_at
                and 0 <= (tx["txn_date"] - inv.generated_at).days <= DATE_WINDOW_DAYS
                and _amount_signals(tx["amount_idr"], inv)[4] == "partial"
                and not _fits(tx["amount_idr"], inv, fx=True)
            ):
                return {"reason": "less", "number": number}
    return senders.get(payer_memory_key(memo))


def _classify_inbox(
    txns: list[dict[str, Any]],
    open_invoices: list[OpenInvoice],
    recorded_invoices: list[OpenInvoice],
    payer_memory: dict[str, int],
    sender_reviews: SenderReviews | None = None,
) -> tuple[list[dict[str, Any]], list[_RecordedCheck]]:
    """Pure CPU work over in-memory rows; run off the event loop.

    Each transfer is classified against the invoices of the company that owns its account only.
    """
    pools: dict[str, tuple[list[OpenInvoice], list[OpenInvoice]]] = {}
    items: list[dict[str, Any]] = []
    checks: list[_RecordedCheck] = []
    for tx in txns:
        key = tx["company_key"]
        if key not in pools:
            owner = None if key == OTHER_KEY else key
            pools[key] = (
                _own_company(open_invoices, owner),
                _own_company(recorded_invoices, owner),
            )
        own_open, own_recorded = pools[key]
        res = classify_transfer(
            # What is left of the transfer, not its whole amount: a partly applied one is
            # matched on its remainder.
            transfer_amount_idr=tx["amount_idr"] - tx.get("applied_idr", 0),
            transfer_date=tx["txn_date"],
            payer_memo=tx["description"],
            open_invoices=own_open,
            recorded_invoices=own_recorded,
            payer_memory=payer_memory,
        )
        # Counted only where the list reads it: a row with no open invoice of its own company and
        # some paid one of the amount (the To do list's "Check the paid invoice"). Same rule and
        # same open pool as the panel (match-candidates); None on every other row.
        # Bounded: above OTHER_COMPANY_COUNT_CAP survivors of the pre-ranking checks the row is
        # not counted (null, the page keeps it under Pick) instead of ranking them row after row.
        other_company = None
        if res.open_candidates == 0 and res.recorded_candidates > 0:
            remaining = tx["amount_idr"] - tx.get("applied_idr", 0)
            owner = key if key in ENTITIES else None
            pool = _other_company_pool(
                open_invoices,
                owner,
                remaining=remaining,
                tx=tx,
                limit=OTHER_COMPANY_COUNT_CAP,
            )
            if len(pool) <= OTHER_COMPANY_COUNT_CAP:
                other_company = (
                    len(_rank_other_company(pool, owner, remaining=remaining, tx=tx))
                    if owner is not None
                    else 0
                )
        items.append(
            {
                "txn_id": tx["id"],
                "txn_date": tx["txn_date"],
                "amount_idr": tx["amount_idr"],
                # Already applied by standing confirmations; the rest is still to match.
                "applied_idr": tx.get("applied_idr", 0),
                "description": tx["description"],
                # The payer the bank line names ("" when it names none), for the list to show.
                "payer_name": _display_payer(shown_payer_name(payer_line(tx["description"]))),
                "company_key": tx["company_key"],
                "light": res.light,
                "open_candidates": res.open_candidates,
                "open_strong": res.open_strong,
                "recorded_candidates": res.recorded_candidates,
                "recorded_strong": res.recorded_strong,
                # Open invoices of ANOTHER company the panel puts at its top, counted only on a row
                # with no open invoice of its own company and some paid one of the amount; null
                # elsewhere. Never the light's input.
                "other_company_candidates": other_company,
                "suggestion": _candidate_json(res.suggestion) if res.suggestion else None,
            }
        )
        if res.suggestion is None:
            clue = _review_clue(tx, own_open, own_recorded, sender_reviews or {})
            if clue:
                items[-1]["review"] = clue
        if res.recorded_ranked:
            checks.append((items[-1], res.recorded_ranked))
    return items, checks


async def _check_recorded_links(conn: asyncpg.Connection, checks: list[_RecordedCheck]) -> None:
    """Suggest a recorded invoice only when exactly one strong match can take the transfer.

    A transfer with a standing confirmation is never linked (the link refuses it until its
    confirmations are undone), so it is not asked about at all.
    """
    asked: dict[tuple[int, int, int], bool] = {}
    for item, ranked in checks:
        amount = item["amount_idr"]
        # The panel cannot show all the strong matches beyond its limit. A choice
        # among the visible ones alone would be unsafe even if only one fits.
        item["suggestion"] = None
        if item["applied_idr"] > 0 or len(ranked) > CANDIDATE_LIMIT:
            item["light"] = YELLOW
            continue
        for candidate in ranked:
            key = (candidate.invoice_id, candidate.practice_id, amount)
            if key not in asked:
                outcome = await link_outcome(
                    conn,
                    invoice_id=candidate.invoice_id,
                    practice_id=candidate.practice_id,
                    transfer_idr=amount,
                )
                asked[key] = outcome is not None and outcome.allowed
            if asked[key]:
                if item["suggestion"] is not None:
                    item["suggestion"] = None
                    break
                item["suggestion"] = _candidate_json(candidate)
        if item["suggestion"] is None:
            item["light"] = YELLOW


@router.get("/reconciliation-inbox")
async def reconciliation_inbox(
    limit: int = Query(200, ge=1, le=1000),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
    month: date | None = None,
    since: date | None = None,
) -> list[dict[str, Any]]:
    """Unmatched incoming transfers, newest first, each with its light and company. Advice only."""
    _require_accounting_access(current_user)
    _one_period(month, since)
    async with db_pool.acquire() as conn:
        params = [limit]
        period = month_condition("bt.txn_date", month, params, since)
        rows = await conn.fetch(
            f"""
            SELECT bt.id, bt.txn_date, bt.amount_idr, bt.description, bt.kind, bs.account_number,
                   {TRANSFER_APPLIED_SQL} AS applied_idr
            FROM bank_transactions bt
            LEFT JOIN bank_statements bs ON bs.id = bt.statement_id
            WHERE bt.direction = 'credit' AND bt.reconciled_status = 'unmatched'{period}
            ORDER BY bt.txn_date DESC, bt.id DESC
            LIMIT $1
            """,
            *params,
        )
        open_invoices = await _fetch_invoice_pool(conn, recorded=False)
        recorded_invoices = await _fetch_invoice_pool(conn, recorded=True)
        sender_reviews: SenderReviews = {}
        payer_memory = await load_payer_memory(conn, review=sender_reviews)
    txns = [
        {
            "id": r["id"],
            "txn_date": r["txn_date"],
            "amount_idr": int(r["amount_idr"]),
            "applied_idr": int(r.get("applied_idr") or 0),
            "description": r["description"] or "",
            "kind": r.get("kind"),
            "company_key": company_key_for_account(r["account_number"])
            or account_key_for_account(r["account_number"])
            or OTHER_KEY,
        }
        for r in rows
    ]
    items, checks = await asyncio.to_thread(
        _classify_inbox, txns, open_invoices, recorded_invoices, payer_memory, sender_reviews
    )
    if checks:
        async with db_pool.acquire() as conn:
            await _check_recorded_links(conn, checks)
    return items


def _without_case(item: dict[str, Any]) -> dict[str, Any]:
    """The debit for an admin who may not see a margin: what it is, not whose case it paid for.

    A cost tied to a case, beside that case's price in the cash book, gives the margin back. The free texts go too:
    they name the client or the service.
    """
    justification = item["justification"]
    if justification is None:
        return item
    hidden = {"practice_id": None, "case": None}
    return {
        **item,
        "justification": {
            **justification,
            **hidden,
            "recipient": None,
            "note": None,
            "lines": [{**line, **hidden, "note": ""} for line in justification["lines"]],
        },
    }


@router.get("/outgoings")
async def outgoings(
    company_key: str | None = Query(None, min_length=1),
    limit: int = Query(1000, ge=1, le=5000),
    state: Literal["to_justify", "justified", "all"] = Query("to_justify"),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
    month: date | None = None,
    since: date | None = None,
) -> dict[str, Any]:
    """Debits newest first, each with its state and justification, bank text read apart."""
    _require_accounting_access(current_user)
    _one_period(month, since)
    async with db_pool.acquire() as conn:
        try:
            kwargs: dict[str, Any] = {"limit": limit, "state": state, "month": month, "since": since}
            if company_key is not None:
                kwargs["company_key"] = company_key
            listed = await load_outgoings(conn, **kwargs)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not can_read_margins(current_user):
        listed = {**listed, "items": [_without_case(i) for i in listed["items"]]}
    return listed


class JustifyLine(BaseModel):
    amount_idr: int = Field(gt=0)
    category: str
    note: str
    practice_id: int | None = Field(None, gt=0)


class JustifyOutgoingRequest(BaseModel):
    category: str
    practice_id: int | None = Field(None, gt=0)
    recipient: str | None = None
    note: str | None = None
    lines: list[JustifyLine] | None = None


@router.post("/outgoings/{txn_id}/justify")
async def justify_outgoing_route(
    txn_id: int,
    payload: JustifyOutgoingRequest,
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Justify one bank debit (append-only log). Writes nothing to the cash-out."""
    _require_accounting_access(current_user)
    try:
        async with db_pool.acquire() as conn:
            return await justify_outgoing(
                conn,
                txn_id=txn_id,
                category=payload.category,
                practice_id=payload.practice_id,
                recipient=payload.recipient,
                note=payload.note,
                lines=[ln.model_dump() for ln in payload.lines] if payload.lines else None,
                justified_by=(current_user.get("email") or "unknown").lower(),
            )
    except OutgoingError as exc:
        raise _refusal(exc.status, exc) from exc
    except asyncpg.UniqueViolationError as exc:  # a parallel justify won the race
        raise HTTPException(
            status_code=409, detail="this debit is already justified: undo it first"
        ) from exc
    except Exception as exc:  # total: a driver's own text can quote row values
        _fail_action(exc)


@router.post("/outgoings/{txn_id}/undo")
async def undo_outgoing_justification(
    txn_id: int,
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Take back a justification, on any day. Deletes nothing."""
    _require_accounting_access(current_user)
    try:
        async with db_pool.acquire() as conn:
            return await undo_justification(
                conn, txn_id=txn_id, undone_by=(current_user.get("email") or "unknown").lower()
            )
    except OutgoingError as exc:
        raise _refusal(exc.status, exc) from exc
    except Exception as exc:  # total: a driver's own text can quote row values
        _fail_action(exc)


class PnbpBatchRequest(BaseModel):
    # JSON integers only (A8), as every other id here: a boolean or a string is a 422.
    txn_ids: list[_StrictBigId] = Field(min_length=1, max_length=BATCH_LIMIT)


@router.post("/outgoings/pnbp-batch")
async def justify_pnbp_batch_route(
    payload: PnbpBatchRequest,
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Justify the listed PNBP debits in one go (no case), all or nothing. No cash-out write."""
    _require_accounting_access(current_user)
    try:
        async with db_pool.acquire() as conn:
            return await justify_pnbp_batch(
                conn,
                txn_ids=payload.txn_ids,
                justified_by=(current_user.get("email") or "unknown").lower(),
            )
    except OutgoingError as exc:
        raise _refusal(exc.status, exc) from exc
    except asyncpg.UniqueViolationError as exc:  # a parallel justify won the race
        raise HTTPException(
            status_code=409, detail="a debit is already justified: reload the list"
        ) from exc
    except Exception as exc:  # total: a driver's own text can quote row values
        _fail_action(exc)


@router.post("/outgoings/batches/{batch_id}/undo")
async def undo_outgoing_batch(
    batch_id: uuid.UUID,
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Take back what is still active of a batch, on any day. Deletes nothing."""
    _require_accounting_access(current_user)
    try:
        async with db_pool.acquire() as conn:
            return await undo_batch(
                conn,
                batch_id=batch_id,
                undone_by=(current_user.get("email") or "unknown").lower(),
            )
    except OutgoingError as exc:
        raise _refusal(exc.status, exc) from exc
    except Exception as exc:  # total: a driver's own text can quote row values
        _fail_action(exc)


@router.get("/companies")
async def companies(
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
    month: date | None = None,
    since: date | None = None,
) -> list[dict[str, Any]]:
    """The issuing companies with bank, account and how far their imported statements reach."""
    _require_accounting_access(current_user)
    _one_period(month, since)
    async with db_pool.acquire() as conn:
        return await load_companies(conn, month=month, since=since)


def _wita_now() -> dt.datetime:
    return dt.datetime.now(BUSINESS_TZ)


def _done_day(day: str | None, now: dt.datetime) -> date | None:
    """The WITA day asked for: YYYY-MM-DD, today or earlier. A bad or future day is a plain 400."""
    if day is None:
        return None
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        raise HTTPException(status_code=400, detail="Choose a day as YYYY-MM-DD.")
    try:
        chosen = date.fromisoformat(day)
    except ValueError:
        raise HTTPException(status_code=400, detail="Choose a day as YYYY-MM-DD.") from None
    if chosen > now.astimezone(BUSINESS_TZ).date():
        raise HTTPException(status_code=400, detail="Choose today or an earlier day.")
    return chosen


@router.get("/done-today")
async def done_today(
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
    month: date | None = None,
    since: date | None = None,
    day: str | None = None,
) -> dict[str, Any]:
    """Transfers and cash receipts handled on a WITA day (today unless `day`). Read-only."""
    _require_accounting_access(current_user)
    _one_period(month, since)
    now = _wita_now()
    chosen = _done_day(day, now)
    async with db_pool.acquire() as conn:
        return await load_done_today(conn, now, month=month, since=since, day=chosen)


@router.get("/agent-channel")
async def agent_channel(
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
    month: date | None = None,
    since: date | None = None,
) -> dict[str, Any]:
    """The sales agent's channel: clients, invoices and set-aside totals. Read-only."""
    _require_accounting_access(current_user)
    _one_period(month, since)
    label = (settings.owner_agent_label or "").strip() or None
    team = parse_team_emails(settings.owner_agent_team_emails)
    if label is None or not team:
        return {
            "label": label,
            "configured": False,
            "clients_count": 0,
            "invoices_count": 0,
            "invoices": [],
            "truncated": False,
            "totals": {"invoiced_idr": 0, "paid_idr": 0, "set_aside_count": 0, "set_aside_idr": 0},
        }
    async with db_pool.acquire() as conn:
        body = await load_agent_channel(conn, team=team, month=month, since=since)
    return {"label": label, "configured": True, **body}


# JSON integers only (A8): a boolean, a string or a number with a fraction is a 422.
_StrictId = Annotated[int, Field(strict=True, ge=1, le=2_147_483_647)]
_StrictBigId = Annotated[int, Field(strict=True, ge=1, le=9_223_372_036_854_775_807)]


class LinkRecordedRequest(BaseModel):
    bank_txn_id: _StrictBigId
    practice_id: _StrictId
    invoice_id: _StrictId
    # The answer to the 'payment received' question, which a link asks when it would start a case
    # waiting for its payment and nobody was told of that payment (link_asks_emails on the
    # candidate): True starts the case and sends the emails, False leaves it waiting. Required
    # then; ignored on any other link.
    send_emails: bool | None = Field(default=None, strict=True)


class IgnoreTransactionRequest(BaseModel):
    bank_txn_id: _StrictBigId
    # No length or pattern here on purpose: the framework echoes a constrained value that
    # fails, and the service refuses an unfit reason with fixed text instead.
    reason: str


class SetAsideTransactionRequest(BaseModel):
    bank_txn_id: _StrictBigId
    # Unconstrained here for the same reason as the ignore reason: the service refuses.
    reason: str


class ReopenTransactionRequest(BaseModel):
    bank_txn_id: _StrictBigId


_ACTION_FAILED = "reconciliation action could not be completed"


def _fail_action(exc: Exception) -> NoReturn:
    logger.error("accounting reconciliation action failed (%s)", type(exc).__name__)
    raise HTTPException(status_code=500, detail=_ACTION_FAILED) from None


def _action_json(result: reconcile_service.ActionResult) -> dict[str, Any]:
    return {
        "bank_txn_id": result.bank_txn_id,
        "reconciled_status": result.reconciled_status,
        "reconciliation_log_id": result.reconciliation_log_id,
    }


@router.post("/link-recorded")
async def link_recorded(
    payload: LinkRecordedRequest,
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Link an unmatched credit to a payment its practice already records; it enters the cash-out.

    A case still in sending_invoice starts when the link proves its invoice paid in full; when
    nobody was told of its payment, only with send_emails True, which sends the payment emails."""
    _require_accounting_access(current_user)
    try:
        async with db_pool.acquire() as conn:
            result = await reconcile_service.link_recorded(
                conn,
                bank_txn_id=payload.bank_txn_id,
                practice_id=payload.practice_id,
                invoice_id=payload.invoice_id,
                linked_by=(current_user.get("email") or "unknown").lower(),
                send_emails=payload.send_emails,
            )
    except ReconcileError as exc:
        raise _refusal(422, exc) from exc
    except Exception as exc:  # total: a driver's own text can quote row values
        _fail_action(exc)
    await _invalidate_payment_caches()  # the link can start the case
    return _action_json(result)


@router.post("/ignore-transaction")
async def ignore_transaction(
    payload: IgnoreTransactionRequest,
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Mark an unmatched transfer as not a client payment. Moves no money."""
    _require_accounting_access(current_user)
    try:
        async with db_pool.acquire() as conn:
            result = await reconcile_service.ignore_transaction(
                conn,
                bank_txn_id=payload.bank_txn_id,
                reason=payload.reason,
                ignored_by=(current_user.get("email") or "unknown").lower(),
            )
    except ReconcileError as exc:
        raise _refusal(422, exc) from exc
    except Exception as exc:  # total: a driver's own text can quote row values
        _fail_action(exc)
    return _action_json(result)


@router.post("/set-aside-transaction")
async def set_aside_transaction(
    payload: SetAsideTransactionRequest,
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Put an unmatched or ignored credit in the set-aside place. Moves no money."""
    _require_accounting_access(current_user)
    try:
        async with db_pool.acquire() as conn:
            result = await reconcile_service.set_aside_transaction(
                conn,
                bank_txn_id=payload.bank_txn_id,
                reason=payload.reason,
                set_by=(current_user.get("email") or "unknown").lower(),
            )
    except ReconcileError as exc:
        raise _refusal(422, exc) from exc
    except Exception as exc:  # total: a driver's own text can quote row values
        _fail_action(exc)
    return _action_json(result)


@router.get("/set-aside-label")
async def get_set_aside_label(
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, str | None]:
    """The display label of the set-aside place (the agent), or null when none is configured."""
    _require_accounting_access(current_user)
    return {"label": (settings.owner_agent_label or "").strip() or None}


@router.post("/reopen-transaction")
async def reopen_transaction(
    payload: ReopenTransactionRequest,
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Put a linked, ignored or set-aside transfer back to unmatched. Never reopens a confirmed one."""
    _require_accounting_access(current_user)
    try:
        async with db_pool.acquire() as conn:
            result = await reconcile_service.reopen_transaction(
                conn,
                bank_txn_id=payload.bank_txn_id,
                reopened_by=(current_user.get("email") or "unknown").lower(),
            )
    except ReconcileError as exc:
        raise _refusal(422, exc) from exc
    except Exception as exc:  # total: a driver's own text can quote row values
        _fail_action(exc)
    return _action_json(result)


class UndoConfirmationRequest(BaseModel):
    """The transfer to undo (its newest confirmation) or the confirmation itself (a cash receipt
    has no transfer): exactly one of the two."""

    bank_txn_id: _StrictBigId | None = None
    log_id: _StrictBigId | None = None

    @model_validator(mode="after")
    def _exactly_one(self) -> UndoConfirmationRequest:
        if (self.bank_txn_id is None) == (self.log_id is None):
            raise ValueError("send bank_txn_id or log_id, not both")
        return self


@router.post("/undo-confirmation")
async def undo_confirmation(
    payload: UndoConfirmationRequest,
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Take back a confirmation (a transfer's or a cash receipt's) while nothing changed after it. Sends no email."""
    _require_accounting_access(current_user)
    try:
        async with db_pool.acquire() as conn:
            result = await reconcile_service.undo_confirmation(
                conn,
                **(
                    {"log_id": payload.log_id}
                    if payload.bank_txn_id is None
                    else {"bank_txn_id": payload.bank_txn_id}
                ),
                undone_by=(current_user.get("email") or "unknown").lower(),
            )
    except ReconcileError as exc:
        raise _refusal(422, exc) from exc
    except Exception as exc:  # total: a driver's own text can quote row values
        _fail_action(exc)
    await _invalidate_payment_caches()  # the payment status and the case's progress moved back
    return _action_json(result)


# ── P3: Google Sheets export ────────────────────────────────────────────────

# The service account cannot CREATE a Drive file (no Drive quota): Zero creates
# the target spreadsheet, shares it with the SA email as Editor, and sets its id
# in ACCOUNTING_EXPORT_SHEET_ID. The app only writes into that existing sheet.
EXPORT_SHEET_ID_ENV = "ACCOUNTING_EXPORT_SHEET_ID"
# Which tab to write into. Defaults to "Cashout"; override via env for a fresh
# sheet whose tab is still "Sheet1"/"Foglio1" (no need to rename the tab).
EXPORT_SHEET_TAB_ENV = "ACCOUNTING_EXPORT_SHEET_TAB"
EXPORT_SHEET_TAB_DEFAULT = "Cashout"


def _export_range() -> str:
    """Build the A1 write anchor for the configured tab.

    Tab names with spaces or special chars must be single-quoted in A1 notation
    (e.g. 'Weekly Cashout'!A1); embedded single quotes are doubled per the API.
    """
    tab = (os.environ.get(EXPORT_SHEET_TAB_ENV, "") or EXPORT_SHEET_TAB_DEFAULT).strip()
    if not tab:
        tab = EXPORT_SHEET_TAB_DEFAULT
    safe = tab.replace("'", "''")
    return f"'{safe}'!A1"


def _export_clear_range(export_range: str) -> str:
    """The export's own columns over every row: `'<tab>'!A:<last>`.

    The last column is the one of the final EXPORT_HEADERS entry, so cells the
    export never writes (columns past it, a totals row off to the side) are not
    cleared with it.
    """
    n = len(cashout_service.EXPORT_HEADERS)
    if not 1 <= n <= 26:
        raise ValueError(f"export has {n} columns; the clear range supports 1..26")
    last = chr(ord("A") + n - 1)
    return f"{export_range.rsplit('!', 1)[0]}!A:{last}"


# One page of the export read, and the most rows one export will carry. Past the cap the
# export refuses (422) instead of silently dropping the oldest rows: narrow it by week.
EXPORT_PAGE_SIZE = 1000
EXPORT_MAX_ROWS = 50_000


@router.post("/export-sheet")
async def export_to_sheet(
    week_label: str | None = Query(None, description="Optional week filter"),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """On-demand push of the weekly cashout to Zero's Google Sheet.

    NOT auto-sync (Zero's decision #4): Asya clicks Export. The target sheet is
    pre-created+shared by Zero; we write into it via the existing SheetsService.

    Every row of the selection is exported (read page by page). The tab is
    cleared over the export's own columns (A through the last header, every row)
    before the new matrix is written from A1, so a shorter export never leaves
    the previous export's rows below it; cells outside those columns are kept.
    A write failure AFTER the clear leaves the tab empty until the next Export
    (the data lives in the database).
    """
    _require_accounting_access(current_user)

    spreadsheet_id = os.environ.get(EXPORT_SHEET_ID_ENV, "").strip()
    if not spreadsheet_id:
        raise HTTPException(
            status_code=503,
            detail=(
                f"{EXPORT_SHEET_ID_ENV} is not configured. Zero must create the "
                "Google Sheet, share it with the service-account email as Editor, "
                f"and set {EXPORT_SHEET_ID_ENV}."
            ),
        )

    export_range = _export_range()

    rows: list[dict[str, Any]] = []
    async with db_pool.acquire() as conn:
        while True:
            page = await cashout_service.list_cashout(
                conn,
                week_label=week_label,
                limit=EXPORT_PAGE_SIZE,
                offset=len(rows),
            )
            rows.extend(page)
            if len(rows) > EXPORT_MAX_ROWS:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"Too many rows to export at once (more than {EXPORT_MAX_ROWS}). "
                        "Nothing was written; export one week at a time."
                    ),
                )
            if len(page) < EXPORT_PAGE_SIZE:
                break
    values = cashout_service.build_export_rows(rows)

    try:
        from backend.services.integrations.sheets_service import SheetsService

        svc = SheetsService()
        await svc.clear_range(spreadsheet_id, _export_clear_range(export_range))
        result = await svc.write_range(spreadsheet_id, export_range, values)
    except FileNotFoundError as exc:
        # SA credentials not present in this environment.
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:  # surface the Sheets API failure as 502
        logger.error("accounting export-sheet failed: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=502,
            detail=(
                "Google Sheets write failed. Verify the sheet is shared with the "
                f"service account and the tab {export_range.split('!')[0]} exists "
                f"(override with {EXPORT_SHEET_TAB_ENV}). ({exc})"
            ),
        ) from exc

    # values includes the header row; data rows = len-1.
    return {
        "spreadsheet_id": spreadsheet_id,
        "rows_exported": max(len(values) - 1, 0),
        "updated_cells": result.get("updatedCells", 0),
        "range": export_range,
    }
