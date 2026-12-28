"""The trial of the order among equal candidates (services/accounting/order_trial.py): the two
orders, the draw, what is written and when it stops. Fake connection; every value invented.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from backend.app.routers import accounting as accounting_module
from backend.services.accounting import order_trial
from backend.services.accounting.matcher import OpenInvoice, rank_candidates
from backend.tests.routers.test_accounting_one_company import (
    BASE,
    DEFAULT,
    OTHER,
    STRANGER,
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
    better_confidence = [_open(1, date(2026, 6, 25), amount=4_100_000), _open(2, date(2026, 5, 1))]
    assert _ids(better_confidence, nearest_date=True)[0] == 2 == _ids(better_confidence)[0]
    # Two partial payments of equal confidence: the closer amount wins over the closer date.
    closer_amount = [
        _open(1, date(2026, 6, 25), amount=5_000_000),
        _open(2, date(2026, 5, 20), amount=4_100_000),
    ]
    assert _ids(closer_amount, nearest_date=True) == [2, 1] == _ids(closer_amount)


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


def _ask(
    mock_db_pool, monkeypatch, txn_id: int, pool: list[dict], *, today=IN_TRIAL, fail=None, paid=()
):
    monkeypatch.setattr(order_trial, "today", lambda: today)
    _pool, conn = mock_db_pool
    conn.fetchrow = AsyncMock(return_value={**_txn(_account(DEFAULT)), "id": txn_id})
    conn.fetch = AsyncMock(side_effect=[pool, list(paid), []])
    monkeypatch.setattr(accounting_module, "link_outcome", AsyncMock(return_value=None))
    conn.execute = AsyncMock(side_effect=fail)
    resp = _client(mock_db_pool).get(f"{BASE}/match-candidates/{txn_id}")
    assert resp.status_code == 200, resp.text
    writes = [c.args for c in conn.execute.await_args_list if "INSERT" in c.args[0]]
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
    ids, _writes = _ask(mock_db_pool, monkeypatch, BY_DATE_ID, TIED, fail=fail)
    assert ids == [12, 11]
    assert "not recorded (RuntimeError)" in caplog.text and "Contoh Klien" not in caplog.text


# ── what the page shows first is not always the head of the ranking ──────────────────────

DOUBLE = 8_000_000  # the transfer pays half: another amount, listed after the same amount
NET = 4_081_633  # 4,000,000 is this invoice net of PPh23: the same amount for the page


def test_an_invoice_of_the_amount_heads_the_page_so_a_tie_below_it_is_not_written(
    mock_db_pool, monkeypatch
) -> None:
    pool = [
        {**_dated(11, 1), "amount_idr": DOUBLE},
        {**_dated(12, 24), "amount_idr": DOUBLE},
        {**_inv(13, None), "amount_idr": NET, "generated_at": datetime(2026, 1, 1)},
    ]
    ids, writes = _ask(mock_db_pool, monkeypatch, BY_DATE_ID, pool)
    assert ids == [12, 11, 13]  # the ranking changed its head, the page did not
    assert writes == []


def test_a_tie_among_the_invoices_of_the_amount_is_written_though_another_heads_the_ranking(
    mock_db_pool, monkeypatch
) -> None:
    pool = [
        {**_dated(11, 1), "amount_idr": DOUBLE},
        {**_inv(12, None), "amount_idr": NET, "generated_at": datetime(2026, 1, 1)},
        {**_inv(13, None), "amount_idr": NET, "generated_at": datetime(2026, 4, 1)},
    ]
    ids, writes = _ask(mock_db_pool, monkeypatch, BY_DATE_ID, pool)
    assert ids == [11, 13, 12]
    assert json.loads(writes[0][-1]) == {
        "order": "nearest_date",
        "as_before": 12,
        "nearest_date": 13,
    }


@pytest.mark.parametrize(("paid", "written"), [([], 1), ([_dated(21, 20)], 0)])
def test_a_transfer_that_opens_on_its_suggested_invoice_is_not_written(
    mock_db_pool, monkeypatch, paid, written
) -> None:
    """A paid invoice of this payer turns the light to recorded: the page shows only that one."""
    pool = [_dated(11, 1, client=STRANGER), _dated(12, 24, client=STRANGER)]
    _listed, writes = _ask(mock_db_pool, monkeypatch, BY_DATE_ID, pool, paid=paid)
    assert len(writes) == written


@pytest.mark.parametrize("paid", [[], [{**_dated(21, 20), "client_name": STRANGER}]])
def test_a_tie_among_invoices_of_another_amount_is_not_written(
    mock_db_pool, monkeypatch, paid
) -> None:
    pool = [{**inv, "amount_idr": DOUBLE} for inv in TIED]
    ids, writes = _ask(mock_db_pool, monkeypatch, BY_DATE_ID, pool, paid=paid)
    assert ids == [12, 11] and writes == []


def test_the_invoice_tied_to_the_client_heads_its_group() -> None:
    def c(invoice_id: int, *reasons: str) -> SimpleNamespace:
        return SimpleNamespace(invoice_id=invoice_id, reasons=list(reasons))

    ranked = [c(1, "exact amount match"), c(2, "exact amount match", "payer name ~ client (90%)")]
    assert order_trial.head_of_list(ranked) == 2
    assert order_trial.head_of_list(ranked[:1]) == 1
    assert order_trial.head_of_list([]) is None


def test_the_page_has_its_answer_before_the_write_begins(mock_db_pool, monkeypatch) -> None:
    """The route only queues the write: a write that hangs cannot hold the answer back."""
    queued = []
    monkeypatch.setattr(
        accounting_module.BackgroundTasks,
        "add_task",
        lambda _self, f, *a, **k: queued.append((f, k)),
    )
    ids, writes = _ask(mock_db_pool, monkeypatch, BY_DATE_ID, TIED)
    assert ids == [12, 11] and writes == []
    ((task, kwargs),) = queued
    assert task is order_trial.record_heads
    assert kwargs["heads"] == {"as_before": 11, "nearest_date": 12}


def test_the_reasons_are_the_ones_the_page_groups_by() -> None:
    page = (
        Path(__file__).resolve().parents[5]
        / "apps/mouth/src/app/(workspace)/accounting/_components/plainTransferReason.ts"
    )
    if not page.exists():
        pytest.skip("the page is not in this checkout")
    text = page.read_text(encoding="utf-8")
    for name in ("SAME_AMOUNT", "TIES_TO_CLIENT"):
        block = re.search(rf"const {name} = \[(.*?)\] as const", text, re.DOTALL)
        assert block, name
        assert tuple(re.findall(r'"([^"]+)"', block.group(1))) == getattr(order_trial, name)
