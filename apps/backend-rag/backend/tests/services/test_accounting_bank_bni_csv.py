"""Original BNIdirect inquiry layout, invented account and transactions only."""

import asyncio
from decimal import Decimal
from unittest.mock import AsyncMock

import asyncpg
import pytest

from backend.services.accounting import bank_import_service
from backend.services.accounting.bank_parser import BankParseError
from backend.services.accounting.bank_pdf_readers import (
    parse_and_preview_statement,
    parse_bni_pages,
)
from backend.services.invoicing import entities
from backend.tests.fixtures.bank_pdf_builder import bni_page
from backend.tests.services.test_accounting_bank_import import (
    ADMIN,
    OUTSIDER,
    URL_IMPORT,
    URL_PREVIEW,
    _app,
    _ok_result,
)
from backend.tests.services.test_accounting_bank_import_integration import (
    _counts,
    _create_db,
    _drop_db,
    _dsn,
    _import,
)

HEADER = "Post Date,Value Date,Branch,Journal No.,Description,Debit,Credit,"
A = '03/02/26 14.23.19,03/02/26 14.23.19,0004,000101,"Sample, ""one""",.00,"1,234.56",'
B = '03/02/26 08.00.00,03/02/26 08.00.00,0004,000102,Sample fee,"17.50",.00,'
C = A.replace("000101", "000103")
ACCOUNT = "000000000024"


def csv_bytes(*rows):
    return ("\n".join([HEADER, *rows]) + "\n\n").encode()


@pytest.fixture(autouse=True)
def registry(monkeypatch):
    entity = entities.InvoiceEntity(
        "bni_test", "Example", None, None, "Example", ACCOUNT, "BNI", None, "BNINIDJA"
    )
    monkeypatch.setattr(entities, "ENTITIES", {entity.key: entity})
    # Consumers also hold a direct reference to the registry.
    from backend.services.accounting import companies

    monkeypatch.setattr(companies, "ENTITIES", entities.ENTITIES)
    return entity


def test_partial_report_never_claims_a_balance_or_guesses_from_description():
    stmt, report = parse_and_preview_statement(
        b"\xef\xbb\xbf" + csv_bytes(A, B, C).replace(b"\n", b"\r\n")
    )
    assert (stmt.bank_code, stmt.source_format) == ("bni", "csv")
    assert report["account"]["number"] == ACCOUNT
    assert report["partial"] is True and report["balance_check"]["ok"] is None
    assert report["opening_balance"] is report["closing_balance"] is None
    assert report["row_count"] == 3
    assert report["period"] == {"first": "2026-02-03T08:00:00", "last": "2026-02-03T14:23:19"}
    assert (report["total_credit"], report["total_debit"]) == ("2469.12", "17.50")
    assert [t.raw_row["Journal No."] for t in stmt.transactions] == ["000101", "000102", "000103"]
    assert stmt.transactions[0].description == 'Sample, "one"'
    assert stmt.transactions[0].credit == Decimal("1234.56")
    assert all(t.running_balance_idr is t.balance is None for t in stmt.transactions)


@pytest.mark.parametrize(
    "row",
    [
        A.replace("03/02", "31/02"),
        A.replace("14.23.19", "24.00.00", 1),
        A.replace("0004", "0e04"),
        A.replace("000101", ""),
        A.replace(".00,", "2.00,"),
        A.replace("1,234.56", ".00"),
        A.replace("1,234.56", "-1.00"),
        A.replace("1,234.56", "1,23.56"),
        A.replace("1,234.56", "12.567"),
        A.replace("1,234.56", "9e4"),
        A.replace("1,234.56", "10000000000000000.00"),
        A.replace("Sample", "Sam\x00ple"),
        A + "junk",
        A.replace('",.00,', ",.00,"),
        A.replace("Sample", "Sam\nple"),
        B,
    ],
)
def test_invalid_or_repeated_row_refuses_the_whole_file_without_bank_text(row):
    with pytest.raises(BankParseError) as error:
        parse_and_preview_statement(csv_bytes(B, row))
    assert "Sample" not in str(error.value) and "000101" not in str(error.value)


def test_trailing_delimiter_is_optional_and_leading_zeroes_survive():
    short = csv_bytes(A.rstrip(",")).replace(b"Credit,\n", b"Credit\n")
    assert parse_and_preview_statement(short)[0].transactions[0].raw_row["Journal No."] == "000101"
    assert len(_csv(B, A.rstrip(",")).transactions) == 2


def test_rejects_empty_or_ambiguous_destination(registry):
    with pytest.raises(BankParseError):
        parse_and_preview_statement(csv_bytes())
    entities.ENTITIES["bni_second"] = registry
    with pytest.raises(BankParseError):
        parse_and_preview_statement(csv_bytes(A))


def test_import_needs_the_exact_confirmed_account_and_staff_access(mock_db_pool, monkeypatch):
    files = {"file": ("upload.csv", csv_bytes(A), "text/csv")}
    save = AsyncMock(return_value=_ok_result())
    monkeypatch.setattr(bank_import_service, "import_statement", save)
    history = AsyncMock(return_value={"stored": {"rows": 0}})
    monkeypatch.setattr(bank_import_service, "preview_history", history)
    client = _app(mock_db_pool, ADMIN)
    assert client.post(URL_PREVIEW, files=files).json()["partial"] is True
    for data in ({}, {"confirmed_account": ACCOUNT[1:]}, {"confirmed_account": "yes"}):
        assert client.post(URL_IMPORT, files=files, data=data).status_code == 422
    confirmed = {"confirmed_account": ACCOUNT}
    assert (
        _app(mock_db_pool, OUTSIDER).post(URL_IMPORT, files=files, data=confirmed).status_code
        == 403
    )
    save.assert_not_awaited()
    assert client.post(URL_IMPORT, files=files, data=confirmed).status_code == 200
    save.assert_awaited_once()


