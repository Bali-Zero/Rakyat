"""Client upload reads and throttling against scratch PostgreSQL tables."""

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio

from backend.services.crm import client_upload_notice as notice


@pytest_asyncio.fixture
async def world(db_tx):
    conn = db_tx
    await conn.execute("CREATE SCHEMA zz_upload_notice")
    await conn.execute("SET LOCAL search_path TO zz_upload_notice")
    await conn.execute("SET LOCAL TimeZone TO 'UTC'")
    await conn.execute("""
        CREATE TABLE clients (id int PRIMARY KEY, full_name text, assigned_to text, deleted_at timestamptz);
        CREATE TABLE practice_types (id int PRIMARY KEY, name text);
        CREATE TABLE practices (id int PRIMARY KEY, client_id int, assigned_to text, status text, practice_type_id int);
        CREATE TABLE documents (id int PRIMARY KEY, uploaded_source text, status text, deleted_at timestamptz);
        CREATE TABLE practice_required_documents (id int PRIMARY KEY, practice_id int, document_type text, document_label text, status text, uploaded_file_id int, uploaded_at timestamp);
        CREATE TABLE email_send_log (email_type text, practice_id int, status text, created_at timestamptz);
        INSERT INTO clients VALUES (1, 'Zz Client', 'client-owner@example.test', NULL);
        INSERT INTO practice_types VALUES (1, 'Zz Service');
        INSERT INTO practices VALUES (1, 1, 'practice-owner@example.test', 'in_progress', 1), (2, 1, 'practice-owner@example.test', 'in_progress', 1), (3, 1, 'practice-owner@example.test', 'completed', 1);
        INSERT INTO documents VALUES (1, 'client', NULL, NULL), (2, 'team', NULL, NULL), (3, 'client', NULL, now()), (4, 'client', 'deleted', NULL);
        INSERT INTO practice_required_documents VALUES
          (1, 1, 'zz', 'Zz One', 'uploaded', 1, now() - interval '2 minutes'),
          (2, 1, 'zz', 'Zz Team', 'uploaded', 2, now()),
          (3, 1, 'zz', 'Zz Deleted', 'uploaded', 3, now()),
          (4, 1, 'zz', 'Zz Verified', 'verified', 1, now()),
          (5, 1, 'zz', 'Zz Pending', 'pending', 1, now()),
          (6, 3, 'zz', 'Zz Closed', 'uploaded', 1, now()),
          (7, 2, 'zz', 'Zz New', 'uploaded', 1, now()),
          (8, 2, 'zz', 'Zz Deleted', 'uploaded', 4, now()),
          (9, 2, 'zz', 'Zz Older', 'uploaded', 1, now() - interval '1 minute'),
          (10, 1, 'zz', 'Zz Rejected', 'rejected', 1, now());
    """)
    yield conn


class Pool:
    def __init__(self, conn):
        self.conn = conn

    def acquire(self):
        return self

    async def __aenter__(self):
        return self.conn

    async def __aexit__(self, *args):
        pass


@pytest.mark.asyncio
async def test_listing_scopes_order_and_total(world):
    for scope in (None, ["practice-owner@example.test"]):
        result = await notice.list_client_uploads_to_check(world, owner_filter=scope, limit=1)
        assert result["total_slots"] == 3
        assert [p["practice_id"] for p in result["practices"]] == [2]
        assert [s["slot_id"] for s in result["practices"][0]["slots"]] == [7, 9]
    for scope in (["other@example.test"], ["client-owner@example.test"], []):
        assert await notice.list_client_uploads_to_check(world, owner_filter=scope) == {
            "practices": [],
            "total_slots": 0,
        }
    await world.execute("UPDATE clients SET deleted_at = now()")
    assert (await notice.list_client_uploads_to_check(world, owner_filter=None))["total_slots"] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "age,status,practice,expected",
    [
        (29, "sent", 1, "throttled"),
        (29, "failed", 1, "sent"),
        (29, "sent", 2, "sent"),
        (31, "sent", 1, "sent"),
    ],
)
async def test_throttle(world, monkeypatch, age, status, practice, expected):
    await world.execute(
        "INSERT INTO email_send_log VALUES ('client_upload_team', $1, $2, now() - $3 * interval '1 minute')",
        practice,
        status,
        age,
    )
    send = AsyncMock()
    monkeypatch.setattr(notice, "_send_with_brevo_fallback", send)
    assert (
        await notice.notify_consultant_of_client_upload(Pool(world), practice_id=1, slot_id=1)
        == expected
    )
    assert send.await_count == int(expected == "sent")


@pytest.mark.asyncio
async def test_each_consultant_sees_only_the_practices_assigned_to_them(world):
    await world.execute(
        "UPDATE practices SET assigned_to = ' Consultant@Example.TEST ' WHERE id = 2"
    )
    consultant = await notice.list_client_uploads_to_check(
        world, owner_filter=["consultant@example.test"]
    )
    assert [p["practice_id"] for p in consultant["practices"]] == [2]
    assert consultant["total_slots"] == 2
    other = await notice.list_client_uploads_to_check(
        world, owner_filter=["practice-owner@example.test"]
    )
    assert [p["practice_id"] for p in other["practices"]] == [1]
    assert other["total_slots"] == 1
    both = await notice.list_client_uploads_to_check(
        world, owner_filter=["consultant@example.test", "practice-owner@example.test"]
    )
    assert [p["practice_id"] for p in both["practices"]] == [2, 1]
    assignee = await notice.list_client_uploads_to_check(
        world, owner_filter=["client-owner@example.test"]
    )
    assert assignee == {"practices": [], "total_slots": 0}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "practice_id,slot_id",
    [(2, 1), (1, 2), (1, 3), (2, 8), (3, 6), (1, 4), (1, 5), (1, 10)],
    ids=[
        "slot-of-another-practice",
        "staff-paper",
        "client-deleted",
        "team-deleted",
        "closed-practice",
        "verified",
        "pending",
        "rejected",
    ],
)
async def test_the_notice_sends_nothing_for_a_paper_the_list_would_not_show(
    world, monkeypatch, practice_id, slot_id
):
    send = AsyncMock()
    monkeypatch.setattr(notice, "_send_with_brevo_fallback", send)
    result = await notice.notify_consultant_of_client_upload(
        Pool(world), practice_id=practice_id, slot_id=slot_id
    )
    assert result == "not_client"
    send.assert_not_awaited()


