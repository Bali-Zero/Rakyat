"""An original permit PDF of the card's holder: the two walls it may pass, and what still waits.

Invented rows only, on the isolated test database.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import date
from typing import Any

import pytest

from backend.services.intake import auto_attach, client_enricher, crm_push, routing
from backend.tests.services.intake.test_client_enricher_name import FakeConn
from backend.tests.services.intake.test_intake_recovery_v1_dedup_wall import (  # noqa: F401
    _file_on_profile,
    _pdf,
    _route_full,
    client,
    pool,
)

pytestmark = pytest.mark.asyncio

ENDS, EARLIER, LATER = "2031-05-06", "2031-03-06", "2031-07-06"
BORN = "1990-01-02"


@pytest.fixture(autouse=True)
def _armed(monkeypatch):
    monkeypatch.setenv("INTAKE_DEDUP_WALL_ENABLED", "0")
    for name in ("WRITER", "AUTO_ATTACH", "NAMEID_AUTO_ATTACH", "DIRECT_PHONE_AUTO_ATTACH"):
        monkeypatch.delenv(f"INTAKE_{name}_ENABLED", raising=False)
    monkeypatch.setenv("INTAKE_CRM_PUSH_ENABLED", "0")


def _number() -> str:
    return "T" + str(uuid.uuid4().int)[:7]


@pytest.fixture
async def card(pool, client, monkeypatch):
    """The client with a number a passport can have, and the one Kita answers for it."""
    client["passport"] = _number()
    client["holder"] = {"state": "exact", "id": 7, "uuid": str(uuid.uuid4())}
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE clients SET passport_number = $2, uuid = $3::uuid, date_of_birth = $4"
            " WHERE id = $1",
            client["id"],
            client["passport"],
            client["holder"]["uuid"],
            date.fromisoformat(BORN),
        )

    async def kita(*_, **__):
        return client["holder"]

    monkeypatch.setattr(crm_push, "lookup_kitas_holder", kita)
    return client


@pytest.fixture
async def others(pool):
    """Other cards: ``others(name, phone, passport)``."""
    ids: list[int] = []

    async def make(name: str, phone: str, passport: str | None = None) -> int:
        async with pool.acquire() as conn:
            ids.append(
                await conn.fetchval(
                    "INSERT INTO clients (full_name, phone_normalized, passport_number)"
                    " VALUES ($1, $2, $3) RETURNING id",
                    name,
                    phone,
                    passport,
                )
            )
        return ids[-1]

    yield make
    async with pool.acquire() as conn:
        await conn.execute("DELETE FROM clients WHERE id = ANY($1::int[])", ids)


def _phone() -> str:
    return "999" + str(uuid.uuid4().int)[:10]


async def _run(pool, sql: str, *args: Any) -> Any:
    async with pool.acquire() as conn:
        return await conn.fetchval(sql, *args)


async def _own_phone(pool, card) -> str:
    sender = _phone()
    await _run(pool, "UPDATE clients SET phone_normalized = $2 WHERE id = $1", card["id"], sender)
    return sender


async def _on_card(
    pool, card, expiry: str | None, kind: str = "itk", md5: str | None = None
) -> None:
    await _run(
        pool,
        "INSERT INTO documents (client_id, document_type, file_name, expiry_date, content_hash)"
        " VALUES ($1, $2, 'x', $3, $4)",
        card["id"],
        kind,
        expiry and date.fromisoformat(expiry),
        md5,
    )


async def _waiting(
    pool,
    card,
    *,
    sender: str | None = None,
    model: str = "permit_pdf",
    kind: str = "itk",
    content: bytes | None = None,
    **read: str | None,
) -> int:
    """A waiting stay permit of the client, as the strict readers leave it."""
    result, status, _ = await _route_full(pool, card, "intake-v1", content or _pdf())
    assert status == "review_pending"
    fields = {"name": card["name"], "passport_no": card["passport"], "expiry": ENDS, "dob": BORN}
    fields[f"{kind}_no"] = "TEST67890"
    stage_output = {
        "extract": {
            "doc_type": kind,
            "extraction_model": model,
            "fields": {k: {"value": v} for k, v in (fields | read).items()},
        }
    }
    await _run(
        pool,
        "UPDATE intake_queue q SET stage_output = $2::jsonb, sender_phone = $3"
        " FROM document_routing_proposal p WHERE p.queue_id = q.id AND p.id = $1",
        result["proposal_id"],
        json.dumps(stage_output),
        sender,
    )
    await _run(
        pool,
        "UPDATE document_routing_proposal SET routing = routing || $2::jsonb,"
        " entity_resolution = jsonb_set(entity_resolution, '{reason,kita_holder}', $3::jsonb)"
        " WHERE id = $1",
        result["proposal_id"],
        json.dumps({"doc_type": kind}),
        json.dumps(card["holder"]),
    )
    return result["proposal_id"]


async def _gate(pool, monkeypatch, proposal_id: int, sender: str | None = None) -> str:
    for name in ("WRITER", "AUTO_ATTACH", "NAMEID_AUTO_ATTACH"):
        monkeypatch.setenv(f"INTAKE_{name}_ENABLED", "true")
    if sender is None:
        said = await auto_attach.try_nameid_auto_attach({"id": proposal_id}, pool)
    else:
        said = await auto_attach.try_auto_attach({"id": proposal_id}, pool, sender_phone=sender)
    return "filed" if said["committed"] else said.get("reason") or said["skipped"]


# --------------------------------------------------------------------------- #
# The phone of another client
# --------------------------------------------------------------------------- #
async def test_a_permit_sent_by_another_client_is_filed(pool, card, others, monkeypatch):
    sender = _phone()
    await others("ADA EXAMPLE", sender)
    proposal_id = await _waiting(pool, card, sender=sender, kind="kitas")
    assert await _gate(pool, monkeypatch, proposal_id) == "filed"


@pytest.mark.parametrize(
    "doubt",
    [
        "a model read it",
        "another number",
        "no number",
        "another birth date",
        "not the first document",
        "routed as another type",
        "not a stay permit",
        "fields in the routing",
        "kita does not know one holder",
        "a number of two cards",
        "a number nobody verified",
        "a placeholder number",
        "a file that cannot be read",
    ],
)
async def test_without_a_certain_holder_the_other_phone_still_stops(
    pool, card, others, monkeypatch, doubt
):
    sender = _phone()
    await others("ADA EXAMPLE", sender)
    read: dict[str, Any] = {
        "a model read it": {"model": "qwen"},
        "another number": {"passport_no": "TEST12345"},
        "no number": {"passport_no": None},
        "another birth date": {"dob": "1990-01-03"},
        "not a stay permit": {"kind": "visa"},
    }.get(doubt, {})
    if doubt == "a placeholder number":
        card["passport"] = "X0000000"
        await _run(
            pool,
            "UPDATE clients SET passport_number = $2 WHERE id = $1",
            card["id"],
            card["passport"],
        )
    proposal_id = await _waiting(pool, card, sender=sender, **read)
    routing = "UPDATE document_routing_proposal SET routing = routing || $2::jsonb WHERE id = $1"
    if doubt == "not the first document":
        await _run(
            pool, "UPDATE document_routing_proposal SET doc_index = 1 WHERE id = $1", proposal_id
        )
    elif doubt == "routed as another type":
        await _run(pool, routing, proposal_id, '{"doc_type": "kitas"}')
    elif doubt == "fields in the routing":
        await _run(pool, routing, proposal_id, '{"fields": {"kitas_no": "TEST11111"}}')
    elif doubt == "kita does not know one holder":
        await _run(
            pool,
            "UPDATE document_routing_proposal SET entity_resolution = jsonb_set("
            """entity_resolution, '{reason,kita_holder}', '{"state": "not_found"}') WHERE id = $1""",
            proposal_id,
        )
    elif doubt == "a number of two cards":
        await others("BOB SAMPLE", _phone(), card["passport"])
    elif doubt == "a number nobody verified":
        await _run(
            pool,
            "UPDATE clients SET custom_fields = $2::jsonb WHERE id = $1",
            card["id"],
            '{"identity_backfill": {"passport_number": {"verified": false}}}',
        )
    elif doubt == "a file that cannot be read":
        await _run(
            pool,
            "UPDATE intake_queue q SET blob_path = q.blob_path || '.gone'"
            " FROM document_routing_proposal p WHERE p.queue_id = q.id AND p.id = $1",
            proposal_id,
        )
    assert "phone resolves" in await _gate(pool, monkeypatch, proposal_id)


@pytest.mark.parametrize("column", [True, False])
async def test_a_book_without_the_file_hash_proves_nothing(pool, card, column):
    proposal_id = await _waiting(pool, card)
    async with pool.acquire() as conn, conn.transaction():
        row = await conn.fetchrow(
            "SELECT p.doc_index, p.routing, p.entity_resolution, q.stage_output, q.blob_path,"
            " q.blob_hash FROM intake_queue q JOIN document_routing_proposal p"
            " ON p.queue_id = q.id WHERE p.id = $1",
            proposal_id,
        )

        class Book:
            fetch, fetchrow = conn.fetch, conn.fetchrow

            async def fetchval(self, query: str, *args: Any) -> Any:
                if "content_hash" in query and not column:
                    return None
                return await conn.fetchval(query, *args)

        said = await auto_attach._certain_permit(
            Book(),
            card["id"],
            row,
            json.loads(row["routing"]),
            json.loads(row["entity_resolution"]),
        )
    assert (said is not None) is column


@pytest.mark.parametrize("senders", ["own card", "two cards", "the whole name", "one name of it"])
async def test_these_phones_stay_with_a_person(pool, card, others, monkeypatch, senders):
    sender = _phone()
    if senders == "own card":
        sender = await _own_phone(pool, card)
    elif senders == "two cards":
        await others("ADA EXAMPLE", sender)
        await others("BOB SAMPLE", sender)
    elif senders == "the whole name":
        await others(card["name"].upper(), sender)
    else:
        await others(card["name"].split("-")[0], sender)
    proposal_id = await _waiting(pool, card, sender=sender)
    assert "phone resolves" in await _gate(pool, monkeypatch, proposal_id)


async def test_the_name_rule_holds_for_another_senders_permit(pool, card, others, monkeypatch):
    sender = _phone()
    await others("ADA EXAMPLE", sender)
    proposal_id = await _waiting(pool, card, sender=sender, name="BOB SAMPLE")
    assert "name not concordant" in await _gate(pool, monkeypatch, proposal_id)


# --------------------------------------------------------------------------- #
# The card's papers
# --------------------------------------------------------------------------- #
WAITS = "same_type_on_profile"


async def test_a_number_with_one_kind_of_digit_is_a_number(pool, card, monkeypatch):
    card["passport"] = "NXRTAB5"
    await _run(
        pool, "UPDATE clients SET passport_number = $2 WHERE id = $1", card["id"], card["passport"]
    )
    await _on_card(pool, card, EARLIER)
    proposal_id = await _waiting(pool, card)
    assert await _gate(pool, monkeypatch, proposal_id) == "filed"


@pytest.mark.parametrize(
    ("on_card", "read", "said"),
    [
        ([("itk", EARLIER)], {}, "filed"),
        ([("itk", LATER), ("itk", EARLIER)], {}, "filed"),  # an older one, sent late: history
        ([("itk", EARLIER), ("itk", ENDS)], {}, WAITS),
        ([("itk", EARLIER), ("itk", None)], {}, WAITS),
        ([("itk", EARLIER)], {"expiry": None}, WAITS),
        ([("itk", EARLIER)], {"model": "qwen"}, WAITS),
        ([("itk 60 days (arrival)", None)], {}, WAITS),
        ([("stay permit (itk)", EARLIER)], {}, "filed"),
        ([("relative:itas", None)], {"kind": "kitas"}, WAITS),
        ([("kitap 5 years", None)], {"kind": "itap"}, WAITS),
        ([("itkx", None), ("kitas", None)], {}, "filed"),  # neither names the family
        ([("visa", ENDS)], {}, WAITS),  # this paper under another label
        ([("passport", ENDS)], {}, "filed"),
        ([], {"expiry": None}, "filed"),
    ],
)
async def test_what_the_card_has_and_this_permit(pool, card, monkeypatch, on_card, read, said):
    for kind, expiry in on_card:
        await _on_card(pool, card, expiry, kind)
    proposal_id = await _waiting(pool, card, **read)
    assert await _gate(pool, monkeypatch, proposal_id) == said


@pytest.mark.parametrize("kind", [None, "kitas", "kitas 1 year"])
async def test_a_certain_permit_writes_nothing_on_the_card(pool, card, monkeypatch, kind):
    if kind:
        await _on_card(pool, card, EARLIER, kind)
    proposal_id = await _waiting(pool, card, kind="kitas")
    before = await _run(pool, "SELECT to_jsonb(c)::text FROM clients c WHERE id = $1", card["id"])
    assert await _gate(pool, monkeypatch, proposal_id) == "filed"
    after = await _run(pool, "SELECT to_jsonb(c)::text FROM clients c WHERE id = $1", card["id"])
    assert after == before


@pytest.mark.parametrize(
    ("reader", "echoed", "ends", "said"),
    [
        ("permit_pdf", False, LATER, "filed"),
        ("permit_pdf", False, EARLIER, WAITS),
        ("qwen", False, LATER, WAITS),
        ("qwen", True, LATER, "filed"),
        ("routing fields", False, LATER, WAITS),
    ],
)
async def test_the_day_of_a_row_the_intake_filed(
    pool, card, monkeypatch, reader, echoed, ends, said
):
    model = "qwen" if reader == "qwen" else "permit_pdf"
    first = await _waiting(pool, card, model=model, expiry=EARLIER)
    await _file_on_profile(pool, card, first, "itk")
    if reader == "routing fields":
        await _run(
            pool,
            "UPDATE document_routing_proposal SET routing = routing || $2::jsonb WHERE id = $1",
            first,
            json.dumps({"fields": {"expiry": EARLIER}}),
        )
    if echoed:
        await _on_card(pool, card, EARLIER)
    proposal_id = await _waiting(pool, card, expiry=ends)
    assert await _gate(pool, monkeypatch, proposal_id) == said


@pytest.mark.parametrize("filed_as", ["itk", "kitas", "visa"])
async def test_a_file_the_intake_filed_is_not_filed_twice(pool, card, monkeypatch, filed_as):
    content = _pdf()
    first = await _waiting(pool, card, content=content, expiry=EARLIER)
    await _file_on_profile(pool, card, first, filed_as)
    proposal_id = await _waiting(pool, card, content=content)
    assert await _gate(pool, monkeypatch, proposal_id) == WAITS


async def test_a_file_kita_holds_is_not_filed_again(pool, card, monkeypatch):
    content = _pdf()
    await _on_card(pool, card, None, "visa", hashlib.md5(content).hexdigest())
    proposal_id = await _waiting(pool, card, content=content)
    assert await _gate(pool, monkeypatch, proposal_id) == WAITS


async def test_a_permit_being_filed_still_makes_the_next_wait(pool, card):
    permit = {"md5": "x", "blob_hash": "x", "ends": None, "family": "itk"}
    async with pool.acquire() as first, pool.acquire() as second:
        async with first.transaction(), second.transaction():
            ask = auto_attach._same_type_on_profile
            assert await ask(first, card["id"], "itk", permit) is False
            assert await ask(second, card["id"], "itk", permit) is True


async def test_the_phone_gate_still_leaves_a_second_permit_to_a_person(pool, card, monkeypatch):
    sender = await _own_phone(pool, card)
    await _on_card(pool, card, EARLIER)
    proposal_id = await _waiting(pool, card, sender=sender)
    assert await _gate(pool, monkeypatch, proposal_id, sender) == WAITS


# --------------------------------------------------------------------------- #
# An older permit does not change the card
# --------------------------------------------------------------------------- #
class _CardWithAPermit(FakeConn):
    async def fetchrow(self, _query: str, *args: Any) -> dict[str, Any]:
        return {
            "full_name": "ADA EXAMPLE",
            "kitas_number": "TEST12345",
            "kitas_expiry_date": date(2031, 7, 6),
        }


@pytest.mark.parametrize("doc_type", ["itk", "kitas", "itap"])
async def test_an_earlier_permit_leaves_the_card_as_it_is(doc_type):
    conn = _CardWithAPermit("ADA EXAMPLE")
    read = {doc_type + "_no": "TEST67890", "name": "ADA EXAMPLE", "expiry": EARLIER}
    written = await client_enricher.enrich_client_from_extracted_fields(conn, 123, doc_type, read)
    assert not {"kitas_number", "kitas_expiry_date"} & set(written)
    assert conn.execute_calls == []


# --------------------------------------------------------------------------- #
# The case, and a person's no
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(("model", "keeps_the_case"), [("permit_pdf", False), ("qwen", True)])
async def test_a_certain_permit_goes_on_the_card_with_no_case(
    pool, card, monkeypatch, model, keeps_the_case
):
    proposal_id = await _waiting(pool, card, model=model)
    async with pool.acquire() as conn:
        case = await conn.fetchval(
            "INSERT INTO practices (client_id, practice_type_code, title, status)"
            " VALUES ($1, 'synthetic', 'synthetic', 'on_process') RETURNING id",
            card["id"],
        )
        await conn.execute(
            "UPDATE document_routing_proposal SET routing = routing || $2::jsonb WHERE id = $1",
            proposal_id,
            json.dumps({"practice_id": case}),
        )
    try:
        assert await _gate(pool, monkeypatch, proposal_id) == "filed"
        filed = "SELECT practice_id FROM documents WHERE intake_proposal_id = $1"
        assert await _run(pool, filed, proposal_id) == (case if keeps_the_case else None)
    finally:
        await _run(pool, "UPDATE documents SET practice_id = NULL WHERE practice_id = $1", case)
        await _run(pool, "DELETE FROM practices WHERE id = $1", case)


@pytest.mark.parametrize(
    ("decided", "said"),
    [
        (None, None),
        (
            "INSERT INTO intake_commit_audit (proposal_id, queue_id, dry_run, outcome,"
            " idempotency_key, committed_by, plan) SELECT id, queue_id, false, 'rolled_back',"
            " gen_random_uuid()::text, 'x', '{}' FROM document_routing_proposal WHERE id = $1",
            "a_person_decided",
        ),
        (
            "INSERT INTO document_routing_proposal (queue_id, doc_index, pipeline_version,"
            " routing_key, entity_resolution, routing, commit_gate, status) SELECT queue_id, 1,"
            " 'intake-v1', gen_random_uuid()::text, '{}', '{}', '{}', 'rejected'"
            " FROM document_routing_proposal WHERE id = $1",
            "a_person_decided",
        ),
    ],
)
async def test_no_gate_files_what_a_person_refused(pool, card, monkeypatch, decided, said):
    proposal_id = await _waiting(pool, card)
    for name in ("WRITER", "AUTO_ATTACH", "NAMEID_AUTO_ATTACH"):
        monkeypatch.setenv(f"INTAKE_{name}_ENABLED", "true")
    if decided:
        await _run(pool, decided, proposal_id)
    verdict = await routing._try_auto_attach_after_route(
        proposal_id=proposal_id,
        proposal={"routing": {"doc_type": "itk"}, "entity_resolution": {"decision": "AUTO_ATTACH"}},
        pool=pool,
        sender_phone=None,
        source_context=None,
        effective_status="review_pending",
    )
    assert (verdict.get("skipped"), bool(verdict.get("committed"))) == (said, said is None)
