"""CRM display and reminder evidence for one stored permit.

Select a complete stored title first. In a generic slot the verified OCR
caption is the title. Supporting papers never qualify. Treat a printed
reference, kind, number and sponsor as one enrichment. Admit it only if
the explicit forms, products and complete stay suffixes agree. A partial
reference can fill a gap. A visible boundary between product and suffix
is binding even if their concatenation is another catalogue key. A valid
print can identify a scan or refine an unqualified code.

A card owns its product and date. Its translation must agree. A re-entry
qualifier has neither power, even with its own code. The slash in a
product/stay reference belongs to that reference. A visible separator
between whole titles binds each reference to its form. On a flattened
upload key a reference between headings follows the first one. A
50-character key can retain a complete primary heading if the remaining
words identify one allowed role.
Never complete an index, partial acronym or free text.
An Indonesian ordinal qualifies a visit stamp and supplies no index.

On conflict both consumers see the clean title. Neither consumer reopens
the rejected fields. A visit stays distinct from a stamp, an IMK alone
supplies no stay date and only a complete exit permit ends a stay. A
recognized re-entry permit is positive evidence even without a date role.
The portal may fall back on an unread visa, never on a re-entry permit.

No I/O, write authority, change to renewal thresholds or ranking of dates.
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


_CARD_PREFIX = r"(?:(?:working|investor) ?)?(?:e ?)?"
_STAY_FORM = r"(?:electronic ?)?stay ?permit"
_REENTRY = r"(?:multiple ?(?:exit ?)?)?re ?entry"
_REENTRY_FORM = (
    r"erp exit re entry permit|i[zj]in ?masuk ?kembali(?: ?elektronik)?|"
    rf"{_CARD_PREFIX}(?:imk|merp)(?: ?elektronik)?|{_REENTRY}(?: ?permit)?|"
    rf"(?:e|electronic) {_REENTRY} permit"
)
_INDONESIAN_STAY = r"(?:kartu )?i[zj]in tinggal (?:terbatas|tetap|kunjungan)"
_INDONESIAN_VISA = r"visa(?: kunjungan| tinggal (?:terbatas|tetap))? elektronik"
_CARD_FORMS = (
    rf"(?:{_INDONESIAN_STAY}|k?ita[ps]|itk) elektronik|{_INDONESIAN_VISA}|"
    rf"{_CARD_PREFIX}k?itap|(?:electronic ?)?permanent ?stay ?permit|(?:kartu ?)?(?:i[zj]in|visa) ?tinggal ?tetap|"
    rf"{_CARD_PREFIX}k?itas|(?:electronic ?)?limited ?stay ?permit|(?:kartu ?)?(?:i[zj]in|visa) ?tinggal ?terbatas|residence ?permit|"
    rf"{_CARD_PREFIX}itk|(?:electronic ?)?visit ?stay ?permit|i[zj]in ?tinggal ?kunjungan|"
    rf"{_REENTRY_FORM}|(?:e|electronic) residence permit|e (?:permanent|limited|visit) stay permit|"
    r"(?:(?:e|electronic|tourist|telex|family|investor|working|repatriation|visit) ?)?visa|"
    r"(?:e|electronic) ?visa (?:kunjungan|on arrival)|"
    rf"visa ?(?:kunjungan|on ?arrival)|(?:e ?)?voa|telex|{_STAY_FORM}"
)
_NEUTRAL_TITLES = {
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
    return normalize_permit_title(value or "").strip() in _NEUTRAL_TITLES | {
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


def _non_permit_attachment(value: str | None) -> bool:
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


def _is_passport_filename(value: str | None) -> bool:
    """Include the existing PPORT marker, without matching words such as support."""
    return bool(
        re.search(
            r"passport|paspor|(?<![a-z])pport(?=[^a-z]|$|[a-f][0-9])",
            normalize_permit_title(value or ""),
        )
    )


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
_TOKEN_RE = re.compile(r"[A-Z0-9]+(?: 2[A-Z][0-9]{0,2}\b)?")
_SPLIT_INDEX = re.compile(r"([A-E][0-9]{1,2}[A-Z]?|F[14]) (2[A-Z][0-9]{0,2})")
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


def _title_index(token: str, catalogue: Mapping[str, str]) -> tuple[str, str | None] | None:
    # Only a single, fused token needs a tie-breaker.
    if split := _SPLIT_INDEX.fullmatch(token):
        return split[1], split[2]
    candidates = _parse_index_token(token)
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


def _known_shorter_code(front: str, catalogue: Mapping[str, str]) -> bool:
    keys = catalogue or HISTORICAL_NAMES
    return front.upper() not in keys and front[:-1].upper() in keys


def _extract_index(
    text: str, catalogue: Mapping[str, str], form: re.Match[str] | None
) -> tuple[str, str | None] | None:
    # Use the same complete form for recognition and extraction. The
    # family can separate the base from the stay reference on the card.
    if form:
        # D12KITAS is D12 + KITAS, not D12K + ITAS. Keep an
        # actual longer key (E28E) intact when it precedes ITAS.
        front = form["before"] or form["base"]
        if (
            front
            and front.endswith(("e", "k"))
            and _known_shorter_code(front, catalogue)
            and (
                not form.string[len(front) :].startswith(" ")
                or re.search(rf"{front}[-_](?:visa|voa|k?ita[ps]|itk)(?=\b|_)", text, re.IGNORECASE)
            )
        ):
            separated = front[:-1] + " " + form.string[len(front) - 1 :]
            form = _FORM_TITLE.fullmatch(separated) or form
        ref = form["before"] or form["after"] or form["inner"] or form["purpose"]
        if form["base"]:
            ref = f"{form['base']} {form['stay']}"
        if ref:
            return _title_index(ref.upper(), catalogue)
    words, _ = _card_title(text, presentation_only=True)
    if len(code_shaped_tokens(words)) > 1:
        # A notice can cite replacement products before its own key.
        if words in _HISTORICAL_TITLES:
            return None
        name, _, end = words.rpartition(" ")
        if end.upper() in HISTORICAL_NAMES and _matches_name(name, end.upper(), catalogue):
            return end.upper(), None
    for token in _TOKEN_RE.findall(words.upper()):
        best = _title_index(token, catalogue)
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


# Only a complete form title or a registered product can accept a stored reading.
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
    rf"(?:{_CARD_FORMS}|b ?211[a-z]?|visitor ?visa|visit ?stay|visit ?permit|limited ?stay ?visa|"
    rf"electronic ?visa|pre ?entry ?visa|kartu izin tinggal kunjungan|"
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
_STAMP_ORDINAL = re.compile(rf" ke ?[1-9][0-9]{{0,2}}(?=$| {_REFERENCE}$)")
_STAMP_HEADING = re.compile(r"\b(?:e?itk|visit stay|izin tinggal kunjungan)\b")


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
        or re.search(rf"\b{_INDONESIAN_VISA}\b", text)
        or _OLD_VISIT.search(text)
        or _VISIT_FORM.search(text)
        or re.search(rf"\b{_STAY_FORM}\b", text)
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
        neutral_permit_title(stem)
        or _service_code(stem, catalogue)
        or _is_exit_permit(stem)
        or _read_form(stem, catalogue)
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
    words: str,
    index: tuple[str, str | None] | None,
    catalogue: Mapping[str, str],
) -> bool:
    """An explicit selection. A free-form mention alone is insufficient."""
    if not index:
        return False
    code, stay = index
    # A duration can belong to the registered name, e.g. 1 Tahun.
    if not _matches_name(words, code, catalogue):
        words = re.sub(rf" {_DURATION}$", "", words)
    # Match either order against the resolved product. Never look up
    # the concatenation of a separately printed code and suffix.
    for token in (code + stay, f"{code} {stay}") if stay else (code,):
        reference = token.lower()
        if words == reference or words.startswith(reference + " "):
            tail = words[len(reference) :].strip()
            break
        if words.endswith(" " + reference):
            tail = words.removesuffix(" " + reference)
            break
    else:
        return _matches_name(words, code, catalogue)
    if catalogue and code not in catalogue:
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
        if pair := _return_pair(stem, stem, {}):
            stem = pair[0]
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
            and not (service or named_product or _photo_card(text) or _is_exit_permit(text))
        )
        or _non_permit_attachment(title)
        or _is_passport_filename(title)
        or bool(_SUPPORTING_TITLE.search(text))
    )


def _reader_text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


_EXIT_WORD = r"(?:epo|exit permit only)"
_EXIT_TITLE = re.compile(r"\b(?:epo(?: exit permit only)?|exit permit only(?: epo)?)\b")
_EXIT_DETAILS = re.compile(rf"{_CARD}(?: {_REFERENCE})?|{_REFERENCE}(?: {_CARD})?")


def _is_exit_permit(title: str) -> bool:
    """An exit can supersede an entire stay. Mere mention is insufficient."""
    if not _EXIT_TITLE.search(_title_words(title)):
        return False
    text, _ = _card_title(title, presentation_only=True)
    marker = _EXIT_TITLE.search(text)
    if not marker:
        return False
    details = (text[: marker.start()] + text[marker.end() :].lstrip()).strip()
    return not details or bool(_EXIT_DETAILS.fullmatch(details))


_Index = tuple[str, str | None]


def _unambiguous_index(token: str, catalogue: Mapping[str, str]) -> _Index | None:
    """A missing catalogue cannot break a tie between two complete readings."""
    if split := _SPLIT_INDEX.fullmatch(token):
        return (split[1], split[2]) if not catalogue or split[1] in catalogue else None
    if catalogue:
        return catalogue_index(token, catalogue)
    readings = _parse_index_token(_join_index(token))
    return readings[0] if len(readings) == 1 else None


@dataclass(frozen=True)
class PermitEvidence:
    """One admitted reading. Only an authenticated title is available to reminders."""

    label: PermitLabel | None = None
    title: str = ""
    visa_type: str = ""
    settled_kind: str | None = None
    printed_index: str = ""
    service: str | None = None
    attachment: bool = False
    exit_permit: bool = False
    unplaced: bool = False
    unlabelled_details: bool = False

    @property
    def reentry_only(self) -> bool:
        """A companion is removed before labelling. A return left here stands alone."""
        return bool(self.label and self.label["permit_family"] == FAMILY_MERP)


@dataclass(frozen=True)
class _Reentry:
    """A companion's reference is evidence against attributing a print to the card."""

    code: str | None = None
    suffix: str | None = None

    @classmethod
    def read(cls, match: re.Match[str], cat: Mapping[str, str]) -> _Reentry | None:
        before = match["before"]
        # C1EIMK can be C1 + EIMK, just as on its own. Preserve a
        # catalogue product C1E and a visible boundary after that E.
        if (
            before
            and before.endswith("e")
            and match.string.startswith(("imk", "merp"), match.end("before"))
            and _known_shorter_code(before, cat)
        ):
            before = before[:-1]
        original = " ".join(filter(None, (before, match["after"])))
        translated = match.groupdict().get("translated")
        if original and translated:
            # A translation can repeat the reference. Compare the parsed
            # parts so a separate C2 / 2A never agrees with a product C22A.
            first = cls._reference(original, cat)
            if first and first == cls._reference(translated, cat):
                return first
        return cls._reference(" ".join(filter(None, (original, translated))), cat)

    @classmethod
    def _reference(cls, token: str, cat: Mapping[str, str]) -> _Reentry | None:
        if not token:
            return cls()
        if not re.fullmatch(_REFERENCE, token):
            return None
        if re.fullmatch(_STAY_SUFFIX, token):
            return cls(suffix=token.upper())
        return cls(*(_title_index(token.upper(), cat) or (token.upper(), None)))

    def admits(
        self, source: _Form, caption: _Form | None, printed: _Index | None, kind: str | None
    ) -> bool:
        if not (self.code or self.suffix):
            return True
        # A kind describes a family, not which reference was read. A
        # return-only product or suffix cannot authenticate any OCR field.
        observed = printed or (caption.index if caption and kind else None)
        if not observed:
            return False
        base, suffix = observed
        confirmed = source.index and source.index[0] == base
        if not confirmed and (not kind or base == self.code):
            return False
        return not (
            self.code in (None, base)
            and self.suffix
            and self.suffix in (suffix, caption.suffix if caption else None)
            and source.suffix != self.suffix
        )


