"""Read-only document checks for the Process renewal panel."""

from datetime import date
from typing import Any

import asyncpg

from backend.app.deps.crm_access import get_crm_user_filter
from backend.app.deps.process_access import assignment_clause
from backend.app.utils.client_pools import ensure_client_pools_validated

# Filing labels only. Neither the duration nor the date in the label is
# evidence of a stay deadline. Unread documents always require inspection.
_ITK_LABEL = r"^ITK( +([0-9]{1,3} +DAYS +[(]ARRIVAL[)]|[0-9]{2}-[0-9]{2}-[0-9]{4}))?$"


async def renewal_document_checks(
    conn: asyncpg.Connection,
    user: dict,
    owners: list[str] | None,
    today: date,
    through: date,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Show document pairs for operator verification, never infer a right to stay."""
    if owners == []:
        return [], []
    await ensure_client_pools_validated(conn)
    params: list[Any] = [today, through, _ITK_LABEL]
    practice_scope = assignment_clause(owners, params)
    client_scope = assignment_clause(get_crm_user_filter(user), params, "c.assigned_to")
    # A document without a practice still needs a visible, completed immigration
    # practice for the same primary holder. Never borrow a different case's grant.
    query = f"""
        WITH visible AS (
            SELECT p.id, p.client_id FROM practices p
            JOIN practice_types t ON t.id = p.practice_type_id
            WHERE p.family_member_id IS NULL AND p.status = 'completed'
              AND t.category IN ('visa', 'kitas', 'kitap', 'single_entry_visa',
                                 'multiple_entry_visa', 'visa_extension')
              {practice_scope}
        ), docs AS (
            SELECT c.id AS client_id, c.full_name, c.visa_expiry_date AS profile_date,
                   d.id, d.issue_date, d.expiry_date, d.file_id, d.content_hash,
                   (d.created_at AT TIME ZONE 'Asia/Makassar')::date AS added_on,
                   (d.practice_id IS NOT NULL AND is_itk
                    AND nullif(btrim(d.file_id), '') IS NOT NULL
                    AND d.ocr_status = 'pending' AND d.ocr_extracted_data IS NULL
                    AND d.expiry_date IS NULL) AS undated,
                   upper(btrim(raw->>'visa_type')) AS kind,
                   is_itk, upper(btrim(d.document_type)) AS filed_type,
                   (c.status = 'active' AND d.ocr_status = 'completed'
                    AND nullif(btrim(d.file_id), '') IS NOT NULL
                    AND d.ocr_extracted_data->>'file_id' = d.file_id
                    AND d.issue_date <= $1 AND d.issue_date < d.expiry_date
                    AND raw->>'issue_date' = d.issue_date::text
                    AND raw->>'expiry_date' = d.expiry_date::text
                    AND nullif(btrim(c.passport_number), '') IS NOT NULL
                    AND CASE WHEN raw ? 'full_name' OR raw ? 'sponsor' THEN
                        lower(btrim(raw->>'full_name')) = nullif(lower(btrim(c.full_name)), '')
                        AND lower(btrim(raw->>'sponsor')) = nullif(lower(btrim(c.current_visa_sponsor)), '')
                        AND (NOT (raw ? 'passport_number')
                             OR upper(btrim(raw->>'passport_number')) = upper(btrim(c.passport_number)))
                    ELSE -- a reading without names is the client's by its passport number alone
                        regexp_replace(upper(raw->>'passport_number'), '[^A-Z0-9]', '', 'g')
                        = nullif(regexp_replace(upper(c.passport_number), '[^A-Z0-9]', '', 'g'), '')
                    END
                   ) AS consistent
            FROM clients c JOIN documents d ON d.client_id = c.id
            CROSS JOIN LATERAL (
                SELECT d.ocr_extracted_data->'raw_response' AS raw,
                       upper(btrim(d.document_type)) ~ $3::text AS is_itk
            ) evidence
            WHERE c.deleted_at IS NULL AND c.status IN ('active','lead','prospect')
              AND nullif(btrim(c.full_name), '') IS NOT NULL
              AND d.document_category = 'immigration' AND d.family_member_id IS NULL
              AND d.deleted_at IS NULL AND d.is_archived IS NOT TRUE AND d.status = 'active'
              AND EXISTS (SELECT 1 FROM visible p WHERE p.client_id = c.id
                          AND (d.practice_id IS NULL OR p.id = d.practice_id))
              {client_scope}
        )
        SELECT s.client_id, s.full_name AS holder, s.id AS permit_id, s.expiry_date AS permit_date,
               v.id AS visa_id, s.profile_date, NULL::date AS added_on
        FROM docs s JOIN docs v ON v.client_id = s.client_id
        WHERE s.consistent AND v.consistent
          AND s.kind = 'VISIT STAY PERMIT' AND v.kind = 'VISIT VISA'
          AND s.expiry_date BETWEEN $1 AND $2 AND s.expiry_date < s.profile_date
          AND v.expiry_date = s.profile_date AND v.issue_date < s.issue_date
          AND v.file_id <> s.file_id AND v.content_hash <> s.content_hash
          AND nullif(btrim(v.content_hash), '') IS NOT NULL
          AND nullif(btrim(s.content_hash), '') IS NOT NULL
          AND NOT EXISTS (
            SELECT 1 FROM docs other WHERE other.client_id = s.client_id
              AND other.id NOT IN (s.id, v.id)
              AND ((other.kind = 'VISIT VISA' AND other.expiry_date = s.profile_date)
                   OR ((other.is_itk OR other.filed_type IN ('ITAS','KITAS','ITAP','KITAP'))
                       AND coalesce(other.issue_date, other.added_on) >= s.issue_date)
                   OR ((other.kind LIKE '%STAY PERMIT%' OR other.kind IN ('KITAS','ITAS','ITAP','KITAP'))
                       AND (other.issue_date IS NULL OR other.issue_date >= s.issue_date)))
          )
        UNION ALL
        SELECT client_id, full_name, id, NULL, NULL, NULL, added_on
        FROM docs
        WHERE undated AND added_on BETWEEN $1::date - 29 AND $1
        ORDER BY permit_date NULLS LAST, added_on, client_id, permit_id
    """
    pairs = []
    missing = []
    for result in await conn.fetch(query, *params):
        row = dict(result)
        added = row.pop("added_on")
        if added is None:
            pairs.append(row)
        else:
            # Do not infer that the filing client is the person named in an unread file.
            missing.append(
                {
                    "client_id": row["client_id"],
                    "client_name": row["holder"],
                    "document_id": row["permit_id"],
                    "added_on": added,
                }
            )
    return pairs, missing
