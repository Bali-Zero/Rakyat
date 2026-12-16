"""The delivered result of a practice of the case is proposed for the slot that needs it (D4d3).

The scratch schema of the situation tests (practices, slots, the committed card migrations and
migration 441 of the links) is first on the search path inside the rolled-back transaction, with
the few columns the read adds and the committed migrations 424 (cases), 443 (openings), 454 (reuse
decisions) and 383 (final delivery). Groups, types, cards and links are the test's own, with
invented keys; the slot types are the real ones, since ``DELIVERED_ANSWERS`` names them. Invented
names and ``example.test`` mailboxes only.
"""

from __future__ import annotations

import pytest

from backend.app.core.config import settings
from backend.services.crm.document_reuse import (
    confirm_reuse,
    decline_reuse,
    reuse_proposals_for_practice,
    reuse_proposals_to_confirm,
)
from backend.tests.db.test_service_links_pg import M443, group, type_id
from backend.tests.db.test_situation_write_pg import _build, _forward
from backend.tests.db.test_waits_for_pg import needs

SCHEMA = "zz_reuse_delivered"
WHO = "staff@example.test"
OTHER = "other@example.test"
SPONSOR = "family_member_permit"
STAY = "current_stay_permit"
DECREE = "establishment_decree"
NIB = "company_nib"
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
CODES = ("zz_holder_permit", "zz_dependent_permit", "zz_tax_number", "zz_company", "zz_venue")


async def practice(conn, w, typ, *, person=None, status="in_progress", who=WHO, client=None):
    return await conn.fetchval(
        "INSERT INTO practices (client_id, practice_type_id, family_member_id, status, assigned_to)"
        " VALUES ($1, $2, $3, $4, $5) RETURNING id",
        client or w["client"],
        typ,
        person,
        status,
        who,
    )


async def join(conn, case, *practices) -> None:
    for p in practices:
        await conn.execute(
            "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, $3)",
            case,
            p,
            WHO,
        )


async def slot(conn, p, document_type, status="pending", file_id=None) -> int:
    return await conn.fetchval(
        "INSERT INTO practice_required_documents (practice_id, document_type, document_label,"
        " status, uploaded_file_id) VALUES ($1, $2, 'Zz Label', $3, $4) RETURNING id",
        p,
        document_type,
        status,
        file_id,
    )


async def deliver(conn, w, q, kind="itas", *, key="document_2", complete=True, of=None) -> int:
    """A delivered document of practice ``q`` in its delivery slot ``key``; ``of`` is the practice
    the document row names (``q`` unless a test says otherwise), and the document is of its person."""
    doc = await conn.fetchval(
        "INSERT INTO documents (client_id, practice_id, document_type, file_name, status,"
        " family_member_id) SELECT $1, $2, $3, 'zz_result.pdf', 'active', family_member_id"
        " FROM practices WHERE id = $2 RETURNING id",
        w["client"],
        of or q,
        kind,
    )
    await conn.execute(
        "INSERT INTO practice_delivery_slots (practice_id, service_code, slot_key, document_id,"
        " updated_by) VALUES ($1, 'zz', $2, $3, $4)",
        q,
        key,
        doc,
        WHO,
    )
    if complete:
        await conn.execute(
            "INSERT INTO practice_delivery_completions (practice_id, service_code, delivered_by)"
            " VALUES ($1, 'zz', $2) ON CONFLICT DO NOTHING",
            q,
            WHO,
        )
    return doc


