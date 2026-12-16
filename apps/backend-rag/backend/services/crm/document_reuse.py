"""A paper already verified in the case is proposed for a slot, and a person confirms it (D4a).

A proposal is computed at every read and never stored: slots are seeded before a practice joins
its case, so anything written at seed time would miss most cases. Only what a person decides is
stored (``practice_document_reuse_decisions``).

The source is a ``verified`` slot of the same ``document_type`` on another practice of the same
case, of the same client and the same person (``family_member_id``; NULL on both is the client in
person), that the caller may see. Its file, when it has one, must be live, not archived and not
expired. Only an
untouched slot (pending, no file) whose card row says ``reuse = 'client_file'`` gets a proposal.

The file is whatever the verified slot links: the statement trusts that link and does not compare
the file's own ``client_id`` or ``practice_id`` with the source practice.

A second source comes first (D4d3): the delivered result of another practice ``Q`` of the case, the
practice a slot waits for (``waits_for``). ``Q`` is of the same client and not
cancelled, its delivery is recorded (``practice_delivery_completions``), an active link from a group
holding ``Q``'s type to a group holding the slot's practice type needs the slot's paper, and one of
``Q``'s delivery slots holds a document of ``Q``, of its client and of its person, live, not
archived and not expired, whose type answers the slot (``DELIVERED_ANSWERS``, which also says whose
it must be; ``delivered_answers_sql``, which ``waits_for`` reads too). Per ``Q`` the most recently
updated of its delivery slots holding such a document is read (then the highest document id);
among several ``Q`` the rank of ``waits_for`` chooses, and a tie at the best rank gives no
delivered source. A practice the caller may not see, or one declined for the slot, is not a
candidate. Without a delivered source, the verified slot is proposed as before.

A third source (V5d) is the practice an extension was opened from: the opener of the link
`practice_stay_dates.extension_practice_id`, of the same client and person, not cancelled, whose slot
of the same paper is `verified` with a file that is live, not archived and not expired. It answers "case", with
the opener's practice and service: "case" covers the practice an extension was opened from. It ranks
after the two case sources and before intake: a person verified the opener's paper, intake's is not
yet. It needs no case; only a slot whose card row says `reuse = 'client_file'` gets it, so passport
and photo of an extension card, and nothing else the card does not carry. The opener is never written.

The last source (V7): a document an intake commit left in ``documents`` of the same client
and person (key ``ik:...``), live, not archived, not expired and committed in the last
``INTAKE_PROPOSAL_DAYS`` days, whose type answers the slot (``INTAKE_ANSWERS``). It needs no case.
The proposal has ``from_practice_id = 0`` (the sentinel a decision stores for it), no service, and a
``source`` of "whatsapp", "drive" or "intake"; the other sources say "case". A refusal is per slot.
"""

from __future__ import annotations

import asyncpg

from backend.app.core.config import settings
from backend.app.deps.process_access import assignment_clause
from backend.services.crm.admin_document_visibility import admin_document_not_deleted_clause
from backend.services.crm.card_documents import _is_closed, practice_card_state
from backend.services.crm.service_cards import seeding_armed_for
from backend.services.portal._document_visibility import practice_visible_clause


