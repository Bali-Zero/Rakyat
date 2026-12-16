"""Write consent comes from full evidence. Display keywords never authorize an edit."""

from __future__ import annotations

import re
from collections.abc import Mapping
from enum import Enum

from backend.services.crm.permit_label import (
    catalogue_index,
    code_shaped_tokens,
    normalize_permit_title,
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
    "itk": r"(?:e ?)?itk|(?:electronic )?visit stay permit|izin tinggal kunjungan",
    "itas": (
        r"(?:investor |working )?(?:e ?)?k?itas|(?:electronic )?limited stay permit|"
        r"(?:kartu )?(?:izin|visa) tinggal terbatas|residence permit"
    ),
    "itap": (
        r"(?:e ?)?k?itap|(?:electronic )?permanent stay permit|"
        r"(?:kartu )?(?:izin|visa) tinggal tetap"
    ),
}
_DURATION = r"(?: ?[0-9]{1,4} ?(?:days?|months?|years?|hari|bulan|tahun)(?: arrival)?)?"
_ENTRY = r"(?:e|electronic|telex) ?visa"
_REENTRY = (
    r"(?:e ?)?(?:imk|merp)|(?:multiple ?(?:exit ?)?)?re ?entry(?: ?permit)?|"
    r"izin ?masuk ?kembali"
)
_BASE = r"(?:[a-e][0-9]{1,2}[a-z]?|f[14])"
_SUFFIX = r"2[a-z][0-9]{0,2}"
_INDEX = rf"{_BASE}(?: ?{_SUFFIX})?"
_VISIT = r"visa ?kunjungan|(?:e ?)?voa|visa ?on ?arrival|tourist ?visa|visit ?visa"
_REFERENCES = re.compile(rf"visa ?{_INDEX}|{_INDEX}(?: ?visa)?|{_VISIT}")


def _title(value: str) -> str:
    return re.sub(r"[\s/()·,:.|]+", " ", normalize_permit_title(value)).strip()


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
        any(base in catalogue for base, _ in parses)
        and not any(base == code and ext in (None, suffix) for base, ext in parses)
        for parses in code_shaped_tokens(title)
    ):
        return False
    if _fused_entry(title, catalogue):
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


# A *whole* entry or re-entry value is the only way to exempt a permit
# record. A stray family, duration, qualifier or index invalidates the proof.
_ONLY_ENTRY = rf"(?:{_ENTRY}|{_REENTRY}){_DURATION}"
_ONLY_ENTRY_TITLE = re.compile(
    rf"{_ONLY_ENTRY}(?: ?(?:{_INDEX}|{_SUFFIX}))?|(?:{_INDEX}|{_SUFFIX}) ?{_ONLY_ENTRY}|"
    rf"{_BASE} ?{_ONLY_ENTRY} ?{_SUFFIX}"
)


def later_record(row: Mapping[str, str | None], catalogue: Mapping[str, str]) -> LaterRecord:
    """Give one disposition to the row, never just to its most convenient field."""
    reference = False
    entry_only = False
    for key, value in row.items():
        if not value or not value.strip():
            continue
        title = _title(value)
        if title in _NEUTRAL:
            continue
        if _fused_entry(title, catalogue):
            return LaterRecord.KEEP_SUMMARY
        prefix = re.match(r"^([a-e][0-9]{1,2}|f[14])e visa", title)
        if _ONLY_ENTRY_TITLE.fullmatch(title) and (
            not prefix
            or (
                prefix[1].upper() in catalogue
                and prefix[1].upper() + "E" not in catalogue
                and not catalogue_index(prefix[1] + "E", catalogue)
            )
        ):
            entry_only = True
            continue
        if title in _GENERIC or _REFERENCES.fullmatch(title):
            reference = True
            continue
        base = re.match(rf"^({_BASE}) ", title)
        if (
            base
            and title in _official_names(base[1].upper(), catalogue)
            and not _STAY_SIGNAL.search(title.replace(" ", ""))
        ):
            reference = True
            continue
        # Every unconsumed OCR assertion on a permit is a hold. For a bare
        # document type, establish possible relevance without mistaking an
        # identity card for a stay. A match here can only veto a write.
        if title in {"passport", "paspor", "kartu identitas", "identitas", "ktp", "id card"}:
            continue
        if key != "document_type" or _possible_permit(title):
            return LaterRecord.KEEP_SUMMARY
    if entry_only:
        return LaterRecord.ENTRY_OR_REENTRY
    return LaterRecord.KEEP_SUMMARY if reference else LaterRecord.UNRELATED


_STAY_SIGNAL = re.compile(r"itk|itas|itap|stay|tinggal|residencepermit")


def _possible_permit(title: str) -> bool:
    # Whole non-permit words can also end in "itas", especially on ID documents.
    title = re.sub(r"\b(?:identitas|universitas|legalitas|aktivitas)\b", " ", title)
    compact = re.sub(r"[\W_]+", "", title)
    return bool(
        _STAY_SIGNAL.search(compact)
        or re.search(r"visa|voa|imk|merp|telex|reentry|masukkembali", compact)
        or code_shaped_tokens(title)
        or re.match(_BASE, compact)
    )
