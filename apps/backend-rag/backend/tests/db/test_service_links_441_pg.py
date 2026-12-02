"""Migration 441 (the service links) executed on a real Postgres, in the scratch schema of
``test_service_links_pg.py``: its tables and checks, the seed (compared with literals written here
from the compiled list ``LINKS.md``, not read from the migration), a database that lacks some of
the type codes, the rollback and a second forward. Invented mailboxes only; nothing public is touched.
"""

from __future__ import annotations

import re

import asyncpg
import pytest

from backend.tests.db.test_service_links_pg import (
    CARD_CODES,
    EARLIER,
    M441,
    MIGRATIONS,
    SCHEMA,
    _half,
    answer,
    build,
    practice,
    type_id,
)

NEW_KEYS = [
    "foreign_shareholder_stays",
    "runs_food_outlet",
    "sells_alcohol",
    "hosts_guests",
    "has_employees",
    "brings_family",
]

# The six questions: (key, question, fact_of, sort_order, answers).
QUESTIONS = [
    (
        "foreign_shareholder_stays",
        "Will a foreign shareholder of the company live in Indonesia?",
        "company",
        14,
        [
            {
                "value": "yes",
                "label": "Yes",
            },
            {
                "value": "no",
                "label": "No",
            },
        ],
    ),
    (
        "runs_food_outlet",
        "Does the business run a restaurant, a café or a catering service?",
        "company",
        15,
        [
            {
                "value": "yes",
                "label": "Yes",
            },
            {
                "value": "no",
                "label": "No",
            },
        ],
    ),
    (
        "sells_alcohol",
        "Will the business sell alcoholic drinks to be drunk on its premises?",
        "company",
        16,
        [
            {
                "value": "no",
                "label": "No",
            },
            {
                "value": "class_a",
                "label": "Yes, class A only",
            },
            {
                "value": "class_bc",
                "label": "Yes, classes B and C",
            },
            {
                "value": "all",
                "label": "Yes, classes A, B and C",
            },
        ],
    ),
    (
        "hosts_guests",
        "Does the business operate a villa, guest house or hotel that hosts paying guests overnight?",
        "company",
        17,
        [
            {
                "value": "no",
                "label": "No",
            },
            {
                "value": "villa",
                "label": "Yes, a villa or guest house",
            },
            {
                "value": "hotel",
                "label": "Yes, a hotel",
            },
            {
                "value": "both",
                "label": "Yes, both a villa or guest house and a hotel",
            },
        ],
    ),
    (
        "has_employees",
        "Does the company employ staff?",
        "company",
        18,
        [
            {
                "value": "yes",
                "label": "Yes",
            },
            {
                "value": "no",
                "label": "No",
            },
        ],
    ),
    (
        "brings_family",
        "Does the permit holder bring family members to Indonesia?",
        "person",
        19,
        [
            {
                "value": "yes",
                "label": "Yes",
            },
            {
                "value": "no",
                "label": "No",
            },
        ],
    ),
]

GROUPS = {
    "company_setup": "Company set-up (PT PMA)",
    "investor_permit": "Investor permit (KITAS)",
    "work_permit": "Work permit (KITAS)",
    "dependent_permit": "Dependent permit (KITAS)",
    "hygiene_certificate": "Hygiene certificate (SLHS)",
    "villa_certificate": "Health-fitness certificate of a villa (SLS)",
    "hotel_certificate": "Health-fitness certificate of a hotel (SLS)",
    "alcohol_licence_a": "Alcohol licence, class A",
    "alcohol_licence_bc": "Alcohol licence, classes B and C",
    "regional_tax_registration": "Regional tax registration (NPWPD)",
    "social_security_registration": "Social security registration (BPJS)",
    "investment_report": "Investment activity report (LKPM)",
    "annual_company_tax": "Annual company tax",
    "monthly_tax": "Monthly tax",
    "personal_tax_number": "Personal tax number (NPWP)",
}