@dataclass(frozen=True)
class _Form:
    """Identity of one whole title, independent of the cached reader kind."""

    words: str
    index: _Index | None
    suffix: str | None
    description: str
    scan: bool = False
    historical: bool = False
    reentry: _Reentry | None = None

    @property
    def bare_code(self) -> bool:
        return bool(self.index and not self.index[1] and self.words.upper() == self.index[0])

    def independent_index(self, catalogue: Mapping[str, str], *, neutral: bool) -> _Index | None:
        """Recover only a reference established independently of an unreadable print."""
        if not self.index:
            return None
        code, stay = self.index
        if _unambiguous_index(f"{code} {stay}" if stay else code, catalogue) == self.index:
            return self.index
        # A stored selection can say C22A explicitly. Joining C2 + 2A
        # cannot establish that selection. A bare OCR token cannot either.
        if stay or code not in catalogue or code.lower() not in self.words.split():
            return None
        if not neutral:
            return self.index
        # A complete registered name can distinguish the competing products.
        if not self.description or _FORM_TITLE.fullmatch(self.description):
            return None
        named = {
            key
            for key, _ in _parse_index_token(code)
            if key in catalogue
            for name in (
                _strip_catalogue_prefix(catalogue[key] or "", key),
                *HISTORICAL_NAMES.get(key, ()),
            )
            if self.description == _title_words(name)
        }
        return self.index if named == {code} else None

    @property
    def kinds(self) -> frozenset[str]:
        families = permit_families(self.description)
        kinds = {kind for kind, family in _READER_FAMILY.items() if family in families}
        if not re.search(r"\b(?:e(?:lectronic)? ?visa|telex)", self.description):
            kinds.discard("evisa")
        if _OLD_VISIT.search(self.description) or _VISIT_FORM.search(self.description):
            kinds.update(("itk", "evisa"))
        if not kinds and re.search(rf"\b{_STAY_FORM}\b", self.description):
            kinds.update(("itk", "itas", "itap"))
        return frozenset(kinds)


