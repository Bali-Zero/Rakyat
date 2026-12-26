"""``scripts/enrich_visa_oracle_stay_rules.py`` against a FAKE Qdrant + embeddings (no network).

be-visa-h5: a code with no point must fail the run (not count as success), the upsert must keep the
payload keys the script does not own, and only the dense vector may change.
"""

from __future__ import annotations

import asyncio
import copy
import importlib.util
import json
import logging
import os
import sys
from pathlib import Path

import httpx
import pytest


def _repo_root() -> Path:
    p = Path(__file__).resolve()
    while p != p.parent:
        if (p / "apps").is_dir() and (p / "scripts").is_dir():
            return p
        p = p.parent
    raise AssertionError("repo root not found")


# Tests may redirect the module under test (guilt runs against another copy of the script).
ENRICH_PATH = Path(
    os.environ.get(
        "ENRICH_SCRIPT_UNDER_TEST", _repo_root() / "scripts/enrich_visa_oracle_stay_rules.py"
    )
)
OLD_DENSE = [0.5, 0.5]
NEW_DENSE = [0.1, 0.2]
SPARSE = {"indices": [3, 9], "values": [0.7, 0.2]}


@pytest.fixture
def src(monkeypatch):
    name = "_enrich_under_test_missing_point"
    spec = importlib.util.spec_from_file_location(name, ENRICH_PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    monkeypatch.setenv("QDRANT_API_KEY", "test-qdrant")
    monkeypatch.setenv("OPENAI_API_KEY", "test-openai")
    mod.KEYS.update(mod._keys_module().load_keys(("QDRANT_API_KEY", "OPENAI_API_KEY")))
    return mod


def test_importing_the_script_reads_no_key_and_main_names_the_ones_that_are_missing(
    monkeypatch, tmp_path, caplog
):
    canary = "qdrant-" + "c" * 20
    for name in ("QDRANT_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    opened, real = [], open
    monkeypatch.setattr(
        "builtins.open", lambda f, *a, **k: (opened.append(str(f)), real(f, *a, **k))[1]
    )
    name = "_enrich_under_test_import"
    spec = importlib.util.spec_from_file_location(name, ENRICH_PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    assert mod.KEYS == {} and not [p for p in opened if p.endswith(".env")]

    path = tmp_path / ".env"
    path.write_text(f"QDRANT_API_KEY={canary}\n")
    monkeypatch.setattr(mod._keys_module(), "DEFAULT_ENV_PATH", path)
    with caplog.at_level(logging.DEBUG):
        assert asyncio.run(mod.main()) == 1
    assert "OPENAI_API_KEY missing or not usable" in caplog.text
    assert canary not in caplog.text + repr(mod.KEYS)


class FakeStack:
    """Qdrant (scroll / retrieve / upsert) and the embeddings endpoint, in memory."""

    def __init__(self, points: dict[str, dict]):
        self.points = points  # id -> {"payload":..., "vector":...}
        self.upserts: list[dict] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        body = json.loads(request.content) if request.content else {}
        if url.startswith("https://api.openai.com/v1/embeddings"):
            return httpx.Response(200, json={"data": [{"embedding": NEW_DENSE}]})
        if url.endswith("/points/scroll"):
            code = body["filter"]["must"][0]["match"]["value"]
            hits = [
                {"id": i}
                for i, p in self.points.items()
                if p["payload"]["metadata"].get("code") == code
            ]
            return httpx.Response(200, json={"result": {"points": hits[:1]}})
        if url.endswith("/points") and request.method == "POST":
            out = [
                {"id": i, **copy.deepcopy(self.points[i])} for i in body["ids"] if i in self.points
            ]
            return httpx.Response(200, json={"result": out})
        if "/points?wait=true" in url and request.method == "PUT":
            for pt in body["points"]:
                self.upserts.append(pt)
                self.points[pt["id"]] = {"payload": pt["payload"], "vector": pt["vector"]}
            return httpx.Response(200, json={"result": {"status": "completed"}})
        return httpx.Response(404, json={"error": url})

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handler))


def _point(code: str, **extra) -> dict:
    payload = {
        "text": f"# {code}\n\nBody.\n",
        "metadata": {"code": code, "kitap_eligible": True, "stale_owner_key": "keep"},
        **extra,
    }
    return {
        "payload": payload,
        "vector": {"dense": list(OLD_DENSE), "sparse": copy.deepcopy(SPARSE)},
    }


async def test_a_missing_point_raises_and_writes_nothing(src):
    stack = FakeStack({})
    async with stack.client() as client:
        with pytest.raises(LookupError):
            await src.enrich_one(client, "C1", src.RULES["C1"])
    assert stack.upserts == []


async def test_main_counts_a_missing_point_as_failed_and_exits_nonzero(src, monkeypatch, caplog):
    stack = FakeStack(
        {"p-c1": _point("C1")}
    )  # every other code and the concept docs: no point needed
    real = httpx.AsyncClient
    monkeypatch.setattr(
        src.httpx, "AsyncClient", lambda *a, **k: real(transport=httpx.MockTransport(stack.handler))
    )
    with caplog.at_level("INFO"):
        rc = await src.main()
    assert rc != 0
    done = [r.getMessage() for r in caplog.records if r.getMessage().startswith("DONE:")]
    assert done == [f"DONE: {1 + len(src.CONCEPT_DOCS)} success, {len(src.RULES) - 1} failed"]
    written = {u["id"] for u in stack.upserts}
    assert "p-c1" in written  # the present code was still enriched


async def test_extra_payload_keys_survive_and_owned_keys_are_replaced(src):
    stack = FakeStack({"p1": _point("C1", extra_top="survives", source_url="https://x.test")})
    async with stack.client() as client:
        await src.enrich_one(client, "C1", src.RULES["C1"])
    (up,) = stack.upserts
    assert up["payload"]["extra_top"] == "survives"
    assert up["payload"]["source_url"] == "https://x.test"
    assert up["payload"]["metadata"]["stale_owner_key"] == "keep"
    assert up["payload"]["text"] != "# C1\n\nBody.\n"
    assert up["payload"]["metadata"]["stay_legal_basis"] == src.RULES["C1"].legal_basis


async def test_only_dense_changes_and_sparse_is_identical(src):
    stack = FakeStack({"p1": _point("C1")})
    async with stack.client() as client:
        await src.enrich_one(client, "C1", src.RULES["C1"])
    (up,) = stack.upserts
    assert up["vector"]["dense"] == NEW_DENSE
    assert up["vector"]["sparse"] == SPARSE
    assert set(up["vector"]) == {"dense", "sparse"}


async def test_a_key_the_enrichment_removes_is_still_removed(src):
    rule = next(r for r in src.RULES.values() if r.kitap_eligible is None)
    code = next(c for c, r in src.RULES.items() if r is rule)
    pt = _point(code)
    pt["payload"]["metadata"]["kitap_years_required"] = 5
    stack = FakeStack({"p1": pt})
    async with stack.client() as client:
        await src.enrich_one(client, code, rule)
    md = stack.upserts[0]["payload"]["metadata"]
    assert "kitap_eligible" not in md
    assert "kitap_years_required" not in md


def test_d7_is_30_days_and_not_the_60_of_the_other_multiple_entry_visas(src) -> None:
    text = src.build_stay_section(src.RULES["D7"])
    assert (src.RULES["D7"].initial_days, src.RULES["D7"].max_total_days) == (30, 30)
    assert "30 days" in text and "60" not in text
    assert src.RULES["D3"].initial_days == 60
