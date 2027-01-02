"""A relative's passport is filed under the relative only when every proof agrees."""

import json
import os
import uuid
from datetime import date
from unittest.mock import AsyncMock

import asyncpg
import pytest
import pytest_asyncio

from backend.services.intake import (
    auto_attach,
    client_enricher,
    crm_push,
    family_attach,
    routing,
)
from backend.services.intake import writer as intake_writer
from backend.services.intake.family_attach import Relative, assess

ADA = Relative(7, 11, "Ada Marie Example", "TEST12345", date(2015, 1, 2), True)
BO = Relative(8, 12, "Bo Sample", "TEST99999", None, True)


def paper(name="Ada Marie Example", number="TEST12345", dob="2015-01-02", **more):
    values = {"name": name, "passport_no": number, "dob": dob, **more}
    return {key: {"value": value} for key, value in values.items() if value is not None}


@pytest.mark.parametrize(
    "fields",
    [paper(), paper("EXAMPLE, ADA", "test-123 45", None), paper(passport_number="TEST12345")],
)
def test_the_number_and_the_whole_name_are_the_relative(fields):
    assert assess([ADA, BO], set(), "passport", fields) == (ADA, "number_and_name")


@pytest.mark.parametrize(
    ("relatives", "clients", "doc_type", "fields", "why"),
    [
        ([ADA], set(), "ktp", paper(), "not_a_family_document"),
        ([ADA], set(), "passport", paper(number=None), "no_passport_number"),
        ([ADA], set(), "passport", paper(number="A1234"), "no_passport_number"),
        ([ADA], set(), "passport", paper(number="UNKNOWN"), "no_passport_number"),
        ([ADA], set(), "kitas", paper(passport_number="TEST99999"), "two_passport_numbers"),
        ([ADA], set(), "passport", paper(number="TEST54321"), "number_of_no_relative"),
        ([ADA], {"TEST12345"}, "passport", paper(), "a_client_card_holds_this_number"),
        (
            [ADA, Relative(9, 12, ADA.name, ADA.passport, None, True)],
            set(),
            "passport",
            paper(),
            "several_relatives_with_this_number",
        ),
        ([ADA], set(), "passport", paper("Bo Example"), "the_name_does_not_agree"),
        ([ADA], set(), "passport", paper("Ada"), "the_name_does_not_agree"),
        ([ADA], set(), "passport", paper(name=None), "the_name_does_not_agree"),
        ([ADA], set(), "passport", paper(dob="1985-01-02"), "birth_date_differs"),
        ([ADA], set(), "passport", paper(dob="second of May"), "birth_date_differs"),
        (
            [Relative(7, 11, ADA.name, ADA.passport, None, False)],
            set(),
            "passport",
            paper(),
            "client_not_live",
        ),
    ],
)
def test_any_doubt_waits(relatives, clients, doc_type, fields, why):
    assert assess(relatives, clients, doc_type, fields) == (None, why)


DSN = os.getenv("INTAKE_TEST_DSN", "postgresql://nuzantara@127.0.0.1:5432/nuzantara_dev")
TABLES = (
    "clients",
    "documents",
    "intake_queue",
    "document_routing_proposal",
    "intake_commit_audit",
    "intake_corrections",
)
FAMILY = """CREATE TABLE client_family_members (id int PRIMARY KEY, client_id int NOT NULL,
    full_name text NOT NULL, passport_number text, date_of_birth date)"""


