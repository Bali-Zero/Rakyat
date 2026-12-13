"""Worker health signal: the rag worker reports a search-blind state, the api relays it.

Worker states: S1 search service missing after start-up, S2 start-up flag still
False, S3 cached orchestrator whose vector tool has no retriever. The api reads
the worker's /health/ready, so every failure there carries a reason code and a
warm-up in time is the only 503 without one.
"""

from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from backend.app.deps import orchestrator as orchestrator_deps
from backend.app.routers import health as health_mod
from backend.app.routers.health import router
from backend.app.setup.exception_handlers import http_exception_handler


@pytest.fixture(autouse=True)
def _reset():
    orchestrator_deps._agentic_rag_orchestrator = None
    health_mod._rag_worker_cache = None
    yield
    orchestrator_deps._agentic_rag_orchestrator = None
    health_mod._rag_worker_cache = None


def _make(mode: str, **state) -> tuple[FastAPI, TestClient]:
    app = FastAPI()
    # The worker's own handler: it decides the body the api reads on a 503.
    app.add_exception_handler(HTTPException, http_exception_handler)
    app.include_router(router)
    app.state.process_mode = mode
    for k, v in state.items():
        setattr(app.state, k, v)
    return app, TestClient(app)


def _healthy_search() -> MagicMock:
    s = MagicMock()
    s.embedder.model = "m"
    s.embedder.dimensions = 8
    s.embedder.provider = "p"
    return s


def _worker(**state):
    base = {
        "startup_complete": True,
        "search_service": _healthy_search(),
        "ai_client": object(),
        "services_initialized": True,
    }
    base.update(state)
    return _make("rag", **base)


def _blind_orchestrator(retriever):
    from backend.services.rag.agentic import create_agentic_rag

    return create_agentic_rag(retriever=retriever, db_pool=None)


# ---------------- worker ----------------


def test_worker_healthy_unchanged() -> None:
    _, client = _worker()
    with patch.object(health_mod, "get_qdrant_stats", AsyncMock(return_value={})):
        assert client.get("/health").status_code == 200
    assert client.get("/health/ready").status_code == 200


def test_worker_s1_search_missing_after_startup_is_503() -> None:
    _, client = _worker(search_service=None, degraded_services={"search"})
    r = client.get("/health")
    assert r.status_code == 503
    body = r.json()
    assert body["status"] == "unhealthy"
    assert body["embeddings"]["message"] == "search_service_missing"
    assert "rag_worker" not in body


def test_worker_warmup_before_deadline_still_initializing() -> None:
    _, client = _worker(search_service=None, startup_complete=False)
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "initializing"


def test_worker_s3_retriever_missing_fails_health_and_ready() -> None:
    _, client = _worker()
    orchestrator_deps._agentic_rag_orchestrator = _blind_orchestrator(None)
    h = client.get("/health")
    assert h.status_code == 503
    assert h.json()["embeddings"]["message"] == "orchestrator_retriever_missing"
    r = client.get("/health/ready")
    assert r.status_code == 503
    assert r.json()["detail"]["reason"] == "orchestrator_retriever_missing"


def test_worker_s3_not_flagged_when_retriever_present() -> None:
    _, client = _worker()
    orchestrator_deps._agentic_rag_orchestrator = _blind_orchestrator(object())
    with patch.object(health_mod, "get_qdrant_stats", AsyncMock(return_value={})):
        assert client.get("/health").status_code == 200
    assert client.get("/health/ready").status_code == 200


def test_worker_s2_ready_503_while_startup_incomplete() -> None:
    _, client = _worker(startup_complete=False)
    r = client.get("/health/ready")
    assert r.status_code == 503
    assert r.json()["detail"]["startup_complete"] is False


def test_ready_without_startup_flag_is_not_applicable() -> None:
    app, client = _worker()
    del app.state.startup_complete
    assert client.get("/health/ready").status_code == 200


def _ready(client: TestClient) -> tuple[int, dict]:
    r = client.get("/health/ready")
    return r.status_code, r.json()


