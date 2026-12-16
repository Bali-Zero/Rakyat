"""A slot waits for another practice of its case (D4d) on a real Postgres.

The scratch schema of the situation tests (practices, slots, cards, questions and the committed
migration 441 of the links) is first on the search path inside the rolled-back transaction, with
the few columns this read adds (the client and the person of a practice, the type's name) and the
committed migrations 424 (cases) and 443 (openings). The groups, types and links here are the
test's own, with invented keys. Invented names and ``example.test`` mailboxes only.
"""

from __future__ import annotations

import pytest

from backend.services.crm.waits_for import waits_for_practice
from backend.tests.db.test_service_links_pg import M443, group, type_id
from backend.tests.db.test_situation_write_pg import _build, _forward

SCHEMA = "zz_waits_for"
WHO = "staff@example.test"
OTHER = "other@example.test"
SPONSOR = "zz_sponsor_permit"
STAY = "zz_stay_permit"
EXTRA_DDL = """
ALTER TABLE practice_types ADD COLUMN name text;
ALTER TABLE practices ADD COLUMN client_id integer, ADD COLUMN family_member_id bigint;
CREATE TABLE clients (id serial PRIMARY KEY, full_name varchar);
CREATE TABLE client_family_members (id bigserial PRIMARY KEY, client_id integer, full_name text);
"""


async def needs(conn, origin: str, target: str, document_type: str, *, active: bool = True) -> int:
    return await conn.fetchval(
        "INSERT INTO service_links (from_group, to_group, one_per, needs_document_type, reason, "
        "source, sort_order, active) VALUES ($1, $2, 'person', $3, 'Zz reason.', 'house', 1, $4) "
        "RETURNING id",
        origin,
        target,
        document_type,
        active,
    )


async def practice(conn, w, typ, *, person=None, status="inquiry", who=WHO, client=None) -> int:
    return await conn.fetchval(
        "INSERT INTO practices (client_id, practice_type_id, family_member_id, status, assigned_to)"
        " VALUES ($1, $2, $3, $4, $5) RETURNING id",
        client or w["client"],
        typ,
        person,
        status,
        who,
    )


async def case_of(conn, *practices) -> int:
    case = await conn.fetchval(
        "INSERT INTO practice_cases (title, created_by) VALUES ('Zz Case', $1) RETURNING id", WHO
    )
    for p in practices:
        await conn.execute(
            "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, $3)",
            case,
            p,
            WHO,
        )
    return case


async def slot(conn, p, document_type, status="pending", file_id=None) -> int:
    return await conn.fetchval(
        "INSERT INTO practice_required_documents (practice_id, document_type, document_label,"
        " status, uploaded_file_id) VALUES ($1, $2, 'Zz Label', $3, $4) RETURNING id",
        p,
        document_type,
        status,
        file_id,
    )


async def world(conn) -> dict:
    """The client holds a permit; the child's dependent permit needs the sponsor's permit; a tax
    number needs the person's stay permit. One case holds the holder's permit and the child's."""
    await _build(conn, SCHEMA)
    await conn.execute(EXTRA_DDL)
    for name in ("424_practice_cases.sql", M443):
        await conn.execute(_forward(name))
    w: dict = {}
    w["client"] = await conn.fetchval(
        "INSERT INTO clients (full_name) VALUES ('Zz Holder') RETURNING id"
    )
    w["child"], w["spouse"] = [
        await conn.fetchval(
            "INSERT INTO client_family_members (client_id, full_name) VALUES ($1, $2) RETURNING id",
            w["client"],
            name,
        )
        for name in ("Zz Child", "Zz Spouse")
    ]
    w["holder_t"] = await type_id(conn, "zz_holder_permit", name="Zz Holder Permit")
    w["dependent_t"] = await type_id(conn, "zz_dependent_permit", name="Zz Dependent Permit")
    w["tax_t"] = await type_id(conn, "zz_tax_number", name="Zz Tax Number")
    w["other_t"] = await type_id(conn, "zz_other_service", name="Zz Other")
    await group(conn, "zz_holder", w["holder_t"])
    await group(conn, "zz_dependent", w["dependent_t"])
    await group(conn, "zz_tax", w["tax_t"])
    await group(conn, "zz_other", w["other_t"])
    w["sponsor_link"] = await needs(conn, "zz_holder", "zz_dependent", SPONSOR)
    w["stay_link"] = await needs(conn, "zz_holder", "zz_tax", STAY)
    w["holder"] = await practice(conn, w, w["holder_t"])
    w["dependent"] = await practice(conn, w, w["dependent_t"], person=w["child"])
    w["case"] = await case_of(conn, w["holder"], w["dependent"])
    w["slot"] = await slot(conn, w["dependent"], SPONSOR)
    w["passport"] = await slot(conn, w["dependent"], "zz_passport")
    return w


