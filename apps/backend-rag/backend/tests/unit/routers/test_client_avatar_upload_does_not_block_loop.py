"""The avatar upload talks to the object store off the event loop.

A slow object store used to freeze the whole worker (health checks, webhooks, every other
request) because the blocking put ran inside the handler. Only the object store and the pool are
faked here; the access check and the handler are the real ones.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import threading
import traceback
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException, UploadFile

import backend.app.routers.crm_clients as clients_module
import backend.app.utils.crm_utils as crm_utils
import backend.services.canva_renderer_v2._tigris as tigris
from backend.app.routers.crm_clients import upload_client_avatar

_OWNER = {"email": "owner.one@example.test", "role": "consultant"}
_CLIENT = 900001
_BYTES = b"\x89PNG\r\n\x1a\nsynthetic"


class _Acquired:
    def __init__(self, conn: Any) -> None:
        self._conn = conn

    async def __aenter__(self) -> Any:
        return self._conn

    async def __aexit__(self, *_: object) -> None:
        return None


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    fake = MagicMock()
    fake.put_object = MagicMock(return_value={})
    monkeypatch.setattr(tigris, "get_s3_client", lambda: fake)
    monkeypatch.setattr(tigris, "BUCKET", "test-bucket")
    monkeypatch.setattr(tigris, "PUBLIC_HOST", "test-bucket.example.test")
    return fake


@pytest.fixture
def conn(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    made = AsyncMock()
    made.fetchrow = AsyncMock(
        return_value={"id": _CLIENT, "assigned_to": _OWNER["email"], "created_by": None}
    )
    made.execute = AsyncMock(return_value=None)
    monkeypatch.setattr(crm_utils, "ensure_client_pools_validated", AsyncMock())

    async def no_invalidation(*_: object, **__: object) -> None:
        return None

    monkeypatch.setattr(clients_module, "invalidate_cache", no_invalidation)
    return made


def _png() -> UploadFile:
    upload = UploadFile(filename="a.png", file=io.BytesIO(_BYTES))
    object.__setattr__(upload, "headers", {"content-type": "image/png"})
    return upload


async def _upload(conn: AsyncMock) -> dict[str, Any]:
    pool = MagicMock()
    pool.acquire = MagicMock(return_value=_Acquired(conn))
    return await upload_client_avatar(
        client_id=_CLIENT, file=_png(), db_pool=pool, current_user=_OWNER
    )


@pytest.mark.asyncio
async def test_a_slow_object_store_does_not_stall_the_event_loop(
    conn: AsyncMock, store: MagicMock
) -> None:
    # A handshake, not a clock: the fake store announces that the upload has started and then
    # waits to be released by a coroutine that runs on the event loop beside the request. If the
    # upload holds the loop nobody can release it, the wait ends by its safety limit and the
    # record says False. In a thread the release comes at once, whatever the speed of the host.
    started = threading.Event()
    released = threading.Event()
    seen: list[bool] = []

    def slow_put(**_: object) -> dict[str, Any]:
        started.set()
        seen.append(released.wait(timeout=5))
        return {}

    store.put_object = MagicMock(side_effect=slow_put)

    async def releaser() -> None:
        while not started.is_set():
            await asyncio.sleep(0)
        released.set()

    release_task = asyncio.create_task(releaser())
    try:
        result = await _upload(conn)
    finally:
        released.set()
        release_task.cancel()

    assert result["success"] is True
    assert seen == [True], "the event loop was held while the object store was being written"


@pytest.mark.asyncio
async def test_a_failing_object_store_still_gives_502_and_writes_nothing(
    conn: AsyncMock, store: MagicMock
) -> None:
    store.put_object = MagicMock(side_effect=RuntimeError("down: client-avatar/1/ab12cd34.png"))

    with pytest.raises(HTTPException) as failed:
        await _upload(conn)

    assert failed.value.status_code == 502
    assert failed.value.detail == "Avatar storage failed"
    # The error tracker records the whole chain of errors: the address of the photo is not in it.
    assert "ab12cd34" not in "".join(traceback.format_exception(failed.value))
    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_successful_upload_stores_once_under_the_content_addressed_key(
    conn: AsyncMock, store: MagicMock
) -> None:
    key = f"client-avatar/{_CLIENT}/{hashlib.sha256(_BYTES).hexdigest()[:8]}.png"

    result = await _upload(conn)

    assert result == {
        "success": True,
        "avatar_url": f"https://test-bucket.example.test/{key}",
    }
    store.put_object.assert_called_once_with(
        Bucket="test-bucket", Key=key, Body=_BYTES, ContentType="image/png", ACL="private"
    )
    conn.execute.assert_awaited_once()
