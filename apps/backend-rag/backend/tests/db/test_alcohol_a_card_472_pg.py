"""Migration 472 on a real Postgres: executed (not parsed) on top of the card migrations (396 to
417), 426 and 441 in a scratch schema. It holds the links set-up -> villa certificate and set-up ->
hotel certificate and gives company_alcohol_a an active card of three rows, each equal to the live
row of the same key on company_alcohol_bc. Compared, for everything it does not name, with what the
cards, the links, the conditions, the catalogue, the practices and their slots held before; then
the readers it changes (seeding, what a practice leads to, the situation write, waits-for and
document reuse) and the guarded rollback.

Everything the code under test touches lives in a scratch schema first on the search path. The
public tables are never written. Invented names only.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from backend.app.core.config import settings
from backend.db.migration_base import BaseMigration
from backend.services.crm.card_documents import CardDocumentRefused
from backend.services.crm.document_reuse import reuse_proposals_for_practice
from backend.services.crm.practice_situation import answer_situation
from backend.services.crm.service_cards import seed_required_documents_from_card
from backend.services.crm.service_links import leads_to_for_practice
from backend.services.crm.waits_for import waits_for_practice
from backend.tests.db.test_situation_company_465_pg import CODES as CODES_465
from backend.tests.db.test_situation_company_465_pg import EARLIER

MIGRATIONS = Path(__file__).resolve().parents[2] / "db" / "migrations_v2"
MARK = "-- === ROLLBACK ==="
M472 = "472_company_alcohol_a_card_and_link_holds.sql"
SCHEMA = "zz_alcohol_a_472"
USER = "staff@example.test"
SETUP, ALCOHOL_A, ALCOHOL_BC, ALCOHOL_ABC = (
    "company_pt_pma",
    "company_alcohol_a",
    "company_alcohol_bc",
    "company_alcohol_abc",
)
VILLA_SLS = "company_sls_villa"


def _group_member_codes() -> set[str]:
    """The catalogue codes the groups of 441 name: a link is listed only when its target group
    holds an active type, so the scratch catalogue must hold them."""
    text = (MIGRATIONS / "441_service_links.sql").read_text(encoding="utf-8")
    block = text.split("INSERT INTO service_group_members", 1)[1].split("AS v(group_key, code)")[0]
    return set(re.findall(r"\('[a-z_]+', '([a-z0-9_]+)'\)", block))


CODES = sorted(set(CODES_465) | {ALCOHOL_A, ALCOHOL_BC, ALCOHOL_ABC} | _group_member_codes())
HELD = {("company_setup", "villa_certificate"), ("company_setup", "hotel_certificate")}
REASONS = {
    "villa_certificate": (
        "Consider the accommodation's health-fitness certificate (SLS). The quoted official "
        "requirement covers villas (KBLI 55203); confirm applicability for a guest house."
    ),
    "hotel_certificate": (
        "Consider the hotel's health-fitness certificate (SLS). The quoted official requirement "
        "covers two-star hotels (KBLI 55104); confirm applicability for other hotel classes."
    ),
}
# The nine links of a set-up that stay, in sort order.
NINE = [
    "investor_permit",
    "hygiene_certificate",
    "alcohol_licence_bc",
    "alcohol_licence_a",
    "regional_tax_registration",
    "social_security_registration",
    "investment_report",
    "annual_company_tax",
    "monthly_tax",
]
APPOINTMENT = "alcohol_distributor_appointment_letter"
NIB, STANDARD = "company_nib", "sertifikat_standar"
# document_type, label, client_text, provider, reuse, source, sort_order
CARD_ROWS = (
    (
        APPOINTMENT,
        "Appointment letter from a Distributor or Sub-Distributor",
        "A letter from a registered alcohol Distributor or Sub-Distributor, naming your company "
        "as its direct seller.",
        "client",
        "fresh",
        "official",
        1,
    ),
    (
        NIB,
        "Company NIB",
        "The business identification number certificate (NIB) of your company, issued through "
        "the government's online licensing system (OSS).",
        "client",
        "client_file",
        "house",
        2,
    ),
    (
        STANDARD,
        "Standard Certificate (Sertifikat Standar)",
        "Your company's Standard Certificate (Sertifikat Standar) for the business activity "
        "covered by this application.",
        "client",
        "client_file",
        "house",
        3,
    ),
)
KEYS = [row[0] for row in CARD_ROWS]
# A value other than the NIB row's own, per column the rollback guard compares.
EDITED_COLUMNS = {
    "edited_label": ("label", "Zz edited label"),
    "edited_condition": ("condition_text", "only sometimes"),
    "edited_provider": ("provider", "us"),
    "edited_reuse": ("reuse", "fresh"),
    "edited_source": ("source", "official"),
}
SCRATCH_DDL = (
    f"""
