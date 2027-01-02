"""
Portal Matters Router.

Returns the client's "matters" — a normalized view of practices (visa, company,
tax, property) shaped for the MatterCard UI component.

No migration required: builds the matter list at query time from the existing
`practices` table joined with `practice_types`. Database failures stay distinct
from a verified empty matter list so the client can present a truthful retry.

Matter shape matches @balizero/core MatterCardProps:
  { id, title, type, progress, pending_docs, next_deadline, next_step }
plus `filing`: while an On Process practice waits for the authority's answer, the day it was filed
and the day the answer usually comes by (V4c); `null` otherwise.
And `stay`: once a practice is completed and delivered, its clock (the entry day in Indonesia, the end of
stay and the extension, V5c); `null` otherwise.
"""

from __future__ import annotations

import json
import re
from datetime import date
from typing import Any

import asyncpg
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from backend.app.dependencies import get_database_pool
from backend.app.routers.portal import get_current_client
from backend.app.utils.logging_utils import get_logger
from backend.services.crm.delivery_progress import PARTIAL, documents_pending, wording_of
from backend.services.crm.document_requests import CLOSED_STATUSES
from backend.services.crm.practice_state_machine import normalize_state
from backend.services.crm.practice_stay import propose_entry, stay_of
from backend.services.garuda_portal.case_progress import is_garuda_voa, stages_for_cases
from backend.services.portal._handler_and_slots import (
    fetch_pending_required_slots,
    fetch_practice_handlers,
)

logger = get_logger(__name__)

router = APIRouter(prefix="/api/portal/matters", tags=["portal-matters"])

_CLOSED_MATTER_STATUSES = CLOSED_STATUSES | {"rejected"}


# Map practice_types.category → MatterCard `type` union
_CATEGORY_TO_MATTER_TYPE = {
    "visa": "visa",
    "company": "company",
    "tax": "tax",
    "property": "property",
}

# Heuristic: progress ramps 10/50/90 based on status. Keeps UI lively without a
# dedicated `progress_percent` column (which doesn't exist in practices today).
_STATUS_TO_PROGRESS = {
    "inquiry": 10,
    "waiting_documents": 30,
    "in_progress": 60,
    "on_process": 60,
    "sending_invoice": 40,
    "under_review": 80,
    "approved": 100,
    "completed": 100,
    "rejected": 0,
    "cancelled": 0,
}

_STATUS_COPY = {
    "inquiry": ("New request", "We are reviewing the request and confirming the first step."),
    "waiting_documents": (
        "Waiting for documents",
        "We are waiting for the documents listed below.",
    ),
    "in_progress": ("In progress", "We are working on this now."),
    "on_process": ("In progress", "We are working on this now."),
    "sending_invoice": ("Invoice pending", "The invoice is being prepared."),
    "under_review": ("Under review", "The team is checking the current result."),
    "approved": ("Approved", "This matter has been approved."),
    "completed": ("Completed", "This matter is complete."),
}

_NEXT_STEP_COPY = {
    "inquiry": "Confirm the first step",
    "waiting_documents": "Upload requested documents",
    "in_progress": "Team is processing this matter",
    "on_process": "Team is processing this matter",
    "sending_invoice": "Review invoice when issued",
    "under_review": "Wait for review result",
    "approved": "Approved",
    "completed": "Completed",
}

# The statements of the two routes, module-level constants so the PostgreSQL test runs the very
# text the routes send. The LEFT JOIN reads the practice's filing that waits for the authority's
# answer: at most one per practice (a partial unique index of migration 459), so it cannot double
# a matter. Only its two days are read; its reference, follow-ups and recorders stay with staff.
_MATTER_FROM = """
    SELECT p.id,
           pt.name AS title,
           pt.code AS service_code,
           p.created_by AS practice_creator,
           pt.category,
           p.status,
           p.missing_documents,
           p.updated_at,
           f.filed_on AS filing_filed_on,
           f.expected_by AS filing_expected_by
    FROM practices p
    JOIN practice_types pt ON pt.id = p.practice_type_id
    LEFT JOIN practice_filings f ON f.practice_id = p.id AND f.answer IS NULL
"""
MATTERS_SQL = (
    _MATTER_FROM
    + """
    WHERE p.client_id = $1
      AND (p.client_visible IS TRUE OR p.client_visible IS NULL)
      AND p.status NOT IN ('cancelled', 'rejected')
    ORDER BY p.updated_at DESC NULLS LAST
"""
)
MATTER_SQL = (
    _MATTER_FROM
    + """
    WHERE p.id = $1
      AND p.client_id = $2
      AND (p.client_visible IS TRUE OR p.client_visible IS NULL)
      AND p.status NOT IN ('cancelled', 'rejected')
"""
)

