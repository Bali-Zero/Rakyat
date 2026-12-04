"""Router tests: a transfer is offered, and classified against, only invoices of the company that
owns the account it reached (owner rule d). Fake connection; every value invented.
"""

from __future__ import annotations

from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from backend.app.routers import accounting as accounting_module
from backend.services.accounting.companies import company_key_for_issuer
from backend.services.invoicing.entities import DEFAULT_ENTITY_KEY, ENTITIES
from backend.tests.routers.test_accounting import _build_app

BASE = "/api/crm/accounting"
ADMIN = {"id": "acct-admin", "email": "Admin@Example.Test", "role": "user"}
DEFAULT = DEFAULT_ENTITY_KEY
OTHER = next(k for k in ENTITIES if k != DEFAULT_ENTITY_KEY)
NOBODY_ACCOUNT = "0000000001"


def _client(mock_db_pool) -> TestClient:
    return TestClient(_build_app(mock_db_pool, ADMIN), raise_server_exceptions=False)


def _account(key: str) -> str:
    return ENTITIES[key].bank_account_number


def _inv(invoice_id: int, issuer: str | None, client: str = "Contoh Klien") -> dict:
    return {
        "invoice_id": invoice_id,
        "practice_id": invoice_id * 10,
        "amount_idr": 4_000_000,
        "generated_at": datetime(2026, 6, 20),
        "pph_expected_idr": 0,
        "client_name": client,
        "issuer_entity_key": issuer,
    }


# One pool for every case: no issuer (the default company's), the default company, another one.
# A client the bank text does not name: another company's invoice is then never added at the top.
STRANGER = "Orang Asing"
OPEN_POOL = [_inv(11, None, STRANGER), _inv(12, DEFAULT, STRANGER), _inv(13, OTHER, STRANGER)]
RECORDED_POOL = [_inv(21, None), _inv(22, DEFAULT), _inv(23, OTHER)]


def _txn(account: str | None) -> dict:
    return {
        "id": 3,
        "txn_date": date(2026, 6, 25),
        "amount_idr": 4_000_000,
        "direction": "credit",
        "reconciled_status": "unmatched",
        "account_number": account,
        "description": "TRF Contoh Klien",
    }


def test_an_invoice_with_no_issuer_belongs_to_the_default_company() -> None:
    assert company_key_for_issuer(None) == DEFAULT
    assert company_key_for_issuer("") == DEFAULT
    assert company_key_for_issuer(OTHER) == OTHER


@pytest.mark.parametrize(
    ("account", "open_ids", "recorded_ids"),
    [
        (_account(DEFAULT), {11, 12}, {21, 22}),
        (f"{_account(DEFAULT)}-IDR", {11, 12}, {21, 22}),
        (_account(OTHER), {13}, {23}),
        (NOBODY_ACCOUNT, set(), set()),
        (None, set(), set()),
    ],
)
def test_match_candidates_offers_only_the_receiving_companys_invoices(
    mock_db_pool, account, open_ids, recorded_ids
) -> None:
    _pool, conn = mock_db_pool
    conn.fetchrow = AsyncMock(return_value=_txn(account))
    conn.fetch = AsyncMock(side_effect=[OPEN_POOL, RECORDED_POOL, []])
    resp = _client(mock_db_pool).get(f"{BASE}/match-candidates/3")
    assert resp.status_code == 200
    body = resp.json()
    assert {c["invoice_id"] for c in body["candidates"]} == open_ids
    assert {c["invoice_id"] for c in body["recorded_candidates"]} == recorded_ids
    sql = " ".join(conn.fetchrow.await_args.args[0].split())
    assert "LEFT JOIN bank_statements bs ON bs.id = bt.statement_id" in sql


def test_the_inbox_classifies_each_transfer_against_its_own_companys_invoices(mock_db_pool) -> None:
    rows = [
        {**_txn(_account(OTHER)), "id": 3},
        {**_txn(_account(DEFAULT)), "id": 2, "amount_idr": 50_000_000},
        {**_txn(NOBODY_ACCOUNT), "id": 1},
    ]
    only_other = [_inv(13, OTHER)]
    # 50,000,000: far above the 4,000,000 transfers, so never a partial candidate of theirs.
    recorded = [
        {**_inv(22, DEFAULT), "amount_idr": 50_000_000},
        {**_inv(23, OTHER), "amount_idr": 50_000_000},
    ]
    _pool, conn = mock_db_pool
    conn.fetch = AsyncMock(side_effect=[rows, only_other, recorded, []])
    # The recorded suggestion is kept only when the link would be accepted (asked of the service).
    with patch.object(
        accounting_module, "link_outcome", return_value=SimpleNamespace(allowed=True)
    ):
        resp = _client(mock_db_pool).get(f"{BASE}/reconciliation-inbox")
    assert resp.status_code == 200
    by_id = {i["txn_id"]: i for i in resp.json()}
    # Another company's transfer meets that company's open invoice: one strong candidate, green.
    assert (by_id[3]["light"], by_id[3]["open_strong"], by_id[3]["suggestion"]["invoice_id"]) == (
        "green",
        1,
        13,
    )
    assert by_id[3]["recorded_candidates"] == 0
    # The default company's transfer sees its own recorded payment only.
    assert (by_id[2]["light"], by_id[2]["recorded_candidates"], by_id[2]["open_candidates"]) == (
        "recorded",
        1,
        0,
    )
    assert by_id[2]["suggestion"]["invoice_id"] == 22
    # An account no company owns meets no invoice at all.
    assert (by_id[1]["light"], by_id[1]["open_candidates"], by_id[1]["recorded_candidates"]) == (
        "red",
        0,
        0,
    )


