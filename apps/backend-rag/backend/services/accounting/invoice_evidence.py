"""Read-only context for an invoice selected by an accountant. Never ranks a payment."""

from typing import Any

import asyncpg

from backend.services.accounting.companies import company_key_for_issuer
from backend.services.accounting.payment_proofs import movement_span
from backend.services.accounting.reconcile_service import HISTORICAL_NOTE
from backend.services.invoicing.entities import ENTITIES


async def invoice_evidence(conn: asyncpg.Connection, invoice_id: int) -> dict[str, Any] | None:
    # One invoice per practice (migration 125). Check both owners before comparing
    # family members. Some older invoice and case rows disagree about the client.
    row = await conn.fetchrow(
        """
        SELECT i.id, i.practice_id, i.issuer_entity_key, i.amount_idr, i.pph_expected_idr::bigint AS withholding,
               (i.created_at AT TIME ZONE 'Asia/Makassar')::date AS issued,
               (m.reminded_at AT TIME ZONE 'Asia/Makassar')::date AS reminded,
               p.payment_status='paid' AND p.status='sending_invoice' AS paid_waiting,
               CASE WHEN p.client_id=i.client_id THEN p.client_id END AS owner,
               f.id AS confirmed_member
        FROM invoices i JOIN practices p ON p.id=i.practice_id
        LEFT JOIN invoice_payment_reminders m ON m.invoice_id=i.id
        LEFT JOIN client_family_members f ON f.id=p.family_member_id AND f.client_id=p.client_id
        WHERE i.id=$1
        """,
        invoice_id,
    )
    if row is None:
        return None

    # Count original confirmations once, including those later reversed. An
    # undo points to the original entry and need not name the practice itself.
    history = await conn.fetchrow(
        """
        SELECT count(DISTINCT r.id) AS confirmations,
               count(DISTINCT r.id) FILTER (WHERE u.id IS NOT NULL) AS undone,
               (max(u.confirmed_at) AT TIME ZONE 'Asia/Makassar')::date AS last_undo
        FROM reconciliation_log r
        LEFT JOIN reconciliation_log u ON u.reversal_of_id=r.id
        WHERE r.practice_id=$1 AND r.reversal_of_id IS NULL AND (r.note IS NULL OR r.note=$2)
        """,
        row["practice_id"],
        HISTORICAL_NOTE,
    )
    proofs = await conn.fetch(
        """
        SELECT id, file_mime='application/pdf' AS pdf,
               (posted_at AT TIME ZONE 'Asia/Makassar')::date AS day
        FROM payment_proofs WHERE link_invoice_id=$1 ORDER BY posted_at DESC, id DESC
        """,
        invoice_id,
    )
    related = await conn.fetch(
        """
        SELECT i.invoice_number AS number, i.amount_idr::bigint AS gross,
               (i.created_at AT TIME ZONE 'Asia/Makassar')::date AS issued,
               CASE WHEN $3::int IS NULL OR f.id IS NULL THEN NULL
                    WHEN f.id=$3 THEN 'same' ELSE 'different' END AS holder
        FROM invoices i JOIN practices p ON p.id=i.practice_id
        LEFT JOIN client_family_members f ON f.id=p.family_member_id AND f.client_id=p.client_id
        WHERE i.id<>$1 AND i.client_id=$2 AND p.client_id=$2
          AND p.status IS DISTINCT FROM 'cancelled' AND p.payment_status IN ('unpaid','partial')
        ORDER BY (i.amount_idr=$4) DESC, i.created_at DESC, i.id DESC LIMIT 6
        """,
        invoice_id,
        row["owner"],
        row["confirmed_member"],
        row["amount_idr"],
    )
    issuer = ENTITIES.get(company_key_for_issuer(row["issuer_entity_key"]))
    spans = await movement_span(conn)
    bank = next((s for s in spans if issuer and s["account"] == issuer.company_name), None)
    return {
        "invoice_id": invoice_id,
        "practice_id": row["practice_id"],
        "issued": row["issued"],
        "owner_conflict": row["owner"] is None,
        "reminded": row["reminded"],
        "withholding": row["withholding"],
        "paid_waiting": bool(row["paid_waiting"]),
        **dict(history),
        "proofs": [dict(p) for p in proofs],
        "related": [dict(i) for i in related[:5]],
        "more": len(related) > 5,
        "bank": bank,
    }