async def waits(conn, p, owners=None) -> list[dict]:
    return (await waits_for_practice(conn, p, owners))["slots"]


@pytest.mark.asyncio
async def test_a_dependent_slot_waits_for_the_holders_open_permit(db_tx):
    w = await world(db_tx)
    assert await waits_for_practice(db_tx, w["dependent"], None) == {
        "available": True,
        "slots": [
            {
                "slot_id": w["slot"],
                "document_type": SPONSOR,
                "document_label": "Zz Label",
                "from_practice_id": w["holder"],
                "from_service": "Zz Holder Permit",
                "from_status": "inquiry",
                "from_person": "Zz Holder",
                "from_is_client": True,
            }
        ],
    }
    assert await waits(db_tx, w["holder"]) == []


async def _link_inactive(conn, w):
    await conn.execute("UPDATE service_links SET active = false WHERE id = $1", w["sponsor_link"])


async def _link_needs_another_type(conn, w):
    await conn.execute(
        "UPDATE service_links SET needs_document_type = 'zz_else' WHERE id = $1", w["sponsor_link"]
    )


async def _holder_type_outside_the_origin(conn, w):
    await conn.execute(
        "UPDATE practices SET practice_type_id = $1 WHERE id = $2", w["other_t"], w["holder"]
    )


async def _dependent_type_outside_the_target(conn, w):
    await conn.execute(
        "UPDATE practices SET practice_type_id = $1 WHERE id = $2", w["other_t"], w["dependent"]
    )


async def _holder_completed(conn, w):
    await conn.execute("UPDATE practices SET status = 'Completed ' WHERE id = $1", w["holder"])


async def _holder_cancelled(conn, w):
    await conn.execute("UPDATE practices SET status = 'cancelled' WHERE id = $1", w["holder"])


async def _holder_in_another_case(conn, w):
    await conn.execute("DELETE FROM practice_case_members WHERE practice_id = $1", w["holder"])
    await case_of(conn, w["holder"])


async def _holder_in_no_case(conn, w):
    await conn.execute("DELETE FROM practice_case_members WHERE practice_id = $1", w["holder"])


async def _holder_of_another_client(conn, w):
    other = await conn.fetchval("INSERT INTO clients (full_name) VALUES ('Zz Else') RETURNING id")
    await conn.execute("UPDATE practices SET client_id = $1 WHERE id = $2", other, w["holder"])


def _slot_status(status):
    async def change(conn, w):
        await conn.execute(
            "UPDATE practice_required_documents SET status = $1 WHERE id = $2", status, w["slot"]
        )

    change.__name__ = f"_slot_{status}"
    return change


async def _slot_pending_with_a_file(conn, w):
    await conn.execute(
        "UPDATE practice_required_documents SET uploaded_file_id = 7 WHERE id = $1", w["slot"]
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change",
    [
        _link_inactive,
        _link_needs_another_type,
        _holder_type_outside_the_origin,
        _dependent_type_outside_the_target,
        _holder_completed,
        _holder_cancelled,
        _holder_in_another_case,
        _holder_in_no_case,
        _holder_of_another_client,
        _slot_status("verified"),
        _slot_status("uploaded"),
        _slot_status("rejected"),
        _slot_pending_with_a_file,
    ],
    ids=lambda change: change.__name__.lstrip("_"),
)
async def test_each_broken_condition_leaves_the_slot_waiting_for_nobody(db_tx, change):
    w = await world(db_tx)
    assert [s["slot_id"] for s in await waits(db_tx, w["dependent"])] == [w["slot"]]
    await change(db_tx, w)
    assert await waits(db_tx, w["dependent"]) == []


@pytest.mark.asyncio
async def test_a_holder_sending_its_invoice_is_still_waited_for(db_tx):
    w = await world(db_tx)
    await db_tx.execute(
        "UPDATE practices SET status = 'sending_invoice' WHERE id = $1", w["holder"]
    )
    assert [s["from_status"] for s in await waits(db_tx, w["dependent"])] == ["sending_invoice"]


