"""The portal's list of a client's papers says which slot comes out of another practice (D4d).

The world is the one of ``test_waits_for_pg`` (its scratch schema first on the search path inside
the rolled-back transaction), with the few columns and tables the portal's statement reads. The
route is called as a function with a pool double that hands out the test's connection. Invented
names only.
"""

from __future__ import annotations

import pytest

from backend.app.routers import portal
from backend.services.crm.waits_for import waits_for_practice, waits_for_practices
from backend.tests.db.test_waits_for_pg import (
    SPONSOR,
    STAY,
    WHO,
    practice,
    slot,
    stranger_member,
    world,
)

PORTAL_DDL = """
ALTER TABLE practices ADD COLUMN practice_type_code text;
ALTER TABLE practices ADD COLUMN IF NOT EXISTS client_visible boolean;
CREATE TABLE practice_document_requests (
    id serial PRIMARY KEY, practice_id integer, required_document_id integer,
    requested_at timestamptz, requested_by text
);
CREATE TABLE team_members (id serial PRIMARY KEY, email text, name text, role text);
"""


class _Pool:
    def __init__(self, conn):
        self.conn = conn

    def acquire(self):
        return self

    async def __aenter__(self):
        return self.conn

    async def __aexit__(self, *exc):
        return False


async def _portal(conn, client):
    out = await portal.get_required_documents(client={"client_id": client}, db_pool=_Pool(conn))
    assert out["success"] is True
    return {item["id"]: item for item in out["data"]}


async def _world(conn):
    w = await world(conn)
    await conn.execute(PORTAL_DDL)
    return w


@pytest.mark.asyncio
async def test_the_waiting_slot_names_the_holders_service_and_nothing_else_is_marked(db_tx):
    w = await _world(db_tx)
    items = await _portal(db_tx, w["client"])
    assert items[w["slot"]]["comes_from"] == {
        "service": "Zz Holder Permit",
        "person": "Zz Holder",
        "is_client": True,
    }
    assert items[w["slot"]]["document_type"] == SPONSOR
    assert "comes_from" not in items[w["passport"]]
    assert sum("comes_from" in item for item in items.values()) == 1


@pytest.mark.asyncio
async def test_a_family_members_practice_is_named_by_that_person(db_tx):
    w = await _world(db_tx)
    tax = await practice(db_tx, w, w["tax_t"], person=w["child"])
    child_permit = await practice(db_tx, w, w["holder_t"], person=w["child"])
    for p in (tax, child_permit):
        await db_tx.execute(
            "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, $3)",
            w["case"],
            p,
            WHO,
        )
    stay = await slot(db_tx, tax, STAY)
    items = await _portal(db_tx, w["client"])
    assert items[stay]["comes_from"] == {
        "service": "Zz Holder Permit",
        "person": "Zz Child",
        "is_client": False,
    }


@pytest.mark.asyncio
async def test_a_failed_read_of_one_practice_leaves_only_that_practice_unmarked(db_tx, monkeypatch):
    w = await _world(db_tx)
    other_dependent = await practice(db_tx, w, w["dependent_t"], person=w["spouse"])
    await db_tx.execute(
        "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, $3)",
        w["case"],
        other_dependent,
        WHO,
    )
    other_slot = await slot(db_tx, other_dependent, SPONSOR)
    real = portal.waits_for_practice

    async def failing_for_the_first(conn, practice_id, owners, **kw):
        if practice_id == w["dependent"]:
            raise RuntimeError("Zz refused by the test")
        return await real(conn, practice_id, owners, **kw)

    monkeypatch.setattr(portal, "waits_for_practice", failing_for_the_first)
    items = await _portal(db_tx, w["client"])
    assert "comes_from" not in items[w["slot"]]
    assert items[other_slot]["comes_from"]["service"] == "Zz Holder Permit"


@pytest.mark.asyncio
async def test_a_completed_holder_gives_the_paper_back_to_the_list_unmarked(db_tx):
    w = await _world(db_tx)
    await db_tx.execute("UPDATE practices SET status = 'completed' WHERE id = $1", w["holder"])
    assert "comes_from" not in (await _portal(db_tx, w["client"]))[w["slot"]]


@pytest.mark.asyncio
async def test_a_family_member_of_another_client_is_not_named(db_tx):
    w = await _world(db_tx)
    await db_tx.execute(
        "UPDATE practices SET family_member_id = $1 WHERE id = $2",
        await stranger_member(db_tx),
        w["holder"],
    )
    assert (await _portal(db_tx, w["client"]))[w["slot"]]["comes_from"] == {
        "service": "Zz Holder Permit",
        "person": None,
        "is_client": False,
    }


# ---- a practice hidden from the client is not named as the one a paper comes out of -------------


async def _hide(conn, practice_id, flag):
    await conn.execute("UPDATE practices SET client_visible = $1 WHERE id = $2", flag, practice_id)


async def _join(conn, w, practice_id):
    await conn.execute(
        "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, $3)",
        w["case"],
        practice_id,
        WHO,
    )


@pytest.mark.asyncio
async def test_a_hidden_holder_is_not_named_on_the_clients_list(db_tx):
    w = await _world(db_tx)
    await _hide(db_tx, w["holder"], False)
    assert "comes_from" not in (await _portal(db_tx, w["client"]))[w["slot"]]
    # the team's read and the client's own read differ only by the argument
    staff = await waits_for_practice(db_tx, w["dependent"], None)
    assert [s["from_practice_id"] for s in staff["slots"]] == [w["holder"]]
    own = await waits_for_practice(db_tx, w["dependent"], None, client_view=True)
    assert own == {"available": True, "slots": []}
    batch = await waits_for_practices(db_tx, None, ["inquiry"])
    assert [s["from_practice_id"] for s in batch[w["dependent"]]] == [w["holder"]]


@pytest.mark.asyncio
@pytest.mark.parametrize("flag", [True, None])
async def test_a_visible_or_unset_holder_is_named_as_before(db_tx, flag):
    w = await _world(db_tx)
    await _hide(db_tx, w["holder"], flag)
    assert (await _portal(db_tx, w["client"]))[w["slot"]]["comes_from"]["service"] == (
        "Zz Holder Permit"
    )


@pytest.mark.asyncio
async def test_a_hidden_candidate_is_dropped_before_the_ranking_and_breaks_no_tie(db_tx):
    w = await _world(db_tx)
    second = await practice(db_tx, w, w["holder_t"])
    await _join(db_tx, w, second)
    # two holders of the client in person share the best rank: the slot waits for nobody
    assert await waits_for_practice(db_tx, w["dependent"], None) == {
        "available": True,
        "slots": [],
    }
    await _hide(db_tx, second, False)
    own = await waits_for_practice(db_tx, w["dependent"], None, client_view=True)
    assert [s["from_practice_id"] for s in own["slots"]] == [w["holder"]]
    assert (await _portal(db_tx, w["client"]))[w["slot"]]["comes_from"]["service"] == (
        "Zz Holder Permit"
    )
    assert (await waits_for_practice(db_tx, w["dependent"], None))["slots"] == []
