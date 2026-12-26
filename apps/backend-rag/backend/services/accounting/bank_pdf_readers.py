"""Readers for bank statements supported by the Accounting page.

One upload accepts several formats, detected from the file content:

  * CIMB Niaga OCTO Biz "Account Statement Summary" CSV   (bank_parser.py)
  * BNIdirect Transaction Inquiry PDF and partial CSV
  * Bank Mandiri Kopra CSV and "Account Statement" PDF (JasperReports)
  * Bank Permata "Transaction Inquiry" PDF (JasperReports) and eBusiness "Transaction History" PDF

The inquiry CSV has no account or balance. Its proposed destination needs confirmation.
Every reader returns a `ParsedStatement` with exact Decimal amounts, so the preview report and
`import_statement` are shared. The readers are pure functions over extracted words (`Word`),
so they are tested without a PDF; `extract_pdf_pages` is the only function that opens one.

Only IDR statements are read. A file that does not add up (its own opening + credits - debits
against its own closing, its printed totals, the running balance) is refused. As everywhere in
the accounting code, no message carries content read from the file (spec I9).
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

import pdfplumber

from backend.services.accounting.bank_parser import (
    _MAX_STATEMENT_LINES,
    BankParseError,
    ParsedStatement,
    ParsedTxn,
    _orient_oldest_first,
    _parse_decimal,
    _round_int,
    _total,
    _trim,
    build_preview_report,
    parse_cimb_statement,
)

_MAX_PDF_PAGES = 60
_MONTHS = {
    m: i
    for i, m in enumerate(
        ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1
    )
}
_AMOUNT_RE = re.compile(r"-?(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2}")
_NOT_IDR = "only IDR statements are read: this statement is in another currency"
_NO_ROWS = "statement has no transactions"


@dataclass(frozen=True)
class Word:
    """One extracted word: its text, horizontal extent and top edge (points, page origin top-left)."""

    text: str
    x0: float
    x1: float
    top: float


def extract_pdf_pages(data: bytes) -> list[list[Word]]:
    """The words of every page. JasperReports draws some columns twice on the same spot, so
    duplicated characters are removed first. Any failure is a fixed-text refusal."""
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            if len(pdf.pages) > _MAX_PDF_PAGES:
                raise BankParseError("statement has too many pages")
            pages = [
                [
                    Word(w["text"], float(w["x0"]), float(w["x1"]), float(w["top"]))
                    for w in page.dedupe_chars().extract_words()
                ]
                for page in pdf.pages
            ]
    except BankParseError:
        raise
    except Exception:  # pdfplumber/pdfminer raise many types; their text can quote the file
        raise BankParseError("file is not a readable PDF") from None
    if not any(pages):
        raise BankParseError("file is not a readable PDF")
    return pages


# ── shared helpers ──────────────────────────────────────────────────────────


def _lines(words: list[Word], tol: float = 3.0) -> list[list[Word]]:
    """Words grouped into visual lines (top within `tol` of the line's first word), left to right."""
    out: list[list[Word]] = []
    start = 0.0
    for w in sorted(words, key=lambda w: (w.top, w.x0)):
        if out and w.top - start <= tol:
            out[-1].append(w)
        else:
            out.append([w])
            start = w.top
    return [sorted(line, key=lambda w: w.x0) for line in out]


def _text(words: list[Word]) -> str:
    return " ".join(w.text for w in sorted(words, key=lambda w: (round(w.top / 3), w.x0)))


# A statement file holds one account. An ACCOUNT LINE is recognised as an entity, not by one
# print's spelling: a label from this list in any letter case, then a number of 6+ digits once
# spaces, dots and dashes are removed, on a line that starts left of the reader's description
# column (so a description that mentions an account is never one).
_ACCOUNT_LINE_RE = re.compile(
    r"(?:a/c|acc(?:oun)?t|acc|no\.?\s*rek(?:ening)?|nomor\s+rekening|rekening)(?![a-z])\.?"
    r"(?:\s*(?:no|number|nomor)(?![a-z])\.?)?"
    r"[\s:.]*(\d[\d .\-]*\d)",
    re.IGNORECASE,
)
# a currency is a parenthesised 3-letter code or a blank "( )"; the bank prints it last on the
# line, so an account name with its own parentheses never supplies it
_ACCOUNT_CURRENCY_RE = re.compile(r"\(\s*([A-Za-z]{3}|)\s*\)")
_MORE_THAN_ONE_ACCOUNT = "file holds more than one account: upload one statement per file"


def _currency(printed: str) -> str:
    """A printed currency code; a blank one reads as IDR, as the readers already accept it."""
    return printed.strip().upper() or "IDR"


def _account_lines(words: list[Word], left_limit: float) -> list[tuple[str, str | None, str]]:
    """(digits, printed currency or None, line text) of every account line of a page."""
    found: list[tuple[str, str | None, str]] = []
    for line in _lines(words):
        if line[0].x0 >= left_limit:
            continue
        text = " ".join(w.text for w in line)
        m = _ACCOUNT_LINE_RE.match(text)
        if m is None:
            continue
        digits = re.sub(r"\D", "", m.group(1))
        if len(digits) < 6:
            continue
        codes = _ACCOUNT_CURRENCY_RE.findall(text, m.end())
        found.append((digits, _currency(codes[-1]) if codes else None, text))
    return found


def _amount(raw: str) -> Decimal:
    return Decimal(raw.replace(",", ""))


def _month_date(day: str, mon: str, year: str) -> date:
    try:
        return date(int(year), _MONTHS[mon.lower()], int(day))
    except (KeyError, ValueError):
        raise BankParseError("a date in the statement is not a real date") from None


# A fee or interest line says so at the START of its remark: "Biaya Adm ...", "Adm. bulanan",
# "BIAYA ADM. TRF ..."; "Bunga 12345", "PENDAPATAN BUNGA". A payee that merely contains the word
# ("PT ADMINISTRASI ...", "CV BUNGA RAYA"), or whose name opens with it ("BUNGA MAS ..."), is a
# transfer: "bunga" alone counts only when no other word follows, save the account words below.
_FEE_REMARK = re.compile(r"\s*(?:biaya\s+adm|adm\.)")
_INTEREST_REMARK = re.compile(
    r"\s*(?:pendapatan\s+bunga\b|bunga\s+(?:tabungan|giro|deposito|rekening)\b"
    r"|bunga\b(?!\s+[a-z])|interest\b|jasa\s+giro\s*/\s*bunga\s*\Z)"
)


def _kind(description: str, direction: str) -> str:
    """Row kind from the start of the remark; the PDFs carry no bank payment type.

    A remark that does not open with the fee or interest wording is 'other': it stays listed
    with its full text, which is the safe direction.
    """
    d = description.lower()
    if direction == "debit" and _FEE_REMARK.match(d):
        return "bank_fee"
    if direction == "credit" and _INTEREST_REMARK.match(d):
        return "interest"
    return "other"


def _txn(
    posted_at: datetime,
    description: str,
    debit: Decimal,
    credit: Decimal,
    balance: Decimal | None,
    raw_row: dict[str, str],
) -> ParsedTxn:
    direction = "credit" if credit > 0 else "debit"
    return ParsedTxn(
        txn_date=posted_at.date(),
        description=description,
        amount_idr=_round_int(credit if credit > 0 else debit),
        direction=direction,
        running_balance_idr=_round_int(balance) if balance is not None else None,
        raw_row=raw_row,
        posted_at=posted_at,
        debit=debit,
        credit=credit,
        balance=balance,
        kind=_kind(description, direction) if debit > 0 or credit > 0 else "other",
    )


def detect_pdf_format(pages: list[list[Word]]) -> str | None:
    """Recognize a supported bank layout from the labels on its first page."""
    text = " ".join(w.text for w in pages[0]) if pages else ""
    if "Account Statement Summary" in text and "Posting Date" in text:
        return "mandiri"
    if all(
        label in text
        for label in (
            "TRANSACTION HISTORY",
            "Opening Balance",
            "Total Debit",
            "Total Credit",
            "Closing Balance",
        )
    ):
        return "permata_history"
    if "Transaction Inquiry" in text and "Ledger Balance" in text:
        return "permata"
    if "Account Information" in text and (
        "TRANSACTION INQUIRY" in text or "ACCOUNT STATEMENT" in text
    ):
        return "bni"
    return None


# ── Bank Mandiri (Kopra) ────────────────────────────────────────────────────

_MANDIRI_KEPT = ("Reference No.",)
_REMARK_X, _REF_X, _AMOUNT_X = 100.0, 235.0, 300.0
_DEBIT_CREDIT_SPLIT, _CREDIT_BALANCE_SPLIT = 437.0, 527.0  # right edges of the three columns
_TIME_RE = re.compile(r"\d{2}:\d{2}:\d{2}")


@dataclass
class _MandiriHeader:
    account: str
    name: str
    currency: str
    opening: Decimal
    closing: Decimal
    total_debit: Decimal
    total_credit: Decimal


@dataclass
class _MandiriRow:
    top: float
    posted_at: datetime
    debit: Decimal
    credit: Decimal
    balance: Decimal
    reference: str
    remark: list[str]  # its lines as printed, joined by _mandiri_remark once the row is whole


def _value_line(lines: list[list[Word]], first: str, second: str | None = None) -> list[Word]:
    for i, line in enumerate(lines[:-1]):
        head = line[0]
        if (
            head.text == first
            and head.x0 < 100
            and (second is None or (len(line) > 1 and line[1].text == second))
        ):
            return lines[i + 1]
    raise BankParseError("statement header is incomplete")


def _column(line: list[Word], lo: float, hi: float) -> list[Word]:
    return [w for w in line if lo <= w.x0 < hi]


def _mandiri_header(words: list[Word]) -> _MandiriHeader:
    lines = _lines(words)
    acct = _value_line(lines, "Account", "No.")
    period = _value_line(lines, "Period")
    opening = _value_line(lines, "Opening", "Balance")
    closing = _value_line(lines, "Closing", "Balance")
    try:
        number = "".join(w.text for w in _column(acct, 0, 205))
        if not number.isdigit():
            raise BankParseError("statement header has no account number")
        o, c = _column(opening, 0, 205), _column(closing, 0, 205)
        td, tc = _column(opening, 390, 9999), _column(closing, 390, 9999)
        if not (len(o) == len(c) == len(td) == len(tc) == 1):
            raise BankParseError("statement header is incomplete")
        values = [x[0].text for x in (o, c, td, tc)]
        if not all(_AMOUNT_RE.fullmatch(v) for v in values):
            raise BankParseError("statement header amounts are not plain amounts")
        return _MandiriHeader(
            account=number,
            name=_text(_column(acct, 205, 390)),
            currency=_text(_column(period, 205, 390)),
            opening=_amount(values[0]),
            closing=_amount(values[1]),
            total_debit=_amount(values[2]),
            total_credit=_amount(values[3]),
        )
    except IndexError:
        raise BankParseError("statement header is incomplete") from None


def _mandiri_left_tokens(
    words: list[Word],
) -> tuple[list[tuple[float, date]], list[tuple[float, str]]]:
    """Posting-date column: the 'DD Mon YYYY,' triples and the 'HH:MM:SS' times, with their tops."""
    left = sorted((w for w in words if w.x0 < _REMARK_X), key=lambda w: (w.top, w.x0))
    dates: list[tuple[float, date]] = []
    times: list[tuple[float, str]] = []
    i = 0
    while i < len(left):
        w = left[i]
        if _TIME_RE.fullmatch(w.text):
            times.append((w.top, w.text))
        elif (
            i + 2 < len(left)
            and re.fullmatch(r"\d{2}", w.text)
            and re.fullmatch(r"[A-Z][a-z]{2}", left[i + 1].text)
            and re.fullmatch(r"\d{4},?", left[i + 2].text)
        ):
            dates.append(
                (w.top, _month_date(w.text, left[i + 1].text, left[i + 2].text.rstrip(",")))
            )
            i += 2
        i += 1
    return dates, times


# Kopra leaves clear space between two rows: measured on real statements the lines of one row
# sit at most ~10 pt apart and the next row starts 30 pt or more below the last line of the
# previous one. A new block therefore starts at a vertical gap over _BLOCK_GAP.
_BLOCK_GAP = 20.0


def _mandiri_blocks(body: list[Word]) -> list[list[Word]]:
    """The body words grouped into row blocks by vertical gaps (never by proximity to an anchor)."""
    blocks: list[list[Word]] = []
    last_top = None
    for line in _lines(body, tol=2.0):
        if last_top is None or line[0].top - last_top > _BLOCK_GAP:
            blocks.append([])
        blocks[-1].extend(line)
        last_top = max(w.top for w in line)
    return blocks


# Kopra wraps the remark inside a narrow column, and the page keeps no trace of where a space
# stood. Two line ends carry none. A run of characters too long for one line is cut where the
# line ends, so its first part stands alone on a full line: 20 characters or more on real
# statements, where a line holding one run and ending at a space was never longer than 19. And a
# run may be cut after its hyphen. Every other line end was a space. Measured against the bank's
# own CSV of the same statement, which prints each remark on one line.
_MANDIRI_FULL_RUN = 20


def _mandiri_remark_lines(words: list[Word]) -> list[str]:
    return [" ".join(w.text for w in line) for line in _lines(words, tol=2.0)]


def _mandiri_remark(lines: list[str]) -> str:
    out = ""
    for text in lines:
        last = text.rsplit(" ", 1)[-1]
        cut = (" " not in text and len(text) >= _MANDIRI_FULL_RUN) or (
            len(last) > 1 and last.endswith("-")
        )
        out += text if cut else text + " "
    return out.strip()


def _mandiri_rows(body: list[Word]) -> list[_MandiriRow]:
    rows: list[_MandiriRow] = []
    for block in _mandiri_blocks(body):
        amount_lines = [
            line
            for line in _lines([w for w in block if w.x0 >= _AMOUNT_X], tol=2.0)
            if any(_AMOUNT_RE.fullmatch(w.text) for w in line)
        ]
        stray = [w for w in block if w.x0 >= _AMOUNT_X and not _AMOUNT_RE.fullmatch(w.text)]
        if len(amount_lines) != 1 or stray:
            raise BankParseError("a statement row block does not have exactly one amount line")
        line = amount_lines[0]
        cols = (
            [w for w in line if w.x1 < _DEBIT_CREDIT_SPLIT],
            [w for w in line if _DEBIT_CREDIT_SPLIT <= w.x1 < _CREDIT_BALANCE_SPLIT],
            [w for w in line if w.x1 >= _CREDIT_BALANCE_SPLIT],
        )
        if any(len(c) != 1 for c in cols):
            raise BankParseError(
                "a statement row does not have one debit, credit and balance amount"
            )
        debit, credit, balance = (_amount(c[0].text) for c in cols)
        dates, times = _mandiri_left_tokens(block)
        left = [w for w in block if w.x0 < _REMARK_X]
        if len(dates) != 1 or len(times) != 1 or len(left) != 4:
            raise BankParseError(
                "a statement row block does not have exactly one posting date and time"
            )
        if debit > 0 and credit > 0:
            raise BankParseError("row has both a debit and a credit amount")
        h, m, s = (int(x) for x in times[0][1].split(":"))
        day = dates[0][1]
        try:
            posted = datetime(day.year, day.month, day.day, h, m, s)
        except ValueError:
            raise BankParseError("a posting time in the statement is not a real time") from None
        remark = [w for w in block if _REMARK_X <= w.x0 < _REF_X]
        ref = [w for w in block if _REF_X <= w.x0 < _AMOUNT_X]
        rows.append(
            _MandiriRow(
                line[0].top,
                posted,
                debit,
                credit,
                balance,
                _text(ref),
                _mandiri_remark_lines(remark),
            )
        )
    return rows


def _orient(rows: list, opening: Decimal, closing: Decimal) -> list:
    """File order, or its reverse when only the reverse chains from the printed opening."""

    def breaks(seq: list) -> int:
        n = 0
        prev = opening
        for r in seq:
            if prev + r.credit - r.debit != r.balance:
                n += 1
            prev = r.balance
        return n + (0 if prev == closing else 1)

    return rows if breaks(rows) <= breaks(rows[::-1]) else rows[::-1]


def _mandiri_carried(above: list[Word]) -> list[Word] | None:
    """What a later page prints above its table when it has no summary block of its own.

    Kopra prints the summary on the first page only. A later page starts with the page title and
    the 'Created' line; when the page break cut a row, the rest of that row's remark and
    reference follows, in their own columns, before the table. Those words are returned. None
    when anything else stands there: it is read as a summary block and must be a whole one."""
    carried: list[Word] = []
    for line in _lines(above):
        head = line[0]
        if head.x0 < _REMARK_X:
            title = [w.text for w in line] == ["Account", "Statement"]
            if not (title or head.text == "Created"):
                return None
        elif all(w.x0 < _AMOUNT_X for w in line):
            carried += line
        else:
            return None
    return carried


def parse_mandiri_pages(pages: list[list[Word]]) -> ParsedStatement:
    """Bank Mandiri Kopra 'Account Statement' pages -> ParsedStatement (oldest row first)."""
    header: _MandiriHeader | None = None
    rows: list[_MandiriRow] = []
    for words in pages:
        table = next((w.top for w in words if w.text == "Posting" and w.x0 < 60), None)
        if table is None:
            raise BankParseError("statement page has no transaction table")
        above = [w for w in words if w.top < table - 1]
        carried = None if header is None else _mandiri_carried(above)
        if carried is None:
            page_header = _mandiri_header(above)
            if header is None:
                header = page_header
            elif page_header != header:
                raise BankParseError(_MORE_THAN_ONE_ACCOUNT)
        elif carried:
            if not rows:
                # the end of a remark with no row before it: a block of text and no amounts
                raise BankParseError("a statement row block does not have exactly one amount line")
            cut = rows[-1]
            cut.remark += _mandiri_remark_lines([w for w in carried if w.x0 < _REF_X])
            cut.reference = " ".join(
                [cut.reference, _text([w for w in carried if w.x0 >= _REF_X])]
            ).strip()
        foot = min((w.top for w in words if "questions" in w.text), default=float("inf"))
        rows += _mandiri_rows([w for w in words if table + 6 < w.top < foot - 3])
    if header is None:
        raise BankParseError("statement has no header")
    if header.currency != "IDR":
        raise BankParseError(_NOT_IDR)
    if not rows:
        raise BankParseError(_NO_ROWS)

    rows = _orient(rows, header.opening, header.closing)
    if rows[0].balance - rows[0].credit + rows[0].debit != header.opening:
        raise BankParseError("statement does not start from its printed opening balance")
    if rows[-1].balance != header.closing:
        raise BankParseError("statement does not end at its printed closing balance")
    if (
        sum((r.debit for r in rows), Decimal(0)) != header.total_debit
        or sum((r.credit for r in rows), Decimal(0)) != header.total_credit
    ):
        raise BankParseError("statement rows do not add up to the totals printed in its header")
    txns = [
        _txn(
            r.posted_at,
            _mandiri_remark(r.remark),
            r.debit,
            r.credit,
            r.balance,
            {"Reference No.": r.reference},
        )
        for r in rows
    ]
    return ParsedStatement(
        account_number=header.account,
        account_name=header.name,
        metadata={"Account No.": header.account, "Account Name": header.name, "Currency": "IDR"},
        transactions=txns,
        order_decided_by="balance_chain",
        bank_code="bank_mandiri",
        source_format="pdf",
        kept_columns=_MANDIRI_KEPT,
    )


# ── Bank Permata (Transaction Inquiry) ──────────────────────────────────────

_PERMATA_KEPT = ("Eff Date", "Transaction Code", "Cheque Number", "Ref No", "Customer Ref No")
_PERMATA_DATE = r"\d{2}-[A-Za-z]{3}-\d{4}"
_PERMATA_ROW_RE = re.compile(rf"(\d+?)({_PERMATA_DATE})")
_PERMATA_DEBIT_CREDIT_SPLIT = 775.0  # right edge: debit ends near 720, credit near 830


def _permata_date(raw: str) -> date:
    d, mon, y = raw.split("-")
    return _month_date(d, mon, y)


def _permata_zone_amounts(line: list[Word]) -> list[tuple[str, Decimal]]:
    """Amounts in the debit / credit columns of one line, as (column, value)."""
    return [
        ("credit" if w.x1 >= _PERMATA_DEBIT_CREDIT_SPLIT else "debit", _amount(w.text))
        for w in line
        if w.x1 >= 700 and w.x0 >= 600 and _AMOUNT_RE.fullmatch(w.text)
    ]


@dataclass
class _PermataRow:
    post: date
    eff: str
    code: str
    cheque: str
    ref: str
    customer_ref: str
    description: list[str]
    debit: Decimal | None = None
    credit: Decimal | None = None


def _permata_header(words: list[Word]) -> tuple[str, str, str, str]:
    """(account number, account name, currency, period text) from the page head."""
    for line in _lines(words):
        if line[0].text == "Account" and line[0].x0 < 100:
            after = " ".join(w.text for w in line[1:] if w.x0 > 290)
            m = re.fullmatch(r"(\d+)/(.*?)\s*\(\s*([A-Z]{3})\s*\)", after)
            if m:
                return m.group(1), m.group(2).strip(), m.group(3), ""
    raise BankParseError("statement header has no account")


def parse_permata_pages(pages: list[list[Word]]) -> ParsedStatement:
    """Bank Permata 'Transaction Inquiry' pages -> ParsedStatement (oldest row first).

    The report prints no balance per row, only the ledger balance at the start of each day with
    transactions, so each row's balance is that opening plus the day's rows up to it, and the
    next day's printed opening must equal it. A row has a posting DATE, not a time: it is
    stamped at midnight and told apart from identical rows by the import's ordinal."""
    identity: tuple[str, str, str, str] | None = None
    running: Decimal | None = None
    opening: Decimal | None = None
    closing: Decimal | None = None
    done: list[tuple[_PermataRow, Decimal]] = []
    day_debit = day_credit = Decimal(0)
    expect_totals = False
    row: _PermataRow | None = None

    def finish() -> None:
        nonlocal row, running, day_debit, day_credit
        if row is None:
            return
        if row.debit is None or row.credit is None:
            raise BankParseError("a statement row does not have a debit and a credit amount")
        if row.debit > 0 and row.credit > 0:
            raise BankParseError("row has both a debit and a credit amount")
        if running is None:
            raise BankParseError("statement has a row before its opening balance")
        running = running + row.credit - row.debit
        day_debit += row.debit
        day_credit += row.credit
        done.append((row, running))
        row = None

    for words in pages:
        ident = _permata_header([w for w in words if w.top < 300])
        if identity is None:
            identity = ident
        elif ident != identity:
            raise BankParseError(_MORE_THAN_ONE_ACCOUNT)
        # every account line of the page, not only its first, names the first page's account;
        # descriptions sit right of 500 pt, the account block and row numbers left of 100 pt
        for digits, cur, _ in _account_lines(words, 100):
            if digits != identity[0] or (cur is not None and cur != identity[2]):
                raise BankParseError(_MORE_THAN_ONE_ACCOUNT)
        code_top = next((w.top for w in words if w.text == "Code" and 200 < w.x0 < 270), None)
        if code_top is None:
            raise BankParseError("statement page has no transaction table")
        stop = False
        for line in _lines([w for w in words if w.top > code_top + 3]):
            first = line[0]
            names = [w.text for w in line]
            amounts_in_line = _permata_zone_amounts(line)
            if first.x0 < 60 and first.text in ("Opening", "Ledger") and "Ledger" in names:
                finish()
                value = [w for w in line if _AMOUNT_RE.fullmatch(w.text) and w.x0 > 600]
                when = [w for w in line if re.fullmatch(_PERMATA_DATE, w.text)]
                if len(value) != 1 or len(when) != 1:
                    raise BankParseError("an opening balance line in the statement is unreadable")
                balance = _amount(value[0].text)
                if running is None:
                    opening = running = balance
                elif running != balance:
                    raise BankParseError("a day's opening balance does not follow the previous day")
                day_debit = day_credit = Decimal(0)
                expect_totals = False
            elif first.x0 < 60 and first.text == "Total":
                finish()
                expect_totals = True
            elif first.x0 < 60 and first.text == "Closing" and "Ledger" in names:
                finish()
                value = [w for w in line if _AMOUNT_RE.fullmatch(w.text) and w.x0 > 600]
                if len(value) != 1:
                    raise BankParseError("the closing balance line in the statement is unreadable")
                closing = _amount(value[0].text)
                stop = True
            elif expect_totals and amounts_in_line:
                got = dict(amounts_in_line)
                if (
                    len(amounts_in_line) != 2
                    or got.get("debit") != day_debit
                    or got.get("credit") != day_credit
                ):
                    raise BankParseError(
                        "a day's rows do not add up to the total printed under them"
                    )
                expect_totals = False
            else:
                left = "".join(w.text for w in line if w.x0 < 110)
                m = _PERMATA_ROW_RE.fullmatch(left) if left else None
                if m:
                    finish()

                    def cell(lo: float, hi: float, line: list[Word] = line) -> str:
                        return " ".join(w.text for w in line if lo <= w.x0 < hi)

                    row = _PermataRow(
                        post=_permata_date(m.group(2)),
                        eff=cell(110, 200),
                        code=cell(200, 265),
                        cheque=cell(265, 345),
                        ref=cell(345, 445),
                        customer_ref=cell(445, 500),
                        description=[],
                    )
                if row is not None:
                    cells = [w.text for w in line if w.x0 >= 500 and w.x1 < 650]
                    if cells:
                        row.description.append(" ".join(cells))
                    for column, value_ in amounts_in_line:
                        if column == "debit" and row.debit is None:
                            row.debit = value_
                        elif column == "credit" and row.credit is None:
                            row.credit = value_
            if stop:
                break
    if identity is None or closing is None or opening is None:
        raise BankParseError("statement is incomplete: no opening or closing balance line")
    finish()
    if identity[2] != "IDR":
        raise BankParseError(_NOT_IDR)
    if not done:
        raise BankParseError(_NO_ROWS)
    if running != closing:
        raise BankParseError("statement does not end at its printed closing balance")
    txns = [
        _txn(
            datetime(r.post.year, r.post.month, r.post.day),
            " ".join(r.description),
            r.debit or Decimal(0),
            r.credit or Decimal(0),
            balance,
            {
                "Eff Date": r.eff,
                "Transaction Code": r.code,
                "Cheque Number": r.cheque,
                "Ref No": r.ref,
                "Customer Ref No": r.customer_ref,
            },
        )
        for r, balance in done
    ]
    return ParsedStatement(
        account_number=identity[0],
        account_name=identity[1],
        metadata={"Account No.": identity[0], "Account Name": identity[1], "Currency": "IDR"},
        transactions=txns,
        order_decided_by="balance_chain",
        bank_code="bank_permata",
        source_format="pdf",
        balances_derived=True,
        kept_columns=_PERMATA_KEPT,
    )


# ── Bank Permata eBusiness (Transaction History) ───────────────────────────

_HISTORY_DATE = r"\d{1,2} [A-Za-z]{3} \d{4}"
_HISTORY_BAD = "Permata transaction history is incomplete or has an unexpected layout"
# Printed on a line of its own between the title and the export time since December 2026.
_HISTORY_SUBTITLE = "Financial"


def _history_date(text: str) -> date:
    if not re.fullmatch(_HISTORY_DATE, text):
        raise BankParseError(_HISTORY_BAD)
    day, month, year = text.split()
    return _month_date(day, month, year)


def _history_amount(words: list[Word]) -> Decimal:
    # A minus in the narrative or reference column is not an amount sign.
    value = "".join(w.text for w in words)
    if not _AMOUNT_RE.fullmatch(value):
        raise BankParseError(_HISTORY_BAD)
    return _amount(value)


def _history_header(lines: list[list[Word]]) -> tuple[str, str, date, date, list[Decimal]]:
    labels = (
        ("Account Name", "Opening Balance"),
        ("Account No.", "Total Debit"),
        ("Currency", "Total Credit"),
        ("Period", "Closing Balance"),
    )
    values, controls = [], []
    if len(lines) != len(labels):
        raise BankParseError(_HISTORY_BAD)
    for line, (label, control) in zip(lines, labels, strict=True):
        if (_text(_column(line, 0, 120)), _text(_column(line, 300, 480))) != (label, control):
            raise BankParseError(_HISTORY_BAD)
        values.append(_text(_column(line, 120, 300)))
        controls.append(_history_amount(_column(line, 480, float("inf"))))
    name, printed, currency, period = values
    number = re.sub(r"[ .-]", "", printed)
    if not name or not re.fullmatch(r"\d{6,}", number):
        raise BankParseError("statement header has no account")
    if currency != "IDR":
        raise BankParseError(_NOT_IDR)
    parts = period.split(" - ")
    if len(parts) != 2:
        raise BankParseError(_HISTORY_BAD)
    return number, name, _history_date(parts[0]), _history_date(parts[1]), controls


@dataclass
class _HistoryRow:
    post: date
    effective: str
    amount: Decimal
    description: list[str]
    references: list[str]


def _history_rows(lines: list[list[Word]]) -> list[_HistoryRow]:
    rows: list[_HistoryRow] = []
    for line in lines:
        posted = _text(_column(line, 0, 75))
        effective = _text(_column(line, 75, 130))
        amount = _column(line, 490, float("inf"))
        if posted or effective or amount:
            post = _history_date(posted)
            _history_date(effective)
            rows.append(_HistoryRow(post, effective, _history_amount(amount), [], []))
        if not rows:
            raise BankParseError(_HISTORY_BAD)
        reference = _text(_column(line, 130, 246))
        description = _text(_column(line, 246, 490))
        if posted or reference:
            rows[-1].references.append(reference)
        if description:
            rows[-1].description.append(description)
    if not rows:
        raise BankParseError(_NO_ROWS)
    return rows


def parse_permata_history_pages(pages: list[list[Word]]) -> ParsedStatement:
    """The first page prints the account and four controls; the table is newest first."""
    header = None
    first_chrome = None
    entries: list[_HistoryRow] = []
    for page_number, words in enumerate(pages, 1):
        lines = _lines(words)
        if len(lines) < 7 or _text(lines[0]) != "TRANSACTION HISTORY":
            raise BankParseError(_HISTORY_BAD)
        body = 3 if _text(lines[1]) == _HISTORY_SUBTITLE else 2  # first line after the export time
        chrome = [_text(line) for line in lines[1:body]]
        if not re.fullmatch(rf"{_HISTORY_DATE} \| \d{{2}}:\d{{2}}:\d{{2}}", chrome[-1]):
            raise BankParseError(_HISTORY_BAD)
        if (first_chrome is not None and chrome != first_chrome) or _text(
            lines[-1]
        ) != f"Page {page_number} of {len(pages)}":
            raise BankParseError(
                "Permata transaction history pages do not belong to one complete report"
            )
        first_chrome = chrome
        table = next(
            (
                i
                for i, line in enumerate(lines)
                if _text(_column(line, 246, 490)) == "Description"
                and _text(_column(line, 490, float("inf"))) == "Amount"
            ),
            None,
        )
        if table is None or table + 3 >= len(lines):
            raise BankParseError(_HISTORY_BAD)
        headings = (
            "Transaction Value Transaction Reference No./ Description Amount",
            "Date Date Customer Reference Detail/",
            "Cheque No.",
        )
        if tuple(_text(line) for line in lines[table : table + 3]) != headings:
            raise BankParseError(_HISTORY_BAD)
        if page_number == 1:
            header = _history_header(lines[body:table])
        elif table != body:
            raise BankParseError(
                "Permata transaction history has an unexpected second account header"
            )
        entries.extend(_history_rows(lines[table + 3 : -1]))

    if header is None or not entries:
        raise BankParseError(_NO_ROWS)
    number, name, start, end, controls = header
    opening, total_debit, total_credit, closing = controls
    balance = opening
    txns: list[ParsedTxn] = []
    for entry in reversed(entries):
        if not start <= entry.post <= end or (txns and entry.post < txns[-1].txn_date):
            raise BankParseError(
                "Permata transaction history dates do not match the printed period or order"
            )
        if not entry.description or len(entry.references) > 3:
            raise BankParseError(_HISTORY_BAD)
        refs = (entry.references + [""] * 3)[:3]
        debit, credit = max(-entry.amount, Decimal(0)), max(entry.amount, Decimal(0))
        balance += entry.amount
        txns.append(
            _txn(
                datetime.combine(entry.post, datetime.min.time()),
                " ".join(entry.description),
                debit,
                credit,
                balance,
                {
                    "Eff Date": entry.effective,
                    "Ref No": refs[0],
                    "Customer Ref No": refs[1],
                    "Cheque Number": refs[2],
                },
            )
        )
    if (sum(t.debit for t in txns), sum(t.credit for t in txns), balance) != (
        total_debit,
        total_credit,
        closing,
    ):
        raise BankParseError(
            "Permata transaction history does not agree with its printed totals or closing balance"
        )
    return ParsedStatement(
        account_number=number,
        account_name=name,
        metadata={"Account No.": number, "Account Name": name, "Currency": "IDR"},
        transactions=txns,
        order_decided_by="balance_chain",
        bank_code="bank_permata",
        source_format="pdf",
        balances_derived=True,
        kept_columns=_PERMATA_KEPT,
    )


# ── BNI (BNIdirect "Transaction Inquiry") ───────────────────────────────────

_BNI_DATE_RE = re.compile(r"\d{2}/\d{2}/\d{4}")
_BNI_TIME_RE = re.compile(r"\d{2}\.\d{2}\.\d{2}")
_BNI_ACCOUNT_RE = re.compile(r"(\d{6,})\s*/\s*(.*)\(\s*([A-Za-z]{3}|)\s*\)")
_BNI_AMT = r"(-?(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2})"
_BNI_CREDIT, _BNI_DEBIT = ("C", "K"), ("D",)
_BNI_STATEMENT_REFUSED = (
    "BNI Account Statement prints are not read: download the Transaction Inquiry from BNIdirect"
)


@dataclass
class _BniRow:
    top: float
    posted_at: datetime
    debit: Decimal
    credit: Decimal
    balance: Decimal | None
    journal: str
    description: str


def _bni_find(text: str, pattern: str) -> re.Match[str] | None:
    return re.search(pattern, text)


_BNI_HEADER_WORDS = frozenset(
    ("Post", "Posting", "Date", "Effective", "Branch", "Journal", "No.", "Transaction",
     "Description", "Amount", "Db/Cr", "DB/C", "DB/CR", "R", "Balance")
)  # fmt: skip
_BNI_CHROME_WORDS = frozenset(
    ("Account", "Period", "Beginning", "Total", "Information", "TRANSACTION", "INQUIRY",
     "ACCOUNT", "STATEMENT", "Page", "Ending", "Type")
)  # fmt: skip


def _bni_cells(
    words: list[Word],
    flags: list[Word],
    cols: tuple[Word, Word, Word | None],
    no_h: Word | None,
    top0: float,
) -> tuple[list[list[Word]], list[list[Word]], list[list[Word]], list[list[Word]]]:
    """Dates, times, description words and journal words of each row (by flag), every word placed
    by the layout and none by proximity: the Transaction Inquiry numbers its rows, a row is the
    span from its number to the next, and each span must hold exactly one flag, date and time.
    Text above the first number of a page (a description carried over a page break), a date that
    falls outside its span, or any other count refuses the file."""
    _, amt_h, desc_h = cols
    header_tops = [w.top for w in words if w.text.lower() in ("db/cr", "db/c")]
    # page chrome: the title, address and account lines (and the footer) repeat, anywhere on a page
    tops = sorted(w.top for w in words if w.text in _BNI_CHROME_WORDS and w.x0 < 330)
    bands: list[tuple[float, float]] = []
    for t in tops:
        if bands and t - bands[-1][1] <= 30:
            bands[-1] = (bands[-1][0], t)
        else:
            bands.append((t, t))
    bands = [(lo - 6, hi + 12) for lo, hi in bands]
    body = [
        w
        for w in words
        if w.top > top0
        and not any(lo <= w.top <= hi for lo, hi in bands)
        and not (w.text in _BNI_HEADER_WORDS and any(-10 <= w.top - t <= 14 for t in header_tops))
    ]
    n = len(flags)
    dates: list[list[Word]] = [[] for _ in flags]
    times: list[list[Word]] = [[] for _ in flags]
    desc: list[list[Word]] = [[] for _ in flags]
    journal: list[list[Word]] = [[] for _ in flags]

    def in_desc(w: Word) -> bool:
        return desc_h.x1 - 1 <= w.x0 < amt_h.x0 - 2 and not _AMOUNT_RE.fullmatch(w.text)

    def place(k: int, w: Word) -> None:
        if _BNI_DATE_RE.fullmatch(w.text):
            dates[k].append(w)
        elif _BNI_TIME_RE.fullmatch(w.text):
            times[k].append(w)
        elif in_desc(w):
            desc[k].append(w)
        elif _bni_in_journal_column(cols, w) and w.text.isdigit():
            journal[k].append(w)

    unplaced = "a statement row block cannot be told apart: text does not fit one row"
    if no_h is None:
        raise BankParseError(unplaced)
    marks = sorted(
        w.top
        for w in body
        if w.text.isdigit() and no_h.x0 - 8 <= w.x0 <= no_h.x0 + 12 and w.x1 < desc_h.x0 - 40
    )
    if len(marks) != n:
        raise BankParseError(unplaced)
    edges = [m - 3 for m in marks] + [float("inf")]
    for k, f in enumerate(flags):
        if not edges[k] <= f.top < edges[k + 1]:
            raise BankParseError(unplaced)
    for w in body:
        if w.top < edges[0]:
            # text above the page's first row number: a description carried over a page break
            if _BNI_DATE_RE.fullmatch(w.text) or _BNI_TIME_RE.fullmatch(w.text) or in_desc(w):
                raise BankParseError(unplaced)
            continue
        place(max(j for j in range(n) if edges[j] <= w.top), w)
    for k in range(n):
        if len(dates[k]) != 1 or len(times[k]) != 1:
            raise BankParseError(unplaced)
    return dates, times, desc, journal


def parse_bni_pages(pages: list[list[Word]]) -> ParsedStatement:
    """BNI 'Transaction Inquiry' pages -> ParsedStatement (file order).

    The page scale differs between files, so the columns are read from the header row. A row is
    anchored on its Db/Cr flag (C or K credit, D debit); its amount is the amount left of the
    flag, its balance the amount right of it. The header prints the beginning balance and both
    totals. The 'Account Statement' print is not read: its descriptions can run over a page
    break and cannot be placed on a row without guessing."""
    first_page = " ".join(w.text for w in pages[0])
    if "ACCOUNT STATEMENT" in first_page and "TRANSACTION INQUIRY" not in first_page:
        raise BankParseError(_BNI_STATEMENT_REFUSED)
    cols: tuple[Word, Word, Word | None] | None = None  # flag header, amount header, journal header
    account: tuple[str, str, str] | None = None
    text_all = " ".join(" ".join(w.text for w in _lines_flat(p)) for p in pages)
    begin_m = _bni_find(text_all, rf"Beginning Balance\s*:\s*{_BNI_AMT}")
    tdeb_m = _bni_find(text_all, rf"Total Debit\s*:\s*{_BNI_AMT}")
    tcred_m = _bni_find(text_all, rf"Total Credit\s*:\s*{_BNI_AMT}")
    rows: list[_BniRow] = []
    no_h: Word | None = None  # the row-number header: only some prints have one
    for page_no, words in enumerate(pages):
        flag_h = next((w for w in words if w.text.lower() in ("db/cr", "db/c")), None)
        if flag_h is not None:
            amt_h = next(
                (w for w in words if w.text == "Amount" and abs(w.top - flag_h.top) < 12), None
            )
            jr_h = next(
                (w for w in words if w.text == "Journal" and abs(w.top - flag_h.top) < 12), None
            )
            if amt_h is None or jr_h is None:
                raise BankParseError("statement table header is incomplete")
            nxt = next(
                (
                    w
                    for w in words
                    if w.text == "No." and 0 <= w.x0 - jr_h.x1 < 6 and abs(w.top - jr_h.top) < 3
                ),
                None,
            )
            cols = (flag_h, amt_h, nxt or jr_h)
            no_h = next(
                (
                    w
                    for w in words
                    if w.text == "No." and w.x0 < 120 and abs(w.top - flag_h.top) < 12
                ),
                None,
            )
        if cols is None:
            if page_no == 0:
                raise BankParseError("statement page has no transaction table")
            continue
        flag_h, amt_h, _ = cols
        # the header row repeats anywhere on later pages: only page 1's marks where rows start
        top0 = flag_h.top + 2 if page_no == 0 else -1.0
        # every account line of every page names the first one's number and, where it prints
        # one, its currency; descriptions start right of the journal column
        for digits, cur, text in _account_lines(words, cols[2].x0):
            if account is None:
                m = _BNI_ACCOUNT_RE.search(text)
                if not m or m.group(1) != digits:
                    raise BankParseError("statement header has no account")
                account = (digits, m.group(2).strip(), m.group(3).upper())
            elif digits != account[0] or (cur is not None and cur != _currency(account[2])):
                raise BankParseError(_MORE_THAN_ONE_ACCOUNT)
        flags = sorted(
            (
                w
                for w in words
                if w.text in _BNI_CREDIT + _BNI_DEBIT
                and w.top > top0
                and flag_h.x0 - 6 <= w.x0 <= flag_h.x1 + 6
            ),
            key=lambda w: w.top,
        )
        amounts = [w for w in words if _AMOUNT_RE.fullmatch(w.text) and w.top > top0]
        if not flags:
            continue

        dates, times, desc, journal = _bni_cells(words, flags, cols, no_h, top0)
        for k, f in enumerate(flags):
            if not dates[k] or not times[k]:
                raise BankParseError("a statement row does not have a posting date and time")
            d = min(dates[k], key=lambda w: w.x0).text
            t = min(times[k], key=lambda w: w.x0).text
            try:
                posted = datetime(
                    int(d[6:]), int(d[3:5]), int(d[:2]), int(t[:2]), int(t[3:5]), int(t[6:])
                )
            except ValueError:
                raise BankParseError(
                    "a posting date or time in the statement is not real"
                ) from None
            near = [w for w in amounts if abs(w.top - f.top) <= 3]
            left = [w for w in near if w.x1 <= f.x0 + 1]
            right = [w for w in near if w.x0 >= f.x1 - 1]
            if len(left) != 1 or len(right) > 1:
                raise BankParseError("a statement row does not have one amount and one balance")
            value = _amount(left[0].text)
            if value < 0:
                raise BankParseError("a statement row has a negative amount")
            is_credit = f.text in _BNI_CREDIT
            rows.append(
                _BniRow(
                    f.top,
                    posted,
                    Decimal(0) if is_credit else value,
                    value if is_credit else Decimal(0),
                    _amount(right[0].text) if right else None,
                    " ".join(w.text for w in journal[k]),
                    " ".join(
                        w.text for w in sorted(desc[k], key=lambda w: (round(w.top / 3), w.x0))
                    ),
                )
            )
    if account is None or not rows:
        raise BankParseError(_NO_ROWS if account else "statement header has no account")
    if account[2] not in ("IDR", ""):
        raise BankParseError(_NOT_IDR)
    if begin_m is None or tdeb_m is None or tcred_m is None:
        raise BankParseError("statement has no beginning balance or printed totals")
    beginning = _amount(begin_m.group(1))
    total_debit, total_credit = _amount(tdeb_m.group(1)), _amount(tcred_m.group(1))
    wrong = [
        side
        for side, got, printed in (
            ("debit", sum((r.debit for r in rows), Decimal(0)), total_debit),
            ("credit", sum((r.credit for r in rows), Decimal(0)), total_credit),
        )
        if got != printed
    ]
    if wrong:
        raise BankParseError(
            f"statement rows do not add up to the printed total ({' and '.join(wrong)})"
        )
    closing = beginning + total_credit - total_debit
    if any(r.balance is None for r in rows):
        raise BankParseError("a statement row has no balance")
    rows = _orient(rows, beginning, closing)
    if rows[0].balance - rows[0].credit + rows[0].debit != beginning:  # type: ignore[operator]
        raise BankParseError("statement does not start from its beginning balance")
    if rows[-1].balance != closing:
        raise BankParseError(
            "statement does not end at beginning balance plus credits minus debits"
        )
    txns = [
        _txn(r.posted_at, r.description, r.debit, r.credit, r.balance, {"Journal No.": r.journal})  # type: ignore[arg-type]
        for r in rows
    ]
    return ParsedStatement(
        account_number=account[0],
        account_name=account[1],
        metadata={"Account No.": account[0], "Account Name": account[1], "Currency": "IDR"},
        transactions=txns,
        order_decided_by="balance_chain",
        bank_code="bni",
        source_format="pdf",
        kept_columns=("Journal No.",),
    )


def _lines_flat(words: list[Word]) -> list[Word]:
    return [w for line in _lines(words) for w in line]


def _bni_in_journal_column(cols: tuple[Word, Word, Word | None], w: Word) -> bool:
    """A word in the Journal No. column (between the branch text and the description)."""
    desc_h = cols[2]
    return desc_h is not None and desc_h.x0 - 40 <= w.x0 < desc_h.x1 + 1


# BNIdirect Transaction Inquiry (a possibly filtered list, with no account or balances).
_BNI_CSV_HEADER = (
    "Post Date",
    "Value Date",
    "Branch",
    "Journal No.",
    "Description",
    "Debit",
    "Credit",
)
_BNI_STAMP = re.compile(r"([0-9]{2})/([0-9]{2})/([0-9]{2}) ([0-9]{2})\.([0-9]{2})\.([0-9]{2})")
_BNI_MONEY = re.compile(r"(?:[0-9]{1,16}|[0-9]{1,3}(?:,[0-9]{3}){1,5})?\.[0-9]{2}")


def _bni_stamp(value: str) -> datetime:
    match = _BNI_STAMP.fullmatch(value)
    if not match:
        raise ValueError
    day, month, year, hour, minute, second = map(int, match.groups())
    return datetime(2000 + year, month, day, hour, minute, second)


def _bni_money(value: str) -> Decimal:
    if not _BNI_MONEY.fullmatch(value) or len(value.replace(",", "")) > 19:
        raise ValueError
    return Decimal(value.replace(",", ""))


def _bni_csv(text: str) -> ParsedStatement:
    from backend.services.invoicing import entities

    # Propose only a unique registered BNI destination. Import separately checks
    # the operator's explicit account confirmation against the current registry.
    choices = [e for e in entities.ENTITIES.values() if (e.bank_swift or "")[:8] == "BNINIDJA"]
    if len(choices) != 1 or not choices[0].bank_account_number:
        raise BankParseError("no unique BNI statement account is available")
    account = re.sub(r"[^0-9]", "", choices[0].bank_account_number)
    if (
        not account
        or "\x00" in text
        or "\r" in text.replace("\r\n", "")
        or text.count("\n") + int(not text.endswith("\n")) > _MAX_STATEMENT_LINES
    ):
        raise BankParseError("invalid BNI statement file or too many lines")
    txns: list[ParsedTxn] = []
    seen: set[tuple[datetime, str]] = set()
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    try:
        header = next(reader)
        if tuple(header) not in (_BNI_CSV_HEADER, (*_BNI_CSV_HEADER, "")):
            raise BankParseError("invalid BNI statement header")
        for cells in reader:
            if not cells:
                continue
            if (
                len(cells) not in (7, 8)
                or any(cells[7:])
                or any("\n" in c or "\r" in c for c in cells)
            ):
                raise ValueError
            post, value, branch, journal, description, dr, cr = cells[:7]
            posted = _bni_stamp(post)
            _bni_stamp(value)
            if not re.fullmatch(r"[0-9]{4}", branch) or not re.fullmatch(r"[0-9]{6}", journal):
                raise ValueError
            debit, credit = _bni_money(dr), _bni_money(cr)
            if not description.strip() or (debit > 0) == (credit > 0):
                raise ValueError
            # A fee can reuse a transfer's journal on the same day.
            key = (posted, journal)
            if key in seen:
                raise BankParseError(
                    f"repeated BNI statement journal on file line {reader.line_num}"
                )
            seen.add(key)
            raw = {"Journal No.": journal, "Branch": branch, "Value Date": value}
            txns.append(_txn(posted, description, debit, credit, None, raw))
    except (ValueError, csv.Error):
        raise BankParseError(f"invalid BNI statement row on file line {reader.line_num}") from None
    if not txns:
        raise BankParseError(_NO_ROWS)
    return ParsedStatement(
        account_number=account,
        account_name=choices[0].bank_account_name or "",
        metadata={},
        transactions=txns,
        order_decided_by="file",
        bank_code="bni",
        source_format="csv",
        kept_columns=("Journal No.", "Branch", "Value Date"),
    )


# ── Bank Mandiri CSV export ─────────────────────────────────────────────────

_MANDIRI_CSV_HEADER = (
    "AccountNo", "Ccy", "PostDate", "Remarks", "AdditionalDesc",
    "Credit Amount", "Debit Amount", "Close Balance",
)  # fmt: skip
_MANDIRI_CSV_MONTHS = {
    **{m: i for i, m in enumerate(
        ("january", "february", "march", "april", "may", "june", "july", "august",
         "september", "october", "november", "december"), 1)},
    **{m: i for i, m in enumerate(
        ("januari", "februari", "maret", "april", "mei", "juni", "juli", "agustus",
         "september", "oktober", "november", "desember"), 1)},
}  # fmt: skip
_MANDIRI_CSV_STAMP = re.compile(
    r"([0-9]{1,2}) ([A-Za-z]+) ([0-9]{4}) ([0-9]{2}):([0-9]{2}):([0-9]{2})"
)


def is_mandiri_csv(text: str) -> bool:
    """True when the first non-blank line of the text is the Bank Mandiri CSV header."""
    for line in text.removeprefix("\ufeff").split("\n"):
        if line.strip(" \t\r"):
            return tuple(_trim(c) for c in line.rstrip("\r").split(";")) == _MANDIRI_CSV_HEADER
    return False


def _mandiri_csv_stamp(raw: str, line: int) -> datetime:
    m = _MANDIRI_CSV_STAMP.fullmatch(_trim(raw))
    month = _MANDIRI_CSV_MONTHS.get(m.group(2).lower()) if m else None
    try:
        if m is None or month is None:
            raise ValueError
        return datetime(
            int(m.group(3)), month, int(m.group(1)), int(m.group(4)), int(m.group(5)), int(m.group(6))
        )
    except ValueError:
        raise BankParseError(f"file line {line}: PostDate is not a timestamp") from None


def _mandiri_csv_amount(raw: str, what: str, line: int, allow_minus: bool = False) -> Decimal:
    try:
        return _parse_decimal(raw, what, allow_minus=allow_minus)
    except BankParseError as exc:
        raise BankParseError(f"file line {line}: {exc}") from exc


def parse_mandiri_csv(text: str) -> ParsedStatement:
    """Bank Mandiri CSV export (';' separated, 8 fields, no quoting) -> ParsedStatement.

    Each row is built by the same `_txn` and `_kind` as the Bank Mandiri PDF reader, so one
    movement read from either file is the same stored row. Balances are not checked here (as in
    the CIMB reader): the importer refuses a chain that does not add up.
    """
    text = text.removeprefix("\ufeff")
    if text.count("\n") + 1 > _MAX_STATEMENT_LINES:
        raise BankParseError("statement has too many lines")
    lines = text.replace("\r\n", "\n").split("\n")
    while lines and not lines[-1].strip(" \t"):
        lines.pop()
    accounts: set[str] = set()
    txns: list[ParsedTxn] = []
    first = next(i for i, ln in enumerate(lines) if ln.strip(" \t"))  # the header, by detection
    for n, line in enumerate(lines[first + 1 :], start=first + 2):
        if "\x00" in line or "\r" in line:
            raise BankParseError(
                f"file line {n}: unreadable as CSV (a field is too large or the text is malformed)"
            )
        cells = [_trim(c) for c in line.split(";")]
        if len(cells) != len(_MANDIRI_CSV_HEADER):
            raise BankParseError(f"file line {n}: row does not have exactly 8 fields")
        row = dict(zip(_MANDIRI_CSV_HEADER, cells, strict=True))
        accounts.add(row["AccountNo"])
        if len(accounts) > 1:
            raise BankParseError(_MORE_THAN_ONE_ACCOUNT)
        if row["Ccy"] != "IDR":
            raise BankParseError(_NOT_IDR)
        posted = _mandiri_csv_stamp(row["PostDate"], n)
        credit = _mandiri_csv_amount(row["Credit Amount"], "Credit Amount", n)
        debit = _mandiri_csv_amount(row["Debit Amount"], "Debit Amount", n)
        balance = _mandiri_csv_amount(row["Close Balance"], "Close Balance", n, allow_minus=True)
        if debit > 0 and credit > 0:
            raise BankParseError(f"file line {n}: row has both a debit and a credit amount")
        remark = " ".join(row["Remarks"].split())
        extra = " ".join(row["AdditionalDesc"].split())
        description = f"{remark} {extra}" if extra and extra != remark else remark
        txn = _txn(posted, remark, debit, credit, balance, row)
        txn.description = description  # the kind above came from the Remarks alone, as in the PDF
        txns.append(txn)
    if not txns:
        raise BankParseError(_NO_ROWS)
    ordered, decided_by = _orient_oldest_first(txns)
    if decided_by != "default":  # undecided: this export is oldest first, so the file's order stands
        txns = ordered
    account = txns[0].raw_row["AccountNo"]
    return ParsedStatement(
        account_number=account,
        account_name="",
        metadata={"Account No.": account, "Currency": "IDR"},
        transactions=txns,
        order_decided_by=decided_by,
        bank_code="bank_mandiri",
        source_format="csv",
        kept_columns=_MANDIRI_CSV_HEADER,
    )


# ── the one entry point of the upload ───────────────────────────────────────

_UNKNOWN = "file is not a bank statement this page reads (CIMB, Mandiri or BNI CSV, Mandiri, BNI or Permata PDF)"


def _parse(data: bytes) -> ParsedStatement:
    if data.startswith(b"%PDF-"):
        pages = extract_pdf_pages(data)
        kind = detect_pdf_format(pages)
        if kind == "mandiri":
            return parse_mandiri_pages(pages)
        if kind == "permata_history":
            return parse_permata_history_pages(pages)
        if kind == "permata":
            return parse_permata_pages(pages)
        if kind == "bni":
            return parse_bni_pages(pages)
        raise BankParseError(_UNKNOWN)
    try:
        text = data.decode(
            "utf-8"
        )  # one BOM is left in the text, the CIMB parser removes exactly one
    except UnicodeDecodeError:
        raise BankParseError("file is not valid UTF-8 text") from None
    if is_mandiri_csv(text):
        return parse_mandiri_csv(text)
    inquiry = text.removeprefix("\ufeff").lstrip("\r\n")
    if inquiry.startswith(("Post Date,Value Date,", '"Post Date","Value Date",')):
        return _bni_csv(inquiry)
    return parse_cimb_statement(text)


def parse_and_preview_statement(data: bytes) -> tuple[ParsedStatement, dict[str, object]]:
    """Detect the format from the bytes, parse, and summarise: total (BankParseError or a result)."""

    def run() -> tuple[ParsedStatement, dict[str, object]]:
        stmt = _parse(data)
        return stmt, build_preview_report(stmt)

    return _total(run)


def preview_statement(data: bytes) -> dict[str, object]:
    return parse_and_preview_statement(data)[1]


__all__ = [
    "Word",
    "detect_pdf_format",
    "extract_pdf_pages",
    "parse_and_preview_statement",
    "parse_mandiri_pages",
    "parse_permata_pages",
    "preview_statement",
]
