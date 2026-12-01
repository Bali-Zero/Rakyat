"""Router tests of the set-aside status: the action, its label and the reader allowlists.

Fake connection (conftest `mock_db_pool`); the SQL itself is proved against a real database in
services/test_accounting_set_aside_integration.py. All values invented.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

import backend.app.routers.accounting as accounting_module
from backend.services.accounting import done_today_service
from backend.services.accounting.reconcile_service import ActionResult
from backend.tests.routers.test_accounting import _build_app

BASE = "/api/crm/accounting"
ADMIN = {"id": "acct-admin", "email": "Admin@Example.Test", "role": "user"}
OUTSIDER = {"id": "x", "email": "random@example.test", "role": "user"}
BODY = {"bank_txn_id": 1, "reason": "transfer of a client of the agent"}


def _client(mock_db_pool, user=ADMIN) -> TestClient:
    return TestClient(_build_app(mock_db_pool, user), raise_server_exceptions=False)


def test_both_endpoints_are_admin_only(mock_db_pool) -> None:
    with patch.object(
        accounting_module.reconcile_service, "set_aside_transaction", AsyncMock()
    ) as svc:
        post = _client(mock_db_pool, OUTSIDER).post(f"{BASE}/set-aside-transaction", json=BODY)
        get = _client(mock_db_pool, OUTSIDER).get(f"{BASE}/set-aside-label")
    assert post.status_code == get.status_code == 403
    assert post.json() == {"detail": "Accounting access denied"}
    assert not svc.called


def test_set_aside_passes_the_reason_and_the_lowercased_identity(mock_db_pool) -> None:
    svc = AsyncMock(return_value=ActionResult(1, "set_aside", 9))
    with patch.object(accounting_module.reconcile_service, "set_aside_transaction", svc):
        resp = _client(mock_db_pool).post(f"{BASE}/set-aside-transaction", json=BODY)
    assert resp.status_code == 200
    assert resp.json() == {
        "bank_txn_id": 1,
        "reconciled_status": "set_aside",
        "reconciliation_log_id": 9,
    }
    kw = svc.await_args.kwargs
    assert (kw["bank_txn_id"], kw["reason"], kw["set_by"]) == (
        1,
        BODY["reason"],
        "admin@example.test",
    )


@pytest.mark.parametrize("bad", [True, "5", 5.0, None, [5]], ids=repr)
def test_an_id_that_is_not_a_json_integer_is_422_and_reaches_no_action(mock_db_pool, bad) -> None:
    with patch.object(
        accounting_module.reconcile_service, "set_aside_transaction", AsyncMock()
    ) as svc:
        resp = _client(mock_db_pool).post(
            f"{BASE}/set-aside-transaction", json={**BODY, "bank_txn_id": bad}
        )
    assert resp.status_code == 422
    assert not svc.called


def test_the_real_service_refusal_is_a_coded_422_and_never_echoes_the_reason(
    mock_db_pool, caplog
) -> None:
    _pool, conn = mock_db_pool
    conn.fetchrow = AsyncMock(
        return_value={
            "direction": "credit",
            "reconciled_status": "matched",
            "amount_idr": 1,
            "txn_date": None,
            "matched_practice_id": None,
            "matched_invoice_id": None,
        }
    )
    sentinel = "alasan-rahasia-contoh"
    with caplog.at_level(logging.DEBUG):
        resp = _client(mock_db_pool).post(
            f"{BASE}/set-aside-transaction", json={"bank_txn_id": 41, "reason": sentinel}
        )
    assert resp.status_code == 422
    assert resp.json() == {
        "detail": "bank transaction 41 is not unmatched or ignored",
        "code": "not_set_asideable",
    }
    assert sentinel not in resp.text and sentinel not in caplog.text
    conn.execute.assert_not_called()


def test_an_unfit_reason_is_refused_with_fixed_text(mock_db_pool) -> None:
    resp = _client(mock_db_pool).post(
        f"{BASE}/set-aside-transaction", json={"bank_txn_id": 41, "reason": "ab"}
    )
    assert resp.status_code == 422
    assert resp.json()["detail"] == "reason must be 3 to 200 printable characters"


@pytest.mark.parametrize(
    ("configured", "expected"),
    [(None, None), ("", None), ("   ", None), (" Agent Label ", "Agent Label")],
)
def test_the_label_is_the_stripped_setting_or_null(mock_db_pool, configured, expected) -> None:
    with patch.object(accounting_module, "settings") as s:
        s.owner_agent_label = configured
        resp = _client(mock_db_pool).get(f"{BASE}/set-aside-label")
    assert resp.status_code == 200
    assert resp.json() == {"label": expected}


def test_the_bank_transactions_filter_accepts_set_aside_and_still_refuses_others(
    mock_db_pool,
) -> None:
    _pool, conn = mock_db_pool
    conn.fetch = AsyncMock(return_value=[])
    client = _client(mock_db_pool)
    ok = client.get(f"{BASE}/bank-transactions", params={"reconciled_status": "set_aside"})
    bad = client.get(f"{BASE}/bank-transactions", params={"reconciled_status": "set-aside"})
    assert ok.status_code == 200 and conn.fetch.await_args.args[1] == "set_aside"
    assert bad.status_code == 422


def test_done_today_reads_an_unknown_status_safely_and_says_so_once(mock_db_pool, caplog) -> None:
    _pool, conn = mock_db_pool
    row = {
        "txn_id": 1,
        "txn_date": datetime(2026, 11, 17).date(),
        "amount_idr": 4_000_000,
        "description": "TRF",
        "reconciled_status": "a_future_status",
        "confirmed_at": datetime(2026, 11, 18, 3, 0, tzinfo=UTC),
        "invoice_number": "INV-1",
        "client_name": "PT CONTOH SATU",
    }
    conn.fetch = AsyncMock(return_value=[row, {**row, "txn_id": 2}])
    done_today_service._warned_statuses.clear()
    now = datetime(2026, 11, 18, 10, 30, tzinfo=ZoneInfo("Asia/Makassar"))
    with (
        patch.object(accounting_module, "_wita_now", return_value=now),
        caplog.at_level(logging.WARNING),
    ):
        resp = _client(mock_db_pool).get(f"{BASE}/done-today")
    assert resp.status_code == 200
    assert resp.json()["counts"]["total"] == 2
    assert [r.getMessage() for r in caplog.records].count(
        "done today: unknown reconciled_status 'a_future_status', read as ignored"
    ) == 1