@pytest.mark.asyncio
async def test_missing_closed_or_caseless_practice(db_tx):
    w = await world(db_tx)
    assert await waits_for_practice(db_tx, 999_999, None) is None
    await db_tx.execute("UPDATE practices SET status = 'Cancelled' WHERE id = $1", w["dependent"])
    assert await waits_for_practice(db_tx, w["dependent"], None) == {
        "available": False,
        "slots": [],
    }
    await db_tx.execute("UPDATE practices SET status = 'inquiry' WHERE id = $1", w["dependent"])
    await db_tx.execute("DELETE FROM practice_case_members WHERE practice_id = $1", w["dependent"])
    assert await waits_for_practice(db_tx, w["dependent"], None) == {
        "available": False,
        "slots": [],
    }


async def _tax_world(conn):
    """The child's tax number in a case with the child's own permit and the client's permit."""
    w = await world(conn)
    w["tax"] = await practice(conn, w, w["tax_t"], person=w["child"])
    w["child_permit"] = await practice(conn, w, w["holder_t"], person=w["child"])
    for p in (w["tax"], w["child_permit"]):
        await conn.execute(
            "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, $3)",
            w["case"],
            p,
            WHO,
        )
    w["stay"] = await slot(conn, w["tax"], STAY)
    return w


@pytest.mark.asyncio
async def test_the_same_person_beats_the_client_in_person(db_tx):
    w = await _tax_world(db_tx)
    [got] = await waits(db_tx, w["tax"])
    assert (got["from_practice_id"], got["from_person"], got["from_is_client"]) == (
        w["child_permit"],
        "Zz Child",
        False,
    )


@pytest.mark.asyncio
async def test_the_opening_beats_the_same_person(db_tx):
    w = await _tax_world(db_tx)
    await db_tx.execute(
        "INSERT INTO practice_link_openings (practice_id, link_id, request_id, opened_practice_id,"
        " opened_by) VALUES ($1, $2, gen_random_uuid(), $3, $4)",
        w["holder"],
        w["stay_link"],
        w["tax"],
        WHO,
    )
    assert [s["from_practice_id"] for s in await waits(db_tx, w["tax"])] == [w["holder"]]


async def _sponsor_link(conn, w):
    return w["sponsor_link"]


def _link_between_the_same_types(needs_paper, active):
    """A second pair of groups holding the holder's and the tax number's types, linked."""

    async def make(conn, w):
        await group(conn, "zz_holder_b", w["holder_t"])
        await group(conn, "zz_tax_b", w["tax_t"])
        return await needs(conn, "zz_holder_b", "zz_tax_b", needs_paper, active=active)

    make.__name__ = f"_same_types_{needs_paper}_{'active' if active else 'inactive'}"
    return make


async def _link_towards_a_group_without_the_target_type(conn, w):
    """From the holder's group and needing the paper, but towards a group the tax number is not in."""
    return await needs(conn, "zz_holder", "zz_other", STAY)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "opening_link",
    [
        _sponsor_link,
        _link_between_the_same_types("zz_else", True),
        _link_between_the_same_types(STAY, False),
        _link_towards_a_group_without_the_target_type,
    ],
    ids=lambda make: make.__name__.lstrip("_"),
)
async def test_an_opening_through_a_link_that_does_not_qualify_is_no_opening(db_tx, opening_link):
    w = await _tax_world(db_tx)
    await db_tx.execute(
        "INSERT INTO practice_link_openings (practice_id, link_id, request_id, opened_practice_id,"
        " opened_by) VALUES ($1, $2, gen_random_uuid(), $3, $4)",
        w["holder"],
        await opening_link(db_tx, w),
        w["tax"],
        WHO,
    )
    assert [s["from_practice_id"] for s in await waits(db_tx, w["tax"])] == [w["child_permit"]]


@pytest.mark.asyncio
async def test_the_client_in_person_beats_another_member(db_tx):
    w = await world(db_tx)
    spouse = await practice(db_tx, w, w["holder_t"], person=w["spouse"])
    await db_tx.execute(
        "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, $3)",
        w["case"],
        spouse,
        WHO,
    )
    assert [s["from_practice_id"] for s in await waits(db_tx, w["dependent"])] == [w["holder"]]
    await db_tx.execute("UPDATE practices SET status = 'completed' WHERE id = $1", w["holder"])
    assert [s["from_practice_id"] for s in await waits(db_tx, w["dependent"])] == [spouse]


