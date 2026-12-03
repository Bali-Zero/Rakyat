"""The situation of a practice (D2a): the closed questions that matter for it, and per answer the
papers it would add.

A conditional row of a service card ("only when ...") carries, besides its sentence, the answers of
a closed question under which it applies. This read lists the active questions that at least one
active row of the practice's card names, with the practice's own answer, and for every answer the
card rows that answer would put on the practice. ``situation_for_practice`` writes nothing;
``answer_situation`` (D2b) confirms one answer and puts those rows on the practice.
"""

from __future__ import annotations

import json
from typing import Any

import asyncpg

from backend.services.crm.card_documents import (
    CardDocumentRefused,
    _is_closed,
    practice_card_state,
)
from backend.services.crm.service_cards import seeding_armed_for
from backend.services.crm.service_links import _is_cancelled, asked_by_links

_ROWS_SQL = """
SELECT d.document_type, d.label, d.client_text, c.key, c.answers, q.active AS question_active,
       EXISTS (
           SELECT 1 FROM practice_required_documents r
           WHERE r.practice_id = $2 AND r.document_type = d.document_type
       ) AS has_slot
FROM service_card_documents d
JOIN service_card_document_conditions c ON c.document_id = d.id
JOIN situation_questions q ON q.key = c.key
WHERE d.practice_type_id = $1 AND d.active
ORDER BY d.sort_order, d.id, q.sort_order
"""

_QUESTIONS_SQL = """
SELECT key, question, fact_of, answers
FROM situation_questions
WHERE active AND key = ANY($1::text[])
ORDER BY sort_order
"""

_ANSWERS_SQL = "SELECT key, value, source FROM practice_situation WHERE practice_id = $1"


def _answers_of(raw: Any) -> list[dict]:
    return json.loads(raw) if isinstance(raw, str) else list(raw)


async def _structured_rows(
    conn: asyncpg.Connection, practice_type_id: int, practice_id: int
) -> dict[str, dict]:
    """The active card rows that carry a structured condition, in card order, by document_type.

    The one predicate of the read and of the write: a row with a condition on a switched-off
    question stays a one-click offer, so it is left out whatever its other keys say.
    """
    lines = await conn.fetch(_ROWS_SQL, practice_type_id, practice_id)
    rows: dict[str, dict] = {}
    for line in lines:
        row = rows.setdefault(
            line["document_type"],
            {
                "document_type": line["document_type"],
                "label": line["label"],
                "client_text": line["client_text"],
                "has_slot": line["has_slot"],
                "needs": {},
                "retired": False,
            },
        )
        row["needs"][line["key"]] = set(line["answers"])
        row["retired"] = row["retired"] or not line["question_active"]
    return {key: row for key, row in rows.items() if not row["retired"]}


async def situation_for_practice(conn: asyncpg.Connection, practice_id: int) -> dict | None:
    """The questions of the practice's card, with what each answer adds; None when no such practice.

    ``available`` is false (and the list empty) when the practice is closed or its type has no
    usable card, as for the card documents.
    """
    practice, usable = await practice_card_state(conn, practice_id)
    if practice is None:
        return None
    if not usable:
        return {"available": False, "questions": []}

    rows = await _structured_rows(conn, practice["practice_type_id"], practice_id)
    if not rows:
        return {"available": True, "questions": []}

    keys = sorted({key for row in rows.values() for key in row["needs"]})
    questions = await conn.fetch(_QUESTIONS_SQL, keys)
    given = {r["key"]: r for r in await conn.fetch(_ANSWERS_SQL, practice_id)}
    confirmed = {key: r["value"] for key, r in given.items() if r["source"] == "confirmed"}

    out = []
    for question in questions:
        key = question["key"]
        answers = _answers_of(question["answers"])
        adds: dict[str, list[dict]] = {}
        for answer in answers:
            adds[answer["value"]] = [
                {
                    "document_type": row["document_type"],
                    "label": row["label"],
                    "also_needs": [
                        other
                        for other, wanted in row["needs"].items()
                        if other != key and confirmed.get(other) not in wanted
                    ],
                }
                for row in rows.values()
                if not row["has_slot"] and answer["value"] in row["needs"].get(key, ())
            ]
        own = given.get(key)
        out.append(
            {
                "key": key,
                "question": question["question"],
                "fact_of": question["fact_of"],
                "answers": answers,
                "value": own["value"] if own else None,
                "source": own["source"] if own else None,
                "adds": adds,
            }
        )
    return {"available": True, "questions": out}


_QUESTION_SQL = "SELECT answers FROM situation_questions WHERE key = $1 AND active"

_UPSERT_ANSWER_SQL = """
INSERT INTO practice_situation (practice_id, key, value, source, answered_by, answered_at)
VALUES ($1, $2, $3, 'confirmed', $4, now())
ON CONFLICT (practice_id, key) DO UPDATE
SET value = EXCLUDED.value, source = 'confirmed',
    answered_by = EXCLUDED.answered_by, answered_at = now()
"""

_CONFIRMED_SQL = (
    "SELECT key, value FROM practice_situation WHERE practice_id = $1 AND source = 'confirmed'"
)

