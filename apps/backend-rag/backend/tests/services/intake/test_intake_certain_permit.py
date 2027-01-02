"""An original permit PDF of the card's holder: the two walls it may pass, and what still waits.

Invented rows only, on the isolated test database.
"""

from __future__ import annotations

import json
import uuid
from datetime import date
from typing import Any

import pytest

from backend.services.intake import auto_attach, client_enricher, crm_push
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

    async def unknown_to_kita(*_, **__):
        return {"state": "not_found"}

    monkeypatch.setattr(crm_push, "lookup_kitas_holder", unknown_to_kita)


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


async def _on_card(pool, client, expiry: str | None, kind: str = "itk") -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO documents (client_id, document_type, file_name, expiry_date)"
            " VALUES ($1, $2, 'x', $3)",
            client["id"],
            kind,
            expiry and date.fromisoformat(expiry),
        )


async def _waiting(
    pool,
    client,
    *,
    sender: str | None = None,
    model: str = "permit_pdf",
    content: bytes | None = None,
    **read: str | None,
) -> int:
    """A waiting stay permit of the client, as the strict readers leave it."""
    result, status, _ = await _route_full(pool, client, "intake-v1", content or _pdf())
    assert status == "review_pending"
    fields = {
        "name": client["name"],
        "passport_no": client["passport"],
        "expiry": ENDS,
        "dob": BORN,
    }
    stage_output = {
        "extract": {
            "doc_type": "itk",
            "extraction_model": model,
            "fields": {k: {"value": v} for k, v in (fields | read).items()},
        }
    }
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE intake_queue q SET stage_output = $2::jsonb, sender_phone = $3"
            " FROM document_routing_proposal p WHERE p.queue_id = q.id AND p.id = $1",
            result["proposal_id"],
            json.dumps(stage_output),
            sender,
        )
        await conn.execute(
            """UPDATE document_routing_proposal
                  SET routing = routing || '{"doc_type": "itk"}'::jsonb WHERE id = $1""",
            result["proposal_id"],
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
async def test_a_permit_sent_by_another_client_is_filed(pool, client, others, monkeypatch):
    sender = _phone()
    await others("ADA EXAMPLE", sender)
    proposal_id = await _waiting(pool, client, sender=sender)
    assert await _gate(pool, monkeypatch, proposal_id) == "filed"


@pytest.mark.parametrize(
    "doubt",
    [
        {"model": "qwen"},
        {"passport_no": "TEST12345"},
        {"passport_no": None},
        {"dob": "1990-01-03"},
    ],
)
async def test_without_a_certain_holder_the_other_phone_still_stops(
    pool, client, others, monkeypatch, doubt
):
    sender = _phone()
    await others("ADA EXAMPLE", sender)
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE clients SET date_of_birth = $2 WHERE id = $1",
            client["id"],
            date.fromisoformat(BORN),
        )
    proposal_id = await _waiting(pool, client, sender=sender, **doubt)
    assert "phone resolves" in await _gate(pool, monkeypatch, proposal_id)


@pytest.mark.parametrize("senders", ["own card", "two cards", "the whole name", "one name of it"])
async def test_these_phones_stay_with_a_person(pool, client, others, monkeypatch, senders):
    sender = _phone()
    if senders == "own card":
        async with pool.acquire() as conn:
            await conn.execute(
                "UPDATE clients SET phone_normalized = $2 WHERE id = $1", client["id"], sender
            )
    elif senders == "two cards":
        await others("ADA EXAMPLE", sender)
        await others("BOB SAMPLE", sender)
    elif senders == "the whole name":
        await others(client["name"].upper(), sender)
    else:
        await others(client["name"].split("-")[0], sender)
    proposal_id = await _waiting(pool, client, sender=sender)
    assert "phone resolves" in await _gate(pool, monkeypatch, proposal_id)


async def test_a_sender_with_the_same_passport_number_stays_with_a_person(
    pool, client, others, monkeypatch
):
    sender = _phone()
    proposal_id = await _waiting(pool, client, sender=sender)
    await others("ADA EXAMPLE", sender, client["passport"])
    assert "ownership changed" in await _gate(pool, monkeypatch, proposal_id)


async def test_the_name_rule_holds_for_another_senders_permit(pool, client, others, monkeypatch):
    sender = _phone()
    await others("ADA EXAMPLE", sender)
    proposal_id = await _waiting(pool, client, sender=sender, name="BOB SAMPLE")
    assert "name not concordant" in await _gate(pool, monkeypatch, proposal_id)


