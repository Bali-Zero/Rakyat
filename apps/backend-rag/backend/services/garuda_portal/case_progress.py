"""Read the customer-safe VOA stage without closing or repricing a CRM practice."""

import asyncpg

from backend.services.garuda_ops.adapters_pg import CREATED_BY_GARUDA
from backend.services.garuda_ops.crm_handoff import PRACTICE_TYPE_CODE_BY_CASE_TYPE

VOA_CODES = frozenset(PRACTICE_TYPE_CODE_BY_CASE_TYPE.values())


async def stages_for_cases(
    conn: asyncpg.Connection, client_id: int, practice_ids: list[int], *, staff: bool = False
) -> dict[int, str]:
    """The caller supplies already visible CRM ids. A mailbox alone never links a case."""
    if not practice_ids:
        return {}
    rows = await conn.fetch(
        """
        SELECT p.id, pt.code AS practice_type_code, o.case_type,
               CASE WHEN o.state='refunded' THEN 'refunded' ELSE lower(g.state) END AS stage
          FROM practices p
          JOIN practice_types pt ON pt.id=p.practice_type_id
          JOIN clients c ON c.id=p.client_id AND c.deleted_at IS NULL
          JOIN garuda_practices g ON p.source_idempotency_key =
               encode(sha256(convert_to(g.source_paid_journal_event_id, 'UTF8')), 'hex')
          JOIN garuda_orders o ON o.order_id=g.order_id
         WHERE p.id=ANY($1::int[]) AND p.client_id=$2 AND p.created_by=$3
           AND ($4::boolean OR p.client_visible IS NOT FALSE) AND p.status NOT IN ('cancelled', 'rejected')
           AND o.state IN ('paid','refunded')
           AND lower(btrim(c.email))=lower(btrim(o.applicant_email))
        """,
        practice_ids,
        client_id,
        CREATED_BY_GARUDA,
        staff,
    )
    return {
        r["id"]: r["stage"]
        for r in rows
        if r["practice_type_code"] in VOA_CODES
        and r["practice_type_code"] == PRACTICE_TYPE_CODE_BY_CASE_TYPE.get(r["case_type"])
    }


async def accepts_client_file(
    conn: asyncpg.Connection, client_id: int, practice_id: int, creator: str | None
) -> bool:
    """A stale My tab cannot use a closed, hidden or reclassified VOA case."""
    if creator != CREATED_BY_GARUDA:
        return True
    stage = (await stages_for_cases(conn, client_id, [practice_id])).get(practice_id)
    return stage in {"received", "in_review", "blocked", "submitted", "approved"}