# The same INSERT as add_card_document: the label and the client text are the card's.
_SLOT_SQL = """
INSERT INTO practice_required_documents
    (practice_id, document_type, document_label, description, is_required, created_by)
VALUES ($1, $2, $3, $4, true, $5)
ON CONFLICT (practice_id, document_type) DO NOTHING
RETURNING *
"""

# Only an untouched slot is proposed for removal: still pending and without a file. A slot has a
# file when the client uploaded through it or a document is linked to it; a slot staff marked by
# hand (verified, uploaded, rejected) because the paper arrived another way is never reported.
_UNTOUCHED_SLOTS_SQL = """
SELECT document_type, document_label
FROM practice_required_documents
WHERE practice_id = $1
  AND NOT (COALESCE(uploaded_by_client, false) OR uploaded_file_id IS NOT NULL)
  AND COALESCE(status, 'pending') = 'pending'
"""


async def answer_situation(
    conn: asyncpg.Connection, practice_id: int, key: str, value: str, answered_by: str
) -> dict:
    """Confirm one answer about the case and put on the practice the card rows it turns on.

    An answer adds, it never removes: no slot is deleted or rewritten here. A slot still pending
    and without a file that a confirmed answer now contradicts is reported in
    ``no_longer_applies``, nothing more. A question that a link the leads-to read lists (active,
    not hidden by a switched-off question or an empty target) asks about the practice's service is
    accepted as well (D5a): it is stored, and creates a slot only where a card row names it.
    On a completed practice, a question a link asks is stored and creates no slot; every other
    question is refused with ``practice_closed``. A cancelled practice refuses every answer.
    Raises ``CardDocumentRefused`` (codes ``practice_not_found``, ``practice_closed``,
    ``no_card``, ``not_a_question``, ``invalid_answer``) and writes nothing in that case.
    """
    async with conn.transaction():
        practice = await conn.fetchrow(
            "SELECT status, practice_type_id FROM practices WHERE id = $1 FOR UPDATE",
            practice_id,
        )
        if practice is None:
            raise CardDocumentRefused("practice_not_found", "Practice not found")
        closed = _is_closed(practice["status"])
        if _is_cancelled(practice["status"]):
            raise CardDocumentRefused(
                "practice_closed", "This practice is closed: no document can be added to it."
            )
        asked = await asked_by_links(conn, practice["practice_type_id"], key)
        if closed and not asked:
            raise CardDocumentRefused(
                "practice_closed", "This practice is closed: no document can be added to it."
            )
        if closed:
            rows = {}
        else:
            card = await conn.fetchrow(
                """
                SELECT pt.code, sc.active
                FROM service_cards sc
                JOIN practice_types pt ON pt.id = sc.practice_type_id
                WHERE sc.practice_type_id = $1
                """,
                practice["practice_type_id"],
            )
            usable = card is not None and card["active"] and seeding_armed_for(card["code"])
            # A question that a link asks about this service may be answered where the card has
            # no row for it, or no card at all: the answer is stored and creates no slot.
            if not usable and not asked:
                raise CardDocumentRefused("no_card", "This service has no card in use.")
            rows = (
                await _structured_rows(conn, practice["practice_type_id"], practice_id)
                if usable
                else {}
            )
        question = await conn.fetchrow(_QUESTION_SQL, key)
        if question is None or not (asked or any(key in row["needs"] for row in rows.values())):
            raise CardDocumentRefused(
                "not_a_question", "The card of this service has no such question."
            )
        if value not in {a["value"] for a in _answers_of(question["answers"])}:
            raise CardDocumentRefused("invalid_answer", "This is not an answer to the question.")

        await conn.execute(_UPSERT_ANSWER_SQL, practice_id, key, value, answered_by)
        confirmed = {r["key"]: r["value"] for r in await conn.fetch(_CONFIRMED_SQL, practice_id)}

        added = []
        for row in rows.values():
            # A row that already has a slot is left as it is: the INSERT finds the conflict and
            # returns nothing, so the slot is neither doubled nor rewritten.
            if key in row["needs"] and all(
                confirmed.get(k) in wanted for k, wanted in row["needs"].items()
            ):
                slot = await conn.fetchrow(
                    _SLOT_SQL,
                    practice_id,
                    row["document_type"],
                    row["label"],
                    row["client_text"],
                    answered_by,
                )
                if slot is not None:
                    added.append(dict(slot))
        if added:
            await conn.execute(
                "UPDATE practices SET client_notification_sent = FALSE, updated_at = NOW() "
                "WHERE id = $1",
                practice_id,
            )

        without_file = (
            {
                r["document_type"]: r["document_label"]
                for r in await conn.fetch(_UNTOUCHED_SLOTS_SQL, practice_id)
            }
            if rows
            else {}
        )
        no_longer_applies = [
            {"document_type": row["document_type"], "label": without_file[row["document_type"]]}
            for row in rows.values()
            if key in row["needs"]
            and row["document_type"] in without_file
            and any(
                k in confirmed and confirmed[k] not in wanted for k, wanted in row["needs"].items()
            )
        ]
    return {"key": key, "value": value, "added": added, "no_longer_applies": no_longer_applies}
