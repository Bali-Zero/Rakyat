"""Reconciliation matcher — propose invoice candidates for an incoming transfer.

Pure logic, no DB: given one bank credit and a list of open invoices, rank
candidate matches. The accountant always makes the final call (manual confirm).

Panel decision (Gemini+DeepSeek+Codex unanimous): NO subset-sum. Subset-sum
"generates plausible lies" with PPh23 withholding, bank fees, and partial
payments. Instead:
  - exact amount (± tolerance) within a date window  -> high confidence
  - amount net of expected PPh23 (gross - 2%)         -> "likely withheld" hint
  - rapidfuzz on payer name vs client name            -> name hint (never auto)
Multi-invoice payments: the accountant manually multi-selects (deterministic),
handled at the service layer — NOT guessed here.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_FLOOR, Decimal

from rapidfuzz import fuzz

from backend.services.accounting.invoice_balance import invoice_balance_idr

# Default Indonesian B2B PPh23 withholding rate (2%).
PPH23_RATE = 0.02
# Amount tolerance for "exact" match (rounding / sub-rupiah noise), in IDR.
EXACT_TOLERANCE_IDR = 1_000
# A transfer that differs from its invoice by the exchange rate or bank charges is accepted
# (more or less) within 2% of the invoice amount, never below EXACT_TOLERANCE_IDR, never above
# FX_TOLERANCE_CAP_IDR. The one source of the formula: the UI reads it from every candidate.
FX_TOLERANCE_RATE = Decimal("0.02")
FX_TOLERANCE_CAP_IDR = 100_000
# How many days around the transfer date an invoice is still a plausible match.
DATE_WINDOW_DAYS = 60
# rapidfuzz name score (0-100) below which we don't even surface a name hint.
NAME_HINT_FLOOR = 60.0
# A "partial payment" smaller than this fraction of the invoice is noise, not a
# plausible installment — don't surface it (avoids spamming the review screen
# with a tiny transfer "matching" every large open invoice).
MIN_PARTIAL_FRACTION = 0.10
CANDIDATE_LIMIT = 20


def fx_tolerance_idr(invoice_amount_idr: int | Decimal | None) -> int:
    """max(EXACT_TOLERANCE_IDR, min(floor(2% of the invoice), FX_TOLERANCE_CAP_IDR)); integer IDR."""
    try:
        amount = Decimal(str(invoice_amount_idr))
    except (ArithmeticError, ValueError):
        return EXACT_TOLERANCE_IDR
    if not amount.is_finite() or amount <= 0:
        return EXACT_TOLERANCE_IDR
    share = int((amount * FX_TOLERANCE_RATE).to_integral_value(rounding=ROUND_FLOOR))
    return max(EXACT_TOLERANCE_IDR, min(share, FX_TOLERANCE_CAP_IDR))


def withheld_net_amount(invoice_amount_idr: int, pph_expected_idr: int = 0) -> int:
    """What a client transfers net of PPh23: the invoice less the recorded withholding, or 2%."""
    expected_wh = pph_expected_idr or round(invoice_amount_idr * PPH23_RATE)
    return invoice_amount_idr - expected_wh


def matches_net_of_withholding(
    transfer_idr: int, invoice_amount_idr: int, pph_expected_idr: int = 0
) -> bool:
    """The matcher's "net" rule, one definition: within the rounding zone of the net amount."""
    net_expected = withheld_net_amount(invoice_amount_idr, pph_expected_idr)
    return abs(transfer_idr - net_expected) <= EXACT_TOLERANCE_IDR


def _fx_reason(delta: int) -> str:
    """ "FX difference +1.459" / "FX difference −12.000": Indonesian thousand dots, sign shown."""
    sign = "+" if delta >= 0 else "\u2212"
    return f"FX difference {sign}{abs(delta):,}".replace(",", ".")


def _within_fx_band(delta: int, invoice_amount_idr: int) -> bool:
    return EXACT_TOLERANCE_IDR < abs(delta) <= fx_tolerance_idr(invoice_amount_idr)


