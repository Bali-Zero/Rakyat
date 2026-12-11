"""orjson has no fixed release (CVE-2026-120506, -111182, -111189): nothing of ours may hand it data.

It stays installed because langgraph-sdk imports it. The audit exceptions in tests.yml hold only while
these tests do: our code, the Qdrant library and the LangSmith tracer never call it.
"""

import ast
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from enum import Enum
from pathlib import Path
from uuid import UUID

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.core import plain_json

BACKEND = Path(plain_json.__file__).resolve().parents[1]
# Run by hand outside the package path, so it cannot import the door; no app process loads it.
OWN_QDRANT_CLIENT = {"core/qdrant_library.py", "scripts/audit_kb.py"}
WITA = timezone(timedelta(hours=8))


class Colour(Enum):
    RED = "red"


@dataclass
class Point:
    x: int
    y: float


@dataclass
class Badge:
    name: str
    _note: str = "orjson leaves this out"


def _modules():
    for path in sorted(BACKEND.rglob("*.py")):
        name = path.relative_to(BACKEND).as_posix()
        if not name.startswith("tests/"):
            yield name, ast.parse(path.read_text(encoding="utf-8"))


def _imports(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from ((alias.name, None) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            yield from ((node.module or "", alias.name) for alias in node.names)


def test_no_module_of_ours_imports_orjson_or_builds_its_own_qdrant_client():
    found = []
    for name, tree in _modules():
        for module, what in _imports(tree):
            if module.split(".")[0] == "orjson" or what in {"orjson", "ORJSONResponse"}:
                found.append((name, module, what))
            library_client = module.split(".")[0] == "qdrant_client" and (
                what is None or what in {"QdrantClient", "AsyncQdrantClient"}
            )
            if library_client and name not in OWN_QDRANT_CLIENT:
                found.append((name, module, what))
    assert found == []


def test_our_code_takes_nothing_from_langsmith_that_turns_tracing_on():
    found = []
    for name, tree in _modules():
        for module, what in _imports(tree):
            langsmith = module.split(".")[0] == "langsmith" and (module, what) != (
                "langsmith",
                "traceable",
            )
            tracer = module.startswith("langchain_core.tracers") or what in {
                "LangChainTracer",
                "tracing_v2_enabled",
            }
            if langsmith or tracer:
                found.append((name, module, what))
    assert found == []


def test_our_requirements_do_not_name_orjson():
    for name in ("requirements.txt", "requirements-prod.txt"):
        lines = (BACKEND.parent / name).read_text(encoding="utf-8").splitlines()
        assert [line for line in lines if line.lower().startswith("orjson")] == []


def test_the_audit_exceptions_end_on_their_date():
    workflow = (BACKEND.parents[2] / ".github/workflows/tests.yml").read_text(encoding="utf-8")
    dated = re.findall(
        r'if \[\[ "\$\(date -u \+%F\)" < "([\d-]+)" \]\]; then\s+IGNORES\+=\((.*?)\)',
        workflow,
        re.DOTALL,
    )
    within = "".join(ids for until, ids in dated if until <= "2027-01-10")
    for advisory in ("PYSEC-2026-4403", "PYSEC-2026-4405", "PYSEC-2026-4406"):
        assert workflow.count(advisory) == within.count(advisory)


def test_every_app_answers_with_the_plain_response_by_default():
    classes = {}
    for name, tree in _modules():
        for node in ast.walk(tree):
            if isinstance(node, ast.keyword) and node.arg == "default_response_class":
                classes[name] = getattr(node.value, "id", None)
    assert classes == {
        "app/main_api.py": "PlainJSONResponse",
        "app/main_rag.py": "PlainJSONResponse",
        "app/setup/app_factory.py": "PlainJSONResponse",
    }


def test_the_answer_is_what_orjson_wrote():
    app = FastAPI(default_response_class=plain_json.PlainJSONResponse)
    stamp = datetime(2026, 12, 11, 9, 5, tzinfo=WITA)

    @app.get("/")
    def answer():
        return {
            "nan": float("nan"),
            "inf": [1.5, float("-inf")],
            "at": stamp,
            "id": UUID(int=1),
            "colour": Colour.RED,
            "point": Point(1, 2.0),
            "text": "Làkù 印  ",
            7: True,
        }

    response = TestClient(app).get("/")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert response.content.decode() == (
        '{"nan":null,"inf":[1.5,null],"at":"2026-12-11T09:05:00+08:00",'
        '"id":"00000000-0000-0000-0000-000000000001","colour":"red","point":{"x":1,"y":2.0},'
        '"text":"Làkù 印  ","7":true}'
    )


def test_a_response_built_by_hand_takes_the_types_orjson_took_and_refuses_the_rest():
    body = plain_json.PlainJSONResponse(
        {"d": date(2026, 1, 2), "p": Point(1, float("nan")), "k": {float("nan"): 1}}
    ).body
    assert body == b'{"d":"2026-01-02","p":{"x":1,"y":null},"k":{"null":1}}'
    with pytest.raises(TypeError):
        plain_json.PlainJSONResponse({"s": {1}})


def test_dumps_keeps_the_date_format_of_the_audit_log():
    text = plain_json.dumps(
        {
            "at": datetime(2026, 12, 11, 9, 5, tzinfo=WITA),
            "day": date(2026, 1, 2),
            "colour": Colour.RED,
            "other": {1},
            "badge": Badge("b"),
            "nan": float("nan"),
        }
    )
    assert text == (
        '{"at":"2026-12-11T09:05:00+08:00","day":"2026-01-02","colour":"red","other":"{1}",'
        '"badge":{"name":"b"},"nan":null}'
    )


def test_the_qdrant_library_parses_with_pydantic_core():
    from pydantic_core import from_json
    from qdrant_client.common import response_parsing
    from qdrant_client.http.models import InlineResponse20022

    from backend.core.qdrant_library import QdrantClient

    assert QdrantClient.__name__ == "QdrantClient"
    assert response_parsing._loads is from_json
    body = {
        "result": {
            "points": [{"id": 7, "version": 1, "score": 0.5, "payload": {"a": {"b": [1, "é"]}}}]
        },
        "status": "ok",
        "time": 0.1,
    }
    parsed = response_parsing.parse_response(json.dumps(body).encode(), InlineResponse20022)
    assert parsed.result.points[0].payload == {"a": {"b": [1, "é"]}}
    assert (parsed.result.points[0].id, parsed.result.points[0].score) == (7, 0.5)


TRACED_RUN = """
import asyncio, os, sys, time
from typing import TypedDict
{first}
import orjson
calls = []
real = orjson.dumps
orjson.dumps = lambda *a, **k: calls.append(1) or real(*a, **k)
from langgraph.graph import END, StateGraph
from langsmith import traceable
class State(TypedDict):
    q: str
@traceable(run_type="chain")
def decorated(state):
    return {{"q": state["q"]}}
graph = StateGraph(State)
graph.add_node("n", {node})
graph.set_entry_point("n")
graph.add_edge("n", END)
asyncio.run(graph.compile().ainvoke({{"q": "synthetic"}}))
time.sleep(1)
print("calls", len(calls), flush=True)
os._exit(0)
"""


@pytest.mark.parametrize("node", ["lambda s: s", "decorated"])
@pytest.mark.parametrize("first,traced", [("", True), ("import backend", False)])
def test_the_environment_cannot_turn_langsmith_tracing_on(first, traced, node):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("LANGSMITH_", "LANGCHAIN_"))}
    env |= {
        "LANGCHAIN_TRACING_V2": "true",
        "LANGSMITH_TRACING": "true",
        "LANGCHAIN_ENDPOINT": "http://127.0.0.1:9",
        "PYTHONPATH": str(BACKEND.parent),
    }
    run = subprocess.run(
        [sys.executable, "-c", TRACED_RUN.format(first=first, node=node)],
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    calls = int(run.stdout.split("calls ")[1])
    # The first case is the control: without our package the same run does reach orjson.
    assert (calls > 0) is traced
