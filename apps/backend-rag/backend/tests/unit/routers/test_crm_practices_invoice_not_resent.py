"""be-crm-6 / decision Q21 (2026-12-15): moving a practice back from on_process to
invoice sending does not send the invoice again.

"Already paid" = payment_status = 'paid'; "the invoice exists" = any invoices row
for the practice. With either, the transition still succeeds but the invoice
automation is not spawned. From waiting_documents it runs unless the practice is both
paid and invoiced (Q36, test_crm_practices_paid_invoiced_gate). Database fully mocked;
synthetic data only.

Spec rows (behaviour -> test):
S1 on_process -> sending_invoice, payment_status 'paid', no invoice row: the
   automation is NOT started, the status still updates
   -> test_paid_practice_moving_back_to_invoice_is_not_reinvoiced
S2 on_process -> sending_invoice, unpaid, an invoices row exists: NOT started
   -> test_unpaid_practice_with_an_existing_invoice_is_not_reinvoiced
S3 waiting_documents -> sending_invoice, first invoice, paid in advance, or a
   corrected invoice: started exactly once
   -> test_from_waiting_documents_the_automation_always_starts
S4 on_process -> sending_invoice, unpaid, no invoice: started
   -> test_unpaid_practice_without_an_invoice_is_invoiced
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.app.routers import crm_practices
from backend.tests.unit.routers.test_crm_practices_pph import (
    TAX_LEAD,
    _old_row,
    _patch,
    _updated_row,
)


def _ran(conn: MagicMock, statement: str) -> bool:
    return any(statement in call.args[0] for call in conn.fetchrow.await_args_list)


def _locked_row(**overrides: Any) -> dict[str, Any]:
    row = {
        "status": "on_process",
        "quoted_price": Decimal("2500000"),
        "discount_amount": None,
    }
    return {**row, **overrides}


def _automation_double() -> MagicMock:
    service = MagicMock()
    service.run_automatic_invoice = MagicMock(return_value={"success": True})
    return service


def test_paid_practice_moving_back_to_invoice_is_not_reinvoiced(mock_db_pool, mock_db_conn):
    mock_db_conn.fetchrow = AsyncMock(
        side_effect=[
            _old_row(TAX_LEAD["email"], status="on_process"),
            _locked_row(status="on_process"),
            # UPDATE ... RETURNING * carries payment_status
            _updated_row(status="sending_invoice", payment_status="paid"),
        ]
    )
    mock_db_conn.fetchval = AsyncMock(return_value=False)  # no invoices row
    service = _automation_double()
    with patch.object(crm_practices, "InvoiceAutomationService", return_value=service):
        response = _patch(mock_db_pool, TAX_LEAD, {"status": "sending_invoice"})
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "sending_invoice"
    assert _ran(mock_db_conn, "UPDATE practices")
    service.run_automatic_invoice.assert_not_called()


def test_unpaid_practice_with_an_existing_invoice_is_not_reinvoiced(mock_db_pool, mock_db_conn):
    mock_db_conn.fetchrow = AsyncMock(
        side_effect=[
            _old_row(TAX_LEAD["email"], status="on_process"),
            _locked_row(status="on_process"),
            _updated_row(status="sending_invoice", payment_status="unpaid"),
        ]
    )
    mock_db_conn.fetchval = AsyncMock(return_value=True)  # an invoices row
    service = _automation_double()
    with patch.object(crm_practices, "InvoiceAutomationService", return_value=service):
        response = _patch(mock_db_pool, TAX_LEAD, {"status": "sending_invoice"})
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "sending_invoice"
    assert _ran(mock_db_conn, "UPDATE practices")
    service.run_automatic_invoice.assert_not_called()
    fetchval_queries = [call.args[0] for call in mock_db_conn.fetchval.await_args_list]
    assert any("FROM invoices" in query for query in fetchval_queries)


@pytest.mark.parametrize(
    ("payment_status", "invoice_exists"),
    [
        ("unpaid", False),  # the first invoice
        ("paid", False),  # the first invoice of a client who paid in advance
        ("unpaid", True),  # a corrected invoice after a step back to waiting_documents
    ],
)
def test_from_waiting_documents_the_automation_always_starts(
    mock_db_pool, mock_db_conn, payment_status, invoice_exists
):
    mock_db_conn.fetchrow = AsyncMock(
        side_effect=[
            _old_row(TAX_LEAD["email"], status="waiting_documents"),
            _locked_row(status="waiting_documents"),
            _updated_row(status="sending_invoice", payment_status=payment_status),
        ]
    )
    mock_db_conn.fetchval = AsyncMock(return_value=invoice_exists)
    service = _automation_double()
    with patch.object(crm_practices, "InvoiceAutomationService", return_value=service):
        response = _patch(mock_db_pool, TAX_LEAD, {"status": "sending_invoice"})
    assert response.status_code == 200, response.text
    service.run_automatic_invoice.assert_called_once_with(
        practice_id=7, triggered_by=TAX_LEAD["email"]
    )


def test_unpaid_practice_without_an_invoice_is_invoiced(mock_db_pool, mock_db_conn):
    mock_db_conn.fetchrow = AsyncMock(
        side_effect=[
            _old_row(TAX_LEAD["email"], status="on_process"),
            _locked_row(status="on_process"),
            _updated_row(status="sending_invoice", payment_status="unpaid"),
        ]
    )
    mock_db_conn.fetchval = AsyncMock(return_value=False)  # no invoices row
    service = _automation_double()
    with patch.object(crm_practices, "InvoiceAutomationService", return_value=service):
        response = _patch(mock_db_pool, TAX_LEAD, {"status": "sending_invoice"})
    assert response.status_code == 200, response.text
    service.run_automatic_invoice.assert_called_once_with(
        practice_id=7, triggered_by=TAX_LEAD["email"]
    )
