"""The documents of a service card that a practice does not have yet (D1a, "the card also has").

A practice is seeded with the always-asked rows of its card. The other rows ("only when ...")
are offered to staff here, and one is put on the practice by its key alone: the label and the
client text come from the card. ``condition_text``, ``source`` and ``reuse`` never reach a slot.
"""

from __future__ import annotations

import asyncpg

from backend.services.crm.document_requests import CLOSED_STATUSES
from backend.services.crm.service_cards import seeding_armed_for


class CardDocumentRefused(Exception):
    """The document cannot be put on the practice; ``code`` is what the API client switches on."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _is_closed(status: str | None) -> bool:
    return (status or "").strip().lower() in CLOSED_STATUSES


async def practice_card_state(
    conn: asyncpg.Connection, practice_id: int
) -> tuple[asyncpg.Record | None, bool]:
    """The practice with its type and card, and whether its card is usable now.

    ``(None, False)`` when the practice does not exist. Usable means the practice is open, its type
    has an active card and the card is armed: the one rule of every read of the card.
    """
    practice = await conn.fetchrow(
        """
        SELECT p.status, p.practice_type_id, pt.code, sc.active AS card_active
        FROM practices p
        LEFT JOIN practice_types pt ON pt.id = p.practice_type_id
        LEFT JOIN service_cards sc ON sc.practice_type_id = p.practice_type_id
        WHERE p.id = $1
        """,
        practice_id,
    )
    if practice is None:
        return None, False
    usable = (
        not _is_closed(practice["status"])
        and bool(practice["card_active"])
        and seeding_armed_for(practice["code"])
    )
    return practice, usable


async def card_documents_for_practice(conn: asyncpg.Connection, practice_id: int) -> dict | None:
    """The active card rows whose key has no slot on the practice, in card order.

    None when the practice does not exist. ``available`` is false (and the list empty) when the
    practice is closed or its type has no usable card.
    """
    practice, usable = await practice_card_state(conn, practice_id)
    if practice is None:
        return None
    if not usable:
        return {"available": False, "documents": []}
    rows = await conn.fetch(
        """
        SELECT d.document_type, d.label, d.client_text, d.condition_text, d.provider
        FROM service_card_documents d
        WHERE d.practice_type_id = $1
          AND d.active
          AND NOT EXISTS (
              SELECT 1 FROM practice_required_documents r
              WHERE r.practice_id = $2 AND r.document_type = d.document_type
          )
        ORDER BY d.sort_order, d.id
        """,
        practice["practice_type_id"],
        practice_id,
    )
    return {"available": True, "documents": [dict(row) for row in rows]}


async def add_card_document(
    conn: asyncpg.Connection, practice_id: int, document_type: str, created_by: str
) -> asyncpg.Record:
    """Put one active card row on the practice as a slot; an existing slot is never rewritten.

    Raises ``CardDocumentRefused`` and writes nothing when the practice is missing or closed,
    its type has no usable card, the card has no such active row, or the slot already exists.
    """
    async with conn.transaction():
        practice = await conn.fetchrow(
            "SELECT status, practice_type_id FROM practices WHERE id = $1 FOR UPDATE",
            practice_id,
        )
        if practice is None:
            raise CardDocumentRefused("practice_not_found", "Practice not found")
        if _is_closed(practice["status"]):
            raise CardDocumentRefused(
                "practice_closed", "This practice is closed: no document can be added to it."
            )
        card = await conn.fetchrow(
            """
            SELECT pt.code, sc.active
            FROM service_cards sc
            JOIN practice_types pt ON pt.id = sc.practice_type_id
            WHERE sc.practice_type_id = $1
            """,
            practice["practice_type_id"],
        )
        if card is None or not card["active"] or not seeding_armed_for(card["code"]):
            raise CardDocumentRefused("no_card", "This service has no card in use.")
        offered = await conn.fetchrow(
            """
            SELECT label, client_text
            FROM service_card_documents
            WHERE practice_type_id = $1 AND document_type = $2 AND active
            """,
            practice["practice_type_id"],
            document_type,
        )
        if offered is None:
            raise CardDocumentRefused(
                "not_on_card", "The card of this service has no such document."
            )
        slot = await conn.fetchrow(
            """
            INSERT INTO practice_required_documents
                (practice_id, document_type, document_label, description, is_required, created_by)
            VALUES ($1, $2, $3, $4, true, $5)
            ON CONFLICT (practice_id, document_type) DO NOTHING
            RETURNING *
            """,
            practice_id,
            document_type,
            offered["label"],
            offered["client_text"],
            created_by,
        )
        if slot is None:
            raise CardDocumentRefused(
                "already_on_practice", "This document is already on this practice."
            )
        await conn.execute(
            "UPDATE practices SET client_notification_sent = FALSE, updated_at = NOW() "
            "WHERE id = $1",
            practice_id,
        )
    return slot