@dataclass(frozen=True)
class OpenInvoice:
    """The subset of invoice/practice fields the matcher needs."""

    invoice_id: int
    practice_id: int
    client_name: str
    amount_idr: int
    generated_at: date | None = None
    pph_expected_idr: int = 0
    # Already received on this invoice (the larger of the invoice's and the practice's paid column).
    paid_idr: int = 0
    # Identity of the invoice for a human; None when the source has no value.
    invoice_number: str | None = None
    invoice_issued_at: str | None = None
    service_name: str | None = None
    # The stored issuer; NULL on invoices made before issuer routing (the default company's).
    issuer_entity_key: str | None = None
    bill_to_company: str | None = None
    client_id: int | None = None
    case_waits: bool = True


@dataclass
class MatchCandidate:
    """A ranked candidate match for a bank transfer."""

    invoice_id: int
    practice_id: int
    client_name: str
    invoice_amount_idr: int
    confidence: float  # 0.0 - 1.0
    reasons: list[str] = field(default_factory=list)
    amount_delta_idr: int = 0  # transfer - invoice (negative = transfer is less)
    likely_withheld: bool = False
    # Structured copies of the three rules above, read by the lights classifier so it
    # cannot drift from them. Defaults keep every existing constructor call valid.
    amount_relation: str = "none"  # exact | net | partial | over | none
    name_score: float = 0.0  # 100 for explicit evidence, otherwise the fuzzy score
    in_window: bool = True
    invoice_number: str | None = None
    invoice_issued_at: str | None = None
    service_name: str | None = None
    paid_idr: int = 0
    balance_idr: int = (
        0  # what is still owed: amount - paid_idr, less the recorded PPh once paid_idr > 0
    )

    company_match: bool = False
    # Whether the invoice's case waits for payment to start; True keeps the doubt when unknown.
    case_waits: bool = True

    @property
    def fx_tolerance_idr(self) -> int:
        return fx_tolerance_idr(self.invoice_amount_idr)


def _amount_signals(transfer_idr: int, inv: OpenInvoice) -> tuple[float, list[str], int, bool, str]:
    """Score the amount relationship. Returns (score, reasons, delta, withheld, relation)."""
    reasons: list[str] = []
    # An instalment is judged against what is still owed, not against the whole invoice.
    due = invoice_balance_idr(inv.amount_idr, inv.paid_idr, inv.pph_expected_idr)
    delta = transfer_idr - due

    # D6 guard: a zero/non-positive transfer or an invoice with nothing left to pay can never be
    # a real payment match — never let 0==0 phantom-match as "exact".
    if transfer_idr <= 0 or due <= 0:
        return 0.0, reasons, delta, False, "none"

    # Exact (within tolerance)
    if abs(delta) <= EXACT_TOLERANCE_IDR:
        if inv.paid_idr > 0:
            note = f"Rp {inv.paid_idr:,} already paid"
            if (inv.pph_expected_idr or 0) > 0:
                note += f", PPh Rp {inv.pph_expected_idr:,} withheld"
            reasons.append(f"exact remaining balance ({note})")
        else:
            reasons.append("exact amount match")
        return 0.7, reasons, delta, False, "exact"

    # Net of expected PPh23: a B2B client transfers gross - 2% (or the
    # explicitly-recorded pph_expected). transfer ~= amount - withholding.
    # Only on an unpaid invoice: the withholding is reckoned on the whole invoice.
    if inv.paid_idr == 0:
        if matches_net_of_withholding(transfer_idr, inv.amount_idr, inv.pph_expected_idr):
            expected_wh = inv.amount_idr - withheld_net_amount(inv.amount_idr, inv.pph_expected_idr)
            reasons.append(f"matches amount net of PPh23 (withheld ~{expected_wh:,} IDR)")
            return 0.6, reasons, delta, True, "net"

    # Partial payment: transfer is a meaningful fraction less than what is owed.
    # Below MIN_PARTIAL_FRACTION it's noise, not a plausible installment.
    if due * MIN_PARTIAL_FRACTION <= transfer_idr < due:
        if _within_fx_band(delta, inv.amount_idr):
            reasons.append(_fx_reason(delta))
            return 0.2, reasons, delta, False, "partial"
        reasons.append("possible partial payment (transfer < invoice)")
        return 0.2, reasons, delta, False, "partial"

    # Overpayment / lump sum that exceeds this single invoice.
    if transfer_idr > due + EXACT_TOLERANCE_IDR:
        if _within_fx_band(delta, inv.amount_idr):
            reasons.append(_fx_reason(delta))
            return 0.15, reasons, delta, False, "over"
        reasons.append("transfer exceeds this invoice (overpayment or covers several)")
        return 0.15, reasons, delta, False, "over"

    return 0.0, reasons, delta, False, "none"


