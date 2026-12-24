"""Permit label resolver — turns a generic `documents.document_type` (often
just "visa") plus whatever Gemini OCR already extracted into
`documents.ocr_extracted_data` into the precise permit label the
client-detail UI needs.

Why this exists: 1,201 documents carry the generic `document_type = "visa"`
(measured 2026-09-21, `nuzantara-rag` prod), and 439 of those already have
`ocr_extracted_data->raw_response->>'visa_type'` with a precise label such as
"KITAP (ELECTRONIC PERMANENT STAY PERMIT)", "VISIT STAY PERMIT" or
"Visa Tinggal Terbatas (E23)" — the storage column just never surfaced it.
This module does NOT change how `document_type` is stored (other readers
filter on its current values); it derives a display-only label at READ time.

Owner correction (2026-09-21): the precise label is NOT just the family
(KITAP / KITAS / Visit Stay Permit) — it must lead with the visa INDEX and
its OFFICIAL name from the `visa_types` catalogue table, e.g.
"D12 — Pre-Investment (Multiple Entry)" or "E23 — Working KITAS". The family
label (`KITAS / ITAS — Limited Stay Permit`, ...) becomes secondary, and is
the primary fallback only when no index can be derived at all.

Pure function, no I/O, no DB — every family/keyword pairing below is grounded
in production `ocr_extracted_data->raw_response->>'visa_type'` and
`document_type` values actually observed (measured, not invented). Unknown
input resolves to `None` so the caller can fall back to the raw text it
already showed — never guess a family or an index we have no evidence for.
The optional `catalogue` mapping (UPPER code -> official name) is supplied
by the caller (a single `visa_types` query per request) — this module never
queries the database itself.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, TypedDict

from backend.services.crm.permit_names import HISTORICAL_NAMES

# ── Families ────────────────────────────────────────────────────────────────
# Mirrors the "visa family" vocabulary already used elsewhere in this repo
# (backend/services/crm/documents.py::CATEGORIZATION_RULES["immigration"],
# apps/mouth ImmigrationTab.tsx::isVisaFamilyDocument) without importing
# across those boundaries — this module has none of the upload-time/DB
# concerns those two carry, only the read-time label.

FAMILY_KITAP = "kitap"
FAMILY_KITAS = "kitas"
FAMILY_ITK = "itk"
FAMILY_MERP = "merp"
FAMILY_EVISA = "evisa"
FAMILY_BRIDGING = "bridging"

_FAMILY_LABEL: dict[str, str] = {
    FAMILY_BRIDGING: "BRIDGING",
    FAMILY_KITAP: "Permanent Stay Permit",
    FAMILY_KITAS: "Limited Stay Permit",
    FAMILY_ITK: "Visit Stay Permit",
    FAMILY_MERP: "Multiple Exit Re-entry Permit",
    FAMILY_EVISA: "e-Visa",
}

_FAMILY_CODE: dict[str, str] = {
    FAMILY_BRIDGING: "BRIDGING",
    FAMILY_KITAP: "KITAP / ITAP",
    FAMILY_KITAS: "KITAS / ITAS",
    FAMILY_ITK: "ITK",
    FAMILY_MERP: "MERP",
    FAMILY_EVISA: "e-Visa",
}


def declared_permit_kind(document_type: str | None) -> str | None:
    """Match the typed buckets (including duration suffixes) recognized by the CRM permit reader."""
    text = normalize_permit_title(document_type or "").strip()
    prefix = re.match(
        r"^((?:e|electronic) ?visa|(?:e ?)?(?:k?itas|k?itap|itk|imk|merp)|stay ?permit)(?=$| |[0-9])",
        text,
    )
    token = (prefix[1] if prefix else text).replace(" ", "")
    return {
        "imk": "imk",
        "merp": "imk",
        "reentrypermit": "imk",
        "itk": "itk",
        "visitstaypermit": "itk",
        "itas": "itas",
        "kitas": "itas",
        "eitas": "itas",
        "ekitas": "itas",
        "eitap": "itap",
        "ekitap": "itap",
        "eitk": "itk",
        "eimk": "imk",
        "emerp": "imk",
        "limitedstaypermit": "itas",
        "itap": "itap",
        "kitap": "itap",
        "permanentstaypermit": "itap",
        "evisa": "evisa",
        "electronicvisa": "evisa",
        "telexvisa": "evisa",
        "staypermit": "stay",
    }.get(token)


def _family_label(family: str) -> str:
    code = _FAMILY_CODE[family]
    label = _FAMILY_LABEL[family]
    # FAMILY_EVISA's code and label are the same string ("e-Visa") — don't
    # double it into "e-Visa — e-Visa".
    return code if code == label else f"{code} — {label}"


def normalize_permit_title(text: str) -> str:
    """Normalize separators in family names only. Keep the original index tokens intact."""
    plain = re.sub(r"[\s_‐‑‒–—−-]+", " ", unicodedata.normalize("NFKC", text).casefold())
    return re.sub(r"\bijin\b", "izin", plain)


_UPLOAD_INDEX = r"(?:(?:[a-e][0-9]{1,2}[a-z]?|f[14])(?:2[a-z][0-9]{0,2})?|b211[a-z]?)"
_CARD_PREFIX = r"(?:(?:working|investor) ?)?(?:e ?)?"
_STAY_UPLOAD = r"(?:electronic ?)?stay ?permit"
_UPLOAD_MARKERS = (
    (
        "kitap",
        _CARD_PREFIX
        + r"k?itap|(?:electronic ?)?permanent ?stay ?permit|(?:kartu ?)?(?:i[zj]in|visa) ?tinggal ?tetap",
    ),
    (
        "kitas",
        _CARD_PREFIX
        + r"k?itas|(?:electronic ?)?limited ?stay ?permit|(?:kartu ?)?(?:i[zj]in|visa) ?tinggal ?terbatas|residence ?permit",
    ),
    ("itk", _CARD_PREFIX + r"itk|(?:electronic ?)?visit ?stay ?permit|i[zj]in ?tinggal ?kunjungan"),
    (
        "imk",
        _CARD_PREFIX
        + r"(?:imk|merp)|(?:multiple ?(?:exit ?)?)?re ?entry(?: ?permit)?|i[zj]in ?masuk ?kembali",
    ),
    (
        "visa",
        r"(?:(?:e|electronic|tourist|telex|family|investor|working|repatriation|visit) ?)?visa|visa ?(?:kunjungan|on ?arrival)|(?:e ?)?voa|telex",
    ),
)
# Use the same phrases on either side of an index, including joined titles.
_UPLOAD_FAMILY = "|".join(pattern for _, pattern in _UPLOAD_MARKERS) + "|" + _STAY_UPLOAD
NEUTRAL_UPLOAD_TYPES = {
    "",
    "other",
    "misc document",
    "document",
    "unknown",
    "misc",
    "uncategorized",
    "profile document",
    "family document",
}


def neutral_permit_title(value: str | None) -> bool:
    """Every uninformative bucket uses the same policy, including its OCR caption."""
    return normalize_permit_title(value or "").strip() in NEUTRAL_UPLOAD_TYPES | {
        "visa",
        "immigration document",
        "visa kunjungan",
    }


# Filenames can mention an index as a paper size, attachment or invoice line.
# A mention on such a file cannot turn it into a permit.
_OTHER_FILE = re.compile(
    r"receipt|invoice|payment|application|request|(?<![a-z])sponsor(?!ed\b)|letter|pembayaran|tagihan|"
    r"kuitansi|kwitansi|permohonan|(^|[^a-z])(npwp|nib|akta|oss|berusaha|spt|lkpm|pph|"
    r"ppn|pajak|bpjs|ktp|id card|imta|rptka|sktt|tax id|bukti (potong|bayar)|"
    r"company profile|profil(e)? (pt|perseroan|perusahaan)|kemenkumham|menkumham|"
    r"deed|surat|billing)([^a-z]|$)"
)


def non_permit_attachment(value: str | None) -> bool:
    """A document-specific tax, company, receipt or letter marker outweighs a bare code."""
    text = normalize_permit_title(value or "")
    # Indonesian and English catalogue names can both describe company
    # formation. Stronger markers such as a deed or invoice still win.
    if re.search(r"(^|[^a-z])(pendirian|perubahan)([^a-z]|$)", text) and not re.search(
        r"\b(?:investor ?visa|visa ?investor|visa rumah kedua tokoh dunia) pendirian\b", text
    ):
        return True
    # Retain the legacy explicitly labelled ITK_work_permit card.
    return bool(_OTHER_FILE.search(text)) or (
        "work permit" in text
        and not re.search(r"(^|[^a-z])(e ?)?(itk|k?itas|k?itap)([^a-z]|$)", text)
    )


def is_passport_filename(value: str | None) -> bool:
    """Include the existing PPORT marker, without matching words such as support."""
    return bool(
        re.search(
            r"passport|paspor|(?<![a-z])pport(?=[^a-z]|$|[a-f][0-9])",
            normalize_permit_title(value or ""),
        )
    )


def permit_upload_bucket(value: str | None, *, filename: bool = False) -> str | None:
    """Route known uploads only. Neither a path nor its guessed bucket can supply an index."""
    text = normalize_permit_title(value or "").strip()
    if non_permit_attachment(text) or (filename and is_passport_filename(text)):
        return None
    if text == "immigration document" and not filename:
        return "visa"
    start = r"(?<![a-z])" if filename else "^"
    signals = {
        bucket
        for bucket, pattern in _UPLOAD_MARKERS
        if re.search(rf"{start}(?:{pattern})(?=[^a-z]|$|{_UPLOAD_INDEX})", text)
    }
    if signals:
        return next(iter(signals)) if len(signals) == 1 else "visa"
    if re.search(rf"{start}{_STAY_UPLOAD}(?=[^a-z]|$|{_UPLOAD_INDEX})", text):
        return "visa"
    left = r"(?<![a-z0-9])" if filename else "^"
    if re.search(rf"{left}{_UPLOAD_INDEX}(?=[^a-z0-9]|$|{_UPLOAD_FAMILY})", text):
        return "visa"
    return None


def _is_kitap(t: str) -> bool:
    return (
        "kitap" in t
        or bool(re.search(r"\be?itap(?=\b|[0-9])", t))
        or "permanent stay" in t
        or "tinggal tetap" in t
    )


def _is_merp(t: str) -> bool:
    return (
        "merp" in t
        or bool(re.search(r"\be?imk(?=\b|[0-9])", t))
        or bool(re.search(r"\b(?:multiple ?(?:exit ?)?)?re ?entry(?: ?permit)?(?=\b|[0-9])", t))
        or "multiple exit" in t
        or "izin masuk kembali" in t
    )


def _is_kitas(t: str) -> bool:
    return (
        "kitas" in t
        or bool(re.search(r"\be?itas(?=\b|[0-9])", t))
        or "limited stay" in t
        or "residence permit" in t
        or "tinggal terbatas" in t
    )


def _is_itk(t: str) -> bool:
    return "itk" in t or "visit stay" in t or "visit visa" in t or "izin tinggal kunjungan" in t


def _is_evisa(t: str) -> bool:
    # Keep the original compact spellings, including eVisa followed by a duration.
    return (
        "evisa" in t.replace(" ", "")
        or bool(re.search(r"\belectronic ?visa(?=\b|[0-9])", t))
        or "telex" in t
    )


# Evaluation order of `_classify`; `permit_families` runs every test on its own.
_FAMILY_TESTS = (
    (FAMILY_KITAP, _is_kitap),
    (FAMILY_MERP, _is_merp),
    (FAMILY_KITAS, _is_kitas),
    (FAMILY_ITK, _is_itk),
    (FAMILY_EVISA, _is_evisa),
)


def _classify(text: str) -> str | None:
    """Keyword classification of a free-text permit label into one family.

    Order matters: KITAP before KITAS (a KITAP string never contains
    "kitas"/standalone "itas", but check order still documents the intent),
    MERP before KITAS/ITK (a re-entry stamp is never a stay permit itself).
    """
    if not text:
        return None
    t = normalize_permit_title(text)
    for family, test in _FAMILY_TESTS:
        if test(t):
            return family
    return None


def permit_families(text: str) -> frozenset[str]:
    """EVERY family whose keyword test matches ``text`` (the first match does not win)."""
    if not text:
        return frozenset()
    t = normalize_permit_title(text)
    return frozenset(family for family, test in _FAMILY_TESTS if test(t))


# ── Index parsing ───────────────────────────────────────────────────────────
# Prod OCR `visa_type` strings carry a visa index in two shapes: bare
# ("D12", "E28A") or fused with the follow-on stay-permit sub-index
# ("C12B14", "E232C11", "E33G2C12" — the pattern is CODE + "2" + LETTER +
# 0-2 digits, e.g. "2B14"). We parse every alphanumeric TOKEN in the text
# (never a substring of a longer token) against:
#   CODE = [A-E]\d{1,2}[A-Z]?
#   STAY = 2[A-Z]\d{0,2}
# and accept a token only if CODE (+ optional STAY) consumes it exactly.
# Ambiguous tokens (e.g. "C12B" splits into CODE=C1+STAY=2B, or CODE=C12B
# alone) are resolved by preferring the split whose CODE is in the supplied
# catalogue; among those, the longest CODE; with no catalogue match at all,
# the longest-CODE split still wins (never invent which one is "real").
_TOKEN_RE = re.compile(r"[A-Za-z0-9]+")
# The recap reads tokens in the alphabet the index grammar itself accepts (`\d` and `isdigit` are
# Unicode-aware), so a full-width or Arabic-Indic digit cannot hide a code-shaped token. The
# display resolver above keeps the ASCII alphabet.
_UNICODE_TOKEN_RE = re.compile(r"[^\W_]+")
_STAY_RE = re.compile(r"2[A-Z]\d{0,2}")


def _parse_index_token(token: str) -> list[tuple[str, str | None]]:
    """All valid (code, stay) full-length parses of one uppercased token."""
    if regional := re.fullmatch(r"(F[14])(2[A-Z][0-9]{0,2})?", token):
        return [(regional[1], regional[2])]
    if not token or token[0] not in "ABCDE":
        return []

    candidates: list[tuple[str, str | None]] = []
    for digit_len in (2, 1):
        if len(token) < 1 + digit_len:
            continue
        digits = token[1 : 1 + digit_len]
        if not digits.isdigit():
            continue
        rest = token[1 + digit_len :]

        # Without the optional trailing letter: CODE = letter + digits.
        code_no_letter = token[: 1 + digit_len]
        if rest == "":
            candidates.append((code_no_letter, None))
        elif _STAY_RE.fullmatch(rest):
            candidates.append((code_no_letter, rest))

        # With the optional trailing letter folded into CODE.
        if rest and rest[0].isalpha():
            code_with_letter = code_no_letter + rest[0]
            remainder = rest[1:]
            if remainder == "":
                candidates.append((code_with_letter, None))
            elif _STAY_RE.fullmatch(remainder):
                candidates.append((code_with_letter, remainder))

    return candidates


def code_shaped_tokens(text: str) -> list[list[tuple[str, str | None]]]:
    """The full-length index parses of every alphanumeric token that has at least one."""
    if not text:
        return []
    parsed = (_parse_index_token(token) for token in _UNICODE_TOKEN_RE.findall(text.upper()))
    return [parses for parses in parsed if parses]


def _best_candidate(
    candidates: list[tuple[str, str | None]], catalogue: Mapping[str, str]
) -> tuple[str, str | None] | None:
    if not candidates:
        return None
    in_catalogue = [c for c in candidates if c[0] in catalogue]
    pool = in_catalogue or candidates
    return max(pool, key=lambda c: len(c[0]))


def _join_index(token: str) -> str:
    token = token.strip().upper()
    return re.sub(r"^([A-E]\d{1,2}[A-Z]?|F[14]) (2[A-Z]\d{0,2})$", r"\1\2", token)


def catalogue_index(token: str, catalogue: Mapping[str, str]) -> tuple[str, str | None] | None:
    """Accept one complete printed code, possibly fused to its stay suffix."""
    token = _join_index(token)
    if not re.fullmatch(r"[A-F][A-Z0-9]{1,15}", token):
        return None
    matches = [pair for pair in _parse_index_token(token) if pair[0] in catalogue]
    return matches[0] if len(matches) == 1 else None


def _extract_index(text: str, catalogue: Mapping[str, str]) -> tuple[str, str | None] | None:
    if not text:
        return None
    # Use the same complete form for recognition and extraction. The
    # family can separate the base from the stay reference on the card.
    if form := _form_match(text):
        # D12KITAS is D12 + KITAS, not D12K + ITAS. Keep an
        # actual longer key (E28E) intact when it precedes ITAS.
        front = form["before"] or form["base"]
        if (
            front
            and front.endswith(("e", "k"))
            and front.upper() not in (catalogue or HISTORICAL_NAMES)
            and front[:-1].upper() in (catalogue or HISTORICAL_NAMES)
            and not form.string[len(front) :].startswith(" ")
        ):
            separated = front[:-1] + " " + form.string[len(front) - 1 :]
            form = _FORM_TITLE.fullmatch(separated) or form
        ref = form["before"] or form["after"] or form["inner"] or form["purpose"]
        if form["base"]:
            ref = form["base"] + form["stay"]
        if ref:
            return _best_candidate(_parse_index_token(_join_index(ref)), catalogue)
    words, _ = _card_title(text, presentation_only=True)
    if len(code_shaped_tokens(words)) > 1:
        # A notice can cite replacement products before its own key.
        if words in _HISTORICAL_TITLES:
            return None
        name, _, end = words.rpartition(" ")
        if end.upper() in HISTORICAL_NAMES and _matches_name(name, end.upper(), catalogue):
            return end.upper(), None
    plain = words.upper()
    joined = re.sub(
        r"(?<![A-Z0-9])([A-E][0-9]{1,2}[A-Z]?|F[14]) (2[A-Z][0-9]{0,2})(?![A-Z0-9])",
        r"\1\2",
        plain,
    )
    for token in _TOKEN_RE.findall(joined):
        best = _best_candidate(_parse_index_token(token), catalogue)
        if best:
            return best
    return None


_CODE_PREFIX_RE_CACHE: dict[str, re.Pattern[str]] = {}


def _strip_catalogue_prefix(name: str, code: str) -> str:
    """Remove a repeated code separated by whitespace, underscores or a dash."""
    pattern = _CODE_PREFIX_RE_CACHE.get(code)
    if pattern is None:
        pattern = re.compile(r"^" + re.escape(code) + r"[\s_‐‑‒–—−-]+", re.IGNORECASE)
        _CODE_PREFIX_RE_CACHE[code] = pattern
    return pattern.sub("", name, count=1)


class PermitLabel(TypedDict):
    permit_family: str
    permit_code: str
    permit_label: str
    permit_family_label: str | None
    permit_stay_index: str | None
    permit_number: str | None
    permit_sponsor: str | None


_READER_FAMILY = {
    "itas": FAMILY_KITAS,
    "itap": FAMILY_KITAP,
    "imk": FAMILY_MERP,
    "itk": FAMILY_ITK,
    "evisa": FAMILY_EVISA,
}
_SERVICES = {"KITAP-INV", "KITAP-DEP", "KITAP-RET", "BRIDGING"}
_SUPPORTING_TITLE = re.compile(
    r"\b(?:alamat|address|itinerary|flight|boarding pass|ticket|insurance|asuransi|"
    r"certificates?|sertifikat|kartu keluarga|quotes?|quotations?|fees?|biaya|"
    r"refus(?:al|ed)|reject(?:ion|ed)|deni(?:al|ed)|penolakan|ditolak|"
    r"cancell?ation|cancell?ed|revocation|revoked|contracts?|checklist|appointment|"
    r"notice|requirements?|worksheet|paper|pembatalan|prices?|pricing|"
    r"bupot|onboarding|tracker|summary|refunds?|bills?|memo|memorandum|drafts?[0-9]*|costs?|breakdown|notes?|estimates?|estimation|"
    r"reimbursement|check list|daftar harga|pengembalian dana|catatan|"
    r"bank statement|booking|tax|proof of|company documents?)\b|^company(?:$| [a-f]\d)"
)


def _service_code(title: str, catalogue: Mapping[str, str]) -> str | None:
    name, _ = _card_title(title, presentation_only=True)
    if not name:
        return None
    if name in {"bridging", "bridging visa", "izin tinggal peralihan"}:
        return "BRIDGING"
    for code in _SERVICES:
        if name == normalize_permit_title(code):
            return code
    matches = [code for code in _SERVICES if name == _title_words(catalogue.get(code) or "")]
    return matches[0] if len(matches) == 1 else None


# The upload router accepts prefixes so that a file reaches the reader.
# A stored read may refine only a complete form title or a named product.
_BASE_CODE = r"(?:[a-e][0-9]{1,2}[a-z]?|f[14]|b211[a-z]?|c31[0-9])"
_STAY_SUFFIX = r"2[a-z][0-9]{0,2}"
_REFERENCE = rf"(?:{_BASE_CODE}(?: ?{_STAY_SUFFIX})?|{_STAY_SUFFIX})"
_HOLDER_FORM = (
    r"(?:dependent|dependant|retirement|retiree|spouse|family|student|investor|employee|"
    r"working|work|freelance|freelancer|remote worker|second home|education|employment|"
    r"business|multiple entry|single(?: entry)?|(?:temporary |permanent )?residence)"
)
_CARD = r"(?:e ?)?k?ita[ps]"
_ORDINAL = r"[0-9]{1,3}(?:st|nd|rd|th)?"
_RENEWAL = r"(?:extension|renewal|perpanjangan|renewed|extended)"
_CARD_DETAIL = r"(?:work )?permit"
_FAMILY_FORM = (
    rf"(?:{_UPLOAD_FAMILY}|b ?211[a-z]?|visitor ?visa|visit ?stay|visit ?permit|limited ?stay ?visa|"
    rf"electronic ?visa|pre ?entry ?visa|erp exit re entry permit|kartu izin tinggal kunjungan|"
    rf"{_HOLDER_FORM} (?:visa|{_CARD})|{_CARD} {_HOLDER_FORM})"
)
_FORM = rf"{_FAMILY_FORM}(?: {_CARD_DETAIL})?"
_DURATION = r"[0-9]{1,4} ?(?:days?|months?|years?|hari|bulan|tahun)(?: arrival)?"
_DESCRIPTION = rf"{_FORM}(?: {_FORM})?(?: ?{_DURATION})?"
_FORM_TITLE = re.compile(
    rf"(?:(?P<before>{_REFERENCE}) ?(?:{_DURATION} )?)?{_DESCRIPTION}|"
    rf"{_DESCRIPTION} ?(?P<after>{_REFERENCE})(?: ?{_DURATION})?|"
    rf"(?P<base>{_BASE_CODE}) ?{_DESCRIPTION} ?(?P<stay>{_STAY_SUFFIX})(?: ?{_DURATION})?|"
    rf"{_HOLDER_FORM} (?P<purpose>{_REFERENCE}) (?:visa|{_CARD})(?: ?{_DURATION})?|"
    rf"{_FORM} (?P<inner>{_REFERENCE}) (?:{_FORM}|{_HOLDER_FORM}|{_CARD_DETAIL})(?: ?{_DURATION})?"
)
_YEAR = r"(?:19|20)[0-9]{2}"
_MONTH = (
    r"(?:jan(?:uary|uari)?|feb(?:ruary|ruari)?|mar(?:ch|et)?|apr(?:il)?|may|mei|"
    r"jun(?:e|i)?|jul(?:y|i)?|aug(?:ust)?|agu(?:stus)?|agt|sept?(?:ember)?|"
    r"o[ck]t(?:ober)?|nov(?:ember)?|de[cs](?:ember)?)"
)
_DAY = r"(?:0?[1-9]|[12][0-9]|3[01])(?:st|nd|rd|th)?"
# DMY and MDY are equally useful as presentation. Never extract a
# validity date from a title or let one override an explicit product.
_CALENDAR = (
    rf"(?:{_YEAR}(?: {_YEAR}| [0-9]{{1,2}} [0-9]{{1,2}}| {_MONTH} {_DAY})?|"
    rf"[0-9]{{1,2}} [0-9]{{1,2}} {_YEAR}|"
    rf"{_DAY}(?: of)? {_MONTH} {_YEAR}|{_MONTH} {_DAY} {_YEAR}|"
    rf"{_MONTH} ?[0-9]{{1,4}})"
)
_FILE_EXTENSION = re.compile(r"\.(?:pdf|jpe?g|png)$", re.IGNORECASE)
_FILE_DATE = re.compile(rf" (?:{_CALENDAR}|(?:issue|reference) ?[0-9]{{1,4}})$")
_LEADING_DATE = re.compile(rf"^{_CALENDAR} ")
_FILE_SEQUENCE = re.compile(r" (?:page|file|halaman) ?[0-9]{1,4}(?: (?:of|dari) [0-9]{1,4})?$")
# An actual grant scan is identified by its printed reference. A word
# ending in e before Visa is not an electronic grant marker.
_GRANT_SCAN = re.compile(rf"^(?:{_REFERENCE} ?)?(?P<grant>e(?:lectronic)? ?visa|telex)")
_STAMP = re.compile(
    r"stamp itk [0-9]{1,3} days?|itk (?:[0-9]{1,3} extension|extension [0-9]{1,2}|"
    r"[0-9]{1,4} [0-9]{1,2} [0-9]{1,4})"
)


def _title_words(text: str) -> str:
    return re.sub(r"[^\w]+", " ", normalize_permit_title(text)).strip()


_OLD_VISIT = re.compile(r"\bb ?211[a-z]?\b")
_VISIT_FORM = re.compile(
    r"\b(?:e? ?voa|visa ?on ?arrival|visa ?kunjungan|(?:tourist|visitor|visit) ?visa)\b"
)
# Presentation, renewal and card wording are independent of the product.
# Remove only complete words. The remaining stem still has to pass the
# complete title tests, including all reference and paperwork checks.
_RENEWAL_NUMBER = rf"(?:(?:ke|no) )?(?!{_DURATION}){_ORDINAL}"
_RENEWAL_TERM = re.compile(
    rf"(?<!\S)(?:{_ORDINAL} {_RENEWAL}|{_RENEWAL} {_RENEWAL_NUMBER}|"
    rf"(?P<plain>{_RENEWAL}(?: of)?))(?!\S)"
)
_CARD_WORD = re.compile(r"(?<!\S)(?:card|stamp|stempel)(?!\S)")
_COPY_WORD = r"(?:photo|foto|copy|scan|scanned|photocopy|fotokopi|salinan)"
_PREFIX = re.compile(rf"^(?:(?P<copy>{_COPY_WORD}(?: of)?)|(?P<version>current|original|new)) ")
_CARD_END = re.compile(
    rf" (?:(?P<copy>{_COPY_WORD})|(?P<version>current|original|new)|(?P<duration>{_DURATION}))$"
)


def _photo_card(text: str) -> bool:
    """A form can be known without either a family code or an index."""
    return bool(
        _classify(text)
        or _OLD_VISIT.search(text)
        or _VISIT_FORM.search(text)
        or re.search(rf"\b{_STAY_UPLOAD}\b", text)
        or (re.search(r"\bvisa\b", text) and code_shaped_tokens(text))
    )


def _card_title(title: str, *, presentation_only: bool = False) -> tuple[str, bool]:
    """Use the same stem across word orders. Only page markers imply a scan."""
    # derive_document_type prepends doc_ to dates and ordinals that start a slot.
    text = re.sub(r"^doc (?=[0-9])", "", _title_words(title))
    page = dated = False
    duration = ""
    seen: set[str] = set()
    while True:
        if not page and (sequence := _FILE_SEQUENCE.search(text)):
            page = True
            text = text[: sequence.start()]
            continue
        if not dated and (stamp := _FILE_DATE.search(text)):
            if presentation_only and stamp[0].startswith((" issue", " reference")):
                break
            dated = True
            text = text[: stamp.start()]
            continue
        if not dated and (stamp := _LEADING_DATE.match(text)):
            dated = True
            text = text[stamp.end() :]
            continue
        end = _CARD_END.search(text)
        if end and end["duration"] and not duration:
            duration = end[0]
            text = text[: end.start()]
            continue
        prefix = _PREFIX.match(text)
        # "Scan copy of VOA" has two distinct presentation words.
        if prefix and (word := prefix[0].partition(" ")[0]) not in seen:
            seen.add(word)
            text = text[prefix.end() :]
            continue
        if end and not end["duration"] and (word := end[0].strip()) not in seen:
            seen.add(word)
            text = text[: end.start()]
            continue
        # An exit, service or published invitation must remain complete.
        # Never turn "exit card permit only" or "renewal EPO" into an exit.
        if presentation_only:
            if "card" not in seen and (edge := re.search(r"^card | card$", text)):
                seen.add("card")
                text = text[: edge.start()] + text[edge.end() :]
                continue
            break
        if "card" not in seen and (card := _CARD_WORD.search(text)):
            seen.add("card")
            text = (text[: card.start()].rstrip() + " " + text[card.end() :].lstrip()).strip()
            continue
        # A slot may say "Perpanjangan ITK D12" or put an ordinal
        # after the card. Never consume an index as an ordinal.
        if "renewal" not in seen and (renewal := _RENEWAL_TERM.search(text)):
            seen.add("renewal")
            text = (text[: renewal.start()].rstrip() + " " + text[renewal.end() :].lstrip()).strip()
            # Perpanjangan ITK D12 ke-2 puts the ordinal after the form.
            # Leave a complete reference (including B 211) intact.
            if renewal["plain"] and not _FORM_TITLE.fullmatch(text):
                text = re.sub(rf" {_RENEWAL_NUMBER}$", "", text)
            continue
        break
    return text + duration, page


def _form_match(title: str) -> re.Match[str] | None:
    text, _ = _card_title(title)
    # Older grants spell out their purpose between code and duration.
    text = re.sub(r"^(e ?visa d12) multiple pre investment(?= |$)", r"\1", text)
    return _FORM_TITLE.fullmatch(text)


def _reader_form(title: str) -> bool:
    return _form_match(title) is not None


def _absent(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _legacy_title(
    title: str, reading: Any, fields: Mapping[str, Any], catalogue: Mapping[str, str]
) -> str:
    """A historical scan can end in its own recorded issuer and holder."""
    if not (
        isinstance(reading, dict)
        and isinstance(reading.get("auto_triggered"), bool)
        and _reader_text(reading.get("extracted_at"))
        and _reader_text(fields.get("visa_number"))
        and _absent(fields.get("permit_kind"))
        and _absent(fields.get("visa_index"))
    ):
        return title
    holder = _title_words(_reader_text(fields.get("full_name")))
    issuer = _title_words(_reader_text(fields.get("sponsor")))
    text = _title_words(title).removesuffix(" pdf")
    if not holder or not text.endswith(" " + holder):
        return title
    stem = text.removesuffix(" " + holder)
    if issuer:
        stem = stem.removesuffix(" " + issuer)
    if stem and (
        _reader_form(stem)
        or _service_code(stem, catalogue)
        or _STAMP.fullmatch(stem)
        or neutral_permit_title(stem)
        or is_exit_permit(stem)
        or stem in _HISTORICAL_TITLES
        or _selected_product(stem, _extract_index(stem, catalogue), catalogue)
    ):
        return stem
    return title


# Description-only titles can identify a family. Several products share
# the same name so only a separate index can identify a product.
_HISTORICAL_TITLES = frozenset(
    _title_words(name) for names in HISTORICAL_NAMES.values() for name in names
) | frozenset(_title_words(_family_label(family)) for family in _FAMILY_LABEL)
_SHORT_NAMES = {
    "C1": {"tourism", "tourist"},
    "D12": {"pre investment", "pre investment multiple entry"},
    "E28A": {"investor"},
    "E31A": {"spouse"},
    "E33G": {"remote worker"},
}


def _matches_name(title: str, code: str, catalogue: Mapping[str, str]) -> bool:
    """Compare complete spellings on both sides of the same catalogue key."""
    words = _title_words(_strip_catalogue_prefix(title, code))
    if not words:
        return False
    current = _strip_catalogue_prefix(catalogue.get(code) or "", code)
    for name in (current, *HISTORICAL_NAMES.get(code, ())):
        if words in {_title_words(name), _title_words(name.partition("(")[0])}:
            return True
    return False


def _selected_product(
    title: str,
    index: tuple[str, str | None] | None,
    catalogue: Mapping[str, str],
) -> bool:
    """An explicit selection. A free-form mention alone is insufficient."""
    if not index:
        return False
    code, stay = index
    words, _ = _card_title(title)
    # A duration can belong to the registered name, e.g. 1 Tahun.
    if not _matches_name(words, code, catalogue):
        words = re.sub(rf" {_DURATION}$", "", words)
    head, _, tail = words.partition(" ")
    if stay and head.upper() == code and tail.split(" ", 1)[0].upper() == stay:
        head += stay.lower()
        tail = tail.partition(" ")[2]
    reference = (code + (stay or "")).lower()
    if head != reference:
        # The product can be printed after the description, or the
        # official catalogue spelling itself can include the code.
        if not words.endswith(" " + reference):
            return _matches_name(words, code, catalogue)
        head, tail = reference, words.removesuffix(" " + reference)
    if catalogue and head.upper() not in catalogue and catalogue_index(head, catalogue) != index:
        # A recorded standalone key can outlive its catalogue listing.
        # No such fallback applies to a print, free text or an unbound suffix.
        return not stay and words == reference
    if not tail or tail in {"visa", "card"} or _matches_name(tail, code, catalogue):
        return True
    name = _strip_catalogue_prefix(catalogue.get(code) or "", code)
    short = _title_words(name.partition("(")[0])
    description = tail.removesuffix(" visa")
    return description in {short.removesuffix(" visa"), short.removesuffix(" kitas")} or (
        description in _SHORT_NAMES.get(code, set())
    )


def _visit_conflict(
    text: str, fields: Mapping[str, Any], caption: str, candidate: str, catalogue: Mapping[str, str]
) -> bool:
    """A specific visit without a current key cannot become a residence card."""
    historic = _OLD_VISIT.search(text)
    if not historic and not _VISIT_FORM.search(text):
        return False
    if candidate in _READER_FAMILY:
        if candidate not in {"itk", "evisa"}:
            return True
    elif _classify(caption) in {FAMILY_MERP, FAMILY_KITAS, FAMILY_KITAP}:
        return True
    return bool(
        historic and (not _absent(fields.get("visa_index")) or _extract_index(caption, catalogue))
    )


def _own_service_read(
    service: str, fields: Mapping[str, Any], caption: str, catalogue: Mapping[str, str]
) -> bool:
    if not (_absent(fields.get("permit_kind")) and _absent(fields.get("visa_index"))):
        return False
    if not caption or _service_code(caption, catalogue) == service:
        return True
    return service != "BRIDGING" and _title_words(caption) in {
        "kitap",
        "itap",
        "permanent stay permit",
        "izin tinggal tetap",
    }


def _supporting(title: str, service: str | None, named_product: bool) -> bool:
    # "Foto KITAS" can be the card itself. "Photo E28A" alone is
    # supporting material and has no family to authenticate its role.
    text = normalize_permit_title(title).strip()
    if re.search(r"\bfamily card\b", text) and not re.search(
        r"\b(?:k?ita[ps]|itk|visa)\b.*\bfamily card\b", text
    ):
        return True
    # Two older published Second Home names end in Government Invitation.
    if re.search(r"\binvitation\b", text):
        stem, _ = _card_title(title, presentation_only=True)
        if not any(
            stem in {name, f"{code} {name}", f"{name} {code}"}
            for code, name in (
                ("e33a", "second home visa tenaga ahli government invitation"),
                ("e33c", "second home visa world figure government invitation"),
            )
        ):
            return True
    return (
        (
            bool(re.search(r"\b(?:photo|foto)\b", text))
            and not (service or named_product or _photo_card(text) or is_exit_permit(text))
        )
        or non_permit_attachment(title)
        or is_passport_filename(title)
        or bool(_SUPPORTING_TITLE.search(text))
    )


def _reader_text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


_EXIT_WORD = r"(?:epo|exit permit only)"
_EXIT_TITLE = re.compile(r"\b(?:epo(?: exit permit only)?|exit permit only(?: epo)?)\b")
_EXIT_DETAILS = re.compile(rf"{_CARD}(?: {_REFERENCE})?|{_REFERENCE}(?: {_CARD})?")


def is_exit_permit(title: str) -> bool:
    """An exit can supersede an entire stay. Mere mention is insufficient."""
    text, _ = _card_title(title, presentation_only=True)
    marker = _EXIT_TITLE.search(text)
    if not marker:
        return False
    details = (text[: marker.start()] + text[marker.end() :].lstrip()).strip()
    return not details or bool(_EXIT_DETAILS.fullmatch(details))


@dataclass(frozen=True)
class PermitEvidence:
    """Only these values may affect a profile or a reminder. Raw OCR stays private."""

    label: PermitLabel | None = None
    settled_kind: str | None = None
    visa_type: str = ""
    printed_index: str = ""
    attachment: bool = False
    exit_permit: bool = False
    legacy_title: str = ""


def resolve_permit_label(
    document_type: str | None,
    ocr_extracted_data: Any | None,
    catalogue: Mapping[str, str] | None = None,
) -> PermitLabel | None:
    """Resolve a precise permit label for one document.

    `catalogue` is an UPPER `code` -> official `name` mapping from the
    `visa_types` table (caller's single query per request); `None` still
    parses an index (code-only labels, never a DB round-trip here).

    Returns `None` when neither a family keyword nor a visa index can be
    derived from either `document_type` or the OCR `visa_type` text — the
    caller keeps showing whatever text it showed before (never invent one).

    `ocr_extracted_data` is a JSONB column round-tripped through
    `from_jsonb()` — always a dict in practice, but a malformed write
    upstream could leave it (or its `raw_response` key) as a list/str/etc.
    Treated as "no OCR" rather than raised: a bad JSONB value on ONE
    document must never break the whole client profile.
    """
    return resolve_permit_evidence(document_type, ocr_extracted_data, catalogue).label


def resolve_permit_evidence(
    document_type: str | None,
    ocr_extracted_data: Any | None,
    catalogue: Mapping[str, str] | None = None,
) -> PermitEvidence:
    """Resolve the product and the authority to use family-specific fields together."""
    raw = ocr_extracted_data.get("raw_response") if isinstance(ocr_extracted_data, dict) else None
    fields = raw if isinstance(raw, dict) else {}
    caption = _reader_text(fields.get("visa_type"))
    if document_type is not None and not isinstance(document_type, str):
        return PermitEvidence(attachment=True)
    original = _reader_text(document_type)
    dt = _FILE_EXTENSION.sub("", original).strip()
    cat = catalogue or {}
    # A verified surname or issuer can itself contain a paperwork word.
    # Check for supporting material on the authenticated stem below.
    dt = _legacy_title(dt, ocr_extracted_data, fields, cat)
    legacy_title = dt if dt != original else ""
    neutral = neutral_permit_title(dt)
    if neutral:
        caption = _FILE_EXTENSION.sub("", caption).strip()
    source = caption if neutral else dt

    # A note about an exit must neither terminate a stay nor inherit an
    # unrelated reading. This applies equally to a generic bucket's caption.
    token_text = _reader_text(fields.get("visa_index"))
    listed = (
        catalogue_index(token_text, cat)
        if cat
        else _best_candidate(_parse_index_token(_join_index(token_text.upper())), cat)
    )
    service = _service_code(source, cat)
    named = False
    if listed:
        stem, _ = _card_title(source, presentation_only=True)
        key = listed[0]
        if stem not in {"visa", key.lower()}:
            named = _matches_name(stem, key, cat) or (
                stem.endswith(" " + key.lower())
                and _matches_name(stem.rpartition(" ")[0], key, cat)
            )
    if _supporting(source, service, named):
        card = re.fullmatch(r"(e? ?k?itas) (?:imta|rptka)", normalize_permit_title(source))
        if not neutral or not card:
            return PermitEvidence(attachment=True)
        caption = card[1]
        fields = {}
    if is_exit_permit(source):
        return PermitEvidence(exit_permit=True)
    if re.search(rf"\b{_EXIT_WORD}\b", _title_words(source)):
        return PermitEvidence(attachment=True)

    # In a generic slot the caption is the only title. A word about a
    # permit cannot supersede a dated card, even with cached reader fields.
    if neutral and caption and not (service or named):
        words, _ = _card_title(caption)
        if not (
            _reader_form(caption)
            or _STAMP.fullmatch(words)
            or words in _HISTORICAL_TITLES
            or re.fullmatch(_REFERENCE, words)
            or _selected_product(caption, _extract_index(caption, cat), cat)
        ):
            # Legacy OCR can append an unrecognised numeric stamp to a
            # complete card family. Keep the family alone in that case.
            card = re.fullmatch(rf"({_CARD}) (?:vtt )?[0-9]{{1,4}}[a-z]?(?:xx)?", words)
            if not card:
                return PermitEvidence(attachment=True)
            caption = card[1]
            fields = {}

    dt_family = _classify(dt)
    candidate = _reader_text(fields.get("permit_kind")).lower()
    selected = False
    historic = False
    retain_details = bool(service and _own_service_read(service, fields, caption, cat))
    block_fallback = False
    scan_description = False
    title_index = None
    if not (neutral or service):
        title_index = index = _extract_index(dt, cat)
        selected = _selected_product(dt, index, cat)
        if listed and not selected:
            selected = named
            if selected:
                # A registered description can itself cite other products.
                index = listed
        words, page = _card_title(dt)
        reference = bool(
            listed
            and re.fullmatch(_REFERENCE, words)
            and (catalogue_index(words, cat) == listed or words.upper() == listed[1])
        )
        form_match = _form_match(dt)
        form = bool(form_match or _STAMP.fullmatch(words))
        historic = not (form or reference or selected) and words in _HISTORICAL_TITLES
        if not (selected or form or reference or historic):
            resembles = dt_family or index or permit_upload_bucket(dt, filename=True)
            return PermitEvidence(attachment=bool(resembles))

        # A different instrument cannot donate fields to a selected product.
        # A scan description is not an explicit product selection.
        grant = _GRANT_SCAN.match(words)
        if grant and index and 0 < grant.start("grant") < len(index[0]):
            # The last E of E28E Visa belongs to the product.
            grant = None
        scan_description = bool((form and grant) or ((form or selected) and page))
        # A scan description can yield only to a verified print. Treat
        # absent and unreadable tokens differently even when both fail parsing.
        if index and not (scan_description and listed):
            recorded = listed or _extract_index(caption, cat)
            # A base-only print cannot settle a disagreement between two
            # full stay references for that product.
            if index[1] and listed == (index[0], None):
                recorded = _extract_index(caption, cat) or listed
            block_fallback = listed is None and not _absent(fields.get("visa_index"))
            # Two complete stay references for one product still
            # identify different readings. A base alone is only partial.
            if block_fallback or (
                recorded
                and (
                    recorded[0] != index[0]
                    or (recorded[1] and index[1] and recorded[1] != index[1])
                )
            ):
                fields = {}
                candidate = caption = ""
                # C22A is both a key and C2 + 2A. The same ambiguous
                # read cannot erase a separate, complete title selection.
                if (
                    block_fallback
                    and not index[1]
                    and token_text.upper() == index[0]
                    and index[0] in cat
                    and index[0].lower() in words.split()
                ):
                    block_fallback = False
        elif not index and not selected:
            # A form can name just the stay suffix (ITK 2B15).
            suffix = next(filter(None, form_match.groups()), "") if form_match else ""
            conflict = re.fullmatch(_STAY_SUFFIX, suffix) and any(
                ref and ref[1] and ref[1] != suffix.upper()
                for ref in (listed, _extract_index(caption, cat))
            )
            if conflict or _visit_conflict(words, fields, caption, candidate, cat):
                fields = {}
                candidate = caption = ""
        retain_details = selected or bool(form and index)
        if historic:
            # Matching typed products already qualified as selections.
            # An old family alone has no authority over someone else's read.
            recorded = _extract_index(caption, cat)
            retain_details = (
                _absent(fields.get("permit_kind"))
                and _absent(fields.get("visa_index"))
                and (not recorded or _matches_name(dt, recorded[0], cat))
            )

    kind = candidate if candidate in _READER_FAMILY and not (service or historic) else None
    trusted = not (service or historic) and (
        neutral
        or kind is not None
        or dt_family is not None
        or (scan_description and listed is not None)
    )
    token = fields.get("visa_index") if trusted or (neutral and service) else None
    printed = _reader_text(token).upper()
    if not trusted:
        caption = ""
        if not retain_details:
            fields = {}

    family = _READER_FAMILY[kind] if kind else dt_family
    if not kind and neutral and not service:
        family = _classify(caption)
    index = None
    if block_fallback or (token is not None and not isinstance(token, str)):
        # Invalid printed evidence cannot silently use a different product.
        pass
    elif printed:
        index = listed
    elif service:
        family = FAMILY_BRIDGING if service == "BRIDGING" else FAMILY_KITAP
        index = (service, None)
    else:
        index = _extract_index(caption, cat) or title_index
    if title_index and index == (title_index[0], None):
        # A partial print or caption cannot erase the complete title.
        index = title_index
    if family is None and index is None:
        return PermitEvidence(visa_type=caption, printed_index=printed, legacy_title=legacy_title)

    # An index with no family keyword still surfaces as an e-Visa bucket —
    # today's behaviour, kept: most bare-index OCR text ("D12") belongs to
    # the pre-arrival e-Visa family and no other keyword ever fires for it.
    effective_family = family if family is not None else FAMILY_EVISA

    permit_family_label = _family_label(family) if family is not None else None

    if index is not None:
        code, stay = index
        catalogue_name = cat.get(code)
        if catalogue_name:
            name = _strip_catalogue_prefix(catalogue_name, code)
            primary_label = f"{code} — {name}"
        else:
            primary_label = code
        permit_code = code
        permit_stay_index = stay
    else:
        permit_code = _FAMILY_CODE[effective_family]
        primary_label = permit_family_label
        permit_stay_index = None

    label = PermitLabel(
        permit_family=effective_family,
        permit_code=permit_code,
        permit_label=primary_label,
        permit_family_label=permit_family_label,
        permit_stay_index=permit_stay_index,
        permit_number=_reader_text(fields.get("visa_number")) or None,
        permit_sponsor=_reader_text(fields.get("sponsor")) or None,
    )
    return PermitEvidence(label, kind, caption, printed, legacy_title=legacy_title)
