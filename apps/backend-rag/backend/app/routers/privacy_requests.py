"""A person's request about their own data: the website form, the client portal, and the list in Kita."""

from __future__ import annotations

from typing import Annotated, Any, Literal

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from backend.app.dependencies import get_database_pool
from backend.app.deps.owner import OWNER_EMAILS
from backend.app.deps.process_access import require_process_actor
from backend.app.routers.lead_capture import _LeadRoute, _unstorable_text
from backend.app.routers.portal import get_current_client
from backend.app.utils.crm_utils import is_crm_admin
from backend.app.utils.logging_utils import get_logger
from backend.phone_lock import phone_core
from backend.services.privacy import requests as privacy

logger = get_logger(__name__)

# _LeadRoute: a refused public payload is answered without repeating what the person wrote.
router = APIRouter(tags=["privacy"], route_class=_LeadRoute)
Pool = Annotated[asyncpg.Pool, Depends(get_database_pool)]


class PortalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    kind: privacy.Kind
    details: str = Field(min_length=3, max_length=4000)
    language: Literal["en", "id", "it", "ru", "fr"] = "en"

    @field_validator("*")
    @classmethod
    def _storable(cls, value: Any) -> Any:
        if isinstance(value, str) and _unstorable_text(value):
            raise ValueError("the text contains characters that cannot be stored")
        return value


class WebsiteRequest(PortalRequest):
    name: str = Field(min_length=2, max_length=120)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, pattern=r"^[0-9+() .\-]{6,32}$")
    on_behalf_of: privacy.OnBehalfOf = "self"

    @model_validator(mode="after")
    def _a_way_to_answer(self) -> WebsiteRequest:
        if not self.email and phone_core(self.phone) is None:
            raise ValueError("leave an e-mail or a phone number, so we can answer")
        return self


class RequestStep(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    status: privacy.Status | None = None
    identity_confirmed: bool = False
    assigned_to: EmailStr | None = None
    note: str | None = Field(default=None, min_length=3, max_length=2000)

    @model_validator(mode="after")
    def _something(self) -> RequestStep:
        if self.note and _unstorable_text(self.note):
            raise ValueError("the text contains characters that cannot be stored")
        if not (self.status or self.identity_confirmed or self.assigned_to or self.note):
            raise ValueError("nothing to change")
        return self


def _private(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"


def _holder(user: dict[str, Any]) -> str | None:
    """Whose requests the caller sees: an admin everybody's (None), a person of the team their own."""
    email = str(user["email"]).strip().lower()
    return None if email in OWNER_EMAILS or is_crm_admin(user) else email


@router.post("/api/public/privacy-requests", status_code=201, dependencies=[Depends(_private)])
async def ask_from_the_website(payload: WebsiteRequest, pool: Pool) -> dict[str, Any]:
    """Anonymous. The answer never says whether the person is a client."""
    async with pool.acquire() as conn:
        made = await privacy.create_request(conn, **payload.model_dump())
    logger.info("privacy request received reference=%s source=website", made["reference"])
    return made


@router.post("/api/portal/privacy-requests", status_code=201, dependencies=[Depends(_private)])
async def ask_from_the_portal(
    payload: PortalRequest, pool: Pool, client: Annotated[dict, Depends(get_current_client)]
) -> dict[str, Any]:
    async with pool.acquire() as conn:
        try:
            made = await privacy.create_request(
                conn, **payload.model_dump(), portal_client_id=client["client_id"]
            )
        except LookupError as exc:
            raise HTTPException(status_code=404, detail="Client not found") from exc
    logger.info("privacy request received reference=%s source=portal", made["reference"])
    return made


@router.get("/api/portal/privacy-requests", dependencies=[Depends(_private)])
async def my_requests(
    pool: Pool, client: Annotated[dict, Depends(get_current_client)]
) -> dict[str, Any]:
    async with pool.acquire() as conn:
        return {"items": await privacy.own_requests(conn, client["client_id"])}


@router.get("/api/crm/privacy-requests/count", dependencies=[Depends(_private)])
async def count_requests(
    pool: Pool, user: Annotated[dict, Depends(require_process_actor)]
) -> dict[str, int]:
    async with pool.acquire() as conn:
        return await privacy.count_open(conn, _holder(user))


@router.get("/api/crm/privacy-requests", dependencies=[Depends(_private)])
async def list_requests(
    pool: Pool,
    user: Annotated[dict, Depends(require_process_actor)],
    state: Literal["open", "closed"] = Query("open"),
    offset: int = Query(0, ge=0, le=1_000_000),
) -> dict[str, Any]:
    async with pool.acquire() as conn:
        return await privacy.list_requests(
            conn, _holder(user), is_open=state == "open", offset=offset
        )


@router.patch("/api/crm/privacy-requests/{reference}", dependencies=[Depends(_private)])
async def take_a_step(
    reference: Annotated[str, Path(pattern=r"^DR-[2-9A-Z]{8}$")],
    step: RequestStep,
    pool: Pool,
    user: Annotated[dict, Depends(require_process_actor)],
) -> dict[str, Any]:
    async with pool.acquire() as conn:
        try:
            done = await privacy.update_request(
                conn,
                reference,
                actor=str(user["email"]).strip().lower(),
                holder=_holder(user),
                **step.model_dump(),
            )
        except privacy.RequestRefused as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
    if done is None:
        raise HTTPException(status_code=404, detail="Not found")
    return done