class DocumentReuseRefused(Exception):
    """The decision cannot be taken; ``code`` is what the API client switches on."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _changed() -> DocumentReuseRefused:
    return DocumentReuseRefused(
        "proposal_changed", "The proposal for this document has changed. Read the list again."
    )


# What a delivered result answers (D4d3): the slot's type, the type of the delivered file
# (``practice_delivery.document_type`` of its delivery slot), and whose the file must be. A stay
# permit asked as the holder's own is of the same person; the permit of the spouse or parent an
# applicant follows is another person's; a company paper is anyone's.
DELIVERED_ANSWERS = (
    ("current_stay_permit", "itas", "same"),
    ("current_stay_permit", "itap", "same"),
    ("family_member_permit", "itas", "other"),
    ("family_member_permit", "itap", "other"),
    ("establishment_decree", "sk_decree", "any"),
    ("company_nib", "nib", "any"),
)
_ANSWERS = ", ".join(
    f"('{slot}', '{result}', '{whose}')" for slot, result, whose in DELIVERED_ANSWERS
)

# What an intake document answers (V7): the slot's type and the intake types (lowered, trimmed)
# that fill it. Only slot types with a ``client_file`` card row; the e-visa, the ticket and the
# company papers have no row here.
INTAKE_ANSWERS = (
    ("passport", "passport"),
    ("passport", "paspor"),
    ("photo", "photo"),
    ("current_stay_permit", "itas"),
    ("current_stay_permit", "itap"),
    ("current_stay_permit", "kitas"),
    ("cv", "cv"),
    ("marriage_certificate", "marriage_cert"),
    ("marriage_certificate", "marriage_certificate"),
    ("birth_certificate", "birth_cert"),
    ("birth_certificate", "birth_certificate"),
)
INTAKE_PROPOSAL_DAYS = 90
_INTAKE = ", ".join(f"('{slot}', '{kind}')" for slot, kind in INTAKE_ANSWERS)


def delivered_answers_sql(live: str) -> str:
    """The delivered documents of practice ``q`` that answer slot ``r``, as a subquery: in a
    delivery slot of ``q``, a document of ``q``, of its client and of its person, live (``live``, on
    alias ``d``), not archived and not expired, whose type ``DELIVERED_ANSWERS`` gives for the
    slot's paper. The proposal reads it, and so does ``waits_for``: a wait for a result still to
    follow ends once such a document is there."""
    return f"""SELECT d.id AS document_id, d.file_name, answer.whose,
                   delivered.updated_at AS delivered_at
            FROM practice_delivery_slots delivered
            JOIN documents d ON d.id = delivered.document_id
              AND d.practice_id = q.id AND d.client_id = q.client_id
              AND d.family_member_id IS NOT DISTINCT FROM q.family_member_id
            JOIN (VALUES {_ANSWERS}) answer (slot_type, result_type, whose)
              ON answer.slot_type = r.document_type AND answer.result_type = d.document_type
            WHERE delivered.practice_id = q.id AND {live} AND NOT COALESCE(d.is_archived, FALSE)
              AND (d.expiry_date IS NULL OR d.expiry_date >= CURRENT_DATE)"""


def _intake_branch(live: str, client_view: bool = False) -> str:
    """The third source (V7): the newest intake document of the client that answers slot ``r``.
    For the client's own view (``client_view``) a document filed on a practice hidden from the
    client is not a source."""
    hidden = f"\n                   AND {practice_visible_clause('d')}" if client_view else ""
    return f"""UNION ALL
                (SELECT 0 AS from_practice_id, NULL::text AS from_service,
                        d.id AS document_id, d.file_name, 3 AS kind,
                        CASE WHEN d.notes LIKE 'intake:wa-mirror%' OR d.notes LIKE 'intake:whatsapp%'
                                THEN 'whatsapp'
                             WHEN d.notes LIKE 'intake:drive%' THEN 'drive'
                             ELSE 'intake' END AS source
                 FROM documents d
                 JOIN (VALUES {_INTAKE}) answer (slot_type, intake_type)
                   ON answer.slot_type = r.document_type
                  AND answer.intake_type = LOWER(BTRIM(d.document_type))
                 WHERE d.client_id = p.client_id
                   AND d.family_member_id IS NOT DISTINCT FROM p.family_member_id
                   AND d.intake_idempotency_key LIKE 'ik:%'{hidden}
                   AND {live} AND NOT COALESCE(d.is_archived, FALSE)
                   AND (d.expiry_date IS NULL OR d.expiry_date >= CURRENT_DATE)
                   AND d.created_at >= NOW() - make_interval(days => {INTAKE_PROPOSAL_DAYS})
                   AND NOT EXISTS (
                       SELECT 1 FROM practice_document_reuse_decisions decision
                       WHERE decision.practice_id = p.id AND decision.document_type = r.document_type
                         AND decision.from_practice_id = 0 AND decision.state = 'declined'
                   )
                 ORDER BY d.created_at DESC, d.id DESC
                 LIMIT 1)"""


def _carried_branch(live: str, scope: str) -> str:
    """The source of an extension (V5d): the slot of the same paper, verified with a file, on the
    practice this one was opened from."""
    return f"""UNION ALL
                (SELECT q.id AS from_practice_id, qt.name AS from_service,
                        s.uploaded_file_id AS document_id, d.file_name, 2 AS kind,
                        'case' AS source
                 FROM practice_stay_dates carried
                 JOIN practices q ON q.id = carried.practice_id
                 LEFT JOIN practice_types qt ON qt.id = q.practice_type_id
                 JOIN practice_required_documents s ON s.practice_id = q.id
                 JOIN documents d ON d.id = s.uploaded_file_id
                 WHERE carried.extension_practice_id = p.id
                   AND q.client_id = p.client_id AND d.client_id = p.client_id
                   AND q.family_member_id IS NOT DISTINCT FROM p.family_member_id
                   AND LOWER(BTRIM(q.status)) NOT IN ('cancelled', 'canceled')
                   AND s.document_type = r.document_type AND s.status = 'verified'
                   AND {live} AND NOT COALESCE(d.is_archived, FALSE)
                   AND (d.expiry_date IS NULL OR d.expiry_date >= CURRENT_DATE)
                   AND NOT EXISTS (
                       SELECT 1 FROM practice_document_reuse_decisions decision
                       WHERE decision.practice_id = p.id AND decision.document_type = r.document_type
                         AND decision.from_practice_id = q.id AND decision.state = 'declined'
                   ){scope}
                 ORDER BY s.updated_at DESC NULLS LAST, s.id DESC
                 LIMIT 1)"""


def _source_lateral(live: str, scope: str, intake: bool, client_view: bool = False) -> str:
    """The source of one slot: the delivered result of another practice of the case first, else a
    verified slot of the same paper, else the one of the practice an extension was opened from,
    else (``intake``) an intake document of the client (see the module docstring,
    ``DELIVERED_ANSWERS`` and ``INTAKE_ANSWERS``)."""
    carried = _carried_branch(live, scope)
    third = _intake_branch(live, client_view) if intake else ""
    return f"""JOIN LATERAL (
            SELECT both_kinds.from_practice_id, both_kinds.from_service,
                   both_kinds.document_id, both_kinds.file_name, both_kinds.source
            FROM (
                (SELECT pick.from_practice_id, pick.from_service, pick.document_id,
                        pick.file_name, 0 AS kind, 'case' AS source
                 FROM (
                     SELECT candidate.*,
                            count(*) OVER (PARTITION BY candidate.rank) AS sharing,
                            row_number() OVER (ORDER BY candidate.rank, candidate.from_practice_id)
                                AS place
                     FROM (
                         SELECT DISTINCT ON (q.id) q.id AS from_practice_id,
                                qt.name AS from_service, answer.document_id, answer.file_name,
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
                                WHEN q.family_member_id IS NOT DISTINCT FROM p.family_member_id
                                    THEN 1
                                WHEN q.family_member_id IS NULL THEN 2 ELSE 3 END AS rank
                         FROM practice_case_members other
                         JOIN practices q ON q.id = other.practice_id
                         LEFT JOIN practice_types qt ON qt.id = q.practice_type_id
                         JOIN LATERAL ({delivered_answers_sql(live)}) answer ON true
                         WHERE other.case_id = member.case_id AND q.id <> p.id
                           AND q.client_id = p.client_id
                           AND LOWER(BTRIM(q.status)) NOT IN ('cancelled', 'canceled')
                           AND (answer.whose = 'any' OR (answer.whose = 'same') =
                                (q.family_member_id IS NOT DISTINCT FROM p.family_member_id))
                           AND EXISTS (
                               SELECT 1 FROM practice_delivery_completions done
                               WHERE done.practice_id = q.id
                           )
                           AND EXISTS (
                               SELECT 1 FROM service_links l
                               JOIN service_group_members src ON src.group_key = l.from_group
                                 AND src.practice_type_id = q.practice_type_id
                               JOIN service_group_members dst ON dst.group_key = l.to_group
                                 AND dst.practice_type_id = p.practice_type_id
                               WHERE l.active AND l.needs_document_type = r.document_type
                           )
                           AND NOT EXISTS (
                               SELECT 1 FROM practice_document_reuse_decisions decision
                               WHERE decision.practice_id = p.id
                                 AND decision.document_type = r.document_type
                                 AND decision.from_practice_id = q.id
                                 AND decision.state = 'declined'
                           ){scope}
                         ORDER BY q.id, answer.delivered_at DESC, answer.document_id DESC
                     ) candidate
                 ) pick
                 WHERE pick.place = 1 AND pick.sharing = 1)
                UNION ALL
                (SELECT q.id AS from_practice_id, qt.name AS from_service,
                        s.uploaded_file_id AS document_id, d.file_name, 1 AS kind, 'case' AS source
                 FROM practice_case_members other
                 JOIN practices q ON q.id = other.practice_id
                 LEFT JOIN practice_types qt ON qt.id = q.practice_type_id
                 JOIN practice_required_documents s ON s.practice_id = q.id
                 LEFT JOIN documents d ON d.id = s.uploaded_file_id
                 WHERE other.case_id = member.case_id AND q.id <> p.id
                   AND q.client_id = p.client_id
                   AND q.family_member_id IS NOT DISTINCT FROM p.family_member_id
                   AND s.document_type = r.document_type AND s.status = 'verified'
                   AND (s.uploaded_file_id IS NULL OR
                        (d.id IS NOT NULL AND {live} AND NOT COALESCE(d.is_archived, FALSE)
                         AND (d.expiry_date IS NULL OR d.expiry_date >= CURRENT_DATE)))
                   AND NOT EXISTS (
                       SELECT 1 FROM practice_document_reuse_decisions decision
                       WHERE decision.practice_id = p.id AND decision.document_type = r.document_type
                         AND decision.from_practice_id = q.id AND decision.state = 'declined'
                   ){scope}
                 ORDER BY s.updated_at DESC NULLS LAST, s.id DESC
                 LIMIT 1)
                {carried}
                {third}
            ) both_kinds
            ORDER BY both_kinds.kind
            LIMIT 1
        ) source ON true"""


async def reuse_proposals_for_practice(
    conn: asyncpg.Connection,
    practice_id: int,
    owners: list[str] | None,
    *,
    include_intake: bool = True,
    client_view: bool = False,
) -> dict | None:
    """One proposal at most per open slot, in slot order: a delivered result first, else the
    verified source most recently updated, else an intake document (``include_intake``).

    None when the practice does not exist. ``available`` is false (and the list empty) when the
    practice is closed, its type has no usable card, or it is in no case, was not opened as an
    extension and intake is left out.
    ``owners`` is the caller's assignees as the visibility check used them: a source practice
    outside them is not a source.
    ``client_view`` is the client portal's read: a source practice hidden from the client
    (``client_visible`` false; NULL and true show) is left out of every branch before any ranking,
    so a visible source of lower rank is proposed instead. Staff reads leave it off.
    """
    practice, usable = await practice_card_state(conn, practice_id)
    if practice is None:
        return None
    if not usable or not (
        include_intake
        or await conn.fetchval(
            """SELECT EXISTS (SELECT 1 FROM practice_case_members WHERE practice_id = $1)
                   OR EXISTS (SELECT 1 FROM practice_stay_dates WHERE extension_practice_id = $1)""",
            practice_id,
        )
    ):
        return {"available": False, "proposals": []}
    params = [practice_id]
    scope = assignment_clause(owners, params, "q.assigned_to")
    if client_view:
        scope += " AND q.client_visible IS NOT FALSE"
    live = admin_document_not_deleted_clause("d")
    rows = await conn.fetch(
        f"""
        SELECT r.id AS slot_id, r.document_type, r.document_label,
               source.from_practice_id, source.from_service, source.document_id, source.file_name,
               source.source
        FROM practices p
        LEFT JOIN practice_case_members member ON member.practice_id = p.id
        JOIN practice_required_documents r ON r.practice_id = p.id
        JOIN service_card_documents card ON card.practice_type_id = p.practice_type_id
            AND card.document_type = r.document_type AND card.active
            AND card.reuse = 'client_file'
        {_source_lateral(live, scope, include_intake, client_view)}
        WHERE p.id = $1 AND r.status = 'pending' AND r.uploaded_file_id IS NULL
        ORDER BY r.id
        """,
        *params,
    )
    return {"available": True, "proposals": [dict(row) for row in rows]}


async def reuse_proposals_to_confirm(
    conn: asyncpg.Connection, owners: list[str] | None, *, limit: int
) -> dict:
    """Every proposal waiting for a decision on a practice the caller may open (Kita's header).

    For each practice listed, its proposals are the ones ``reuse_proposals_for_practice`` returns
    for it with the same ``owners``, in the same order; a practice whose client is deleted is not
    listed. Open and armed are read by ``_is_closed`` and ``seeding_armed_for``, the two functions
    ``practice_card_state`` uses, on each row. ``practices`` holds the first ``limit`` practices,
    highest id first; ``total_proposals`` counts every proposal, listed or not.
    """
    if not (getattr(settings, "service_cards_seeding_codes", "") or "").strip():
        return {"practices": [], "total_proposals": 0}
    params: list = []
    scope = assignment_clause(owners, params, "q.assigned_to")
    receiving_scope = assignment_clause(owners, params, "p.assigned_to")
    live = admin_document_not_deleted_clause("d")
    rows = await conn.fetch(
        f"""
        SELECT p.id AS practice_id, p.status, pt.code, c.id AS client_id,
               c.full_name AS client_name, pt.name AS service, r.id AS slot_id,
               r.document_type, COALESCE(NULLIF(r.document_label, ''), r.document_type) AS label,
               source.from_practice_id, source.from_service, source.source
        FROM practices p
        LEFT JOIN practice_case_members member ON member.practice_id = p.id
        JOIN practice_required_documents r ON r.practice_id = p.id
        JOIN service_card_documents card ON card.practice_type_id = p.practice_type_id
            AND card.document_type = r.document_type AND card.active
            AND card.reuse = 'client_file'
        JOIN clients c ON c.id = p.client_id AND c.deleted_at IS NULL
        JOIN practice_types pt ON pt.id = p.practice_type_id
        JOIN service_cards sc ON sc.practice_type_id = p.practice_type_id AND sc.active
        {_source_lateral(live, scope, True)}
        WHERE r.status = 'pending' AND r.uploaded_file_id IS NULL{receiving_scope}
        ORDER BY p.id DESC, r.id
        """,
        *params,
    )
    practices = []
    by_id = {}
    total = 0
    for row in rows:
        if _is_closed(row["status"]) or not seeding_armed_for(row["code"]):
            continue
        total += 1
        practice_id = row["practice_id"]
        if practice_id not in by_id:
            practice = {
                key: row[key] for key in ("practice_id", "client_id", "client_name", "service")
            }
            practice["proposals"] = []
            by_id[practice_id] = practice
            practices.append(practice)
        by_id[practice_id]["proposals"].append(
            {
                key: row[key]
                for key in (
                    "slot_id",
                    "document_type",
                    "label",
                    "from_practice_id",
                    "from_service",
                    "source",
                )
            }
        )
    return {"practices": practices[:limit], "total_proposals": total}


async def _proposal(
    conn: asyncpg.Connection, practice_id: int, document_type: str, owners: list[str] | None
) -> dict | None:
    """The current proposal for one slot, or None. Refuses a missing or closed practice and one
    whose type has no usable card."""
    practice, usable = await practice_card_state(conn, practice_id)
    if practice is None:
        raise DocumentReuseRefused("practice_not_found", "Practice not found")
    if _is_closed(practice["status"]):
        raise DocumentReuseRefused(
            "practice_closed", "This practice is closed: no document can be added to it."
        )
    if not usable:
        raise DocumentReuseRefused("no_card", "This service has no card in use.")
    result = await reuse_proposals_for_practice(conn, practice_id, owners)
    return next((p for p in result["proposals"] if p["document_type"] == document_type), None)


async def confirm_reuse(
    conn: asyncpg.Connection,
    practice_id: int,
    document_type: str,
    from_practice_id: int,
    document_id: int | None,
    owners: list[str] | None,
    decided_by: str,
) -> dict:
    """Make the slot verified with the proposed file and log the confirmation.

    The caller holds the practice row locked. The proposal must name the source and the file the
    person saw, before and after the file and the slot are locked (the file first, as
    ``services/portal/required_slots.py`` explains). The source slot is not locked, and neither it
    nor its file is written. No row of the source practice is locked either: the decision names it
    by a plain id (see the migration), so the only practice row this holds is the caller's.
    """
    async with conn.transaction():
        proposal = await _proposal(conn, practice_id, document_type, owners)
        if not proposal or (proposal["from_practice_id"], proposal["document_id"]) != (
            from_practice_id,
            document_id,
        ):
            raise _changed()
        if document_id is not None:
            await conn.fetchrow("SELECT id FROM documents WHERE id = $1 FOR SHARE", document_id)
        await conn.fetchrow(
            "SELECT id FROM practice_required_documents WHERE id = $1 FOR UPDATE",
            proposal["slot_id"],
        )
        if await _proposal(conn, practice_id, document_type, owners) != proposal:
            raise _changed()
        row = await conn.fetchrow(
            """UPDATE practice_required_documents
               SET status = 'verified', uploaded_file_id = $2,
                   uploaded_at = CASE WHEN $2::integer IS NOT NULL THEN NOW() ELSE uploaded_at END,
                   updated_at = NOW()
               WHERE id = $1 AND status = 'pending' AND uploaded_file_id IS NULL RETURNING id""",
            proposal["slot_id"],
            document_id,
        )
        if row is None:
            raise _changed()
        await conn.execute(
            """INSERT INTO practice_document_reuse_decisions
               (practice_id, document_type, from_practice_id, document_id, state, decided_by)
               VALUES ($1, $2, $3, $4, 'confirmed', $5)""",
            practice_id,
            document_type,
            from_practice_id,
            document_id,
            decided_by,
        )
        return await reuse_proposals_for_practice(conn, practice_id, owners)


async def decline_reuse(
    conn: asyncpg.Connection,
    practice_id: int,
    document_type: str,
    from_practice_id: int,
    owners: list[str] | None,
    decided_by: str,
) -> dict:
    """Remember that this source is not to be proposed for this slot again. The slot is not
    touched; the next source, when there is one, takes its place in the read.

    The decision names the file the proposal names, through a foreign key. That file is locked
    first and the proposal read again, as confirm does: a hard deletion of the file in the meantime
    is then a changed proposal, and not an error of the foreign key.
    """
    async with conn.transaction():
        proposal = await _proposal(conn, practice_id, document_type, owners)
        if not proposal or proposal["from_practice_id"] != from_practice_id:
            raise _changed()
        if proposal["document_id"] is not None:
            await conn.fetchrow(
                "SELECT id FROM documents WHERE id = $1 FOR SHARE", proposal["document_id"]
            )
            if await _proposal(conn, practice_id, document_type, owners) != proposal:
                raise _changed()
        await conn.execute(
            """INSERT INTO practice_document_reuse_decisions
               (practice_id, document_type, from_practice_id, document_id, state, decided_by)
               VALUES ($1, $2, $3, $4, 'declined', $5)
               ON CONFLICT (practice_id, document_type, from_practice_id)
               WHERE state = 'declined' DO NOTHING""",
            practice_id,
            document_type,
            from_practice_id,
            proposal["document_id"],
            decided_by,
        )
        return await reuse_proposals_for_practice(conn, practice_id, owners)