MEMBERS = [
    (
        "company_setup",
        "company_pt_pma",
    ),
    (
        "investor_permit",
        "kitas_investor_2yr_offshore",
    ),
    (
        "investor_permit",
        "kitas_investor_2yr_onshore",
    ),
    (
        "work_permit",
        "kitas_working_offshore",
    ),
    (
        "work_permit",
        "kitas_working_onshore",
    ),
    (
        "dependent_permit",
        "kitas_dependent_1yr_offshore",
    ),
    (
        "dependent_permit",
        "kitas_dependent_1yr_onshore",
    ),
    (
        "dependent_permit",
        "kitas_dependent_2yr_offshore",
    ),
    (
        "dependent_permit",
        "kitas_dependent_2yr_onshore",
    ),
    (
        "hygiene_certificate",
        "company_slhs",
    ),
    (
        "villa_certificate",
        "company_sls_villa",
    ),
    (
        "hotel_certificate",
        "company_sls_hotel",
    ),
    (
        "alcohol_licence_a",
        "company_alcohol_a",
    ),
    (
        "alcohol_licence_bc",
        "company_alcohol_bc",
    ),
    (
        "regional_tax_registration",
        "tax_npwpd_registration",
    ),
    (
        "social_security_registration",
        "tax_bpjs_employee",
    ),
    (
        "investment_report",
        "tax_lkpm_yearly",
    ),
    (
        "annual_company_tax",
        "tax_annual_company",
    ),
    (
        "annual_company_tax",
        "tax_annual_company_zero",
    ),
    (
        "annual_company_tax",
        "tax_annual_reporting",
    ),
    (
        "annual_company_tax",
        "tax_annual_pkg_a",
    ),
    (
        "annual_company_tax",
        "tax_annual_pkg_b",
    ),
    (
        "annual_company_tax",
        "tax_annual_pkg_c",
    ),
    (
        "annual_company_tax",
        "tax_annual_pkg_d",
    ),
    (
        "monthly_tax",
        "tax_monthly_basic_0_50",
    ),
    (
        "monthly_tax",
        "tax_monthly_basic_50_100",
    ),
    (
        "monthly_tax",
        "tax_monthly_basic_100_150",
    ),
    (
        "monthly_tax",
        "tax_monthly_basic_150_200",
    ),
    (
        "monthly_tax",
        "tax_monthly_basic_200_250",
    ),
    (
        "monthly_tax",
        "tax_monthly_basic_250_300",
    ),
    (
        "monthly_tax",
        "tax_monthly_basic_300_350",
    ),
    (
        "monthly_tax",
        "tax_monthly_basic_350_400",
    ),
    (
        "monthly_tax",
        "tax_monthly_basic_400_plus",
    ),
    (
        "monthly_tax",
        "tax_monthly_bundled_0_50",
    ),
    (
        "monthly_tax",
        "tax_monthly_bundled_50_100",
    ),
    (
        "monthly_tax",
        "tax_monthly_bundled_100_150",
    ),
    (
        "monthly_tax",
        "tax_monthly_bundled_150_200",
    ),
    (
        "monthly_tax",
        "tax_monthly_bundled_200_250",
    ),
    (
        "monthly_tax",
        "tax_monthly_bundled_250_300",
    ),
    (
        "monthly_tax",
        "tax_monthly_bundled_300_350",
    ),
    (
        "monthly_tax",
        "tax_monthly_bundled_350_400",
    ),
    (
        "monthly_tax",
        "tax_monthly_bundled_400_plus",
    ),
    (
        "personal_tax_number",
        "tax_npwp_personal_coretax",
    ),
]
MEMBER_CODES = tuple(code for _, code in MEMBERS)

