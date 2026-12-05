"""``practice_summary`` on a real Postgres: the counts of contract 2.b and the stage of 2.d.

The database the hosted job builds has no ``practice_required_documents``: a TEMP table of the
same name (as migration 054 shapes it, without the foreign key) is created inside the rolled-back
transaction and shadows any real one, so the cases do not depend on what the database holds.
Invented names and ``example.test`` addresses only.
"""

from __future__ import annotations

import pytest

from backend.services.crm import practice_summary as module

PRD_DDL = """
CREATE TEMP TABLE practice_required_documents (
    id SERIAL PRIMARY KEY,
    practice_id INTEGER NOT NULL,
    document_type VARCHAR(50) NOT NULL,
    document_label VARCHAR(100) NOT NULL,
    is_required BOOLEAN DEFAULT TRUE,
    status VARCHAR(20) DEFAULT 'pending',
    UNIQUE (practice_id, document_type)
) ON COMMIT DROP
"""


class Spy:
    """Wraps the connection and records every statement the function sends."""

    def __init__(self, conn):
        self.conn, self.sql = conn, []

    async def fetchrow(self, sql, *args):
        self.sql.append((sql, args))
        return await self.conn.fetchrow(sql, *args)

    async def fetch(self, sql, *args):
        self.sql.append((sql, args))
        return await self.conn.fetch(sql, *args)

    async def fetchval(self, sql, *args):
        self.sql.append((sql, args))
        return await self.conn.fetchval(sql, *args)


async def _world(conn):
    await conn.execute(PRD_DDL)
    ptype = await conn.fetchval(
        "INSERT INTO practice_types (code, name) VALUES ('zz_sum_a', 'Zz Summary A') RETURNING id"
    )
    await conn.execute(
        "INSERT INTO service_cards (practice_type_id, block, active) VALUES ($1, 'visa', true)",
        ptype,
    )
    for order, (dtype, provider, active) in enumerate(
        [
            ("zz_by_client", "client", True),
            ("zz_by_us", "us", True),
            ("zz_by_sponsor", "sponsor", True),
            (
                "zz_off_card",
                "client",
                False,
            ),  # deactivated: still counts, the slot was seeded from it
            ("zz_asked_us", "us", True),  # asked case by case: the client's whatever the card says
        ]
    ):
        await conn.execute(
            """INSERT INTO service_card_documents
               (practice_type_id, document_type, label, client_text, provider, reuse, source,
                sort_order, active)
               VALUES ($1, $2, 'Zz label', 'Zz text', $3, 'fresh', 'house', $4, $5)""",
            ptype,
            dtype,
            provider,
            order,
            active,
        )
    client_id = await conn.fetchval(
        "INSERT INTO clients (full_name) VALUES ('zz summary client') RETURNING id"
    )
    mine = await conn.fetchval(
        "INSERT INTO practices (client_id, practice_type_id, status) "
        "VALUES ($1, $2, 'waiting_documents') RETURNING id",
        client_id,
        ptype,
    )
    other = await conn.fetchval(
        "INSERT INTO practices (client_id, practice_type_id, status) "
        "VALUES ($1, $2, 'waiting_documents') RETURNING id",
        client_id,
        ptype,
    )
    return {"type": ptype, "mine": mine, "other": other}


async def _slot(conn, practice, dtype, status="pending", required=True):
    return await conn.fetchval(
        """INSERT INTO practice_required_documents
           (practice_id, document_type, document_label, is_required, status)
           VALUES ($1, $2, 'Zz doc', $3, $4) RETURNING id""",
        practice,
        dtype,
        required,
        status,
    )


async def _request(conn, practice, slot, dtype, decision="pending"):
    await conn.execute(
        """INSERT INTO practice_document_requests
           (practice_id, required_document_id, document_type, label, client_text, reason,
            requested_by, decision)
           VALUES ($1, $2, $3, 'Zz label', 'Zz text', 'Zz reason', 'asker@example.test', $4)""",
        practice,
        slot,
        dtype,
        decision,
    )


async def _log(conn, practice, status, age):
    await conn.execute(
        "INSERT INTO practice_status_log (practice_id, new_status, changed_at) "
        "VALUES ($1, $2, now() - ($3::text)::interval)",
        practice,
        status,
        age,
    )


@pytest.mark.asyncio
async def test_the_counts_over_a_practice_that_mixes_every_kind_of_slot(db_tx):
    w = await _world(db_tx)
    me, other = w["mine"], w["other"]
    await _slot(db_tx, me, "zz_by_client", "verified")  # ready
    await _slot(db_tx, me, "zz_by_us", "pending")  # to prepare
    await _slot(db_tx, me, "zz_by_sponsor", "rejected")  # to prepare (rejected, sponsor's)
    await _slot(db_tx, me, "zz_off_card", "pending")  # deactivated card doc: client's, to send
    asked = await _slot(db_tx, me, "zz_asked_us", "pending")  # card says us; asked: client's, live
    await _request(db_tx, me, asked, "zz_asked_us", "case_only")
    await _slot(db_tx, me, "zz_legacy", "pending")  # no card document: client's, to send
    await _slot(db_tx, me, "zz_legacy_rejected", "rejected")  # to send, live
    await _slot(db_tx, me, "zz_optional", "pending", required=False)  # optional: nothing
    await _slot(db_tx, me, "zz_optional_up", "uploaded", required=False)  # to check only
    await _slot(db_tx, me, "zz_to_check", "uploaded")  # ready and to check
    await db_tx.execute(
        "INSERT INTO practice_required_documents (practice_id, document_type, document_label,"
        " is_required, status) VALUES ($1, 'zz_null_req', 'Zz', NULL, 'pending')",
        me,
    )  # NULL is_required: not required
    # a second practice whose slots, requests and log rows must not be counted
    for dtype in ("zz_by_client", "zz_legacy", "zz_off_card", "zz_by_us"):
        await _slot(db_tx, other, dtype, "uploaded")
    other_asked = await _slot(db_tx, other, "zz_asked_us", "rejected")
    await _request(db_tx, other, other_asked, "zz_asked_us")
    await _log(db_tx, other, "waiting_documents", "9 days")

    got = await module.practice_summary(db_tx, me, "staff")

    assert got["counts"] == {"total": 8, "ready": 2, "to_check": 2, "to_send": 4, "to_prepare": 2}
    assert got["turn"] == {
        "who": "client",
        "label": "Client's turn",
        "detail": "4 documents missing",
    }
    assert got["stage"] == {"key": "documents", "since": None, "days": None}
    assert set(got) == {"practice_id", "status", "stage", "turn", "counts", "facts", "filing"}