def _date_in_window(transfer_date: date, inv: OpenInvoice) -> bool:
    if inv.generated_at is None:
        return True  # unknown -> don't penalize
    return abs((transfer_date - inv.generated_at).days) <= DATE_WINDOW_DAYS


# A name ends on a character that is not a space, and is tried shortest first, as before. A name
# that could end in spaces made a long run of spaces quadratic: each length tried re-read the whole
# run as the separator after it. Since the separator after every name opens with a space, or with
# "/" after optional spaces, a name ending in a space was never the shortest that matched, so the
# names read do not change.
_NAME = r"([A-Za-z](?:[A-Za-z .'-]*?[A-Za-z.'-])??)"
_PERMATA_NAME = r"([A-Za-z0-9](?:[A-Za-z0-9 .&'/-]*?[A-Za-z0-9.&'/-])??)"
# A Bank Mandiri name ends on a non-space character, so the spaces after it are consumed by one
# quantifier only (a name that could end in spaces made long runs of spaces quadratic).
_MANDIRI_PERSON = r"([A-Za-z](?:[A-Za-z .'-]*[A-Za-z.'-])?)"
# "TRF DARI <NAME> BANK <bank> ATM ...". The name runs to the first "BANK" that a space follows and
# is fixed there (an atomic group): after it the line must hold, as before, one or more characters
# that are not a line break between spaces, then "ATM". Read in one pass: either the text between
# the spaces holds a character that is not a space (A), or it is all spaces and one of them inside
# is not a line break (B). Before, each name and each length of the bank text re-read the rest of
# the line. A later "BANK" could be read only past a line break inside the bank text, which names
# nobody now: 0 production lines hold a break.
_PERMATA_ATM = re.compile(
    r"^TRF DARI\s+(?>"
    + _PERMATA_NAME
    + r"\s+BANK(?=\s))(?:\s+\S(?:[^\n]*?\S)?\s+ATM\b|\s(?=\s*?[^\S\n]\s)\s*ATM\b)",
    re.I,
)
# The hour that closes the sender field of a Permata book transfer, after its channel.
_PB_HOUR = r"\s*\d{2}:\d{2}:\d{2}\b"
_PERMATA_PATTERNS = (
    _PERMATA_ATM,
    re.compile(r"^TRF INCOMING BIFAST DARI\s+" + _PERMATA_NAME + r"\s+\d{6,}\s+BANK\b", re.I),
    # A book transfer, "PB DARI <NAME> <channel> hh:mm:ss". The statements write the channel
    # "New PeB", "NewPeB", "PeB", "Permata ME" or "PermataME".
    re.compile(r"^PB DARI\s+" + _PERMATA_NAME + r"\s+(?:NEW\s*PEB|PERMATA\s*ME)" + _PB_HOUR, re.I),
    # "PeB" alone. A name that ends in "new" is not read here: "...BALINew PeB" is a name glued
    # to "New PeB" (_PERMATA_PB_GLUED).
    re.compile(r"^PB DARI\s+" + _PERMATA_NAME + r"(?<!\s)(?<!NEW)\s+PEB" + _PB_HOUR, re.I),
)
# A name with no space before its channel ("PB DARI PT CONTOH USAHA BALINew PeB 14:11:36"): where
# the name ends is a guess, not something the bank wrote, and a name that ends in "new" before
# "PeB" reads the same way. shown_payer_name shows it and no rule reads it: the matcher gives the
# line no payer, no memory key, no statement sender and no Permata transfer, as before.
_PERMATA_PB_GLUED = re.compile(
    r"^PB DARI\s+" + _PERMATA_NAME + r"(?<!\s)(?:NEW\s*PEB|PERMATA\s*ME)" + _PB_HOUR, re.I
)
# CIMB BI-FAST and Bank Mandiri interbank lines open with the same envelope,
# "<yyyymmdd><bank code><nnn>O<ref> ". The rest of such a line is the bank's own field and the
# sender's note, and the note can type any bank's field: an envelope line is read by its own two
# fields only, never by _PAYER_PATTERNS (_envelope_field). Its case is not trusted: the envelope
# and both fields are read in any case.
_ENVELOPE = r"\d{8}[A-Z]{4}ID[A-Z0-9]{2}\d{3}O\d+\s"
_ENVELOPE_LINE = re.compile(_ENVELOPE, re.I)
# CIMB BI-FAST: "<envelope><the sender's note> BFS FR <bank code> UN <NAME>". The note comes
# before the bank's field and can type the same words, so the field is read after the LAST mark
# (_CIMB_MARK) and must fill the rest of the line, on that one line: "<bank code> UN <NAME>", the
# name running to the end of the text, one line break allowed after it. Anything else (an empty
# field, a mark that ends the line, a break inside the field, more text after it) names nobody.
# _BREAKS: the characters Python reads as a line break (str.splitlines).
_BREAKS = r"\n\r\v\f\x1c-\x1e\x85\u2028\u2029"
_LINE_BREAK = re.compile("[" + _BREAKS + "]")
_FIELD_SPACE = r"[^\S" + _BREAKS + r"]+"
_CIMB_FIELD = re.compile(
    _FIELD_SPACE
    + r"[A-Za-z]{4}IDJA"
    + _FIELD_SPACE
    + r"UN"
    + _FIELD_SPACE
    + r"(\S[^"
    + _BREAKS
    + r"]*)(?:\r\n|\r|\n)?\Z",
    re.I,
)
# Bank Mandiri, from another bank: "<envelope with 010O><bank code>/<NAME> <digits>", the whole
# field right after the envelope. A same-bank transfer ("... InhouseTrf DARI <NAME> Transfer
# Fee ...") is not read here: its payer sits inside the sender's free note, which can itself
# repeat that wording.
_MANDIRI_UN = re.compile(
    r"^\d{8}[A-Z]{4}ID[A-Z0-9]{2}010O\d+\s+[A-Z]{4}ID[A-Z0-9]{2}/"
    + _MANDIRI_PERSON
    + r"\s+\d{6,}\b",
    re.I,
)
# "BFS FR" marks a CIMB line wherever it stands, and its last occurrence opens the field: one
# definition for both, so what tells the line's kind and what reads it cannot disagree. Measured 2026-12-05 on production lines
# (read-only, counts only): 306 lines open with the envelope; the 293 CIMB lines all hold the mark
# and close with the field, none holds the field twice and 183 carry a note before it; the 9
# Mandiri lines hold no mark and end at the account number; no line is both.
_CIMB_MARK = re.compile(r"\bBFS\s+FR\b", re.I)
_ATM_PRIMA = re.compile(r"\bTRF FR\s+" + _NAME + r"\s+\d{8,}\b")
# Banks cut the name field at a fixed width, and a cut name can equal another, shorter name. The
# widths measured 2026-12-04 on production incoming lines (read-only, counts only): CIMB BI-FAST
# 14, Permata "TRF DARI .. ATM" 16, ATM Prima 20, Bank Mandiri interbank 31; the other shapes
# showed no cut. The narrowest is 14, and a field cut at 14 or more holds 13 characters or more
# once a cut on a word boundary drops its last space: a payer whose raw field holds more than
# MAX_WHOLE_NAME_CHARS never counts as a whole name, on any shape.
MAX_WHOLE_NAME_CHARS = 12
# The lines that do not open with the envelope.
_SKN = re.compile(r"\bINCOMING SKN\s+\S+/[^/]+/" + _NAME + r"\s+[A-Za-z]?\d{6,}")
_SWIFT = re.compile(r"\bINCOMING SWIFT\s+\d+\s+" + _NAME + r"\s*/")
_PAYER_PATTERNS = (*_PERMATA_PATTERNS, _ATM_PRIMA, _SKN, _SWIFT)
# A bank writes each of these three fields once, before the sender's note: the first occurrence of
# the field's opening words is the bank's, and a copy further on is typed by the sender. Each is
# read at its first occurrence only, so a field whose bank wrote a number in place of the name is
# never read from a copy in the note, and a line costs one attempt per pattern rather than one per
# position. A line that holds the words once reads exactly as when the whole line was searched.
_FIRST_OCCURRENCE = {
    _ATM_PRIMA: re.compile(r"\bTRF FR\s"),
    _SKN: re.compile(r"\bINCOMING SKN\s"),
    _SWIFT: re.compile(r"\bINCOMING SWIFT\s"),
}
_INVOICE_NUMBER = re.compile(r"INV-\d{6}-\d{5}(?!\d)")
# Limit bank-pattern backtracking for inbox display and payer history.
PAYER_LINE_CHARS = 256
# Score of a payer whose every word matches a client word, with at least two matched.
_FULL_NAME_SCORE = 97.0


