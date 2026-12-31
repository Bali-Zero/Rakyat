"""Tests for the accounting router (P0 read-only endpoints + RBAC gate).

Mirrors the crm_practices test pattern: mock_db_pool fixture, dependency
overrides, TestClient. Verifies RBAC (Asya/admin allowed, others 403), the
three read endpoints, and query-param validation.
"""

from __future__ import annotations

import datetime as dt
import io
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import backend.app.routers.accounting as accounting_module
from backend.app.dependencies import get_current_user, get_database_pool


def _gabungan_pdf_bytes() -> bytes:
    """A minimal 2-week GABUNGAN cashout worksheet PDF (gridded so pdfplumber
    sees the tables the way it sees Asya's spreadsheet export)."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4)
    header = ["NAME", "PROCESS", "PNBP", "URGENT", "RPTKA/IMTA", "MARGIN BS", "FINAL PRICE", "NOTE"]
    data = [
        ["NEW CASHOUT 6 MARCH 2026", "", "", "", "", "", "", ""],
        header,
        ["CLIENT ONE", "C1", "Rp1.000.000", "", "", "Rp600.000", "Rp2.300.000", ""],
        ["CLIENT TWO", "C1 - Urgent", "Rp1.000.000", "Rp800.000", "", "Rp600.000", "Rp3.300.000", ""],
        ["NEW CASHOUT 13 MARCH 2026", "", "", "", "", "", "", ""],
        header,
        ["CLIENT THREE", "C1", "Rp1.000.000", "", "", "Rp600.000", "Rp2.300.000", ""],
    ]
    table = Table(data)
    table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.black)]))
    doc.build([table])
    return buf.getvalue()


@pytest.fixture
def asya_user() -> dict[str, str]:
    # asya@ is in CRM_EXTRA_ADMIN_EMAILS -> is_crm_admin() True
    return {"id": "asya", "email": "admin@example.test", "role": "user"}


@pytest.fixture
def margin_reader() -> dict[str, str]:
    """The accountant: with the owner, the only one a margin is shown to."""
    return {"id": "asya", "email": "asya@balizero.com", "role": "user"}


@pytest.fixture
def outsider_user() -> dict[str, str]:
    return {"id": "x", "email": "random@balizero.com", "role": "user"}


def _build_app(mock_db_pool, user: dict[str, str]) -> FastAPI:
    pool, _conn = mock_db_pool
    app = FastAPI()
    app.include_router(accounting_module.router)
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_database_pool] = lambda: pool
    return app


class TestRBAC:
    def test_asya_allowed_cashout(self, mock_db_pool, asya_user) -> None:
        _pool, conn = mock_db_pool
        conn.fetch = AsyncMock(return_value=[])
        client = TestClient(_build_app(mock_db_pool, asya_user), raise_server_exceptions=False)
        resp = client.get("/api/crm/accounting/cashout")
        assert resp.status_code == 200
        assert resp.json() == []

    def test_outsider_denied_cashout(self, mock_db_pool, outsider_user) -> None:
        client = TestClient(_build_app(mock_db_pool, outsider_user), raise_server_exceptions=False)
        resp = client.get("/api/crm/accounting/cashout")
        assert resp.status_code == 403

    def test_outsider_denied_summary(self, mock_db_pool, outsider_user) -> None:
        client = TestClient(_build_app(mock_db_pool, outsider_user), raise_server_exceptions=False)
        resp = client.get("/api/crm/accounting/summary")
        assert resp.status_code == 403


class TestCashoutEndpoint:
    def test_cashout_returns_rows(self, mock_db_pool, margin_reader) -> None:
        _pool, conn = mock_db_pool
        conn.fetch = AsyncMock(
            return_value=[
                {
                    "id": 1,
                    "movement_date": "2026-06-25",
                    "type": "invoice_payment",
                    "amount_idr": 4000000,
                    "pnbp_idr": 1000000,
                    "margin_idr": 3000000,
                    "final_price_idr": 4000000,
                    "client_name": "REDACTED",
                }
            ]
        )
        client = TestClient(_build_app(mock_db_pool, margin_reader), raise_server_exceptions=False)
        resp = client.get("/api/crm/accounting/cashout?limit=50")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["margin_idr"] == 3000000


class TestBankTransactionsEndpoint:
    def test_invalid_reconciled_status_422(self, mock_db_pool, asya_user) -> None:
        client = TestClient(_build_app(mock_db_pool, asya_user), raise_server_exceptions=False)
        resp = client.get("/api/crm/accounting/bank-transactions?reconciled_status=bogus")
        assert resp.status_code == 422

    def test_valid_status_passes(self, mock_db_pool, asya_user) -> None:
        _pool, conn = mock_db_pool
        conn.fetch = AsyncMock(return_value=[])
        client = TestClient(_build_app(mock_db_pool, asya_user), raise_server_exceptions=False)
        resp = client.get("/api/crm/accounting/bank-transactions?reconciled_status=unmatched")
        assert resp.status_code == 200


class TestPagingRoutes:
    def test_offset_reaches_the_service_and_defaults_to_zero(self, mock_db_pool, asya_user) -> None:
        _pool, conn = mock_db_pool
        conn.fetch = AsyncMock(return_value=[])
        client = TestClient(_build_app(mock_db_pool, asya_user), raise_server_exceptions=False)
        base = "/api/crm/accounting"
        # bank: the offset is the parameter before the notes list; cashout: the last, only when set
        assert client.get(f"{base}/bank-transactions?limit=5&offset=5").status_code == 200
        assert conn.fetch.await_args.args[-2] == 5
        assert client.get(f"{base}/bank-transactions?limit=5").status_code == 200
        assert conn.fetch.await_args.args[-2] == 0
        assert client.get(f"{base}/cashout?limit=5&offset=5").status_code == 200
        assert conn.fetch.await_args.args[-1] == 5
        assert client.get(f"{base}/cashout?limit=5").status_code == 200
        assert "OFFSET" not in conn.fetch.await_args.args[0]

    def test_a_negative_offset_is_refused(self, mock_db_pool, asya_user) -> None:
        client = TestClient(_build_app(mock_db_pool, asya_user), raise_server_exceptions=False)
        for path in ("bank-transactions", "cashout"):
            assert client.get(f"/api/crm/accounting/{path}?offset=-1").status_code == 422

    def test_count_routes_answer_a_count_with_the_list_filters(self, mock_db_pool, asya_user) -> None:
        _pool, conn = mock_db_pool
        conn.fetchval = AsyncMock(return_value=312)
        client = TestClient(_build_app(mock_db_pool, asya_user), raise_server_exceptions=False)
        resp = client.get("/api/crm/accounting/bank-transactions/count?reconciled_status=ignored&since=2026-11-01")
        assert (resp.status_code, resp.json()) == (200, {"count": 312})
        assert conn.fetchval.await_args.args[1:] == ("ignored", dt.date(2026, 11, 1))
        resp = client.get("/api/crm/accounting/cashout/count?type=expense")
        assert (resp.status_code, resp.json()) == (200, {"count": 312})
        assert "reversed_by_id IS NULL" in conn.fetchval.await_args.args[0]

    def test_count_routes_keep_the_list_checks(self, mock_db_pool, asya_user, outsider_user) -> None:
        client = TestClient(_build_app(mock_db_pool, asya_user), raise_server_exceptions=False)
        assert client.get("/api/crm/accounting/bank-transactions/count?reconciled_status=bogus").status_code == 422
        for path in ("bank-transactions/count", "cashout/count"):
            both = f"/api/crm/accounting/{path}?month=2026-11-01&since=2026-11-01"
            assert client.get(both).status_code == 422
        out = TestClient(_build_app(mock_db_pool, outsider_user), raise_server_exceptions=False)
        for path in ("bank-transactions/count", "cashout/count"):
            assert out.get(f"/api/crm/accounting/{path}").status_code == 403


class TestMatchCandidates:
    def test_txn_not_found_404(self, mock_db_pool, asya_user) -> None:
        _pool, conn = mock_db_pool
        conn.fetchrow = AsyncMock(return_value=None)
        client = TestClient(_build_app(mock_db_pool, asya_user), raise_server_exceptions=False)
        resp = client.get("/api/crm/accounting/match-candidates/999")
        assert resp.status_code == 404

    def test_debit_txn_rejected_422(self, mock_db_pool, asya_user) -> None:
        _pool, conn = mock_db_pool
        conn.fetchrow = AsyncMock(
            return_value={
                "id": 1, "txn_date": "2026-06-25", "amount_idr": 4000000,
                "direction": "debit", "description": "outgoing",
            }
        )
        client = TestClient(_build_app(mock_db_pool, asya_user), raise_server_exceptions=False)
        resp = client.get("/api/crm/accounting/match-candidates/1")
        assert resp.status_code == 422

    def test_outsider_denied(self, mock_db_pool, outsider_user) -> None:
        client = TestClient(_build_app(mock_db_pool, outsider_user), raise_server_exceptions=False)
        resp = client.get("/api/crm/accounting/match-candidates/1")
        assert resp.status_code == 403


def test_manual_cash_routes_require_accounting_access(mock_db_pool, outsider_user) -> None:
    client = TestClient(_build_app(mock_db_pool, outsider_user), raise_server_exceptions=False)
    assert client.get("/api/crm/accounting/cash-invoices", params={"company_key": "issuer"}).status_code == 403
    payload = {
        "company_key": "issuer", "invoice_id": 1, "amount_idr": 50000,
        "movement_date": "2026-10-05", "request_id": "00000000-0000-4000-8000-000000000001",
    }
    assert client.post("/api/crm/accounting/cash-receipts", json=payload).status_code == 403


class TestPaidStart:
    path = "/api/crm/accounting/practices/71/start"
    key = "a" * 64

    def test_both_calls_require_accounting(self, mock_db_pool, outsider_user):
        client = TestClient(_build_app(mock_db_pool, outsider_user))
        assert client.get(self.path + "-review").status_code == 403
        assert client.post(self.path, json={"review_key": self.key}).status_code == 403
        mock_db_pool[0].acquire.assert_not_called()

    def test_stale_or_missing_review_does_not_start(self, mock_db_pool):
        client = TestClient(_build_app(mock_db_pool, {"email": "a@example.test", "role": "admin"}))
        assert client.post(self.path, json={}).status_code == 422
        with patch.object(
            accounting_module.reconcile_service, "start_paid_case",
            side_effect=accounting_module.ReconcileError("Changed"),
        ), patch.object(accounting_module, "_invalidate_payment_caches") as invalidate:
            assert client.post(self.path, json={"review_key": self.key}).status_code == 409
            invalidate.assert_not_awaited()

    def test_reads_do_not_start_and_actor_comes_from_session(self, mock_db_pool):
        client = TestClient(_build_app(mock_db_pool, {"email": "a@example.test", "role": "admin"}))
        service = accounting_module.reconcile_service
        with patch.object(service, "paid_start_review", return_value=None), patch.object(
            service, "start_paid_case"
        ) as start, patch.object(accounting_module, "_invalidate_payment_caches") as invalidate:
            assert client.get(self.path + "-review").json() is None
            start.assert_not_awaited()
            result = client.post(self.path, json={"review_key": self.key})
            assert result.json() == {"practice_id": 71, "status": "on_process"}
            start.assert_awaited_once_with(mock_db_pool[1], 71, self.key, "a@example.test")
            invalidate.assert_awaited_once()


class TestConfirm:
    def test_outsider_denied(self, mock_db_pool, outsider_user) -> None:
        client = TestClient(_build_app(mock_db_pool, outsider_user), raise_server_exceptions=False)
        resp = client.post("/api/crm/accounting/confirm", json={"practice_id": 1, "amount_applied_idr": 100})
        assert resp.status_code == 403

    @pytest.mark.parametrize("invalid", [1.5, True, "100"])
    def test_present_seen_balance_requires_whole_rupiah(self, mock_db_pool, asya_user, invalid) -> None:
        client = TestClient(_build_app(mock_db_pool, asya_user), raise_server_exceptions=False)
        resp = client.post("/api/crm/accounting/confirm", json={
            "practice_id": 1, "invoice_id": 2, "amount_applied_idr": 100, "seen_balance_idr": invalid,
        })
        assert resp.status_code == 422
        assert any(error["loc"][:2] == ["body", "seen_balance_idr"] for error in resp.json()["detail"])

    def test_invoice_changed_returns_the_stable_code(self, mock_db_pool, asya_user) -> None:
        _, conn = mock_db_pool
        conn.fetchval.return_value = 0  # the transfer's applied amount
        conn.fetchrow.side_effect = [
            {"direction": "credit", "reconciled_status": "unmatched", "amount_idr": 1000},
            {"payment_status": "partial", "paid_amount": 20, "status": "inquiry"},
            {"practice_id": 1, "amount_idr": 120, "issuer_entity_key": None, "paid_date": None,
             "paid_amount_idr": None, "pph_expected_idr": 0, "paid_idr": 20},
        ]
        client = TestClient(_build_app(mock_db_pool, asya_user), raise_server_exceptions=False)
        resp = client.post("/api/crm/accounting/confirm", json={
            "bank_txn_id": 3, "practice_id": 1, "invoice_id": 2, "amount_applied_idr": 100,
            "seen_balance_idr": 101,
        })
        assert resp.status_code == 422
        assert resp.json() == {
            "detail": "The invoice balance changed since you opened the list.", "code": "invoice_changed",
        }
        _bank_read, practice_read, invoice_read = conn.fetchrow.await_args_list
        assert "FOR UPDATE" in practice_read.args[0]
        assert "FOR SHARE" in invoice_read.args[0]
        conn.execute.assert_not_awaited()

    def test_bad_status_422(self, mock_db_pool, asya_user) -> None:
        # reconcile_service raises ReconcileError -> 422; mock confirm to raise
        from backend.services.accounting.reconcile_service import ReconcileError

        with patch(
            "backend.app.routers.accounting.reconcile_service.confirm_payment",
            AsyncMock(side_effect=ReconcileError("new_status must be one of ...")),
        ):
            client = TestClient(_build_app(mock_db_pool, asya_user), raise_server_exceptions=False)
            resp = client.post(
                "/api/crm/accounting/confirm",
                json={"practice_id": 1, "amount_applied_idr": 100, "new_status": "bogus"},
            )
        assert resp.status_code == 422

    @pytest.mark.parametrize("override", [
        {}, {"other_company": True}, {"seen_balance_idr": 321, "future_option": "sample"},
        {"seen_balance_idr": None},
    ])
    def test_confirm_success_path(self, mock_db_pool, asya_user, override) -> None:
        """D3: a valid confirm returns 200, derives confirmed_by from the JWT
        (lowercased email — never client-supplied), echoes the audit ids, and
        invalidates the same CRM cache keys the PATCH path uses (superscar #9)."""
        from backend.services.accounting.reconcile_service import ConfirmResult

        fake_result = ConfirmResult(
            practice_id=10,
            invoice_id=5,
            cashout_id=77,
            reconciliation_log_id=88,
            status_before="unpaid",
            status_after="paid",
        )
        confirm_mock = AsyncMock(return_value=fake_result)
        cache_mock = AsyncMock()

        with patch(
            "backend.app.routers.accounting.reconcile_service.confirm_payment", confirm_mock
        ), patch("backend.core.cache.invalidate_cache", cache_mock):
            client = TestClient(_build_app(mock_db_pool, asya_user), raise_server_exceptions=False)
            resp = client.post(
                "/api/crm/accounting/confirm",
                json={
                    "bank_txn_id": 3,
                    "practice_id": 10,
                    "invoice_id": 5,
                    "amount_applied_idr": 4_000_000,
                    "new_status": "paid",
                    **override,
                    "payment_reference": "CIMB-REF-1",
                    "margin_idr": 4_000_000,
                },
            )

        assert resp.status_code == 200
        body = resp.json()
        assert body["practice_id"] == 10
        assert body["cashout_id"] == 77
        assert body["reconciliation_log_id"] == 88
        assert body["status_before"] == "unpaid"
        assert body["status_after"] == "paid"

        # confirmed_by comes from the JWT identity, lowercased — not the payload.
        assert confirm_mock.await_count == 1
        kwargs = confirm_mock.await_args.kwargs
        assert kwargs["confirmed_by"] == "admin@example.test"
        assert kwargs["other_company"] == override.get("other_company", False)
        assert kwargs["seen_balance_idr"] == override.get("seen_balance_idr")
        assert "future_option" not in kwargs
        assert kwargs["practice_id"] == 10
        assert kwargs["amount_applied_idr"] == 4_000_000

        # both CRM cache namespaces invalidated.
        invalidated = {c.args[0] for c in cache_mock.await_args_list}
        assert "zantara:crm_practices_stats:*" in invalidated
        assert "zantara:crm_clients_stats:*" in invalidated

    def test_confirm_caps_email_case(self, mock_db_pool) -> None:
        """confirmed_by is always lowercased even if the JWT email is mixed-case."""
        from backend.services.accounting.reconcile_service import ConfirmResult

        mixed = {"id": "asya", "email": "Admin@Example.Test", "role": "user"}
        confirm_mock = AsyncMock(
            return_value=ConfirmResult(
                practice_id=1, invoice_id=None, cashout_id=1,
                reconciliation_log_id=1, status_before="unpaid", status_after="paid",
            )
        )
        with patch(
            "backend.app.routers.accounting.reconcile_service.confirm_payment", confirm_mock
        ), patch("backend.core.cache.invalidate_cache", AsyncMock()):
            client = TestClient(_build_app(mock_db_pool, mixed), raise_server_exceptions=False)
            resp = client.post(
                "/api/crm/accounting/confirm",
                json={"bank_txn_id": 3, "practice_id": 1, "amount_applied_idr": 100, "new_status": "paid"},
            )
        assert resp.status_code == 200
        assert confirm_mock.await_args.kwargs["confirmed_by"] == "admin@example.test"

    def test_confirm_drops_the_revenue_growth_cache(self, mock_db_pool, asya_user) -> None:
        """actual_price can be filled by a confirm, so the revenue report cache is dropped too."""
        from backend.services.accounting.reconcile_service import ConfirmResult

        confirm_mock = AsyncMock(
            return_value=ConfirmResult(
                practice_id=10, invoice_id=5, cashout_id=77,
                reconciliation_log_id=88, status_before="unpaid", status_after="paid",
            )
        )
        cache_mock = AsyncMock()
        with patch(
            "backend.app.routers.accounting.reconcile_service.confirm_payment", confirm_mock
        ), patch("backend.core.cache.invalidate_cache", cache_mock):
            client = TestClient(_build_app(mock_db_pool, asya_user), raise_server_exceptions=False)
            resp = client.post(
                "/api/crm/accounting/confirm",
                json={"bank_txn_id": 3, "practice_id": 10, "invoice_id": 5, "amount_applied_idr": 100,
                      "new_status": "paid"},
            )
        assert resp.status_code == 200
        invalidated = {c.args[0] for c in cache_mock.await_args_list}
        assert "zantara:crm_practices_revenue_growth:*" in invalidated

    def _post(self, mock_db_pool, user, confirm_mock, body):
        with patch(
            "backend.app.routers.accounting.reconcile_service.confirm_payment", confirm_mock
        ), patch("backend.core.cache.invalidate_cache", AsyncMock()):
            client = TestClient(_build_app(mock_db_pool, user), raise_server_exceptions=False)
            return client.post("/api/crm/accounting/confirm", json=body)

    @pytest.mark.parametrize("extra", [{}, {"invoice_id": 5, "seen_balance_idr": 100}])
    def test_a_confirmation_without_a_transfer_is_closed(self, mock_db_pool, asya_user, extra) -> None:
        confirm_mock = AsyncMock()
        resp = self._post(
            mock_db_pool, asya_user, confirm_mock, {"practice_id": 1, "amount_applied_idr": 100, **extra}
        )
        assert resp.status_code == 422
        assert resp.json()["detail"] == "A payment without a bank transfer is recorded as a cash receipt."
        confirm_mock.assert_not_awaited()

    @pytest.mark.parametrize("body", [
        {"payment_method": "crypto"},
        {"amount_applied_idr": 10**19},
        {"amount_applied_idr": 0},
        {"pph_withheld_idr": -1},
    ])
    def test_a_bad_value_is_a_422_with_fixed_text_not_a_500(self, mock_db_pool, asya_user, body) -> None:
        client = TestClient(_build_app(mock_db_pool, asya_user), raise_server_exceptions=False)
        resp = client.post("/api/crm/accounting/confirm", json={
            "bank_txn_id": 3, "practice_id": 1, "invoice_id": 5, "amount_applied_idr": 100, **body,
        })
        assert resp.status_code == 422
        assert isinstance(resp.json()["detail"], str)
        _, conn = mock_db_pool
        conn.execute.assert_not_awaited()

    @pytest.mark.parametrize("error", [
        "DataError", "CheckViolationError", "NumericValueOutOfRangeError", "StringDataRightTruncationError",
    ])
    def test_a_database_refusal_is_a_422_with_fixed_text_and_leaks_nothing(
        self, mock_db_pool, asya_user, error
    ) -> None:
        import asyncpg

        failure = getattr(asyncpg, error)("secret-row-value 12345")
        resp = self._post(mock_db_pool, asya_user, AsyncMock(side_effect=failure), {
            "bank_txn_id": 3, "practice_id": 1, "amount_applied_idr": 100,
        })
        assert resp.status_code == 422
        assert resp.json() == {"detail": "The payment could not be recorded: check the values entered."}
        assert "secret" not in resp.text

    def test_an_unexpected_failure_is_a_fixed_500_that_leaks_nothing(self, mock_db_pool, asya_user) -> None:
        resp = self._post(mock_db_pool, asya_user, AsyncMock(side_effect=RuntimeError("secret-row-value")), {
            "bank_txn_id": 3, "practice_id": 1, "amount_applied_idr": 100,
        })
        assert resp.status_code == 500
        assert "secret" not in resp.text


class TestExportSheet:
    def test_outsider_denied(self, mock_db_pool, outsider_user) -> None:
        client = TestClient(_build_app(mock_db_pool, outsider_user), raise_server_exceptions=False)
        resp = client.post("/api/crm/accounting/export-sheet")
        assert resp.status_code == 403

    def test_missing_env_returns_503(self, mock_db_pool, asya_user, monkeypatch) -> None:
        # No ACCOUNTING_EXPORT_SHEET_ID -> 503 with a config hint, never a 500.
        monkeypatch.delenv("ACCOUNTING_EXPORT_SHEET_ID", raising=False)
        client = TestClient(_build_app(mock_db_pool, asya_user), raise_server_exceptions=False)
        resp = client.post("/api/crm/accounting/export-sheet")
        assert resp.status_code == 503
        assert "ACCOUNTING_EXPORT_SHEET_ID" in resp.json()["detail"]

    def test_success_writes_rows(self, mock_db_pool, asya_user, monkeypatch) -> None:
        monkeypatch.setenv("ACCOUNTING_EXPORT_SHEET_ID", "sheet-abc-123")
        _pool, conn = mock_db_pool
        conn.fetch = AsyncMock(
            return_value=[
                {
                    "movement_date": "2026-06-25",
                    "week_label": "2026-W26",
                    "client_name": "Dina B",
                    "category": "KITAS",
                    "pnbp_idr": 1000000,
                    "urgent_idr": 0,
                    "rptka_imta_idr": 0,
                    "margin_idr": 3000000,
                    "final_price_idr": 4000000,
                    "description": "ref",
                }
            ]
        )

        write_mock = AsyncMock(return_value={"updatedCells": 20})

        class FakeSheets:
            clear_range = AsyncMock(return_value={})
            write_range = write_mock

        with patch(
            "backend.services.integrations.sheets_service.SheetsService",
            FakeSheets,
        ):
            client = TestClient(_build_app(mock_db_pool, asya_user), raise_server_exceptions=False)
            resp = client.post("/api/crm/accounting/export-sheet")

        assert resp.status_code == 200
        body = resp.json()
        assert body["spreadsheet_id"] == "sheet-abc-123"
        assert body["rows_exported"] == 1  # header excluded
        assert body["updated_cells"] == 20
        # the SheetsService was actually called with our spreadsheet id
        assert write_mock.await_count == 1
        assert write_mock.await_args.args[0] == "sheet-abc-123"

    def test_custom_tab_env_used_in_write_range(
        self, mock_db_pool, asya_user, monkeypatch
    ) -> None:
        # ACCOUNTING_EXPORT_SHEET_TAB overrides the default 'Cashout' tab, so a
        # fresh sheet whose tab is still 'Sheet1' works without renaming.
        monkeypatch.setenv("ACCOUNTING_EXPORT_SHEET_ID", "sheet-abc-123")
        monkeypatch.setenv("ACCOUNTING_EXPORT_SHEET_TAB", "Sheet1")
        _pool, conn = mock_db_pool
        conn.fetch = AsyncMock(return_value=[])

        write_mock = AsyncMock(return_value={"updatedCells": 10})

        class FakeSheets:
            clear_range = AsyncMock(return_value={})
            write_range = write_mock

        with patch(
            "backend.services.integrations.sheets_service.SheetsService",
            FakeSheets,
        ):
            client = TestClient(_build_app(mock_db_pool, asya_user), raise_server_exceptions=False)
            resp = client.post("/api/crm/accounting/export-sheet")

        assert resp.status_code == 200
        # write_range(spreadsheet_id, range_, values) — range is positional arg 1
        assert write_mock.await_args.args[1] == "'Sheet1'!A1"

    def test_sheets_credentials_missing_returns_503(
        self, mock_db_pool, asya_user, monkeypatch
    ) -> None:
        monkeypatch.setenv("ACCOUNTING_EXPORT_SHEET_ID", "sheet-abc-123")
        _pool, conn = mock_db_pool
        conn.fetch = AsyncMock(return_value=[])

        class FakeSheets:
            clear_range = AsyncMock(return_value={})
            write_range = AsyncMock(
                side_effect=FileNotFoundError("Google credentials not found.")
            )

        with patch(
            "backend.services.integrations.sheets_service.SheetsService",
            FakeSheets,
        ):
            client = TestClient(_build_app(mock_db_pool, asya_user), raise_server_exceptions=False)
            resp = client.post("/api/crm/accounting/export-sheet")
        assert resp.status_code == 503

    def _run_export(self, mock_db_pool, asya_user, monkeypatch, fetch, sheets, tab=None):
        monkeypatch.setenv("ACCOUNTING_EXPORT_SHEET_ID", "sheet-abc-123")
        if tab:
            monkeypatch.setenv("ACCOUNTING_EXPORT_SHEET_TAB", tab)
        _pool, conn = mock_db_pool
        conn.fetch = fetch
        with patch("backend.services.integrations.sheets_service.SheetsService", sheets):
            client = TestClient(_build_app(mock_db_pool, asya_user), raise_server_exceptions=False)
            return client.post("/api/crm/accounting/export-sheet")

    def test_clears_only_the_export_columns_then_writes_from_a1(
        self, mock_db_pool, asya_user, monkeypatch
    ) -> None:
        calls: list[tuple] = []

        class FakeSheets:
            async def clear_range(self, spreadsheet_id, range_):
                calls.append(("clear", spreadsheet_id, range_))
                return {}

            async def write_range(self, spreadsheet_id, range_, values):
                calls.append(("write", spreadsheet_id, range_))
                return {"updatedCells": 10}

        resp = self._run_export(
            mock_db_pool, asya_user, monkeypatch,
            AsyncMock(return_value=[{"client_name": "Placeholder Client A"}]), FakeSheets, tab="Weekly Cashout",
        )
        assert resp.status_code == 200
        assert calls == [
            ("clear", "sheet-abc-123", "'Weekly Cashout'!A:J"),
            ("write", "sheet-abc-123", "'Weekly Cashout'!A1"),
        ]
        body = resp.json()
        assert set(body) >= {"spreadsheet_id", "rows_exported", "updated_cells", "range"}
        assert body["range"] == "'Weekly Cashout'!A1"

    def test_a_tab_name_with_a_single_quote_is_quoted_in_the_clear_range_too(
        self, mock_db_pool, asya_user, monkeypatch
    ) -> None:
        calls: list[tuple] = []

        class FakeSheets:
            async def clear_range(self, spreadsheet_id, range_):
                calls.append(("clear", range_))
                return {}

            async def write_range(self, spreadsheet_id, range_, values):
                calls.append(("write", range_))
                return {"updatedCells": 10}

        resp = self._run_export(
            mock_db_pool, asya_user, monkeypatch,
            AsyncMock(return_value=[{"client_name": "Placeholder Client B"}]), FakeSheets,
            tab="Cash's Out",
        )
        assert resp.status_code == 200
        assert calls == [
            ("clear", "'Cash''s Out'!A:J"),
            ("write", "'Cash''s Out'!A1"),
        ]

    def test_a_clear_failure_is_a_502_and_nothing_is_written(
        self, mock_db_pool, asya_user, monkeypatch
    ) -> None:
        write_mock = AsyncMock(return_value={"updatedCells": 1})

        class FakeSheets:
            clear_range = AsyncMock(side_effect=RuntimeError("quota"))
            write_range = write_mock

        resp = self._run_export(
            mock_db_pool, asya_user, monkeypatch, AsyncMock(return_value=[]), FakeSheets
        )
        assert resp.status_code == 502
        assert write_mock.await_count == 0

    def test_more_than_1000_rows_are_all_exported(
        self, mock_db_pool, asya_user, monkeypatch
    ) -> None:
        total = 2350
        everything = [{"client_name": f"Client {i}", "amount_idr": i} for i in range(total)]

        async def fetch(_sql, *params):
            has_offset = "OFFSET" in _sql
            limit, offset = (params[-2], params[-1]) if has_offset else (params[-1], 0)
            return everything[offset : offset + limit]

        written: list[list[list[str]]] = []

        class FakeSheets:
            clear_range = AsyncMock(return_value={})

            async def write_range(self, spreadsheet_id, range_, values):
                written.append(values)
                return {"updatedCells": len(values) * 10}

        resp = self._run_export(mock_db_pool, asya_user, monkeypatch, fetch, FakeSheets)
        assert resp.status_code == 200
        assert resp.json()["rows_exported"] == total
        assert len(written[0]) == total + 1  # header + every row
        assert written[0][-1][2] == f"Client {total - 1}"

    def test_past_the_row_cap_it_refuses_visibly_and_writes_nothing(
        self, mock_db_pool, asya_user, monkeypatch
    ) -> None:
        from backend.app.routers import accounting as acc

        monkeypatch.setattr(acc, "EXPORT_MAX_ROWS", 1500)
        everything = [{"client_name": f"Client {i}"} for i in range(2000)]

        async def fetch(_sql, *params):
            has_offset = "OFFSET" in _sql
            limit, offset = (params[-2], params[-1]) if has_offset else (params[-1], 0)
            return everything[offset : offset + limit]

        clear_mock = AsyncMock(return_value={})

        class FakeSheets:
            clear_range = clear_mock
            write_range = AsyncMock(return_value={})

        resp = self._run_export(mock_db_pool, asya_user, monkeypatch, fetch, FakeSheets)
        assert resp.status_code == 422
        assert "Nothing was written" in resp.json()["detail"]
        assert clear_mock.await_count == 0

    def test_a_formula_name_reaches_the_sheet_quoted(
        self, mock_db_pool, asya_user, monkeypatch
    ) -> None:
        written: list[list[list[str]]] = []

        class FakeSheets:
            clear_range = AsyncMock(return_value={})

            async def write_range(self, spreadsheet_id, range_, values):
                written.append(values)
                return {"updatedCells": 10}

        resp = self._run_export(
            mock_db_pool, asya_user, monkeypatch,
            AsyncMock(return_value=[{"client_name": "=HYPERLINK(1)", "margin_idr": -5000}]),
            FakeSheets,
        )
        assert resp.status_code == 200
        assert written[0][1][2] == "'=HYPERLINK(1)"
        assert written[0][1][7] == "-5000"


class TestImportCashout:
    def test_outsider_denied(self, mock_db_pool, outsider_user) -> None:
        client = TestClient(_build_app(mock_db_pool, outsider_user), raise_server_exceptions=False)
        resp = client.post(
            "/api/crm/accounting/import-cashout",
            files={"file": ("GABUNGAN.pdf", b"%PDF-1.4 fake", "application/pdf")},
        )
        assert resp.status_code == 403

    def test_non_pdf_rejected_422(self, mock_db_pool, asya_user) -> None:
        client = TestClient(_build_app(mock_db_pool, asya_user), raise_server_exceptions=False)
        resp = client.post(
            "/api/crm/accounting/import-cashout",
            files={"file": ("ledger.csv", b"a,b,c", "text/csv")},
        )
        assert resp.status_code == 422

    def test_undated_pdf_fails_loud_422(self, mock_db_pool, asya_user) -> None:
        # A PDF with no "NEW CASHOUT" title must 422, never a silent 0-row import.
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.platypus import SimpleDocTemplate, Table, TableStyle

        buf = io.BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=A4)
        t = Table([["NAME", "PROCESS", "PNBP"], ["JOHN", "C1", "Rp1.000.000"]])
        t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.black)]))
        doc.build([t])

        client = TestClient(_build_app(mock_db_pool, asya_user), raise_server_exceptions=False)
        resp = client.post(
            "/api/crm/accounting/import-cashout",
            files={"file": ("no-title.pdf", buf.getvalue(), "application/pdf")},
        )
        assert resp.status_code == 422

    def test_import_success_persists_rows(self, mock_db_pool, asya_user) -> None:
        """A real 2-week GABUNGAN PDF imports 3 client rows over 2 weeks, writes
        them with the import sentinel, and reports the weeks back."""
        _pool, conn = mock_db_pool
        # asyncpg-style command tags: delete reports 0 prior rows, each insert 1.
        conn.execute = AsyncMock(side_effect=lambda *a, **k: (
            "DELETE 0" if "DELETE" in a[0] else "INSERT 0 1"
        ))

        with patch("backend.core.cache.invalidate_cache", AsyncMock()):
            client = TestClient(_build_app(mock_db_pool, asya_user), raise_server_exceptions=False)
            resp = client.post(
                "/api/crm/accounting/import-cashout",
                files={"file": ("GABUNGAN BS.pdf", _gabungan_pdf_bytes(), "application/pdf")},
            )

        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["imported"] == 3
        assert body["weeks"] == ["2026-W10", "2026-W11"]
        assert body["source_filename"] == "GABUNGAN BS.pdf"

        # two DELETE (one per week) + three INSERT calls hit the connection.
        calls = [c.args[0] for c in conn.execute.await_args_list]
        assert sum("DELETE FROM weekly_cashout" in q for q in calls) == 2
        assert sum("INSERT INTO weekly_cashout" in q for q in calls) == 3
        # every insert carries the import sentinel as recorded_by, never the real
        # row content as a different writer (scope safety for idempotent re-import).
        insert_args = [c.args for c in conn.execute.await_args_list if "INSERT" in c.args[0]]
        assert all(args[-1] == "cashout-pdf-import" for args in insert_args)

    def test_empty_file_rejected_422(self, mock_db_pool, asya_user) -> None:
        client = TestClient(_build_app(mock_db_pool, asya_user), raise_server_exceptions=False)
        resp = client.post(
            "/api/crm/accounting/import-cashout",
            files={"file": ("GABUNGAN.pdf", b"", "application/pdf")},
        )
        assert resp.status_code == 422


