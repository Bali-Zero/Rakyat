"""The list of what the machine set aside: who sees it, the reason in words, the newest first."""

import asyncio
import json
import os
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import asyncpg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.routers import intake_review

STAFF = {"email": "Staff@example.invalid", "role": "team"}
BOSS = {"email": "boss@example.invalid", "role": "admin"}


def row(**more):
    return {
        "id": 7,
        "status": "quarantine",
        "doc_type": "unknown",
        "commit_gate": "{}",
        "created_at": datetime(2027, 1, 2, tzinfo=UTC),
        "full_name": None,
        "total": 12,
    } | more


def ask(monkeypatch, user, rows, **params):
    conn = AsyncMock()
    conn.fetch.return_value = rows
    pool = MagicMock()
    pool.acquire.return_value.__aenter__ = AsyncMock(return_value=conn)
    pool.acquire.return_value.__aexit__ = AsyncMock(return_value=False)
    app = FastAPI()
    app.include_router(intake_review.router)
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_database_pool] = lambda: pool
    monkeypatch.delenv("INTAKE_REVIEW_SOURCES", raising=False)
    return TestClient(app).get("/api/intake/review/parked", params=params), conn.fetch


@pytest.mark.parametrize(
    ("more", "why"),
    [
        ({}, "Nothing could be read on it."),
        ({"commit_gate": None}, "Nothing could be read on it."),
        ({"commit_gate": {"own_invoice": True}, "status": "duplicate"}, "One of our own invoices."),
        ({"commit_gate": {"parked_reason": "Photo of an object"}}, "Photo of an object."),
        (
            {"commit_gate": {"parked_reason": None, "own_invoice": None}},
            "Nothing could be read on it.",
        ),
        (
            {"status": "duplicate", "full_name": "Ada Example"},
            "Ada Example already has this document.",
        ),
        ({"status": "duplicate"}, "The client already has this document."),
    ],
)
def test_the_reason_is_said_in_words(monkeypatch, more, why):
    reply, _ = ask(monkeypatch, BOSS, [row(**more)])
    assert reply.json() == {
        "total": 12,
        "days": 30,
        "items": [
            {
                "proposal_id": 7,
                "doc_type": "unknown",
                "why": why,
                "created_at": "2027-01-02T00:00:00+00:00",
            }
        ],
    }


def test_a_reviewer_is_asked_for_by_email_and_an_admin_is_not(monkeypatch):
    reply, fetch = ask(monkeypatch, STAFF, [], limit=5, offset=10)
    assert reply.json() == {"total": 0, "days": 30, "items": []}
    assert fetch.await_args.args[1:] == (["whatsapp"], False, "staff@example.invalid", 30, 5, 10)
    _, fetch = ask(monkeypatch, BOSS, [])
    assert fetch.await_args.args[2] is True
    assert ask(monkeypatch, {"role": "team"}, [])[0].status_code == 403
    assert ask(monkeypatch, BOSS, [], limit=500)[0].status_code == 422


@pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"), reason="needs Postgres")
def test_the_query_takes_only_what_was_set_aside_in_the_last_days(monkeypatch):
    _, fetch = ask(monkeypatch, STAFF, [], limit=2)
    query, *args = fetch.await_args.args
    mine, other = STAFF["email"], "other@example.invalid"
    papers = [  # status, source, received by, days ago, card
        ("quarantine", "whatsapp", mine, 3, None),
        ("duplicate", "whatsapp", mine, 1, 1),
        ("duplicate", "whatsapp", mine, 2, 2),
        ("review_pending", "whatsapp", mine, 1, None),
        ("quarantine", "whatsapp", other, 1, None),
        ("quarantine", "whatsapp", None, 1, None),
        ("quarantine", "drive", mine, 1, None),
        ("quarantine", "whatsapp", mine, 31, None),
    ]

    async def answer():
        conn = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])
        try:
            await conn.execute(
                "CREATE TEMP TABLE clients (id int, full_name text, deleted_at timestamptz);"
                "CREATE TEMP TABLE intake_queue (id int, source text, received_by text,"
                " created_at timestamptz);"
                "CREATE TEMP TABLE document_routing_proposal (id int, queue_id int, status text,"
                " routing jsonb, commit_gate jsonb);"
                "INSERT INTO clients VALUES (1, 'Ada Example', NULL), (2, 'Bo Example', now())"
            )
            for i, (status, source, who, days, card) in enumerate(papers):
                await conn.execute(
                    "INSERT INTO intake_queue VALUES ($1, $2, $3,"
                    " now() - make_interval(days => $4))",
                    *(i, source, who, days),
                )
                await conn.execute(
                    "INSERT INTO document_routing_proposal VALUES ($1, $1, $2, $3::jsonb, '{}')",
                    *(i, status, json.dumps({"doc_type": "passport", "client_id": card})),
                )
            return await conn.fetch(query, *args)
        finally:
            await conn.close()

    found = asyncio.run(answer())
    assert [(r["id"], r["full_name"], r["total"]) for r in found] == [
        (1, "Ada Example", 3),
        (2, None, 3),
    ]
