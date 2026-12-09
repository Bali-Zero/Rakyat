"""Migration 468 (the period identity of a practice, B3-2) executed on a real Postgres, not parsed: the
scratch schema of ``test_service_links_pg.py`` (396 to 413 and 441, so the real groups and members) with the
subject company of 428 on top, first on the search path inside the rolled-back transaction. The tables, their
checks and indexes, the three duties, the claimers per duty, the backfill of the two imports (each case below),
the rollback half and a second forward. Invented names only; nothing public is touched.
"""

from __future__ import annotations

import json
import re

import asyncpg
import pytest

from backend.tests.db.test_service_links_pg import MARK, MIGRATIONS, SCHEMA, _half, build

NAME = "468_practice_periods.sql"
MIGRATION = (MIGRATIONS / NAME).read_text(encoding="utf-8")
FORWARD, ROLLBACK = MIGRATION.split(MARK)
WHO = "migration 468_practice_periods"

BASIC = [
    f"tax_monthly_basic_{t}"
    for t in (
        "0_50",
        "50_100",
        "100_150",
        "150_200",
        "200_250",
        "250_300",
        "300_350",
        "350_400",
        "400_plus",
    )
]
BUNDLED = [
    f"tax_monthly_bundled_{t}"
    for t in (
        "0_50",
        "50_100",
        "100_150",
        "150_200",
        "200_250",
        "250_300",
        "300_350",
        "350_400",
        "400_plus",
    )
]
ANNUAL = [
    "tax_annual_company",
    "tax_annual_company_zero",
    "tax_annual_pkg_a",
    "tax_annual_pkg_b",
    "tax_annual_pkg_c",
    "tax_annual_pkg_d",
    "tax_annual_reporting",
]
RETIRED_MONTHLY = [
    "tax_monthly_basic_100_200",
    "tax_monthly_basic_200_plus",
    "tax_monthly_bundled_100_200",
    "tax_monthly_bundled_200_plus",
]
RETIRED_BUNDLED = ["tax_monthly_bundled_100_200", "tax_monthly_bundled_200_plus"]
HISTORICAL = "tax_lkpm_quarterly_historical"
EXPECTED = {
    "monthly_tax": {*BASIC, *BUNDLED, *RETIRED_MONTHLY},
    "investment_report": {"tax_lkpm_yearly", *BUNDLED, *RETIRED_BUNDLED, HISTORICAL},
    "annual_company_tax": {*ANNUAL, *BUNDLED, *RETIRED_BUNDLED},
}
ALL_CODES = tuple(
    sorted(
        {
            "tax_lkpm_yearly",
            HISTORICAL,
            "zz_not_a_claimer",
            *BASIC,
            *BUNDLED,
            *ANNUAL,
            *RETIRED_MONTHLY,
        }
    )
)
NEW = ("duty_kinds", "duty_claimers", "practice_periods")
MONTHLY_CODE = "tax_monthly_bundled_0_50"
LKPM = {
    "fiscal_year": "2026",
    "fiscal_period": "Q3",
    "completed_at_wita": "2026-10-20T10:15:00+08:00",
    "source": "Report LK1001 and LK1002, then LK1003",
}


def _code(sql: str) -> str:
    return "\n".join(line for line in sql.splitlines() if not line.lstrip().startswith("--"))


async def _world(conn: asyncpg.Connection, *, codes: tuple[str, ...] = ALL_CODES) -> None:
    """Everything 468 needs, the forward half not yet run (the cases put their practices first)."""
    await build(conn, only_codes=codes, duty_kinds=False)
    await conn.execute("ALTER TABLE practice_types ADD COLUMN category text")
    await conn.execute(
        "UPDATE practice_types SET category = CASE "
        "WHEN code LIKE 'tax_monthly_bundled%' THEN 'tax_monthly_bundled' "
        "WHEN code LIKE 'tax_monthly%' THEN 'tax_monthly' ELSE 'tax' END"
    )
    await conn.execute("CREATE TABLE companies (id serial PRIMARY KEY, company_name text)")
    await conn.execute(
        "ALTER TABLE practices ADD COLUMN invoice_company_id integer, "
        "ADD COLUMN metadata jsonb NOT NULL DEFAULT '{}'"
    )
    await conn.execute(_half("428_practice_subject_company.sql"))


