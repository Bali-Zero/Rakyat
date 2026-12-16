"""A slot waits for another practice of its case, the one whose result is that paper (D4d).

A dependent's permit needs the sponsor's permit, a personal tax number needs the person's stay
permit, a venue certificate needs the company's business number: the link between the two services
names the paper (``service_links.needs_document_type``). When the practice that produces it is in
the same case, the paper is not the client's to send. Like a reuse proposal (D4a), a wait is
computed at every read and never stored: production records almost no link openings and cases are
also put together by hand.

Slot ``r`` of practice ``P`` waits for practice ``Q`` when ``P`` is open and in a case, ``r`` is
pending with no file, ``Q`` is another open member of the case for the same client, and an active
link from a group holding ``Q``'s type to a group holding ``P``'s type needs ``r``'s document type.
A completed ``Q`` still counts while its result is to follow (D4d4): a visa follow-up of ``Q`` is
open (``practice_visa_followups.fulfilled_at`` is null, as for a stay permit issued after entry),
``r``'s paper is one ``document_reuse.DELIVERED_ANSWERS`` names, and no delivered document of ``Q``
answers it (``document_reuse.delivered_answers_sql``). Once one does, the slot no longer waits for
``Q``, and that document can be proposed for it instead (D4d3). The same table says whose the paper
is: when it is the holder's own stay permit, only a practice of ``P``'s person counts; when it is
the permit of the spouse or parent the applicant follows, only a practice of another person.
Several candidates are ranked: ``Q`` opened ``P`` through such a link (0), ``Q`` is of the same person
as ``P`` (1), ``Q`` is of the client in person (2), any other member (3). The best rank wins only if
no other candidate shares it; a tie leaves the slot waiting for nobody. As for a reuse proposal
(D4a), a practice the caller may not see is not a candidate and changes nothing: the choice is
made among the others.
"""

from itertools import groupby

import asyncpg

from backend.app.deps.process_access import assignment_clause
from backend.services.crm.admin_document_visibility import admin_document_not_deleted_clause
from backend.services.crm.card_documents import _is_closed
from backend.services.crm.document_reuse import DELIVERED_ANSWERS, delivered_answers_sql

_WHOSE = {slot: whose for slot, _, whose in DELIVERED_ANSWERS}
_ANSWERED = ", ".join(f"'{slot}'" for slot in _WHOSE)
_SAME = ", ".join(f"'{slot}'" for slot, whose in _WHOSE.items() if whose == "same")
_OTHER = ", ".join(f"'{slot}'" for slot, whose in _WHOSE.items() if whose == "other")


async def waits_for_practice(
    conn: asyncpg.Connection,
    practice_id: int,
    owners: list[str] | None,
    *,
    client_view: bool = False,
) -> dict | None:
    """The slots of the practice that wait for another practice of its case, in slot order.

    None when the practice does not exist; ``available`` false (and no slot) when it is closed or in
    no case. ``owners`` are the caller's assignees (``process_assignees``; None sees everything).
    Each slot names the practice it waits for, its service, its status and its person
    (``from_person`` is the client's or the family member's name, null when blank or when the family
    member row is of another client; ``from_is_client`` is true for the client in person).
    ``client_view`` is the client portal's read: a practice hidden from the client
    (``client_visible`` false; NULL and true show) is not a candidate, left out before the ranking."""
    practice = await conn.fetchrow(
        """SELECT p.status, m.case_id FROM practices p
           LEFT JOIN practice_case_members m ON m.practice_id = p.id WHERE p.id = $1""",
        practice_id,
    )
    if practice is None:
        return None
    if _is_closed(practice["status"]) or practice["case_id"] is None:
        return {"available": False, "slots": []}
    params = [practice_id]
    scope = assignment_clause(owners, params, "q.assigned_to")
    rows = await conn.fetch(_rows_sql(scope, "p.id = $1", client_view=client_view), *params)
    return {"available": True, "slots": _winners(rows, lambda row: row["slot_id"])}