def test_worker_ready_warmup_in_time_has_no_reason() -> None:
    _, client = _worker(search_service=None, startup_complete=False, startup_started_at=time.time())
    code, body = _ready(client)
    assert code == 503
    assert body["detail"]["startup_complete"] is False
    assert "reason" not in body["detail"]


@pytest.mark.parametrize(
    "state,reason",
    [
        ({"search_service": None}, "search_service_missing"),
        ({"startup_complete": False, "startup_started_at": 1.0}, "startup_timeout"),
        (
            {"startup_complete": False, "startup_failed": True, "startup_error": "boom at host-x"},
            "startup_failed",
        ),
    ],
)
def test_worker_ready_names_its_reason(state, reason) -> None:
    _, client = _worker(**state)
    code, body = _ready(client)
    assert code == 503
    assert body["detail"]["reason"] == reason
    assert "boom" not in str(body)


def test_worker_ready_without_ai_client_has_no_reason() -> None:
    _, client = _worker(ai_client=None)
    code, body = _ready(client)
    assert code == 503
    assert "reason" not in body["detail"] and "startup_complete" not in body["detail"]


@pytest.mark.parametrize(
    "state,blind,expected",
    [
        ({}, False, {"status": "healthy", "message": "ready"}),
        (
            {"search_service": None, "startup_complete": False, "startup_started_at": None},
            False,
            {"status": "ok", "message": "starting"},
        ),
        (
            {"startup_complete": False, "startup_started_at": 1.0},
            False,
            {"status": "unhealthy", "message": "startup_timeout"},
        ),
        (
            {"startup_complete": False, "startup_failed": True},
            False,
            {"status": "unhealthy", "message": "startup_failed"},
        ),
        (
            {"search_service": None},
            False,
            {"status": "unhealthy", "message": "search_service_missing"},
        ),
        ({}, True, {"status": "unhealthy", "message": "orchestrator_retriever_missing"}),
        ({"ai_client": None}, False, {"status": "unhealthy", "message": "not_ready"}),
    ],
)
def test_worker_answer_through_the_api_mapping(state, blind, expected) -> None:
    """The contract end to end: the worker's real readiness answer, read by the api's mapping."""
    _, client = _worker(**state)
    if blind:
        orchestrator_deps._agentic_rag_orchestrator = _blind_orchestrator(None)
    code, body = _ready(client)
    assert health_mod._map_rag_worker_answer(code, body) == expected


# ---------------- api ----------------


def _api(monkeypatch, url: str | None = "http://worker.test:8080"):
    if url is None:
        monkeypatch.delenv("RAG_WORKER_URL", raising=False)
    else:
        monkeypatch.setenv("RAG_WORKER_URL", url)
    return _make("light", search_service=None, db_pool=None)


READY = (200, {"ready": True, "process": "rag"})


def _stub_worker(answer):
    if isinstance(answer, BaseException):
        return patch.object(health_mod, "_fetch_rag_worker_ready", AsyncMock(side_effect=answer))
    return patch.object(health_mod, "_fetch_rag_worker_ready", AsyncMock(return_value=answer))


@pytest.mark.parametrize(
    "answer,expected",
    [
        (READY, {"status": "healthy", "message": "ready"}),
        (
            (503, {"detail": {"ready": False, "startup_complete": False}}),
            {"status": "ok", "message": "starting"},
        ),
        (
            (
                503,
                {
                    "detail": {
                        "ready": False,
                        "startup_complete": False,
                        "reason": "startup_timeout",
                    }
                },
            ),
            {"status": "unhealthy", "message": "startup_timeout"},
        ),
        (
            (503, {"detail": {"ready": False, "reason": "orchestrator_retriever_missing"}}),
            {"status": "unhealthy", "message": "orchestrator_retriever_missing"},
        ),
        ((503, {"detail": {"ready": False}}), {"status": "unhealthy", "message": "not_ready"}),
        (
            (503, {"detail": "RAG worker unavailable"}),
            {"status": "unhealthy", "message": "http_503"},
        ),
        ((502, None), {"status": "unhealthy", "message": "http_502"}),
        ((200, {"status": "healthy"}), {"status": "unhealthy", "message": "http_200"}),
        (
            (200, {"detail": {"startup_complete": False}}),
            {"status": "unhealthy", "message": "http_200"},
        ),
        (
            (503, {"detail": {"reason": "r" * 200}}),
            {"status": "unhealthy", "message": "r" * 64},
        ),
        (httpx.ConnectError("x"), {"status": "unreachable", "message": "ConnectError"}),
        (httpx.ReadTimeout("x"), {"status": "unreachable", "message": "ReadTimeout"}),
    ],
)
def test_api_rag_worker_mapping(monkeypatch, answer, expected) -> None:
    _, client = _api(monkeypatch)
    with _stub_worker(answer):
        r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "healthy"
    assert body["rag_worker"] == expected


