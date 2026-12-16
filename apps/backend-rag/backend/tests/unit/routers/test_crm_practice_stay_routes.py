"""The four clock routes (V5) through the real router, with doubles for the pool, the session, the
service and the cache: the bodies they accept and refuse, the visibility check of the read, the
201 of a created extension and the caches it clears."""

from datetime import date
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.dependencies import get_database_pool
from backend.app.deps.process_access import process_session
from backend.app.routers import crm_practice_summary as module

STAFF = {"email": "consultant@example.test", "role": "consultant"}
STAY = {"entry_date": "2026-12-12", "entry_source": "confirmed"}
BASE = "/api/crm/practices/7/stay"
CACHES = ["zantara:crm_practices_stats:*", "zantara:crm_clients_stats:*"]


@pytest.fixture
def world(monkeypatch):
    conn = MagicMock()
    conn.fetchval = AsyncMock(return_value=1)  # the visibility probe finds the practice
    pool = MagicMock()
    pool.acquire.return_value.__aenter__.return_value = conn
    service = MagicMock()
    service.stay_of = AsyncMock(return_value=STAY)
    service.record_entry = AsyncMock(return_value={"stay": STAY})
    service.confirm_entry = AsyncMock(return_value={"stay": STAY})
    service.answer_extension = AsyncMock(return_value={"stay": STAY, "created": None})
    monkeypatch.setattr(module, "stays", service)
    cleared = AsyncMock(return_value=0)
    monkeypatch.setattr(module, "invalidate_cache", cleared)
    app = FastAPI()
    app.include_router(module.router)
    app.dependency_overrides[process_session] = lambda: dict(STAFF)
    app.dependency_overrides[get_database_pool] = lambda: pool
    return TestClient(app), conn, service, pool, cleared


def test_the_read_answers_the_clock_of_a_visible_practice(world):
    client, conn, service, _, _ = world
    got = client.get(BASE)
    assert (got.status_code, got.json()) == (200, {"stay": STAY})
    service.stay_of.assert_awaited_once_with(conn, 7)


def test_the_read_of_a_practice_the_caller_cannot_see_is_404_and_reads_no_clock(world):
    client, conn, service, _, _ = world
    conn.fetchval.return_value = None
    assert client.get(BASE).status_code == 404
    service.stay_of.assert_not_awaited()


def test_an_entry_day_and_a_confirmation_are_forwarded(world):
    client, _, service, pool, _ = world
    got = client.post(f"{BASE}/entry", json={"entry_date": "2026-12-12"})
    assert (got.status_code, got.json()) == (200, {"stay": STAY})
    service.record_entry.assert_awaited_once_with(pool, 7, STAFF, date(2026, 12, 12))
    assert client.post(f"{BASE}/entry/confirm", json={}).status_code == 200
    service.confirm_entry.assert_awaited_once_with(pool, 7, STAFF)


def test_an_extension_created_by_this_request_is_201_and_clears_the_stats_caches(world):
    client, _, service, pool, cleared = world
    service.answer_extension.return_value = {"stay": STAY, "created": 901}
    got = client.post(f"{BASE}/extension", json={"answer": "open"})
    assert (got.status_code, got.json()) == (201, {"stay": STAY, "created": 901})
    service.answer_extension.assert_awaited_once_with(pool, 7, STAFF, "open")
    assert [c.args[0] for c in cleared.await_args_list] == CACHES


def test_a_cache_that_cannot_be_cleared_does_not_fail_the_opening(world):
    client, _, service, _, cleared = world
    service.answer_extension.return_value = {"stay": STAY, "created": 901}
    cleared.side_effect = RuntimeError("cache down")
    assert client.post(f"{BASE}/extension", json={"answer": "open"}).status_code == 201


@pytest.mark.parametrize("answer", ["open", "not_needed"])
def test_an_answer_that_created_nothing_is_200_and_clears_nothing(world, answer):
    client, _, service, pool, cleared = world
    got = client.post(f"{BASE}/extension", json={"answer": answer})
    assert (got.status_code, got.json()) == (200, {"stay": STAY, "created": None})
    service.answer_extension.assert_awaited_once_with(pool, 7, STAFF, answer)
    cleared.assert_not_awaited()


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/entry", {}),
        ("/entry", {"entry_date": "12/12/2026"}),
        ("/entry", {"entry_date": "2026-12-12", "entry_source": "proposed"}),
        ("/entry/confirm", {"entry_date": "2026-12-12"}),
        ("/extension", {}),
        ("/extension", {"answer": "later"}),
        ("/extension", {"answer": "open", "practice_type_code": "zz_other"}),
    ],
    ids=[
        "no-day",
        "day-not-iso",
        "source-from-the-caller",
        "confirm-with-a-day",
        "no-answer",
        "unknown-answer",
        "extension-with-a-service",
    ],
)
def test_a_body_outside_the_contract_is_422_and_reaches_no_service(world, path, body):
    client, _, service, _, _ = world
    assert client.post(BASE + path, json=body).status_code == 422
    for name in ("record_entry", "confirm_entry", "answer_extension"):
        getattr(service, name).assert_not_awaited()


@pytest.mark.parametrize("practice_id", ["0", "-1", str(2**31)])
def test_a_practice_id_outside_the_range_is_422(world, practice_id):
    client, _, service, _, _ = world
    path = f"/api/crm/practices/{practice_id}/stay"
    assert client.get(path).status_code == 422
    assert client.post(f"{path}/entry", json={"entry_date": "2026-12-12"}).status_code == 422
    assert client.post(f"{path}/extension", json={"answer": "open"}).status_code == 422
    service.stay_of.assert_not_awaited()
    service.record_entry.assert_not_awaited()
    service.answer_extension.assert_not_awaited()