async def world(conn, monkeypatch) -> dict:
    """The client's holder permit is delivered (an e-ITAS); the child's dependent permit, in the
    same case, needs the sponsor's permit."""
    await _build(conn, SCHEMA)
    await conn.execute(EXTRA_DDL)
    for name in ("424_practice_cases.sql", M443, "454_practice_document_reuse_decisions.sql"):
        await conn.execute(_forward(name))
    await conn.execute(_forward("383_practice_delivery.sql"))
    monkeypatch.setattr(settings, "service_cards_seeding_codes", ",".join(CODES))
    w: dict = {}
    w["client"] = await conn.fetchval(
        "INSERT INTO clients (full_name) VALUES ('Zz Holder') RETURNING id"
    )
    w["child"] = await conn.fetchval(
        "INSERT INTO client_family_members (client_id, full_name) VALUES ($1, 'Zz Child')"
        " RETURNING id",
        w["client"],
    )
    names = ("Zz Holder Permit", "Zz Dependent Permit", "Zz Tax Number", "Zz Company", "Zz Venue")
    for code, name in zip(CODES, names, strict=True):
        w[code] = await type_id(conn, code, name=name)
        await group(conn, code, w[code])
        await conn.execute(
            "INSERT INTO service_cards (practice_type_id, block, active) VALUES ($1, 'visa', true)",
            w[code],
        )
    for code, paper in (
        ("zz_dependent_permit", SPONSOR),
        ("zz_tax_number", STAY),
        ("zz_holder_permit", DECREE),
        ("zz_venue", NIB),
    ):
        await conn.execute(
            "INSERT INTO service_card_documents (practice_type_id, document_type, label,"
            " client_text, provider, reuse, source, sort_order)"
            " VALUES ($1, $2, 'Zz Label', 'Zz text', 'client', 'client_file', 'house', 1)",
            w[code],
            paper,
        )
    w["sponsor_link"] = await needs(conn, "zz_holder_permit", "zz_dependent_permit", SPONSOR)
    w["stay_link"] = await needs(conn, "zz_holder_permit", "zz_tax_number", STAY)
    await needs(conn, "zz_company", "zz_holder_permit", DECREE)
    await needs(conn, "zz_company", "zz_venue", NIB)
    w["holder"] = await practice(conn, w, w["zz_holder_permit"], status="completed")
    w["dependent"] = await practice(conn, w, w["zz_dependent_permit"], person=w["child"])
    w["case"] = await conn.fetchval(
        "INSERT INTO practice_cases (title, created_by) VALUES ('Zz Case', $1) RETURNING id", WHO
    )
    await join(conn, w["case"], w["holder"], w["dependent"])
    w["slot"] = await slot(conn, w["dependent"], SPONSOR)
    w["doc"] = await deliver(conn, w, w["holder"])
    return w


async def proposals(conn, p, owners=None) -> list[dict]:
    return (await reuse_proposals_for_practice(conn, p, owners))["proposals"]


async def sources(conn, p, owners=None) -> list[tuple]:
    return [(x["from_practice_id"], x["document_id"]) for x in await proposals(conn, p, owners)]


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["itas", "itap"])
async def test_the_sponsors_delivered_permit_is_proposed_to_the_dependent(db_tx, monkeypatch, kind):
    w = await world(db_tx, monkeypatch)
    await db_tx.execute("UPDATE documents SET document_type = $1 WHERE id = $2", kind, w["doc"])
    assert await proposals(db_tx, w["dependent"]) == [
        {
            "slot_id": w["slot"],
            "document_type": SPONSOR,
            "document_label": "Zz Label",
            "from_practice_id": w["holder"],
            "from_service": "Zz Holder Permit",
            "source": "case",
            "document_id": w["doc"],
            "file_name": "zz_result.pdf",
        }
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["itas", "itap"])
async def test_a_stay_permit_is_the_holders_own_and_a_sponsors_permit_is_someone_elses(
    db_tx, monkeypatch, kind
):
    w = await world(db_tx, monkeypatch)
    tax = await practice(db_tx, w, w["zz_tax_number"], person=w["child"])
    await join(db_tx, w["case"], tax)
    await slot(db_tx, tax, STAY)
    assert await sources(db_tx, tax) == []
    own = await practice(db_tx, w, w["zz_holder_permit"], person=w["child"], status="completed")
    await join(db_tx, w["case"], own)
    own_doc = await deliver(db_tx, w, own, kind)
    assert await sources(db_tx, tax) == [(own, own_doc)]
    assert await sources(db_tx, w["dependent"]) == [(w["holder"], w["doc"])]