@pytest.mark.asyncio
async def test_a_tie_at_the_best_rank_waits_for_nobody_even_with_a_unique_worse_rank(db_tx):
    w = await world(db_tx)
    second = await practice(db_tx, w, w["holder_t"])
    spouse = await practice(db_tx, w, w["holder_t"], person=w["spouse"])
    for p in (second, spouse):
        await db_tx.execute(
            "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, $3)",
            w["case"],
            p,
            WHO,
        )
    assert await waits(db_tx, w["dependent"]) == []


async def join_case(conn, w, *practices) -> None:
    for p in practices:
        await conn.execute(
            "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, $3)",
            w["case"],
            p,
            WHO,
        )


@pytest.mark.asyncio
async def test_a_tie_of_two_open_candidates_waits_for_nobody(db_tx):
    w = await world(db_tx)
    await join_case(db_tx, w, await practice(db_tx, w, w["holder_t"]))
    assert await waits(db_tx, w["dependent"]) == []


@pytest.mark.asyncio
async def test_a_practice_the_caller_may_not_see_is_no_candidate(db_tx):
    w = await world(db_tx)
    await db_tx.execute("UPDATE practices SET assigned_to = $1 WHERE id = $2", OTHER, w["holder"])
    spouse = await practice(db_tx, w, w["holder_t"], person=w["spouse"])
    await join_case(db_tx, w, spouse)
    assert [s["from_practice_id"] for s in await waits(db_tx, w["dependent"], [WHO])] == [spouse]
    assert [s["from_practice_id"] for s in await waits(db_tx, w["dependent"], [OTHER])] == [
        w["holder"]
    ]
    assert [s["from_practice_id"] for s in await waits(db_tx, w["dependent"])] == [w["holder"]]
    assert await waits(db_tx, w["dependent"], []) == []


@pytest.mark.asyncio
async def test_a_hidden_practice_of_the_same_rank_makes_no_tie(db_tx):
    w = await world(db_tx)
    await join_case(db_tx, w, await practice(db_tx, w, w["holder_t"], who=OTHER))
    assert [s["from_practice_id"] for s in await waits(db_tx, w["dependent"], [WHO])] == [
        w["holder"]
    ]
    assert await waits(db_tx, w["dependent"]) == []


@pytest.mark.asyncio
async def test_a_practice_is_never_its_own_source(db_tx):
    w = await world(db_tx)
    await db_tx.execute(
        "INSERT INTO service_group_members (group_key, practice_type_id) VALUES ('zz_holder', $1)",
        w["dependent_t"],
    )
    assert [s["from_practice_id"] for s in await waits(db_tx, w["dependent"])] == [w["holder"]]


async def stranger_member(conn) -> int:
    """A family member row of another client."""
    other = await conn.fetchval("INSERT INTO clients (full_name) VALUES ('Zz Else') RETURNING id")
    return await conn.fetchval(
        "INSERT INTO client_family_members (client_id, full_name) VALUES ($1, 'Zz Stranger')"
        " RETURNING id",
        other,
    )


@pytest.mark.asyncio
async def test_a_family_member_of_another_client_lends_no_name(db_tx):
    w = await world(db_tx)
    await db_tx.execute(
        "UPDATE practices SET family_member_id = $1 WHERE id = $2",
        await stranger_member(db_tx),
        w["holder"],
    )
    [got] = await waits(db_tx, w["dependent"])
    assert (got["from_practice_id"], got["from_person"], got["from_is_client"]) == (
        w["holder"],
        None,
        False,
    )


@pytest.mark.asyncio
async def test_a_blank_name_is_null(db_tx):
    w = await world(db_tx)
    await db_tx.execute("UPDATE clients SET full_name = '  ' WHERE id = $1", w["client"])
    [got] = await waits(db_tx, w["dependent"])
    assert (got["from_person"], got["from_is_client"]) == (None, True)


class Spy:
    def __init__(self, conn):
        self.conn, self.calls = conn, 0

    async def fetchrow(self, sql, *args):
        self.calls += 1
        return await self.conn.fetchrow(sql, *args)

    async def fetch(self, sql, *args):
        self.calls += 1
        return await self.conn.fetch(sql, *args)

    async def fetchval(self, sql, *args):
        self.calls += 1
        return await self.conn.fetchval(sql, *args)


@pytest.mark.asyncio
async def test_two_statements_whatever_the_case_holds(db_tx):
    w = await _tax_world(db_tx)
    spy = Spy(db_tx)
    assert len((await waits_for_practice(spy, w["tax"], [WHO]))["slots"]) == 1
    assert spy.calls == 2
