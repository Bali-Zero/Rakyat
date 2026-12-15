"""
FastAPI router — CRM Partners module (v1).

21 endpoints covering partner lifecycle, referrals, commissions, self-serve
/me routes for partner-role users, and a finance CSV export.

SCAR 2026-03-26: every mutation handler does `except HTTPException: raise`
BEFORE the generic `except Exception`.

Pre-flight findings (2026-04-20):
- get_current_user returns dict[str, Any] with keys:
    email, user_id, role, permissions (list, not set)
  NOT an object — use user["role"], user["user_id"].
- No partner_id in user dict; /me endpoints query team_members.partner_id from DB.
- DB dep is get_database_pool (returns Pool); use `async with pool.acquire() as conn`.
- Finance permission: check "finance.mark_paid" in permissions list; admin alone
  is sufficient as v1 fallback (permissions not yet wired to JWT for all clients).

CATA-5 (2026-04-21): Production has NO `users` table. JWT user_id is already a
string (team_members.id VARCHAR, email-like). All actor_user params pass
user["user_id"] directly — no UUID(str(...)) wrapping needed.
/me endpoints now query team_members.partner_id (not users.partner_id).
"""

from __future__ import annotations

import csv
import dataclasses
import io
import logging
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, EmailStr, model_validator

from backend.app.dependencies import get_current_user, get_database_pool
from backend.services.crm.partners.commission_engine import CommissionEngine
from backend.services.crm.partners.repository import PartnersRepository
from backend.services.crm.partners.service import (
    INTERNAL_ROLES_ALWAYS_ALLOWED as _SERVICE_INTERNAL_ROLES,
)
from backend.services.crm.partners.service import (
    PartnersService,
    verify_partner_access_with_role,
)
from backend.services.crm.partners.sterilize import (
    sterilize_service_type_for_partner as _sterilize_service_type_for_partner,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/partners", tags=["partners"])


_MAX_PERCENTAGE = Decimal("100")
# partners.default_commission_value is NUMERIC(14,4).
_MAX_COMMISSION_VALUE = Decimal("9999999999.9999")


def _commission_violation(kind: str | None, value: Decimal | None) -> str | None:
    """Why this commission kind/value pair is out of range, or None when it is fine.

    A percentage tops out at 100. When the kind is not known, the bound is the
    largest value the column holds.
    """
    if value is None:
        return None
    if value < 0:
        return "default_commission_value must not be negative"
    ceiling = _MAX_PERCENTAGE if kind == "percentage" else _MAX_COMMISSION_VALUE
    if value > ceiling:
        return f"default_commission_value must be at most {ceiling}"
    return None


# ── Pydantic request models ──────────────────────────────────────────────────


class PartnerCreate(BaseModel):
    full_name: str
    email: EmailStr
    entity_type: Literal["individual", "corporate_pt", "corporate_cv", "foreign"]
    work_role: str | None = None
    company_name: str | None = None
    office_address: str | None = None
    phone: str | None = None
    preferred_language: str = "id"
    npwp: str | None = None
    nik: str | None = None
    tax_withholding_category: Literal["pph21", "pph23", "exempt", "tbd"] = "tbd"
    fiscal_address: str | None = None
    bank_name: str | None = None
    bank_account_holder: str | None = None
    bank_account_number: str | None = None
    ewallet_type: str | None = None
    ewallet_number: str | None = None
    payment_currency: str = "IDR"
    iban: str | None = None
    payment_notes: str | None = None
    default_commission_type: Literal["percentage", "flat"] = "percentage"
    default_commission_value: Decimal = Decimal("10.0")
    # CATA-5: team member IDs are strings (email-like identifiers, e.g. "zero@balizero.com")
    # from team_members.id VARCHAR — not UUIDs.
    assigned_to: str | None = None
    pdp_consent_version: str | None = None
    terms_version: str | None = None

    @model_validator(mode="after")
    def _bound_commission_value(self) -> PartnerCreate:
        problem = _commission_violation(self.default_commission_type, self.default_commission_value)
        if problem:
            raise ValueError(problem)
        return self


# Every partner has a value in these: the columns that hold one for every row, the
# language its mails are written in, and the versions of what it consented to.
_PARTNER_FIELDS_NEVER_EMPTIED = (
    "full_name",
    "email",
    "entity_type",
    "preferred_language",
    "tax_withholding_category",
    "payment_currency",
    "default_commission_type",
    "default_commission_value",
    "pdp_consent_version",
    "terms_version",
)


class PartnerUpdate(BaseModel):
    full_name: str | None = None
    email: EmailStr | None = None
    entity_type: Literal["individual", "corporate_pt", "corporate_cv", "foreign"] | None = None
    work_role: str | None = None
    company_name: str | None = None
    office_address: str | None = None
    phone: str | None = None
    preferred_language: str | None = None
    npwp: str | None = None
    nik: str | None = None
    tax_withholding_category: Literal["pph21", "pph23", "exempt", "tbd"] | None = None
    fiscal_address: str | None = None
    bank_name: str | None = None
    bank_account_holder: str | None = None
    bank_account_number: str | None = None
    ewallet_type: str | None = None
    ewallet_number: str | None = None
    payment_currency: str | None = None
    iban: str | None = None
    payment_notes: str | None = None
    default_commission_type: Literal["percentage", "flat"] | None = None
    default_commission_value: Decimal | None = None
    pdp_consent_version: str | None = None
    terms_version: str | None = None

    @model_validator(mode="after")
    def _a_field_every_partner_has_is_not_emptied(self) -> PartnerUpdate:
        """A field sent as null is emptied; these may be changed, never emptied."""
        emptied = [
            name
            for name in _PARTNER_FIELDS_NEVER_EMPTIED
            if name in self.model_fields_set and getattr(self, name) is None
        ]
        if emptied:
            raise ValueError(f"cannot be empty: {', '.join(emptied)}")
        return self

    @model_validator(mode="after")
    def _bound_commission_value(self) -> PartnerUpdate:
        # When the kind is not part of this request, the update route checks the
        # value against the stored kind (see update_partner).
        problem = _commission_violation(self.default_commission_type, self.default_commission_value)
        if problem:
            raise ValueError(problem)
        return self


class ReassignRequest(BaseModel):
    # CATA-5: team member IDs are strings (email-like identifiers, e.g. "zero@balizero.com")
    # from team_members.id VARCHAR — not UUIDs.
    new_user_id: str | None
    reason: str


class BulkReassignRequest(BaseModel):
    partner_ids: list[UUID]
    # CATA-5: team member IDs are strings (email-like identifiers, e.g. "zero@balizero.com")
    # from team_members.id VARCHAR — not UUIDs.
    new_user_id: str
    reason: str


class ReferralCreate(BaseModel):
    practice_id: int
    notes: str | None = None


class ReferralSwap(BaseModel):
    new_partner_id: UUID


class CommissionMarkPaidRequest(BaseModel):
    paid_via: str
    payment_reference: str
    payment_proof_url: str | None = None
    receipt_type: Literal["kwitansi", "invoice", "none"] | None = None
    receipt_file_url: str | None = None


class ClawbackRequest(BaseModel):
    reason: str
    amount_idr: Decimal | None = None


class WaiveRequest(BaseModel):
    reason: str


# ── Helpers ──────────────────────────────────────────────────────────────────


def _is_admin_user(user: dict[str, Any]) -> bool:
    """True if the user has admin-equivalent access.

    Production reality (discovered 2026-04-21 during browser QA):
    team_members.role carries job titles like 'Founder', 'CEO',
    'Executive Consultant' — NOT a flat 'admin'/'team' enum. The
    canonical admin allowlist lives in settings.admin_emails_set.

    Admin access = email in admin_emails_set, OR (role IN {'admin',
    'founder'} case-insensitive for legacy compatibility).
    """
    from backend.app.core.config import settings

    email = (user.get("email") or "").strip().lower()
    if email and email in settings.admin_emails_set:
        return True
    role = (user.get("role") or "").strip().lower()
    return role in {"admin", "founder"}


def _is_partner_role(user: dict[str, Any]) -> bool:
    """True if the user is logged in as a partner (not internal team)."""
    role = (user.get("role") or "").strip().lower()
    return role == "partner"


# Partner-facing projections (FIX-1212 be-crm-h50/h73): a partner reads its own
# rows, never the staff-side columns. These are ALLOW-LISTS: a column added to
# the dataclass later stays hidden until it is listed here on purpose.
_PARTNER_COMMISSION_FIELDS: tuple[str, ...] = (
    "id",
    "partner_id",
    "entry_type",
    "status",
    "base_amount_idr",
    "gross_amount_idr",
    "withholding_amount_idr",
    "net_amount_idr",
    "accrued_at",
    "approved_at",
    "paid_at",
    "paid_via",
    "receipt_type",
    "created_at",
)
_PARTNER_REFERRAL_FIELDS: tuple[str, ...] = (
    "id",
    "partner_id",
    "share_percent",
    "referred_at",
)


def _row_dict(row: Any) -> dict[str, Any]:
    return dataclasses.asdict(row) if dataclasses.is_dataclass(row) else dict(row)


def _partner_safe_commission(row: Any) -> dict[str, Any]:
    """The commission columns a partner may see (no staff ids, reasons or keys)."""
    data = _row_dict(row)
    return {k: data.get(k) for k in _PARTNER_COMMISSION_FIELDS}


def _partner_safe_referral(row: Any) -> dict[str, Any]:
    """The referral columns a partner may see (no notes, staff id or practice id)."""
    data = _row_dict(row)
    return {k: data.get(k) for k in _PARTNER_REFERRAL_FIELDS}


def _require_admin(user: dict[str, Any]) -> None:
    """Raise 403 if user is not admin-equivalent (email allowlist or legacy role)."""
    if not _is_admin_user(user):
        raise HTTPException(status_code=403, detail="admin only")


# CATA-6: SSOT lives in backend.services.crm.partners.service. Kept as a
# module-level re-export so callers that imported this name from the router
# (tests, etc.) keep working, but there is only ONE source of truth.
_INTERNAL_ROLES_ALWAYS_ALLOWED: frozenset[str] = _SERVICE_INTERNAL_ROLES


def _require_team_or_admin(user: dict[str, Any]) -> None:
    """Raise 403 if user is partner-role or has no recognized internal role.

    CATA-2: list/create partner endpoints and CATA-3: referral creation
    must be blocked at the router for the 'partner' role. Only internal
    users (team members or admin-equivalent) interact with partners on
    behalf of the business.

    Production 'team_members.role' is a free-text job title ('Founder',
    'Tax Lead', etc.). Whitelist covers legacy values ('admin', 'team')
    plus the actual production role strings. Admin-email allowlist also
    allows access. Falls closed: unknown role + non-admin email → 403.
    """
    if _is_partner_role(user):
        raise HTTPException(status_code=403, detail="team or admin role required")
    if _is_admin_user(user):
        return
    role = (user.get("role") or "").strip().lower()
    if role in _INTERNAL_ROLES_ALWAYS_ALLOWED:
        return
    raise HTTPException(status_code=403, detail="team or admin role required")


def _require_finance(user: dict[str, Any]) -> None:
    """Raise 403 if user lacks the explicit finance.mark_paid permission.

    CRIT-3: The previous admin-role fallback ('admin always has finance') was
    removed. finance.mark_paid is a separate, load-bearing permission that must
    be granted explicitly in the JWT token — even for admins.

    Spec: admin role grants CRM management; it does NOT automatically grant
    the ability to approve payments. The finance team holds finance.mark_paid.
    """
    perms = user.get("permissions") or []
    if "finance.mark_paid" not in perms:
        raise HTTPException(status_code=403, detail="finance.mark_paid permission required")


def _escape_csv_formula(value: Any) -> Any:
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return f"'{value}"
    return value


def _sterilize_client_for_partner(full_name: str) -> str:
    """'Mario Rossi' → 'Mario R.' — hide client surname from partner-role user."""
    parts = full_name.strip().split()
    if not parts:
        return ""
    if len(parts) == 1:
        return parts[0]
    return f"{parts[0]} {parts[-1][0]}."


def _partner_to_dict(p: Any) -> dict[str, Any]:
    """Convert Partner dataclass or asyncpg Record to JSON-serialisable dict."""
    if dataclasses.is_dataclass(p) and not isinstance(p, type):
        return dataclasses.asdict(p)
    return dict(p)


# Fields that must NOT appear in list-endpoint responses.
# They contain banking PII / tax identifiers that are only needed in the
# detail endpoint, which enforces verify_partner_access_with_role.
_SENSITIVE_PARTNER_FIELDS: frozenset[str] = frozenset(
    {
        "npwp",
        "nik",
        "fiscal_address",
        "bank_name",
        "bank_account_holder",
        "bank_account_number",
        "ewallet_type",
        "ewallet_number",
        "iban",
        "payment_notes",
        "payment_currency",
    }
)


def _partner_to_list_dict(p: Any) -> dict[str, Any]:
    """Partner → dict for LIST endpoints. Strips banking/tax PII.

    Sensitive fields require going to the detail endpoint, which has
    explicit access control via verify_partner_access_with_role.
    """
    d = _partner_to_dict(p)
    for field in _SENSITIVE_PARTNER_FIELDS:
        d.pop(field, None)
    return d


# ── Partner CRUD ─────────────────────────────────────────────────────────────


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_partner(
    body: PartnerCreate,
    user: dict[str, Any] = Depends(get_current_user),
    pool: asyncpg.Pool = Depends(get_database_pool),
) -> Any:
    """Create a new partner. Team members auto-assign to themselves."""
    _require_team_or_admin(user)  # CATA-2: partner role cannot create partner records
    try:
        async with pool.acquire() as conn:
            svc = PartnersService(conn)
            data = body.model_dump(exclude_none=True)
            assigned_to = data.pop("assigned_to", None)
            # A non-admin staff member always owns the partner they create, whatever
            # their job title and whatever owner the request names; an admin may name
            # any owner or none.
            # CATA-5: user["user_id"] is already a string (team_members.id VARCHAR) — no UUID wrapping
            if not _is_admin_user(user):
                assigned_to = str(user["user_id"])
            elif assigned_to is not None:
                # CATA-5: assigned_to is already str (team_members.id VARCHAR); keep as-is
                assigned_to = str(assigned_to)  # harmless cast for defensive safety
            pid = await svc.create_partner(
                assigned_to=assigned_to,
                created_by=str(user["user_id"]),
                **data,
            )
            partner = await svc.repo.get_partner(pid)
            return _partner_to_dict(partner)
    except HTTPException:
        raise
    except Exception:
        logger.exception("create_partner failed")
        raise HTTPException(status_code=500, detail="internal error")


@router.get("")
async def list_partners(
    # CATA-5: assigned_to filter is a team_members.id string (not UUID)
    assigned_to: str | None = None,
    onboarding_status: str | None = None,
    orphaned: bool = False,
    search: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    user: dict[str, Any] = Depends(get_current_user),
    pool: asyncpg.Pool = Depends(get_database_pool),
) -> Any:
    """List partners. Team members see only their own.

    CATA-2: partner role blocked at router. Response strips sensitive
    fields (NPWP, NIK, bank/IBAN/e-wallet details) — use the detail
    endpoint for full data (which enforces verify_partner_access_with_role).

    CRIT-8: returns a paginated envelope {partners, total, page, page_size}
    instead of a raw list. v1 fetches all matching rows and slices in
    Python; v1.1 should push pagination to SQL for large datasets.
    """
    _require_team_or_admin(user)  # CATA-2: partner role cannot list all partners
    # The owner scope is decided once, here, by the administrator test: a non-admin staff
    # member lists only the partners assigned to them, whatever their job title and whatever
    # owner filter they name; an administrator keeps the filter they name, or none.
    # CATA-5: team_members.id is a string — no UUID wrapping
    scope_to = None if _is_admin_user(user) else str(user["user_id"])
    async with pool.acquire() as conn:
        svc = PartnersService(conn)
        all_partners = await svc.list_partners(
            scope_to=scope_to,
            assigned_to=assigned_to,
            onboarding_status=onboarding_status,
            orphaned=orphaned,
            search=search,
        )
        total = len(all_partners)
        offset = (page - 1) * page_size
        page_rows = all_partners[offset : offset + page_size]
        return {
            "partners": [_partner_to_list_dict(p) for p in page_rows],
            "total": total,
            "page": page,
            "page_size": page_size,
        }


@router.get("/me")
async def me(
    user: dict[str, Any] = Depends(get_current_user),
    pool: asyncpg.Pool = Depends(get_database_pool),
) -> Any:
    """Self-view for partner-role users. Returns their own partner record."""
    if user.get("role") != "partner":
        raise HTTPException(status_code=403, detail="partner role required")
    async with pool.acquire() as conn:
        # CATA-5: Query team_members.partner_id (not users — production has no users table).
        # team_members.id is VARCHAR string ID; user["user_id"] is already a string.
        row = await conn.fetchrow(
            "SELECT partner_id FROM team_members WHERE id::text = $1",
            str(user["user_id"]),
        )
        if not row or not row["partner_id"]:
            raise HTTPException(status_code=403, detail="no partner profile linked to this user")
        svc = PartnersService(conn)
        partner = await svc.repo.get_partner(row["partner_id"])
        if partner is None:
            raise HTTPException(status_code=404, detail="partner record not found")
        return _partner_to_dict(partner)


@router.get("/me/referrals")
async def me_referrals(
    user: dict[str, Any] = Depends(get_current_user),
    pool: asyncpg.Pool = Depends(get_database_pool),
) -> Any:
    """List referrals for the calling partner user. Client data is sterilized."""
    if user.get("role") != "partner":
        raise HTTPException(status_code=403, detail="partner role required")
    async with pool.acquire() as conn:
        # CATA-5: Query team_members.partner_id (not users — production has no users table).
        row = await conn.fetchrow(
            "SELECT partner_id FROM team_members WHERE id::text = $1",
            str(user["user_id"]),
        )
        if not row or not row["partner_id"]:
            raise HTTPException(status_code=403, detail="no partner profile linked to this user")
        partner_id = row["partner_id"]
        rows = await conn.fetch(
            """
            SELECT pr.id, pr.practice_id, pr.referred_at,
                   p.status AS process_status, pt.name AS service_type,
                   c.full_name AS client_name
            FROM partner_referrals pr
            LEFT JOIN practices p ON p.id = pr.practice_id
            LEFT JOIN practice_types pt ON pt.id = p.practice_type_id
            LEFT JOIN clients c ON c.id = p.client_id
            WHERE pr.partner_id = $1
            ORDER BY pr.referred_at DESC
            """,
            partner_id,
        )
    return [
        {
            "id": str(r["id"]),
            "practice_id": str(r["practice_id"]),
            # CRIT-6: UU PDP Art 16 data minimization — raw service_type (e.g.
            # "KITAS E33G") reveals visa category / residency plan about the
            # referred client. Partner has legitimate interest in conversion but
            # not in the specific class. Map to generic category.
            "service_type": _sterilize_service_type_for_partner(r["service_type"]),
            "process_status": r[
                "process_status"
            ],  # TODO(CRIT-6 v1.1): consider sterilizing this too
            "client_display": _sterilize_client_for_partner(r["client_name"] or ""),
            "referred_at": r["referred_at"].isoformat() if r["referred_at"] else None,
        }
        for r in rows
    ]


@router.get("/me/commissions")
async def me_commissions(
    user: dict[str, Any] = Depends(get_current_user),
    pool: asyncpg.Pool = Depends(get_database_pool),
) -> Any:
    """List commissions for the calling partner user."""
    if user.get("role") != "partner":
        raise HTTPException(status_code=403, detail="partner role required")
    async with pool.acquire() as conn:
        # CATA-5: Query team_members.partner_id (not users — production has no users table).
        row = await conn.fetchrow(
            "SELECT partner_id FROM team_members WHERE id::text = $1",
            str(user["user_id"]),
        )
        if not row or not row["partner_id"]:
            raise HTTPException(status_code=403, detail="no partner profile linked to this user")
        svc = PartnersService(conn)
        commissions = await svc.repo.list_commissions_for_partner(row["partner_id"])
        payloads = [_partner_safe_commission(c) for c in commissions]
        for payload in payloads:
            # asyncpg returns NUMERIC columns as Decimal. Without an explicit
            # response model FastAPI serializes those values as strings, which
            # violates the numeric Partner portal contract.
            for field in (
                "base_amount_idr",
                "gross_amount_idr",
                "withholding_amount_idr",
                "net_amount_idr",
            ):
                if payload.get(field) is not None:
                    payload[field] = int(payload[field])
        return payloads


_EXPORT_TZ = ZoneInfo("Asia/Makassar")  # WITA, as the other CRM business-date code


def _parse_export_bound(value: str, *, end_of_day: bool) -> datetime:
    """Parse a finance-export bound into an aware datetime.

    Naive datetimes and date-only values are read in WITA. The SQL upper bound is
    exclusive (`<`), so a date-only upper bound becomes the NEXT day's start and
    covers its whole day; a date-only lower bound is that day's start.
    """
    try:
        day = date.fromisoformat(value)
    except ValueError:
        parsed = datetime.fromisoformat(value)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=_EXPORT_TZ)
    if end_of_day:
        day += timedelta(days=1)
    return datetime.combine(day, time.min, tzinfo=_EXPORT_TZ)


