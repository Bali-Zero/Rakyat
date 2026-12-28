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
from backend.services.accounting.matcher import OpenInvoice, rank_candidates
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


def test_a_row_whose_account_key_owns_a_paid_invoice_but_no_company_is_counted_zero(
    mock_db_pool,
) -> None:
    # The one way into the inbox's "no company owns the account" branch of the count: the row's
    # key is the synthetic account key, and a paid invoice carries that very text as its stored
    # issuer, so the row has a paid invoice of its "own" and no open one. No writer produces such
    # an issuer; the column is free text. The count is then 0, never a promotion.
    key = f"account:{NOBODY_ACCOUNT}"
    item = _inbox_item(mock_db_pool, NOBODY_ACCOUNT, [_inv(13, OTHER)], [_inv(23, key)])
    assert (item["open_candidates"], item["recorded_candidates"]) == (0, 1)
    assert item["other_company_candidates"] == 0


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


def test_a_counted_row_whose_paid_invoice_ranks_below_twenty_opens_paid_first_and_cut(
    mock_db_pool,
) -> None:
    recorded = [*_better_paid(20), FAR_EXACT]
    item = _inbox_item(mock_db_pool, _account(DEFAULT), [], recorded)
    # The group's conditions: no open invoice, none promoted, one paid invoice of the amount.
    assert (item["open_candidates"], item["other_company_candidates"]) == (0, 0)
    assert item["recorded_candidates"] == 1
    _pool, conn = mock_db_pool
    conn.fetchrow = AsyncMock(return_value=_txn(_account(DEFAULT)))
    conn.fetch = AsyncMock(side_effect=[[], recorded, []])
    with patch.object(accounting_module, "link_outcome", return_value=None):
        body = _client(mock_db_pool).get(f"{BASE}/match-candidates/3").json()
    shown = body["recorded_candidates"]
    # The paid invoice the light counted comes first (first tier), and the server says it cut.
    assert shown[0]["invoice_id"] == 99
    assert shown[0]["reasons"][0] == "exact amount match"
    assert len(shown) == 20
    assert body["recorded_cut"] is True


def _main_other_company_candidates(invoices, company_key, *, remaining, tx):
    """Main's function as it stood before the pre-ranking checks: the reference."""
    ENT = accounting_module.ENTITIES
    if company_key is None:
        return []
    others = {
        i.invoice_id: i
        for i in invoices
        if (issuer := company_key_for_issuer(i.issuer_entity_key)) in ENT and issuer != company_key
    }
    ranked = rank_candidates(
        transfer_amount_idr=remaining,
        transfer_date=tx["txn_date"],
        payer_memo=tx["description"] or "",
        open_invoices=sorted(
            others.values(),
            key=lambda i: (i.generated_at or date.min, i.invoice_id),
            reverse=True,
        ),
        limit=len(others),
    )
    items = []
    for c in ranked:
        inv = others[c.invoice_id]
        if (
            c.amount_relation not in ("exact", "net")
            or not c.in_window
            or inv.generated_at is None
            or not accounting_module.payer_line_names_client(tx["description"] or "", inv.client_name)
        ):
            continue
        items.append(c.invoice_id)
    return items[: accounting_module.MAX_PROMOTED]


def test_a_pool_with_duplicate_invoice_ids_gets_the_result_main_gives(mock_db_pool) -> None:
    def inv(invoice_id, client):
        return OpenInvoice(
            invoice_id=invoice_id, practice_id=invoice_id * 10, client_name=client,
            amount_idr=4_000_000, generated_at=date(2026, 6, 20), issuer_entity_key=OTHER,
        )

    tx = _txn(_account(DEFAULT))
    pools = [
        [inv(13, "Contoh Klien"), inv(13, STRANGER)],  # the later duplicate wins: no promotion
        [inv(13, STRANGER), inv(13, "Contoh Klien")],  # the later duplicate wins: promoted
        [inv(13, "Contoh Klien"), inv(13, "Contoh Klien"), inv(14, "Contoh Klien")],
    ]
    for pool in pools:
        mine = [
            c["invoice_id"]
            for c in accounting_module._other_company_candidates(
                pool, DEFAULT, remaining=4_000_000, tx=tx
            )
        ]
        assert mine == _main_other_company_candidates(pool, DEFAULT, remaining=4_000_000, tx=tx)
    assert [
        c["invoice_id"]
        for c in accounting_module._other_company_candidates(
            pools[0], DEFAULT, remaining=4_000_000, tx=tx
        )
    ] == []