@pytest_asyncio.fixture
async def book(tmp_path, monkeypatch):
    """A card, a child of it and the child's waiting passport, in a schema of their own."""
    schema = f"family_{uuid.uuid4().hex[:10]}"
    try:
        pool = await asyncpg.create_pool(
            DSN, min_size=1, max_size=3, server_settings={"search_path": schema}
        )
    except (OSError, asyncpg.PostgresError):
        pytest.skip("no local Postgres")
    scan = tmp_path / "scan.pdf"
    scan.write_bytes(b"synthetic passport")
    async with pool.acquire() as conn:
        await conn.execute(f"CREATE SCHEMA {schema}")
        for table in TABLES:
            if not await conn.fetchval("SELECT to_regclass($1)", f"public.{table}"):
                await conn.execute(f"DROP SCHEMA {schema} CASCADE")
                pool.terminate()  # close() would wait for the connection held here
                pytest.skip("no intake schema")
            await conn.execute(f"CREATE TABLE {table} (LIKE public.{table} INCLUDING ALL)")
        await conn.execute("ALTER TABLE documents ADD COLUMN IF NOT EXISTS content_hash text")
        await conn.execute(FAMILY)
        client = await conn.fetchval(
            "INSERT INTO clients (full_name, uuid, status) VALUES ('Eve Example', $1, 'active')"
            " RETURNING id",
            str(uuid.uuid4()),
        )
        await conn.execute(
            "INSERT INTO client_family_members VALUES (7, $1, 'Ada Marie Example', 'TEST12345', $2)",
            client,
            ADA.born,
        )
        queue = await conn.fetchval(
            """INSERT INTO intake_queue (instance_id, source, source_ref, blob_path, blob_hash,
                 pipeline_version, status, intake_key, stage_output)
               VALUES (1, 'drive', 'ref', $1, $2, 'intake-v1', 'done', 'key', $3::jsonb)
               RETURNING id""",
            str(scan),
            "a" * 64,
            json.dumps({"extract": {"fields": paper(passport_expiry="2031-01-02")}}),
        )
        proposal = await conn.fetchval(
            """INSERT INTO document_routing_proposal (queue_id, doc_index, pipeline_version,
                 routing_key, entity_resolution, routing, commit_gate, status)
               VALUES ($1, 0, 'intake-v1', $2, '{"decision": "NO_MATCH"}',
                 $3::jsonb, '{}', 'review_pending') RETURNING id""",
            queue,
            schema,
            json.dumps({"doc_type": "passport", "fields": paper(passport_expiry="2031-01-02")}),
        )
    for name in ("INTAKE_NAMEID_AUTO_ATTACH_ENABLED", "INTAKE_WRITER_ENABLED"):
        monkeypatch.setenv(name, "true")
    deliver = AsyncMock(return_value={"status": "pushed"})
    monkeypatch.setattr(family_attach.intake_crm_delivery, "deliver_committed_to_crm", deliver)
    lookup = AsyncMock(return_value={"state": "not_found"})
    monkeypatch.setattr(crm_push, "lookup_kitas_holder", lookup)

    async def attach():
        return await family_attach.try_family_auto_attach({"id": proposal}, pool)

    async def sql(query, *args):
        async with pool.acquire() as conn:
            return await conn.fetch(query, *args)

    async def permit():
        for table, column in (
            ("intake_queue", "stage_output"),
            ("document_routing_proposal", "routing"),
        ):
            await sql(
                f"UPDATE {table} SET {column} ="
                f""" replace({column}::text, '"passport"', '"itap"')::jsonb"""
            )

    yield {
        "attach": attach,
        "sql": sql,
        "client": client,
        "deliver": deliver,
        "pool": pool,
        "lookup": lookup,
        "permit": permit,
    }
    await sql(f"DROP SCHEMA {schema} CASCADE")
    await pool.close()


async def test_filed_under_the_relative_and_nothing_goes_on_the_client_card(book):
    before = await book["sql"]("SELECT * FROM clients")
    verdict = await book["attach"]()
    assert verdict["committed"] is True, verdict
    assert (verdict["client_id"], verdict["family_member_id"]) == (book["client"], 7)
    filed = await book["sql"]("SELECT client_id, family_member_id FROM documents")
    assert [tuple(row) for row in filed] == [(book["client"], 7)]
    assert await book["sql"]("SELECT * FROM clients") == before
    audit = (await book["sql"]("SELECT committed_by, plan FROM intake_commit_audit"))[0]
    assert audit["committed_by"] == family_attach.ACTOR
    assert json.loads(audit["plan"])["payload"]["family_member_id"] == 7
    assert book["deliver"].await_args.kwargs["plan"].payload["family_member_id"] == 7