@router.get("/finance/export")
async def finance_export(
    from_: str = Query(..., alias="from"),
    to: str = Query(...),
    user: dict[str, Any] = Depends(get_current_user),
    pool: asyncpg.Pool = Depends(get_database_pool),
) -> Response:
    """Finance CSV export. Admin + finance permission required."""
    _require_admin(user)
    _require_finance(user)
    # Parse into aware datetimes (asyncpg rejects str for timestamptz).
    # Bad input → 400 not 500; from later than to → 422.
    try:
        start = _parse_export_bound(from_, end_of_day=False)
        end = _parse_export_bound(to, end_of_day=True)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=f"invalid date format (expected ISO): {e}")
    if start > end:
        raise HTTPException(status_code=422, detail="'from' must not be later than 'to'")
    try:
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT pc.id, p.full_name, p.npwp, p.entity_type,
                       pc.entry_type, pc.gross_amount_idr, pc.withholding_category,
                       pc.withholding_amount_idr, pc.net_amount_idr, pc.status,
                       pc.paid_at, pc.paid_via, pc.payment_reference
                FROM partner_commissions pc
                JOIN partners p ON p.id = pc.partner_id
                WHERE pc.created_at >= $1::timestamptz
                  AND pc.created_at <  $2::timestamptz
                ORDER BY pc.created_at ASC
                """,
                start,
                end,
            )
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "commission_id",
                "partner",
                "npwp",
                "entity_type",
                "entry_type",
                "gross_idr",
                "withholding_category",
                "withholding_idr",
                "net_idr",
                "status",
                "paid_at",
                "paid_via",
                "payment_reference",
            ]
        )
        for r in rows:
            writer.writerow([_escape_csv_formula(r[k]) for k in r.keys()])
        return Response(
            content=buf.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="partners-{from_}-to-{to}.csv"'},
        )
    except HTTPException:
        raise
    except Exception:
        logger.exception("finance_export failed")
        raise HTTPException(status_code=500, detail="internal error")


@router.get("/{partner_id}")
async def get_partner(
    partner_id: UUID,
    user: dict[str, Any] = Depends(get_current_user),
    pool: asyncpg.Pool = Depends(get_database_pool),
) -> Any:
    """Get a partner by ID. Scoped by role."""
    async with pool.acquire() as conn:
        svc = PartnersService(conn)
        # CATA-5: actor_user is team_members.id string — no UUID wrapping
        partner = await verify_partner_access_with_role(
            svc,
            str(user["user_id"]),
            user.get("role"),
            partner_id,
        )
        return _partner_to_dict(partner)


@router.patch("/{partner_id}")
async def update_partner(
    partner_id: UUID,
    body: PartnerUpdate,
    user: dict[str, Any] = Depends(get_current_user),
    pool: asyncpg.Pool = Depends(get_database_pool),
) -> Any:
    """Update a partner. Team members can only update their own assigned partners."""
    try:
        async with pool.acquire() as conn:
            svc = PartnersService(conn)
            # A field that was not sent is left as it is; one sent as null is emptied.
            fields = body.model_dump(exclude_unset=True)
            # A request that changes only one of kind/value is bounded against the
            # stored other half, so the pair that lands is never out of range. A
            # request that sends both needs no lock: its UPDATE takes the row lock
            # and the pair it writes was validated by the model.
            half_commission = ("default_commission_type" in fields) != (
                "default_commission_value" in fields
            )
            if half_commission:
                # Access first: a caller who may not touch this partner gets
                # 403/404 before any 422.
                await verify_partner_access_with_role(
                    svc,
                    str(user["user_id"]),
                    user.get("role"),
                    partner_id,
                )
            # The change and its audit row are written together or not at all.
            async with conn.transaction():
                if half_commission:
                    # Read the stored pair under a row lock, in the transaction
                    # that writes, so a concurrent PATCH cannot change the other
                    # half between this check and the write.
                    stored = await svc.repo.get_commission_pair_for_update(partner_id)
                    if stored is not None:
                        problem = _commission_violation(
                            fields.get("default_commission_type", stored[0]),
                            fields.get("default_commission_value", stored[1]),
                        )
                        if problem:
                            raise HTTPException(status_code=422, detail=problem)
                # CATA-5: actor_user is team_members.id string — no UUID wrapping
                await svc.update_partner(
                    partner_id,
                    actor_user=str(user["user_id"]),
                    actor_role=user.get("role", "team"),
                    **fields,
                )
            partner = await svc.repo.get_partner(partner_id)
            return _partner_to_dict(partner)
    except HTTPException:
        raise
    except Exception:
        logger.exception("update_partner failed")
        raise HTTPException(status_code=500, detail="internal error")


@router.post("/{partner_id}/activate", status_code=status.HTTP_204_NO_CONTENT)
async def activate_partner(
    partner_id: UUID,
    user: dict[str, Any] = Depends(get_current_user),
    pool: asyncpg.Pool = Depends(get_database_pool),
) -> Response:
    """Activate a partner. Admin only.

    CRIT-2: welcome email is enqueued atomically inside the same transaction
    that activates the partner. The send happens via /outbox/flush or cron.

    Q31/be-crm-q14b: a partner that is not 'pending_approval' is refused with
    409 and no welcome is queued; the answer is decided from the rowcount of
    the guarded UPDATE inside this transaction, not from a separate read.
    """
    _require_admin(user)
    try:
        async with pool.acquire() as conn:
            svc = PartnersService(conn)
            async with conn.transaction():
                # CATA-5: actor_user is team_members.id string — no UUID wrapping
                changed = await svc.activate_partner(partner_id, actor_user=str(user["user_id"]))
                if not changed:
                    raise HTTPException(status_code=409, detail={"code": "partner_not_pending"})
                from backend.services.crm.partners.emails import enqueue_welcome

                await enqueue_welcome(conn, partner_id, actor_user=str(user["user_id"]))
            return Response(status_code=204)
    except HTTPException:
        raise
    except Exception:
        logger.exception("activate_partner failed")
        raise HTTPException(status_code=500, detail="internal error")


@router.post("/{partner_id}/reactivate", status_code=status.HTTP_204_NO_CONTENT)
async def reactivate_partner(
    partner_id: UUID,
    user: dict[str, Any] = Depends(get_current_user),
    pool: asyncpg.Pool = Depends(get_database_pool),
) -> Response:
    """Reactivate an inactive partner. Admin only (owner decision Q31, 2026-12-15).

    An inactive partner's commissions stay frozen (Q7) because the commission
    engine requires onboarding_status='active' to approve or pay. This route
    flips 'inactive' back to 'active' with one guarded UPDATE and one audit
    row. It does NOT approve or pay any commission by itself and does NOT
    queue a welcome email; it never touches partner_commissions,
    partner_email_outbox or welcome_email_sent_at. 409 partner_not_inactive
    when the partner is not inactive; 404 when absent.
    """
    _require_admin(user)
    try:
        async with pool.acquire() as conn:
            svc = PartnersService(conn)
            # The status flip and its audit row commit together or not at all.
            async with conn.transaction():
                # CATA-5: actor_user is team_members.id string — no UUID wrapping
                await svc.reactivate_partner(partner_id, actor_user=str(user["user_id"]))
            return Response(status_code=204)
    except HTTPException:
        raise
    except Exception:
        logger.exception("reactivate_partner failed")
        raise HTTPException(status_code=500, detail="internal error")


@router.post("/{partner_id}/deactivate", status_code=status.HTTP_204_NO_CONTENT)
async def deactivate_partner(
    partner_id: UUID,
    user: dict[str, Any] = Depends(get_current_user),
    pool: asyncpg.Pool = Depends(get_database_pool),
) -> Response:
    """Deactivate a partner. Admin only."""
    _require_admin(user)
    try:
        async with pool.acquire() as conn:
            svc = PartnersService(conn)
            # CATA-5: actor_user is team_members.id string — no UUID wrapping
            await svc.deactivate_partner(partner_id, actor_user=str(user["user_id"]))
            return Response(status_code=204)
    except HTTPException:
        raise
    except Exception:
        logger.exception("deactivate_partner failed")
        raise HTTPException(status_code=500, detail="internal error")


@router.post("/{partner_id}/reassign", status_code=status.HTTP_204_NO_CONTENT)
async def reassign_partner(
    partner_id: UUID,
    body: ReassignRequest,
    user: dict[str, Any] = Depends(get_current_user),
    pool: asyncpg.Pool = Depends(get_database_pool),
) -> Response:
    """Reassign a partner to a different team member. Admin only."""
    _require_admin(user)
    try:
        async with pool.acquire() as conn:
            svc = PartnersService(conn)
            # CATA-5: actor_user and new_user_id are team_members.id strings (VARCHAR)
            await svc.reassign_partner(
                partner_id,
                new_user_id=body.new_user_id,  # already str | None
                actor_user=str(user["user_id"]),
                reason=body.reason,
            )
            return Response(status_code=204)
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception:
        logger.exception("reassign_partner failed")
        raise HTTPException(status_code=500, detail="internal error")


@router.post("/bulk-reassign", status_code=status.HTTP_204_NO_CONTENT)
async def bulk_reassign(
    body: BulkReassignRequest,
    user: dict[str, Any] = Depends(get_current_user),
    pool: asyncpg.Pool = Depends(get_database_pool),
) -> Response:
    """Bulk-reassign multiple partners to a single user. Admin only."""
    _require_admin(user)
    try:
        async with pool.acquire() as conn:
            svc = PartnersService(conn)
            for pid in body.partner_ids:
                # CATA-5: actor_user and new_user_id are team_members.id strings (VARCHAR)
                await svc.reassign_partner(
                    pid,
                    new_user_id=body.new_user_id,  # already str
                    actor_user=str(user["user_id"]),
                    reason=body.reason,
                )
            return Response(status_code=204)
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception:
        logger.exception("bulk_reassign failed")
        raise HTTPException(status_code=500, detail="internal error")


# ── Referrals ────────────────────────────────────────────────────────────────


@router.get("/{partner_id}/referrals")
async def list_referrals(
    partner_id: UUID,
    user: dict[str, Any] = Depends(get_current_user),
    pool: asyncpg.Pool = Depends(get_database_pool),
) -> Any:
    """List referrals for a partner. Scoped by role."""
    async with pool.acquire() as conn:
        svc = PartnersService(conn)
        # CATA-5: actor_user is team_members.id string — no UUID wrapping
        await verify_partner_access_with_role(
            svc, str(user["user_id"]), user.get("role"), partner_id
        )
        refs = await svc.repo.list_referrals_for_partner(partner_id)
        if _is_partner_role(user):
            return [_partner_safe_referral(r) for r in refs]
        return [_row_dict(r) for r in refs]


@router.post("/{partner_id}/referrals", status_code=status.HTTP_201_CREATED)
async def create_referral(
    partner_id: UUID,
    body: ReferralCreate,
    user: dict[str, Any] = Depends(get_current_user),
    pool: asyncpg.Pool = Depends(get_database_pool),
) -> Any:
    """Record a referral for a partner. Team (owner) or admin.

    CATA-3: verify_partner_access_with_role allowed actor_role='partner'
    (if user.partner_id == partner_id). A partner could POST to their own
    /referrals with any practice_id and trigger commission accrual for
    practices they never referred. Fraud vector — blocked here.

    Access rules:
    - partner role: always blocked (403).
    - non-admin staff (any role title): must own this partner (assigned_to == user_id) AND the
      referenced practice must belong to a client assigned to the caller's e-mail
      (lower(btrim(client.assigned_to)) == caller e-mail). Practices with no client or an
      unassigned client are admin-only (Q12).
    - admin role: unrestricted.
    """
    _require_team_or_admin(user)  # CATA-3: partner role cannot self-assign to referrals
    try:
        async with pool.acquire() as conn:
            svc = PartnersService(conn)

            # Access check: team member must own this partner.
            partner = await svc.repo.get_partner(partner_id)
            if partner is None:
                raise HTTPException(status_code=404, detail="partner not found")
            # CATA-5: partner.assigned_to is a string (team_members.id VARCHAR)
            if not _is_admin_user(user) and partner.assigned_to != str(user["user_id"]):
                raise HTTPException(
                    status_code=403,
                    detail="team members may only create referrals for partners they own",
                )

            # Practice ownership check: non-admins need positive e-mail ownership (Q12).
            if not _is_admin_user(user):
                caller_email = (user.get("email") or "").strip().lower()
                practice_row = await conn.fetchrow(
                    "SELECT id, client_id FROM practices WHERE id = $1",
                    body.practice_id,
                )
                if practice_row is None:
                    raise HTTPException(status_code=404, detail="practice not found")
                if practice_row["client_id"] is None:
                    raise HTTPException(
                        status_code=403,
                        detail="practices of unassigned clients are admin-only",
                    )
                client_row = await conn.fetchrow(
                    "SELECT assigned_to FROM clients WHERE id = $1",
                    practice_row["client_id"],
                )
                assigned_to = (
                    str(client_row["assigned_to"]).strip().lower()
                    if client_row is not None and client_row["assigned_to"] is not None
                    else ""
                )
                if not assigned_to:
                    raise HTTPException(
                        status_code=403,
                        detail="practices of unassigned clients are admin-only",
                    )
                if not caller_email or assigned_to != caller_email:
                    raise HTTPException(
                        status_code=403,
                        detail="team members may only attach referrals to practices they own",
                    )

            # CATA-5: referred_by_user_id is team_members.id string — no UUID wrapping
            rid = await svc.repo.insert_referral(
                partner_id=partner_id,
                practice_id=body.practice_id,
                referred_by_user_id=str(user["user_id"]),
                notes=body.notes,
            )
            return {
                "id": str(rid),
                "partner_id": str(partner_id),
                "practice_id": str(body.practice_id),
            }
    except HTTPException:
        raise
    except asyncpg.UniqueViolationError:
        raise HTTPException(status_code=409, detail="practice already has a referral")
    except Exception as e:
        if "unique" in str(e).lower():
            raise HTTPException(status_code=409, detail="practice already has a referral")
        logger.exception("create_referral failed")
        raise HTTPException(status_code=500, detail="internal error")


@router.patch("/referrals/{referral_id}", status_code=status.HTTP_204_NO_CONTENT)
async def swap_referral(
    referral_id: UUID,
    body: ReferralSwap,
    user: dict[str, Any] = Depends(get_current_user),
    pool: asyncpg.Pool = Depends(get_database_pool),
) -> Response:
    """Swap a referral to a different partner. Admin only."""
    _require_admin(user)
    try:
        async with pool.acquire() as conn:
            svc = PartnersService(conn)
            await svc.repo.update_referral_partner(referral_id, body.new_partner_id)
            return Response(status_code=204)
    except HTTPException:
        raise
    except Exception:
        logger.exception("swap_referral failed")
        raise HTTPException(status_code=500, detail="internal error")


@router.delete("/referrals/{referral_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_referral(
    referral_id: UUID,
    user: dict[str, Any] = Depends(get_current_user),
    pool: asyncpg.Pool = Depends(get_database_pool),
) -> Response:
    """Delete a referral. Admin only. Blocked if commissions exist."""
    _require_admin(user)
    try:
        async with pool.acquire() as conn:
            svc = PartnersService(conn)
            await svc.repo.delete_referral(referral_id)
            return Response(status_code=204)
    except HTTPException:
        raise
    except RuntimeError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except Exception:
        logger.exception("delete_referral failed")
        raise HTTPException(status_code=500, detail="internal error")


# ── Commissions ───────────────────────────────────────────────────────────────


@router.get("/{partner_id}/commissions")
async def list_commissions(
    partner_id: UUID,
    user: dict[str, Any] = Depends(get_current_user),
    pool: asyncpg.Pool = Depends(get_database_pool),
) -> Any:
    """List commissions for a partner. Scoped by role."""
    async with pool.acquire() as conn:
        svc = PartnersService(conn)
        # CATA-5: actor_user is team_members.id string — no UUID wrapping
        await verify_partner_access_with_role(
            svc, str(user["user_id"]), user.get("role"), partner_id
        )
        commissions = await svc.repo.list_commissions_for_partner(partner_id)
        if _is_partner_role(user):
            return [_partner_safe_commission(c) for c in commissions]
        return [_row_dict(c) for c in commissions]


@router.get("/{partner_id}/audit-log")
async def list_partner_audit_log(
    partner_id: UUID,
    user: dict[str, Any] = Depends(get_current_user),
    pool: asyncpg.Pool = Depends(get_database_pool),
) -> Any:
    """List the audit log for a partner. Admin or team-owner only."""
    _require_team_or_admin(user)  # internal view: partner role never reads it
    try:
        async with pool.acquire() as conn:
            svc = PartnersService(conn)
            # CATA-5: actor_user is team_members.id string — no UUID wrapping
            await verify_partner_access_with_role(
                svc, str(user["user_id"]), user.get("role"), partner_id
            )
            entries = await svc.list_audit(partner_id)
            return [_partner_to_dict(e) for e in entries]
    except HTTPException:
        raise
    except Exception:
        logger.exception("list_partner_audit_log failed")
        raise HTTPException(status_code=500, detail="internal error")


@router.post("/commissions/{commission_id}/approve", status_code=status.HTTP_204_NO_CONTENT)
async def approve_commission(
    commission_id: UUID,
    user: dict[str, Any] = Depends(get_current_user),
    pool: asyncpg.Pool = Depends(get_database_pool),
) -> Response:
    """Approve a commission. Admin + finance permission."""
    _require_admin(user)
    _require_finance(user)
    try:
        async with pool.acquire() as conn:
            engine = CommissionEngine(conn)
            # CATA-5: actor is team_members.id string — no UUID wrapping
            await engine.approve(commission_id, actor=str(user["user_id"]))
            return Response(status_code=204)
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception:
        logger.exception("approve_commission failed")
        raise HTTPException(status_code=500, detail="internal error")


@router.post("/commissions/{commission_id}/mark-paid", status_code=status.HTTP_204_NO_CONTENT)
async def mark_paid_commission(
    commission_id: UUID,
    body: CommissionMarkPaidRequest,
    user: dict[str, Any] = Depends(get_current_user),
    pool: asyncpg.Pool = Depends(get_database_pool),
) -> Response:
    """Mark a commission as paid. Admin + finance permission.

    CRIT-2: commission-earned email is enqueued atomically inside the same
    transaction that flips status to 'paid'. The send happens via /outbox/flush
    or cron — eliminating the window where a Brevo failure could leave the
    commission stuck in 'paid' with the email permanently lost (FSM blocks
    paid->paid retry).
    """
    _require_admin(user)
    _require_finance(user)
    try:
        async with pool.acquire() as conn:
            engine = CommissionEngine(conn)
            async with conn.transaction():
                # CATA-5: actor/actor_user is team_members.id string — no UUID wrapping
                await engine.mark_paid(
                    commission_id,
                    actor=str(user["user_id"]),
                    paid_via=body.paid_via,
                    payment_reference=body.payment_reference,
                    payment_proof_url=body.payment_proof_url,
                    receipt_type=body.receipt_type,
                    receipt_file_url=body.receipt_file_url,
                )
                from backend.services.crm.partners.emails import enqueue_commission_earned

                await enqueue_commission_earned(
                    conn, commission_id, actor_user=str(user["user_id"])
                )
            return Response(status_code=204)
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception:
        logger.exception("mark_paid_commission failed")
        raise HTTPException(status_code=500, detail="internal error")


@router.post("/outbox/flush")
async def flush_email_outbox(
    limit: int = 50,
    user: dict[str, Any] = Depends(get_current_user),
    pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict:
    """Synchronously send pending outbox emails. Admin + finance only.

    v1: synchronous — suitable for manual retries and cron.
    v2 will replace with an async worker process.

    Returns: {'sent': N, 'retried': N, 'dlq': N}
    """
    _require_admin(user)
    _require_finance(user)
    try:
        async with pool.acquire() as conn:
            from backend.services.crm.partners.emails import (
                MailNotConfiguredError,
                flush_outbox,
            )

            try:
                return await flush_outbox(conn, limit=limit)
            except MailNotConfiguredError:
                logger.error("flush_email_outbox: mail endpoint is not configured")
                raise HTTPException(status_code=503, detail="mail sending is not configured")
    except HTTPException:
        raise
    except Exception:
        logger.exception("flush_email_outbox failed")
        raise HTTPException(status_code=500, detail="internal error")


@router.post("/outbox/{outbox_id}/requeue")
async def requeue_email_outbox(
    outbox_id: UUID,
    user: dict[str, Any] = Depends(get_current_user),
    pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict:
    """Put one dead-lettered (failed_dlq) outbox row back in the queue. Admin + finance only.

    Returns {'requeued': True}; 404 when no such failed_dlq row exists.
    """
    _require_admin(user)
    _require_finance(user)
    try:
        async with pool.acquire() as conn:
            if not await PartnersRepository(conn).requeue_failed_outbox(outbox_id):
                raise HTTPException(status_code=404, detail="no dead-lettered outbox row")
        logger.info("requeue_email_outbox: requeued outbox %s", outbox_id)
        return {"requeued": True}
    except HTTPException:
        raise
    except Exception:
        logger.exception("requeue_email_outbox failed")
        raise HTTPException(status_code=500, detail="internal error")


@router.post("/commissions/{commission_id}/clawback", status_code=status.HTTP_201_CREATED)
async def clawback_commission(
    commission_id: UUID,
    body: ClawbackRequest,
    user: dict[str, Any] = Depends(get_current_user),
    pool: asyncpg.Pool = Depends(get_database_pool),
) -> Any:
    """Initiate a clawback on a commission. Admin + finance permission. Returns new commission id."""
    _require_admin(user)
    _require_finance(user)
    try:
        async with pool.acquire() as conn:
            engine = CommissionEngine(conn)
            # CATA-5: actor is team_members.id string — no UUID wrapping
            cid = await engine.clawback(
                commission_id,
                actor=str(user["user_id"]),
                reason=body.reason,
                amount_idr=body.amount_idr,
            )
            return {"id": str(cid)}
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception:
        logger.exception("clawback_commission failed")
        raise HTTPException(status_code=500, detail="internal error")


@router.post("/commissions/{commission_id}/waive", status_code=status.HTTP_204_NO_CONTENT)
async def waive_commission(
    commission_id: UUID,
    body: WaiveRequest,
    user: dict[str, Any] = Depends(get_current_user),
    pool: asyncpg.Pool = Depends(get_database_pool),
) -> Response:
    """Waive a clawback on a commission. Admin + finance permission."""
    _require_admin(user)
    _require_finance(user)
    try:
        async with pool.acquire() as conn:
            engine = CommissionEngine(conn)
            # CATA-5: actor is team_members.id string — no UUID wrapping
            await engine.waive_clawback(
                commission_id,
                actor=str(user["user_id"]),
                reason=body.reason,
            )
            return Response(status_code=204)
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception:
        logger.exception("waive_commission failed")
        raise HTTPException(status_code=500, detail="internal error")
