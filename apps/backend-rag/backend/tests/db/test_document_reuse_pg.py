"""Document reuse (D4a) on a real Postgres: the read of the proposals, confirm and decline.

The practices, their types, the family members, the documents and the slots are scratch tables
with only the columns the service reads, in a scratch schema first on the search path; migrations
396, 424 and 454 are executed forward in it. Everything lives in the rolled-back transaction and
nothing here touches the public tables. Invented names only.
"""

from pathlib import Path

import pytest

from backend.app.core.config import settings
from backend.services.crm.document_reuse import (
    DocumentReuseRefused,
    confirm_reuse,
    decline_reuse,
    reuse_proposals_for_practice,
)

MIGRATIONS = Path(__file__).resolve().parents[2] / "db/migrations_v2"
SCHEMA = "zz_reuse_service"
WHO = "staff@example.test"
KEY = "zz_passport"
CLIENT = 41
DDL = """
CREATE TABLE practice_types (id serial PRIMARY KEY, code text, name text);
CREATE TABLE client_family_members (id serial PRIMARY KEY, client_id integer, full_name text);
CREATE TABLE practices (
    id serial PRIMARY KEY,
    client_id integer,
    status varchar(50) NOT NULL DEFAULT 'in_progress',
    practice_type_id integer REFERENCES practice_types(id),
    family_member_id integer REFERENCES client_family_members(id),
    created_by varchar(255),
    assigned_to varchar(255)
);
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
CREATE TABLE practice_required_documents (
    id serial PRIMARY KEY,
    practice_id integer NOT NULL REFERENCES practices(id) ON DELETE CASCADE,
    document_type varchar(50) NOT NULL,
    document_label varchar(100) NOT NULL,
    status varchar(20) DEFAULT 'pending',
    uploaded_file_id integer REFERENCES documents(id) ON DELETE SET NULL,
    uploaded_by_client boolean DEFAULT false,
    uploaded_at timestamp,
    updated_at timestamp DEFAULT now(),
    UNIQUE (practice_id, document_type),
    CONSTRAINT valid_status CHECK (status IN ('pending', 'uploaded', 'verified', 'rejected'))
);
"""


async def world(conn, monkeypatch):
    """One case with two practices of the client in person: the target has a pending slot, the
    source has the same paper verified with a live file."""
    await conn.execute(f"CREATE SCHEMA {SCHEMA}")
    await conn.execute(f"SET LOCAL search_path TO {SCHEMA}, public")
    await conn.execute(DDL)
    for migration in (
        "396_service_cards.sql",
        "424_practice_cases.sql",
        "454_practice_document_reuse_decisions.sql",
    ):
        sql = (MIGRATIONS / migration).read_text(encoding="utf-8").split("-- === ROLLBACK ===")[0]
        await conn.execute(sql)
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "zz_reuse_type")
    typ = await conn.fetchval(
        "INSERT INTO practice_types (code, name) VALUES ('zz_reuse_type', 'Zz Service') RETURNING id"
    )
    await conn.execute(
        "INSERT INTO service_cards (practice_type_id, block, active) VALUES ($1, 'visa', true)", typ
    )
    await conn.execute(
        """INSERT INTO service_card_documents
           (practice_type_id, document_type, label, client_text, provider, reuse, source, sort_order)
           VALUES ($1, $2, 'Zz Passport', 'Zz text', 'client', 'client_file', 'house', 1)""",
        typ,
        KEY,
    )
    client = CLIENT
    practice_ids = []
    for _ in range(2):
        practice_ids.append(
            await conn.fetchval(
                """INSERT INTO practices (client_id, practice_type_id, status, assigned_to)
               VALUES ($1, $2, 'in_progress', $3) RETURNING id""",
                client,
                typ,
                WHO,
            )
        )
    target, source = practice_ids
    case = await conn.fetchval(
        "INSERT INTO practice_cases (title, created_by) VALUES ('Zz Case', $1) RETURNING id", WHO
    )
    for practice in practice_ids:
        await conn.execute(
            "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, $3)",
            case,
            practice,
            WHO,
        )
    doc = await conn.fetchval(
        """INSERT INTO documents (client_id, practice_id, document_type, file_name, status)
           VALUES ($1, $2, $3, 'zz_file.pdf', 'active') RETURNING id""",
        client,
        source,
        KEY,
    )
    for practice, status, file_id in ((target, "pending", None), (source, "verified", doc)):
        await conn.execute(
            """INSERT INTO practice_required_documents
               (practice_id, document_type, document_label, status, uploaded_file_id)
               VALUES ($1, $2, 'Zz Passport', $3, $4)""",
            practice,
            KEY,
            status,
            file_id,
        )
    return target, source, doc, client, typ, case


async def proposals(conn, target, owners=None):
    return (await reuse_proposals_for_practice(conn, target, owners))["proposals"]