# (from, to, one_per, period, earliest, needs, reason, source, sort_order)
LINKS = [
    (
        "company_setup",
        "investor_permit",
        "person",
        None,
        "After the ministry's decree approving the company",
        "establishment_decree",
        "For a foreign shareholder who will live in Indonesia and personally holds shares worth at least IDR 10 billion registered with the investment ministry: the stay permit tied to those shares.",
        "official",
        1,
    ),
    (
        "company_setup",
        "hygiene_certificate",
        "case",
        None,
        "After the business number (NIB)",
        "company_nib",
        "For a restaurant, a café or a catering service: the hygiene certificate (SLHS) of the premises; a micro café may qualify with the HSP label instead. The kitchen of a villa or hotel that holds the health-fitness certificate (SLS) under the same management and at the same location does not need it.",
        "official",
        2,
    ),
    (
        "company_setup",
        "villa_certificate",
        "case",
        None,
        "After the business number (NIB)",
        "company_nib",
        "Consider the accommodation's health-fitness certificate (SLS). The quoted official requirement covers villas (KBLI 55203); confirm applicability for a guest house.",
        "official",
        3,
    ),
    (
        "company_setup",
        "hotel_certificate",
        "case",
        None,
        "After the business number (NIB)",
        "company_nib",
        "Consider the hotel's health-fitness certificate (SLS). The quoted official requirement covers two-star hotels (KBLI 55104); confirm applicability for other hotel classes.",
        "official",
        4,
    ),
    (
        "company_setup",
        "alcohol_licence_bc",
        "case",
        None,
        "After the business number (NIB)",
        "company_nib",
        "For a business that sells class B and C alcoholic drinks to be drunk on its premises.",
        "house",
        5,
    ),
    (
        "company_setup",
        "alcohol_licence_a",
        "case",
        None,
        None,
        None,
        "For a business that sells class A alcoholic drinks to be drunk on its premises: a practice of its own, separate from classes B and C.",
        "house",
        6,
    ),
    (
        "company_setup",
        "regional_tax_registration",
        "case",
        None,
        "After the business number (NIB)",
        None,
        "For a restaurant, a café or a catering service: the regional tax registration (NPWPD).",
        "official",
        7,
    ),
    (
        "company_setup",
        "social_security_registration",
        "case",
        None,
        "When the first employee starts",
        None,
        "For a company that employs staff: the registration with BPJS.",
        "house",
        8,
    ),
    (
        "company_setup",
        "investment_report",
        "period",
        "year",
        None,
        None,
        "The company's investment activity report (LKPM), sold here as a yearly report; the regulation sets every six months for a small business and every quarter for a medium or large one (Permen BKPM 5/2025 Pasal 286).",
        "official",
        9,
    ),
    (
        "company_setup",
        "annual_company_tax",
        "period",
        "year",
        None,
        None,
        "The company's annual tax return.",
        "house",
        10,
    ),
    (
        "company_setup",
        "monthly_tax",
        "case",
        None,
        None,
        None,
        "The company's monthly tax reporting.",
        "house",
        11,
    ),
    (
        "villa_certificate",
        "regional_tax_registration",
        "case",
        None,
        None,
        None,
        "For accommodation rented to guests: the regional tax registration (NPWPD).",
        "official",
        14,
    ),
    (
        "hotel_certificate",
        "regional_tax_registration",
        "case",
        None,
        None,
        None,
        "For accommodation rented to guests: the regional tax registration (NPWPD).",
        "official",
        15,
    ),
    (
        "investor_permit",
        "dependent_permit",
        "person",
        None,
        "For an offshore dependent application, once the holder's limited-stay visa or stay permit is issued; for an onshore application, once the holder's stay permit is issued.",
        "family_member_permit",
        "For the family members who join the permit holder.",
        "house",
        16,
    ),
    (
        "investor_permit",
        "personal_tax_number",
        "person",
        None,
        "Once the permit is issued",
        "current_stay_permit",
        "A personal tax number (NPWP) for the permit holder.",
        "house",
        17,
    ),
    (
        "work_permit",
        "dependent_permit",
        "person",
        None,
        "For an offshore dependent application, once the holder's limited-stay visa or stay permit is issued; for an onshore application, once the holder's stay permit is issued.",
        "family_member_permit",
        "For the family members who join the permit holder.",
        "house",
        18,
    ),
    (
        "work_permit",
        "personal_tax_number",
        "person",
        None,
        "Once the permit is issued",
        "current_stay_permit",
        "A personal tax number (NPWP) for the permit holder.",
        "house",
        19,
    ),
]

