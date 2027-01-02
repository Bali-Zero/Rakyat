"""The short review list: what it asks the database, and the doubt in plain words."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.routers import intake_review
from backend.services.intake.review_doubt import explain

ADA = {"client_id": 1, "full_name": "Ada Example"}
BO = {"client_id": 2, "full_name": "Bo Example"}
ONLY_PHONE = "It came from the phone of Ada Example. The document does not say whose it is."


def entity(*found, **reason):
    return {
        "candidates": [{"table": "clients", "id": i, "method": method} for i, method in found],
        "reason": reason,
    }


@pytest.mark.parametrize(
    ("found", "reason", "clients", "subject", "sentence"),
    [
        ([], {}, [], "Cy", "No client in Kita has this name or number."),
        ([(1, "sender_phone")], {}, [ADA], None, ONLY_PHONE),
        # One of the two cards was archived since: the sentence counts who is left.
        ([(1, "sender_phone"), (2, "sender_phone")], {}, [ADA], None, ONLY_PHONE),
        (
            [(1, "sender_phone"), (2, "sender_phone")],
            {},
            [ADA, BO],
            None,
            "2 clients share the phone it came from.",
        ),
        (
            [(1, "sender_phone")],
            {"sender_subject_mismatch": True},
            [ADA],
            "Cy Example",
            "The document is about Cy Example, but it came from the phone of Ada Example.",
        ),
        (
            [(1, "sender_phone"), (2, "fuzzy_full_name")],
            {"sender_subject_mismatch": True},
            [ADA, BO],
            "Bo Exampel",
            "The document is about Bo Exampel, but it came from the phone of Ada Example. "
            "The name looks like Bo Example.",
        ),
        (
            [(1, "sender_phone"), (1, "fuzzy_full_name")],
            {},
            [ADA],
            "Ada",
            "The phone and the name both point to Ada Example. No document number confirms it.",
        ),
        (
            [(1, "fuzzy_full_name")],
            {},
            [ADA],
            "Ada",
            "The name looks like Ada Example. No document number confirms it.",
        ),
        (
            [(1, "fuzzy_full_name"), (2, "fuzzy_full_name")],
            {},
            [ADA, BO],
            "A. Example",
            "2 clients have a name like A. Example.",
        ),
        (
            [(1, "passport_number")],
            {},
            [ADA],
            "Cy",
            "The document number is Ada Example's, but the name or the sender does not agree.",
        ),
        (
            [(1, "passport_number"), (2, "passport_number")],
            {},
            [ADA, BO],
            None,
            "2 client cards hold this document number.",
        ),
        (
            [(1, "folder_name")],
            {},
            [ADA],
            None,
            "It came from the folder of Ada Example. The document does not say whose it is.",
        ),
        (
            [(1, "fuzzy_full_name")],
            {"kita_holder": {"state": "name_conflict"}},
            [ADA],
            "Ada",
            "Kita has this passport number under a different name.",
        ),
        (
            [(1, "sender_phone")],
            {"kita_holder": {"state": "exact"}},
            [ADA],
            "Ada",
            "Kita knows this permit holder. Choose their card.",
        ),
    ],
)
def test_the_doubt_is_one_plain_sentence(found, reason, clients, subject, sentence):
    assert explain(entity(*found, **reason), clients, subject) == sentence


@pytest.mark.parametrize("blob", [{}, {"reason": None, "candidates": None}, {"reason": "text"}])
def test_an_unknown_shape_still_gives_a_sentence(blob):
    assert explain(blob, [ADA], None) == "A person has to confirm the client."


def ask(monkeypatch, user, rows, clients):
    conn = AsyncMock()
    conn.fetch.side_effect = [rows, clients]
    pool = MagicMock()
    pool.acquire.return_value.__aenter__ = AsyncMock(return_value=conn)
    pool.acquire.return_value.__aexit__ = AsyncMock(return_value=False)
    app = FastAPI()
    app.include_router(intake_review.router)
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_database_pool] = lambda: pool
    monkeypatch.delenv("INTAKE_REVIEW_SOURCES", raising=False)
    reply = TestClient(app).get("/api/intake/review/ready", params={"limit": 5})
    assert reply.status_code == 200, reply.text
    return reply.json(), conn.fetch.await_args_list


WAITING = {
    "id": 40,
    "entity_resolution": entity((1, "sender_phone"), (9, "sender_phone")),
    "routing": {"doc_type": "passport", "client_id": 9},
    "created_at": datetime(2027, 1, 2, tzinfo=UTC),
    "received_by": "staff@example.invalid",
    "stage_output": {"extract": {"fields": {"name": {"value": " Ada Example "}}}},
    "total": 31,
}
CARD = {
    "id": 1,
    "full_name": "Ada Example",
    "assigned_to": None,
    "email": None,
    "phone": None,
    "nationality": "XX",
}


def test_a_page_is_light_and_offers_only_live_clients(monkeypatch):
    user = {"email": "staff@example.invalid", "role": "team"}
    body, asked = ask(monkeypatch, user, [WAITING], [CARD])
    assert body["total"] == 31
    item = body["items"][0]
    assert [c["client_id"] for c in item["clients"]] == [1]
    assert (item["subject"], item["why"]) == ("Ada Example", ONLY_PHONE)
    assert "stage_output" not in item and "ocr_pages" not in item
    assert asked[0].args[1:] == (["whatsapp"], False, "staff@example.invalid", 30, 5)


def test_an_admin_sees_every_chat_and_an_empty_list_is_honest(monkeypatch):
    user = {"email": "boss@example.invalid", "role": "admin"}
    body, asked = ask(monkeypatch, user, [], [])
    assert body == {"total": 0, "items": []}
    assert asked[0].args[2] is True
