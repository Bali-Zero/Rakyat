"""POST /regenerate-invoice refuses a practice that is paid AND already invoiced.

The route mails the invoice to the client again, so a practice that is paid
(payment_status 'paid' only, never the amount) and already has an invoices row gets
409 and nothing is sent. Paid without an invoice row, unpaid and partial still send.
The 404, 403 and 400 answers come first. Database and mail are mocked; synthetic data.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.app.routers import crm_practices
from backend.tests.unit.routers.test_crm_practices_pph import TAX_LEAD, _client

URL = "/api/crm/practices/7/regenerate-invoice"
REFUSED = "This practice is already paid and invoiced. The invoice was not sent again."


def _row(**over: Any) -> dict[str, Any]:
    row = {
        "status": "sending_invoice",
        "assigned_to": TAX_LEAD["email"],
        "payment_status": "unpaid",
    }
    row.update(over)
    return row


def _post_regenerate(conn: MagicMock, pool: MagicMock, row: dict | None, invoiced: bool):
    conn.fetchrow = AsyncMock(return_value=row)
    conn.fetchval = AsyncMock(return_value=invoiced)
    service = MagicMock()
    service.regenerate_invoice = AsyncMock(
        return_value={"success": True, "invoice_number": "INV-SYNTHETIC"}
    )
    with patch.object(crm_practices, "InvoiceAutomationService", return_value=service):
        response = _client(pool, TAX_LEAD).post(URL)
    return response, service


def test_paid_and_invoiced_is_refused_and_nothing_is_sent(mock_db_pool, mock_db_conn):
    response, service = _post_regenerate(
        mock_db_conn, mock_db_pool, _row(payment_status="paid"), invoiced=True
    )
    assert response.status_code == 409, response.text
    assert response.json()["detail"] == REFUSED
    service.regenerate_invoice.assert_not_awaited()


def test_paid_without_an_invoice_row_still_sends_the_first_invoice(mock_db_pool, mock_db_conn):
    response, service = _post_regenerate(
        mock_db_conn, mock_db_pool, _row(payment_status="paid"), invoiced=False
    )
    assert response.status_code == 200, response.text
    service.regenerate_invoice.assert_awaited_once()


@pytest.mark.parametrize("payment_status", ["unpaid", "partial", None])
def test_not_paid_with_an_invoice_row_still_resends(mock_db_pool, mock_db_conn, payment_status):
    response, service = _post_regenerate(
        mock_db_conn, mock_db_pool, _row(payment_status=payment_status), invoiced=True
    )
    assert response.status_code == 200, response.text
    service.regenerate_invoice.assert_awaited_once()
    # the invoices table is not even asked about a practice that is not paid
    mock_db_conn.fetchval.assert_not_awaited()


def test_wrong_status_answers_400_before_the_payment_guard(mock_db_pool, mock_db_conn):
    response, service = _post_regenerate(
        mock_db_conn, mock_db_pool, _row(status="on_process", payment_status="paid"), invoiced=True
    )
    assert response.status_code == 400, response.text
    service.regenerate_invoice.assert_not_awaited()
    mock_db_conn.fetchval.assert_not_awaited()


def test_practice_not_visible_answers_404_and_reveals_no_payment_state(mock_db_pool, mock_db_conn):
    response, service = _post_regenerate(mock_db_conn, mock_db_pool, None, invoiced=True)
    assert response.status_code == 404, response.text
    assert "paid" not in response.text
    service.regenerate_invoice.assert_not_awaited()
    mock_db_conn.fetchval.assert_not_awaited()


def test_not_the_owner_answers_403_before_the_payment_guard(mock_db_pool, mock_db_conn):
    response, service = _post_regenerate(
        mock_db_conn,
        mock_db_pool,
        _row(
            payment_status="paid",
            assigned_to="someone.else@example.test",
            created_by="x@example.test",
        ),
        invoiced=True,
    )
    assert response.status_code == 403, response.text
    service.regenerate_invoice.assert_not_awaited()
    mock_db_conn.fetchval.assert_not_awaited()


def test_paid_amount_is_not_what_decides(mock_db_pool, mock_db_conn):
    """A row whose paid_amount covers the price but whose payment_status is not 'paid' still sends."""
    response, service = _post_regenerate(
        mock_db_conn,
        mock_db_pool,
        _row(payment_status="partial", paid_amount=10**9, actual_price=1),
        invoiced=True,
    )
    assert response.status_code == 200, response.text
    service.regenerate_invoice.assert_awaited_once()