# (from, to, key, answers)
CONDITIONS = [
    (
        "company_setup",
        "investor_permit",
        "foreign_shareholder_stays",
        [
            "yes",
        ],
    ),
    (
        "company_setup",
        "hygiene_certificate",
        "runs_food_outlet",
        [
            "yes",
        ],
    ),
    (
        "company_setup",
        "villa_certificate",
        "hosts_guests",
        [
            "villa",
            "both",
        ],
    ),
    (
        "company_setup",
        "hotel_certificate",
        "hosts_guests",
        [
            "hotel",
            "both",
        ],
    ),
    (
        "company_setup",
        "alcohol_licence_bc",
        "sells_alcohol",
        [
            "class_bc",
            "all",
        ],
    ),
    (
        "company_setup",
        "alcohol_licence_a",
        "sells_alcohol",
        [
            "class_a",
            "all",
        ],
    ),
    (
        "company_setup",
        "regional_tax_registration",
        "runs_food_outlet",
        [
            "yes",
        ],
    ),
    (
        "company_setup",
        "social_security_registration",
        "has_employees",
        [
            "yes",
        ],
    ),
    (
        "investor_permit",
        "dependent_permit",
        "brings_family",
        [
            "yes",
        ],
    ),
    (
        "work_permit",
        "dependent_permit",
        "brings_family",
        [
            "yes",
        ],
    ),
]

TABLES = ("service_groups", "service_group_members", "service_links", "service_link_conditions")


async def _links(conn) -> list[tuple]:
    rows = await conn.fetch(
        "SELECT from_group, to_group, one_per, period, earliest, needs_document_type, reason, "
        "source, sort_order FROM service_links ORDER BY sort_order"
    )
    return [tuple(r.values()) for r in rows]


async def _present(conn, name: str) -> bool:
    return await conn.fetchval("SELECT to_regclass($1) IS NOT NULL", f"{SCHEMA}.{name}")


@pytest.mark.asyncio
async def test_the_forward_half_creates_the_four_tables_with_their_keys_and_checks(db_tx) -> None:
    await build(db_tx, decisions=False)
    for name in TABLES:
        assert await _present(db_tx, name), name
    keys = {
        (
            r["relname"],
            r["contype"].decode() if isinstance(r["contype"], bytes) else r["contype"],
            r["pg_get_constraintdef"],
        )
        for r in await db_tx.fetch(
            "SELECT c.relname, k.contype, pg_get_constraintdef(k.oid) FROM pg_constraint k "
            "JOIN pg_class c ON c.oid = k.conrelid "
            "WHERE c.relnamespace = (SELECT oid FROM pg_namespace WHERE nspname = $1) "
            "AND c.relname = ANY($2::text[]) AND k.contype IN ('p', 'u', 'f')",
            SCHEMA,
            list(TABLES),
        )
    }
    assert ("service_groups", "p", "PRIMARY KEY (key)") in keys
    assert ("service_group_members", "p", "PRIMARY KEY (group_key, practice_type_id)") in keys
    assert ("service_links", "u", "UNIQUE (from_group, to_group)") in keys
    assert ("service_link_conditions", "p", "PRIMARY KEY (link_id, key)") in keys
    foreign = {
        (rel, definition.split(" REFERENCES ")[1].split(" ON ")[0])
        for rel, kind, definition in keys
        if kind == "f"
    }
    assert ("service_group_members", "service_groups(key)") in foreign
    assert ("service_group_members", "practice_types(id)") in foreign
    assert ("service_links", "service_groups(key)") in foreign
    assert ("service_link_conditions", "service_links(id)") in foreign
    assert ("service_link_conditions", "situation_questions(key)") in foreign
    index = await db_tx.fetchval(
        "SELECT indexdef FROM pg_indexes WHERE schemaname = $1 "
        "AND indexname = 'service_group_members_type_idx'",
        SCHEMA,
    )
    assert index and "(practice_type_id)" in index