def _cimb_field(text: str) -> re.Match[str] | None:
    """The CIMB field after the last mark of the line, filling the rest of it, or None."""
    marks = list(_CIMB_MARK.finditer(text))
    if not marks or _LINE_BREAK.search(marks[-1].group()):
        return None
    return _CIMB_FIELD.match(text, marks[-1].end())


def _envelope_field(text: str) -> re.Match[str] | None:
    """The field that names the payer of an envelope line, or None: any doubt is a miss.

    A line with the CIMB mark is read by the field after its last mark and by nothing else, so an
    empty or unreadable last field never hands the line to its note. A line that opens with the
    whole Bank Mandiri field and holds no mark is read by that field. A line that is both names
    nobody: a CIMB note can type the Mandiri field, a Mandiri line could end in the CIMB words, and
    nothing in the text tells which bank wrote it. A line that is neither, or that does not open
    with the envelope, names nobody either."""
    if not _ENVELOPE_LINE.match(text):
        return None
    mandiri = _MANDIRI_UN.match(text)
    if _CIMB_MARK.search(text):
        return None if mandiri else _cimb_field(text)
    return mandiri


def _payer_field(pattern: re.Pattern[str], text: str) -> re.Match[str] | None:
    """The pattern's field on a line that does not open with the envelope, or None.

    A Permata pattern is anchored at the line's opening; the three other fields are tried at the
    first occurrence of their opening words only (_FIRST_OCCURRENCE)."""
    lead = _FIRST_OCCURRENCE.get(pattern)
    if lead is None:
        return pattern.search(text)
    first = lead.search(text)
    return pattern.match(text, first.start()) if first else None


