"""DriveAuthManager._get_service_account_token mints the token off the event loop.

credentials.refresh() is a blocking HTTP call to Google's token endpoint. Run
on the event loop, it stalled every other request of the worker while it
waited; it is reached by /api/drive/status and /api/admin/drive/test-list-files
whenever the "system" OAuth row is missing or cannot be refreshed.
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import pytest

from backend.services.integrations.drive import drive_auth


class _FakeCredentials:
    def __init__(self, on_refresh: Callable[[], None]) -> None:
        self.token: str | None = None
        self._on_refresh = on_refresh

    def refresh(self, request: Any) -> None:
        self._on_refresh()
        self.token = "minted-token"


def _install(monkeypatch: pytest.MonkeyPatch, on_refresh: Callable[[], None]) -> None:
    monkeypatch.setenv("GOOGLE_SERVICE_ACCOUNT_JSON", '{"type": "service_account"}')
    monkeypatch.setattr(
        drive_auth,
        "service_account",
        SimpleNamespace(
            Credentials=SimpleNamespace(
                from_service_account_info=lambda info, scopes: _FakeCredentials(on_refresh),
            ),
        ),
    )
    monkeypatch.setattr(drive_auth, "GoogleAuthRequest", lambda: object())


def _manager() -> drive_auth.DriveAuthManager:
    return drive_auth.DriveAuthManager(db_pool=None, http_client=None)


@pytest.mark.asyncio
async def test_the_refresh_runs_outside_the_event_loop_thread(monkeypatch) -> None:
    loop_thread = threading.get_ident()
    refresh_threads: list[int] = []
    _install(monkeypatch, lambda: refresh_threads.append(threading.get_ident()))

    assert await _manager()._get_service_account_token() == "minted-token"

    assert len(refresh_threads) == 1
    assert refresh_threads[0] != loop_thread


@pytest.mark.asyncio
async def test_the_loop_serves_another_request_while_the_refresh_waits(monkeypatch) -> None:
    """The refresh waits for a coroutine of the same loop: on the loop it
    would wait in vain, and the token would be lost to the timeout."""
    served = threading.Event()

    def _refresh_waits_for_the_loop() -> None:
        if not served.wait(timeout=2):
            raise RuntimeError("the event loop was blocked during the refresh")

    _install(monkeypatch, _refresh_waits_for_the_loop)

    async def _another_request() -> None:
        served.set()

    token, _ = await asyncio.gather(
        _manager()._get_service_account_token(),
        _another_request(),
    )
    assert token == "minted-token"


@pytest.mark.asyncio
async def test_a_failed_refresh_still_answers_none(monkeypatch) -> None:
    def _token_endpoint_down() -> None:
        raise RuntimeError("token endpoint down")

    _install(monkeypatch, _token_endpoint_down)

    assert await _manager()._get_service_account_token() is None
