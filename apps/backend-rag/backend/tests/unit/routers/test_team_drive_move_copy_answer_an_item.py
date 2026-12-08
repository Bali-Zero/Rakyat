"""A move or copy that Drive completed builds the response instead of a 500.

DriveOperationsManager.move_file and copy_file used to hand Drive's raw JSON
(no "type") to the router, which builds FileItem(**result) and requires it.
They now return the normalised item. Driven on the real route functions.
"""

from __future__ import annotations

from typing import Any

import pytest

import backend.app.routers.team_drive as team_drive
from backend.app.routers.team_drive import (
    CopyRequest,
    MoveRequest,
    copy_file,
    move_file,
)

USER = {"email": "member@example.com", "role": "Consultant"}


class _Drive:
    def __init__(self, item: dict[str, Any]) -> None:
        self.item = item

    async def move_file(self, **kwargs: Any) -> dict[str, Any]:
        return dict(self.item)

    async def copy_file(self, **kwargs: Any) -> dict[str, Any]:
        return dict(self.item)


@pytest.fixture(autouse=True)
def _allowed(monkeypatch):
    async def _wildcard(_email: str, _pool: Any, **_kw: Any) -> tuple[list[str], bool]:
        return [], True

    async def _noop(*_a: Any, **_k: Any) -> None:
        return None

    monkeypatch.setattr(team_drive, "get_user_allowed_folders", _wildcard)
    monkeypatch.setattr(team_drive, "invalidate_cache", _noop)


@pytest.mark.asyncio
async def test_copy_returning_a_normalised_item_builds_the_response() -> None:
    drive = _Drive(
        {"id": "C1", "name": "b.pdf", "mimeType": "application/pdf", "type": "file", "size": 0}
    )
    out = await copy_file(
        file_id="F1", request=CopyRequest(), current_user=USER, drive=drive, pool=object()
    )
    assert out.success is True and out.file.id == "C1" and out.file.type == "file"


@pytest.mark.asyncio
async def test_move_returning_a_normalised_item_builds_the_response() -> None:
    drive = _Drive(
        {"id": "F1", "name": "a.pdf", "mimeType": "application/pdf", "type": "file", "size": 12}
    )
    out = await move_file(
        file_id="F1",
        request=MoveRequest(new_parent_id="NEW"),
        current_user=USER,
        drive=drive,
        pool=object(),
    )
    assert out.success is True and out.file.size == 12 and out.file.type == "file"
