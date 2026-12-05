"""Real-PostgreSQL tests of the outgoings reading (owner 2026-11-21: justify the debits too).

The rows are written as the CIMB import writes them (kind, posted_at, raw_row). The texts follow
the bank's formats with invented names, codes and amounts.
"""

from __future__ import annotations

from datetime import date, datetime

import pytest

from backend.services.accounting.outgoing_justify import billing_system
from backend.services.accounting.outgoings import load_outgoings, read_outgoing
from backend.services.invoicing.entities import DEFAULT_ENTITY_KEY, ENTITIES
from backend.tests.services.test_accounting_reconcile_integration import (
    MIGRATION_375,
    MIGRATION_376,
    _drop_db,
    _forward_sql_of,
    _fresh_db,
)

ACCOUNT = ENTITIES[DEFAULT_ENTITY_KEY].bank_account_number
TRANSFER = "OCTO Biz TO CONTOH PENERIMA IBI261121000000001 CENAIDJA Reimburse PNBP an. Contoh"


@pytest.fixture
async def db():
    conn, dbname, user = await _fresh_db()
    try:
        await conn.execute(_forward_sql_of(MIGRATION_375))
        await conn.execute(_forward_sql_of(MIGRATION_376))
        yield conn
    finally:
        await _drop_db(conn, dbname, user)


async def _statement(conn, account=ACCOUNT) -> int:
    return await conn.fetchval(
        "INSERT INTO bank_statements (source_format, account_number) VALUES ('csv', $1) RETURNING id",
        account,
    )


async def _row(
    conn,
    sid: int,
    kind: str | None,
    amount: int,
    text: str,
    at: datetime,
    *,
    direction="debit",
    status="unmatched",
    payment_type="TR TO REMITT",
    reference: str | None = None,
) -> int:
    return await conn.fetchval(
        "INSERT INTO bank_transactions (statement_id, txn_date, posted_at, amount_idr, direction,"
        " kind, description, raw_row, reconciled_status)"
        " VALUES ($1, $2, $3, $4, $5, $6, $7, $8::jsonb, $9) RETURNING id",
        sid,
        at.date(),
        at,
        amount,
        direction,
        kind,
        text,
        # A dict: the connection's jsonb codec encodes it, as the import's connection does.
        {"Payment Type": payment_type, "Other Reference": reference},
        status,
    )


@pytest.mark.parametrize(
    ("kind", "text", "expected"),
    [
        (
            "transfer_out",
            TRANSFER,
            {
                "label": "Transfer",
                "payee": "CONTOH PENERIMA",
                "purpose": "Reimburse PNBP an. Contoh",
                "detail": "Reimburse PNBP an. Contoh",
            },
        ),
        (
            "transfer_out",
            "OCTO Biz TO CONTOH PENERIMA IBI261121000000002 BNINIDJA",
            {
                "label": "Transfer",
                "payee": "CONTOH PENERIMA",
                "purpose": "",
                "detail": "no purpose written",
            },
        ),
        (
            "government_fee",
            "EMPN BILLING  820261120000001  ",
            {
                "label": "PNBP",
                "billing_code": "820261120000001",
                "detail": "e-billing 820261120000001",
            },
        ),
        (
            "government_fee",
            "EMPN BILLING  020261006000001",
            {
                "label": "Tax",
                "billing_code": "020261006000001",
                "detail": "e-billing 020261006000001",
            },
        ),
        (
            "government_fee",
            "EMPN BILLING  520261006000001",
            {
                "label": "Customs",
                "billing_code": "520261006000001",
                "detail": "e-billing 520261006000001",
            },
        ),
        # a debit the import did not store as a state payment is read by its stored kind
        (
            "other",
            "EMPN BILLING  020261006000001",
            {"label": "Other", "detail": "EMPN BILLING  020261006000001"},
        ),
        # not 15 digits: the first digit says nothing, the debit is read as it was before
        (
            "government_fee",
            "EMPN BILLING  1",
            {"label": "PNBP", "billing_code": "1", "detail": "e-billing 1"},
        ),
        (
            "cash_withdrawal",
            "BDS          CLEARING Bali - Contoh 1910 1910001CONTOH PENARIK",
            {
                "label": "Cash withdrawal",
                "cheque": "1910001",
                "payee": "CONTOH PENARIK",
                "detail": "Bali - Contoh 1910, cheque 1910001",
            },
        ),
        (
            "cash_withdrawal",
            "BDS          CLEARING Bali - Contoh Graha 1501001",
            {
                "label": "Cash withdrawal",
                "cheque": "1501001",
                "payee": None,
                "detail": "Bali - Contoh Graha, cheque 1501001",
            },
        ),
        ("payroll", "BULAN OKTOBER", {"label": "Payroll", "detail": "BULAN OKTOBER"}),
        ("bank_fee", "", {"label": "Bank charges", "detail": "MONTHLY ADMIN FEE"}),
        (
            "other",
            "BizChannel  BILL 400000000000 BPJSTK 2026112000000000",
            {"label": "BPJS", "detail": "BizChannel  BILL 400000000000 BPJSTK 2026112000000000"},
        ),
        (
            "transfer_out",
            "an unexpected text",
            {"label": "Transfer", "detail": "an unexpected text"},
        ),
        ("mystery", "x", {"label": "Other", "detail": "x"}),
    ],
)
def test_the_bank_text_is_read_apart(kind, text, expected) -> None:
    payment_type = "MONTHLY ADMIN FEE" if kind == "bank_fee" else "X"
    assert read_outgoing(kind, text, payment_type) == expected


