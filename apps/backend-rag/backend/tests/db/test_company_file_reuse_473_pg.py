"""Company-file reuse (migration 473) on a real Postgres: the migration executed, the read, confirm,
decline, the withdrawal on a change of subject, and the races of confirm against the subject write.

Everything the code touches lives in a scratch schema first on the search path: the practices, their
types, slots, documents, companies, links and company papers are scratch tables with only the columns
the code reads, and migrations 396, 424, 428, 454 and 473 are executed forward in it. The public
tables are never written. Most cases run in the rolled-back transaction of ``db_tx``; the races need
committed rows and two real connections, so each builds its own schema and drops it. Invented names only.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
from datetime import timedelta
from pathlib import Path

import asyncpg
import pytest

from backend.app.core.config import settings
from backend.services.crm import practice_subject_company as subject_module
from backend.services.crm.company_file_reuse import (
    OPTIONS_CAP,
    company_confirmed_for_practice,
    company_proposals_for_practice,
    company_slots_to_confirm,
    confirm_company_reuse,
    decline_company_reuse,
    reuse_read_with_company,
    reuse_to_confirm_with_company,
)
from backend.services.crm.document_reuse import DocumentReuseRefused, reuse_proposals_for_practice
from backend.services.crm.practice_subject_company import clear_subject, set_subject

MIGRATIONS = Path(__file__).resolve().parents[2] / "db/migrations_v2"
FILE_473 = MIGRATIONS / "473_company_document_reuse.sql"
MARK = "-- === ROLLBACK ==="
SCHEMA = "zz_company_reuse_473"
WHO = "staff@example.test"
CODE = "zz_reuse_473_type"
NIB, DEED = "company_nib", "company_deed"
CLIENT = 41
DDL = """
CREATE TABLE practice_types (id serial PRIMARY KEY, code text, name text);
CREATE TABLE client_family_members (id serial PRIMARY KEY, client_id integer, full_name text);
CREATE TABLE clients (id integer PRIMARY KEY, full_name text, deleted_at timestamptz);
INSERT INTO clients (id, full_name) VALUES (41, 'Zz Client');
CREATE TABLE companies (id serial PRIMARY KEY, company_name text);
CREATE TABLE client_company_links (
    id serial PRIMARY KEY,
    client_id integer NOT NULL,
    company_id integer NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    role text, status text, end_date date
);
CREATE TABLE company_documents (
    id serial PRIMARY KEY,
    company_id integer NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    document_type varchar(100) NOT NULL,
    file_name text, fiscal_year integer, expiry_date date,
    status text NOT NULL DEFAULT 'active',
    deleted_at timestamptz,
    is_archived boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE practices (
    id serial PRIMARY KEY,
    client_id integer,
    status varchar(50) NOT NULL DEFAULT 'in_progress',
    practice_type_id integer REFERENCES practice_types(id),
    family_member_id integer REFERENCES client_family_members(id),
    created_by varchar(255), assigned_to varchar(255),
    invoice_company_id integer REFERENCES companies(id)
);
CREATE TABLE documents (
    id serial PRIMARY KEY,
    client_id integer, practice_id integer, document_type varchar(50), file_name text,
    status varchar(20), expiry_date date, deleted_at timestamptz, family_member_id integer,
    is_archived boolean DEFAULT false, created_at timestamptz NOT NULL DEFAULT now(),
    notes text, intake_idempotency_key text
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
CREATE TABLE practice_periods (
    id bigserial PRIMARY KEY,
    practice_id integer NOT NULL REFERENCES practices(id) ON DELETE CASCADE,
    company_id integer NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    released_at timestamptz
);
"""
CHAIN = (
    "396_service_cards.sql",
    "413_situation.sql",
    "383_practice_delivery.sql",
    "424_practice_cases.sql",
    "428_practice_subject_company.sql",
    "441_service_links.sql",
    "442_practice_link_decisions.sql",
    "443_practice_link_openings.sql",
    "454_practice_document_reuse_decisions.sql",
    "461_practice_stay_dates.sql",
    "473_company_document_reuse.sql",
)


def _forward(name: str) -> str:
    return (MIGRATIONS / name).read_text(encoding="utf-8").split(MARK)[0]


class W:
    """The scratch world: one practice of the client with a card asking NIB and deed, company A
    linked and the subject, a pending slot for each key, and one live NIB paper on A."""

    conn: asyncpg.Connection
    p: int
    typ: int
    a: int
    nib_a: int
    slot_nib: int
    slot_deed: int


async def build(conn: asyncpg.Connection, monkeypatch, schema: str = SCHEMA) -> W:
    await conn.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
    await conn.execute(f"CREATE SCHEMA {schema}")
    await conn.execute(f"SET search_path TO {schema}, public")
    await conn.execute(DDL)
    for name in CHAIN:
        await conn.execute(_forward(name))
    monkeypatch.setattr(settings, "service_cards_seeding_codes", CODE)
    w = W()
    w.conn = conn
    w.typ = await conn.fetchval(
        "INSERT INTO practice_types (code, name) VALUES ($1, 'Zz Service') RETURNING id", CODE
    )
    await conn.execute(
        "INSERT INTO service_cards (practice_type_id, block, active) VALUES ($1, 'company', true)",
        w.typ,
    )
    for n, key in enumerate((NIB, DEED), 1):
        await conn.execute(
            """INSERT INTO service_card_documents
               (practice_type_id, document_type, label, client_text, provider, reuse, source, sort_order)
               VALUES ($1, $2, 'Zz label', 'Zz text', 'client', 'client_file', 'house', $3)""",
            w.typ,
            key,
            n,
        )
    w.p = await practice(conn, w.typ)
    w.a = await company(conn, "Zz Alpha")
    await link(conn, w.a)
    await conn.execute(
        "INSERT INTO practice_subject_company (practice_id, company_id, set_by) VALUES ($1,$2,$3)",
        w.p,
        w.a,
        WHO,
    )
    w.slot_nib = await slot(conn, w.p, NIB)
    w.slot_deed = await slot(conn, w.p, DEED)
    w.nib_a = await paper(conn, w.a, "nib")
    return w


async def practice(conn, typ, status="in_progress") -> int:
    return await conn.fetchval(
        """INSERT INTO practices (client_id, practice_type_id, status, assigned_to)
           VALUES ($1, $2, $3, $4) RETURNING id""",
        CLIENT,
        typ,
        status,
        WHO,
    )


async def company(conn, name) -> int:
    return await conn.fetchval(
        "INSERT INTO companies (company_name) VALUES ($1) RETURNING id", name
    )


async def link(conn, company_id, *, status=None, end_date=None) -> None:
    await conn.execute(
        "INSERT INTO client_company_links (client_id, company_id, role, status, end_date) "
        "VALUES ($1, $2, 'owner', $3, $4)",
        CLIENT,
        company_id,
        status,
        end_date,
    )


async def slot(conn, practice_id, key, status="pending", file_id=None) -> int:
    return await conn.fetchval(
        """INSERT INTO practice_required_documents
           (practice_id, document_type, document_label, status, uploaded_file_id)
           VALUES ($1, $2, 'Zz label', $3, $4) RETURNING id""",
        practice_id,
        key,
        status,
        file_id,
    )


async def paper(conn, company_id, kind, name="zz_file.pdf", **cols) -> int:
    cols = {"file_name": name, **cols}
    names = ", ".join(["company_id", "document_type", *cols])
    marks = ", ".join(f"${i}" for i in range(1, len(cols) + 3))
    return await conn.fetchval(
        f"INSERT INTO company_documents ({names}) VALUES ({marks}) RETURNING id",
        company_id,
        kind,
        *cols.values(),
    )


async def slot_row(conn, slot_id):
    return await conn.fetchrow(
        "SELECT status, uploaded_file_id, uploaded_at FROM practice_required_documents WHERE id=$1",
        slot_id,
    )


async def groups(w: W) -> list[dict]:
    return await company_proposals_for_practice(w.conn, w.p, None)


async def confirm(w: W, doc_id: int, company_id: int | None = None, key: str = NIB) -> dict:
    return await confirm_company_reuse(w.conn, w.p, key, company_id or w.a, doc_id, None, WHO)


async def rows(conn, state=None) -> list[asyncpg.Record]:
    return await conn.fetch(
        "SELECT * FROM practice_company_document_reuse_decisions "
        "WHERE $1::text IS NULL OR state = $1 ORDER BY id",
        state,
    )


async def refused(coro, code: str) -> None:
    with pytest.raises(DocumentReuseRefused) as caught:
        await coro
    assert caught.value.code == code


# ----------------------------------------------------------------------------- 1, 2 migration


@pytest.mark.asyncio
async def test_migration_forward_map_indexes_and_check(db_tx, monkeypatch) -> None:
    w = await build(db_tx, monkeypatch)
    text = FILE_473.read_text(encoding="utf-8")
    assert text.startswith("-- depends: 454\n")
    assert text.count(MARK) == 1
    assert await db_tx.fetchval("SELECT count(*) FROM service_document_company_types") == 6
    names = {
        r[0]
        for r in await db_tx.fetch("SELECT indexname FROM pg_indexes WHERE schemaname = $1", SCHEMA)
    }
    assert {
        "practice_company_reuse_declined_idx",
        "practice_company_reuse_withdrawn_idx",
        "practice_company_reuse_slot_idx",
    } <= names
    insert = (
        "INSERT INTO practice_company_document_reuse_decisions "
        "(practice_id, document_type, company_id, state, ends_decision_id, decided_by) "
        "VALUES ($1, $2, $3, $4, $5, 'x')"
    )
    await confirm(w, w.nib_a)
    first = (await rows(db_tx))[0]["id"]
    for state, ends in (("withdrawn", None), ("confirmed", first)):
        await db_tx.execute("SAVEPOINT s")
        with pytest.raises(asyncpg.CheckViolationError):
            await db_tx.execute(insert, w.p, NIB, w.a, state, ends)
        await db_tx.execute("ROLLBACK TO SAVEPOINT s")
    await db_tx.execute(insert, w.p, NIB, w.a, "withdrawn", first)
    await db_tx.execute("SAVEPOINT s")
    with pytest.raises(asyncpg.UniqueViolationError):
        await db_tx.execute(insert, w.p, NIB, w.a, "withdrawn", first)
    await db_tx.execute("ROLLBACK TO SAVEPOINT s")


@pytest.mark.asyncio
async def test_rollback_is_refused_while_a_decision_exists(db_tx, monkeypatch) -> None:
    w = await build(db_tx, monkeypatch)
    rollback = FILE_473.read_text(encoding="utf-8").split(MARK)[1]
    await confirm(w, w.nib_a)
    await db_tx.execute("SAVEPOINT s")
    with pytest.raises(asyncpg.RaiseError):
        await db_tx.execute(rollback)
    await db_tx.execute("ROLLBACK TO SAVEPOINT s")
    assert await db_tx.fetchval(
        "SELECT to_regclass('zz_company_reuse_473.practice_company_document_reuse_decisions')"
    )
    await db_tx.execute("DELETE FROM practice_company_document_reuse_decisions")
    await db_tx.execute(rollback)
    assert (
        await db_tx.fetchval(
            "SELECT to_regclass('zz_company_reuse_473.practice_company_document_reuse_decisions')"
        )
        is None
    )
    assert (
        await db_tx.fetchval(
            "SELECT to_regclass('zz_company_reuse_473.service_document_company_types')"
        )
        is None
    )


# ----------------------------------------------------------------------------- 3 to 9 life of a confirmation


@pytest.mark.asyncio
async def test_confirm_fills_the_slot_without_a_file_and_logs_it(db_tx, monkeypatch) -> None:
    w = await build(db_tx, monkeypatch)
    await db_tx.execute(
        "INSERT INTO documents (client_id, practice_id, document_type, status) "
        "VALUES ($1, $2, $3, 'active')",
        CLIENT,
        w.p,
        NIB,
    )
    before = await slot_row(db_tx, w.slot_nib)
    got = await groups(w)
    assert [g["document_type"] for g in got] == [NIB]
    assert got[0]["options"][0]["company_document_id"] == w.nib_a
    assert got[0]["total"] == 1 and got[0]["amendments"] == []
    assert (await reuse_proposals_for_practice(db_tx, w.p, None))["proposals"] == []
    result = await confirm(w, w.nib_a)
    after = await slot_row(db_tx, w.slot_nib)
    assert (after["status"], after["uploaded_file_id"]) == ("verified", None)
    assert after["uploaded_at"] == before["uploaded_at"]
    logged = await rows(db_tx)
    assert [(r["state"], r["company_id"], r["company_document_id"]) for r in logged] == [
        ("confirmed", w.a, w.nib_a)
    ]
    assert result["proposals"] == [] and result["company_proposals"] == []
    # exactly these keys: who decided and the ids stay in the table
    assert result["company_confirmed"] == [
        {
            "slot_id": w.slot_nib,
            "document_type": "company_nib",
            "company_document_type": "nib",
            "file_name": "zz_file.pdf",
            "removed": False,
        }
    ]


@pytest.mark.asyncio
async def test_a_change_of_subject_withdraws_and_offers_the_new_companys_paper(
    db_tx, monkeypatch
) -> None:
    w = await build(db_tx, monkeypatch)
    b = await company(db_tx, "Zz Beta")
    await link(db_tx, b)
    nib_b = await paper(db_tx, b, "nib")
    await confirm(w, w.nib_a)
    await set_subject(db_tx, w.p, b, WHO)
    assert (await slot_row(db_tx, w.slot_nib))["status"] == "pending"
    withdrawn = await rows(db_tx, "withdrawn")
    confirmed = (await rows(db_tx, "confirmed"))[0]
    assert len(withdrawn) == 1
    assert withdrawn[0]["ends_decision_id"] == confirmed["id"]
    assert (withdrawn[0]["decided_by"], withdrawn[0]["company_id"]) == ("subject_change", w.a)
    assert withdrawn[0]["company_document_id"] is None
    offered = (await groups(w))[0]
    assert offered["company_id"] == b
    assert [o["company_document_id"] for o in offered["options"]] == [nib_b]
    assert await company_confirmed_for_practice(db_tx, w.p) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("written", ["updated", "deleted"])
async def test_a_subject_row_written_with_no_withdrawal_shows_no_confirmation(
    db_tx, monkeypatch, written
) -> None:
    w = await build(db_tx, monkeypatch)
    b = await company(db_tx, "Zz Beta")
    await link(db_tx, b)
    await confirm(w, w.nib_a)
    assert [c["slot_id"] for c in await company_confirmed_for_practice(db_tx, w.p)] == [w.slot_nib]
    if written == "updated":
        await db_tx.execute(
            "UPDATE practice_subject_company SET company_id = $2 WHERE practice_id = $1", w.p, b
        )
    else:
        await db_tx.execute("DELETE FROM practice_subject_company WHERE practice_id = $1", w.p)
    assert await rows(db_tx, "withdrawn") == []
    assert (await slot_row(db_tx, w.slot_nib))["status"] == "verified"
    assert await company_confirmed_for_practice(db_tx, w.p) == []


@pytest.mark.asyncio
async def test_clearing_the_subject_withdraws_and_offers_nothing(db_tx, monkeypatch) -> None:
    w = await build(db_tx, monkeypatch)
    await confirm(w, w.nib_a)
    await clear_subject(db_tx, w.p)
    assert (await slot_row(db_tx, w.slot_nib))["status"] == "pending"
    assert len(await rows(db_tx, "withdrawn")) == 1
    assert await groups(w) == []


@pytest.mark.asyncio
async def test_setting_the_first_company_again_does_not_bring_its_confirmation_back(
    db_tx, monkeypatch
) -> None:
    w = await build(db_tx, monkeypatch)
    b = await company(db_tx, "Zz Beta")
    await link(db_tx, b)
    await confirm(w, w.nib_a)
    await set_subject(db_tx, w.p, b, WHO)
    await set_subject(db_tx, w.p, w.a, WHO)
    assert (await slot_row(db_tx, w.slot_nib))["status"] == "pending"
    assert await company_confirmed_for_practice(db_tx, w.p) == []
    assert (await groups(w))[0]["options"][0]["company_document_id"] == w.nib_a
    await confirm(w, w.nib_a)
    assert len(await rows(db_tx, "confirmed")) == 2
    assert len(await company_confirmed_for_practice(db_tx, w.p)) == 1


@pytest.mark.asyncio
async def test_the_same_company_set_again_withdraws_nothing(db_tx, monkeypatch) -> None:
    w = await build(db_tx, monkeypatch)
    await confirm(w, w.nib_a)
    await set_subject(db_tx, w.p, w.a, WHO)
    assert (await slot_row(db_tx, w.slot_nib))["status"] == "verified"
    assert await rows(db_tx, "withdrawn") == []


@pytest.mark.asyncio
async def test_a_slot_that_got_a_file_after_the_confirmation_is_left_alone(
    db_tx, monkeypatch
) -> None:
    w = await build(db_tx, monkeypatch)
    b = await company(db_tx, "Zz Beta")
    await link(db_tx, b)
    await confirm(w, w.nib_a)
    doc = await db_tx.fetchval(
        "INSERT INTO documents (client_id, practice_id, document_type, status) "
        "VALUES ($1, $2, $3, 'active') RETURNING id",
        CLIENT,
        w.p,
        NIB,
    )
    await db_tx.execute(
        "UPDATE practice_required_documents SET status='uploaded', uploaded_file_id=$2 WHERE id=$1",
        w.slot_nib,
        doc,
    )
    assert await company_confirmed_for_practice(db_tx, w.p) == []
    await set_subject(db_tx, w.p, b, WHO)
    row = await slot_row(db_tx, w.slot_nib)
    assert (row["status"], row["uploaded_file_id"]) == ("uploaded", doc)
    assert len(await rows(db_tx, "withdrawn")) == 1


@pytest.mark.asyncio
async def test_hand_edits_of_the_status(db_tx, monkeypatch) -> None:
    w = await build(db_tx, monkeypatch)
    b = await company(db_tx, "Zz Beta")
    await link(db_tx, b)
    set_status = "UPDATE practice_required_documents SET status=$2 WHERE id=$1"
    await db_tx.execute(set_status, w.slot_nib, "verified")
    assert await company_confirmed_for_practice(db_tx, w.p) == []
    await set_subject(db_tx, w.p, b, WHO)
    assert await rows(db_tx) == []
    assert (await slot_row(db_tx, w.slot_nib))["status"] == "verified"
    await set_subject(db_tx, w.p, w.a, WHO)
    await db_tx.execute(set_status, w.slot_nib, "pending")
    await confirm(w, w.nib_a)
    await db_tx.execute(set_status, w.slot_nib, "pending")
    assert len(await groups(w)) == 1 and await company_confirmed_for_practice(db_tx, w.p) == []
    await confirm(w, w.nib_a)
    assert len(await rows(db_tx, "confirmed")) == 2
    await db_tx.execute(set_status, w.slot_nib, "pending")
    await db_tx.execute(set_status, w.slot_nib, "verified")
    assert len(await company_confirmed_for_practice(db_tx, w.p)) == 1
    await set_subject(db_tx, w.p, b, WHO)
    assert (await slot_row(db_tx, w.slot_nib))["status"] == "pending"
    # both confirmations are ended, not only the latest: neither comes back with company A
    ended = {r["id"] for r in await rows(db_tx, "confirmed")}
    assert {r["ends_decision_id"] for r in await rows(db_tx, "withdrawn")} == ended
    await db_tx.execute(set_status, w.slot_nib, "verified")
    await set_subject(db_tx, w.p, w.a, WHO)
    assert await company_confirmed_for_practice(db_tx, w.p) == []
    await set_subject(db_tx, w.p, b, WHO)
    assert (await slot_row(db_tx, w.slot_nib))["status"] == "verified"
    assert len(await rows(db_tx, "withdrawn")) == len(ended) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("touch", ["hand_pending", "slot_deleted_and_added_again"])
async def test_a_confirmation_ended_while_its_slot_was_touched_does_not_come_back(
    db_tx, monkeypatch, touch
) -> None:
    w = await build(db_tx, monkeypatch)
    b = await company(db_tx, "Zz Beta")
    await link(db_tx, b)
    await confirm(w, w.nib_a)
    slot_id = w.slot_nib
    if touch == "hand_pending":
        await db_tx.execute(
            "UPDATE practice_required_documents SET status = 'pending' WHERE id = $1", slot_id
        )
    else:
        await db_tx.execute("DELETE FROM practice_required_documents WHERE id = $1", slot_id)
        slot_id = await slot(db_tx, w.p, NIB)
    await set_subject(db_tx, w.p, b, WHO)
    assert len(await rows(db_tx, "withdrawn")) == 1
    assert (await slot_row(db_tx, slot_id))["status"] == "pending"
    await db_tx.execute(
        "UPDATE practice_required_documents SET status = 'verified' WHERE id = $1", slot_id
    )
    await set_subject(db_tx, w.p, w.a, WHO)
    assert await company_confirmed_for_practice(db_tx, w.p) == []
    await set_subject(db_tx, w.p, b, WHO)
    assert len(await rows(db_tx, "withdrawn")) == 1


@pytest.mark.asyncio
async def test_a_confirmation_whose_slot_is_gone_is_still_ended(db_tx, monkeypatch) -> None:
    w = await build(db_tx, monkeypatch)
    await confirm(w, w.nib_a)
    await db_tx.execute("DELETE FROM practice_required_documents WHERE id = $1", w.slot_nib)
    await clear_subject(db_tx, w.p)
    assert len(await rows(db_tx, "withdrawn")) == 1


# ----------------------------------------------------------------------------- 10 to 14 what is offered


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change",
    [
        "deleted_at = now()",
        "is_archived = true",
        "status = 'inactive'",
        "expiry_date = current_date - 1",
    ],
)
async def test_a_paper_that_is_not_live_is_not_offered(db_tx, monkeypatch, change) -> None:
    w = await build(db_tx, monkeypatch)
    assert len(await groups(w)) == 1
    await db_tx.execute(f"UPDATE company_documents SET {change} WHERE id = $1", w.nib_a)
    assert await groups(w) == []


@pytest.mark.asyncio
async def test_a_paper_that_expires_today_is_offered_and_a_missing_one_is_not(
    db_tx, monkeypatch
) -> None:
    w = await build(db_tx, monkeypatch)
    await db_tx.execute("UPDATE company_documents SET expiry_date = current_date")
    assert len(await groups(w)) == 1
    await db_tx.execute("DELETE FROM company_documents")
    assert await groups(w) == []


@pytest.mark.asyncio
async def test_the_link_decides(db_tx, monkeypatch) -> None:
    w = await build(db_tx, monkeypatch)
    assert len(await groups(w)) == 1
    await link(db_tx, w.a)
    assert len((await groups(w))[0]["options"]) == 1
    await db_tx.execute("UPDATE client_company_links SET status = 'inactive'")
    assert await groups(w) == []
    await db_tx.execute("UPDATE client_company_links SET status = NULL, end_date = current_date")
    assert await groups(w) == []
    await db_tx.execute("UPDATE client_company_links SET end_date = NULL")
    assert len(await groups(w)) == 1
    await db_tx.execute("DELETE FROM practice_subject_company")
    assert await groups(w) == []


@pytest.mark.asyncio
async def test_only_the_subjects_own_papers_are_offered(db_tx, monkeypatch) -> None:
    w = await build(db_tx, monkeypatch)
    other = await company(db_tx, "Zz Other")
    await link(db_tx, other)
    await paper(db_tx, other, "nib")
    await paper(db_tx, w.a, "npwp")
    got = await groups(w)
    assert [o["company_document_id"] for o in got[0]["options"]] == [w.nib_a]


async def verified_source(w: W) -> int:
    """Another practice of the client whose NIB slot is verified with a live file."""
    source = await practice(w.conn, w.typ)
    doc = await w.conn.fetchval(
        "INSERT INTO documents (client_id, practice_id, document_type, file_name, status) "
        "VALUES ($1, $2, $3, 'zz.pdf', 'active') RETURNING id",
        CLIENT,
        source,
        NIB,
    )
    await slot(w.conn, source, NIB, "verified", doc)
    return source


async def case_source(w: W) -> None:
    source = await verified_source(w)
    case = await w.conn.fetchval(
        "INSERT INTO practice_cases (title, created_by) VALUES ('Zz Case', $1) RETURNING id", WHO
    )
    for member in (w.p, source):
        await w.conn.execute(
            "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1,$2,$3)",
            case,
            member,
            WHO,
        )


@pytest.mark.asyncio
async def test_a_slot_with_a_case_proposal_gets_no_company_proposal(db_tx, monkeypatch) -> None:
    w = await build(db_tx, monkeypatch)
    await case_source(w)
    old = await reuse_proposals_for_practice(db_tx, w.p, None)
    assert [p["slot_id"] for p in old["proposals"]] == [w.slot_nib]
    assert await groups(w) == []
    await db_tx.execute("UPDATE documents SET deleted_at = now()")
    assert len(await groups(w)) == 1


@pytest.mark.asyncio
async def test_a_slot_carried_from_the_extended_practice_gets_no_company_proposal(
    db_tx, monkeypatch
) -> None:
    w = await build(db_tx, monkeypatch)
    opener = await verified_source(w)
    await db_tx.execute(
        "INSERT INTO practice_stay_dates (practice_id, entry_date, entry_source, written_by, "
        "extension, extension_practice_id, extension_by, extension_at) "
        "VALUES ($1, current_date, 'proposed', $2, 'opened', $3, $2, now())",
        opener,
        WHO,
        w.p,
    )
    old = await reuse_proposals_for_practice(db_tx, w.p, None, include_intake=False)
    assert [p["slot_id"] for p in old["proposals"]] == [w.slot_nib]
    assert await groups(w) == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change",
    [
        "UPDATE service_card_documents SET reuse = 'fresh'",
        "UPDATE practice_required_documents SET status = 'uploaded'",
        "UPDATE practice_required_documents SET status = 'verified'",
        "UPDATE service_cards SET active = false",
        "UPDATE practices SET status = 'completed'",
        "DELETE FROM service_document_company_types",
    ],
)
async def test_the_slot_and_the_card_must_allow_it(db_tx, monkeypatch, change) -> None:
    w = await build(db_tx, monkeypatch)
    assert len(await groups(w)) == 1
    await db_tx.execute(change)
    assert await groups(w) == []


@pytest.mark.asyncio
async def test_a_slot_with_a_file_and_an_unarmed_seeding_are_not_offered(
    db_tx, monkeypatch
) -> None:
    w = await build(db_tx, monkeypatch)
    doc = await db_tx.fetchval(
        "INSERT INTO documents (client_id, practice_id, document_type, status) "
        "VALUES ($1, $2, $3, 'active') RETURNING id",
        CLIENT,
        w.p,
        NIB,
    )
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "")
    assert await groups(w) == []
    monkeypatch.setattr(settings, "service_cards_seeding_codes", CODE)
    await db_tx.execute(
        "UPDATE practice_required_documents SET uploaded_file_id = $2 WHERE id = $1",
        w.slot_nib,
        doc,
    )
    assert await groups(w) == []


# ----------------------------------------------------------------------------- 15, 16 decline and deed


@pytest.mark.asyncio
async def test_decline_hides_that_paper_for_that_slot_only(db_tx, monkeypatch) -> None:
    w = await build(db_tx, monkeypatch)
    second = await paper(db_tx, w.a, "nib", "zz_second.pdf")
    before = await slot_row(db_tx, w.slot_nib)
    await decline_company_reuse(db_tx, w.p, NIB, w.a, second, None, WHO)
    await refused(
        decline_company_reuse(db_tx, w.p, NIB, w.a, second, None, WHO), "proposal_changed"
    )
    assert len(await rows(db_tx, "declined")) == 1
    assert [o["company_document_id"] for o in (await groups(w))[0]["options"]] == [w.nib_a]
    assert await slot_row(db_tx, w.slot_nib) == before
    other = await practice(db_tx, w.typ)
    await db_tx.execute(
        "INSERT INTO practice_subject_company (practice_id, company_id, set_by) VALUES ($1,$2,$3)",
        other,
        w.a,
        WHO,
    )
    await slot(db_tx, other, NIB)
    assert len(await company_proposals_for_practice(db_tx, other, None)) == 1
    assert [
        o["company_document_id"]
        for o in (await company_proposals_for_practice(db_tx, other, None))[0]["options"]
    ] == [second, w.nib_a]
    await decline_company_reuse(db_tx, w.p, NIB, w.a, w.nib_a, None, WHO)
    assert await groups(w) == []


@pytest.mark.asyncio
async def test_the_deed_lists_options_newest_first_amendments_apart_and_caps_at_fifty(
    db_tx, monkeypatch
) -> None:
    w = await build(db_tx, monkeypatch)
    ids = [await paper(db_tx, w.a, "akta_pendirian", f"zz_deed_{i}.pdf") for i in range(52)]
    amend = await paper(db_tx, w.a, "akta_perubahan", "zz_amend.pdf")
    group = next(g for g in await groups(w) if g["document_type"] == DEED)
    assert OPTIONS_CAP == 50
    assert [o["company_document_id"] for o in group["options"]] == ids[::-1][:50]
    assert group["total"] == 52
    assert [a["company_document_id"] for a in group["amendments"]] == [amend]
    assert "default" not in group and "proposal" not in group
    await refused(confirm(w, amend, key=DEED), "proposal_changed")
    await refused(confirm(w, ids[0], key=DEED), "proposal_changed")
    await confirm(w, ids[-1], key=DEED)
    assert (await slot_row(db_tx, w.slot_deed))["status"] == "verified"


@pytest.mark.asyncio
async def test_a_deed_slot_with_only_amendments_is_not_offered(db_tx, monkeypatch) -> None:
    w = await build(db_tx, monkeypatch)
    await paper(db_tx, w.a, "akta_perubahan")
    assert [g["document_type"] for g in await groups(w)] == [NIB]


# ----------------------------------------------------------------------------- 17 removed paper


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "how",
    [
        "DELETE FROM company_documents",
        "UPDATE company_documents SET deleted_at = now()",
        "UPDATE company_documents SET is_archived = true",
    ],
)
async def test_a_removed_paper_is_shown_removed_and_the_slot_stays_verified(
    db_tx, monkeypatch, how
) -> None:
    w = await build(db_tx, monkeypatch)
    await confirm(w, w.nib_a)
    await db_tx.execute(how)
    shown = await company_confirmed_for_practice(db_tx, w.p)
    assert [c["removed"] for c in shown] == [True]
    assert (await slot_row(db_tx, w.slot_nib))["status"] == "verified"
    if how.startswith("DELETE"):
        assert (await rows(db_tx))[0]["company_document_id"] is None


# ----------------------------------------------------------------------------- 18 confirm refusals


@pytest.mark.asyncio
async def test_a_request_naming_another_company_or_paper_is_a_changed_proposal(
    db_tx, monkeypatch
) -> None:
    w = await build(db_tx, monkeypatch)
    other = await company(db_tx, "Zz Other")
    foreign = await paper(db_tx, other, "nib")
    await refused(confirm(w, w.nib_a, company_id=other), "proposal_changed")
    await refused(confirm(w, foreign), "proposal_changed")
    await refused(confirm(w, w.nib_a, key="zz_unknown"), "proposal_changed")
    await refused(
        confirm_company_reuse(db_tx, 999999, NIB, w.a, w.nib_a, None, WHO), "practice_not_found"
    )
    await db_tx.execute("UPDATE practices SET status = 'completed'")
    await refused(confirm(w, w.nib_a), "practice_closed")
    await db_tx.execute("UPDATE practices SET status = 'in_progress'")
    await db_tx.execute("UPDATE service_cards SET active = false")
    await refused(confirm(w, w.nib_a), "no_card")
    assert await rows(db_tx) == []


# ----------------------------------------------------------------------------- 19, 20 delete, callers


@pytest.mark.asyncio
async def test_deleting_a_practice_with_a_confirmation_and_its_withdrawal_succeeds(
    db_tx, monkeypatch
) -> None:
    w = await build(db_tx, monkeypatch)
    await confirm(w, w.nib_a)
    await clear_subject(db_tx, w.p)
    assert len(await rows(db_tx)) == 2
    await db_tx.execute("DELETE FROM practices WHERE id = $1", w.p)
    assert await rows(db_tx) == []


@pytest.mark.asyncio
async def test_a_practice_with_no_subject_withdraws_nothing_and_a_failure_keeps_the_subject(
    db_tx, monkeypatch
) -> None:
    w = await build(db_tx, monkeypatch)
    b = await company(db_tx, "Zz Beta")
    await link(db_tx, b)
    fresh = await practice(db_tx, w.typ)
    await set_subject(db_tx, fresh, b, WHO)
    assert await rows(db_tx) == []
    await confirm(w, w.nib_a)

    async def boom(*_args, **_kwargs):
        raise RuntimeError("forced")

    monkeypatch.setattr(subject_module, "withdraw_other_company", boom)
    with pytest.raises(RuntimeError):
        async with db_tx.transaction():
            await set_subject(db_tx, w.p, b, WHO)
    assert (
        await db_tx.fetchval(
            "SELECT company_id FROM practice_subject_company WHERE practice_id=$1", w.p
        )
        == w.a
    )
    assert (await slot_row(db_tx, w.slot_nib))["status"] == "verified"


# ----------------------------------------------------------------------------- 21 races (committed, two real connections)


def _url() -> str:
    return os.environ.get(
        "TEST_DATABASE_URL", "postgresql://nuzantara@localhost:5432/nuzantara_test"
    )


_IDENTITY = "SELECT pid, backend_start FROM pg_stat_activity WHERE pid = pg_backend_pid()"


async def _waiting(setup: asyncpg.Connection, pids: list[int], tasks: list) -> None:
    """Wait (bounded) until every pid waits on a lock; fail when a task ended without waiting."""
    for _ in range(200):
        if any(t.done() for t in tasks):
            raise AssertionError(
                f"a task ended without waiting: {[t.exception() for t in tasks if t.done()]}"
            )
        await setup.execute("SELECT pg_stat_clear_snapshot()")
        count = await setup.fetchval(
            "SELECT count(*) FROM pg_stat_activity WHERE pid = ANY($1::int[]) AND wait_event_type = 'Lock'",
            pids,
        )
        if count == len(pids):
            return
        await asyncio.sleep(0.05)
    raise AssertionError("the sessions never all waited on a lock")


class Race:
    """A committed scratch world and real connections. Nothing here waits for ever: a stuck session
    fails the test, and the schema is dropped also then, and when the build stops half way."""

    job_timeout = 30.0  # seconds, for one query and for the wait on a lock
    end_timeout = 30.0  # seconds, for the jobs to end once the lock is released
    cleanup_timeout = 30.0  # seconds, for each cleanup step

    def __init__(self, monkeypatch) -> None:
        self.monkeypatch = monkeypatch
        self.schema = f"zz_company_reuse_473_race_{os.getpid()}"

    async def __aenter__(self) -> Race:
        self.conns: list[asyncpg.Connection] = []
        self.tasks: list = []
        self.sessions: list[tuple] = []  # (pid, backend_start) of each session we opened
        self.setup = await self._connect()
        try:
            self.w = await build(self.setup, self.monkeypatch, self.schema)
            self.b = await company(self.setup, "Zz Beta")
            await link(self.setup, self.b)
            self.nib_b = await paper(self.setup, self.b, "nib")
        except BaseException as error:
            await self.__aexit__(type(error), error, error.__traceback__)
            raise
        return self

    async def _connect(self) -> asyncpg.Connection:
        c = await asyncpg.connect(_url(), command_timeout=self.job_timeout)
        self.sessions.append(tuple(await c.fetchrow(_IDENTITY)))
        return c

    async def conn(self) -> asyncpg.Connection:
        c = await self._connect()
        self.conns.append(c)
        await c.execute(f"SET search_path TO {self.schema}, public")
        return c

    async def run(self, holder_sql: str, *jobs) -> list:
        """Hold a lock with ``holder_sql`` in an open transaction, start the jobs one at a time (each
        must be waiting before the next starts, so their order is fixed), release, collect."""
        holder = self.setup.transaction()
        await holder.start()
        try:
            await self.setup.execute(holder_sql)
            pids = []
            for job in jobs:
                conn = await self.conn()
                self.tasks.append(asyncio.create_task(job(conn)))
                pids.append(conn.get_server_pid())
                try:
                    await asyncio.wait_for(_waiting(self.setup, pids, self.tasks), self.job_timeout)
                except asyncio.TimeoutError:
                    raise AssertionError(
                        f"the wait on a lock was not seen in {self.job_timeout} s"
                    ) from None
        except BaseException:
            with contextlib.suppress(Exception):
                await holder.rollback()
            raise
        await holder.commit()
        _, stuck = await asyncio.wait(self.tasks, timeout=self.end_timeout)
        if stuck:
            raise AssertionError(f"{len(stuck)} job(s) still running after {self.end_timeout} s")
        return await asyncio.gather(*self.tasks, return_exceptions=True)

    async def _stop_jobs(self) -> None:
        for t in self.tasks:
            t.cancel()
        if self.tasks:
            done, _ = await asyncio.wait(self.tasks)
            for t in done:
                if not t.cancelled():
                    t.exception()

    async def _end_sessions(self) -> None:
        """Drop our sockets, then end on the server a session still busy or holding a lock."""
        for c in [self.setup, *self.conns]:
            c.terminate()
        # A pid alone can be reused by now: end only the very session we opened, in this database.
        await _once(
            "SELECT count(pg_terminate_backend(a.pid)) FROM pg_stat_activity a "
            "JOIN unnest($1::int[], $2::timestamptz[]) AS t(pid, started) "
            "ON a.pid = t.pid AND a.backend_start = t.started "
            "WHERE a.datname = current_database()",
            [pid for pid, _ in self.sessions],
            [started for _, started in self.sessions],
        )

    async def _drop_schema(self) -> None:
        await _once(f"DROP SCHEMA IF EXISTS {self.schema} CASCADE")

    async def __aexit__(self, _type, error, _traceback) -> None:
        failed = []
        for step in (self._stop_jobs, self._end_sessions, self._drop_schema):
            try:
                await asyncio.wait_for(step(), self.cleanup_timeout)
            except Exception as e:
                failed.append(f"{step.__name__}: {e!r}")
        if not failed:
            return
        message = f"race cleanup failed: {failed}"
        if error is None:
            raise AssertionError(message)
        error.add_note(message)


async def _once(sql: str, *args):
    """One statement on a connection of its own, so a broken session cannot stop it."""
    conn = await asyncpg.connect(_url(), command_timeout=Race.cleanup_timeout)
    try:
        return await conn.fetchval(sql, *args)
    finally:
        await conn.close(timeout=Race.cleanup_timeout)


def _lock_practice(r: Race) -> str:
    return f"SELECT id FROM practices WHERE id = {r.w.p} FOR UPDATE"


def _confirm_job(r: Race, doc: int, company_id: int | None = None):
    async def job(conn):
        async with conn.transaction():
            await conn.fetchval("SELECT id FROM practices WHERE id = $1 FOR UPDATE", r.w.p)
            return await confirm_company_reuse(
                conn, r.w.p, NIB, company_id or r.w.a, doc, None, WHO
            )

    return job


def _decline_job(r: Race, doc: int):
    async def job(conn):
        async with conn.transaction():
            await conn.fetchval("SELECT id FROM practices WHERE id = $1 FOR UPDATE", r.w.p)
            return await decline_company_reuse(conn, r.w.p, NIB, r.w.a, doc, None, WHO)

    return job


def _subject_job(r: Race, company_id: int):
    async def job(conn):
        async with conn.transaction():
            return await set_subject(conn, r.w.p, company_id, WHO)

    return job


def _codes(outcomes: list) -> list:
    return [o.code if isinstance(o, DocumentReuseRefused) else type(o).__name__ for o in outcomes]


@pytest.mark.asyncio
async def test_race_confirm_and_a_change_of_subject_in_both_orders(monkeypatch) -> None:
    async with Race(monkeypatch) as r:
        out = await r.run(_lock_practice(r), _confirm_job(r, r.w.nib_a), _subject_job(r, r.b))
        assert all(isinstance(o, dict) for o in out), out
        assert (await slot_row(r.setup, r.w.slot_nib))["status"] == "pending"
        assert len(await rows(r.setup, "withdrawn")) == 1
        assert await company_confirmed_for_practice(r.setup, r.w.p) == []
    async with Race(monkeypatch) as r:
        out = await r.run(_lock_practice(r), _subject_job(r, r.b), _confirm_job(r, r.w.nib_a))
        assert _codes(out) == ["dict", "proposal_changed"]
        assert (await slot_row(r.setup, r.w.slot_nib))["status"] == "pending"
        assert await rows(r.setup) == []


@pytest.mark.asyncio
async def test_race_two_confirms_of_one_slot(monkeypatch) -> None:
    async with Race(monkeypatch) as r:
        second = await paper(r.setup, r.w.a, "nib", "zz_second.pdf")
        out = await r.run(_lock_practice(r), _confirm_job(r, r.w.nib_a), _confirm_job(r, second))
        assert _codes(out) == ["dict", "proposal_changed"]
        assert [x["company_document_id"] for x in await rows(r.setup, "confirmed")] == [r.w.nib_a]


@pytest.mark.asyncio
async def test_race_confirm_against_a_hard_delete_of_the_paper(monkeypatch) -> None:
    async with Race(monkeypatch) as r:
        out = await r.run(
            f"DELETE FROM company_documents WHERE id = {r.w.nib_a}", _confirm_job(r, r.w.nib_a)
        )
        assert _codes(out) == ["proposal_changed"]
        assert (await slot_row(r.setup, r.w.slot_nib))["status"] == "pending"
        assert await rows(r.setup) == []


@pytest.mark.asyncio
async def test_race_decline_against_confirm_of_the_same_paper_in_both_orders(monkeypatch) -> None:
    async with Race(monkeypatch) as r:
        out = await r.run(_lock_practice(r), _decline_job(r, r.w.nib_a), _confirm_job(r, r.w.nib_a))
        assert _codes(out) == ["dict", "proposal_changed"]
        assert (await slot_row(r.setup, r.w.slot_nib))["status"] == "pending"
    async with Race(monkeypatch) as r:
        out = await r.run(_lock_practice(r), _confirm_job(r, r.w.nib_a), _decline_job(r, r.w.nib_a))
        assert _codes(out) == ["dict", "proposal_changed"]
        assert [x["state"] for x in await rows(r.setup)] == ["confirmed"]


@pytest.mark.asyncio
async def test_race_withdrawal_against_a_hand_edit_that_adds_a_file(monkeypatch) -> None:
    async with Race(monkeypatch) as r:
        await confirm_company_reuse(r.setup, r.w.p, NIB, r.w.a, r.w.nib_a, None, WHO)
        doc = await r.setup.fetchval(
            "INSERT INTO documents (client_id, practice_id, document_type, status) "
            "VALUES ($1, $2, $3, 'active') RETURNING id",
            CLIENT,
            r.w.p,
            NIB,
        )
        out = await r.run(
            "UPDATE practice_required_documents SET status = 'uploaded', "
            f"uploaded_file_id = {doc} WHERE id = {r.w.slot_nib}",
            _subject_job(r, r.b),
        )
        assert all(isinstance(o, dict) for o in out), out
        row = await slot_row(r.setup, r.w.slot_nib)
        assert (row["status"], row["uploaded_file_id"]) == ("uploaded", doc)
        assert len(await rows(r.setup, "withdrawn")) == 1


# ----------------------------------------------------------------------------- the race helper itself


async def _schema_exists(name: str) -> bool:
    return await _once("SELECT EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = $1)", name)


@pytest.mark.asyncio
async def test_race_helper_a_build_that_stops_half_way_leaves_nothing(monkeypatch) -> None:
    opened, real = [], asyncpg.connect

    async def connect(*args, **kwargs):
        opened.append(await real(*args, **kwargs))
        return opened[-1]

    monkeypatch.setattr(asyncpg, "connect", connect)
    monkeypatch.setitem(globals(), "CHAIN", (*CHAIN, "zz_no_such_file.sql"))
    r = Race(monkeypatch)
    with pytest.raises(FileNotFoundError, match="zz_no_such_file"):
        async with r:
            pass
    assert opened and all(c.is_closed() for c in opened)
    assert not await _schema_exists(r.schema)


@pytest.mark.asyncio
async def test_race_helper_a_job_that_never_ends_fails_and_the_schema_goes(monkeypatch) -> None:
    real = _waiting

    async def seen_late(*args) -> None:  # a loaded runner: slower than the wait for the jobs
        await asyncio.sleep(1.5)
        await real(*args)

    async with Race(monkeypatch) as r:
        r.end_timeout = 1.0
        monkeypatch.setitem(globals(), "_waiting", seen_late)

        async def job(conn):
            async with conn.transaction():
                await conn.execute(_lock_practice(r))
                await asyncio.sleep(3600)

        with pytest.raises(AssertionError, match="still running after 1.0 s"):
            await asyncio.wait_for(r.run(_lock_practice(r), job), 10)
    assert all(c.is_closed() for c in [r.setup, *r.conns])
    assert not await _schema_exists(r.schema)


@pytest.mark.asyncio
async def test_race_helper_a_failed_cleanup_step_hides_nothing_and_stops_nothing(
    monkeypatch,
) -> None:
    async def boom() -> None:
        raise RuntimeError("forced")

    r = Race(monkeypatch)
    with pytest.raises(KeyError, match="own error"):
        async with r:
            r._stop_jobs = boom
            raise KeyError("own error")
    assert not await _schema_exists(r.schema)
    with pytest.raises(AssertionError, match="race cleanup failed"):
        async with r:
            r._stop_jobs = boom
    assert not await _schema_exists(r.schema)


@pytest.mark.asyncio
async def test_race_helper_a_query_that_never_returns_is_cut(monkeypatch) -> None:
    async with Race(monkeypatch) as r:
        r.job_timeout = 1.0
        conn = await r.conn()
        with pytest.raises(asyncio.TimeoutError):
            await conn.execute("SELECT pg_sleep(5)")


@pytest.mark.asyncio
async def test_race_helper_a_wait_on_a_lock_that_is_never_seen_fails(monkeypatch) -> None:
    async def never(*_args) -> None:
        await asyncio.sleep(3600)

    async def job(_conn):
        await asyncio.sleep(3600)

    async with Race(monkeypatch) as r:
        r.job_timeout = 1.0
        monkeypatch.setitem(globals(), "_waiting", never)
        with pytest.raises(AssertionError, match="was not seen in 1.0 s"):
            await asyncio.wait_for(r.run(_lock_practice(r), job), 10)


@pytest.mark.asyncio
async def test_race_helper_ends_only_its_own_sessions(monkeypatch) -> None:
    near = await asyncpg.connect(_url(), command_timeout=30)
    far = await asyncpg.connect(_url(), database="postgres", command_timeout=30)
    try:
        async with Race(monkeypatch) as r:
            left = await r._connect()  # ours, and only the server can end it
            pid, started = await near.fetchrow(_IDENTITY)
            r.sessions.append((pid, started - timedelta(seconds=1)))  # a reused pid
            r.sessions.append(tuple(await far.fetchrow(_IDENTITY)))  # another database
        for _ in range(100):
            if not await near.fetchval(
                "SELECT count(*) FROM pg_stat_activity WHERE pid = $1", left.get_server_pid()
            ):
                break
            await asyncio.sleep(0.05)
        else:
            raise AssertionError("our own session was not ended")
        assert await near.fetchval("SELECT 1") == 1
        assert await far.fetchval("SELECT 1") == 1
    finally:
        await near.close(timeout=30)
        await far.close(timeout=30)


# ----------------------------------------------------------------------------- the read keeps its old keys


@pytest.mark.asyncio
async def test_the_read_keeps_proposals_exactly_as_the_old_function_gives_them(
    db_tx, monkeypatch
) -> None:
    w = await build(db_tx, monkeypatch)
    await case_source(w)
    await paper(db_tx, w.a, "akta_pendirian")
    old = await reuse_proposals_for_practice(db_tx, w.p, None)
    assert old["available"] and old["proposals"]
    new = await reuse_read_with_company(db_tx, w.p, None)
    assert [g["slot_id"] for g in new["company_proposals"]] == [w.slot_deed]
    assert {k: new[k] for k in old} == old
    assert set(new) - set(old) == {"company_proposals", "company_confirmed"}
    assert await reuse_read_with_company(db_tx, 999999, None) is None


# ----------------------------------------------------------------------------- the set-based read (L10)


async def set_slots(w: W, owners: list[str] | None = None, **kwargs) -> list[int]:
    return [r["slot_id"] for r in await company_slots_to_confirm(w.conn, owners, **kwargs)]


@pytest.mark.asyncio
async def test_the_set_based_read_equals_the_read_of_each_practice(db_tx, monkeypatch) -> None:
    w = await build(db_tx, monkeypatch)
    second = await practice(db_tx, w.typ)
    await db_tx.execute(
        "INSERT INTO practice_subject_company (practice_id, company_id, set_by) VALUES ($1,$2,$3)",
        second,
        w.a,
        WHO,
    )
    await slot(db_tx, second, NIB)
    await slot(db_tx, second, DEED)
    await paper(db_tx, w.a, "akta_pendirian")
    one_by_one = []
    for p in (second, w.p):
        one_by_one += [g["slot_id"] for g in await company_proposals_for_practice(db_tx, p, None)]
    assert len(one_by_one) == 4
    assert await set_slots(w) == one_by_one
    assert await set_slots(w, practice_id=w.p) == [w.slot_nib, w.slot_deed]
    assert await set_slots(w, [WHO]) == one_by_one
    assert await set_slots(w, ["zz.other@example.test"]) == []
    assert await set_slots(w, []) == []
    assert await set_slots(w, practice_id=999999) == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change",
    [
        "UPDATE practices SET status = 'completed'",
        "UPDATE clients SET deleted_at = now()",
        "UPDATE service_cards SET active = false",
        "UPDATE company_documents SET document_type = 'akta_perubahan'",
        "UPDATE client_company_links SET status = 'inactive'",
    ],
)
async def test_the_set_based_read_drops_what_the_header_drops(db_tx, monkeypatch, change) -> None:
    w = await build(db_tx, monkeypatch)
    await paper(db_tx, w.a, "akta_pendirian")
    assert await set_slots(w) == [w.slot_nib, w.slot_deed]
    await db_tx.execute(change)
    assert await set_slots(w) == []


@pytest.mark.asyncio
async def test_an_unarmed_code_and_a_declined_only_slot_count_nothing(db_tx, monkeypatch) -> None:
    w = await build(db_tx, monkeypatch)
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "zz_other")
    assert await set_slots(w) == []
    monkeypatch.setattr(settings, "service_cards_seeding_codes", CODE)
    await decline_company_reuse(db_tx, w.p, NIB, w.a, w.nib_a, None, WHO)
    assert await set_slots(w) == []


@pytest.mark.asyncio
async def test_the_header_counts_a_slot_with_a_case_proposal_and_a_company_paper_once(
    db_tx, monkeypatch
) -> None:
    w = await build(db_tx, monkeypatch)
    alone = await reuse_to_confirm_with_company(db_tx, None, limit=20)
    assert alone["total_proposals"] == 1
    assert [i["source"] for i in alone["practices"][0]["proposals"]] == ["company"]
    source = await practice(db_tx, w.typ)
    doc = await db_tx.fetchval(
        "INSERT INTO documents (client_id, practice_id, document_type, file_name, status) "
        "VALUES ($1, $2, $3, 'zz.pdf', 'active') RETURNING id",
        CLIENT,
        source,
        NIB,
    )
    await slot(db_tx, source, NIB, "verified", doc)
    case = await db_tx.fetchval(
        "INSERT INTO practice_cases (title, created_by) VALUES ('Zz Case', $1) RETURNING id", WHO
    )
    for member in (w.p, source):
        await db_tx.execute(
            "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1,$2,$3)",
            case,
            member,
            WHO,
        )
    both = await reuse_to_confirm_with_company(db_tx, None, limit=20)
    assert both["total_proposals"] == 1
    assert [i["source"] for i in both["practices"][0]["proposals"]] == ["case"]
