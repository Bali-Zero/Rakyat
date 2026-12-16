"""Read the customer-safe VOA stage without closing or repricing a CRM practice."""

import asyncpg

from backend.services.garuda_ops.adapters_pg import CREATED_BY_GARUDA
from backend.services.garuda_ops.crm_handoff import PRACTICE_TYPE_CODE_BY_CASE_TYPE

VOA_CODES = frozenset(PRACTICE_TYPE_CODE_BY_CASE_TYPE.values())


def is_garuda_voa(creator: str | None, code: str | None) -> bool:
    """The catalogue also serves cases opened manually by consultants."""
    return creator == CREATED_BY_GARUDA and code in VOA_CODES


async def _visible_cases(
    conn: asyncpg.Connection, client_id: int, practice_ids: list[int], *, staff: bool
) -> list[asyncpg.Record]:
    """Keep an accessible CRM case even when it no longer matches its original order."""
    if not practice_ids:
        return []
    return await conn.fetch(
        """
        SELECT p.id, p.status, pt.code AS practice_type_code, o.case_type,
               CASE WHEN o.state='refunded' THEN 'refunded'
                    WHEN o.state='paid' THEN lower(g.state) END AS stage
          FROM practices p
          JOIN practice_types pt ON pt.id=p.practice_type_id
          JOIN clients c ON c.id=p.client_id AND c.deleted_at IS NULL
          LEFT JOIN garuda_practices g ON p.source_idempotency_key =
               encode(sha256(convert_to(g.source_paid_journal_event_id, 'UTF8')), 'hex')
          LEFT JOIN garuda_orders o ON o.order_id=g.order_id
               AND lower(btrim(c.email))=lower(btrim(o.applicant_email))
         WHERE p.id=ANY($1::int[]) AND p.client_id=$2 AND p.created_by=$3
           AND ($4::boolean OR p.client_visible IS NOT FALSE)
           AND (p.status NOT IN ('cancelled', 'rejected')
                OR ($4::boolean AND o.state='refunded'))
        """,
        practice_ids,
        client_id,
        CREATED_BY_GARUDA,
        staff,
    )


def _stage(row: asyncpg.Record) -> str | None:
    code = row["practice_type_code"]
    if code in VOA_CODES and code == PRACTICE_TYPE_CODE_BY_CASE_TYPE.get(row["case_type"]):
        return row["stage"]
    return None


async def stages_for_cases(
    conn: asyncpg.Connection, client_id: int, practice_ids: list[int], *, staff: bool = False
) -> dict[int, str]:
    """The caller supplies already visible CRM ids. A mailbox alone never links a case."""
    rows = await _visible_cases(conn, client_id, practice_ids, staff=staff)
    return {r["id"]: stage for r in rows if (stage := _stage(r)) is not None}


async def accepts_client_file(
    conn: asyncpg.Connection, client_id: int, practice_id: int, creator: str | None
) -> bool:
    """Apply the same case and stage rules as My to a file from a possibly stale tab."""
    if creator != CREATED_BY_GARUDA:
        return True
    rows = await _visible_cases(conn, client_id, [practice_id], staff=False)
    if len(rows) != 1 or rows[0]["status"] == "completed":
        return False
    # A changed mailbox or service removes the stage, not the customer's CRM
    # document request. Only a matching application can close that request.
    stage = _stage(rows[0])
    return stage is None or stage in {"received", "in_review", "blocked", "submitted", "approved"}
