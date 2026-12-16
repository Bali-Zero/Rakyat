"""Write consent comes from full evidence. Display keywords never authorize an edit."""

from __future__ import annotations

import re
from collections.abc import Mapping
from enum import Enum
from functools import lru_cache

from backend.services.crm.permit_label import (
    NEUTRAL_UPLOAD_TYPES,
    catalogue_index,
    code_shaped_tokens,
    is_passport_filename,
    non_permit_attachment,
    normalize_permit_title,
    permit_upload_bucket,
)


class LaterRecord(Enum):
    UNRELATED = "unrelated"
    ENTRY_OR_REENTRY = "entry_or_reentry"
    KEEP_SUMMARY = "keep_summary"


_NEUTRAL = {
    "other",
    "document",
    "misc document",
    "unknown",
    "misc",
    "uncategorized",
    "profile document",
    "family document",
}
_GENERIC = {"visa", "immigration document"}
_CARD_TITLE = {
    "itk": r"e?itk|(?:electronic )?visit stay permit|izin tinggal kunjungan",
    "itas": (
        r"(?:investor |working )?e?k?itas|(?:electronic )?limited stay permit|"
        r"(?:kartu )?(?:izin|visa) tinggal terbatas|residence permit"
    ),
    "itap": (
        r"e?k?itap|(?:electronic )?permanent stay permit|"
        r"(?:kartu )?(?:izin|visa) tinggal tetap"
    ),
}
_DURATION = r"(?: ?[0-9]{1,4} ?(?:days?|months?|years?|hari|bulan|tahun)(?: arrival)?)?"
_ENTRY = r"evisa|(?:electronic|telex) ?visa"
_REENTRY = (
    r"e?(?:imk|merp)|(?:multiple ?(?:exit ?)?)?re ?entry(?: ?permit)?|"
    r"izin ?masuk ?kembali"
)
_BASE = r"(?:[a-e][0-9]{1,2}[a-z]?|f[14])"
_SUFFIX = r"2[a-z][0-9]{0,2}"
_INDEX = rf"{_BASE}(?: ?{_SUFFIX})?"
_VISIT = r"visa ?kunjungan|e?voa|visa ?on ?arrival|tourist ?visa|visit ?visa"


_ELECTRONIC_FAMILY = r"visa|itk|k?itas|k?itap|imk|merp|voa"


def _title(value: str) -> str:
    title = re.sub(r"[\s/()·,:.|]+", " ", normalize_permit_title(value)).strip()
    # Only a standalone 'e' can qualify a separated family. The final
    # letter of an index stays attached, including on unfamiliar products.
    return re.sub(rf"(?<!\S)e (?={_ELECTRONIC_FAMILY})", "e", title)


def _fused_entry(title: str, catalogue: Mapping[str, str]) -> bool:
    # "E28E Visa" contains a single indivisible E28E. "E28EVisa" also
    # admits E28 + eVisa. A space *before* the e makes that reading explicit.
    match = re.match(r"^([a-e][0-9]{1,2}|f[14])evisa", title)
    return bool(
        match and (match[1].upper() not in catalogue or match[1].upper() + "E" in catalogue)
    )


def _official_names(code: str, catalogue: Mapping[str, str]) -> set[str]:
    name = catalogue.get(code) or ""
    return {_title(name), _title(name.partition("(")[0])} - {""}


def document_agrees(
    label: str | None, kind: str, printed: tuple[str, str | None], catalogue: Mapping[str, str]
) -> bool:
    """An empty bucket, a matching product or one complete compatible document title."""
    if not label or not label.strip():
        return True
    code, suffix = printed
    title = _title(label)
    if not title or len(title) > 256:
        return False
    if title in _NEUTRAL | _GENERIC:
        return True
    if any(
        not any(base == code and ext in (None, suffix) for base, ext in parses)
        for parses in code_shaped_tokens(title)
    ):
        return False
    if _fused_entry(title, catalogue):
        return False
    # With no separator, do not borrow the last letter of an existing
    # longer product to authorize a different product (E28EITAS vs E28).
    if code + "E" in catalogue and re.match(
        rf"{re.escape(code.lower())}e(?:{_ELECTRONIC_FAMILY})", title
    ):
        return False
    if title in _official_names(code, catalogue):
        # A catalogue name can include a specific residence family. Product
        # equality cannot erase a contradiction with the actual document.
        return not any(
            family != kind and re.search(rf"\b(?:{pattern})\b", title)
            for family, pattern in {**_CARD_TITLE, "imk": _REENTRY, "evisa": _ENTRY}.items()
        )
    if kind in _CARD_TITLE:
        family = re.sub(r" (?!\?)", " ?", _CARD_TITLE[kind]) + r"|stay ?permit"
    else:
        family = _ENTRY if kind == "evisa" else _REENTRY
    if kind in {"itk", "evisa"}:
        family += "|" + _VISIT
    description = rf"(?:visa|{family}){_DURATION}"
    # The base and suffix may flank the family. No component is repeatable.
    base = re.escape(code.lower())
    index = base
    if suffix:
        tail = re.escape(suffix.lower())
        index = rf"(?:{base}(?: ?{tail})?|{tail})"
        if re.fullmatch(rf"{base} ?{description} ?{tail}", title):
            return True
    return bool(re.fullmatch(rf"{index}|{description}(?: ?{index})?|{index} ?{description}", title))


