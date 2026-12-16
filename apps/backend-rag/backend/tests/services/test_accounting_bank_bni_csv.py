"""Original BNIdirect inquiry layout, invented account and transactions only."""

import asyncio
from decimal import Decimal
from unittest.mock import AsyncMock

import asyncpg
import httpx
import pytest

from backend.services.accounting import bank_import_service
from backend.services.accounting.bank_parser import BankParseError
from backend.services.accounting.bank_pdf_readers import (
    parse_and_preview_statement,
    parse_bni_pages,
)
from backend.services.invoicing import entities
from backend.tests.fixtures.bank_pdf_builder import bni_page, words_to_pdf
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


def _pdf_page(journal="000101"):
    return bni_page(
        [
            ("03/02/2026", "08.00.00", "000102", "Fee", "17.50", "D", "982.50"),
            ("03/02/2026", "14.23.19", journal, "Receipt", "1,234.56", "C", "2,217.06"),
        ],
        account=ACCOUNT,
        beginning="1,000.00",
        total_debit="17.50",
        total_credit="1,234.56",
    )


def _pdf():
    return parse_bni_pages([_pdf_page()])


async def test_http_csv_then_full_pdf_saves_evidence_and_reports_replay(scratch):
    conn, name = scratch
    csv = {"file": ("rows.csv", csv_bytes(A, B), "text/csv")}
    pdf = {"file": ("full.pdf", words_to_pdf([_pdf_page()]), "application/pdf")}
    async with asyncpg.create_pool(_dsn(), database=name, min_size=1, max_size=1) as pool:
        app = _app((pool, None), ADMIN).app
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            assert (await client.post(URL_IMPORT, files=csv)).status_code == 422
            preview = (await client.post(URL_PREVIEW, files=csv)).json()
            assert preview["partial"] and preview["stored"]["rows"] == 0
            assert await _counts(conn) == (0, 0)
            result = await client.post(URL_IMPORT, files=csv, data={"confirmed_account": ACCOUNT})
            assert result.json()["import"]["rows_inserted"] == 2
            full = (await client.post(URL_PREVIEW, files=pdf)).json()
            assert full["stored"]["rows"] == full["balances_to_verify"] == 2
            assert full["balance_check"]["ok"] is True
            saved = (await client.post(URL_IMPORT, files=pdf)).json()["import"]
            assert saved["rows_inserted"] == 0 and saved["balances_verified"] == 2
            assert not saved["nothing_new"]
            for files in (csv, pdf):
                seen = (await client.post(URL_PREVIEW, files=files)).json()
                assert seen["stored"]["rows"] == 2 and not seen.get("balances_to_verify")
            replay = (await client.post(URL_IMPORT, files=pdf)).json()["import"]
            assert replay["nothing_new"] and replay["rows_duplicate"] == 2
            inside = csv_bytes(B.replace("08.00.00", "10.00.00"))
            conflict = {"file": ("partial.csv", inside, "text/csv")}
            refused = await client.post(URL_PREVIEW, files=conflict)
            assert refused.status_code == 422
            assert refused.json() == {
                "detail": "statement disagrees with rows already stored "
                "(1 new row(s) fall inside the settled period of a stored statement)"
            }
    assert await _counts(conn) == (2, 2)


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
    more = _csv(C, extra, A)
    assert (await bank_import_service.preview_history(conn, more))["stored"]["rows"] == 1
    result = await _import(conn, more)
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
@pytest.mark.parametrize("journal", ["000101", "0000101"])
async def test_partial_and_full_overlap_in_both_orders(scratch, pdf_first, journal):
    conn, _ = scratch
    pdf = parse_and_preview_statement(words_to_pdf([_pdf_page(journal)]))[0]
    first, second = (pdf, _csv(A)) if pdf_first else (_csv(A), pdf)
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