@pytest.mark.asyncio
async def test_to_send_live_is_what_an_on_process_practice_hands_back_to_the_client(db_tx):
    w = await _world(db_tx)
    me = w["mine"]
    await db_tx.execute("UPDATE practices SET status = 'on_process' WHERE id = $1", me)
    await _slot(db_tx, me, "zz_legacy", "pending")  # not asked: stays ours
    got = await module.practice_summary(db_tx, me, "staff")
    assert got["turn"]["who"] == "ours"
    assert got["counts"]["to_send"] == 1
    await _slot(db_tx, me, "zz_legacy_rejected", "rejected")  # rejected: a live ask
    got = await module.practice_summary(db_tx, me, "staff")
    assert got["turn"] == {
        "who": "client",
        "label": "Client's turn",
        "detail": "1 document missing",
    }
    await _slot(db_tx, me, "zz_by_client", "pending")
    asked = await _slot(db_tx, me, "zz_by_us", "pending")
    await _request(db_tx, me, asked, "zz_by_us")  # asked case by case: live
    got = await module.practice_summary(db_tx, me, "client")
    assert got["turn"] == {"who": "client", "label": "Your turn", "detail": "2 documents to send"}


@pytest.mark.asyncio
async def test_a_request_of_another_practice_on_the_same_slot_id_is_not_counted(db_tx):
    w = await _world(db_tx)
    me, other = w["mine"], w["other"]
    slot = await _slot(db_tx, me, "zz_by_us", "pending")
    await _request(db_tx, other, slot, "zz_by_us")  # the other practice's row names my slot id
    got = await module.practice_summary(db_tx, me, "staff")
    assert got["counts"]["to_prepare"] == 1 and got["counts"]["to_send"] == 0


@pytest.mark.asyncio
async def test_since_and_days_come_from_the_log_of_the_current_status(db_tx):
    w = await _world(db_tx)
    me = w["mine"]
    await _log(db_tx, me, "waiting_documents", "2 days 5 hours")
    await _log(db_tx, me, "waiting_documents", "5 days")  # the latest one wins
    await _log(db_tx, me, "inquiry", "1 hour")  # a row of an earlier status is ignored
    got = await module.practice_summary(db_tx, me, "staff")
    assert got["stage"]["key"] == "documents"
    assert got["stage"]["days"] == 2
    assert got["stage"]["since"].endswith("+00:00") or "+" in got["stage"]["since"][10:]


@pytest.mark.asyncio
async def test_no_log_row_for_the_status_gives_null_since_and_days(db_tx):
    w = await _world(db_tx)
    me = w["mine"]
    await _log(db_tx, me, "inquiry", "3 days")
    got = await module.practice_summary(db_tx, me, "staff")
    assert got["stage"] == {"key": "documents", "since": None, "days": None}


@pytest.mark.asyncio
async def test_a_null_or_legacy_status_has_no_stage_and_no_turn_whatever_the_log_holds(db_tx):
    w = await _world(db_tx)
    me = w["mine"]
    await _log(db_tx, me, "in_progress", "4 days")
    await db_tx.execute("UPDATE practices SET status = 'in_progress' WHERE id = $1", me)
    got = await module.practice_summary(db_tx, me, "staff")
    assert got["status"] == "in_progress"
    assert got["stage"] == {"key": None, "since": None, "days": None}
    assert got["turn"] is None
    await db_tx.execute(
        "ALTER TABLE practices ALTER COLUMN status DROP NOT NULL"
    )  # prod allows NULL
    await db_tx.execute("UPDATE practices SET status = NULL WHERE id = $1", me)
    got = await module.practice_summary(db_tx, me, "staff")
    assert got["status"] is None and got["turn"] is None
    assert got["stage"] == {"key": None, "since": None, "days": None}


@pytest.mark.asyncio
async def test_a_missing_practice_is_none_after_one_statement(db_tx):
    await _world(db_tx)
    spy = Spy(db_tx)
    assert await module.practice_summary(spy, 2_000_000_000, "staff") is None
    assert len(spy.sql) == 1


@pytest.mark.asyncio
async def test_at_most_two_statements_each_with_the_practice_id_as_the_only_filter(db_tx):
    w = await _world(db_tx)
    me = w["mine"]
    await _slot(db_tx, me, "zz_legacy", "pending")
    spy = Spy(db_tx)
    await module.practice_summary(spy, me, "staff")
    assert len(spy.sql) == 2
    for sql, args in spy.sql:
        assert args == (me,)
        assert "SELECT" in sql.upper()
        for word in ("INSERT", "UPDATE", "DELETE", "changed_by"):
            assert word.lower() not in sql.lower().replace("update_", "")
