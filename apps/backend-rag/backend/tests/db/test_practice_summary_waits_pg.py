"""The turn of a practice whose slots wait for another practice of the case (D4d), on Postgres.

The world is the one of ``test_practice_summary_pg``: a TEMP ``practice_required_documents`` in the
rolled-back transaction and a card with a client row, a row of ours and a sponsor's row. Which slot
waits is given to ``practice_summary`` as the staff route gives it (``waits_for_practice`` is tested
on its own). Invented names only.
"""

from __future__ import annotations

import pytest

from backend.services.crm import practice_summary as module
from backend.tests.db.test_practice_summary_pg import Spy, _request, _slot, _world

HOLDER = (900_001, "Zz Holder Permit")


async def _summary(conn, practice, view="staff", *, proposed=(), waiting=None):
    return await module.practice_summary(
        conn, practice, view, proposed_slot_ids=list(proposed), waiting=waiting
    )


@pytest.mark.asyncio
async def test_a_waiting_paper_of_the_client_is_no_longer_missing(db_tx):
    w = await _world(db_tx)
    waiting_slot = await _slot(db_tx, w["mine"], "zz_by_client")
    await _slot(db_tx, w["mine"], "zz_legacy")
    before = await _summary(db_tx, w["mine"])
    assert (before["counts"]["to_send"], before["turn"]["detail"]) == (2, "2 documents missing")
    after = await _summary(db_tx, w["mine"], waiting={waiting_slot: HOLDER})
    assert (after["counts"]["to_send"], after["turn"]["detail"]) == (1, "1 document missing")


@pytest.mark.asyncio
@pytest.mark.parametrize("view", ["staff", "client"])
async def test_only_a_waiting_paper_left_is_our_turn_waiting_for_the_service(db_tx, view):
    w = await _world(db_tx)
    waiting_slot = await _slot(db_tx, w["mine"], "zz_by_client")
    got = await _summary(db_tx, w["mine"], view, waiting={waiting_slot: HOLDER})
    assert got["turn"] == {
        "who": "ours",
        "label": "Our turn",
        "detail": "Waiting for Zz Holder Permit",
    }
    assert got["counts"] == {"total": 1, "ready": 0, "to_check": 0, "to_send": 0, "to_prepare": 0}


@pytest.mark.asyncio
async def test_a_waiting_sponsor_paper_is_not_ours_to_prepare(db_tx):
    w = await _world(db_tx)
    sponsor = await _slot(db_tx, w["mine"], "zz_by_sponsor")
    assert (await _summary(db_tx, w["mine"]))["turn"]["detail"] == "1 document to prepare"
    got = await _summary(db_tx, w["mine"], waiting={sponsor: HOLDER})
    assert (got["counts"]["to_prepare"], got["turn"]["detail"]) == (
        0,
        "Waiting for Zz Holder Permit",
    )


@pytest.mark.asyncio
async def test_a_paper_to_prepare_comes_before_the_wait_for_staff_only(db_tx):
    w = await _world(db_tx)
    await _slot(db_tx, w["mine"], "zz_by_us")
    sponsor = await _slot(db_tx, w["mine"], "zz_by_sponsor")
    staff = await _summary(db_tx, w["mine"], waiting={sponsor: HOLDER})
    assert staff["turn"]["detail"] == "1 document to prepare"
    client = await _summary(db_tx, w["mine"], "client", waiting={sponsor: HOLDER})
    assert client["turn"]["detail"] == "Waiting for Zz Holder Permit"


@pytest.mark.asyncio
async def test_a_proposed_paper_is_to_check_even_when_it_also_waits(db_tx):
    w = await _world(db_tx)
    both = await _slot(db_tx, w["mine"], "zz_by_client")
    got = await _summary(db_tx, w["mine"], proposed=[both], waiting={both: HOLDER})
    assert got["turn"]["detail"] == "1 document to check"
    assert got["counts"]["to_send"] == 0


@pytest.mark.asyncio
async def test_two_practices_are_counted_and_one_service_is_named(db_tx):
    w = await _world(db_tx)
    first = await _slot(db_tx, w["mine"], "zz_by_client")
    second = await _slot(db_tx, w["mine"], "zz_legacy")
    two = {first: HOLDER, second: (900_002, "Zz Other Permit")}
    assert (await _summary(db_tx, w["mine"], waiting=two))["turn"]["detail"] == (
        "Waiting for 2 practices"
    )
    one = {first: HOLDER, second: HOLDER}
    assert (await _summary(db_tx, w["mine"], waiting=one))["turn"]["detail"] == (
        "Waiting for Zz Holder Permit"
    )
    nameless = {first: (900_001, None), second: (900_001, None)}
    assert (await _summary(db_tx, w["mine"], waiting=nameless))["turn"]["detail"] == (
        "Waiting for 1 practice"
    )


@pytest.mark.asyncio
async def test_an_optional_waiting_paper_says_nothing(db_tx):
    w = await _world(db_tx)
    optional = await _slot(db_tx, w["mine"], "zz_by_client", required=False)
    got = await _summary(db_tx, w["mine"], waiting={optional: HOLDER})
    assert got["turn"] == {"who": "ours", "label": "Our turn", "detail": None}


@pytest.mark.asyncio
async def test_an_asked_paper_in_process_that_waits_is_not_handed_back(db_tx):
    w = await _world(db_tx)
    await db_tx.execute("UPDATE practices SET status = 'on_process' WHERE id = $1", w["mine"])
    asked = await _slot(db_tx, w["mine"], "zz_asked_us")
    await _request(db_tx, w["mine"], asked, "zz_asked_us")
    assert (await _summary(db_tx, w["mine"]))["turn"]["who"] == "client"
    got = await _summary(db_tx, w["mine"], waiting={asked: HOLDER})
    assert got["turn"]["detail"] == "Waiting for Zz Holder Permit"


@pytest.mark.asyncio
async def test_the_statements_are_those_of_before_unless_a_slot_waits(db_tx):
    w = await _world(db_tx)
    paper = await _slot(db_tx, w["mine"], "zz_by_client")
    for waiting in (None, {}):
        spy = Spy(db_tx)
        await module.practice_summary(spy, w["mine"], "staff", waiting=waiting)
        assert spy.sql[1] == (module.COUNTS_SQL, (w["mine"],))
        spy = Spy(db_tx)
        await module.practice_summary(
            spy, w["mine"], "staff", proposed_slot_ids=[paper], waiting=waiting
        )
        assert spy.sql[1] == (module.COUNTS_WITH_PROPOSALS_SQL, (w["mine"], [paper]))
    spy = Spy(db_tx)
    await module.practice_summary(spy, w["mine"], "staff", waiting={paper: HOLDER})
    assert len(spy.sql) == 2 and spy.sql[1][1] == (w["mine"], [paper])
    spy = Spy(db_tx)
    await module.practice_summary(
        spy, w["mine"], "staff", proposed_slot_ids=[paper], waiting={paper: HOLDER}
    )
    assert len(spy.sql) == 2 and spy.sql[1][1] == (w["mine"], [paper], [paper])
