"""The day a client's stay ends: one answer for whoever has to tell it.

``client_attention`` picks the paper that speaks (``live_permit``). This module adds the completed
cases and the papers of somebody else. In this order, the first that holds:

1. A paper that names another person is not read (``paper_holder``), and neither is a card date that
   repeats it. ``misfiled``: a permit, a visa or a stamp of another person is all that is left.
2. ``closed``: the last thing that happened is an exit: a dated EPO or TSP paper, or a completed EPO
   or TSP case, which count the same. It closes every paper given before it. What can come after it,
   on that day or later: a permit, a completed stay case. A case is often closed weeks after the
   fact: a permit given since an exit case began came after that exit.
3. ``renewed``: a stay case whose permit is not on file was completed near the end of the date that 4
   or 5 would give or, when an exit left nothing to tell, after that exit. The old date is no longer
   true. The permit of a case is on file when one was given since it began: a case closed late does
   not renew the permit it gave. For a KITAS or KITAP case, and for one completed by an e-visa, the
   visit visas and stamps given before it was completed are of the visit that it replaces. An e-visa
   to enter with is no permit. Near the end: after the middle of the paper, for a KITAS, a KITAP or a
   visa to enter with also less than 90 days before its end.
   Many cases are completed by an e-visa, and the new stay comes later: on arrival for an offshore
   KITAS or a visit visa, days later and here for a change of stay (onshore). Until then the person
   is on the stay that they have. So such a case says nothing before the last day of that is over.
4. ``entry``: the papers give only the last day to enter with an e-visa or with a visit visa whose
   stamp (ITK) is not on file, past or to come, and no permit followed it. That day is never an end:
   the paper of the stay is missing. An exit given by that day was the way back in. When a permit is
   on file too, ``takes_over`` tells which of the two speaks. A visit visa that waits for its stamp is
   named before the e-visa of a KITAS.
5. ``known``: the end of the permit that speaks, or of the stamp (ITK) that extends a visit. A stamp
   given after a KITAS or KITAP was over, or after an exit, is of a new visit, also when the visa of
   that visit is not on file.
6. ``unknown``: nothing gives a date. ``case_id`` is then our last completed case for a stay, whose
   permit was never filed.

A file kept as a "visa" whose text kita cannot place may be of another country, or an e-visa to enter
with. It is read, as a visit visa, only when no permit that kita can place speaks.

A case that the client may not see counts like a paper that they may not see: it can silence a date
that is no longer true, and nothing of it is told.

The date on the client card does not say when it was written. It is asked when no permit, stamp or
exit paper speaks, and when the KITAS or KITAP that speaks is over and the card is still to come: the
new permit was never filed. It says nothing when it repeats the last day to enter of an e-visa or the
date of a paper of somebody else, when it is over and the person can still enter with an e-visa, in
the place of a missing stamp and, beside a permit that is over, when it repeats a date of any paper. A
card date still to come is ``known`` whatever the cases say: nothing proves that it is older than they
are. One that is over is ``renewed`` or ``closed`` when the last case was completed near it or later.

The date typed on a relative has a type, which the client card has not. One of a KITAS or KITAP, still
to come, that repeats no paper, gives way to an exit and to a dated KITAS or KITAP that still runs,
not to a visit nor to a completed stay case, which are older than it. One of a re-entry permit says
nothing of the stay.

Nothing is stored: a new paper changes the answer at once, for every reader that asks here.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, timedelta
from typing import Any, Literal, NamedTuple

import asyncpg

from backend.app.utils.json_utils import from_jsonb
from backend.services.crm.client_attention import (
    ENTRY,
    EPO,
    ITK,
    STAY,
    VISIT,
    VISIT_LABEL,
    _as_date,
    _Imm,
    _read,
    _usable,
    _visa_text,
    classify_document,
    classify_immigration,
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

State = Literal["known", "renewed", "closed", "entry", "misfiled", "unknown"]

#: A KITAS renewal is completed at most this long before the old permit ends.
_RENEWAL_WINDOW = timedelta(days=90)
#: No visit is given for less. So a visit case completed nearer than this to a date did not give it,
#: unless somebody closed it late: two days are enough for a visit of 30 days.
_SHORTEST_VISIT = timedelta(days=28)
_CLOSING_CASES = ("other_epo", "other_erp")
#: The cases that are completed with the new permit in hand: an extension, a KITAP, a bridging visa.
#: The others are completed by an e-visa (``bonus_trigger`` in ``delivery_catalog.csv``).
PERMIT_IN_HAND = re.compile(
    r"^(ext|extension|kitap)_|_(extend|extension)$|^(visa_bridging|kitas_born)$"
)
_DATES = ("issue_date", "expiry_date", "created_at")


class Case(NamedTuple):
    """An immigration case of the client, completed by the day on which the rule is asked."""

    id: int
    began_on: date
    completed_on: date  # the day somebody closed it, which can be weeks after its permit was given
    closes: bool  # an exit, not a new stay
    to_reside: bool = False  # for a KITAS or KITAP
    to_enter: bool = False  # completed by an e-visa: the new stay is still to come


class StayDate(NamedTuple):
    """When the stay of a client ends, and what says so."""

    state: State
    end: date | None = None  # only a date that is true today
    label: str | None = None  # KITAS, KITAP or Visit visa; EPO when misfiled
    document_id: int | None = None  # the paper that says it; None: the client card, or nothing
    old_date: date | None = None  # its day, or that of the card, when it is not the end of the stay
    case_id: int | None = None  # the completed case that is newer than what is on file


def with_a_permit(documents: Iterable[Mapping[str, Any]], today: date) -> list[Mapping[str, Any]]:
    """The documents for the rule of kita, which starts from a permit it can read.

    A "visa" that kita cannot place is a visit visa when no other permit speaks. A stamp (ITK) of a
    visit whose visa is not on file stands for a visa given with it.
    """
    rows = list(documents)
    live = live_permit(read_all(rows))
    if live is None or live.bucket == EPO:
        rows = [_as_a_visit(d) for d in rows]
        live = live_permit(read_all(rows))
    stamped = [
        {**{key: d.get(key) for key in _DATES}, "document_type": "visit visa"}
        for d in rows
        if (stamp := read_immigration(d))
        and stamp.bucket == ITK
        and _is_a_new_visit(stamp, live, today)
    ]
    return rows + stamped


def read_all(documents: Iterable[Mapping[str, Any]]) -> list[_Imm]:
    return visits_to_come([i for i in map(read_immigration, documents) if i])


def _speaks(rows: Sequence[Mapping[str, Any]]) -> tuple[_Imm | None, list[_Imm]]:
    """The permit or exit that speaks, and the visas to enter with that no permit followed. First the
    visit visas, and in each group the last day to enter that is the furthest.

    Somebody can extend a visit and still be about to enter with an e-visa: only a permit that is on
    file follows it, not a stamp that stands for one.
    """
    read = read_all(rows)
    entries = to_enter_with([i for i in read if i.document_id])
    entries.sort(key=lambda i: (i.label == VISIT_LABEL, i.expiry, given_on(i), i.uploaded))
    return live_permit(read), entries[::-1]


def _is_a_new_visit(stamp: _Imm, live: _Imm | None, today: date) -> bool:
    """A stamp extends a visit, and nobody is on a visit during a KITAS or after an exit. One dated
    after the end of a KITAS that is not over yet was typed wrong."""
    if live is None:
        return True
    if live.bucket == EPO:
        return not given_after(live, stamp)
    return live.bucket == STAY and live.expiry < min(today, given_on(stamp))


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


def _as_a_visit(document: Mapping[str, Any]) -> Mapping[str, Any]:
    return {**document, "document_type": "visit visa"} if _is_unread_visa(document) else document


def _last(cases: Iterable[Case]) -> Case | None:
    """On one day the exit comes before a new stay."""
    return max(cases, key=lambda c: (c.completed_on, not c.closes, c.id), default=None)


def _end_of(live: _Imm, rows: Sequence[Mapping[str, Any]]) -> tuple[date, int | None]:
    """The last day of this stay and the paper that says it; None for the client card."""
    says = says_the_end(live, read_all(rows))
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


def _given(rows: Iterable[Mapping[str, Any]]) -> list[_Imm]:
    """The permits and stamps with the day they were given. An e-visa to enter with is not the
    permit of a case."""
    return [i for i in read_all(rows) if i.issue and i.bucket not in (EPO, ENTRY)]


def exit_papers(
    cases: Iterable[Case], documents: Iterable[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """A completed exit, as the exit paper that it gave.

    It is of the day that the case was completed, unless a permit was given while the case was under
    way: that one came after the exit, and the case was closed late.
    """
    given = [i.issue for i in _given(map(_as_a_visit, documents))]
    days = [
        c.began_on if any(c.began_on <= day <= c.completed_on for day in given) else c.completed_on
        for c in cases
        if c.closes
    ]
    return [{"document_type": "epo", "issue_date": d, "expiry_date": d} for d in days]


def _still_to_file(
    cases: Iterable[Case], rows: Iterable[Mapping[str, Any]], today: date
) -> list[Case]:
    """The completed stay cases whose permit is not on file: none was given since the case began. A
    paper with a day still to come was typed wrong, and is the permit of no case."""
    given = [i for i in _given(rows) if i.issue <= today]

    def since(case: Case, paper: _Imm) -> date:
        # The stamps of a visit can be given while the KITAS that replaces it is under way, or the
        # visa to come back with.
        of_the_visit = (case.to_reside or case.to_enter) and paper.bucket in (VISIT, ITK)
        return case.completed_on if of_the_visit else case.began_on

    return [c for c in cases if not c.closes and not any(i.issue >= since(c, i) for i in given)]


def _renewed_by(cases: Iterable[Case], said: _Imm, end: date) -> Case | None:
    """The last of these cases that is newer than the paper that gives ``end``, or None."""
    # A case can be opened after its permit was given, and a permit can have no issue date: only the
    # second half of the paper's life can hold its renewal.
    since = given_on(said)
    renews_from = since + (end - since) / 2
    if said.bucket in (STAY, ENTRY):
        renews_from = max(renews_from, end - _RENEWAL_WINDOW)
    return _last(c for c in cases if c.completed_on > renews_from)


def _by_the_card(card: date, cases: Iterable[Case], today: date) -> StayDate:
    """What the date on the client card says when no paper speaks."""
    if card < today and (last := _last(cases)):
        near = _RENEWAL_WINDOW if last.to_reside or last.closes else _SHORTEST_VISIT
        if last.completed_on > card - near:
            return StayDate("closed" if last.closes else "renewed", old_date=card, case_id=last.id)
    return StayDate("known", card)


def _is_on_a_paper(day: date, documents: Iterable[Mapping[str, Any]]) -> bool:
    """A paper says this day, also one that is hidden, archived, rejected or deleted."""
    return any(
        day in (_as_date(d.get("expiry_date")), _as_date(_read(d).get("entry_deadline")))
        for d in documents
    )


def _permit_kind(typed: str | None) -> str | None:
    """KITAS or KITAP, when the type typed beside a date says one of the two."""
    read = classify_immigration("visa", typed)
    return read[1] if read and read[0] == STAY else None


def _a_permit_speaks(told: StayDate, today: date) -> bool:
    """A dated KITAS or KITAP that still runs, whatever the rule says of it."""
    day = told.end or told.old_date
    return bool(told.document_id and told.label in ("KITAS", "KITAP") and day >= today)


def _permit_kind(typed: str | None) -> str | None:
    """KITAS or KITAP, when the type typed beside a date says one of the two."""
    read = classify_immigration("visa", typed)
    return read[1] if read and read[0] == STAY else None


def _a_permit_speaks(told: StayDate, today: date) -> bool:
    """A dated KITAS or KITAP that still runs, whatever the rule says of it."""
    day = told.end or told.old_date
    return bool(told.document_id and told.label in ("KITAS", "KITAP") and day >= today)


def decide_stay(
    client: Mapping[str, Any],
    documents: Sequence[Mapping[str, Any]],
    cases: Sequence[Case] = (),
    *,
    today: date | None = None,
    with_deleted: bool = False,
) -> StayDate:
    """The one rule. ``client`` has ``full_name``, ``visa_expiry_date`` and, when it can be a
    company, ``client_type``; the documents and the cases are of that one person. For a relative the
    date typed on the relative plays the part of the client card, and ``card_type`` is the type typed
    beside it.

    ``with_deleted``: the deleted papers are among ``documents``. Only then can the card speak beside
    a permit that is over, because its date can be the one of a paper that somebody deleted.
    """
    today = today or today_wita()
    typed = client.get("card_type")
    if typed and _is_re_entry({"document_type": "visa", **_reading(typed)}):
        client = {**client, "visa_expiry_date": None}
    told = _by_the_papers(client, documents, cases, today, with_deleted)
    card = _as_date(client["visa_expiry_date"])
    kind = _permit_kind(typed)
    if (
        with_deleted
        and kind
        and card
        and card >= today
        and told.state != "closed"
        and not _a_permit_speaks(told, today)
        and not _is_on_a_paper(card, documents)
    ):
        return StayDate("known", card, kind)
    return told


def _reading(visa_type: str) -> dict[str, Any]:
    return {"ocr_extracted_data": {"raw_response": {"visa_type": visa_type}}}


def _by_the_papers(
    client: Mapping[str, Any],
    documents: Sequence[Mapping[str, Any]],
    cases: Sequence[Case],
    today: date,
    with_deleted: bool,
) -> StayDate:
    card = _as_date(client["visa_expiry_date"])
    dated = [d for d in map(_dated, documents) if _usable(d) and d["expiry_date"]]
    misfiled = [d for d in dated if of_another(d, client)]
    papers = [d for d in dated if says_a_stay(d) and d not in misfiled]
    rows = with_a_permit(papers, today)
    live, entries = _speaks(rows)
    if live is None and card:
        silent = {i.expiry for i in read_all(rows) if i.bucket == ENTRY}
        silent |= {d["expiry_date"] for d in misfiled}
        waits = any(i.label == VISIT_LABEL or card < today <= i.expiry for i in entries)
        if card not in silent and not waits:
            return _by_the_card(card, cases, today)
    if live is None and not entries:
        last = _last(cases)
        if last and last.closes:
            return StayDate("closed", case_id=last.id)
        rows = with_a_permit(misfiled, today)
        live, entries = _speaks(rows)
        if wrong := live or next(iter(entries), None):
            end, document_id = _end_of(wrong, rows)
            return StayDate("misfiled", None, wrong.label, document_id, end)
        return StayDate("unknown", case_id=last and last.id)

    # What an exit closes; an exit paper speaks for itself.
    old = live or entries[0]
    closed = (None, old.document_id, None)
    if old.bucket != EPO:
        closed = (old.label, *reversed(_end_of(old, rows)))
    rows = with_a_permit([*papers, *exit_papers(cases, papers)], today)
    renewals = _still_to_file(cases, rows, today)
    live, entries = _speaks(rows)
    if live and live.bucket == EPO:
        # an exit by the last day to enter is the way back in
        entries = [i for i in entries if given_on(live) <= i.expiry]
        if not entries:
            last = _last(
                c for c in cases if c.completed_on >= given_on(live) and (c.closes or c in renewals)
            )
            if last is None or last.closes:
                return StayDate("closed", None, *closed, last and last.id)
            if all((classify_document(d) or (None,))[0] == EPO for d in papers):
                return StayDate("unknown", case_id=last.id)  # no stay on file had a day
            return StayDate("renewed", None, *closed, last.id)
    elif live:
        end, document_id = _end_of(live, rows)
        entries = [i for i in entries if takes_over(i, live, end, today)]

    if entries:
        live, end, document_id = entries[0], entries[0].expiry, entries[0].document_id
    said = next(i for i in read_all(rows) if i.document_id == document_id)
    over = live.bucket == STAY and end < today
    if with_deleted and card and over and card >= today and not _is_on_a_paper(card, documents):
        return StayDate("known", card)
    if case := _renewed_by((c for c in renewals if end < today or not c.to_enter), said, end):
        return StayDate("renewed", None, live.label, document_id, end, case.id)
    if entries:
        return StayDate("entry", None, live.label, document_id, end)
    return StayDate("known", end, live.label, document_id)


def as_paper(row: Mapping[str, Any]) -> dict[str, Any]:
    """A row of ``documents`` for the rule, with the last day to enter of an e-visa as its date."""
    return _dated({**row, "ocr_extracted_data": from_jsonb(row["ocr_extracted_data"])})


async def fetch_stay_dates(
    conn: asyncpg.Connection,
    client_ids: Sequence[int] | None = None,
    *,
    today: date | None = None,
    relatives: bool = False,
) -> dict[int, StayDate]:
    """``decide_stay`` for these clients, or for every client on the books.

    With ``relatives``, for the relatives of those clients instead, by the id of the relative.
    """
    today = today or today_wita()
    person, about = _whose(relatives)
    cards = await conn.fetch(
        """
        SELECT fm.id, fm.full_name, fm.visa_expiry AS visa_expiry_date,
               fm.current_visa_type AS card_type
        FROM client_family_members fm JOIN clients c ON c.id = fm.client_id
        WHERE c.deleted_at IS NULL AND ($1::bigint[] IS NULL OR fm.client_id = ANY($1::bigint[]))
        """
        if relatives
        else """
        SELECT id, full_name, client_type, visa_expiry_date FROM clients
        WHERE deleted_at IS NULL AND ($1::bigint[] IS NULL OR id = ANY($1::bigint[]))
        """,
        client_ids,
    )
    documents: dict[int, list[Mapping[str, Any]]] = defaultdict(list)
    for row in await conn.fetch(
        f"""
        SELECT id, {person} AS person, document_type, file_name, status, expiry_date,
               issue_date, created_at, deleted_at, is_archived,
               jsonb_build_object('raw_response', jsonb_build_object(
                   'visa_type', ocr_extracted_data->'raw_response'->>'visa_type',
                   'permit_kind', ocr_extracted_data->'raw_response'->>'permit_kind',
                   'entry_deadline', ocr_extracted_data->'raw_response'->>'entry_deadline',
                   'full_name', ocr_extracted_data->'raw_response'->>'full_name',
                   'holder_name', ocr_extracted_data->'raw_response'->>'holder_name'
               )) AS ocr_extracted_data
        FROM documents
        WHERE family_member_id {about}
          AND (expiry_date IS NOT NULL
               OR ocr_extracted_data->'raw_response'->>'permit_kind' = 'evisa')
          AND ($1::bigint[] IS NULL OR client_id = ANY($1::bigint[]))
        ORDER BY id
        """,
        client_ids,
    ):
        documents[row["person"]].append(as_paper(row))
    cases = await fetch_completed_cases(conn, client_ids, today=today, relatives=relatives)
    return {
        c["id"]: decide_stay(
            c, documents[c["id"]], cases.get(c["id"], ()), today=today, with_deleted=True
        )
        for c in cards
    }


def _whose(relatives: bool) -> tuple[str, str]:
    """The column that names the person, and what ``family_member_id`` is on their rows."""
    return ("family_member_id", "IS NOT NULL") if relatives else ("client_id", "IS NULL")


async def fetch_completed_cases(
    conn: asyncpg.Connection,
    client_ids: Sequence[int] | None = None,
    *,
    today: date,
    relatives: bool = False,
) -> dict[int, list[Case]]:
    """The client's own cases that gave a stay or closed one, completed by ``today`` in Bali.

    An old case can have the code of its type and not its id. The KITAS of a newborn is not of the
    parent, also when nobody linked its case to the child. With ``relatives``, the cases of the
    relatives instead, by the id of the relative.
    """
    person, about = _whose(relatives)
    cases: dict[int, list[Case]] = defaultdict(list)
    for row in await conn.fetch(
        f"""
        SELECT p.{person} AS person, p.id, t.code = ANY($2::text[]) AS closes,
               t.category IN ('kitas', 'kitap') AS to_reside, t.code !~ $4 AS to_enter,
               LEAST(p.start_date::date,
                     (p.inquiry_date AT TIME ZONE 'Asia/Makassar')::date,
                     (p.created_at AT TIME ZONE 'Asia/Makassar')::date,
                     (p.completion_date AT TIME ZONE 'Asia/Makassar')::date) AS began_on,
               (p.completion_date AT TIME ZONE 'Asia/Makassar')::date AS completed_on
        FROM practices p
        JOIN practice_types t ON t.id = p.practice_type_id
          OR (p.practice_type_id IS NULL AND t.code = p.practice_type_code)
        WHERE p.status = 'completed'
          AND (p.completion_date AT TIME ZONE 'Asia/Makassar')::date <= $3
          AND p.family_member_id {about} AND (p.family_member_id IS NOT NULL OR t.code <> 'kitas_born')
          AND (t.code = ANY($2::text[])
               OR t.category IN ('visa', 'kitas', 'kitap', 'single_entry_visa',
                                 'multiple_entry_visa', 'visa_extension'))
          AND ($1::bigint[] IS NULL OR p.client_id = ANY($1::bigint[]))
        """,
        client_ids,
        list(_CLOSING_CASES),
        today,
        PERMIT_IN_HAND.pattern,
    ):
        case = Case(**{field: row[field] for field in Case._fields})
        cases[row["person"]].append(case)
    return cases