async def test_all_movements_stored_pdf_can_verify_balances_once(scratch):
    from backend.services.accounting.companies import load_companies

    conn, name = scratch
    await _import(conn, _csv(A, B))
    await conn.execute("UPDATE bank_transactions SET reconciled_status = 'ignored' WHERE debit > 0")
    original = """
        SELECT id, statement_id, debit, credit, txn_date, description, raw_row, reconciled_status,
               matched_invoice_id, matched_practice_id FROM bank_transactions ORDER BY id
    """
    before = await conn.fetch(original)
    preview = await bank_import_service.preview_history(conn, _pdf())
    assert preview["stored"]["rows"] == preview["balances_to_verify"] == 2
    assert await _counts(conn) == (1, 2)
    assert not await conn.fetchval("SELECT count(balance) FROM bank_transactions")

    other = await asyncpg.connect(_dsn(), database=name)
    try:
        results = await asyncio.gather(*(_import(c, _pdf(), "proof.pdf") for c in (conn, other)))
    finally:
        await other.close()
    saved, replay = sorted(results, key=lambda r: r.nothing_new)
    assert (saved.rows_inserted, saved.rows_duplicate, saved.balances_verified) == (0, 2, 2)
    assert saved.statement_id is not None and not saved.nothing_new
    assert replay.nothing_new and replay.balances_verified == 0
    assert await conn.fetch(original) == before
    assert await conn.fetchval(
        "SELECT source_format = 'pdf' AND balance_check_ok AND rows_inserted = 0 "
        "AND rows_duplicate = 2 AND txn_count = 2 FROM bank_statements WHERE id=$1",
        saved.statement_id,
    )
    balances = await conn.fetch(
        "SELECT balance, running_balance_idr FROM bank_transactions ORDER BY posted_at"
    )
    assert [tuple(r) for r in balances] == [(Decimal("982.50"), 983), (Decimal("2217.06"), 2217)]
    assert not (await load_companies(conn))[0].get("has_partial_export")
    assert (await load_companies(conn, complete_statements_only=True))[0]["data_through"] == "2026-02-03"
    again = await bank_import_service.preview_history(conn, _pdf())
    assert again["stored"]["rows"] == 2 and not again.get("balances_to_verify")
    assert (await _import(conn, _pdf())).nothing_new
    assert (await _import(conn, _csv(A, B))).nothing_new
    assert await _counts(conn) == (2, 2)

    # A later, internally consistent export must not overwrite an already certified balance.
    changed = _pdf()
    for txn in changed.transactions:
        assert txn.balance is not None and txn.running_balance_idr is not None
        txn.balance += Decimal("1.00")
        txn.running_balance_idr += 1
    with pytest.raises(bank_import_service.BankImportError, match="ambiguous journal"):
        await _import(conn, changed)
    assert await _counts(conn) == (2, 2)


async def test_all_movements_stored_pdf_cannot_hide_an_extra_settled_row(scratch):
    conn, _ = scratch
    await _import(conn, _csv(A, B, C.replace("14.23.19", "10.25.20")))
    with pytest.raises(bank_import_service.BankImportError, match="settled period"):
        await bank_import_service.preview_history(conn, _pdf())
    with pytest.raises(bank_import_service.BankImportError, match="settled period"):
        await _import(conn, _pdf())
    assert await _counts(conn) == (1, 3)
    assert not await conn.fetchval("SELECT count(balance) FROM bank_transactions")


async def test_same_csv_journal_with_a_different_value_date_requires_review(scratch):
    conn, _ = scratch
    await _import(conn, _csv(A))
    changed = _csv(A.replace(",03/02/26", ",04/02/26"))
    with pytest.raises(bank_import_service.BankImportError):
        await _import(conn, changed)
    assert await _counts(conn) == (1, 1)


