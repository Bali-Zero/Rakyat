"""A permit whose holder's name is written in another order on the card.

Invented rows only, on the isolated test database.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from backend.services.intake import crm_delivery, crm_push, kitas_holder, routing, writer
from backend.tests.services.intake.test_intake_certain_permit import (  # noqa: F401
    BORN,
    _armed,
    _gate,
    _run,
    _waiting,
    card,
    client,
    pool,
)

pytestmark = pytest.mark.asyncio

ON_CARD = "Example Zélie-Ann Holder"
ON_PERMIT = "HOLDER ZELIE ANN MIDDLE EXAMPLE"
SAME_WORDS = "HOLDER ZELIE ANN EXAMPLE"


@pytest.fixture
async def kita(pool, card, monkeypatch):  # noqa: F811
    """Kita as it is: one holder of the number, and the name letter by letter."""
    await _run(pool, "UPDATE clients SET full_name = $2 WHERE id = $1", card["id"], ON_CARD)
    asked: list[str] = []

    async def answer(name, passport, **_):
        asked.append(name)
        if passport != card["passport"]:
            return {"state": "not_found"}
        same = kitas_holder.name_key(name) == kitas_holder.name_key(ON_CARD)
        return card["holder"] if same else {"state": "name_conflict"}

    monkeypatch.setattr(crm_push, "lookup_kitas_holder", answer)
    return asked


def _read(card, name=ON_PERMIT, **more) -> dict:  # noqa: F811
    fields = {"name": name, "passport_no": card["passport"], "dob": BORN} | more
    return {key: {"value": value} for key, value in fields.items()}


@pytest.mark.parametrize("more", [{}, {"name": SAME_WORDS, "dob": None}])
async def test_the_router_finds_the_card(pool, card, kita, more):  # noqa: F811
    found = await routing.resolve_entity(_read(card, **more), "itk", pool)
    assert (found["decision"], found["candidates"][0]["id"]) == ("AUTO_ATTACH", card["id"])
    assert found["reason"]["kita_holder"] == card["holder"]
    assert kita == [more.get("name", ON_PERMIT), ON_CARD]


async def test_a_card_without_a_birth_date_needs_the_same_words(pool, card, kita):  # noqa: F811
    await _run(pool, "UPDATE clients SET date_of_birth = NULL WHERE id = $1", card["id"])
    for name, decision in (
        (SAME_WORDS, "AUTO_ATTACH"),
        (ON_PERMIT, "AMBIGUOUS"),
        (f"{SAME_WORDS} M", "AMBIGUOUS"),
        (f"{SAME_WORDS} ANN", "AMBIGUOUS"),
    ):
        found = await routing.resolve_entity(_read(card, name), "itk", pool)
        assert found["decision"] == decision


@pytest.mark.parametrize(
    "more",
    [
        {"dob": "1961-01-02"},
        {"dob": "2 January"},
        {"dob": None},
        {"name": "OTHER EXAMPLE"},
        {"name": "HOLDER"},
        {"name": "EXAMPEL ZELIE ANN HOLDER"},
    ],
)
async def test_two_people_are_not_one(pool, card, kita, more):  # noqa: F811
    found = await routing.resolve_entity(_read(card, **more), "itk", pool)
    assert found["decision"] == "AMBIGUOUS"
    assert found["reason"]["kita_holder"] == {"state": "name_conflict"}
    assert len(kita) == 1


async def test_a_number_on_two_local_cards_is_for_a_person(pool, card, kita):  # noqa: F811
    twin = await _run(
        pool,
        "INSERT INTO clients (full_name, passport_number) VALUES ($1, $2) RETURNING id",
        ON_CARD,
        card["passport"],
    )
    try:
        found = await routing.resolve_entity(_read(card), "itk", pool)
        assert found["decision"] == "AMBIGUOUS" and len(kita) == 1
    finally:
        await _run(pool, "DELETE FROM clients WHERE id = $1", twin)


async def test_an_old_spelling_in_the_local_book_settles_nothing(pool, card, kita):  # noqa: F811
    await _run(pool, "UPDATE clients SET full_name = 'Ann Holder' WHERE id = $1", card["id"])
    found = await routing.resolve_entity(_read(card), "itk", pool)
    assert found["decision"] == "AMBIGUOUS"
    assert found["reason"]["kita_holder"] == {"state": "name_conflict"}


async def test_a_number_read_wrong_does_not_bind_who_corrects_it(pool, card, monkeypatch):  # noqa: F811
    """The number that was read is on another card with the same words: a person chose this one."""
    other = await _run(
        pool,
        "INSERT INTO clients (full_name, passport_number, date_of_birth) VALUES ($1, 'T7654321',"
        " (SELECT date_of_birth FROM clients WHERE id = $2)) RETURNING id",
        ON_CARD,
        card["id"],
    )

    async def answer(name, passport, **_):
        if passport == card["passport"]:
            return card["holder"]
        return (
            {"state": "exact", "id": 8, "uuid": "x"}
            if name == ON_CARD
            else {"state": "name_conflict"}
        )

    monkeypatch.setattr(crm_push, "lookup_kitas_holder", answer)
    plan = SimpleNamespace(
        doc_type="itk",
        client_id=card["id"],
        committed_by="tester",
        original_fields=_read(card, passport_no="T7654321"),
        payload={"extracted_fields": _read(card)},
    )
    try:
        async with pool.acquire() as conn, conn.transaction():
            assert await writer._check_kitas_review_target(plan, conn) is None
    finally:
        await _run(pool, "DELETE FROM clients WHERE id = $1", other)
    assert plan.payload["kita_holder"] == card["holder"]


async def test_the_gate_files_it_and_the_delivery_asks_in_the_same_way(
    pool,  # noqa: F811
    card,  # noqa: F811
    kita,
    monkeypatch,
):
    proposal = await _waiting(pool, card, name=ON_PERMIT)
    assert await _gate(pool, monkeypatch, proposal) == "filed"
    plan = json.loads(
        await _run(
            pool,
            "SELECT plan FROM intake_commit_audit WHERE proposal_id = $1 AND outcome = 'committed'",
            proposal,
        )
    )
    assert plan["payload"]["kita_holder"] == card["holder"]

    push = AsyncMock(return_value=crm_push.CrmPushResult(ok=True, status="pushed"))
    monkeypatch.setattr(crm_push, "push_committed_document", push)
    for name, status in ((ON_PERMIT, "pushed"), ("OTHER EXAMPLE", "identity_unresolved")):
        payload = plan["payload"] | {"extracted_fields": _read(card, name)}
        said = await crm_delivery._resolve_and_push_locked(
            pool=pool,
            plan=SimpleNamespace(
                client_id=card["id"], practice_id=None, idempotency_key="k", pipeline_version="v2"
            ),
            payload=payload,
            queue_id=0,
            blob_path="/tmp/synthetic.pdf",
            mime_type="application/pdf",
            bearer_token=None,
            crm_write_key="not-a-secret",
        )
        assert said.status == status
    assert push.await_args.kwargs["confirmed_kita_client_id"] == card["holder"]["id"]
