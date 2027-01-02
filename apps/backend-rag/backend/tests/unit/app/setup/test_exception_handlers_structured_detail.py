"""Structured items in an error detail reach the client as JSON, not as Python text."""

import json

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field

from backend.app.setup.exception_handlers import register_exception_handlers, sanitize_detail

AMBIGUOUS_DETAIL = {
    "code": "invoice_company_ambiguous",
    "message": "Several companies match",
    "candidates": [{"id": 1, "company_name": "A"}, {"id": 2, "company_name": "B"}],
}


def _strict_json_roundtrip(value):
    """Serialize as JSONResponse does, so a value it would refuse fails here."""
    return json.loads(JSONResponse(content=value).body)


def test_dict_inside_a_list_stays_a_dict():
    detail = {"code": "x", "candidates": [{"id": 1, "company_name": "A"}]}
    assert sanitize_detail(detail) == detail


def test_http_409_sends_candidates_as_objects():
    app = FastAPI()
    register_exception_handlers(app)

    @app.get("/ambiguous")
    async def ambiguous():
        raise HTTPException(status_code=409, detail=AMBIGUOUS_DETAIL)

    response = TestClient(app).get("/ambiguous")

    assert response.status_code == 409
    body = response.json()["detail"]
    assert body["candidates"][0]["company_name"] == "A"
    assert body == AMBIGUOUS_DETAIL


def test_nested_dicts_and_lists_keep_their_shape():
    detail = {"outer": {"rows": [[1, {"name": "A"}], ("x", None)]}}
    assert sanitize_detail(detail) == {"outer": {"rows": [[1, {"name": "A"}], ["x", None]]}}


def test_only_the_unserializable_leaf_becomes_text():
    marker = object()
    result = sanitize_detail({"items": [{"id": 1, "obj": marker}]})
    assert result == {"items": [{"id": 1, "obj": str(marker)}]}


def test_non_finite_numbers_do_not_break_the_response():
    result = sanitize_detail({"items": [{"a": float("nan"), "b": float("inf")}]})
    assert _strict_json_roundtrip(result) == {"items": [{"a": "nan", "b": "inf"}]}


def test_lone_surrogate_does_not_break_the_response():
    result = sanitize_detail({"items": [{"name": "A\ud800"}]})
    assert _strict_json_roundtrip(result) == {"items": [{"name": "A\\ud800"}]}


def test_key_json_cannot_carry_becomes_text():
    result = sanitize_detail({"items": [{(1, 2): "A", 3: "B"}]})
    assert _strict_json_roundtrip(result) == {"items": [{"(1, 2)": "A", "3": "B"}]}


def test_cycle_ends_in_a_marker():
    row: dict = {"id": 1}
    row["self"] = row
    result = sanitize_detail({"items": [row]})
    assert _strict_json_roundtrip(result) == {"items": [{"id": 1, "self": "[truncated]"}]}


def test_very_deep_value_ends_in_a_marker():
    deep: list = []
    for _ in range(100_000):
        deep = [deep]
    result = sanitize_detail({"items": deep})
    assert "[truncated]" in json.dumps(result)
    _strict_json_roundtrip(result)


def test_list_as_the_whole_detail_stays_text():
    assert sanitize_detail([{"id": 1}]) == "[{'id': 1}]"


@pytest.mark.parametrize(
    ("raw_body", "expected_input"),
    [
        (b'{"x": NaN}', "nan"),
        (b'{"x": Infinity}', "inf"),
        (b'{"x": -Infinity}', "-inf"),
    ],
)
def test_validation_error_with_non_finite_float_returns_422_not_500(raw_body, expected_input):
    class Payload(BaseModel):
        x: float = Field(gt=0, le=90)

    app = FastAPI()
    register_exception_handlers(app)

    @app.post("/number")
    async def accept_number(body: Payload):
        return {"x": body.x}

    response = TestClient(app, raise_server_exceptions=False).post(
        "/number", content=raw_body, headers={"content-type": "application/json"}
    )

    assert response.status_code == 422
    body = response.json()
    assert isinstance(body["detail"], list)
    assert body["detail"][0]["input"] == expected_input
    assert body["correlation_id"]
    assert response.headers["X-Correlation-ID"] == body["correlation_id"]


def test_validation_error_with_unserializable_ctx_surrogate_and_bytes_returns_422():
    app = FastAPI()
    register_exception_handlers(app)

    @app.get("/bad-error")
    async def bad_error():
        raise RequestValidationError(
            errors=[
                {
                    "loc": ["body", "note"],
                    "msg": "invalid \ud800 value",
                    "type": "value_error",
                    "input": b"raw-bytes",
                    "ctx": {"error": ValueError("bad")},
                }
            ]
        )

    response = TestClient(app, raise_server_exceptions=False).get("/bad-error")

    assert response.status_code == 422
    body = _strict_json_roundtrip(response.json())
    assert isinstance(body["detail"], list)
    assert body["detail"][0]["msg"] == "invalid \\ud800 value"
    assert body["detail"][0]["input"] == "b'raw-bytes'"
    assert body["detail"][0]["ctx"]["error"] == "bad"


def test_normal_validation_error_keeps_structured_list_detail():
    class Payload(BaseModel):
        count: int

    app = FastAPI()
    register_exception_handlers(app)

    @app.post("/count")
    async def accept_count(body: Payload):
        return {"count": body.count}

    response = TestClient(app, raise_server_exceptions=False).post("/count", json={})

    assert response.status_code == 422
    body = response.json()
    assert isinstance(body["detail"], list)
    assert body["detail"][0]["loc"] == ["body", "count"]
    assert body["correlation_id"]


def test_real_api_and_rag_apps_register_validation_handler_and_kbli_nan_is_422():
    from backend.app.dependencies import get_optional_database_pool, get_search_service
    from backend.app.main_api import create_api_app
    from backend.app.main_rag import create_rag_app
    from backend.app.setup.exception_handlers import validation_exception_handler

    api_app = create_api_app()
    rag_app = create_rag_app()

    assert api_app.exception_handlers[RequestValidationError] is validation_exception_handler
    assert rag_app.exception_handlers[RequestValidationError] is validation_exception_handler

    rag_app.dependency_overrides[get_search_service] = lambda: object()
    rag_app.dependency_overrides[get_optional_database_pool] = lambda: None

    response = TestClient(rag_app, raise_server_exceptions=False).post(
        "/api/v1/kbli-notebook/chat",
        content=b'{"query": NaN}',
        headers={"content-type": "application/json"},
    )

    assert response.status_code == 422
    body = _strict_json_roundtrip(response.json())
    assert isinstance(body["detail"], list)
    assert body["detail"][0]["loc"] == ["body", "query"]
    assert body["detail"][0]["input"] == "nan"
    assert body["correlation_id"]
    assert response.headers["X-Correlation-ID"] == body["correlation_id"]
