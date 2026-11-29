"""Scope, mode, merge rule, supersedes map and route wiring of the served `legal_lex_v1`."""

import asyncio
import hashlib
import json
import logging
import sys
import threading
from copy import deepcopy
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from fastapi import FastAPI
from qdrant_client import QdrantClient, models

from backend.app.core.config import settings
from backend.services.rag import lex_served, lex_v1
from backend.services.rag.agentic import lex_scope
from backend.services.rag.agentic.tools import VectorSearchTool
from backend.services.rag.voyage_public import BASE_URL, DIMENSIONS
from backend.services.rag.voyage_shadow import LegalSparseV1

LOGGER = "backend.services.rag.agentic.lex_scope"
QUESTION = "Berapa modal minimal perseroan terbatas?"
MAPPING = {
    "UU-1-2099": ["UU_1_2099_X"],
    "UU-3-2099": ["UU_3_2099_X"],
    "UU-7-2099": ["UU_7_2099_X"],
}


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(lex_scope, "_supersedes", None)
    monkeypatch.setattr(lex_scope, "_bad_mode_logged", False)
    monkeypatch.setattr(lex_served, "_ready_ok", False)
    monkeypatch.setattr(lex_served, "_db", None)
    monkeypatch.setattr(settings, "enable_hybrid_search", True)
    monkeypatch.setattr(settings, "voyage_shadow_observe", False)
    monkeypatch.setattr(settings, "legal_lex_v1_mode", "off")
    monkeypatch.setattr(settings, "legal_lex_v1_supersedes", None)
    monkeypatch.setattr(settings, "legal_lex_v1_supersedes_sha256", None)


def pin(tmp_path, monkeypatch, data=MAPPING, raw=None):
    path = tmp_path / "supersedes.json"
    path.write_bytes(raw if raw is not None else json.dumps(data).encode())
    monkeypatch.setattr(settings, "legal_lex_v1_supersedes", str(path))
    monkeypatch.setattr(
        settings, "legal_lex_v1_supersedes_sha256", hashlib.sha256(path.read_bytes()).hexdigest()
    )
    return path


def lines(caplog, prefix="legal_lex_v1"):
    return [r for r in caplog.records if r.getMessage().startswith(prefix)]


# --- a. mode parsing -----------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw,want",
    [
        ("off", "off"),
        ("founder", "founder"),
        ("on", "on"),
        (" FOUNDER ", "founder"),
        ("On", "on"),
        ("OFF\n", "off"),
    ],
)
def test_mode_parses_case_and_whitespace(monkeypatch, raw, want):
    monkeypatch.setattr(settings, "legal_lex_v1_mode", raw)
    assert lex_scope.mode() == want


@pytest.mark.parametrize("raw", ["enabled", "", "true", "founder,on", "secret-typo-7"])
def test_unknown_mode_serves_off_and_logs_once_without_the_raw_value(monkeypatch, caplog, raw):
    monkeypatch.setattr(settings, "legal_lex_v1_mode", raw)
    with caplog.at_level(logging.INFO, logger=LOGGER):
        assert [lex_scope.mode() for _ in range(3)] == ["off"] * 3
    found = lines(caplog)
    assert [r.getMessage() for r in found] == ["legal_lex_v1: unknown mode, serving off"]
    assert "secret-typo-7" not in caplog.text


# --- b. scope ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "user,want",
    [
        ({"role": "Founder"}, True),
        ({"role": "admin"}, True),
        ({"role": "team"}, False),
        ({"role": "internal"}, False),
        ({"role": None}, False),
        ({}, False),
        (None, False),
        ("Founder", False),
        (["Founder"], False),
    ],
)
def test_founder_mode_allows_only_the_founder_roles(monkeypatch, user, want):
    monkeypatch.setattr(settings, "legal_lex_v1_mode", "founder")
    assert lex_scope.lex_allowed() is False
    with lex_scope.lex_request(user) as allowed:
        assert allowed is want
        assert lex_scope.lex_allowed() is want
    assert lex_scope.lex_allowed() is False


