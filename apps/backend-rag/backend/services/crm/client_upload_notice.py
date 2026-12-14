"""Notify consultants and list client-uploaded documents awaiting review."""

import html
import logging
from datetime import datetime, timezone

from backend.services.crm.admin_document_visibility import admin_document_not_deleted_clause
from backend.services.crm.automation import _send_with_brevo_fallback
from backend.services.notifications.email_branding import team_email_html

_logger = logging.getLogger(__name__)
_LIVE_DOCUMENT = admin_document_not_deleted_clause("d")


def _utc_iso(value: datetime | None) -> str | None:
    """ISO 8601 with its offset: `uploaded_at` is a `timestamp` column the database writes in UTC."""
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


async def notify_consultant_of_client_upload(pool, *, practice_id, slot_id) -> str:
    """Send the first notice in a 30-minute window; never interrupt an upload."""
    try:
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                f"""
                SELECT COALESCE(NULLIF(s.document_label, ''), s.document_type) AS label,
                       s.status, p.assigned_to AS practice_owner, p.client_id,
                       c.full_name AS client_name, c.assigned_to AS client_owner,
                       pt.name AS service, d.uploaded_source,
                       (d.id IS NOT NULL AND {_LIVE_DOCUMENT}) AS document_live
                FROM practice_required_documents s
                JOIN practices p ON p.id = s.practice_id
                JOIN clients c ON c.id = p.client_id AND c.deleted_at IS NULL
                LEFT JOIN practice_types pt ON pt.id = p.practice_type_id
                LEFT JOIN documents d ON d.id = s.uploaded_file_id
                WHERE s.id = $1 AND p.id = $2
                  AND lower(trim(coalesce(p.status, ''))) NOT IN ('completed', 'cancelled', 'canceled')
                """,
                slot_id,
                practice_id,
            )
            if (
                not row
                or row["status"] != "uploaded"
                or row["uploaded_source"] != "client"
                or not row["document_live"]
            ):
                return "not_client"
            recipient = (row["practice_owner"] or "").strip() or (row["client_owner"] or "").strip()
            if not recipient:
                return "no_recipient"
            throttled = await conn.fetchval(
                """
                SELECT EXISTS (SELECT 1 FROM email_send_log
                    WHERE email_type = 'client_upload_team' AND practice_id = $1
                      AND created_at >= NOW() - INTERVAL '30 minutes' AND status <> 'failed')
                """,
                practice_id,
            )
        if throttled:
            return "throttled"
        client = row["client_name"] or "Client"
        label = row["label"] or "Document"
        service = row["service"] or "Service"

        def clean(value: str) -> str:
            return value.translate(
                str.maketrans({"\r": " ", "\n": " ", "\u2028": " ", "\u2029": " "})
            )

        subject = f"[TEAM] 📄 {clean(client)} sent {clean(label)} — {clean(service)}"
        safe_client, safe_label, safe_service = map(html.escape, (client, label, service))
        body = team_email_html(
            title=f"📄 {safe_client} sent a document",
            intro="The client uploaded it on the portal. Nobody has checked it yet.",
            meta_rows=[
                ("Client", safe_client),
                ("Service", safe_service),
                ("Practice ID", f"#{practice_id}"),
                ("Document", safe_label),
            ],
            body_html=(
                "<p>If the client sends more in the next 30 minutes, you will not get another"
                " email: the practice shows every paper they send.</p>"
            ),
            cta_label="Open the practice in Kita",
            cta_url=f"https://kita.balizero.com/process/{practice_id}",
            signature="Zantara CRM",
        ).replace("\n", " ")  # one line of HTML; posted as built (prebuilt_html=True)
        await _send_with_brevo_fallback(
            pool,
            recipient,
            subject,
            body,
            email_type="client_upload_team",
            practice_id=practice_id,
            client_id=row["client_id"],
            prebuilt_html=True,
        )
        return "sent"
    except Exception as exc:
        _logger.warning(
            "Client upload notice failed for practice %s slot %s: %s",
            practice_id,
            slot_id,
            type(exc).__name__,
        )
        return "failed"


async def list_client_uploads_to_check(
    conn, *, owner_filter: list[str] | None, limit: int = 20
) -> dict:
    """Read pending client uploads; ``owner_filter`` is the caller's ``process_assignees``."""
    rows = await conn.fetch(
        f"""
        WITH eligible AS (
            SELECT p.id AS practice_id, c.id AS client_id, c.full_name AS client_name,
                   pt.name AS service, s.id AS slot_id,
                   COALESCE(NULLIF(s.document_label, ''), s.document_type) AS label,
                   s.uploaded_at
            FROM practice_required_documents s
            JOIN practices p ON p.id = s.practice_id
            JOIN clients c ON c.id = p.client_id AND c.deleted_at IS NULL
            JOIN documents d ON d.id = s.uploaded_file_id
            LEFT JOIN practice_types pt ON pt.id = p.practice_type_id
            WHERE s.status = 'uploaded' AND d.uploaded_source = 'client'
              AND {_LIVE_DOCUMENT}
              AND lower(trim(coalesce(p.status, ''))) NOT IN ('completed', 'cancelled', 'canceled')
              AND ($1::text[] IS NULL OR LOWER(BTRIM(p.assigned_to)) = ANY($1::text[]))
        ), ranked AS (
            SELECT practice_id, max(uploaded_at) AS latest_uploaded_at
            FROM eligible GROUP BY practice_id
            ORDER BY latest_uploaded_at DESC NULLS LAST, practice_id DESC LIMIT $2
        )
        SELECT e.*, r.latest_uploaded_at, (SELECT count(*) FROM eligible) AS total_slots
        FROM eligible e JOIN ranked r ON r.practice_id = e.practice_id
        ORDER BY r.latest_uploaded_at DESC NULLS LAST, e.practice_id DESC,
                 e.uploaded_at DESC NULLS LAST, e.slot_id DESC
        """,
        owner_filter,
        limit,
    )
    practices = []
    by_id = {}
    for row in rows:
        practice_id = row["practice_id"]
        if practice_id not in by_id:
            latest = row["latest_uploaded_at"]
            practice = {
                "practice_id": practice_id,
                "client_id": row["client_id"],
                "client_name": row["client_name"],
                "service": row["service"],
                "slots": [],
                "latest_uploaded_at": _utc_iso(latest),
            }
            by_id[practice_id] = practice
            practices.append(practice)
        uploaded_at = row["uploaded_at"]
        by_id[practice_id]["slots"].append(
            {
                "slot_id": row["slot_id"],
                "label": row["label"],
                "uploaded_at": _utc_iso(uploaded_at),
            }
        )
    return {"practices": practices, "total_slots": rows[0]["total_slots"] if rows else 0}