@pytest.mark.asyncio
async def test_a_company_paper_is_proposed_whoever_the_practice_is_for(db_tx, monkeypatch):
    w = await world(db_tx, monkeypatch)
    company = await practice(db_tx, w, w["zz_company"], status="completed")
    venue = await practice(db_tx, w, w["zz_venue"], person=w["child"])
    investor = await practice(db_tx, w, w["zz_holder_permit"], person=w["child"])
    await join(db_tx, w["case"], company, venue, investor)
    await slot(db_tx, venue, NIB)
    await slot(db_tx, investor, DECREE)
    decree = await deliver(db_tx, w, company, "sk_decree", key="document_2")
    nib = await deliver(db_tx, w, company, "nib", key="document_3")
    await deliver(db_tx, w, company, "akta_pendirian", key="document_1")
    assert await sources(db_tx, venue) == [(company, nib)]
    assert await sources(db_tx, investor) == [(company, decree)]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change",
    [
        "DELETE FROM practice_delivery_completions",
        "UPDATE practices SET status = 'cancelled' WHERE id = {holder}",
        "UPDATE practices SET status = ' Canceled ' WHERE id = {holder}",
        "UPDATE documents SET deleted_at = now() WHERE id = {doc}",
        "UPDATE documents SET status = 'deleted' WHERE id = {doc}",
        "UPDATE documents SET expiry_date = CURRENT_DATE - 1 WHERE id = {doc}",
        "UPDATE documents SET is_archived = true WHERE id = {doc}",
        "UPDATE documents SET family_member_id = {child} WHERE id = {doc}",
        "UPDATE documents SET practice_id = {dependent} WHERE id = {doc}",
        "UPDATE documents SET client_id = {client} + 1 WHERE id = {doc}",
        "UPDATE documents SET document_type = 'itk' WHERE id = {doc}",
        "UPDATE documents SET document_type = 'evisa' WHERE id = {doc}",
        "UPDATE service_links SET active = false WHERE id = {sponsor_link}",
        "UPDATE service_links SET needs_document_type = 'zz_other' WHERE id = {sponsor_link}",
        "UPDATE service_links SET to_group = 'zz_venue' WHERE id = {sponsor_link}",
        "UPDATE service_links SET from_group = 'zz_venue' WHERE id = {sponsor_link}",
        "DELETE FROM practice_case_members WHERE practice_id = {holder}",
        "UPDATE practices SET client_id = {client} + 1 WHERE id = {holder}",
        "UPDATE practices SET client_id = {client} + 1 WHERE id = {holder};"
        " UPDATE documents SET client_id = {client} + 1 WHERE id = {doc}",
        "INSERT INTO practice_cases (title, created_by) VALUES ('Zz Other Case', 'zz');"
        " UPDATE practice_case_members"
        " SET case_id = currval(pg_get_serial_sequence('practice_cases', 'id'))"
        " WHERE practice_id = {holder}",
        "UPDATE practices SET family_member_id = {child} WHERE id = {holder}",
        "UPDATE practices SET assigned_to = 'other@example.test' WHERE id = {holder}",
        "UPDATE service_card_documents SET reuse = 'fresh' WHERE document_type = 'family_member_permit'",
    ],
)
async def test_each_broken_condition_leaves_the_slot_without_a_delivered_proposal(
    db_tx, monkeypatch, change
):
    w = await world(db_tx, monkeypatch)
    owners = [WHO]
    assert await sources(db_tx, w["dependent"], owners) == [(w["holder"], w["doc"])]
    await db_tx.execute("ALTER TABLE practices DISABLE TRIGGER USER")
    await db_tx.execute(change.format(**w))
    assert await sources(db_tx, w["dependent"], owners) == []


@pytest.mark.asyncio
async def test_a_tie_at_the_best_rank_proposes_nothing_and_an_opening_breaks_it(db_tx, monkeypatch):
    w = await world(db_tx, monkeypatch)
    second = await practice(db_tx, w, w["zz_holder_permit"], status="completed")
    await join(db_tx, w["case"], second)
    second_doc = await deliver(db_tx, w, second)
    assert await sources(db_tx, w["dependent"]) == []
    await db_tx.execute(
        "INSERT INTO practice_link_openings (practice_id, link_id, request_id, opened_practice_id,"
        " opened_by) VALUES ($1, $2, gen_random_uuid(), $3, $4)",
        second,
        w["sponsor_link"],
        w["dependent"],
        WHO,
    )
    assert await sources(db_tx, w["dependent"]) == [(second, second_doc)]
    assert await sources(db_tx, w["dependent"], [OTHER]) == []


@pytest.mark.asyncio
async def test_the_clients_permit_comes_before_another_family_members(db_tx, monkeypatch):
    w = await world(db_tx, monkeypatch)
    spouse = await db_tx.fetchval(
        "INSERT INTO client_family_members (client_id, full_name) VALUES ($1, 'Zz Spouse')"
        " RETURNING id",
        w["client"],
    )
    theirs = await practice(db_tx, w, w["zz_holder_permit"], person=spouse, status="completed")
    await join(db_tx, w["case"], theirs)
    their_doc = await deliver(db_tx, w, theirs)
    assert await sources(db_tx, w["dependent"]) == [(w["holder"], w["doc"])]
    await db_tx.execute("DELETE FROM practice_delivery_slots WHERE practice_id = $1", w["holder"])
    assert await sources(db_tx, w["dependent"]) == [(theirs, their_doc)]


