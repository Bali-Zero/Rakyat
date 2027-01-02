"""
Portal dashboard / visa / companies / tax / timeline mixin.

These are read-only view endpoints: they assemble client-scoped data
(visa practice, companies, tax deadlines, activity timeline) for the
client portal frontend. No Drive / OCR / billing side-effects live here.
"""

import json
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any

import asyncpg

from backend.app.utils.logging_utils import get_logger
from backend.services.common.cache import cache_invalidating
from backend.services.crm.duty_reads import today_wita
from backend.services.crm.practice_subject_company import ACTIVE_LINK_SQL
from backend.services.portal._client_dates import fetch_stay, gives_no_stay
from backend.services.portal._document_visibility import (
    document_visibility_clause,
    message_visible_clause,
    practice_visible_clause,
)
from backend.services.portal._rbac import ClientContext, require_client_access
from backend.services.portal._timeline_display import document_title, event_description
from backend.services.portal.tax_calendar import TAX_CATEGORIES, portal_tax_dates

logger = get_logger(__name__)

_OBLIGATION_TYPES = {
    "month": "Monthly Filing",
    "quarter": "Quarterly Report",
    "year": "Annual Filing",
}

# A company page lists the practices whose subject is that company and those with no subject yet.
# The join and the predicate are shared by the three company-page reads; $2 is the company.
_COMPANY_SCOPE_JOIN = "LEFT JOIN practice_subject_company psc ON psc.practice_id = p.id"
_COMPANY_SCOPE_WHERE = "(psc.company_id = $2 OR psc.company_id IS NULL)"
# A cancelled or rejected practice is no licence of the company (its papers stay: the documents
# query does not use this). status is nullable and NOT IN alone would drop a NULL one.
_COMPANY_LIVE_PRACTICE_WHERE = (
    "(p.status IS NULL OR lower(btrim(p.status)) NOT IN ('cancelled', 'canceled', 'rejected'))"
)

_OFFICER_ROLES = frozenset({"director", "commissioner", "president_director"})

# Practice statuses that mean the client actually obtained the permit. The
# Visa History lists only these: an application still in progress or one that
# was cancelled/rejected is not part of the client's permit history.
_VISA_HISTORY_OBTAINED_STATUSES = ["completed", "expiring_soon", "pending_renewal", "expired"]

# A document that ended this recently is still told, as "Expired Nd ago".
_EXPIRED_GRACE = timedelta(days=30)


def _link_role(link: Any) -> str:
    """client_company_links.role normalised: kita stores "Director", older rows "director"."""
    return str(link["role"] or "").strip().lower().replace(" ", "_")


# Mirror of kita's `isVisaFamilyDocument` — the ENTIRE rule lives in this one
# tuple on both sides. Source of truth:
# apps/mouth/src/app/(workspace)/clients/[id]/components/ImmigrationTab.tsx:123-135
# ("kitas" / "kitap" / "visa" incl. e-visa/evisa / "voa" incl. e-voa/evoa).
# Touch one side, touch the other — that drift is exactly what left 691 of
# 741 clients with a visible visa-family document and no completed visa
# practice staring at an empty portal (measured 2026-09-21).
_VISA_FAMILY_TYPE_SUBSTRINGS = ("kitas", "kitap", "visa", "voa")


def _is_visa_family_document_type(document_type: str | None) -> bool:
    t = (document_type or "").lower()
    return any(s in t for s in _VISA_FAMILY_TYPE_SUBSTRINGS)


def _as_date(value):
    """Normalize a `practices`/`documents` date-ish column to `datetime.date`.

    asyncpg maps a Postgres `date` column (both `practices.expiry_date` and
    `documents.expiry_date` ARE `date`, verified via `\\d` against prod) to
    plain `datetime.date` — which has no `.date()` method — but a
    `timestamp`/`timestamptz` column to `datetime.datetime`, which does. The
    old code here called `.date()` unconditionally and raised AttributeError
    on every real row with a non-null expiry_date (only unit tests, which
    mocked the field with a full `datetime`, ever exercised this line
    without tripping it — confirmed empirically 2026-09-21). Handles both
    shapes so real rows and existing test doubles behave identically.
    """
    if isinstance(value, datetime):
        return value.date()
    return value