@pytest.mark.asyncio
async def test_the_checks_refuse_what_a_link_cannot_be(db_tx) -> None:
    await build(db_tx, decisions=False)

    async def refused(sql: str, *args) -> None:
        await db_tx.execute("SAVEPOINT attempt")
        with pytest.raises((asyncpg.CheckViolationError, asyncpg.UniqueViolationError)):
            await db_tx.execute(sql, *args)
        await db_tx.execute("ROLLBACK TO SAVEPOINT attempt")

    await refused("INSERT INTO service_groups (key, label) VALUES ('Bad Key', 'x')")
    await refused("INSERT INTO service_groups (key, label) VALUES ('zz_ok', '   ')")
    await db_tx.execute(
        "INSERT INTO service_groups (key, label) VALUES ('zz_a', 'A'), ('zz_b', 'B')"
    )
    link = (
        "INSERT INTO service_links (from_group, to_group, one_per, period, reason, source, "
        "sort_order) VALUES ({})"
    )
    await refused(link.format("'zz_a', 'zz_a', 'case', NULL, 'r', 'house', 1"))
    await refused(link.format("'zz_a', 'zz_b', 'forever', NULL, 'r', 'house', 1"))
    await refused(link.format("'zz_a', 'zz_b', 'case', 'year', 'r', 'house', 1"))
    await refused(link.format("'zz_a', 'zz_b', 'period', NULL, 'r', 'house', 1"))
    await refused(link.format("'zz_a', 'zz_b', 'period', 'week', 'r', 'house', 1"))
    await refused(link.format("'zz_a', 'zz_b', 'case', NULL, '  ', 'house', 1"))
    await refused(link.format("'zz_a', 'zz_b', 'case', NULL, 'r', 'rumour', 1"))
    await db_tx.execute(link.format("'zz_a', 'zz_b', 'period', 'quarter', 'r', 'house', 1"))
    await refused(link.format("'zz_a', 'zz_b', 'case', NULL, 'r', 'house', 2"))
    link_id = await db_tx.fetchval("SELECT id FROM service_links WHERE from_group = 'zz_a'")
    await refused(
        "INSERT INTO service_link_conditions (link_id, key, answers) "
        f"VALUES ({link_id}, 'brings_family', '{{}}')"
    )


@pytest.mark.asyncio
async def test_the_grant_is_given_to_the_read_only_role_when_it_exists(db_tx) -> None:
    exists = await db_tx.fetchval(
        "SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nuzantara_readonly')"
    )
    if not exists:
        try:
            await db_tx.execute("SAVEPOINT role")
            await db_tx.execute("CREATE ROLE nuzantara_readonly")
        except asyncpg.PostgresError:
            await db_tx.execute("ROLLBACK TO SAVEPOINT role")
            pytest.skip("the role does not exist and this connection may not create it")
    await build(db_tx, decisions=False)
    for name in TABLES:
        assert await db_tx.fetchval(
            "SELECT has_table_privilege('nuzantara_readonly', $1, 'SELECT')", f"{SCHEMA}.{name}"
        ), name


@pytest.mark.asyncio
async def test_the_seed_is_the_compiled_list(db_tx) -> None:
    await build(db_tx, decisions=False, extra_codes=MEMBER_CODES)
    rows = await db_tx.fetch(
        "SELECT key, question, fact_of, sort_order, answers, active FROM situation_questions "
        "WHERE key = ANY($1::text[]) ORDER BY sort_order",
        NEW_KEYS,
    )
    import json

    assert [
        (r["key"], r["question"], r["fact_of"], r["sort_order"], json.loads(r["answers"]))
        for r in rows
    ] == QUESTIONS
    assert all(r["active"] for r in rows)

    groups = {
        r["key"]: r["label"] for r in await db_tx.fetch("SELECT key, label FROM service_groups")
    }
    assert groups == GROUPS

    members = await db_tx.fetch(
        "SELECT m.group_key, pt.code FROM service_group_members m "
        "JOIN practice_types pt ON pt.id = m.practice_type_id"
    )
    assert sorted((r["group_key"], r["code"]) for r in members) == sorted(MEMBERS)

    assert await _links(db_tx) == LINKS

    conditions = await db_tx.fetch(
        "SELECT l.from_group, l.to_group, c.key, c.answers FROM service_link_conditions c "
        "JOIN service_links l ON l.id = c.link_id"
    )
    assert sorted(tuple(r.values()) for r in conditions) == sorted(
        (a, b, c, d) for a, b, c, d in CONDITIONS
    )
    assert await db_tx.fetchval("SELECT count(*) FROM service_links WHERE NOT active") == 0


