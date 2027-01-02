"""The renewals list: whose stay ends, when, who follows them and what to do now.

Every date comes directly from ``stay_dates`` (PR #3673). A client, or a relative on file, is in
the list only when somebody has something to do, and has one action: the first thing that stands
between that person and a true, renewed date.

A visit visa whose speaking document is the visa itself (not an arrival/ITK stay stamp) is never
shown as a certain expiry: it asks the team to confirm the arrival stamp (``file_stamp``) with
``date=None`` and the visa's printed date preserved in ``old_date``.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from typing import Any, Literal

import asyncpg

from backend.app.deps.process_access import assignment_clause
from backend.services.crm.client_attention import ITK, classify_document
from backend.services.crm.client_messages import write_message
from backend.services.crm.stay_dates import StayDate, as_paper, decide_stay, fetch_stay_dates

Action = Literal[
    "contact",  # the stay ends soon and no case is open: write to the client
    "follow_case",  # the stay ends soon, or has ended, and the case is under way
    "confirm",  # the day has passed and nothing on file says what happened
    "file_stamp",  # arrival stamp missing (e-visa entry deadline or visit visa without ITK)
    "check_document",  # the only dated paper names another person
    "find_date",  # holds a stay permit, and no paper gives its date for certain
]

#: How far ahead the list looks.
WINDOW_DAYS = 90
_CLOSING_CASES = ("other_epo", "other_erp")
_STAY_CATEGORIES = (
    "visa",
    "kitas",
    "kitap",
    "single_entry_visa",
    "multiple_entry_visa",
    "visa_extension",
)
_NO_DATE: dict[str, Action] = {
    "entry": "file_stamp",
    "misfiled": "check_document",
}

_CLIENTS_SQL = r"""
SELECT c.id AS client_id, c.full_name AS client_name, LOWER(BTRIM(c.assigned_to)) AS owner,
       (c.current_visa_type ~* 'ITA[SP]' OR EXISTS (
            SELECT 1 FROM practices p JOIN practice_types t ON t.id = p.practice_type_id
            WHERE p.client_id = c.id AND p.family_member_id IS NULL
              AND p.status = 'completed' AND t.category IN ('kitas', 'kitap')
              AND t.code <> 'kitas_born'
       )) AS holds_a_permit
FROM clients c
WHERE c.status = 'active' AND c.deleted_at IS NULL
"""
_RELATIVES_SQL = r"""
SELECT fm.id, fm.client_id, fm.full_name AS name, (fm.current_visa_type ~* 'ITA[SP]' OR EXISTS (
            SELECT 1 FROM practices p JOIN practice_types t ON t.id = p.practice_type_id
            WHERE p.family_member_id = fm.id
              AND p.status = 'completed' AND t.category IN ('kitas', 'kitap')
       )) AS holds_a_permit
FROM client_family_members fm WHERE fm.client_id = ANY($1::int[])
"""
_RELATIVE_CARDS_SQL = """
SELECT fm.id, fm.full_name, fm.visa_expiry AS visa_expiry_date
FROM client_family_members fm
JOIN clients c ON c.id = fm.client_id
WHERE c.deleted_at IS NULL AND fm.client_id = ANY($1::int[])
"""
_RELATIVE_DOCS_SQL = """
SELECT id, family_member_id AS person, document_type, file_name, status, expiry_date,
       issue_date, created_at, deleted_at, is_archived,
       jsonb_build_object('raw_response', jsonb_build_object(
           'visa_type', ocr_extracted_data->'raw_response'->>'visa_type',
           'permit_kind', ocr_extracted_data->'raw_response'->>'permit_kind',
           'entry_deadline', ocr_extracted_data->'raw_response'->>'entry_deadline',
           'full_name', ocr_extracted_data->'raw_response'->>'full_name',
           'holder_name', ocr_extracted_data->'raw_response'->>'holder_name'
       )) AS ocr_extracted_data
FROM documents
WHERE family_member_id IS NOT NULL AND deleted_at IS NULL
  AND (expiry_date IS NOT NULL
       OR ocr_extracted_data->'raw_response'->>'permit_kind' = 'evisa')
  AND client_id = ANY($1::int[])
