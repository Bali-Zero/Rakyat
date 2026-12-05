"""Regression test for the live 500 on GET /api/drive/files.

Root cause (verified on disk, 2026-07-08):
`backend.app.routers.team_drive.list_files` called
`drive.list_files(folder_id=..., page_size=..., page_token=..., query=q)` but
`TeamDriveService.list_files` (backend/services/integrations/team_drive_service.py)
only accepts `q`, not `query`, and requires `user_email` (no default). Any request
to GET /api/drive/files raised:

    TeamDriveService.list_files() got an unexpected keyword argument 'query'

This test drives the real router handler function directly (no live DB/network)
with a fake `TeamDriveService.list_files` that mimics the REAL signature
(`user_email`, `folder_id`, `q`, `page_size`, `page_token` — no `query` kwarg) and
raises `TypeError` on any unexpected kwarg, exactly like the real method would.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock

import pytest

from backend.app.routers.team_drive import list_files


class RealSignatureDrive:
    """Stand-in for TeamDriveService.list_files with the REAL parameter names.

    Raises TypeError on any kwarg that isn't one of the real ones, so a
    regression (e.g. passing `query=` again) fails loudly just like prod.
    """

    def __init__(self) -> None:
        self.received_kwargs: dict[str, Any] | None = None

    async def list_files(
        self,
        user_email: str,
        folder_id: str | None = None,
        q: str | None = None,
        page_size: int = 50,
        page_token: str | None = None,
    ) -> dict[str, Any]:
        self.received_kwargs = {
            "user_email": user_email,
            "folder_id": folder_id,
            "q": q,
            "page_size": page_size,
            "page_token": page_token,
        }
        return {"files": [], "next_page_token": None}


@pytest.mark.asyncio
async def test_list_files_endpoint_calls_drive_with_q_not_query() -> None:
    """Guilt: the OLD call site (`query=q`) would blow up RealSignatureDrive
    with TypeError, reproducing the live prod 500. The FIXED call site must
    reach RealSignatureDrive.list_files successfully.
    """
    drive = RealSignatureDrive()
    current_user = {"email": "team@balizero.com", "role": "admin"}

    result = await list_files(
        current_user=current_user,
        drive=drive,
        pool=AsyncMock(),
        folder_id=None,
        page_size=50,
        page_token=None,
        q="report",
    )

    assert result.files == []
    assert drive.received_kwargs is not None
    assert drive.received_kwargs["q"] == "report"
    assert drive.received_kwargs["user_email"] == "team@balizero.com"
    # Innocence: no leftover 'query' kwarg anywhere in what was captured.
    assert "query" not in drive.received_kwargs


@pytest.mark.asyncio
async def test_list_files_endpoint_reproduces_bug_with_old_call_shape() -> None:
    """Innocence-of-the-detector: prove RealSignatureDrive actually raises
    TypeError on the OLD (buggy) call shape, so test #1 passing is meaningful
    evidence of the fix and not a tautology.
    """
    drive = RealSignatureDrive()

    with pytest.raises(TypeError, match="query"):
        await drive.list_files(  # type: ignore[call-arg]
            user_email="team@balizero.com",
            folder_id=None,
            page_size=50,
            page_token=None,
            query="report",  # the bug: real method has no 'query' param
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["member", "admin"])
async def test_list_files_endpoint_refuses_q_inside_a_folder_before_asking_drive(role) -> None:
    """A listing that carries `q` is not widened to Shared Drives, so inside a
    folder that lives in one it would answer "no files": the route answers 400
    instead of an empty folder."""
    from fastapi import HTTPException

    drive = RealSignatureDrive()

    with pytest.raises(HTTPException) as refused:
        await list_files(
            current_user={"email": "team-member", "role": role},
            drive=drive,
            pool=AsyncMock(),
            folder_id="FOLDER_123",
            page_size=50,
            page_token=None,
            q="name contains 'report'",
        )

    assert refused.value.status_code == 400
    assert "folder_id" in refused.value.detail
    assert drive.received_kwargs is None


@pytest.mark.asyncio
async def test_list_files_endpoint_lists_a_folder_when_q_is_empty() -> None:
    drive = RealSignatureDrive()

    await list_files(
        current_user={"email": "team-member", "role": "admin"},
        drive=drive,
        pool=AsyncMock(),
        folder_id="FOLDER_123",
        page_size=50,
        page_token=None,
        q="",
    )

    assert drive.received_kwargs is not None
    assert drive.received_kwargs["folder_id"] == "FOLDER_123"


@pytest.mark.asyncio
async def test_list_files_endpoint_refuses_a_q_of_spaces_inside_a_folder() -> None:
    """A `q` of spaces is still a `q`: the listing would not be widened for it
    either, so the route refuses it like any other."""
    from fastapi import HTTPException

    drive = RealSignatureDrive()

    with pytest.raises(HTTPException) as refused:
        await list_files(
            current_user={"email": "team-member", "role": "member"},
            drive=drive,
            pool=AsyncMock(),
            folder_id="FOLDER_123",
            page_size=50,
            page_token=None,
            q="   ",
        )

    assert refused.value.status_code == 400
    assert "folder_id" in refused.value.detail
    assert drive.received_kwargs is None


@pytest.mark.asyncio
async def test_list_files_endpoint_takes_q_when_the_folder_id_is_empty() -> None:
    """An empty `folder_id` names no folder: the request is the listing with
    `q` alone, and reaches Drive as one."""
    drive = RealSignatureDrive()

    await list_files(
        current_user={"email": "team-member", "role": "admin"},
        drive=drive,
        pool=AsyncMock(),
        folder_id="",
        page_size=50,
        page_token=None,
        q="report",
    )

    assert drive.received_kwargs is not None
    assert drive.received_kwargs["folder_id"] == ""
    assert drive.received_kwargs["q"] == "report"


@pytest.mark.asyncio
async def test_list_files_endpoint_lists_a_folder_when_q_is_omitted() -> None:
    """The usual request: a folder and no `q` at all."""
    drive = RealSignatureDrive()

    await list_files(
        current_user={"email": "team-member", "role": "admin"},
        drive=drive,
        pool=AsyncMock(),
        folder_id="FOLDER_123",
        page_size=50,
        page_token=None,
        q=None,
    )

    assert drive.received_kwargs is not None
    assert drive.received_kwargs["folder_id"] == "FOLDER_123"
    assert drive.received_kwargs["q"] is None


@pytest.mark.asyncio
async def test_list_files_endpoint_refuses_q_with_a_folder_id_of_spaces() -> None:
    """A `folder_id` of spaces is not an empty one: with a `q` it is the pair
    the route refuses."""
    from fastapi import HTTPException

    drive = RealSignatureDrive()

    with pytest.raises(HTTPException) as refused:
        await list_files(
            current_user={"email": "team-member", "role": "member"},
            drive=drive,
            pool=AsyncMock(),
            folder_id="   ",
            page_size=50,
            page_token=None,
            q="report",
        )

    assert refused.value.status_code == 400
    assert drive.received_kwargs is None