@pytest.mark.parametrize(
    ("code", "system"),
    [
        ("020261006000001", "tax"),
        ("120261006000001", "tax"),
        ("220261006000001", "tax"),
        ("320261006000001", "tax"),
        ("420261006000001", "customs"),
        ("520261006000001", "customs"),
        ("620261006000001", "customs"),
        ("720261006000001", "pnbp"),
        ("820261006000001", "pnbp"),
        ("920261006000001", "pnbp"),
        # a code that is not 15 digits long is not read
        ("02026100600000", None),
        ("0202610060000011", None),
        ("0", None),
        ("", None),
        (None, None),
    ],
)
def test_the_first_digit_of_a_billing_code_names_the_system_that_issued_it(code, system) -> None:
    assert billing_system(code) == system


async def test_a_tax_or_customs_billing_code_is_not_listed_as_pnbp(db) -> None:
    sid = await _statement(db)
    at = datetime(2026, 10, 6, 9, 0, 0)

    async def paid(code: str, amount: int, hour: int, pad: str = "") -> int:
        return await _row(
            db,
            sid,
            "government_fee",
            amount,
            f"{pad}EMPN BILLING  {code}{pad}",
            at.replace(hour=hour),
            payment_type="BILL PAYMENT",
        )

    pnbp = await paid("820261006000001", 500_000, 9)
    # spaces around the bank's text: the row, its kind and the totals read the same trimmed code
    tax = await paid("020261006000001", 90_000, 10, pad="  ")
    customs = await paid("420261006000001", 40_000, 11)
    withheld = await _row(
        db, sid, "tax", 10_000, "x", at.replace(hour=12), payment_type="WITHHOLDING TAX"
    )

    result = await load_outgoings(db)

    items = {i["id"]: i for i in result["items"]}
    assert [(items[t]["kind"], items[t]["reading"]["label"]) for t in (pnbp, tax, customs)] == [
        ("government_fee", "PNBP"),
        ("tax", "Tax"),
        ("other", "Customs"),
    ]
    assert (items[withheld]["kind"], items[withheld]["reading"]["label"]) == ("tax", "Tax")
    # the code is still shown and counted: a tax code debited twice is a double payment too
    assert items[tax]["reading"] == {
        "label": "Tax",
        "billing_code": "020261006000001",
        "detail": "e-billing 020261006000001",
        "code_debits": 1,
    }
    # each is counted under the kind it is listed under, so a filter by kind shows what it counts
    assert result["by_kind"] == [
        {"kind": "government_fee", "label": "PNBP", "n": 1, "total_idr": 500_000},
        {"kind": "tax", "label": "Tax", "n": 2, "total_idr": 100_000},
        {"kind": "other", "label": "Other", "n": 1, "total_idr": 40_000},
    ]
    assert (result["n"], result["total_idr"]) == (4, 640_000)
    for kind in ("government_fee", "tax", "other"):
        listed = [i for i in result["items"] if i["kind"] == kind]
        counted = next(k for k in result["by_kind"] if k["kind"] == kind)
        assert (len(listed), sum(i["amount_idr"] for i in listed)) == (
            counted["n"],
            counted["total_idr"],
        )