@pytest.mark.parametrize(
    "worker_response,expected",
    [
        (httpx.Response(200, json={"ready": True}), {"status": "healthy", "message": "ready"}),
        (httpx.Response(502, text="bad gateway"), {"status": "unhealthy", "message": "http_502"}),
    ],
)
def test_api_reads_the_readiness_probe_with_a_short_timeout(
    monkeypatch, worker_response, expected
) -> None:
    calls = []

    class _Client:
        async def get(self, path, **kwargs):
            calls.append((path, kwargs.get("timeout")))
            return worker_response

    async def _get_client():
        return _Client()

    monkeypatch.setattr("backend.app.rag_proxy.get_proxy_client", _get_client)
    _, client = _api(monkeypatch)
    assert client.get("/health").json()["rag_worker"] == expected
    assert calls == [("/health/ready", httpx.Timeout(health_mod._RAG_WORKER_TIMEOUT_S))]


def test_api_cache_one_request_in_window(monkeypatch) -> None:
    _, client = _api(monkeypatch)
    with _stub_worker(READY) as stub:
        client.get("/health")
        client.get("/health")
        assert stub.await_count == 1
        health_mod._rag_worker_cache = (0.0, health_mod._rag_worker_cache[1])  # expired
        client.get("/health")
        assert stub.await_count == 2


def test_api_concurrent_callers_share_one_request(monkeypatch) -> None:
    monkeypatch.setenv("RAG_WORKER_URL", "http://worker.test:8080")

    async def slow(*_a, **_k):
        await asyncio.sleep(0.05)
        return READY

    async def run():
        health_mod._rag_worker_lock = asyncio.Lock()
        with patch.object(health_mod, "_fetch_rag_worker_ready", AsyncMock(side_effect=slow)) as s:
            views = await asyncio.gather(*(health_mod._rag_worker_view() for _ in range(5)))
            return s.await_count, views

    count, views = asyncio.run(run())
    assert count == 1
    assert all(v["status"] == "healthy" for v in views)


def test_api_hard_timeout_is_unreachable(monkeypatch) -> None:
    monkeypatch.setattr(health_mod, "_RAG_WORKER_TIMEOUT_S", 0.05)
    _, client = _api(monkeypatch)

    async def hang():
        await asyncio.sleep(5)

    with patch.object(health_mod, "_fetch_rag_worker_ready", hang):
        r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["rag_worker"]["status"] == "unreachable"


def test_api_status_and_ready_unaffected_by_bad_worker(monkeypatch) -> None:
    _, client = _api(monkeypatch)
    app_db = SimpleNamespace()
    client.app.state.db_pool = app_db
    with _stub_worker(httpx.ConnectError("x")):
        h = client.get("/health")
        ready = client.get("/health/ready")
    assert h.status_code == 200 and h.json()["status"] == "healthy"
    assert ready.status_code == 200 and ready.json()["ready"] is True


def test_api_unexpected_exception_does_not_propagate(monkeypatch) -> None:
    _, client = _api(monkeypatch)
    with _stub_worker(RuntimeError("boom")):
        r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["rag_worker"] == {"status": "unreachable", "message": "RuntimeError"}


def test_api_field_omitted_without_worker_url(monkeypatch) -> None:
    _, client = _api(monkeypatch, url=None)
    with _stub_worker(READY) as stub:
        r = client.get("/health")
    assert r.status_code == 200
    assert "rag_worker" not in r.json()
    stub.assert_not_awaited()
