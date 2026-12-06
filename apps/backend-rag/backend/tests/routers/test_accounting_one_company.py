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
from backend.services.accounting.matcher import OpenInvoice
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


BANK_LINE = "TRF FR Contoh Klien 12345678901"


def _txn(account: str | None, description: str = BANK_LINE) -> dict:
    return {
        "id": 3,
        "txn_date": date(2026, 6, 25),
        "amount_idr": 4_000_000,
        "direction": "credit",
        "reconciled_status": "unmatched",
        "account_number": account,
        "description": description,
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


def _candidates(
    mock_db_pool, pool, *, account=None, description=BANK_LINE, memory_rows=()
) -> list[dict]:
    _pool, conn = mock_db_pool
    conn.fetchrow = AsyncMock(return_value=_txn(account or _account(DEFAULT), description))
    conn.fetch = AsyncMock(side_effect=[pool, [], list(memory_rows)])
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


def _inbox_item(
    mock_db_pool,
    account: str | None,
    pool: list[dict],
    recorded: list[dict] = (),
    description=BANK_LINE,
) -> dict:
    rows = [{**_txn(account, description), "id": 3}]
    _pool, conn = mock_db_pool
    conn.fetch = AsyncMock(side_effect=[rows, pool, list(recorded), []])
    with patch.object(
        accounting_module, "link_outcome", return_value=SimpleNamespace(allowed=False)
    ):
        resp = _client(mock_db_pool).get(f"{BASE}/reconciliation-inbox")
    assert resp.status_code == 200
    (item,) = resp.json()
    return item


PAID = [_inv(22, DEFAULT)]  # a paid invoice of the receiving company, of the transfer's amount


def test_the_inbox_counts_the_other_companys_invoices_on_a_row_with_only_a_paid_invoice(
    mock_db_pool,
) -> None:
    item = _inbox_item(mock_db_pool, _account(DEFAULT), [_inv(13, OTHER)], PAID)
    assert item["other_company_candidates"] == 1
    # The count is the panel's own: same rule, same rows.
    panel = _candidates(mock_db_pool, [_inv(13, OTHER)])
    assert item["other_company_candidates"] == len([c for c in panel if c.get("other_company")])
    # Never the light's input: the same row without that invoice reads the same.
    bare = _inbox_item(mock_db_pool, _account(DEFAULT), [], PAID)
    assert bare["other_company_candidates"] == 0
    for field in ("light", "open_candidates", "open_strong", "recorded_candidates", "suggestion"):
        assert item[field] == bare[field]
    assert item["open_candidates"] == 0 and item["recorded_candidates"] == 1


def test_a_row_with_an_open_invoice_of_its_own_company_is_not_counted(mock_db_pool) -> None:
    item = _inbox_item(mock_db_pool, _account(DEFAULT), [_inv(12, DEFAULT), _inv(13, OTHER)], PAID)
    assert item["open_candidates"] == 1
    assert item["other_company_candidates"] is None


def test_a_row_with_no_paid_invoice_is_not_counted(mock_db_pool) -> None:
    item = _inbox_item(mock_db_pool, _account(DEFAULT), [_inv(13, OTHER)])
    assert item["recorded_candidates"] == 0
    assert item["other_company_candidates"] is None


def test_an_inbox_row_of_an_account_no_company_owns_is_not_counted(mock_db_pool) -> None:
    # No company owns it, so it has no paid invoice of its own to count on: null, never a number.
    item = _inbox_item(mock_db_pool, NOBODY_ACCOUNT, [_inv(13, OTHER)], [_inv(23, OTHER)])
    assert item["recorded_candidates"] == 0
    assert item["other_company_candidates"] is None
    assert _candidates(mock_db_pool, [_inv(13, OTHER)], account=NOBODY_ACCOUNT) == []


def test_a_counted_row_with_two_promoted_invoices_gets_two(mock_db_pool) -> None:
    item = _inbox_item(
        mock_db_pool, _account(DEFAULT), [_inv(13, OTHER), _inv(14, OTHER)], PAID
    )
    assert item["other_company_candidates"] == 2


def _recorded_panel(mock_db_pool, recorded: list[dict]) -> list[dict]:
    _pool, conn = mock_db_pool
    conn.fetchrow = AsyncMock(return_value=_txn(_account(DEFAULT)))
    conn.fetch = AsyncMock(side_effect=[[], recorded, []])
    with patch.object(accounting_module, "link_outcome", return_value=None):
        resp = _client(mock_db_pool).get(f"{BASE}/match-candidates/3")
    assert resp.status_code == 200
    return resp.json()["recorded_candidates"]


def _better_paid(n: int) -> list[dict]:
    # Paid invoices of another amount, inside the window and naming the payer: they rank above
    # an exact one that is out of the window and names nobody.
    return [
        {**_inv(100 + k, DEFAULT), "amount_idr": 8_000_000, "client_name": "Contoh Klien"}
        for k in range(n)
    ]


FAR_EXACT = {**_inv(99, DEFAULT, STRANGER), "generated_at": datetime(2025, 1, 1)}


def test_the_panel_lists_every_paid_invoice_the_row_counts_past_the_twenty(mock_db_pool) -> None:
    recorded = [*_better_paid(20), FAR_EXACT]
    item = _inbox_item(mock_db_pool, _account(DEFAULT), [], recorded)
    assert (item["recorded_candidates"], item["other_company_candidates"]) == (1, 0)
    shown = _recorded_panel(mock_db_pool, recorded)
    assert len(shown) == 21
    assert shown[-1]["invoice_id"] == 99
    assert shown[-1]["reasons"][0] == "exact amount match"


def test_with_nineteen_better_paid_invoices_the_panel_list_is_the_old_one(mock_db_pool) -> None:
    recorded = [*_better_paid(19), FAR_EXACT]
    shown = _recorded_panel(mock_db_pool, recorded)
    assert len(shown) == 20
    from backend.services.accounting.matcher import rank_candidates

    old = rank_candidates(
        transfer_amount_idr=4_000_000,
        transfer_date=date(2026, 6, 25),
        payer_memo=BANK_LINE,
        open_invoices=_pool_invoices(recorded),
        payer_memory={},
    )
    assert [c["invoice_id"] for c in shown] == [c.invoice_id for c in old]


def _pool_invoices(rows: list[dict]) -> list:
    return [
        OpenInvoice(
            invoice_id=r["invoice_id"],
            practice_id=r["practice_id"],
            client_name=r["client_name"],
            amount_idr=r["amount_idr"],
            generated_at=r["generated_at"].date(),
            issuer_entity_key=r["issuer_entity_key"],
        )
        for r in rows
    ]


def test_the_other_company_ranking_runs_only_on_invoices_whose_client_the_payer_names(
    mock_db_pool,
) -> None:
    named = OpenInvoice(
        invoice_id=13, practice_id=130, client_name="Contoh Klien", amount_idr=4_000_000,
        generated_at=date(2026, 6, 20), issuer_entity_key=OTHER,
    )
    strangers = [
        OpenInvoice(
            invoice_id=14 + n, practice_id=140 + n, client_name=f"Orang Lain {n}",
            amount_idr=4_000_000, generated_at=date(2026, 6, 20), issuer_entity_key=OTHER,
        )
        for n in range(5)
    ]
    undated = OpenInvoice(
        invoice_id=30, practice_id=300, client_name="Contoh Klien", amount_idr=4_000_000,
        generated_at=None, issuer_entity_key=OTHER,
    )
    other_amount = OpenInvoice(
        invoice_id=31, practice_id=310, client_name="Contoh Klien", amount_idr=9_000_000,
        generated_at=date(2026, 6, 20), issuer_entity_key=OTHER,
    )
    own = OpenInvoice(
        invoice_id=12, practice_id=120, client_name="Contoh Klien", amount_idr=4_000_000,
        generated_at=date(2026, 6, 20), issuer_entity_key=DEFAULT,
    )
    seen: list[list[int]] = []
    real = accounting_module.rank_candidates

    def spy(**kwargs):
        seen.append([i.invoice_id for i in kwargs["open_invoices"]])
        return real(**kwargs)

    with patch.object(accounting_module, "rank_candidates", spy):
        found = accounting_module._other_company_candidates(
            [own, named, undated, other_amount, *strangers], DEFAULT, remaining=4_000_000, tx=_txn(_account(DEFAULT))
        )
    assert [c["invoice_id"] for c in found] == [13]
    assert seen == [[13]]


ANA_LINE = "TRF FR Ana Putri 12345678901"


def _ana(invoice_id: int, issuer: str, client: str = "Ana Putri", **over) -> dict:
    return {**_inv(invoice_id, issuer, client), **over}


def _ids(rows: list[dict]) -> list[int]:
    return [c["invoice_id"] for c in rows]


def test_the_exact_name_is_promoted(mock_db_pool) -> None:
    assert _ids(_candidates(mock_db_pool, [_ana(13, OTHER)], description=ANA_LINE)) == [13]


def test_an_undated_invoice_of_the_other_company_is_not_promoted(mock_db_pool) -> None:
    undated = _ana(13, OTHER, generated_at=None)
    assert _ids(_candidates(mock_db_pool, [_ana(12, DEFAULT), undated], description=ANA_LINE)) == [12]


@pytest.mark.parametrize(
    "line",
    [
        "TRF FR Ana Put 12345678901",
        "TRF FR Ana 12345678901",
        "TRF FR Put Ana 12345678901",
        "TRF FR Ana Putri Wij 12345678901",
    ],
)
def test_a_cut_missing_extra_or_reordered_word_is_not_promoted(mock_db_pool, line) -> None:
    assert _candidates(mock_db_pool, [_ana(13, OTHER)], description=line) == []


def test_a_near_name_is_not_promoted(mock_db_pool) -> None:
    near = _ana(13, OTHER, "Ani Putri")
    assert _ids(_candidates(mock_db_pool, [_ana(12, DEFAULT), near], description=ANA_LINE)) == [12]


def test_payer_memory_pointing_to_another_client_is_not_promoted(mock_db_pool) -> None:
    clara = _ana(13, OTHER, "Clara Sample", client_id=77)
    memory = [
        {"bank_txn_id": n, "description": ANA_LINE, "client_id": 77} for n in (1, 2)
    ]
    rows = _candidates(
        mock_db_pool, [_ana(12, DEFAULT), clara], description=ANA_LINE, memory_rows=memory
    )
    assert _ids(rows) == [12]


def test_an_invoice_number_of_another_client_in_the_memo_is_not_promoted(mock_db_pool) -> None:
    clara = _ana(13, OTHER, "Clara Sample", invoice_number="INV-202606-00013")
    line = ANA_LINE + " INV-202606-00013"
    assert _ids(_candidates(mock_db_pool, [_ana(12, DEFAULT), clara], description=line)) == [12]


@pytest.mark.parametrize(("generated", "promoted"), [(datetime(2026, 4, 26), True), (datetime(2026, 4, 25), False)])
def test_only_an_invoice_inside_the_sixty_day_window_is_promoted(
    mock_db_pool, generated, promoted
) -> None:
    # The transfer is dated 2026-06-25: 60 days back is in, 61 days back is out.
    old = _ana(13, OTHER, generated_at=generated)
    rows = _candidates(mock_db_pool, [_ana(12, DEFAULT), old], description=ANA_LINE)
    assert _ids(rows) == ([13, 12] if promoted else [12])


def test_at_most_three_are_promoted_and_the_own_strong_exact_stays(mock_db_pool) -> None:
    others = [_ana(100 + n, OTHER) for n in range(20)]
    rows = _candidates(mock_db_pool, [_ana(12, DEFAULT), *others], description=ANA_LINE)
    assert len(rows) == 4
    assert [c.get("other_company", False) for c in rows] == [True, True, True, False]
    assert rows[-1]["invoice_id"] == 12


def test_the_own_list_gives_up_only_the_places_the_promoted_took(mock_db_pool) -> None:
    own = [_ana(200 + n, DEFAULT, f"Own Client{n}", amount_idr=4_000_000) for n in range(25)]
    rows = _candidates(mock_db_pool, [*own, _ana(13, OTHER)], description=ANA_LINE)
    assert len(rows) == 20 and rows[0]["invoice_id"] == 13


def test_the_three_newest_eligible_invoices_are_promoted_in_that_order(mock_db_pool) -> None:
    pool = [
        _ana(100 + n, OTHER, generated_at=datetime(2026, 6, 1 + n)) for n in (3, 0, 2, 1)
    ] + [_ana(12, DEFAULT)]
    rows = _candidates(mock_db_pool, pool, description=ANA_LINE)
    assert _ids(rows)[:3] == [103, 102, 101]
    assert _ids(rows)[3] == 12 and len(rows) == 4