ORDER BY id
"""
#: What the reader of the archive kept beside document ``d``: from its fifth version, the first
#: that reads the whole name, and only when it read the file that the document has today (the one of
#: ``crm_visa_ocr_file``).
_IN_ADDRESS = "'(?:/d/|[?&]id=)([A-Za-z0-9_-]+)'"
_ARCHIVE_PAGE = f"""CASE WHEN (d.ocr_extracted_data->'archive_reading'->>'reader')::int >= 5
    AND d.ocr_extracted_data->'archive_reading'->>'file_id' = coalesce(
        nullif(btrim(d.file_id), ''),
        substring(d.google_drive_file_url from {_IN_ADDRESS}),
        substring(d.file_url from {_IN_ADDRESS}))
    THEN d.ocr_extracted_data->'archive_reading' END"""
#: The arrival stamp of an old file is known only to the reader of the archive.
_VISIT_DOCS_SQL = f"""
SELECT id, document_type, file_name, status, expiry_date,
       issue_date, created_at, deleted_at, is_archived,
       jsonb_build_object('raw_response', jsonb_build_object(
           'visa_type', ocr_extracted_data->'raw_response'->>'visa_type',
           'permit_kind', coalesce(ocr_extracted_data->'raw_response'->>'permit_kind',
                                   ({_ARCHIVE_PAGE})->>'permit_kind'),
           'entry_deadline', ocr_extracted_data->'raw_response'->>'entry_deadline'
       )) AS ocr_extracted_data
FROM documents d
WHERE id = ANY($1::int[])
"""

#: A permit that the reader of the archive read is a paper to open whatever it is filed as. Not a
#: re-entry permit, however it is named: the stay has its own. The day it prints only puts the papers
#: in order.
_UNDATED_SQL = rf"""
SELECT d.client_id, d.family_member_id, d.id, d.file_name, a.page ? 'permit_kind' AS was_read,
       coalesce(a.page->>'expiry_date', a.page->>'entry_deadline') AS day_read,
       substring(coalesce(nullif(d.google_drive_file_url, ''), d.file_url) from '^https://.+') AS url
FROM documents d
CROSS JOIN LATERAL (SELECT coalesce({_ARCHIVE_PAGE}, '{{}}') AS page) a
WHERE d.client_id = ANY($1::int[]) AND d.deleted_at IS NULL
  AND d.is_archived IS NOT TRUE AND d.expiry_date IS NULL
  AND coalesce(d.status, '') NOT IN ('deleted', 'rejected')
  AND (d.document_type ~* '\mK?ITA[SP]\M' OR d.file_name ~* '\mK?ITA[SP]\M'
       OR a.page ? 'permit_kind')
  AND a.page->>'permit_kind' IS DISTINCT FROM 'imk'
