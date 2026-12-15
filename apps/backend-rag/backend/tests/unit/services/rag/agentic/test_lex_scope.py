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
from backend.services.rag.agentic.tools import AVAILABLE_COLLECTIONS, VectorSearchTool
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
    monkeypatch.setattr(lex_scope, "_bad_rule_logged", False)
    monkeypatch.setattr(lex_scope, "_bad_extra_logged", False)
    monkeypatch.setattr(settings, "legal_lex_v1_share_extra", "0")
    monkeypatch.setattr(settings, "legal_lex_v1_federated", "merge")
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


def lex_hit(norm, text, score, **meta):
    return {
        "id": "p-" + norm,
        "text": text,
        "metadata": {
            "document_id": norm,
            "title": "Norma lex",
            "url": "https://example.test/x",
            **meta,
        },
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

    async def __call__(self, question, limit, *, on, cfg, deadline):
        assert isinstance(deadline, float)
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


@pytest.mark.parametrize("rule", ["merge", "share"])
async def test_single_target_serves_lex_first_and_drops_only_returned_old_copies(
    monkeypatch, lex_on, caplog, rule
):
    monkeypatch.setattr(settings, "legal_lex_v1_federated", rule)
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


# --- PR-3: the federated `share` rule (LEGAL_LEX_V1_FEDERATED) ------------------------------


@pytest.mark.parametrize(
    "raw,want",
    [("merge", "merge"), ("share", "share"), (" SHARE ", "share"), ("Merge\n", "merge")],
)
def test_the_federated_rule_parses_case_and_whitespace(monkeypatch, raw, want):
    monkeypatch.setattr(settings, "legal_lex_v1_federated", raw)
    assert lex_scope.federated_rule() == want


def test_the_federated_rule_is_merge_when_unset():
    assert type(settings).model_fields["legal_lex_v1_federated"].default == "merge"


def test_an_unknown_rule_serves_merge_and_logs_once_without_the_raw_value(monkeypatch, caplog):
    monkeypatch.setattr(settings, "legal_lex_v1_federated", "s-h-a-r-e-secret")
    with caplog.at_level(logging.WARNING, logger=LOGGER):
        assert lex_scope.federated_rule() == "merge"
        assert lex_scope.federated_rule() == "merge"
    warned = [r.getMessage() for r in lines(caplog, "legal_lex_v1: unknown federated rule")]
    assert warned == ["legal_lex_v1: unknown federated rule, serving merge"]
    assert "s-h-a-r-e-secret" not in caplog.text


class RuleSpy:
    def __init__(self, real):
        self.real, self.calls = real, 0

    def __call__(self):
        self.calls += 1
        return self.real()


@pytest.fixture
def rule_spy(monkeypatch):
    spy = RuleSpy(lex_scope.federated_rule)
    monkeypatch.setattr(lex_scope, "federated_rule", spy)
    return spy


def pr2_federated_world():
    world = legal_world()
    world["bali_zero_pricing_hybrid"] = [legal("boosted pricing", 0.99, document_id="PRICE")]
    world["visa_oracle"] = [legal("visa twin", 0.6, document_id="UU_1_2099_X")]
    return world


# sha256 of the PR-2 federated (`merge`) output captured on base ad11ed3c: a digest, not a credential.
GOLDEN_MERGE_SHA256 = (
    "97686f7c7450ba5dbfe2b82a75488011672bd3ad3fbe24b68e449e0e3aa511d4"  # pragma: allowlist secret
)


@pytest.mark.parametrize("rule", [None, "merge"])
async def test_merge_output_is_byte_identical_to_pr2(monkeypatch, lex_on, rule):
    # Captured by running this world through `VectorSearchTool.execute` on ad11ed3c (mode `on`,
    # lex scores 0.52 / 0.51, top_k=8), before any line of this change existed.
    default = type(settings).model_fields["legal_lex_v1_federated"].default
    monkeypatch.setattr(settings, "legal_lex_v1_federated", default if rule is None else rule)
    install(monkeypatch, Spy(HITS))
    raw = await VectorSearchTool(retriever(pr2_federated_world())).execute(QUESTION, top_k=8)
    assert hashlib.sha256(raw.encode()).hexdigest() == GOLDEN_MERGE_SHA256


async def test_share_with_the_mode_off_calls_nothing(monkeypatch, rule_spy):
    monkeypatch.setattr(settings, "legal_lex_v1_federated", "share")
    spies = {"served_search": Spy(HITS), "_reader": MagicMock(), "_provider": MagicMock()}
    superseded = AsyncMock(return_value={})
    for name, spy in spies.items():
        monkeypatch.setattr(lex_served, name, spy)
    monkeypatch.setattr(lex_scope, "superseded_ids", superseded)
    world = share_world()
    off_raw = await VectorSearchTool(retriever(world)).execute(QUESTION, top_k=8)
    assert spies["served_search"].calls == []
    spies["_reader"].assert_not_called()
    spies["_provider"].assert_not_called()
    superseded.assert_not_called()
    assert rule_spy.calls == 0
    monkeypatch.setattr(settings, "legal_lex_v1_federated", "merge")
    assert await VectorSearchTool(retriever(world)).execute(QUESTION, top_k=8) == off_raw


@pytest.mark.parametrize(
    "kind,spy,timeout",
    [
        ("error", Spy(error=RuntimeError("secret detail")), None),
        ("timeout", Spy(HITS, wait=5), 0.05),
        ("busy", Spy(error=lex_served.LexBusy("busy")), None),
        ("empty", Spy([]), None),
    ],
)
async def test_share_fallbacks_serve_the_mode_off_output_and_the_pr2_line(
    monkeypatch, lex_on, caplog, rule_spy, kind, spy, timeout
):
    monkeypatch.setattr(settings, "legal_lex_v1_mode", "off")
    baseline = await VectorSearchTool(retriever(share_world())).execute(QUESTION, top_k=8)
    monkeypatch.setattr(settings, "legal_lex_v1_mode", "on")
    monkeypatch.setattr(settings, "legal_lex_v1_federated", "share")
    if timeout:
        monkeypatch.setattr(lex_scope, "SERVE_TIMEOUT_SECONDS", timeout)
    install(monkeypatch, spy)
    with caplog.at_level(logging.INFO, logger=LOGGER):
        got = await VectorSearchTool(retriever(share_world())).execute(QUESTION, top_k=8)
    assert got == baseline
    served = [r.getMessage() for r in lines(caplog, "legal_lex_v1 served mode=")]
    assert served == [
        f"legal_lex_v1 served mode=on scope=federated hits=0 dropped=0 lead=0 kept=0 fallback={kind}"
    ]
    assert rule_spy.calls == 1  # read once, before the fetch, to size it


def share_world():
    # Mode-off order at top_k=8: v1 t1 L1 t2 v2 k1 L2 t3 (k2 ninth): legal_unified at 2 and 6.
    return {
        "visa_oracle": [
            legal("visa v1", 0.99, document_id="V1"),
            legal("visa v2", 0.90, document_id="V2"),
        ],
        "legal_unified": [
            legal("legal L1", 0.95, document_id="PP_9_2099"),
            legal("legal L2", 0.85, document_id="PP_8_2099"),
        ],
        "tax_genius": [
            legal("tax t1", 0.97, document_id="T1"),
            legal("tax t2", 0.92, document_id="T2"),
            legal("tax t3", 0.80, document_id="T3"),
        ],
        "kbli_2025_final": [
            legal("kbli k1", 0.88, document_id="K1"),
            legal("kbli k2", 0.70, document_id="K2"),
        ],
    }


def sources(out):
    return [(s["snippet"], s["collection"]) for s in out["sources"]]


async def share_run(monkeypatch, world, hits, top_k=8):
    monkeypatch.setattr(settings, "legal_lex_v1_mode", "off")
    off = await run(VectorSearchTool(retriever(world)), top_k=top_k)
    monkeypatch.setattr(settings, "legal_lex_v1_mode", "on")
    monkeypatch.setattr(settings, "legal_lex_v1_federated", "share")
    install(monkeypatch, Spy(hits))
    return off, await run(VectorSearchTool(retriever(world)), top_k=top_k)


@pytest.mark.parametrize("lex_scores", [(0.51, 0.505), (0.999, 0.998)])
async def test_share_gives_the_legal_positions_to_lex_and_keeps_every_other_one(
    monkeypatch, lex_on, caplog, lex_scores
):
    # Below every other chunk or above all of them: the scores never decide the positions.
    hits = [
        lex_hit("UU-1-2099", "lex one", lex_scores[0]),
        lex_hit("UU-3-2099", "lex two", lex_scores[1]),
    ]
    with caplog.at_level(logging.INFO, logger=LOGGER):
        off, got = await share_run(monkeypatch, share_world(), hits)
    want = sources(off)
    assert [c for _, c in want].count("legal_unified") == 2
    assert [i for i, (_, c) in enumerate(want) if c == "legal_unified"] == [2, 6]
    want[2], want[6] = ("lex one", "legal_lex_v1"), ("lex two", "legal_lex_v1")
    assert sources(got) == want
    served = [r.getMessage() for r in lines(caplog, "legal_lex_v1 served mode=")]
    assert served == [
        "legal_lex_v1 served mode=on scope=share hits=2 dropped=0 lead=0 kept=2 fallback=none slots=2"
    ]


async def test_share_fills_a_slot_lex_cannot_fill_with_the_next_legal_chunk(
    monkeypatch, lex_on, caplog
):
    world = share_world()
    world["legal_unified"] = [
        legal("old copy A", 0.95, document_id="UU_1_2099_X"),
        legal("legal L2", 0.85, document_id="PP_8_2099"),
    ]
    with caplog.at_level(logging.INFO, logger=LOGGER):
        off, got = await share_run(monkeypatch, world, [lex_hit("UU-1-2099", "lex one", 0.5)])
    want = sources(off)
    want[2] = ("lex one", "legal_lex_v1")
    assert want[6] == ("legal L2", "legal_unified")
    assert sources(got) == want
    served = [r.getMessage() for r in lines(caplog, "legal_lex_v1 served mode=")]
    assert served == [
        "legal_lex_v1 served mode=on scope=share hits=1 dropped=1 lead=0 kept=1 fallback=none slots=2"
    ]


@pytest.mark.parametrize(
    "old_chunk",
    [
        legal("old copy", 0.95, document_id="UU_3_2099_X"),
        legal("old copy", 0.95, chapter_id="UU_3_2099_X"),
        legal("old copy", 0.95, chapter_id="UU_3_2099_X_BAB_III", document_id="UU_3_2099_X"),
    ],
)
async def test_an_old_copy_of_a_returned_norm_never_fills_a_slot(monkeypatch, lex_on, old_chunk):
    # The old copy ranks first among the legal chunks, so only its exclusion keeps it out.
    world = share_world()
    world["legal_unified"] = [old_chunk, legal("legal L1", 0.85, document_id="PP_9_2099")]
    off, got = await share_run(monkeypatch, world, [lex_hit("UU-3-2099", "lex two", 0.5)])
    want = sources(off)
    assert want[2] == ("old copy", "legal_unified")
    want[2] = ("lex two", "legal_lex_v1")
    assert want[6] == ("legal L1", "legal_unified")
    assert sources(got) == want


async def test_a_legal_chunk_beyond_top_k_fills_a_slot_when_the_lex_hits_run_out(
    monkeypatch, lex_on
):
    world = {
        "visa_oracle": [legal("visa v1", 0.99, document_id="V1")],
        "legal_unified": [
            legal("old copy A", 0.95, document_id="UU_1_2099_X"),
            legal("old copy B", 0.85, document_id="UU_1_2099_X"),
            legal("legal L3", 0.75, document_id="PP_7_2099"),
        ],
        "tax_genius": [
            legal("tax t1", 0.90, document_id="T1"),
            legal("tax t2", 0.80, document_id="T2"),
        ],
    }
    off, got = await share_run(monkeypatch, world, [lex_hit("UU-1-2099", "lex one", 0.5)], top_k=4)
    assert [t for t, _ in sources(off)] == ["visa v1", "old copy A", "tax t1", "old copy B"]
    assert sources(got) == [
        ("visa v1", "visa_oracle"),
        ("lex one", "legal_lex_v1"),
        ("tax t1", "tax_genius"),
        ("legal L3", "legal_unified"),
    ]


async def test_a_lex_hit_with_the_head_of_a_kept_chunk_is_skipped(monkeypatch, lex_on):
    shared = "Shared head " * 10
    world = share_world()
    world["tax_genius"][0] = legal(shared + "tax", 0.97, document_id="T1")
    hits = [lex_hit("UU-1-2099", shared + "lex twin", 0.51), lex_hit("UU-3-2099", "lex two", 0.505)]
    off, got = await share_run(monkeypatch, world, hits)
    want = sources(off)
    want[2], want[6] = ("lex two", "legal_lex_v1"), ("legal L1", "legal_unified")
    assert sources(got) == want


async def test_two_lex_hits_of_one_header_take_one_slot(monkeypatch, lex_on):
    header = "[UU-1-2099 · Undang-Undang tentang Perseroan Terbatas · Pasal] " * 2
    hits = [
        lex_hit("UU-1-2099", header + "Pasal 7", 0.51),
        lex_hit("UU-1-2099", header + "Pasal 8", 0.509),
        lex_hit("UU-3-2099", "lex two", 0.505),
    ]
    off, got = await share_run(monkeypatch, share_world(), hits)
    want = sources(off)
    want[2], want[6] = (header + "Pasal 7", "legal_lex_v1"), ("lex two", "legal_lex_v1")
    assert sources(got) == want


def annex_hit(row, text, score):
    return lex_hit("PP-28-2099-LAMPIRAN-" + row, text, score, domain=lex_scope.ANNEX_DOMAIN)


async def test_a_second_annex_row_gives_its_slot_to_the_next_lex_hit(monkeypatch, lex_on):
    hits = [
        annex_hit("IA", "annex row one", 0.51),
        annex_hit("II", "annex row two", 0.509),
        lex_hit("UU-3-2099", "lex two", 0.505),
    ]
    off, got = await share_run(monkeypatch, share_world(), hits)
    want = sources(off)
    want[2], want[6] = ("annex row one", "legal_lex_v1"), ("lex two", "legal_lex_v1")
    assert sources(got) == want


async def test_an_annex_row_after_a_norm_still_takes_the_second_slot(monkeypatch, lex_on):
    hits = [
        lex_hit("UU-3-2099", "lex two", 0.51),
        annex_hit("IA", "annex row one", 0.509),
        annex_hit("II", "annex row two", 0.505),
    ]
    off, got = await share_run(monkeypatch, share_world(), hits)
    want = sources(off)
    want[2], want[6] = ("lex two", "legal_lex_v1"), ("annex row one", "legal_lex_v1")
    assert sources(got) == want


async def test_annex_rows_alone_leave_the_next_slot_to_a_legal_chunk(monkeypatch, lex_on):
    # The cap reads lex hits only: a legal_unified chunk with the annex domain still fills.
    world = share_world()
    world["legal_unified"][0]["metadata"]["domain"] = lex_scope.ANNEX_DOMAIN
    hits = [annex_hit("IA", "annex row one", 0.51), annex_hit("II", "annex row two", 0.509)]
    off, got = await share_run(monkeypatch, world, hits)
    want = sources(off)
    want[2], want[6] = ("annex row one", "legal_lex_v1"), ("legal L1", "legal_unified")
    assert sources(got) == want


def band(code, risk):
    return f"[PP 28/2099 Lampiran I.L · KBLI {code} · Kecil · {risk} · Hotel]\nJudul KBLI: Hotel"


async def test_a_second_band_of_the_same_annex_row_takes_the_second_slot(monkeypatch, lex_on):
    hits = [
        annex_hit("IJ", band("55110", "Menengah Tinggi"), 0.51),
        annex_hit("IJ", band("55110", "Menengah Rendah"), 0.509),
        lex_hit("UU-3-2099", "lex two", 0.505),
    ]
    off, got = await share_run(monkeypatch, share_world(), hits)
    want = sources(off)
    want[2], want[6] = (hits[0]["text"], "legal_lex_v1"), (hits[1]["text"], "legal_lex_v1")
    assert sources(got) == want


async def test_a_row_of_another_code_or_another_annex_is_still_capped(monkeypatch, lex_on):
    hits = [
        annex_hit("IJ", band("55110", "Menengah Tinggi"), 0.51),
        annex_hit("IJ", band("55120", "Menengah Tinggi"), 0.509),
        annex_hit("IG", band("55110", "Menengah Rendah"), 0.508),
        lex_hit("UU-3-2099", "lex two", 0.505),
    ]
    off, got = await share_run(monkeypatch, share_world(), hits)
    want = sources(off)
    want[2], want[6] = (hits[0]["text"], "legal_lex_v1"), ("lex two", "legal_lex_v1")
    assert sources(got) == want


async def test_a_slot_nothing_can_fill_is_removed_and_the_rest_keeps_its_order(
    monkeypatch, lex_on, caplog
):
    world = share_world()
    world["legal_unified"] = [
        legal("old copy A", 0.95, document_id="UU_1_2099_X"),
        legal("old copy B", 0.85, document_id="UU_1_2099_X"),
    ]
    with caplog.at_level(logging.INFO, logger=LOGGER):
        off, got = await share_run(monkeypatch, world, [lex_hit("UU-1-2099", "lex one", 0.5)])
    want = sources(off)
    want[2] = ("lex one", "legal_lex_v1")
    del want[6]
    assert sources(got) == want
    assert len(got["sources"]) == 7
    served = [r.getMessage() for r in lines(caplog, "legal_lex_v1 served mode=")]
    assert served[0].endswith(" kept=1 fallback=none slots=2")


async def test_share_with_no_legal_position_serves_the_mode_off_output(monkeypatch, lex_on, caplog):
    world = share_world()
    world["legal_unified"] = [legal("legal low", 0.10, document_id="PP_9_2099")]
    world["balizero_news"] = [legal("news n1", 0.60, document_id="N1")]
    with caplog.at_level(logging.INFO, logger=LOGGER):
        off, got = await share_run(monkeypatch, world, HITS)
    assert sources(got) == sources(off)
    assert "legal_unified" not in [c for _, c in sources(off)]
    served = [r.getMessage() for r in lines(caplog, "legal_lex_v1 served mode=")]
    assert served == [
        "legal_lex_v1 served mode=on scope=share hits=2 dropped=0 lead=0 kept=0 fallback=none slots=0"
    ]


async def test_share_leaves_a_single_legal_target_to_the_pr2_rule(
    monkeypatch, lex_on, caplog, rule_spy
):
    monkeypatch.setattr(settings, "legal_lex_v1_federated", "share")
    install(monkeypatch, Spy(HITS))
    with caplog.at_level(logging.INFO, logger=LOGGER):
        out = await run(
            VectorSearchTool(retriever(legal_world())), collection="legal_unified", top_k=5
        )
    assert order(out) == ["lex one", "lex two", "superseded elsewhere", "plain D", "plain E"]
    served = [r.getMessage() for r in lines(caplog, "legal_lex_v1 served mode=")]
    assert served == [
        "legal_lex_v1 served mode=on scope=single hits=2 dropped=2 lead=2 kept=2 fallback=none"
    ]
    assert rule_spy.calls == 0


def chunk(text, collection, doc=None):
    meta = {"document_id": doc} if doc else {}
    return {"text": text, "metadata": meta, "_source_collection": collection}


def heads(chunks):
    return [c["text"] if isinstance(c, dict) else c.text for c in chunks]


def test_share_positions_rules_on_plain_lists():
    base = [
        chunk("a", "visa_oracle"),
        chunk("L1", "legal_unified", "PP_9_2099"),
        chunk("old", "legal_unified", "UU_1_2099_X"),
        chunk("b", "tax_genius"),
        chunk("L2", "legal_unified", "PP_8_2099"),
    ]
    lex = [chunk("x", "legal_lex_v1", "UU-1-2099")]
    old = frozenset({"UU_1_2099_X"})
    got, slots, dropped = lex_scope.share_positions(base, 4, lex, old)
    assert (heads(got), slots, dropped) == (["a", "x", "L1", "b"], 2, 1)
    got, slots, dropped = lex_scope.share_positions(base, 50, lex, old)
    assert (heads(got), slots, dropped) == (["a", "x", "L1", "b", "L2"], 3, 1)
    got, slots, dropped = lex_scope.share_positions(base, 2, [], old)
    assert (heads(got), slots, dropped) == (["a", "L1"], 1, 1)
    got, slots, dropped = lex_scope.share_positions(base[:1], 8, lex, old)
    assert (heads(got), slots, dropped) == (["a"], 0, 0)
    assert lex_scope.share_positions([], 8, lex, old) == ([], 0, 0)
    twins = [chunk("a", "legal_lex_v1"), chunk("x", "legal_lex_v1"), chunk("x", "legal_lex_v1")]
    all_old = frozenset({"UU_1_2099_X", "PP_9_2099", "PP_8_2099"})
    got, slots, dropped = lex_scope.share_positions(base, 4, twins, all_old)
    assert (heads(got), slots, dropped) == (["a", "x", "b"], 2, 3)


def annex_chunk(text, doc):
    item = chunk(text, "legal_lex_v1", doc)
    item["metadata"]["domain"] = lex_scope.ANNEX_DOMAIN
    return item


def test_share_positions_counts_annex_rows_not_chunks():
    base = [
        chunk("a", "visa_oracle"),
        chunk("L1", "legal_unified", "PP_9_2099"),
        chunk("L2", "legal_unified", "PP_8_2099"),
    ]
    lex = [chunk("x", "legal_lex_v1", "UU-1-2099")]
    # Two chunks whose heads name no code are two rows, even in one annex document.
    no_code = [
        annex_chunk("Lampiran II part one", "QD-II"),
        annex_chunk("Lampiran II part two", "QD-II"),
    ]
    got, _, _ = lex_scope.share_positions(base, 3, no_code + lex, frozenset())
    assert heads(got) == ["a", "Lampiran II part one", "x"]
    # A head already served elsewhere is skipped before the cap counts it.
    seen_twice = [annex_chunk("a", "QD-II"), annex_chunk(band("55110", "Tinggi"), "IJ")]
    got, _, _ = lex_scope.share_positions(base, 3, seen_twice + lex, frozenset())
    assert heads(got) == ["a", band("55110", "Tinggi"), "x"]


def test_share_positions_keeps_a_non_dict_chunk_where_it_was():
    class Row:
        text = "row"

    row = Row()
    base = [row, chunk("L1", "legal_unified", "PP_9_2099")]
    got, slots, _ = lex_scope.share_positions(base, 8, [chunk("x", "legal_lex_v1")], frozenset())
    assert got[0] is row and heads(got) == ["row", "x"] and slots == 1


# --- share takes the whole reranked pool (PR-5) --------------------------------------------


def test_the_share_limit_is_the_rerank_pool():
    assert lex_scope.SHARE_LIMIT == lex_served.RERANK_POOL == 100


def test_the_rerank_budget_leaves_half_the_served_budget_to_embed_and_query():
    assert lex_served.RERANK_TIMEOUT_SECONDS == 3.0
    assert lex_served.RERANK_TIMEOUT_SECONDS <= lex_scope.SERVE_TIMEOUT_SECONDS / 2


@pytest.mark.parametrize(
    "single,top_k,share_rule,want",
    [
        (True, 8, False, 5),
        (True, 8, True, 5),
        (True, 3, False, 3),
        (True, 1, True, 1),
        (False, 8, False, 5),
        (False, 3, False, 5),
        (False, 8, True, 100),
        (False, 3, True, 100),
    ],
)
def test_fetch_limit_table(single, top_k, share_rule, want):
    assert lex_scope.fetch_limit(single, top_k, share_rule) == want


@pytest.mark.parametrize(
    "rule,kwargs,want",
    [
        ("share", {"top_k": 8}, 100),
        ("merge", {"top_k": 8}, 5),
        ("share", {"top_k": 3, "collection": "legal_unified"}, 3),
        ("merge", {"top_k": 3, "collection": "legal_unified"}, 3),
        ("share", {"top_k": 8, "collection": "legal_unified"}, 5),
    ],
)
async def test_the_tool_fetches_the_limit_its_rule_asks_for(
    monkeypatch, lex_on, rule, kwargs, want
):
    monkeypatch.setattr(settings, "legal_lex_v1_federated", rule)
    spy = install(monkeypatch, Spy(HITS))
    await run(VectorSearchTool(retriever(share_world())), **kwargs)
    assert spy.calls == [(QUESTION, want)]


def test_share_positions_fills_the_second_slot_from_the_longer_lex_list():
    header = "[UU 1/2099 · Judul panjang yang sama untuk semua pasal dari satu norma, lebih dari seratus huruf · "
    same = [chunk(f"{header}Pasal {n}] isi", "legal_lex_v1", "UU-1-2099") for n in range(1, 6)]
    new = chunk("[PP 9/2099 · Judul lain · Pasal 1] isi", "legal_lex_v1", "PP-9-2099")
    assert len({c["text"][:100] for c in same}) == 1
    base = [
        chunk("a", "visa_oracle"),
        chunk("L1", "legal_unified", "PP_9_2099"),
        chunk("L2", "legal_unified", "PP_8_2099"),
    ]
    got, _, _ = lex_scope.share_positions(base, 8, same, frozenset())
    # Five hits, one head: the second slot falls back to a legal_unified chunk.
    assert heads(got) == ["a", same[0]["text"], "L1"]
    got, _, _ = lex_scope.share_positions(base, 8, [*same, new], frozenset())
    assert heads(got) == ["a", same[0]["text"], new["text"]]


# --- LEGAL_LEX_V1_SHARE_EXTRA ---------------------------------------------------------------


def extra_base():
    return [
        chunk("a", "visa_oracle"),
        chunk("L1", "legal_unified", "PP_9_2099"),
        chunk("b", "tax_genius"),
        chunk("L2", "legal_unified", "PP_8_2099"),
        chunk("c", "visa_oracle"),
    ]


def lex_list(*names):
    return [chunk(name, "legal_lex_v1", "UU-1-2099") for name in names]


@pytest.mark.parametrize("hits", [[], ["x"], ["x", "y"], ["x", "y", "z", "w"]])
def test_extra_zero_equals_the_call_without_it(hits):
    lex = lex_list(*hits)
    assert lex_scope.share_positions(extra_base(), 8, lex, frozenset(), 0) == (
        lex_scope.share_positions(extra_base(), 8, lex, frozenset())
    )


def test_a_negative_extra_adds_nothing():
    lex = lex_list("x", "y", "z", "w", "v")
    want = lex_scope.share_positions(extra_base(), 8, lex, frozenset(), 0)
    assert lex_scope.share_positions(extra_base(), 8, lex, frozenset(), -5) == want


def test_extra_zero_keeps_todays_positions():
    got, slots, _ = lex_scope.share_positions(
        extra_base(), 8, lex_list("x", "y", "z"), frozenset(), 0
    )
    assert (heads(got), slots) == (["a", "x", "b", "y", "c"], 2)


@pytest.mark.parametrize(
    "extra,want",
    [
        (1, ["a", "x", "b", "y", "z", "c"]),
        (2, ["a", "x", "b", "y", "z", "w", "c"]),
    ],
)
def test_extra_lands_right_after_the_last_legal_position_in_lex_order(extra, want):
    got, slots, dropped = lex_scope.share_positions(
        extra_base(), 8, lex_list("x", "y", "z", "w", "v"), frozenset(), extra
    )
    assert (heads(got), slots, dropped) == (want, 2, 0)


def test_extra_follows_the_last_legal_position_not_the_end_of_the_top():
    base = [chunk("L1", "legal_unified", "PP_9_2099"), *[chunk(n, "visa_oracle") for n in "abc"]]
    got, slots, _ = lex_scope.share_positions(base, 8, lex_list("x", "y"), frozenset(), 1)
    assert (heads(got), slots) == (["x", "y", "a", "b", "c"], 1)


def test_no_legal_position_adds_nothing():
    base = [chunk("a", "visa_oracle"), chunk("b", "tax_genius")]
    got, slots, _ = lex_scope.share_positions(base, 8, lex_list("x", "y"), frozenset(), 0)
    assert (heads(got), slots) == (["a", "b"], 0)


def test_fewer_lex_hits_than_slots_plus_extra_adds_only_what_exists():
    got, slots, _ = lex_scope.share_positions(
        extra_base(), 8, lex_list("x", "y", "z"), frozenset(), 3
    )
    assert (heads(got), slots) == (["a", "x", "b", "y", "z", "c"], 2)


def test_extra_never_takes_a_legal_unified_leftover():
    base = [*extra_base(), chunk("L3", "legal_unified", "PP_7_2099")]
    got, slots, _ = lex_scope.share_positions(base, 5, lex_list("x"), frozenset(), 2)
    # One lex hit, two slots: the second slot takes a leftover as today, the extras stay empty.
    assert (heads(got), slots) == (["a", "x", "b", "L1", "c"], 2)


def test_a_lex_hit_with_a_head_already_in_the_list_is_not_added_as_extra():
    base = [*extra_base()]
    lex = [
        *lex_list("x", "y"),
        chunk("a", "legal_lex_v1", "UU-1-2099"),
        chunk("x", "legal_lex_v1", "UU-1-2099"),
        *lex_list("z"),
    ]
    got, _, _ = lex_scope.share_positions(base, 8, lex, frozenset(), 1)
    assert heads(got) == ["a", "x", "b", "y", "z", "c"]


def test_the_annex_cap_holds_across_slots_and_extras():
    annex = [
        annex_chunk("[PP 28/2099 · Lampiran I · KBLI 11111 band 1]", "PP-28-2099-LAMPIRAN-IA"),
        annex_chunk("[PP 28/2099 · Lampiran I · KBLI 22222 band 1]", "PP-28-2099-LAMPIRAN-IA"),
        annex_chunk("[PP 28/2099 · Lampiran I · KBLI 33333 band 1]", "PP-28-2099-LAMPIRAN-IA"),
    ]
    lex = [annex[0], annex[1], *lex_list("x", "y", "z"), annex[2]]
    got, _, _ = lex_scope.share_positions(extra_base(), 8, lex, frozenset(), 2)
    assert heads(got) == ["a", annex[0]["text"], "b", "x", "y", "z", "c"]
    assert sum(1 for c in got if lex_scope._is_annex_row(c)) == 1


def test_a_second_band_of_the_capped_annex_row_still_passes_as_extra():
    band1 = annex_chunk("[PP 28/2099 · Lampiran I · KBLI 11111 band 1]", "PP-28-2099-LAMPIRAN-IA")
    band2 = annex_chunk("[PP 28/2099 · Lampiran I · KBLI 11111 band 2]", "PP-28-2099-LAMPIRAN-IA")
    got, _, _ = lex_scope.share_positions(
        extra_base(), 8, [band1, *lex_list("x"), band2], frozenset(), 1
    )
    assert heads(got) == ["a", band1["text"], "b", "x", band2["text"], "c"]


@pytest.mark.parametrize("raw,want", [(0, 0), (1, 1), (3, 3), ("2", 2), (" 2 ", 2)])
def test_share_extra_reads_an_integer_in_range(monkeypatch, caplog, raw, want):
    monkeypatch.setattr(settings, "legal_lex_v1_share_extra", raw)
    with caplog.at_level(logging.WARNING, logger=LOGGER):
        assert lex_scope.share_extra() == want
    assert not lines(caplog, "legal_lex_v1: bad share_extra")


def test_share_extra_is_zero_when_unset():
    field = type(settings).model_fields["legal_lex_v1_share_extra"]
    assert field.default == "0"
    # A str, so a non-numeric env value must not fail Settings validation and stop the boot.
    assert field.annotation is str
    assert lex_scope.share_extra() == 0


@pytest.mark.parametrize("raw", [-1, 4, 99, "abc-ZZQX7", "1.5", 1.5, None, True, ""])
def test_a_bad_or_out_of_range_share_extra_serves_zero_and_logs_once(monkeypatch, caplog, raw):
    monkeypatch.setattr(settings, "legal_lex_v1_share_extra", raw)
    with caplog.at_level(logging.WARNING, logger=LOGGER):
        assert lex_scope.share_extra() == 0
        assert lex_scope.share_extra() == 0
    warned = [r.getMessage() for r in lines(caplog, "legal_lex_v1: bad share_extra")]
    assert warned == ["legal_lex_v1: bad share_extra, serving 0"]
    assert "ZZQX7" not in caplog.text


async def test_the_tool_passes_the_setting_to_the_share_rule(monkeypatch, lex_on, caplog):
    hits = [
        lex_hit("UU-1-2099", "lex one", 0.51),
        lex_hit("UU-3-2099", "lex two", 0.505),
        lex_hit("UU-7-2099", "lex three", 0.5),
    ]
    monkeypatch.setattr(settings, "legal_lex_v1_share_extra", 1)
    with caplog.at_level(logging.INFO, logger=LOGGER):
        off, got = await share_run(monkeypatch, share_world(), hits)
    want = sources(off)
    want[2], want[6] = ("lex one", "legal_lex_v1"), ("lex two", "legal_lex_v1")
    want.insert(7, ("lex three", "legal_lex_v1"))
    assert sources(got) == want
    assert len(sources(got)) == len(sources(off)) + 1
    served = [r.getMessage() for r in lines(caplog, "legal_lex_v1 served mode=")]
    assert served == [
        "legal_lex_v1 served mode=on scope=share hits=3 dropped=0 lead=0 kept=3 fallback=none slots=2"
    ]


# --- share with no legal position: LEGAL_LEX_V1_SHARE_EXTRA still serves lex rows ------------


def no_slot_base():
    return [
        chunk("a", "visa_oracle"),
        chunk("b", "tax_genius"),
        chunk("c", "kbli_2025_final"),
    ]


def lex_rows(n):
    return [chunk(f"x{i}", "legal_lex_v1", f"UU-{i}-2099") for i in range(1, n + 1)]


def test_share_positions_without_a_legal_position_appends_one_lex_hit_for_extra_one():
    got, slots, dropped = lex_scope.share_positions(
        no_slot_base(), 8, lex_rows(3), frozenset(), extra=1
    )
    assert (heads(got), slots, dropped) == (["a", "b", "c", "x1"], 0, 0)


def test_share_positions_without_a_legal_position_appends_extra_hits_in_lex_order():
    got, slots, _ = lex_scope.share_positions(no_slot_base(), 8, lex_rows(5), frozenset(), extra=3)
    assert (heads(got), slots) == (["a", "b", "c", "x1", "x2", "x3"], 0)


def test_share_positions_without_a_legal_position_skips_a_head_already_in_top():
    lex = [chunk("b", "legal_lex_v1", "UU-9-2099"), *lex_rows(2), chunk("x1", "legal_lex_v1")]
    got, _, _ = lex_scope.share_positions(no_slot_base(), 8, lex, frozenset(), extra=2)
    assert heads(got) == ["a", "b", "c", "x1", "x2"]


def test_share_positions_without_a_legal_position_applies_the_annex_cap():
    lex = [
        annex_chunk(band("55110", "Tinggi"), "IJ"),
        annex_chunk(band("55120", "Tinggi"), "IJ"),
        annex_chunk(band("55110", "Rendah"), "IJ"),
        annex_chunk("Lampiran without a code", "IJ"),
        *lex_rows(1),
    ]
    got, slots, _ = lex_scope.share_positions(no_slot_base(), 8, lex, frozenset(), extra=3)
    assert slots == 0
    assert heads(got) == [
        "a",
        "b",
        "c",
        band("55110", "Tinggi"),
        band("55110", "Rendah"),
        "x1",
    ]


def test_share_positions_without_a_legal_position_or_lex_hits_is_the_top():
    got, slots, dropped = lex_scope.share_positions(no_slot_base(), 2, [], frozenset(), extra=1)
    assert (heads(got), slots, dropped) == (["a", "b"], 0, 0)


@pytest.mark.parametrize("extra", [0, -1])
def test_share_positions_without_a_legal_position_and_no_extra_is_the_mode_off_list(extra):
    got, slots, dropped = lex_scope.share_positions(
        no_slot_base(), 8, lex_rows(3), frozenset(), extra=extra
    )
    assert (heads(got), slots, dropped) == (["a", "b", "c"], 0, 0)


def test_share_positions_without_a_legal_position_never_appends_a_non_lex_hit():
    mixed = [chunk("L9", "legal_unified", "PP_1_2099"), *lex_rows(1)]
    got, _, _ = lex_scope.share_positions(no_slot_base(), 8, mixed, frozenset(), extra=2)
    assert heads(got) == ["a", "b", "c", "x1"]


async def test_share_serves_one_lex_row_after_the_list_when_no_legal_position_exists(
    monkeypatch, lex_on, caplog
):
    world = {
        "bali_zero_pricing_hybrid": [
            legal("price p1", 0.99, document_id="P1"),
            legal("price p2", 0.90, document_id="P2"),
        ],
        "visa_oracle": [legal("visa v1", 0.95, document_id="V1")],
        "tax_genius": [legal("tax t1", 0.80, document_id="T1")],
    }
    hits = [lex_hit("UU-1-2099", "lex one", 0.51), lex_hit("UU-3-2099", "lex two", 0.505)]
    monkeypatch.setattr(settings, "legal_lex_v1_share_extra", 1)
    with caplog.at_level(logging.INFO, logger=LOGGER):
        off, got = await share_run(monkeypatch, world, hits)
    assert "legal_unified" not in [c for _, c in sources(off)]
    assert sources(got) == [*sources(off), ("lex one", "legal_lex_v1")]
    assert sources(got)[0][1] == sources(off)[0][1] == "bali_zero_pricing_hybrid"
    served = [r.getMessage() for r in lines(caplog, "legal_lex_v1 served mode=")]
    assert served == [
        "legal_lex_v1 served mode=on scope=share hits=2 dropped=0 lead=0 kept=1 fallback=none slots=0"
    ]


# --- upstream failure under `share`: an empty list after a failed collection is an outage ---


def failing_retriever(by_collection, failing, error):
    stub = MagicMock()

    async def search(query, user_level, limit, collection_override):
        if collection_override in failing:
            raise error
        return {"results": deepcopy(by_collection.get(collection_override, []))}

    stub.hybrid_search_with_reranking = AsyncMock(side_effect=search)
    return stub


async def share_failing_run(monkeypatch, retr):
    monkeypatch.setattr(settings, "legal_lex_v1_mode", "on")
    monkeypatch.setattr(settings, "legal_lex_v1_federated", "share")
    monkeypatch.setattr(settings, "legal_lex_v1_share_extra", 1)
    install(monkeypatch, Spy([lex_hit("UU-1-2099", "lex one", 0.51)]))
    return await run(VectorSearchTool(retr))


async def test_share_all_collections_failing_returns_no_source_and_names_the_outage(
    monkeypatch, lex_on, caplog
):
    retr = failing_retriever({}, set(AVAILABLE_COLLECTIONS), AttributeError("no search"))
    with caplog.at_level(logging.INFO):
        got = await share_failing_run(monkeypatch, retr)
    assert got["sources"] == []
    served = [r.getMessage() for r in lines(caplog, "legal_lex_v1 served mode=")]
    assert served == [
        "legal_lex_v1 served mode=on scope=share hits=1 dropped=0 lead=0 kept=0 "
        "fallback=upstream_error slots=0"
    ]
    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert errors == [
        f"vector search degraded: all {len(AVAILABLE_COLLECTIONS)} legacy collections failed"
    ]


async def test_share_one_failing_and_the_rest_empty_returns_no_source(monkeypatch, lex_on, caplog):
    retr = failing_retriever({}, {"tax_genius"}, RuntimeError("down"))
    with caplog.at_level(logging.INFO):
        got = await share_failing_run(monkeypatch, retr)
    assert got["sources"] == []
    served = [r.getMessage() for r in lines(caplog, "legal_lex_v1 served mode=")]
    assert len(served) == 1 and "fallback=upstream_error" in served[0]
    assert [r for r in caplog.records if r.levelno == logging.ERROR] == []


async def test_share_no_failure_and_an_empty_list_still_serves_the_lex_row(
    monkeypatch, lex_on, caplog
):
    retr = failing_retriever({}, set(), RuntimeError("unused"))
    with caplog.at_level(logging.INFO):
        got = await share_failing_run(monkeypatch, retr)
    assert sources(got) == [("lex one", "legal_lex_v1")]
    served = [r.getMessage() for r in lines(caplog, "legal_lex_v1 served mode=")]
    assert served == [
        "legal_lex_v1 served mode=on scope=share hits=1 dropped=0 lead=1 kept=1 "
        "fallback=none slots=0"
    ]


async def test_share_one_failing_with_rows_from_the_others_keeps_the_lex_row(
    monkeypatch, lex_on, caplog
):
    world = {"visa_oracle": [legal("visa v1", 0.99, document_id="V1")]}
    with caplog.at_level(logging.INFO):
        got = await share_failing_run(
            monkeypatch, failing_retriever(world, {"tax_genius"}, RuntimeError("down"))
        )
    assert sources(got) == [("visa v1", "visa_oracle"), ("lex one", "legal_lex_v1")]
    served = [r.getMessage() for r in lines(caplog, "legal_lex_v1 served mode=")]
    assert len(served) == 1 and "fallback=none" in served[0]


async def test_share_a_timeout_counts_as_a_failure_like_an_exception(monkeypatch, lex_on, caplog):
    retr = failing_retriever({}, {"tax_genius"}, asyncio.TimeoutError())
    with caplog.at_level(logging.INFO):
        got = await share_failing_run(monkeypatch, retr)
    assert got["sources"] == []
    served = [r.getMessage() for r in lines(caplog, "legal_lex_v1 served mode=")]
    assert len(served) == 1 and "fallback=upstream_error" in served[0]


# --- start-up warm-up -----------------------------------------------------------------------


async def test_warm_pays_the_ready_check_and_the_map_once(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    pin(tmp_path, monkeypatch)
    monkeypatch.setattr(settings, "legal_lex_v1_mode", "on")
    checks = []
    monkeypatch.setattr(lex_served, "_reader", lambda cfg: object())
    monkeypatch.setattr(lex_v1, "ensure_collection", lambda db, create: checks.append(create))
    monkeypatch.setattr(
        lex_v1, "read_marker", lambda *a: {"kind": "ready", "contract": lex_v1.CONTRACT}
    )

    def no_voyage(cfg):
        raise AssertionError("the warm-up must not call Voyage")

    monkeypatch.setattr(lex_served, "_provider", no_voyage)
    await lex_scope.warm()
    assert checks == [False] and lex_served._ready_ok is True
    assert set(lex_scope._supersedes) == set(MAPPING)
    assert [r.getMessage().split(" ms=")[0] for r in lines(caplog, "legal_lex_v1 warm")] == [
        "legal_lex_v1 warm=ok"
    ]
    await lex_scope.warm()
    assert checks == [False]


async def test_warm_does_nothing_when_the_index_is_off(monkeypatch, caplog):
    caplog.set_level(logging.INFO)

    async def never(cfg):
        raise AssertionError("mode off must not touch the index")

    monkeypatch.setattr(lex_served, "warm", never)
    await lex_scope.warm()
    assert lines(caplog) == [] and lex_scope._supersedes is None


@pytest.mark.parametrize("kind", ["error", "slow"])
async def test_a_failed_warm_is_logged_and_leaves_the_first_question_as_before(
    monkeypatch, caplog, kind
):
    monkeypatch.setattr(settings, "legal_lex_v1_mode", "on")
    monkeypatch.setattr(lex_scope, "WARM_TIMEOUT_SECONDS", 0.05)

    async def broken(cfg):
        if kind == "error":
            raise lex_v1.LexError("secret detail")
        await asyncio.sleep(30)

    monkeypatch.setattr(lex_served, "warm", broken)
    await asyncio.wait_for(lex_scope.warm(), timeout=5)
    (line,) = lines(caplog, "legal_lex_v1 warm")
    want = "LexError" if kind == "error" else "TimeoutError"
    assert line.getMessage() == f"legal_lex_v1 warm=failed: {want}"
    assert lex_served._ready_ok is False and lex_scope._supersedes is None
