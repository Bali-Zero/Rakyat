"""Real-PostgreSQL tests of K140: a link that proves the payment in full starts the case.

A case marked `paid` by hand while in sending_invoice stayed there for good once Accounting
LINKED its transfer (paid -> paid): only confirm_payment started cases. The link now starts it
exactly as a confirmation does, and nothing else moves a case: one part of the invoice, any
other status. No payment email went out for these cases, so every link here carries the
accountant's Yes to the 'payment received' question (test_accounting_link_asks_emails_integration
covers the question). Built on the fixtures of test_accounting_confirm_starts_case_integration.
All names and amounts are invented.
"""

from __future__ import annotations

from datetime import date

import pytest

from backend.services.accounting.reconcile_service import ReconcileError, link_recorded
from backend.tests.services.test_accounting_confirm_starts_case_integration import (
    _case,
    _side_rows,
    _state,
    db,  # noqa: F401  (pytest fixture)
)

WHO = "accountant@example.test"


async def _paid_case(conn, status: str | None = "sending_invoice", **kw) -> tuple[int, int, int]:
    """A case whose payment was marked by hand, with one 4,000,000 invoice and one transfer."""
    pid, iid, txid = await _case(conn, status, **kw)
    await conn.execute(
        "UPDATE practices SET payment_status = 'paid', paid_amount = 4000000 WHERE id = $1", pid
    )
    return pid, iid, txid


async def _amount(conn, txid: int, amount: int) -> None:
    await conn.execute("UPDATE bank_transactions SET amount_idr = $1 WHERE id = $2", amount, txid)


async def _second(conn, amount: int) -> int:
    return await conn.fetchval(
        "INSERT INTO bank_transactions (statement_id, txn_date, description, amount_idr, direction)"
        " SELECT id, $1, 'TRF Contoh Klien', $2, 'credit' FROM bank_statements ORDER BY id LIMIT 1"
        " RETURNING id",
        date(2026, 6, 26),
        amount,
    )


def _link(conn, pid, iid, txid):
    return link_recorded(
        conn, bank_txn_id=txid, practice_id=pid, invoice_id=iid, linked_by=WHO, send_emails=True
    )


async def test_a_link_of_the_whole_invoice_starts_a_case_marked_paid_by_hand(db) -> None:  # noqa: F811
    pid, iid, txid = await _paid_case(db, summary="Visa contoh")
    today = await db.fetchval("SELECT now()::date")
    await _link(db, pid, iid, txid)

    row = await db.fetchrow("SELECT * FROM practices WHERE id = $1", pid)
    assert (row["status"], row["start_date"]) == ("on_process", today)
    assert (row["payment_status"], row["paid_amount"]) == ("paid", 4_000_000)  # untouched
    timeline, activity = await _side_rows(db)
    assert [
        (t["practice_id"], t["title"], t["description"], t["client_visible"], t["created_by"])
        for t in timeline
    ] == [(pid, "Application in process", "Visa contoh", True, WHO)]
    assert [
        (a["entity_id"], a["performed_by"], a["description"], a["changes"]) for a in activity
    ] == [(pid, WHO, "Updated: status", {"status": "on_process"})]


@pytest.mark.parametrize(
    "status", ["inquiry", "waiting_documents", "on_process", "completed", None]
)
async def test_a_case_not_waiting_for_payment_is_never_moved(db, status) -> None:  # noqa: F811
    pid, iid, txid = await _paid_case(db, status)
    before = dict(await db.fetchrow("SELECT * FROM practices WHERE id = $1", pid))
    await _link(db, pid, iid, txid)
    assert dict(await db.fetchrow("SELECT * FROM practices WHERE id = $1", pid)) == before
    assert await _side_rows(db) == ([], [])


