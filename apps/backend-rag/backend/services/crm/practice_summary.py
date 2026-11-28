"""Whose turn a practice is, computed once from its status and its document slots.

``turn_of`` is a pure function. ``practice_summary`` reads at most two statements, both read-only
and both filtered on the practice id only, and never selects ``practice_status_log.changed_by``
(it holds addresses). The answer carries no name, address, note, amount or document label.
"""

from __future__ import annotations

from typing import Any

STAGE_KEYS = {
    "inquiry": "inquiry",
    "waiting_documents": "documents",
    "sending_invoice": "invoice",
    "on_process": "processing",
    "completed": "done",
    "cancelled": "cancelled",
}
ANSWER_COUNTS = ("total", "ready", "to_check", "to_send", "to_prepare")
_OPEN = ("inquiry", "waiting_documents", "on_process")

PRACTICE_SQL = """
    SELECT p.id, p.status, s.since,
           CASE WHEN s.since IS NULL THEN NULL
                ELSE GREATEST(0, FLOOR(EXTRACT(EPOCH FROM (now() - s.since)) / 86400))::int
           END AS days
    FROM practices p
    LEFT JOIN LATERAL (
        SELECT MAX(l.changed_at) AS since
        FROM practice_status_log l
        WHERE l.practice_id = $1 AND l.new_status = p.status
    ) s ON TRUE
    WHERE p.id = $1
"""

COUNTS_SQL = """
    SELECT
        COUNT(*) FILTER (WHERE is_req) AS total,
        COUNT(*) FILTER (WHERE is_req AND status IN ('uploaded', 'verified')) AS ready,
        COUNT(*) FILTER (WHERE status = 'uploaded') AS to_check,
        COUNT(*) FILTER (WHERE is_req AND is_open AND client_own) AS to_send,
        COUNT(*) FILTER (
            WHERE is_req AND is_open AND client_own AND (asked OR status = 'rejected')
        ) AS to_send_live,
        COUNT(*) FILTER (
            WHERE is_req AND is_open AND NOT asked AND provider IN ('us', 'sponsor')
        ) AS to_prepare
    FROM (
        SELECT prd.status,
               COALESCE(prd.is_required, FALSE) AS is_req,
               COALESCE(prd.status IN ('pending', 'rejected'), FALSE) AS is_open,
               scd.provider,
               EXISTS (
                   SELECT 1 FROM practice_document_requests r
                   WHERE r.required_document_id = prd.id AND r.practice_id = $1
               ) AS asked,
               (
                   EXISTS (
                       SELECT 1 FROM practice_document_requests r
                       WHERE r.required_document_id = prd.id AND r.practice_id = $1
                   )
                   OR scd.provider IS NULL OR scd.provider = 'client'
               ) AS client_own
        FROM practice_required_documents prd
        JOIN practices p ON p.id = prd.practice_id
        LEFT JOIN service_card_documents scd
               ON scd.practice_type_id = p.practice_type_id
              AND scd.document_type = prd.document_type
        WHERE prd.practice_id = $1
    ) slots
"""


def _documents(n: int) -> str:
    return f"{n} document" if n == 1 else f"{n} documents"


def turn_of(status: str | None, counts: dict[str, int], view: str) -> dict[str, Any] | None:
    """First match of the table wins; a status outside the six has no turn."""
    if view not in ("staff", "client"):
        raise ValueError(f"unknown view {view!r}")
    staff = view == "staff"
    if status == "completed":
        return {"who": "done", "label": "Done", "detail": None}
    if status == "cancelled":
        return {"who": "done", "label": "Cancelled", "detail": None}
    if status == "sending_invoice":
        who, label = ("accounting", "Accounting's turn") if staff else ("ours", "Our turn")
        return {"who": who, "label": label, "detail": None}
    live = None
    if status == "waiting_documents" and counts["to_send"] > 0:
        live = counts["to_send"]
    elif status == "on_process" and counts["to_send_live"] > 0:
        live = counts["to_send_live"]
    if live is not None:
        if staff:
            return {
                "who": "client",
                "label": "Client's turn",
                "detail": f"{_documents(live)} missing",
            }
        return {"who": "client", "label": "Your turn", "detail": f"{_documents(live)} to send"}
    if status not in _OPEN:
        return None
    if counts["to_check"] > 0:
        n = _documents(counts["to_check"])
        detail = f"{n} to check" if staff else f"We are checking {n}"
        return {"who": "ours", "label": "Our turn", "detail": detail}
    if staff and counts["to_prepare"] > 0:
        return {
            "who": "ours",
            "label": "Our turn",
            "detail": f"{_documents(counts['to_prepare'])} to prepare",
        }
    return {"who": "ours", "label": "Our turn", "detail": None}


async def practice_summary(conn: Any, practice_id: int, view: str) -> dict[str, Any] | None:
    """The summary of one practice, or None when the practice row is not there."""
    row = await conn.fetchrow(PRACTICE_SQL, practice_id)
    if row is None:
        return None
    status = row["status"]
    agg = await conn.fetchrow(COUNTS_SQL, practice_id)
    counts = {k: int(agg[k] or 0) for k in (*ANSWER_COUNTS, "to_send_live")}
    key = STAGE_KEYS.get(status) if isinstance(status, str) else None
    since = row["since"] if key is not None else None
    return {
        "practice_id": row["id"],
        "status": status,
        "stage": {
            "key": key,
            "since": since.isoformat() if since is not None else None,
            "days": row["days"] if since is not None else None,
        },
        "turn": turn_of(status, counts, view),
        "counts": {k: counts[k] for k in ANSWER_COUNTS},
    }
