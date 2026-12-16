"""The paid-and-invoiced refusal of POST /regenerate-invoice on the production-shaped
schema (real PostgreSQL): the EXISTS on invoices runs against a real invoices row.
Requires the disposable test database; skipped otherwise. Synthetic data only."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from backend.app.routers import crm_practices
from backend.tests.db.test_paid_invoiced_back_to_documents_pg import (  # noqa: F401
    OWNER,
    client,
    create,
    pool,
    settled_practice,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def service(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    double = MagicMock()
    double.regenerate_invoice = AsyncMock(
        return_value={"success": True, "invoice_number": "INV-SYNTHETIC"}
    )
    monkeypatch.setattr(crm_practices, "InvoiceAutomationService", lambda _pool: double)
    return double


async def _regenerate(pool, practice_id: int) -> dict:
    return await crm_practices.regenerate_invoice(
        request=None, practice_id=practice_id, db_pool=pool, current_user=OWNER
    )


@pytest.mark.asyncio
async def test_paid_with_an_invoices_row_is_refused_pg(pool, service) -> None:
    practice_id = await settled_practice(pool, "paid", invoiced=True)
    with pytest.raises(HTTPException) as caught:
        await _regenerate(pool, practice_id)
    assert caught.value.status_code == 409
    service.regenerate_invoice.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("payment_status", "invoiced"),
    [("paid", False), ("partial", True), ("unpaid", True)],
)
async def test_the_other_cases_still_send_pg(pool, service, payment_status, invoiced) -> None:
    practice_id = await settled_practice(pool, payment_status, invoiced=invoiced)
    result = await _regenerate(pool, practice_id)
    assert result["success"] is True
    service.regenerate_invoice.assert_awaited_once()
