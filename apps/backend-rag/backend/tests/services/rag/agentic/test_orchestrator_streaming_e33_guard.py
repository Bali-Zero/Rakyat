"""The streamed ReAct path runs the E33 claim guard like the non-streaming one.

Streamed tokens cannot be retracted, so on a violation the safe fallback note
follows as one more ``token`` event, the outcome rides on a ``metadata`` event
before ``done``, and analytics persists the guarded text. A clean answer adds
no event at all.
"""

import asyncio
from types import SimpleNamespace

import pytest

from backend.services.rag.agentic import orchestrator_core
from backend.services.rag.agentic.orchestrator_streaming_core import OrchestratorStreamingCore
from backend.services.tools.definitions import AgentState
from backend.services.visa_check.e33_claim_guard import E33_ABSTAIN_REASON, E33_SAFE_FALLBACK_NOTE

BAD = (
    "About the E33 Second Home visa: you can place the USD 130,000 deposit at any Indonesian bank."
)
CLEAN = "About the E33 Second Home visa: the deposit is placed with a designated state bank."


class _Manager:
    def create_done_event(self, *, execution_time, route_used, **kwargs):
        return {"type": "done", "data": {"route_used": route_used, **kwargs}}

    def create_initial_status_event(self, correlation_id):
        return {"type": "status", "data": {}}

    def create_error_event(self, *, error_type, message, correlation_id):
        return {"type": "error", "data": {"message": message}}

    async def process_event_stream(self, *, event_generator, **_kwargs):
        async for event in event_generator:
            yield event


class _Engine:
    tool_map: dict = {}

    def __init__(self, state):
        self._state = state

    async def execute_react_loop_stream(self, **_kwargs):
        text = self._state.final_answer
        for i in range(0, len(text), 20):
            yield {"type": "token", "data": text[i : i + 20]}


class _Metrics:
    def extract_collections_from_state(self, _state):
        return []

    def extract_sources_from_state(self, _state):
        return []


class _Core:
    db_pool = None

    def __init__(self, state):
        self.reasoning_engine = _Engine(state)
        self.llm_gateway = SimpleNamespace(create_chat_with_history=lambda **_k: object())
        self.metrics_manager = _Metrics()
        self._state = state

    async def prepare_query_context(self, **_k):
        return ({"profile": None}, [], {}, "", None)

    async def check_gates_and_cache(self, **_k):
        return None

    async def prepare_react_execution(self, **_k):
        return ("tier-x", False, self._state, "system prompt")


def _run(answer):
    state = AgentState(query="synthetic probe query", intent_type="business_complex")
    state.evidence_score = 0.8
    state.trusted_tools_used = True
    state.final_answer = answer
    sc = OrchestratorStreamingCore(core=_Core(state), streaming_manager=_Manager())
    sc._mark_react_stream_unfinalized = lambda *a, **k: None
    events: list = []

    async def go():
        async for ev in sc.stream_query_core(
            query="synthetic probe query",
            user_id="probe-user",
            conversation_history=None,
            session_id=None,
            images=None,
            tool_execution_counter={"count": 0},
            correlation_id="probe-corr",
        ):
            events.append(ev)

    asyncio.run(go())
    return events, state


def _guard_events(events):
    return [
        e
        for e in events
        if "e33_claim_guard" in (e.get("data") or {})
        if isinstance(e["data"], dict)
    ]


def test_violation_appends_note_token_before_done_and_reports_outcome(monkeypatch):
    monkeypatch.setattr(orchestrator_core, "_E33_CLAIM_GUARD_ENFORCE", False)
    events, state = _run(BAD)
    types = [e["type"] for e in events]
    assert types[-1] == "done"
    streamed = "".join(e["data"] for e in events if e["type"] == "token")
    assert streamed == BAD.rstrip() + "\n\n" + E33_SAFE_FALLBACK_NOTE
    note_idx = max(i for i, e in enumerate(events) if e["type"] == "token")
    assert events[note_idx]["data"] == "\n\n" + E33_SAFE_FALLBACK_NOTE
    guard = _guard_events(events)
    assert len(guard) == 1
    assert note_idx < events.index(guard[0]) < len(events) - 1
    assert guard[0]["data"]["e33_claim_guard"]["violation"] is True
    assert guard[0]["data"]["e33_claim_guard"]["count"] >= 1
    assert "abstain" not in guard[0]["data"]
    assert state.final_answer == streamed


def test_enforcement_armed_marks_metadata_abstained(monkeypatch):
    monkeypatch.setattr(orchestrator_core, "_E33_CLAIM_GUARD_ENFORCE", True)
    events, _state = _run(BAD)
    guard = _guard_events(events)
    assert len(guard) == 1
    assert guard[0]["data"]["abstain"] is True
    assert guard[0]["data"]["abstain_reason"] == E33_ABSTAIN_REASON
    assert events[-1]["type"] == "done"


@pytest.mark.parametrize("armed", [False, True])
def test_clean_answer_adds_no_event(monkeypatch, armed):
    monkeypatch.setattr(orchestrator_core, "_E33_CLAIM_GUARD_ENFORCE", armed)
    events, state = _run(CLEAN)
    assert _guard_events(events) == []
    assert "".join(e["data"] for e in events if e["type"] == "token") == CLEAN
    assert state.final_answer == CLEAN
    assert events[-1]["type"] == "done"