_FILED_NEXT_STEP = "Wait for the authority's answer"

_URL_RE = re.compile(r"(?:https?://|www\.|(?:drive|docs)\.google\.com/)\S+", re.IGNORECASE)
_RAW_EVIDENCE_RE = re.compile(
    r"\b(?:[A-Za-z0-9_-]{24,}|drive\.google|docs\.google|"
    r"source[_ -]?file|file[_ -]?id|document[_ -]?id|folder[_ -]?id|"
    r"notebooklm|ocr|kg)\b",
    re.IGNORECASE,
)


def _empty_client_safe_intelligence() -> dict[str, Any]:
    return {
        "available": False,
        "status": "pending",
        "company_name": None,
        "summary": None,
        "last_reviewed_at": None,
        "facts": [],
        "missing_items": [],
        "next_steps": [],
    }


def _day(day: date) -> str:
    return f"{day.day} {day:%b %Y}"


def _filing(row: asyncpg.Record) -> dict[str, Any] | None:
    """The filing the client sees: only while the practice is On Process and a filing waits for
    the authority's answer, and only its two days."""
    filed_on = row.get("filing_filed_on")
    if filed_on is None or normalize_state(row["status"] or "") != "on_process":
        return None
    expected = row.get("filing_expected_by")
    return {
        "filed_on": filed_on.isoformat(),
        "expected_by": expected.isoformat() if expected else None,
    }


def _client_stay(stay: dict[str, Any] | None) -> dict[str, Any] | None:
    """The clock as the client sees it: the staff shape without the service code or the id of the
    practice opened for the extension. Pure."""
    if stay is None:
        return None
    extension = stay["extension"]
    return {
        "entry_date": stay["entry_date"],
        "entry_confirmed": (stay["entry_source"] == "confirmed") if stay["entry_date"] else None,
        "stay_days": stay["stay_days"],
        "end_of_stay": stay["end_of_stay"],
        "extension": (
            None
            if extension is None
            else {
                "from": extension["from"],
                "service": extension["service"]["name"],
                "answer": extension["answer"],
            }
        ),
    }


async def _without_hidden_extension(
    conn: Any, stay: dict[str, Any] | None
) -> dict[str, Any] | None:
    """The staff clock with no extension line when the practice opened for the extension is hidden
    from the client (``client_visible`` false; NULL and true show): the client would otherwise read
    the service of a practice it must not see. ``extension`` becomes None, not an unanswered offer,
    which would say the extension can still be filed. Entry day and end of stay stay. A failed
    lookup raises; the caller treats it like a failed clock read."""
    extension = stay["extension"] if stay else None
    if extension is None or extension.get("practice_id") is None:
        return stay
    hidden = await conn.fetchval(
        "SELECT client_visible IS FALSE FROM practices WHERE id = $1", extension["practice_id"]
    )
    return {**stay, "extension": None} if hidden else stay


async def _stay_of_matter(conn: Any, row: asyncpg.Record) -> dict[str, Any] | None:
    """Best-effort clock read on the matter connection."""
    if normalize_state(row["status"] or "") != "completed":
        return None
    try:
        return _client_stay(await _without_hidden_extension(conn, await stay_of(conn, row["id"])))
    except asyncpg.PostgresError as exc:
        logger.warning("matter %s stay read failed: %s", row["id"], type(exc).__name__)
        return None


def _shape_matter(row: asyncpg.Record) -> dict[str, Any]:
    category = (row["category"] or "").lower()
    matter_type = _CATEGORY_TO_MATTER_TYPE.get(category, "other")
    status = row["status"]

    missing = row["missing_documents"]
    # `missing_documents` in practices is TEXT (comma-separated) or JSON-ish;
    # split on commas when it's a string, else pass through empty list.
    pending: list[str] = []
    if missing:
        if isinstance(missing, str):
            pending = [s.strip() for s in missing.split(",") if s.strip()]
        elif isinstance(missing, list):
            pending = [str(s) for s in missing]

    filing = _filing(row)
    return {
        "id": row["id"],
        "title": row["title"],
        "status": status,
        "type": matter_type,
        "progress": _STATUS_TO_PROGRESS.get(status, 50),
        "pending_docs": pending,
        # `practices.expiry_date` is a calculated day, not one read off a document.
        "next_deadline": None,
        "next_step": (
            _FILED_NEXT_STEP if filing else _NEXT_STEP_COPY.get(status, "Wait for the next update")
        ),
        "filing": filing,
        "handler": None,
        "missing_docs": [],
    }