async def test_only_unjustified_debits_newest_first_with_totals(db) -> None:
    sid = await _statement(db)
    t1 = datetime(2026, 11, 20, 9, 0, 0)
    old = await _row(db, sid, "government_fee", 5_000_000, "EMPN BILLING  820261119000001", t1)
    new = await _row(
        db, sid, "government_fee", 1_000_000, "EMPN BILLING  820261121000001", t1.replace(day=21)
    )
    same_day_later = await _row(db, sid, "payroll", 7_000_000, "BULAN OKTOBER", t1.replace(hour=18))
    await _row(db, sid, "client_credit", 9_000_000, "BFS FR CONTOH", t1, direction="credit")
    await _row(db, sid, "government_fee", 2_000_000, "EMPN BILLING  1", t1, status="ignored")
    await _row(db, sid, "transfer_out", 3_000_000, TRANSFER, t1, status="manual")

    result = await load_outgoings(db)

    assert [i["id"] for i in result["items"]] == [new, same_day_later, old]
    assert result["by_kind"] == [
        {"kind": "payroll", "label": "Payroll", "n": 1, "total_idr": 7_000_000},
        {"kind": "government_fee", "label": "PNBP", "n": 2, "total_idr": 6_000_000},
    ]
    assert (result["n"], result["total_idr"]) == (3, 13_000_000)
    assert (result["n_justified"], result["justified_total_idr"]) == (0, 0)
    first = result["items"][0]
    assert first["posted_at"] is not None and first["txn_date"] == date(2026, 11, 21)
    assert {k: v for k, v in first.items() if k not in ("posted_at", "txn_date")} == {
        "id": new,
        "amount_idr": 1_000_000,
        "kind": "government_fee",
        "description": "EMPN BILLING  820261121000001",
        "company_key": DEFAULT_ENTITY_KEY,
        "reading": {
            "label": "PNBP",
            "billing_code": "820261121000001",
            "detail": "e-billing 820261121000001",
            "code_debits": 1,
        },
        "fee_of_txn_id": None,
        "state": "to_justify",
        "justification": None,
    }


async def test_a_fee_is_paired_with_the_transfer_of_its_bank_reference(db) -> None:
    sid = await _statement(db)
    other_sid = await _statement(db)
    at = datetime(2026, 11, 21, 13, 19, 40)
    commission = "REMITTANCE COMMISSION"
    transfer = await _row(db, sid, "transfer_out", 12_000_000, TRANSFER, at, reference="R1")
    # Another transfer in the same second, under its own reference.
    neighbour = await _row(
        db,
        sid,
        "transfer_out",
        3_000_000,
        TRANSFER.replace("CONTOH PENERIMA", "B"),
        at,
        reference="R2",
    )
    fee = await _row(
        db, sid, "transfer_fee", 2_500, TRANSFER, at, payment_type=commission, reference="R1"
    )
    lone_fee = await _row(
        db, sid, "transfer_fee", 2_500, "x", at, payment_type=commission, reference="R9"
    )
    no_ref_fee = await _row(db, sid, "transfer_fee", 2_500, "x", at, payment_type=commission)
    # Same reference, another statement: never paired across statements.
    other_fee = await _row(db, other_sid, "transfer_fee", 2_500, "x", at, reference="R1")

    by_id = {i["id"]: i for i in (await load_outgoings(db))["items"]}

    assert by_id[fee]["fee_of_txn_id"] == transfer
    assert by_id[fee]["reading"] == {
        "label": "Transfer fee",
        "payee": "CONTOH PENERIMA",
        "detail": "fee of the transfer to CONTOH PENERIMA",
    }
    for unpaired in (lone_fee, no_ref_fee, other_fee):
        assert by_id[unpaired]["fee_of_txn_id"] is None
        assert by_id[unpaired]["reading"] == {"label": "Transfer fee", "detail": "x"}
    assert by_id[transfer]["fee_of_txn_id"] is None and by_id[neighbour]["fee_of_txn_id"] is None


async def test_a_reference_shared_by_two_transfers_pairs_no_fee(db) -> None:
    sid = await _statement(db)
    at = datetime(2026, 11, 21, 10, 0, 0)
    await _row(db, sid, "transfer_out", 1_000_000, TRANSFER, at, reference="R1")
    await _row(db, sid, "transfer_out", 2_000_000, TRANSFER, at, reference="R1")
    fee = await _row(db, sid, "transfer_fee", 2_500, "x", at, reference="R1")
    by_id = {i["id"]: i for i in (await load_outgoings(db))["items"]}
    assert by_id[fee]["fee_of_txn_id"] is None


