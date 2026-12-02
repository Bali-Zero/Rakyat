"""A transfer settles only invoices of the company whose account it reached (owner rule d).

Real PostgreSQL (the reconcile stubs plus migrations 238, 239, 355 and 363); skipped when none is
reachable. Every value is invented. A refusal leaves every row of every table as it was.
"""

from __future__ import annotations

from datetime import date

import pytest

from backend.services.accounting.done_today_service import load_done_today
from backend.services.accounting.reconcile_service import (
    HISTORICAL_NOTE,
    ReconcileError,
    confirm_payment,
    link_recorded,
    recorded_without_notifications,
    undo_confirmation,
)
from backend.services.invoicing.entities import DEFAULT_ENTITY_KEY, ENTITIES
from backend.tests.services.test_accounting_reconcile_integration import _drop_db, _fresh_db

WHO = "accountant@example.test"
TABLES = (
    "clients",
    "practices",
    "invoices",
    "bank_statements",
    "bank_transactions",
    "weekly_cashout",
    "reconciliation_log",
)
OTHER_KEY = next(k for k in ENTITIES if k != DEFAULT_ENTITY_KEY)
ANOTHER_COMPANY = "invoice {inv} was issued by another company than the owner of the account"
NO_COMPANY = "reached an account no issuing company owns"


@pytest.fixture
async def db():
    conn, dbname, user = await _fresh_db()
    try:
        yield conn
    finally:
        await _drop_db(conn, dbname, user)


async def _full(conn) -> dict[str, list[dict]]:
    return {
        t: [dict(r) for r in await conn.fetch(f"SELECT * FROM {t} ORDER BY id")] for t in TABLES
    }


async def _practice(conn, *, status="unpaid", issuer: str | None = None, invoice=True):
    cid = await conn.fetchval(
        "INSERT INTO clients (full_name) VALUES ('Contoh Klien') RETURNING id"
    )
    pid = await conn.fetchval(
        "INSERT INTO practices (client_id, payment_status) VALUES ($1, $2) RETURNING id",
        cid,
        status,
    )
    iid = None
    if invoice:
        iid = await conn.fetchval(
            "INSERT INTO invoices (practice_id, invoice_number, amount_idr, issuer_entity_key)"
            " VALUES ($1, 'INV-C', 4000000, $2) RETURNING id",
            pid,
            issuer,
        )
    return pid, iid


async def _transfer(conn, account: str | None) -> int:
    sid = await conn.fetchval(
        "INSERT INTO bank_statements (source_format, account_number) VALUES ('csv', $1) RETURNING id",
        account,
    )
    return await conn.fetchval(
        "INSERT INTO bank_transactions (statement_id, txn_date, description, amount_idr, direction)"
        " VALUES ($1, $2, 'TRF Contoh Klien', 4000000, 'credit') RETURNING id",
        sid,
        date(2026, 11, 17),
    )


def _account(key: str) -> str:
    return ENTITIES[key].bank_account_number


async def _confirm(conn, txid, pid, iid, *, movement_date=date(2026, 11, 17), **options):
    return await confirm_payment(
        conn,
        bank_txn_id=txid,
        practice_id=pid,
        invoice_id=iid,
        amount_applied_idr=4_000_000,
        new_status="paid",
        confirmed_by=WHO,
        movement_date=movement_date,
        **options,
    )


async def _refused(conn, action, match: str) -> None:
    before = await _full(conn)
    with pytest.raises(ReconcileError, match=match):
        await action()
    assert await _full(conn) == before


# ── confirm ─────────────────────────────────────────────────────────────────────────────────


async def test_a_transfer_never_confirms_another_companys_invoice(db) -> None:
    pid, iid = await _practice(db, issuer=OTHER_KEY)
    txid = await _transfer(db, _account(DEFAULT_ENTITY_KEY))
    await _refused(db, lambda: _confirm(db, txid, pid, iid), ANOTHER_COMPANY.format(inv=iid))


async def test_an_invoice_with_no_issuer_is_the_default_companys(db) -> None:
    pid, iid = await _practice(db, issuer=None)
    txid = await _transfer(db, _account(OTHER_KEY))
    await _refused(db, lambda: _confirm(db, txid, pid, iid), ANOTHER_COMPANY.format(inv=iid))

    pid2, iid2 = await _practice(db, issuer=None)
    txid2 = await _transfer(db, f"{_account(DEFAULT_ENTITY_KEY)}-IDR")
    await _confirm(db, txid2, pid2, iid2)
    assert (
        await db.fetchval("SELECT matched_invoice_id FROM bank_transactions WHERE id = $1", txid2)
        == iid2
    )