class TestSummaryEndpoint:
    def test_summary_shape(self, mock_db_pool, margin_reader) -> None:
        _pool, conn = mock_db_pool
        conn.fetchrow = AsyncMock(
            return_value={
                "income_idr": 10000000,
                "outgoing_idr": 3000000,
                "margin_total_idr": 5000000,
                "pnbp_total_idr": 2000000,
                "row_count": 4,
            }
        )
        conn.fetch = AsyncMock(return_value=[])
        client = TestClient(_build_app(mock_db_pool, margin_reader), raise_server_exceptions=False)
        resp = client.get("/api/crm/accounting/summary")
        assert resp.status_code == 200
        data = resp.json()
        assert data["income_idr"] == 10000000
        assert data["net_idr"] == 7000000  # 10M - 3M
        assert data["margin_total_idr"] == 5000000


_STATEMENT_FIXTURE = (
    Path(__file__).resolve().parents[1] / "fixtures" / "cimb_octo_statement_synthetic.csv"
)


class TestBankStatementPreview:
    URL = "/api/crm/accounting/bank-statement/preview"

    @pytest.fixture(autouse=True)
    def empty_statement_history(self, mock_db_pool):
        # SELECT count(*) returns zero on empty history.
        mock_db_pool[1].fetchval.return_value = 0

    def _post(self, mock_db_pool, user, data: bytes, name: str = "statement.csv"):
        client = TestClient(_build_app(mock_db_pool, user), raise_server_exceptions=False)
        return client.post(self.URL, files={"file": (name, data, "text/csv")})

    def test_outsider_denied(self, mock_db_pool, outsider_user) -> None:
        resp = self._post(mock_db_pool, outsider_user, _STATEMENT_FIXTURE.read_bytes())
        assert resp.status_code == 403

    def test_success_returns_report_and_writes_nothing(self, mock_db_pool, asya_user) -> None:
        pool, conn = mock_db_pool
        # BOM-prefixed upload, as the bank's export may carry one
        resp = self._post(mock_db_pool, asya_user, b"\xef\xbb\xbf" + _STATEMENT_FIXTURE.read_bytes())
        assert resp.status_code == 200
        body = resp.json()
        assert body["account"] == {"number": "700000000001", "name": "PT CONTOH UJI"}
        assert body["row_count"] == 13
        assert body["opening_balance"] == "10000000.00"
        assert body["closing_balance"] == "9217400.00"
        assert body["balance_check"] == {"ok": True, "mismatch_positions": []}
        assert body["kinds"]["transfer_out"] == {"count": 1, "total": "2000000.00"}
        assert body["company"] is None and body["gaps"] == []
        assert body["stored"] == {"rows": 0, "uploaded_at": None, "uploaded_by": None}
        pool.acquire.assert_called_once()
        assert not conn.execute.called

    def test_tampered_row_reported(self, mock_db_pool, asya_user) -> None:
        data = _STATEMENT_FIXTURE.read_bytes().replace(b"8997500.00", b"8997501.00")
        resp = self._post(mock_db_pool, asya_user, data)
        assert resp.status_code == 200
        assert resp.json()["balance_check"] == {"ok": False, "mismatch_positions": [4, 5]}

    def test_empty_file_rejected_422(self, mock_db_pool, asya_user) -> None:
        resp = self._post(mock_db_pool, asya_user, b"")
        assert resp.status_code == 422
        assert "empty" in resp.json()["detail"]

    def test_unparseable_file_rejected_422(self, mock_db_pool, asya_user) -> None:
        resp = self._post(mock_db_pool, asya_user, b"a,b,c\n1,2,3\n")
        assert resp.status_code == 422
        assert "Post Date" in resp.json()["detail"]

    def test_non_csv_rejected_422(self, mock_db_pool, asya_user) -> None:
        resp = self._post(mock_db_pool, asya_user, b"x", name="statement.pdf")
        assert resp.status_code == 422

    def test_oversized_upload_rejected_413(self, mock_db_pool, asya_user, monkeypatch) -> None:
        monkeypatch.setattr(accounting_module, "_MAX_BANK_STATEMENT_BYTES", 64)
        resp = self._post(mock_db_pool, asya_user, b"x" * 1000)
        assert resp.status_code == 413
        assert resp.json()["detail"] == "file too large (max 2 MB)"

    def test_upload_limit_is_two_megabytes(self) -> None:
        assert accounting_module._MAX_BANK_STATEMENT_BYTES == 2 * 1024 * 1024

    def test_one_bom_is_accepted_two_are_refused(self, mock_db_pool, asya_user) -> None:
        body = _STATEMENT_FIXTURE.read_bytes()
        assert self._post(mock_db_pool, asya_user, b"\xef\xbb\xbf" + body).status_code == 200
        resp = self._post(mock_db_pool, asya_user, b"\xef\xbb\xbf\xef\xbb\xbf" + body)
        assert resp.status_code == 422

    def test_too_many_lines_is_422_with_fixed_text(self, mock_db_pool, asya_user) -> None:
        resp = self._post(mock_db_pool, asya_user, b"\n" * 20_001)
        assert resp.status_code == 422
        assert resp.json()["detail"] == "statement has too many lines"

    def test_upload_read_is_bounded(self, mock_db_pool, asya_user, monkeypatch) -> None:
        # the endpoint must ask for at most limit+1 bytes, never the whole body
        monkeypatch.setattr(accounting_module, "_MAX_BANK_STATEMENT_BYTES", 64)
        sizes: list[int] = []
        from starlette.datastructures import UploadFile as StarletteUploadFile

        original = StarletteUploadFile.read

        async def spy(self, size: int = -1):
            sizes.append(size)
            return await original(self, size)

        monkeypatch.setattr(StarletteUploadFile, "read", spy)
        self._post(mock_db_pool, asya_user, b"x" * 1000)
        assert sizes == [65]

    def test_error_body_never_echoes_uploaded_content(self, mock_db_pool, asya_user) -> None:
        header = (
            "Post Date,Payment Date,Payment Type,Other Reference,Bank Reference,"
            "Debit Amount,Credit Amount,Balance,Description,Cheque Number"
        )
        row = "01 Nov 2026 10:00:00,,DIRECT DEBIT,R,B,SENTINEL7f3a,0.00,1.00,d,"
        resp = self._post(mock_db_pool, asya_user, f"{header}\n{row}\n".encode())
        assert resp.status_code == 422
        assert "SENTINEL7f3a" not in resp.text
        assert "file line 2" in resp.json()["detail"]

    def test_overflowing_post_date_is_422_not_500(self, mock_db_pool, asya_user) -> None:
        header = (
            "Post Date,Payment Date,Payment Type,Other Reference,Bank Reference,"
            "Debit Amount,Credit Amount,Balance,Description,Cheque Number"
        )
        row = "01 Nov 99999999999999999999 10:00:00,,DIRECT DEBIT,R,B,5.00,0.00,95.00,d,1"
        resp = self._post(mock_db_pool, asya_user, f"{header}\n{row}\n".encode())
        assert resp.status_code == 422
        assert "file line 2" in resp.json()["detail"]

    def test_unexpected_parser_failure_is_422_with_fixed_text(
        self, mock_db_pool, asya_user, monkeypatch
    ) -> None:
        import backend.services.accounting.bank_parser as bp

        def boom(*_a, **_k):
            raise RuntimeError("SENTINEL7f3a")

        monkeypatch.setattr(bp, "_orient_oldest_first", boom)
        resp = self._post(mock_db_pool, asya_user, _STATEMENT_FIXTURE.read_bytes())
        assert resp.status_code == 422
        assert resp.json()["detail"] == "statement could not be parsed"

    def test_unexpected_report_failure_is_422_with_fixed_text(
        self, mock_db_pool, asya_user, monkeypatch
    ) -> None:
        import backend.services.accounting.bank_parser as bp

        def boom(*_a, **_k):
            raise RuntimeError("SENTINEL7f3a")

        monkeypatch.setattr(bp, "_money", boom)  # fails while building the report
        resp = self._post(mock_db_pool, asya_user, _STATEMENT_FIXTURE.read_bytes())
        assert resp.status_code == 422
        assert resp.json()["detail"] == "statement could not be parsed"

    def test_parsing_runs_off_the_event_loop(self, mock_db_pool, asya_user, monkeypatch) -> None:
        import asyncio

        calls: list[object] = []
        original = asyncio.to_thread

        async def spy(func, *args, **kwargs):
            calls.append(func)
            return await original(func, *args, **kwargs)

        monkeypatch.setattr(accounting_module.asyncio, "to_thread", spy)
        resp = self._post(mock_db_pool, asya_user, _STATEMENT_FIXTURE.read_bytes())
        assert resp.status_code == 200
        assert len(calls) == 1

    def _post_raw(self, mock_db_pool, user, disposition: str, body: bytes, extra: bytes = b""):
        """A hand-built multipart body: the test client cannot send `filename=""`."""
        boundary = "XTESTBOUNDARYX"
        payload = (
            f"--{boundary}\r\nContent-Disposition: {disposition}\r\n"
            "Content-Type: application/pdf\r\n\r\n"
        ).encode() + body + b"\r\n" + extra + f"--{boundary}--\r\n".encode()
        client = TestClient(_build_app(mock_db_pool, user), raise_server_exceptions=False)
        return client.post(
            self.URL,
            content=payload,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )

    def test_empty_filename_is_refused_like_any_name_without_the_suffix(
        self, mock_db_pool, asya_user
    ) -> None:
        # gate round 4: `filename=""` used to be replaced by a default ending in .csv
        resp = self._post_raw(
            mock_db_pool, asya_user, 'form-data; name="file"; filename=""',
            _STATEMENT_FIXTURE.read_bytes(),
        )
        assert resp.status_code == 422
        assert resp.json()["detail"] == "only .csv or .pdf bank statements are accepted"

    @pytest.mark.parametrize(
        ("filename", "status"),
        [
            ("statement.csv", 200),
            ("STATEMENT.CSV", 200),  # the suffix is compared case-insensitively
            (".csv", 200),
            ("../../statement.csv", 200),  # the name is used for the suffix test only
            ("statement", 422),
            ("statement.csv ", 422),  # as sent, no trimming
            ("statement.csv.exe", 422),
            ("statement.txt", 422),
        ],
    )
    def test_filename_suffix_rule(self, mock_db_pool, asya_user, filename, status) -> None:
        resp = self._post_raw(
            mock_db_pool, asya_user, f'form-data; name="file"; filename="{filename}"',
            _STATEMENT_FIXTURE.read_bytes(),
        )
        assert resp.status_code == status

    def test_part_content_type_is_ignored(self, mock_db_pool, asya_user) -> None:
        # _post_raw labels the part application/pdf; only the filename suffix and the bytes count
        resp = self._post_raw(
            mock_db_pool, asya_user, 'form-data; name="file"; filename="a.csv"',
            _STATEMENT_FIXTURE.read_bytes(),
        )
        assert resp.status_code == 200

    def test_with_several_file_parts_the_last_one_is_the_upload(
        self, mock_db_pool, asya_user
    ) -> None:
        second = (
            b'--XTESTBOUNDARYX\r\nContent-Disposition: form-data; name="file"; filename="b.csv"\r\n'
            b"Content-Type: text/csv\r\n\r\nnot a statement\r\n"
        )
        resp = self._post_raw(
            mock_db_pool, asya_user, 'form-data; name="file"; filename="a.csv"',
            _STATEMENT_FIXTURE.read_bytes(), extra=second,
        )
        assert resp.status_code == 422
        assert "no 'Post Date' header row found" in resp.json()["detail"]

    def test_other_methods_are_not_allowed(self, mock_db_pool, asya_user) -> None:
        client = TestClient(_build_app(mock_db_pool, asya_user), raise_server_exceptions=False)
        assert client.get(self.URL).status_code == 405

    def test_filename_is_not_echoed(self, mock_db_pool, asya_user) -> None:
        resp = self._post(mock_db_pool, asya_user, b"x", name="SENTINEL7f3a.pdf")
        assert resp.status_code == 422
        assert "SENTINEL7f3a" not in resp.text

    def test_report_names_how_the_order_was_decided(self, mock_db_pool, asya_user) -> None:
        resp = self._post(mock_db_pool, asya_user, _STATEMENT_FIXTURE.read_bytes())
        assert resp.json()["order_decided_by"] == "timestamps"

    def test_non_utf8_rejected_422(self, mock_db_pool, asya_user) -> None:
        resp = self._post(mock_db_pool, asya_user, b"\xff\xfe\x00bad")
        assert resp.status_code == 422
