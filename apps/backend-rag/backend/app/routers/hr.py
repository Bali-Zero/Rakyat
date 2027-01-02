"""
HR/Payroll Router — API endpoints for employees, bonuses, payroll, leave.

RBAC:
- HR Admin (Zero, Asya): full access to all endpoints
- Team members: read-only access to own data + leave requests
"""

from __future__ import annotations

import logging
import re
from datetime import date
from typing import Any
from uuid import UUID

import asyncpg
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Path, Query, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, model_validator

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.deps.owner import OWNER_EMAILS
from backend.app.services.hr import impact
from backend.app.services.hr.delivery_bonus import (
    delivery_desk,
    payroll_member,
    resolve_delivery_bonus,
)
from backend.app.services.hr.hr_card_models import StaffCard, member_card
from backend.app.services.hr.hr_december_tax import PayslipNotEditableError
from backend.app.services.hr.hr_documents import (
    ALL_SLOTS,
    HRDocCode,
    HRDocError,
    get_hr_drive_service,
    read_own_document,
)
from backend.app.services.hr.hr_folder import HrFolder, list_own_folder, read_own_folder_item
from backend.app.services.hr.hr_leave_notifier import (
    notify_leave_request_pending,
    notify_leave_request_reviewed,
)
from backend.app.services.hr.hr_leave_routing import reports_of, resolve_approver
from backend.app.services.hr.hr_overview_compose import (
    OverviewReadError,
    compose_member_overview,
)
from backend.app.services.hr.hr_overview_models import MyHrOverview
from backend.app.services.hr.hr_service import (
    BonusClientRequestReuseError,
    BonusPeriodLockedError,
    BonusRunRefusedError,
    HRCardError,
    HRService,
    OffPayrollError,
    PayrollBonusesChangedError,
    PayrollRosterChangedError,
    business_today,
    list_bonus_runs,
)
from backend.app.services.hr.proof_reminders import proof_reminder_alert
from backend.app.utils.crm_utils import is_crm_admin
from backend.app.utils.hr_utils import (
    can_run_payroll,
    can_view_member_desk,
    can_write_hr_card,
    hr_people_scope,
    is_hr_admin,
)
from backend.core.cache import invalidate_cache

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/hr", tags=["hr-payroll"])


# ─── Pydantic Models ────────────────────────────────────────────────────


class EmployeeCreate(BaseModel):
    team_member_id: str
    hire_date: date
    base_salary_idr: int = Field(ge=0)
    bank_name: str | None = None
    bank_account: str | None = None
    bank_account_holder: str | None = None
    npwp: str | None = None
    ptkp_status: str = "TK/0"
    bpjs_kesehatan_number: str | None = None
    bpjs_ketenagakerjaan_number: str | None = None
    notes: str | None = None


class BonusRateCreate(BaseModel):
    practice_type_code: str
    amount_idr: int = Field(ge=0)
    effective_from: date | None = None
    effective_to: date | None = None
    is_active: bool = True
    notes: str | None = None


class ManualBonusCreate(BaseModel):
    """A bonus an HR admin enters by hand (no practice behind it)."""

    employee_id: int
    amount_idr: int = Field(gt=0, le=100_000_000)
    reason: str = Field(min_length=3, max_length=300)
    practice_type_code: str | None = Field(default=None, max_length=50)
    awarded_on: date | None = None
    # Idempotency key of one submit attempt (migration 480): a retry of the same
    # payload reuses it and cannot duplicate the bonus. Old clients omit it.
    client_request_id: UUID | None = None

    @model_validator(mode="after")
    def reason_has_text(self) -> ManualBonusCreate:
        if len(self.reason.strip()) < 3:
            msg = "reason must have at least 3 characters"
            raise ValueError(msg)
        return self


class BonusRejectRequest(BaseModel):
    note: str | None = Field(default=None, max_length=300)


class LeaveRequestCreate(BaseModel):
    leave_type_id: int
    start_date: date
    end_date: date
    total_days: int = Field(gt=0)
    reason: str | None = None

    @model_validator(mode="after")
    def validate_date_range(self) -> LeaveRequestCreate:
        if self.start_date > self.end_date:
            msg = "start_date must be on or before end_date"
            raise ValueError(msg)
        calendar_days = (self.end_date - self.start_date).days + 1
        if self.total_days > calendar_days:
            msg = "total_days cannot exceed the calendar days from start_date to end_date"
            raise ValueError(msg)
        return self


class LeaveReviewRequest(BaseModel):
    reason: str | None = None


class PayrollCalculateRequest(BaseModel):
    month: int = Field(ge=1, le=12)
    year: int = Field(ge=2000, le=2100)


# ─── Helpers ─────────────────────────────────────────────────────────────


def _get_hr_service(db_pool: asyncpg.Pool) -> HRService:
    return HRService(db_pool)


def _require_hr_admin(user: dict[str, Any]) -> None:
    if not is_hr_admin(user):
        raise HTTPException(status_code=403, detail="HR admin access required")