@pytest.mark.parametrize(
    ("change", "why"),
    [
        (
            "INSERT INTO clients (full_name, passport_number, deleted_at)"
            " VALUES ('Old', 'TEST 12345', now())",
            "a_client_card_holds_this_number",
        ),
        ("UPDATE clients SET status = 'inactive'", "client_not_live"),
        ("UPDATE clients SET deleted_at = now()", "client_not_live"),
        (
            "INSERT INTO documents (client_id, document_type, family_member_id)"
            " SELECT id, 'relative:passport', 7 FROM clients",
            "the_relative_has_one",
        ),
        (
            "INSERT INTO documents (client_id, document_type, content_hash)"
            " SELECT id, 'other', md5('synthetic passport') FROM clients",
            "the_card_has_this_file",
        ),
        ("UPDATE document_routing_proposal SET status = 'quarantine'", "not_review_pending"),
        (
            "UPDATE document_routing_proposal SET pipeline_version = 'recovery-v1'",
            "suppressed_pipeline_version",
        ),
        (
            "INSERT INTO intake_commit_audit (proposal_id, queue_id, dry_run, outcome,"
            " idempotency_key, committed_by, plan) SELECT id, queue_id, false, 'rolled_back', 'k',"
            " 'x', '{}' FROM document_routing_proposal",
            "a_person_decided",
        ),
        ("ALTER TABLE documents DROP COLUMN content_hash", "the_book_has_no_fingerprints"),
        ("DROP TABLE client_family_members", "the_book_has_no_relatives"),
        (
            "UPDATE document_routing_proposal SET entity_resolution = jsonb_build_object("
            "'reason', jsonb_build_object('kita_holder', jsonb_build_object('state', 'exact')))",
            "a_client_holds_this_passport_in_kita",
        ),
        *[
            (
                "UPDATE document_routing_proposal SET entity_resolution = jsonb_build_object("
                f"'reason', jsonb_build_object('kita_holder', jsonb_build_object('state', '{state}')))",
                "a_client_holds_this_passport_in_kita",
            )
            for state in ("name_conflict", "ambiguous", "unverified", "unavailable", "new_state")
        ],
        (
            "WITH q AS (INSERT INTO intake_queue (instance_id, source, source_ref, blob_path,"
            " blob_hash, pipeline_version, status, intake_key) SELECT 2, source, 'two', blob_path,"
            " blob_hash, pipeline_version, status, 'two' FROM intake_queue RETURNING id)"
            " INSERT INTO document_routing_proposal (queue_id, doc_index, pipeline_version,"
            " routing_key, entity_resolution, routing, commit_gate, status) SELECT id, 0,"
            " 'intake-v1', 'two', '{}', '{}', '{}', 'rejected' FROM q",
            "a_person_decided",
        ),
    ],
)
async def test_the_paper_waits(book, change, why):
    await book["sql"](change)
    verdict = await book["attach"]()
    assert (verdict["committed"], verdict["skipped"]) == (False, why)
    assert await book["sql"]("SELECT * FROM documents WHERE intake_proposal_id IS NOT NULL") == []


async def test_the_book_that_counts_is_the_locked_one(book, monkeypatch):
    reads = AsyncMock(side_effect=[([ADA], set()), ([ADA], {"TEST12345"})])
    monkeypatch.setattr(family_attach, "_book", reads)
    assert (await book["attach"]())["skipped"] == "a_client_card_holds_this_number"


@pytest.mark.parametrize("filed", ["itas", "relative:kitas", "relative:kitas_card"])
async def test_a_stay_permit_under_another_name_is_the_same_paper(book, filed):
    await book["permit"]()
    await book["sql"](
        "INSERT INTO documents (client_id, document_type, family_member_id)"
        f" SELECT id, '{filed}', 7 FROM clients"
    )
    assert (await book["attach"]())["skipped"] == "the_relative_has_one"


@pytest.mark.parametrize("filed", ["e-visa", "relative:evisa"])
def test_an_electronic_visa_is_a_visa(filed):
    assert filed.removeprefix("relative:") in family_attach.names_for("visa")


async def test_another_relatives_paper_of_the_type_does_not_count(book):
    await book["sql"](
        "INSERT INTO documents (client_id, document_type, family_member_id)"
        " SELECT id, 'passport', 8 FROM clients"
    )
    assert (await book["attach"]())["committed"] is True


@pytest.mark.parametrize("column", ["phone_normalized", "phone", "whatsapp", "hint"])
async def test_a_sender_who_is_or_may_be_another_client_waits(book, column):
    other = (
        await book["sql"]("INSERT INTO clients (full_name) VALUES ('Flo Sample') RETURNING id")
    )[0]["id"]
    await book["sql"]("UPDATE intake_queue SET sender_phone = '6281200000001'")
    if column == "hint":
        await book["sql"]("UPDATE intake_queue SET client_id_hint = $1", other)
    else:
        await book["sql"](f"UPDATE clients SET {column} = '0812 0000-0001' WHERE id = $1", other)
    assert (await book["attach"]())["skipped"] == "the_sender_is_another_client"


async def test_the_own_client_as_sender_and_hint_does_not_wait(book):
    await book["sql"]("UPDATE clients SET whatsapp = '+62 812 0000 0001'")
    await book["sql"](
        "UPDATE intake_queue SET sender_phone = '6281200000001', client_id_hint = $1",
        book["client"],
    )
    assert (await book["attach"]())["committed"] is True


