"""A reuse decision beside other writers of the same practices (D4a), on a real Postgres.

The two writes insert their decision while the practice they belong to is locked. If the decision
referenced the source practice by a foreign key, that insert would also take a key-share lock on
the source, and two cycles would follow: with a writer that locks both practices in ascending id
order (``lock_practices``, which the case writes use), which holds the source and waits for the
target; and with a decision in the other direction, which holds the source and inserts a decision
naming the target. The decision names its source by a plain id, so the insert waits for nobody.

The decision does keep a foreign key on the file. Both writes lock the file before they read the
proposal the second time, so a hard deletion of that file in the meantime is a changed proposal
and not an error of the foreign key.

These cases need committed rows and two sessions: a scratch schema is built, committed, and dropped
when the case ends. The second session is shown blocked on the server (polled on
``pg_stat_activity`` after ``pg_stat_clear_snapshot()``) before the decision is taken, so no
scheduling decides the outcome. Run this file once at a time: the schema name is fixed. Invented
names only.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
from typing import Any

import asyncpg
import pytest

from backend.app.core.config import settings
from backend.services.crm.document_reuse import (
    DocumentReuseRefused,
    confirm_reuse,
    decline_reuse,
)
from backend.services.crm.practice_cases import lock_practices
from backend.tests.db.test_document_reuse_pg import DDL, KEY, MIGRATIONS, WHO

SCHEMA = "zz_reuse_conc"
PHOTO = "zz_photo"
LOCK_PRACTICE = "SELECT id FROM practices WHERE id = $1 FOR UPDATE"
BOUND = 20


def _url() -> str:
    return os.environ.get(
        "TEST_DATABASE_URL", "postgresql://nuzantara@localhost:5432/nuzantara_test"
    )


async def _build(conn: asyncpg.Connection) -> tuple[int, int, int, int]:
    """One case with two practices of the client in person. The SOURCE is written first and has
    the lower id: a writer that locks both in ascending order takes it before the target. The
    passport is verified on the source and pending on the target; the photo the other way round."""
    await conn.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
    await conn.execute(f"CREATE SCHEMA {SCHEMA}")
    await conn.execute(f"SET search_path TO {SCHEMA}, public")
    await conn.execute(DDL)
    for migration in (
        "396_service_cards.sql",
        "424_practice_cases.sql",
        "454_practice_document_reuse_decisions.sql",
    ):
        sql = (MIGRATIONS / migration).read_text(encoding="utf-8").split("-- === ROLLBACK ===")[0]
        await conn.execute(sql)
    typ = await conn.fetchval(
        "INSERT INTO practice_types (code, name) VALUES ('zz_reuse_type', 'Zz Service') RETURNING id"
    )
    await conn.execute(
        "INSERT INTO service_cards (practice_type_id, block, active) VALUES ($1, 'visa', true)", typ
    )
    for order, document_type in enumerate((KEY, PHOTO), start=1):
        await conn.execute(
            """INSERT INTO service_card_documents
               (practice_type_id, document_type, label, client_text, provider, reuse, source,
                sort_order)
               VALUES ($1, $2, 'Zz Paper', 'Zz text', 'client', 'client_file', 'house', $3)""",
            typ,
            document_type,
            order,
        )
    source, target = [
        await conn.fetchval(
            """INSERT INTO practices (client_id, practice_type_id, status, assigned_to)
               VALUES (41, $1, 'in_progress', $2) RETURNING id""",
            typ,
            WHO,
        )
        for _ in range(2)
    ]
    case = await conn.fetchval(
        "INSERT INTO practice_cases (title, created_by) VALUES ('Zz Case', $1) RETURNING id", WHO
    )
    for practice in (source, target):
        await conn.execute(
            "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, $3)",
            case,
            practice,
            WHO,
        )
    files = {}
    for practice, document_type in ((source, KEY), (target, PHOTO)):
        files[document_type] = await conn.fetchval(
            """INSERT INTO documents (client_id, practice_id, document_type, file_name, status)
               VALUES (41, $1, $2, 'zz_file.pdf', 'active') RETURNING id""",
            practice,
            document_type,
        )
    for practice, document_type, status, file_id in (
        (source, KEY, "verified", files[KEY]),
        (target, KEY, "pending", None),
        (target, PHOTO, "verified", files[PHOTO]),
        (source, PHOTO, "pending", None),
    ):
        await conn.execute(
            """INSERT INTO practice_required_documents
               (practice_id, document_type, document_label, status, uploaded_file_id)
               VALUES ($1, $2, 'Zz Paper', $3, $4)""",
            practice,
            document_type,
            status,
            file_id,
        )
    return source, target, files[KEY], files[PHOTO]


async def _connect() -> asyncpg.Connection:
    conn = await asyncpg.connect(_url())
    await conn.execute(f"SET search_path TO {SCHEMA}, public")
    return conn


async def _wait_blocked(setup: asyncpg.Connection, pid: int, task: asyncio.Task) -> None:
    """Wait (bounded) until that backend waits on a lock; fail if its statement ended first."""
    for _ in range(200):
        if task.done():
            raise AssertionError("the second session did not wait for the target practice")
        await setup.execute("SELECT pg_stat_clear_snapshot()")
        waiting = await setup.fetchval(
            "SELECT count(*) FROM pg_stat_activity WHERE pid = $1 AND wait_event_type = 'Lock'",
            pid,
        )
        if waiting:
            return
        await asyncio.sleep(0.05)
    raise AssertionError("the second session never waited on a lock")


@pytest.mark.parametrize("write", ["confirm", "decline"])
@pytest.mark.asyncio
async def test_a_decision_does_not_wait_for_a_session_that_holds_the_source_practice(
    write: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "zz_reuse_type")
    setup = await asyncpg.connect(_url())
    writer = other = None
    locking: asyncio.Task | None = None
    try:
        source, target, doc, _ = await _build(setup)
        assert source < target
        writer, other = await _connect(), await _connect()
        # The writer holds the target practice, as the locking block of the two routes does.
        held = writer.transaction()
        await held.start()
        await writer.fetchval(LOCK_PRACTICE, target)
        # A second session locks both practices in ascending id order, as the case writes do: it
        # takes the source and waits for the target.
        second = other.transaction()
        await second.start()
        locking = asyncio.create_task(lock_practices(other, [target, source]))
        await _wait_blocked(setup, other.get_server_pid(), locking)
        if write == "confirm":
            decision = confirm_reuse(writer, target, KEY, source, doc, None, WHO)
        else:
            decision = decline_reuse(writer, target, KEY, source, None, WHO)
        # A deadlock would end one of the two sessions with DeadlockDetectedError within the
        # server's deadlock timeout; the bound only keeps a wrong build from hanging the suite.
        result = await asyncio.wait_for(decision, BOUND)
        await held.commit()
        locked = await asyncio.wait_for(locking, BOUND)
        await second.commit()
        assert result == {"available": True, "proposals": []}
        assert sorted(locked) == [source, target]
        assert await setup.fetchval(
            "SELECT state FROM practice_document_reuse_decisions WHERE practice_id = $1", target
        ) == ("confirmed" if write == "confirm" else "declined")
        assert await setup.fetchval(
            "SELECT status FROM practice_required_documents "
            "WHERE practice_id = $1 AND document_type = $2",
            target,
            KEY,
        ) == ("verified" if write == "confirm" else "pending")
    finally:
        if locking is not None and not locking.done():
            locking.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await locking
        for conn in (writer, other):
            if conn is not None:
                conn.terminate()
        await setup.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
        await setup.close()


@pytest.mark.parametrize("write", ["confirm", "decline"])
@pytest.mark.asyncio
async def test_a_decision_beside_a_hard_deletion_of_its_file_is_a_changed_proposal(
    write: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "zz_reuse_type")
    setup = await asyncpg.connect(_url())
    writer = deleter = None
    decision: asyncio.Task | None = None
    try:
        source, target, doc, _ = await _build(setup)
        writer, deleter = await _connect(), await _connect()
        # The deletion takes the file's row first and has not finished.
        removal = deleter.transaction()
        await removal.start()
        await deleter.fetchval("SELECT id FROM documents WHERE id = $1 FOR UPDATE", doc)
        held = writer.transaction()
        await held.start()
        await writer.fetchval(LOCK_PRACTICE, target)
        if write == "confirm":
            write_call = confirm_reuse(writer, target, KEY, source, doc, None, WHO)
        else:
            write_call = decline_reuse(writer, target, KEY, source, None, WHO)
        decision = asyncio.create_task(write_call)
        await _wait_blocked(setup, writer.get_server_pid(), decision)
        # The deletion ends while the decision waits for the file: no deadlock either way.
        await asyncio.wait_for(deleter.execute("DELETE FROM documents WHERE id = $1", doc), BOUND)
        await removal.commit()
        with pytest.raises(DocumentReuseRefused) as refused:
            await asyncio.wait_for(decision, BOUND)
        await held.rollback()
        assert refused.value.code == "proposal_changed"
        assert await setup.fetchval("SELECT count(*) FROM practice_document_reuse_decisions") == 0
        slot = await setup.fetchrow(
            "SELECT status, uploaded_file_id FROM practice_required_documents "
            "WHERE practice_id = $1 AND document_type = $2",
            target,
            KEY,
        )
        assert tuple(slot) == ("pending", None)
    finally:
        if decision is not None and not decision.done():
            decision.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await decision
        for conn in (writer, deleter):
            if conn is not None:
                conn.terminate()
        await setup.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
        await setup.close()


async def _decide(conn: asyncpg.Connection, hold: Any, *args: Any) -> Any:
    """Confirm inside the transaction that holds the practice, then end it. A decision that fails
    rolls its transaction back, so the other session is not left waiting for its practice."""
    try:
        result = await confirm_reuse(conn, *args)
    except asyncpg.PostgresError as error:
        await hold.rollback()
        return error
    await hold.commit()
    return result


@pytest.mark.asyncio
async def test_two_decisions_in_opposite_directions_both_stand(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "zz_reuse_type")
    setup = await asyncpg.connect(_url())
    first = second = None
    try:
        source, target, passport, photo = await _build(setup)
        first, second = await _connect(), await _connect()
        holds = []
        # Each session holds its own practice, as the locking block of the routes does, before
        # either decides: with a foreign key on the source the cycle would not depend on timing.
        for conn, practice in ((first, target), (second, source)):
            hold = conn.transaction()
            await hold.start()
            await conn.fetchval(LOCK_PRACTICE, practice)
            holds.append(hold)
        decisions = asyncio.gather(
            _decide(first, holds[0], target, KEY, source, passport, None, WHO),
            _decide(second, holds[1], source, PHOTO, target, photo, None, WHO),
        )
        results = await asyncio.wait_for(decisions, BOUND)
        assert results == [{"available": True, "proposals": []}] * 2, results
        assert (
            await setup.fetchval(
                "SELECT count(*) FROM practice_document_reuse_decisions WHERE state = 'confirmed'"
            )
            == 2
        )
    finally:
        for conn in (first, second):
            if conn is not None:
                conn.terminate()
        await setup.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
        await setup.close()
