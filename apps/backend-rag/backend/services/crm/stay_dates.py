"""The day a client's stay ends: one answer for whoever has to tell it.

``client_attention`` picks the paper that speaks (``live_permit``). In this order, the first that
holds:

1. A paper that names another person is not read (``paper_holder``), and neither is a card date that
   repeats it. ``misfiled``: no other paper and no card date is left.
2. ``closed``: the last paper is an exit (a dated EPO or TSP), which closes every paper given before
   it. A permit given on that day or later comes after it.
3. ``entry``: the papers give only the last day to enter with an e-visa or with a visit visa whose
   stamp (ITK) is not on file, past or to come, and no permit followed it. That day is never an end:
   the paper of the stay is missing. An exit given by that day was the way back in. When a permit is
   on file too, ``takes_over`` tells which of the two speaks. A visit visa that waits for its stamp is
   named before the e-visa of a KITAS.
4. ``known``: the end of the permit that speaks, or of the stamp (ITK) that extends a visit. A stamp
   given after a KITAS or KITAP was over, or after an exit, is of a new visit, also when the visa of
   that visit is not on file.
5. ``unknown``: nothing gives a date.

A file kept as a "visa" whose text kita cannot place may be of another country, or an e-visa to enter
with. It is read, as a visit visa, only when no permit that kita can place speaks.

The date on the client card is ``known`` when 2 and 4 say nothing, unless it repeats the last day to
enter of an e-visa, or is over and the person can still enter with one. It does not speak in the
place of a missing stamp.

Nothing is stored: a new paper changes the answer at once, for every reader that asks here.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from typing import Any, Literal, NamedTuple

import asyncpg

from backend.app.utils.json_utils import from_jsonb
from backend.services.crm.client_attention import (
    ENTRY,
    EPO,
    ITK,
    STAY,
    VISIT_LABEL,
    _as_date,
    _Imm,
    _read,
    _usable,
    _visa_text,
    classify_document,
    given_after,
    given_on,
    live_permit,
    read_immigration,
    says_the_end,
    takes_over,
    to_enter_with,
    today_wita,
    visits_to_come,
)
from backend.services.crm.paper_holder import names_another
from backend.services.crm.permit_label import FAMILY_MERP, permit_families

State = Literal["known", "closed", "entry", "misfiled", "unknown"]

_CLOSING_CASES = ("other_epo", "other_erp")
_STAY_CATEGORIES = (
    "visa",
    "kitas",
    "kitap",
    "single_entry_visa",
    "multiple_entry_visa",
    "visa_extension",
)
_DATES = ("issue_date", "expiry_date", "created_at")


class StayDate(NamedTuple):
    """When the stay of a client ends, and what says so."""

    state: State
    end: date | None = None  # only a date that is true today
    label: str | None = None  # KITAS, KITAP or Visit visa; EPO when misfiled
    document_id: int | None = None  # the paper that says it; None: the client card, or nothing
    old_date: date | None = None  # the day of that paper, when it is not the end of the stay


def with_a_permit(documents: Iterable[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """The documents for the rule of kita, which starts from a permit it can read.

    A "visa" that kita cannot place is a visit visa when no other permit speaks. A stamp (ITK) of a
    visit whose visa is not on file stands for a visa given with it.
    """
    rows = list(documents)
    live = live_permit(_read_all(rows))
    if live is None or live.bucket == EPO:
        rows = [{**d, "document_type": "visit visa"} if _is_unread_visa(d) else d for d in rows]
        live = live_permit(_read_all(rows))
    stamped = [
        {**{key: d.get(key) for key in _DATES}, "document_type": "visit visa"}
        for d in rows
        if (stamp := read_immigration(d)) and stamp.bucket == ITK and _is_a_new_visit(stamp, live)
    ]
    return rows + stamped


def _read_all(documents: Iterable[Mapping[str, Any]]) -> list[_Imm]:
    return visits_to_come([i for i in map(read_immigration, documents) if i])


def _speaks(rows: Sequence[Mapping[str, Any]]) -> tuple[_Imm | None, list[_Imm]]:
    """The permit or exit that speaks, and the visas to enter with that no permit followed. First the
    visit visas, and in each group the last day to enter that is the furthest.

    Somebody can extend a visit and still be about to enter with an e-visa: only a permit that is on
    file follows it, not a stamp that stands for one.
    """
    read = _read_all(rows)
    entries = to_enter_with([i for i in read if i.document_id])
    entries.sort(key=lambda i: (i.label == VISIT_LABEL, i.expiry, given_on(i), i.uploaded))
    return live_permit(read), entries[::-1]


def _is_a_new_visit(stamp: _Imm, live: _Imm | None) -> bool:
    """A stamp extends a visit, and nobody is on a visit during a KITAS or after an exit."""
    if live is None:
        return True
    if live.bucket == EPO:
        return not given_after(live, stamp)
    return live.bucket == STAY and given_on(stamp) > live.expiry


def _is_re_entry(document: Mapping[str, Any]) -> bool:
    """A re-entry permit says how long one may come back, and nothing of the stay."""
    text = f"{document.get('document_type') or ''} {_visa_text(document) or ''}"
    return classify_document(document) is None and (
        _read(document).get("permit_kind") == "imk" or FAMILY_MERP in permit_families(text)
    )


def _is_unread_visa(document: Mapping[str, Any]) -> bool:
    """Filed as a visa, with a text that kita cannot place."""
    return (
        str(document.get("document_type") or "").lower() == "visa"
        and classify_document(document) is None
        and not _is_re_entry(document)
    )


def _end_of(live: _Imm, rows: Sequence[Mapping[str, Any]]) -> tuple[date, int | None]:
    """The last day of this stay and the paper that says it; None for the client card."""
    says = says_the_end(live, _read_all(rows))
    return says.expiry, says.document_id


def _dated(document: Mapping[str, Any]) -> dict[str, Any]:
    """The document with the date that it says, also when that is the last day to enter."""
    read = read_immigration(document)
    return {**document, "expiry_date": read.expiry if read else _as_date(document["expiry_date"])}


def says_a_stay(document: Mapping[str, Any]) -> bool:
    """A permit, a stamp, an exit, an e-visa to enter with, or a visa that kita cannot place."""
    return bool(classify_document(document)) or _is_unread_visa(document)


def of_another(document: Mapping[str, Any], client: Mapping[str, Any]) -> bool:
    """A paper of a stay or a re-entry, on which the name of another person was read."""
    return (says_a_stay(document) or _is_re_entry(document)) and names_another(document, client)


def decide_stay(
    client: Mapping[str, Any],
    documents: Sequence[Mapping[str, Any]],
    *,
    today: date | None = None,
) -> StayDate:
    """The one rule. ``client`` has ``full_name``, ``visa_expiry_date`` and, when it can be a
    company, ``client_type``; the documents are the client's own, not of a relative."""
    today = today or today_wita()
    card = _as_date(client["visa_expiry_date"])
    dated = [d for d in map(_dated, documents) if _usable(d) and d["expiry_date"]]
    misfiled = [d for d in dated if of_another(d, client)]
    papers = [d for d in dated if says_a_stay(d) and d not in misfiled]
    rows = with_a_permit(papers)
    live, entries = _speaks(rows)
    if live is None and card:
        silent = {i.expiry for i in _read_all(rows) if i.bucket == ENTRY}
        silent |= {d["expiry_date"] for d in misfiled}
        waits = any(i.label == VISIT_LABEL or card < today <= i.expiry for i in entries)
        if card not in silent and not waits:
            return StayDate("known", card)
    if live is None and not entries:
        rows = with_a_permit(misfiled)
        live, entries = _speaks(rows)
        if wrong := live or next(iter(entries), None):
            end, document_id = _end_of(wrong, rows)
            return StayDate("misfiled", None, wrong.label, document_id, end)
        return StayDate("unknown")

    if live and live.bucket == EPO:
        # an exit by the last day to enter is the way back in
        entries = [i for i in entries if given_on(live) <= i.expiry]
        if not entries:
            return StayDate("closed", document_id=live.document_id)
    elif live:
        end, document_id = _end_of(live, rows)
        entries = [i for i in entries if takes_over(i, live, end, today)]
        if not entries:
            return StayDate("known", end, live.label, document_id)
    entry = entries[0]
    return StayDate("entry", None, entry.label, entry.document_id, entry.expiry)