def _registered_name(title: str, printed: _Index | None, cat: Mapping[str, str]) -> bool:
    if not printed:
        return False
    stem, _ = _card_title(title, presentation_only=True)
    code = printed[0]
    return stem not in {"visa", code.lower()} and (
        _matches_name(stem, code, cat)
        or (stem.endswith(" " + code.lower()) and _matches_name(stem.rpartition(" ")[0], code, cat))
    )


_STAY_HEADINGS = {
    name: family
    for family, kind, indonesian, english in (
        (FAMILY_KITAS, "itas", "terbatas", "limited"),
        (FAMILY_KITAP, "itap", "tetap", "permanent"),
        (FAMILY_ITK, "itk", "kunjungan", "visit"),
    )
    for name in (
        kind,
        family,
        f"e {kind}",
        f"e{kind}",
        f"e {family}",
        f"e{family}",
        f"{kind} elektronik",
        f"{family} elektronik",
        f"izin tinggal {indonesian}",
        f"izin tinggal {indonesian} elektronik",
        f"kartu izin tinggal {indonesian}",
        f"kartu izin tinggal {indonesian} elektronik",
        f"{english} stay permit",
        f"e {english} stay permit",
        f"electronic {english} stay permit",
    )
} | {
    "residence permit": FAMILY_KITAS,
    "e residence permit": FAMILY_KITAS,
    "electronic residence permit": FAMILY_KITAS,
    "visa tinggal terbatas": FAMILY_KITAS,
    "visa tinggal terbatas elektronik": FAMILY_KITAS,
    "visa tinggal tetap": FAMILY_KITAP,
    "visa tinggal tetap elektronik": FAMILY_KITAP,
}
_CARD_HEADINGS = _STAY_HEADINGS | dict.fromkeys(
    (
        "electronic visa",
        "visa elektronik",
        "e visa",
        "evisa",
        "visit visa",
        "visitor visa",
        "visa kunjungan",
        "visa kunjungan elektronik",
        "electronic visa kunjungan",
        "visa on arrival",
        "electronic visa on arrival",
        "e visa on arrival",
        "voa",
        "e voa",
        "evoa",
    ),
    FAMILY_EVISA,
)
_RETURN_HEADINGS = {
    prefix + qualifier + name
    for prefix in ("", "e ", "electronic ")
    for qualifier in ("", "multiple ", "multiple exit ")
    for name in ("re entry permit", "reentry permit")
} | {"izin masuk kembali", "izin masuk kembali elektronik", "imk elektronik", "merp elektronik"}
_HEADING_ROLES = _CARD_HEADINGS | dict.fromkeys(_RETURN_HEADINGS, FAMILY_MERP)