@pytest.mark.asyncio
async def test_verified_file_and_no_file_are_proposed(db_tx, monkeypatch):
    target, source, doc, *_ = await world(db_tx, monkeypatch)
    assert (await proposals(db_tx, target))[0]["document_id"] == doc
    await db_tx.execute(
        "UPDATE practice_required_documents SET uploaded_file_id = NULL WHERE practice_id = $1",
        source,
    )
    assert (await proposals(db_tx, target))[0]["document_id"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["uploaded", "pending", "rejected"])
async def test_only_verified_source_is_proposed(db_tx, monkeypatch, status):
    target, source, *_ = await world(db_tx, monkeypatch)
    assert len(await proposals(db_tx, target)) == 1
    await db_tx.execute(
        "UPDATE practice_required_documents SET status = $1 WHERE practice_id = $2", status, source
    )
    assert await proposals(db_tx, target) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["deleted_at", "status", "expiry_date", "is_archived"])
async def test_only_live_unexpired_file_is_proposed(db_tx, monkeypatch, field):
    target, _, doc, *_ = await world(db_tx, monkeypatch)
    assert len(await proposals(db_tx, target)) == 1
    if field == "deleted_at":
        await db_tx.execute("UPDATE documents SET deleted_at = now() WHERE id = $1", doc)
    elif field == "status":
        await db_tx.execute("UPDATE documents SET status = 'deleted' WHERE id = $1", doc)
    elif field == "is_archived":
        await db_tx.execute("UPDATE documents SET is_archived = true WHERE id = $1", doc)
    else:
        await db_tx.execute("UPDATE documents SET expiry_date = current_date WHERE id = $1", doc)
        assert len(await proposals(db_tx, target)) == 1
        await db_tx.execute(
            "UPDATE documents SET expiry_date = current_date - 1 WHERE id = $1", doc
        )
    assert await proposals(db_tx, target) == []


@pytest.mark.asyncio
async def test_only_reusable_card_row_is_proposed(db_tx, monkeypatch):
    target, _, _, _, typ, _ = await world(db_tx, monkeypatch)
    assert len(await proposals(db_tx, target)) == 1
    await db_tx.execute(
        "UPDATE service_card_documents SET reuse = 'fresh' WHERE practice_type_id = $1", typ
    )
    assert await proposals(db_tx, target) == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status,has_file",
    [("uploaded", False), ("verified", False), ("rejected", False), ("pending", True)],
)
async def test_only_untouched_slot_is_proposed(db_tx, monkeypatch, status, has_file):
    target, _, doc, *_ = await world(db_tx, monkeypatch)
    assert len(await proposals(db_tx, target)) == 1
    await db_tx.execute(
        "UPDATE practice_required_documents SET status = $1, uploaded_file_id = $2 WHERE practice_id = $3",
        status,
        doc if has_file else None,
        target,
    )
    assert await proposals(db_tx, target) == []


@pytest.mark.asyncio
async def test_same_case_and_visibility_are_required(db_tx, monkeypatch):
    target, source, *_ = await world(db_tx, monkeypatch)
    assert len(await proposals(db_tx, target, [WHO])) == 1
    await db_tx.execute(
        "UPDATE practices SET assigned_to = 'other@example.test' WHERE id = $1", source
    )
    assert await proposals(db_tx, target, [WHO]) == []
    assert len(await proposals(db_tx, target, None)) == 1
    # A source with no assignee is outside every list of assignees, though the target is in it.
    await db_tx.execute("UPDATE practices SET assigned_to = NULL WHERE id = $1", source)
    assert await proposals(db_tx, target, [WHO]) == []
    assert len(await proposals(db_tx, target, None)) == 1
    await db_tx.execute("DELETE FROM practice_case_members WHERE practice_id = $1", source)
    assert await proposals(db_tx, target, None) == []


@pytest.mark.asyncio
async def test_confirm_and_stale_confirm(db_tx, monkeypatch):
    target, source, doc, *_ = await world(db_tx, monkeypatch)
    source_before = dict(
        await db_tx.fetchrow(
            "SELECT * FROM practice_required_documents WHERE practice_id = $1", source
        )
    )
    file_before = dict(await db_tx.fetchrow("SELECT * FROM documents WHERE id = $1", doc))
    for wrong_source, wrong_doc in ((source + 100000, doc), (source, doc + 100000)):
        with pytest.raises(DocumentReuseRefused) as exc:
            await confirm_reuse(db_tx, target, KEY, wrong_source, wrong_doc, None, WHO)
        assert exc.value.code == "proposal_changed"
    assert await db_tx.fetchval("SELECT count(*) FROM practice_document_reuse_decisions") == 0
    result = await confirm_reuse(db_tx, target, KEY, source, doc, None, WHO)
    assert result["proposals"] == []
    slot = await db_tx.fetchrow(
        "SELECT * FROM practice_required_documents WHERE practice_id = $1", target
    )
    assert (slot["status"], slot["uploaded_file_id"]) == ("verified", doc)
    assert (
        await db_tx.fetchval("SELECT state FROM practice_document_reuse_decisions") == "confirmed"
    )
    assert (
        dict(
            await db_tx.fetchrow(
                "SELECT * FROM practice_required_documents WHERE practice_id = $1", source
            )
        )
        == source_before
    )
    assert dict(await db_tx.fetchrow("SELECT * FROM documents WHERE id = $1", doc)) == file_before
    with pytest.raises(DocumentReuseRefused) as exc:
        await confirm_reuse(db_tx, target, KEY, source, doc, None, WHO)
    assert exc.value.code == "proposal_changed"