# Operational CRM fields stay intact. Use the order outcome for the traveller's
# description, especially when a refund arrives after a decision.
_VOA_COPY = {
    "received": ("Application received", "Our team has received your application."),
    "in_review": ("Documents in review", "Our team is checking your documents."),
    "blocked": ("Action needed", "Check your latest request or contact the visa team."),
    "submitted": ("Submitted to Immigration", "Immigration is reviewing your application."),
    "approved": ("Approved", "Our team is preparing your document for delivery."),
    "delivered": ("Document delivered", "Check the details against your passport."),
    "rejected": ("Application declined", "Contact the visa team to discuss your options."),
    "refunded": ("Payment refunded", "Contact the visa team if you need help tracing the refund."),
}


def _apply_voa_stage(matter: dict[str, Any], stage: str) -> None:
    if stage not in _VOA_COPY:
        return
    label, description = _VOA_COPY[stage]
    matter.update(voa_stage=stage, type="visa", next_step=description)
    if "status_label" in matter:
        matter.update(status_label=label, description=description)
    if stage in {"rejected", "refunded"} and not (matter.get("stay") or {}).get("entry_confirmed"):
        # A payment outcome cannot revoke an independently confirmed stay.
        matter["stay"] = None
    if stage in {"delivered", "rejected", "refunded"}:
        matter.update(
            progress=100 if stage == "delivered" else 0,
            pending_docs=[], missing_docs=[], filing=None, next_deadline=None,
        )


_PARTIAL_COMPLETE = "The first documents are delivered; the remaining documents will follow."


def _shape_matter_detail(row: asyncpg.Record, wording: str | None = None) -> dict[str, Any]:
    matter = _shape_matter(row)
    status = row["status"]
    status_label, description = _STATUS_COPY.get(
        status,
        ("In review", "We are reviewing the latest status."),
    )
    if status == "completed" and wording == PARTIAL:
        description = _PARTIAL_COMPLETE
    filing = matter["filing"]
    if filing:
        description = f"Submitted to the authority on {_day(row['filing_filed_on'])}."
        if row["filing_expected_by"]:
            description += f" An answer usually comes by {_day(row['filing_expected_by'])}."
    return {
        **matter,
        "status_label": status_label,
        "description": description,
        "next_step": matter["next_step"],
        "approved_intelligence": _empty_client_safe_intelligence(),
    }


def _sanitize_client_text(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""

    direct_replacements = {
        "Run OCR on the source folder before client approval.": (
            "Review the document on the document record before client approval."
        ),
    }
    if text in direct_replacements:
        return direct_replacements[text]

    text = _URL_RE.sub("", text)
    replacements = (
        (r"\bGoogle Drive\b", "document record"),
        (r"\bDrive source\b", "document record"),
        (r"\bsource_file_ids?\b", "document references"),
        (r"\bsource folder\b", "document record"),
        (r"\bsource documents\b", "documents"),
        (r"\bsource\b", "document"),
        (r"\bKG\b", "relationship map"),
        (r"\bOCR\b", "document review"),
        (r"\bNotebookLM\b", "team review"),
        (r"\bGemini\b", "team review"),
        (r"\bbackend task\b", "team task"),
        (r"\bbackend note\b", "team note"),
        (r"\bbackend source\b", "team source"),
    )
    for pattern, replacement in replacements:
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)

    text = re.sub(r"\s+", " ", text)
    text = text.replace(" .", ".").replace(" ,", ",")
    return text.strip(" -")


def _sanitize_client_label(value: Any) -> str:
    """Sanitize short labels without rewriting ordinary client-facing words."""
    text = _URL_RE.sub("", str(value or "").strip())
    replacements = (
        (r"\bGoogle Drive\b", "Document record"),
        (r"\bDrive source\b", "Document record"),
        (r"\bsource_file_ids?\b", "document references"),
        (r"\bsource\b", "document"),
        (r"\bKG\b", "Relationship map"),
        (r"\bOCR\b", "Document review"),
        (r"\bNotebookLM\b", "Team review"),
        (r"\bGemini\b", "Team review"),
        (r"\bbackend task\b", "Team task"),
        (r"\bbackend note\b", "Team note"),
        (r"\bbackend source\b", "Team source"),
    )
    for pattern, replacement in replacements:
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)
    text = re.sub(r"\s+", " ", text)
    return text.strip(" -")


