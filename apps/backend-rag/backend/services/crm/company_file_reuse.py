"""A paper already typed on the practice's subject company is offered for a slot, and a person picks it.

The header, the desk and the summary of staff count such a slot with the other proposals
(``reuse_to_confirm_with_company``, ``company_slots_to_confirm``). Staff only: the client portal never reads this module (``reuse_proposals_for_practice`` with
``include_intake=False`` is the portal's, and it is untouched). The company source never enters the
list ``proposals`` of ``document_reuse``; it has its own keys, ``company_proposals`` and
``company_confirmed``, so the page that parses ``proposals`` is not affected.

A slot gets a company proposal when the practice has a subject that its client is still actively
linked to, the slot is pending with no file, its card row says ``reuse = 'client_file'`` and no
case source (delivered, case, carried) already answers it. The company papers whose type answers
the card key are ``service_document_company_types``. A paper counts while its row is live (not
deleted, not archived, ``status = 'active'``) and not expired; one a person declined for this
slot is not offered again.

No paper is marked as the proposal: a company typed from a Drive sync can hold many papers under
one type, so ``options`` lists them newest first, at most ``OPTIONS_CAP``, with ``total`` the real
count, and the person names the one they mean. For ``company_deed`` the amendments are listed beside
(``amendments``) and cannot be confirmed for this slot.

Confirming makes the slot ``verified`` with no file and logs the decision; it is withdrawn when the
subject changes (``practice_company_withdrawal``). A slot set to ``verified`` by hand without a file
over an unended confirmation is the company's paper by that rule, and a change of subject puts it
back to ``pending``. The same card keys sit on visa cards, so a visa practice that has a subject is
offered company papers too. Confirming shows the slot as ``verified`` in the portal, like any
confirmation without a file.
"""

from __future__ import annotations

import sys
from typing import Any

import asyncpg

from backend.app.core.config import settings
from backend.app.deps.process_access import assignment_clause
from backend.services.crm.card_documents import _is_closed, practice_card_state
from backend.services.crm.document_reuse import (
    DocumentReuseRefused,
    reuse_proposals_for_practice,
    reuse_proposals_to_confirm,
)
from backend.services.crm.practice_subject_company import ACTIVE_LINK_SQL
from backend.services.crm.service_cards import seeding_armed_for

OPTIONS_CAP = 50
_AMENDMENTS = {("company_deed", "akta_perubahan")}

# The one eligibility of a company paper for a slot, shared by the read of one practice and the
# set-based one: the joins, then the WHERE. Aliases: p practice, s subject, r slot, cd paper.
_ELIGIBLE_JOINS = """
    FROM practices p
    JOIN practice_subject_company s ON s.practice_id = p.id
    JOIN practice_required_documents r ON r.practice_id = p.id
         AND r.status = 'pending' AND r.uploaded_file_id IS NULL
    JOIN service_card_documents card ON card.practice_type_id = p.practice_type_id
         AND card.document_type = r.document_type AND card.active AND card.reuse = 'client_file'
    JOIN service_document_company_types m ON m.document_type = r.document_type
    JOIN company_documents cd ON cd.company_id = s.company_id
         AND cd.document_type = m.company_document_type
"""
_ELIGIBLE_WHERE = f"""
    EXISTS (SELECT 1 FROM client_company_links l
            WHERE l.client_id = p.client_id AND l.company_id = s.company_id AND {ACTIVE_LINK_SQL})
    AND cd.deleted_at IS NULL AND NOT cd.is_archived AND cd.status = 'active'
    AND (cd.expiry_date IS NULL OR cd.expiry_date >= CURRENT_DATE)
    AND NOT EXISTS (SELECT 1 FROM practice_company_document_reuse_decisions x
                    WHERE x.practice_id = p.id AND x.document_type = r.document_type
                      AND x.company_document_id = cd.id AND x.state = 'declined')
"""


def _changed() -> DocumentReuseRefused:
    return DocumentReuseRefused(
        "proposal_changed", "The proposal for this document has changed. Read the list again."
    )


