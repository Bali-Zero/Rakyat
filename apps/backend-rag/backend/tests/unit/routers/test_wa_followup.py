"""Read-only WhatsApp desk. Network, delivery and staff notification are not involved."""

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.routers import crm_notifications as route
from backend.services.integrations import wa_followup as desk

PATH = "/api/crm/notifications/whatsapp"
ACTOR = {"role": "team", "email": "agent@example.invalid", "auth_method": "jwt_cookie"}
NOW = datetime.now(timezone.utc)


def api(user=ACTOR, *, active=True, rows=()):
    db = MagicMock()
    db.fetchval = AsyncMock(return_value=active)
    db.fetch = AsyncMock(return_value=rows)
    pool = MagicMock()
    pool.acquire.return_value.__aenter__.return_value = db
    app = FastAPI()
    app.include_router(route.router)
    if user is not None:
        app.dependency_overrides[route.get_current_user] = lambda: user
    app.dependency_overrides[route.get_database_pool] = lambda: pool
    return TestClient(app), db


def turn(**overrides):
    return {
        "thread_id": 8,
        "client_id": 17,
        "owner_label": "You",
        "created_at": NOW,
        "sent_at": NOW,
        "question": "Quanto costa il visto?",
        "delivery": "read",
        "reason": "uncertain",
        "recent": True,
        "window_open": True,
        "automatic": True,
        "staff_pending": False,
    } | overrides


@pytest.mark.parametrize("role", ["client", "partner", "monitoring", "user", "", "unrecognized"])
def test_reject_non_team(role):
    client, db = api({**ACTOR, "role": role})
    assert client.get(PATH).status_code == 403
    db.fetch.assert_not_awaited()


@pytest.mark.parametrize("method", [None, "api_key", "service", "internal"])
def test_reject_machine_or_unidentified_session(method):
    client, db = api({**ACTOR, "auth_method": method})
    assert client.get(PATH).status_code == 403
    db.fetch.assert_not_awaited()


def test_absent_and_inactive():
    assert api(None)[0].get(PATH).status_code == 401
    client, db = api(active=False)
    assert client.get(PATH).status_code == 403
    db.fetch.assert_not_awaited()


def test_confirmed_is_distinct_from_sent_and_needing_help():
    rows = [
        turn(),
        turn(delivery="delivered", reason=None),
        turn(delivery="sent", reason=None),
        turn(delivery="failed", thread_id=9, reason="failed", window_open=False),
        turn(delivery="queued", reason=None),
        turn(recent=False, thread_id=10, staff_pending=True),
        turn(automatic=False, thread_id=11, delivery=None, reason="human"),
    ]
    client, db = api(rows=rows)
    response = client.get(PATH)
    assert response.status_code == 200
    assert "no-store" in response.headers["cache-control"]
    body = response.json()
    assert body["delivery"] == {"confirmed": 2, "sent": 1, "failed": 1, "waiting": 1}
    assert len(body["followups"]) == 4
    assert body["scope"] == "mine"
    assert "Quanto costa" not in response.text and ACTOR["email"] not in response.text
    assert db.fetch.await_args.args[1:3] == (ACTOR["email"], False)
    assert client.post(PATH).status_code == 405
    db.execute.assert_not_called()


def test_multiple_questions_are_not_silently_lost(monkeypatch):
    monkeypatch.setattr(route, "OWNER_EMAILS", {ACTOR["email"]})
    client, db = api(rows=[turn(), turn(), turn(reason=None)])
    data = client.get(PATH).json()
    assert data["scope"] == "all"
    assert db.fetch.await_args.args[2] is True
    assert len(data["followups"]) == 1 and data["followups"][0]["questions"] == 2
    assert data["followups"][0]["topic"] == "price"


@pytest.mark.parametrize(
    ("question", "language", "topic"),
    [
        ("Quanto costa il visto?", "it", "price"),
        ("How long does it take to renew a visa?", "en", "timing"),
        ("Berapa lama prosesnya untuk visa saya?", "id", "timing"),
        ("What documents do I need?", "en", "documents"),
        ("Harga dan berapa lama prosesnya?", "id", "quote_time"),
        ("Is my visa ready?", "en", "status"),
        ("I need a visa for my trip", "en", "visa"),
        ("Vorrei parlare con una persona", "it", "human"),
    ],
)
def test_draft_does_not_echo_or_guess(question, language, topic):
    draft = desk.preview(question, "human" if topic == "human" else "uncertain")
    assert draft["language"] == language
    assert draft["topic"] == topic
    assert draft["draft"] and question not in draft["draft"]
    assert not any(c.isdigit() for c in draft["draft"])


def test_bell_never_loads_drafts_or_questions():
    client, db = api()
    db.fetchrow = AsyncMock(return_value={"pending": 2, "latest_at": None})
    response = client.get(PATH, params={"summary": True})
    assert response.json() == {"pending": 2, "latest_at": None}
    assert db.fetchrow.await_args.args[1:3] == (ACTOR["email"], False)
    db.fetch.assert_not_called()
    assert "i.body" not in desk.BELL
    assert "no-store" in response.headers["cache-control"]


def test_no_language_guess_for_a_voice_note_and_no_lost_request_for_a_person():
    data = desk.overview([turn(question=None, reason="manual"), turn(reason="human")], False)
    item = data["followups"][0]
    assert item["reason"] == "human" and item["questions"] == 2
    assert item["topic"] == "media" and item["language"] == "auto"


def test_authority_is_the_verified_auth_channel():
    client, db = api()

    @client.app.middleware("http")
    async def machine(request, call_next):
        request.state.auth_type = "api_key"
        return await call_next(request)

    assert client.get(PATH).status_code == 403
    db.fetch.assert_not_awaited()


def test_new_question_does_not_hide_an_earlier_unconfirmed_staff_reply():
    view = desk.overview([turn(reason="manual"), turn(staff_pending=True)], False)
    assert len(view["followups"]) == 1
    assert view["followups"][0]["staff_pending"] is True
