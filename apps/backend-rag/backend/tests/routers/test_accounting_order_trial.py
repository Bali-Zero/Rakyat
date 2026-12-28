"""The trial of the order among equal candidates (services/accounting/order_trial.py): the two
orders, the draw, what is written and when it stops. Fake connection; every value invented.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from unittest.mock import AsyncMock

import pytest

from backend.services.accounting import order_trial
from backend.services.accounting.matcher import OpenInvoice, rank_candidates
from backend.tests.routers.test_accounting_one_company import (
    BASE,
    DEFAULT,
    OTHER,
    _account,
    _client,
    _inv,
    _txn,
)

IN_TRIAL = date(2027, 1, 10)
# Ids the hash sends to each order (pinned: the draw may never change while the trial runs).
BY_DATE_ID, AS_BEFORE_ID = 1, 3


def _open(invoice_id: int, dated: date | None, amount: int = 4_000_000) -> OpenInvoice:
    return OpenInvoice(
        invoice_id=invoice_id,
        practice_id=invoice_id * 10,
        client_name="Contoh Klien",
        amount_idr=amount,
        generated_at=dated,
    )


def _ids(invoices: list[OpenInvoice], **kwargs) -> list[int]:
    ranked = rank_candidates(
        transfer_amount_idr=4_000_000,
        transfer_date=date(2026, 6, 25),
        payer_memo="TRF FR Contoh Klien 12345678901",
        open_invoices=invoices,
        **kwargs,
    )
    return [c.invoice_id for c in ranked]


def test_among_equals_the_nearest_date_comes_first_and_the_undated_last() -> None:
    pool = [
        _open(1, None),
        _open(2, date(2026, 5, 20)),
        _open(3, date(2026, 6, 28)),
        _open(4, date(2026, 6, 20)),
    ]
    dated = [i for i in _ids(pool, nearest_date=True) if i != 1]
    assert dated == [3, 4, 2]
    assert _ids(pool, nearest_date=True)[-1] == 1
    assert [i for i in _ids(pool) if i != 1] == [2, 3, 4]  # as before: the pool's order


def test_the_date_never_beats_a_better_amount() -> None:
    pool = [_open(1, date(2026, 6, 25), amount=4_100_000), _open(2, date(2026, 5, 1))]
    assert _ids(pool, nearest_date=True)[0] == 2 == _ids(pool)[0]


def test_the_draw_is_fixed_for_one_transfer_even_overall_and_over_after_the_last_day(
    monkeypatch,
) -> None:
    monkeypatch.setattr(order_trial, "today", lambda: order_trial.LAST_DAY)
    assert order_trial.drawn_order(BY_DATE_ID) == order_trial.NEAREST_DATE
    assert order_trial.drawn_order(AS_BEFORE_ID) == order_trial.AS_BEFORE
    drawn = [order_trial.drawn_order(n) for n in range(4000)]
    assert drawn == [order_trial.drawn_order(n) for n in range(4000)]
    assert 1880 < drawn.count(order_trial.NEAREST_DATE) < 2120
    monkeypatch.setattr(order_trial, "today", lambda: date(2027, 2, 1))
    assert {order_trial.drawn_order(n) for n in range(4000)} == {order_trial.AS_BEFORE}


def _dated(invoice_id: int, day: int, issuer: str | None = None, client: str = "Contoh Klien"):
    return {**_inv(invoice_id, issuer, client), "generated_at": datetime(2026, 6, day)}


def _ask(mock_db_pool, monkeypatch, txn_id: int, pool: list[dict], *, today=IN_TRIAL, fail=None):
    monkeypatch.setattr(order_trial, "today", lambda: today)
    _pool, conn = mock_db_pool
    conn.fetchrow = AsyncMock(return_value={**_txn(_account(DEFAULT)), "id": txn_id})
    conn.fetch = AsyncMock(side_effect=[pool, [], []])
    conn.execute = AsyncMock(side_effect=fail)
    resp = _client(mock_db_pool).get(f"{BASE}/match-candidates/{txn_id}")
    assert resp.status_code == 200, resp.text
    writes = [c.args for c in conn.execute.await_args_list if "crm_audit_log" in c.args[0]]
    return [c["invoice_id"] for c in resp.json()["candidates"]], writes


TIED = [_dated(11, 1), _dated(12, 24)]


@pytest.mark.parametrize(
    ("txn_id", "listed", "order"),
    [(BY_DATE_ID, [12, 11], "nearest_date"), (AS_BEFORE_ID, [11, 12], "as_before")],
)
def test_the_page_gets_the_drawn_order_and_both_firsts_are_written(
    mock_db_pool, monkeypatch, txn_id, listed, order
) -> None:
    ids, writes = _ask(mock_db_pool, monkeypatch, txn_id, TIED)
    assert ids == listed
    ((sql, entity, entity_id, change, state),) = writes
    assert "WHERE NOT EXISTS" in sql
    assert (entity, entity_id, change) == ("bank_transaction", txn_id, "match_order_shown")
    assert json.loads(state) == {"order": order, "as_before": 11, "nearest_date": 12}


@pytest.mark.parametrize(
    ("pool", "today"),
    [
        ([], IN_TRIAL),  # nothing to show
        ([_dated(11, 1)], IN_TRIAL),  # one candidate
        ([_dated(12, 24), _dated(11, 1)], IN_TRIAL),  # both orders show the same first
        # another company's invoice heads the list, so neither order decides what is first
        ([*TIED, _dated(13, 24, OTHER)], IN_TRIAL),
        (TIED, date(2027, 2, 1)),  # the trial is over
    ],
)
def test_nothing_is_written_when_the_trial_decides_nothing(
    mock_db_pool, monkeypatch, pool, today
) -> None:
    ids, writes = _ask(mock_db_pool, monkeypatch, BY_DATE_ID, pool, today=today)
    assert writes == []
    if today != IN_TRIAL:
        assert ids == [11, 12]


def test_a_failed_write_never_breaks_the_page_nor_quotes_the_database(
    mock_db_pool, monkeypatch, caplog
) -> None:
    fail = RuntimeError("row values: Contoh Klien")
    ids, writes = _ask(mock_db_pool, monkeypatch, BY_DATE_ID, TIED, fail=fail)
    assert ids == [12, 11] and len(writes) == 1
    assert "not recorded (RuntimeError)" in caplog.text and "Contoh Klien" not in caplog.text