def _option(row: asyncpg.Record) -> dict[str, Any]:
    return {
        "company_document_id": row["company_document_id"],
        "company_document_type": row["company_document_type"],
        "file_name": row["file_name"],
        "fiscal_year": row["fiscal_year"],
        "expiry_date": row["expiry_date"],
    }


async def company_proposals_for_practice(
    conn: asyncpg.Connection, practice_id: int, owners: list[str] | None
) -> list[dict[str, Any]]:
    """One group per slot that has company papers to pick from, in slot order; none when the card is
    not usable. ``owners`` is the caller's assignees, as for ``reuse_proposals_for_practice``."""
    _practice, usable = await practice_card_state(conn, practice_id)
    if not usable:
        return []
    case = await reuse_proposals_for_practice(conn, practice_id, owners, include_intake=False)
    taken = {p["slot_id"] for p in case["proposals"]} if case and case["available"] else set()
    rows = await conn.fetch(
        f"""
        SELECT r.id AS slot_id, r.document_type,
               COALESCE(NULLIF(r.document_label, ''), r.document_type) AS label,
               s.company_id, cd.id AS company_document_id,
               cd.document_type AS company_document_type,
               cd.file_name, cd.fiscal_year, cd.expiry_date
        {_ELIGIBLE_JOINS}
        WHERE p.id = $1 AND {_ELIGIBLE_WHERE}
        ORDER BY r.id, cd.created_at DESC, cd.id DESC
        """,
        practice_id,
    )
    groups: dict[int, dict[str, Any]] = {}
    for row in rows:
        if row["slot_id"] in taken:
            continue
        group = groups.setdefault(
            row["slot_id"],
            {
                "slot_id": row["slot_id"],
                "document_type": row["document_type"],
                "label": row["label"],
                "company_id": row["company_id"],
                "options": [],
                "total": 0,
                "amendments": [],
            },
        )
        if (row["document_type"], row["company_document_type"]) in _AMENDMENTS:
            if len(group["amendments"]) < OPTIONS_CAP:
                group["amendments"].append(_option(row))
            continue
        group["total"] += 1
        if len(group["options"]) < OPTIONS_CAP:
            group["options"].append(_option(row))
    return [g for g in groups.values() if g["options"]]


async def company_slots_to_confirm(
    conn: asyncpg.Connection, owners: list[str] | None, *, practice_id: int | None = None
) -> list[dict[str, Any]]:
    """One row per slot with a company paper to pick from, on the practices in the caller's scope,
    highest practice id first. Open, armed, card active and client not deleted are judged as
    ``reuse_proposals_to_confirm`` judges them; an amendment alone does not make a slot count. A slot
    a case source also answers is listed here too: the caller merges by ``slot_id``."""
    if not (getattr(settings, "service_cards_seeding_codes", "") or "").strip():
        return []
    params: list = []
    scope = assignment_clause(owners, params, "p.assigned_to")
    if practice_id is not None:
        params.append(practice_id)
        scope += f" AND p.id = ${len(params)}"
    rows = await conn.fetch(
        f"""
        SELECT DISTINCT p.id AS practice_id, p.status, pt.code, c.id AS client_id,
               c.full_name AS client_name, pt.name AS service, r.id AS slot_id, r.document_type,
               COALESCE(NULLIF(r.document_label, ''), r.document_type) AS label,
               cd.document_type AS company_document_type
        {_ELIGIBLE_JOINS}
        JOIN clients c ON c.id = p.client_id AND c.deleted_at IS NULL
        JOIN practice_types pt ON pt.id = p.practice_type_id
        JOIN service_cards sc ON sc.practice_type_id = p.practice_type_id AND sc.active
        WHERE {_ELIGIBLE_WHERE}{scope}
        ORDER BY p.id DESC, r.id
        """,
        *params,
    )
    slots: dict[int, dict[str, Any]] = {}
    for row in rows:
        if (
            (row["document_type"], row["company_document_type"]) in _AMENDMENTS
            or _is_closed(row["status"])
            or not seeding_armed_for(row["code"])
        ):
            continue
        slots.setdefault(row["slot_id"], dict(row))
    return list(slots.values())


