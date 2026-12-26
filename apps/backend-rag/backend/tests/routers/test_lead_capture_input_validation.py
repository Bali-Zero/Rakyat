"""Input-safety contract for POST /api/lead/capture."""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.dependencies import get_database_pool
from backend.app.routers import lead_capture
from backend.app.setup.exception_handlers import register_exception_handlers


@pytest.fixture
def repository(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    intent = SimpleNamespace(
        id="li_testintent",
        whatsapp_url="https://wa.me/628123456789?text=hello",
        expires_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    repo = SimpleNamespace(insert=AsyncMock(return_value=intent))
    monkeypatch.setattr(lead_capture, "LeadIntentRepository", lambda _pool: repo)
    return repo


@pytest.fixture
def client(repository: SimpleNamespace) -> TestClient:
    app = FastAPI()
    app.include_router(lead_capture.router)
    register_exception_handlers(app)
    app.dependency_overrides[get_database_pool] = lambda: object()
    return TestClient(app)


@pytest.mark.parametrize(
    "body",
    [
        '{"source":"garuda_voa","context":{"note":"a\\u0000b"}}',
        '{"source":"garuda_voa","context":{"a\\u0000b":"value"}}',
        '{"source":"garuda_voa","context":{"x":NaN}}',
        '{"source":"garuda_voa","context":{"x":Infinity}}',
        '{"source":"garuda_voa","utm":{"campaign":"a\\u0000b"}}',
        '{"source":"garuda_voa","client_fingerprint":"a\\u0000b"}',
        '{"source":"garuda_voa","context":{"note":"a\\ud800b"}}',
        '{"source":"garuda_voa","context":{"note":"a\\udc00b"}}',
        '{"source":"garuda_voa","context":{"\\ud800":1}}',
        '{"source":"garuda_voa","context":{"n":[{"k":"x\\udfff"}]}}',
        '{"source":"garuda_voa","context":{"note":"\\ude00\\ud83d"}}',
        '{"source":"garuda_voa","utm":{"k":"\\ud800"}}',
        '{"source":"garuda_voa","utm":{"\\udbff":"v"}}',
    ],
    ids=(
        "context-value-nul",
        "context-key-nul",
        "context-nan",
        "context-infinity",
        "utm-nul",
        "fingerprint-nul",
        "context-value-lone-high-surrogate",
        "context-value-lone-low-surrogate",
        "context-key-lone-surrogate",
        "context-nested-list-lone-surrogate",
        "context-reversed-pair",
        "utm-value-lone-surrogate",
        "utm-key-lone-surrogate",
    ),
)
def test_rejects_values_postgres_cannot_persist(
    client: TestClient, repository: SimpleNamespace, body: str
) -> None:
    response = client.post(
        "/api/lead/capture", content=body, headers={"content-type": "application/json"}
    )

    assert response.status_code == 422, response.text
    repository.insert.assert_not_awaited()


def test_accepts_unicode_and_nested_context(
    client: TestClient, repository: SimpleNamespace
) -> None:
    context = {"note": "Café 東京", "nested": [{"items": ["one", "two"]}]}

    response = client.post("/api/lead/capture", json={"source": "garuda_voa", "context": context})

    assert response.status_code == 201, response.text
    repository.insert.assert_awaited_once()
    assert repository.insert.await_args.kwargs["context"] == context


def test_a_surrogate_pair_is_one_character_and_is_accepted(
    client: TestClient, repository: SimpleNamespace
) -> None:
    body = '{"source":"garuda_voa","context":{"note":"ok \\ud83d\\ude00"},"utm":{"k":"\\ud83d\\ude00"}}'

    response = client.post(
        "/api/lead/capture", content=body, headers={"content-type": "application/json"}
    )

    assert response.status_code == 201, response.text
    assert repository.insert.await_args.kwargs["context"] == {"note": "ok \U0001f600"}


@pytest.mark.parametrize("field", ["context", "utm"])
@pytest.mark.parametrize("opening, closing", [("[", "]"), ('{"k":', "}")], ids=["lists", "objects"])
def test_no_nesting_depth_ends_in_a_server_error(
    client: TestClient, repository: SimpleNamespace, field: str, opening: str, closing: str
) -> None:
    # An unhandled error leaves the test client as an exception, so reaching a status is the proof.
    seen: dict[int, set[int]] = {}
    for depth in range(50, 1500, 50):
        nested = opening * depth + "1" + closing * depth
        response = client.post(
            "/api/lead/capture",
            content=f'{{"source":"garuda_voa","{field}":{{"a":{nested}}}}}',
            headers={"content-type": "application/json"},
        )
        seen.setdefault(response.status_code, set()).add(depth)
        if response.status_code != 201:
            assert opening * 3 not in response.text  # the body is not sent back
    assert set(seen) <= {201, 400, 422}
    assert {50, 100, 150, 200} <= seen[201]  # far deeper than any real lead
    assert 600 in seen[422]
    assert repository.insert.await_count == len(seen[201])


@pytest.mark.parametrize("depth", [0, 400], ids=["flat", "deep"])
def test_an_oversized_value_is_refused_for_its_size_without_walking_it(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, depth: int
) -> None:
    walked: list[object] = []
    monkeypatch.setattr(lead_capture, "_contains_nul", lambda v: bool(walked.append(v)))
    nested = "[" * depth + '"' + "x" * 9000 + '"' + "]" * depth
    response = client.post(
        "/api/lead/capture",
        content=f'{{"source":"garuda_voa","context":{{"a":{nested}}}}}',
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 422
    assert "too large" in response.json()["detail"][0]["msg"]
    assert walked == []


def test_a_refusal_never_echoes_the_submitted_value(client: TestClient) -> None:
    body = '{"source":"garuda_voa","context":{"note":"synthetic-marker\\u0000"}}'

    response = client.post(
        "/api/lead/capture", content=body, headers={"content-type": "application/json"}
    )

    assert response.status_code == 422
    assert "synthetic-marker" not in response.text
    assert all(set(e) == {"loc", "msg", "type"} for e in response.json()["detail"])


@pytest.mark.parametrize("valid", [True, False])
def test_handoff_uses_only_cookie_digest(
    client: TestClient, repository: SimpleNamespace, valid: bool
) -> None:
    import hashlib

    sid = "11111111-1111-4111-8111-111111111111"
    client.cookies.set("bz_session", sid if valid else "invalid")
    response = client.post(
        "/api/lead/capture",
        json={
            "source": "garuda_voa",
            "context": {"funnel_session_sha256": "spoofed", "step": 3},
        },
    )
    assert response.status_code == 201
    ctx = repository.insert.await_args.kwargs["context"]
    assert ctx["step"] == 3
    assert ctx.get("funnel_session_sha256") == (
        hashlib.sha256(sid.encode()).hexdigest() if valid else None
    )
    assert sid not in str(ctx) and sid not in response.text