def _sanitize_confidence(value: Any) -> str:
    raw = str(value or "medium").strip().lower()
    return raw if raw in {"low", "medium", "high", "confirmed"} else "medium"


def _is_client_safe_fact(fact: dict[str, Any]) -> bool:
    if fact.get("client_safe") is True or fact.get("approved_for_client") is True:
        return True
    visibility = str(fact.get("visibility") or "").strip().lower()
    audience = str(fact.get("audience") or "").strip().lower()
    return visibility in {"client", "portal"} or audience in {"client", "portal"}


def _looks_like_raw_evidence(value: str) -> bool:
    return bool(_RAW_EVIDENCE_RE.search(value or ""))


def _parse_facts(value: Any) -> list[dict[str, Any]]:
    if not value:
        return []
    try:
        parsed = json.loads(value) if isinstance(value, str) else value
    except (TypeError, ValueError):
        logger.warning("Skipping malformed approved intelligence facts payload")
        return []
    if not isinstance(parsed, list):
        return []
    return [fact for fact in parsed if isinstance(fact, dict)]


def _client_safe_intelligence_from_rows(rows: list[Any]) -> dict[str, Any]:
    safe = _empty_client_safe_intelligence()
    if not rows:
        return safe
    if len(rows) > 1:
        logger.warning(
            "Multiple approved intelligence candidates found for portal matter; withholding client-safe summary"
        )
        return safe

    company_name = _sanitize_client_label(rows[0].get("company_name"))
    approved_at = rows[0].get("approved_at")
    for row in rows:
        for fact in _parse_facts(row.get("facts")):
            if not _is_client_safe_fact(fact):
                continue
            category = fact.get("category")
            detail = _sanitize_client_text(
                fact.get("client_safe_detail") or fact.get("client_detail") or fact.get("detail")
            )
            label = _sanitize_client_label(
                fact.get("client_safe_label") or fact.get("client_label") or fact.get("label")
            )
            confidence = _sanitize_confidence(fact.get("confidence"))
            if not detail or _looks_like_raw_evidence(detail) or _looks_like_raw_evidence(label):
                continue
            if category == "gap":
                safe["missing_items"].append(detail)
            elif category == "next_action":
                safe["next_steps"].append(detail)
            elif category in {"identity", "person", "compliance"}:
                safe["facts"].append(
                    {
                        "category": category,
                        "label": label or "Reviewed item",
                        "detail": detail,
                        "confidence": confidence,
                    }
                )

    has_content = bool(safe["facts"] or safe["missing_items"] or safe["next_steps"])
    if not has_content:
        return safe

    safe.update(
        {
            "available": True,
            "status": "approved",
            "company_name": company_name or None,
            "last_reviewed_at": approved_at.isoformat()
            if hasattr(approved_at, "isoformat")
            else approved_at,
        }
    )

    if safe["facts"]:
        safe["summary"] = safe["facts"][0]["detail"]

    safe["facts"] = safe["facts"][:5]
    safe["missing_items"] = safe["missing_items"][:5]
    safe["next_steps"] = safe["next_steps"][:5]
    return safe