def test_the_var_resets_after_an_exception(monkeypatch):
    monkeypatch.setattr(settings, "legal_lex_v1_mode", "founder")
    with pytest.raises(RuntimeError), lex_scope.lex_request({"role": "Founder"}):
        assert lex_scope.lex_allowed()
        raise RuntimeError("boom")
    assert lex_scope.lex_allowed() is False


def test_on_is_allowed_without_a_scope_and_touches_no_var(monkeypatch):
    monkeypatch.setattr(settings, "legal_lex_v1_mode", "on")
    assert lex_scope.lex_allowed() is True
    with lex_scope.lex_request(None) as allowed:
        assert allowed is True
    assert lex_scope._allowed.get() is False


def test_off_is_never_allowed_even_inside_a_founder_scope(monkeypatch):
    monkeypatch.setattr(settings, "legal_lex_v1_mode", "founder")
    with lex_scope.lex_request({"role": "Founder"}):
        monkeypatch.setattr(settings, "legal_lex_v1_mode", "off")
        assert lex_scope.lex_allowed() is False
        monkeypatch.setattr(settings, "legal_lex_v1_mode", "founder")
        assert lex_scope.lex_allowed() is True


@pytest.mark.parametrize("current", ["off", "on"])
def test_off_and_on_leave_the_var_untouched(monkeypatch, current):
    monkeypatch.setattr(settings, "legal_lex_v1_mode", current)
    token = lex_scope._allowed.set(True)
    try:
        with lex_scope.lex_request({"role": "Founder"}):
            assert lex_scope._allowed.get() is True
        assert lex_scope._allowed.get() is True
    finally:
        lex_scope._allowed.reset(token)


async def test_closing_a_suspended_generator_from_another_task_raises_nothing(monkeypatch):
    monkeypatch.setattr(settings, "legal_lex_v1_mode", "founder")

    async def held():
        with lex_scope.lex_request({"role": "Founder"}):
            yield 1
            yield 2

    agen = held()
    assert await agen.__anext__() == 1
    await asyncio.create_task(agen.aclose())


# --- tool fixtures -------------------------------------------------------------------------


def legal(text, score, **meta):
    return {"text": text, "metadata": {"title": "Peraturan", **meta}, "score": score}


def lex_hit(norm, text, score):
    return {
        "id": "p-" + norm,
        "text": text,
        "metadata": {"document_id": norm, "title": "Norma lex", "url": "https://example.test/x"},
        "score": score,
        "score_kind": "hybrid_rrf_formatted",
        "score_raw": 0.02,
    }


def retriever(by_collection):
    stub = MagicMock()

    async def search(query, user_level, limit, collection_override):
        return {"results": deepcopy(by_collection.get(collection_override, []))}

    stub.hybrid_search_with_reranking = AsyncMock(side_effect=search)
    return stub


class Spy:
    def __init__(self, result=None, error=None, wait=None):
        self.result, self.error, self.wait, self.calls = result, error, wait, []

    async def __call__(self, question, limit, *, on, cfg):
        self.calls.append((question, limit))
        if self.wait:
            await asyncio.sleep(self.wait)
        if self.error:
            raise self.error
        return deepcopy(self.result)


def legal_world():
    return {
        "legal_unified": [
            legal("old copy A", 0.95, document_id="UU_1_2099_X"),
            legal("old copy B", 0.94, chapter_id="UU_3_2099_X_BAB_III", document_id="UU_3_2099_X"),
            legal("superseded elsewhere", 0.93, document_id="UU_7_2099_X"),
            legal("plain D", 0.92, document_id="PP_9_2099"),
            legal("plain E", 0.91, document_id="PP_8_2099"),
            legal("plain F", 0.90, document_id="PP_6_2099"),
        ]
    }


HITS = [lex_hit("UU-1-2099", "lex one", 0.52), lex_hit("UU-3-2099", "lex two", 0.51)]


async def run(tool, **args):
    return json.loads(await tool.execute(QUESTION, **args))


def order(out):
    return [s["snippet"] for s in out["sources"]]


@pytest.fixture
def lex_on(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "legal_lex_v1_mode", "on")
    pin(tmp_path, monkeypatch)