def _secondary_headings() -> dict[str, str]:
    """Keep only legal spellings when a 50-character key cuts a return short."""
    # "multiple e..." might continue with "entry visa" as well as "exit re-entry".
    roles = _HEADING_ROLES | {
        "multiple entry visa": FAMILY_EVISA,
        "multipleentry visa": FAMILY_EVISA,
    }
    for heading in _RETURN_HEADINGS:
        first, *rest = heading.split()
        spellings = [first]
        for word in rest:
            spellings = [stem + gap + word for stem in spellings for gap in (" ", "")]
        for name in spellings:
            if re.fullmatch(_REENTRY_FORM, name):
                roles[name] = FAMILY_MERP
    return roles


_SECONDARY_ROLES = _secondary_headings()
_INCOMPLETE_ACRONYMS = {
    name[:i]
    for name in ("itas", "kitas", "itap", "kitap", "itk", "imk", "merp", "voa")
    for i in range(1, len(name))
}
_HEADINGS = "|".join(sorted(_HEADING_ROLES, key=len, reverse=True))
_PRIMARY = re.compile(
    rf"(?:{_REFERENCE} ?)?(?P<heading>{_HEADINGS}|{_FORM})(?: ?{_REFERENCE})?"
    rf"(?: ke ?[1-9][0-9]{{0,2}})?"
)
_RETURN_NAME = rf"(?:{_REENTRY_FORM}|exit re ?entry permit)"
_RETURN_TITLE = rf"{_RETURN_NAME}(?: ?(?P<after>{_REFERENCE}))?"
_RETURN_ONLY = re.compile(
    rf"(?:(?P<before>{_REFERENCE}) ?)?{_RETURN_TITLE}"
    rf"(?: {_RETURN_NAME}(?: ?(?P<translated>{_REFERENCE}))?)?(?: ?{_DURATION})?"
)
_RETURN_LAST = re.compile(rf" (?P<before>{_REFERENCE})?{_RETURN_TITLE}(?: ?{_DURATION})?$")
_RETURN_FIRST = re.compile(rf"^{_RETURN_ONLY.pattern} ")
_RETURN_MENTION = re.compile(_RETURN_NAME)
_REFERENCE_SLASH = re.compile(rf"({_BASE_CODE})\s*/\s*(?={_STAY_SUFFIX}(?![a-z0-9]))")