@pytest.mark.asyncio
async def test_a_database_that_lacks_a_type_code_still_migrates_and_lacks_only_that_member(
    db_tx,
) -> None:
    missing = "kitas_working_onshore"
    await build(
        db_tx,
        decisions=False,
        only_codes=tuple(c for c in {*CARD_CODES, *MEMBER_CODES} if c != missing),
    )
    members = await db_tx.fetch(
        "SELECT m.group_key, pt.code FROM service_group_members m "
        "JOIN practice_types pt ON pt.id = m.practice_type_id"
    )
    assert sorted((r["group_key"], r["code"]) for r in members) == sorted(
        pair for pair in MEMBERS if pair[1] != missing
    )
    assert await _links(db_tx) == LINKS
    assert await db_tx.fetchval("SELECT count(*) FROM service_groups") == len(GROUPS)


@pytest.mark.asyncio
async def test_a_database_without_any_member_code_still_migrates(db_tx) -> None:
    await build(
        db_tx, decisions=False, only_codes=tuple(c for c in CARD_CODES if c not in MEMBER_CODES)
    )
    assert await db_tx.fetchval("SELECT count(*) FROM service_group_members") == 0
    assert await db_tx.fetchval("SELECT count(*) FROM service_links") == len(LINKS)


@pytest.mark.asyncio
async def test_the_rollback_drops_the_tables_and_the_new_questions_and_nothing_older(
    db_tx,
) -> None:
    await build(db_tx, decisions=False, extra_codes=MEMBER_CODES)
    older_questions = await db_tx.fetch(
        "SELECT key FROM situation_questions WHERE sort_order <= 13 ORDER BY key"
    )
    assert len(older_questions) == 13
    pid = await practice(db_tx, await type_id(db_tx, "company_pt_pma"))
    await answer(db_tx, pid, "holder_permit_kind", "investor")
    await answer(db_tx, pid, "family_tie", "spouse", source="proposed")
    for key in NEW_KEYS:
        await answer(db_tx, pid, key, "yes" if key != "sells_alcohol" else "all")

    await db_tx.execute(_half(M441, 1))

    for name in TABLES:
        assert not await _present(db_tx, name), name
    assert (
        await db_tx.fetchval(
            "SELECT count(*) FROM situation_questions WHERE key = ANY($1::text[])", NEW_KEYS
        )
        == 0
    )
    assert (
        await db_tx.fetchval(
            "SELECT count(*) FROM practice_situation WHERE key = ANY($1::text[])", NEW_KEYS
        )
        == 0
    )
    assert [
        r["key"] for r in await db_tx.fetch("SELECT key FROM situation_questions ORDER BY key")
    ] == [r["key"] for r in older_questions]
    kept = await db_tx.fetch("SELECT key, value FROM practice_situation ORDER BY key")
    assert [(r["key"], r["value"]) for r in kept] == [
        ("family_tie", "spouse"),
        ("holder_permit_kind", "investor"),
    ]

    # Forward, rollback, forward works, and the second forward seeds the same list.
    await db_tx.execute(_half(M441, 0))
    assert await _links(db_tx) == LINKS
    await db_tx.execute(_half(M441, 1))
    await db_tx.execute(_half(M441, 0))
    assert await _links(db_tx) == LINKS