@router.get("")
async def list_matters(
    client: dict = Depends(get_current_client),
    pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    client_id = client["client_id"]
    try:
        async with pool.acquire() as conn:
            rows = await conn.fetch(MATTERS_SQL, client_id)
            stages = await stages_for_cases(
                conn,
                client_id,
                [
                    r["id"] for r in rows
                    if is_garuda_voa(r.get("practice_creator"), r.get("service_code"))
                ],
            )
            practice_ids = [int(r["id"]) for r in rows]
            open_practice_ids = [
                int(r["id"])
                for r in rows
                if (r.get("status") or "").strip().lower() not in _CLOSED_MATTER_STATUSES
            ]
            handlers = await fetch_practice_handlers(conn, client_id, practice_ids)
            slots_by_practice = await fetch_pending_required_slots(conn, open_practice_ids)
            matters = []
            for row in rows:
                pid = int(row["id"])
                matter = {**_shape_matter(row), "stay": await _stay_of_matter(conn, row)}
                matter["handler"] = handlers.get(pid)
                is_closed = (row.get("status") or "").strip().lower() in _CLOSED_MATTER_STATUSES
                slots = [] if is_closed else slots_by_practice.get(pid, [])
                matter["missing_docs"] = slots
                if slots and not matter["pending_docs"]:
                    matter["pending_docs"] = [s["document_label"] for s in slots]
                if row["id"] in stages:
                    _apply_voa_stage(matter, stages[row["id"]])
                matters.append(matter)
    except (asyncpg.PostgresError, asyncpg.InterfaceError) as exc:
        logger.error("matters list fetch failed", exc_info=True)
        raise HTTPException(
            status_code=503,
            detail="Matters are temporarily unavailable",
        ) from exc

    return {"matters": matters}


class EntryDayBody(BaseModel):
    entry_date: date


@router.post("/{matter_id}/entry-day")
async def propose_entry_day(
    matter_id: int,
    body: EntryDayBody,
    client: dict = Depends(get_current_client),
    pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """The client tells us the entry day in Indonesia; staff confirm it. Only a practice the
    detail route would return for this client takes it (a family member's included); view-as is
    refused by the client dependency."""
    client_id = client["client_id"]

    async def in_scope(conn: Any) -> Any:
        return await conn.fetchrow(MATTER_SQL, matter_id, client_id)

    try:
        written = await propose_entry(
            pool, matter_id, f"client:{client_id}", body.entry_date, in_scope
        )
    except HTTPException:
        raise
    except (asyncpg.PostgresError, asyncpg.InterfaceError) as exc:
        logger.error("entry day proposal failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=503, detail="The entry day could not be saved, please try again"
        ) from exc
    try:
        async with pool.acquire() as conn:
            stay = await _without_hidden_extension(conn, written["stay"])
    except (asyncpg.PostgresError, asyncpg.InterfaceError) as exc:
        logger.warning("matter %s stay read failed: %s", matter_id, type(exc).__name__)
        return {"stay": None}
    return {"stay": _client_stay(stay)}


@router.get("/{matter_id}")
async def get_matter_detail(
    matter_id: int,
    client: dict = Depends(get_current_client),
    pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    client_id = client["client_id"]
    try:
        async with pool.acquire() as conn:
            row = await conn.fetchrow(MATTER_SQL, matter_id, client_id)

            if row is None:
                raise HTTPException(status_code=404, detail="Matter not found")

            wording = None
            if row["status"] == "completed":
                try:
                    wording = wording_of(await documents_pending(conn, matter_id))
                except Exception:
                    logger.warning("matter %s completion wording failed", matter_id, exc_info=True)
            matter = _shape_matter_detail(row, wording)
            matter["stay"] = await _stay_of_matter(conn, row)
            handlers = await fetch_practice_handlers(conn, client_id, [matter_id])
            is_closed = (row.get("status") or "").strip().lower() in _CLOSED_MATTER_STATUSES
            slots_by_practice = (
                {} if is_closed else await fetch_pending_required_slots(conn, [matter_id])
            )
            matter["handler"] = handlers.get(matter_id)
            slots = [] if is_closed else slots_by_practice.get(matter_id, [])
            matter["missing_docs"] = slots
            if slots and not matter["pending_docs"]:
                matter["pending_docs"] = [s["document_label"] for s in slots]
            if is_garuda_voa(row.get("practice_creator"), row.get("service_code")):
                stages = await stages_for_cases(conn, client_id, [matter_id])
                if matter_id in stages:
                    _apply_voa_stage(matter, stages[matter_id])

            rows = []
            category = str(row["category"] or "").lower()
            if category == "company":
                rows = await conn.fetch(
                    """
                    WITH active_company_scope AS (
                        SELECT DISTINCT ccl.company_id
                        FROM client_company_links ccl
                        WHERE ccl.client_id = $1
                          AND ccl.status = 'active'
                          AND ccl.end_date IS NULL
                    ),
                    eligible_company AS (
                        SELECT company_id
                        FROM active_company_scope
                        GROUP BY company_id
                        HAVING (SELECT COUNT(*) FROM active_company_scope) = 1
                    )
                    SELECT c.company_name,
                           snap.facts,
                           snap.approved_at,
                           snap.created_at
                    FROM eligible_company ec
                    JOIN crm_workspace_ai_snapshots snap ON snap.company_id = ec.company_id
                    JOIN companies c ON c.id = snap.company_id
                    WHERE snap.client_id = $1
                      AND snap.status = 'approved'
                    ORDER BY snap.approved_at DESC NULLS LAST,
                             snap.created_at DESC NULLS LAST
                    LIMIT 1
                    """,
                    client_id,
                )
    except HTTPException:
        raise
    except (asyncpg.PostgresError, asyncpg.InterfaceError) as exc:
        logger.error("matter detail fetch failed", exc_info=True)
        raise HTTPException(
            status_code=503,
            detail="Matter details are temporarily unavailable",
        ) from exc

    matter["approved_intelligence"] = _client_safe_intelligence_from_rows(
        [dict(row) for row in rows]
    )
    return {"matter": matter}