def _survivors(n: int) -> list[dict]:
    # Invoices of the other company, dated, exact and naming the payer: all pass the three
    # checks that need no ranking.
    return [{**_inv(200 + k, OTHER), "client_name": "Contoh Klien"} for k in range(n)]


def test_a_counted_row_with_more_survivors_than_the_cap_is_not_counted(mock_db_pool) -> None:
    cap = accounting_module.OTHER_COMPANY_COUNT_CAP
    over = _inbox_item(mock_db_pool, _account(DEFAULT), _survivors(cap + 1), PAID)
    assert over["other_company_candidates"] is None
    assert (over["open_candidates"], over["recorded_candidates"]) == (0, 1)
    at_cap = _inbox_item(mock_db_pool, _account(DEFAULT), _survivors(cap), PAID)
    assert at_cap["other_company_candidates"] == accounting_module.MAX_PROMOTED
    two = _inbox_item(mock_db_pool, _account(DEFAULT), _survivors(2), PAID)
    assert two["other_company_candidates"] == 2


def test_the_cap_is_twenty_survivors_whatever_the_constant_reads(mock_db_pool) -> None:
    # A fixed fixture: 21 survivors are past the cap, 20 are not. A cap read from the module alone
    # would let a cap of 100 pass.
    assert accounting_module.OTHER_COMPANY_COUNT_CAP == 20
    past = _inbox_item(mock_db_pool, _account(DEFAULT), _survivors(21), PAID)
    assert past["other_company_candidates"] is None
    at = _inbox_item(mock_db_pool, _account(DEFAULT), _survivors(20), PAID)
    assert at["other_company_candidates"] == 3


def test_the_cap_keeps_the_inbox_from_ranking_the_many_survivors(mock_db_pool) -> None:
    # The work bound itself: past the cap the survivors are never ranked, row after row.
    calls = []
    real = accounting_module.rank_candidates

    def spy(**kwargs):
        calls.append(len(kwargs["open_invoices"]))
        return real(**kwargs)

    cap = accounting_module.OTHER_COMPANY_COUNT_CAP
    with patch.object(accounting_module, "rank_candidates", spy):
        _inbox_item(mock_db_pool, _account(DEFAULT), _survivors(cap + 1), PAID)
    assert cap + 1 not in calls


def test_the_panel_is_not_capped_and_still_promotes_its_top_three(mock_db_pool) -> None:
    rows = _candidates(mock_db_pool, _survivors(accounting_module.OTHER_COMPANY_COUNT_CAP + 1))
    promoted = [c for c in rows if c.get("other_company")]
    assert len(promoted) == accounting_module.MAX_PROMOTED


def test_the_inbox_count_of_a_partly_applied_transfer_uses_what_is_left(mock_db_pool) -> None:
    rows = [{**_txn(_account(DEFAULT)), "id": 3, "applied_idr": 1_000_000}]
    remainder_invoice = {**_inv(13, OTHER), "amount_idr": 3_000_000}
    paid = [{**_inv(22, DEFAULT), "amount_idr": 3_000_000}]
    _pool, conn = mock_db_pool
    conn.fetch = AsyncMock(side_effect=[rows, [remainder_invoice], paid, []])
    with patch.object(
        accounting_module, "link_outcome", return_value=SimpleNamespace(allowed=False)
    ):
        resp = _client(mock_db_pool).get(f"{BASE}/reconciliation-inbox")
    assert resp.status_code == 200
    (item,) = resp.json()
    assert (item["open_candidates"], item["recorded_candidates"]) == (0, 1)
    assert item["other_company_candidates"] == 1


def test_the_inbox_stops_checking_names_once_past_the_cap(mock_db_pool) -> None:
    cap = accounting_module.OTHER_COMPANY_COUNT_CAP
    calls = []
    real = accounting_module.payer_line_names_client

    def spy(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)

    with patch.object(accounting_module, "payer_line_names_client", spy):
        item = _inbox_item(mock_db_pool, _account(DEFAULT), _survivors(cap + 30), PAID)
    assert item["other_company_candidates"] is None
    assert len(calls) <= cap + 1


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