@pytest.mark.asyncio
async def test_confirm_refuses_a_proposal_whose_file_was_archived(db_tx, monkeypatch):
    target, source, doc, *_ = await world(db_tx, monkeypatch)
    assert [p["document_id"] for p in await proposals(db_tx, target)] == [doc]
    await db_tx.execute("UPDATE documents SET is_archived = true WHERE id = $1", doc)
    with pytest.raises(DocumentReuseRefused) as exc:
        await confirm_reuse(db_tx, target, KEY, source, doc, None, WHO)
    assert exc.value.code == "proposal_changed"
    assert await db_tx.fetchval("SELECT count(*) FROM practice_document_reuse_decisions") == 0
    slot = await db_tx.fetchrow(
        "SELECT status, uploaded_file_id FROM practice_required_documents WHERE practice_id = $1",
        target,
    )
    assert (slot["status"], slot["uploaded_file_id"]) == ("pending", None)


@pytest.mark.asyncio
async def test_decline_hides_source_and_is_not_repeatable(db_tx, monkeypatch):
    target, source, doc, *_ = await world(db_tx, monkeypatch)
    before_slot = dict(
        await db_tx.fetchrow(
            "SELECT * FROM practice_required_documents WHERE practice_id = $1", source
        )
    )
    before_doc = dict(await db_tx.fetchrow("SELECT * FROM documents WHERE id = $1", doc))
    assert (await decline_reuse(db_tx, target, KEY, source, None, WHO))["proposals"] == []
    with pytest.raises(DocumentReuseRefused) as exc:
        await decline_reuse(db_tx, target, KEY, source, None, WHO)
    assert exc.value.code == "proposal_changed"
    assert (
        dict(
            await db_tx.fetchrow(
                "SELECT * FROM practice_required_documents WHERE practice_id = $1", source
            )
        )
        == before_slot
    )
    assert dict(await db_tx.fetchrow("SELECT * FROM documents WHERE id = $1", doc)) == before_doc


@pytest.mark.asyncio
async def test_different_family_member_is_not_same_person(db_tx, monkeypatch):
    target, source, _, client, *_ = await world(db_tx, monkeypatch)
    member = await db_tx.fetchval(
        "INSERT INTO client_family_members (client_id, full_name) VALUES ($1, 'Zz Member') RETURNING id",
        client,
    )
    other = await db_tx.fetchval(
        "INSERT INTO client_family_members (client_id, full_name) VALUES ($1, 'Zz Other') RETURNING id",
        client,
    )
    assert len(await proposals(db_tx, target)) == 1
    await db_tx.execute("UPDATE practices SET family_member_id = $1 WHERE id = $2", member, source)
    assert await proposals(db_tx, target) == []
    await db_tx.execute("UPDATE practices SET family_member_id = $1 WHERE id = $2", other, target)
    assert await proposals(db_tx, target) == []
    await db_tx.execute("UPDATE practices SET family_member_id = $1 WHERE id = $2", member, target)
    assert len(await proposals(db_tx, target)) == 1


@pytest.mark.asyncio
async def test_no_card_or_no_case_is_unavailable(db_tx, monkeypatch):
    target, _, _, _, typ, _ = await world(db_tx, monkeypatch)
    assert (await reuse_proposals_for_practice(db_tx, target, None))["available"] is True
    await db_tx.execute("UPDATE service_cards SET active = false WHERE practice_type_id = $1", typ)
    assert await reuse_proposals_for_practice(db_tx, target, None) == {
        "available": False,
        "proposals": [],
    }
    await db_tx.execute("UPDATE service_cards SET active = true WHERE practice_type_id = $1", typ)
    await db_tx.execute("DELETE FROM practice_case_members WHERE practice_id = $1", target)
    assert await reuse_proposals_for_practice(db_tx, target, None, include_intake=False) == {
        "available": False,
        "proposals": [],
    }
    assert await reuse_proposals_for_practice(db_tx, target, None) == {
        "available": True,
        "proposals": [],
    }


