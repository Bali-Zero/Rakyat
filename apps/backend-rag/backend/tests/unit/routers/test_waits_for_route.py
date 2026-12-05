"""The staff wait read uses the same owners for both visibility and the service."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from backend.app.routers import crm_practices as module


@pytest.mark.asyncio
async def test_waits_for_uses_one_scope(monkeypatch):
    conn = MagicMock()
    pool = MagicMock()
    pool.acquire.return_value.__aenter__.return_value = conn
    owners = ["zz.staff@example.test"]
    assignees = AsyncMock(return_value=owners)
    visible = AsyncMock()
    read = AsyncMock(return_value={"available": True, "slots": []})
    monkeypatch.setattr(module, "process_assignees", assignees)
    monkeypatch.setattr(module, "require_visible_process", visible)
    monkeypatch.setattr(module, "waits_for_practice", read)
    user = {"email": "zz.staff@example.test"}
    assert await module.get_waits_for(7, user, pool) == {"available": True, "slots": []}
    assignees.assert_awaited_once_with(conn, user)
    visible.assert_awaited_once_with(conn, 7, user, owners=owners)
    read.assert_awaited_once_with(conn, 7, owners)


@pytest.mark.asyncio
async def test_missing_waits_for_is_404(monkeypatch):
    pool = MagicMock()
    pool.acquire.return_value.__aenter__.return_value = MagicMock()
    monkeypatch.setattr(module, "process_assignees", AsyncMock(return_value=None))
    monkeypatch.setattr(module, "require_visible_process", AsyncMock())
    monkeypatch.setattr(module, "waits_for_practice", AsyncMock(return_value=None))
    with pytest.raises(HTTPException) as error:
        await module.get_waits_for(7, {}, pool)
    assert error.value.status_code == 404


@pytest.mark.asyncio
async def test_a_failed_read_names_nothing(monkeypatch, caplog):
    pool = MagicMock()
    pool.acquire.return_value.__aenter__.return_value = MagicMock()
    monkeypatch.setattr(module, "process_assignees", AsyncMock(return_value=None))
    monkeypatch.setattr(module, "require_visible_process", AsyncMock())
    failing = AsyncMock(side_effect=RuntimeError("zz.secret@example.test"))
    monkeypatch.setattr(module, "waits_for_practice", failing)
    with caplog.at_level("ERROR"), pytest.raises(HTTPException) as error:
        await module.get_waits_for(7, {}, pool)
    assert error.value.status_code == 500
    assert "zz.secret" not in str(error.value.detail)
    assert "Failed to read waiting practices: RuntimeError" in caplog.text
    assert "zz.secret" not in caplog.text