# The panel's paid list: what the light counts survives the cut, and the server says the cut.
OUT_OF_WINDOW = datetime(2025, 1, 1)


def _paid_panel(mock_db_pool, recorded: list[dict]) -> dict:
    _pool, conn = mock_db_pool
    conn.fetchrow = AsyncMock(return_value=_txn(_account(DEFAULT)))
    conn.fetch = AsyncMock(side_effect=[[], recorded, []])
    with patch.object(accounting_module, "link_outcome", new=AsyncMock(return_value=None)):
        resp = _client(mock_db_pool).get(f"{BASE}/match-candidates/3")
    assert resp.status_code == 200
    return resp.json()


def _fx(n: int) -> dict:
    # In the FX band of the 4,000,000 transfer, in the window, naming the payer.
    return {**_inv(100 + n, DEFAULT), "amount_idr": 4_020_000 + n * 1_000}


def _exact_unnamed(invoice_id: int = 900, **over) -> dict:
    return {**_inv(invoice_id, DEFAULT, STRANGER), "generated_at": OUT_OF_WINDOW, **over}


def test_the_exact_paid_invoice_beyond_twenty_fx_ones_is_cut_now_that_the_band_counts(
    mock_db_pool,
) -> None:
    # The FX band counts as the amount, so the 21 FX paid invoices are the first tier themselves
    # and the unnamed out-of-window exact one ranks last of the 22: the cut takes it.
    body = _paid_panel(mock_db_pool, [*(_fx(n) for n in range(21)), _exact_unnamed()])
    ids = _ids(body["recorded_candidates"])
    assert len(ids) == 20 and ids == [100 + n for n in range(20)]
    assert body["recorded_cut"] is True
    assert body["recorded_same_amount"] == 22


def test_the_exact_paid_invoice_beyond_twenty_partial_ones_is_listed(mock_db_pool) -> None:
    partial = [{**_inv(100 + n, DEFAULT), "amount_idr": 6_000_000 + n} for n in range(20)]
    body = _paid_panel(mock_db_pool, [*partial, _exact_unnamed()])
    ids = _ids(body["recorded_candidates"])
    assert len(ids) == 20 and ids[0] == 900
    assert body["recorded_cut"] is True


def test_the_net_of_pph23_paid_invoice_beyond_twenty_partial_ones_is_listed(mock_db_pool) -> None:
    partial = [{**_inv(100 + n, DEFAULT), "amount_idr": 6_000_000 + n} for n in range(20)]
    net = _exact_unnamed(901, amount_idr=4_081_633, pph_expected_idr=81_633)
    body = _paid_panel(mock_db_pool, [*partial, net])
    ids = _ids(body["recorded_candidates"])
    assert len(ids) == 20 and ids[0] == 901
    assert body["recorded_cut"] is True


def test_twenty_or_fewer_paid_candidates_all_show_in_their_rank_order(mock_db_pool) -> None:
    # Nineteen FX and the unnamed out-of-window exact one are all of the amount now: a single
    # tier, main's rank order (the named, in-window FX ones first: the unnamed exact one's 0.7 is
    # halved outside the window), 20 candidates all there, none cut.
    pool = [*(_fx(n) for n in range(19)), _exact_unnamed()]
    body = _paid_panel(mock_db_pool, pool)
    ids = _ids(body["recorded_candidates"])
    assert ids == [*(100 + n for n in range(19)), 900]
    assert body["recorded_cut"] is False
    assert body["recorded_same_amount"] == 20


