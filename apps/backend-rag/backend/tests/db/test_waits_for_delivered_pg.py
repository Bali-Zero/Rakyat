"""A slot keeps waiting for a completed practice while its result is to follow (D4d4).

The world of the delivered-result tests (D4d3), on a real Postgres inside the rolled-back
transaction, with a scratch ``practice_visa_followups`` holding the two columns the read uses, of
the production types (``practice_id`` integer, ``fulfilled_at`` timestamptz). In that world the
client's holder permit is completed; here its e-ITAS is not delivered yet (only its e-visa is) and
its follow-up is open, as for a permit issued after entry. Invented names and ``example.test``
mailboxes only.
"""

from __future__ import annotations

import pytest

from backend.services.crm.waits_for import waits_for_practice
from backend.tests.db.test_document_reuse_delivered_pg import (
    DECREE,
    NIB,
    SPONSOR,
    STAY,
    WHO,
    deliver,
    join,
    practice,
    slot,
    sources,
    world,
)
from backend.tests.db.test_waits_for_pg import needs

FOLLOWUPS = """CREATE TABLE practice_visa_followups (
    practice_id integer PRIMARY KEY REFERENCES practices(id),
    fulfilled_at timestamptz
)"""


async def to_follow_world(conn, monkeypatch) -> dict:
    """The holder permit, completed at the e-visa, still owes its e-ITAS; the child's dependent
    permit, in the same case, needs the sponsor's permit."""
    w = await world(conn, monkeypatch)
    await conn.execute(FOLLOWUPS)
    await conn.execute("DELETE FROM practice_delivery_slots WHERE document_id = $1", w["doc"])
    w["evisa"] = await deliver(conn, w, w["holder"], "evisa", key="document_1")
    await conn.execute("INSERT INTO practice_visa_followups (practice_id) VALUES ($1)", w["holder"])
    await conn.execute("ALTER TABLE practices DISABLE TRIGGER USER")
    return w


async def waits(conn, p, owners=None) -> list[tuple]:
    found = (await waits_for_practice(conn, p, owners))["slots"]
    return [(s["slot_id"], s["from_practice_id"], s["from_status"]) for s in found]


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["completed", " Completed "])
async def test_the_dependent_waits_for_the_sponsors_permit_still_to_follow(
    db_tx, monkeypatch, status
):
    w = await to_follow_world(db_tx, monkeypatch)
    await db_tx.execute("UPDATE practices SET status = $1 WHERE id = $2", status, w["holder"])
    assert await waits(db_tx, w["dependent"]) == [(w["slot"], w["holder"], status)]
    assert await sources(db_tx, w["dependent"]) == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change",
    [
        "DELETE FROM practice_visa_followups",
        "UPDATE practice_visa_followups SET practice_id = {dependent}",
        "UPDATE practice_visa_followups SET fulfilled_at = now()",
        "UPDATE practices SET status = 'cancelled' WHERE id = {holder}",
        "UPDATE practices SET status = 'canceled' WHERE id = {holder}",
        "UPDATE practices SET assigned_to = 'other@example.test' WHERE id = {holder}",
        "UPDATE service_links SET active = false WHERE id = {sponsor_link}",
        "DELETE FROM practice_case_members WHERE practice_id = {holder}",
        "UPDATE practices SET family_member_id = {child} WHERE id = {holder}",
    ],
)
async def test_each_broken_condition_ends_the_wait_for_a_result_to_follow(
    db_tx, monkeypatch, change
):
    w = await to_follow_world(db_tx, monkeypatch)
    assert await waits(db_tx, w["dependent"], [WHO]) == [(w["slot"], w["holder"], "completed")]
    await db_tx.execute(change.format(**w))
    assert await waits(db_tx, w["dependent"], [WHO]) == []