@pytest.mark.asyncio
async def test_newest_source_then_decline_reveals_earlier(db_tx, monkeypatch):
    target, source, doc, client, typ, case = await world(db_tx, monkeypatch)
    newer = await db_tx.fetchval(
        "INSERT INTO practices (client_id, practice_type_id, status, assigned_to) VALUES ($1, $2, 'in_progress', $3) RETURNING id",
        client,
        typ,
        WHO,
    )
    await db_tx.execute(
        "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, $3)",
        case,
        newer,
        WHO,
    )
    await db_tx.execute(
        "UPDATE practice_required_documents SET updated_at = now() - interval '1 day' WHERE practice_id = $1",
        source,
    )
    await db_tx.execute(
        "INSERT INTO practice_required_documents (practice_id, document_type, document_label, status) VALUES ($1, $2, 'Zz Passport', 'verified')",
        newer,
        KEY,
    )
    assert (await proposals(db_tx, target))[0]["from_practice_id"] == newer
    result = await decline_reuse(db_tx, target, KEY, newer, None, WHO)
    assert result["proposals"][0]["from_practice_id"] == source
    assert result["proposals"][0]["document_id"] == doc


@pytest.mark.asyncio
async def test_verified_file_is_proposed(db_tx, monkeypatch):
    target, source, doc, *_ = await world(db_tx, monkeypatch)
    proposed = await proposals(db_tx, target)
    assert proposed[0]["from_practice_id"] == source
    assert proposed[0]["document_id"] == doc


@pytest.mark.asyncio
async def test_verified_without_file_is_proposed(db_tx, monkeypatch):
    target, source, _, *_ = await world(db_tx, monkeypatch)
    await db_tx.execute(
        "UPDATE practice_required_documents SET uploaded_file_id = NULL WHERE practice_id = $1",
        source,
    )
    proposed = await proposals(db_tx, target)
    assert proposed[0]["from_practice_id"] == source
    assert proposed[0]["document_id"] is None
    assert proposed[0]["file_name"] is None


@pytest.mark.asyncio
async def test_confirm_filled_slot_refuses_without_decision(db_tx, monkeypatch):
    target, source, doc, *_ = await world(db_tx, monkeypatch)
    assert len(await proposals(db_tx, target)) == 1
    await db_tx.execute(
        "UPDATE practice_required_documents SET uploaded_file_id = $1 WHERE practice_id = $2",
        doc,
        target,
    )
    with pytest.raises(DocumentReuseRefused) as exc:
        await confirm_reuse(db_tx, target, KEY, source, doc, None, WHO)
    assert exc.value.code == "proposal_changed"
    assert await db_tx.fetchval("SELECT count(*) FROM practice_document_reuse_decisions") == 0


DECISION = (
    "SELECT practice_id, document_type, from_practice_id, document_id, state, decided_by "
    "FROM practice_document_reuse_decisions"
)


@pytest.mark.asyncio
async def test_a_proposal_names_the_slot_the_source_service_and_the_file(db_tx, monkeypatch):
    target, source, doc, *_ = await world(db_tx, monkeypatch)
    slot_id = await db_tx.fetchval(
        "SELECT id FROM practice_required_documents WHERE practice_id = $1", target
    )
    assert await reuse_proposals_for_practice(db_tx, target, None) == {
        "available": True,
        "proposals": [
            {
                "slot_id": slot_id,
                "document_type": KEY,
                "document_label": "Zz Passport",
                "from_practice_id": source,
                "from_service": "Zz Service",
                "source": "case",
                "document_id": doc,
                "file_name": "zz_file.pdf",
            }
        ],
    }


@pytest.mark.asyncio
async def test_two_slots_are_proposed_in_slot_order_each_with_its_own_source(db_tx, monkeypatch):
    target, source, doc, _, typ, _ = await world(db_tx, monkeypatch)
    await db_tx.execute(
        """INSERT INTO service_card_documents
           (practice_type_id, document_type, label, client_text, provider, reuse, source, sort_order)
           VALUES ($1, 'aa_photo', 'Zz Photo', 'Zz text', 'client', 'client_file', 'house', 2)""",
        typ,
    )
    for practice, status in ((target, "pending"), (source, "verified")):
        await db_tx.execute(
            """INSERT INTO practice_required_documents
               (practice_id, document_type, document_label, status)
               VALUES ($1, 'aa_photo', 'Zz Photo', $2)""",
            practice,
            status,
        )
    proposed = await proposals(db_tx, target)
    assert [(p["document_type"], p["document_id"]) for p in proposed] == [
        (KEY, doc),
        ("aa_photo", None),
    ]


@pytest.mark.asyncio
async def test_a_source_of_another_client_is_not_proposed(db_tx, monkeypatch):
    target, source, *_ = await world(db_tx, monkeypatch)
    assert len(await proposals(db_tx, target)) == 1
    await db_tx.execute("UPDATE practices SET client_id = $1 WHERE id = $2", CLIENT + 1, source)
    assert await proposals(db_tx, target) == []