CREATE TABLE {SCHEMA}.practice_types (
    id serial PRIMARY KEY, code varchar UNIQUE, name text, is_active boolean
)
""",
    f"""
CREATE TABLE {SCHEMA}.practices (
    id serial PRIMARY KEY,
    status text,
    practice_type_id integer REFERENCES {SCHEMA}.practice_types(id),
    client_notification_sent boolean NOT NULL DEFAULT false,
    created_by varchar(255),
    assigned_to varchar(255),
    updated_at timestamptz NOT NULL DEFAULT now()
)
""",
    f"""
CREATE TABLE {SCHEMA}.practice_required_documents (
    id serial PRIMARY KEY,
    practice_id integer NOT NULL REFERENCES {SCHEMA}.practices(id) ON DELETE CASCADE,
    document_type varchar(50) NOT NULL,
    document_label varchar(100) NOT NULL,
    description text,
    is_required boolean DEFAULT true,
    status varchar(20) DEFAULT 'pending',
    created_by varchar(255),
    uploaded_by_client boolean DEFAULT false,
    uploaded_file_id text,
    uploaded_at timestamptz,
    client_notes text,
    team_member_notes text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (practice_id, document_type)
)
""",
)
# What the case reads add: the client and person of a practice, the type's name, the documents, the
# opener of an extension and the follow-up of a permit.
CASE_DDL = """
ALTER TABLE practices ADD COLUMN client_id integer, ADD COLUMN family_member_id bigint;
ALTER TABLE practice_required_documents
    ALTER COLUMN uploaded_file_id TYPE integer USING uploaded_file_id::integer;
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
CREATE TABLE practice_stay_dates (practice_id integer, extension_practice_id integer);
CREATE TABLE practice_visa_followups (
    practice_id integer PRIMARY KEY REFERENCES practices(id),
    fulfilled_at timestamptz
);
"""
CASE_MIGRATIONS = (
    "424_practice_cases.sql",
    "443_practice_link_openings.sql",
    "454_practice_document_reuse_decisions.sql",
    "383_practice_delivery.sql",
)
TABLES = (
    "service_cards",
    "service_card_documents",
    "service_card_document_conditions",
    "situation_questions",
    "practice_situation",
    "service_groups",
    "service_group_members",
    "service_links",
    "service_link_conditions",
    "practices",
    "practice_required_documents",
    "practice_types",
)


def _half(name: str, index: int) -> str:
    return (MIGRATIONS / name).read_text(encoding="utf-8").split(MARK)[index]


async def _arm(
    conn, monkeypatch, *, forward: bool = False, without: str | None = None, case: bool = False
) -> None:
    await conn.execute(f"CREATE SCHEMA {SCHEMA}")
    await conn.execute(f"SET LOCAL search_path TO {SCHEMA}, public")
    for ddl in SCRATCH_DDL:
        await conn.execute(ddl)
    await conn.executemany(
        f"INSERT INTO {SCHEMA}.practice_types (code, is_active) VALUES ($1, true)",
        [(code,) for code in CODES if code != without],
    )
    for name in EARLIER:
        await conn.execute(_half(name, 0))
    if case:
        await conn.execute(CASE_DDL)
        for name in CASE_MIGRATIONS:
            await conn.execute(_half(name, 0))
    if forward:
        await conn.execute(_half(M472, 0))
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "*")


async def _snapshot(conn) -> dict[str, list[dict]]:
    return {
        table: [dict(r) for r in await conn.fetch(f"SELECT * FROM {SCHEMA}.{table} ORDER BY 1, 2")]
        for table in TABLES
    }


async def _type_id(conn, code: str) -> int | None:
    return await conn.fetchval(f"SELECT id FROM {SCHEMA}.practice_types WHERE code = $1", code)


async def _link_active(conn) -> dict[tuple[str, str], bool]:
    return {
        (r["from_group"], r["to_group"]): r["active"]
        for r in await conn.fetch(f"SELECT * FROM {SCHEMA}.service_links")
    }


async def _card_rows(conn, code: str) -> list[dict]:
    return [
        dict(r)
        for r in await conn.fetch(
            f"SELECT d.* FROM {SCHEMA}.service_card_documents d "
            f"JOIN {SCHEMA}.practice_types pt ON pt.id = d.practice_type_id "
            f"WHERE pt.code = $1 ORDER BY d.sort_order",
            code,
        )
    ]


async def _has_card(conn, code: str) -> bool:
    return bool(
        await conn.fetchval(
            f"SELECT count(*) FROM {SCHEMA}.service_cards sc "
            f"JOIN {SCHEMA}.practice_types pt ON pt.id = sc.practice_type_id WHERE pt.code = $1",
            code,
        )
    )


def _without_a(snap: dict, a_id: int) -> dict:
    """The snapshot without the class A card, its rows and the type row (still there, unchanged)."""
    out = {t: list(rows) for t, rows in snap.items()}
    for table in ("service_cards", "service_card_documents"):
        out[table] = [r for r in out[table] if r["practice_type_id"] != a_id]
    return out


def _held_off(links: list[dict]) -> list[dict]:
    return [dict(r, active=False) if (r["from_group"], r["to_group"]) in HELD else r for r in links]


async def _practice(conn, code: str, status: str = "in_progress") -> int:
    return await conn.fetchval(
        f"INSERT INTO {SCHEMA}.practices (practice_type_id, status) VALUES ($1, $2) RETURNING id",
        await _type_id(conn, code),
        status,
    )


async def _slots(conn, practice: int) -> list[str]:
    rows = await conn.fetch(
        f"SELECT document_type FROM {SCHEMA}.practice_required_documents "
        f"WHERE practice_id = $1 ORDER BY id",
        practice,
    )
    return [r["document_type"] for r in rows]


async def _put(conn, practice: int, value: str) -> dict:
    return await answer_situation(conn, practice, "hosts_guests", value, USER)


async def _leads(conn, practice: int) -> dict:
    return await leads_to_for_practice(conn, practice, with_periods=False)


def _groups(read: dict) -> list[str]:
    return [link["to"]["key"] for link in read["links"]]


async def _edit_bc(conn, document_type: str, column: str, value) -> None:
    await conn.execute(
        f"UPDATE {SCHEMA}.service_card_documents d SET {column} = $3 "
        f"FROM {SCHEMA}.practice_types pt WHERE pt.id = d.practice_type_id "
        f"AND pt.code = $1 AND d.document_type = $2",
        ALCOHOL_BC,
        document_type,
        value,
    )


# ------------------------------------------------------------------ the forward half


@pytest.mark.asyncio
async def test_forward_switches_off_links_3_and_4_and_changes_no_other_link(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch)
    before = await _snapshot(db_tx)
    assert len(before["service_links"]) == 17
    assert all(r["active"] for r in before["service_links"])
    await db_tx.execute(_half(M472, 0))
    after = await _snapshot(db_tx)
    assert len(after["service_links"]) == 17
    assert after["service_links"] == _held_off(before["service_links"])
    assert sum(1 for r in after["service_links"] if not r["active"]) == 2
    assert after["service_link_conditions"] == before["service_link_conditions"]
    held_ids = {
        r["id"] for r in before["service_links"] if (r["from_group"], r["to_group"]) in HELD
    }
    assert {c["link_id"] for c in after["service_link_conditions"]} >= held_ids


@pytest.mark.asyncio
async def test_forward_holds_the_pair_and_not_every_link_into_the_two_groups(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch)
    other = await db_tx.fetchval(
        f"INSERT INTO {SCHEMA}.service_links (from_group, to_group, one_per, reason, source, "
        f"sort_order) VALUES ('hygiene_certificate', 'villa_certificate', 'case', 'Zz reason.', "
        f"'house', 99) RETURNING id"
    )
    await db_tx.execute(_half(M472, 0))
    assert (
        await db_tx.fetchval(f"SELECT active FROM {SCHEMA}.service_links WHERE id = $1", other)
        is True
    )
    held = await _link_active(db_tx)
    assert [held[key] for key in sorted(HELD)] == [False, False]


@pytest.mark.asyncio
async def test_forward_gives_class_a_an_active_company_card(db_tx, monkeypatch) -> None:
    await _arm(db_tx, monkeypatch, forward=True)
    card = await db_tx.fetchrow(
        f"SELECT sc.* FROM {SCHEMA}.service_cards sc "
        f"JOIN {SCHEMA}.practice_types pt ON pt.id = sc.practice_type_id WHERE pt.code = $1",
        ALCOHOL_A,
    )
    assert card is not None
    assert card["block"] == "company" and card["stage"] == "new"
    assert card["visa_type_code"] is None
    assert card["active"] is True
    assert card["updated_by"] == "migration_472"


@pytest.mark.asyncio
async def test_forward_writes_three_rows_equal_to_the_live_rows_of_class_bc(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch, forward=True)
    rows = await _card_rows(db_tx, ALCOHOL_A)
    live = {r["document_type"]: r for r in await _card_rows(db_tx, ALCOHOL_BC)}
    assert [r["sort_order"] for r in rows] == [1, 2, 3]
    assert [r["source"] for r in rows] == ["official", "house", "house"]
    for row, literal in zip(rows, CARD_ROWS, strict=True):
        document_type, label, text, provider, reuse, source, order = literal
        assert (
            row["document_type"],
            row["label"],
            row["client_text"],
            row["provider"],
            row["reuse"],
            row["source"],
            row["sort_order"],
        ) == (document_type, label, text, provider, reuse, source, order)
        assert row["condition_text"] is None and row["active"] is True
        assert row["created_by"] == "migration_472"
        twin = live[document_type]
        for column in ("label", "client_text", "provider", "reuse", "source", "condition_text"):
            assert row[column] == twin[column], column
        assert twin["active"] is True


@pytest.mark.asyncio
async def test_forward_writes_nothing_else(db_tx, monkeypatch) -> None:
    await _arm(db_tx, monkeypatch)
    seeded = [await _practice(db_tx, code) for code in (SETUP, ALCOHOL_BC, VILLA_SLS)]
    for practice in seeded:
        type_id = await db_tx.fetchval(
            f"SELECT practice_type_id FROM {SCHEMA}.practices WHERE id = $1", practice
        )
        await seed_required_documents_from_card(db_tx, practice, type_id, "staff")
    await _put(db_tx, seeded[0], "villa")
    before = await _snapshot(db_tx)
    a_id = await _type_id(db_tx, ALCOHOL_A)
    await db_tx.execute(_half(M472, 0))
    after = await _snapshot(db_tx)
    assert after["service_links"] == _held_off(before["service_links"])
    rest_before = {t: rows for t, rows in before.items() if t != "service_links"}
    rest_after = {t: rows for t, rows in _without_a(after, a_id).items() if t != "service_links"}
    assert rest_after == rest_before
    active = {r["code"]: r["is_active"] for r in after["practice_types"]}
    assert active[ALCOHOL_A] is True and active[ALCOHOL_BC] is True
    assert active[ALCOHOL_ABC] is False
    assert (
        await db_tx.fetchval(
            f"SELECT count(*) FROM {SCHEMA}.service_card_document_conditions c "
            f"JOIN {SCHEMA}.service_card_documents d ON d.id = c.document_id WHERE d.practice_type_id = $1",
            a_id,
        )
        == 0
    )


@pytest.mark.asyncio
async def test_forward_twice_changes_nothing(db_tx, monkeypatch) -> None:
    await _arm(db_tx, monkeypatch, forward=True)
    once = await _snapshot(db_tx)
    await db_tx.execute(_half(M472, 0))
    assert await _snapshot(db_tx) == once
    assert len(await _card_rows(db_tx, ALCOHOL_A)) == 3


# ------------------------------------------------------------------ the readers it changes


@pytest.mark.asyncio
async def test_seeding_a_class_a_practice_gives_the_three_slots_and_none_of_the_legacy_lines(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch)
    a_id = await _type_id(db_tx, ALCOHOL_A)
    first = await _practice(db_tx, ALCOHOL_A)
    assert await seed_required_documents_from_card(db_tx, first, a_id, "staff") is None
    assert await _slots(db_tx, first) == []
    await db_tx.execute(_half(M472, 0))
    second = await _practice(db_tx, ALCOHOL_A)
    assert await seed_required_documents_from_card(db_tx, second, a_id, "staff") == 3
    assert await _slots(db_tx, second) == KEYS
    labels = await db_tx.fetch(
        f"SELECT document_type, document_label, description "
        f"FROM {SCHEMA}.practice_required_documents WHERE practice_id = $1 ORDER BY id",
        second,
    )
    assert [(r["document_type"], r["document_label"], r["description"]) for r in labels] == [
        (row[0], row[1], row[2]) for row in CARD_ROWS
    ]


@pytest.mark.asyncio
async def test_seeding_keeps_a_slot_the_practice_already_holds(db_tx, monkeypatch) -> None:
    await _arm(db_tx, monkeypatch, forward=True)
    a_id = await _type_id(db_tx, ALCOHOL_A)
    practice = await _practice(db_tx, ALCOHOL_A)
    own = await db_tx.fetchval(
        f"INSERT INTO {SCHEMA}.practice_required_documents (practice_id, document_type, "
        f"document_label, status) VALUES ($1, $2, 'Zz own label', 'verified') RETURNING id",
        practice,
        NIB,
    )
    assert await seed_required_documents_from_card(db_tx, practice, a_id, "staff") == 3
    assert await _slots(db_tx, practice) == [NIB, APPOINTMENT, STANDARD]
    row = await db_tx.fetchrow(
        f"SELECT * FROM {SCHEMA}.practice_required_documents WHERE id = $1", own
    )
    assert row["document_label"] == "Zz own label" and row["status"] == "verified"


@pytest.mark.asyncio
@pytest.mark.parametrize("answer", ["villa", "hotel", "both"])
async def test_a_set_up_leads_to_neither_certificate_after_the_holds(
    db_tx, monkeypatch, answer
) -> None:
    await _arm(db_tx, monkeypatch)
    practice = await _practice(db_tx, SETUP)
    await db_tx.execute(
        f"INSERT INTO {SCHEMA}.practice_situation (practice_id, key, value, source, answered_by) "
        f"VALUES ($1, 'hosts_guests', $2, 'confirmed', $3)",
        practice,
        answer,
        USER,
    )
    before = await _leads(db_tx, practice)
    assert len(before["links"]) == 11
    certificates = {
        link["to"]["key"]: link["applies"]
        for link in before["links"]
        if link["to"]["key"] in ("villa_certificate", "hotel_certificate")
    }
    assert certificates == {
        "villa_certificate": "yes" if answer in ("villa", "both") else "no",
        "hotel_certificate": "yes" if answer in ("hotel", "both") else "no",
    }
    assert "hosts_guests" in {q["key"] for q in before["questions"]}
    await db_tx.execute(_half(M472, 0))
    after = await _leads(db_tx, practice)
    assert _groups(after) == NINE
    assert "alcohol_licence_a" in _groups(after)
    assert "hosts_guests" not in {q["key"] for q in after["questions"]}
    assert not {"villa_certificate", "hotel_certificate"} & set(_groups(after))


@pytest.mark.asyncio
async def test_hosts_guests_is_accepted_before_the_holds_and_refused_after_them(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch)
    practice = await _practice(db_tx, SETUP)
    await _put(db_tx, practice, "villa")
    await db_tx.execute(_half(M472, 0))
    with pytest.raises(CardDocumentRefused) as refused:
        await _put(db_tx, practice, "hotel")
    assert refused.value.code == "not_a_question"
    stored = await db_tx.fetchval(
        f"SELECT value FROM {SCHEMA}.practice_situation "
        f"WHERE practice_id = $1 AND key = 'hosts_guests'",
        practice,
    )
    assert stored == "villa"
    await db_tx.execute(_half(M472, 1))
    await _put(db_tx, practice, "hotel")
    assert (
        await db_tx.fetchval(
            f"SELECT value FROM {SCHEMA}.practice_situation "
            f"WHERE practice_id = $1 AND key = 'hosts_guests'",
            practice,
        )
        == "hotel"
    )
    assert (
        await db_tx.fetchval(
            f"SELECT count(*) FROM {SCHEMA}.situation_questions "
            f"WHERE key = 'hosts_guests' AND active"
        )
        == 1
    )


async def _case_world(conn) -> dict:
    """A set-up with a delivered NIB and a villa certificate practice with a pending NIB slot, in
    one case of one client."""
    client = await conn.fetchval(
        "INSERT INTO clients (full_name) VALUES ('Zz Holder') RETURNING id"
    )
    ids = {}
    for code, name in ((SETUP, "Zz Set-up"), (VILLA_SLS, "Zz Villa Certificate")):
        ids[code] = await conn.fetchval(
            "UPDATE practice_types SET name = $2 WHERE code = $1 RETURNING id", code, name
        )
    practices = {}
    for code in (SETUP, VILLA_SLS):
        practices[code] = await conn.fetchval(
            "INSERT INTO practices (client_id, practice_type_id, status, assigned_to) "
            "VALUES ($1, $2, 'in_progress', $3) RETURNING id",
            client,
            ids[code],
            USER,
        )
    case = await conn.fetchval(
        "INSERT INTO practice_cases (title, created_by) VALUES ('Zz Case', $1) RETURNING id", USER
    )
    for practice in practices.values():
        await conn.execute(
            "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, $3)",
            case,
            practice,
            USER,
        )
    slot = await conn.fetchval(
        "INSERT INTO practice_required_documents (practice_id, document_type, document_label, "
        "status) VALUES ($1, $2, 'Zz Label', 'pending') RETURNING id",
        practices[VILLA_SLS],
        NIB,
    )
    doc = await conn.fetchval(
        "INSERT INTO documents (client_id, practice_id, document_type, file_name, status) "
        "VALUES ($1, $2, 'nib', 'zz_result.pdf', 'active') RETURNING id",
        client,
        practices[SETUP],
    )
    await conn.execute(
        "INSERT INTO practice_delivery_slots (practice_id, service_code, slot_key, document_id, "
        "updated_by) VALUES ($1, 'zz', 'document_1', $2, $3)",
        practices[SETUP],
        doc,
        USER,
    )
    await conn.execute(
        "INSERT INTO practice_delivery_completions (practice_id, service_code, delivered_by) "
        "VALUES ($1, 'zz', $2)",
        practices[SETUP],
        USER,
    )
    return {
        "setup": practices[SETUP],
        "villa": practices[VILLA_SLS],
        "slot": slot,
        "doc": doc,
    }


async def _readers(conn, w: dict) -> tuple[list[tuple], list[tuple]]:
    waits = (await waits_for_practice(conn, w["villa"], None))["slots"]
    proposals = (await reuse_proposals_for_practice(conn, w["villa"], None))["proposals"]
    return (
        [(s["slot_id"], s["from_practice_id"]) for s in waits],
        [(p["slot_id"], p["from_practice_id"], p["document_id"]) for p in proposals],
    )


@pytest.mark.asyncio
async def test_a_villa_certificate_in_the_case_of_a_set_up_loses_the_wait_and_the_nib_proposal(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch, case=True)
    w = await _case_world(db_tx)
    on = ([(w["slot"], w["setup"])], [(w["slot"], w["setup"], w["doc"])])
    assert await _readers(db_tx, w) == on
    await db_tx.execute(_half(M472, 0))
    assert await _readers(db_tx, w) == ([], [])
    await db_tx.execute(_half(M472, 1))
    assert await _readers(db_tx, w) == on


# ------------------------------------------------------------------ the guards


@pytest.mark.asyncio
@pytest.mark.parametrize("card_active", [True, False])
async def test_a_card_that_exists_is_left_as_it_is(db_tx, monkeypatch, card_active) -> None:
    await _arm(db_tx, monkeypatch)
    a_id = await _type_id(db_tx, ALCOHOL_A)
    await db_tx.execute(
        f"INSERT INTO {SCHEMA}.service_cards (practice_type_id, block, stage, active, updated_by) "
        f"VALUES ($1, 'company', 'new', $2, 'someone')",
        a_id,
        card_active,
    )
    await db_tx.execute(
        f"INSERT INTO {SCHEMA}.service_card_documents (practice_type_id, document_type, label, "
        f"client_text, provider, reuse, source, sort_order, created_by) "
        f"VALUES ($1, 'zz_own_paper', 'Zz own', 'Zz own text', 'client', 'fresh', 'house', 1, 'someone')",
        a_id,
    )
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M472, 0))
    after = await _snapshot(db_tx)
    assert after["service_links"] == _held_off(before["service_links"])
    assert {t: r for t, r in after.items() if t != "service_links"} == {
        t: r for t, r in before.items() if t != "service_links"
    }
    assert [r["document_type"] for r in await _card_rows(db_tx, ALCOHOL_A)] == ["zz_own_paper"]
    held = await _link_active(db_tx)
    assert [held[key] for key in sorted(HELD)] == [False, False]


@pytest.mark.asyncio
@pytest.mark.parametrize("document_type", KEYS)
@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("client_text", "Zz drifted words."),
        ("active", False),
        ("condition_text", "only sometimes"),
        ("label", "Zz drifted label"),
        ("provider", "us"),
        ("reuse", "other"),
        ("source", "other"),
    ],
)
async def test_a_drifted_class_bc_row_writes_no_card_and_does_not_fail(
    db_tx, monkeypatch, document_type, column, value
) -> None:
    if value == "other":  # reuse and source take two values each: the one the row does not hold
        held = next(row for row in CARD_ROWS if row[0] == document_type)[
            4 if column == "reuse" else 5
        ]
        value = {
            "fresh": "client_file",
            "client_file": "fresh",
            "official": "house",
            "house": "official",
        }[held]
    await _arm(db_tx, monkeypatch)
    await _edit_bc(db_tx, document_type, column, value)
    await db_tx.execute(_half(M472, 0))
    assert not await _has_card(db_tx, ALCOHOL_A)
    assert await _card_rows(db_tx, ALCOHOL_A) == []
    held = await _link_active(db_tx)
    assert [held[key] for key in sorted(HELD)] == [False, False]


@pytest.mark.asyncio
@pytest.mark.parametrize("missing", ["type_a", "type_bc", "card_bc", "links"])
async def test_what_is_absent_is_skipped_and_the_rest_is_written(
    db_tx, monkeypatch, missing
) -> None:
    await _arm(
        db_tx,
        monkeypatch,
        without={"type_a": ALCOHOL_A, "type_bc": ALCOHOL_BC}.get(missing),
    )
    if missing == "card_bc":
        await db_tx.execute(
            f"DELETE FROM {SCHEMA}.service_cards WHERE practice_type_id = $1",
            await _type_id(db_tx, ALCOHOL_BC),
        )
    if missing == "links":
        await db_tx.execute(f"DELETE FROM {SCHEMA}.service_links")
    await db_tx.execute(_half(M472, 0))
    card_written = missing == "links"
    assert await _has_card(db_tx, ALCOHOL_A) is card_written
    assert len(await _card_rows(db_tx, ALCOHOL_A)) == (3 if card_written else 0)
    if missing == "links":
        assert await _link_active(db_tx) == {}
    else:
        held = await _link_active(db_tx)
        assert [held[key] for key in sorted(HELD)] == [False, False]


# ------------------------------------------------------------------ the rollback


@pytest.mark.asyncio
async def test_rollback_restores_the_state_before_and_a_second_one_changes_nothing(
    db_tx, monkeypatch
) -> None:
    await _arm(db_tx, monkeypatch)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M472, 0))
    await db_tx.execute(_half(M472, 1))
    assert await _snapshot(db_tx) == before
    await db_tx.execute(_half(M472, 1))
    assert await _snapshot(db_tx) == before


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "guard",
    [
        "fourth_row",
        "edited_row",
        "other_author",
        "inactive_card",
        "same_words_other_author",
        "row_switched_off",
        "rows_reordered",
        "edited_label",
        "edited_condition",
        "edited_provider",
        "edited_reuse",
        "edited_source",
    ],
)
async def test_rollback_keeps_a_card_somebody_changed(db_tx, monkeypatch, guard) -> None:
    await _arm(db_tx, monkeypatch, forward=True)
    a_id = await _type_id(db_tx, ALCOHOL_A)
    if guard == "fourth_row":
        await db_tx.execute(
            f"INSERT INTO {SCHEMA}.service_card_documents (practice_type_id, document_type, "
            f"label, client_text, provider, reuse, source, sort_order, created_by) "
            f"VALUES ($1, 'zz_added', 'Zz added', 'Zz text', 'client', 'fresh', 'house', 4, 'someone')",
            a_id,
        )
    elif guard == "edited_row":
        await db_tx.execute(
            f"UPDATE {SCHEMA}.service_card_documents SET client_text = 'Zz edited.' "
            f"WHERE practice_type_id = $1 AND document_type = $2",
            a_id,
            NIB,
        )
    elif guard == "other_author":
        await db_tx.execute(
            f"UPDATE {SCHEMA}.service_cards SET updated_by = 'someone' WHERE practice_type_id = $1",
            a_id,
        )
    elif guard in EDITED_COLUMNS:
        column, value = EDITED_COLUMNS[guard]
        await db_tx.execute(
            f"UPDATE {SCHEMA}.service_card_documents SET {column} = $3 "
            f"WHERE practice_type_id = $1 AND document_type = $2",
            a_id,
            NIB,
            value,
        )
    elif guard == "same_words_other_author":
        await db_tx.execute(
            f"UPDATE {SCHEMA}.service_card_documents SET created_by = 'someone' "
            f"WHERE practice_type_id = $1 AND document_type = $2",
            a_id,
            NIB,
        )
    elif guard == "row_switched_off":
        await db_tx.execute(
            f"UPDATE {SCHEMA}.service_card_documents SET active = false "
            f"WHERE practice_type_id = $1 AND document_type = $2",
            a_id,
            STANDARD,
        )
    elif guard == "rows_reordered":
        await db_tx.execute(
            f"UPDATE {SCHEMA}.service_card_documents "
            f"SET sort_order = CASE sort_order WHEN 1 THEN 2 WHEN 2 THEN 1 ELSE sort_order END "
            f"WHERE practice_type_id = $1",
            a_id,
        )
    else:
        await db_tx.execute(
            f"UPDATE {SCHEMA}.service_cards SET active = false WHERE practice_type_id = $1", a_id
        )
    kept = await _card_rows(db_tx, ALCOHOL_A)
    await db_tx.execute(_half(M472, 1))
    assert await _has_card(db_tx, ALCOHOL_A)
    assert await _card_rows(db_tx, ALCOHOL_A) == kept
    assert all((await _link_active(db_tx)).values())
    bc = await _card_rows(db_tx, ALCOHOL_BC)
    assert {row["document_type"] for row in bc} >= set(KEYS)


@pytest.mark.asyncio
async def test_rollback_keeps_off_a_link_whose_reason_was_reworded(db_tx, monkeypatch) -> None:
    await _arm(db_tx, monkeypatch, forward=True)
    await db_tx.execute(
        f"UPDATE {SCHEMA}.service_links SET reason = 'Zz reworded.' "
        f"WHERE from_group = 'company_setup' AND to_group = 'villa_certificate'"
    )
    await db_tx.execute(_half(M472, 1))
    active = await _link_active(db_tx)
    assert active[("company_setup", "villa_certificate")] is False
    assert active[("company_setup", "hotel_certificate")] is True
    reasons = {
        r["to_group"]: r["reason"]
        for r in await db_tx.fetch(f"SELECT * FROM {SCHEMA}.service_links")
        if r["to_group"] == "hotel_certificate"
    }
    assert reasons["hotel_certificate"] == REASONS["hotel_certificate"]


# ------------------------------------------------------------------ the file


def test_the_reasons_the_rollback_guards_are_the_ones_of_the_links() -> None:
    rollback = _half(M472, 1)
    for text in REASONS.values():
        assert text.replace("'", "''") in rollback


def test_the_file_has_its_header_one_marker_and_writes_only_three_tables() -> None:
    text = (MIGRATIONS / M472).read_text(encoding="utf-8")
    assert text.startswith("-- depends: 414, 426, 441\n")
    assert [line for line in text.splitlines() if line == MARK] == [MARK]
    forward = text.split(MARK)[0]
    assert not re.search(r"\b(DROP|TRUNCATE)\b", text)
    assert re.findall(r"\bDELETE FROM (\w+)", forward) == ["service_cards"]
    assert not [p for p in BaseMigration.DANGEROUS_PATTERNS if p in text.upper()]
    targets = set(re.findall(r"\b(?:INSERT INTO|UPDATE|DELETE FROM) (\w+)", text))
    assert targets == {"service_links", "service_cards", "service_card_documents"}
    assert "service_card_document_conditions" not in text
