"""be-crm-6c / owner decision Q36 (2026-12-15) through the REAL router on the
production-shaped schema (real PostgreSQL).

Two parts, both in PATCH /api/crm/practices/{id}:

(1) A practice that is BOTH paid (payment_status = 'paid' exactly; partial is
    NOT paid) AND invoiced (an invoices row exists) is not invoiced again when
    it reaches sending_invoice from waiting_documents — the admin already has
    the money and the invoice, resending would mail a duplicate. The move
    still succeeds. A paid-but-never-invoiced practice still gets its first
    invoice.
(2) Moving such a practice BACK from sending_invoice to waiting_documents is
    an admin correction: a non-admin owner gets 403 and nothing is written.
    Corrections before payment (unpaid or partial) are unchanged.

P1 non-admin step back, paid + invoiced: 403, status stays, no log row
   -> test_non_admin_step_back_is_refused_pg
P2 admin step back on the same practice: waiting_documents, one log row
   -> test_admin_step_back_is_allowed_pg
P3 the same practice forward again by the admin: sending_invoice, no automation
   -> test_forward_after_admin_step_back_does_not_resend_pg
P4 the correction before payment end to end: unpaid + invoice, the owner steps
   back (200) and forward sends exactly once
   -> test_correction_before_payment_still_resends_pg
P5 a payment undone (payment_status back to 'unpaid', what reconcile's undo
   does): the owner steps back and the forward move sends
   -> test_undone_payment_steps_back_and_resends_pg
P6 paid, never invoiced, waiting_documents -> sending_invoice: the first
   invoice still goes out
   -> test_paid_without_invoice_gets_its_first_invoice_pg
P7 partial + invoice: the step back is allowed and the forward move sends
   (partial is NOT paid)
   -> test_partial_is_not_paid_step_back_and_resend_pg

Requires the mandate-owned disposable PostgreSQL; skipped otherwise.
Synthetic data only.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import asyncpg
import pytest
from fastapi import HTTPException

from backend.app.routers import crm_practices
from backend.app.routers.crm_practices import PracticeUpdate
from backend.services.crm import waiting_documents_service
from backend.tests.db.test_invoice_company_production_shape_pg import (  # noqa: F401
    USER,
    client,
    create,
    pool,
)

pytestmark = pytest.mark.integration

OWNER = {"email": "synthetic.owner@example.invalid", "role": "consultant"}

FORBIDDEN = "Only an admin can move a paid and invoiced practice back to Documents."


@pytest.fixture(autouse=True)
def invoice_automation_double(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Doubles the background automation (Drive, mail) and records whether it spawned."""
    service = MagicMock()
    service.trigger_on_sending_invoice = AsyncMock(return_value={"success": True})
    # the router spawns run_automatic_invoice (crm_practices.py): a plain MagicMock result would
    # make spawn() raise TypeError and the PATCH answer 500
    service.run_automatic_invoice = AsyncMock(return_value={"success": True})
    monkeypatch.setattr(crm_practices, "InvoiceAutomationService", lambda _pool: service)
    return service