async def test_no_number_on_either_side_proves_nothing(pool, client):
    async with pool.acquire() as conn:
        await conn.execute("UPDATE clients SET passport_number = NULL WHERE id = $1", client["id"])
        page = {"extract": {"extraction_model": "permit_pdf", "fields": {}}}
        assert await auto_attach._certain_permit(conn, client["id"], page) is False


# --------------------------------------------------------------------------- #
# A permit of the type on the card
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("on_card", "read", "said"),
    [
        ([EARLIER], {}, "filed"),
        ([LATER, EARLIER], {}, "filed"),  # an older one, sent late: history
        ([EARLIER, ENDS], {}, "same_type_on_profile"),
        ([EARLIER, None], {}, "same_type_on_profile"),
        ([EARLIER], {"expiry": None}, "same_type_on_profile"),
        ([EARLIER], {"model": "qwen"}, "same_type_on_profile"),
        ([EARLIER], {"passport_no": "TEST12345"}, "same_type_on_profile"),
    ],
)
async def test_another_permit_is_filed_only_when_provably_another(
    pool, client, monkeypatch, on_card, read, said
):
    for expiry in on_card:
        await _on_card(pool, client, expiry)
    proposal_id = await _waiting(pool, client, **read)
    assert await _gate(pool, monkeypatch, proposal_id) == said


@pytest.mark.parametrize(("ends", "said"), [(EARLIER, "same_type_on_profile"), (LATER, "filed")])
async def test_a_row_the_intake_filed_ends_when_its_proposal_says(
    pool, client, monkeypatch, ends, said
):
    first = await _waiting(pool, client, expiry=EARLIER)
    await _file_on_profile(pool, client, first, "itk")
    proposal_id = await _waiting(pool, client, expiry=ends)
    assert await _gate(pool, monkeypatch, proposal_id) == said


@pytest.mark.parametrize("filed_as", ["itk", "kitas"])
async def test_the_same_bytes_are_not_filed_twice(pool, client, monkeypatch, filed_as):
    content = _pdf()
    first = await _waiting(pool, client, content=content)
    await _file_on_profile(pool, client, first, filed_as)
    async with pool.acquire() as conn:  # a date corrected by hand is not another file
        await conn.execute(
            "UPDATE documents SET expiry_date = $2 WHERE client_id = $1",
            client["id"],
            date.fromisoformat(EARLIER),
        )
    await _on_card(pool, client, EARLIER)
    proposal_id = await _waiting(pool, client, content=content)
    assert await _gate(pool, monkeypatch, proposal_id) == "same_type_on_profile"


async def test_only_a_stay_permit_can_be_another_one(pool, client):
    await _on_card(pool, client, EARLIER, "visa")
    proposal_id = await _waiting(pool, client)
    async with pool.acquire() as conn, conn.transaction():
        row = await conn.fetchrow(
            "SELECT q.id AS queue_id, q.stage_output FROM intake_queue q"
            " JOIN document_routing_proposal p ON p.queue_id = q.id WHERE p.id = $1",
            proposal_id,
        )
        assert await auto_attach._same_type_on_profile(conn, client["id"], "visa", row) is True


async def test_a_permit_being_filed_still_makes_the_next_wait(pool, client):
    proposal_id = await _waiting(pool, client)
    async with pool.acquire() as first, pool.acquire() as second:
        row = await first.fetchrow(
            "SELECT q.id AS queue_id, q.stage_output FROM intake_queue q"
            " JOIN document_routing_proposal p ON p.queue_id = q.id WHERE p.id = $1",
            proposal_id,
        )
        async with first.transaction(), second.transaction():
            ask = auto_attach._same_type_on_profile
            assert await ask(first, client["id"], "itk", row) is False
            assert await ask(second, client["id"], "itk", row) is True


async def test_the_phone_gate_still_leaves_a_second_permit_to_a_person(pool, client, monkeypatch):
    sender = _phone()
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE clients SET phone_normalized = $2 WHERE id = $1", client["id"], sender
        )
    await _on_card(pool, client, EARLIER)
    proposal_id = await _waiting(pool, client, sender=sender)
    assert await _gate(pool, monkeypatch, proposal_id, sender) == "same_type_on_profile"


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
