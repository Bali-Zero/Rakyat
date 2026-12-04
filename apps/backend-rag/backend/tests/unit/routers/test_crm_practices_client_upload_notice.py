from unittest.mock import AsyncMock

import pytest
from fastapi import BackgroundTasks

from backend.app.routers import crm_practices as route


class Conn:
    def __init__(self, client):
        self.client = client
        self.calls = 0

    async def fetchrow(self, *args):
        self.calls += 1
        if self.calls == 1:
            return {
                "client_id": 3,
                "document_type": "other",
                "practice_created_by": None,
                "practice_assigned_to": None,
            }
        return {"id": 3} if self.client else None

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass


class Pool:
    def __init__(self, client):
        self.conn = Conn(client)

    def acquire(self):
        return self.conn


@pytest.mark.asyncio
@pytest.mark.parametrize("client", [True, False])
async def test_upload_schedules_only_client(monkeypatch, client):
    pool = Pool(client)
    tasks = BackgroundTasks()
    monkeypatch.setattr(route, "upload_document_base64", AsyncMock(return_value={"document_id": 8}))
    monkeypatch.setattr(route, "mark_required_slot_uploaded", AsyncMock())
    monkeypatch.setattr(route, "invalidate_cache", AsyncMock())
    monkeypatch.setattr(route, "require_visible_process", AsyncMock())
    user = {"email": "zz@example.test", "role": "client" if client else "admin"}
    result = await route.upload_client_document(
        practice_id=5,
        request=route.ClientDocumentUploadRequest(
            required_doc_id=9, file="data", file_name="zz.txt"
        ),
        current_user=user,
        db_pool=pool,
        background_tasks=tasks,
    )
    assert result == {
        "success": True,
        "document_id": 8,
        "message": "Document uploaded successfully",
    }
    assert len(tasks.tasks) == int(client)
    if client:
        task = tasks.tasks[0]
        assert task.func is route.notify_consultant_of_client_upload
        assert task.args == (pool,)
        assert task.kwargs == {"practice_id": 5, "slot_id": 9}
