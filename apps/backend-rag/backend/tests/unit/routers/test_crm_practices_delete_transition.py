"""DELETE /api/crm/practices/{id} obeys the same status rule as PATCH.

A delete is a soft delete to 'cancelled', so the state machine must judge it
exactly like update_practice does: completed -> cancelled is admin-only and
answers with the same 400 text, every other open status may still be cancelled
by its owner, and deleting an already-cancelled practice is a no-op success.
"""

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from backend.services.crm.practice_state_machine import (
    InvalidTransitionError,
    validate_transition,
)

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def admin_user() -> dict[str, Any]:
    return {
        "id": "admin-uuid-1",
        "email": "zero@balizero.com",
        "role": "admin",
        "full_name": "Admin User",
    }


@pytest.fixture
def team_user() -> dict[str, Any]:
    return {
        "id": "team-uuid-2",
        "email": "team@balizero.com",
        "role": "team",
        "full_name": "Team User",
    }


def _run_patches(is_admin: bool):
    return (
        patch("backend.app.routers.crm_practices.is_crm_admin", return_value=is_admin),
        patch("backend.app.routers.crm_practices.invalidate_cache", new=AsyncMock()),
    )


async def _call_delete(mock_db_pool, practice_id: int, current_user: dict) -> Any:
    from backend.app.routers.crm_practices import delete_practice

    return await delete_practice(
        request=MagicMock(),
        practice_id=practice_id,
        db_pool=mock_db_pool,
        current_user=current_user,
    )


def _activity_inserts(mock_db_conn) -> list[Any]:
    return [
        call for call in mock_db_conn.execute.await_args_list if "activity_log" in str(call.args[0])
    ]


# ---------------------------------------------------------------------------
# The rule: completed -> cancelled is admin-only, on DELETE as on PATCH
# ---------------------------------------------------------------------------


class TestDeleteCompletedPracticeFollowsTheStateMachine:
    @pytest.mark.asyncio
    async def test_non_admin_owner_of_completed_gets_400_and_nothing_is_written(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, team_user: dict
    ) -> None:
        mock_db_conn.fetchrow = AsyncMock(
            side_effect=[
                {"created_by": "team@balizero.com", "assigned_to": None, "status": "completed"},
                {"id": 1},
            ]
        )
        mock_db_conn.execute = AsyncMock(return_value=None)

        p1, p2 = _run_patches(is_admin=False)
        with p1, p2:
            with pytest.raises(HTTPException) as exc_info:
                await _call_delete(mock_db_pool, 1, team_user)

        assert exc_info.value.status_code == 400
        assert exc_info.value.detail.startswith("Invalid status transition: ")
        assert "Admin-only" in exc_info.value.detail
        # The locked read happened, the UPDATE never did, no activity row was inserted.
        assert mock_db_conn.fetchrow.await_count == 1
        assert _activity_inserts(mock_db_conn) == []

    @pytest.mark.asyncio
    async def test_admin_of_completed_gets_200_and_the_update_runs(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        mock_db_conn.fetchrow = AsyncMock(
            side_effect=[
                {"created_by": "someone", "assigned_to": "someone", "status": "completed"},
                {"id": 1},
            ]
        )
        mock_db_conn.execute = AsyncMock(return_value=None)

        p1, p2 = _run_patches(is_admin=True)
        with p1, p2:
            result = await _call_delete(mock_db_pool, 1, admin_user)

        assert result["success"] is True
        assert mock_db_conn.fetchrow.await_count == 2
        assert len(_activity_inserts(mock_db_conn)) == 1

    @pytest.mark.asyncio
    async def test_the_400_detail_is_the_one_update_practice_gives(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, team_user: dict
    ) -> None:
        mock_db_conn.fetchrow = AsyncMock(
            side_effect=[
                {"created_by": "team@balizero.com", "assigned_to": None, "status": "completed"},
            ]
        )
        mock_db_conn.execute = AsyncMock(return_value=None)

        with pytest.raises(InvalidTransitionError) as raised:
            validate_transition("completed", "cancelled", team_user)
        expected_detail = f"Invalid status transition: {raised.value}"

        p1, p2 = _run_patches(is_admin=False)
        with p1, p2:
            with pytest.raises(HTTPException) as exc_info:
                await _call_delete(mock_db_pool, 1, team_user)

        assert exc_info.value.status_code == 400
        assert exc_info.value.detail == expected_detail


# ---------------------------------------------------------------------------
# The daily flow is kept: an owner cancels an open practice
# ---------------------------------------------------------------------------


class TestDeleteOpenPracticeStillWorksForTheOwner:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "status", ["inquiry", "waiting_documents", "sending_invoice", "on_process"]
    )
    async def test_non_admin_owner_cancels(
        self,
        mock_db_pool: MagicMock,
        mock_db_conn: AsyncMock,
        team_user: dict,
        status: str,
    ) -> None:
        mock_db_conn.fetchrow = AsyncMock(
            side_effect=[
                {"created_by": "team@balizero.com", "assigned_to": None, "status": status},
                {"id": 1},
            ]
        )
        mock_db_conn.execute = AsyncMock(return_value=None)

        p1, p2 = _run_patches(is_admin=False)
        with p1, p2:
            result = await _call_delete(mock_db_pool, 1, team_user)

        assert result["success"] is True
        assert mock_db_conn.fetchrow.await_count == 2
        assert len(_activity_inserts(mock_db_conn)) == 1


