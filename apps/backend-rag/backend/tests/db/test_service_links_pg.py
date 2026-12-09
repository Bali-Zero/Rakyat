"""What a practice leads to (D5a) on a real Postgres: migrations 396 to 411, 413 and 441 executed (not
parsed) in a scratch schema first on the search path, inside the rolled-back transaction, and the
read ``leads_to_for_practice`` that uses them.

Nothing here reads or writes the public tables, whatever they hold. The groups, the questions and
the links of the cases are the test's own (``zz_`` names) unless a case says it reads the seed.
Invented names only; the expectations are literals written here.
"""

from __future__ import annotations

import json
from pathlib import Path

import asyncpg
import pytest

from backend.app.core.config import settings
from backend.services.crm.service_links import asked_by_links, leads_to_for_practice

BACKEND = Path(__file__).resolve().parents[2]
MIGRATIONS = BACKEND / "db" / "migrations_v2"
FIXTURES = BACKEND / "tests" / "unit" / "services" / "crm" / "fixtures"
MARK = "-- === ROLLBACK ==="
SCHEMA = "zz_service_links"
EARLIER = (
    "396_service_cards.sql",
    "405_service_cards_held_batch_1.sql",
    "406_service_cards_batch_1_followup.sql",
    "408_service_cards_held_batch_2.sql",
    "409_service_cards_wording.sql",
    "411_service_cards_batch_3.sql",
    "413_situation.sql",
)
M441 = "441_service_links.sql"
M442 = "442_practice_link_decisions.sql"
M443 = "443_practice_link_openings.sql"
DDL = (
    f"""
CREATE TABLE {SCHEMA}.practice_types (
    id serial PRIMARY KEY, code varchar UNIQUE, name text, is_active boolean
)
""",
    f"""
CREATE TABLE {SCHEMA}.practices (
    id serial PRIMARY KEY,
    practice_type_id integer REFERENCES {SCHEMA}.practice_types(id),
    status varchar(50) NOT NULL DEFAULT 'in_progress',
    client_notification_sent boolean DEFAULT false,
    created_by varchar(255),
    assigned_to varchar(255),
    updated_at timestamptz DEFAULT now()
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
    uploaded_by_client boolean DEFAULT false,
    uploaded_file_id integer,
    uploaded_at timestamptz,
    client_notes text,
    team_member_notes text,
    status varchar(20) DEFAULT 'pending',
    created_by varchar(255),
    created_at timestamptz DEFAULT now(),
    updated_at timestamptz DEFAULT now(),
    UNIQUE (practice_id, document_type)
)
""",
)
CARD_FIXTURES = (
    "visa_cards_seed.json",
    "visa_cards_batch1.json",
    "visa_cards_batch1_followup.json",
    "visa_cards_batch2.json",
    "visa_cards_batch3.json",
)
CARD_CODES = sorted(
    {
        card["code"]
        for name in CARD_FIXTURES
        for card in json.loads((FIXTURES / name).read_text(encoding="utf-8"))["cards"]
    }
)
ARMED = ",".join(CARD_CODES)
ANSWERS_YN = json.dumps([{"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}])


def _half(name: str, index: int = 0) -> str:
    return (MIGRATIONS / name).read_text(encoding="utf-8").split(MARK)[index]


async def build(
    conn: asyncpg.Connection,
    *,
    extra_codes: tuple[str, ...] = (),
    only_codes: tuple[str, ...] | None = None,
    decisions: bool = True,
    openings: bool = False,
    duty_kinds: bool = True,
) -> None:
    """The scratch schema with the cards, the situation and the links (the seed is in it) and,
    unless ``decisions`` is False, the decisions on links of 442 and, when ``openings`` is True, the
    openings of 443. An empty ``duty_kinds`` of its own (unless 468 is to create it) keeps the reads of the
    period links from finding the public one on the search path."""
    await conn.execute(f"CREATE SCHEMA {SCHEMA}")
    await conn.execute(f"SET LOCAL search_path TO {SCHEMA}, public")
    for ddl in DDL:
        await conn.execute(ddl)
    if duty_kinds:
        await conn.execute(
            f"CREATE TABLE {SCHEMA}.duty_kinds "
            "(key varchar(40) PRIMARY KEY, unit text NOT NULL, rule_ids text[] NOT NULL)"
        )
    await conn.executemany(
        f"INSERT INTO {SCHEMA}.practice_types (code, name, is_active) VALUES ($1::varchar, $1::text, true)",
        [
            (code,)
            for code in sorted(
                set(only_codes) if only_codes is not None else {*CARD_CODES, *extra_codes}
            )
        ],
    )
    for name in EARLIER:
        await conn.execute(_half(name))
    await conn.execute(_half(M441))
    if decisions:
        await conn.execute(_half(M442))
    if openings:
        await conn.execute(_half(M443))


async def arm(conn: asyncpg.Connection, monkeypatch, *, extra_codes: tuple[str, ...] = ()) -> None:
    await build(conn, extra_codes=extra_codes)
    monkeypatch.setattr(settings, "service_cards_seeding_codes", ARMED)


async def type_id(conn, code: str, *, name: str | None = None, active: bool = True) -> int:
    return await conn.fetchval(
        "INSERT INTO practice_types (code, name, is_active) VALUES ($1, $2, $3) "
        "ON CONFLICT (code) DO UPDATE SET name = EXCLUDED.name, is_active = EXCLUDED.is_active "
        "RETURNING id",
        code,
        name or code,
        active,
    )


async def question(conn, key: str, sort: int, *, active: bool = True) -> None:
    await conn.execute(
        "INSERT INTO situation_questions (key, question, answers, fact_of, sort_order, active) "
        "VALUES ($1, $2, $3::jsonb, 'company', $4, $5)",
        key,
        f"Question {key}?",
        ANSWERS_YN,
        sort,
        active,
    )


async def group(conn, key: str, *members: int) -> None:
    await conn.execute("INSERT INTO service_groups (key, label) VALUES ($1, $2)", key, f"L {key}")
    for member in members:
        await conn.execute(
            "INSERT INTO service_group_members (group_key, practice_type_id) VALUES ($1, $2)",
            key,
            member,
        )


async def link(
    conn,
    origin: str,
    target: str,
    *,
    sort: int = 1,
    active: bool = True,
    conditions: tuple[tuple[str, list[str]], ...] = (),
) -> int:
    link_id = await conn.fetchval(
        "INSERT INTO service_links (from_group, to_group, one_per, reason, source, sort_order, "
        "active) VALUES ($1, $2, 'case', $3, 'house', $4, $5) RETURNING id",
        origin,
        target,
        f"Reason {origin} to {target}.",
        sort,
        active,
    )
    for key, answers in conditions:
        await conn.execute(
            "INSERT INTO service_link_conditions (link_id, key, answers) VALUES ($1, $2, $3)",
            link_id,
            key,
            answers,
        )
    return link_id


async def practice(conn, code_or_id, status: str = "in_progress") -> int:
    tid = (
        code_or_id
        if isinstance(code_or_id, int) or code_or_id is None
        else await conn.fetchval("SELECT id FROM practice_types WHERE code = $1", code_or_id)
    )
    return await conn.fetchval(
        "INSERT INTO practices (practice_type_id, status) VALUES ($1, $2) RETURNING id", tid, status
    )


async def answer(conn, practice_id: int, key: str, value: str, source: str = "confirmed") -> None:
    await conn.execute(
        "INSERT INTO practice_situation (practice_id, key, value, source) VALUES ($1, $2, $3, $4)",
        practice_id,
        key,
        value,
        source,
    )


def _applies(read: dict) -> dict[str, tuple[str, list[str]]]:
    return {link["to"]["key"]: (link["applies"], link["waits_for"]) for link in read["links"]}


# ------------------------------------------------------------------ nothing to lead to


@pytest.mark.asyncio
async def test_a_practice_whose_type_is_in_no_from_group_gets_two_empty_lists(db_tx) -> None:
    await build(db_tx)
    alone = await type_id(db_tx, "zz_alone")
    nothing = {"questions": [], "links": [], "closed": False, "can_act": False}
    assert await leads_to_for_practice(db_tx, await practice(db_tx, alone)) == nothing
    assert await leads_to_for_practice(db_tx, await practice(db_tx, None)) == nothing
    assert await leads_to_for_practice(db_tx, 2_000_000_000) is None


# ------------------------------------------------------------------ the seed, read through a practice


@pytest.mark.asyncio
async def test_a_practice_of_a_seeded_group_gets_its_links_in_order_unknown_until_answered(
    db_tx,
) -> None:
    await build(db_tx, extra_codes=SEEDED_TYPE_CODES)
    read = await leads_to_for_practice(db_tx, await practice(db_tx, "company_pt_pma"))
    assert [link["to"]["key"] for link in read["links"]] == SEEDED_FROM_SETUP
    by_to = _applies(read)
    # No condition: yes, nothing awaited. One condition: unknown, waiting for its key.
    assert by_to["investment_report"] == ("yes", [])
    assert by_to["annual_company_tax"] == ("yes", []) and by_to["monthly_tax"] == ("yes", [])
    assert by_to["investor_permit"] == ("unknown", ["foreign_shareholder_stays"])
    assert by_to["hygiene_certificate"] == ("unknown", ["runs_food_outlet"])
    assert [q["key"] for q in read["questions"]] == [
        "foreign_shareholder_stays",
        "runs_food_outlet",
        "sells_alcohol",
        "hosts_guests",
        "has_employees",
    ]
    assert all(q["value"] is None and q["source"] is None for q in read["questions"])
    assert [a["value"] for a in read["questions"][2]["answers"]] == [
        "no",
        "class_a",
        "class_bc",
        "all",
    ]
    investor = next(link for link in read["links"] if link["to"]["key"] == "investor_permit")
    assert [t["code"] for t in investor["to"]["types"]] == [
        "kitas_investor_2yr_offshore",
        "kitas_investor_2yr_onshore",
    ]


SEEDED_TYPE_CODES = (
    "company_pt_pma",
    "kitas_investor_2yr_offshore",
    "kitas_investor_2yr_onshore",
    "company_slhs",
    "company_sls_villa",
    "company_sls_hotel",
    "company_alcohol_a",
    "company_alcohol_bc",
    "tax_npwpd_registration",
    "tax_bpjs_employee",
    "tax_lkpm_yearly",
    "tax_annual_company",
    "tax_monthly_basic_0_50",
    "tax_monthly_bundled_400_plus",
)
SEEDED_FROM_SETUP = [
    "investor_permit",
    "hygiene_certificate",
    "villa_certificate",
    "hotel_certificate",
    "alcohol_licence_bc",
    "alcohol_licence_a",
    "regional_tax_registration",
    "social_security_registration",
    "investment_report",
    "annual_company_tax",
    "monthly_tax",
]


# ------------------------------------------------------------------ what decides a link


async def _one_condition_world(db_tx) -> tuple[int, int]:
    await build(db_tx)
    await question(db_tx, "zz_q1", 101)
    source = await type_id(db_tx, "zz_from_type")
    target = await type_id(db_tx, "zz_to_type")
    await group(db_tx, "zz_from", source)
    await group(db_tx, "zz_to", target)
    await link(db_tx, "zz_from", "zz_to", conditions=(("zz_q1", ["yes"]),))
    return source, target


@pytest.mark.asyncio
async def test_a_confirmed_answer_decides_and_a_proposed_one_decides_nothing(db_tx) -> None:
    source, _ = await _one_condition_world(db_tx)
    inside = await practice(db_tx, source)
    await answer(db_tx, inside, "zz_q1", "yes")
    assert _applies(await leads_to_for_practice(db_tx, inside)) == {"zz_to": ("yes", [])}

    outside = await practice(db_tx, source)
    await answer(db_tx, outside, "zz_q1", "no")
    assert _applies(await leads_to_for_practice(db_tx, outside)) == {"zz_to": ("no", [])}

    proposed = await practice(db_tx, source)
    await answer(db_tx, proposed, "zz_q1", "yes", source="proposed")
    read = await leads_to_for_practice(db_tx, proposed)
    assert _applies(read) == {"zz_to": ("unknown", ["zz_q1"])}
    (asked,) = read["questions"]
    assert (asked["key"], asked["value"], asked["source"]) == ("zz_q1", "yes", "proposed")

    contradicted = await practice(db_tx, source)
    await answer(db_tx, contradicted, "zz_q1", "no", source="proposed")
    assert _applies(await leads_to_for_practice(db_tx, contradicted)) == {
        "zz_to": ("unknown", ["zz_q1"])
    }


@pytest.mark.asyncio
async def test_a_link_with_two_conditions_needs_both_and_is_denied_by_either(db_tx) -> None:
    await build(db_tx)
    await question(db_tx, "zz_q1", 101)
    await question(db_tx, "zz_q2", 102)
    source = await type_id(db_tx, "zz_from_type")
    await group(db_tx, "zz_from", source)
    await group(db_tx, "zz_to", await type_id(db_tx, "zz_to_type"))
    await link(db_tx, "zz_from", "zz_to", conditions=(("zz_q2", ["yes"]), ("zz_q1", ["yes"])))

    both = await practice(db_tx, source)
    await answer(db_tx, both, "zz_q1", "yes")
    await answer(db_tx, both, "zz_q2", "yes")
    assert _applies(await leads_to_for_practice(db_tx, both)) == {"zz_to": ("yes", [])}

    one_outside = await practice(db_tx, source)
    await answer(db_tx, one_outside, "zz_q1", "no")
    await answer(db_tx, one_outside, "zz_q2", "yes")
    assert _applies(await leads_to_for_practice(db_tx, one_outside)) == {"zz_to": ("no", [])}

    outside_and_missing = await practice(db_tx, source)
    await answer(db_tx, outside_and_missing, "zz_q2", "no")
    assert _applies(await leads_to_for_practice(db_tx, outside_and_missing)) == {
        "zz_to": ("no", ["zz_q1"])
    }

    one_missing = await practice(db_tx, source)
    await answer(db_tx, one_missing, "zz_q2", "yes")
    read = await leads_to_for_practice(db_tx, one_missing)
    assert _applies(read) == {"zz_to": ("unknown", ["zz_q1"])}
    assert [q["key"] for q in read["questions"]] == ["zz_q1", "zz_q2"]

    nothing = await practice(db_tx, source)
    assert _applies(await leads_to_for_practice(db_tx, nothing)) == {
        "zz_to": ("unknown", ["zz_q1", "zz_q2"])
    }


# ------------------------------------------------------------------ what is left out, and the types


@pytest.mark.asyncio
async def test_the_target_types_are_the_active_ones_by_name_and_empty_targets_are_left_out(
    db_tx,
) -> None:
    await build(db_tx)
    source = await type_id(db_tx, "zz_from_type")
    await group(db_tx, "zz_from", source)
    bravo = await type_id(db_tx, "zz_bravo", name="Bravo")
    alpha = await type_id(db_tx, "zz_alpha", name="Alpha")
    same_name_late = await type_id(db_tx, "zz_alpha_two", name="Alpha")
    gone = await type_id(db_tx, "zz_gone", name="Aaa", active=False)
    await group(db_tx, "zz_to", bravo, same_name_late, alpha, gone)
    await group(db_tx, "zz_dead", await type_id(db_tx, "zz_dead_type", active=False))
    await group(db_tx, "zz_empty")
    await link(db_tx, "zz_from", "zz_to", sort=2)
    await link(db_tx, "zz_from", "zz_dead", sort=1)
    await link(db_tx, "zz_from", "zz_empty", sort=3)
    read = await leads_to_for_practice(db_tx, await practice(db_tx, source))
    (only,) = read["links"]
    assert only["to"]["key"] == "zz_to" and only["to"]["label"] == "L zz_to"
    assert [(t["code"], t["name"]) for t in only["to"]["types"]] == [
        ("zz_alpha", "Alpha"),
        ("zz_alpha_two", "Alpha"),
        ("zz_bravo", "Bravo"),
    ]
    assert [t["id"] for t in only["to"]["types"]] == [alpha, same_name_late, bravo]


@pytest.mark.asyncio
async def test_an_inactive_link_and_a_link_on_a_switched_off_question_are_left_out(
    db_tx,
) -> None:
    await build(db_tx)
    await question(db_tx, "zz_on", 101)
    await question(db_tx, "zz_off", 102, active=False)
    source = await type_id(db_tx, "zz_from_type")
    await group(db_tx, "zz_from", source)
    for key in ("zz_t1", "zz_t2", "zz_t3"):
        await group(db_tx, key, await type_id(db_tx, f"{key}_type"))
    await link(db_tx, "zz_from", "zz_t1", sort=1, active=False)
    await link(db_tx, "zz_from", "zz_t2", sort=2, conditions=(("zz_off", ["yes"]),))
    await link(
        db_tx, "zz_from", "zz_t3", sort=3, conditions=(("zz_on", ["yes"]), ("zz_off", ["yes"]))
    )
    await group(db_tx, "zz_live", await type_id(db_tx, "zz_live_type"))
    await link(db_tx, "zz_from", "zz_live", sort=5, conditions=(("zz_on", ["yes"]),))
    read = await leads_to_for_practice(db_tx, await practice(db_tx, source))
    assert [link["to"]["key"] for link in read["links"]] == ["zz_live"]
    assert [q["key"] for q in read["questions"]] == ["zz_on"]


@pytest.mark.asyncio
async def test_links_come_by_sort_order_then_id_and_a_type_in_two_groups_gets_both(
    db_tx,
) -> None:
    await build(db_tx)
    both = await type_id(db_tx, "zz_both_type")
    await group(db_tx, "zz_first", both)
    await group(db_tx, "zz_second", both)
    for key in ("zz_a", "zz_b", "zz_c"):
        await group(db_tx, key, await type_id(db_tx, f"{key}_type"))
    await link(db_tx, "zz_second", "zz_c", sort=1)
    await link(db_tx, "zz_first", "zz_b", sort=2)
    await link(db_tx, "zz_first", "zz_a", sort=2)
    read = await leads_to_for_practice(db_tx, await practice(db_tx, both))
    assert [link["to"]["key"] for link in read["links"]] == ["zz_c", "zz_b", "zz_a"]

    completed = await practice(db_tx, both, status="completed")
    assert await leads_to_for_practice(db_tx, completed) == {**read, "closed": False}
    cancelled = await practice(db_tx, both, status="cancelled")
    assert await leads_to_for_practice(db_tx, cancelled) == {**read, "closed": True}


@pytest.mark.asyncio
async def test_asked_by_links_looks_at_the_type_and_at_active_links_only(db_tx) -> None:
    await build(db_tx)
    await question(db_tx, "zz_q1", 101)
    inside = await type_id(db_tx, "zz_inside_type")
    outside = await type_id(db_tx, "zz_outside_type")
    await group(db_tx, "zz_from", inside)
    await group(db_tx, "zz_other", outside)
    await group(db_tx, "zz_to", await type_id(db_tx, "zz_to_type"))
    live = await link(db_tx, "zz_from", "zz_to", conditions=(("zz_q1", ["yes"]),))
    assert await asked_by_links(db_tx, inside, "zz_q1") is True
    assert await asked_by_links(db_tx, inside, "zz_q2") is False
    assert await asked_by_links(db_tx, outside, "zz_q1") is False
    assert await asked_by_links(db_tx, None, "zz_q1") is False
    await db_tx.execute("UPDATE service_links SET active = false WHERE id = $1", live)
    assert await asked_by_links(db_tx, inside, "zz_q1") is False
