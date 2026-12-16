"""An extension is proposed the papers verified on the practice it was opened from (V5d), on a real
Postgres.

The tables are scratch tables with only the columns the service reads, in a scratch schema first on
the search path; migrations 424, 443, 454, 383 and 461 are executed forward in it, and the world is
the one of ``test_reuse_intake_pg``. Everything lives in the rolled-back transaction. Invented names
and ``example.test`` mailboxes only.
"""

import pytest

from backend.services.crm import document_reuse
from backend.services.crm.document_reuse import (
    confirm_reuse,
    decline_reuse,
    reuse_proposals_for_practice,
    reuse_proposals_to_confirm,
)
from backend.tests.db.test_reuse_intake_pg import (
    CLIENT,
    OTHER_CLIENT,
    WHO,
    Spy,
    by_slot,
    decisions,
    in_a_case,
    intake,
    practice,
    proposals,
)
from backend.tests.db.test_reuse_intake_pg import world as intake_world
from backend.tests.db.test_situation_write_pg import _forward

OPENER_SLOTS = ("passport", "photo", "cv")


async def world(conn, monkeypatch):
    typ = await intake_world(conn, monkeypatch)
    await conn.execute(_forward("461_practice_stay_dates.sql"))
    return typ


async def verify(conn, target, kind, *, client=CLIENT, name=None, file=True, **columns):
    """Verify the slot of ``kind`` on ``target`` with a new document (none when ``file`` is
    false); ``columns`` are set on the document."""
    found = None
    if file:
        found = await conn.fetchval(
            "INSERT INTO documents (client_id, practice_id, document_type, file_name, status)"
            " VALUES ($1, $2, $3, $4, 'active') RETURNING id",
            client,
            target,
            kind,
            name or f"zz_{kind}.pdf",
        )
        for column, value in columns.items():
            await conn.execute(f"UPDATE documents SET {column} = $1 WHERE id = $2", value, found)
    await conn.execute(
        "UPDATE practice_required_documents SET status = 'verified', uploaded_file_id = $3"
        " WHERE practice_id = $1 AND document_type = $2",
        target,
        kind,
        found,
    )
    return found


async def link(conn, opener, extension):
    await conn.execute(
        "INSERT INTO practice_stay_dates (practice_id, entry_date, entry_source, written_by,"
        " extension, extension_practice_id, extension_by, extension_at)"
        " VALUES ($1, '2026-11-20', 'proposed', $2, 'opened', $3, $2, now())",
        opener,
        WHO,
        extension,
    )


async def opened(conn, typ, **kw):
    """An opener with passport and photo verified, and the extension opened from it."""
    opener = await practice(conn, typ, status="completed", slots=OPENER_SLOTS)
    passport = await verify(conn, opener, "passport")
    photo = await verify(conn, opener, "photo")
    target = await practice(conn, typ, **kw)
    await link(conn, opener, target)
    return opener, target, passport, photo


async def carried(conn, target, **kw):
    return await by_slot(conn, target, include_intake=False, **kw)


@pytest.mark.asyncio
async def test_the_passport_and_the_photo_of_the_opener_are_proposed(db_tx, monkeypatch):
    typ = await world(db_tx, monkeypatch)
    opener, target, passport, photo = await opened(db_tx, typ)
    assert await reuse_proposals_for_practice(db_tx, target, None, include_intake=False) != {
        "available": False,
        "proposals": [],
    }
    got = await carried(db_tx, target)
    assert set(got) == {"passport", "photo"}
    for kind, doc in (("passport", passport), ("photo", photo)):
        one = got[kind]
        assert (one["source"], one["from_practice_id"], one["from_service"]) == (
            "case",
            opener,
            "Zz Service",
        )
        assert (one["document_id"], one["file_name"]) == (doc, f"zz_{kind}.pdf")
    assert "current_stay_permit" not in got


@pytest.mark.asyncio
async def test_a_practice_of_the_client_that_is_not_the_extension_gets_nothing(db_tx, monkeypatch):
    typ = await world(db_tx, monkeypatch)
    _opener, _target, _passport, _photo = await opened(db_tx, typ)
    stranger = await practice(db_tx, typ)
    assert await reuse_proposals_for_practice(db_tx, stranger, None, include_intake=False) == {
        "available": False,
        "proposals": [],
    }
    assert await proposals(db_tx, stranger) == []


@pytest.mark.asyncio
async def test_another_practice_of_the_client_is_never_a_source(db_tx, monkeypatch):
    typ = await world(db_tx, monkeypatch)
    opener, target, _passport, _photo = await opened(db_tx, typ)
    other = await practice(db_tx, typ, status="completed", slots=OPENER_SLOTS)
    await verify(db_tx, other, "cv")
    await verify(db_tx, other, "passport", name="zz_other.pdf")
    got = await carried(db_tx, target)
    assert {one["from_practice_id"] for one in got.values()} == {opener}
    assert got["passport"]["file_name"] == "zz_passport.pdf"
    assert "cv" not in got


