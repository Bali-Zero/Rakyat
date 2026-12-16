"""GET /api/admin/drive/test-list-files lists with the real TeamDriveService signature."""

from __future__ import annotations

import inspect
from types import SimpleNamespace

import pytest

import backend.app.routers.admin_drive_setup as setup_router
from backend.services.integrations import team_drive_service as tds

ADMIN = {"email": "admin@example.test", "role": "admin"}
REAL = tds.TeamDriveService


class _FakeDrive:
    """Binds every call to the real TeamDriveService signature, so a call the
    real class would refuse with TypeError is refused here too."""

    made: list[_FakeDrive] = []

    def __init__(self, *args, **kwargs):
        inspect.signature(REAL.__init__).bind(self, *args, **kwargs)
        self.calls: list[dict] = []
        self.closed = False
        _FakeDrive.made.append(self)

    async def list_files(self, *args, **kwargs):
        inspect.signature(REAL.list_files).bind(self, *args, **kwargs)
        self.calls.append(kwargs)
        return {"files": [{"id": "f1", "name": "a.pdf", "mimeType": "application/pdf"}]}

    async def close(self):
        self.closed = True


def _request(pool):
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(db_pool=pool)))


@pytest.fixture(autouse=True)
def _fake(monkeypatch):
    _FakeDrive.made = []
    monkeypatch.setattr(tds, "TeamDriveService", _FakeDrive)


@pytest.mark.asyncio
async def test_lists_five_files_as_system_and_closes_its_client():
    pool = object()

    res = await setup_router.test_list_files(request=_request(pool), current_user=ADMIN)

    assert res["status"] == "success", res
    assert res["mode"] == "system"
    assert res["file_count"] == 1
    assert res["files"] == [{"name": "a.pdf", "type": "application/pdf", "id": "f1"}]
    [drive] = _FakeDrive.made
    assert drive.calls == [{"user_email": "system", "page_size": 5}]
    assert drive.closed


@pytest.mark.asyncio
async def test_without_a_database_pool_no_service_is_built():
    res = await setup_router.test_list_files(request=_request(None), current_user=ADMIN)

    assert res == {"status": "error", "message": "Database pool not available"}
    assert _FakeDrive.made == []


@pytest.mark.asyncio
async def test_the_client_is_closed_when_the_listing_fails(monkeypatch):
    async def boom(self, *args, **kwargs):
        raise RuntimeError("drive down")

    monkeypatch.setattr(_FakeDrive, "list_files", boom)

    res = await setup_router.test_list_files(request=_request(object()), current_user=ADMIN)

    assert res == {"status": "error", "message": "drive down"}
    assert _FakeDrive.made[0].closed
