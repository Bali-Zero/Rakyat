"""The trial of the order among equal candidates (services/accounting/order_trial.py): the two
orders, the draw and its end. Fake connection; every value invented.
"""

from __future__ import annotations

from datetime import date, datetime
from unittest.mock import AsyncMock

import pytest

from backend.app.routers import accounting as accounting_module
from backend.services.accounting import order_trial
from backend.services.accounting.matcher import OpenInvoice, rank_candidates
from backend.tests.routers.test_accounting_one_company import (
    BASE,
    DEFAULT,
    _account,
    _client,
    _inv,
    _txn,
)

# Ids the hash sends to each order (pinned: the draw may never change while the trial runs).
NEAREST_DATE_ID, LOWEST_ID_ID = 1, 3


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
    by_date = _ids(pool, nearest_date=True)
    assert [i for i in by_date if i != 1] == [3, 4, 2]
    assert by_date[-1] == 1
    assert [i for i in _ids(pool) if i != 1] == [2, 3, 4]  # without it: the order given


def test_the_date_never_beats_a_better_amount() -> None:
    better_confidence = [_open(1, date(2026, 6, 25), amount=4_100_000), _open(2, date(2026, 5, 1))]
    assert _ids(better_confidence, nearest_date=True)[0] == 2 == _ids(better_confidence)[0]
    # Two partial payments of equal confidence: the closer amount wins over the closer date.
    closer_amount = [
        _open(1, date(2026, 6, 25), amount=5_000_000),
        _open(2, date(2026, 5, 20), amount=4_100_000),
    ]
    assert _ids(closer_amount, nearest_date=True) == [2, 1] == _ids(closer_amount)


def test_the_draw_is_fixed_even_overall_and_over_after_the_last_day() -> None:
    def draw(on: date) -> list[bool]:
        return [order_trial.nearest_date_drawn(n, on) for n in range(4000)]

    last, first = draw(order_trial.LAST_DAY), draw(date(2026, 12, 29))
    assert last == first
    assert (last[NEAREST_DATE_ID], last[LOWEST_ID_ID]) == (True, False)
    assert 1880 < sum(last) < 2120
    assert not any(draw(date(2027, 2, 1)))


def _dated(invoice_id: int, day: int) -> dict:
    return {**_inv(invoice_id, None), "generated_at": datetime(2026, 6, day)}


@pytest.mark.parametrize("rows", [(11, 12, 13), (13, 12, 11), (12, 13, 11)])
@pytest.mark.parametrize(
    ("txn_id", "today", "listed"),
    [
        (NEAREST_DATE_ID, order_trial.LAST_DAY, [12, 13, 11]),
        (LOWEST_ID_ID, order_trial.LAST_DAY, [11, 12, 13]),
        (NEAREST_DATE_ID, date(2027, 2, 1), [11, 12, 13]),
    ],
)
def test_the_page_gets_the_order_drawn_whatever_order_the_database_returns(
    mock_db_pool, monkeypatch, rows, txn_id, today, listed
) -> None:
    dated = {11: _dated(11, 1), 12: _dated(12, 24), 13: _dated(13, 24)}
    monkeypatch.setattr(order_trial, "today", lambda: today)
    _pool, conn = mock_db_pool
    conn.fetchrow = AsyncMock(return_value={**_txn(_account(DEFAULT)), "id": txn_id})
    conn.fetch = AsyncMock(side_effect=[[dated[i] for i in rows], [], []])
    conn.execute = AsyncMock()
    monkeypatch.setattr(accounting_module, "link_outcome", AsyncMock(return_value=None))
    resp = _client(mock_db_pool).get(f"{BASE}/match-candidates/{txn_id}")
    assert resp.status_code == 200, resp.text
    assert [c["invoice_id"] for c in resp.json()["candidates"]] == listed
    conn.execute.assert_not_awaited()  # the trial stores nothing
