"""The day a client's stay ends: one answer for whoever has to tell it.

``client_attention`` reads the papers. This module adds what the papers alone cannot say:

* a case that we completed near the end of a paper renewed it. Until the new permit is on file the
  old date is no longer true, and nobody is told it;
* a completed exit (EPO, TSP) closes the stay. A paper of an exit without a date does not say which
  stay it closed, and closes none;
* a paper that names another person says nothing of this client, and neither does a card date copied
  from it;
* the client card speaks when no paper can: there is none, or the stay permit on file has ended and
  the card is later, because a person wrote it after a renewal. It never repeats the last day to
  enter of an e-visa.

Nothing is stored: a new paper changes the answer at once, for every reader that asks here.
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta
from typing import Any, Literal, NamedTuple

import asyncpg

from backend.app.utils.json_utils import from_jsonb
from backend.services.crm.client_attention import (
    ENTRY,
    EPO,
    ITK,
    STAY,
    VISIT,
    WITA,
    _as_date,
    _usable,
    _visa_text,
    build_client_attention,
    classify_document,
    live_permit,
    read_immigration,
    today_wita,
)
from backend.services.crm.documents import CLIENT_DOCUMENT_DATE_MAX, CLIENT_DOCUMENT_DATE_MIN
from backend.services.crm.permit_label import FAMILY_MERP, permit_families

State = Literal["known", "renewed", "closed", "entry", "misfiled", "unknown"]

#: A KITAS renewal is completed at most this long before the old permit ends.
_RENEWAL_WINDOW = timedelta(days=90)
#: No stay is given for less. A card that ends sooner after a completed case was written before it.
_SHORTEST_STAY = timedelta(days=30)
_A_YEAR = timedelta(days=365)
_CLOSING_CASES = ("other_epo", "other_erp")


class Case(NamedTuple):
    """A completed immigration case of the client."""

    id: int
    completed_on: date
    closes: bool  # an exit, not a new stay


class StayDate(NamedTuple):
    """When the stay of a client ends, and what says so."""

    state: State
    end: date | None = None  # only a date that is true today
    label: str | None = None  # KITAS, KITAP or Visit visa
    document_id: int | None = None  # the paper that says it; None: the client card, or nothing
    old_date: date | None = None  # the date that is no longer, or never was, the end of the stay
    case_id: int | None = None  # the completed case that is newer than the paper


def with_a_permit(
    documents: Sequence[Mapping[str, Any]], card_date: date | None
) -> list[Mapping[str, Any]]:
    """The documents for the rule of kita, which starts from a permit it can read.

    With no such permit: a "visa" file whose text kita cannot place, then a stamp of the stay (ITK)
    alone, then the client card.
    """
    kinds = {(classify_document(d) or (None,))[0] for d in documents}
    if kinds & {STAY, VISIT, EPO, ENTRY}:
        return list(documents)
    if any(_is_unread_visa(d) for d in documents):
        return [
            {**d, "document_type": "visit visa"} if _is_unread_visa(d) else d for d in documents
        ]
    end = CLIENT_DOCUMENT_DATE_MIN if ITK in kinds else card_date
    return [*documents, {"document_type": "visit visa", "expiry_date": end}]


def _is_unread_visa(document: Mapping[str, Any]) -> bool:
    """Filed as a visa, with a text that kita cannot place. A re-entry permit is not one: it says
    nothing of the stay."""
    kind = str(document.get("document_type") or "").lower()
    return (
        kind == "visa"
        and classify_document(document) is None
        and FAMILY_MERP not in permit_families(f"{kind} {_visa_text(document) or ''}")
    )


def _name_words(name: Any) -> set[str]:
    plain = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode()
    return set(re.findall(r"[A-Z]{2,}", plain.upper()))


def names_another(document: Mapping[str, Any], client_name: str | None) -> bool:
    """The paper was read, and not one word of its holder's name is in the client's.

    A client that is a company files the papers of its people: its name proves nothing.
    """
    ocr = document.get("ocr_extracted_data")
    raw = ocr.get("raw_response") if isinstance(ocr, Mapping) else None
    holder = _name_words(raw.get("full_name")) if isinstance(raw, Mapping) else set()
    client = _name_words(client_name)
    return bool(holder and client) and not holder & client and not client & {"PT", "CV"}


def _renewed_by(
    cases: Sequence[Case],
    paper: Mapping[str, Any] | None,
    end: date,
    live: Any,
    given: Sequence[date],
) -> Case | None:
    """The last completed case that is newer than what gave ``end``, or None."""
    if paper is None:
        # The client card does not say when it was written: before a case completed so near its end
        # that no stay is that short, and after an exit of more than a year before.
        renews_from, since = end - _SHORTEST_STAY, end - _A_YEAR
    else:
        uploaded = paper.get("created_at")
        uploaded = uploaded.astimezone(WITA).date() if isinstance(uploaded, datetime) else None
        since = min(_as_date(paper.get("issue_date")) or uploaded or end, end)
        # The case that gave this very paper is completed soon after its issue: only the second half
        # of the paper's life can hold its renewal.
        renews_from = since + (end - since) / 2
        if live.bucket != VISIT:
            renews_from = max(renews_from, end - _RENEWAL_WINDOW)
    if live.bucket == ENTRY:
        since = max(since, live.expiry)  # until then an exit can be the way back in with it
    # The permit of a case is not waited for once one given on that day or later is on file.
    renews_from = max([renews_from, *given])
    # An exit closes the stay unless a new one was given on that day or later.
    exits_from = max([since, *given, *(c.completed_on for c in cases if not c.closes)])
    newer = [c for c in cases if c.completed_on > (exits_from if c.closes else renews_from)]
    return max(newer, key=lambda c: (c.completed_on, c.id), default=None)


def decide_stay(
    client: Mapping[str, Any],
    documents: Sequence[Mapping[str, Any]],
    cases: Sequence[Case] = (),
    *,
    today: date | None = None,
) -> StayDate:
    """The one rule. ``client`` has ``full_name`` and ``visa_expiry_date``."""
    today = today or today_wita()
    card = _as_date(client["visa_expiry_date"])
    dated = [
        d
        for d in documents
        if _usable(d)
        and _as_date(d.get("expiry_date"))
        and (classify_document(d) or _is_unread_visa(d))
    ]
    papers = [d for d in dated if not names_another(d, client["full_name"])]
    misfiled = [d for d in dated if d not in papers]
    if card in {_as_date(d["expiry_date"]) for d in misfiled}:
        card = None  # copied from the paper of another person
    rows = with_a_permit(papers, card)
    immigration = [i for i in map(read_immigration, rows) if i]
    live = live_permit(immigration, today)
    if live is None:
        read = map(read_immigration, with_a_permit(misfiled, None))
        wrong = live_permit([i for i in read if i], today)
        if wrong is None:
            return StayDate("unknown")
        return StayDate("misfiled", None, wrong.label, wrong.document_id, wrong.expiry)
    if live.bucket == EPO:
        left = live.issue or live.expiry
        back = [c for c in cases if not c.closes and c.completed_on >= left]
        if back:  # a new stay after the exit: its permit is not on file yet
            case = max(back, key=lambda c: (c.completed_on, c.id))
            return StayDate("renewed", document_id=live.document_id, case_id=case.id)
        return StayDate("closed", document_id=live.document_id)

    end, label, document_id = live.expiry, live.label, live.document_id
    if live.bucket == VISIT:
        # Asked on the last day there is, the rule of kita gives the date of every stay. On that
        # day an e-visa to enter with would speak for it.
        item = next(
            i
            for i in build_client_attention(
                client={},
                family_members=[],
                documents=[d for d in rows if (classify_document(d) or (None,))[0] != ENTRY],
                company_links=[],
                lkpm_reports=[],
                today=CLIENT_DOCUMENT_DATE_MAX,
            )["attention"]
            if i["kind"] == "permit"
        )
        end, document_id = date.fromisoformat(item["date"]), item["document_id"]
        if document_id is None:
            label = None  # the client card: a date, and no word on the kind of permit
    elif card and card > end and (live.bucket == ENTRY or end < today):
        # A card that has the day of a permit that is over was copied from it.
        if card not in {i.expiry for i in immigration if i.bucket != ITK}:
            end, document_id = card, None

    paper = next((d for d in papers if document_id and d.get("id") == document_id), None)
    given = [i.issue for i in immigration if i.issue and i.bucket != EPO]
    case = _renewed_by(cases, paper, end, live, given)
    if case:
        state: State = "closed" if case.closes else "renewed"
        return StayDate(state, None, label, document_id, end, case.id)
    if live.bucket == ENTRY and document_id is not None:
        return StayDate("entry", None, label, document_id, end)
    return StayDate("known", end, label, document_id)


async def fetch_stay_dates(
    conn: asyncpg.Connection,
    client_ids: Sequence[int] | None = None,
    *,
    today: date | None = None,
) -> dict[int, StayDate]:
    """``decide_stay`` for these clients, or for every client on the books."""
    cards = await conn.fetch(
        """
        SELECT id, full_name, visa_expiry_date FROM clients
        WHERE deleted_at IS NULL AND ($1::bigint[] IS NULL OR id = ANY($1::bigint[]))
        """,
        client_ids,
    )
    documents: dict[int, list[Mapping[str, Any]]] = defaultdict(list)
    for row in await conn.fetch(
        """
        SELECT id, client_id, document_type, file_name, status, expiry_date, issue_date,
               created_at, deleted_at, is_archived,
               jsonb_build_object('raw_response', jsonb_build_object(
                   'visa_type', ocr_extracted_data->'raw_response'->>'visa_type',
                   'full_name', ocr_extracted_data->'raw_response'->>'full_name'
               )) AS ocr_extracted_data
        FROM documents
        WHERE family_member_id IS NULL AND expiry_date IS NOT NULL AND deleted_at IS NULL
          AND ($1::bigint[] IS NULL OR client_id = ANY($1::bigint[]))
        ORDER BY id
        """,
        client_ids,
    ):
        ocr = from_jsonb(row["ocr_extracted_data"])
        documents[row["client_id"]].append({**row, "ocr_extracted_data": ocr})
    cases = await fetch_completed_cases(conn, client_ids)
    return {
        c["id"]: decide_stay(c, documents[c["id"]], cases.get(c["id"], ()), today=today)
        for c in cards
    }


async def fetch_completed_cases(
    conn: asyncpg.Connection, client_ids: Sequence[int] | None = None
) -> dict[int, list[Case]]:
    """The client's own completed cases that gave a stay or closed one (Bali calendar day)."""
    cases: dict[int, list[Case]] = defaultdict(list)
    for row in await conn.fetch(
        """
        SELECT p.client_id, p.id, t.code = ANY($2::text[]) AS closes,
               (p.completion_date AT TIME ZONE 'Asia/Makassar')::date AS completed_on
        FROM practices p
        JOIN practice_types t ON t.id = p.practice_type_id
        WHERE p.status = 'completed' AND p.completion_date IS NOT NULL
          AND p.family_member_id IS NULL
          AND (t.code = ANY($2::text[])
               OR t.category IN ('visa', 'kitas', 'kitap', 'single_entry_visa',
                                 'multiple_entry_visa', 'visa_extension'))
          AND ($1::bigint[] IS NULL OR p.client_id = ANY($1::bigint[]))
        """,
        client_ids,
        list(_CLOSING_CASES),
    ):
        cases[row["client_id"]].append(Case(row["id"], row["completed_on"], row["closes"]))
    return cases