@pytest.mark.asyncio
async def test_a_paper_the_table_does_not_name_does_not_wait_for_a_completed_practice(
    db_tx, monkeypatch
):
    w = await to_follow_world(db_tx, monkeypatch)
    await needs(db_tx, "zz_holder_permit", "zz_venue", "zz_letter")
    venue = await practice(db_tx, w, w["zz_venue"])
    await join(db_tx, w["case"], venue)
    letter = await slot(db_tx, venue, "zz_letter")
    assert await waits(db_tx, venue) == []
    await db_tx.execute("UPDATE practices SET status = 'in_progress' WHERE id = $1", w["holder"])
    assert await waits(db_tx, venue) == [(letter, w["holder"], "in_progress")]


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["itas", "itap"])
async def test_the_delivered_permit_ends_the_wait_and_is_proposed(db_tx, monkeypatch, kind):
    w = await to_follow_world(db_tx, monkeypatch)
    doc = await deliver(db_tx, w, w["holder"], kind, key="document_2")
    assert await waits(db_tx, w["dependent"]) == []
    assert await sources(db_tx, w["dependent"]) == [(w["holder"], doc)]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change",
    [
        "UPDATE documents SET is_archived = true WHERE id = {doc}",
        "UPDATE documents SET deleted_at = now() WHERE id = {doc}",
        "UPDATE documents SET status = 'deleted' WHERE id = {doc}",
        "UPDATE documents SET expiry_date = CURRENT_DATE - 1 WHERE id = {doc}",
        "UPDATE documents SET family_member_id = {child} WHERE id = {doc}",
        "UPDATE documents SET practice_id = {dependent} WHERE id = {doc}",
        "UPDATE documents SET client_id = {client} + 1 WHERE id = {doc}",
        "UPDATE documents SET document_type = 'itk' WHERE id = {doc}",
        "DELETE FROM practice_delivery_slots WHERE document_id = {doc}",
    ],
)
async def test_a_delivered_permit_that_does_not_count_leaves_the_wait_and_no_proposal(
    db_tx, monkeypatch, change
):
    w = await to_follow_world(db_tx, monkeypatch)
    w["doc"] = await deliver(db_tx, w, w["holder"], key="document_2")
    await db_tx.execute("UPDATE documents SET expiry_date = CURRENT_DATE WHERE id = $1", w["doc"])
    assert await waits(db_tx, w["dependent"]) == []
    assert await sources(db_tx, w["dependent"]) == [(w["holder"], w["doc"])]
    await db_tx.execute(change.format(**w))
    assert await waits(db_tx, w["dependent"]) == [(w["slot"], w["holder"], "completed")]
    assert await sources(db_tx, w["dependent"]) == []


@pytest.mark.asyncio
async def test_a_result_to_follow_and_an_open_practice_of_the_same_rank_tie(db_tx, monkeypatch):
    w = await to_follow_world(db_tx, monkeypatch)
    other = await practice(db_tx, w, w["zz_holder_permit"])
    await join(db_tx, w["case"], other)
    assert await waits(db_tx, w["dependent"]) == []
    await db_tx.execute(
        "INSERT INTO practice_link_openings (practice_id, link_id, request_id, opened_practice_id,"
        " opened_by) VALUES ($1, $2, gen_random_uuid(), $3, $4)",
        w["holder"],
        w["sponsor_link"],
        w["dependent"],
        WHO,
    )
    assert await waits(db_tx, w["dependent"]) == [(w["slot"], w["holder"], "completed")]


@pytest.mark.asyncio
async def test_a_stay_permit_waits_for_the_same_person_and_a_sponsors_for_another(
    db_tx, monkeypatch
):
    w = await world(db_tx, monkeypatch)
    case = await db_tx.fetchval(
        "INSERT INTO practice_cases (title, created_by) VALUES ('Zz Case 2', $1) RETURNING id", WHO
    )
    tax = await practice(db_tx, w, w["zz_tax_number"], person=w["child"])
    stay = await slot(db_tx, tax, STAY)
    clients = await practice(db_tx, w, w["zz_holder_permit"])
    await join(db_tx, case, tax, clients)
    assert await waits(db_tx, tax) == []
    childs = await practice(db_tx, w, w["zz_holder_permit"], person=w["child"])
    dependent = await practice(db_tx, w, w["zz_dependent_permit"], person=w["child"])
    sponsor = await slot(db_tx, dependent, SPONSOR)
    await join(db_tx, case, childs, dependent)
    assert await waits(db_tx, tax) == [(stay, childs, "in_progress")]
    assert await waits(db_tx, dependent) == [(sponsor, clients, "in_progress")]


@pytest.mark.asyncio
async def test_a_company_paper_waits_whoever_the_practices_are_for(db_tx, monkeypatch):
    w = await world(db_tx, monkeypatch)
    case = await db_tx.fetchval(
        "INSERT INTO practice_cases (title, created_by) VALUES ('Zz Case 2', $1) RETURNING id", WHO
    )
    company = await practice(db_tx, w, w["zz_company"], person=w["child"])
    venue = await practice(db_tx, w, w["zz_venue"])
    investor = await practice(db_tx, w, w["zz_holder_permit"], person=w["child"])
    await join(db_tx, case, company, venue, investor)
    nib = await slot(db_tx, venue, NIB)
    decree = await slot(db_tx, investor, DECREE)
    assert await waits(db_tx, venue) == [(nib, company, "in_progress")]
    assert await waits(db_tx, investor) == [(decree, company, "in_progress")]