def install(monkeypatch, spy):
    monkeypatch.setattr(lex_served, "served_search", spy)
    return spy


# --- c. mode off ---------------------------------------------------------------------------


async def test_mode_off_calls_nothing_and_leaves_the_output_as_it_is(monkeypatch):
    spies = {
        "served_search": Spy(HITS),
        "_reader": MagicMock(),
        "_provider": MagicMock(),
    }
    superseded = AsyncMock(return_value={})
    monkeypatch.setattr(lex_served, "served_search", spies["served_search"])
    monkeypatch.setattr(lex_served, "_reader", spies["_reader"])
    monkeypatch.setattr(lex_served, "_provider", spies["_provider"])
    monkeypatch.setattr(lex_scope, "superseded_ids", superseded)
    out = await run(VectorSearchTool(retriever(legal_world())), collection="legal_unified", top_k=4)
    assert spies["served_search"].calls == []
    spies["_reader"].assert_not_called()
    spies["_provider"].assert_not_called()
    superseded.assert_not_called()
    assert order(out) == ["old copy A", "old copy B", "superseded elsewhere", "plain D"]
    assert {s["collection"] for s in out["sources"]} == {"legal_unified"}


async def test_mode_on_calls_the_spies_where_off_did_not(monkeypatch, lex_on):
    spy = install(monkeypatch, Spy(HITS))
    superseded = AsyncMock(return_value={})
    monkeypatch.setattr(lex_scope, "superseded_ids", superseded)
    await run(VectorSearchTool(retriever(legal_world())), collection="legal_unified", top_k=4)
    assert len(spy.calls) == 1
    superseded.assert_awaited_once()


# sha256 of the mode-off tool output captured on base b3b08159: a digest, not a credential.
GOLDEN_OFF_SHA256 = (
    "00fe312819699c4d40a832146c1231924324961d051cf36d682bfb72ac640628"  # pragma: allowlist secret
)


async def test_mode_off_output_is_byte_identical_to_the_one_before_this_change():
    # The digest was captured by running this stub through `VectorSearchTool.execute` on the
    # base commit b3b08159, before any line of this change existed.
    raw = await VectorSearchTool(retriever(legal_world())).execute(
        QUESTION, collection="legal_unified", top_k=4
    )
    assert hashlib.sha256(raw.encode()).hexdigest() == GOLDEN_OFF_SHA256


@pytest.fixture
def real_path(tmp_path, monkeypatch):
    """The REAL served_search and superseded_ids over a ready local index and a mocked Voyage."""
    db = QdrantClient(path=str(tmp_path / "store"))
    lex_v1.ensure_collection(db, create=True)
    marker = {"kind": "ready", "contract": lex_v1.CONTRACT, "release": "x", "chunk_count": 0}
    db.upsert(lex_v1.COLLECTION, [models.PointStruct(id=0, vector={}, payload=marker)])
    dense = [0.0] * DIMENSIONS
    dense[5] = 1.0
    sparse = LegalSparseV1().generate_sparse_vector(QUESTION)
    payload = {
        "kind": "chunk",
        "text": "lex real passage",
        "status_vigensi": "berlaku",
        "valid_to": None,
        "document_id": "UU-1-2099",
        "title": "Judul",
        "url": "https://x.example",
    }
    db.upsert(
        lex_v1.COLLECTION,
        [
            models.PointStruct(
                id=1,
                vector={lex_v1.DENSE: dense, lex_v1.SPARSE: models.SparseVector(**sparse)},
                payload=payload,
            )
        ],
    )

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        data = [{"index": i, "embedding": dense} for i, _ in enumerate(body["input"])]
        return httpx.Response(200, json={"model": body["model"], "data": data})

    spies = {
        "reader": MagicMock(return_value=db),
        "provider": MagicMock(
            side_effect=lambda cfg: httpx.AsyncClient(
                base_url=BASE_URL, transport=httpx.MockTransport(handler)
            )
        ),
        "read": MagicMock(wraps=lex_v1.read_pinned),
    }
    monkeypatch.setattr(lex_served, "_reader", spies["reader"])
    monkeypatch.setattr(lex_served, "_provider", spies["provider"])
    monkeypatch.setattr(lex_v1, "read_pinned", spies["read"])
    pin(tmp_path, monkeypatch)
    yield spies
    db.close()


