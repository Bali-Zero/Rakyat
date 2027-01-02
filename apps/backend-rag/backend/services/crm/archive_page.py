"""The page that the archive reader kept beside an old permit: whose it is, and what it says.

The reader (``documents.visa_ocr_jobs.read_archived_permit``) writes on no card and on no column of
the document. Here the page becomes the date of its document, for the rule of the stay: only when
the document has none, when the page comes from the file that it has today, and when the permit is
the client's. A name that only resembles proves nothing, because whole families are filed on one
card: such a page gives no date, and the client stays with the people who look for one.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date
from typing import Any

from backend.app.utils.json_utils import from_jsonb
from backend.services.crm.paper_holder import _words, names_another

_IN_ADDRESS = "'(?:/d/|[?&]id=)([A-Za-z0-9_-]+)'"
#: What a query of documents ``d`` selects, and the documents that it adds. The file is the one of
#: ``crm_visa_ocr_file``, which the reader of the archive opened (an address with other blanks around
#: it than spaces says nothing). Versions before the fourth
#: could take half a name, or a re-entry permit for a stay: their pages say nothing until they are
#: read again.
ARCHIVE_PAGE = f"""CASE WHEN d.expiry_date IS NULL
    AND (d.ocr_extracted_data->'archive_reading'->>'reader')::int >= 4
    AND d.ocr_extracted_data->'archive_reading'->>'file_id' = coalesce(
        nullif(btrim(d.file_id), ''),
        substring(d.google_drive_file_url from {_IN_ADDRESS}),
        substring(d.file_url from {_IN_ADDRESS}))
    THEN d.ocr_extracted_data->'archive_reading' END AS archive_page"""
HAS_ARCHIVE_PAGE = "d.ocr_extracted_data->'archive_reading' ? 'permit_kind'"


#: The indexes with three digits, before the reform of 2023: the rule does not know all of them.
#: C314 was a limited stay, while C3 is a visit.
_OLD_LIMITED, _OLD_VISIT = re.compile(r"C3[0-9]{2}"), re.compile(r"[BD]?21[12][A-Z]?")


def _key(number: Any) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(number or "").upper())


def _names(one: Any, other: Any) -> tuple[bool, bool]:
    """The same words in both names, and at least all the words of one in the other."""
    names = (str(one or ""), str(other or ""))
    if any(len(re.findall(r"[^\W\d_]{2,}", name)) < 2 for name in names):
        return False, False
    first, second = map(_words, names)
    return first == second, bool(first and second) and (first <= second or second <= first)


def _visa_type(index: str) -> str | None:
    if _OLD_LIMITED.fullmatch(index):
        return f"Limited Stay Visa {index}"
    return f"Visit Visa {index}" if _OLD_VISIT.fullmatch(index) else index or None


def is_of(page: Mapping[str, Any], client: Mapping[str, Any]) -> bool:
    """Two of three agree with the card: the passport number, the whole name, the birth date. The
    whole name is enough when the card has no birth date: a passport number changes in time.

    One proof alone is a doubt. Cards have birth dates with day and month exchanged, and the
    passport number of a parent on the card of a child. A name inside a longer one can be a mother
    and a daughter: it counts only with the birth date.
    """
    number, born = _key(client.get("passport_number")), client.get("date_of_birth")
    same_number = bool(number) and number == _key(page.get("passport_number"))
    same_birth = str(born) == page.get("birth_date")
    whole, part = _names(page.get("holder_name"), client["full_name"])
    if same_birth:
        return same_number or part
    return whole and (same_number or not born)


def with_its_page(row: Mapping[str, Any], client: Mapping[str, Any]) -> dict[str, Any]:
    """The row of a document with what its page says; as it is when the page may not speak.

    The permit of a person who has no name in common with the client speaks too: the rule takes no
    date from it and asks to look at the card.
    """
    row = dict(row)
    page = from_jsonb(row.pop("archive_page", None))
    read = from_jsonb(row.get("ocr_extracted_data")) or {}
    said = (read.get("raw_response") or {}).get("permit_kind")
    if not page or not page.get("permit_kind") or row["expiry_date"] or said:
        return row
    last = page.get("expiry_date") or page.get("entry_deadline") or ""
    if (card := client.get("visa_expiry_date")) and str(card) > last:
        return row  # Somebody wrote a later day on the card: an old permit does not cover it.
    says = {
        "permit_kind": page["permit_kind"],
        "visa_type": _visa_type(page.get("visa_index") or ""),
        "entry_deadline": page.get("entry_deadline"),
        "holder_name": page.get("holder_name"),
    }
    spoken = {**row, "ocr_extracted_data": {"raw_response": says}}
    if filed := {"evisa": "visa", "itk": "itk"}.get(says["permit_kind"]):
        spoken["document_type"] = filed  # Filed as a KITAS, it would be one, or be called one.
    if is_of(page, client):
        says["holder_name"] = None  # With the passport of the card, another name is a nickname.
    elif not names_another(spoken, client):
        return row
    for column in ("issue_date", "expiry_date"):
        spoken[column] = date.fromisoformat(page[column]) if page.get(column) else None
    # The portal selects these beside the reading.
    flat = {
        "permit_kind": says["permit_kind"],
        "visa_type": says["visa_type"],
        "ocr_visa_number": page.get("visa_number"),
    }
    return {**spoken, **{column: value for column, value in flat.items() if column in row}}