def payer_line(description: str) -> str:
    """The part of a bank line that the inbox, payer history and the sender read.

    Its first PAYER_LINE_CHARS, which bounds the patterns' work, or nothing for a longer line that
    opens with the envelope: the CIMB field closes such a line, and a cut would leave the
    sender's note to be read in its place."""
    text = description or ""
    if len(text) > PAYER_LINE_CHARS and _ENVELOPE_LINE.match(text):
        return ""
    return text[:PAYER_LINE_CHARS]


def payer_and_raw_length(description: str) -> tuple[str, int]:
    """The payer name of a bank line and the length of the bank's RAW name field.

    A line that opens with the envelope is read by _envelope_field and by nothing else; any other
    line by the first pattern of _PAYER_PATTERNS that finds a name (_payer_field). The raw length
    counts the internal spaces as they are and the extra leading spaces the separator swallowed (a
    bank pads its field, then cuts it): ("", 0) when the line carries no payer."""
    text = description or ""
    envelope = _ENVELOPE_LINE.match(text) is not None
    for pattern in (None,) if envelope else _PAYER_PATTERNS:
        found = _envelope_field(text) if pattern is None else _payer_field(pattern, text)
        if found:
            name = " ".join(found.group(1).split())
            if re.search(r"[A-Za-z]{2}", name):
                before = text[: found.start(1)]
                padding = len(before) - len(before.rstrip())
                return name, len(found.group(1).rstrip()) + max(0, padding - 1)
    return "", 0


def extract_payer_name(description: str) -> str:
    """The payer name inside a bank description line, or "" when it carries none."""
    return payer_and_raw_length(description)[0]