def test_where_the_counted_paid_invoices_already_lead_the_list_is_main_s_rank_order(
    mock_db_pool,
) -> None:
    # Where the first tier already leads, the order is exactly main's rank order.
    named_exact = [{**_inv(300 + n, DEFAULT), "amount_idr": 4_000_000} for n in range(3)]
    mixed = [*(_fx(n) for n in range(10)), *named_exact]
    on_main = rank_candidates(
        transfer_amount_idr=4_000_000,
        transfer_date=date(2026, 6, 25),
        payer_memo=BANK_LINE,
        open_invoices=[
            OpenInvoice(
                invoice_id=i["invoice_id"],
                practice_id=i["practice_id"],
                client_name=i["client_name"],
                amount_idr=i["amount_idr"],
                generated_at=i["generated_at"].date(),
            )
            for i in mixed
        ],
    )
    body = _paid_panel(mock_db_pool, mixed)
    assert _ids(body["recorded_candidates"]) == [c.invoice_id for c in on_main]
    assert {c.invoice_id for c in on_main[:3]} == {300, 301, 302}
    assert body["recorded_cut"] is False
    only_fx = _paid_panel(mock_db_pool, [_fx(n) for n in range(5)])
    assert only_fx["recorded_cut"] is False and len(only_fx["recorded_candidates"]) == 5
    nothing = _paid_panel(mock_db_pool, [])
    assert nothing["recorded_candidates"] == [] and nothing["recorded_cut"] is False


def test_exactly_twenty_paid_candidates_are_not_a_cut(mock_db_pool) -> None:
    body = _paid_panel(mock_db_pool, [_fx(n) for n in range(20)])
    assert len(body["recorded_candidates"]) == 20 and body["recorded_cut"] is False


def test_a_cut_paid_list_of_the_amount_keeps_the_rank_order(mock_db_pool) -> None:
    # The FX band counts as the amount, so the 23 of the amount (21 FX, 2 exact unnamed) are a
    # single tier. The ranking puts the 21 named, in-window FX ones above the two unnamed exact
    # ones (their 0.7 is halved by the date window); the FX ones tie on confidence and the matcher
    # breaks the tie by the smaller amount difference, which grows with n, so the list is 100..119
    # and the cut drops the 21st FX one and both exact ones. The count stays exact.
    pool = [*(_fx(n) for n in range(21)), _exact_unnamed(), _exact_unnamed(902)]
    body = _paid_panel(mock_db_pool, pool)
    assert _ids(body["recorded_candidates"]) == [100 + n for n in range(20)]
    assert body["recorded_cut"] is True
    assert body["recorded_same_amount"] == 23


def test_a_cut_paid_list_asks_link_outcome_for_the_twenty_shown_with_the_remainder(
    mock_db_pool,
) -> None:
    _pool, conn = mock_db_pool
    # 4,000,000 received, 1,000,000 applied: the remainder 3,000,000 is what each outcome is asked.
    conn.fetchrow = AsyncMock(return_value={**_txn(_account(DEFAULT)), "applied_idr": 1_000_000})
    partial = [{**_inv(100 + n, DEFAULT), "amount_idr": 6_000_000 + n} for n in range(20)]
    pool = [
        *partial,
        _exact_unnamed(950, amount_idr=3_000_000),
        _exact_unnamed(951, amount_idr=3_000_000),
    ]
    conn.fetch = AsyncMock(side_effect=[[], pool, []])
    outcome = AsyncMock(return_value=None)
    with patch.object(accounting_module, "link_outcome", new=outcome):
        resp = _client(mock_db_pool).get(f"{BASE}/match-candidates/3")
    body = resp.json()
    shown = _ids(body["recorded_candidates"])
    assert body["recorded_cut"] is True and len(shown) == 20 and shown[:2] == [950, 951]
    # One query per invoice shown, none for the two the cut dropped, each with the remainder.
    assert outcome.await_count == 20
    assert [call.kwargs["invoice_id"] for call in outcome.await_args_list] == shown
    assert {call.kwargs["transfer_idr"] for call in outcome.await_args_list} == {3_000_000}


