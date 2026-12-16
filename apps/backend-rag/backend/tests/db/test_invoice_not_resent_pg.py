"""be-crm-6 / owner decision Q21 (2026-12-15) through the REAL router (production-shaped schema).

A move BACK from 'on_process' into 'sending_invoice' spawns no invoice automation (PDF,
e-mail) when the practice is already paid (payment_status = 'paid') or an invoices row
exists for it; the transition still succeeds. From 'waiting_documents' the automation
runs for the first invoice, or for a corrected one after a step back; it stays silent only
when the practice is both paid and invoiced (Q36, test_paid_invoiced_back_to_documents_pg).

P1 on_process -> sending_invoice, payment_status 'paid', no invoices row: NOT spawned,
   status still moves -> test_paid_practice_is_not_reinvoiced_pg
P2 on_process -> sending_invoice, unpaid, with an invoices row: NOT spawned, status
   still moves -> test_practice_with_an_existing_invoice_is_not_reinvoiced_pg
P3 waiting_documents -> sending_invoice, unpaid, no invoices row: spawned exactly once
   -> test_a_first_move_still_spawns_the_automation_pg
P4 waiting_documents -> sending_invoice, unpaid, WITH an invoices row: spawned exactly once
   -> test_a_corrected_invoice_is_still_sent_after_a_step_back_pg

Requires the mandate-owned disposable PostgreSQL; skipped otherwise. Synthetic data only.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import asyncpg
import pytest

from backend.app.routers import crm_practices
from backend.app.routers.crm_practices import PracticeUpdate
from backend.tests.db.test_invoice_company_production_shape_pg import (  # noqa: F401
    USER,
    client,
    create,
    pool,
)

pytestmark = pytest.mark.integration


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


async def priced_practice(pool: asyncpg.Pool, person: int, status: str, payment_status: str) -> int:
    """A practice with a Quoted Price (the gate) in the requested state."""
    created = await create(pool, person)
    await pool.execute(
        "UPDATE practices SET status = $1, payment_status = $2, quoted_price = 750000"
        " WHERE id = $3",
        status,
        payment_status,
        created.id,
    )
    return created.id


async def patch(pool: asyncpg.Pool, practice_id: int) -> dict:
    return await crm_practices.update_practice(
        request=None,
        practice_id=practice_id,
        updates=PracticeUpdate(status="sending_invoice"),
        db_pool=pool,
        current_user=USER,
    )


@pytest.mark.asyncio
async def test_paid_practice_is_not_reinvoiced_pg(
    pool: asyncpg.Pool, invoice_automation_double: MagicMock
) -> None:
    practice = await priced_practice(pool, await client(pool), "on_process", "paid")
    out = await patch(pool, practice)
    assert out["status"] == "sending_invoice"
    assert await pool.fetchval("SELECT status FROM practices WHERE id=$1", practice) == (
        "sending_invoice"
    )
    invoice_automation_double.run_automatic_invoice.assert_not_called()
    invoice_automation_double.trigger_on_sending_invoice.assert_not_called()


@pytest.mark.asyncio
async def test_practice_with_an_existing_invoice_is_not_reinvoiced_pg(
    pool: asyncpg.Pool, invoice_automation_double: MagicMock
) -> None:
    practice = await priced_practice(pool, await client(pool), "on_process", "unpaid")
    await pool.execute(
        "INSERT INTO invoices (practice_id, client_id, invoice_number)"
        " VALUES ($1, $2, 'INV-SYNTH-1')",
        practice,
        await pool.fetchval("SELECT client_id FROM practices WHERE id=$1", practice),
    )
    out = await patch(pool, practice)
    assert out["status"] == "sending_invoice"
    invoice_automation_double.run_automatic_invoice.assert_not_called()
    invoice_automation_double.trigger_on_sending_invoice.assert_not_called()


@pytest.mark.asyncio
async def test_a_first_move_still_spawns_the_automation_pg(
    pool: asyncpg.Pool, invoice_automation_double: MagicMock
) -> None:
    practice = await priced_practice(pool, await client(pool), "waiting_documents", "unpaid")
    out = await patch(pool, practice)
    assert out["status"] == "sending_invoice"
    invoice_automation_double.run_automatic_invoice.assert_called_once_with(
        practice_id=practice, triggered_by=USER["email"]
    )
    invoice_automation_double.trigger_on_sending_invoice.assert_not_called()


@pytest.mark.asyncio
async def test_a_corrected_invoice_is_still_sent_after_a_step_back_pg(
    pool: asyncpg.Pool, invoice_automation_double: MagicMock
) -> None:
    person = await client(pool)
    practice = await priced_practice(pool, person, "waiting_documents", "unpaid")
    await pool.execute(
        "INSERT INTO invoices (practice_id, client_id, invoice_number)"
        " VALUES ($1, $2, 'INV-SYNTH-2')",
        practice,
        person,
    )
    out = await patch(pool, practice)
    assert out["status"] == "sending_invoice"
    invoice_automation_double.run_automatic_invoice.assert_called_once_with(
        practice_id=practice, triggered_by=USER["email"]
    )
