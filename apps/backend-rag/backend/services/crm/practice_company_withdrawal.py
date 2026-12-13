"""A change of subject ends the company-file confirmations of the company that is no longer the subject.

A slot is filled from the company file when it is ``verified``, has no file and the latest
``confirmed`` row of its (practice, document type) is unended and names the practice's current
subject. When the subject changes or is cleared, every unended confirmation of another company gets a
``withdrawn`` row, also when a slot was confirmed twice, whatever the state of its slot, and even when
the slot no longer exists: a confirmation left standing would come back, with its paper, the day a
hand edit makes a slot ``verified`` again and the subject returns to that company. The slot goes back
to ``pending`` only when it is ``verified`` with no file; one that holds a file, or is not
``verified``, is left as it is.
A slot set to ``verified`` by hand, without a file, over an unended confirmation is still the old
company's paper by that rule, so it goes back to ``pending`` too. The decision log is never rewritten.

Deleting a company cascades its subject rows away, so the delete route ends its confirmations first
(``withdraw_for_deleted_company``). Nothing here opens a transaction: both run inside the caller's, and
a failure rolls back the subject write or the deletion. Practices are locked first, in ascending id:
by the caller of a subject write, and by ``withdraw_for_deleted_company`` itself for a deletion. Then
the slots in ascending id and no company paper, a subset of what a confirmation locks and in the same
order.
"""

from __future__ import annotations

import asyncpg

from backend.services.crm.practice_cases import lock_practices

SUBJECT_CHANGE = "subject_change"


async def withdraw_other_company(
    conn: asyncpg.Connection, practice_id: int, keep_company_id: int | None
) -> int:
    """End the unended confirmations of every company but ``keep_company_id``; return how many."""
    candidates = await conn.fetch(
        """
        SELECT d.id AS decision_id, d.document_type,
               (SELECT min(r.id) FROM practice_required_documents r
                WHERE r.practice_id = $1 AND r.document_type = d.document_type) AS first_slot
        FROM practice_company_document_reuse_decisions d
        WHERE d.practice_id = $1 AND d.state = 'confirmed' AND d.company_id IS DISTINCT FROM $2
          AND NOT EXISTS (SELECT 1 FROM practice_company_document_reuse_decisions w
                          WHERE w.ends_decision_id = d.id)
        ORDER BY first_slot NULLS LAST, d.id
        """,
        practice_id,
        keep_company_id,
    )
    for row in candidates:
        slots = await conn.fetch(
            """SELECT id, status, uploaded_file_id FROM practice_required_documents
               WHERE practice_id = $1 AND document_type = $2 ORDER BY id FOR UPDATE""",
            practice_id,
            row["document_type"],
        )
        for slot in slots:
            if slot["status"] == "verified" and slot["uploaded_file_id"] is None:
                await conn.execute(
                    """UPDATE practice_required_documents SET status = 'pending', updated_at = NOW()
                       WHERE id = $1 AND status = 'verified' AND uploaded_file_id IS NULL""",
                    slot["id"],
                )
        await conn.execute(
            """INSERT INTO practice_company_document_reuse_decisions
               (practice_id, document_type, company_id, company_document_id, state,
                ends_decision_id, decided_by)
               SELECT $1, document_type, company_id, NULL, 'withdrawn', id, $3
               FROM practice_company_document_reuse_decisions WHERE id = $2""",
            practice_id,
            row["decision_id"],
            SUBJECT_CHANGE,
        )
    return len(candidates)


async def withdraw_for_deleted_company(conn: asyncpg.Connection, company_id: int) -> int:
    """End the unended confirmations of a company about to be deleted; return how many. It locks the
    practices that hold one. A practice whose subject is another company keeps that one's."""
    rows = await conn.fetch(
        """
        SELECT DISTINCT d.practice_id
        FROM practice_company_document_reuse_decisions d
        WHERE d.company_id = $1 AND d.state = 'confirmed'
          AND NOT EXISTS (SELECT 1 FROM practice_company_document_reuse_decisions w
                          WHERE w.ends_decision_id = d.id)
        ORDER BY d.practice_id
        """,
        company_id,
    )
    practice_ids = [row["practice_id"] for row in rows]
    await lock_practices(conn, practice_ids)
    ended = 0
    for practice_id in practice_ids:
        subject = await conn.fetchval(
            "SELECT company_id FROM practice_subject_company WHERE practice_id = $1", practice_id
        )
        keep = subject if subject != company_id else None
        ended += await withdraw_other_company(conn, practice_id, keep)
    return ended
