"""Bank Mandiri CSV statement reader (invented data only)."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

import pytest

from backend.services.accounting.bank_parser import BankParseError, check_running_balance
from backend.services.accounting.bank_pdf_readers import (
    parse_and_preview_statement,
    parse_mandiri_pages,
)
from backend.tests.fixtures.bank_pdf_builder import mandiri_page
from backend.tests.fixtures.bank_statement_builder import at, statement_text

HEADER = "AccountNo;Ccy;PostDate;Remarks;AdditionalDesc;Credit Amount;Debit Amount;Close Balance"
ACCT = "1230004567890"
PAYER = "20261116CENAIDJA010O0000000001           CENAIDJA/EXAMPLE PAYER ONE   000099102"

# (stamp, remarks, additional, credit, debit, balance); oldest first, opening 5,000,000.00
ROWS = [
    ("16 November 2026 14:11:01", PAYER, PAYER, "3000000.00", "0.00", "8000000.00"),
    ("16 November 2026 14:11:01", "SETORAN  TUNAI", "", "500000.00", "0.00", "8500000.00"),
    ("30 November 2026 23:59:00", "Biaya Adm Bulanan", "", "0.00", "25000.00", "8475000.00"),
    ("30 November 2026 23:59:00", "Bunga Rekening", "", "10000.00", "0.00", "8485000.00"),
    ("30 November 2026 23:59:00", "Pajak Bunga", "extra   note", "0.00", "2000.00", "8483000.00"),
]


def _line(r, acct=ACCT, ccy="IDR"):
    stamp, rem, add, cr, db, bal = r
    return ";".join([acct, ccy, stamp, rem, add, cr, db, bal])


def _csv(rows=ROWS, header=HEADER, **kw) -> bytes:
    return ("\r\n".join([header, *(_line(r, **kw) for r in rows)]) + "\r\n").encode()


def _refused(data: bytes) -> str:
    with pytest.raises(BankParseError) as exc:
        parse_and_preview_statement(data)
    return str(exc.value)


def test_every_value_of_the_statement() -> None:
    stmt, report = parse_and_preview_statement(_csv())
    assert (stmt.bank_code, stmt.source_format) == ("bank_mandiri", "csv")
    assert stmt.account_number == ACCT
    assert stmt.opening_balance == Decimal("5000000.00")
    assert stmt.closing_balance == Decimal("8483000.00")
    assert stmt.order_decided_by == "timestamps"
    t = stmt.transactions
    assert [x.posted_at for x in t] == [
        datetime(2026, 11, 16, 14, 11, 1), datetime(2026, 11, 16, 14, 11, 1),
        datetime(2026, 11, 30, 23, 59, 0), datetime(2026, 11, 30, 23, 59, 0),
        datetime(2026, 11, 30, 23, 59, 0),
    ]  # fmt: skip
    assert [x.credit for x in t] == [
        Decimal(v) for v in ("3000000.00", "500000.00", "0.00", "10000.00", "0.00")
    ]
    assert [x.debit for x in t] == [
        Decimal(v) for v in ("0.00", "0.00", "25000.00", "0.00", "2000.00")
    ]
    assert [x.balance for x in t][-1] == Decimal("8483000.00")
    assert [x.direction for x in t] == ["credit", "credit", "debit", "credit", "debit"]
    assert [x.amount_idr for x in t] == [3000000, 500000, 25000, 10000, 2000]
    assert [x.kind for x in t] == ["other", "other", "bank_fee", "interest", "other"]
    assert t[0].description == "20261116CENAIDJA010O0000000001 CENAIDJA/EXAMPLE PAYER ONE 000099102"
    assert t[1].description == "SETORAN TUNAI"
    assert t[4].description == "Pajak Bunga extra note"
    assert set(t[0].raw_row) == set(HEADER.split(";"))
    assert check_running_balance(t) == []
    assert report["row_count"] == 5 and report["opening_balance"] == "5000000.00"
    assert report["period"] == {"first": "2026-11-16T14:11:01", "last": "2026-11-30T23:59:00"}
    assert report["balance_check"] == {"ok": True, "mismatch_positions": []}


def test_the_same_movements_as_the_mandiri_pdf_are_the_same_values() -> None:
    pdf_rows = [
        ("16 Nov 2026", "09:15:00", ["Transfer keluar"], "2,500,000.00", "0.00", "7,500,000.00"),
        ("16 Nov 2026", "10:30:05", ["Setoran masuk"], "0.00", "1,000,000.00", "8,500,000.00"),
        ("17 Nov 2026", "23:59:00", ["Biaya Adm 17506"], "25,000.00", "0.00", "8,475,000.00"),
    ]
    pdf = parse_mandiri_pages(
        [
            mandiri_page(
                pdf_rows,
                opening="10,000,000.00",
                closing="8,475,000.00",
                total_debit="2,525,000.00",
                total_credit="1,000,000.00",
            )  # fmt: skip
        ]
    )
    csv_rows = [
        ("16 November 2026 09:15:00", "Transfer keluar", "", "0.00", "2500000.00", "7500000.00"),
        ("16 November 2026 10:30:05", "Setoran masuk", "", "1000000.00", "0.00", "8500000.00"),
        ("17 November 2026 23:59:00", "Biaya Adm 17506", "", "0.00", "25000.00", "8475000.00"),
    ]
    stmt, _ = parse_and_preview_statement(_csv(csv_rows))
    fields = ("posted_at", "txn_date", "debit", "credit", "balance", "direction", "amount_idr",
              "running_balance_idr", "kind", "description")  # fmt: skip
    for a, b in zip(stmt.transactions, pdf.transactions, strict=True):
        assert [getattr(a, f) for f in fields] == [getattr(b, f) for f in fields]
    assert [t.kind for t in stmt.transactions] == ["other", "other", "bank_fee"]


def test_english_and_indonesian_month_names_and_one_digit_days() -> None:
    names = [("2 January 2026", 1), ("5 Februari 2026", 2), ("9 Maret 2026", 3), ("1 Mei 2026", 5),
             ("3 Agustus 2026", 8), ("4 Desember 2026", 12), ("7 October 2026", 10)]  # fmt: skip
    for text, month in names:
        row = (f"{text} 08:05:09", "x", "", "1.00", "0.00", "1.00")
        stmt, _ = parse_and_preview_statement(_csv([row]))
        assert stmt.transactions[0].posted_at == datetime(
            2026, month, int(text.split()[0]), 8, 5, 9
        )


def test_a_newest_first_export_is_read_oldest_first() -> None:
    stmt, _ = parse_and_preview_statement(_csv(ROWS[::-1]))
    assert [t.balance for t in stmt.transactions] == [Decimal(r[5]) for r in ROWS]
    assert stmt.opening_balance == Decimal("5000000.00")
    assert check_running_balance(stmt.transactions) == []


def test_an_order_nothing_decides_keeps_the_export_oldest_first() -> None:
    # One second, a debit and its reversal: dates and balance chain read the same both ways.
    rows = [
        ("16 November 2026 14:11:01", "TRANSFER KELUAR", "", "0.00", "100.00", "900.00"),
        ("16 November 2026 14:11:01", "KOREKSI", "", "100.00", "0.00", "1000.00"),
    ]
    stmt, report = parse_and_preview_statement(_csv(rows))
    assert stmt.order_decided_by == "default"
    assert [x.direction for x in stmt.transactions] == ["debit", "credit"]
    assert (stmt.opening_balance, stmt.closing_balance) == (Decimal("1000.00"), Decimal("1000.00"))
    assert (report["opening_balance"], report["closing_balance"]) == ("1000.00", "1000.00")
    assert report["balance_check"]["ok"] is True


def test_amounts_with_cents_are_exact() -> None:
    rows = [
        ("16 November 2026 09:00:00", "SETORAN TUNAI", "", "1000.58", "0.00", "6000.68"),
        ("17 November 2026 09:00:00", "Biaya Adm Bulanan", "", "0.00", "0.10", "6000.58"),
        ("18 November 2026 09:00:00", "Bunga Rekening", "", "12345.67", "0.00", "18346.25"),
    ]
    stmt, report = parse_and_preview_statement(_csv(rows))
    t = stmt.transactions
    assert [x.credit for x in t] == [Decimal("1000.58"), Decimal("0.00"), Decimal("12345.67")]
    assert [x.debit for x in t] == [Decimal("0.00"), Decimal("0.10"), Decimal("0.00")]
    assert [x.balance for x in t] == [Decimal("6000.68"), Decimal("6000.58"), Decimal("18346.25")]
    assert stmt.opening_balance == Decimal("5000.10")
    assert (report["opening_balance"], report["closing_balance"]) == ("5000.10", "18346.25")
    assert (report["total_credit"], report["total_debit"]) == ("13346.25", "0.10")
    assert report["balance_check"]["ok"] is True


def test_a_final_line_without_a_line_end_and_a_byte_order_mark_are_read() -> None:
    data = b"\xef\xbb\xbf" + _csv().rstrip()
    assert parse_and_preview_statement(data)[0].account_number == ACCT


def test_a_file_whose_balances_do_not_add_up_is_not_clean() -> None:
    bad = [*ROWS[:2], ("30 November 2026 23:59:00", "x", "", "0.00", "25000.00", "9999999.00")]
    stmt, report = parse_and_preview_statement(_csv(bad))
    assert check_running_balance(stmt.transactions) == [2]
    assert report["balance_check"] == {"ok": False, "mismatch_positions": [2]}


@pytest.mark.parametrize(
    ("data", "text"),
    [
        (_csv(acct="1"), None),  # control, read
        (
            (_csv().decode().replace(ACCT, "9990000000001", 1)).encode(),
            "file holds more than one account: upload one statement per file",
        ),
        (_csv(ccy="USD"), "only IDR statements are read: this statement is in another currency"),
        (
            (_csv().decode().replace("IDR;16 November 2026 14:11:01;", "IDR;", 1)).encode(),
            "file line 2: row does not have exactly 8 fields",
        ),
        (
            _csv([("16-11-2026 14:11:01", "x", "", "1.00", "0.00", "1.00")]),
            "file line 2: PostDate is not a timestamp",
        ),
        (
            _csv([("31 Foo 2026 14:11:01", "x", "", "1.00", "0.00", "1.00")]),
            "file line 2: PostDate is not a timestamp",
        ),
        (
            _csv([("31 November 2026 14:11:01", "x", "", "1.00", "0.00", "1.00")]),
            "file line 2: PostDate is not a timestamp",
        ),
        (
            _csv([("1 November 2026 14:11:01", "x", "", "1,000.00", "0.00", "1.00")]),
            "file line 2: Credit Amount is not a plain decimal amount",
        ),
        (
            _csv([("1 November 2026 14:11:01", "x", "", "1.00", "-5.00", "1.00")]),
            "file line 2: Debit Amount is not a plain decimal amount",
        ),
        (
            _csv([("1 November 2026 14:11:01", "x", "", "1.00", "0.00", "abc")]),
            "file line 2: Close Balance is not a plain decimal amount",
        ),
        (
            _csv([("1 November 2026 14:11:01", "x", "", "1.00", "2.00", "1.00")]),
            "file line 2: row has both a debit and a credit amount",
        ),
        ((HEADER + "\r\n").encode(), "statement has no transactions"),
    ],
)
def test_each_refusal_has_its_exact_text(data: bytes, text: str | None) -> None:
    if text is None:
        parse_and_preview_statement(data)
    else:
        assert _refused(data) == text


def test_a_line_number_counts_the_lines_of_the_file() -> None:
    rows = [*ROWS[:2], ("30 November 2026 23:59:00", "x", "", "1.00", "0.00", "x")]
    assert _refused(_csv(rows)).startswith("file line 4: Close Balance")


def test_no_refusal_carries_a_cell_of_the_file() -> None:
    secret = "SECRETCELL"
    for row in (
        (secret, "x", "", "1.00", "0.00", "1.00"),
        ("1 November 2026 14:11:01", "x", "", secret, "0.00", "1.00"),
    ):
        assert secret not in _refused(_csv([row]))
    assert secret not in _refused(_csv(acct=secret, ccy=secret))


def test_the_header_decides_the_reader() -> None:
    cimb = statement_text([(at(2, 9), "DIRECT DEBIT", "100.00", "0.00")], opening="1000.00")
    stmt, _ = parse_and_preview_statement(cimb.encode())
    assert (stmt.bank_code, stmt.source_format) == ("cimb_niaga", "csv")
    # leading blank lines and a spaced header still reach the Mandiri reader
    spaced = ("\r\n \r\n" + _csv().decode().replace(";Ccy;", " ; Ccy ;", 1)).encode()
    assert parse_and_preview_statement(spaced)[0].bank_code == "bank_mandiri"
    # a header with another column is not Mandiri: today's CIMB refusal
    other = _csv(header=HEADER + ";Extra")
    assert _refused(other) == "no 'Post Date' header row found: not a CIMB statement export"
    assert _refused(b"nothing;useful\r\nhere;at all\r\n") == (
        "no 'Post Date' header row found: not a CIMB statement export"
    )