async def test_what_a_person_undid_is_not_filed_again(book):
    assert (await book["attach"]())["committed"] is True
    key = (await book["sql"]("SELECT idempotency_key FROM intake_commit_audit"))[0][0]
    async with book["pool"].acquire() as conn, conn.transaction():
        await intake_writer.rollback_commit(
            conn, client_id=book["client"], idempotency_key=key, committed_by="person"
        )
    assert (await book["attach"]())["skipped"] == "a_person_decided"


async def test_a_stay_permit_kita_does_not_know_is_filed(book):
    await book["permit"]()
    verdict = await book["attach"]()
    assert verdict["committed"] is True, verdict
    book["lookup"].assert_awaited()


@pytest.mark.parametrize(
    "answer",
    [
        {"state": "unavailable"},
        {"state": "name_conflict"},
        {"state": "ambiguous"},
        {"state": "exact", "id": 900, "uuid": "own"},
    ],
    ids=lambda answer: answer["state"],
)
async def test_a_stay_permit_waits_unless_kita_knows_no_holder(book, answer):
    await book["permit"]()
    own = str((await book["sql"]("SELECT uuid FROM clients"))[0][0])
    book["lookup"].return_value = answer | ({"uuid": own} if "uuid" in answer else {})
    verdict = await book["attach"]()
    assert verdict["committed"] is False, verdict
    assert await book["sql"]("SELECT * FROM documents") == []
    book["deliver"].assert_not_awaited()


async def test_no_table_is_locked_while_kita_is_asked(book):
    await book["permit"]()
    seen = []

    async def lookup(*_):
        seen.extend(
            await book["sql"](
                "SELECT 1 FROM pg_locks WHERE mode = 'ShareLock'"
                " AND relation = 'client_family_members'::regclass"
                " AND database = (SELECT oid FROM pg_database WHERE datname = current_database())"
            )
        )
        # The two rows the answer rests on are held until the paper is filed.
        for table in ("clients", "client_family_members"):
            with pytest.raises(asyncpg.LockNotAvailableError):
                await book["sql"](f"SELECT 1 FROM {table} FOR UPDATE NOWAIT")
        return {"state": "not_found"}

    book["lookup"].side_effect = lookup
    assert (await book["attach"]())["committed"] is True
    assert seen == []


async def test_the_number_being_written_by_another_waits(book):
    async with book["pool"].acquire() as conn, conn.transaction():
        await client_enricher.acquire_strong_id_lock(conn, "passport", ADA.passport)
        assert (await book["attach"]())["skipped"] == "the_book_is_changing"


@pytest.mark.parametrize("off", ["INTAKE_NAMEID_AUTO_ATTACH_ENABLED", "INTAKE_WRITER_ENABLED"])
async def test_nothing_without_the_switches(book, monkeypatch, off):
    monkeypatch.delenv(off)
    assert (await book["attach"]())["committed"] is False
    assert await book["sql"]("SELECT * FROM intake_commit_audit") == []


@pytest.mark.parametrize("confirmed", [{"id": 900}, {}])
async def test_delivery_names_the_relative_and_never_looks_for_the_card_by_phone(
    book, monkeypatch, confirmed
):
    await book["attach"]()
    plan = book["deliver"].await_args.kwargs["plan"]
    push = AsyncMock(return_value=crm_push.CrmPushResult(ok=True, status="pushed"))
    monkeypatch.setattr(
        crm_push, "resolve_client_uuid", AsyncMock(return_value={"state": "ok", **confirmed})
    )
    monkeypatch.setattr(crm_push, "push_committed_document", push)
    from backend.services.intake import crm_delivery

    result = await crm_delivery._resolve_and_push_locked(
        pool=book["pool"],
        plan=plan,
        payload=plan.payload,
        queue_id=plan.queue_id,
        blob_path="/tmp/scan.pdf",
        mime_type=None,
        bearer_token=None,
        crm_write_key="k",
    )
    if confirmed:
        assert push.await_args.kwargs["family_member_id"] == 7
    else:
        assert result.status == "identity_unresolved"
        push.assert_not_awaited()