async def test_the_limit_never_makes_a_shared_reference_look_unique(db) -> None:
    """Gate 555 round 1: two transfers under one reference, the limit hiding one of them."""
    sid = await _statement(db)
    older = datetime(2026, 11, 20, 10, 0, 0)
    await _row(db, sid, "transfer_out", 1_000_000, TRANSFER, older, reference="R1")
    newer = older.replace(day=21)
    transfer = await _row(db, sid, "transfer_out", 2_000_000, TRANSFER, newer, reference="R1")
    fee = await _row(db, sid, "transfer_fee", 2_500, "x", newer, reference="R1")
    listed = (await load_outgoings(db, limit=2))["items"]
    assert [i["id"] for i in listed] == [fee, transfer]
    assert listed[0]["fee_of_txn_id"] is None
    assert listed[0]["reading"] == {"label": "Transfer fee", "detail": "x"}


async def test_a_fee_pairs_with_its_transfer_even_when_that_transfer_is_not_listed(db) -> None:
    sid = await _statement(db)
    at = datetime(2026, 11, 21, 10, 0, 0)
    justified = await _row(
        db, sid, "transfer_out", 1_000_000, TRANSFER, at, reference="R1", status="manual"
    )
    beyond = await _row(
        db, sid, "transfer_out", 1_000_000, TRANSFER, at.replace(day=1), reference="R2"
    )
    fee1 = await _row(db, sid, "transfer_fee", 2_500, "x", at, reference="R1")
    fee2 = await _row(db, sid, "transfer_fee", 2_500, "x", at.replace(day=2), reference="R2")
    by_id = {i["id"]: i for i in (await load_outgoings(db, limit=2))["items"]}
    assert set(by_id) == {fee1, fee2}
    assert (by_id[fee1]["fee_of_txn_id"], by_id[fee2]["fee_of_txn_id"]) == (justified, beyond)
    assert by_id[fee1]["reading"]["payee"] == "CONTOH PENERIMA"


async def test_an_account_no_company_owns_is_other_and_the_limit_bounds_the_list(db) -> None:
    sid = await _statement(db, account="000-NOT-OURS")
    at = datetime(2026, 11, 21, 10, 0, 0)
    for minute in range(3):
        await _row(db, sid, "bank_fee", 10_000, "", at.replace(minute=minute))
    result = await load_outgoings(db, limit=2)
    assert [i["company_key"] for i in result["items"]] == ["account:000", "account:000"]
    assert (result["n"], result["total_idr"]) == (3, 30_000)


async def test_nothing_to_justify(db) -> None:
    assert await load_outgoings(db) == {
        "items": [],
        "by_kind": [],
        "n": 0,
        "total_idr": 0,
        "n_justified": 0,
        "justified_total_idr": 0,
    }


async def test_month_bounds_filter_before_limit_and_totals(db) -> None:
    sid = await _statement(db)
    for when, amount in [
        (datetime(2026, 10, 31), 100),
        (datetime(2026, 11, 1), 200),
        (datetime(2026, 11, 30), 300),
        (datetime(2026, 12, 1), 400),
    ]:
        await _row(db, sid, "bank_fee", amount, "MONTH BOUNDARY", when)
    scoped = await load_outgoings(db, month=date(2026, 11, 1), limit=1)
    assert [i["txn_date"] for i in scoped["items"]] == [date(2026, 11, 30)]
    assert (scoped["n"], scoped["total_idr"]) == (2, 500)
    history = await load_outgoings(db)
    assert (history["n"], history["total_idr"]) == (4, 1000)


async def test_since_is_an_open_period_for_rows_and_totals(db) -> None:
    sid = await _statement(db)
    for when, amount in [
        (datetime(2026, 10, 31), 100),
        (datetime(2026, 11, 1), 200),
        (datetime(2026, 12, 1), 400),
    ]:
        await _row(db, sid, "bank_fee", amount, "OPEN PERIOD", when)
    open_period = await load_outgoings(db, since=date(2026, 11, 1))
    assert {i["txn_date"] for i in open_period["items"]} == {date(2026, 11, 1), date(2026, 12, 1)}
    assert (open_period["n"], open_period["total_idr"]) == (2, 600)
    november = await load_outgoings(db, month=date(2026, 11, 1))
    assert (november["n"], november["total_idr"]) == (1, 200)