def _rows_sql(
    scope: str,
    where: str,
    *,
    lead: str = "",
    order: str = "r.id, rank, q.id",
    client_view: bool = False,
) -> str:
    """The candidates of the slots of the practices ``where`` picks (alias ``p``). ``lead`` adds
    columns in front of the slot's; ``order`` must sort a practice's slots together."""
    live = admin_document_not_deleted_clause("d")
    hidden = "\n          AND q.client_visible IS NOT FALSE" if client_view else ""
    return f"""
        SELECT {lead}r.id AS slot_id, r.document_type, r.document_label,
               q.id AS from_practice_id, qt.name AS from_service, q.status AS from_status,
               NULLIF(BTRIM(CASE WHEN q.family_member_id IS NULL THEN c.full_name
                                 ELSE fm.full_name END), '') AS from_person,
               q.family_member_id IS NULL AS from_is_client,
               CASE WHEN EXISTS (
                   SELECT 1 FROM practice_link_openings o
                   JOIN service_links ol ON ol.id = o.link_id AND ol.active
                     AND ol.needs_document_type = r.document_type
                   JOIN service_group_members ofm ON ofm.group_key = ol.from_group
                     AND ofm.practice_type_id = q.practice_type_id
                   JOIN service_group_members otm ON otm.group_key = ol.to_group
                     AND otm.practice_type_id = p.practice_type_id
                   WHERE o.practice_id = q.id AND o.opened_practice_id = p.id
               ) THEN 0
               WHEN q.family_member_id IS NOT DISTINCT FROM p.family_member_id THEN 1
               WHEN q.family_member_id IS NULL THEN 2 ELSE 3 END AS rank,
               (TRUE{scope}) AS visible,
               (LOWER(BTRIM(q.status)) = 'completed'
                AND r.document_type IN ({_ANSWERED})
                AND EXISTS (
                    SELECT 1 FROM practice_visa_followups f
                    WHERE f.practice_id = q.id AND f.fulfilled_at IS NULL
                )
                AND NOT EXISTS ({delivered_answers_sql(live)})) AS to_follow
        FROM practices p
        JOIN practice_case_members member ON member.practice_id = p.id
        JOIN practice_required_documents r ON r.practice_id = p.id
        JOIN practice_case_members other ON other.case_id = member.case_id
        JOIN practices q ON q.id = other.practice_id AND q.id <> p.id
                          AND q.client_id = p.client_id
        LEFT JOIN practice_types qt ON qt.id = q.practice_type_id
        LEFT JOIN clients c ON c.id = q.client_id
        LEFT JOIN client_family_members fm ON fm.id = q.family_member_id
                                         AND fm.client_id = q.client_id
        WHERE {where} AND r.status = 'pending' AND r.uploaded_file_id IS NULL{hidden}
          AND NOT (r.document_type IN ({_SAME})
                   AND q.family_member_id IS DISTINCT FROM p.family_member_id)
          AND NOT (r.document_type IN ({_OTHER})
                   AND q.family_member_id IS NOT DISTINCT FROM p.family_member_id)
          AND EXISTS (
              SELECT 1 FROM service_links l
              JOIN service_group_members src ON src.group_key = l.from_group
                  AND src.practice_type_id = q.practice_type_id
              JOIN service_group_members dst ON dst.group_key = l.to_group
                  AND dst.practice_type_id = p.practice_type_id
              WHERE l.active AND l.needs_document_type = r.document_type
          )
        ORDER BY {order}
        """


def _winners(rows: list, group_key) -> list[dict]:
    """One row per slot: the best candidate, unless another candidate shares its rank."""
    slots = []
    for _, group in groupby(rows, key=group_key):
        candidates = [
            row
            for row in group
            if row["visible"] and (not _is_closed(row["from_status"]) or row["to_follow"])
        ]
        if not candidates:
            continue
        winner = candidates[0]
        if len(candidates) > 1 and candidates[1]["rank"] == winner["rank"]:
            continue
        slots.append(
            {
                k: v
                for k, v in dict(winner).items()
                if k not in ("rank", "visible", "to_follow", "for_practice")
            }
        )
    return slots


async def waits_for_practices(
    conn: asyncpg.Connection, owners: list[str] | None, statuses: list[str]
) -> dict[int, list[dict]]:
    """The slots that wait for another practice of their case, for every practice the caller may see
    whose status is one of ``statuses`` (exact), by practice id: what ``waits_for_practice`` gives
    each of them, in one statement. A practice with no waiting slot is not a key."""
    params: list = [list(statuses)]
    scope = assignment_clause(owners, params, "q.assigned_to")
    own = assignment_clause(owners, params, "p.assigned_to")
    rows = await conn.fetch(
        _rows_sql(
            scope,
            f"p.status = ANY($1::text[]){own}",
            lead="p.id AS for_practice, ",
            order="p.id, r.id, rank, q.id",
        ),
        *params,
    )
    found: dict[int, list[dict]] = {}
    for key, group in groupby(rows, key=lambda row: row["for_practice"]):
        slots = _winners(list(group), lambda row: row["slot_id"])
        if slots:
            found[key] = slots
    return found