async def test_mode_off_touches_no_reader_provider_or_file_on_the_real_path(real_path):
    out = await run(VectorSearchTool(retriever(legal_world())), collection="legal_unified", top_k=4)
    real_path["reader"].assert_not_called()
    real_path["provider"].assert_not_called()
    real_path["read"].assert_not_called()
    assert "legal_lex_v1" not in {s["collection"] for s in out["sources"]}


@pytest.mark.parametrize("role", ["Founder", "admin"])
async def test_the_real_path_reaches_the_reader_and_the_provider_when_allowed(
    monkeypatch, real_path, role
):
    monkeypatch.setattr(settings, "legal_lex_v1_mode", "founder")
    tool = VectorSearchTool(retriever(legal_world()))
    with lex_scope.lex_request({"role": role}):
        out = await run(tool, collection="legal_unified", top_k=4)
    assert real_path["reader"].call_count >= 1 and real_path["provider"].call_count >= 1
    assert real_path["read"].call_count == 1
    assert out["sources"][0]["collection"] == "legal_lex_v1"
    assert out["sources"][0]["snippet"] == "lex real passage"
    assert "old copy A" not in order(out) and "superseded elsewhere" in order(out)


# --- d. merge rule -------------------------------------------------------------------------


async def test_single_target_serves_lex_first_and_drops_only_returned_old_copies(
    monkeypatch, lex_on, caplog
):
    spy = install(monkeypatch, Spy(HITS))
    tool = VectorSearchTool(retriever(legal_world()))
    with caplog.at_level(logging.INFO, logger=LOGGER):
        out = await run(tool, collection="legal_unified", top_k=5)
    assert spy.calls == [(QUESTION, 5)]
    assert order(out) == ["lex one", "lex two", "superseded elsewhere", "plain D", "plain E"]
    assert [s["collection"] for s in out["sources"][:2]] == ["legal_lex_v1"] * 2
    assert len(out["sources"]) == 5
    served = [r.getMessage() for r in lines(caplog, "legal_lex_v1 served mode=")]
    assert served == [
        "legal_lex_v1 served mode=on scope=single hits=2 dropped=2 lead=2 kept=2 fallback=none"
    ]


async def test_a_chapter_chunk_is_dropped_by_the_document_id_not_the_display_id(
    monkeypatch, lex_on
):
    install(monkeypatch, Spy([lex_hit("UU-3-2099", "lex two", 0.51)]))
    world = {
        "legal_unified": [
            legal("bab chunk", 0.9, chapter_id="UU_3_2099_X_BAB_III", document_id="UU_3_2099_X"),
            legal("plain", 0.8, document_id="PP_9_2099"),
        ]
    }
    out = await run(VectorSearchTool(retriever(world)), collection="legal_unified", top_k=5)
    assert order(out) == ["lex two", "plain"]


async def test_a_chunk_with_only_a_chapter_id_is_matched_on_that_id(monkeypatch, lex_on):
    install(monkeypatch, Spy([lex_hit("UU-3-2099", "lex two", 0.51)]))
    world = {"legal_unified": [legal("only chapter", 0.9, chapter_id="UU_3_2099_X")]}
    out = await run(VectorSearchTool(retriever(world)), collection="legal_unified", top_k=5)
    assert order(out) == ["lex two"]


async def test_the_old_id_in_another_collection_is_not_dropped(monkeypatch, lex_on):
    install(monkeypatch, Spy([lex_hit("UU-1-2099", "lex one", 0.52)]))
    world = {
        "legal_unified": [legal("plain", 0.8, document_id="PP_9_2099")],
        "visa_oracle": [legal("visa twin", 0.7, document_id="UU_1_2099_X")],
    }
    out = await run(VectorSearchTool(retriever(world)), top_k=8)
    assert "visa twin" in order(out)