ORDER BY d.created_at DESC, d.id DESC
"""
#: "2028-02-22 ITAS ..." and "... (22-02-2028)": the immigration office files and our own carry the
#: last day of the permit in the name. In every one whose date was also read it was the same day.
_DAY_BEFORE_PERMIT = re.compile(r"(?:^|[-_ ])(20\d\d)-(\d\d)-(\d\d) +K?ITA[SP]\b", re.IGNORECASE)
_DAY_IN_BRACKETS = re.compile(r"\((\d\d)-(\d\d)-(20\d\d)\)")
#: Papers about a permit that are not the permit: application, guarantee, payment.
_NOT_THE_PERMIT = re.compile(r"PERMOHONAN|JAMINAN|PNBP|EXTEND", re.IGNORECASE)


def day_in_name(file_name: str | None) -> date | None:
    """The last day of a stay permit as its file name writes it: a proposal, never a fact."""
    name = file_name or ""
    if match := _DAY_BEFORE_PERMIT.search(name):
        year, month, day = match.groups()
    elif match := _DAY_IN_BRACKETS.search(name):
        day, month, year = match.groups()
    else:
        return None
    try:
        return date(int(year), int(month), int(day))
    except ValueError:
        return None


def _day_read(paper: Mapping[str, Any]) -> date | None:
    return date.fromisoformat(paper["day_read"]) if paper["day_read"] else None


def proposed_day(paper: Mapping[str, Any]) -> date | None:
    """The day that one press writes on the paper: none when the reader of the archive read it.

    Nobody has checked here whose permit it is: it may be of a relative or of a stranger, also when
    the name of the file has a day. A person opens it, and types the day.
    """
    return None if paper["was_read"] else day_in_name(paper["file_name"])


def paper_to_open(papers: Sequence[Mapping[str, Any]], today: date) -> Mapping[str, Any] | None:
    """The undated paper most likely to be the current permit; ``papers`` are newest first.

    A permit that was read and is over comes after the ones that nobody has read.
    """

    def order(paper: Mapping[str, Any]) -> tuple[int, bool, bool, int]:
        read = _day_read(paper) or date.min
        day = read if paper["was_read"] else day_in_name(paper["file_name"]) or date.min
        over = paper["was_read"] and read < today
        return (
            -(date.min if over else day).toordinal(),
            bool(_NOT_THE_PERMIT.search(paper["file_name"] or "")),
            paper["was_read"],
            -read.toordinal(),
        )

    return min(papers, key=order, default=None)


def action_for(
    stay: StayDate,
    *,
    case_open: bool,
    holds_a_permit: bool,
    today: date,
    missing_stamp: bool = False,
) -> Action | None:
    """What to do now for this person, or None when there is nothing to do."""
    if stay.end is not None:
        if stay.end > today + timedelta(days=WINDOW_DAYS):
            return None
        if missing_stamp:
            return "file_stamp"
        if case_open:
            return "follow_case"
        if stay.end < today:
            return "confirm"
        return "contact"
    if stay.state == "unknown":
        return "find_date" if holds_a_permit and not case_open else None
    return _NO_DATE.get(stay.state)


def draft_for(
    client_name: str, end: date, sender_name: str, relative: str | None = None
) -> dict[str, str]:
    """The words of the expiry message, for a person to read, correct and copy."""
    facts: Mapping[str, Any] = {
        "client_name": client_name,
        "alert_deadline": end,
        "service": None,
        "invoice_number": None,
        "invoice_amount_idr": None,
        "invoice_pph_idr": None,
        "invoice_paid_idr": None,
    }
    subject, body = write_message("expiry", "en", facts, sender_name)
    if relative:
        whose = relative.title() if relative.isupper() else relative
        subject = subject.replace("Your visa", f"The visa of {whose}")
        body = body.replace("your visa or stay permit", f"the visa or stay permit of {whose}")
    return {"subject": subject, "body": body}


async def _fetch_relative_stay_dates(
    conn: asyncpg.Connection, client_ids: Sequence[int], *, today: date
) -> dict[int, StayDate]:
    """Evaluate ``decide_stay`` for every relative of ``client_ids`` using PR #3673's rule."""
    cards = await conn.fetch(_RELATIVE_CARDS_SQL, client_ids)
    documents: dict[int, list[Mapping[str, Any]]] = defaultdict(list)
    for row in await conn.fetch(_RELATIVE_DOCS_SQL, client_ids):
        documents[row["person"]].append(as_paper(row))
    return {
        c["id"]: decide_stay(c, documents[c["id"]], today=today)
        for c in cards
    }


async def _fetch_open_cases(
    conn: asyncpg.Connection, client_ids: Sequence[int], *, relatives: bool
) -> dict[int, dict[str, Any]]:
    """The newest case under way for the person's own next stay, or exit, when there is one."""
    person = "p.family_member_id" if relatives else "p.client_id"
    about = "p.family_member_id IS NOT NULL" if relatives else "p.family_member_id IS NULL"
    rows = await conn.fetch(
        f"""
        SELECT DISTINCT ON ({person}) {person} AS person, p.id, p.status, t.name
        FROM practices p
        JOIN practice_types t ON t.id = p.practice_type_id
          OR (p.practice_type_id IS NULL AND t.code = p.practice_type_code)
        WHERE p.status NOT IN ('completed', 'cancelled', 'expired', 'renewed', 'declined')
          AND {about} AND (t.code <> 'kitas_born' OR p.family_member_id IS NOT NULL)
          AND (t.code = ANY($2::text[]) OR t.category = ANY($3::text[]))
          AND p.client_id = ANY($1::int[])
        ORDER BY {person}, p.created_at DESC, p.id DESC
        """,
        client_ids,
        list(_CLOSING_CASES),
        list(_STAY_CATEGORIES),
    )
    return {row["person"]: dict(row) for row in rows}


