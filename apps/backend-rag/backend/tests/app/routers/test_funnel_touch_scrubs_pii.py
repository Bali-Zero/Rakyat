"""The public session/touch route redacts e-mail and phone values like its twin event route.

`touch_session` never scrubbed `step_state`/`lead_profile`, so an anonymous caller could
store an address or a number in any nested value — the twin `ingest_funnel_event` scrubs
with `scrub_pii`. The fix scrubs every key of `step_state` except the allow-list-validated
`first_touch`/`first_funnel` tags (a campaign label like "2026-12-16-launch" matches the
phone pattern and must survive untouched) and scrubs `lead_profile`.

The payloads are named after what the site sends today (packages/core/auth/session-bridge.ts):
P1 = session+funnel only, P2 = P1 + one first-touch tag, P3 = P1 + the four allow-listed tags.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.app.deps.database import get_database_pool
from backend.app.routers.funnel import router

SESSION_ID = "99999999-9999-4999-8999-999999999999"

FUNNELS = ["visa", "kbli", "tax", "property", "home"]

# What the site sends today (packages/core/auth/session-bridge.ts).
P1 = {"session_id": SESSION_ID, "funnel": "visa"}
P2_EXTRA = {"step_state": {"first_touch": {"utm_source": "partner"}}}
P3_EXTRA = {
    "step_state": {
        "first_touch": {
            "utm_source": "newsletter",
            "utm_medium": "email",
            "utm_campaign": "2026-12-16-launch",
            "referrer_host": "m.example.test",
        }
    }
}

MERGE_SQL_FRAGMENT = "step_state - 'first_funnel' - 'first_touch'"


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


def _app() -> tuple[FastAPI, _ConnectionProbe]:
    app = FastAPI()
    app.include_router(router)
    conn = _ConnectionProbe()
    pool = _PoolProbe(_AcquireContext(conn))

    async def fake_pool() -> _PoolProbe:
        return pool

    app.dependency_overrides[get_database_pool] = fake_pool
    return app, conn


def _last_touch(conn: _ConnectionProbe) -> tuple[str, tuple[Any, ...]]:
    assert conn.calls, "the pool was never asked to execute"
    sql, args = conn.calls[-1]
    assert MERGE_SQL_FRAGMENT in sql
    return sql, args


async def _touch(app: FastAPI, body: dict[str, Any]) -> tuple[int, Any]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/api/funnel/session/touch", json=body)
        return response.status_code, response.json()


@pytest.mark.asyncio
async def test_lead_profile_values_are_redacted() -> None:
    app, conn = _app()
    status, answer = await _touch(
        app,
        {
            "session_id": SESSION_ID,
            "funnel": "visa",
            "lead_profile": {
                "email": "jane.doe@example.test",
                "phone": "+62 812 3456 7890",
            },
        },
    )
    assert status == 200
    assert answer == {"ok": True}
    _, args = _last_touch(conn)
    assert json.loads(args[3]) == {"email": "[redacted]", "phone": "[redacted]"}


@pytest.mark.asyncio
async def test_step_state_strings_are_redacted_in_place_and_structure_is_kept() -> None:
    app, conn = _app()
    status, answer = await _touch(
        app,
        {
            "session_id": SESSION_ID,
            "funnel": "visa",
            "step_state": {
                "note": "mail jane.doe@example.test or call +62 812 3456 7890",
                "nested": {"deep": ["x@example.test", {"p": "0812-3456-7890"}]},
            },
        },
    )
    assert status == 200
    assert answer == {"ok": True}
    _, args = _last_touch(conn)
    stored = json.loads(args[2])
    assert stored["first_funnel"] == "visa"
    assert stored["note"] == "mail [redacted] or call [redacted]"
    assert stored["nested"] == {"deep": ["[redacted]", {"p": "[redacted]"}]}
    # The raw address and number appear nowhere in any parameter handed to execute.
    joined = json.dumps([a for _, call in conn.calls for a in call if isinstance(a, str)])
    assert "jane.doe@example.test" not in joined
    assert "+62 812 3456 7890" not in joined
    assert "x@example.test" not in joined
    assert "0812-3456-7890" not in joined


@pytest.mark.asyncio
@pytest.mark.parametrize("funnel", FUNNELS)
async def test_p1_shape_is_passed_through_unchanged(funnel: str) -> None:
    app, conn = _app()
    status, answer = await _touch(app, {"session_id": SESSION_ID, "funnel": funnel})
    assert status == 200
    assert answer == {"ok": True}
    _, args = _last_touch(conn)
    assert json.loads(args[2]) == {"first_funnel": funnel}
    assert json.loads(args[3]) == {}


@pytest.mark.asyncio
async def test_p2_shape_is_passed_through_unchanged() -> None:
    app, conn = _app()
    status, answer = await _touch(app, {**P1, **P2_EXTRA})
    assert status == 200
    assert answer == {"ok": True}
    _, args = _last_touch(conn)
    stored = json.loads(args[2])
    assert stored == {"first_funnel": "visa", "first_touch": {"utm_source": "partner"}}
    assert list(stored.keys()) == ["first_funnel", "first_touch"]


@pytest.mark.asyncio
async def test_p3_shape_keeps_the_date_like_campaign_label_untouched() -> None:
    # "2026-12-16-launch" matches _PII_PHONE_RE; the filter must NOT see the
    # allow-list-validated first_touch tags, so the label survives verbatim.
    app, conn = _app()
    status, answer = await _touch(app, {**P1, **P3_EXTRA})
    assert status == 200
    assert answer == {"ok": True}
    _, args = _last_touch(conn)
    stored_text = args[2]
    stored = json.loads(stored_text)
    assert list(stored.keys()) == ["first_funnel", "first_touch"]
    assert stored["first_touch"]["utm_campaign"] == "2026-12-16-launch"
    # "first_touch" is stored last, exactly as today.
    assert stored_text.rfind('"first_touch"') > stored_text.find('"first_funnel"')


@pytest.mark.asyncio
async def test_numbers_booleans_and_null_are_unchanged() -> None:
    app, conn = _app()
    status, answer = await _touch(
        app,
        {
            "session_id": SESSION_ID,
            "funnel": "visa",
            "step_state": {"step": 1, "done": True, "ratio": 0.5, "none": None},
        },
    )
    assert status == 200
    assert answer == {"ok": True}
    _, args = _last_touch(conn)
    stored = json.loads(args[2])
    assert stored["step"] == 1
    assert stored["done"] is True
    assert stored["ratio"] == 0.5
    assert stored["none"] is None


@pytest.mark.asyncio
async def test_the_existing_small_step_state_is_unchanged() -> None:
    app, conn = _app()
    status, answer = await _touch(
        app, {"session_id": SESSION_ID, "funnel": "visa", "step_state": {"step": 1}}
    )
    assert status == 200
    assert answer == {"ok": True}
    _, args = _last_touch(conn)
    assert json.loads(args[2]) == {"first_funnel": "visa", "step": 1}


@pytest.mark.asyncio
async def test_a_client_supplied_first_funnel_is_overwritten_by_the_servers() -> None:
    app, conn = _app()
    status, answer = await _touch(
        app,
        {
            "session_id": SESSION_ID,
            "funnel": "visa",
            "step_state": {"first_funnel": "kbli", "step": 1},
        },
    )
    assert status == 200
    assert answer == {"ok": True}
    _, args = _last_touch(conn)
    assert json.loads(args[2])["first_funnel"] == "visa"


@pytest.mark.asyncio
async def test_the_size_check_runs_on_the_scrubbed_json() -> None:
    # Many short addresses: each "a@b.cd" (6 chars) becomes "[redacted]" (10), so the
    # scrubbed step_state grows past 8 KB while the raw body stays under it.
    entries = {f"e{i}": "a@b.cd" for i in range(430)}
    raw_json = json.dumps(entries)
    assert len(raw_json.encode()) < 8192
    assert len(json.dumps(entries | {"first_funnel": "visa"}).encode()) < 8192

    app, conn = _app()
    status, answer = await _touch(
        app, {"session_id": SESSION_ID, "funnel": "visa", "step_state": entries}
    )
    assert status == 413
    assert answer["detail"] == "Funnel payload exceeds 8 KB limit"
    assert conn.calls == []
