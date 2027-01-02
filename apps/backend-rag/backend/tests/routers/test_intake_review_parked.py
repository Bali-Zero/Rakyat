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
        "client_id": None,
        "full_name": None,
        "in_kita": None,
        "total": 12,
    } | more


ADA = {"status": "duplicate", "client_id": "1", "full_name": "Ada Example"}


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
        ({"commit_gate": {"noise": True}}, "Almost nothing could be read on it."),
        ({}, "No reason was written down."),
        ({"commit_gate": None}, "No reason was written down."),
        ({"commit_gate": {"own_invoice": True}} | ADA, "One of our own invoices."),
        ({"commit_gate": {"parked_reason": "Photo of an object"}}, "Photo of an object."),
        (
            {"commit_gate": {"parked_reason": {"a": 1}, "own_invoice": None}},
            "No reason was written down.",
        ),
        (ADA | {"in_kita": True}, "Ada Example already has this file."),
        (
            ADA | {"in_kita": False},
            "This file was filed for Ada Example, but Kita did not confirm it. Look for it on the card.",
        ),
        (
            # The old rule: a second passport was a duplicate, also a renewed one.
            ADA | {"commit_gate": {"dedup_already_on_profile": True}},
            "Ada Example already had a document of this type. This can be another one.",
        ),
        (
            ADA | {"full_name": None, "in_kita": True},
            "It was matched to a card that no longer exists.",
        ),
        ({"status": "duplicate"}, "No reason was written down."),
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
    past_the_end = [row(id=None)]
    reply, fetch = ask(monkeypatch, STAFF, past_the_end, limit=5, offset=10)
    assert reply.json() == {"total": 12, "days": 30, "items": []}
    assert fetch.await_args.args[1:] == (["whatsapp"], False, "staff@example.invalid", 30, 5, 10)
    _, fetch = ask(monkeypatch, BOSS, past_the_end)
    assert fetch.await_args.args[2] is True
    assert ask(monkeypatch, {"role": "team"}, [])[0].status_code == 403
    assert ask(monkeypatch, BOSS, [], limit=500)[0].status_code == 422


@pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"), reason="needs Postgres")
def test_the_query_takes_only_what_was_set_aside_in_the_last_days(monkeypatch):
    _, fetch = ask(monkeypatch, STAFF, [row()], limit=3)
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
        ("duplicate", "whatsapp", mine, 4, 3),
        ("duplicate", "whatsapp", mine, 5, 4),
    ]
    filings = [  # proposal, its file, card, how the delivery to Kita ended; the last one counts
        (50, 1, 1, "rejected"),
        (50, 1, 1, "pushed"),
        (51, 8, 3, "identity_unresolved"),
        (52, 8, 1, "pushed"),
    ]

    async def answer():
        conn = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])
        try:
            await conn.execute(
                "CREATE TEMP TABLE clients (id int, full_name text, deleted_at timestamptz);"
                "CREATE TEMP TABLE intake_queue (id int, source text, received_by text,"
                " created_at timestamptz, blob_hash text);"
                "CREATE TEMP TABLE document_routing_proposal (id int, queue_id int, status text,"
                " routing jsonb, commit_gate jsonb);"
                "CREATE TEMP TABLE intake_commit_audit (id serial, proposal_id int, client_id int,"
                " outcome text, dry_run bool, plan jsonb);"
                "INSERT INTO clients VALUES (1, 'Ada Example', NULL), (2, 'Bo Example', now()),"
                " (3, 'Cy Example', NULL), (4, 'Di Example', NULL)"
            )
            for i, (status, source, who, days, card) in enumerate(papers):
                await conn.execute(
                    "INSERT INTO intake_queue VALUES ($1, $2, $3,"
                    " now() - make_interval(days => $4), $5)",
                    *(i, source, who, days, f"file {i}"),
                )
                await conn.execute(
                    "INSERT INTO document_routing_proposal VALUES ($1, $1, $2, $3::jsonb, '{}')",
                    *(i, status, json.dumps({"doc_type": "passport", "client_id": card})),
                )
            for proposal, file, card, status in filings:
                await conn.execute(
                    "INSERT INTO intake_queue SELECT $1, 'drive', NULL, now(), $2"
                    " WHERE NOT EXISTS (SELECT 1 FROM intake_queue WHERE id = $1)",
                    *(proposal, f"file {file}"),
                )
                await conn.execute(
                    "INSERT INTO document_routing_proposal SELECT $1, $1, 'routed', '{}', '{}'"
                    " WHERE NOT EXISTS (SELECT 1 FROM document_routing_proposal WHERE id = $1)",
                    proposal,
                )
                await conn.execute(
                    "INSERT INTO intake_commit_audit (proposal_id, client_id, outcome, dry_run,"
                    " plan) VALUES ($1, $2, 'committed', false, $3::jsonb)",
                    *(proposal, card, json.dumps({"crm_push": {"status": status}})),
                )
            return [await conn.fetch(query, *args[:-1], skip) for skip in (0, 3, 6)]
        finally:
            await conn.close()

    first, second, beyond = asyncio.run(answer())
    assert [(r["id"], r["full_name"], r["in_kita"], r["total"]) for r in first] == [
        (1, "Ada Example", True, 5),
        (2, None, None, 5),
        (0, None, None, 5),
    ]
    assert [(r["id"], r["full_name"], r["in_kita"]) for r in second] == [
        (8, "Cy Example", False),
        (9, "Di Example", None),
    ]
    assert [(r["id"], r["total"]) for r in beyond] == [(None, 5)]
