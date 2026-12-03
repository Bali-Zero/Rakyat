"""Editorial recap API (/api/hr/editorial): published pieces claimed, then reviewed into bonuses.

Who: staff on a human session only. Contributors see and edit their own entries, HR admins
review, HR writers configure. The service owns ownership, enablement and the money rules.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, Path, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.routing import Route

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.services.hr.hr_editorial_service import (
    MAX_AMOUNT_IDR,
    MAX_BULK_ROWS,
    EditorialConflictError,
    EditorialNotFoundError,
    EditorialValidationError,
    HREditorialService,
)
from backend.app.services.hr.hr_service import (
    BonusPeriodLockedError,
    OffPayrollError,
    SelfApprovalError,
)
from backend.app.utils.client_pools import HUMAN_SESSION_AUTH_METHODS
from backend.app.utils.hr_utils import can_write_hr_card, is_hr_admin
from backend.app.utils.service_accounts import is_human_team_member

NO_STORE_HEADERS = {"Cache-Control": "private, no-store", "Vary": "Cookie, Authorization"}


# ─── ERRORS AND HEADERS ──────────────────────────────────────────


class _ApiError(Exception):
    def __init__(self, status: int, code: str, msg: str) -> None:
        super().__init__(msg)
        self.status = status
        self.code = code


def _error(status: int, code: str, msg: str, rows: list[int] | None = None) -> JSONResponse:
    # A response, not an HTTPException: the app's handler would drop the `code` key.
    body: dict[str, Any] = {"detail": msg, "code": code}
    if rows is not None:
        body["rows"] = rows
    return JSONResponse(status_code=status, content=body)


_HTTP_CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    415: "unsupported_media_type",
    422: "validation_error",
    429: "rate_limited",
    500: "internal_error",
    502: "bad_gateway",
    503: "service_unavailable",
    504: "gateway_timeout",
}


def _http_error(exc: StarletteHTTPException) -> JSONResponse:
    """An HTTPException raised under this router, in the router's {detail, code} envelope.

    Status and headers stay; the detail is shown only when it is plain text."""
    detail = exc.detail if isinstance(exc.detail, str) else "Request refused"
    code = _HTTP_CODES.get(exc.status_code, "http_error")
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": detail, "code": code},
        headers=dict(exc.headers or {}),
    )


def _without_input(error: Mapping[str, Any]) -> str:
    """pydantic's message minus its parser diagnostic, which can quote part of the input.

    The parsers (uuid, date, url, ...) put their text in `ctx["error"]` as a string and append it
    to `msg` after a comma. The models of this router have no custom validator, so there is no
    exception message to keep."""
    msg = str(error["msg"])
    diagnostic = (error.get("ctx") or {}).get("error")
    if isinstance(diagnostic, str) and diagnostic:
        msg = msg.replace(diagnostic, "").rstrip(" ,")
    return msg


def _invalid_request(exc: RequestValidationError) -> JSONResponse:
    """Name the fields at fault without echoing what was sent."""
    errors = exc.errors()
    if any(e.get("type") == "json_invalid" for e in errors):
        return _error(400, "bad_request", "The request body is not valid JSON")
    msg = "; ".join(f"{'.'.join(map(str, e['loc']))}: {_without_input(e)}" for e in errors[:5])
    msg = msg.encode("utf-8", "backslashreplace").decode("utf-8")
    rows = sorted(
        {
            e["loc"][2]
            for e in errors
            if e["loc"][:2] == ("body", "entries") and len(e["loc"]) > 2
            if isinstance(e["loc"][2], int)
        }
    )
    return _error(422, "validation_error", msg, rows or None)


async def _answer(request: Request, handler: Callable) -> Response:
    try:
        return await handler(request)
    except _ApiError as e:
        return _error(e.status, e.code, str(e))
    except EditorialValidationError as e:
        return _error(422, "validation_error", str(e), e.rows)
    except EditorialNotFoundError as e:
        return _error(404, "not_found", str(e))
    except EditorialConflictError as e:
        return _error(409, e.code, str(e), e.rows)
    except BonusPeriodLockedError as e:
        return _error(409, "bonus_period_locked", str(e))
    except OffPayrollError as e:
        return _error(409, "off_payroll", str(e))
    except SelfApprovalError as e:
        return _error(403, "self_approval", str(e))
    except RequestValidationError as e:
        return _invalid_request(e)
    except StarletteHTTPException as e:  # also fastapi.HTTPException, and the body parser's 400
        return _http_error(e)


def _merged_vary(existing: str | None) -> str:
    """The exception's own Vary tokens first, then the router's, each once (case-insensitive)."""
    tokens: dict[str, str] = {}
    for token in [*(existing or "").split(","), *NO_STORE_HEADERS["Vary"].split(",")]:
        if token.strip():
            tokens.setdefault(token.strip().lower(), token.strip())
    return ", ".join(tokens.values())


async def _respond(request: Request, step: Callable) -> Response:
    """THE boundary: whatever `step` raises becomes {detail, code}, always out of shared caches."""
    response = await _answer(request, step)
    response.headers["Cache-Control"] = NO_STORE_HEADERS["Cache-Control"]
    response.headers["Vary"] = _merged_vary(response.headers.get("vary"))
    return response


class _EditorialRoute(APIRoute):
    """Every answer of this router, refusals included, goes through `_respond`: the handler's own
    errors, request parsing, and (through the prefix catch-all) the method dispatch."""

    def get_route_handler(self) -> Callable:
        handler = super().get_route_handler()

        async def private_handler(request: Request) -> Response:
            return await _respond(request, handler)

        return private_handler


# ─── GATES ───────────────────────────────────────────────────────


def editorial_user(
    request: Request, current_user: dict[str, Any] = Depends(get_current_user)
) -> dict[str, Any]:
    """A person of the team on an interactive session; a missing auth method is refused.

    `get_current_user` drops `auth_method`, so it is read from what the middleware set.
    """
    state_user = getattr(request.state, "user", None)
    method = state_user.get("auth_method") if isinstance(state_user, dict) else None
    if method not in HUMAN_SESSION_AUTH_METHODS or not is_human_team_member(
        current_user.get("role")
    ):
        raise _ApiError(403, "forbidden", "A staff session is required")
    return {**current_user, "auth_method": method}


def _hr_admin(user: dict[str, Any] = Depends(editorial_user)) -> dict[str, Any]:
    if not is_hr_admin(user):
        raise _ApiError(403, "forbidden", "HR admin access required")
    return user


def _hr_writer(user: dict[str, Any] = Depends(editorial_user)) -> dict[str, Any]:
    if not can_write_hr_card(user):
        raise _ApiError(403, "forbidden", "HR write access required")
    return user


def _service(db_pool: asyncpg.Pool = Depends(get_database_pool)) -> HREditorialService:
    return HREditorialService(db_pool)


Staff = Annotated[dict[str, Any], Depends(editorial_user)]
HRAdmin = Annotated[dict[str, Any], Depends(_hr_admin)]
HRWriter = Annotated[dict[str, Any], Depends(_hr_writer)]
Service = Annotated[HREditorialService, Depends(_service)]


def _uid(user: dict[str, Any]) -> str:
    return str(user["user_id"])


async def _member_scope(
    service: HREditorialService, user: dict[str, Any], requested: str | None
) -> str | None:
    """Whose rows the caller reads: HR admins any (None = all), contributors only their own."""
    if is_hr_admin(user):
        return requested
    if not await service.is_enabled_contributor(_uid(user)):
        raise _ApiError(404, "not_found", "Not found")
    if requested is not None and requested != _uid(user):
        raise _ApiError(403, "forbidden", "You can only read your own entries")
    return _uid(user)


# ─── MODELS ──────────────────────────────────────────────────────

Kind = Literal["article", "carousel"]
Origin = Literal["manual", "excel_bulk", "news_room", "wr2"]
Decision = Literal["approved", "good", "excellent", "rejected"]
Status = Literal["pending", "approved", "paid", "reversed", "cancelled", "rejected"]
Amount = Annotated[StrictInt, Field(ge=1, le=MAX_AMOUNT_IDR)]
Version = Annotated[StrictInt, Field(ge=1)]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EntryFields(_Model):
    published_on: date
    kind: Kind
    title: str
    proof_url: str


class EntryIn(EntryFields):
    id: UUID
    origin: Origin | None = None


class BulkIn(_Model):
    entries: list[EntryIn] = Field(min_length=1, max_length=MAX_BULK_ROWS)


class EntryUpdate(EntryFields):
    version: Version


class ReviewIn(_Model):
    decision: Decision
    version: Version
    amount_idr: Amount | None = None
    note: str | None = None


class ReopenIn(_Model):
    version: Version


class ContributorIn(_Model):
    enabled: StrictBool


class Rates(_Model):
    article_approved: Amount
    carousel_good: Amount
    carousel_excellent: Amount


class Entry(_Model):
    id: UUID
    team_member_id: str
    member_name: str | None
    published_on: date
    kind: Kind
    origin: Origin
    title: str
    proof_url: str
    canonical_proof_url: str
    decision: Decision | None
    approved_idr: int | None
    decision_note: str | None
    decided_by: str | None
    decided_at: datetime | None
    ledger_id: int | None
    ledger_status: str | None
    status: Status
    version: int
    created_at: datetime
    updated_at: datetime


class QueueEntry(Entry):
    has_visa_hold: bool


class Run(_Model):
    bonus_month: date
    closed: bool
    approval_opens_on: date


class Totals(_Model):
    approved_idr: int
    approved_count: int
    pending_count: int
    rejected_count: int
    articles: int
    carousels: int


class Access(_Model):
    can_contribute: bool
    can_review: bool
    can_configure: bool


class EntryList(_Model):
    month: str
    run: Run
    items: list[Entry]
    totals: Totals


class BulkOut(_Model):
    items: list[Entry]


class EditorialCandidate(_Model):
    kind: Kind
    origin: Origin
    published_on: date
    title: str
    proof_url: str
    canonical_proof_url: str


class CandidateList(_Model):
    items: list[EditorialCandidate]


class Booked(_Model):
    ledger_id: int
    entry_id: UUID
    member_name: str | None
    kind: Kind
    decision: Decision
    amount_idr: int
    ledger_status: str
    bonus_month: date


class Queue(_Model):
    items: list[QueueEntry]
    booked: list[Booked]
    rates: Rates
    run: Run


class HistoricalItem(_Model):
    id: int
    team_member_id: str
    member_name: str | None
    source_sheet: str
    source_row: int
    published_on: date | None
    kind: Kind
    title: str
    proof_url: str | None
    decision: Decision | None
    source_idr: int | None
    needs_reconciliation: bool


class HistoricalList(_Model):
    items: list[HistoricalItem]
    total: int
    months: list[str]


class Contributor(_Model):
    team_member_id: str
    member_name: str | None
    role_label: str | None
    enabled: bool


class Config(_Model):
    contributors: list[Contributor]
    rates: Rates
    can_configure: bool


class ContributorOut(_Model):
    team_member_id: str
    enabled: bool


_MONTH = r"^20[0-9]{2}-(0[1-9]|1[0-2])$"  # ASCII digits: `\d` also takes other scripts
_NO_NUL = r"^[^\x00]*$"
MemberId = Annotated[str | None, Query(max_length=36, pattern=_NO_NUL)]


def _month(value: str) -> date:
    return date.fromisoformat(f"{value}-01")


router = APIRouter(
    prefix="/api/hr/editorial",
    tags=["hr-editorial"],
    route_class=_EditorialRoute,
    dependencies=[Depends(editorial_user)],
)


# ─── ENDPOINTS ───────────────────────────────────────────────────


@router.get("/access", response_model=Access)
async def get_access(user: Staff, service: Service) -> Any:
    return {
        "can_contribute": await service.is_enabled_contributor(_uid(user)),
        "can_review": is_hr_admin(user),
        "can_configure": can_write_hr_card(user),
    }


@router.get("/entries", response_model=EntryList)
async def list_entries(
    user: Staff,
    service: Service,
    month: str = Query(pattern=_MONTH),
    team_member_id: MemberId = None,
    status: Status | None = None,
) -> Any:
    member = await _member_scope(service, user, team_member_id)
    return await service.list_entries(month=_month(month), team_member_id=member, status=status)


@router.post("/entries", response_model=Entry, status_code=201)
async def create_entry(data: EntryIn, response: Response, user: Staff, service: Service) -> Any:
    entry, created = await service.create_entry(team_member_id=_uid(user), entry=data.model_dump())
    if not created:
        response.status_code = 200
    return entry


@router.post("/entries/bulk", response_model=BulkOut, status_code=201)
async def create_entries_bulk(data: BulkIn, user: Staff, service: Service) -> Any:
    items = await service.create_entries_bulk(
        team_member_id=_uid(user), entries=[e.model_dump() for e in data.entries]
    )
    return {"items": items}


@router.put("/entries/{entry_id}", response_model=Entry)
async def update_entry(entry_id: UUID, data: EntryUpdate, user: Staff, service: Service) -> Any:
    return await service.update_entry(
        entry_id=entry_id, team_member_id=_uid(user), **data.model_dump()
    )


@router.delete("/entries/{entry_id}", status_code=204, response_class=Response)
async def delete_entry(entry_id: UUID, user: Staff, service: Service) -> Response:
    await service.delete_entry(entry_id=entry_id, team_member_id=_uid(user))
    return Response(status_code=204)


@router.get("/candidates", response_model=CandidateList)
async def list_candidates(user: Staff, service: Service) -> Any:
    if not is_hr_admin(user) and not await service.is_enabled_contributor(_uid(user)):
        raise _ApiError(404, "not_found", "Not found")
    return {"items": await service.list_candidates()}


@router.get("/queue", response_model=Queue)
async def review_queue(
    user: HRAdmin, service: Service, month: str | None = Query(None, pattern=_MONTH)
) -> Any:
    return await service.review_queue(month=_month(month) if month else None)


@router.post("/entries/{entry_id}/review", response_model=Entry)
async def review_entry(entry_id: UUID, data: ReviewIn, user: HRAdmin, service: Service) -> Any:
    return await service.review_entry(
        entry_id=entry_id,
        reviewer_id=_uid(user),
        reviewer_email=(user.get("email") or "").lower(),
        **data.model_dump(),
    )


@router.post("/entries/{entry_id}/reopen", response_model=Entry)
async def reopen_entry(entry_id: UUID, data: ReopenIn, user: HRAdmin, service: Service) -> Any:
    return await service.reopen_entry(
        entry_id=entry_id,
        reviewer_id=_uid(user),
        reviewer_email=(user.get("email") or "").lower(),
        version=data.version,
    )


@router.get("/historical", response_model=HistoricalList)
async def list_historical(
    user: Staff,
    service: Service,
    month: str | None = Query(None, pattern=_MONTH),
    team_member_id: MemberId = None,
    q: str | None = Query(None, max_length=200, pattern=_NO_NUL),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0, le=1_000_000),
) -> Any:
    member = await _member_scope(service, user, team_member_id)
    return await service.list_historical(
        month=_month(month) if month else None,
        team_member_id=member,
        q=q,
        limit=limit,
        offset=offset,
    )


@router.get("/config", response_model=Config)
async def get_config(user: HRAdmin, service: Service) -> Any:
    return {**await service.get_config(), "can_configure": can_write_hr_card(user)}


@router.put("/config/contributors/{team_member_id}", response_model=ContributorOut)
async def set_contributor(
    data: ContributorIn,
    user: HRWriter,
    service: Service,
    team_member_id: str = Path(max_length=36, pattern=_NO_NUL),
) -> Any:
    return await service.set_contributor(
        team_member_id=team_member_id,
        enabled=data.enabled,
        updated_by=(user.get("email") or "").lower(),
    )


@router.put("/config/rates", response_model=Rates)
async def set_rates(data: Rates, user: HRWriter, service: Service) -> Any:
    return await service.set_rates(
        **data.model_dump(), updated_by=(user.get("email") or "").lower()
    )


class _CatchAll:
    """Last routes of the router: an ASGI app, so the route takes EVERY method token (a function
    endpoint would default to GET, and a fixed list misses TRACE, CONNECT and extension methods).

    In the real app a later catch-all (the RAG proxy) fully matches every path and would win over a
    partial method match: these routes get there first. Any request under the prefix that reaches
    them is a refusal: 405 when a template matches the path but none takes the method (`Allow`:
    every method of every matching template), 404 otherwise. Both go through `_respond`.

    No session gate, on purpose: a request without a session never gets here (the auth middleware
    answers it first), and an OPTIONS without preflight headers passes that middleware
    unauthenticated. What it says is only the shape of the routes, which the 405 table pins.
    """

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        async def refuse(request: Request) -> Response:
            path = request.scope["path"]
            methods: set[str] = set()
            for route in router.routes:
                if isinstance(route, APIRoute) and route.path_regex.match(path):
                    methods.update(route.methods)
            if not methods:
                raise _ApiError(404, "not_found", "Not found")
            raise StarletteHTTPException(
                405, "Method Not Allowed", headers={"Allow": ", ".join(sorted(methods))}
            )

        response = await _respond(Request(scope, receive, send), refuse)
        await response(scope, receive, send)


editorial_catch_all = _CatchAll()
# The bare prefix, and everything below it (a trailing slash included), method-independent (None).
router.routes.append(
    Route(router.prefix, editorial_catch_all, methods=None, include_in_schema=False)
)
router.routes.append(
    Route(
        f"{router.prefix}/{{rest:path}}", editorial_catch_all, methods=None, include_in_schema=False
    )
)