async def _spoil_not_verified(conn, opener, target, **_):
    await conn.execute(
        "UPDATE practice_required_documents SET status = 'uploaded' WHERE practice_id = $1", opener
    )


async def _spoil_no_file(conn, opener, target, **_):
    await conn.execute(
        "UPDATE practice_required_documents SET uploaded_file_id = NULL WHERE practice_id = $1",
        opener,
    )


async def _spoil_deleted(conn, opener, target, **_):
    await conn.execute("UPDATE documents SET deleted_at = now() WHERE practice_id = $1", opener)


async def _spoil_deleted_status(conn, opener, target, **_):
    await conn.execute("UPDATE documents SET status = 'deleted' WHERE practice_id = $1", opener)


async def _spoil_archived(conn, opener, target, **_):
    await conn.execute("UPDATE documents SET is_archived = true WHERE practice_id = $1", opener)


async def _spoil_expired(conn, opener, target, **_):
    await conn.execute(
        "UPDATE documents SET expiry_date = CURRENT_DATE - 1 WHERE practice_id = $1", opener
    )


async def _spoil_other_client_file(conn, opener, target, **_):
    await conn.execute(
        "UPDATE documents SET client_id = $2 WHERE practice_id = $1", opener, OTHER_CLIENT
    )


async def _spoil_other_client_opener(conn, opener, target, **_):
    await conn.execute("UPDATE practices SET client_id = $2 WHERE id = $1", opener, OTHER_CLIENT)


async def _spoil_person(conn, opener, target, **_):
    member = await conn.fetchval(
        "INSERT INTO client_family_members (client_id, full_name) VALUES ($1, 'Zz Member')"
        " RETURNING id",
        CLIENT,
    )
    await conn.execute("UPDATE practices SET family_member_id = $2 WHERE id = $1", opener, member)


async def _spoil_cancelled(conn, opener, target, **_):
    await conn.execute("UPDATE practices SET status = 'cancelled' WHERE id = $1", opener)


async def _spoil_fresh(conn, opener, target, **_):
    await conn.execute("UPDATE service_card_documents SET reuse = 'fresh'")


async def _spoil_unlinked(conn, opener, target, **_):
    await conn.execute("DELETE FROM practice_stay_dates")


SPOILS = [
    _spoil_not_verified,
    _spoil_no_file,
    _spoil_deleted,
    _spoil_deleted_status,
    _spoil_archived,
    _spoil_expired,
    _spoil_other_client_file,
    _spoil_other_client_opener,
    _spoil_person,
    _spoil_cancelled,
    _spoil_fresh,
    _spoil_unlinked,
]


@pytest.mark.asyncio
@pytest.mark.parametrize("spoil", SPOILS, ids=lambda f: f.__name__[7:])
async def test_each_broken_condition_leaves_the_slots_without_a_proposal(db_tx, monkeypatch, spoil):
    typ = await world(db_tx, monkeypatch)
    opener, target, _passport, _photo = await opened(db_tx, typ)
    assert set(await carried(db_tx, target)) == {"passport", "photo"}
    await spoil(db_tx, opener, target)
    assert await carried(db_tx, target) == {}


@pytest.mark.asyncio
async def test_owners_without_the_assignee_of_the_opener_see_nothing(db_tx, monkeypatch):
    typ = await world(db_tx, monkeypatch)
    _opener, target, _passport, _photo = await opened(db_tx, typ)
    assert set(await carried(db_tx, target, owners=[WHO])) == {"passport", "photo"}
    assert await carried(db_tx, target, owners=["other@example.test"]) == {}
    assert set(await carried(db_tx, target, owners=None)) == {"passport", "photo"}


@pytest.mark.asyncio
async def test_confirming_verifies_the_slot_with_that_file_and_leaves_the_opener(
    db_tx, monkeypatch
):
    typ = await world(db_tx, monkeypatch)
    opener, target, passport, photo = await opened(db_tx, typ)
    slots = "SELECT * FROM practice_required_documents WHERE practice_id = $1 ORDER BY id"
    before = (
        await db_tx.fetch(slots, opener),
        await db_tx.fetchrow("SELECT * FROM documents WHERE id = $1", passport),
        await db_tx.fetchrow("SELECT * FROM practices WHERE id = $1", opener),
    )
    answer = await confirm_reuse(db_tx, target, "passport", opener, passport, None, WHO)
    assert [p["document_type"] for p in answer["proposals"]] == ["photo"]
    slot = await db_tx.fetchrow(
        "SELECT status, uploaded_file_id FROM practice_required_documents"
        " WHERE practice_id = $1 AND document_type = 'passport'",
        target,
    )
    assert (slot["status"], slot["uploaded_file_id"]) == ("verified", passport)
    assert await decisions(db_tx, target) == [("passport", opener, passport, "confirmed", WHO)]
    after = (
        await db_tx.fetch(slots, opener),
        await db_tx.fetchrow("SELECT * FROM documents WHERE id = $1", passport),
        await db_tx.fetchrow("SELECT * FROM practices WHERE id = $1", opener),
    )
    assert after == before
    assert await decisions(db_tx, opener) == []
    assert photo in [p["document_id"] for p in answer["proposals"]]