async def _forward(conn: asyncpg.Connection) -> None:
    await conn.execute(FORWARD)


async def _company(conn: asyncpg.Connection) -> int:
    return await conn.fetchval(
        "INSERT INTO companies (company_name) VALUES ('Test Company A') RETURNING id"
    )


async def _practice(
    conn: asyncpg.Connection,
    code: str = MONTHLY_CODE,
    *,
    company: int | None = None,
    month: str | None = "2026-10",
    status: str = "in_progress",
    metadata: dict | None = None,
) -> int:
    meta = (
        metadata
        if metadata is not None
        else ({"manual_tax_process": {"fiscal_month": month}} if month else {})
    )
    return await conn.fetchval(
        "INSERT INTO practices (practice_type_id, status, invoice_company_id, metadata) "
        "SELECT id, $2, $3, $4::jsonb FROM practice_types WHERE code = $1 RETURNING id",
        code,
        status,
        company,
        json.dumps(meta),
    )


async def _lkpm(conn: asyncpg.Connection, company: int | None, **changes) -> int:
    htc = {**LKPM, **changes}
    htc = {k: v for k, v in htc.items() if v is not None}
    return await _practice(
        conn,
        HISTORICAL,
        company=company,
        status="completed",
        metadata={"historical_tax_completion": htc},
    )


async def _claims(conn: asyncpg.Connection) -> list[asyncpg.Record]:
    return await conn.fetch(
        "SELECT practice_id, company_id, duty_key, period_key, discharged_on, discharge_references, "
        "discharged_by, released_at, recorded_by FROM practice_periods ORDER BY practice_id"
    )


async def _claimer_codes(conn: asyncpg.Connection, duty: str) -> set[str]:
    rows = await conn.fetch(
        "SELECT pt.code FROM duty_claimers dc JOIN practice_types pt ON pt.id = dc.practice_type_id "
        "WHERE dc.duty_key = $1",
        duty,
    )
    return {r["code"] for r in rows}


async def _refused(conn: asyncpg.Connection, error: type, sql: str, *args) -> None:
    await conn.execute("SAVEPOINT attempt")
    with pytest.raises(error):
        await conn.execute(sql, *args)
    await conn.execute("ROLLBACK TO SAVEPOINT attempt")


async def _tables(conn: asyncpg.Connection) -> set[str]:
    rows = await conn.fetch(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = $1", SCHEMA
    )
    return {r["table_name"] for r in rows}


def test_the_header_names_the_three_dependencies_and_the_file_alters_nothing() -> None:
    lines = MIGRATION.splitlines()
    assert lines[0] == "-- depends: 356, 381, 428, 441"
    assert lines[1].startswith("-- 468: the period identity of a practice")
    code = _code(FORWARD)
    assert not re.search(r"\bALTER\b", code, re.IGNORECASE)
    assert not re.search(r"\bDELETE\s+FROM\b|\bUPDATE\s+\w+\s+SET\b", code, re.IGNORECASE)
    assert "IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nuzantara_readonly')" in FORWARD
    assert _code(ROLLBACK).split() == [
        "DROP",
        "TABLE",
        "practice_periods;",
        "DROP",
        "TABLE",
        "duty_claimers;",
        "DROP",
        "TABLE",
        "duty_kinds;",
    ]