def test_the_lights_paid_count_skips_the_fx_band_the_panels_first_tier_counts(
    mock_db_pool,
) -> None:
    pool = [*(_fx(n) for n in range(21)), _exact_unnamed(), _exact_unnamed(902)]
    body = _paid_panel(mock_db_pool, pool)
    # The panel's first tier counts the FX band too: every shown candidate is of the amount and
    # recorded_same_amount is the tier's count over the whole ranking. The light's recorded
    # count stays exact/net only (fx=False), so it is 2.
    first_tier = [
        c
        for c in body["recorded_candidates"]
        if any(
            r.startswith(("exact amount match", "matches amount net of PPh23", "FX difference"))
            for r in c["reasons"]
        )
    ]
    _pool, conn = mock_db_pool
    conn.fetch = AsyncMock(side_effect=[[_txn(_account(DEFAULT))], [], pool, []])
    with patch.object(
        accounting_module, "link_outcome", new=AsyncMock(return_value=SimpleNamespace(allowed=True))
    ):
        inbox = _client(mock_db_pool).get(f"{BASE}/reconciliation-inbox").json()
    (row,) = inbox
    assert row["recorded_candidates"] == 2
    assert len(first_tier) == 20
    assert body["recorded_same_amount"] == 23
    assert _ids(body["recorded_candidates"])[:2] == [100, 101]


def test_invoices_the_ranking_drops_are_not_a_cut(mock_db_pool) -> None:
    # 50,000,000 and up: the transfer is under MIN_PARTIAL_FRACTION of each, so none is a candidate.
    noise = [{**_inv(200 + n, DEFAULT), "amount_idr": 50_000_000 + n} for n in range(21)]
    body = _paid_panel(mock_db_pool, [*noise, _exact_unnamed()])
    assert _ids(body["recorded_candidates"]) == [900]
    assert body["recorded_cut"] is False


def test_a_partly_applied_transfer_selects_on_its_remainder(mock_db_pool) -> None:
    _pool, conn = mock_db_pool
    # 4,000,000 received, 1,000,000 already applied: 3,000,000 is what the invoices are met with.
    conn.fetchrow = AsyncMock(return_value={**_txn(_account(DEFAULT)), "applied_idr": 1_000_000})
    partial = [{**_inv(100 + n, DEFAULT), "amount_idr": 6_000_000 + n} for n in range(20)]
    remainder_exact = _exact_unnamed(950, amount_idr=3_000_000)
    whole_amount = _exact_unnamed(951, amount_idr=4_000_000)
    conn.fetch = AsyncMock(side_effect=[[], [*partial, whole_amount, remainder_exact], []])
    with patch.object(accounting_module, "link_outcome", new=AsyncMock(return_value=None)):
        resp = _client(mock_db_pool).get(f"{BASE}/match-candidates/3")
    body = resp.json()
    ids = _ids(body["recorded_candidates"])
    assert body["transfer_amount_idr"] == 3_000_000
    assert len(ids) == 20 and ids[0] == 950 and 951 not in ids[:1]
    assert body["recorded_cut"] is True


def test_a_paid_fx_band_invoice_of_the_amount_leads_tier_1_on_a_cut_list(mock_db_pool) -> None:
    # Twenty other-amount paid invoices rank above it, but the first tier is exact, net or FX
    # band: it leads the list all the same, and the count says it is the only one of the amount.
    fx_of_amount = {
        **_inv(900, DEFAULT, STRANGER),
        "amount_idr": 4_020_000,
        "generated_at": OUT_OF_WINDOW,
    }
    body = _paid_panel(mock_db_pool, [*_better_paid(20), fx_of_amount])
    shown = body["recorded_candidates"]
    assert len(shown) == 20 and shown[0]["invoice_id"] == 900
    assert shown[0]["reasons"][0].startswith("FX difference")
    assert body["recorded_cut"] is True
    assert body["recorded_same_amount"] == 1


def test_recorded_same_amount_counts_exact_net_and_fx_band_paid_invoices(mock_db_pool) -> None:
    # 25 other-amount paid invoices fill the ranking (cut true), and the count is exactly the
    # three of the amount: an exact, a net of PPh23 and an FX-band one, in rank order first.
    others = [{**_inv(200 + n, DEFAULT), "amount_idr": 6_000_000 + n} for n in range(25)]
    exact = _exact_unnamed(900)
    net = _exact_unnamed(901, amount_idr=4_081_633, pph_expected_idr=81_633)
    fx = _exact_unnamed(902, amount_idr=4_020_000)
    body = _paid_panel(mock_db_pool, [*others, exact, net, fx])
    ids = _ids(body["recorded_candidates"])
    assert len(ids) == 20 and ids[:3] == [900, 901, 902]
    assert body["recorded_cut"] is True
    assert body["recorded_same_amount"] == 3