class PortalDashboardMixin:
    """Read-only dashboard views and activity timeline."""

    pool: asyncpg.Pool

    # _is_undefined_column_error / _is_undefined_table_error are provided by
    # PortalService in portal_service.py and resolved via MRO at runtime.
    # They are not re-declared here to avoid shadowing the real implementation.

    async def _get_latest_visible_visa_document(self, conn, client_id: int):
        """The latest client-visible visa-family `documents` row WITHOUT a date. It names the
        permit of a client with no visa practice when nothing says when the stay ends.
        """
        rows = await conn.fetch(
            f"""
            SELECT d.id, d.document_type, d.file_name, d.status, d.issue_date, d.deleted_at,
                   d.is_archived, d.expiry_date,
                   d.ocr_extracted_data->'raw_response'->>'permit_kind' AS permit_kind,
                   d.ocr_extracted_data->'raw_response'->>'visa_type' AS visa_type,
                   d.ocr_extracted_data->'raw_response'->>'visa_number' AS ocr_visa_number,
                   d.ocr_extracted_data->'raw_response'->>'sponsor' AS ocr_sponsor
            FROM documents d
            WHERE d.client_id = $1
            AND d.family_member_id IS NULL
            AND d.expiry_date IS NULL
            AND {document_visibility_clause("d")}
            AND {practice_visible_clause("d")}
            AND (
                LOWER(d.document_type) LIKE '%kitas%'
                OR LOWER(d.document_type) LIKE '%kitap%'
                OR LOWER(d.document_type) LIKE '%visa%'
                OR LOWER(d.document_type) LIKE '%voa%'
            )
            ORDER BY d.created_at DESC NULLS LAST, d.id DESC
            """,
            client_id,
        )
        for row in rows:
            if _is_visa_family_document_type(row["document_type"]) and not gives_no_stay(row):
                return row
        return None

    async def _current_permit(self, conn, client_id: int, practice) -> dict[str, Any] | None:
        """The permit the client is told about.

        The day comes from the papers of the client, else from the client card (`fetch_stay`),
        never from the practice: `practices.expiry_date` is a calculated day (creation + 365).
        Name, number and sponsor go with that day only when they stand on the very paper that
        says it, filed as a visa; a stamp filed as a stamp and the client card get a generic
        name. After an end that the papers know nothing is told as current. Without a day the
        practice is named, else a paper without a date. After a renewal whose permit is not on
        file, a completed practice of the stay before is not named: the case that renewed it is,
        when the client may see it.
        """
        today = today_wita()
        stay = await fetch_stay(conn, client_id, today)
        end, over, paper = stay.end, stay.over, stay.paper
        if (
            stay.renewed_by is not None
            and practice is not None
            and practice["status"] == "completed"
            and practice["id"] not in stay.since
        ):
            practice = await conn.fetchrow(
                """
                SELECT p.id, p.status, p.completion_date, pt.code, pt.name AS type_name
                FROM practices p
                JOIN practice_types pt ON pt.id = p.practice_type_id
                  OR (p.practice_type_id IS NULL AND pt.code = p.practice_type_code)
                WHERE p.id = $1
                  AND (p.client_visible IS TRUE OR p.client_visible IS NULL)
                """,
                stay.renewed_by,
            )
        is_visa_paper = paper is not None and _is_visa_family_document_type(paper["document_type"])
        if over and not (is_visa_paper and end > today - _EXPIRED_GRACE):
            end = paper = None  # else it is told as "Expired Nd ago"
        if paper is None:
            is_open = practice is not None and practice["status"] != "completed"
            if over and not is_open:
                return None
            if practice is not None and (is_open or end is None):
                code, name = practice["code"], practice["type_name"]
                return {
                    "status": practice["status"],
                    "name": f"{code} - {name}" if code else name,
                    "expiry_date": None,
                    "issue_date": practice["completion_date"],
                    "permit_number": "-",  # no document says them
                    "sponsor": "-",
                }
        document = paper
        if end is None:
            document = await self._get_latest_visible_visa_document(conn, client_id)
            if document is None:
                return None
        elif not is_visa_paper:
            return {
                "status": "completed",
                "name": "Stay permit",
                "expiry_date": end,
                "issue_date": None,
                "permit_number": "-",
                "sponsor": "-",
            }
        return {
            "status": "completed",
            "name": (document["document_type"] or "").replace("_", " ") or "Immigration Document",
            "expiry_date": end,
            "issue_date": document["issue_date"],
            # Only what OCR read off the permit itself; "-" otherwise,
            # never a made-up identifier or a default sponsor.
            "permit_number": document["ocr_visa_number"] or "-",
            "sponsor": document["ocr_sponsor"] or "-",
        }

    # ================================================
    # DASHBOARD
    # ================================================

    @require_client_access
    async def get_dashboard(
        self,
        client_id: int,
        *,
        current_user: ClientContext,
    ) -> dict[str, Any]:
        """
        Get client dashboard overview.

        Returns format expected by frontend PortalDashboard type:
            - visa: status, type, expiryDate, daysRemaining
            - company: status, primaryCompanyName, totalCompanies
            - taxes: status, nextDeadline, daysToDeadline
            - documents: total, pending
            - messages: unread
            - actions: list of PortalAction
        """
        async with self.pool.acquire() as conn:
            # Get client info
            client = await conn.fetchrow(
                "SELECT id, full_name, email FROM clients WHERE id = $1 AND deleted_at IS NULL",
                client_id,
            )
            if not client:
                raise ValueError(f"Client {client_id} not found")

            # A reading that fails leaves its box empty and its name here, so that
            # the page does not tell it as "nothing tracked".
            not_read: set[str] = set()

            # Get the current permit; a missing table degrades to no permit
            permit = None
            try:
                visa_practice = await conn.fetchrow(
                    """
                    SELECT p.id, p.status, p.completion_date, pt.code, pt.name AS type_name
                    FROM practices p
                    JOIN practice_types pt ON pt.id = p.practice_type_id
                    WHERE p.client_id = $1
                    AND pt.category = 'visa'
                    AND (p.client_visible IS TRUE OR p.client_visible IS NULL)
                    AND p.status NOT IN ('cancelled', 'rejected')
                    ORDER BY p.created_at DESC, p.id DESC
                    LIMIT 1
                    """,
                    client_id,
                )
                permit = await self._current_permit(conn, client_id, visa_practice)
            except Exception as e:
                # The type only: the text can echo a date of the client.
                logger.warning("Could not fetch the current permit: %s", type(e).__name__)
                not_read.add("visa")

            # Get companies
            companies = []
            try:
                companies = await conn.fetch(
                    """
                    SELECT ccl.id, ccl.role, ccl.is_primary, c.company_name, c.company_type
                    FROM client_company_links ccl
                    JOIN companies c ON c.id = ccl.company_id
                    WHERE ccl.client_id = $1
                      AND ccl.status = 'active'
                      AND ccl.end_date IS NULL
                    """,
                    client_id,
                )
            except Exception as e:
                logger.warning("Could not fetch companies: %s", e)
                not_read.add("company")

            # Get primary company name
            primary_company = next(
                (c for c in companies if c["is_primary"]),
                companies[0] if companies else None,
            )

            # Get upcoming tax deadlines (next 30 days) — only for a client
            # the system knows has tax obligations at all (F-05).
            tax_deadlines = await self._tax_deadlines(conn, client_id, today_wita(), not_read)
            next_deadline = tax_deadlines[0] if tax_deadlines else None

            # Get action items (practices with required documents)
            action_items = []
            try:
                action_items = await conn.fetch(
                    """
                    SELECT p.id, pt.name as practice_name, p.missing_documents, p.status
                    FROM practices p
                    JOIN practice_types pt ON pt.id = p.practice_type_id
                    WHERE p.client_id = $1
                    AND (p.client_visible IS TRUE OR p.client_visible IS NULL)
                    AND p.status IN ('inquiry', 'in_progress', 'waiting_documents')
                    ORDER BY p.created_at DESC
                    LIMIT 5
                    """,
                    client_id,
                )
            except Exception as e:
                logger.warning("Could not fetch action items: %s", e)

            # Get unread messages count
            unread_count = 0
            try:
                unread_count = (
                    await conn.fetchval(
                        f"""
                    SELECT COUNT(*) FROM portal_messages
                    WHERE client_id = $1
                    AND direction = 'team_to_client'
                    AND read_at IS NULL
                    AND {message_visible_clause()}
                    """,
                        client_id,
                    )
                    or 0
                )
            except Exception as e:
                logger.warning("Could not fetch unread messages count: %s", e)

            # Get document counts
            doc_counts = None
            try:
                doc_counts = await conn.fetchrow(
                    f"""
                    SELECT
                        COUNT(*) as total,
                        COUNT(*) FILTER (WHERE status = 'pending') as pending
                    FROM documents
                    WHERE client_id = $1
                    AND {document_visibility_clause()}
                    AND {practice_visible_clause()}
                    """,
                    client_id,
                )
            except Exception as e:
                logger.warning("Could not fetch document counts: %s", e)

            # Build visa response
            visa_data = self._build_visa_dashboard_data(permit)

            # Build company response
            company_data = {
                "status": "active" if companies else "none",
                "primaryCompanyName": primary_company["company_name"] if primary_company else None,
                "totalCompanies": len(companies),
            }

            # Build tax response
            tax_data = {
                "status": self._get_tax_status(next_deadline),
                "nextDeadline": next_deadline["due_date"][:10] if next_deadline else None,
                "daysToDeadline": next_deadline["days_until"] if next_deadline else None,
            }

            # Build actions response
            actions = self._build_action_items(action_items, visa_data)

            return {
                "visa": visa_data,
                "company": company_data,
                "taxes": tax_data,
                "documents": {
                    "total": doc_counts["total"] if doc_counts else 0,
                    "pending": doc_counts["pending"] if doc_counts else 0,
                },
                "messages": {
                    "unread": unread_count,
                },
                "actions": actions,
                "not_read": sorted(not_read),
            }

    def _build_visa_dashboard_data(self, permit) -> dict[str, Any]:
        """Build visa data in frontend expected format."""
        if not permit:
            return {
                "status": "none",
                "type": None,
                "expiryDate": None,
                "daysRemaining": None,
            }

        expiry = _as_date(permit["expiry_date"])
        days_left = (expiry - today_wita()).days if expiry else None

        if permit["status"] != "completed":
            status = "pending"
        elif days_left is None or days_left > 90:
            status = "active"
        else:
            status = "warning" if days_left > 0 else "expired"

        return {
            "status": status,
            "type": permit["name"],
            "expiryDate": expiry.isoformat() if expiry else None,
            "daysRemaining": days_left,
        }

    def _build_visa_current(self, permit) -> dict[str, Any] | None:
        """Build `VisaInfo.current` (get_visa_status's detailed shape) from the
        same permit as the dashboard tile, so the two can't drift apart.

        A permit with NO expiry_date is "active" (completed) with no
        countdown — the same reading `_build_visa_dashboard_data` gives the
        tile and kita gives the operator ("Valid"). It used to read
        `days_left = 0` -> "expired", so the visa page said "Expired 0d ago"
        to a client the dashboard called active.

        `daysRemaining` is not clamped at 0: a document picked inside the
        30-day grace window reads "Expired 12d ago" on the page, as on the
        tile, not "Expired 0d ago".
        """
        if not permit:
            return None
        expiry = _as_date(permit["expiry_date"])
        days_left = (expiry - today_wita()).days if expiry else None

        if days_left is not None and days_left <= 0:
            status = "expired"
        elif permit["status"] == "completed":
            status = "active"
        else:
            status = "pending"

        issue = _as_date(permit["issue_date"])

        return {
            "type": permit["name"],
            "status": status,
            "issueDate": issue.strftime("%d %b %Y") if issue else "-",
            "expiryDate": expiry.strftime("%d %b %Y") if expiry else "-",
            "daysRemaining": days_left,
            "permitNumber": permit["permit_number"],
            "sponsor": permit["sponsor"],
        }

    def _get_tax_status(self, next_deadline) -> str:
        """Determine tax status relative to the next generic deadline.

        Never returns "compliant": status is derived only from distance to
        the next calendar deadline, not from actual filing/payment data, so
        it cannot assert compliance.
        """
        if not next_deadline:
            return "none"
        days = next_deadline["days_until"]
        if days < 0:
            return "overdue"
        if days <= 14:
            return "attention"
        return "upcoming"

    def _build_action_items(self, action_items, visa_data) -> list[dict[str, Any]]:
        """Build action items for dashboard."""
        actions = []
        action_id = 1

        # Add visa warning if expiring soon
        if visa_data["status"] == "warning" and visa_data["daysRemaining"]:
            actions.append(
                {
                    "id": f"visa-{action_id}",
                    "title": "Visa Expiring Soon",
                    "description": f"Your visa expires in {visa_data['daysRemaining']} days. Start renewal process.",
                    "priority": "high" if visa_data["daysRemaining"] <= 30 else "medium",
                    "type": "visa_renewal",
                    "href": "/portal/visa",
                },
            )
            action_id += 1

        # Add missing documents actions
        for item in action_items:
            raw_missing = item["missing_documents"]
            if isinstance(raw_missing, str):
                stripped = raw_missing.strip()
                if not stripped:
                    missing_docs: list[str] = []
                elif stripped.startswith("["):
                    try:
                        parsed = json.loads(stripped)
                        missing_docs = (
                            [str(d).strip() for d in parsed if str(d).strip()]
                            if isinstance(parsed, list)
                            else [p.strip() for p in stripped.split(",") if p.strip()]
                        )
                    except (ValueError, TypeError):
                        missing_docs = [p.strip() for p in stripped.split(",") if p.strip()]
                else:
                    missing_docs = [p.strip() for p in stripped.split(",") if p.strip()]
            elif isinstance(raw_missing, (list, tuple)):
                missing_docs = [str(d).strip() for d in raw_missing if str(d).strip()]
            else:
                missing_docs = []
            if missing_docs:
                actions.append(
                    {
                        "id": f"docs-{item['id']}",
                        "title": f"Documents Required: {item['practice_name']}",
                        "description": f"Please upload: {', '.join(missing_docs[:3])}{'...' if len(missing_docs) > 3 else ''}",
                        "priority": "high" if item["status"] == "waiting_documents" else "medium",
                        "type": "missing_documents",
                        "href": "/portal/process",
                    },
                )
                action_id += 1
                if action_id > 5:  # Max 5 actions
                    break

        return actions

    # ================================================
    # VISA & IMMIGRATION
    # ================================================

    @require_client_access
    async def get_visa_status(
        self,
        client_id: int,
        *,
        current_user: ClientContext,
    ) -> dict[str, Any]:
        """
        Get detailed visa and immigration status.

        Returns format expected by frontend VisaInfo type:
            - current: { type, status, issueDate, expiryDate, daysRemaining, permitNumber, sponsor }
            - history: [{ id, type, period, status }]
            - documents: [{ id, name, type, category, status, uploadDate, expiryDate, size, downloadUrl }]
        """
        async with self.pool.acquire() as conn:
            # Verify client exists
            client = await conn.fetchrow(
                "SELECT id FROM clients WHERE id = $1 AND deleted_at IS NULL",
                client_id,
            )
            if not client:
                raise ValueError(f"Client {client_id} not found")

            # The documents below follow their practice's visibility, unless the visibility
            # column is missing (the two practice fallbacks below), then there is nothing to read.
            document_practice_filter = practice_visible_clause("d")
            # Get current visa practice (completed)
            try:
                current_visa = await conn.fetchrow(
                    """
                    SELECT p.id, p.status, p.completion_date, pt.code, pt.name AS type_name
                    FROM practices p
                    JOIN practice_types pt ON pt.id = p.practice_type_id
                    WHERE p.client_id = $1
                    AND pt.category = 'visa'
                    AND (p.client_visible IS TRUE OR p.client_visible IS NULL)
                    AND p.status = 'completed'
                    ORDER BY p.created_at DESC, p.id DESC
                    LIMIT 1
                    """,
                    client_id,
                )
            except Exception as e:
                if self._is_undefined_column_error(e):
                    document_practice_filter = "TRUE"
                    current_visa = await conn.fetchrow(
                        """
                        SELECT p.id, p.status, p.completion_date, pt.code, pt.name AS type_name
                        FROM practices p
                        JOIN practice_types pt ON pt.id = p.practice_type_id
                        WHERE p.client_id = $1
                        AND pt.category = 'visa'
                        AND p.status = 'completed'
                        ORDER BY p.created_at DESC, p.id DESC
                        LIMIT 1
                        """,
                        client_id,
                    )
                else:
                    raise

            # Get visa history (all visa practices)
            try:
                visa_history = await conn.fetch(
                    """
                    SELECT p.id, pt.code, pt.name, p.start_date, p.completion_date, p.status
                    FROM practices p
                    JOIN practice_types pt ON pt.id = p.practice_type_id
                    WHERE p.client_id = $1
                    AND pt.category = 'visa'
                    AND (p.client_visible IS TRUE OR p.client_visible IS NULL)
                    AND p.status = ANY($2::text[])
                    ORDER BY p.start_date DESC
                    """,
                    client_id,
                    _VISA_HISTORY_OBTAINED_STATUSES,
                )
            except Exception as e:
                if self._is_undefined_column_error(e):
                    document_practice_filter = "TRUE"
                    visa_history = await conn.fetch(
                        """
                        SELECT p.id, pt.code, pt.name, p.start_date, p.completion_date, p.status
                        FROM practices p
                        JOIN practice_types pt ON pt.id = p.practice_type_id
                        WHERE p.client_id = $1
                        AND pt.category = 'visa'
                        AND p.status = ANY($2::text[])
                        ORDER BY p.start_date DESC
                        """,
                        client_id,
                        _VISA_HISTORY_OBTAINED_STATUSES,
                    )
                else:
                    raise

            # Get immigration documents — whitelist is case-INsensitive:
            # production stores 'MERP' uppercase-only (measured 2026-09-21,
            # zero lowercase rows) and the old exact-match `IN` silently
            # dropped every one of them.
            documents = await conn.fetch(
                f"""
                SELECT d.id, d.document_type, d.file_name, d.status,
                       d.expiry_date, d.file_url, d.file_id, d.file_size_kb, d.created_at
                FROM documents d
                WHERE d.client_id = $1
                AND {document_visibility_clause("d")}
                AND {document_practice_filter}
                AND LOWER(d.document_type) IN (
                    'passport', 'photo', 'cv', 'sponsor_letter',
                    'sktt', 'stm', 'kitas_card', 'merp', 'visa'
                )
                ORDER BY d.created_at DESC
                """,
                client_id,
            )

            # Not degraded to "no visa" when the reading fails: the page has
            # its own "could not load" state for that.
            permit = await self._current_permit(conn, client_id, current_visa)
            current = self._build_visa_current(permit)

            # Build history response (matching frontend VisaHistoryItem)
            history = []
            for v in visa_history:
                # Determine period string
                start = v["start_date"].strftime("%b %Y") if v["start_date"] else ""
                end = v["completion_date"].strftime("%b %Y") if v["completion_date"] else ""
                period = f"{start} - {end}" if start and end else start or end or "-"

                # Map status to frontend expected values
                hist_status = "expired" if v["status"] == "expired" else "completed"

                history.append(
                    {
                        "id": str(v["id"]),
                        "type": f"{v['code']} - {v['name']}" if v["code"] else v["name"],
                        "period": period,
                        "status": hist_status,
                    },
                )

            # Build documents response (matching frontend PortalDocument)
            doc_list = []
            for d in documents:
                # Map document type to category
                category_map = {
                    "passport": "Identity",
                    "photo": "Identity",
                    "cv": "Supporting",
                    "sponsor_letter": "Sponsorship",
                    "sktt": "Immigration",
                    "stm": "Immigration",
                    "kitas_card": "Immigration",
                    "merp": "Immigration",
                    "visa": "Immigration",
                }

                # Map status
                status_map = {
                    "verified": "verified",
                    "issued": "verified",
                    "pending": "pending",
                    "rejected": "expired",
                    "expired": "expired",
                }

                doc_list.append(
                    {
                        "id": str(d["id"]),
                        "name": d["file_name"],
                        "type": d["document_type"],
                        # category_map keys are lowercase; look up
                        # case-insensitively too, or the same 'MERP'
                        # uppercase rows the whitelist fix now surfaces
                        # would fall through to "Other".
                        "category": category_map.get((d["document_type"] or "").lower(), "Other"),
                        "status": status_map.get(d["status"], "pending"),
                        "uploadDate": d["created_at"].strftime("%d %b %Y")
                        if d["created_at"]
                        else "-",
                        "expiryDate": d["expiry_date"].strftime("%d %b %Y")
                        if d["expiry_date"]
                        else None,
                        "size": f"{d['file_size_kb']} KB" if d["file_size_kb"] else "-",
                        "downloadUrl": f"/api/portal/documents/{d['id']}/download"
                        if d["file_url"] or d["file_id"]
                        else None,
                    },
                )

            return {
                "current": current,
                "history": history,
                "documents": doc_list,
            }

    # ================================================
    # COMPANIES
    # ================================================

    @require_client_access
    async def get_companies(
        self,
        client_id: int,
        *,
        current_user: ClientContext,
    ) -> list[dict[str, Any]]:
        """Get all companies associated with client."""
        async with self.pool.acquire() as conn:
            companies = await conn.fetch(
                """
                SELECT ccl.id, ccl.role, ccl.is_primary, ccl.created_at,
                       ccl.ownership_percentage, ccl.status as link_status,
                       c.id as company_id, c.company_name, c.company_type,
                       c.nib, c.npwp_company, c.kbli_code, c.status as company_status
                FROM client_company_links ccl
                JOIN companies c ON c.id = ccl.company_id
                WHERE ccl.client_id = $1
                  AND ccl.status = 'active'
                  AND ccl.end_date IS NULL
                ORDER BY ccl.is_primary DESC, ccl.created_at
                """,
                client_id,
            )

            return [
                {
                    "id": c["id"],
                    "company_id": c["company_id"],
                    "name": c["company_name"],
                    "type": c["company_type"],
                    "role": c["role"],
                    "isPrimary": c["is_primary"],
                    "ownership_pct": float(c["ownership_percentage"])
                    if c["ownership_percentage"]
                    else None,
                    "nib": c["nib"],
                    "npwp": c["npwp_company"],
                    "kbli": c["kbli_code"],
                    "status": c["company_status"],
                    "link_status": c["link_status"],
                }
                for c in companies
            ]

    @require_client_access
    async def get_company_detail(
        self,
        client_id: int,
        company_id: int,
        *,
        current_user: ClientContext,
    ) -> dict[str, Any]:
        """Get detailed company information."""
        async with self.pool.acquire() as conn:
            # Verify client owns this company
            ownership = await conn.fetchrow(
                """
                SELECT ccl.role, ccl.is_primary, ccl.ownership_percentage
                FROM client_company_links ccl
                WHERE ccl.client_id = $1 AND ccl.company_id = $2
                  AND ccl.status = 'active'
                  AND ccl.end_date IS NULL
                """,
                client_id,
                company_id,
            )
            if not ownership:
                raise ValueError("Company not found or not accessible")

            # Get company profile
            company = await conn.fetchrow(
                """
                SELECT * FROM companies WHERE id = $1
                """,
                company_id,
            )

            # Get company practices (licenses, registrations)
            hidden_practice_filter = "p.client_visible IS NOT FALSE"
            try:
                practices = await conn.fetch(
                    f"""
                    SELECT p.id, pt.code, pt.name, p.status,
                           p.completion_date, (psc.company_id IS NOT NULL) AS tied_to_company
                    FROM practices p
                    JOIN practice_types pt ON pt.id = p.practice_type_id
                    {_COMPANY_SCOPE_JOIN}
                    WHERE p.client_id = $1
                    AND pt.category = 'company'
                    AND (p.client_visible IS TRUE OR p.client_visible IS NULL)
                    AND {_COMPANY_SCOPE_WHERE}
                    AND {_COMPANY_LIVE_PRACTICE_WHERE}
                    ORDER BY p.created_at DESC, p.id DESC
                    """,
                    client_id,
                    company_id,
                )
            except Exception as e:
                if self._is_undefined_column_error(e):
                    # No visibility column to read: the documents query below drops it too.
                    hidden_practice_filter = "TRUE"
                    practices = await conn.fetch(
                        f"""
                        SELECT p.id, pt.code, pt.name, p.status,
                               p.completion_date, (psc.company_id IS NOT NULL) AS tied_to_company
                        FROM practices p
                        JOIN practice_types pt ON pt.id = p.practice_type_id
                        {_COMPANY_SCOPE_JOIN}
                        WHERE p.client_id = $1
                        AND pt.category = 'company'
                        AND {_COMPANY_SCOPE_WHERE}
                        AND {_COMPANY_LIVE_PRACTICE_WHERE}
                        ORDER BY p.created_at DESC, p.id DESC
                        """,
                        client_id,
                        company_id,
                    )
                else:
                    raise

            # Get company documents
            documents = await conn.fetch(
                f"""
                SELECT d.id, d.document_type, d.file_name, d.status, d.file_url, d.file_id
                FROM documents d
                JOIN practices p ON p.id = d.practice_id
                JOIN practice_types pt ON pt.id = p.practice_type_id
                {_COMPANY_SCOPE_JOIN}
                WHERE p.client_id = $1
                AND pt.category = 'company'
                AND {document_visibility_clause("d")}
                AND {hidden_practice_filter}
                AND {_COMPANY_SCOPE_WHERE}
                ORDER BY d.created_at DESC
                """,
                client_id,
                company_id,
            )

            # Get all directors/shareholders linked to this company
            directors = await conn.fetch(
                """
                SELECT cl.full_name, ccl.role, ccl.ownership_percentage
                FROM client_company_links ccl
                JOIN clients cl ON cl.id = ccl.client_id
                WHERE ccl.company_id = $1
                  AND ccl.status = 'active'
                  AND ccl.end_date IS NULL
                ORDER BY ccl.is_primary DESC, ccl.role, cl.full_name
                """,
                company_id,
            )

            # Parse custom_fields safely
            custom = company["custom_fields"] or {}
            if isinstance(custom, str):
                try:
                    custom = json.loads(custom)
                except Exception:
                    custom = {}
            if not isinstance(custom, dict):
                custom = {}

            return {
                "id": company["id"],
                "name": company["company_name"],
                "type": company["company_type"],
                "nib": company["nib"],
                "npwp": company["npwp_company"],
                "kbli": company["kbli_code"],
                "status": company["status"],
                "address": company["registered_address"],
                "email": company["company_email"],
                "phone": company["company_phone"],
                "akta_no": company["akta_pendirian_no"],
                "akta_date": company["akta_pendirian_date"].isoformat()
                if company["akta_pendirian_date"]
                else None,
                "sk_number": company["sk_menhumkam_no"],
                "tax_office": custom.get("tax_office"),
                "company_status": custom.get("company_status"),
                "investment_type": custom.get("investment_type"),
                "authorized_capital": custom.get("authorized_capital"),
                "ownership": {
                    "role": ownership["role"],
                    "is_primary": ownership["is_primary"],
                    "pct": float(ownership["ownership_percentage"])
                    if ownership["ownership_percentage"]
                    else None,
                },
                "licenses": [
                    {
                        "id": p["id"],
                        "code": p["code"],
                        "name": p["name"],
                        "status": p["status"],
                        # A matter has no date read off a document to tell.
                        "expiry_date": None,
                        "tied_to_company": p["tied_to_company"],
                    }
                    for p in practices
                ],
                "documents": [
                    {
                        "id": d["id"],
                        "type": d["document_type"],
                        "name": d["file_name"],
                        "downloadable": d["file_url"] is not None or d["file_id"] is not None,
                    }
                    for d in documents
                ],
                # kita writes link roles capitalised ("Director"), older rows
                # are lowercase: compare normalised. A link counts as a
                # shareholder only when it holds shares or says so — a
                # director without shares is an officer, not a shareholder.
                "directors": [d["full_name"] for d in directors if _link_role(d) in _OFFICER_ROLES],
                # `directors` holds names only, commissioners included: the
                # page needs the role to word each person correctly.
                "officers": [
                    {"name": d["full_name"], "role": _link_role(d)}
                    for d in directors
                    if _link_role(d) in _OFFICER_ROLES
                ],
                "shareholders": [
                    {
                        "name": d["full_name"],
                        "pct": float(d["ownership_percentage"])
                        if d["ownership_percentage"]
                        else None,
                    }
                    for d in directors
                    if d["ownership_percentage"] or _link_role(d) == "shareholder"
                ],
            }

    @cache_invalidating(
        [
            lambda _self, client_id, *_a, **_k: f"zantara:portal_dashboard:{client_id}:*",
            lambda _self, client_id, *_a, **_k: f"zantara:crm_client:{client_id}:*",
        ]
    )
    @require_client_access
    async def set_primary_company(
        self,
        client_id: int,
        company_id: int,
        *,
        current_user: ClientContext,
    ) -> dict[str, Any]:
        """Set a company as primary for the client."""
        async with self.pool.acquire() as conn, conn.transaction():
            # Clear previous primary
            await conn.execute(
                """
                    UPDATE client_company_links
                    SET is_primary = false
                    WHERE client_id = $1
                    """,
                client_id,
            )

            # Set new primary
            result = await conn.execute(
                """
                    UPDATE client_company_links
                    SET is_primary = true
                    WHERE client_id = $1 AND company_id = $2
                      AND status = 'active'
                      AND end_date IS NULL
                    """,
                client_id,
                company_id,
            )

            if result == "UPDATE 0":
                raise ValueError("Company not found or not accessible")

            return {"success": True, "primary_company_id": company_id}

    # ================================================
    # TAXES
    # ================================================

    @require_client_access
    async def get_tax_overview(
        self,
        client_id: int,
        *,
        current_user: ClientContext,
    ) -> dict[str, Any]:
        """
        Get tax overview and upcoming deadlines.

        Returns format expected by frontend TaxOverview:
        - summary: { status, totalDue, nextDeadline, daysToDeadline }
        - obligations: list of TaxObligation
        - history: list of TaxHistoryItem
        """
        async with self.pool.acquire() as conn:
            # Get tax-related practices (for obligations)
            tax_practices = []
            try:
                tax_practices = await conn.fetch(
                    """
                    SELECT p.id, pt.code, pt.name, p.status, p.created_at
                    FROM practices p
                    JOIN practice_types pt ON pt.id = p.practice_type_id
                    WHERE p.client_id = $1
                    AND pt.category = 'tax'
                    AND (p.client_visible IS TRUE OR p.client_visible IS NULL)
                    ORDER BY p.created_at DESC, p.id DESC
                    """,
                    client_id,
                )
            except Exception as e:
                logger.warning("Could not fetch tax practices: %s", e)

            # Generate standard tax deadlines — only for a client the system
            # knows has tax obligations at all (F-05). Without this gate a
            # client with no company, no tax practice and no NPWP was shown
            # three dated "Pending" obligations that are not theirs.
            deadlines = await self._tax_deadlines(conn, client_id, today_wita())

            # Build obligations from deadlines (upcoming tax filings)
            obligations = []
            for d in deadlines:
                obligations.append(
                    {
                        "id": d["id"],
                        "name": d["name"],
                        "type": _OBLIGATION_TYPES[d["unit"]],
                        "period": d["period"],
                        "dueDate": d["due_date"],
                        "status": "overdue" if d["days_until"] < 0 else "pending",
                        "amount": None,
                    },
                )

            # Build history from completed tax practices
            history = []
            for p in tax_practices:
                if p["status"] in ("completed", "filed"):
                    history.append(
                        {
                            "id": str(p["id"]),
                            "name": p["name"],
                            "period": p["created_at"].strftime("%b %Y")
                            if p["created_at"]
                            else "N/A",
                            "filedDate": p["created_at"].isoformat() if p["created_at"] else None,
                            "amount": 0,  # No amount stored in practices
                        },
                    )

            # Calculate summary
            next_deadline = None
            days_to_deadline = None
            if deadlines:
                next_deadline = deadlines[0]["due_date"]
                days_to_deadline = deadlines[0]["days_until"]

            # Determine status based on deadlines (never "compliant": this
            # is only distance to the next generic calendar deadline, not
            # actual filing/payment data)
            status = "none" if days_to_deadline is None else "upcoming"
            if days_to_deadline is not None:
                if days_to_deadline < 0:
                    status = "overdue"
                elif days_to_deadline <= 14:
                    status = "attention"

            return {
                "summary": {
                    "status": status,
                    # No payment tracking exists in this system: there is no
                    # amount to sum. It used to emit 0, which the portal
                    # rendered as a confident "Rp 0" — a figure the backend
                    # had not measured (portal audit finding, ux F2). None
                    # means "not tracked" and the UI says so.
                    "totalDue": None,
                    "nextDeadline": next_deadline,
                    "daysToDeadline": days_to_deadline,
                },
                "obligations": obligations,
                "history": history,
            }

    # ================================================
    # TIMELINE
    # ================================================

    @require_client_access
    async def get_timeline(
        self,
        client_id: int,
        limit: int = 50,
        *,
        current_user: ClientContext,
    ) -> dict[str, Any]:
        """
        Get client activity timeline.

        Combines:
        - Messages (sent and received)
        - Document uploads
        - Practice status changes
        - Upcoming deadlines

        Returns format expected by frontend TimelineResponse:
            - scope: 'portal'
            - entries: list of TimelineEntry
            - lastUpdated: timestamp
        """

        entries = []

        async with self.pool.acquire() as conn:
            # Persisted portal timeline events (preferred when available)
            try:
                timeline_events = await conn.fetch(
                    f"""
                    SELECT id, event_type, title, description, event_date,
                           (SELECT p.id FROM practices p
                            WHERE p.id = timeline_events.practice_id
                              AND p.client_id = timeline_events.client_id) AS practice_id
                    FROM timeline_events
                    WHERE client_id = $1
                      AND client_visible = true
                      AND {practice_visible_clause(table="timeline_events")}
                    ORDER BY event_date DESC
                    LIMIT $2
                    """,
                    client_id,
                    limit,
                )

                now = datetime.now(timezone.utc)
                for ev in timeline_events:
                    event_type = ev["event_type"]
                    # Map event types to the frontend-supported TimelineEntryType union.
                    if event_type in ("document_request", "document_received"):
                        entry_type = "document"
                    elif event_type in ("deadline", "payment_due", "appointment", "reminder"):
                        entry_type = "deadline"
                    else:
                        entry_type = "practice"

                    occurred_at = ev["event_date"]
                    is_future = bool(occurred_at and occurred_at > now)

                    entries.append(
                        {
                            "id": f"event-{ev['id']}",
                            "type": entry_type,
                            "occurredAt": occurred_at.isoformat()
                            if occurred_at
                            else now.isoformat(),
                            "title": ev["title"],
                            "description": event_description(ev["description"]),
                            "status": event_type,
                            "unread": False,
                            "isFuture": is_future,
                            "entity": {"practiceId": ev["practice_id"]}
                            if ev["practice_id"]
                            else {},
                        },
                    )
            except Exception as e:
                if not self._is_undefined_table_error(e):
                    logger.warning("Could not fetch timeline_events: %s", e)

            # Get recent messages
            try:
                messages = await conn.fetch(
                    f"""
                    SELECT id, subject, content, direction, created_at, read_at
                    FROM portal_messages
                    WHERE client_id = $1 AND {message_visible_clause()}
                    ORDER BY created_at DESC
                    LIMIT $2
                    """,
                    client_id,
                    limit // 3,  # Allocate 1/3 of limit to messages
                )
                for msg in messages:
                    entries.append(
                        {
                            "id": f"msg-{msg['id']}",
                            "type": "message",
                            "occurredAt": msg["created_at"].isoformat(),
                            "title": msg["subject"] or "New Message",
                            "description": msg["content"][:100]
                            + ("..." if len(msg["content"]) > 100 else ""),
                            "status": "sent"
                            if msg["direction"] == "client_to_team"
                            else "received",
                            "unread": msg["direction"] == "team_to_client"
                            and msg["read_at"] is None,
                            "isFuture": False,
                            "entity": {"messageId": str(msg["id"])},
                        },
                    )
            except Exception as e:
                logger.warning("Could not fetch messages for timeline: %s", e)

            # Get recent documents
            try:
                documents = await conn.fetch(
                    f"""
                    SELECT id, document_type, file_name, status, created_at
                    FROM documents
                    WHERE client_id = $1 AND {document_visibility_clause()}
                      AND {practice_visible_clause()}
                    ORDER BY created_at DESC
                    LIMIT $2
                    """,
                    client_id,
                    limit // 3,
                )
                for doc in documents:
                    entries.append(
                        {
                            "id": f"doc-{doc['id']}",
                            "type": "document",
                            "occurredAt": doc["created_at"].isoformat(),
                            "title": document_title(doc["document_type"], doc["file_name"]),
                            "description": f"Type: {doc['document_type']}",
                            "status": doc["status"],
                            "unread": False,
                            "isFuture": False,
                            "entity": {"documentId": str(doc["id"])},
                        },
                    )
            except Exception as e:
                logger.warning("Could not fetch documents for timeline: %s", e)

            # Get recent practice updates
            try:
                practices = await conn.fetch(
                    """
                    SELECT p.id, pt.name, pt.category, p.status, p.updated_at
                    FROM practices p
                    JOIN practice_types pt ON pt.id = p.practice_type_id
                    WHERE p.client_id = $1
                    AND (p.client_visible IS TRUE OR p.client_visible IS NULL)
                    ORDER BY p.updated_at DESC
                    LIMIT $2
                    """,
                    client_id,
                    limit // 3,
                )
                for p in practices:
                    entries.append(
                        {
                            "id": f"practice-{p['id']}",
                            "type": "practice",
                            "occurredAt": p["updated_at"].isoformat()
                            if p["updated_at"]
                            else datetime.now(timezone.utc).isoformat(),
                            "title": f"{p['name']} Update",
                            "description": f"Status: {p['status']}",
                            "status": p["status"],
                            "unread": False,
                            "isFuture": False,
                            "entity": {
                                "practiceId": p["id"],
                                "practiceCategory": p["category"],
                            },
                        },
                    )
            except Exception as e:
                logger.warning("Could not fetch practices for timeline: %s", e)

            # Add upcoming deadlines (future events) — same gate as the
            # dashboard and the Taxes page (F-05).
            deadlines = await self._tax_deadlines(conn, client_id, today_wita())
            for deadline in deadlines[:3]:  # Max 3 deadlines
                days = deadline["days_until"]
                entries.append(
                    {
                        "id": deadline["id"],
                        "type": "deadline",
                        "occurredAt": deadline["due_date"],
                        "title": f"Tax Deadline: {deadline['name']}",
                        "description": f"Due in {days} days"
                        if days >= 0
                        else f"Overdue by {-days} days",
                        "status": deadline["urgency"],
                        "unread": False,
                        "isFuture": True,
                    },
                )

        # Sort by date descending
        entries.sort(key=lambda x: x["occurredAt"], reverse=True)

        return {
            "scope": "portal",
            "entries": entries[:limit],
            "lastUpdated": int(time.time() * 1000),
        }

    # ================================================
    # HELPER METHODS
    # ================================================

    async def _has_tax_footprint(
        self, conn, client_id: int, not_read: set[str] | None = None
    ) -> bool:
        """Does this client have anything that makes a tax calendar theirs?

        Shown unconditionally, a brand-new client with no company, no tax
        practice and no NPWP saw dated obligations marked "Pending" on their
        Taxes page and a live countdown on their dashboard: statutory dates
        that are not, as far as this system knows, theirs to file (portal
        audit finding F-05). A footprint is one live company link (null-safe,
        as ``ACTIVE_LINK_SQL``), one non-cancelled client-visible practice of
        a tax category, or an NPWP on the client record.

        FAILS OPEN on a query error (returns True, i.e. keep showing the
        calendar): hiding a real deadline from a real taxpayer is the worse
        of the two errors, and every other query in this mixin degrades the
        same way rather than blanking the page. It leaves "taxes" in
        `not_read`, so that no date is not told as nothing due.
        """
        try:
            return bool(
                await conn.fetchval(
                    f"""
                    SELECT
                        EXISTS (
                            SELECT 1 FROM client_company_links l
                            WHERE l.client_id = $1 AND {ACTIVE_LINK_SQL}
                        )
                        OR EXISTS (
                            SELECT 1 FROM practices p
                            JOIN practice_types pt ON pt.id = p.practice_type_id
                            WHERE p.client_id = $1 AND pt.category = ANY($2::text[])
                              AND lower(btrim(coalesce(p.status, ''))) NOT IN ('cancelled', 'canceled')
                              AND (p.client_visible IS TRUE OR p.client_visible IS NULL)
                        )
                        OR EXISTS (
                            SELECT 1 FROM clients
                            WHERE id = $1 AND npwp IS NOT NULL AND btrim(npwp) <> ''
                        )
                    """,
                    client_id,
                    list(TAX_CATEGORIES),
                ),
            )
        except Exception as e:
            logger.warning("Could not determine tax footprint for client %s: %s", client_id, e)
            if not_read is not None:
                not_read.add("taxes")
            return True

    async def _tax_deadlines(
        self, conn, client_id: int, today: date, not_read: set[str] | None = None
    ) -> list[dict[str, Any]]:
        """The law's dates for this client's companies, soonest first (rule 5.12).

        A reading that fails leaves "taxes" in `not_read`, in part too: a duty that cannot
        be dated is left out and the dates of the others stay.
        """
        if not await self._has_tax_footprint(conn, client_id, not_read):
            return []
        try:
            return await portal_tax_dates(conn, client_id, today, not_read)
        except (
            Exception
        ) as e:  # the date read degrades to [], the footprint above already failed open
            logger.warning("Could not read tax dates for client %s: %s", client_id, e)
            if not_read is not None:
                not_read.add("taxes")
            return []


__all__ = ["PortalDashboardMixin"]