@pytest.mark.asyncio
async def test_the_persons_own_company_comes_before_the_clients(db_tx, monkeypatch):
    w = await world(db_tx, monkeypatch)
    clients = await practice(db_tx, w, w["zz_company"], status="completed")
    own = await practice(db_tx, w, w["zz_company"], person=w["child"], status="completed")
    venue = await practice(db_tx, w, w["zz_venue"], person=w["child"])
    await join(db_tx, w["case"], clients, own, venue)
    await slot(db_tx, venue, NIB)
    await deliver(db_tx, w, clients, "nib")
    own_nib = await deliver(db_tx, w, own, "nib")
    assert await sources(db_tx, venue) == [(own, own_nib)]


@pytest.mark.asyncio
async def test_a_practice_the_caller_may_not_see_does_not_make_a_tie(db_tx, monkeypatch):
    w = await world(db_tx, monkeypatch)
    hidden = await practice(db_tx, w, w["zz_holder_permit"], status="completed", who=OTHER)
    await join(db_tx, w["case"], hidden)
    await deliver(db_tx, w, hidden)
    assert await sources(db_tx, w["dependent"], [WHO]) == [(w["holder"], w["doc"])]
    assert await sources(db_tx, w["dependent"]) == []


@pytest.mark.asyncio
async def test_the_newest_delivery_slot_of_the_practice_is_read(db_tx, monkeypatch):
    w = await world(db_tx, monkeypatch)
    newer = await deliver(db_tx, w, w["holder"], key="document_2#9")
    await db_tx.execute(
        "UPDATE practice_delivery_slots SET updated_at = now() - interval '1 day'"
        " WHERE document_id = $1",
        w["doc"],
    )
    assert await sources(db_tx, w["dependent"]) == [(w["holder"], newer)]


@pytest.mark.asyncio
async def test_the_delivered_result_comes_before_a_verified_slot_and_a_decline_gives_way(
    db_tx, monkeypatch
):
    w = await world(db_tx, monkeypatch)
    earlier = await practice(db_tx, w, w["zz_dependent_permit"], person=w["child"])
    await join(db_tx, w["case"], earlier)
    copy = await deliver(db_tx, w, earlier, "zz_copy", complete=False, key="zz")
    await slot(db_tx, earlier, SPONSOR, status="verified", file_id=copy)
    assert await sources(db_tx, w["dependent"]) == [(w["holder"], w["doc"])]
    await decline_reuse(db_tx, w["dependent"], SPONSOR, w["holder"], None, WHO)
    assert await sources(db_tx, w["dependent"]) == [(earlier, copy)]


@pytest.mark.asyncio
async def test_confirming_files_the_delivered_result_on_the_slot(db_tx, monkeypatch):
    w = await world(db_tx, monkeypatch)
    after = await confirm_reuse(db_tx, w["dependent"], SPONSOR, w["holder"], w["doc"], None, WHO)
    assert after["proposals"] == []
    row = await db_tx.fetchrow(
        "SELECT status, uploaded_file_id FROM practice_required_documents WHERE id = $1",
        w["slot"],
    )
    assert (row["status"], row["uploaded_file_id"]) == ("verified", w["doc"])
    decision = await db_tx.fetchrow(
        "SELECT from_practice_id, document_id, state FROM practice_document_reuse_decisions"
        " WHERE practice_id = $1",
        w["dependent"],
    )
    assert tuple(decision) == (w["holder"], w["doc"], "confirmed")


