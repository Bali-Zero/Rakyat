"""Execute the shared SQL against a synthetic SQLite relational fixture.

The query uses SQL common to SQLite and Postgres; migration rollout is verified separately.
"""

import json
import sqlite3

import pytest

from backend.services.portal.portal_reply_service import (
    pending_reply_query,
    team_pending_reply_query,
)


@pytest.fixture
def db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE clients(id INTEGER PRIMARY KEY, full_name TEXT, assigned_to TEXT, deleted_at TEXT);
        CREATE TABLE team_members(email TEXT, name TEXT, full_name TEXT, active BOOLEAN);
        INSERT INTO team_members VALUES('other@example.test', 'other', 'Synthetic Other Owner', TRUE);
        CREATE TABLE portal_messages(id INTEGER PRIMARY KEY, client_id INTEGER, direction TEXT, read_at TEXT, created_at TEXT, is_system_generated BOOLEAN DEFAULT FALSE, sent_by TEXT);
        INSERT INTO clients VALUES(1, 'Synthetic A', 'owner@example.test', NULL);
        INSERT INTO clients VALUES(2, 'Synthetic B', 'other@example.test', NULL);
        INSERT INTO portal_messages (id,client_id,direction,read_at,created_at,is_system_generated) VALUES(1, 1, 'client_to_team', '2026-09-25T10:01', '2026-09-25T10:00', FALSE);
        INSERT INTO portal_messages (id,client_id,direction,read_at,created_at,is_system_generated) VALUES(2, 2, 'client_to_team', NULL, '2026-09-25T10:00', FALSE);
    """)
    yield conn
    conn.close()


def pending(db, owner="owner@example.test"):
    query, params = pending_reply_query([owner] if owner else None)
    # SQLite has no ANY(array): the same membership test through json_each.
    query = query.replace("= ANY($1::text[])", "IN (SELECT value FROM json_each($1))")
    return [dict(row) for row in db.execute(query, {"1": json.dumps(params[0])} if params else {})]


def test_read_message_remains_pending_and_assignment_scopes_total(db):
    assert pending(db) == [
        {"client_id": 1, "client_name": "Synthetic A", "pending_count": 1, "total_pending": 1}
    ]
    assert pending(db, None)[0]["total_pending"] == 2
    db.execute("UPDATE clients SET deleted_at = '2026-09-25' WHERE id = 1")
    assert pending(db) == []


def test_automatic_notice_does_not_reply_but_manual_reply_does(db):
    db.execute(
        "INSERT INTO portal_messages (id,client_id,direction,read_at,created_at,is_system_generated) VALUES(3, 1, 'team_to_client', NULL, '2026-09-25T10:02', TRUE)"
    )
    assert len(pending(db)) == 1
    db.execute(
        "INSERT INTO portal_messages (id,client_id,direction,read_at,created_at,is_system_generated) VALUES(4, 1, 'team_to_client', NULL, '2026-09-25T10:03', FALSE)"
    )
    assert pending(db) == []
    db.execute(
        "INSERT INTO portal_messages (id,client_id,direction,read_at,created_at,is_system_generated) VALUES(5, 1, 'client_to_team', NULL, '2026-09-25T10:03', FALSE)"
    )
    assert pending(db)[0]["pending_count"] == 1


def test_limit_does_not_reduce_total(db):
    for number in range(3, 15):
        db.execute(
            "INSERT INTO clients VALUES(?, 'Synthetic', 'owner@example.test', NULL)", (number,)
        )
        db.execute(
            "INSERT INTO portal_messages (id,client_id,direction,read_at,created_at,is_system_generated) VALUES(?, ?, 'client_to_team', NULL, '2026-09-25T10:00', FALSE)",
            (number, number),
        )
    rows = pending(db)
    assert len(rows) == 10
    assert rows[0]["total_pending"] == 13


def team(db, own=("owner@example.test",)):
    query, params = team_pending_reply_query(list(own))
    query = query.replace("= ANY($1::text[])", "IN (SELECT value FROM json_each($1))")
    return [dict(row) for row in db.execute(query, {"1": json.dumps(params[0])})]


def _pending_message(db, message_id, client_id):
    db.execute(
        "INSERT INTO portal_messages (id,client_id,direction,read_at,created_at,is_system_generated) VALUES(?, ?, 'client_to_team', NULL, '2026-09-25T11:00', FALSE)",
        (message_id, client_id),
    )


def test_team_block_is_the_book_outside_the_callers_own_and_names_the_assignee(db):
    assert team(db) == [
        {
            "client_id": 2,
            "client_name": "Synthetic B",
            "assigned_to_name": "Synthetic Other Owner",
            "pending_count": 1,
            "total_pending": 1,
        }
    ]
    # GUILT: the caller's own client never reaches the team block, and nothing is lost:
    # own + team is the whole book.
    assert [row["client_id"] for row in pending(db)] == [1]
    assert (
        pending(db)[0]["total_pending"] + team(db)[0]["total_pending"]
        == (pending(db, None)[0]["total_pending"])
    )


def test_team_block_holds_unassigned_clients_and_an_assignee_without_a_staff_row(db):
    db.execute("INSERT INTO clients VALUES(3, 'Synthetic Orphan', NULL, NULL)")
    db.execute("INSERT INTO clients VALUES(4, 'Synthetic Blank', '', NULL)")
    db.execute("INSERT INTO clients VALUES(5, 'Synthetic Left', 'gone@example.test', NULL)")
    for number in (3, 4, 5):
        _pending_message(db, 10 + number, number)
    names = {row["client_id"]: row["assigned_to_name"] for row in team(db)}
    assert names == {2: "Synthetic Other Owner", 3: None, 4: None, 5: "gone@example.test"}
    assert team(db)[0]["total_pending"] == 4


def test_team_block_treats_a_pool_peer_and_a_differently_cased_address_as_own(db):
    db.execute("UPDATE clients SET assigned_to = 'Owner@Example.Test' WHERE id = 1")
    assert [row["client_id"] for row in team(db)] == [2]
    assert team(db, own=("owner@example.test", "other@example.test")) == []
    # An empty own book (a caller with no address) leaves everything in the team block.
    assert [row["client_id"] for row in team(db, own=())] == [1, 2]


def test_team_block_honours_the_same_reply_and_archive_rules(db):
    db.execute(
        "INSERT INTO portal_messages (id,client_id,direction,read_at,created_at,is_system_generated) VALUES(6, 2, 'team_to_client', NULL, '2026-09-25T10:05', FALSE)"
    )
    assert team(db) == []
    _pending_message(db, 7, 2)
    assert len(team(db)) == 1
    db.execute("UPDATE clients SET deleted_at = '2026-09-25' WHERE id = 2")
    assert team(db) == []