@pytest.mark.parametrize("filed", [False, True])
async def test_the_router_asks_only_when_the_person_gates_did_not_file(monkeypatch, filed):
    from backend.services.intake import auto_attach

    person = {"committed": filed, "skipped": None if filed else "not_concordant"}
    family = AsyncMock(return_value={"committed": True, "status": "auto_routed"})
    monkeypatch.setattr(auto_attach, "try_direct_phone_auto_attach", AsyncMock(return_value=person))
    monkeypatch.setattr(family_attach, "try_family_auto_attach", family)
    monkeypatch.setattr(family_attach, "a_person_decided", AsyncMock(return_value=False))
    verdict = await routing._try_auto_attach_after_route(
        proposal_id=5,
        proposal={
            "routing": {"doc_type": "passport"},
            "entity_resolution": {"decision": "LINK_CANDIDATE"},
        },
        pool=None,
        sender_phone=None,
        source_context=None,
        effective_status="review_pending",
    )
    assert family.await_count == (0 if filed else 1)
    assert verdict["committed"] is True


EVE = Relative(None, 11, "Eve Example", "TEST11111", date(1985, 3, 4), True)


@pytest.mark.parametrize(
    ("cards", "doc_type", "fields", "why"),
    [
        ([EVE], "passport", paper("EXAMPLE, EVE", "TEST54321"), "name_and_birth_date"),
        ([EVE], "ktp", paper("Eve Middle Example", None), "name_and_birth_date"),
        ([EVE], "npwp", paper("Eve Example"), "not_a_paper_of_a_person"),
        ([EVE], "birth_certificate", paper("Eve Example"), "not_a_paper_of_a_person"),
        (
            [EVE],
            "passport",
            paper("Eve Example", "test 99999"),
            "somebody_in_the_book_has_this_number",
        ),
        (
            [EVE],
            "passport",
            paper("Eve Example", None, passport_number="TEST99999"),
            "somebody_in_the_book_has_this_number",
        ),
        ([EVE], "passport", paper("Eve"), "nobody_in_the_book"),
        ([EVE], "passport", paper("Eva Example"), "nobody_in_the_book"),
        ([EVE], "passport", paper(name=None), "nobody_in_the_book"),
        ([], "passport", paper("Eve Example"), "nobody_in_the_book"),
        ([EVE, EVE], "passport", paper("Eve Example"), "several_cards_with_this_name"),
        (
            [Relative(None, 11, EVE.name, "", EVE.born, False)],
            "passport",
            paper("Eve Example"),
            "client_not_live",
        ),
    ],
)
def test_the_client_by_name_and_birth_date(cards, doc_type, fields, why):
    person = EVE if why == "name_and_birth_date" else None
    assert family_attach.assess_card(cards, {"TEST99999"}, doc_type, fields) == (person, why)


_A_NUMBER_ON = """UPDATE document_routing_proposal SET entity_resolution = jsonb_build_object(
    'decision', '{}', 'candidates', jsonb_build_array(jsonb_build_object('table', 'clients',
    'id', 999, 'method', '{}', 'score', {})))"""
_READ_BIRTH = """UPDATE intake_queue SET stage_output = jsonb_set(stage_output,
    '{{extract,fields,dob}}', jsonb_build_object('value', '{}', 'confidence', {}))"""


@pytest_asyncio.fixture
async def own(book):
    """The waiting passport is Eve's: her name and birth date, and a number nobody has."""
    fields = json.dumps(paper("EXAMPLE EVE", "TEST54321", "1985-03-04"))
    await book["sql"](
        "UPDATE clients SET date_of_birth = $1, passport_number = 'TEST11111'", EVE.born
    )
    await book["sql"](
        "UPDATE intake_queue SET stage_output = jsonb_build_object('extract',"
        " jsonb_build_object('fields', $1::jsonb))",
        fields,
    )
    await book["sql"](
        "UPDATE document_routing_proposal SET routing = jsonb_build_object('doc_type', 'passport',"
        " 'fields', $1::jsonb)",
        fields,
    )
    return book