def _heading_role(heading: str) -> str | None:
    """Only a whole heading matched by the form grammar reaches this lookup."""
    return _HEADING_ROLES.get(heading) or _classify(_consistent_headings(heading) or "")


def _is_primary(words: str, cat: Mapping[str, str]) -> bool:
    """A whole heading or an indexed form, never a bare reference or another return."""
    form = _STAMP_ORDINAL.sub("", words)
    if (
        re.fullmatch(rf"{_REFERENCE}(?: ?{_DURATION})?", form)
        or _OLD_VISIT.fullmatch(form)
        or _RETURN_ONLY.fullmatch(form)
        or _RETURN_FIRST.match(form)
        or _RETURN_LAST.search(form)
        or _is_merp(form)
    ):
        return False
    if _STAMP.fullmatch(form):
        return True
    match = _FORM_TITLE.fullmatch(form)
    index = _extract_index(form, cat, match)
    if not match:
        return _selected_product(form, index, cat)
    if index:
        return True
    stem = re.sub(rf" ?{_DURATION}$", "", form)
    heading = _PRIMARY.fullmatch(stem)
    return _heading_role(heading["heading"] if heading else stem) not in (None, FAMILY_MERP)


def _whole_pair(left: str, right: str, cat: Mapping[str, str]) -> tuple[str, _Reentry] | None:
    for primary, other in ((left, right), (right, left)):
        if match := _RETURN_ONLY.fullmatch(other):
            if (reentry := _Reentry.read(match, cat)) and _is_primary(primary, cat):
                return primary, reentry
    return None


def _return_pair(
    title: str, words: str, cat: Mapping[str, str]
) -> tuple[str, _Reentry | None] | None:
    """Keep single titles intact. Conflicting visible boundaries invalidate the reading."""
    if _RETURN_ONLY.fullmatch(words) or not (
        _RETURN_LAST.search(words) or _RETURN_FIRST.match(words)
    ):
        return words, None
    text = _REFERENCE_SLASH.sub(r"\1 ", normalize_permit_title(title))
    if "/" in text or "+" in text:
        pairs = set()
        for boundary in re.finditer(r"[/+]", text):
            left = _card_title(text[: boundary.start()])[0]
            right = _card_title(text[boundary.end() :])[0]
            if pair := _whole_pair(left, right, cat):
                pairs.add(pair)
        # "ITAS / C1 / IMK" cannot say which form owns C1. Flattening
        # this case again in the ordinary form parser would assign it.
        if len(pairs) > 1:
            return None
        return pairs.pop() if pairs else (words, None)

    # A flattened key keeps a complete middle reference with the first
    # title. A second reference can still be the prefix of the next form.
    for split in reversed(list(re.finditer(" ", words))):
        if pair := _whole_pair(words[: split.start()], words[split.end() :], cat):
            return pair
    return words, None