@pytest.mark.asyncio
async def test_the_three_tables_their_keys_and_their_two_indexes(db_tx) -> None:
    await _world(db_tx)
    await _forward(db_tx)
    assert set(NEW) <= await _tables(db_tx)
    columns = {
        r["column_name"]: (r["data_type"], r["is_nullable"])
        for r in await db_tx.fetch(
            "SELECT column_name, data_type, is_nullable FROM information_schema.columns "
            "WHERE table_schema = $1 AND table_name = 'practice_periods'",
            SCHEMA,
        )
    }
    assert columns == {
        "id": ("bigint", "NO"),
        "practice_id": ("integer", "NO"),
        "company_id": ("integer", "NO"),
        "duty_key": ("character varying", "NO"),
        "period_key": ("text", "NO"),
        "discharged_on": ("date", "YES"),
        "discharge_references": ("ARRAY", "YES"),
        "discharged_by": ("text", "YES"),
        "released_at": ("timestamp with time zone", "YES"),
        "recorded_by": ("text", "NO"),
        "recorded_at": ("timestamp with time zone", "NO"),
    }
    foreign = {
        (r["col"], r["on_delete"], r["target"].split(".")[-1])
        for r in await db_tx.fetch(
            "SELECT a.attname AS col, c.confdeltype::text AS on_delete, c.confrelid::regclass::text AS target "
            "FROM pg_constraint c JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY (c.conkey) "
            "WHERE c.contype = 'f' AND c.conrelid = $1::regclass",
            f"{SCHEMA}.practice_periods",
        )
    }
    assert foreign == {
        ("practice_id", "c", "practices"),
        ("company_id", "c", "companies"),
        ("duty_key", "a", "duty_kinds"),
    }
    indexes = {
        r["indexname"]: r["indexdef"]
        for r in await db_tx.fetch(
            "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = $1 AND tablename = 'practice_periods'",
            SCHEMA,
        )
    }
    one_live = indexes["practice_periods_one_live"]
    assert "UNIQUE" in one_live and "(company_id, duty_key, period_key)" in one_live
    assert "released_at IS NULL" in one_live
    assert indexes["practice_periods_by_practice"].endswith("(practice_id)")


@pytest.mark.asyncio
async def test_duty_kinds_holds_exactly_the_three_duties(db_tx) -> None:
    await _world(db_tx)
    await _forward(db_tx)
    rows = await db_tx.fetch(
        "SELECT key, unit, rule_ids, opens, look_back FROM duty_kinds ORDER BY key"
    )
    assert [tuple(r.values()) for r in rows] == [
        ("annual_company_tax", "year", ["spt_tahunan_badan"], "period_end", 1),
        ("investment_report", "quarter", ["lkpm_quarterly"], "period_end", 2),
        (
            "monthly_tax",
            "month",
            [
                "pph21_payment",
                "pph23_26_payment",
                "pph25_installment",
                "spt_masa_pph21",
                "spt_masa_pph23_26",
                "spt_masa_ppn",
            ],
            "period_start",
            3,
        ),
    ]


@pytest.mark.asyncio
async def test_duty_claimers_holds_the_group_members_the_retired_tiers_and_the_bundled_tiers(
    db_tx,
) -> None:
    await _world(db_tx)
    await _forward(db_tx)
    for duty, codes in EXPECTED.items():
        assert await _claimer_codes(db_tx, duty) == codes, duty
    assert {d: len(c) for d, c in EXPECTED.items()} == {
        "monthly_tax": 22,
        "investment_report": 13,
        "annual_company_tax": 18,
    }
    assert await db_tx.fetchval("SELECT count(*) FROM duty_claimers") == 53
    assert "zz_not_a_claimer" not in {c for codes in EXPECTED.values() for c in codes}


@pytest.mark.asyncio
async def test_a_group_absent_gives_no_duty_and_no_claimer_and_no_failure(db_tx) -> None:
    await _world(db_tx)
    await db_tx.execute(
        "DELETE FROM service_links WHERE from_group = 'investment_report' OR to_group = 'investment_report'"
    )
    await db_tx.execute("DELETE FROM service_groups WHERE key = 'investment_report'")
    await _forward(db_tx)
    assert await db_tx.fetchval("SELECT array_agg(key ORDER BY key) FROM duty_kinds") == [
        "annual_company_tax",
        "monthly_tax",
    ]
    assert await _claimer_codes(db_tx, "investment_report") == set()
    assert await _claimer_codes(db_tx, "monthly_tax") == EXPECTED["monthly_tax"]