@pytest.mark.asyncio
async def test_the_header_lists_it_as_the_practice_read_does(db_tx, monkeypatch):
    w = await world(db_tx, monkeypatch)
    inbox = await reuse_proposals_to_confirm(db_tx, None, limit=10)
    assert inbox["total_proposals"] == 1
    [listed] = inbox["practices"]
    assert listed["practice_id"] == w["dependent"]
    assert listed["proposals"] == [
        {
            "slot_id": w["slot"],
            "document_type": SPONSOR,
            "label": "Zz Label",
            "from_practice_id": w["holder"],
            "from_service": "Zz Holder Permit",
            "source": "case",
        }
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("opening", ["inactive link", "link for another paper", "other practice"])
async def test_an_opening_that_does_not_lead_to_the_slot_breaks_no_tie(db_tx, monkeypatch, opening):
    w = await world(db_tx, monkeypatch)
    second = await practice(db_tx, w, w["zz_holder_permit"], status="completed")
    await join(db_tx, w["case"], second)
    await deliver(db_tx, w, second)
    await group(db_tx, "zz_holder_b", w["zz_holder_permit"])
    link, opened = w["sponsor_link"], w["dependent"]
    if opening == "inactive link":
        link = await needs(db_tx, "zz_holder_b", "zz_dependent_permit", SPONSOR, active=False)
    elif opening == "link for another paper":
        link = await needs(db_tx, "zz_holder_b", "zz_dependent_permit", "zz_letter")
    else:
        opened = await practice(db_tx, w, w["zz_dependent_permit"], person=w["child"])
    await db_tx.execute(
        "INSERT INTO practice_link_openings (practice_id, link_id, request_id, opened_practice_id,"
        " opened_by) VALUES ($1, $2, gen_random_uuid(), $3, $4)",
        second,
        link,
        opened,
        WHO,
    )
    assert await sources(db_tx, w["dependent"]) == []


@pytest.mark.asyncio
async def test_of_two_delivery_slots_updated_together_the_higher_document_is_read(
    db_tx, monkeypatch
):
    w = await world(db_tx, monkeypatch)
    second = await deliver(db_tx, w, w["holder"], key="document_2#9")
    assert second > w["doc"]
    assert await sources(db_tx, w["dependent"]) == [(w["holder"], second)]


@pytest.mark.asyncio
async def test_a_decline_for_another_paper_leaves_the_proposal(db_tx, monkeypatch):
    w = await world(db_tx, monkeypatch)
    await db_tx.execute(
        "INSERT INTO practice_document_reuse_decisions (practice_id, document_type,"
        " from_practice_id, state, decided_by) VALUES ($1, $2, $3, 'declined', $4)",
        w["dependent"],
        STAY,
        w["holder"],
        WHO,
    )
    assert await sources(db_tx, w["dependent"]) == [(w["holder"], w["doc"])]


@pytest.mark.asyncio
async def test_a_practice_does_not_propose_its_own_result_to_itself(db_tx, monkeypatch):
    w = await world(db_tx, monkeypatch)
    await group(db_tx, "zz_tax_b", w["zz_tax_number"])
    await needs(db_tx, "zz_tax_number", "zz_tax_b", STAY)
    tax = await practice(db_tx, w, w["zz_tax_number"], person=w["child"])
    await join(db_tx, w["case"], tax)
    await slot(db_tx, tax, STAY)
    await deliver(db_tx, w, tax)
    assert await sources(db_tx, tax) == []


@pytest.mark.asyncio
async def test_a_delivered_result_beats_an_intake_document_on_the_same_slot(db_tx, monkeypatch):
    w = await world(db_tx, monkeypatch)
    tax = await practice(db_tx, w, w["zz_tax_number"])
    await join(db_tx, w["case"], tax)
    paper = await slot(db_tx, tax, STAY)
    await db_tx.execute(
        "INSERT INTO documents (client_id, document_type, file_name, status,"
        " intake_idempotency_key, notes)"
        " VALUES ($1, 'kitas', 'zz_scan.pdf', 'active', 'ik:zz1', 'intake:drive:zz')",
        w["client"],
    )
    [one] = [p for p in await proposals(db_tx, tax) if p["slot_id"] == paper]
    assert (one["source"], one["from_practice_id"], one["document_id"]) == (
        "case",
        w["holder"],
        w["doc"],
    )
    await db_tx.execute("DELETE FROM practice_delivery_completions")
    [alone] = [p for p in await proposals(db_tx, tax) if p["slot_id"] == paper]
    assert (alone["source"], alone["from_practice_id"]) == ("drive", 0)


@pytest.mark.asyncio
async def test_a_hidden_holder_is_no_delivered_source_for_the_client_and_breaks_no_tie(
    db_tx, monkeypatch
):
    w = await world(db_tx, monkeypatch)
    await db_tx.execute("ALTER TABLE practices ADD COLUMN IF NOT EXISTS client_visible boolean")
    second = await practice(db_tx, w, w["zz_holder_permit"], status="completed")
    await join(db_tx, w["case"], second)
    await deliver(db_tx, w, second)

    async def seen(**kw):
        found = await reuse_proposals_for_practice(db_tx, w["dependent"], None, **kw)
        return [(x["from_practice_id"], x["document_id"]) for x in found["proposals"]]

    # two delivered holders of the client share the best rank: the team's read proposes nothing
    assert await seen() == []
    await db_tx.execute("UPDATE practices SET client_visible = false WHERE id = $1", second)
    assert await seen() == []
    assert await seen(client_view=True) == [(w["holder"], w["doc"])]
    await db_tx.execute("UPDATE practices SET client_visible = false WHERE id = $1", w["holder"])
    assert await seen(client_view=True) == []
    await db_tx.execute("UPDATE practices SET client_visible = true WHERE id = $1", second)
    await db_tx.execute("UPDATE practices SET client_visible = NULL WHERE id = $1", w["holder"])
    assert await seen() == []
    assert await seen(client_view=True) == []  # both show again: the tie is back
