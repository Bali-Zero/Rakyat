"""The duty reads (B3-3) end to end on a real Postgres: migrations 428, 468 and 469 forward in a scratch schema first
on the search path, inside the rolled-back transaction, and the two reads over scratch tables that carry only the
columns they read. The day is fixed at 2026-12-09 (WITA). Decision rows are inserted directly (B3-4 writes them
later). Invented names and addresses only; nothing public is touched.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path

import asyncpg
import pytest

from backend.db.migration_base import split_migration_sql
from backend.services.crm.duty_reads import company_duties, due_desk

MIGRATIONS = Path(__file__).resolve().parents[2] / "db" / "migrations_v2"
FORWARDS = tuple(
    split_migration_sql((MIGRATIONS / name).read_text(encoding="utf-8"))[0]
    for name in (
        "428_practice_subject_company.sql",
        "468_practice_periods.sql",
        "469_company_duty_decisions.sql",
        "470_duty_open_requests.sql",
    )
)
SCHEMA = "zz_duty_reads"
TODAY = date(2026, 12, 9)
A = "a@example.test"
B = "b@example.test"
TAX = "tax@example.test"
GONE = "gone@example.test"
MONTHLY = "tax_monthly_bundled_0_50"
LKPM = "tax_lkpm_yearly"
ANNUAL = "tax_annual_company"
OTHER = "zz_other_type"
DDL = """
CREATE TABLE practice_types (
    id serial PRIMARY KEY, code varchar UNIQUE, name text, is_active boolean NOT NULL DEFAULT true, category text
);
CREATE TABLE service_groups (key varchar(40) PRIMARY KEY, label text NOT NULL);
CREATE TABLE service_group_members (
    group_key varchar(40) NOT NULL REFERENCES service_groups(key),
    practice_type_id integer NOT NULL REFERENCES practice_types(id),
    PRIMARY KEY (group_key, practice_type_id)
);
CREATE TABLE clients (id serial PRIMARY KEY, full_name text);
CREATE TABLE companies (
    id serial PRIMARY KEY, company_name text, company_type text, status text DEFAULT 'active',
    custom_fields jsonb NOT NULL DEFAULT '{}'
);
CREATE TABLE client_company_links (
    id serial PRIMARY KEY,
    client_id integer NOT NULL REFERENCES clients(id),
    company_id integer NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    role text, status text, end_date date
);
CREATE TABLE practices (
    id serial PRIMARY KEY,
    practice_type_id integer REFERENCES practice_types(id),
    client_id integer REFERENCES clients(id),
    status varchar(50) NOT NULL DEFAULT 'in_progress',
    created_by varchar(255), assigned_to varchar(255),
    invoice_company_id integer REFERENCES companies(id),
    metadata jsonb NOT NULL DEFAULT '{}',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE team_members (
    id serial PRIMARY KEY, email text, full_name text, role text, department text, active boolean NOT NULL DEFAULT true
);
INSERT INTO clients (full_name) VALUES ('Client One'), ('Client Two');
INSERT INTO practice_types (code, name, category) VALUES
    ('tax_monthly_bundled_0_50', 'Monthly bundled 0-50', 'tax_monthly_bundled'),
    ('tax_lkpm_yearly', 'LKPM yearly', 'tax'), ('tax_annual_company', 'Annual company tax', 'tax_annual'),
    ('zz_other_type', 'Other', 'other'), ('company_dissolving', 'Dissolving', 'other'),
    ('tax_close_pma_company', 'Close PMA', 'tax'), ('tax_npwp_closing', 'Close NPWP', 'tax');
INSERT INTO service_groups (key, label) VALUES
    ('monthly_tax', 'Monthly tax'), ('investment_report', 'Investment activity report (LKPM)'),
    ('annual_company_tax', 'Annual company tax');
INSERT INTO service_group_members (group_key, practice_type_id)
    SELECT 'monthly_tax', id FROM practice_types WHERE code = 'tax_monthly_bundled_0_50'
    UNION SELECT 'investment_report', id FROM practice_types WHERE code = 'tax_lkpm_yearly'
    UNION SELECT 'annual_company_tax', id FROM practice_types WHERE code = 'tax_annual_company';
INSERT INTO team_members (email, full_name, role, department, active) VALUES
    ('a@example.test', 'Consultant A', 'Consultant', 'visa', true),
    ('b@example.test', 'Consultant B', 'Consultant', 'visa', true),
    ('tax@example.test', 'Tax Lead', 'Tax Lead', 'tax', true),
    ('gone@example.test', 'Gone', 'Consultant', 'visa', false);
"""


async def world(conn: asyncpg.Connection) -> None:
    await conn.execute(f"CREATE SCHEMA {SCHEMA}")
    await conn.execute(f"SET LOCAL search_path TO {SCHEMA}, public")
    await conn.execute(DDL)
    for forward in FORWARDS:
        await conn.execute(forward)


async def co(
    conn: asyncpg.Connection,
    name: str = "Test Company A",
    ctype: str = "PT PMA",
    *,
    status: str | None = "active",
    client: int | None = 1,
    custom: str = "{}",
    ended: bool = False,
) -> int:
    company = await conn.fetchval(
        "INSERT INTO companies (company_name, company_type, status, custom_fields) VALUES ($1, $2, $3, $4::jsonb) RETURNING id",
        name,
        ctype,
        status,
        custom,
    )
    if client is not None:
        await conn.execute(
            "INSERT INTO client_company_links (client_id, company_id, role, end_date) VALUES ($1, $2, 'owner', $3)",
            client,
            company,
            date(2026, 1, 1) if ended else None,
        )
    return company


async def prac(
    conn: asyncpg.Connection,
    code: str = MONTHLY,
    *,
    status: str = "in_progress",
    assigned: str | None = A,
    subject: int | None = None,
    invoice: int | None = None,
    client: int = 1,
    created: datetime | None = None,
) -> int:
    practice = await conn.fetchval(
        "INSERT INTO practices (practice_type_id, client_id, status, created_by, assigned_to, invoice_company_id, created_at) "
        "SELECT id, $2, $3, 'x', $4, $5, COALESCE($6, now()) FROM practice_types WHERE code = $1 RETURNING id",
        code,
        client,
        status,
        assigned,
        invoice,
        created,
    )
    if subject is not None:
        await conn.execute(
            "INSERT INTO practice_subject_company (practice_id, company_id, set_by) VALUES ($1, $2, 'x')",
            practice,
            subject,
        )
    return practice


async def claim(
    conn: asyncpg.Connection,
    practice: int,
    company: int,
    key: str = "2026-11",
    duty: str = "monthly_tax",
    *,
    recorded: datetime | None = None,
    fye: str | None = None,
) -> int:
    return await conn.fetchval(
        "INSERT INTO practice_periods "
        "(practice_id, company_id, duty_key, period_key, recorded_by, recorded_at, fiscal_year_end_at_claim) "
        "VALUES ($1, $2, $3, $4, 'x', COALESCE($5, now()), $6) RETURNING id",
        practice,
        company,
        duty,
        key,
        recorded,
        fye,
    )


async def decide(
    conn: asyncpg.Connection,
    company: int,
    kind: str,
    key: str,
    when: datetime,
    duty: str = "monthly_tax",
) -> None:
    await conn.execute(
        "INSERT INTO company_duty_decisions (company_id, duty_key, period_key, decision, reason, decided_by, decided_at) "
        "VALUES ($1, $2, $3, $4, 'because', 'me@example.test', $5)",
        company,
        duty,
        key,
        kind,
        when,
    )


def day(month: int, d: int) -> datetime:
    return datetime(2026, month, d, 12, 0, tzinfo=timezone.utc)


async def desk(conn: asyncpg.Connection, *, owners=None, grant: str = "all", **filters) -> dict:
    return await due_desk(conn, owners=owners, grant=grant, today=TODAY, **filters)


def keys(read: dict) -> list[tuple[str, str, str]]:
    return [(p["company_name"], p["duty_key"], p["period_key"]) for p in read["proposals"]]


def monthly_keys(read: dict) -> list[str]:
    return [p["period_key"] for p in read["proposals"] if p["duty_key"] == "monthly_tax"]


async def history(
    conn: asyncpg.Connection, client: int = 1, *, owners=None, today: date = TODAY
) -> dict:
    return await company_duties(conn, client, owners=owners, today=today)


# -- the two cases of the proof ----------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_the_monthly_case_of_the_proof_and_the_pma_lkpm_case(db_tx) -> None:
    await world(db_tx)
    company = await co(db_tx)
    pma = await co(db_tx, "Test Company P", "PMA")
    monthly = await prac(db_tx, subject=company)
    monthly_claim = await claim(db_tx, monthly, company, "2026-11")
    report = await prac(db_tx, LKPM, subject=pma)
    await claim(db_tx, report, pma, "2026-Q2", "investment_report")
    read = await desk(db_tx)

    assert read["as_of"] == "2026-12-09"
    assert [d["key"] for d in read["duties"]] == [
        "annual_company_tax",
        "investment_report",
        "monthly_tax",
    ]
    by_key = {d["key"]: d for d in read["duties"]}
    assert (
        by_key["monthly_tax"]["unit"],
        by_key["monthly_tax"]["opens"],
        by_key["monthly_tax"]["look_back"],
    ) == (
        "month",
        "period_start",
        3,
    )
    assert [t["code"] for t in by_key["investment_report"]["open_types"]] == [LKPM, MONTHLY]
    assert read["practices_without_period"] == [] and read["to_review"] == []
    assert read["inactive_company_open_duty"] == []

    lkpm, tax = read["proposals"]  # the overdue one first
    assert lkpm["company_name"] == "Test Company P" and lkpm["period_key"] == "2026-Q3"
    assert (lkpm["due_date"], lkpm["overdue"]) == ("2026-10-15", True)
    assert [(d["rule_id"], d["condition"]) for d in lkpm["dates"]] == [("lkpm_quarterly", None)]
    assert lkpm["dates"][0]["needs_review_reason"]
    assert lkpm["add_to"] == {"practice_id": report}

    assert tax["title"] == "Monthly tax · December 2026" and tax["period_label"] == "December 2026"
    assert (tax["due_date"], tax["overdue"]) == ("2027-01-15", False)
    assert [(d["rule_id"], d["due_date"]) for d in tax["dates"]] == [
        ("pph21_payment", "2027-01-15"),
        ("pph23_26_payment", "2027-01-15"),
        ("pph25_installment", "2027-01-15"),
        ("spt_masa_pph21", "2027-01-20"),
        ("spt_masa_pph23_26", "2027-01-20"),
        ("spt_masa_ppn", "2027-02-01"),
    ]
    conditions = {d["rule_id"]: d["condition"] for d in tax["dates"]}
    assert conditions["pph21_payment"]["label"] == "if the company has employees"
    assert conditions["spt_masa_pph21"]["attrs"] == ["has_employees"]
    assert conditions["spt_masa_ppn"] == {"attrs": ["pkp"], "label": "if PKP"}
    assert conditions["pph23_26_payment"] is None
    assert tax["consultant"] == {"email": A, "name": "Consultant A"}
    assert tax["client_id"] == 1 and tax["clients"] == [
        {"client_id": 1, "client_name": "Client One"}
    ]
    assert tax["add_to"] == {"practice_id": monthly}
    assert (
        tax["set_period_of"] == []
        and tax["closure_on_file"] == []
        and tax["earlier_without_practice"] == 0
    )
    assert tax["latest_claim"] == {
        "claim_id": monthly_claim,
        "period_key": "2026-11",
        "practice_type_id": by_key["monthly_tax"]["open_types"][0]["practice_type_id"],
        "practice_type_code": MONTHLY,
        "practice": {"practice_id": monthly},
    }

    history_read = await history(db_tx)
    assert [c["company_name"] for c in history_read["companies"]] == [
        "Test Company A",
        "Test Company P",
    ]
    a, p = history_read["companies"]
    assert (a["company_type"], a["active"]) == ("PT PMA", True)
    [duty] = a["duties"]
    assert (duty["duty_key"], duty["carried"], duty["stopped_from"], duty["decisions"]) == (
        "monthly_tax",
        True,
        None,
        [],
    )
    assert (
        duty["claims"][0]["period_key"] == "2026-11"
        and duty["claims"][0]["period_label"] == "November 2026"
    )
    assert duty["claims"][0]["practice"] == {
        "practice_id": monthly,
        "state": "open",
        "status": "in_progress",
        "practice_type_code": MONTHLY,
    }
    assert (
        duty["next_due"]["period_key"] == "2026-12" and duty["next_due"]["due_date"] == "2027-01-15"
    )
    [report_duty] = p["duties"]
    assert (
        report_duty["next_due"]["period_key"] == "2026-Q3"
        and report_duty["next_due"]["overdue"] is True
    )


@pytest.mark.asyncio
async def test_the_year_end_moves_the_conditional_dates_and_the_period_in_play(db_tx) -> None:
    await world(db_tx)
    company = await co(
        db_tx, custom='{"fiscal_year_end": "03-31", "has_employees": false, "pkp": true}'
    )
    held = await prac(db_tx, ANNUAL, subject=company)
    await claim(db_tx, held, company, "FY2025", "annual_company_tax")
    [proposal] = (await desk(db_tx))["proposals"]
    # FY2026 ended on 31 March 2026: it is the period in play on 9 December 2026
    assert (
        proposal["period_key"] == "FY2026" and proposal["add_to"] is None
    )  # an annual duty never adds to
    assert proposal["dates"][0]["rule_id"] == "spt_tahunan_badan"
    assert proposal["dates"][0]["due_date"] == "2026-07-31"


# -- decisions ---------------------------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_not_needed_stop_and_resume_shape_both_reads(db_tx) -> None:
    await world(db_tx)
    company = await co(db_tx)
    held = await prac(db_tx, subject=company)
    await claim(db_tx, held, company, "2026-09")
    assert monthly_keys(await desk(db_tx)) == ["2026-10", "2026-11", "2026-12"]

    await decide(db_tx, company, "not_needed", "2026-11", day(12, 1))
    assert monthly_keys(await desk(db_tx)) == ["2026-10", "2026-12"]
    [duty] = (await history(db_tx))["companies"][0]["duties"]
    assert [d["decision"] for d in duty["decisions"]] == ["not_needed"]
    assert duty["next_due"]["period_key"] == "2026-10"

    await decide(db_tx, company, "stop_from", "2026-12", day(12, 2))
    assert monthly_keys(await desk(db_tx)) == ["2026-10"]
    [duty] = (await history(db_tx))["companies"][0]["duties"]
    assert duty["stopped_from"] == "2026-12" and duty["next_due"]["period_key"] == "2026-10"

    await decide(db_tx, company, "resume", "2026-12", day(12, 3))
    assert monthly_keys(await desk(db_tx)) == ["2026-12"]
    [duty] = (await history(db_tx))["companies"][0]["duties"]
    assert [d["decision"] for d in duty["decisions"]] == ["resume", "stop_from", "not_needed"]
    assert duty["stopped_from"] is None
    assert set(duty["decisions"][0]) == {
        "id",
        "decision",
        "period_key",
        "reason",
        "decided_by",
        "decided_at",
    }
    assert duty["decisions"][0]["decided_at"].startswith("2026-12-03T12:00:00")

    await decide(db_tx, company, "not_needed", "2026-12", day(12, 4))
    assert monthly_keys(await desk(db_tx)) == []
    [duty] = (await history(db_tx))["companies"][0]["duties"]
    assert [d["decision"] for d in duty["decisions"]] == [
        "not_needed",
        "resume",
        "stop_from",
    ]  # the latest three
    assert duty["next_due"]["period_key"] == "2027-01"


@pytest.mark.asyncio
async def test_a_company_with_only_decisions_is_listed_and_carried_false(db_tx) -> None:
    await world(db_tx)
    company = await co(db_tx)
    await decide(db_tx, company, "stop_from", "2026-12", day(12, 2))
    [duty] = (await history(db_tx))["companies"][0]["duties"]
    assert (duty["carried"], duty["claims"], duty["next_due"], duty["stopped_from"]) == (
        False,
        [],
        None,
        "2026-12",
    )
    assert (await desk(db_tx))["proposals"] == []


# -- routing and scope -------------------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_unassigned_means_no_assignee_an_inactive_one_or_one_off_the_roster(db_tx) -> None:
    await world(db_tx)
    for name, assigned in (
        ("Test Company 1", GONE),
        ("Test Company 2", "ghost@example.test"),
        ("Test Company 3", None),
        ("Test Company 4", "  A@Example.Test "),
    ):
        company = await co(db_tx, name)
        await claim(db_tx, await prac(db_tx, assigned=assigned, subject=company), company)
    read = await desk(db_tx)
    assert [p["consultant"] for p in read["proposals"]] == [
        None,
        None,
        None,
        {"email": A, "name": "Consultant A"},
    ]


@pytest.mark.asyncio
async def test_each_viewer_sees_the_proposals_the_scope_gives_them(db_tx) -> None:
    await world(db_tx)
    for name, assigned in (("Test Company A", A), ("Test Company B", B), ("Test Company C", None)):
        company = await co(db_tx, name)
        await claim(db_tx, await prac(db_tx, assigned=assigned, subject=company), company)

    def names(read: dict) -> list[str]:
        return [p["company_name"][-1] for p in read["proposals"]]

    assert names(await desk(db_tx, owners=None)) == ["A", "B", "C"]
    assert names(await desk(db_tx, owners=[A], grant="own")) == ["A"]
    assert names(await desk(db_tx, owners=[B], grant="own")) == ["B"]
    # a tax viewer sees the tax members' proposals and the Unassigned ones, not another member's
    assert names(await desk(db_tx, owners=[A, TAX], grant="tax")) == ["A", "C"]
    assert names(await desk(db_tx, owners=[], grant="tax")) == []
    assert names(await desk(db_tx, owners=[], grant="own")) == []
    assert names(await desk(db_tx, owners=[A], grant="own", consultant=B)) == []


@pytest.mark.asyncio
async def test_a_practice_the_viewer_may_not_see_is_a_hidden_reference(db_tx) -> None:
    await world(db_tx)
    company = await co(db_tx)
    mine = await prac(db_tx, assigned=A, subject=company)
    await claim(db_tx, mine, company)
    theirs = await prac(
        db_tx, assigned=B, invoice=company
    )  # an unlabelled monthly practice of the company
    dissolving = await prac(db_tx, "company_dissolving", assigned=B, subject=company)
    [proposal] = (await desk(db_tx, owners=[A], grant="own"))["proposals"]
    assert proposal["add_to"] == {"practice_id": mine} == proposal["latest_claim"]["practice"]
    assert proposal["set_period_of"] == [{"hidden": True}]
    assert proposal["closure_on_file"] == [{"hidden": True}]
    [full] = (await desk(db_tx))["proposals"]
    assert full["set_period_of"] == [{"practice_id": theirs}]
    assert full["closure_on_file"] == [{"practice_id": dissolving}]
    # the history keeps the claim's period and hides its practice
    other = await prac(db_tx, assigned=B, subject=company)
    await claim(db_tx, other, company, "2026-10")
    claims = (await history(db_tx, owners=[A]))["companies"][0]["duties"][0]["claims"]
    assert [(c["period_key"], c["practice"]) for c in claims] == [
        (
            "2026-11",
            {
                "practice_id": mine,
                "state": "open",
                "status": "in_progress",
                "practice_type_code": MONTHLY,
            },
        ),
        ("2026-10", {"hidden": True}),
    ]


@pytest.mark.asyncio
async def test_add_to_follows_the_state_of_the_latest_practice_and_the_year(db_tx) -> None:
    await world(db_tx)
    company = await co(db_tx)
    done = await prac(db_tx, status="completed", subject=company)
    await claim(db_tx, done, company, "2026-11")
    assert (await desk(db_tx))["proposals"][0]["add_to"] is None  # the latest practice is not open
    cancelled_holder = await prac(db_tx, status="cancelled", assigned=A)
    await claim(
        db_tx, cancelled_holder, company, "2026-12"
    )  # a cancelled holder's key is proposed again
    assert monthly_keys(await desk(db_tx)) == ["2026-12"]
    other = await co(db_tx, "Test Company B")
    open_one = await prac(db_tx, subject=other)
    await claim(db_tx, open_one, other, "2026-12")
    january = await due_desk(
        db_tx, owners=None, grant="all", today=date(2027, 1, 9), company_id=other
    )
    [proposal] = january["proposals"]
    assert (
        proposal["period_key"] == "2027-01" and proposal["add_to"] is None
    )  # a new year: Open, not Add to
    assert [d["due_date"] for d in proposal["dates"]][0] == "2027-02-15"


@pytest.mark.asyncio
async def test_set_period_of_lists_and_replaces_nothing_and_closures_come_by_subject_or_invoice(
    db_tx,
) -> None:
    await world(db_tx)
    company = await co(db_tx)
    held = await prac(db_tx, subject=company)
    await claim(db_tx, held, company)
    unlabelled = await prac(db_tx, subject=company)
    via_invoice = await prac(db_tx, invoice=company)
    await prac(db_tx, OTHER, subject=company)  # not a claimer: never listed
    await prac(db_tx, status="completed", subject=company)  # not open
    closing = await prac(db_tx, "tax_npwp_closing", subject=company)
    closing_invoice = await prac(db_tx, "tax_close_pma_company", invoice=company)
    await prac(db_tx, "company_dissolving", subject=company, status="cancelled")
    [proposal] = (await desk(db_tx))["proposals"]
    assert proposal["set_period_of"] == [{"practice_id": unlabelled}, {"practice_id": via_invoice}]
    assert proposal["closure_on_file"] == [
        {"practice_id": closing},
        {"practice_id": closing_invoice},
    ]
    assert (
        await db_tx.fetchval("SELECT count(*) FROM practice_periods") == 1
    )  # reading changed nothing


# -- the three lists, the filters and the inactive company -------------------------------------------------------


@pytest.mark.asyncio
async def test_practices_without_a_period_with_a_row_in_and_a_row_out_of_scope(db_tx) -> None:
    await world(db_tx)
    company = await co(db_tx)
    late = datetime(2026, 11, 30, 17, 0, tzinfo=timezone.utc)  # 1 December 01:00 in WITA
    inside = await prac(db_tx, assigned=A, subject=company, created=late)
    outside = await prac(
        db_tx, assigned=B, created=datetime(2026, 11, 2, 1, 0, tzinfo=timezone.utc)
    )
    annual = await prac(
        db_tx, ANNUAL, assigned=A, created=datetime(2026, 10, 5, tzinfo=timezone.utc)
    )
    await prac(db_tx, assigned=A, status="cancelled")
    await prac(db_tx, assigned=A, status="completed")
    await prac(db_tx, OTHER, assigned=A)
    full = (await desk(db_tx))["practices_without_period"]
    assert [r["practice_id"] for r in full] == [annual, outside, inside]  # by created_at
    row = {r["practice_id"]: r for r in full}[inside]
    assert row["suggested_period_key"] == "2026-12"
    assert (row["company_id"], row["company_name"], row["client_name"]) == (
        company,
        "Test Company A",
        "Client One",
    )
    assert row["practice_type_code"] == MONTHLY and row["duty_keys"] == [
        "annual_company_tax",
        "investment_report",
        "monthly_tax",
    ]
    assert row["created_at"].startswith("2026-11-30T17:00:00")
    assert {r["practice_id"]: r["suggested_period_key"] for r in full}[annual] is None
    assert {r["practice_id"]: r["company_id"] for r in full}[outside] is None
    mine = (await desk(db_tx, owners=[A], grant="own"))["practices_without_period"]
    assert [r["practice_id"] for r in mine] == [annual, inside]
    assert [
        r["practice_id"] for r in (await desk(db_tx, owners=[]))["practices_without_period"]
    ] == []


@pytest.mark.asyncio
async def test_an_inactive_company_has_no_proposal_and_its_open_practice_is_listed(db_tx) -> None:
    await world(db_tx)
    dormant = await co(db_tx, "Test Company D", status="inactive")
    held = await prac(db_tx, assigned=A, subject=dormant)
    await claim(db_tx, held, dormant, "2026-10")
    await claim(db_tx, held, dormant, "2026-Q2", "investment_report")
    other = await co(db_tx, "Test Company E", status="Inactive")
    elsewhere = await prac(db_tx, assigned=B, subject=other)
    await claim(db_tx, elsewhere, other, "2026-10")
    done = await co(db_tx, "Test Company F", status="inactive")
    await claim(db_tx, await prac(db_tx, status="completed", subject=done), done, "2026-10")
    read = await desk(db_tx)
    assert read["proposals"] == []
    assert [(r["practice_id"], r["company_name"]) for r in read["inactive_company_open_duty"]] == [
        (held, "Test Company D"),
        (elsewhere, "Test Company E"),
    ]
    first = read["inactive_company_open_duty"][0]
    assert sorted((c["duty_key"], c["period_key"]) for c in first["claims"]) == [
        ("investment_report", "2026-Q2"),
        ("monthly_tax", "2026-10"),
    ]
    scoped = await desk(db_tx, owners=[A], grant="own")
    assert [r["practice_id"] for r in scoped["inactive_company_open_duty"]] == [held]
    [company] = [
        c for c in (await history(db_tx))["companies"] if c["company_name"] == "Test Company D"
    ]
    assert company["active"] is False
    assert [(d["duty_key"], d["next_due"], d["carried"]) for d in company["duties"]] == [
        ("investment_report", None, True),
        ("monthly_tax", None, True),
    ]
    assert len(company["duties"][1]["claims"]) == 1  # the claims are still listed


@pytest.mark.asyncio
async def test_a_claim_of_a_type_that_is_not_a_claimer_is_listed_for_review_and_ignored_elsewhere(
    db_tx,
) -> None:
    await world(db_tx)
    company = await co(db_tx)
    wrong = await prac(db_tx, OTHER, assigned=A, subject=company)
    claim_id = await claim(db_tx, wrong, company, "2026-10")
    finished = await prac(
        db_tx, OTHER, status="completed", assigned=A, subject=await co(db_tx, "Test Company B")
    )
    done_claim = await claim(
        db_tx,
        finished,
        await db_tx.fetchval(
            "SELECT company_id FROM practice_subject_company WHERE practice_id = $1", finished
        ),
        "2026-09",
    )
    await claim(
        db_tx,
        await prac(db_tx, OTHER, status="cancelled", subject=await co(db_tx, "Test Company C")),
        await db_tx.fetchval("SELECT max(id) FROM companies"),
        "2026-08",
    )
    read = await desk(db_tx)
    assert read["proposals"] == []  # neither carries the duty
    assert [(r["claim_id"], r["state"], r["reason"]) for r in read["to_review"]] == [
        (claim_id, "open", "type_not_claimer"),
        (done_claim, "done", "type_not_claimer"),
    ]
    row = read["to_review"][0]
    assert (row["duty_key"], row["duty_label"], row["period_key"], row["company_name"]) == (
        "monthly_tax",
        "Monthly tax",
        "2026-10",
        "Test Company A",
    )
    assert [r["claim_id"] for r in (await desk(db_tx, owners=[B], grant="own"))["to_review"]] == []
    assert (await history(db_tx))["companies"][0]["duties"] == []  # the history ignores it too


@pytest.mark.asyncio
async def test_the_three_filters_only_narrow(db_tx) -> None:
    await world(db_tx)
    first = await co(db_tx, "Test Company A", client=1)
    second = await co(db_tx, "Test Company B", client=2)
    gone_one = await co(db_tx, "Test Company C", status="inactive", client=1)
    gone_two = await co(db_tx, "Test Company D", status="inactive", client=2)
    await claim(db_tx, await prac(db_tx, assigned=A, subject=first, client=1), first)
    await claim(db_tx, await prac(db_tx, assigned=B, subject=second, client=2), second)
    inactive_one = await prac(db_tx, assigned=A, subject=gone_one, client=1)
    inactive_two = await prac(db_tx, assigned=B, subject=gone_two, client=2)
    await claim(db_tx, inactive_one, gone_one)
    await claim(db_tx, inactive_two, gone_two)
    review_one = await prac(db_tx, OTHER, assigned=A, subject=first, client=1)
    review_two = await prac(db_tx, OTHER, assigned=B, subject=second, client=2)
    await claim(db_tx, review_one, first, "2026-10")
    await claim(db_tx, review_two, second, "2026-10")
    unlabelled_one = await prac(db_tx, assigned=A, client=1)
    unlabelled_two = await prac(db_tx, assigned=B, client=2)

    def listed(read: dict) -> tuple[list[str], list[int], list[int], list[int]]:
        return (
            [p["company_name"][-1] for p in read["proposals"]],
            [r["practice_id"] for r in read["practices_without_period"]],
            [r["practice_id"] for r in read["inactive_company_open_duty"]],
            [r["practice_id"] for r in read["to_review"]],
        )

    every = (
        [unlabelled_one, unlabelled_two],
        [inactive_one, inactive_two],
        [review_one, review_two],
    )
    assert listed(await desk(db_tx)) == (["A", "B"], *every)
    assert listed(await desk(db_tx, consultant=" B@EXAMPLE.TEST ")) == (
        ["B"],
        [unlabelled_two],
        [inactive_two],
        [review_two],
    )
    assert listed(await desk(db_tx, client_id=1)) == (
        ["A"],
        [unlabelled_one],
        [inactive_one],
        [review_one],
    )
    assert listed(await desk(db_tx, company_id=second)) == (["B"], [], [], [review_two])
    assert listed(await desk(db_tx, client_id=1, company_id=second)) == ([], [], [], [])
    assert listed(await desk(db_tx, consultant="nobody@example.test")) == ([], [], [], [])


@pytest.mark.asyncio
async def test_the_preselected_client_needs_an_active_link_and_a_company_lists_every_linked_client(
    db_tx,
) -> None:
    await world(db_tx)
    company = await co(db_tx, client=2)
    await db_tx.execute(
        "INSERT INTO client_company_links (client_id, company_id, role) VALUES (1, $1, 'owner')",
        company,
    )
    await claim(db_tx, await prac(db_tx, subject=company, client=1), company)
    [proposal] = (await desk(db_tx))["proposals"]
    assert proposal["client_id"] == 1
    assert [c["client_id"] for c in proposal["clients"]] == [1, 2]
    await db_tx.execute(
        "UPDATE client_company_links SET end_date = DATE '2026-06-01' WHERE client_id = 1"
    )
    [proposal] = (await desk(db_tx))["proposals"]
    assert proposal["client_id"] is None and [c["client_id"] for c in proposal["clients"]] == [2]


# -- the companies read ------------------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_the_companies_read_lists_every_linked_company_with_its_last_three_claims(
    db_tx,
) -> None:
    await world(db_tx)
    busy = await co(db_tx, "Test Company B")
    quiet = await co(db_tx, "Test Company A")
    await co(db_tx, "Test Company Z", client=2)  # another client's company
    await co(db_tx, "Test Company Y", ended=True)  # a link that ended
    for month in ("2026-05", "2026-06", "2026-07", "2026-08", "2026-09"):
        await claim(db_tx, await prac(db_tx, subject=busy), busy, month)
    read = await history(db_tx)
    assert read["client_id"] == 1 and read["as_of"] == "2026-12-09"
    assert [(c["company_id"], c["company_name"]) for c in read["companies"]] == [
        (quiet, "Test Company A"),
        (busy, "Test Company B"),
    ]
    assert read["companies"][0]["duties"] == []
    [duty] = read["companies"][1]["duties"]
    assert [c["period_key"] for c in duty["claims"]] == ["2026-09", "2026-08", "2026-07"]
    # the B3-3 keys, and the two B3-4 adds
    assert set(duty["claims"][0]) == {
        "claim_id",
        "period_key",
        "period_label",
        "discharged_on",
        "discharge_references",
        "recorded_at",
        "fiscal_year_end_at_claim",
        "review_reasons",
        "practice",
    }
    assert duty["next_due"]["period_key"] == "2026-10" and duty["next_due"]["dates"]
    assert duty["decisions"] == [] and duty["carried"] is True


@pytest.mark.asyncio
async def test_a_discharged_claim_shows_its_date_and_receipts(db_tx) -> None:
    await world(db_tx)
    company = await co(db_tx)
    practice = await prac(db_tx, subject=company)
    await claim(db_tx, practice, company, "2026-10")
    await db_tx.execute(
        "UPDATE practice_periods SET discharged_on = DATE '2026-11-14', discharged_by = 'x', "
        "discharge_references = ARRAY['LK0001', 'LK0002']"
    )
    [c] = (await history(db_tx))["companies"][0]["duties"][0]["claims"]
    assert (c["discharged_on"], c["discharge_references"]) == ("2026-11-14", ["LK0001", "LK0002"])


@pytest.mark.asyncio
async def test_an_unknown_client_and_a_client_with_no_active_link_get_an_empty_list(db_tx) -> None:
    await world(db_tx)
    await co(db_tx, ended=True)
    for client in (1, 2, 99999):
        assert await history(db_tx, client) == {
            "client_id": client,
            "as_of": "2026-12-09",
            "companies": [],
        }


# -- the year end recorded on a claim (B3-4): an annual claim whose company's year end changed is under To review ------

B33_REVIEW_KEYS = {
    "claim_id",
    "duty_key",
    "duty_label",
    "period_key",
    "company_id",
    "company_name",
    "practice_id",
    "state",
    "status",
    "practice_type_code",
    "assigned_to",
    "reason",
}
MARCH = '{"fiscal_year_end": "03-31"}'


@pytest.mark.asyncio
async def test_an_annual_claim_under_another_year_end_is_listed_under_to_review_and_still_counts(
    db_tx,
) -> None:
    await world(db_tx)
    company = await co(db_tx, custom=MARCH)
    practice = await prac(db_tx, ANNUAL, subject=company)
    claim_id = await claim(db_tx, practice, company, "FY2026", "annual_company_tax", fye="12-31")
    read = await desk(db_tx)
    (row,) = read["to_review"]
    assert row["claim_id"] == claim_id
    assert (row["reason"], row["reasons"]) == (
        "fiscal_year_end_changed",
        ["fiscal_year_end_changed"],
    )
    assert (row["fiscal_year_end_at_claim"], row["fiscal_year_end"]) == ("12-31", "03-31")
    assert B33_REVIEW_KEYS <= set(row)
    # nothing is moved: the history still lists the claim, and the window starts after it
    (entry,) = [
        e
        for e in (await history(db_tx))["companies"][0]["duties"]
        if e["duty_key"] == "annual_company_tax"
    ]
    assert [c["claim_id"] for c in entry["claims"]] == [claim_id]
    assert not [
        p
        for p in read["proposals"]
        if p["duty_key"] == "annual_company_tax" and p["period_key"] <= "FY2026"
    ]


@pytest.mark.asyncio
async def test_a_claim_with_no_year_end_or_the_same_one_or_another_unit_is_not_flagged(
    db_tx,
) -> None:
    await world(db_tx)
    company = await co(db_tx, custom=MARCH)
    await claim(
        db_tx, await prac(db_tx, ANNUAL, subject=company), company, "FY2026", "annual_company_tax"
    )
    same = await co(db_tx, "Test Company B", custom=MARCH)
    await claim(
        db_tx,
        await prac(db_tx, ANNUAL, subject=same),
        same,
        "FY2026",
        "annual_company_tax",
        fye="03-31",
    )
    other = await co(db_tx, "Test Company C", custom=MARCH)
    await claim(
        db_tx, await prac(db_tx, subject=other), other, "2026-11", "monthly_tax", fye="12-31"
    )
    await claim(
        db_tx,
        await prac(db_tx, LKPM, subject=other),
        other,
        "2026-Q2",
        "investment_report",
        fye="12-31",
    )
    assert (await desk(db_tx))["to_review"] == []


@pytest.mark.asyncio
async def test_a_claim_of_a_non_claimer_type_with_a_changed_year_end_carries_both_reasons(
    db_tx,
) -> None:
    await world(db_tx)
    company = await co(db_tx, custom=MARCH)
    practice = await prac(db_tx, OTHER, subject=company)  # not a claimer of the duty
    await claim(db_tx, practice, company, "FY2026", "annual_company_tax", fye="12-31")
    (row,) = (await desk(db_tx))["to_review"]
    assert row["reason"] == "type_not_claimer"
    assert row["reasons"] == ["type_not_claimer", "fiscal_year_end_changed"]


@pytest.mark.asyncio
async def test_the_companies_read_carries_the_year_end_and_the_review_reasons_of_each_claim(
    db_tx,
) -> None:
    await world(db_tx)
    company = await co(db_tx, custom=MARCH)
    await claim(
        db_tx,
        await prac(db_tx, ANNUAL, subject=company),
        company,
        "FY2026",
        "annual_company_tax",
        fye="12-31",
    )
    await claim(
        db_tx, await prac(db_tx, subject=company), company, "2026-11", "monthly_tax", fye="12-31"
    )
    (read,) = (await history(db_tx))["companies"]
    assert read["fiscal_year_end"] == "03-31"
    by_duty = {e["duty_key"]: e for e in read["duties"]}
    (annual,) = by_duty["annual_company_tax"]["claims"]
    assert (annual["fiscal_year_end_at_claim"], annual["review_reasons"]) == (
        "12-31",
        ["fiscal_year_end_changed"],
    )
    (monthly,) = by_duty["monthly_tax"]["claims"]
    assert (monthly["fiscal_year_end_at_claim"], monthly["review_reasons"]) == ("12-31", [])