@pytest.fixture(autouse=True)
def waiting_documents_double(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Doubles the document request that every step into Documents starts.

    The real service posts to the production e-mail endpoint by default, so it must
    never start from a test. The router imports the class inside the route, hence the
    patch on its own module.
    """
    service = AsyncMock()
    factory = MagicMock(return_value=service)
    monkeypatch.setattr(waiting_documents_service, "WaitingDocumentsService", factory)
    return factory


async def roster(pool: asyncpg.Pool) -> None:
    await pool.execute(
        "INSERT INTO team_members (email, active, role) VALUES ($1, true, $2)",
        OWNER["email"],
        OWNER["role"],
    )


async def settled_practice(
    pool: asyncpg.Pool,
    payment_status: str,
    *,
    invoiced: bool,
    status: str = "sending_invoice",
) -> int:
    """A practice in the requested state owned by the non-admin OWNER, with or
    without its invoices row."""
    await roster(pool)
    person = await client(pool)
    practice = await create(
        pool, person, user=OWNER, assigned_to=OWNER["email"], quoted_price=750000
    )
    await pool.execute(
        "UPDATE practices SET status = $1, payment_status = $2 WHERE id = $3",
        status,
        payment_status,
        practice.id,
    )
    if invoiced:
        await pool.execute(
            "INSERT INTO invoices (practice_id, client_id, invoice_number)"
            " VALUES ($1, $2, 'INV-SYNTH-Q36')",
            practice.id,
            person,
        )
    return practice.id


async def move(pool: asyncpg.Pool, practice_id: int, status: str, user: dict) -> dict:
    return await crm_practices.update_practice(
        request=None,
        practice_id=practice_id,
        updates=PracticeUpdate(status=status),
        db_pool=pool,
        current_user=user,
    )


async def log_count(pool: asyncpg.Pool, practice_id: int) -> int:
    return await pool.fetchval(
        "SELECT count(*) FROM practice_status_log WHERE practice_id = $1", practice_id
    )


@pytest.mark.asyncio
async def test_non_admin_step_back_is_refused_pg(
    pool: asyncpg.Pool,
    invoice_automation_double: MagicMock,
    waiting_documents_double: MagicMock,
) -> None:
    practice = await settled_practice(pool, "paid", invoiced=True)
    before = await log_count(pool, practice)
    with pytest.raises(HTTPException) as exc_info:
        await move(pool, practice, "waiting_documents", OWNER)
    assert exc_info.value.status_code == 403
    assert exc_info.value.detail == FORBIDDEN
    assert await pool.fetchval("SELECT status FROM practices WHERE id=$1", practice) == (
        "sending_invoice"
    )
    assert await log_count(pool, practice) == before
    invoice_automation_double.run_automatic_invoice.assert_not_called()
    waiting_documents_double.assert_not_called()


@pytest.mark.asyncio
async def test_admin_step_back_is_allowed_pg(
    pool: asyncpg.Pool,
    invoice_automation_double: MagicMock,
    waiting_documents_double: MagicMock,
) -> None:
    practice = await settled_practice(pool, "paid", invoiced=True)
    before = await log_count(pool, practice)
    out = await move(pool, practice, "waiting_documents", USER)
    assert out["status"] == "waiting_documents"
    assert await pool.fetchval("SELECT status FROM practices WHERE id=$1", practice) == (
        "waiting_documents"
    )
    assert await log_count(pool, practice) == before + 1
    invoice_automation_double.run_automatic_invoice.assert_not_called()
    waiting_documents_double.assert_called_once()
    waiting_documents_double.return_value.trigger_on_waiting_documents.assert_called_once()


@pytest.mark.asyncio
async def test_forward_after_admin_step_back_does_not_resend_pg(
    pool: asyncpg.Pool, invoice_automation_double: MagicMock
) -> None:
    practice = await settled_practice(pool, "paid", invoiced=True)
    await move(pool, practice, "waiting_documents", USER)
    out = await move(pool, practice, "sending_invoice", USER)
    assert out["status"] == "sending_invoice"
    assert await pool.fetchval("SELECT status FROM practices WHERE id=$1", practice) == (
        "sending_invoice"
    )
    invoice_automation_double.run_automatic_invoice.assert_not_called()
    invoice_automation_double.trigger_on_sending_invoice.assert_not_called()


@pytest.mark.asyncio
async def test_correction_before_payment_still_resends_pg(
    pool: asyncpg.Pool, invoice_automation_double: MagicMock
) -> None:
    """Unpaid with an invoices row: the correction before payment is unchanged."""
    practice = await settled_practice(pool, "unpaid", invoiced=True)
    out = await move(pool, practice, "waiting_documents", OWNER)
    assert out["status"] == "waiting_documents"
    out = await move(pool, practice, "sending_invoice", OWNER)
    assert out["status"] == "sending_invoice"
    invoice_automation_double.run_automatic_invoice.assert_called_once_with(
        practice_id=practice, triggered_by=OWNER["email"]
    )


@pytest.mark.asyncio
async def test_undone_payment_steps_back_and_resends_pg(
    pool: asyncpg.Pool, invoice_automation_double: MagicMock
) -> None:
    """reconcile's undo of a payment sets payment_status back to 'unpaid' by SQL:
    the practice is a pre-payment correction again, in both parts."""
    practice = await settled_practice(pool, "paid", invoiced=True)
    await pool.execute("UPDATE practices SET payment_status = 'unpaid' WHERE id = $1", practice)
    out = await move(pool, practice, "waiting_documents", OWNER)
    assert out["status"] == "waiting_documents"
    out = await move(pool, practice, "sending_invoice", OWNER)
    assert out["status"] == "sending_invoice"
    invoice_automation_double.run_automatic_invoice.assert_called_once_with(
        practice_id=practice, triggered_by=OWNER["email"]
    )


@pytest.mark.asyncio
async def test_paid_without_invoice_gets_its_first_invoice_pg(
    pool: asyncpg.Pool, invoice_automation_double: MagicMock
) -> None:
    """A practice paid and never invoiced: its first invoice must go out."""
    practice = await settled_practice(pool, "paid", invoiced=False, status="waiting_documents")
    out = await move(pool, practice, "sending_invoice", OWNER)
    assert out["status"] == "sending_invoice"
    invoice_automation_double.run_automatic_invoice.assert_called_once_with(
        practice_id=practice, triggered_by=OWNER["email"]
    )


@pytest.mark.asyncio
async def test_partial_is_not_paid_step_back_and_resend_pg(
    pool: asyncpg.Pool, invoice_automation_double: MagicMock
) -> None:
    """Partial is NOT paid: both doors stay open."""
    practice = await settled_practice(pool, "partial", invoiced=True)
    out = await move(pool, practice, "waiting_documents", OWNER)
    assert out["status"] == "waiting_documents"
    out = await move(pool, practice, "sending_invoice", OWNER)
    assert out["status"] == "sending_invoice"
    invoice_automation_double.run_automatic_invoice.assert_called_once_with(
        practice_id=practice, triggered_by=OWNER["email"]
    )
