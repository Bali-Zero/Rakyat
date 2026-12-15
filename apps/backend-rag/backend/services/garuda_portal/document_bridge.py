"""Link an explicit Kita document hold to one My request in the staff transaction."""

from __future__ import annotations

import hashlib

import asyncpg
from fastapi import HTTPException

from backend.app.utils.crm_utils import is_crm_admin
from backend.services.crm.admin_document_visibility import admin_document_not_deleted_clause
from backend.services.crm.document_requests import DocumentRequestRefused, create_document_request
from backend.services.garuda_ops.adapters_pg import CREATED_BY_GARUDA
from backend.services.garuda_ops.crm_handoff import PRACTICE_TYPE_CODE_BY_CASE_TYPE

REQUESTS = {
    "garuda_voa.action.upload_passport_page": (
        "Passport identity page",
        "Upload a clear colour image of the whole page with your photo. Include all four corners and avoid glare.",
    ),
    "garuda_voa.action.upload_colour_portrait": (
        "Colour portrait",
        "Upload a separate colour portrait taken within the last year. Use a photo of your face, not the passport page.",
    ),
    "garuda_voa.action.upload_return_or_onward_ticket": (
        "Return or onward ticket",
        "Upload a colour copy showing your name, departure date and journey out of Indonesia.",
    ),
    "garuda_voa.action.upload_current_stay_permit": (
        "Current stay permit",
        "Upload your current Indonesian stay permit showing your name and expiry date.",
    ),
}


def _slot_type(block_id: str) -> str:
    return "voa_" + hashlib.sha256(block_id.encode()).hexdigest()[:32]


def _may_manage_case(actor: dict, owner: str | None) -> bool:
    # GARUDA and CRM have separate admin lists. The caller has already
    # checked GARUDA access. Only CRM authority permits changing that case.
    email = (actor.get("email") or "").strip().lower()
    return is_crm_admin(actor) or bool(email and email == (owner or "").strip().lower())


async def document_progress(
    conn: asyncpg.Connection, row: asyncpg.Record, actor: dict
) -> dict | None:
    """Only called after the staff visibility check. No file identifiers or customer data."""
    if (
        row["state"] != "Blocked"
        or row["required_action_key"] not in REQUESTS
        or not row["active_block_id"]
    ):
        return None
    result = await conn.fetchrow(
        f"""
        SELECT p.id, p.assigned_to, p.practice_type_code, o.case_type,
               CASE WHEN r.status IN ('uploaded', 'verified') AND d.id IS NULL
                    THEN 'unavailable' ELSE r.status END AS status
          FROM practices p JOIN practice_required_documents r ON r.practice_id=p.id
          JOIN garuda_orders o ON o.order_id=$3 AND o.state='paid'
          JOIN clients c ON c.id=p.client_id AND c.deleted_at IS NULL AND lower(btrim(c.email))=lower(btrim(o.applicant_email))
          LEFT JOIN documents d ON d.id=r.uploaded_file_id AND d.client_id=p.client_id
             AND d.document_type=r.document_type
             AND d.practice_id=p.id AND d.client_visible IS NOT FALSE AND {admin_document_not_deleted_clause("d")}
         WHERE p.source_idempotency_key=$1 AND r.document_type=$2 AND p.client_visible IS NOT FALSE
           AND p.status='waiting_documents' AND p.payment_status='paid' AND p.created_by=$4
        """,
        hashlib.sha256(row["source_paid_journal_event_id"].encode()).hexdigest(),
        _slot_type(row["active_block_id"]),
        row["order_id"],
        CREATED_BY_GARUDA,
    )
    if not result or result["practice_type_code"] != PRACTICE_TYPE_CODE_BY_CASE_TYPE.get(
        result["case_type"]
    ):
        return {"status": "unavailable"}
    progress = {"status": result["status"]}
    if _may_manage_case(actor, result["assigned_to"]):
        progress["practice_id"] = result["id"]
    return progress


def _conflict() -> HTTPException:
    return HTTPException(409, detail={"code": "INVALID_STATE_TRANSITION", "retryable": False})


async def sync_document_hold(
    conn: asyncpg.Connection,
    *,
    row: asyncpg.Record,
    action: str | None,
    block_id: str,
    actor: dict,
    opening: bool,
) -> None:
    if action not in REQUESTS:
        return  # Existing free-form holds keep their original resolution path.
    source = hashlib.sha256(row["source_paid_journal_event_id"].encode()).hexdigest()
    # The order id selects the payer. A shared address alone never selects a case.
    # Require the original mailbox proof when publishing a new request. A later
    # session purge must not strand a verified file on an already published hold.
    case = await conn.fetchrow(
        """
        SELECT p.id, p.status, p.practice_type_code, o.case_type, p.client_id, p.assigned_to
          FROM garuda_orders o
          JOIN practices p ON p.source_idempotency_key = $2
          JOIN clients c ON c.id = p.client_id AND c.deleted_at IS NULL
         WHERE o.order_id = $1 AND o.state = 'paid' AND p.payment_status = 'paid'
           AND p.created_by = $3 AND p.client_visible IS NOT FALSE
           AND lower(btrim(c.email)) = lower(btrim(o.applicant_email))
           AND (NOT $4::boolean OR EXISTS (
               SELECT 1 FROM garuda_account_sessions s
                WHERE s.result_id = o.result_id_ref
                  AND lower(btrim(s.email)) = lower(btrim(o.applicant_email))
           ))
         FOR UPDATE OF p FOR SHARE OF o, c
        """,
        row["order_id"],
        source,
        CREATED_BY_GARUDA,
        opening,
    )
    if not case or case["practice_type_code"] != PRACTICE_TYPE_CODE_BY_CASE_TYPE.get(
        case["case_type"]
    ):
        raise _conflict()
    # The same document can be requested twice. A previously approved upload
    # cannot satisfy a fresh hold. No customer or event id goes into My.
    slot_type = _slot_type(block_id)
    if not _may_manage_case(actor, case["assigned_to"]):
        raise HTTPException(403, detail={"code": "ACCESS_DENIED", "retryable": False})
    if opening:
        if case["status"] != "on_process":
            raise _conflict()
        label, instruction = REQUESTS[action]
        try:
            await create_document_request(
                conn,
                practice_id=case["id"],
                requested_by=actor["email"],
                document_label=label,
                client_text=instruction,
                reason="Visa on Arrival document check",
                document_type=slot_type,
            )
        except DocumentRequestRefused as exc:
            raise _conflict() from exc
        status = "waiting_documents"
    else:
        if case["status"] != "waiting_documents":
            raise _conflict()
        verified = await conn.fetchval(
            f"""
            SELECT TRUE FROM practice_required_documents r
              JOIN documents d ON d.id = r.uploaded_file_id AND d.practice_id = r.practice_id
             AND d.document_type = r.document_type
             WHERE r.practice_id = $1 AND r.document_type = $2 AND r.status = 'verified'
               AND d.client_id = $3 AND {admin_document_not_deleted_clause("d")}
               AND d.client_visible IS NOT FALSE
             FOR SHARE OF d, r
            """,
            case["id"],
            slot_type,
            case["client_id"],
        )
        if not verified:
            raise _conflict()
        status = "on_process"
    await conn.execute(
        "UPDATE practices SET status=$2, updated_at=now() WHERE id=$1", case["id"], status
    )