# ---------------------------------------------------------------------------
# Idempotence: an already-cancelled practice stays cancelled, with no writes
# ---------------------------------------------------------------------------


class TestDeleteAlreadyCancelledIsANoOp:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("is_admin", [True, False])
    async def test_returns_success_and_writes_nothing(
        self,
        mock_db_pool: MagicMock,
        mock_db_conn: AsyncMock,
        team_user: dict,
        admin_user: dict,
        is_admin: bool,
    ) -> None:
        owner = admin_user if is_admin else team_user
        created_by = "someone" if is_admin else "team@balizero.com"
        mock_db_conn.fetchrow = AsyncMock(
            side_effect=[
                {"created_by": created_by, "assigned_to": created_by, "status": "cancelled"},
                {"id": 1},
            ]
        )
        mock_db_conn.execute = AsyncMock(return_value=None)

        p1, p2 = _run_patches(is_admin=is_admin)
        with p1, p2:
            result = await _call_delete(mock_db_pool, 1, owner)

        assert result == {"success": True, "message": "Practice marked as cancelled"}
        # No UPDATE (only the locked read) and no activity row.
        assert mock_db_conn.fetchrow.await_count == 1
        assert _activity_inserts(mock_db_conn) == []


# ---------------------------------------------------------------------------
# The untouched checks still stand
# ---------------------------------------------------------------------------


class TestDeleteOwnershipAndExistenceAreUnchanged:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("status", ["inquiry", "on_process", "completed"])
    async def test_non_admin_who_is_not_owner_nor_assignee_gets_403(
        self,
        mock_db_pool: MagicMock,
        mock_db_conn: AsyncMock,
        team_user: dict,
        status: str,
    ) -> None:
        mock_db_conn.fetchrow = AsyncMock(
            return_value={"created_by": "other@balizero.com", "assigned_to": None, "status": status}
        )
        mock_db_conn.execute = AsyncMock(return_value=None)

        with patch("backend.app.routers.crm_practices.is_crm_admin", return_value=False):
            with pytest.raises(HTTPException) as exc_info:
                await _call_delete(mock_db_pool, 1, team_user)

        assert exc_info.value.status_code == 403
        assert exc_info.value.detail == "You don't have permission to delete this practice"
        assert mock_db_conn.fetchrow.await_count == 1

    @pytest.mark.asyncio
    async def test_missing_practice_gets_404(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        mock_db_conn.fetchrow = AsyncMock(return_value=None)

        with patch("backend.app.routers.crm_practices.is_crm_admin", return_value=True):
            with pytest.raises(HTTPException) as exc_info:
                await _call_delete(mock_db_pool, 999, admin_user)

        assert exc_info.value.status_code == 404