async def test_conflicts_fail_atomically_and_no_partial_row_can_fill_a_complete_period(scratch):
    conn, _ = scratch
    await _import(conn, _pdf())
    mismatch = _csv(C, A.replace("1,234.56", "1,234.55"))
    with pytest.raises(bank_import_service.BankImportError):
        await bank_import_service.preview_history(conn, mismatch)
    with pytest.raises(bank_import_service.BankImportError):
        await _import(conn, mismatch)
    inside = _csv(B, B.replace("08.00.00", "09.00.00"), A)
    for call in (bank_import_service.preview_history, _import):
        with pytest.raises(bank_import_service.BankImportError, match="1 new row"):
            await call(conn, inside)
    assert (await bank_import_service.preview_history(conn, _csv(B)))["stored"]["rows"] == 1
    assert await _counts(conn) == (1, 2)


async def test_saved_csv_is_still_partial_after_a_full_pdf_checks_its_balances(scratch):
    conn, _ = scratch
    await _import(conn, _csv(A, B))
    await _import(conn, _pdf(), "full.pdf")
    # A filtered list may omit the fee, or the later receipt. It may not fill the full period.
    for row in (A, B):
        preview = await bank_import_service.preview_history(conn, _csv(row))
        assert preview["stored"]["rows"] == 1
        assert (await _import(conn, _csv(row))).nothing_new
    new = _csv(B.replace("08.00.00", "10.00.00"))
    for call in (bank_import_service.preview_history, _import):
        with pytest.raises(bank_import_service.BankImportError, match="1 new row"):
            await call(conn, new)
    assert await _counts(conn) == (2, 2)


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


def _full_pdf(*entries, next_second=False):
    """Print a valid bank balance chain in the last second, including reversals."""
    rows = []
    balance = 1000
    for i, (journal, change) in enumerate(entries):
        balance += change
        stamp = "14.23.20" if next_second and i == len(entries) - 1 else "14.23.19"
        rows.append(
            (
                "03/02/2026",
                stamp,
                journal,
                "Example",
                f"{abs(change):.2f}",
                "C" if change > 0 else "D",
                f"{balance:.2f}",
            )
        )
    page = bni_page(
        rows,
        account=ACCOUNT,
        beginning="1000.00",
        total_debit=f"{sum(-d for _, d in entries if d < 0):.2f}",
        total_credit=f"{sum(d for _, d in entries if d > 0):.2f}",
    )
    return parse_and_preview_statement(words_to_pdf([page]))[0]


@pytest.mark.parametrize("preview", [True, False])
@pytest.mark.parametrize(
    "earlier, later",
    [
        # Same final second, different order. Counting both files would double the money.
        ([("101", 10), ("102", 20)], [("102", 20), ("101", 10), ("103", 5)]),
        # Losing a journal on one PDF must not make reordered amounts look new.
        ([("101", 10), ("102", 20)], [("", 20), ("", 10)]),
        ([("", 20), ("", 10)], [("101", 10), ("102", 20)]),
        # Two PDFs split a debit, reversal and second debit. First and last share a balance.
        ([("101", -10), ("102", 10)], [("103", -10)]),
        ([("103", -10)], [("101", -10), ("102", 10)]),
        # The amount and balance match but the bank printed a different journal.
        ([("101", 10)], [("102", 10)]),
        ([("101", 10)], [("", 10)]),
        # A matching journal cannot legitimize a changed amount or an extra late fee.
        ([("101", 10)], [("000101", 20)]),
        ([("101", 10)], [("101", 10), ("101", -2)]),
    ],
)
async def test_pdf_conflicts_leave_history_untouched(scratch, earlier, later, preview):
    conn, _ = scratch
    await _import(conn, _full_pdf(*earlier), "first.pdf")
    await conn.execute("UPDATE bank_transactions SET reconciled_status = 'ignored'")
    query = "SELECT * FROM bank_transactions ORDER BY id"
    before = await conn.fetch(query)
    other = _full_pdf(*later)
    with pytest.raises(bank_import_service.BankImportError, match="ambiguous journal"):
        if preview:
            await bank_import_service.preview_history(conn, other)
        else:
            await _import(conn, other, "second.pdf")
    assert await conn.fetch(query) == before
    assert await _counts(conn) == (1, len(earlier))