def shown_payer_name(description: str) -> str:
    """The payer name a list shows for a bank line, or "" when it has none to show.

    The name the matcher reads or, on a Permata book transfer whose name is glued to its channel
    (_PERMATA_PB_GLUED), the name up to that channel. For display only: the second is a guess, so
    the name score, the payer memory, the whole-name check and the sender never read it."""
    name = extract_payer_name(description)
    if name:
        return name
    found = _PERMATA_PB_GLUED.search(description or "")
    if found:
        name = " ".join(found.group(1).split())
        if re.search(r"[A-Za-z]{2}", name):
            return name
    return ""


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z]+", text.lower())


def payer_memory_key(description: str) -> str:
    """Return a name suitable for payer history from the visible part of the bank line."""
    payer = extract_payer_name(payer_line(description)).casefold()
    if re.search(r"\d{4,}", payer) or re.match(r"inv[ -]?\d", payer):
        return ""
    return payer if sum(word not in {"pt", "cv"} for word in _words(payer)) >= 2 else ""


def company_name_tokens(name: str) -> tuple[str, list[str]]:
    words = re.findall(r"[^\W_]+", name.casefold())
    if words and words[0] in {"pt", "cv"}:
        return words[0], words[1:]
    if words and words[-1] in {"pt", "cv"}:
        return words[-1], words[:-1]
    return "", words


def statement_sender(memo: str) -> str:
    """Read only the bank's leading sender field, never a second name in the free memo.

    On an envelope line that is the Bank Mandiri field of a line _envelope_field reads by it: a
    CIMB name follows the sender's note, never a leading field."""
    line = payer_line(memo)
    if _ENVELOPE_LINE.match(line):
        found = _envelope_field(line)
        return " ".join(found.group(1).split()) if found and found.re is _MANDIRI_UN else ""
    if re.match(r"^ATM Prima\s+TRF FR\s+", line, re.I):
        line = re.sub(r"^ATM Prima\s+", "", line, count=1, flags=re.I)
    elif not re.match(
        r"^(?:TRF DARI |TRF INCOMING BIFAST DARI |PB DARI |INCOMING (?:SKN|SWIFT) )", line, re.I
    ):
        return ""
    for pattern in _PAYER_PATTERNS:
        found = pattern.match(line)
        if found:
            return " ".join(found.group(1).split())
    return ""


def confirmed_company(sender: str, candidates: list[str]) -> bool:
    designator, words = company_name_tokens(sender)
    if len(words) < 2 and not designator:
        return False
    matches = set()
    for name in candidates:
        prefix, other = company_name_tokens(name or "")
        if prefix and words and other == words and (not designator or prefix == designator):
            matches.add(prefix)
    return len(matches) == 1


def is_permata_transfer(memo: str) -> bool:
    return any(pattern.match(memo or "") for pattern in _PERMATA_PATTERNS)


# Titles that may open a name; dropped from the FRONT of a name only, so "BPK" in the middle of a
# name stays a name token. Legal forms are collected from the two ends of a name and compared as
# sets (see payer_line_names_client): PT and CV are different entities.
HONORIFICS = frozenset(
    {
        "mr", "mrs", "ms", "miss", "mister", "madam", "bpk", "bapak", "pak", "ibu", "bu", "sdr",
        "sdri", "saudara", "saudari", "tn", "tuan", "ny", "nyonya", "nn", "nona", "dr", "drs",
        "ir", "hj", "haji", "hajjah",
    }
)  # fmt: skip
LEGAL_FORMS = frozenset(
    {"pt", "cv", "tbk", "ud", "pd", "fa", "persero", "ltd", "llc", "inc", "corp", "co"}
)


def name_tokens(text: str) -> list[str]:
    """The tokens of a name: accents and case folded, every non-letter, non-digit a separator.

    EVERY token is kept (single letters and single digits too): "Outlet 3" is not "Outlet 2"."""
    folded = "".join(
        ch for ch in unicodedata.normalize("NFKD", text or "") if not unicodedata.combining(ch)
    ).casefold()
    return re.sub(r"[^\w]|_", " ", folded).split()