@pytest.fixture
async def scratch():
    conn, name = await _create_db()
    try:
        yield conn, name
    finally:
        await _drop_db(conn, name)


def _csv(*lines):
    return parse_and_preview_statement(csv_bytes(*lines))[0]


def _pdf():
    page = bni_page(
        [
            ("03/02/2026", "08.00.00", "000102", "Fee", "17.50", "D", "982.50"),
            ("03/02/2026", "14.23.19", "000101", "Receipt", "1,234.56", "C", "2,217.06"),
        ],
        account=ACCOUNT,
        beginning="1,000.00",
        total_debit="17.50",
        total_credit="1,234.56",
    )
    return parse_bni_pages([page])


async def test_filtered_exports_preserve_ties_retries_and_original_source(scratch):
    from backend.services.accounting.companies import load_companies

    conn, _ = scratch
    extra = B.replace("08.00.00", "10.00.00")  # same journal, another posting
    first = await _import(conn, _csv(A, B))
    assert first.rows_inserted == 2 and first.history_segments is None
    assert await conn.fetchval(
        "SELECT balance_check_ok IS NULL AND opening_balance IS NULL AND closing_balance IS NULL "
        "AND opening_balance_idr IS NULL AND closing_balance_idr IS NULL FROM bank_statements"
    )
    result = await _import(conn, _csv(C, extra, A))
    assert (result.rows_inserted, result.rows_duplicate) == (2, 1)
    assert (await _import(conn, _csv(C, A, B))).nothing_new
    assert await _counts(conn) == (2, 4)
    company = (await load_companies(conn))[0]
    assert company["has_partial_export"] and company["to_reconcile"] == 2
    assert (
        await conn.fetchval(
            "SELECT count(*) FROM bank_transactions WHERE balance IS NULL AND running_balance_idr IS NULL "
            "AND reconciled_status='unmatched' AND raw_row->>'Branch'='0004'"
        )
        == 4
    )
    assert await conn.fetchval("SELECT sum(credit - debit) FROM bank_transactions") == Decimal(
        "2434.12"
    )
    preview = await bank_import_service.preview_history(conn, _csv(B, C))
    assert preview["stored"]["rows"] == 2 and preview["gaps"] == []
    assert preview["history_segments"] is None


@pytest.mark.parametrize("pdf_first", [False, True])
async def test_partial_and_full_overlap_in_both_orders(scratch, pdf_first):
    conn, _ = scratch
    first, second = (_pdf(), _csv(A)) if pdf_first else (_csv(A), _pdf())
    await _import(conn, first)
    original_id = await conn.fetchval("SELECT id FROM bank_transactions WHERE credit > 0")
    preview = await bank_import_service.preview_history(conn, second)
    assert preview["stored"]["rows"] == 1
    result = await _import(conn, second)
    assert (result.rows_inserted, result.rows_duplicate) == (0 if pdf_first else 1, 1)
    assert (await _import(conn, _pdf())).nothing_new
    assert (await _import(conn, _csv(A, B))).nothing_new
    assert (await _counts(conn))[1] == 2
    assert await conn.fetchval("SELECT id FROM bank_transactions WHERE credit > 0") == original_id


async def test_conflicts_fail_atomically_and_no_partial_row_can_fill_a_complete_period(scratch):
    conn, _ = scratch
    await _import(conn, _pdf())
    mismatch = _csv(C, A.replace("1,234.56", "1,234.55"))
    with pytest.raises(bank_import_service.BankImportError):
        await bank_import_service.preview_history(conn, mismatch)
    with pytest.raises(bank_import_service.BankImportError):
        await _import(conn, mismatch)
    with pytest.raises(bank_import_service.BankImportError):
        await _import(conn, _csv(B.replace("08.00.00", "09.00.00")))
    assert await _counts(conn) == (1, 2)


@pytest.mark.parametrize("pdf_first", [False, True])
async def test_ambiguous_pdf_journal_refuses_without_disturbing_existing_rows(scratch, pdf_first):
    conn, _ = scratch
    pdf = _pdf()
    pdf.transactions[-1].raw_row["Journal No."] = ""
    first, second = (pdf, _csv(A)) if pdf_first else (_csv(A), pdf)
    await _import(conn, first)
    with pytest.raises(bank_import_service.BankImportError):
        await bank_import_service.preview_history(conn, second)
    with pytest.raises(bank_import_service.BankImportError):
        await _import(conn, second)
    assert await _counts(conn) == (1, len(first.transactions))


async def test_two_simultaneous_imports_share_the_account_lock(scratch):
    conn, name = scratch
    other = await asyncpg.connect(_dsn(), database=name)
    try:
        results = await asyncio.gather(_import(conn, _csv(A, B)), _import(other, _csv(A, B)))
        assert sorted(r.rows_inserted for r in results) == [0, 2]
        assert await _counts(conn) == (1, 2)
    finally:
        await other.close()