def _principal_title(
    title: str, words: str, cat: Mapping[str, str]
) -> tuple[str, _Reentry | None] | None:
    """An indexed form can identify a card even if its heading alone cannot."""
    pair = _return_pair(title, words, cat)
    if pair is None or pair[1] is not None:
        return pair

    if "__" in title or not re.fullmatch(r"[a-z][a-z0-9_]{49}", title):
        return words, None
    # derive_document_type can stop on the separator itself. "electronic_re_"
    # rules out "electronic_residence", while "electronic_re" does not.
    boundary = " " if title.endswith("_") else ""
    for split in re.finditer(" ", words):
        primary = words[: split.start()]
        second = words[split.end() :] + boundary
        if second in _INCOMPLETE_ACRONYMS:
            continue
        second = re.sub(r"^ijin(?=m)", "izin", second)
        roles = {role for name, role in _SECONDARY_ROLES.items() if name.startswith(second)}
        if len(roles) != 1:
            continue
        if roles == {FAMILY_MERP}:
            if _is_primary(primary, cat):
                return primary, _Reentry()
            # The cut may be in the translation of a complete return.
            # Keep its own reference out of the card's reader fields.
            if first := _RETURN_LAST.search(primary):
                card = primary[: first.start()]
                if _is_primary(card, cat) and (reentry := _Reentry.read(first, cat)):
                    return card, reentry
        if (match := _PRIMARY.fullmatch(primary)) and _heading_role(match["heading"]) in roles:
            return primary, None
    return words, None


def _consistent_headings(description: str) -> str | None:
    """Compare only complete forms, after separating their reference."""
    # Older compact spellings (LimitedStay Permit) are part of the form
    # grammar. Their family must count even beside another heading.
    description = re.sub(r"(limited|permanent|visit) ?stay ?permit", r"\1 stay permit", description)
    description = re.sub(
        r"i[zj]in ?tinggal ?(terbatas|tetap|kunjungan)", r"izin tinggal \1", description
    )
    description = description.replace("visa kunjungan elektronik", "electronic visa kunjungan")
    description = description.replace("visa elektronik", "electronic visa")
    families = permit_families(description)
    # A re-entry permit can accompany a stay. Two different stay families
    # cannot describe one permit, nor can a visa translate a stay heading.
    if len(families & {FAMILY_KITAS, FAMILY_KITAP, FAMILY_ITK}) > 1:
        return None
    indonesian = "elektronik" in description or "izin tinggal" in description
    if (indonesian or families & {FAMILY_KITAS, FAMILY_KITAP}) and (
        FAMILY_EVISA in families
        or _VISIT_FORM.search(description)
        or (indonesian and _OLD_VISIT.search(description))
        or re.search(r"\b(?:multiple|single) entry visa\b", description)
    ):
        return None
    return description


def _read_form(title: str, cat: Mapping[str, str], named: bool = False) -> _Form | None:
    words, page = _card_title(title)
    pair = _principal_title(title, words, cat)
    if pair is None:
        return None
    principal, reentry = pair
    if principal != words:
        # A reference on the supplement is outside the card's evidence.
        title = words = principal
    ordinal = _STAMP_ORDINAL.search(words)
    if ordinal:
        words = words[: ordinal.start()] + words[ordinal.end() :]
    # Older grants spell out their purpose between code and duration.
    form_words = re.sub(r"^(e ?visa d12) multiple pre investment(?= |$)", r"\1", words)
    match = _FORM_TITLE.fullmatch(form_words)
    index = _extract_index(title, cat, match)
    if standalone := _RETURN_ONLY.fullmatch(words):
        # Preserve the family proved by the *whole* grammar. A later
        # keyword pass cannot recover every compact form or translation.
        reference = _Reentry.read(standalone, cat)
        if reference is None:
            return None
        if not match and reference.code and _parse_index_token(reference.code):
            index = reference.code, reference.suffix
        return _Form(words, index, reference.suffix, FAMILY_MERP, scan=page)
    selected = named or _selected_product(words, index, cat)
    form = bool(match or _STAMP.fullmatch(words))
    reference = re.fullmatch(_REFERENCE, words)
    historical = not (selected or form or reference) and words in _HISTORICAL_TITLES
    if not (selected or form or reference or historical):
        return None

    # A stay suffix can appear alone, before or after a form, or on its
    # other side. Preserve it until all three references have been compared.
    suffix = index[1] if index else None
    if not suffix:
        token = next(filter(None, match.groups()), "") if match else words
        if re.fullmatch(_STAY_SUFFIX, token):
            suffix = token.upper()
    grant = _GRANT_SCAN.match(words)
    if grant and index and 0 < grant.start("grant") < len(index[0]):
        grant = None  # The trailing E in E28E Visa belongs to its index.
    scan = bool((form and grant) or ((form or selected) and page))
    # Derive form markers after separating a fused reference (E28AIMK,
    # IMKE28A). Otherwise a re-entry permit can appear to be a stay.
    description = words
    if index:
        description = description.replace(index[0].lower(), " ", 1)
    if suffix:
        description = description.replace(suffix.lower(), " ", 1)
    if selected or historical:
        # E31 family products can cite somebody else's permit in the name.
        description = re.sub(r"\b(?:pemegang itas itap|itas itap holder)\b", "", description)
    if match:
        headings = _consistent_headings(description)
        if headings is None:
            return None
        description = headings
    if ordinal and not (match and _STAMP_HEADING.search(description)):
        return None
    return _Form(
        words,
        index,
        suffix,
        normalize_permit_title(description).strip(),
        scan,
        historical,
        reentry,
    )