async def reuse_to_confirm_with_company(
    conn: asyncpg.Connection, owners: list[str] | None, *, limit: int
) -> dict:
    """``reuse_proposals_to_confirm`` with the company slots added, merged by ``slot_id``: a slot
    already listed keeps its item and counts once. ``limit`` cuts the practices after the merge."""
    found = await reuse_proposals_to_confirm(conn, owners, limit=sys.maxsize)
    practices = {p["practice_id"]: p for p in found["practices"]}
    listed = {item["slot_id"] for p in practices.values() for item in p["proposals"]}
    total = found["total_proposals"]
    for row in await company_slots_to_confirm(conn, owners):
        if row["slot_id"] in listed:
            continue
        total += 1
        practice = practices.setdefault(
            row["practice_id"],
            {
                **{k: row[k] for k in ("practice_id", "client_id", "client_name", "service")},
                "proposals": [],
            },
        )
        practice["proposals"].append(
            {
                "slot_id": row["slot_id"],
                "document_type": row["document_type"],
                "label": row["label"],
                "from_practice_id": 0,
                "from_service": None,
                "source": "company",
            }
        )
    ordered = sorted(practices.values(), key=lambda p: p["practice_id"], reverse=True)
    for practice in ordered:
        practice["proposals"].sort(key=lambda item: item["slot_id"])
    return {"practices": ordered[:limit], "total_proposals": total}


async def company_confirmed_for_practice(
    conn: asyncpg.Connection, practice_id: int
) -> list[dict[str, Any]]:
    """The slots filled from the company file now: ``verified``, no file, and the latest confirmation
    of the slot, unended, names the practice's current subject. ``removed`` says the paper is gone."""
    rows = await conn.fetch(
        """
        SELECT r.id AS slot_id, r.document_type, d.company_id, d.company_document_id,
               d.decided_by, d.decided_at, cd.document_type AS company_document_type, cd.file_name,
               (d.company_document_id IS NULL OR cd.id IS NULL
                OR cd.deleted_at IS NOT NULL OR cd.is_archived) AS removed
        FROM practice_required_documents r
        JOIN practice_subject_company s ON s.practice_id = r.practice_id
        JOIN LATERAL (SELECT x.* FROM practice_company_document_reuse_decisions x
                      WHERE x.practice_id = r.practice_id AND x.document_type = r.document_type
                        AND x.state = 'confirmed'
                      ORDER BY x.id DESC LIMIT 1) d ON d.company_id = s.company_id
        LEFT JOIN company_documents cd ON cd.id = d.company_document_id
        WHERE r.practice_id = $1 AND r.status = 'verified' AND r.uploaded_file_id IS NULL
          AND NOT EXISTS (SELECT 1 FROM practice_company_document_reuse_decisions w
                          WHERE w.ends_decision_id = d.id)
        ORDER BY r.id
        """,
        practice_id,
    )
    return [dict(row) for row in rows]


async def reuse_read_with_company(
    conn: asyncpg.Connection, practice_id: int, owners: list[str] | None
) -> dict | None:
    """``reuse_proposals_for_practice`` as it is, plus the two company keys; None when no practice."""
    result = await reuse_proposals_for_practice(conn, practice_id, owners)
    if result is None:
        return None
    return {
        **result,
        "company_proposals": await company_proposals_for_practice(conn, practice_id, owners),
        "company_confirmed": await company_confirmed_for_practice(conn, practice_id),
    }


async def _read_after(conn: asyncpg.Connection, practice_id: int, owners: list[str] | None) -> dict:
    result = await reuse_read_with_company(conn, practice_id, owners)
    if result is None:
        raise DocumentReuseRefused("practice_not_found", "Practice not found")
    return result