@pytest.mark.asyncio
async def test_a_closed_practice_has_no_proposals_and_a_missing_one_reads_none(db_tx, monkeypatch):
    target, *_ = await world(db_tx, monkeypatch)
    assert (await reuse_proposals_for_practice(db_tx, target, None))["available"] is True
    assert await reuse_proposals_for_practice(db_tx, target + 100000, None) is None
    await db_tx.execute("UPDATE practices SET status = 'completed' WHERE id = $1", target)
    assert await reuse_proposals_for_practice(db_tx, target, None) == {
        "available": False,
        "proposals": [],
    }


@pytest.mark.asyncio
async def test_confirm_with_a_file_dates_the_upload_and_logs_who_decided(db_tx, monkeypatch):
    target, source, doc, *_ = await world(db_tx, monkeypatch)
    await confirm_reuse(db_tx, target, KEY, source, doc, None, WHO)
    slot = await db_tx.fetchrow(
        "SELECT status, uploaded_file_id, uploaded_at IS NOT NULL AS dated, uploaded_by_client "
        "FROM practice_required_documents WHERE practice_id = $1",
        target,
    )
    assert tuple(slot) == ("verified", doc, True, False)
    assert tuple(await db_tx.fetchrow(DECISION)) == (target, KEY, source, doc, "confirmed", WHO)


@pytest.mark.asyncio
async def test_confirm_without_a_file_verifies_and_leaves_no_upload_date(db_tx, monkeypatch):
    target, source, *_ = await world(db_tx, monkeypatch)
    await db_tx.execute(
        "UPDATE practice_required_documents SET uploaded_file_id = NULL WHERE practice_id = $1",
        source,
    )
    result = await confirm_reuse(db_tx, target, KEY, source, None, None, WHO)
    assert result == {"available": True, "proposals": []}
    slot = await db_tx.fetchrow(
        "SELECT status, uploaded_file_id, uploaded_at, uploaded_by_client "
        "FROM practice_required_documents WHERE practice_id = $1",
        target,
    )
    assert tuple(slot) == ("verified", None, None, False)
    assert tuple(await db_tx.fetchrow(DECISION)) == (target, KEY, source, None, "confirmed", WHO)


@pytest.mark.asyncio
async def test_a_decline_is_logged_with_its_source_and_leaves_the_slot_open(db_tx, monkeypatch):
    target, source, doc, *_ = await world(db_tx, monkeypatch)
    await decline_reuse(db_tx, target, KEY, source, None, WHO)
    assert tuple(await db_tx.fetchrow(DECISION)) == (target, KEY, source, doc, "declined", WHO)
    slot = await db_tx.fetchrow(
        "SELECT status, uploaded_file_id FROM practice_required_documents WHERE practice_id = $1",
        target,
    )
    assert tuple(slot) == ("pending", None)