async def _require_can_review_leave(
    service: HRService,
    user: dict[str, Any],
    request_id: int,
) -> dict[str, Any]:
    """Return the leave request row if the user may approve/reject it.

    Policy:
    - HR admins (Zero, Asya, Ruslana, the owner alias) can review anyone
      EXCEPT their own requests (self-approval is forbidden).
    - Delegated supervisors (resolved via hr_leave_routing.resolve_approver)
      can review their direct reports only.
    - Raises HTTPException 404 if the request does not exist.
    - Raises HTTPException 403 if the user lacks permission.
    """
    req = await service.get_leave_request(request_id)
    if not req:
        raise HTTPException(status_code=404, detail="Leave request not found")

    user_email = (user.get("email") or "").lower().strip()
    requester_email = (req.get("requester_email") or "").lower().strip()

    # Self-approval is forbidden even for HR admins.
    if user_email and user_email == requester_email:
        raise HTTPException(
            status_code=403,
            detail="You cannot approve or reject your own leave request",
        )

    if is_hr_admin(user):
        return req

    if resolve_approver(requester_email) == user_email:
        return req

    raise HTTPException(
        status_code=403,
        detail="You are not authorized to review this leave request",
    )


def _get_user_id(current_user: dict[str, Any]) -> str:
    """Extract and validate user ID from auth context. Raises 400 if missing.

    Reads `user_id` (the key populated by get_current_user) with `id` as a
    backward-compatible fallback.
    """
    user_id = current_user.get("user_id") or current_user.get("id")
    if not user_id:
        raise HTTPException(status_code=400, detail="User ID missing from auth token")
    return user_id


async def _get_my_employee_id(
    service: HRService,
    user: dict[str, Any],
) -> int:
    """Get the employee_id for the current user, or raise 404."""
    emp = await service.get_employee_by_email(user["email"])
    if not emp:
        raise HTTPException(status_code=404, detail="No HR employee record found for your account")
    return emp["id"]


# ─── CAPABILITIES ───────────────────────────────────────────────────────