async def _fetch_visit_docs_missing_stamp(
    conn: asyncpg.Connection, doc_ids: Sequence[int]
) -> set[int]:
    """Return visit-visa speaking document IDs that are not backed by an arrival/ITK stamp."""
    if not doc_ids:
        return set()
    missing: set[int] = set()
    rows = await conn.fetch(_VISIT_DOCS_SQL, list(dict.fromkeys(doc_ids)))
    for row in rows:
        cls = classify_document(as_paper(row))
        if cls is None or cls[0] != ITK:
            missing.add(row["id"])
    return missing


async def fetch_renewals(
    conn: asyncpg.Connection, owners: list[str] | None, *, today: date
) -> list[dict[str, Any]]:
    """The list for the clients of these owners (None: everybody), nearest date first."""
    if owners == []:
        return []
    params: list[Any] = []
    scope = assignment_clause(owners, params, "c.assigned_to")
    clients = await conn.fetch(_CLIENTS_SQL + scope, *params)
    ids = [c["client_id"] for c in clients]
    if not ids:
        return []
    undated: dict[tuple[int, int | None], list[Any]] = defaultdict(list)
    for paper in await conn.fetch(_UNDATED_SQL, ids):
        undated[paper["client_id"], paper["family_member_id"]].append(paper)

    # Batch stay dates, open cases, and relatives before checking visit stamps in one query.
    primary_stays = await fetch_stay_dates(conn, ids, today=today)
    primary_cases = await _fetch_open_cases(conn, ids, relatives=False)
    relative_rows = await conn.fetch(_RELATIVES_SQL, ids)
    relative_stays = (
        await _fetch_relative_stay_dates(conn, ids, today=today) if relative_rows else {}
    )
    relative_cases = (
        await _fetch_open_cases(conn, ids, relatives=True) if relative_rows else {}
    )

    visit_doc_ids = [
        stay.document_id
        for stays in (primary_stays, relative_stays)
        for stay in stays.values()
        if stay.state == "known" and stay.label == "Visit visa" and stay.document_id is not None
    ]
    missing_stamp_docs = await _fetch_visit_docs_missing_stamp(conn, visit_doc_ids)

    by_client = {c["client_id"]: c for c in clients}
    batches = (
        ([(c, c, None) for c in clients], primary_stays, primary_cases),
        (
            [(by_client[r["client_id"]], r, r["id"]) for r in relative_rows],
            relative_stays,
            relative_cases,
        ),
    )

    rows: list[dict[str, Any]] = []
    for people, stays, cases in batches:
        for client, person, relative_id in people:
            person_id = relative_id or client["client_id"]
            papers = undated[client["client_id"], relative_id]
            stay, case = stays.get(person_id, StayDate("unknown")), cases.get(person_id)
            missing_stamp = (
                stay.state == "known"
                and stay.label == "Visit visa"
                and stay.document_id is not None
                and stay.document_id in missing_stamp_docs
            )
            action = action_for(
                stay,
                case_open=case is not None,
                holds_a_permit=person["holds_a_permit"] or bool(papers),
                today=today,
                missing_stamp=missing_stamp,
            )
            if action is None:
                continue
            paper = paper_to_open(papers, today) if action == "find_date" else None
            if missing_stamp:
                row_date: date | None = None
                days_left: int | None = None
                old_date: date | None = stay.end
            else:
                row_date = stay.end
                days_left = (stay.end - today).days if stay.end else None
                old_date = stay.old_date
            rows.append(
                {
                    "client_id": client["client_id"],
                    "client_name": client["client_name"] or "",
                    "relative_id": relative_id,
                    "relative_name": (person["name"] or "") if relative_id else None,
                    "owner": client["owner"] or None,
                    "action": action,
                    "date": row_date,
                    "days_left": days_left,
                    "old_date": old_date,
                    "permit": stay.label,
                    "document_id": paper["id"] if paper else stay.document_id,
                    "suggested_date": proposed_day(paper) if paper else None,
                    "document_name": paper["file_name"] if paper else None,
                    "document_url": paper["url"] if paper else None,
                    "case": case and {k: case[k] for k in ("id", "status", "name")},
                }
            )
    rows.sort(key=lambda r: (r["date"] or r["old_date"] or date.max, r["client_id"]))
    return rows