@pytest.mark.parametrize("permit", [False, True])
async def test_the_clients_own_paper_is_filed_and_the_card_keeps_its_number(own, permit):
    if permit:
        await own["permit"]()
    before = await own["sql"]("SELECT * FROM clients")
    verdict = await own["attach"]()
    assert verdict["committed"] is True, verdict
    filed = await own["sql"]("SELECT client_id, family_member_id FROM documents")
    assert [tuple(row) for row in filed] == [(own["client"], None)]
    assert await own["sql"]("SELECT * FROM clients") == before
    audit = await own["sql"]("SELECT committed_by FROM intake_commit_audit")
    assert [row[0] for row in audit] == [family_attach.CARD_ACTOR]


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ("UPDATE clients SET date_of_birth = '1985-04-03'", "nobody_in_the_book"),
        ("UPDATE clients SET date_of_birth = NULL", "nobody_in_the_book"),
        ("UPDATE clients SET deleted_at = now()", "nobody_in_the_book"),
        ("UPDATE clients SET status = 'inactive'", "client_not_live"),
        (
            "UPDATE clients SET passport_number = 'TEST 54321'",
            "somebody_in_the_book_has_this_number",
        ),
        (
            "INSERT INTO clients (full_name, date_of_birth) VALUES ('Eve Example', '1985-03-04')",
            "several_cards_with_this_name",
        ),
        (
            "INSERT INTO documents (client_id, document_type) SELECT id, 'passport' FROM clients",
            "the_card_has_one",
        ),
        (
            "INSERT INTO documents (client_id, document_type, family_member_id)"
            " SELECT id, 'relative:passport', 7 FROM clients",
            "the_card_has_one",
        ),
        (
            "INSERT INTO documents (client_id, document_type, content_hash)"
            " SELECT id, 'other', md5('synthetic passport') FROM clients",
            "the_card_has_this_file",
        ),
        (
            "UPDATE client_family_members SET passport_number = 'TEST54321'",
            "the_name_does_not_agree",
        ),
        (_A_NUMBER_ON.format("LINK_CANDIDATE", "kitas_number", 0.99), "number_of_no_relative"),
        (_A_NUMBER_ON.format("AMBIGUOUS", "npwp", 0.99), "number_of_no_relative"),
        (_READ_BIRTH.format("1985-03-04", 0.42), "number_of_no_relative"),
        (_READ_BIRTH.format("1985-03-04", 0), "number_of_no_relative"),
    ],
)
async def test_the_clients_own_paper_waits(own, change, why):
    await own["sql"](change)
    verdict = await own["attach"]()
    assert (verdict["committed"], verdict["skipped"]) == (False, why)
    assert await own["sql"]("SELECT * FROM documents WHERE intake_proposal_id IS NOT NULL") == []


@pytest.mark.parametrize("state", ["unavailable", "name_conflict", "ambiguous"])
async def test_the_clients_own_permit_waits_unless_kita_knows_no_holder(own, state):
    await own["permit"]()
    own["lookup"].return_value = {"state": state}
    assert (await own["attach"]())["skipped"] == "plan_blocked"


async def test_the_first_of_january_tells_nobody_apart(own):
    await own["sql"]("UPDATE clients SET date_of_birth = '1903-01-01'")
    await own["sql"](_READ_BIRTH.format("1903-01-01", 0.85))
    assert (await own["attach"]())["skipped"] == "number_of_no_relative"


async def test_a_name_that_only_looks_like_the_card_is_no_number(own):
    await own["sql"](_A_NUMBER_ON.format("LINK_CANDIDATE", "fuzzy_full_name", 1.0))
    assert (await own["attach"]())["committed"] is True


@pytest.mark.parametrize("kind", ["passport", "kitas"])
async def test_it_waits_for_the_gates_of_the_numbers(own, kind):
    """They lock the card and the kind while they file."""
    await own["sql"](
        "UPDATE document_routing_proposal SET routing = routing || jsonb_build_object('doc_type', $1::text)",
        kind,
    )
    async with own["pool"].acquire() as conn, conn.transaction():
        assert not await auto_attach._same_type_on_profile(conn, own["client"], kind)
        assert (await own["attach"]())["skipped"] == "the_card_has_one"


async def test_the_number_of_a_relative_stops_an_identity_card_too(own):
    await own["sql"](
        """UPDATE document_routing_proposal SET routing = routing || '{"doc_type": "ktp"}'"""
    )
    await own["sql"]("UPDATE client_family_members SET passport_number = 'TEST54321'")
    assert (await own["attach"]())["skipped"] == "somebody_in_the_book_has_this_number"


async def test_the_other_name_of_the_number_is_locked_too(own):
    await own["sql"](
        """UPDATE intake_queue SET stage_output = replace(stage_output::text,
            '"passport_no"', '"passport_number"')::jsonb"""
    )
    async with own["pool"].acquire() as conn, conn.transaction():
        await client_enricher.acquire_strong_id_lock(conn, "passport", "TEST54321")
        assert (await own["attach"]())["skipped"] == "the_book_is_changing"
    assert (await own["attach"]())["committed"] is True
