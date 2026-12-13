"""P7 (SPEC v2 D3): get_orchestrator() must read request.app.state.faq_cache and
thread it into create_agentic_rag() when lazily constructing the singleton.

Regression coverage: the request-scoped dependency previously ignored
app.state.faq_cache entirely, so any router depending on get_orchestrator()
never benefited from the FAQ cache even when it was healthy.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient

from backend.app.deps import orchestrator as orchestrator_deps


@pytest.fixture(autouse=True)
def _reset_singleton():
    orchestrator_deps._agentic_rag_orchestrator = None
    yield
    orchestrator_deps._agentic_rag_orchestrator = None


@pytest.mark.asyncio
async def test_get_orchestrator_passes_app_state_faq_cache_to_factory() -> None:
    sentinel_faq_cache = object()
    captured: dict[str, Any] = {}

    def fake_create_agentic_rag(**kwargs: Any) -> MagicMock:
        captured.update(kwargs)
        return MagicMock(core=None)

    request = SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(
                db_pool=None,
                search_service=None,
                specialized_router=None,
                surface_router=None,
                faq_cache=sentinel_faq_cache,
            ),
        ),
    )

    with patch(
        "backend.services.rag.agentic.create_agentic_rag",
        side_effect=fake_create_agentic_rag,
    ):
        await orchestrator_deps.get_orchestrator(request)

    assert captured.get("faq_cache") is sentinel_faq_cache


@pytest.mark.asyncio
async def test_get_orchestrator_defaults_faq_cache_to_none_when_absent() -> None:
    captured: dict[str, Any] = {}

    def fake_create_agentic_rag(**kwargs: Any) -> MagicMock:
        captured.update(kwargs)
        return MagicMock(core=None)

    # app.state without a faq_cache attribute at all (service not yet initialized)
    request = SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(
                db_pool=None,
                search_service=None,
                specialized_router=None,
                surface_router=None,
            ),
        ),
    )

    with patch(
        "backend.services.rag.agentic.create_agentic_rag",
        side_effect=fake_create_agentic_rag,
    ):
        await orchestrator_deps.get_orchestrator(request)

    assert captured.get("faq_cache") is None


@pytest.mark.asyncio
async def test_warm_orchestrator_builds_singleton_before_any_request() -> None:
    """PENDING-ARMS L345: warm_orchestrator(app) must construct the singleton
    from app.state alone (no Request), so it can run from the lifespan
    startup hook instead of lazily inside the first WhatsApp background job.
    """
    sentinel = MagicMock(core=None)
    app = SimpleNamespace(
        state=SimpleNamespace(
            db_pool=None,
            search_service=None,
            specialized_router=None,
            surface_router=None,
            faq_cache=None,
        ),
    )

    with patch(
        "backend.services.rag.agentic.create_agentic_rag",
        return_value=sentinel,
    ) as mock_create:
        result = await orchestrator_deps.warm_orchestrator(app)

    assert result is sentinel
    mock_create.assert_called_once()


@pytest.mark.asyncio
async def test_get_orchestrator_reuses_singleton_warmed_at_startup() -> None:
    """After warm_orchestrator(app) ran at startup, a later get_orchestrator(request)
    on the same app must reuse that singleton instead of constructing a second one.
    """
    sentinel = MagicMock(core=None)
    app = SimpleNamespace(
        state=SimpleNamespace(
            db_pool=None,
            search_service=None,
            specialized_router=None,
            surface_router=None,
            faq_cache=None,
        ),
    )
    request = SimpleNamespace(app=app)

    with patch(
        "backend.services.rag.agentic.create_agentic_rag",
        return_value=sentinel,
    ) as mock_create:
        await orchestrator_deps.warm_orchestrator(app)
        result = await orchestrator_deps.get_orchestrator(request)

    assert result is sentinel
    mock_create.assert_called_once()


def _starting_state(**overrides: Any) -> SimpleNamespace:
    """An app.state as the lifespan leaves it before the background start-up has run."""
    values: dict[str, Any] = {
        "db_pool": None,
        "search_service": None,
        "specialized_router": None,
        "surface_router": None,
        "faq_cache": None,
        "startup_complete": False,
        "startup_failed": False,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


@pytest.mark.asyncio
async def test_a_request_during_startup_waits_and_gets_the_search_service(monkeypatch) -> None:
    monkeypatch.setattr(orchestrator_deps, "_STARTUP_POLL_S", 0.01)
    captured: list[dict[str, Any]] = []
    search_service = object()
    state = _starting_state()

    async def _finish_startup() -> None:
        await asyncio.sleep(0.03)
        state.search_service = search_service
        state.startup_complete = True

    def fake_create_agentic_rag(**kwargs: Any) -> MagicMock:
        captured.append(kwargs)
        return MagicMock(core=None)

    with patch(
        "backend.services.rag.agentic.create_agentic_rag",
        side_effect=fake_create_agentic_rag,
    ):
        startup = asyncio.create_task(_finish_startup())
        orchestrator = await orchestrator_deps.get_orchestrator(
            SimpleNamespace(app=SimpleNamespace(state=state))
        )
        await startup

    assert len(captured) == 1
    assert captured[0]["retriever"] is search_service
    assert orchestrator_deps._agentic_rag_orchestrator is orchestrator


@pytest.mark.asyncio
async def test_a_request_is_refused_and_nothing_is_cached_when_startup_does_not_finish(
    monkeypatch,
) -> None:
    monkeypatch.setattr(orchestrator_deps, "_STARTUP_POLL_S", 0.01)
    monkeypatch.setattr(orchestrator_deps, "_STARTUP_WAIT_S", 0.03)
    request = SimpleNamespace(app=SimpleNamespace(state=_starting_state()))

    with patch("backend.services.rag.agentic.create_agentic_rag") as create:
        with pytest.raises(HTTPException) as refused:
            await orchestrator_deps.get_orchestrator(request)

    assert refused.value.status_code == 503
    assert refused.value.detail["service"] == "orchestrator"
    assert refused.value.detail["retry_after_seconds"] == 10
    create.assert_not_called()
    assert orchestrator_deps._agentic_rag_orchestrator is None


@pytest.mark.asyncio
async def test_a_failed_startup_does_not_hold_requests(monkeypatch) -> None:
    monkeypatch.setattr(orchestrator_deps, "_STARTUP_WAIT_S", 60.0)
    request = SimpleNamespace(app=SimpleNamespace(state=_starting_state(startup_failed=True)))

    with patch(
        "backend.services.rag.agentic.create_agentic_rag",
        return_value=MagicMock(core=None),
    ) as create:
        await asyncio.wait_for(orchestrator_deps.get_orchestrator(request), timeout=1.0)

    create.assert_called_once()


@pytest.mark.asyncio
async def test_a_built_singleton_is_served_without_waiting(monkeypatch) -> None:
    monkeypatch.setattr(orchestrator_deps, "_STARTUP_WAIT_S", 60.0)
    built = MagicMock(core=None)
    orchestrator_deps._agentic_rag_orchestrator = built
    request = SimpleNamespace(app=SimpleNamespace(state=_starting_state()))

    served = await asyncio.wait_for(orchestrator_deps.get_orchestrator(request), timeout=1.0)

    assert served is built


@pytest.mark.asyncio
async def test_warming_at_startup_is_not_held_by_the_gate(monkeypatch) -> None:
    monkeypatch.setattr(orchestrator_deps, "_STARTUP_WAIT_S", 60.0)
    search_service = object()
    app = SimpleNamespace(
        state=_starting_state(search_service=search_service, startup_complete=True)
    )
    captured: dict[str, Any] = {}

    def fake_create_agentic_rag(**kwargs: Any) -> MagicMock:
        captured.update(kwargs)
        return MagicMock(core=None)

    with patch(
        "backend.services.rag.agentic.create_agentic_rag",
        side_effect=fake_create_agentic_rag,
    ):
        await asyncio.wait_for(orchestrator_deps.warm_orchestrator(app), timeout=1.0)

    assert captured["retriever"] is search_service


def _app_with_a_route_on_the_dependency(**state: Any) -> FastAPI:
    app = FastAPI()
    for name, value in vars(_starting_state(**state)).items():
        setattr(app.state, name, value)

    @app.get("/probe")
    async def probe(orchestrator: Any = Depends(orchestrator_deps.get_orchestrator)) -> dict:
        return {"built": True}

    return app


def test_a_route_answers_503_with_the_retry_detail_while_startup_runs(monkeypatch) -> None:
    monkeypatch.setattr(orchestrator_deps, "_STARTUP_POLL_S", 0.01)
    monkeypatch.setattr(orchestrator_deps, "_STARTUP_WAIT_S", 0.03)
    app = _app_with_a_route_on_the_dependency()

    with patch("backend.services.rag.agentic.create_agentic_rag") as create:
        response = TestClient(app).get("/probe")

    assert response.status_code == 503
    assert response.json()["detail"] == {
        "error": "RAG worker starting",
        "message": "Services are still initializing. Retry shortly.",
        "retry_after_seconds": 10,
        "retry_after": 10,
        "service": "orchestrator",
    }
    create.assert_not_called()


def test_a_route_answers_once_startup_is_complete(monkeypatch) -> None:
    monkeypatch.setattr(orchestrator_deps, "_STARTUP_WAIT_S", 60.0)
    app = _app_with_a_route_on_the_dependency(search_service=object(), startup_complete=True)

    with patch(
        "backend.services.rag.agentic.create_agentic_rag",
        return_value=MagicMock(core=None),
    ):
        response = TestClient(app).get("/probe")

    assert response.status_code == 200
    assert response.json() == {"built": True}


def test_orchestrator_defect_none_without_singleton() -> None:
    assert orchestrator_deps.orchestrator_defect() is None


def test_orchestrator_defect_real_orchestrator_with_and_without_retriever() -> None:
    from backend.services.rag.agentic import create_agentic_rag

    orchestrator_deps._agentic_rag_orchestrator = create_agentic_rag(retriever=None, db_pool=None)
    assert orchestrator_deps.orchestrator_defect() == "orchestrator_retriever_missing"

    orchestrator_deps._agentic_rag_orchestrator = create_agentic_rag(
        retriever=object(), db_pool=None
    )
    assert orchestrator_deps.orchestrator_defect() is None


def test_orchestrator_defect_unexpected_shapes_return_none() -> None:
    for shape in (
        object(),
        SimpleNamespace(tools=None),
        SimpleNamespace(tools={"vector_search": 1}),
    ):
        orchestrator_deps._agentic_rag_orchestrator = shape
        assert orchestrator_deps.orchestrator_defect() is None