@pytest.mark.parametrize("lex_scores,lead", [((0.52, 0.51), 0), ((0.995, 0.994), 2)])
async def test_federated_merges_lex_as_one_more_collection_with_no_front_placement(
    monkeypatch, lex_on, caplog, lex_scores, lead
):
    hits = [
        lex_hit("UU-1-2099", "lex one", lex_scores[0]),
        lex_hit("UU-3-2099", "lex two", lex_scores[1]),
    ]
    spy = install(monkeypatch, Spy(hits))
    world = legal_world()
    world["bali_zero_pricing_hybrid"] = [legal("boosted pricing", 0.99, document_id="PRICE")]
    world["visa_oracle"] = [legal("visa twin", 0.6, document_id="UU_1_2099_X")]
    with caplog.at_level(logging.INFO, logger=LOGGER):
        out = await run(VectorSearchTool(retriever(world)), top_k=8)
    assert spy.calls == [(QUESTION, 5)]
    want = sorted(
        [
            ("boosted pricing", 0.99),
            ("superseded elsewhere", 0.93),
            ("plain D", 0.92),
            ("plain E", 0.91),
            ("plain F", 0.90),
            ("visa twin", 0.6),
            ("lex one", lex_scores[0]),
            ("lex two", lex_scores[1]),
        ],
        key=lambda pair: -pair[1],
    )
    assert order(out) == [text for text, _ in want]
    served = [r.getMessage() for r in lines(caplog, "legal_lex_v1 served mode=")]
    assert served == [
        "legal_lex_v1 served mode=on scope=federated hits=2 dropped=2 "
        f"lead={lead} kept=2 fallback=none"
    ]


@pytest.mark.parametrize("collection", ["legal_unified", None])
async def test_a_lex_hit_is_not_deduped_away_by_an_old_copy_that_is_then_dropped(
    monkeypatch, lex_on, caplog, collection
):
    shared = "Pasal 1 " * 15
    install(monkeypatch, Spy([lex_hit("UU-1-2099", shared + "lex version", 0.52)]))
    world = {
        "legal_unified": [
            legal(shared + "old version", 0.95, document_id="UU_1_2099_X"),
            legal("plain D", 0.92, document_id="PP_9_2099"),
        ]
    }
    with caplog.at_level(logging.INFO, logger=LOGGER):
        out = await run(VectorSearchTool(retriever(world)), collection=collection, top_k=8)
    texts = [s["snippet"] for s in out["sources"]]
    assert any(t.endswith("lex version") for t in texts)
    assert not any(t.endswith("old version") for t in texts)
    served = [r.getMessage() for r in lines(caplog, "legal_lex_v1 served mode=")]
    assert " dropped=1 " in served[0] and " kept=1 " in served[0]


# --- e. non-legal target -------------------------------------------------------------------


async def test_a_non_legal_target_makes_no_lex_call_even_when_allowed(monkeypatch, lex_on, caplog):
    spy = install(monkeypatch, Spy(HITS))
    world = {"kbli_2025_final": [legal("kbli row", 0.8, document_id="K1")]}
    with caplog.at_level(logging.INFO, logger=LOGGER):
        out = await run(VectorSearchTool(retriever(world)), collection="kbli_2025_final")
    assert spy.calls == []
    assert [x["collection"] for x in out["sources"]] == ["kbli_2025_final"]
    assert lines(caplog, "legal_lex_v1 served mode=") == []


# --- f. fallback ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "kind,spy,timeout",
    [
        ("error", Spy(error=RuntimeError("secret detail")), None),
        ("timeout", Spy(HITS, wait=5), 0.05),
        ("busy", Spy(error=lex_served.LexBusy("busy")), None),
        ("empty", Spy([]), None),
    ],
)
async def test_every_failure_serves_exactly_todays_output(
    monkeypatch, lex_on, caplog, kind, spy, timeout
):
    monkeypatch.setattr(settings, "legal_lex_v1_mode", "off")
    baseline = await VectorSearchTool(retriever(legal_world())).execute(
        QUESTION, collection="legal_unified", top_k=4
    )
    monkeypatch.setattr(settings, "legal_lex_v1_mode", "on")
    if timeout:
        monkeypatch.setattr(lex_scope, "SERVE_TIMEOUT_SECONDS", timeout)
    install(monkeypatch, spy)
    with caplog.at_level(logging.INFO, logger=LOGGER):
        got = await VectorSearchTool(retriever(legal_world())).execute(
            QUESTION, collection="legal_unified", top_k=4
        )
    assert got == baseline
    served = [r.getMessage() for r in lines(caplog, "legal_lex_v1 served mode=")]
    assert served == [
        f"legal_lex_v1 served mode=on scope=single hits=0 dropped=0 lead=0 kept=0 fallback={kind}"
    ]
    assert "secret detail" not in caplog.text
    failures = [r.getMessage() for r in lines(caplog, "legal_lex_v1 served failed")]
    assert failures == (["legal_lex_v1 served failed: RuntimeError"] if kind == "error" else [])


