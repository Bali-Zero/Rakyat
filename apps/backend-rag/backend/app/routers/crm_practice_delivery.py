"""Staff delivery checklist and the authenticated client's delivered documents."""

from datetime import date
from typing import Annotated, Any

import asyncpg
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Path, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from backend.app.dependencies import get_database_pool
from backend.app.deps.crm_service_write import verify_crm_write_key
from backend.app.deps.process_access import process_session
from backend.app.routers.portal import get_current_client
from backend.services.crm import practice_delivery as delivery

router = APIRouter()
staff = APIRouter(prefix="/api/crm/practices", tags=["crm-practices"])
portal_router = APIRouter(prefix="/api/portal/process", tags=["portal-process"])
PracticeId = Annotated[int, Path(gt=0, le=2**31 - 1)]
Pool = Annotated[asyncpg.Pool, Depends(get_database_pool)]
Staff = Annotated[dict, Depends(process_session)]
Client = Annotated[dict, Depends(get_current_client)]
SlotKey = Annotated[str, Path(min_length=1, max_length=100)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=140)]


class DeliveryFile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_name: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=255, pattern=r"^[^/\\\x00-\x1f]+$"
        ),
    ]
    file_content: str = Field(min_length=4, max_length=delivery.MAX_BYTES * 4 // 3)
    mime_type: str = Field(min_length=1, max_length=150)
    issued_on: date | None = None
    company_id: int | None = Field(default=None, gt=0, le=2**31 - 1)


class ReuseFile(BaseModel):
    document_id: int = Field(gt=0, le=2**31 - 1)


class Waiver(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]


class DeliveryTitles(BaseModel):
    titles: list[Title] = Field(min_length=1, max_length=30)


@staff.get("/{practice_id}/delivery")
async def get_delivery(practice_id: PracticeId, user: Staff, pool: Pool) -> dict[str, Any]:
    async with pool.acquire() as conn:
        p = await delivery.practice(conn, practice_id, user, read_only=True)
        return await delivery.state(conn, p, user)


@staff.post("/{practice_id}/delivery/titles")
async def name_outputs(
    practice_id: PracticeId, request: DeliveryTitles, user: Staff, pool: Pool
) -> dict[str, Any]:
    return await delivery.set_titles(pool, practice_id, user, request.titles)


@staff.post("/{practice_id}/delivery/slots/{key}/reuse")
async def use_combined_file(
    practice_id: PracticeId,
    key: SlotKey,
    request: ReuseFile,
    user: Staff,
    pool: Pool,
    tasks: BackgroundTasks,
) -> dict[str, Any]:
    return await delivery.reuse(pool, practice_id, key, user, request.document_id, tasks)


@staff.post("/{practice_id}/delivery/slots/{key}/remove")
async def remove_file(
    practice_id: PracticeId, key: SlotKey, request: ReuseFile, user: Staff, pool: Pool
) -> dict[str, Any]:
    return await delivery.remove(pool, practice_id, key, user, request.document_id)


@staff.post("/{practice_id}/delivery/slots/{key}/waive")
async def waive_slot(
    practice_id: PracticeId,
    key: SlotKey,
    request: Waiver,
    user: Staff,
    pool: Pool,
    tasks: BackgroundTasks,
) -> dict[str, Any]:
    return await delivery.waive(pool, practice_id, key, user, request.reason, tasks)


@staff.post("/{practice_id}/delivery/slots/{key}")
async def upload_slot(
    practice_id: PracticeId,
    key: SlotKey,
    request: DeliveryFile,
    user: Staff,
    pool: Pool,
    tasks: BackgroundTasks,
) -> dict[str, Any]:
    return await delivery.upload(pool, practice_id, key, user, request, tasks)


@staff.post("/{practice_id}/delivery/slots/{key}/repair")
async def repair_missing_permit(
    practice_id: PracticeId,
    key: SlotKey,
    request: DeliveryFile,
    user: Staff,
    pool: Pool,
    tasks: BackgroundTasks,
) -> dict[str, Any]:
    return await delivery.upload(pool, practice_id, key, user, request, tasks, repair=True)


@staff.post("/{practice_id}/delivery/complete")
async def complete_delivery(
    practice_id: PracticeId, user: Staff, pool: Pool, tasks: BackgroundTasks
) -> dict[str, Any]:
    return await delivery.complete(pool, practice_id, user, tasks)


@portal_router.get("/{practice_id}/delivery-documents")
async def get_delivered_documents(
    practice_id: PracticeId, client: Client, pool: Pool
) -> dict[str, Any]:
    async with pool.acquire() as conn:
        return await delivery.portal_files(conn, practice_id, client["client_id"])


router.include_router(staff)
router.include_router(portal_router)


@router.post("/api/crm/internal/issued-evisas/reconcile", include_in_schema=False)
async def reconcile_issued_visa(
    request: Request, pool: Pool, actor: Annotated[str, Depends(verify_crm_write_key)]
) -> dict[str, Any]:
    from backend.services.crm import issued_visa_delivery as issued

    instruction, data, grant = await issued.authenticated_request(request)
    try:
        return await issued.reconcile(pool, instruction, data, grant, actor)
    except issued.Hold as exc:
        return issued.response("held", str(exc))
    except issued.HttpError as exc:
        if exc.resp.status == 404:
            return issued.response("held", "drive_file_unavailable")
        if exc.resp.status == 403 and not issued.drive_rate_limited(exc):
            return issued.response("held", "drive_access_denied")
        raise HTTPException(503, "Drive temporarily unavailable") from None
    except HTTPException:
        return issued.response("held", "delivery_precondition_changed")
    except Exception:
        # SQL/Drive messages can contain record values. The Pro worker retries an unconfirmed call.
        raise HTTPException(503, "Issued visa delivery could not be verified") from None


@router.post("/api/crm/internal/stay-permits/reconcile", include_in_schema=False)
async def reconcile_stay_permit(
    request: Request, pool: Pool, actor: Annotated[str, Depends(verify_crm_write_key)]
) -> dict[str, Any]:
    import asyncio

    from backend.services.crm import issued_stay_delivery as stay
    from backend.services.crm import issued_visa_delivery as visa

    instruction, data = await visa.signed_pdf(request, stay.Instruction, "ISSUED_STAY_PERMIT_GROUP_SHA256")
    try:
        fields = await asyncio.to_thread(stay.parse_stay_pdf, data)
        if not fields:
            return visa.response("held", "unverified_stay_permit")
        return await stay.reconcile(pool, instruction.apply, data, fields, actor,target=instruction.target,page=instruction.passport_page)
    except (stay.UnverifiedPermit, visa.Hold) as exc:
        return visa.response("held", str(exc))
    except visa.HttpError as exc:
        if exc.resp.status == 404:
            return visa.response("held","drive_file_unavailable")
        if exc.resp.status == 403 and not visa.drive_rate_limited(exc):
            return visa.response("held","drive_access_denied")
        raise HTTPException(503,"Drive temporarily unavailable") from None
    except Exception:
        raise HTTPException(503, "Stay permit delivery could not be verified") from None
