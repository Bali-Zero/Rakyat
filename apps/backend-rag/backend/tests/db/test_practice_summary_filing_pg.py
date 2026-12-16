"""``practice_summary`` with a filing at the authority (V4) on a real PostgreSQL.

Same world as ``test_practice_summary_pg``: a TEMP ``practice_required_documents`` inside the
rolled-back transaction; the filing rows go to the migrated ``practice_filings``. Invented names
and ``example.test`` addresses only.
"""

from __future__ import annotations

from datetime import date

import pytest

from backend.services.crm import practice_summary as module
from backend.tests.db.test_practice_summary_pg import Spy, _slot, _world


async def _filing(conn, practice, filed_on, expected_by=None, answer=None):
    await conn.execute(
        """INSERT INTO practice_filings (practice_id, filed_on, expected_by, answered_on, answer,
               recorded_by, answered_by)
           VALUES ($1, $2, $3, $4, $5, 'consultant@example.test', $6)""",
        practice,
        filed_on,
        expected_by,
        None if answer is None else filed_on,
        answer,
        None if answer is None else "consultant@example.test",
    )


async def _on_process(conn, w):
    await conn.execute("UPDATE practices SET status = 'on_process' WHERE id = $1", w["mine"])
    await _slot(conn, w["mine"], "zz_by_client", "rejected")  # the client's turn, live


@pytest.mark.asyncio
async def test_a_filing_waiting_for_an_answer_gives_our_turn_and_its_days(db_tx):
    w = await _world(db_tx)
    await _on_process(db_tx, w)
    await _filing(db_tx, w["mine"], date(2026, 12, 10), date(2026, 12, 22))
    spy = Spy(db_tx)

    got = await module.practice_summary(spy, w["mine"], "staff")

    assert got["turn"] == {
        "who": "ours",
        "label": "Our turn",
        "detail": "Filed with the authority · expected by 22 Dec 2026",
    }
    assert got["filing"] == {"filed_on": "2026-12-10", "expected_by": "2026-12-22"}
    assert got["counts"]["to_send"] == 1
    assert len(spy.sql) == 2


@pytest.mark.asyncio
async def test_a_filing_with_no_expected_day(db_tx):
    w = await _world(db_tx)
    await _on_process(db_tx, w)
    await _filing(db_tx, w["mine"], date(2026, 12, 10))

    got = await module.practice_summary(db_tx, w["mine"], "staff")

    assert got["turn"]["detail"] == "Filed with the authority"
    assert got["filing"] == {"filed_on": "2026-12-10", "expected_by": None}


@pytest.mark.asyncio
@pytest.mark.parametrize("answer", ["issued", "refused", "more_documents"])
async def test_an_answered_filing_gives_the_turn_back(db_tx, answer):
    w = await _world(db_tx)
    await _on_process(db_tx, w)
    await _filing(db_tx, w["mine"], date(2026, 12, 10), date(2026, 12, 22), answer)

    got = await module.practice_summary(db_tx, w["mine"], "staff")

    assert got["turn"] == {
        "who": "client",
        "label": "Client's turn",
        "detail": "1 document missing",
    }
    assert got["filing"] is None


@pytest.mark.asyncio
async def test_a_filing_of_another_practice_is_not_read(db_tx):
    w = await _world(db_tx)
    await _on_process(db_tx, w)
    await _filing(db_tx, w["other"], date(2026, 12, 10), date(2026, 12, 22))

    got = await module.practice_summary(db_tx, w["mine"], "staff")

    assert got["turn"]["who"] == "client"
    assert got["filing"] is None


@pytest.mark.asyncio
async def test_a_completed_practice_is_done_with_a_filing_left_waiting(db_tx):
    w = await _world(db_tx)
    await db_tx.execute("UPDATE practices SET status = 'completed' WHERE id = $1", w["mine"])
    await _filing(db_tx, w["mine"], date(2026, 12, 10))

    got = await module.practice_summary(db_tx, w["mine"], "staff")

    assert got["turn"] == {"who": "done", "label": "Done", "detail": None}
    assert got["filing"] == {"filed_on": "2026-12-10", "expected_by": None}