async def test_full_pdf_padding_across_three_tied_statements(scratch):
    conn, _ = scratch
    await _import(conn, _full_pdf(("101", 10)), "one.pdf")
    extended = _full_pdf(("101", 10), ("102", 20))
    assert (await _import(conn, extended, "two.pdf")).rows_inserted == 1
    query = "SELECT * FROM bank_transactions ORDER BY id"
    before = await conn.fetch(query)
    reordered = _full_pdf(("0000102", 20), ("00000101", 10))
    for call in (bank_import_service.preview_history, _import):
        with pytest.raises(bank_import_service.BankImportError, match="ambiguous journal"):
            await call(conn, reordered)
    replay = _full_pdf(("00000101", 10), ("0000102", 20))
    assert (await bank_import_service.preview_history(conn, replay))["stored"]["rows"] == 2
    assert (await _import(conn, replay, "three.pdf")).nothing_new
    assert await conn.fetch(query) == before
    assert await _counts(conn) == (2, 2)


async def test_full_pdf_replay_and_clean_extension(scratch):
    conn, _ = scratch
    original = [("101", -10), ("102", 10), ("103", -10)]
    await _import(conn, _full_pdf(*original), "one.pdf")
    again = _full_pdf(("000101", -10), *original[1:])
    assert (await bank_import_service.preview_history(conn, again))["stored"]["rows"] == 3
    assert (await _import(conn, again, "again.pdf")).nothing_new
    # Another equal debit with its own journal, then reuse of a journal one second later.
    for journal, amount, later in [("104", -10, False), ("101", 5, True)]:
        original.append((journal, amount))
        extended = _full_pdf(*original, next_second=later)
        preview = await bank_import_service.preview_history(conn, extended)
        assert preview["stored"]["rows"] == len(original) - 1
        assert (await _import(conn, extended, "more.pdf")).rows_inserted == 1
        assert (await _import(conn, extended, "repeat.pdf")).nothing_new
    assert await _counts(conn) == (3, 5)


@pytest.mark.parametrize("journal", ["101", ""])
async def test_full_pdf_exact_replay_with_shared_or_absent_journals(scratch, journal):
    conn, _ = scratch
    pdf = _full_pdf((journal, 100), (journal, -2))
    await _import(conn, pdf, "one.pdf")
    assert (await bank_import_service.preview_history(conn, pdf))["stored"]["rows"] == 2
    assert (await _import(conn, pdf, "again.pdf")).nothing_new
    assert await _counts(conn) == (1, 2)


async def test_full_pdf_conflict_is_rechecked_after_two_clean_previews(scratch):
    conn, name = scratch
    a = _full_pdf(("101", -10), ("102", 10))
    b = _full_pdf(("103", -10))
    for pdf in (a, b):
        assert (await bank_import_service.preview_history(conn, pdf))["stored"]["rows"] == 0
    other = await asyncpg.connect(_dsn(), database=name)
    try:
        results = await asyncio.gather(
            _import(conn, a, "a.pdf"), _import(other, b, "b.pdf"), return_exceptions=True
        )
    finally:
        await other.close()
    assert sum(isinstance(r, bank_import_service.BankImportError) for r in results) == 1
    saved = next(r for r in results if isinstance(r, bank_import_service.ImportResult))
    assert saved.rows_inserted in (1, 2) and saved.rows_duplicate == 0
    assert await _counts(conn) == (1, saved.rows_inserted)


async def test_two_simultaneous_imports_share_the_account_lock(scratch):
    conn, name = scratch
    other = await asyncpg.connect(_dsn(), database=name)
    try:
        results = await asyncio.gather(_import(conn, _csv(A, B)), _import(other, _csv(A, B)))
        assert sorted(r.rows_inserted for r in results) == [0, 2]
        assert await _counts(conn) == (1, 2)
    finally:
        await other.close()
