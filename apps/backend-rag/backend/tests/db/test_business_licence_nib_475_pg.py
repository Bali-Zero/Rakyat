"""Migration 475 on a real Postgres: the NIB in the subject company's file answers the BPJS card's
licence key. Executed (not parsed) on top of the scratch world of the 473 tests: the map before and
after, the reads and the confirmation that use the new row, and the guarded rollback with its races.

The public tables are never written. Invented names only.
"""

from __future__ import annotations

import re

import asyncpg
import pytest

from backend.app.core.config import settings
from backend.services.crm.company_file_reuse import (
    company_confirmed_for_practice,
    company_slots_to_confirm,
    confirm_company_reuse,
    decline_company_reuse,
    reuse_read_with_company,
)
from backend.services.crm.practice_subject_company import clear_subject, set_subject
from backend.tests.db.test_company_file_reuse_473_pg import (
    MARK,
    MIGRATIONS,
    NIB,
    WHO,
    Race,
    W,
    _codes,
    build,
    company,
    confirm,
    groups,
    link,
    paper,
    rows,
    slot,
    slot_row,
)

FILE_475 = MIGRATIONS / "475_business_licence_from_company_nib.sql"
LICENCE = "business_licence_or_application_proof"
PERMIT = "business_permit_proof"
OURS = (LICENCE, "nib", "house")


def _halves() -> tuple[str, str]:
    forward, rollback = FILE_475.read_text(encoding="utf-8").split(MARK)
    return forward, rollback


def _statements(half: str) -> str:
    return "\n".join(line for line in half.splitlines() if not line.strip().startswith("--"))


async def card_row(conn, typ: int, key: str, order: int) -> None:
    await conn.execute(
        """INSERT INTO service_card_documents
           (practice_type_id, document_type, label, client_text, provider, reuse, source, sort_order)
           VALUES ($1, $2, 'Zz label', 'Zz text', 'client', 'client_file', 'official', $3)""",
        typ,
        key,
        order,
    )


async def licence_world(conn, w: W) -> int:
    """The card of ``w`` also asks the licence and the copies of the permits; the licence slot's id."""
    await card_row(conn, w.typ, LICENCE, 8)
    await card_row(conn, w.typ, PERMIT, 9)
    await slot(conn, w.p, PERMIT)
    return await slot(conn, w.p, LICENCE)


async def the_map(conn) -> set[tuple]:
    return {
        tuple(r)
        for r in await conn.fetch(
            "SELECT document_type, company_document_type, source FROM service_document_company_types"
        )
    }


async def offered(w: W) -> dict[str, list[int]]:
    return {
        g["document_type"]: [o["company_document_id"] for o in g["options"]]
        for g in await groups(w)
    }


# ----------------------------------------------------------------------------- the file and the map


def test_the_file_adds_one_row_and_its_rollback_removes_one() -> None:
    assert FILE_475.read_text(encoding="utf-8").startswith("-- depends: 473\n")
    forward, rollback = (_statements(half).upper() for half in _halves())
    assert len(re.findall(r"\bINSERT\b", forward)) == 1
    assert not re.search(r"\b(UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE)\b", forward)
    assert len(re.findall(r"\bDELETE\b", rollback)) == 1
    assert not re.search(r"\b(INSERT|UPDATE|DROP|ALTER|CREATE|TRUNCATE)\b", rollback)


@pytest.mark.asyncio
async def test_forward_adds_exactly_one_row_and_can_run_again(db_tx, monkeypatch) -> None:
    await build(db_tx, monkeypatch)
    before = await the_map(db_tx)
    assert len(before) == 6
    forward, _ = _halves()
    for _ in range(2):
        await db_tx.execute(forward)
        assert await the_map(db_tx) == before | {OURS}


# ----------------------------------------------------------------------------- the consumer