def _core_and_forms(tokens: list[str]) -> tuple[list[str], set[str]]:
    """A name without its leading honorifics and the legal forms at its two ends (collected)."""
    start, end = 0, len(tokens)
    while start < end and tokens[start] in HONORIFICS:
        start += 1
    forms: set[str] = set()
    while start < end and (tokens[start] in LEGAL_FORMS or tokens[end - 1] in LEGAL_FORMS):
        if tokens[start] in LEGAL_FORMS:
            forms.add(tokens[start])
            start += 1
        else:
            forms.add(tokens[end - 1])
            end -= 1
    return tokens[start:end], forms


def payer_line_names_client(description: str, client_name: str) -> bool:
    """True when the bank line's payer IS this client's name; any doubt is a miss.

    Both names are tokenized with name_tokens; leading honorifics go; the legal forms at the two
    ends are collected as sets and, when both are non-empty, one must contain the other (PT is
    not CV, Ltd is not Inc, Tbk may be added); an empty set does not count. What is left (the
    core) must be EQUAL: same tokens, same order, same count, digits and initials included, with
    two tokens of two characters or more. A payer whose raw field holds more than
    MAX_WHOLE_NAME_CHARS (the bank may have cut it) and a line longer than PAYER_LINE_CHARS are
    misses. No fuzzy score, payer memory or invoice number. A miss leaves the invoice to the search.
    """
    if len(description or "") > PAYER_LINE_CHARS:
        return False
    payer, raw_length = payer_and_raw_length(description)
    if not payer or raw_length > MAX_WHOLE_NAME_CHARS:
        return False
    client_core, client_forms = _core_and_forms(name_tokens(client_name))
    payer_core, payer_forms = _core_and_forms(name_tokens(payer))
    if (
        client_forms
        and payer_forms
        and not (client_forms <= payer_forms or payer_forms <= client_forms)
    ):
        return False
    return client_core == payer_core and sum(len(t) >= 2 for t in client_core) >= 2


def _name_score(payer_memo: str, client_name: str) -> float:
    """0-100 fuzzy score between the bank memo and the client name."""
    if not payer_memo or not client_name:
        return 0.0
    payer = extract_payer_name(payer_memo)
    if not payer:
        if _ENVELOPE_LINE.match(payer_memo):
            # An envelope line names its payer in its own field or names nobody: the rest is a note.
            return 0.0
        # token_set_ratio is robust to word order / extra tokens in bank memos.
        return float(fuzz.token_set_ratio(payer_memo.lower(), client_name.lower()))
    payer_words, client_words = _words(payer), _words(client_name)
    free = list(client_words)
    matched = 0
    for i, word in enumerate(payer_words):
        # The bank cuts the name at 14 characters: the last word may be a prefix.
        cut = i == len(payer_words) - 1 and len(word) >= 3
        hit = next((c for c in free if c == word or (cut and c.startswith(word))), None)
        if hit is not None:
            free.remove(hit)
            matched += 1
    if matched == len(payer_words) and matched >= 2:
        return _FULL_NAME_SCORE
    # token_sort (not set): a payer that is a subset of the client name earns no free 100.
    score = float(fuzz.token_sort_ratio(" ".join(payer_words), " ".join(client_words)))
    if len(payer_words) < 2 or len(client_words) < 2:
        # one word on either side (a client saved by first name only) is never evidence alone
        score = min(score, NAME_HINT_FLOOR - 1)
    return score


_UNDATED_DAYS = 10**6  # an invoice without a date comes after every dated one