@pytest.mark.asyncio
@pytest.mark.parametrize("write", ["confirm", "decline"])
async def test_a_source_the_caller_may_not_see_cannot_be_decided(db_tx, monkeypatch, write):
    target, source, doc, *_ = await world(db_tx, monkeypatch)
    await db_tx.execute(
        "UPDATE practices SET assigned_to = 'other@example.test' WHERE id = $1", source
    )
    with pytest.raises(DocumentReuseRefused) as exc:
        if write == "confirm":
            await confirm_reuse(db_tx, target, KEY, source, doc, [WHO], WHO)
        else:
            await decline_reuse(db_tx, target, KEY, source, [WHO], WHO)
    assert exc.value.code == "proposal_changed"
    assert await db_tx.fetchval("SELECT count(*) FROM practice_document_reuse_decisions") == 0
    assert (
        await db_tx.fetchval(
            "SELECT status FROM practice_required_documents WHERE practice_id = $1", target
        )
        == "pending"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("write", ["confirm", "decline"])
@pytest.mark.parametrize(
    "broken,code",
    [("missing", "practice_not_found"), ("closed", "practice_closed"), ("card", "no_card")],
)
async def test_a_write_is_refused_with_its_code_and_writes_nothing(
    db_tx, monkeypatch, write, broken, code
):
    target, source, doc, _, typ, _ = await world(db_tx, monkeypatch)
    practice = target
    if broken == "missing":
        practice = target + 100000
    elif broken == "closed":
        await db_tx.execute("UPDATE practices SET status = 'completed' WHERE id = $1", target)
    else:
        await db_tx.execute(
            "UPDATE service_cards SET active = false WHERE practice_type_id = $1", typ
        )
    with pytest.raises(DocumentReuseRefused) as exc:
        if write == "confirm":
            await confirm_reuse(db_tx, practice, KEY, source, doc, None, WHO)
        else:
            await decline_reuse(db_tx, practice, KEY, source, None, WHO)
    assert exc.value.code == code
    assert await db_tx.fetchval("SELECT count(*) FROM practice_document_reuse_decisions") == 0
    assert (
        await db_tx.fetchval(
            "SELECT status FROM practice_required_documents WHERE practice_id = $1", target
        )
        == "pending"
    )


@pytest.mark.asyncio
async def test_a_retired_card_row_is_not_proposed(db_tx, monkeypatch):
    target, _, _, _, typ, _ = await world(db_tx, monkeypatch)
    assert len(await proposals(db_tx, target)) == 1
    await db_tx.execute(
        "UPDATE service_card_documents SET active = false WHERE practice_type_id = $1", typ
    )
    assert await proposals(db_tx, target) == []


@pytest.mark.asyncio
async def test_a_source_in_another_case_is_not_proposed(db_tx, monkeypatch):
    target, source, *_ = await world(db_tx, monkeypatch)
    assert len(await proposals(db_tx, target)) == 1
    other_case = await db_tx.fetchval(
        "INSERT INTO practice_cases (title, created_by) VALUES ('Zz Other', $1) RETURNING id", WHO
    )
    await db_tx.execute(
        "UPDATE practice_case_members SET case_id = $1 WHERE practice_id = $2", other_case, source
    )
    assert await proposals(db_tx, target) == []


@pytest.mark.asyncio
async def test_decline_of_a_source_that_is_not_the_one_proposed_is_refused(db_tx, monkeypatch):
    target, source, *_ = await world(db_tx, monkeypatch)
    with pytest.raises(DocumentReuseRefused) as exc:
        await decline_reuse(db_tx, target, KEY, source + 100000, None, WHO)
    assert exc.value.code == "proposal_changed"
    assert await db_tx.fetchval("SELECT count(*) FROM practice_document_reuse_decisions") == 0
    assert len(await proposals(db_tx, target)) == 1


class ChangesWhenLocked:
    """The connection, recording the locking statements. When it locks with ``on`` (the slot, by
    default) it first runs one statement, as a change committed between the first read and that
    lock would have done."""

    def __init__(self, conn, then=None, args=(), on="FOR UPDATE"):
        self._conn = conn
        self._then = then
        self._args = args
        self._on = on
        self.locks = []

    def __getattr__(self, name):
        return getattr(self._conn, name)

    async def fetchrow(self, sql, *args):
        if "FOR SHARE" in sql or "FOR UPDATE" in sql:
            self.locks.append(" ".join(sql.split()))
            if self._on in sql and self._then:
                await self._conn.execute(self._then, *self._args)
        return await self._conn.fetchrow(sql, *args)


@pytest.mark.asyncio
async def test_confirm_refuses_a_proposal_that_changed_before_its_locks(db_tx, monkeypatch):
    target, source, doc, *_ = await world(db_tx, monkeypatch)
    conn = ChangesWhenLocked(
        db_tx,
        "UPDATE practice_required_documents SET status = 'rejected' WHERE practice_id = $1",
        (source,),
    )
    with pytest.raises(DocumentReuseRefused) as exc:
        await confirm_reuse(conn, target, KEY, source, doc, None, WHO)
    assert exc.value.code == "proposal_changed"
    assert await db_tx.fetchval("SELECT count(*) FROM practice_document_reuse_decisions") == 0
    assert (
        await db_tx.fetchval(
            "SELECT status FROM practice_required_documents WHERE practice_id = $1", target
        )
        == "pending"
    )


@pytest.mark.asyncio
async def test_confirm_locks_the_file_before_the_slot(db_tx, monkeypatch):
    target, source, doc, *_ = await world(db_tx, monkeypatch)
    conn = ChangesWhenLocked(db_tx)
    await confirm_reuse(conn, target, KEY, source, doc, None, WHO)
    assert conn.locks == [
        "SELECT id FROM documents WHERE id = $1 FOR SHARE",
        "SELECT id FROM practice_required_documents WHERE id = $1 FOR UPDATE",
    ]


@pytest.mark.asyncio
async def test_confirm_without_a_file_locks_the_slot_alone(db_tx, monkeypatch):
    target, source, *_ = await world(db_tx, monkeypatch)
    await db_tx.execute(
        "UPDATE practice_required_documents SET uploaded_file_id = NULL WHERE practice_id = $1",
        source,
    )
    conn = ChangesWhenLocked(db_tx)
    await confirm_reuse(conn, target, KEY, source, None, None, WHO)
    assert conn.locks == ["SELECT id FROM practice_required_documents WHERE id = $1 FOR UPDATE"]


async def slot_status(conn, practice):
    return await conn.fetchval(
        "SELECT status FROM practice_required_documents WHERE practice_id = $1", practice
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("write", ["confirm", "decline"])
async def test_a_document_type_in_other_letter_case_is_not_the_slot(db_tx, monkeypatch, write):
    target, source, doc, *_ = await world(db_tx, monkeypatch)
    assert KEY.upper() != KEY
    with pytest.raises(DocumentReuseRefused) as exc:
        if write == "confirm":
            await confirm_reuse(db_tx, target, KEY.upper(), source, doc, None, WHO)
        else:
            await decline_reuse(db_tx, target, KEY.upper(), source, None, WHO)
    assert exc.value.code == "proposal_changed"
    assert await db_tx.fetchval("SELECT count(*) FROM practice_document_reuse_decisions") == 0
    assert await slot_status(db_tx, target) == "pending"


@pytest.mark.asyncio
async def test_confirm_refuses_when_only_the_file_name_changed_before_its_locks(db_tx, monkeypatch):
    target, source, doc, *_ = await world(db_tx, monkeypatch)
    conn = ChangesWhenLocked(
        db_tx, "UPDATE documents SET file_name = 'zz_renamed.pdf' WHERE id = $1", (doc,)
    )
    with pytest.raises(DocumentReuseRefused) as exc:
        await confirm_reuse(conn, target, KEY, source, doc, None, WHO)
    assert exc.value.code == "proposal_changed"
    assert await db_tx.fetchval("SELECT count(*) FROM practice_document_reuse_decisions") == 0
    assert await slot_status(db_tx, target) == "pending"


@pytest.mark.asyncio
async def test_of_two_sources_updated_at_the_same_instant_one_is_proposed_the_later_slot(
    db_tx, monkeypatch
):
    target, source, _, client, typ, case = await world(db_tx, monkeypatch)
    later = await db_tx.fetchval(
        """INSERT INTO practices (client_id, practice_type_id, status, assigned_to)
           VALUES ($1, $2, 'in_progress', $3) RETURNING id""",
        client,
        typ,
        WHO,
    )
    await db_tx.execute(
        "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, $3)",
        case,
        later,
        WHO,
    )
    await db_tx.execute(
        """INSERT INTO practice_required_documents
           (practice_id, document_type, document_label, status)
           VALUES ($1, $2, 'Zz Passport', 'verified')""",
        later,
        KEY,
    )
    await db_tx.execute(
        """UPDATE practice_required_documents SET updated_at = TIMESTAMP '2026-01-01 00:00:00'
           WHERE practice_id = ANY($1::int[])""",
        [source, later],
    )
    proposed = await proposals(db_tx, target)
    assert [p["from_practice_id"] for p in proposed] == [later]


@pytest.mark.asyncio
async def test_an_empty_list_of_assignees_sees_no_source_and_a_list_of_two_sees_its_second(
    db_tx, monkeypatch
):
    target, *_ = await world(db_tx, monkeypatch)
    assert await proposals(db_tx, target, []) == []
    assert len(await proposals(db_tx, target, ["other@example.test", WHO])) == 1


@pytest.mark.asyncio
async def test_a_closed_source_practice_is_still_a_source(db_tx, monkeypatch):
    target, source, *_ = await world(db_tx, monkeypatch)
    await db_tx.execute("UPDATE practices SET status = 'completed' WHERE id = $1", source)
    assert [p["from_practice_id"] for p in await proposals(db_tx, target)] == [source]


@pytest.mark.asyncio
async def test_a_file_that_expires_later_is_proposed(db_tx, monkeypatch):
    target, _, doc, *_ = await world(db_tx, monkeypatch)
    await db_tx.execute("UPDATE documents SET expiry_date = current_date + 30 WHERE id = $1", doc)
    assert [p["document_id"] for p in await proposals(db_tx, target)] == [doc]


@pytest.mark.asyncio
async def test_a_target_for_a_family_member_is_not_the_person_of_a_source_without_one(
    db_tx, monkeypatch
):
    target, source, _, client, *_ = await world(db_tx, monkeypatch)
    member = await db_tx.fetchval(
        "INSERT INTO client_family_members (client_id, full_name) VALUES ($1, 'Zz Member') "
        "RETURNING id",
        client,
    )
    await db_tx.execute("UPDATE practices SET family_member_id = $1 WHERE id = $2", member, target)
    assert await proposals(db_tx, target) == []
    await db_tx.execute("UPDATE practices SET family_member_id = $1 WHERE id = $2", member, source)
    assert len(await proposals(db_tx, target)) == 1


async def second_type(conn, monkeypatch, reuse):
    """Another armed service type with its own card, whose row for the same paper says ``reuse``."""
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "zz_reuse_type, zz_reuse_other")
    other = await conn.fetchval(
        "INSERT INTO practice_types (code, name) VALUES ('zz_reuse_other', 'Zz Other Service') "
        "RETURNING id"
    )
    await conn.execute(
        "INSERT INTO service_cards (practice_type_id, block, active) VALUES ($1, 'visa', true)",
        other,
    )
    await conn.execute(
        """INSERT INTO service_card_documents
           (practice_type_id, document_type, label, client_text, provider, reuse, source, sort_order)
           VALUES ($1, $2, 'Zz Passport', 'Zz text', 'client', $3, 'house', 1)""",
        other,
        KEY,
        reuse,
    )
    return other


@pytest.mark.asyncio
async def test_the_card_row_that_decides_is_the_one_of_the_targets_own_type(db_tx, monkeypatch):
    target, _, _, _, typ, _ = await world(db_tx, monkeypatch)
    other = await second_type(db_tx, monkeypatch, "fresh")
    await db_tx.execute("UPDATE practices SET practice_type_id = $1 WHERE id = $2", other, target)
    # The source's type says the paper is reusable; the target's own card says it is not.
    assert await proposals(db_tx, target) == []
    await db_tx.execute(
        "UPDATE service_card_documents SET reuse = 'client_file' WHERE practice_type_id = $1", other
    )
    # Both cards now say reusable: still one proposal for the one slot.
    assert len(await proposals(db_tx, target)) == 1
    await db_tx.execute(
        "UPDATE service_card_documents SET reuse = 'fresh' WHERE practice_type_id = $1", typ
    )
    # The source's own card does not matter.
    assert len(await proposals(db_tx, target)) == 1


async def another_source(conn, client, typ, case):
    """One more practice of the same client and person in the case, with no slot yet."""
    practice = await conn.fetchval(
        """INSERT INTO practices (client_id, practice_type_id, status, assigned_to)
           VALUES ($1, $2, 'in_progress', $3) RETURNING id""",
        client,
        typ,
        WHO,
    )
    await conn.execute(
        "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, $3)",
        case,
        practice,
        WHO,
    )
    return practice


@pytest.mark.asyncio
async def test_at_the_same_instant_the_later_slot_wins_even_on_the_earlier_practice(
    db_tx, monkeypatch
):
    target, source, _, client, typ, case = await world(db_tx, monkeypatch)
    later_practice = await another_source(db_tx, client, typ, case)
    # The earlier practice gets the later slot: its slot is removed and written again last.
    await db_tx.execute("DELETE FROM practice_required_documents WHERE practice_id = $1", source)
    for practice in (later_practice, source):
        await db_tx.execute(
            """INSERT INTO practice_required_documents
               (practice_id, document_type, document_label, status, updated_at)
               VALUES ($1, $2, 'Zz Passport', 'verified', TIMESTAMP '2026-01-01 00:00:00')""",
            practice,
            KEY,
        )
    assert source < later_practice
    assert [p["from_practice_id"] for p in await proposals(db_tx, target)] == [source]


@pytest.mark.asyncio
async def test_a_source_with_no_update_time_comes_after_one_that_has_it(db_tx, monkeypatch):
    target, source, _, client, typ, case = await world(db_tx, monkeypatch)
    undated = await another_source(db_tx, client, typ, case)
    await db_tx.execute(
        """INSERT INTO practice_required_documents
           (practice_id, document_type, document_label, status, updated_at)
           VALUES ($1, $2, 'Zz Passport', 'verified', NULL)""",
        undated,
        KEY,
    )
    assert [p["from_practice_id"] for p in await proposals(db_tx, target)] == [source]


@pytest.mark.asyncio
async def test_decline_locks_the_file_the_proposal_names(db_tx, monkeypatch):
    target, source, *_ = await world(db_tx, monkeypatch)
    conn = ChangesWhenLocked(db_tx)
    await decline_reuse(conn, target, KEY, source, None, WHO)
    assert conn.locks == ["SELECT id FROM documents WHERE id = $1 FOR SHARE"]


@pytest.mark.asyncio
async def test_decline_of_a_source_without_a_file_locks_nothing(db_tx, monkeypatch):
    target, source, *_ = await world(db_tx, monkeypatch)
    await db_tx.execute(
        "UPDATE practice_required_documents SET uploaded_file_id = NULL WHERE practice_id = $1",
        source,
    )
    conn = ChangesWhenLocked(db_tx)
    await decline_reuse(conn, target, KEY, source, None, WHO)
    assert conn.locks == []
    assert (
        await db_tx.fetchval(
            "SELECT count(*) FROM practice_document_reuse_decisions WHERE state = 'declined'"
        )
        == 1
    )


@pytest.mark.asyncio
async def test_decline_refuses_a_proposal_that_changed_when_its_file_was_locked(db_tx, monkeypatch):
    target, source, doc, *_ = await world(db_tx, monkeypatch)
    conn = ChangesWhenLocked(
        db_tx,
        "UPDATE documents SET file_name = 'zz_renamed.pdf' WHERE id = $1",
        (doc,),
        on="FOR SHARE",
    )
    with pytest.raises(DocumentReuseRefused) as exc:
        await decline_reuse(conn, target, KEY, source, None, WHO)
    assert exc.value.code == "proposal_changed"
    assert await db_tx.fetchval("SELECT count(*) FROM practice_document_reuse_decisions") == 0
    assert await slot_status(db_tx, target) == "pending"
