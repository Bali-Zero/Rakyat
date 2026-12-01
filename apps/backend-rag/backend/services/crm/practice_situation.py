"""The situation of a practice (D2a): the closed questions that matter for it, and per answer the
papers it would add.

A conditional row of a service card ("only when ...") carries, besides its sentence, the answers of
a closed question under which it applies. This read lists the active questions that at least one
active row of the practice's card names, with the practice's own answer, and for every answer the
card rows that answer would put on the practice. Nothing is written here.
"""

from __future__ import annotations

import json
from typing import Any

import asyncpg

from backend.services.crm.card_documents import practice_card_state

_ROWS_SQL = """
SELECT d.document_type, d.label, c.key, c.answers, q.active AS question_active,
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

    lines = await conn.fetch(_ROWS_SQL, practice["practice_type_id"], practice_id)
    # Card order of the rows; the keys of one row, each with the answers under which it applies.
    rows: dict[str, dict] = {}
    for line in lines:
        row = rows.setdefault(
            line["document_type"],
            {
                "document_type": line["document_type"],
                "label": line["label"],
                "has_slot": line["has_slot"],
                "needs": {},
                "retired": False,
            },
        )
        row["needs"][line["key"]] = set(line["answers"])
        row["retired"] = row["retired"] or not line["question_active"]
    # A row with a condition on a switched-off question stays a one-click offer: never listed.
    rows = {key: row for key, row in rows.items() if not row["retired"]}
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
