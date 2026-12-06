"""An intake document of the client is proposed for a matching slot (V7), on a real Postgres.

The tables are scratch tables with only the columns the service reads, in a scratch schema first
on the search path; migrations 396, 424 and 454 are executed forward in it. Everything lives in the
rolled-back transaction. Invented names and ``example.test`` mailboxes only.
"""

import pytest

from backend.app.core.config import settings
from backend.services.crm.document_reuse import (
    DocumentReuseRefused,
    confirm_reuse,
    decline_reuse,
    reuse_proposals_for_practice,
    reuse_proposals_to_confirm,
)
from backend.tests.db.test_service_links_pg import M443
from backend.tests.db.test_situation_write_pg import _build, _forward

SCHEMA = "zz_reuse_intake"
WHO = "staff@example.test"
CLIENT = 61
OTHER_CLIENT = 62
SLOTS = (
    "passport",
    "photo",
    "current_stay_permit",
    "cv",
    "marriage_certificate",
    "birth_certificate",
    "travel_ticket",
)
EXPECTED = {
    "passport": ("passport", "paspor"),
    "photo": ("photo",),
    "current_stay_permit": ("itas", "itap", "kitas"),
    "cv": ("cv",),
    "marriage_certificate": ("marriage_cert", "marriage_certificate"),
    "birth_certificate": ("birth_cert", "birth_certificate"),
}
NOT_ANSWERING = ("evisa", "itk", "visa", "travel_ticket", "npwp", "nib", "zz_other")
EXTRA_DDL = """
ALTER TABLE practice_types ADD COLUMN name text;
ALTER TABLE practices ADD COLUMN client_id integer, ADD COLUMN family_member_id bigint;
CREATE TABLE clients (id serial PRIMARY KEY, full_name varchar, deleted_at timestamptz);
CREATE TABLE client_family_members (id bigserial PRIMARY KEY, client_id integer, full_name text);
CREATE TABLE documents (
    id serial PRIMARY KEY,
    client_id integer,
    practice_id integer,
    document_type varchar(50),
    file_name text,
    status varchar(20),
    expiry_date date,
    deleted_at timestamptz,
    family_member_id integer,
    is_archived boolean DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    notes text,
    intake_idempotency_key text
);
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


async def world(conn, monkeypatch):
    await _build(conn, SCHEMA)
    await conn.execute(EXTRA_DDL)
    for name in ("424_practice_cases.sql", M443, "454_practice_document_reuse_decisions.sql"):
        await conn.execute(_forward(name))
    await conn.execute(_forward("383_practice_delivery.sql"))
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "zz_intake_type")
    typ = await conn.fetchval(
        "INSERT INTO practice_types (code, name, is_active) VALUES ('zz_intake_type', 'Zz Service', true) RETURNING id"
    )
    await conn.execute(
        "INSERT INTO service_cards (practice_type_id, block, active) VALUES ($1, 'visa', true)", typ
    )
    for order, key in enumerate(SLOTS):
        await conn.execute(
            """INSERT INTO service_card_documents
               (practice_type_id, document_type, label, client_text, provider, reuse, source,
                sort_order)
               VALUES ($1, $2, 'Zz Paper', 'Zz text', 'client', 'client_file', 'house', $3)""",
            typ,
            key,
            order,
        )
    await conn.execute(
        "INSERT INTO clients (id, full_name) VALUES ($1, 'Zz Client'), ($2, 'Zz Other')",
        CLIENT,
        OTHER_CLIENT,
    )
    return typ


async def practice(conn, typ, *, client=CLIENT, status="in_progress", family=None, slots=SLOTS):
    found = await conn.fetchval(
        """INSERT INTO practices (client_id, practice_type_id, status, family_member_id, assigned_to)
           VALUES ($1, $2, $3, $4, $5) RETURNING id""",
        client,
        typ,
        status,
        family,
        WHO,
    )
    for key in slots:
        await conn.execute(
            """INSERT INTO practice_required_documents (practice_id, document_type, document_label)
               VALUES ($1, $2, 'Zz Paper')""",
            found,
            key,
        )
    return found


async def intake(
    conn,
    kind="passport",
    *,
    client=CLIENT,
    key="ik:zz1",
    notes="intake:wa-mirror:zz",
    days=1,
    family=None,
    name="zz_scan.pdf",
    **columns,
):
    found = await conn.fetchval(
        """INSERT INTO documents (client_id, document_type, file_name, status, family_member_id,
                                  intake_idempotency_key, notes, created_at)
           VALUES ($1, $2, $3, 'active', $4, $5, $6, now() - make_interval(days => $7))
           RETURNING id""",
        client,
        kind,
        name,
        family,
        key,
        notes,
        days,
    )
    for column, value in columns.items():
        await conn.execute(f"UPDATE documents SET {column} = $1 WHERE id = $2", value, found)
    return found


async def proposals(conn, target, owners=None, **kw):
    return (await reuse_proposals_for_practice(conn, target, owners, **kw))["proposals"]


async def by_slot(conn, target, **kw):
    return {p["document_type"]: p for p in await proposals(conn, target, **kw)}


async def in_a_case(conn, *practices):
    case = await conn.fetchval(
        "INSERT INTO practice_cases (title, created_by) VALUES ('Zz Case', $1) RETURNING id", WHO
    )
    for found in practices:
        await conn.execute(
            "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, $3)",
            case,
            found,
            WHO,
        )


async def decisions(conn, target):
    return [
        tuple(r)
        for r in await conn.fetch(
            """SELECT document_type, from_practice_id, document_id, state, decided_by
               FROM practice_document_reuse_decisions WHERE practice_id = $1 ORDER BY id""",
            target,
        )
    ]


@pytest.mark.asyncio
async def test_an_intake_passport_is_proposed_without_a_case(db_tx, monkeypatch):
    typ = await world(db_tx, monkeypatch)
    target = await practice(db_tx, typ)
    doc = await intake(db_tx)
    result = await reuse_proposals_for_practice(db_tx, target, None)
    assert result["available"] is True
    [one] = result["proposals"]
    assert (one["document_type"], one["document_id"], one["file_name"]) == (
        "passport",
        doc,
        "zz_scan.pdf",
    )
    assert (one["source"], one["from_practice_id"], one["from_service"]) == ("whatsapp", 0, None)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "notes,source",
    [
        ("intake:wa-mirror:zz", "whatsapp"),
        ("intake:whatsapp:zz", "whatsapp"),
        ("intake:drive:zz", "drive"),
        ("intake:email:zz", "intake"),
        (None, "intake"),
    ],
)
async def test_the_source_is_read_from_the_note(db_tx, monkeypatch, notes, source):
    typ = await world(db_tx, monkeypatch)
    target = await practice(db_tx, typ)
    await intake(db_tx, notes=notes)
    assert (await by_slot(db_tx, target))["passport"]["source"] == source


@pytest.mark.asyncio
async def test_one_document_is_proposed_on_every_open_practice_and_confirming_one_keeps_the_rest(
    db_tx, monkeypatch
):
    typ = await world(db_tx, monkeypatch)
    first, second = await practice(db_tx, typ), await practice(db_tx, typ)
    doc = await intake(db_tx)
    assert [p["document_id"] for p in await proposals(db_tx, first)] == [doc]
    assert [p["document_id"] for p in await proposals(db_tx, second)] == [doc]
    before = await db_tx.fetchrow("SELECT * FROM documents WHERE id = $1", doc)
    await confirm_reuse(db_tx, first, "passport", 0, doc, None, WHO)
    assert await proposals(db_tx, first) == []
    assert [p["document_id"] for p in await proposals(db_tx, second)] == [doc]
    assert await db_tx.fetchrow("SELECT * FROM documents WHERE id = $1", doc) == before


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "kind", [t for types in EXPECTED.values() for t in types] + list(NOT_ANSWERING)
)
async def test_each_intake_type_answers_the_slots_of_the_table_and_no_other(
    db_tx, monkeypatch, kind
):
    typ = await world(db_tx, monkeypatch)
    target = await practice(db_tx, typ)
    await intake(db_tx, kind)
    assert set(await by_slot(db_tx, target)) == {
        slot for slot, kinds in EXPECTED.items() if kind in kinds
    }


@pytest.mark.asyncio
async def test_the_type_is_lowered_and_trimmed(db_tx, monkeypatch):
    typ = await world(db_tx, monkeypatch)
    target = await practice(db_tx, typ)
    await intake(db_tx, " KitAs ")
    assert set(await by_slot(db_tx, target)) == {"current_stay_permit"}


async def _spoil_key(conn, doc, **_):
    await conn.execute(
        "UPDATE documents SET intake_idempotency_key = 'case-delivery:zz' WHERE id = $1", doc
    )


async def _spoil_issued(conn, doc, **_):
    await conn.execute(
        "UPDATE documents SET intake_idempotency_key = 'issued:zz' WHERE id = $1", doc
    )


async def _spoil_no_key(conn, doc, **_):
    await conn.execute("UPDATE documents SET intake_idempotency_key = NULL WHERE id = $1", doc)


async def _spoil_client(conn, doc, **_):
    await conn.execute("UPDATE documents SET client_id = $2 WHERE id = $1", doc, OTHER_CLIENT)


async def _spoil_deleted_at(conn, doc, **_):
    await conn.execute("UPDATE documents SET deleted_at = now() WHERE id = $1", doc)


async def _spoil_deleted_status(conn, doc, **_):
    await conn.execute("UPDATE documents SET status = 'deleted' WHERE id = $1", doc)


async def _spoil_archived(conn, doc, **_):
    await conn.execute("UPDATE documents SET is_archived = true WHERE id = $1", doc)


async def _spoil_expired(conn, doc, **_):
    await conn.execute("UPDATE documents SET expiry_date = current_date - 1 WHERE id = $1", doc)


async def _spoil_old(conn, doc, **_):
    await conn.execute(
        "UPDATE documents SET created_at = now() - interval '91 days' WHERE id = $1", doc
    )


async def _spoil_very_old(conn, doc, **_):
    await conn.execute(
        "UPDATE documents SET created_at = now() - interval '400 days' WHERE id = $1", doc
    )


async def _spoil_family_doc(conn, doc, **_):
    member = await conn.fetchval(
        "INSERT INTO client_family_members (client_id, full_name) VALUES ($1, 'Zz Member') RETURNING id",
        CLIENT,
    )
    await conn.execute("UPDATE documents SET family_member_id = $2 WHERE id = $1", doc, member)


async def _spoil_family_slot(conn, doc, target, **_):
    member = await conn.fetchval(
        "INSERT INTO client_family_members (client_id, full_name) VALUES ($1, 'Zz Member') RETURNING id",
        CLIENT,
    )
    await conn.execute("UPDATE practices SET family_member_id = $2 WHERE id = $1", target, member)


async def _spoil_fresh(conn, doc, **_):
    await conn.execute("UPDATE service_card_documents SET reuse = 'fresh'")


async def _spoil_touched(conn, doc, target, **_):
    await conn.execute(
        "UPDATE practice_required_documents SET status = 'uploaded' WHERE practice_id = $1", target
    )


async def _spoil_has_file(conn, doc, target, **_):
    other = await intake(conn, "cv", key="ik:other")
    await conn.execute(
        "UPDATE practice_required_documents SET uploaded_file_id = $2 WHERE practice_id = $1",
        target,
        other,
    )


async def _spoil_closed(conn, doc, target, **_):
    await conn.execute("UPDATE practices SET status = 'cancelled' WHERE id = $1", target)


async def _spoil_unarmed(conn, doc, **_):
    settings.service_cards_seeding_codes = "zz_other_type"


async def _spoil_card_off(conn, doc, **_):
    await conn.execute("UPDATE service_cards SET active = false")


SPOILS = [
    _spoil_key,
    _spoil_issued,
    _spoil_no_key,
    _spoil_client,
    _spoil_deleted_at,
    _spoil_deleted_status,
    _spoil_archived,
    _spoil_expired,
    _spoil_old,
    _spoil_very_old,
    _spoil_family_doc,
    _spoil_family_slot,
    _spoil_fresh,
    _spoil_touched,
    _spoil_has_file,
    _spoil_closed,
    _spoil_unarmed,
    _spoil_card_off,
]


@pytest.mark.asyncio
@pytest.mark.parametrize("spoil", SPOILS, ids=lambda f: f.__name__[7:])
async def test_each_broken_condition_leaves_the_slot_without_a_proposal(db_tx, monkeypatch, spoil):
    typ = await world(db_tx, monkeypatch)
    target = await practice(db_tx, typ)
    doc = await intake(db_tx)
    assert set(await by_slot(db_tx, target)) == {"passport"}
    await spoil(db_tx, doc, target=target)
    after = await by_slot(db_tx, target)
    assert "passport" not in after


@pytest.mark.asyncio
async def test_the_family_member_of_the_slot_is_the_family_member_of_the_document(
    db_tx, monkeypatch
):
    typ = await world(db_tx, monkeypatch)
    member = await db_tx.fetchval(
        "INSERT INTO client_family_members (client_id, full_name) VALUES ($1, 'Zz Member') RETURNING id",
        CLIENT,
    )
    for_member = await practice(db_tx, typ, family=member)
    in_person = await practice(db_tx, typ)
    await intake(db_tx)
    assert set(await by_slot(db_tx, in_person)) == {"passport"}
    assert await proposals(db_tx, for_member) == []
    await intake(db_tx, "cv", key="ik:member", family=member)
    assert set(await by_slot(db_tx, in_person)) == {"passport"}
    assert set(await by_slot(db_tx, for_member)) == {"cv"}


@pytest.mark.asyncio
async def test_the_window_is_ninety_days(db_tx, monkeypatch):
    typ = await world(db_tx, monkeypatch)
    target = await practice(db_tx, typ)
    await intake(db_tx, days=89)
    assert set(await by_slot(db_tx, target)) == {"passport"}
    await db_tx.execute("UPDATE documents SET created_at = now() - interval '91 days'")
    assert await proposals(db_tx, target) == []


@pytest.mark.asyncio
async def test_the_newest_document_is_proposed(db_tx, monkeypatch):
    typ = await world(db_tx, monkeypatch)
    target = await practice(db_tx, typ)
    await intake(db_tx, key="ik:old", days=5)
    newest = await intake(db_tx, key="ik:new", days=2)
    await intake(db_tx, key="ik:older", days=9)
    assert (await by_slot(db_tx, target))["passport"]["document_id"] == newest


@pytest.mark.asyncio
async def test_a_refusal_is_per_slot_and_per_practice(db_tx, monkeypatch):
    typ = await world(db_tx, monkeypatch)
    target, other = await practice(db_tx, typ), await practice(db_tx, typ)
    first = await intake(db_tx, key="ik:first", days=3)
    cv = await intake(db_tx, "cv", key="ik:cv")
    answer = await decline_reuse(db_tx, target, "passport", 0, None, WHO)
    assert {p["document_type"]: p["document_id"] for p in answer["proposals"]} == {"cv": cv}
    await intake(db_tx, key="ik:newer", days=1)
    assert set(await by_slot(db_tx, target)) == {"cv"}
    assert (await by_slot(db_tx, other))["passport"]["document_id"] != first
    assert await decisions(db_tx, target) == [("passport", 0, first, "declined", WHO)]
    assert (
        await db_tx.fetchval(
            "SELECT status FROM practice_required_documents WHERE practice_id = $1 AND document_type = 'passport'",
            target,
        )
        == "pending"
    )
    with pytest.raises(DocumentReuseRefused) as refused:
        await decline_reuse(db_tx, target, "passport", 0, None, WHO)
    assert refused.value.code == "proposal_changed"
    assert len(await decisions(db_tx, target)) == 1


@pytest.mark.asyncio
async def test_a_verified_slot_of_the_case_comes_before_intake(db_tx, monkeypatch):
    typ = await world(db_tx, monkeypatch)
    target, source = await practice(db_tx, typ), await practice(db_tx, typ)
    await in_a_case(db_tx, target, source)
    await intake(db_tx)
    assert (await by_slot(db_tx, target))["passport"]["source"] == "whatsapp"
    held = await db_tx.fetchval(
        "INSERT INTO documents (client_id, practice_id, document_type, file_name, status)"
        " VALUES ($1, $2, 'passport', 'zz_verified.pdf', 'active') RETURNING id",
        CLIENT,
        source,
    )
    await db_tx.execute(
        "UPDATE practice_required_documents SET status = 'verified', uploaded_file_id = $2"
        " WHERE practice_id = $1 AND document_type = 'passport'",
        source,
        held,
    )
    one = (await by_slot(db_tx, target))["passport"]
    assert (one["source"], one["from_practice_id"], one["document_id"]) == ("case", source, held)


@pytest.mark.asyncio
async def test_confirming_verifies_the_slot_and_logs_a_decision(db_tx, monkeypatch):
    typ = await world(db_tx, monkeypatch)
    target = await practice(db_tx, typ)
    doc = await intake(db_tx)
    before = await db_tx.fetchrow("SELECT * FROM documents WHERE id = $1", doc)
    answer = await confirm_reuse(db_tx, target, "passport", 0, doc, None, WHO)
    assert answer["proposals"] == []
    slot = await db_tx.fetchrow(
        "SELECT status, uploaded_file_id, uploaded_at FROM practice_required_documents"
        " WHERE practice_id = $1 AND document_type = 'passport'",
        target,
    )
    assert (slot["status"], slot["uploaded_file_id"]) == ("verified", doc)
    assert slot["uploaded_at"] is not None
    assert await decisions(db_tx, target) == [("passport", 0, doc, "confirmed", WHO)]
    assert await db_tx.fetchrow("SELECT * FROM documents WHERE id = $1", doc) == before
    with pytest.raises(DocumentReuseRefused) as refused:
        await confirm_reuse(db_tx, target, "passport", 0, doc, None, WHO)
    assert refused.value.code == "proposal_changed"


@pytest.mark.asyncio
async def test_a_confirmation_naming_another_file_is_a_changed_proposal(db_tx, monkeypatch):
    typ = await world(db_tx, monkeypatch)
    target = await practice(db_tx, typ)
    doc = await intake(db_tx)
    for from_practice, document in ((0, doc + 1000), (target, doc), (0, None)):
        with pytest.raises(DocumentReuseRefused):
            await confirm_reuse(db_tx, target, "passport", from_practice, document, None, WHO)
    assert await decisions(db_tx, target) == []


@pytest.mark.asyncio
async def test_the_portal_call_leaves_intake_out(db_tx, monkeypatch):
    typ = await world(db_tx, monkeypatch)
    alone = await practice(db_tx, typ)
    member = await practice(db_tx, typ)
    source = await practice(db_tx, typ)
    await in_a_case(db_tx, member, source)
    doc = await intake(db_tx)
    spy = Spy(db_tx)
    assert await reuse_proposals_for_practice(spy, alone, None, include_intake=False) == {
        "available": False,
        "proposals": [],
    }
    assert await reuse_proposals_for_practice(spy, member, None, include_intake=False) == {
        "available": True,
        "proposals": [],
    }
    assert "ik:" not in "".join(sql for sql, _ in spy.sql)
    held = await db_tx.fetchval(
        "INSERT INTO documents (client_id, practice_id, document_type, file_name, status)"
        " VALUES ($1, $2, 'passport', 'zz_verified.pdf', 'active') RETURNING id",
        CLIENT,
        source,
    )
    await db_tx.execute(
        "UPDATE practice_required_documents SET status = 'verified', uploaded_file_id = $2"
        " WHERE practice_id = $1 AND document_type = 'passport'",
        source,
        held,
    )
    portal = await proposals(db_tx, member, include_intake=False)
    assert [(p["source"], p["document_id"]) for p in portal] == [("case", held)]
    assert doc not in [p["document_id"] for p in portal]


@pytest.mark.asyncio
async def test_the_header_lists_what_the_practice_read_returns_with_the_source(db_tx, monkeypatch):
    typ = await world(db_tx, monkeypatch)
    first, second = await practice(db_tx, typ), await practice(db_tx, typ)
    await intake(db_tx)
    await intake(db_tx, "cv", key="ik:cv", notes="intake:drive:zz")
    header = await reuse_proposals_to_confirm(db_tx, None, limit=50)
    assert header["total_proposals"] == 4
    assert [x["practice_id"] for x in header["practices"]] == [second, first]
    for listed in header["practices"]:
        read = await proposals(db_tx, listed["practice_id"])
        assert [
            (
                p["slot_id"],
                p["document_type"],
                p["from_practice_id"],
                p["from_service"],
                p["source"],
            )
            for p in listed["proposals"]
        ] == [
            (
                p["slot_id"],
                p["document_type"],
                p["from_practice_id"],
                p["from_service"],
                p["source"],
            )
            for p in read
        ]
        assert {p["source"] for p in listed["proposals"]} == {"whatsapp", "drive"}


@pytest.mark.asyncio
@pytest.mark.parametrize("extra", [0, 19])
async def test_the_header_is_one_statement_for_one_practice_or_twenty(db_tx, monkeypatch, extra):
    typ = await world(db_tx, monkeypatch)
    for _ in range(1 + extra):
        await practice(db_tx, typ)
    await intake(db_tx)
    spy = Spy(db_tx)
    header = await reuse_proposals_to_confirm(spy, None, limit=2**62)
    assert len(spy.sql) == 1
    assert header["total_proposals"] == 1 + extra


async def _verified_on(conn, source, kind="passport", name="zz_verified.pdf"):
    held = await conn.fetchval(
        "INSERT INTO documents (client_id, practice_id, document_type, file_name, status)"
        " VALUES ($1, $2, $3, $4, 'active') RETURNING id",
        CLIENT,
        source,
        kind,
        name,
    )
    await conn.execute(
        "UPDATE practice_required_documents SET status = 'verified', uploaded_file_id = $3"
        " WHERE practice_id = $1 AND document_type = $2",
        source,
        kind,
        held,
    )
    return held


@pytest.mark.asyncio
async def test_a_qualifying_intake_document_never_outranks_a_verified_slot_of_the_case(
    db_tx, monkeypatch
):
    typ = await world(db_tx, monkeypatch)
    target, source = await practice(db_tx, typ), await practice(db_tx, typ)
    await in_a_case(db_tx, target, source)
    held = await _verified_on(db_tx, source)
    newer = await intake(db_tx, key="ik:newer", days=0)
    one = (await by_slot(db_tx, target))["passport"]
    assert (one["source"], one["from_practice_id"], one["document_id"]) == ("case", source, held)
    assert one["document_id"] != newer


@pytest.mark.asyncio
async def test_the_window_edge_is_ninety_days_to_the_minute(db_tx, monkeypatch):
    typ = await world(db_tx, monkeypatch)
    target = await practice(db_tx, typ)
    inside = await intake(db_tx, key="ik:inside")
    await db_tx.execute(
        "UPDATE documents SET created_at = now() - interval '90 days' + interval '1 minute'"
        " WHERE id = $1",
        inside,
    )
    assert (await by_slot(db_tx, target))["passport"]["document_id"] == inside
    await db_tx.execute(
        "UPDATE documents SET created_at = now() - interval '90 days' - interval '1 minute'"
        " WHERE id = $1",
        inside,
    )
    assert await proposals(db_tx, target) == []


@pytest.mark.asyncio
async def test_a_document_created_exactly_ninety_days_ago_is_still_proposed(db_tx, monkeypatch):
    typ = await world(db_tx, monkeypatch)
    target = await practice(db_tx, typ)
    edge = await intake(db_tx, key="ik:edge")
    await db_tx.execute(
        "UPDATE documents SET created_at = now() - interval '90 days' WHERE id = $1", edge
    )
    assert (await by_slot(db_tx, target))["passport"]["document_id"] == edge


@pytest.mark.asyncio
async def test_a_decision_of_another_state_does_not_hide_the_intake_proposal(db_tx, monkeypatch):
    typ = await world(db_tx, monkeypatch)
    target = await practice(db_tx, typ)
    doc = await intake(db_tx)
    await db_tx.execute(
        "INSERT INTO practice_document_reuse_decisions"
        " (practice_id, document_type, from_practice_id, document_id, state, decided_by)"
        " VALUES ($1, 'passport', 0, $2, 'confirmed', $3)",
        target,
        doc,
        WHO,
    )
    assert (await by_slot(db_tx, target))["passport"]["document_id"] == doc
    await decline_reuse(db_tx, target, "passport", 0, None, WHO)
    assert "passport" not in await by_slot(db_tx, target)


@pytest.mark.asyncio
async def test_a_document_never_marked_archived_is_still_proposed(db_tx, monkeypatch):
    typ = await world(db_tx, monkeypatch)
    target = await practice(db_tx, typ)
    doc = await intake(db_tx, is_archived=None)
    assert await db_tx.fetchval("SELECT is_archived FROM documents WHERE id = $1", doc) is None
    assert (await by_slot(db_tx, target))["passport"]["document_id"] == doc


@pytest.mark.asyncio
async def test_two_documents_of_the_same_instant_give_the_higher_id(db_tx, monkeypatch):
    typ = await world(db_tx, monkeypatch)
    target = await practice(db_tx, typ)
    first = await intake(db_tx, key="ik:first")
    second = await intake(db_tx, key="ik:second")
    await db_tx.execute(
        "UPDATE documents SET created_at = now() - interval '2 days' WHERE id = ANY($1::int[])",
        [first, second],
    )
    assert second > first
    assert (await by_slot(db_tx, target))["passport"]["document_id"] == second


@pytest.mark.asyncio
async def test_the_header_lists_intake_only_for_a_practice_the_owners_hold(db_tx, monkeypatch):
    typ = await world(db_tx, monkeypatch)
    mine, theirs = await practice(db_tx, typ), await practice(db_tx, typ)
    await db_tx.execute(
        "UPDATE practices SET assigned_to = 'other@example.test' WHERE id = $1", theirs
    )
    await intake(db_tx)
    header = await reuse_proposals_to_confirm(db_tx, [WHO], limit=50)
    assert [x["practice_id"] for x in header["practices"]] == [mine]
    assert header["total_proposals"] == 1
    assert [p["source"] for p in header["practices"][0]["proposals"]] == ["whatsapp"]
    everyone = await reuse_proposals_to_confirm(db_tx, None, limit=50)
    assert [x["practice_id"] for x in everyone["practices"]] == [theirs, mine]
