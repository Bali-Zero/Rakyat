"""The two public funnel routes refuse JSON PostgreSQL cannot store with 422, not 500.

Both routes cast ``json.dumps(...)`` output to ``::text::jsonb`` and pass ``hostname`` as
text. FastAPI's ``json.loads`` accepts ``NaN``/``Infinity`` and lone ``\\ud800`` escapes and
pydantic does not look inside ``Any``, so a crafted body reached the statement and failed
with InvalidTextRepresentation / UntranslatableCharacter — a self-inflicted 500 on a public
beacon, even for a session id that does not exist. The validators added with the fix refuse
such bodies with 422 before the handler (and the database) sees them, the same invariant
``/api/lead/capture`` already enforces.

Raw bodies are sent with ``content=`` on purpose: ``json=`` in the client refuses NaN.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.app.deps.database import get_database_pool
from backend.app.routers import analytics, funnel
from backend.app.setup.exception_handlers import register_exception_handlers

SESSION_ID = "77777777-7777-4777-8777-777777777777"


def _app() -> tuple[FastAPI, Any]:
    app = FastAPI()
    app.include_router(analytics.router)
    app.include_router(funnel.router)

    conn = _ConnectionProbe()
    cm = _AcquireContext(conn)
    pool = _PoolProbe(cm)

    async def fake_pool() -> _PoolProbe:
        return pool

    app.dependency_overrides[get_database_pool] = fake_pool
    return app, pool


class _ConnectionProbe:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...]]] = []

    async def execute(self, sql: str, *args: Any) -> None:
        self.calls.append((sql, args))


class _AcquireContext:
    def __init__(self, conn: _ConnectionProbe) -> None:
        self._conn = conn

    async def __aenter__(self) -> _ConnectionProbe:
        return self._conn

    async def __aexit__(self, *exc: Any) -> bool:
        return False


class _PoolProbe:
    def __init__(self, cm: _AcquireContext) -> None:
        self._cm = cm

    def acquire(self) -> _AcquireContext:
        return self._cm


async def _post(app: FastAPI, path: str, raw: Any) -> tuple[int, Any]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            path,
            content=raw,
            headers={"content-type": "application/json"},
        )
        return response.status_code, response.json()


def _event_body(payload: Any = None, hostname: Any = None) -> bytes:
    body: dict[str, Any] = {
        "session_id": SESSION_ID,
        "event": "kbli_search",
        "payload": {"query_length": 12} if payload is None else payload,
    }
    if hostname is not None:
        body["hostname"] = hostname
    return json.dumps(body).encode()


def _touch_body(step_state: Any = None, lead_profile: Any = None) -> bytes:
    body: dict[str, Any] = {"session_id": SESSION_ID, "funnel": "visa"}
    if step_state is not None:
        body["step_state"] = step_state
    if lead_profile is not None:
        body["lead_profile"] = lead_profile
    return json.dumps(body).encode()


# Raw literals: a JSON encoder would refuse NaN and lone surrogates, the routes must
# see exactly what a crafted client sends.
NAN_VALUE_BODY = b'{"session_id": "%s", "event": "kbli_search", "payload": {"k": NaN}}' % (
    SESSION_ID.encode()
)
NUL_VALUE_BODY = (
    b'{"session_id": "%s", "event": "kbli_search", "payload": {"k": "a\\u0000b"}}'
    % SESSION_ID.encode()
)
NUL_KEY_BODY = (
    b'{"session_id": "%s", "event": "kbli_search", "payload": {"a\\u0000b": 1}}'
    % SESSION_ID.encode()
)
SURROGATE_VALUE_BODY = (
    b'{"session_id": "%s", "event": "kbli_search", "payload": {"k": "a\\ud800b"}}'
    % SESSION_ID.encode()
)
NUL_HOSTNAME_BODY = (
    b'{"session_id": "%s", "event": "kbli_search", "payload": {}, "hostname": "a\\u0000b"}'
    % SESSION_ID.encode()
)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "raw",
    [
        pytest.param(NAN_VALUE_BODY, id="NaN in a payload value"),
        pytest.param(NUL_VALUE_BODY, id="NUL in a payload value"),
        pytest.param(NUL_KEY_BODY, id="NUL in a payload key"),
        pytest.param(SURROGATE_VALUE_BODY, id="lone surrogate in a payload value"),
        pytest.param(NUL_HOSTNAME_BODY, id="NUL in hostname"),
    ],
)
async def test_funnel_event_refuses_unstorable_json_with_422_and_never_executes(
    raw: bytes,
) -> None:
    app, pool = _app()
    status, answer = await _post(app, "/api/analytics/funnel-event", raw)
    assert status == 422
    assert answer["detail"]
    assert pool._cm._conn.calls == []


def _touch_raw(step_state: Any = None, lead_profile: Any = None) -> bytes:
    body: dict[str, Any] = {"session_id": SESSION_ID, "funnel": "visa"}
    if step_state is not None:
        body["step_state"] = step_state
    if lead_profile is not None:
        body["lead_profile"] = lead_profile
    return json.dumps(body).encode()


TOUCH_NAN_STEP_STATE = _touch_raw(step_state={"k": "NaN"}).replace(b'"NaN"', b"NaN")
TOUCH_NUL_STEP_STATE = _touch_raw(step_state={"k": "a\x00b"})
TOUCH_NUL_KEY_STEP_STATE = _touch_raw(step_state={"a\x00b": 1})
TOUCH_SURROGATE_STEP_STATE = _touch_raw(step_state={"k": "a\ud800b"})
TOUCH_NAN_LEAD_PROFILE = _touch_raw(lead_profile={"k": "NaN"}).replace(b'"NaN"', b"NaN")
TOUCH_NUL_LEAD_PROFILE = _touch_raw(lead_profile={"k": "a\x00b"})


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "raw",
    [
        pytest.param(TOUCH_NAN_STEP_STATE, id="NaN in step_state"),
        pytest.param(TOUCH_NUL_STEP_STATE, id="NUL in a step_state value"),
        pytest.param(TOUCH_NUL_KEY_STEP_STATE, id="NUL in a step_state key"),
        pytest.param(TOUCH_SURROGATE_STEP_STATE, id="lone surrogate in step_state"),
        pytest.param(TOUCH_NAN_LEAD_PROFILE, id="NaN in lead_profile"),
        pytest.param(TOUCH_NUL_LEAD_PROFILE, id="NUL in a lead_profile value"),
    ],
)
async def test_session_touch_refuses_unstorable_json_with_422_and_never_executes(
    raw: bytes,
) -> None:
    app, pool = _app()
    status, answer = await _post(app, "/api/funnel/session/touch", raw)
    assert status == 422
    assert answer["detail"]
    assert pool._cm._conn.calls == []


@pytest.mark.asyncio
async def test_a_normal_event_is_stored() -> None:
    app, pool = _app()
    status, answer = await _post(app, "/api/analytics/funnel-event", _event_body())
    assert status == 200
    assert answer == {"ok": True}
    assert len(pool._cm._conn.calls) == 1


@pytest.mark.asyncio
async def test_an_unknown_event_still_answers_ok_false() -> None:
    app, pool = _app()
    raw = json.dumps(
        {"session_id": SESSION_ID, "event": "not_in_whitelist", "payload": {}}
    ).encode()
    status, answer = await _post(app, "/api/analytics/funnel-event", raw)
    assert status == 200
    assert answer == {"ok": False, "reason": "unknown_event"}
    assert pool._cm._conn.calls == []


@pytest.mark.asyncio
async def test_a_normal_touch_is_stored() -> None:
    app, pool = _app()
    status, answer = await _post(app, "/api/funnel/session/touch", _touch_body({"step": 1}))
    assert status == 200
    assert answer == {"ok": True}
    assert len(pool._cm._conn.calls) == 1


@pytest.mark.asyncio
async def test_an_oversized_event_body_still_gets_413_even_with_nan() -> None:
    # The 413 bound runs before body validation on the events route: it must win
    # over the 422 a NaN body would otherwise earn.
    shell = (
        b'{"session_id": "%s", "event": "kbli_search", "payload": {"k": NaN, "pad": "'
        % SESSION_ID.encode()
    )
    pad = analytics.MAX_FUNNEL_EVENT_BODY_BYTES + 1 - len(shell) - len(b'"}}')
    raw = shell + b"x" * pad + b'"}}'
    assert len(raw) == analytics.MAX_FUNNEL_EVENT_BODY_BYTES + 1
    app, pool = _app()
    status, answer = await _post(app, "/api/analytics/funnel-event", raw)
    assert status == 413
    assert answer == {"detail": "funnel_event_too_large"}
    assert pool._cm._conn.calls == []


EVENT, TOUCH = "/api/analytics/funnel-event", "/api/funnel/session/touch"


def _raw(path: str, value: str, session_id: str = SESSION_ID, extra: str = "") -> bytes:
    """A literal body whose free-form object holds ``value`` (JSON text, sent as it is)."""
    if path == EVENT:
        head, field = '"event": "kbli_search"', "payload"
    else:
        head, field = '"funnel": "visa"', "step_state"
    return f'{{"session_id": "{session_id}", {head}, "{field}": {value}{extra}}}'.encode()


@pytest.mark.asyncio
@pytest.mark.parametrize("path", [EVENT, TOUCH])
@pytest.mark.parametrize(
    ("value", "session_id"),
    [
        pytest.param("{}", SESSION_ID[:35] + "\\u0000", id="NUL in session_id"),
        pytest.param('{"a\\ud800b": 1}', SESSION_ID, id="lone surrogate in a name"),
        pytest.param('{"k": Infinity}', SESSION_ID, id="Infinity"),
        pytest.param('{"k": 1e400}', SESSION_ID, id="a number that overflows to infinity"),
        pytest.param(
            '{"k": ' + "[" * 600 + "]" * 600 + "}", SESSION_ID, id="lists nested 600 deep"
        ),
        pytest.param('{"k": ' * 400 + "1" + "}" * 400, SESSION_ID, id="objects nested 400 deep"),
    ],
)
async def test_both_routes_refuse_what_the_database_or_the_walk_cannot_take(
    path: str, value: str, session_id: str
) -> None:
    app, pool = _app()
    status, answer = await _post(app, path, _raw(path, value, session_id))
    assert status == 422
    assert answer["detail"]
    assert pool._cm._conn.calls == []


@pytest.mark.asyncio
async def test_a_lone_surrogate_in_the_host_name_is_refused() -> None:
    app, pool = _app()
    raw = _raw(EVENT, "{}", extra=', "hostname": "a\\ud800b"')
    status, _ = await _post(app, EVENT, raw)
    assert status == 422
    assert pool._cm._conn.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize("path", [EVENT, TOUCH])
async def test_no_nesting_depth_ends_in_a_server_error(path: str) -> None:
    # An unhandled error leaves the test client as an exception, so reaching a status is the proof.
    app, _ = _app()
    seen = set()
    for depth in range(50, 1500, 50):
        status, _ = await _post(app, path, _raw(path, '{"k": ' + "[" * depth + "]" * depth + "}"))
        seen.add(status)
    assert seen <= {200, 400, 422}
    assert {200, 422} <= seen


@pytest.mark.asyncio
async def test_a_touch_body_too_large_for_its_limit_is_refused_before_it_is_parsed() -> None:
    app, pool = _app()
    limit = funnel._TouchRoute.max_body_bytes
    status, answer = await _post(app, TOUCH, b"x" * (limit + 1))  # not even JSON: a parse gives 422
    assert status == 413
    assert answer == {"detail": "Funnel payload exceeds 8 KB limit"}
    assert pool._cm._conn.calls == []


@pytest.mark.asyncio
async def test_a_touch_with_both_objects_near_their_limit_is_still_stored() -> None:
    app, pool = _app()
    near = {"note": "x" * (funnel._MAX_FUNNEL_JSON_BYTES - 100)}
    status, _ = await _post(app, TOUCH, _touch_body(near, near))
    assert status == 200
    assert len(pool._cm._conn.calls) == 1


@pytest.mark.asyncio
async def test_a_touch_body_of_exactly_the_limit_is_read() -> None:
    app, pool = _app()
    body = _touch_body({"note": "ok"})
    padded = body + b" " * (funnel._TouchRoute.max_body_bytes - len(body))
    status, _ = await _post(app, TOUCH, padded)
    assert status == 200
    status, _ = await _post(app, TOUCH, padded + b" ")
    assert status == 413
    assert len(pool._cm._conn.calls) == 1


async def _send_half_a_body(app: FastAPI, path: str, then: Any) -> list[int]:
    """Send the start of a body, then ``then`` (a message, or an error to raise); the statuses."""
    incoming = [{"type": "http.request", "body": b'{"session_id": "', "more_body": True}, then]
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        message = incoming.pop(0) if incoming else {"type": "http.disconnect"}
        if isinstance(message, Exception):
            raise message
        return message

    async def send(message: Any) -> None:
        sent.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": [(b"content-type", b"application/json")],
        "client": ("203.0.113.1", 1),
        "server": ("test", 80),
    }
    await app(scope, receive, send)
    return [m["status"] for m in sent if m["type"] == "http.response.start"]


@pytest.mark.asyncio
@pytest.mark.parametrize("path", [EVENT, TOUCH])
async def test_a_caller_that_leaves_while_sending_is_answered_400(path: str) -> None:
    app, pool = _app()
    # an unhandled ClientDisconnect would be raised here
    assert await _send_half_a_body(app, path, {"type": "http.disconnect"}) == [400]
    assert pool._cm._conn.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize("path", [EVENT, TOUCH])
async def test_any_other_error_while_reading_is_not_hidden(path: str) -> None:
    app, _ = _app()
    with pytest.raises(RuntimeError, match="not a disconnect"):
        await _send_half_a_body(app, path, RuntimeError("not a disconnect"))


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["session_id", "client_id"])
@pytest.mark.parametrize("bad", ["\\u0000", "\\ud800"], ids=["nul", "lone-surrogate"])
async def test_convert_refuses_text_the_database_cannot_store(field: str, bad: str) -> None:
    app, pool = _app()
    register_exception_handlers(app)
    app.dependency_overrides[funnel.require_convert_caller] = lambda: {"role": "service"}
    values = {"session_id": SESSION_ID, "client_id": "44444444-4444-4444-8444-444444444444"}
    values[field] = values[field][:-1] + bad
    raw = f'{{"session_id": "{values["session_id"]}", "client_id": "{values["client_id"]}"}}'
    status, _ = await _post(app, "/api/funnel/session/convert", raw)
    assert status == 422
    assert pool._cm._conn.calls == []
