"""The four filing routes (V4) through the real router, with doubles for the pool, the session and
the service: the bodies they accept and refuse, and the visibility check of the read."""

from datetime import date
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.dependencies import get_database_pool
from backend.app.deps.process_access import process_session
from backend.app.routers import crm_practice_summary as module

STAFF = {"email": "consultant@example.test", "role": "consultant"}
ANSWER = {"filing": {"filed_on": "2026-12-10"}}
BASE = "/api/crm/practices/7/filing"


@pytest.fixture
def world(monkeypatch):
    conn = MagicMock()
    conn.fetchval = AsyncMock(return_value=1)  # the visibility probe finds the practice
    pool = MagicMock()
    pool.acquire.return_value.__aenter__.return_value = conn
    service = MagicMock()
    service.filing_of = AsyncMock(return_value=ANSWER["filing"])
    for name in ("record_filing", "add_followup", "record_answer"):
        setattr(service, name, AsyncMock(return_value=ANSWER))
    monkeypatch.setattr(module, "filings", service)
    app = FastAPI()
    app.include_router(module.router)
    app.dependency_overrides[process_session] = lambda: dict(STAFF)
    app.dependency_overrides[get_database_pool] = lambda: pool
    return TestClient(app), conn, service, pool


def test_the_read_answers_the_filing_of_a_visible_practice(world):
    client, conn, service, _ = world
    got = client.get(BASE)
    assert got.status_code == 200
    assert got.json() == ANSWER
    service.filing_of.assert_awaited_once_with(conn, 7)


def test_the_read_of_a_practice_the_caller_cannot_see_is_404_and_reads_no_filing(world):
    client, conn, service, _ = world
    conn.fetchval.return_value = None
    assert client.get(BASE).status_code == 404
    service.filing_of.assert_not_awaited()


def test_a_filing_is_forwarded_with_its_day_and_trimmed_reference(world):
    client, _, service, pool = world
    got = client.post(BASE, json={"filed_on": "2026-12-10", "authority_reference": "  ZZ-1 "})
    assert (got.status_code, got.json()) == (200, ANSWER)
    service.record_filing.assert_awaited_once_with(pool, 7, STAFF, date(2026, 12, 10), "ZZ-1")


def test_a_filing_without_a_reference_forwards_none(world):
    client, _, service, pool = world
    assert client.post(BASE, json={"filed_on": "2026-12-10"}).status_code == 200
    service.record_filing.assert_awaited_once_with(pool, 7, STAFF, date(2026, 12, 10), None)


def test_a_follow_up_and_an_answer_are_forwarded(world):
    client, _, service, pool = world
    assert (
        client.post(
            f"{BASE}/followups", json={"noted_on": "2026-12-11", "note": " Called the office "}
        ).status_code
        == 200
    )
    service.add_followup.assert_awaited_once_with(
        pool, 7, STAFF, date(2026, 12, 11), "Called the office"
    )
    assert (
        client.post(
            f"{BASE}/answer", json={"answered_on": "2026-12-12", "answer": "more_documents"}
        ).status_code
        == 200
    )
    service.record_answer.assert_awaited_once_with(
        pool, 7, STAFF, date(2026, 12, 12), "more_documents"
    )


@pytest.mark.parametrize(
    "path, body",
    [
        ("", {}),
        ("", {"filed_on": "10/12/2026"}),
        ("", {"filed_on": "2026-12-10", "authority_reference": "   "}),
        ("", {"filed_on": "2026-12-10", "authority_reference": "Z" * 121}),
        ("", {"filed_on": "2026-12-10", "recorded_by": "someone@example.test"}),
        ("/followups", {"noted_on": "2026-12-10", "note": "  "}),
        ("/followups", {"noted_on": "2026-12-10", "note": "Z" * 1001}),
        ("/followups", {"note": "Called"}),
        ("/answer", {"answered_on": "2026-12-10", "answer": "approved"}),
        ("/answer", {"answered_on": "2026-12-10"}),
        ("/answer", {"answered_on": "2026-12-10", "answer": "issued", "answered_by": "x"}),
    ],
    ids=[
        "no-day",
        "day-not-iso",
        "blank-reference",
        "long-reference",
        "extra-field",
        "blank-note",
        "long-note",
        "no-note-day",
        "unknown-answer",
        "no-answer",
        "answer-extra-field",
    ],
)
def test_a_body_outside_the_contract_is_422_and_reaches_no_service(world, path, body):
    client, _, service, _ = world
    assert client.post(BASE + path, json=body).status_code == 422
    for name in ("record_filing", "add_followup", "record_answer"):
        getattr(service, name).assert_not_awaited()


@pytest.mark.parametrize("practice_id", ["0", "-1", str(2**31)])
def test_a_practice_id_outside_the_range_is_422(world, practice_id):
    client, _, service, _ = world
    assert client.get(f"/api/crm/practices/{practice_id}/filing").status_code == 422
    assert (
        client.post(f"/api/crm/practices/{practice_id}/filing", json={"filed_on": "2026-12-10"})
    ).status_code == 422
    service.filing_of.assert_not_awaited()
    service.record_filing.assert_not_awaited()