def summary_agrees(
    label: str | None, sponsor: str | None, incoming: str | None, code: str, kind: str
) -> bool:
    """Only a matching sponsor and a closed title can enrich a tie or a missing date."""
    if (sponsor or "").strip() and (incoming or "").strip() and sponsor != incoming:
        return False
    if not label or not label.strip():
        return True
    title = _title(label)
    base = re.escape(code.lower())
    family = rf"(?:visa|stay permit|(?:{_CARD_TITLE[kind]}){_DURATION})"
    return bool(re.fullmatch(rf"{base}|{family}(?: {base})?|{base} {family}", title))


# Entry and re-entry must consume the whole value. Capture the complete index
# on either side so an unknown code cannot silently become a neutral reference.
_ONLY_ENTRY = rf"(?:{_ENTRY}|{_REENTRY}){_DURATION}"


@lru_cache(maxsize=8)
def _entry_pattern(codes: tuple[str, ...]) -> re.Pattern[str]:
    # Try whole catalogue codes longest first. Thus E28EIMK can carry E28E,
    # while C1EIMK can carry C1 when C1E is not an actual product.
    allowed = [re.escape(code) for code in codes if re.fullmatch(_BASE, code)]
    base = "(?:" + "|".join(sorted(allowed, key=len, reverse=True)) + ")" if allowed else "(?!)"
    index = rf"{base}(?: ?{_SUFFIX})?"
    return re.compile(
        rf"{_ONLY_ENTRY}(?: ?({index}|{_SUFFIX}))?|"
        rf"({index}|{_SUFFIX}) ?{_ONLY_ENTRY}|"
        rf"({base}) ?{_ONLY_ENTRY} ?({_SUFFIX})"
    )


_REFERENCES = re.compile(rf"visa ?({_INDEX})|({_INDEX})(?: ?visa)?|{_VISIT}")


def _unread_attachment(row: Mapping[str, str | None]) -> bool:
    """A later attachment can withhold summary permission, never grant it."""
    if _title(row.get("document_type") or "") not in NEUTRAL_UPLOAD_TYPES:
        return False
    filename = (row.get("file_name") or "").casefold()
    if is_passport_filename(filename) or non_permit_attachment(filename):
        return False
    return bool(
        row.get("document_category") == "immigration"
        or permit_upload_bucket(filename, filename=True)
        or _RESIDENCE.search(re.sub(r"[\W_]+", "", filename))
    )


def later_record(row: Mapping[str, str | None], catalogue: Mapping[str, str]) -> LaterRecord:
    """Give one disposition to the row, never just to its most convenient field."""
    entry_pattern = _entry_pattern(tuple(code.lower() for code in catalogue))
    reference = _unread_attachment(row)
    entry_only = False
    bases: set[str] = set()
    suffixes: set[str] = set()
    for key, value in row.items():
        if key in {"file_name", "document_category"} or not value or not value.strip():
            continue
        title = _title(value)
        if key in {"prior_index", "printed_index"} and not catalogue_index(value, catalogue):
            return LaterRecord.KEEP_SUMMARY
        if title in _NEUTRAL:
            continue
        if _fused_entry(title, catalogue):
            return LaterRecord.KEEP_SUMMARY
        if title in _GENERIC:
            reference = True
            continue
        entry = entry_pattern.fullmatch(title)
        match = entry or _REFERENCES.fullmatch(title)
        if match:
            reference = True
            entry_only |= entry is not None
            token = "".join(part for part in match.groups() if part)
            if not token:
                continue
            if re.fullmatch(_SUFFIX, token):
                suffixes.add(token.upper())
                continue
            index = catalogue_index(token, catalogue)
            if not index:
                return LaterRecord.KEEP_SUMMARY
            bases.add(index[0])
            if index[1]:
                suffixes.add(index[1])
            continue
        base = re.match(rf"^({_BASE}) ", title)
        if (
            base
            and title in _official_names(base[1].upper(), catalogue)
            and not _STAY_SIGNAL.search(title.replace(" ", ""))
        ):
            bases.add(base[1].upper())
            reference = True
            continue
        # Every unconsumed OCR assertion on a permit is a hold. For a bare
        # document type, establish possible relevance without mistaking an
        # identity card for a stay. A match here can only veto a write.
        if title in {"passport", "paspor", "kartu identitas", "identitas", "ktp", "id card"}:
            continue
        if key != "document_type" or title.upper() in catalogue or _possible_permit(title):
            return LaterRecord.KEEP_SUMMARY
    if len(bases) > 1 or len(suffixes) > 1:
        return LaterRecord.KEEP_SUMMARY
    if entry_only:
        return LaterRecord.ENTRY_OR_REENTRY
    return LaterRecord.KEEP_SUMMARY if reference else LaterRecord.UNRELATED


_RESIDENCE = re.compile(r"residenc(?:e|y)card|(?:temporary|permanent)residenc(?:e|y)|kims")
_STAY_SIGNAL = re.compile(r"itk|itas|itap|stay|tinggal|residencepermit")


def _possible_permit(title: str) -> bool:
    # Whole non-permit words can also end in "itas", especially on ID documents.
    title = re.sub(r"\b(?:identitas|universitas|legalitas|aktivitas)\b", " ", title)
    compact = re.sub(r"[\W_]+", "", title)
    return bool(
        _STAY_SIGNAL.search(compact)
        or _RESIDENCE.search(compact)
        or re.search(r"visa|voa|imk|merp|telex|reentry|masukkembali", compact)
        or re.search(
            r"immigration|imigrasi|(?:temporary|permanent|limited|entry|visit|residency)permit",
            compact,
        )
        or code_shaped_tokens(title)
        or re.match(_BASE, compact)
    )
