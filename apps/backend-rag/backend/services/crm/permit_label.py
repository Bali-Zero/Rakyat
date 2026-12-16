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

# document_type values too generic to carry their own signal — for these we
# trust the OCR-extracted `visa_type` text over the stored column.
_GENERIC_DOCUMENT_TYPES = {
    "visa",
    "misc_document",
    "other",
    "document",
    "immigration_document",
    "visa_kunjungan",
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


# Filenames can mention an index as a paper size, attachment or invoice line.
# A mention on such a file cannot turn it into a permit.
_OTHER_FILE = re.compile(
    r"receipt|invoice|payment|application|request|sponsor|letter|pembayaran|tagihan|"
    r"kuitansi|kwitansi|permohonan|(^|[^a-z])(npwp|nib|akta|oss|berusaha|spt|lkpm|pph|"
    r"ppn|pajak|bpjs|ktp|id card|imta|rptka|sktt|tax id|bukti (potong|bayar)|"
    r"company profile|profil(e)? (pt|perseroan|perusahaan)|kemenkumham|menkumham|"
    r"deed|surat|billing)([^a-z]|$)"
)


def non_permit_attachment(value: str | None) -> bool:
    """A document-specific tax, company, receipt or letter marker outweighs a bare code."""
    text = normalize_permit_title(value or "")
    # Some catalogue Investor Visa titles describe company establishment.
    if re.search(r"(^|[^a-z])(pendirian|perubahan)([^a-z]|$)", text) and not re.search(
        r"(^|[^a-z])investor ?visa([^a-z]|$)", text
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
    for token in _TOKEN_RE.findall(text.upper()):
        best = _best_candidate(_parse_index_token(token), catalogue)
        if best:
            return best
    return None


_CODE_PREFIX_RE_CACHE: dict[str, re.Pattern[str]] = {}


def _strip_catalogue_prefix(name: str, code: str) -> str:
    """Strip a leading "{code} - "/"{code} – "/"{code} — " from a catalogue
    name — most rows repeat the code that way, a minority (e.g. E28D) don't."""
    pattern = _CODE_PREFIX_RE_CACHE.get(code)
    if pattern is None:
        pattern = re.compile(r"^" + re.escape(code) + r"\s*[-–—]\s*")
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
    r"\b(?:alamat|address|itinerary|flight|boarding pass|ticket|photo|foto|insurance|"
    r"bank statement|booking|tax|proof of|company documents?)\b|^company(?:$| [a-f]\d)"
)


def _service_code(title: str) -> str | None:
    if normalize_permit_title(title) == "bridging visa":
        return "BRIDGING"
    return title.upper() if title.upper() in _SERVICES else None


def _reader_text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def is_exit_permit(title: str) -> bool:
    return bool(re.search(r"\bepo\b|exit permit only", normalize_permit_title(title)))


@dataclass(frozen=True)
class PermitEvidence:
    """Only these values may affect a profile or a reminder. Raw OCR stays private."""

    label: PermitLabel | None = None
    settled_kind: str | None = None
    visa_type: str = ""
    printed_index: str = ""
    attachment: bool = False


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
    if not isinstance(ocr_extracted_data, dict):
        ocr_extracted_data = None
    raw_response = (ocr_extracted_data or {}).get("raw_response")
    if not isinstance(raw_response, dict):
        raw_response = {}
    ocr_visa_type = _reader_text(raw_response.get("visa_type"))
    dt = str(document_type or "").strip()
    dt_probe = dt.replace("_", " ")
    dt_norm = dt.strip().lower()
    cat = catalogue or {}

    title = normalize_permit_title(dt).strip()
    if (
        non_permit_attachment(title)
        or is_passport_filename(title)
        or _SUPPORTING_TITLE.search(title)
    ):
        return PermitEvidence(attachment=True)
    if is_exit_permit(title):
        return PermitEvidence()
    generic = dt_norm in _GENERIC_DOCUMENT_TYPES
    if generic and is_exit_permit(ocr_visa_type):
        return PermitEvidence(visa_type=ocr_visa_type)

    # A service selection is display evidence only. A specific document
    # never borrows a reader kind from an unrelated or stale OCR response.
    service = _service_code(dt)
    selected = (
        generic
        and _service_code(ocr_visa_type)
        and not _reader_text(raw_response.get("visa_index"))
    )
    kind: str | None = _reader_text(raw_response.get("permit_kind")).lower()
    if (
        kind not in _READER_FAMILY
        or service
        or selected
        or not (generic or title in NEUTRAL_UPLOAD_TYPES or permit_upload_bucket(title))
    ):
        kind = None
    is_generic = generic or kind is not None
    dt_family = _classify(dt_probe)
    trust_ocr = not service and (is_generic or dt_family is not None)
    if not trust_ocr:
        ocr_visa_type = ""

    if is_generic:
        family = _classify(ocr_visa_type) or dt_family
    else:
        family = dt_family

    if trust_ocr:
        index = _extract_index(ocr_visa_type, cat) or _extract_index(dt_probe, cat)
    else:
        index = _extract_index(dt_probe, cat)

    # A generic upload can contain a stay permit, an entry visa or a separate IMK.
    # Preserve its printed family even when the visa_type is just a catalogue code.
    printed = ""
    if trust_ocr:
        if kind:
            family = _READER_FAMILY[kind]
        token = raw_response.get("visa_index")
        printed = _reader_text(token).upper()
        if token is not None and not isinstance(token, str):
            index = None
        elif printed:
            index = (
                catalogue_index(printed, cat)
                if cat
                else _best_candidate(_parse_index_token(_join_index(printed)), cat)
            )

    # Four catalogue entries have service names rather than a printed
    # immigration index. Preserve an explicit selection for display only.
    # Keep them outside catalogue_index and the worker's proof grammar.
    named = _service_code(ocr_visa_type) if is_generic and ocr_visa_type else service
    if not kind and not printed and index is None and named and cat.get(named):
        index = (named, None)
        if named == "BRIDGING":
            family = FAMILY_BRIDGING
    if family is None and index is None:
        return PermitEvidence(visa_type=ocr_visa_type, printed_index=printed)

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

    permit_number = _reader_text(raw_response.get("visa_number")) if trust_ocr else ""
    permit_sponsor = _reader_text(raw_response.get("sponsor")) if trust_ocr else ""

    label = PermitLabel(
        permit_family=effective_family,
        permit_code=permit_code,
        permit_label=primary_label,
        permit_family_label=permit_family_label,
        permit_stay_index=permit_stay_index,
        permit_number=permit_number or None,
        permit_sponsor=permit_sponsor or None,
    )
    return PermitEvidence(label, kind, ocr_visa_type, printed)