async def test_a_failing_lex_search_does_not_cancel_the_sibling_searches(monkeypatch, lex_on):
    install(monkeypatch, Spy(error=ValueError("bad")))
    world = legal_world()
    world["visa_oracle"] = [legal("visa row", 0.5, document_id="V1")]
    out = await run(VectorSearchTool(retriever(world)), top_k=20)
    assert {"plain D", "visa row"} <= set(order(out))


# --- g. supersedes -------------------------------------------------------------------------


async def test_a_valid_file_loads_once_and_logs_the_counts(monkeypatch, tmp_path, caplog):
    pin(tmp_path, monkeypatch)
    reads = []
    real = lex_v1.read_pinned
    monkeypatch.setattr(lex_v1, "read_pinned", lambda *a: reads.append(a) or real(*a))
    with caplog.at_level(logging.INFO, logger=LOGGER):
        first = await lex_scope.superseded_ids()
        second = await lex_scope.superseded_ids()
    assert first == {k: frozenset(v) for k, v in MAPPING.items()} and second is first
    assert len(reads) == 1
    assert [r.getMessage() for r in lines(caplog)] == [
        "legal_lex_v1 supersedes loaded canonicals=3 old_ids=3"
    ]


def broken(tmp_path, monkeypatch, kind):
    if kind == "unset":
        monkeypatch.setattr(settings, "legal_lex_v1_supersedes", None)
        monkeypatch.setattr(settings, "legal_lex_v1_supersedes_sha256", None)
        return
    path = pin(tmp_path, monkeypatch, raw=b'["not", "a", "mapping"]' if kind == "shape" else None)
    if kind == "missing":
        path.unlink()
    if kind == "sha":
        monkeypatch.setattr(settings, "legal_lex_v1_supersedes_sha256", "0" * 64)