def test_match_candidates_json_carries_paid_and_the_remaining_balance(mock_db_pool) -> None:
    _pool, conn = mock_db_pool
    conn.fetchrow = AsyncMock(return_value=_txn(_account(DEFAULT)))
    partly_paid = {**_inv(12, DEFAULT), "amount_idr": 10_000_000, "paid_idr": 6_000_000}
    conn.fetch = AsyncMock(side_effect=[[partly_paid], [], []])
    resp = _client(mock_db_pool).get(f"{BASE}/match-candidates/3")
    assert resp.status_code == 200
    (cand,) = resp.json()["candidates"]
    assert (cand["paid_idr"], cand["balance_idr"], cand["amount_delta_idr"]) == (6_000_000, 4_000_000, 0)
    assert cand["invoice_amount_idr"] == 10_000_000
    assert cand["reasons"][0] == "exact remaining balance (Rp 6,000,000 already paid)"


def test_a_pool_row_without_paid_reads_as_nothing_paid(mock_db_pool) -> None:
    _pool, conn = mock_db_pool
    conn.fetchrow = AsyncMock(return_value=_txn(_account(DEFAULT)))
    conn.fetch = AsyncMock(side_effect=[[_inv(12, DEFAULT)], [], []])
    (cand,) = _client(mock_db_pool).get(f"{BASE}/match-candidates/3").json()["candidates"]
    assert (cand["paid_idr"], cand["balance_idr"]) == (0, 4_000_000)



def test_a_recorded_invoice_is_matched_on_its_whole_amount_not_on_a_zero_balance(mock_db_pool) -> None:
    _pool, conn = mock_db_pool
    conn.fetchrow = AsyncMock(return_value=_txn(_account(DEFAULT)))
    recorded = {**_inv(12, DEFAULT), "amount_idr": 4_000_000, "paid_idr": 4_000_000}
    conn.fetch = AsyncMock(side_effect=[[], [recorded], []])
    body = _client(mock_db_pool).get(f"{BASE}/match-candidates/3").json()
    (cand,) = body["recorded_candidates"]
    assert (cand["paid_idr"], cand["balance_idr"], cand["amount_delta_idr"]) == (0, 4_000_000, 0)
    assert cand["reasons"][0] == "exact amount match"


def _candidates(mock_db_pool, pool, *, account=None, txn=None) -> list[dict]:
    _pool, conn = mock_db_pool
    conn.fetchrow = AsyncMock(return_value=txn or _txn(account or _account(DEFAULT)))
    conn.fetch = AsyncMock(side_effect=[pool, [], []])
    resp = _client(mock_db_pool).get(f"{BASE}/match-candidates/3")
    assert resp.status_code == 200
    return resp.json()["candidates"]


def test_the_other_companys_exact_invoice_of_the_payer_comes_first_and_flagged(mock_db_pool) -> None:
    rows = _candidates(mock_db_pool, [_inv(12, DEFAULT), _inv(13, OTHER)])
    assert [c["invoice_id"] for c in rows] == [13, 12]
    first, own = rows
    assert first["other_company"] is True
    assert first["issuer_company_key"] == OTHER
    assert first["issuer_company_name"] == ENTITIES[OTHER].company_name
    assert first["receiver_company_name"] == ENTITIES[DEFAULT].company_name
    assert "other_company" not in own  # the receiving company's own row keeps its old shape


def test_the_other_companys_invoice_net_of_pph23_is_added(mock_db_pool) -> None:
    net = {**_inv(13, OTHER), "amount_idr": 4_081_633, "pph_expected_idr": 81_633}
    rows = _candidates(mock_db_pool, [net])
    assert [(c["invoice_id"], c["other_company"]) for c in rows] == [(13, True)]


def test_the_other_companys_invoice_of_the_same_amount_but_another_client_is_not_added(
    mock_db_pool,
) -> None:
    stranger = {**_inv(13, OTHER), "client_name": "Orang Lain Sekali"}
    assert [c["invoice_id"] for c in _candidates(mock_db_pool, [_inv(12, DEFAULT), stranger])] == [12]


def test_the_other_companys_invoice_of_the_same_client_but_another_amount_is_not_added(
    mock_db_pool,
) -> None:
    near = {**_inv(13, OTHER), "amount_idr": 3_900_000}
    assert [c["invoice_id"] for c in _candidates(mock_db_pool, [_inv(12, DEFAULT), near])] == [12]


def test_a_transfer_of_an_account_no_company_owns_gets_no_other_company_invoice(mock_db_pool) -> None:
    assert _candidates(mock_db_pool, [_inv(13, OTHER)], account=NOBODY_ACCOUNT) == []


def test_the_other_companys_invoice_never_changes_the_light_nor_the_suggestion(mock_db_pool) -> None:
    rows = [{**_txn(_account(DEFAULT)), "id": 3}]
    _pool, conn = mock_db_pool
    conn.fetch = AsyncMock(side_effect=[rows, [_inv(13, OTHER)], [], []])
    resp = _client(mock_db_pool).get(f"{BASE}/reconciliation-inbox")
    assert resp.status_code == 200
    (item,) = resp.json()
    assert (item["light"], item["open_candidates"], item["suggestion"]) == ("red", 0, None)