@pytest.mark.asyncio
async def test_a_code_absent_gives_no_row_and_no_failure(db_tx) -> None:
    codes = tuple(c for c in ALL_CODES if c not in ("tax_monthly_basic_200_plus", HISTORICAL))
    await _world(db_tx, codes=codes)
    await _forward(db_tx)
    assert await _claimer_codes(db_tx, "monthly_tax") == EXPECTED["monthly_tax"] - {
        "tax_monthly_basic_200_plus"
    }
    assert await _claimer_codes(db_tx, "investment_report") == EXPECTED["investment_report"] - {
        HISTORICAL
    }


@pytest.mark.asyncio
async def test_a_monthly_practice_with_a_month_and_an_invoice_company_gets_one_claim_and_no_discharge(
    db_tx,
) -> None:
    await _world(db_tx)
    company = await _company(db_tx)
    practice = await _practice(db_tx, company=company)
    before = await db_tx.fetchval("SELECT count(*) FROM practices")
    await _forward(db_tx)
    (claim,) = await _claims(db_tx)
    assert tuple(claim.values()) == (
        practice,
        company,
        "monthly_tax",
        "2026-10",
        None,
        None,
        None,
        None,
        WHO,
    )
    assert await db_tx.fetchval("SELECT count(*) FROM practices") == before
    assert await db_tx.fetchval("SELECT count(*) FROM practice_subject_company") == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "what", ["no_company", "cancelled", "canceled", "no_month", "bad_month", "no_row_company"]
)
async def test_a_monthly_practice_that_is_not_a_candidate_gets_no_claim(db_tx, what) -> None:
    await _world(db_tx)
    company = await _company(db_tx)
    kwargs = {
        "no_company": {"company": None},
        "cancelled": {"company": company, "status": "cancelled"},
        "canceled": {"company": company, "status": " Canceled "},
        "no_month": {"company": company, "month": None},
        "bad_month": {"company": company, "month": "2026-13"},
        "no_row_company": {"company": company + 1000},
    }[what]
    await _practice(db_tx, **kwargs)
    await _forward(db_tx)
    assert await _claims(db_tx) == []


@pytest.mark.asyncio
async def test_two_candidates_on_one_key_get_no_claim_and_a_notice_naming_both(db_tx) -> None:
    await _world(db_tx)
    company = await _company(db_tx)
    first = await _practice(db_tx, company=company)
    second = await _practice(db_tx, "tax_monthly_basic_0_50", company=company)
    third = await _practice(db_tx, company=company, month="2026-09")
    notices: list[str] = []
    db_tx.add_log_listener(lambda _c, message: notices.append(message.message))
    await _forward(db_tx)
    assert [(c["practice_id"], c["period_key"]) for c in await _claims(db_tx)] == [
        (third, "2026-09")
    ]
    (named,) = [n for n in notices if n.startswith("468:")]
    assert str(first) in named and str(second) in named and "2026-10" in named


@pytest.mark.asyncio
async def test_a_practice_of_a_type_that_is_not_a_claimer_gets_no_claim(db_tx) -> None:
    await _world(db_tx)
    company = await _company(db_tx)
    await db_tx.execute(
        "UPDATE practice_types SET category = 'tax_monthly' WHERE code = 'zz_not_a_claimer'"
    )
    await _practice(db_tx, "zz_not_a_claimer", company=company)
    await _practice(db_tx, "tax_annual_company", company=company)
    await _practice(db_tx, "tax_lkpm_yearly", company=company)
    await _forward(db_tx)
    assert await _claims(db_tx) == []


@pytest.mark.asyncio
async def test_an_lkpm_record_gets_a_discharged_claim_with_its_receipts_in_order(db_tx) -> None:
    await _world(db_tx)
    company = await _company(db_tx)
    practice = await _lkpm(db_tx, company)
    await _forward(db_tx)
    (claim,) = await _claims(db_tx)
    assert claim["practice_id"] == practice and claim["company_id"] == company
    assert (claim["duty_key"], claim["period_key"]) == ("investment_report", "2026-Q3")
    assert str(claim["discharged_on"]) == "2026-10-20"
    assert (
        claim["discharged_by"] == WHO
        and claim["recorded_by"] == WHO
        and claim["released_at"] is None
    )
    assert claim["discharge_references"] == ["LK1001", "LK1002", "LK1003"]