@pytest.mark.parametrize("kind", ["unset", "missing", "sha", "shape"])
async def test_an_unusable_file_serves_lex_and_drops_nothing_with_one_warning(
    monkeypatch, tmp_path, lex_on, caplog, kind
):
    broken(tmp_path, monkeypatch, kind)
    install(monkeypatch, Spy(HITS))
    tool = VectorSearchTool(retriever(legal_world()))
    with caplog.at_level(logging.INFO, logger=LOGGER):
        first = await run(tool, collection="legal_unified", top_k=8)
        second = await run(tool, collection="legal_unified", top_k=8)
    assert order(first)[:2] == ["lex one", "lex two"] and "old copy A" in order(first)
    assert order(second) == order(first)
    warnings = [r for r in lines(caplog, "legal_lex_v1 supersedes") if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert not lines(caplog, "legal_lex_v1 supersedes loaded")
    assert str(tmp_path) not in caplog.text


async def test_a_busy_pool_drops_nothing_for_that_call_and_is_not_cached(
    monkeypatch, tmp_path, caplog
):
    pin(tmp_path, monkeypatch)
    held = [lex_served._SLOTS.acquire(blocking=False) for _ in range(2)]
    assert all(held)
    try:
        assert await lex_scope.superseded_ids() == {}
        assert lex_scope._supersedes is None
    finally:
        for _ in held:
            lex_served._SLOTS.release()
    with caplog.at_level(logging.INFO, logger=LOGGER):
        assert (await lex_scope.superseded_ids())["UU-1-2099"] == frozenset({"UU_1_2099_X"})
    assert len(lines(caplog, "legal_lex_v1 supersedes loaded")) == 1


async def test_a_busy_first_call_drops_nothing_and_the_second_drops(monkeypatch, tmp_path, lex_on):
    install(monkeypatch, Spy(HITS))
    tool = VectorSearchTool(retriever(legal_world()))
    held = [lex_served._SLOTS.acquire(blocking=False) for _ in range(2)]
    try:
        first = await run(tool, collection="legal_unified", top_k=8)
    finally:
        for _ in held:
            lex_served._SLOTS.release()
    second = await run(tool, collection="legal_unified", top_k=8)
    assert "old copy A" in order(first) and "old copy A" not in order(second)


async def test_a_permission_error_serves_lex_drops_nothing_and_logs_the_type_only(
    monkeypatch, tmp_path, lex_on, caplog
):
    def deny(*args):
        raise PermissionError("secret path /data/x")

    monkeypatch.setattr(lex_v1, "read_pinned", deny)
    install(monkeypatch, Spy(HITS))
    with caplog.at_level(logging.INFO, logger=LOGGER):
        out = await run(
            VectorSearchTool(retriever(legal_world())), collection="legal_unified", top_k=8
        )
    assert order(out)[:2] == ["lex one", "lex two"] and "old copy A" in order(out)
    warnings = [r for r in lines(caplog, "legal_lex_v1 supersedes") if r.levelno == logging.WARNING]
    assert [w.getMessage() for w in warnings] == [
        "legal_lex_v1 supersedes unavailable: PermissionError"
    ]
    assert "secret" not in caplog.text


async def test_an_import_error_in_fetch_is_a_fallback_not_a_taskgroup_failure(
    monkeypatch, lex_on, caplog
):
    monkeypatch.setattr(settings, "legal_lex_v1_mode", "off")
    baseline = await VectorSearchTool(retriever(legal_world())).execute(
        QUESTION, collection="legal_unified", top_k=4
    )
    monkeypatch.setattr(settings, "legal_lex_v1_mode", "on")
    monkeypatch.delattr(sys.modules["backend.services.rag"], "lex_served")
    monkeypatch.setitem(sys.modules, "backend.services.rag.lex_served", None)
    with caplog.at_level(logging.INFO, logger=LOGGER):
        assert await lex_scope.fetch(QUESTION, 5) == ([], "error")
        got = await VectorSearchTool(retriever(legal_world())).execute(
            QUESTION, collection="legal_unified", top_k=4
        )
    assert got == baseline
    assert "ModuleNotFoundError" in caplog.text


async def test_a_slow_supersedes_read_times_out_drops_nothing_and_is_not_cached(
    monkeypatch, tmp_path, lex_on
):
    gate, real = threading.Event(), lex_v1.read_pinned
    first = []

    def slow(*args):
        if not first:
            first.append(1)
            gate.wait(5)
        return real(*args)

    monkeypatch.setattr(lex_v1, "read_pinned", slow)
    monkeypatch.setattr(lex_scope, "SERVE_TIMEOUT_SECONDS", 0.1)
    install(monkeypatch, Spy(HITS))
    tool = VectorSearchTool(retriever(legal_world()))
    try:
        out = await run(tool, collection="legal_unified", top_k=8)
        assert order(out)[:2] == ["lex one", "lex two"] and "old copy A" in order(out)
        assert lex_scope._supersedes is None
    finally:
        gate.set()
    await asyncio.sleep(0.2)
    monkeypatch.setattr(lex_scope, "SERVE_TIMEOUT_SECONDS", 6.0)
    again = await run(tool, collection="legal_unified", top_k=8)
    assert "old copy A" not in order(again)


# --- i. route wiring -----------------------------------------------------------------------


class Orchestrator:
    def __init__(self, tool):
        self.tool = tool
        self.seen = []

    async def _turn(self, query):
        self.seen.append(lex_scope.lex_allowed())
        out = json.loads(await self.tool.execute(query, collection="legal_unified", top_k=3))
        return out["sources"]

    async def process_query(self, **args):
        from backend.services.rag.agentic.schema import CoreResult

        sources = await self._turn(args["query"])
        return CoreResult(
            answer="ok",
            model_used="fixture",
            route_used="fixture",
            cache_hit=False,
            sources=sources,
            tools_called=["vector_search"],
        )

    async def stream_query(self, **args):
        yield {"type": "status", "data": "start"}
        await asyncio.sleep(0)
        await self._turn(args["query"])
        yield {"type": "token", "data": "ok"}
        yield {"type": "done", "data": {"sources": [], "execution_time": 0.0}}


@pytest.fixture
def site(monkeypatch):
    from backend.app.routers import agentic_rag as route

    manager = MagicMock()
    manager.metrics_tracker.record_query_metrics = AsyncMock()
    manager.assign_variant.return_value = "control"
    manager.get_variant_config.return_value = {}
    monkeypatch.setattr(route, "get_ab_test_manager", lambda: manager)
    monkeypatch.setattr(route, "_lf_enabled", lambda: False)
    monkeypatch.setattr(settings, "legal_lex_v1_mode", "founder")

    def build(role, spy):
        install(monkeypatch, spy)
        orchestrator = Orchestrator(VectorSearchTool(retriever(legal_world())))
        app = FastAPI()
        app.include_router(route.router)
        user = {"role": role, "user_id": "u", "email": "desk@example.test"} if role else None
        app.dependency_overrides[route.get_current_user_optional] = lambda: user
        app.dependency_overrides[route.get_current_user] = lambda: user
        app.dependency_overrides[route.get_orchestrator] = lambda: orchestrator
        app.dependency_overrides[route.get_optional_database_pool] = lambda: None
        app.dependency_overrides[route._verify_wa_inbox_bot_profile_key] = lambda: False
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        return client, orchestrator

    return build


@pytest.mark.parametrize("role,allowed", [("Founder", True), ("admin", True), (None, False)])
@pytest.mark.parametrize("path", ["/api/agentic-rag/query", "/api/agentic-rag/stream"])
async def test_the_route_scope_reaches_the_tool(site, role, allowed, path):
    spy = Spy(HITS)
    client, orchestrator = site(role, spy)
    async with client:
        resp = await client.post(path, json={"query": QUESTION, "channel": "website"})
        assert resp.status_code == 200, resp.text
    assert orchestrator.seen == [allowed]
    assert len(spy.calls) == (1 if allowed else 0)


@pytest.mark.parametrize("role,allowed", [("Founder", True), ("team", False)])
async def test_the_workspace_stream_scope_reaches_the_tool(monkeypatch, site, role, allowed):
    from backend.app.routers import agentic_rag as route
    from backend.services.agents.team_agent_config import ROLE_ADMIN

    monkeypatch.setattr(route, "get_agent_role", lambda email: ROLE_ADMIN)
    monkeypatch.setattr(route, "build_agent_context", lambda **kw: {"email": kw["email"]})
    spy = Spy(HITS)
    client, orchestrator = site(role, spy)
    async with client:
        resp = await client.post("/api/agentic-rag/workspace-stream", json={"query": QUESTION})
        assert resp.status_code == 200, resp.text
    assert orchestrator.seen == [allowed]
    assert len(spy.calls) == (1 if allowed else 0)


async def test_scoped_stream_is_a_no_op_outside_founder_mode(monkeypatch):
    async def gen():
        yield 1

    monkeypatch.setattr(settings, "legal_lex_v1_mode", "on")
    stream = gen()
    assert lex_scope.scoped_stream(stream, {"role": "Founder"}) is stream
    await stream.aclose()


async def test_scoped_stream_leaves_no_scope_after_an_early_stop(monkeypatch):
    monkeypatch.setattr(settings, "legal_lex_v1_mode", "founder")

    async def gen():
        yield lex_scope.lex_allowed()
        yield lex_scope.lex_allowed()

    scoped = lex_scope.scoped_stream(gen(), {"role": "Founder"})
    assert await scoped.__anext__() is True
    assert lex_scope.lex_allowed() is False
    await scoped.aclose()
    assert lex_scope.lex_allowed() is False