@pytest.mark.parametrize("key", sorted(ENTITIES))
async def test_each_company_confirms_its_own_invoice(db, key) -> None:
    pid, iid = await _practice(db, issuer=key)
    txid = await _transfer(db, _account(key))
    await _confirm(db, txid, pid, iid)
    row = await db.fetchrow(
        "SELECT reconciled_status, matched_invoice_id FROM bank_transactions WHERE id = $1", txid
    )
    assert (row["reconciled_status"], row["matched_invoice_id"]) == ("matched", iid)
    assert await db.fetchval("SELECT payment_status FROM practices WHERE id = $1", pid) == "paid"


@pytest.mark.parametrize("account", [None, "", "0000000001", "9" + "0" * 9])
async def test_an_account_no_company_owns_confirms_nothing(db, account) -> None:
    pid, iid = await _practice(db, issuer=None)
    txid = await _transfer(db, account)
    await _refused(db, lambda: _confirm(db, txid, pid, iid), NO_COMPANY)


async def test_with_no_invoice_named_every_invoice_of_the_practice_must_be_the_companys(db) -> None:
    pid, _ = await _practice(db, issuer=OTHER_KEY)
    txid = await _transfer(db, _account(DEFAULT_ENTITY_KEY))
    await _refused(db, lambda: _confirm(db, txid, pid, None), "was issued by another company")

    bare, _ = await _practice(db, invoice=False)
    await _refused(db, lambda: _confirm(db, txid, bare, None), f"practice {bare} has no invoice")

    own, _ = await _practice(db, issuer=DEFAULT_ENTITY_KEY)
    await _confirm(db, txid, own, None)
    assert await db.fetchval("SELECT payment_status FROM practices WHERE id = $1", own) == "paid"


async def test_a_confirmation_without_a_transfer_is_not_compared(db) -> None:
    pid, iid = await _practice(db, issuer=OTHER_KEY)
    await _confirm(db, None, pid, iid)
    assert await db.fetchval("SELECT payment_status FROM practices WHERE id = $1", pid) == "paid"


# ── link to a payment already recorded ──────────────────────────────────────────────────────


async def test_a_transfer_never_links_to_another_companys_recorded_payment(db) -> None:
    pid, iid = await _practice(db, status="paid", issuer=OTHER_KEY)
    txid = await _transfer(db, _account(DEFAULT_ENTITY_KEY))

    def link(transfer):
        return link_recorded(
            db, bank_txn_id=transfer, practice_id=pid, invoice_id=iid, linked_by=WHO
        )

    await _refused(db, lambda: link(txid), ANOTHER_COMPANY.format(inv=iid))

    nobody = await _transfer(db, "0000000001")
    await _refused(db, lambda: link(nobody), NO_COMPANY)


async def test_a_transfer_links_to_its_own_companys_recorded_payment(db) -> None:
    pid, iid = await _practice(db, status="paid", issuer=OTHER_KEY)
    txid = await _transfer(db, _account(OTHER_KEY))
    await link_recorded(db, bank_txn_id=txid, practice_id=pid, invoice_id=iid, linked_by=WHO)
    row = await db.fetchrow(
        "SELECT reconciled_status, matched_invoice_id FROM bank_transactions WHERE id = $1", txid
    )
    assert (row["reconciled_status"], row["matched_invoice_id"]) == ("manual", iid)