@pytest.mark.asyncio
async def test_an_lkpm_record_without_a_receipt_number_has_null_references_not_an_empty_array(
    db_tx,
) -> None:
    await _world(db_tx)
    await _lkpm(db_tx, await _company(db_tx), source="Filed by hand")
    await _forward(db_tx)
    (claim,) = await _claims(db_tx)
    assert claim["discharge_references"] is None and str(claim["discharged_on"]) == "2026-10-20"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "changes", [{"fiscal_year": "26"}, {"fiscal_period": "Q5"}, {"fiscal_period": None}]
)
async def test_an_lkpm_record_with_a_bad_year_or_period_gets_no_claim(db_tx, changes) -> None:
    await _world(db_tx)
    await _lkpm(db_tx, await _company(db_tx), **changes)
    await _forward(db_tx)
    assert await _claims(db_tx) == []


@pytest.mark.asyncio
async def test_an_lkpm_record_without_a_readable_date_gets_a_claim_with_no_discharge(db_tx) -> None:
    await _world(db_tx)
    await _lkpm(db_tx, await _company(db_tx), completed_at_wita="soon")
    await _forward(db_tx)
    (claim,) = await _claims(db_tx)
    assert (claim["discharged_on"], claim["discharged_by"], claim["discharge_references"]) == (
        None,
        None,
        None,
    )


@pytest.mark.asyncio
async def test_the_claim_names_the_subject_when_the_practice_has_one_and_no_row_of_a_source_changes(
    db_tx,
) -> None:
    await _world(db_tx)
    invoiced, subject = await _company(db_tx), await _company(db_tx)
    practice = await _practice(db_tx, company=invoiced)
    await db_tx.execute(
        "INSERT INTO practice_subject_company (practice_id, company_id, set_by) VALUES ($1, $2, 'staff@example.test')",
        practice,
        subject,
    )
    sources = (
        "SELECT * FROM practices ORDER BY id",
        "SELECT * FROM practice_subject_company ORDER BY practice_id",
    )
    before = [await db_tx.fetch(sql) for sql in sources]
    await _forward(db_tx)
    (claim,) = await _claims(db_tx)
    assert claim["company_id"] == subject
    assert [await db_tx.fetch(sql) for sql in sources] == before


@pytest.mark.asyncio
async def test_the_checks_refuse_what_a_claim_cannot_be(db_tx) -> None:
    await _world(db_tx)
    await _forward(db_tx)
    company = await _company(db_tx)
    practice = await _practice(db_tx, company=company)
    insert = (
        "INSERT INTO practice_periods (practice_id, company_id, duty_key, period_key, discharged_on, "
        "discharge_references, discharged_by, recorded_by) VALUES ($1, $2, 'monthly_tax', $3, $4, $5, $6, 'x')"
    )
    day = __import__("datetime").date(2026, 11, 5)
    check = asyncpg.CheckViolationError
    await _refused(
        db_tx, check, insert, practice, company, "2026-11", day, None, None
    )  # date without who
    await _refused(
        db_tx, check, insert, practice, company, "2026-11", None, None, "who"
    )  # who without date
    await _refused(
        db_tx, check, insert, practice, company, "2026-11", day, [], "who"
    )  # empty references
    await _refused(
        db_tx, check, insert, practice, company, "2026-11", None, ["LK1"], None
    )  # refs, no date
    for bad in ("2026-13", "2026-1", "2026-Q5", "FY26", "2026", "fy2026", "2026-11 "):
        await _refused(db_tx, check, insert, practice, company, bad, None, None, None)
    for good in ("2026-11", "2026-Q4", "FY2026"):
        await db_tx.execute("SAVEPOINT ok")
        await db_tx.execute(insert, practice, company, good, None, None, None)
        await db_tx.execute("ROLLBACK TO SAVEPOINT ok")
    await db_tx.execute(insert, practice, company, "2026-11", day, ["LK1"], "who")
    assert await db_tx.fetchval("SELECT count(*) FROM practice_periods") == 1