@router.get("/me/capabilities")
async def get_my_capabilities(
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """What the caller may see in the HR & accounting space.

    The single answer the frontend reads instead of mirroring the allowlists or
    probing admin routes: the same predicates that guard the routes produce it.
    """
    service = _get_hr_service(db_pool)
    employee = await service.get_employee_by_email(current_user["email"])
    scope = hr_people_scope(current_user)
    is_owner = current_user["email"].lower().strip() in OWNER_EMAILS
    return {
        "hr_admin": is_hr_admin(current_user),
        "accounting_admin": is_crm_admin(current_user),
        "has_employee_record": employee is not None and not is_owner,
        "people_scope": (None if scope is None else "all" if scope == "all" else "scoped"),
        "hr_edit": is_hr_admin(current_user),
        "hr_card_write": can_write_hr_card(current_user),
        "hr_payroll_write": can_run_payroll(current_user),
        "member_desk_view": can_view_member_desk(current_user),
        **({"impact_view": True} if await impact.viewer(current_user, db_pool) else {}),
    }


# ─── STAFF CARD (own card only; contract: services/hr/STAFF_CARD.md) ───


@router.get("/me/card", response_model=StaffCard)
async def get_my_card(
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> StaffCard:
    """The caller's own HR card, without the HR free-text notes.

    No parameter at all: the row is chosen by the signed token's team_members id, never by
    anything the caller sends and never by an email lookup. The session comes from signed
    claims and is not re-read from the database, so the SQL itself enforces the primary
    key, the STORED role (not the claim) and `active` (STAFF_CARD.md C1).
    """
    if (current_user.get("role") or "") == "client":
        raise HTTPException(status_code=403, detail="Staff access required")
    member_id = _get_user_id(current_user)
    try:
        card = await _get_hr_service(db_pool).get_card_for_member(member_id)
    except HRCardError:  # a code, never a driver message
        raise HTTPException(status_code=500, detail="Card operation failed") from None
    if not card:
        raise HTTPException(status_code=404, detail="No HR employee record found for your account")
    own = member_card(card)
    if not own.on_payroll:  # no personal payroll for an off-payroll member
        own = own.model_copy(update={"base_salary_idr": None})
    return own


# ─── OWN DOCUMENT FILE (STAFF_CARD.md C14) ───

_OWN_DOC_ERRORS: dict[HRDocCode, tuple[int, dict[str, str]]] = {
    HRDocCode.NOT_ON_FILE: (404, {"code": "not_on_file", "message": "This paper is not on file"}),
    HRDocCode.NOT_VIEWABLE: (
        415,
        {"code": "not_viewable", "message": "This paper cannot be opened here, ask HR"},
    ),
    HRDocCode.TOO_LARGE: (
        413,
        {"code": "too_large", "message": "This paper is too large to open here, ask HR"},
    ),
    HRDocCode.DRIVE_UNAVAILABLE: (
        502,
        {"code": "drive_unavailable", "message": "Document storage is unavailable, try again"},
    ),
    HRDocCode.NO_FOLDER: (  # C15 listing only
        404,
        {"code": "no_folder", "message": "No HR folder is on file for you yet"},
    ),
}


def _own_doc_error(code: HRDocCode) -> JSONResponse:
    status, detail = _OWN_DOC_ERRORS.get(code, (500, {"code": "failed", "message": "Failed"}))
    return JSONResponse(status_code=status, content={"detail": detail})


@router.get("/me/documents/{slot}/file", response_class=Response)
async def get_my_document_file(
    slot: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> Response:
    """The bytes of one of the caller's OWN HR papers (C14), so staff open it inside kita.

    No identity parameter: the member is the token's id, the row is C1's (PK, stored role,
    active), and the file is the slot's VERIFIED id from the card projection (C13). Drive must
    then confirm the door's appProperties for this member and slot, a PDF/JPEG/PNG type and the
    size cap (`read_own_document`). An unknown slot, a client or a missing record never reaches
    Drive. The answer names the slot, never the person.
    """
    if (current_user.get("role") or "") == "client":
        raise HTTPException(status_code=403, detail="Staff access required")
    if slot not in ALL_SLOTS:
        return JSONResponse(
            status_code=422,
            content={
                "detail": [
                    {"field": "slot", "code": "unknown_slot", "message": "Unknown document slot"}
                ]
            },
        )
    member_id = _get_user_id(current_user)
    try:
        card = await _get_hr_service(db_pool).get_card_for_member(member_id)
    except HRCardError:
        raise HTTPException(status_code=500, detail="Card operation failed") from None
    if not card:
        raise HTTPException(status_code=404, detail="No HR employee record found for your account")
    file_id = getattr(member_card(card).documents, slot).file_id
    if not file_id:
        return _own_doc_error(HRDocCode.NOT_ON_FILE)
    try:
        drive = await get_hr_drive_service()
    except Exception as exc:
        logger.error("hr own document drive client failed (%s)", type(exc).__name__)
        return _own_doc_error(HRDocCode.DRIVE_UNAVAILABLE)
    try:
        data, mime, ext = await read_own_document(
            drive, member_id=member_id, slot=slot, file_id=file_id
        )
    except HRDocError as exc:
        return _own_doc_error(exc.code)
    return Response(
        content=data,
        media_type=mime,
        headers={
            "Content-Disposition": f'inline; filename="{slot}.{ext}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


# ─── OWN HR FOLDER (STAFF_CARD.md C15) ───

_ITEM_ID = re.compile(r"[A-Za-z0-9_-]{10,200}")


async def _own_folder_drive(current_user: dict[str, Any], db_pool: asyncpg.Pool) -> tuple[str, Any]:
    """(member id, Drive client) for the C15 routes after their own parameter checks: C1's card
    row must exist (404 / 500 as C14), then the delegated client is built (502 when it fails)."""
    member_id = _get_user_id(current_user)
    try:
        card = await _get_hr_service(db_pool).get_card_for_member(member_id)
    except HRCardError:
        raise HTTPException(status_code=500, detail="Card operation failed") from None
    if not card:
        raise HTTPException(status_code=404, detail="No HR employee record found for your account")
    try:
        return member_id, await get_hr_drive_service()
    except Exception as exc:
        logger.error("hr own folder drive client failed (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=502, detail=_OWN_DOC_ERRORS[HRDocCode.DRIVE_UNAVAILABLE][1]
        ) from None


@router.get("/me/folder", response_model=HrFolder)
async def get_my_folder(
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> HrFolder | JSONResponse:
    """The caller's whole HR person folder (01-04) as a listing (C15), names and kinds only.

    No identity parameter: the member is the token's id. Only a direct PDF/JPEG/PNG file carries
    an id (to open through the file route); shortcuts, sheets and the rest are list-only."""
    if (current_user.get("role") or "") == "client":
        raise HTTPException(status_code=403, detail="Staff access required")
    member_id, drive = await _own_folder_drive(current_user, db_pool)
    try:
        sections = await list_own_folder(drive, member_id)
    except HRDocError as exc:
        return _own_doc_error(exc.code)
    return HrFolder(team_member_id=str(member_id), sections=sections)


@router.get("/me/folder/{item_id}/file", response_class=Response)
async def get_my_folder_file(
    item_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> Response:
    """The bytes of ONE direct PDF/JPEG/PNG file of the caller's own HR folder (C15). The item
    must be live and sit directly in one of the caller's four subfolders, re-derived per request."""
    if (current_user.get("role") or "") == "client":
        raise HTTPException(status_code=403, detail="Staff access required")
    if not _ITEM_ID.fullmatch(item_id):
        return JSONResponse(
            status_code=422,
            content={
                "detail": [
                    {"field": "item_id", "code": "bad_item_id", "message": "Invalid item id"}
                ]
            },
        )
    member_id, drive = await _own_folder_drive(current_user, db_pool)
    try:
        data, mime, ext = await read_own_folder_item(drive, member_id, item_id)
    except HRDocError as exc:
        return _own_doc_error(exc.code)
    return Response(
        content=data,
        media_type=mime,
        headers={
            "Content-Disposition": f'inline; filename="document.{ext}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/me/overview", response_model=MyHrOverview)
async def get_my_overview(
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> MyHrOverview:
    """The caller's own HR picture in one read: card, payslips, bonuses, leave, attendance.

    Same identity rule as `/me/card`: no parameter at all, the member is the signed token's
    team_members id and nothing the caller sends. `team_member_id` in the answer is that id,
    so the page can check the owner against the bearer it sent.
    """
    if (current_user.get("role") or "") == "client":
        raise HTTPException(status_code=403, detail="Staff access required")
    member_id = _get_user_id(current_user)
    service = _get_hr_service(db_pool)
    try:
        overview = await compose_member_overview(service, str(member_id), self_view=True)
    except HRCardError:  # a code, never a driver message
        raise HTTPException(status_code=500, detail="Card operation failed") from None
    except OverviewReadError:  # the class was logged where it happened
        raise HTTPException(status_code=500, detail="Overview read failed") from None
    if overview is None:
        raise HTTPException(status_code=404, detail="No HR employee record found for your account")
    return overview


# ─── EMPLOYEES (admin only) ─────────────────────────────────────────────


@router.get("/employees")
async def list_employees(
    include_inactive: bool = Query(False),
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """List HR employees (active only unless include_inactive is set)."""
    _require_hr_admin(current_user)
    service = _get_hr_service(db_pool)
    employees = await service.list_employees(include_inactive=include_inactive)
    return {"employees": employees, "count": len(employees)}


@router.get("/employees/{employee_id}")
async def get_employee(
    employee_id: int,
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """Get employee detail."""
    service = _get_hr_service(db_pool)

    # Team member can view own, admin can view all
    if not is_hr_admin(current_user):
        my_id = await _get_my_employee_id(service, current_user)
        if my_id != employee_id:
            raise HTTPException(status_code=403, detail="Access denied")

    emp = await service.get_employee(employee_id)
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")
    if not is_hr_admin(current_user):
        emp = {k: v for k, v in emp.items() if k != "notes"}  # HR free text is admin-only
        if not await service.is_on_payroll(employee_id):  # no personal payroll figures
            emp["base_salary_idr"] = None
    return emp


@router.post("/employees")
async def upsert_employee(
    data: EmployeeCreate,
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """Create or update an HR employee record (bank and tax columns included).

    Same rule as the card edit (STAFF_CARD.md C11): only the HR writers (owner and accountant) write. The HR extra
    admin keeps the reads and the bonus powers, not this door.
    """
    if not can_write_hr_card(current_user):
        raise HTTPException(status_code=403, detail="Card write access required")
    service = _get_hr_service(db_pool)
    result = await service.upsert_employee(data.model_dump())
    await invalidate_cache("zantara:hr_employees:*")
    return {"success": True, "employee": result}


# ─── BONUS RATES (admin only) ───────────────────────────────────────────


@router.get("/bonus-rates")
async def list_bonus_rates(
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """List all bonus rates."""
    _require_hr_admin(current_user)
    service = _get_hr_service(db_pool)
    rates = await service.list_bonus_rates()
    return {"rates": rates, "count": len(rates)}


@router.get("/bonus-practice-types")
async def list_bonus_practice_types(
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """Active practice types (tax included) for the rate and manual-bonus dropdowns."""
    _require_hr_admin(current_user)
    service = _get_hr_service(db_pool)
    types = await service.list_bonus_practice_types()
    return {"practice_types": types, "count": len(types)}


@router.post("/bonus-rates")
async def upsert_bonus_rate(
    data: BonusRateCreate,
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """Create or update a bonus rate."""
    _require_hr_admin(current_user)
    service = _get_hr_service(db_pool)
    payload = data.model_dump()
    # A rate always starts somewhere: the form sends null, the column is NOT NULL.
    payload["effective_from"] = data.effective_from or business_today()
    result = await service.upsert_bonus_rate(payload)
    await invalidate_cache("zantara:hr_bonuses:*")
    return {"success": True, "rate": result}


class DeliveryGoal(BaseModel):
    target: int = Field(ge=1, le=200)


class DeliveryRateResolution(BaseModel):
    employee_id: int | None = Field(default=None, gt=0)
    amount_idr: int = Field(ge=0, le=100_000_000)
    use_current_period: bool = False


@router.get("/me/delivery-desk")
async def my_delivery_desk(
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict:
    async with db_pool.acquire() as conn:
        async with conn.transaction(isolation="repeatable_read", readonly=True):
            return await delivery_desk(conn, _get_user_id(current_user))


@router.get("/me/proof-reminder")
async def my_proof_reminder(
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict:
    async with db_pool.acquire() as conn:
        async with conn.transaction(isolation="repeatable_read", readonly=True):
            emp = await payroll_member(conn, _get_user_id(current_user))
            if not emp:
                return {"bonus_month": None, "proofs_until": None, "practices": []}
            return await proof_reminder_alert(conn, emp["id"])


@router.put("/me/delivery-goal")
async def save_delivery_goal(
    data: DeliveryGoal,
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict:
    member = _get_user_id(current_user)
    async with db_pool.acquire() as conn:
        async with conn.transaction():
            emp = await payroll_member(conn, member)
            if not emp:
                raise HTTPException(403, "An eligible staff account is required")
            await conn.execute(
                """INSERT INTO hr_delivery_goals(employee_id,month,target) VALUES ($1,$2,$3)
                   ON CONFLICT (employee_id,month) DO UPDATE SET target=EXCLUDED.target""",
                emp["id"],
                business_today().replace(day=1),
                data.target,
            )
            return await delivery_desk(conn, member)


@router.get("/delivery-bonus-reviews")
async def delivery_bonus_reviews(
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict:
    _require_hr_admin(current_user)
    async with db_pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT e.practice_id, COALESCE(pt.name,e.service_code) AS service, e.earned_at,
                      e.event_kind, e.employee_id, tm.full_name AS employee_name, e.amount_idr,
                      hr_bonus_month_closed(date_trunc('month', e.awarded_at AT TIME ZONE 'Asia/Makassar')::date) AS month_closed
               FROM hr_delivery_bonus_events e LEFT JOIN hr_employees emp ON emp.id=e.employee_id
               LEFT JOIN team_members tm ON tm.id=COALESCE(emp.team_member_id, e.original_team_member_id)
               LEFT JOIN practice_types pt ON pt.code=e.service_code
               WHERE e.ledger_id IS NULL AND NOT e.payroll_ineligible AND NOT e.forfeited
                 AND e.amount_idr IS DISTINCT FROM 0
               ORDER BY e.earned_at, e.practice_id LIMIT 100"""
        )
    return {"viewer_team_member_id": _get_user_id(current_user), "items": [dict(r) for r in rows]}


@router.post("/delivery-bonus-reviews/{practice_id}")
async def resolve_delivery_rate(
    practice_id: int,
    data: DeliveryRateResolution,
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict:
    _require_hr_admin(current_user)
    try:
        async with db_pool.acquire() as conn:
            async with conn.transaction():
                result = await resolve_delivery_bonus(
                    conn,
                    practice_id,
                    data.amount_idr,
                    _get_user_id(current_user),
                    data.use_current_period,
                    employee_id=data.employee_id,
                )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except (BonusPeriodLockedError, ValueError) as exc:
        raise HTTPException(409, str(exc)) from exc
    await invalidate_cache("zantara:hr_bonuses:*")
    return {"bonus": result}


# ─── BONUSES ─────────────────────────────────────────────────────────────


@router.get("/bonuses")
async def list_bonuses(
    employee_id: int | None = Query(None),
    status: str | None = Query(None),
    month: int | None = Query(None, ge=1, le=12),
    year: int | None = Query(None, ge=2000),
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """List bonuses. Team members see only their own."""
    service = _get_hr_service(db_pool)

    if not is_hr_admin(current_user):
        my_id = await _get_my_employee_id(service, current_user)
        employee_id = my_id  # Force filter to own bonuses
        if not await service.is_on_payroll(my_id):  # no personal payroll for an off-payroll member
            return {"bonuses": [], "count": 0}

    bonuses = await service.list_bonuses(employee_id, status, month, year)
    if not is_hr_admin(current_user):
        # Who entered a manual bonus is an admin-side fact.
        bonuses = [{k: v for k, v in b.items() if k != "created_by"} for b in bonuses]
    return {"bonuses": bonuses, "count": len(bonuses)}


@router.post("/bonuses")
async def create_manual_bonus(
    data: ManualBonusCreate,
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """Add a bonus by hand for any active employee (admin only). Starts pending."""
    _require_hr_admin(current_user)
    service = _get_hr_service(db_pool)
    try:
        bonus = await service.create_manual_bonus(
            employee_id=data.employee_id,
            amount_idr=data.amount_idr,
            reason=data.reason,
            practice_type_code=data.practice_type_code,
            awarded_on=data.awarded_on or business_today(),
            created_by=(current_user.get("email") or "").lower(),
            client_request_id=data.client_request_id,
        )
    except BonusClientRequestReuseError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except BonusPeriodLockedError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except OffPayrollError:
        # A response, not an HTTPException: the app's handler would drop the `code` key.
        return JSONResponse(
            status_code=409,
            content={"detail": "This person is not on payroll", "code": "off_payroll"},
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if bonus is None:
        raise HTTPException(status_code=404, detail="Employee not found")
    await invalidate_cache("zantara:hr_bonuses:*")
    return {"success": True, "bonus": bonus}


@router.get("/bonuses/historical")
async def list_bonus_historical(
    year: int | None = Query(None, ge=2000),
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """Pre-system bonus recaps imported from PDF (admin only).

    A SEPARATE source from the bonus ledger, kept for reconciliation: the two
    overlap on some months with different totals. Consumers show them side by
    side and never add them together.
    """
    _require_hr_admin(current_user)
    service = _get_hr_service(db_pool)
    records = await service.list_bonus_historical(year)
    return {"records": records, "count": len(records)}


@router.post("/bonuses/{bonus_id}/approve")
async def approve_bonus(
    bonus_id: int,
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """Approve a pending bonus."""
    _require_hr_admin(current_user)
    service = _get_hr_service(db_pool)
    try:
        approver_id = _get_user_id(current_user)
        result = await service.approve_bonus(bonus_id, approver_id)
        await invalidate_cache("zantara:hr_bonuses:*")
        return {"success": True, "bonus": result}
    except BonusPeriodLockedError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except OffPayrollError:
        return JSONResponse(
            status_code=409,
            content={"detail": "This person is not on payroll", "code": "off_payroll"},
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/bonuses/{bonus_id}/reject")
async def reject_bonus(
    bonus_id: int,
    data: BonusRejectRequest | None = None,
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """Reject a pending bonus (admin only)."""
    _require_hr_admin(current_user)
    service = _get_hr_service(db_pool)
    try:
        result = await service.reject_bonus(
            bonus_id, _get_user_id(current_user), data.note if data else None
        )
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))
    await invalidate_cache("zantara:hr_bonuses:*")
    return {"success": True, "bonus": result}


@router.delete("/bonuses/{bonus_id}")
async def delete_manual_bonus(
    bonus_id: int,
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """Delete a pending MANUAL bonus (admin only); unknown id is a 404, any other row a 409."""
    _require_hr_admin(current_user)
    service = _get_hr_service(db_pool)
    outcome = await service.delete_manual_bonus(bonus_id)
    if outcome == "missing":
        raise HTTPException(status_code=404, detail="Bonus not found")
    if outcome != "deleted":
        raise HTTPException(status_code=409, detail="Only a pending manual bonus can be deleted")
    await invalidate_cache("zantara:hr_bonuses:*")
    return {"success": True}


# ─── PAYROLL ─────────────────────────────────────────────────────────────


def _require_payroll_writer(current_user: dict[str, Any]) -> None:
    """Payroll mutations belong to the owner and the accountant only (owner decision 2026-11-13)."""
    if not can_run_payroll(current_user):
        raise HTTPException(status_code=403, detail="Payroll write access required")


# Texts of hr_enforce_period_lock (migration 068) for a period that is paid or approved.
_PERIOD_LOCK_TEXTS = ("is paid and immutable", "only allows transition to paid")


@router.post("/payroll/calculate")
async def calculate_payroll(
    data: PayrollCalculateRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """Calculate payroll for a month (admin only)."""
    _require_payroll_writer(current_user)
    service = _get_hr_service(db_pool)
    try:
        result = await service.calculate_payroll(
            data.month,
            data.year,
            _get_user_id(current_user),
        )
    except asyncpg.exceptions.RaiseError as e:
        # hr_enforce_period_lock refuses to reopen an approved or paid period
        if not any(text in str(e) for text in _PERIOD_LOCK_TEXTS):
            raise
        raise HTTPException(status_code=409, detail="This payroll period is closed") from None
    await invalidate_cache("zantara:hr_payroll:*")
    return {"success": True, **result}


@router.get("/payroll/periods")
async def list_payroll_periods(
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """List payroll periods."""
    _require_hr_admin(current_user)
    service = _get_hr_service(db_pool)
    periods = await service.list_payroll_periods()
    return {"periods": periods, "count": len(periods)}


# Period statuses from which a payslip is visible to someone other than an HR admin.
_PAYSLIP_VISIBLE_STATUSES = ("approved", "paid")


@router.get("/payslips")
async def list_payslips(
    employee_id: int | None = Query(None),
    period_id: int | None = Query(None),
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """List payslips. Team members see only their own."""
    service = _get_hr_service(db_pool)

    if not is_hr_admin(current_user):
        my_id = await _get_my_employee_id(service, current_user)
        employee_id = my_id
        if not await service.is_on_payroll(my_id):  # no personal payroll for an off-payroll member
            return {"payslips": [], "count": 0}

    payslips = await service.get_payslips(employee_id, period_id)
    if not is_hr_admin(current_user):  # a payslip is the member's only once its period is approved
        payslips = [p for p in payslips if p.get("period_status") in _PAYSLIP_VISIBLE_STATUSES]
    return {"payslips": payslips, "count": len(payslips)}


@router.get("/payslips/{payslip_id}")
async def get_payslip_detail(
    payslip_id: int,
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """Get payslip with deduction breakdown."""
    service = _get_hr_service(db_pool)
    detail = await service.get_payslip_detail(payslip_id)
    if not detail:
        raise HTTPException(status_code=404, detail="Payslip not found")

    # Check access
    if not is_hr_admin(current_user):
        if detail.get("period_status") not in _PAYSLIP_VISIBLE_STATUSES:
            raise HTTPException(status_code=404, detail="Payslip not found")
        my_id = await _get_my_employee_id(service, current_user)
        if detail.get("employee_id") != my_id:
            raise HTTPException(status_code=403, detail="Access denied")
        if not await service.is_on_payroll(my_id):
            raise HTTPException(status_code=404, detail="Payslip not found")

    return detail


class DecemberPph21(BaseModel):
    """The tax team's December PPh21: the year's tax minus Jan-Nov withheld; negative = refund."""

    amount_idr: int = Field(ge=-1_000_000_000, le=1_000_000_000)


@router.put("/payslips/{payslip_id}/december-pph21")
async def set_december_pph21(
    payslip_id: int,
    data: DecemberPph21,
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """Enter the December PPh21 of one payslip (payroll writers only, period still calculated)."""
    _require_payroll_writer(current_user)
    service = _get_hr_service(db_pool)
    try:
        detail = await service.set_december_pph21(payslip_id, data.amount_idr)
    except PayslipNotEditableError as e:
        raise HTTPException(status_code=409, detail=str(e)) from None
    if detail is None:
        raise HTTPException(status_code=404, detail="Payslip not found")
    await invalidate_cache("zantara:hr_payroll:*")
    return detail


@router.post("/payroll/{period_id}/approve")
async def approve_payroll(
    period_id: int,
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """Approve a payroll period (locks it)."""
    _require_payroll_writer(current_user)
    service = _get_hr_service(db_pool)
    try:
        approver_id = _get_user_id(current_user)
        result = await service.approve_payroll(period_id, approver_id, require_final_pph21=True)
        await invalidate_cache("zantara:hr_payroll:*")
        return {"success": True, "period": result}
    except PayrollBonusesChangedError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except PayrollRosterChangedError as e:
        return JSONResponse(
            status_code=409, content={"detail": str(e), "code": "payroll_roster_changed"}
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/payroll/{period_id}/mark-paid")
async def mark_payroll_paid(
    period_id: int,
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """Mark payroll period as paid."""
    _require_payroll_writer(current_user)
    service = _get_hr_service(db_pool)
    try:
        result = await service.mark_payroll_paid(period_id)
        await invalidate_cache("zantara:hr_payroll:*")
        return {"success": True, "period": result}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ─── BONUS RUNS ──────────────────────────────────────────────────────────


class BonusRunApproval(BaseModel):
    """The figures the screen showed; a stale screen is refused (409 bonus_run_changed)."""

    approved_total_idr: int = Field(ge=0)
    pending_count: int = Field(ge=0)


# 2000-2099, like PayrollCalculateRequest.year: a year outside it is a 422, never a 500
_BONUS_MONTH = Path(pattern=r"^20\d{2}-(0[1-9]|1[0-2])$", description="YYYY-MM")


def _first_of(bonus_month: str) -> date:
    return date(int(bonus_month[:4]), int(bonus_month[5:7]), 1)


@router.get("/bonus-runs")
async def get_bonus_runs(
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """Every bonus month from Nov 2026 with its run state, figures and expected payday (gross only)."""
    _require_hr_admin(current_user)
    async with db_pool.acquire() as conn:
        async with conn.transaction(isolation="repeatable_read", readonly=True):
            return {"runs": await list_bonus_runs(conn, business_today())}


@router.post("/bonus-runs/{bonus_month}/approve")
async def approve_bonus_run(
    data: BonusRunApproval,
    bonus_month: str = _BONUS_MONTH,
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> Any:
    """Close a bonus month: its approved rows are reserved to the run (payroll writers only)."""
    _require_payroll_writer(current_user)
    service = _get_hr_service(db_pool)
    try:
        result = await service.approve_bonus_run(
            _first_of(bonus_month),
            _get_user_id(current_user),
            expected_approved_idr=data.approved_total_idr,
            expected_pending=data.pending_count,
        )
    except BonusRunRefusedError as e:
        return JSONResponse(status_code=409, content={"detail": str(e), "code": e.code})
    await invalidate_cache("zantara:hr_bonuses:*")
    await invalidate_cache("zantara:hr_payroll:*")
    return {"success": True, **result}


@router.post("/bonus-runs/{bonus_month}/mark-paid")
async def mark_bonus_run_paid(
    bonus_month: str = _BONUS_MONTH,
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> Any:
    """Mark an approved bonus run paid, by hand, once finance has paid it (payroll writers only)."""
    _require_payroll_writer(current_user)
    service = _get_hr_service(db_pool)
    try:
        result = await service.mark_bonus_run_paid(
            _first_of(bonus_month), _get_user_id(current_user)
        )
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e)) from None
    except BonusRunRefusedError as e:
        return JSONResponse(status_code=409, content={"detail": str(e), "code": e.code})
    await invalidate_cache("zantara:hr_bonuses:*")
    await invalidate_cache("zantara:hr_payroll:*")
    return {"success": True, **result}


# ─── LEAVE ───────────────────────────────────────────────────────────────


@router.get("/leave/types")
async def get_leave_types(
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """Return all active leave types for dropdown population."""
    async with db_pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT id, code, name, default_days, is_paid, requires_document "
            "FROM hr_leave_types WHERE is_active = TRUE ORDER BY id",
        )
        return {"leave_types": [dict(r) for r in rows]}


@router.post("/leave/request")
async def request_leave(
    data: LeaveRequestCreate,
    background_tasks: BackgroundTasks,
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """Create a leave request.

    On success, schedules a fire-and-forget email notification to the
    supervisor (see hr_leave_routing.build_notification_recipients).
    Email failure does NOT fail the request; it is logged as a warning.
    """
    service = _get_hr_service(db_pool)
    my_id = await _get_my_employee_id(service, current_user)
    try:
        result = await service.request_leave(
            {
                "employee_id": my_id,
                **data.model_dump(),
            }
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    # Schedule the supervisor notification email (fire-and-forget)
    leave_type_name = await service.get_leave_type_name(data.leave_type_id)
    background_tasks.add_task(
        notify_leave_request_pending,
        request_id=result["id"],
        requester_email=current_user.get("email", ""),
        requester_name=(current_user.get("full_name") or current_user.get("email", "")),
        leave_type_name=leave_type_name,
        start_date=data.start_date,
        end_date=data.end_date,
        total_days=data.total_days,
        reason=data.reason,
    )

    await invalidate_cache("zantara:hr_leave:*")
    return {"success": True, "request": result}


@router.get("/leave/requests")
async def list_leave_requests(
    employee_id: int | None = Query(None),
    status: str | None = Query(None),
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """List leave requests."""
    # Scope (kept out of the docstring: it is the OpenAPI description). HR admins see
    # everyone; an approver who is not an HR admin sees their own requests plus their
    # direct reports'; everyone else sees their own. Each row carries `is_mine` and
    # `can_review` so the UI shows approve/reject only where the review endpoints allow it.
    service = _get_hr_service(db_pool)
    admin = is_hr_admin(current_user)
    user_email = (current_user.get("email") or "").lower().strip()
    reports = frozenset() if admin else reports_of(user_email)

    if admin:
        requests = await service.list_leave_requests(employee_id, status)
    elif reports:
        own = await service.get_employee_by_email(current_user["email"])
        requests = await service.list_leave_requests_scoped(
            own["id"] if own else None, sorted(reports), status
        )
    else:
        my_id = await _get_my_employee_id(service, current_user)
        requests = await service.list_leave_requests(my_id, status)

    out = []
    for r in requests:
        requester = (r.get("employee_email") or "").lower().strip()
        mine = bool(user_email) and requester == user_email
        can_review = (
            r.get("status") == "pending"
            and not mine
            and (admin or resolve_approver(requester) == user_email)
        )
        out.append({**r, "is_mine": mine, "can_review": can_review})
    return {"requests": out, "count": len(out)}


@router.get("/leave/balance")
async def get_leave_balance(
    year: int | None = Query(None),
    employee_id: int | None = Query(None),
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """Get leave balance."""
    service = _get_hr_service(db_pool)

    if not is_hr_admin(current_user) or employee_id is None:
        eid = await _get_my_employee_id(service, current_user)
    else:
        eid = employee_id

    balances = await service.get_leave_balance(eid, year)
    return {"balances": balances}


@router.get("/leave/team-summary")
async def get_team_leave_summary(
    year: int | None = Query(None),
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """Get leave balance summary for all team members. Admin only."""
    if not is_hr_admin(current_user):
        raise HTTPException(status_code=403, detail="Admin only")
    service = _get_hr_service(db_pool)
    summary = await service.get_team_leave_summary(year)
    return {"summary": summary}


@router.post("/leave/{request_id}/approve")
async def approve_leave(
    request_id: int,
    background_tasks: BackgroundTasks,
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """Approve a leave request.

    Permission: HR admins (except self) OR the delegated supervisor of
    the requester. Self-approval is forbidden for everyone.

    On success, schedules a fire-and-forget email notification to the
    requester (with Zero/Asya in CC, dedup'd against the reviewer).
    """
    service = _get_hr_service(db_pool)
    req = await _require_can_review_leave(service, current_user, request_id)
    try:
        await service.approve_leave(
            request_id,
            _get_user_id(current_user),
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    background_tasks.add_task(
        notify_leave_request_reviewed,
        request_id=request_id,
        requester_email=req.get("requester_email", ""),
        requester_name=req.get("requester_name") or req.get("requester_email", ""),
        reviewer_email=current_user.get("email", ""),
        reviewer_name=(current_user.get("name") or current_user.get("email", "")),
        leave_type_name=req.get("leave_type_name") or "Leave",
        start_date=req["start_date"],
        end_date=req["end_date"],
        total_days=req["total_days"],
        action="approved",
        rejection_reason=None,
    )

    await invalidate_cache("zantara:hr_leave:*")
    return {
        "success": True,
        "request": {**req, "status": "approved"},
    }


@router.post("/leave/{request_id}/reject")
async def reject_leave(
    request_id: int,
    data: LeaveReviewRequest,
    background_tasks: BackgroundTasks,
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """Reject a leave request.

    Permission: HR admins (except self) OR the delegated supervisor of
    the requester. Self-rejection is forbidden for everyone.

    On success, schedules a fire-and-forget email notification to the
    requester (with Zero/Asya in CC, dedup'd against the reviewer).
    """
    service = _get_hr_service(db_pool)
    req = await _require_can_review_leave(service, current_user, request_id)
    try:
        await service.reject_leave(
            request_id,
            _get_user_id(current_user),
            data.reason or "",
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    background_tasks.add_task(
        notify_leave_request_reviewed,
        request_id=request_id,
        requester_email=req.get("requester_email", ""),
        requester_name=req.get("requester_name") or req.get("requester_email", ""),
        reviewer_email=current_user.get("email", ""),
        reviewer_name=(current_user.get("name") or current_user.get("email", "")),
        leave_type_name=req.get("leave_type_name") or "Leave",
        start_date=req["start_date"],
        end_date=req["end_date"],
        total_days=req["total_days"],
        action="rejected",
        rejection_reason=data.reason or None,
    )

    await invalidate_cache("zantara:hr_leave:*")
    return {
        "success": True,
        "request": {
            **req,
            "status": "rejected",
            "rejection_reason": data.reason or None,
        },
    }


# ─── DASHBOARD ───────────────────────────────────────────────────────────


@router.get("/dashboard")
async def get_dashboard(
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """Admin HR dashboard."""
    _require_hr_admin(current_user)
    service = _get_hr_service(db_pool)
    return await service.get_admin_dashboard()


@router.get("/my-dashboard")
async def get_my_dashboard(
    current_user: dict[str, Any] = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """Personal dashboard for team member."""
    service = _get_hr_service(db_pool)
    my_id = await _get_my_employee_id(service, current_user)
    return await service.get_my_dashboard(my_id)
