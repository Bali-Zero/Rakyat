"""be-crm-6c / decision Q36 (2026-12-15): a paid AND invoiced practice is not
re-invoiced through Documents, and only an admin sends it back there.

"Paid" is payment_status = 'paid' exactly (partial is NOT paid); "invoiced" is
an invoices row for the practice. Two parts, both in PATCH
/api/crm/practices/{id}:

PART 1 — waiting_documents -> sending_invoice: the invoice automation stays
   silent when the practice is BOTH paid and invoiced (the admin already has
   the money and the invoice; resending would mail a duplicate). The move
   itself still succeeds. A paid-but-never-invoiced practice still gets its
   first invoice; an unpaid one gets its invoice or a corrected one. The
   on_process origin keeps its Q21 rule (paid OR invoiced) byte for byte.

PART 2 — sending_invoice -> waiting_documents: a non-admin owner stepping a
   paid AND invoiced practice back to Documents gets 403; an admin passes.
   Corrections before payment are unchanged (unpaid or partial, the owner
   steps back freely).

Spec rows (behaviour -> test):
G1 waiting_documents -> sending_invoice, paid + invoiced: NOT started
   -> test_paid_and_invoiced_from_documents_is_not_reinvoiced
G2 waiting_documents -> sending_invoice, paid, no invoice: started once
   (the first invoice of a client who paid in advance)
   -> test_paid_without_invoice_from_documents_gets_its_first_invoice
G3 waiting_documents -> sending_invoice, unpaid + invoiced: started once
   (a corrected invoice)
   -> test_unpaid_with_invoice_from_documents_is_reinvoiced
G4 waiting_documents -> sending_invoice, partial + invoiced: started once
   (partial is NOT paid)
   -> test_partial_with_invoice_from_documents_is_reinvoiced
G5 waiting_documents -> sending_invoice, unpaid, no invoice: started once
   -> test_unpaid_without_invoice_from_documents_is_invoiced
G6 on_process -> sending_invoice keeps the Q21 OR rule: paid blocks, an
   invoices row blocks, neither starts
   -> test_on_process_rule_is_unchanged
G7 sending_invoice -> waiting_documents, non-admin owner, paid + invoiced:
   403, no UPDATE, no status activity
   -> test_non_admin_cannot_step_paid_and_invoiced_back_to_documents
G8 the same move by an admin: 200
   -> test_admin_steps_paid_and_invoiced_back_to_documents
G9-G11 the correction before payment is kept: unpaid + invoiced, partial +
   invoiced, paid + not invoiced all pass for a non-admin
   -> test_corrections_before_payment_are_unchanged
G12 only the step back to Documents is gated: on_process (the accounting
   409), cancelled and a notes edit with no status are untouched
   -> test_only_the_step_back_to_documents_is_gated
G13 a non-owner non-admin keeps the ownership 403, which fires first
   -> test_non_owner_non_admin_keeps_the_ownership_403

Database fully mocked; synthetic data only.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.app.routers import crm_practices

OWNER = {"id": "u-own", "email": "process.owner@example.test", "role": "consultant"}
ADMIN = {"id": "u-adm", "email": "crm.admin@example.test", "role": "admin"}
STRANGER = {"id": "u-str", "email": "stranger@example.test", "role": "consultant"}

FORBIDDEN = "Only an admin can move a paid and invoiced practice back to Documents."


def _client(pool: MagicMock, user: dict[str, Any]):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.app.dependencies import get_current_user, get_database_pool

    app = FastAPI()
    app.include_router(crm_practices.router)
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_database_pool] = lambda: pool
    return TestClient(app)


def _old_row(owner: str, **overrides: Any) -> dict[str, Any]:
    """The early old-row read, which now also carries payment_status."""
    row = {
        "status": "sending_invoice",
        "client_id": 42,
        "client_visible": True,
        "created_by": owner,
        "assigned_to": owner,
        "start_date": None,
        "completion_date": None,
        "discount_amount": None,
        "metadata": {},
        "quoted_price": Decimal("2500000"),
        "actual_price": None,
        "payment_status": "paid",
        "client_lead": owner,
        "practice_type_code": "tax_monthly",
    }
    return {**row, **overrides}


def _locked_row(**overrides: Any) -> dict[str, Any]:
    row = {
        "status": "sending_invoice",
        "quoted_price": Decimal("2500000"),
        "discount_amount": None,
    }
    return {**row, **overrides}


def _updated_row(**overrides: Any) -> dict[str, Any]:
    row = {
        "id": 7,
        "status": "sending_invoice",
        "client_id": 42,
        "client_visible": True,
        "practice_type_id": 10,
        "practice_type_code": "tax_monthly",
        "practice_type_name": "Synthetic Monthly Tax",
        "invoice_company_id": None,
    }
    return {**row, **overrides}


def _automation_double() -> MagicMock:
    service = MagicMock()
    service.run_automatic_invoice = MagicMock(return_value={"success": True})
    return service


def _patch(pool: MagicMock, user: dict[str, Any], body: dict[str, Any]):
    with (
        patch.object(crm_practices, "invalidate_cache", new=AsyncMock()),
        patch.object(crm_practices, "spawn", new=MagicMock()),
    ):
        return _client(pool, user).patch("/api/crm/practices/7", json=body)


def _ran(conn: MagicMock, statement: str) -> bool:
    return any(statement in call.args[0] for call in conn.fetchrow.await_args_list)


# ---------------------------------------------------------------------------
# PART 1 — waiting_documents -> sending_invoice, the paid AND invoiced guard
# ---------------------------------------------------------------------------


def test_paid_and_invoiced_from_documents_is_not_reinvoiced(mock_db_pool, mock_db_conn):
    mock_db_conn.fetchrow = AsyncMock(
        side_effect=[
            _old_row(OWNER["email"], status="waiting_documents", payment_status="paid"),
            _locked_row(status="waiting_documents"),
            _updated_row(status="sending_invoice", payment_status="paid"),
        ]
    )
    mock_db_conn.fetchval = AsyncMock(return_value=True)  # an invoices row
    service = _automation_double()
    with patch.object(crm_practices, "InvoiceAutomationService", return_value=service):
        response = _patch(mock_db_pool, OWNER, {"status": "sending_invoice"})
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "sending_invoice"
    assert _ran(mock_db_conn, "UPDATE practices")
    service.run_automatic_invoice.assert_not_called()


def test_paid_without_invoice_from_documents_gets_its_first_invoice(mock_db_pool, mock_db_conn):
    mock_db_conn.fetchrow = AsyncMock(
        side_effect=[
            _old_row(OWNER["email"], status="waiting_documents", payment_status="paid"),
            _locked_row(status="waiting_documents"),
            _updated_row(status="sending_invoice", payment_status="paid"),
        ]
    )
    mock_db_conn.fetchval = AsyncMock(return_value=False)  # no invoices row
    service = _automation_double()
    with patch.object(crm_practices, "InvoiceAutomationService", return_value=service):
        response = _patch(mock_db_pool, OWNER, {"status": "sending_invoice"})
    assert response.status_code == 200, response.text
    service.run_automatic_invoice.assert_called_once_with(
        practice_id=7, triggered_by=OWNER["email"]
    )


def test_unpaid_with_invoice_from_documents_is_reinvoiced(mock_db_pool, mock_db_conn):
    mock_db_conn.fetchrow = AsyncMock(
        side_effect=[
            _old_row(
                OWNER["email"],
                status="waiting_documents",
                payment_status="unpaid",
            ),
            _locked_row(status="waiting_documents"),
            _updated_row(status="sending_invoice", payment_status="unpaid"),
        ]
    )
    mock_db_conn.fetchval = AsyncMock(return_value=True)  # an invoices row
    service = _automation_double()
    with patch.object(crm_practices, "InvoiceAutomationService", return_value=service):
        response = _patch(mock_db_pool, OWNER, {"status": "sending_invoice"})
    assert response.status_code == 200, response.text
    service.run_automatic_invoice.assert_called_once_with(
        practice_id=7, triggered_by=OWNER["email"]
    )


def test_partial_with_invoice_from_documents_is_reinvoiced(mock_db_pool, mock_db_conn):
    """partial is NOT paid (Q36): the automation runs like today."""
    mock_db_conn.fetchrow = AsyncMock(
        side_effect=[
            _old_row(
                OWNER["email"],
                status="waiting_documents",
                payment_status="partial",
            ),
            _locked_row(status="waiting_documents"),
            _updated_row(status="sending_invoice", payment_status="partial"),
        ]
    )
    mock_db_conn.fetchval = AsyncMock(return_value=True)  # an invoices row
    service = _automation_double()
    with patch.object(crm_practices, "InvoiceAutomationService", return_value=service):
        response = _patch(mock_db_pool, OWNER, {"status": "sending_invoice"})
    assert response.status_code == 200, response.text
    service.run_automatic_invoice.assert_called_once_with(
        practice_id=7, triggered_by=OWNER["email"]
    )


def test_unpaid_without_invoice_from_documents_is_invoiced(mock_db_pool, mock_db_conn):
    mock_db_conn.fetchrow = AsyncMock(
        side_effect=[
            _old_row(
                OWNER["email"],
                status="waiting_documents",
                payment_status="unpaid",
            ),
            _locked_row(status="waiting_documents"),
            _updated_row(status="sending_invoice", payment_status="unpaid"),
        ]
    )
    mock_db_conn.fetchval = AsyncMock(return_value=False)  # no invoices row
    service = _automation_double()
    with patch.object(crm_practices, "InvoiceAutomationService", return_value=service):
        response = _patch(mock_db_pool, OWNER, {"status": "sending_invoice"})
    assert response.status_code == 200, response.text
    service.run_automatic_invoice.assert_called_once_with(
        practice_id=7, triggered_by=OWNER["email"]
    )


@pytest.mark.parametrize(
    ("payment_status", "invoice_exists", "expect_send"),
    [
        ("paid", False, False),  # Q21: paid blocks the resend from on_process
        ("unpaid", True, False),  # Q21: an existing invoice blocks it
        ("unpaid", False, True),  # neither: the invoice goes out
    ],
)
def test_on_process_rule_is_unchanged(
    mock_db_pool, mock_db_conn, payment_status, invoice_exists, expect_send
):
    mock_db_conn.fetchrow = AsyncMock(
        side_effect=[
            _old_row(OWNER["email"], status="on_process", payment_status=payment_status),
            _locked_row(status="on_process"),
            _updated_row(status="sending_invoice", payment_status=payment_status),
        ]
    )
    mock_db_conn.fetchval = AsyncMock(return_value=invoice_exists)
    service = _automation_double()
    with patch.object(crm_practices, "InvoiceAutomationService", return_value=service):
        response = _patch(mock_db_pool, OWNER, {"status": "sending_invoice"})
    assert response.status_code == 200, response.text
    if expect_send:
        service.run_automatic_invoice.assert_called_once_with(
            practice_id=7, triggered_by=OWNER["email"]
        )
    else:
        service.run_automatic_invoice.assert_not_called()


# ---------------------------------------------------------------------------
# PART 2 — sending_invoice -> waiting_documents, the admin-only step back
# ---------------------------------------------------------------------------


def test_non_admin_cannot_step_paid_and_invoiced_back_to_documents(mock_db_pool, mock_db_conn):
    mock_db_conn.fetchrow = AsyncMock(
        side_effect=[
            _old_row(OWNER["email"], status="sending_invoice", payment_status="paid"),
        ]
    )
    service = _automation_double()
    with patch.object(crm_practices, "InvoiceAutomationService", return_value=service):
        mock_db_conn.fetchval = AsyncMock(return_value=True)  # invoices row
        response = _patch(mock_db_pool, OWNER, {"status": "waiting_documents"})
    assert response.status_code == 403, response.text
    assert response.json()["detail"] == FORBIDDEN
    assert not _ran(mock_db_conn, "UPDATE practices")
    # the early old-row read is the only statement that ran: no UPDATE,
    # no status activity row
    assert mock_db_conn.fetchrow.call_count == 1
    # the mocked row always carries payment_status: prove that the real read asks for it
    assert "p.payment_status" in mock_db_conn.fetchrow.await_args_list[0].args[0]
    assert mock_db_conn.execute.await_args_list == []
    service.run_automatic_invoice.assert_not_called()


def test_admin_steps_paid_and_invoiced_back_to_documents(mock_db_pool, mock_db_conn):
    mock_db_conn.fetchrow = AsyncMock(
        side_effect=[
            _old_row(ADMIN["email"], status="sending_invoice", payment_status="paid"),
            _updated_row(status="waiting_documents", payment_status="paid"),
        ]
    )
    mock_db_conn.fetchval = AsyncMock(return_value=True)  # invoices row
    response = _patch(mock_db_pool, ADMIN, {"status": "waiting_documents"})
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "waiting_documents"
    assert _ran(mock_db_conn, "UPDATE practices")


@pytest.mark.parametrize(
    "payment_status",
    [
        "unpaid",  # a corrected invoice before any payment
        "partial",  # partial is NOT paid: the correction stays open
    ],
)
def test_corrections_before_payment_are_unchanged(mock_db_pool, mock_db_conn, payment_status):
    mock_db_conn.fetchrow = AsyncMock(
        side_effect=[
            _old_row(
                OWNER["email"],
                status="sending_invoice",
                payment_status=payment_status,
            ),
            _updated_row(status="waiting_documents", payment_status=payment_status),
        ]
    )
    mock_db_conn.fetchval = AsyncMock(return_value=True)  # invoices row
    response = _patch(mock_db_pool, OWNER, {"status": "waiting_documents"})
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "waiting_documents"


def test_paid_without_invoice_steps_back_freely(mock_db_pool, mock_db_conn):
    """Paid but never invoiced: no money-invoice pair to protect, the owner
    keeps the step back."""
    mock_db_conn.fetchrow = AsyncMock(
        side_effect=[
            _old_row(OWNER["email"], status="sending_invoice", payment_status="paid"),
            _updated_row(status="waiting_documents", payment_status="paid"),
        ]
    )
    mock_db_conn.fetchval = AsyncMock(return_value=False)  # invoices row
    response = _patch(mock_db_pool, OWNER, {"status": "waiting_documents"})
    assert response.status_code == 200, response.text


def test_a_reopened_practice_still_moves_forward_to_documents(mock_db_pool, mock_db_conn):
    """Cancelled, reopened by an admin, paid and invoiced: inquiry -> Documents is
    the first step forward, not a step back. The invoice stays silent later on."""
    mock_db_conn.fetchrow = AsyncMock(
        side_effect=[
            _old_row(OWNER["email"], status="inquiry", payment_status="paid"),
            _updated_row(status="waiting_documents", payment_status="paid"),
        ]
    )
    mock_db_conn.fetchval = AsyncMock(return_value=True)  # invoices row
    response = _patch(mock_db_pool, OWNER, {"status": "waiting_documents"})
    assert response.status_code == 200, response.text


def test_only_the_step_back_to_documents_is_gated(mock_db_pool, mock_db_conn):
    """paid + invoiced, non-admin: on_process keeps the accounting 409,
    cancelled moves, a notes edit with no status moves — the new gate
    fires on the Documents step only."""
    # on_process: the pre-existing accounting refusal, not the new 403
    mock_db_conn.fetchrow = AsyncMock(
        side_effect=[
            _old_row(OWNER["email"], status="sending_invoice", payment_status="paid"),
        ]
    )
    mock_db_conn.fetchval = AsyncMock(return_value=True)  # invoices row
    response = _patch(mock_db_pool, OWNER, {"status": "on_process"})
    assert response.status_code == 409, response.text
    assert "Accounting" in response.json()["detail"]

    # cancelled: an allowed, owner-open move
    mock_db_conn.fetchrow = AsyncMock(
        side_effect=[
            _old_row(OWNER["email"], status="sending_invoice", payment_status="paid"),
            _updated_row(status="cancelled", payment_status="paid"),
        ]
    )
    response = _patch(mock_db_pool, OWNER, {"status": "cancelled"})
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "cancelled"

    # a notes edit carrying no status at all
    mock_db_conn.fetchrow = AsyncMock(
        side_effect=[
            _old_row(OWNER["email"], status="sending_invoice", payment_status="paid"),
            _updated_row(status="sending_invoice", payment_status="paid"),
        ]
    )
    response = _patch(mock_db_pool, OWNER, {"notes": "a synthetic note"})
    assert response.status_code == 200, response.text


def test_non_owner_non_admin_keeps_the_ownership_403(mock_db_pool, mock_db_conn):
    mock_db_conn.fetchrow = AsyncMock(
        side_effect=[
            _old_row(OWNER["email"], status="sending_invoice", payment_status="paid"),
        ]
    )
    mock_db_conn.fetchval = AsyncMock(return_value=True)  # invoices row
    response = _patch(mock_db_pool, STRANGER, {"status": "waiting_documents"})
    assert response.status_code == 403, response.text
    assert response.json()["detail"] == "You don't have permission to update this practice"
    assert not _ran(mock_db_conn, "UPDATE practices")


@pytest.mark.parametrize(
    ("user", "old", "body"),
    [
        (OWNER, {"payment_status": "paid"}, {"notes": "synthetic note"}),
        (OWNER, {"payment_status": "unpaid"}, {"status": "waiting_documents"}),
        (ADMIN, {"payment_status": "paid"}, {"status": "waiting_documents"}),
    ],
)
def test_the_invoice_is_looked_up_only_when_it_decides(mock_db_pool, mock_db_conn, user, old, body):
    """No extra read of `invoices` on any other save."""
    mock_db_conn.fetchrow = AsyncMock(
        side_effect=[
            _old_row(user["email"], status="sending_invoice", **old),
            _updated_row(status=body.get("status", "sending_invoice"), **old),
        ]
    )
    mock_db_conn.fetchval = AsyncMock(return_value=True)
    response = _patch(mock_db_pool, user, body)
    assert response.status_code == 200, response.text
    assert not any("FROM invoices" in c.args[0] for c in mock_db_conn.fetchval.await_args_list)