def _compatible(
    source: _Form,
    caption: _Form | None,
    printed: _Index | None,
    kind: str | None,
    *,
    neutral: bool,
) -> bool:
    """All binding claims must agree. No successful pair can hide a third claim."""
    forms = (source, caption) if caption else (source,)
    allowed = [kinds for f in forms if (kinds := f.kinds)]
    if kind:
        allowed.append(frozenset({kind}))
    companions = [f.reentry for f in forms if f.reentry]
    if any("imk" in kinds for kinds in allowed):
        # A plain index can belong to a return. A named visa with the
        # same index cannot be reclassified by a cached return kind.
        if companions or any(f.index and f.description and not f.kinds for f in forms):
            return False
    if not all(item.admits(source, caption, printed, kind) for item in companions):
        return False
    # Older grant/page records may cite the original visit in an untyped
    # caption. That caption cannot overrule the print on the scanned card.
    legacy_visit = (
        not companions
        and source.scan
        and printed
        and not kind
        and caption
        and _VISIT_FORM.search(caption.words)
    )
    if allowed and not legacy_visit and not frozenset.intersection(*allowed):
        return False

    if any(_OLD_VISIT.search(f.words) for f in forms) and (printed or any(f.index for f in forms)):
        return False

    # A print identifies the product on a grant/page description. A
    # generic bucket's bare code also yields to its valid printed index.
    print_priority = printed and not companions and (source.scan or (neutral and source.bare_code))
    bases = set()
    if source.index and (source.suffix or not print_priority):
        bases.add(source.index[0])
    if caption and caption.index and (caption.suffix or not legacy_visit):
        bases.add(caption.index[0])
    suffixes = {f.suffix for f in forms if f.suffix}
    if printed:
        bases.add(printed[0])
        if printed[1]:
            suffixes.add(printed[1])
    return len(bases) <= 1 and len(suffixes) <= 1


def _merge_reference(source: _Form, caption: _Form | None, printed: _Index | None) -> _Index | None:
    """After agreement a base and suffix can come from different sources."""
    index = printed or source.index or (caption.index if caption else None)
    if not index:
        return None
    return index[0], index[1] or source.suffix or (caption.suffix if caption else None)


def _label(
    family: str | None, index: _Index | None, fields: Mapping[str, Any], cat: Mapping[str, str]
) -> PermitLabel | None:
    if not (family or index):
        return None
    effective = family or FAMILY_EVISA
    family_label = _family_label(family) if family else None
    code, suffix = index or (_FAMILY_CODE[effective], None)
    name = _strip_catalogue_prefix(cat.get(code) or "", code) if index else ""
    return PermitLabel(
        permit_family=effective,
        permit_code=code,
        permit_label=(f"{code} — {name}" if name else code) if index else _family_label(effective),
        permit_family_label=family_label,
        permit_stay_index=suffix,
        permit_number=_reader_text(fields.get("visa_number")) or None,
        permit_sponsor=_reader_text(fields.get("sponsor")) or None,
    )


def resolve_permit_label(
    document_type: str | None,
    ocr_extracted_data: Any | None,
    catalogue: Mapping[str, str] | None = None,
) -> PermitLabel | None:
    """Display the catalogue label when possible, falling back to a code or family."""
    return resolve_permit_evidence(document_type, ocr_extracted_data, catalogue).label