@pytest.mark.asyncio
async def test_the_notice_sends_nothing_for_a_deleted_client(world, monkeypatch):
    await world.execute("UPDATE clients SET deleted_at = now()")
    send = AsyncMock()
    monkeypatch.setattr(notice, "_send_with_brevo_fallback", send)
    assert (
        await notice.notify_consultant_of_client_upload(Pool(world), practice_id=1, slot_id=1)
        == "not_client"
    )
    send.assert_not_awaited()


@pytest.mark.asyncio
async def test_an_attempt_still_sending_throttles(world, monkeypatch):
    await world.execute(
        "INSERT INTO email_send_log VALUES ('client_upload_team', 1, 'sending', now())"
    )
    send = AsyncMock()
    monkeypatch.setattr(notice, "_send_with_brevo_fallback", send)
    assert (
        await notice.notify_consultant_of_client_upload(Pool(world), practice_id=1, slot_id=1)
        == "throttled"
    )
    send.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("logged_practice,expected", [(2, "throttled"), (1, "sent")])
async def test_the_window_belongs_to_the_practice_of_the_paper(
    world, monkeypatch, logged_practice, expected
):
    await world.execute(
        "INSERT INTO email_send_log VALUES ('client_upload_team', $1, 'sent', now())",
        logged_practice,
    )
    send = AsyncMock()
    monkeypatch.setattr(notice, "_send_with_brevo_fallback", send)
    assert (
        await notice.notify_consultant_of_client_upload(Pool(world), practice_id=2, slot_id=7)
        == expected
    )
    assert send.await_count == int(expected == "sent")
    if expected == "sent":
        assert send.await_args.args[2] == "[TEAM] 📄 Zz Client sent Zz New — Zz Service"
        assert send.await_args.kwargs["practice_id"] == 2


@pytest.mark.asyncio
async def test_times_carry_their_utc_offset(world):
    result = await notice.list_client_uploads_to_check(world, owner_filter=None)
    now = datetime.now(timezone.utc)
    times = [p["latest_uploaded_at"] for p in result["practices"]] + [
        s["uploaded_at"] for p in result["practices"] for s in p["slots"]
    ]
    assert len(times) == 5
    for text in times:
        assert text.endswith("+00:00")
        assert abs(now - datetime.fromisoformat(text)) < timedelta(minutes=5)


@pytest.mark.asyncio
async def test_a_practice_without_a_type_is_listed_and_emailed(world, monkeypatch):
    await world.execute("UPDATE practices SET practice_type_id = NULL WHERE id = 1")
    listed = await notice.list_client_uploads_to_check(
        world, owner_filter=["practice-owner@example.test"]
    )
    assert [(p["practice_id"], p["service"]) for p in listed["practices"]] == [
        (2, "Zz Service"),
        (1, None),
    ]
    send = AsyncMock()
    monkeypatch.setattr(notice, "_send_with_brevo_fallback", send)
    assert (
        await notice.notify_consultant_of_client_upload(Pool(world), practice_id=1, slot_id=1)
        == "sent"
    )
    assert send.await_args.args[2] == "[TEAM] 📄 Zz Client sent Zz One — Service"


@pytest.mark.asyncio
async def test_another_kind_of_email_to_the_practice_does_not_throttle(world, monkeypatch):
    await world.execute("INSERT INTO email_send_log VALUES ('client_upload', 1, 'sent', now())")
    send = AsyncMock()
    monkeypatch.setattr(notice, "_send_with_brevo_fallback", send)
    assert (
        await notice.notify_consultant_of_client_upload(Pool(world), practice_id=1, slot_id=1)
        == "sent"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["canceled", " Cancelled ", "COMPLETED"])
async def test_every_spelling_of_a_closed_practice_is_left_out(world, status):
    await world.execute("UPDATE practices SET status = $1 WHERE id = 2", status)
    listed = await notice.list_client_uploads_to_check(world, owner_filter=None)
    assert [p["practice_id"] for p in listed["practices"]] == [1]


@pytest.mark.asyncio
async def test_an_unassigned_practice_is_listed_for_the_unrestricted_caller_only(world):
    await world.execute("UPDATE practices SET assigned_to = NULL WHERE id = 2")
    everyone = await notice.list_client_uploads_to_check(world, owner_filter=None)
    assert [p["practice_id"] for p in everyone["practices"]] == [2, 1]
    assert everyone["total_slots"] == 3
    consultant = await notice.list_client_uploads_to_check(
        world, owner_filter=["practice-owner@example.test"]
    )
    assert [p["practice_id"] for p in consultant["practices"]] == [1]
    assert consultant["total_slots"] == 1
    assert await notice.list_client_uploads_to_check(world, owner_filter=[]) == {
        "practices": [],
        "total_slots": 0,
    }