@pytest.mark.asyncio
async def test_the_foreign_keys_cascade_or_refuse_on_a_delete_as_designed(db_tx) -> None:
    await build(db_tx, decisions=False)
    a = await type_id(db_tx, "zz_fk_a")
    b = await type_id(db_tx, "zz_fk_b")
    await db_tx.execute(
        "INSERT INTO service_groups (key, label) VALUES "
        "('zz_free', 'Free'), ('zz_from', 'From'), ('zz_to', 'To'), ('zz_keep', 'Keep')"
    )
    await db_tx.execute(
        "INSERT INTO service_group_members (group_key, practice_type_id) VALUES "
        "('zz_free', $1), ('zz_keep', $1), ('zz_keep', $2)",
        a,
        b,
    )
    link_id = await db_tx.fetchval(
        "INSERT INTO service_links (from_group, to_group, one_per, reason, source, sort_order) "
        "VALUES ('zz_from', 'zz_to', 'case', 'r', 'house', 1) RETURNING id"
    )
    await db_tx.execute(
        "INSERT INTO service_link_conditions (link_id, key, answers) "
        "VALUES ($1, 'brings_family', '{yes}')",
        link_id,
    )

    async def count(sql: str, *args) -> int:
        return await db_tx.fetchval(sql, *args)

    async def refused(sql: str) -> None:
        await db_tx.execute("SAVEPOINT attempt")
        with pytest.raises(asyncpg.ForeignKeyViolationError):
            await db_tx.execute(sql)
        await db_tx.execute("ROLLBACK TO SAVEPOINT attempt")

    # (d) a group that a link uses, on either side, is refused and nothing goes
    await refused("DELETE FROM service_groups WHERE key = 'zz_from'")
    await refused("DELETE FROM service_groups WHERE key = 'zz_to'")
    assert await count("SELECT count(*) FROM service_groups WHERE key LIKE 'zz\\_%'") == 4
    assert await count("SELECT count(*) FROM service_links WHERE id = $1", link_id) == 1
    # (e) a question that a condition names is refused
    await refused("DELETE FROM situation_questions WHERE key = 'brings_family'")
    assert await count("SELECT count(*) FROM situation_questions WHERE key = 'brings_family'") == 1
    # (a) a group no link uses takes its members with it
    await db_tx.execute("DELETE FROM service_groups WHERE key = 'zz_free'")
    assert (
        await count("SELECT count(*) FROM service_group_members WHERE group_key = 'zz_free'") == 0
    )
    assert (
        await count("SELECT count(*) FROM service_group_members WHERE group_key = 'zz_keep'") == 2
    )
    # (b) a practice type takes its memberships and leaves the group
    await db_tx.execute("DELETE FROM practice_types WHERE id = $1", a)
    assert (
        await count("SELECT count(*) FROM service_group_members WHERE practice_type_id = $1", a)
        == 0
    )
    assert (
        await count("SELECT count(*) FROM service_group_members WHERE group_key = 'zz_keep'") == 1
    )
    assert await count("SELECT count(*) FROM service_groups WHERE key = 'zz_keep'") == 1
    # (c) a link takes its conditions
    await db_tx.execute("DELETE FROM service_links WHERE id = $1", link_id)
    assert (
        await count("SELECT count(*) FROM service_link_conditions WHERE link_id = $1", link_id) == 0
    )


def test_the_header_names_413_and_the_file_alters_no_existing_table() -> None:
    text = (MIGRATIONS / M441).read_text(encoding="utf-8")
    assert text.splitlines()[0] == "-- depends: 413"
    forward = "\n".join(
        line
        for line in text.split("-- === ROLLBACK ===")[0].splitlines()
        if not line.lstrip().startswith("--")
    )
    assert not re.search(r"\bALTER\s+TABLE\b", forward, re.IGNORECASE)
    assert not re.search(r"(?<!ON )\b(DROP|UPDATE|DELETE|TRUNCATE)\b", forward, re.IGNORECASE)
    created = re.findall(r"CREATE TABLE (\w+)", forward)
    assert created == list(TABLES)
    # The only table written besides the four is situation_questions, and only by new keys.
    inserted = set(re.findall(r"INSERT INTO (\w+)", forward))
    assert inserted == {"situation_questions", *TABLES}
    assert EARLIER[-1] == "413_situation.sql"