@pytest.mark.asyncio
async def test_the_licence_slot_offers_the_nib_only_after_475_and_confirm_records_it(
    db_tx, monkeypatch
) -> None:
    w = await build(db_tx, monkeypatch)
    licence = await licence_world(db_tx, w)
    assert await offered(w) == {NIB: [w.nib_a]}
    assert licence not in {r["slot_id"] for r in await company_slots_to_confirm(db_tx, None)}

    await db_tx.execute(_halves()[0])
    assert await offered(w) == {NIB: [w.nib_a], LICENCE: [w.nib_a]}
    read = await reuse_read_with_company(db_tx, w.p, None)
    assert read["available"] and read["proposals"] == [] and read["company_confirmed"] == []
    counted = [r["slot_id"] for r in await company_slots_to_confirm(db_tx, None)]
    assert counted.count(licence) == 1

    after = await confirm(w, w.nib_a, key=LICENCE)
    assert [(c["slot_id"], c["company_document_type"]) for c in after["company_confirmed"]] == [
        (licence, "nib")
    ]
    assert tuple(await slot_row(db_tx, licence)) == ("verified", None, None)
    (decision,) = await rows(db_tx)
    assert (decision["document_type"], decision["state"], decision["company_id"]) == (
        LICENCE,
        "confirmed",
        w.a,
    )
    assert decision["company_document_id"] == w.nib_a
    assert await offered(w) == {NIB: [w.nib_a]}


@pytest.mark.asyncio
async def test_a_company_with_no_typed_nib_is_offered_nothing(db_tx, monkeypatch) -> None:
    w = await build(db_tx, monkeypatch)
    licence = await licence_world(db_tx, w)
    await db_tx.execute(_halves()[0])
    await confirm(w, w.nib_a, key=LICENCE)
    b = await company(db_tx, "Zz Beta")
    await link(db_tx, b)
    for kind in ("npwp", "akta_pendirian", "izin_usaha"):
        await paper(db_tx, b, kind)
    await set_subject(db_tx, w.p, b, WHO)
    assert LICENCE not in await offered(w)
    assert await company_confirmed_for_practice(db_tx, w.p) == []
    assert (await slot_row(db_tx, licence))["status"] == "pending"


@pytest.mark.asyncio
async def test_an_unarmed_card_is_offered_nothing(db_tx, monkeypatch) -> None:
    w = await build(db_tx, monkeypatch)
    await licence_world(db_tx, w)
    await db_tx.execute(_halves()[0])
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "zz_another_type")
    assert await groups(w) == []
    assert await company_slots_to_confirm(db_tx, None) == []


# ----------------------------------------------------------------------------- the rollback


@pytest.mark.asyncio
async def test_rollback_removes_that_row_only_and_forward_restores_it(db_tx, monkeypatch) -> None:
    w = await build(db_tx, monkeypatch)
    await licence_world(db_tx, w)
    before = await the_map(db_tx)
    forward, rollback = _halves()
    await db_tx.execute(forward)
    other = (LICENCE, "izin_usaha", "house")
    await db_tx.execute("INSERT INTO service_document_company_types VALUES ($1, $2, $3)", *other)
    await db_tx.execute(rollback)
    assert await the_map(db_tx) == before | {other}
    assert await offered(w) == {NIB: [w.nib_a]}
    await db_tx.execute(forward)
    assert (await offered(w))[LICENCE] == [w.nib_a]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "used",
    [
        "confirmed",
        "declined",
        "withdrawn",
        "paper deleted",
        "practice cancelled",
        "practice completed",
        "slot deleted",
        "subject cleared",
    ],
)
async def test_rollback_is_refused_while_a_decision_exists(db_tx, monkeypatch, used) -> None:
    w = await build(db_tx, monkeypatch)
    licence = await licence_world(db_tx, w)
    forward, rollback = _halves()
    await db_tx.execute(forward)
    if used == "declined":
        await decline_company_reuse(db_tx, w.p, LICENCE, w.a, w.nib_a, None, WHO)
    else:
        await confirm(w, w.nib_a, key=LICENCE)
    if used == "withdrawn":
        b = await company(db_tx, "Zz Beta")
        await link(db_tx, b)
        await set_subject(db_tx, w.p, b, WHO)
        assert len(await rows(db_tx, "withdrawn")) == 1
    if used == "paper deleted":
        await db_tx.execute("DELETE FROM company_documents WHERE id = $1", w.nib_a)
        assert (await rows(db_tx))[0]["company_document_id"] is None
    if used.startswith("practice "):
        await db_tx.execute("UPDATE practices SET status = $2 WHERE id = $1", w.p, used.split()[1])
    if used == "slot deleted":
        # the statement of the staff route that deletes one slot of a practice
        await db_tx.execute(
            "DELETE FROM practice_required_documents WHERE id = $1 AND practice_id = $2",
            licence,
            w.p,
        )
        assert await slot_row(db_tx, licence) is None
    if used == "subject cleared":
        await clear_subject(db_tx, w.p)
        assert (
            await db_tx.fetchval(
                "SELECT count(*) FROM practice_subject_company WHERE practice_id = $1", w.p
            )
            == 0
        )
    with pytest.raises(asyncpg.RaiseError, match="preserve them before rolling back"):
        async with db_tx.transaction():
            await db_tx.execute(rollback)
    assert OURS in await the_map(db_tx)