def rank_candidates(
    *,
    transfer_amount_idr: int,
    transfer_date: date,
    payer_memo: str,
    open_invoices: list[OpenInvoice],
    limit: int = CANDIDATE_LIMIT,
    manual_search: bool = False,
    payer_memory: dict[str, int] | None = None,
) -> list[MatchCandidate]:
    """Rank open invoices as candidate matches for one incoming transfer.

    Confidence blends amount signal (primary) with name similarity (secondary)
    and a date-window gate. Returns the top `limit`, highest confidence first; equals go by
    closest amount, then by nearest invoice date (undated last), then by lowest id.
    Empty list means nothing plausible — the transfer stays 'unmatched'.
    """
    candidates: list[MatchCandidate] = []
    days_apart: dict[int, int] = {}
    payer = extract_payer_name(payer_memo)
    remembered_client = None
    if payer_memory and (key := payer_memory_key(payer_memo)):
        remembered_client = payer_memory.get(key)
    payer_prefix, company_words = company_name_tokens(payer)
    permata = is_permata_transfer(payer_memo)
    sender = statement_sender(payer_memo)

    for inv in open_invoices:
        amount_score, reasons, delta, withheld, relation = _amount_signals(transfer_amount_idr, inv)
        owed = invoice_balance_idr(inv.amount_idr, inv.paid_idr, inv.pph_expected_idr)
        manual = manual_search and transfer_amount_idr > 0 and owed > 0
        if amount_score <= 0.0 and not manual:
            continue  # Only a manual search can pick a balance without an amount signal.

        name = _name_score(payer_memo, inv.client_name)
        bill_prefix, bill_words = company_name_tokens(inv.bill_to_company or "")
        company_match = (
            permata
            and len(company_words) >= 2
            and company_words == bill_words
            and (not payer_prefix or not bill_prefix or payer_prefix == bill_prefix)
        )
        # Without a separate bill-to company, the inbox already ranks the client's own
        # name. The process reports a third-party payer only after reconciliation.
        statement_company = bool(inv.bill_to_company) and confirmed_company(
            sender, [inv.bill_to_company]
        )
        company_match = company_match or statement_company
        number_hit = bool(inv.invoice_number) and inv.invoice_number in _INVOICE_NUMBER.findall(
            payer_memo or ""
        )
        in_window = _date_in_window(transfer_date, inv)
        later_invoice = (
            (permata or statement_company)
            and not number_hit
            and inv.generated_at is not None
            and transfer_date < inv.generated_at
        )

        # Blend: amount is primary (up to 0.7), name adds up to 0.25, date gates.
        confidence = amount_score
        if number_hit:
            name = 100.0
            confidence += 0.25
            reasons.append("invoice number in bank memo")
        elif company_match:
            name = 100.0
            confidence += 0.25
            reasons.append("payer matches the company on the invoice")
        elif name >= NAME_HINT_FLOOR:
            confidence += (name / 100.0) * 0.25
            reasons.append(f"payer name ~ client ({name:.0f}%)")
        elif remembered_client is not None and inv.client_id == remembered_client:
            name = 95.0
            confidence += 0.95 * 0.25
            reasons.append("payer paid for this client before")
        if later_invoice:
            in_window = False
            confidence *= 0.5
            reasons.append("invoice issued after the bank transfer")
        elif not in_window:
            confidence *= 0.5
            reasons.append("outside 60-day date window")

        confidence = round(min(confidence, 1.0), 3)
        days_apart[inv.invoice_id] = (
            abs((transfer_date - inv.generated_at).days) if inv.generated_at else _UNDATED_DAYS
        )
        candidates.append(
            MatchCandidate(
                invoice_id=inv.invoice_id,
                practice_id=inv.practice_id,
                client_name=(inv.bill_to_company if company_match else None) or inv.client_name,
                invoice_amount_idr=inv.amount_idr,
                confidence=confidence,
                reasons=reasons,
                company_match=company_match,
                amount_delta_idr=delta,
                likely_withheld=withheld,
                amount_relation=relation,
                name_score=name,
                in_window=in_window,
                invoice_number=inv.invoice_number,
                invoice_issued_at=inv.invoice_issued_at,
                service_name=inv.service_name,
                paid_idr=inv.paid_idr,
                balance_idr=owed,
                case_waits=inv.case_waits,
            )
        )

    # Equal confidence: the invoice whose amount is closest to the transfer first. Without it a
    # weak signal (partial, over) kept the pool's order, so one large undated invoice headed the
    # list of every smaller transfer. Still equal: the invoice dated nearest to the transfer first,
    # then the lowest id, so the order never depends on how the database returned the rows.
    candidates.sort(
        key=lambda c: (
            -c.confidence,
            abs(c.amount_delta_idr),
            days_apart[c.invoice_id],
            c.invoice_id,
        )
    )
    return candidates[:limit]