@pytest.mark.asyncio
async def test_declining_removes_that_proposal_only(db_tx, monkeypatch):
    typ = await world(db_tx, monkeypatch)
    opener, target, _passport, _photo = await opened(db_tx, typ)
    answer = await decline_reuse(db_tx, target, "passport", opener, None, WHO)
    assert [p["document_type"] for p in answer["proposals"]] == ["photo"]
    assert set(await carried(db_tx, target)) == {"photo"}
    assert [(d[0], d[1], d[3]) for d in await decisions(db_tx, target)] == [
        ("passport", opener, "declined")
    ]


@pytest.mark.asyncio
async def test_the_case_comes_before_the_opener_and_the_opener_before_intake(db_tx, monkeypatch):
    typ = await world(db_tx, monkeypatch)
    opener, target, passport, _photo = await opened(db_tx, typ)
    scan = await intake(db_tx)
    first = (await by_slot(db_tx, target))["passport"]
    assert (first["source"], first["from_practice_id"], first["document_id"]) == (
        "case",
        opener,
        passport,
    )
    await decline_reuse(db_tx, target, "passport", opener, None, WHO)
    second = (await by_slot(db_tx, target))["passport"]
    assert (second["source"], second["from_practice_id"], second["document_id"]) == (
        "whatsapp",
        0,
        scan,
    )
    fresh_opener, fresh_target, _p, _h = await opened(db_tx, typ)
    member = await practice(db_tx, typ, slots=("passport",))
    held = await verify(db_tx, member, "passport", name="zz_member.pdf")
    await in_a_case(db_tx, fresh_target, member)
    chosen = (await by_slot(db_tx, fresh_target))["passport"]
    assert (chosen["from_practice_id"], chosen["document_id"]) == (member, held)
    assert chosen["from_practice_id"] != fresh_opener


@pytest.mark.asyncio
async def test_the_kinds_and_not_the_place_in_the_union_put_the_opener_before_intake(
    db_tx, monkeypatch
):
    typ = await world(db_tx, monkeypatch)
    opener, target, passport, _photo = await opened(db_tx, typ)
    scan = await intake(db_tx)

    async def read_once():
        spy = Spy(db_tx)
        one = {p["document_type"]: p for p in await proposals(spy, target)}["passport"]
        [read] = [sql for sql, _args in spy.sql if "practice_stay_dates carried" in sql]
        intake_placed_first = read.index("intake_idempotency_key") < read.index(
            "practice_stay_dates carried"
        )
        return intake_placed_first, (one["source"], one["from_practice_id"], one["document_id"])

    as_written = await read_once()
    carried_branch, intake_branch = document_reuse._carried_branch, document_reuse._intake_branch
    monkeypatch.setattr(document_reuse, "_carried_branch", lambda live, _scope: intake_branch(live))
    monkeypatch.setattr(document_reuse, "_intake_branch", lambda live, *_: carried_branch(live, ""))
    swapped = await read_once()
    assert sorted([as_written[0], swapped[0]]) == [False, True]
    assert as_written[1] == swapped[1] == ("case", opener, passport)
    await decline_reuse(db_tx, target, "passport", opener, None, WHO)
    assert (await by_slot(db_tx, target))["passport"]["document_id"] == scan


@pytest.mark.asyncio
async def test_the_header_lists_the_proposals_of_the_extension(db_tx, monkeypatch):
    typ = await world(db_tx, monkeypatch)
    opener, target, _passport, _photo = await opened(db_tx, typ)
    read = (await reuse_proposals_for_practice(db_tx, target, None))["proposals"]
    assert {p["document_type"] for p in read} == {"passport", "photo"}
    header = await reuse_proposals_to_confirm(db_tx, None, limit=2**62)
    listed = [p for p in header["practices"] if p["practice_id"] == target]
    assert len(listed) == 1
    assert [
        (p["slot_id"], p["document_type"], p["from_practice_id"], p["from_service"], p["source"])
        for p in listed[0]["proposals"]
    ] == [(p["slot_id"], p["document_type"], opener, "Zz Service", "case") for p in read]
    assert header["total_proposals"] == 2