async def test_a_link_of_one_part_waits_and_the_last_part_starts_the_case(db) -> None:  # noqa: F811
    pid, iid, first = await _paid_case(db)
    await _amount(db, first, 1_500_000)
    await _link(db, pid, iid, first)
    assert (await _state(db, pid))["status"] == "sending_invoice"
    assert await _side_rows(db) == ([], [])

    await _link(db, pid, iid, await _second(db, 2_500_000))
    assert (await _state(db, pid))["status"] == "on_process"
    timeline, activity = await _side_rows(db)
    assert (len(timeline), len(activity)) == (1, 1)


@pytest.mark.parametrize(
    ("pph", "amount", "status"),
    [
        (None, 3_919_000, "on_process"),  # net of the 2% the matcher reads, within its tolerance
        (None, 3_918_999, "sending_invoice"),
        (400_000, 3_599_000, "on_process"),  # net of the recorded withholding
        (400_000, 3_598_999, "sending_invoice"),
        (40_000, 3_919_000, "sending_invoice"),  # a recorded PPh replaces the default rate
    ],
)
async def test_the_transfer_must_cover_the_invoice_net_of_its_pph(
    db,
    pph,
    amount,
    status,  # noqa: F811
) -> None:
    pid, iid, txid = await _paid_case(db)
    await db.execute("UPDATE invoices SET pph_expected_idr = $1 WHERE id = $2", pph, iid)
    await _amount(db, txid, amount)
    await _link(db, pid, iid, txid)
    assert (await _state(db, pid))["status"] == status


async def test_cash_already_recorded_counts_toward_the_proof(db) -> None:  # noqa: F811
    pid, iid, txid = await _paid_case(db)
    await db.execute("UPDATE invoices SET pph_expected_idr = 0 WHERE id = $1", iid)
    await _amount(db, txid, 2_500_000)
    await db.execute(
        "INSERT INTO weekly_cashout (movement_date, direction, type, amount_idr,"
        " linked_practice_id, linked_invoice_id, payment_method, recorded_by)"
        " VALUES ($1, 'in', 'invoice_payment', 1500000, $2, $3, 'cash', $4)",
        date(2026, 6, 20),
        pid,
        iid,
        WHO,
    )
    await _link(db, pid, iid, txid)
    assert (await _state(db, pid))["status"] == "on_process"


async def test_a_start_date_and_a_hidden_case_are_respected(db) -> None:  # noqa: F811
    pid, iid, txid = await _paid_case(db, visible=False, start=date(2026, 5, 1))
    await _link(db, pid, iid, txid)
    state = await _state(db, pid)
    assert (state["status"], state["start_date"]) == ("on_process", date(2026, 5, 1))
    timeline, activity = await _side_rows(db)
    assert (timeline, len(activity)) == ([], 1)


@pytest.mark.parametrize("payment", ["unpaid", "partial"])
async def test_a_case_not_paid_is_still_refused_and_does_not_start(db, payment) -> None:  # noqa: F811
    pid, iid, txid = await _case(db, "sending_invoice")
    await db.execute("UPDATE practices SET payment_status = $1 WHERE id = $2", payment, pid)
    with pytest.raises(ReconcileError, match="has no recorded payment"):
        await _link(db, pid, iid, txid)
    assert (await _state(db, pid))["status"] == "sending_invoice"
    assert await _side_rows(db) == ([], [])


async def test_a_failed_start_rolls_the_whole_link_back(db) -> None:  # noqa: F811
    pid, iid, txid = await _paid_case(db)
    await db.execute(
        "CREATE FUNCTION fail_log() RETURNS trigger LANGUAGE plpgsql AS"
        " $$ BEGIN RAISE EXCEPTION 'activity refused'; END $$"
    )
    await db.execute(
        "CREATE TRIGGER fail_log BEFORE INSERT ON activity_log FOR EACH ROW"
        " EXECUTE FUNCTION fail_log()"
    )
    with pytest.raises(Exception, match="activity refused"):
        await _link(db, pid, iid, txid)
    assert (await _state(db, pid))["status"] == "sending_invoice"
    assert await db.fetchval("SELECT count(*) FROM weekly_cashout") == 0
    assert (
        await db.fetchval("SELECT reconciled_status FROM bank_transactions WHERE id = $1", txid)
        == "unmatched"
    )
