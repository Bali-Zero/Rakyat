from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException


@pytest.mark.asyncio
async def test_get_evidence_dossiers_returns_service_result() -> None:
    from backend.app.routers.crm_intelligence import get_evidence_dossiers
    from backend.services.crm.tax_company_pilot import TaxCompanyPilotMap
    from backend.tests.unit.services.crm.pilot_payload import synthetic_payload

    pilot = TaxCompanyPilotMap.model_validate(synthetic_payload())

    with patch(
        "backend.app.routers.crm_intelligence.build_evidence_dossiers",
        new=AsyncMock(return_value=[pilot]),
    ) as build:
        result = await get_evidence_dossiers(
            company=["example"],
            limit=5,
            pool=MagicMock(),
            _current_user={"email": "team@balizero.com", "role": "team"},
        )

    assert result == [pilot]
    build.assert_awaited_once()
    assert build.await_args.kwargs["current_user"] == {
        "email": "team@balizero.com",
        "role": "team",
    }
    assert build.await_args.kwargs["companies"] == ["example"]
    assert build.await_args.kwargs["limit"] == 5


def test_evidence_dossiers_dependency_rejects_client_role() -> None:
    from backend.app.dependencies import require_team_member

    with pytest.raises(HTTPException) as exc:
        require_team_member({"email": "client@example.com", "role": "client"})

    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_create_workspace_ai_snapshot_draft_uses_team_actor() -> None:
    from backend.app.routers.crm_intelligence import create_workspace_ai_snapshot_draft
    from backend.services.crm.tax_company_pilot import TaxCompanyPilotWorkspaceAiFact
    from backend.services.crm.workspace_ai_snapshots import (
        WorkspaceAiSnapshotCreate,
        WorkspaceAiSnapshotResponse,
    )

    payload = WorkspaceAiSnapshotCreate(
        company_id=7,
        company_name="EXAMPLE TRADING PT",
        provider="notebooklm",
        facts=[
            TaxCompanyPilotWorkspaceAiFact(
                category="identity",
                label="Company profile",
                detail="Approved fact only.",
                source_file_ids=["drive_file_profile"],
                confidence="confirmed",
            )
        ],
    )
    response = WorkspaceAiSnapshotResponse(
        id="snapshot-1",
        company_id=7,
        client_id=None,
        company_name="EXAMPLE TRADING PT",
        provider="notebooklm",
        facts=payload.facts,
        status="draft",
        created_by="team@balizero.com",
        created_at="2026-05-12T15:45:00+00:00",
    )

    with patch(
        "backend.app.routers.crm_intelligence.create_workspace_ai_snapshot",
        new=AsyncMock(return_value=response),
    ) as create_snapshot:
        result = await create_workspace_ai_snapshot_draft(
            payload,
            pool=MagicMock(),
            current_user={"email": "team@balizero.com", "role": "team"},
        )

    assert result == response
    create_snapshot.assert_awaited_once()
    assert create_snapshot.await_args.kwargs["created_by"] == "team@balizero.com"


@pytest.mark.asyncio
async def test_review_workspace_ai_snapshots_returns_draft_queue() -> None:
    from backend.app.routers.crm_intelligence import review_workspace_ai_snapshots
    from backend.services.crm.workspace_ai_snapshots import WorkspaceAiSnapshotResponse

    response = WorkspaceAiSnapshotResponse(
        id="snapshot-draft",
        company_id=7,
        client_id=None,
        company_name="EXAMPLE TRADING PT",
        provider="gemini",
        facts=[],
        status="draft",
        created_by="crm-drive-autowatcher",
        created_at="2026-05-12T15:45:00+00:00",
    )

    with patch(
        "backend.app.routers.crm_intelligence.fetch_workspace_ai_review_queue",
        new=AsyncMock(return_value=[response]),
    ) as fetch_queue:
        result = await review_workspace_ai_snapshots(
            status="draft",
            limit=25,
            pool=MagicMock(),
            _current_user={"email": "team@balizero.com", "role": "team"},
        )

    assert result == [response]
    fetch_queue.assert_awaited_once()
    assert fetch_queue.await_args.kwargs["status"] == "draft"
    assert fetch_queue.await_args.kwargs["limit"] == 25


@pytest.mark.asyncio
async def test_approve_workspace_ai_snapshot_uses_team_actor() -> None:
    from backend.app.routers.crm_intelligence import approve_workspace_ai_snapshot_draft
    from backend.services.crm.workspace_ai_snapshots import WorkspaceAiSnapshotResponse

    response = WorkspaceAiSnapshotResponse(
        id="snapshot-1",
        company_id=7,
        client_id=None,
        company_name="EXAMPLE TRADING PT",
        provider="gemini",
        facts=[],
        status="approved",
        created_by="crm-drive-autowatcher",
        approved_by="team@balizero.com",
        approved_at="2026-05-13T15:45:00+00:00",
        created_at="2026-05-12T15:45:00+00:00",
    )

    with patch(
        "backend.app.routers.crm_intelligence.approve_workspace_ai_snapshot",
        new=AsyncMock(return_value=response),
    ) as approve_snapshot:
        result = await approve_workspace_ai_snapshot_draft(
            "snapshot-1",
            pool=MagicMock(),
            current_user={"email": "team@balizero.com", "role": "team"},
        )

    assert result == response
    approve_snapshot.assert_awaited_once()
    assert approve_snapshot.await_args.kwargs["snapshot_id"] == "snapshot-1"
    assert approve_snapshot.await_args.kwargs["approved_by"] == "team@balizero.com"


@pytest.mark.asyncio
async def test_auto_approve_workspace_ai_snapshots_uses_policy_service() -> None:
    from backend.app.routers.crm_intelligence import (
        WorkspaceAiAutoApproveRequest,
        auto_approve_workspace_ai_snapshot_drafts,
    )
    from backend.services.crm.workspace_ai_snapshots import (
        AUTO_APPROVE_POLICY_VERSION,
        WorkspaceAiAutoApproveResult,
    )

    response = WorkspaceAiAutoApproveResult(
        dry_run=False,
        evaluated=2,
        eligible_count=1,
        blocked_count=1,
        approved_count=1,
        decisions=[],
    )

    with patch(
        "backend.app.routers.crm_intelligence.auto_approve_workspace_ai_snapshots",
        new=AsyncMock(return_value=response),
    ) as auto_approve:
        result = await auto_approve_workspace_ai_snapshot_drafts(
            WorkspaceAiAutoApproveRequest(dry_run=False, limit=10),
            pool=MagicMock(),
            _current_user={"email": "team@balizero.com", "role": "team"},
        )

    assert result == response
    assert result.policy_version == AUTO_APPROVE_POLICY_VERSION
    auto_approve.assert_awaited_once()
    assert auto_approve.await_args.kwargs["dry_run"] is False
    assert auto_approve.await_args.kwargs["limit"] == 10
