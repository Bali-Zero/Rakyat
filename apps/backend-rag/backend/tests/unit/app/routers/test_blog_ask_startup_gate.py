"""The blog widget keeps its own orchestrator, built from app.state on the first question.

A question that arrives while the rag worker is still starting must not build it from a
half-built app.state: the None retriever it would read is kept for the life of the process.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException

from backend.app.deps import orchestrator as orchestrator_deps
from backend.app.routers import blog_ask


@pytest.fixture(autouse=True)
def _reset_blog_singleton():
    blog_ask._blog_orchestrator = None
    yield
    blog_ask._blog_orchestrator = None


def _request(**state: Any) -> SimpleNamespace:
    values: dict[str, Any] = {
        "db_pool": None,
        "search_service": None,
        "startup_complete": False,
        "startup_failed": False,
    }
    values.update(state)
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(**values)))


@pytest.mark.asyncio
async def test_a_blog_question_during_startup_waits_for_the_search_service(monkeypatch) -> None:
    monkeypatch.setattr(orchestrator_deps, "_STARTUP_POLL_S", 0.01)
    request = _request()
    search_service = object()
    captured: list[dict[str, Any]] = []

    async def _finish_startup() -> None:
        await asyncio.sleep(0.03)
        request.app.state.search_service = search_service
        request.app.state.startup_complete = True

    def fake_create_agentic_rag(**kwargs: Any) -> MagicMock:
        captured.append(kwargs)
        return MagicMock()

    with patch.object(blog_ask, "create_agentic_rag", side_effect=fake_create_agentic_rag):
        startup = asyncio.create_task(_finish_startup())
        first, second = await asyncio.gather(
            blog_ask.get_blog_orchestrator(request),
            blog_ask.get_blog_orchestrator(request),
        )
        await startup

    assert len(captured) == 1
    assert captured[0]["retriever"] is search_service
    assert first is second is blog_ask._blog_orchestrator


@pytest.mark.asyncio
async def test_a_blog_question_is_refused_and_nothing_is_cached_while_startup_runs(
    monkeypatch,
) -> None:
    monkeypatch.setattr(orchestrator_deps, "_STARTUP_POLL_S", 0.01)
    monkeypatch.setattr(orchestrator_deps, "_STARTUP_WAIT_S", 0.03)

    with patch.object(blog_ask, "create_agentic_rag") as create:
        with pytest.raises(HTTPException) as refused:
            await blog_ask.get_blog_orchestrator(_request())

    assert refused.value.status_code == 503
    create.assert_not_called()
    assert blog_ask._blog_orchestrator is None


@pytest.mark.asyncio
async def test_a_blog_question_after_startup_builds_at_once(monkeypatch) -> None:
    monkeypatch.setattr(orchestrator_deps, "_STARTUP_WAIT_S", 60.0)
    search_service = object()
    request = _request(search_service=search_service, startup_complete=True)

    with patch.object(blog_ask, "create_agentic_rag", return_value=MagicMock()) as create:
        await asyncio.wait_for(blog_ask.get_blog_orchestrator(request), timeout=1.0)

    assert create.call_args.kwargs["retriever"] is search_service