@pytest.mark.asyncio
async def test_a_deleted_practice_takes_its_slots_with_its_decisions(db_tx, monkeypatch) -> None:
    w = await build(db_tx, monkeypatch)
    licence = await licence_world(db_tx, w)
    forward, rollback = _halves()
    await db_tx.execute(forward)
    await confirm(w, w.nib_a, key=LICENCE)
    await db_tx.execute("DELETE FROM practices WHERE id = $1", w.p)
    assert await slot_row(db_tx, licence) is None
    assert await rows(db_tx) == []
    await db_tx.execute(rollback)
    assert OURS not in await the_map(db_tx)


@pytest.mark.asyncio
async def test_rollback_ignores_the_decisions_on_other_keys(db_tx, monkeypatch) -> None:
    w = await build(db_tx, monkeypatch)
    await licence_world(db_tx, w)
    forward, rollback = _halves()
    await db_tx.execute(forward)
    await confirm(w, w.nib_a)
    await db_tx.execute(rollback)
    assert OURS not in await the_map(db_tx)
    assert [r["document_type"] for r in await rows(db_tx)] == [NIB]


# ----------------------------------------------------------------------------- the races (committed, two real connections)


async def _confirm_licence(conn, r: Race) -> dict:
    await conn.fetchval("SELECT id FROM practices WHERE id = $1 FOR UPDATE", r.w.p)
    return await confirm_company_reuse(conn, r.w.p, LICENCE, r.w.a, r.w.nib_a, None, WHO)


@pytest.mark.asyncio
async def test_race_an_open_confirm_makes_the_rollback_fail_at_once(monkeypatch) -> None:
    forward, rollback = _halves()
    async with Race(monkeypatch) as r:
        await licence_world(r.setup, r.w)
        await r.setup.execute(forward)
        deciding, undoing = await r.conn(), await r.conn()
        async with deciding.transaction():
            await _confirm_licence(deciding, r)
            with pytest.raises(asyncpg.LockNotAvailableError):
                async with undoing.transaction():
                    await undoing.execute(rollback, timeout=10)
        with pytest.raises(asyncpg.RaiseError, match="preserve them before rolling back"):
            async with undoing.transaction():
                await undoing.execute(rollback)
        assert OURS in await the_map(r.setup)


@pytest.mark.asyncio
async def test_race_the_rollback_takes_its_lock_before_it_reads_the_decisions(monkeypatch) -> None:
    """A committed decision would make the guard raise, and an open confirm refuses the lock: the
    error says which of the two the rollback met first."""
    forward, rollback = _halves()
    async with Race(monkeypatch) as r:
        await licence_world(r.setup, r.w)
        await r.setup.execute(forward)
        deciding, undoing = await r.conn(), await r.conn()
        async with deciding.transaction():
            await _confirm_licence(deciding, r)
        async with deciding.transaction():
            await confirm_company_reuse(deciding, r.w.p, NIB, r.w.a, r.w.nib_a, None, WHO)
            with pytest.raises(asyncpg.LockNotAvailableError):
                async with undoing.transaction():
                    await undoing.execute(rollback, timeout=10)


@pytest.mark.asyncio
async def test_race_a_confirm_that_meets_the_rollback_waits_and_is_refused(monkeypatch) -> None:
    forward, rollback = _halves()
    async with Race(monkeypatch) as r:
        licence = await licence_world(r.setup, r.w)
        await r.setup.execute(forward)

        async def job(conn):
            async with conn.transaction():
                return await _confirm_licence(conn, r)

        assert _codes(await r.run(rollback, job)) == ["proposal_changed"]
        assert await rows(r.setup) == []
        assert (await slot_row(r.setup, licence))["status"] == "pending"
        assert OURS not in await the_map(r.setup)