async def _group(
    conn: asyncpg.Connection,
    practice_id: int,
    document_type: str,
    company_id: int,
    company_document_id: int,
    owners: list[str] | None,
) -> dict[str, Any]:
    """The slot's group when it names this company and lists this paper as an option, else refuse."""
    practice, usable = await practice_card_state(conn, practice_id)
    if practice is None:
        raise DocumentReuseRefused("practice_not_found", "Practice not found")
    if _is_closed(practice["status"]):
        raise DocumentReuseRefused(
            "practice_closed", "This practice is closed: no document can be added to it."
        )
    if not usable:
        raise DocumentReuseRefused("no_card", "This service has no card in use.")
    groups = await company_proposals_for_practice(conn, practice_id, owners)
    group = next((g for g in groups if g["document_type"] == document_type), None)
    if (
        group is None
        or group["company_id"] != company_id
        or all(o["company_document_id"] != company_document_id for o in group["options"])
    ):
        raise _changed()
    return group


async def confirm_company_reuse(
    conn: asyncpg.Connection,
    practice_id: int,
    document_type: str,
    company_id: int,
    company_document_id: int,
    owners: list[str] | None,
    decided_by: str,
) -> dict:
    """Make the slot verified, with no file, from the company paper the person picked; log it.

    The caller holds the practice row locked. The group must still name that company and list that
    paper before and after the paper (shared) and the slot are locked, in the order ``confirm_reuse``
    uses. Nothing of the company file is written.
    """
    async with conn.transaction():
        group = await _group(
            conn, practice_id, document_type, company_id, company_document_id, owners
        )
        await conn.fetchrow(
            "SELECT id FROM company_documents WHERE id = $1 FOR SHARE", company_document_id
        )
        await conn.fetchrow(
            "SELECT id FROM practice_required_documents WHERE id = $1 FOR UPDATE", group["slot_id"]
        )
        again = await _group(
            conn, practice_id, document_type, company_id, company_document_id, owners
        )
        if again != group:
            raise _changed()
        row = await conn.fetchrow(
            """UPDATE practice_required_documents
               SET status = 'verified', uploaded_file_id = NULL, updated_at = NOW()
               WHERE id = $1 AND status = 'pending' AND uploaded_file_id IS NULL RETURNING id""",
            group["slot_id"],
        )
        if row is None:
            raise _changed()
        await conn.execute(
            """INSERT INTO practice_company_document_reuse_decisions
               (practice_id, document_type, company_id, company_document_id, state, decided_by)
               VALUES ($1, $2, $3, $4, 'confirmed', $5)""",
            practice_id,
            document_type,
            company_id,
            company_document_id,
            decided_by,
        )
        return await _read_after(conn, practice_id, owners)


async def decline_company_reuse(
    conn: asyncpg.Connection,
    practice_id: int,
    document_type: str,
    company_id: int,
    company_document_id: int,
    owners: list[str] | None,
    decided_by: str,
) -> dict:
    """Remember that this paper is not to be offered for this slot again; the slot is not touched.

    The paper is locked (shared) and the group read again, as confirm does, so a hard deletion of
    the paper in the meantime is a changed proposal and not a foreign-key error.
    """
    async with conn.transaction():
        group = await _group(
            conn, practice_id, document_type, company_id, company_document_id, owners
        )
        await conn.fetchrow(
            "SELECT id FROM company_documents WHERE id = $1 FOR SHARE", company_document_id
        )
        if (
            await _group(conn, practice_id, document_type, company_id, company_document_id, owners)
            != group
        ):
            raise _changed()
        await conn.execute(
            """INSERT INTO practice_company_document_reuse_decisions
               (practice_id, document_type, company_id, company_document_id, state, decided_by)
               VALUES ($1, $2, $3, $4, 'declined', $5)
               ON CONFLICT (practice_id, document_type, company_document_id)
               WHERE state = 'declined' DO NOTHING""",
            practice_id,
            document_type,
            company_id,
            company_document_id,
            decided_by,
        )
        return await _read_after(conn, practice_id, owners)
