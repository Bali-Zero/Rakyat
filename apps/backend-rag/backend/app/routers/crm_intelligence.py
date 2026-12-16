"""Team-only CRM intelligence endpoints."""

import logging
from typing import Annotated, Literal

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from backend.app.dependencies import get_database_pool, require_team_member
from backend.app.utils.crm_utils import is_active_tax_department_member, is_crm_admin
from backend.services.crm.evidence_dossier import build_evidence_dossiers, resolve_dossier_scope
from backend.services.crm.tax_company_pilot import TaxCompanyPilotMap
from backend.services.crm.workspace_ai_snapshots import (
    WorkspaceAiAutoApproveResult,
    WorkspaceAiSnapshotCreate,
    WorkspaceAiSnapshotResponse,
    approve_workspace_ai_snapshot,
    auto_approve_workspace_ai_snapshots,
    create_workspace_ai_snapshot,
    fetch_workspace_ai_review_queue,
)

router = APIRouter(prefix="/api/crm/intelligence", tags=["crm-intelligence"])
logger = logging.getLogger(__name__)

#: Fixed 403 detail for the approve routes (Q29): approving Workspace AI facts
#: is reserved to CRM admins and the active tax department, on every approve
#: surface including the auto-approve dry-run.
_WORKSPACE_AI_APPROVAL_FORBIDDEN_DETAIL = (
    "Only CRM admins and active tax-department members may approve Workspace AI snapshots."
)


async def _require_workspace_ai_approver(current_user: dict, pool: asyncpg.Pool) -> None:
    """403 unless the caller may approve Workspace AI snapshots (Q29).

    CRM admins (``is_crm_admin``) and active tax-department members
    (``is_active_tax_department_member``) approve; anyone else is refused
    before anything is written, including for the auto-approve dry-run.
    """
    if is_crm_admin(current_user):
        return
    async with pool.acquire() as conn:
        if await is_active_tax_department_member(current_user, conn):
            return
    raise HTTPException(status_code=403, detail=_WORKSPACE_AI_APPROVAL_FORBIDDEN_DETAIL)


class WorkspaceAiAutoApproveRequest(BaseModel):
    dry_run: bool = True
    limit: int = Field(default=25, ge=1, le=100)


@router.get("/evidence-dossiers", response_model=list[TaxCompanyPilotMap])
async def get_evidence_dossiers(
    company: Annotated[
        list[str] | None,
        Query(description="Optional company filters; repeat for multiple values."),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=25)] = 10,
    pool: asyncpg.Pool = Depends(get_database_pool),
    _current_user: dict = Depends(require_team_member),
) -> list[TaxCompanyPilotMap]:
    """Return person-first evidence dossiers visible to the caller.

    Readable by CRM admins, active tax-department members, and team members
    assigned to at least one non-deleted client with an ACTIVE link to the
    company (a status other than 'active' or any end date ends the link). A
    visible company's dossier is returned whole (all ACTIVE-linked persons
    kept, never trimmed to the caller's own clients); `limit` applies after
    that scope filter.
    """
    return await build_evidence_dossiers(
        pool,
        current_user=_current_user,
        companies=company,
        limit=limit,
    )


@router.post("/workspace-ai-snapshots", response_model=WorkspaceAiSnapshotResponse)
async def create_workspace_ai_snapshot_draft(
    payload: WorkspaceAiSnapshotCreate,
    pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict = Depends(require_team_member),
) -> WorkspaceAiSnapshotResponse:
    """Save Workspace AI findings as draft intake for human review.

    Draft snapshots are intentionally not consumed by the business-story UI.
    A separate approval step must mark rows approved before facts can appear
    inside kita.
    """
    created_by = current_user.get("email") if isinstance(current_user, dict) else None
    return await create_workspace_ai_snapshot(
        pool,
        payload,
        created_by=created_by,
    )


@router.get("/workspace-ai-snapshots/review", response_model=list[WorkspaceAiSnapshotResponse])
async def review_workspace_ai_snapshots(
    status: Literal["draft", "approved", "rejected"] = "draft",
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict = Depends(require_team_member),
) -> list[WorkspaceAiSnapshotResponse]:
    """Return Workspace AI snapshots for review, scoped like the evidence dossier.

    CRM admins and active tax-department members see every snapshot; any other
    team member sees only snapshots of companies they may read in the dossier
    (an ACTIVE link to a non-deleted client assigned to one of the caller's
    pool peers). Snapshots without a resolvable company stay admin/tax-only.
    """
    async with pool.acquire() as conn:
        full_access, assignees = await resolve_dossier_scope(current_user, conn)
    return await fetch_workspace_ai_review_queue(
        pool,
        status=status,
        limit=limit,
        full_access=full_access,
        assignees=assignees,
    )


@router.post(
    "/workspace-ai-snapshots/auto-approve",
    response_model=WorkspaceAiAutoApproveResult,
)
async def auto_approve_workspace_ai_snapshot_drafts(
    payload: WorkspaceAiAutoApproveRequest,
    pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict = Depends(require_team_member),
) -> WorkspaceAiAutoApproveResult:
    """Dry-run or apply policy auto-approval; tax team and admins only (Q29)."""
    await _require_workspace_ai_approver(current_user, pool)
    return await auto_approve_workspace_ai_snapshots(
        pool,
        limit=payload.limit,
        dry_run=payload.dry_run,
    )


@router.post(
    "/workspace-ai-snapshots/{snapshot_id}/approve", response_model=WorkspaceAiSnapshotResponse
)
async def approve_workspace_ai_snapshot_draft(
    snapshot_id: str,
    pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict = Depends(require_team_member),
) -> WorkspaceAiSnapshotResponse:
    """Approve a draft Workspace AI snapshot; tax team and admins only (Q29)."""
    await _require_workspace_ai_approver(current_user, pool)
    approved_by = current_user.get("email") if isinstance(current_user, dict) else None
    try:
        return await approve_workspace_ai_snapshot(
            pool,
            snapshot_id=snapshot_id,
            approved_by=approved_by,
        )
    except LookupError as exc:
        raise HTTPException(
            status_code=404,
            detail="Workspace AI snapshot not found or not in draft status.",
        ) from exc