@pytest.mark.asyncio
async def test_a_second_live_claim_on_a_key_is_refused_and_accepted_once_the_first_is_released(
    db_tx,
) -> None:
    await _world(db_tx)
    await _forward(db_tx)
    company = await _company(db_tx)
    first, second = await _practice(db_tx, company=company), await _practice(db_tx, company=company)
    insert = (
        "INSERT INTO practice_periods (practice_id, company_id, duty_key, period_key, recorded_by) "
        "VALUES ($1, $2, 'monthly_tax', '2026-11', 'x')"
    )
    await db_tx.execute(insert, first, company)
    await _refused(db_tx, asyncpg.UniqueViolationError, insert, second, company)
    await db_tx.execute(
        "UPDATE practice_periods SET released_at = now() WHERE practice_id = $1", first
    )
    await db_tx.execute(insert, second, company)
    assert await db_tx.fetchval("SELECT count(*) FROM practice_periods") == 2


@pytest.mark.asyncio
async def test_the_guarded_grant_gives_the_read_only_role_select_and_nothing_else(db_tx) -> None:
    await db_tx.execute(
        "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nuzantara_readonly') "
        "THEN CREATE ROLE nuzantara_readonly NOLOGIN; END IF; END $$"
    )
    await _world(db_tx)
    await _forward(db_tx)
    for table in NEW:
        for privilege, expected in (
            ("SELECT", True),
            ("INSERT", False),
            ("UPDATE", False),
            ("DELETE", False),
        ):
            granted = await db_tx.fetchval(
                "SELECT has_table_privilege('nuzantara_readonly', $1, $2)",
                f"{SCHEMA}.{table}",
                privilege,
            )
            assert granted is expected, (table, privilege)


@pytest.mark.asyncio
async def test_the_rollback_drops_the_three_tables_and_leaves_441_and_428_and_forward_again_rederives_the_backfill(
    db_tx,
) -> None:
    await _world(db_tx)
    company = await _company(db_tx)
    await _practice(db_tx, company=company)
    await _lkpm(db_tx, company)
    await _forward(db_tx)
    first = [tuple(c.values()) for c in await _claims(db_tx)]
    assert len(first) == 2
    await db_tx.execute(ROLLBACK)
    tables = await _tables(db_tx)
    assert not set(NEW) & tables
    assert {
        "service_groups",
        "service_group_members",
        "service_links",
        "practice_subject_company",
    } <= tables
    assert await db_tx.fetchval("SELECT count(*) FROM service_groups") > 0
    await _forward(db_tx)
    assert [tuple(c.values()) for c in await _claims(db_tx)] == first


@pytest.mark.asyncio
async def test_a_practices_table_without_metadata_applies_and_backfills_no_claim(db_tx) -> None:
    """The hosted CI schema is built from the models and has no practices.metadata: 468 must still apply."""
    await _world(db_tx)
    await _company(db_tx)
    await db_tx.execute("ALTER TABLE practices DROP COLUMN metadata")
    await _forward(db_tx)
    assert set(NEW) <= await _tables(db_tx)
    assert await db_tx.fetchval("SELECT count(*) FROM duty_kinds") == 3
    assert await db_tx.fetchval("SELECT count(*) FROM practice_periods") == 0


@pytest.mark.asyncio
async def test_the_forward_half_runs_once_a_second_run_is_refused(db_tx) -> None:
    await _world(db_tx)
    await _forward(db_tx)
    await db_tx.execute("SAVEPOINT s")
    with pytest.raises(asyncpg.DuplicateTableError):
        await db_tx.execute(FORWARD)
    await db_tx.execute("ROLLBACK TO SAVEPOINT s")
    assert set(NEW) <= await _tables(db_tx)