def test_open_same_amount_counts_the_companys_own_beyond_the_cut(mock_db_pool) -> None:
    # Twenty partials that name the payer fill the list and push out the nameless FX-band one:
    # the count still holds it, so the page knows that its group of two is not whole. The other
    # company's exact invoice is promoted to the head of the list and is not in the count.
    partials = [{**_inv(200 + n, DEFAULT), "amount_idr": 6_000_000 + n} for n in range(20)]
    exact = _inv(900, DEFAULT)
    net = {**_inv(901, DEFAULT), "amount_idr": 4_081_633, "pph_expected_idr": 81_633}
    fx = {**_inv(902, DEFAULT, STRANGER), "amount_idr": 4_020_000}
    _pool, conn = mock_db_pool
    conn.fetchrow = AsyncMock(return_value=_txn(_account(DEFAULT)))
    conn.fetch = AsyncMock(side_effect=[[*partials, exact, net, fx, _inv(13, OTHER)], [], []])
    body = _client(mock_db_pool).get(f"{BASE}/match-candidates/3").json()
    ids = _ids(body["candidates"])
    assert len(ids) == 20 and ids[:3] == [13, 900, 901] and 902 not in ids
    assert body["open_same_amount"] == 3


def test_twenty_three_paid_of_the_amount_count_23_and_twenty_are_listed(mock_db_pool) -> None:
    # All 23 of the amount: the count is 23, the list holds the 20 likeliest, all of the amount.
    pool = [_exact_unnamed(900 + n) for n in range(23)]
    body = _paid_panel(mock_db_pool, pool)
    ids = _ids(body["recorded_candidates"])
    assert len(ids) == 20 and ids == [900 + n for n in range(20)]
    assert body["recorded_cut"] is True
    assert body["recorded_same_amount"] == 23


def test_no_paid_invoice_of_the_amount_counts_zero(mock_db_pool) -> None:
    body = _paid_panel(
        mock_db_pool,
        [{**_inv(100 + n, DEFAULT), "amount_idr": 6_000_000 + n} for n in range(3)],
    )
    assert body["recorded_same_amount"] == 0
    assert body["recorded_cut"] is False
    assert len(body["recorded_candidates"]) == 3


def test_a_paid_pool_row_repeated_for_one_invoice_is_ranked_and_counted_once(mock_db_pool) -> None:
    # A fan-out of the pool query (two rows of one invoice) must not list or count it twice.
    others = [{**_inv(200 + n, DEFAULT), "amount_idr": 6_000_000 + n} for n in range(3)]
    body = _paid_panel(mock_db_pool, [*others, _exact_unnamed(900), _exact_unnamed(900)])
    ids = _ids(body["recorded_candidates"])
    assert ids.count(900) == 1 and len(ids) == len(set(ids)) == 4
    assert body["recorded_same_amount"] == 1


@pytest.mark.parametrize(
    ("status", "waits"),
    [
        ("sending_invoice", True),
        ("waiting_documents", False),
        ("on_process", False),
        ("completed", False),
        (None, False),
    ],
)
def test_a_candidate_says_whether_its_case_waits_for_payment(mock_db_pool, status, waits) -> None:
    """Open and recorded pools carry case_waits, read by the predicate confirm_payment starts a case by."""
    _pool, conn = mock_db_pool
    conn.fetchrow = AsyncMock(return_value=_txn(_account(DEFAULT)))
    row = {**_inv(12, DEFAULT), "practice_status": status}
    conn.fetch = AsyncMock(side_effect=[[row], [{**row, "invoice_id": 22}], []])
    body = _client(mock_db_pool).get(f"{BASE}/match-candidates/3").json()
    (cand,) = body["candidates"]
    (rec,) = body["recorded_candidates"]
    assert cand["case_waits"] is waits and rec["case_waits"] is waits


def test_case_waits_is_the_predicate_the_confirmation_starts_a_case_by() -> None:
    from backend.services.accounting.reconcile_service import case_waits_for_payment

    assert case_waits_for_payment("sending_invoice") is True
    # The canonical states of practice_state_machine: only the one a Yes would start from waits.
    others = ("inquiry", "waiting_documents", "on_process", "completed", "cancelled", "", None)
    assert not any(case_waits_for_payment(x) for x in others)