def as_paper(row: Mapping[str, Any]) -> dict[str, Any]:
    """A row of ``documents`` for the rule, with the last day to enter of an e-visa as its date."""
    return _dated({**row, "ocr_extracted_data": from_jsonb(row["ocr_extracted_data"])})


async def fetch_stay_dates(
    conn: asyncpg.Connection,
    client_ids: Sequence[int] | None = None,
    *,
    today: date | None = None,
) -> dict[int, StayDate]:
    """``decide_stay`` for these clients, or for every client on the books."""
    today = today or today_wita()
    cards = await conn.fetch(
        """
        SELECT id, full_name, client_type, visa_expiry_date FROM clients
        WHERE deleted_at IS NULL AND ($1::bigint[] IS NULL OR id = ANY($1::bigint[]))
        """,
        client_ids,
    )
    documents: dict[int, list[Mapping[str, Any]]] = defaultdict(list)
    for row in await conn.fetch(
        """
        SELECT id, client_id, document_type, file_name, status, expiry_date,
               issue_date, created_at, deleted_at, is_archived,
               jsonb_build_object('raw_response', jsonb_build_object(
                   'visa_type', ocr_extracted_data->'raw_response'->>'visa_type',
                   'permit_kind', ocr_extracted_data->'raw_response'->>'permit_kind',
                   'entry_deadline', ocr_extracted_data->'raw_response'->>'entry_deadline',
                   'full_name', ocr_extracted_data->'raw_response'->>'full_name',
                   'holder_name', ocr_extracted_data->'raw_response'->>'holder_name'
               )) AS ocr_extracted_data
        FROM documents
        WHERE family_member_id IS NULL AND deleted_at IS NULL
          AND (expiry_date IS NOT NULL
               OR ocr_extracted_data->'raw_response'->>'permit_kind' = 'evisa')
          AND ($1::bigint[] IS NULL OR client_id = ANY($1::bigint[]))
        ORDER BY id
        """,
        client_ids,
    ):
        documents[row["client_id"]].append(as_paper(row))
    return {c["id"]: decide_stay(c, documents[c["id"]], today=today) for c in cards}


async def fetch_open_cases(
    conn: asyncpg.Connection, client_ids: Sequence[int] | None = None
) -> dict[int, dict[str, Any]]:
    """The newest case under way for the client's own next stay, or exit, when there is one."""
    rows = await conn.fetch(
        """
        SELECT DISTINCT ON (p.client_id) p.client_id, p.id, p.status, t.name
        FROM practices p
        JOIN practice_types t ON t.id = p.practice_type_id
          OR (p.practice_type_id IS NULL AND t.code = p.practice_type_code)
        WHERE p.status NOT IN ('completed', 'cancelled', 'expired', 'renewed', 'declined')
          AND p.family_member_id IS NULL AND t.code <> 'kitas_born'
          AND (t.code = ANY($2::text[]) OR t.category = ANY($3::text[]))
          AND ($1::bigint[] IS NULL OR p.client_id = ANY($1::bigint[]))
        ORDER BY p.client_id, p.created_at DESC, p.id DESC
        """,
        client_ids,
        list(_CLOSING_CASES),
        list(_STAY_CATEGORIES),
    )
    return {row["client_id"]: dict(row) for row in rows}