@pytest.mark.parametrize("historical", [False, True])
async def test_authorized_other_company_payment_and_same_day_undo(db, historical):
    pid, iid = await _practice(db, issuer=OTHER_KEY)
    await db.execute("UPDATE practices SET status='sending_invoice' WHERE id=$1", pid)
    txid = await _transfer(db, _account(DEFAULT_ENTITY_KEY))
    result = await _confirm(db, txid, pid, iid, other_company=True, historical=historical)
    receiver = ENTITIES[DEFAULT_ENTITY_KEY].company_name
    issuer = ENTITIES[OTHER_KEY].company_name
    log = await db.fetchrow(
        "SELECT *, extract(epoch FROM confirmed_at)::text AS stamp FROM reconciliation_log WHERE id=$1",
        result.reconciliation_log_id,
    )
    # The word of the accountant writes nothing of its own: the note stays what tells a
    # confirmation from a link or an ignore, and the mark is read from the rows.
    assert log["note"] == (HISTORICAL_NOTE if historical else None)
    assert (log["invoice_ids"], log["status_before"], log["status_after"]) == (
        [iid],
        "unpaid",
        "paid",
    )
    assert (
        await recorded_without_notifications(db, pid, log["stamp"], "unpaid", "paid") is historical
    )
    assert tuple(
        await db.fetchrow(
            "SELECT status, payment_status, paid_amount FROM practices WHERE id=$1", pid
        )
    ) == ("sending_invoice" if historical else "on_process", "paid", 4_000_000)
    assert tuple(
        await db.fetchrow("SELECT paid_date::date, paid_amount_idr FROM invoices WHERE id=$1", iid)
    ) == (date(2026, 11, 17), 4_000_000)
    assert tuple(
        await db.fetchrow(
            "SELECT reconciled_status, matched_invoice_id, matched_practice_id FROM bank_transactions WHERE id=$1",
            txid,
        )
    ) == ("matched", iid, pid)
    assert tuple(
        await db.fetchrow(
            "SELECT amount_idr, movement_date, direction, type, linked_bank_txn_id, linked_invoice_id, linked_practice_id"
            " FROM weekly_cashout WHERE id=$1",
            result.cashout_id,
        )
    ) == (4_000_000, date(2026, 11, 17), "in", "invoice_payment", txid, iid, pid)
    done = await load_done_today(db, log["confirmed_at"])
    assert [i["other_company"] for i in done["items"]] == [{"receiver": receiver, "issuer": issuer}]

    await undo_confirmation(db, bank_txn_id=txid, undone_by=WHO)
    assert (
        await db.fetchval("SELECT reconciled_status FROM bank_transactions WHERE id=$1", txid)
        == "unmatched"
    )
    assert tuple(
        await db.fetchrow("SELECT status, payment_status FROM practices WHERE id=$1", pid)
    ) == ("sending_invoice", "unpaid")
    assert tuple(
        await db.fetchrow("SELECT paid_date, paid_amount_idr FROM invoices WHERE id=$1", iid)
    ) == (None, 0)
    assert await db.fetchval(
        "SELECT reversed_by_id FROM weekly_cashout WHERE id=$1", result.cashout_id
    )
    assert (await load_done_today(db, log["confirmed_at"]))["items"] == []


async def test_override_is_only_for_a_named_invoice_and_a_registered_receiver_and_issuer(db):
    pid, iid = await _practice(db, issuer=OTHER_KEY)
    txid = await _transfer(db, _account(DEFAULT_ENTITY_KEY))
    unknown = await _transfer(db, "0000000001")
    await _refused(db, lambda: _confirm(db, unknown, pid, iid, other_company=True), NO_COMPANY)
    await _refused(
        db,
        lambda: _confirm(db, txid, pid, None, other_company=True),
        ANOTHER_COMPANY.format(inv=iid),
    )
    bare, _ = await _practice(db, invoice=False)
    await _refused(
        db,
        lambda: _confirm(db, txid, bare, None, other_company=True),
        f"practice {bare} has no invoice",
    )
    unknown_case, unknown_invoice = await _practice(db, issuer="example_unregistered")
    await _refused(
        db,
        lambda: _confirm(db, txid, unknown_case, unknown_invoice, other_company=True),
        ANOTHER_COMPANY.format(inv=unknown_invoice),
    )
    own, invoice = await _practice(db)
    result = await _confirm(db, txid, own, invoice, other_company=True)
    assert (
        await db.fetchval(
            "SELECT note FROM reconciliation_log WHERE id=$1", result.reconciliation_log_id
        )
        is None
    )


async def test_cross_company_confirmation_counts_against_the_remaining_transfer(db):
    pid, iid = await _practice(db, issuer=OTHER_KEY)
    txid = await _transfer(db, _account(DEFAULT_ENTITY_KEY))
    await db.execute("UPDATE bank_transactions SET amount_idr=6000000 WHERE id=$1", txid)
    result = await _confirm(db, txid, pid, iid, other_company=True)
    own, invoice = await _practice(db)
    await _refused(db, lambda: _confirm(db, txid, own, invoice), "has only 2000000 left to apply")
    stamp = await db.fetchval(
        "SELECT confirmed_at FROM reconciliation_log WHERE id=$1", result.reconciliation_log_id
    )
    [item] = (await load_done_today(db, stamp))["items"]
    assert item["other_company"]["issuer"] == ENTITIES[OTHER_KEY].company_name
    await undo_confirmation(db, bank_txn_id=txid, undone_by=WHO)
    await _confirm(db, txid, own, invoice)