def resolve_permit_evidence(
    document_type: str | None,
    ocr_extracted_data: Any | None,
    catalogue: Mapping[str, str] | None = None,
) -> PermitEvidence:
    """Resolve the authoritative form before testing optional OCR enrichment."""
    if document_type is not None and not isinstance(document_type, str):
        return PermitEvidence(attachment=True)
    cat = catalogue or {}
    raw = ocr_extracted_data.get("raw_response") if isinstance(ocr_extracted_data, dict) else None
    fields = raw if isinstance(raw, dict) else {}
    if fields.get("visa_type") is not None and not isinstance(fields["visa_type"], str):
        fields = {}
    stored = _FILE_EXTENSION.sub("", _reader_text(document_type)).strip()
    title = _legacy_title(stored, ocr_extracted_data, fields, cat)
    caption = _FILE_EXTENSION.sub("", _reader_text(fields.get("visa_type"))).strip()
    neutral = neutral_permit_title(title)
    text = caption if neutral else title

    # Legacy numeric noise and employment paperwork quoted beside a card
    # attest only its family. They never authorize borrowing cached details.
    if neutral:
        words = _title_words(text)
        card = re.fullmatch(rf"({_CARD}) (?:vtt )?[0-9]{{1,4}}[a-z]?(?:xx)?", words)
        card = card or re.fullmatch(r"(e? ?k?itas) (?:imta|rptka)", words)
        if card and not _FORM_TITLE.fullmatch(words):
            text, fields = card[1], {}

    token = fields.get("visa_index")
    printed_text = _reader_text(token).upper()
    printed = _unambiguous_index(printed_text, cat)
    if not text and not printed:
        # A cached kind by itself has no document to describe.
        return PermitEvidence(title=title)
    service = _service_code(text, cat)
    named = _registered_name(text, printed, cat)
    if _supporting(text, service, named):
        return PermitEvidence(attachment=True)
    if _is_exit_permit(text):
        return PermitEvidence(exit_permit=True)
    if re.search(rf"\b{_EXIT_WORD}\b", _title_words(text)):
        return PermitEvidence(attachment=True)
    if service:
        details = fields if _own_service_read(service, fields, caption, cat) else {}
        family = FAMILY_BRIDGING if service == "BRIDGING" else FAMILY_KITAP
        # The neutral slot can display a printed product without assigning
        # that product's reminder role to the service.
        index = printed if neutral and printed else (service, None)
        return PermitEvidence(label=_label(family, index, details, cat), service=service)

    source = _read_form(text, cat, named) if text else _Form("", None, None, "")
    if not source:
        # A generic "visa" may have an unplaced caption such as MULTIPLE
        # ENTRY. A rejected permit claim cannot be retried as an unread visa.
        words = _title_words(text)
        unplaced = neutral and not (
            _photo_card(words) or _RETURN_MENTION.search(words) or code_shaped_tokens(words)
        )
        return PermitEvidence(attachment=True, unplaced=unplaced)
    family = _classify(source.description)
    if family == FAMILY_EVISA and "evisa" not in source.kinds:
        family = None

    def decision(
        index: _Index | None,
        admitted: Mapping[str, Any] | None = None,
        kind: str | None = None,
    ) -> PermitEvidence:
        label = _label(_READER_FAMILY[kind] if kind else family, index, admitted or {}, cat)
        return PermitEvidence(
            label=label,
            # A visit such as VOA can admit details without a catalogue label.
            unlabelled_details=bool(
                not label and admitted and (admitted.get("visa_number") or admitted.get("sponsor"))
            ),
            title=source.description if not neutral else (title if not text else ""),
            visa_type=source.description if neutral else "",
            settled_kind=kind,
            printed_index=printed_text if admitted and printed else "",
        )

    if not _absent(token) and not printed:
        return decision(source.independent_index(cat, neutral=neutral))

    kind = _reader_text(fields.get("permit_kind")).lower()
    kind = kind if kind in _READER_FAMILY else None
    other = None
    if not neutral and caption:
        other = _read_form(caption, cat, _registered_name(caption, printed, cat))
        if not other or _supporting(caption, None, False):
            return decision(source.index)
    # A verified old filename can be an e-visa stored with the generic
    # "Visit Stay Permit" caption. It carries no printed kind or reference.
    if title != stored and other and other.words == "visit stay permit" and source.scan:
        other = None
    if not _compatible(source, other, printed, kind, neutral=neutral):
        return decision(source.index)
    if source.historical:
        # A description can be shared by several products. Only a
        # matching catalogue selection would have qualified as named.
        same = not other or not other.index or _matches_name(text, other.index[0], cat)
        details = fields if same and not (kind or printed) else {}
        return decision(source.index, details)

    # A bare key or legacy product name alone identifies a product.
    # A form, a verified kind or a printed scan may refine its reference.
    if not (neutral or kind or family or (source.scan and printed)):
        return decision(source.index, fields if source.index or not printed else {})
    return decision(_merge_reference(source, other, printed), fields, kind)
