"""The period identity of a practice (B3-2) on a real Postgres: migrations 428 and 468 executed in a scratch
schema first on the search path, inside the rolled-back transaction, and the service that reads and writes it.

The groups, types, practices, companies and links are scratch tables with only the columns the service and the
migration read. Nothing here touches the public tables. A refusal is proved by its code and its message and by
the rows being as they were. Invented names only.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import asyncpg
import pytest

from backend.services.crm.practice_cases import Viewer
from backend.services.crm.practice_periods import (
    PeriodRefused,
    claim_period,
    discharge_period,
    periods_of_practice,
    release_period,
    unit_of,
)
from backend.services.crm.practice_subject_company import (
    SubjectRefused,
    clear_subject,
    set_subject,
)
from backend.tests.db.required_slots_ddl import PAPERS_DDL, SLOTS_DDL

BACKEND = Path(__file__).resolve().parents[2]
MIGRATIONS = BACKEND / "db" / "migrations_v2"
FORWARDS = tuple(
    (MIGRATIONS / name).read_text(encoding="utf-8").split("-- === ROLLBACK ===")[0]
    for name in (
        "428_practice_subject_company.sql",
        "468_practice_periods.sql",
        "470_duty_open_requests.sql",
        "473_company_document_reuse.sql",
    )
)
SCHEMA = "zz_periods_service"
ME = "me@example.test"
PEER = "peer@example.test"
MONTHLY = "tax_monthly_bundled_0_50"
RETIRED = "tax_monthly_basic_200_plus"
ANNUAL = "tax_annual_company"
OTHER = "zz_other_type"
DDL = """
CREATE TABLE practice_types (id serial PRIMARY KEY, code varchar UNIQUE, category text);
CREATE TABLE service_groups (key varchar(40) PRIMARY KEY, label text NOT NULL);
CREATE TABLE service_group_members (
    group_key varchar(40) NOT NULL REFERENCES service_groups(key),
    practice_type_id integer NOT NULL REFERENCES practice_types(id),
    PRIMARY KEY (group_key, practice_type_id)
);
CREATE TABLE clients (id serial PRIMARY KEY);
CREATE TABLE companies (
    id serial PRIMARY KEY, company_name text, custom_fields jsonb NOT NULL DEFAULT '{}'
);
CREATE TABLE client_company_links (
    id serial PRIMARY KEY,
    client_id integer NOT NULL REFERENCES clients(id),
    company_id integer NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    role text,
    status text,
    end_date date
);
CREATE TABLE practices (
    id serial PRIMARY KEY,
    practice_type_id integer REFERENCES practice_types(id),
    client_id integer REFERENCES clients(id),
    status varchar(50) NOT NULL DEFAULT 'in_progress',
    created_by varchar(255),
    assigned_to varchar(255),
    invoice_company_id integer REFERENCES companies(id),
    metadata jsonb NOT NULL DEFAULT '{}'
);
INSERT INTO clients DEFAULT VALUES;
INSERT INTO practice_types (code, category) VALUES
    ('tax_monthly_bundled_0_50', 'tax_monthly_bundled'), ('tax_monthly_basic_200_plus', 'tax_monthly'),
    ('tax_annual_company', 'tax_annual'), ('zz_other_type', 'other');
INSERT INTO service_groups (key, label) VALUES
    ('monthly_tax', 'Monthly tax'), ('investment_report', 'Investment activity report (LKPM)'),
    ('annual_company_tax', 'Annual company tax');
INSERT INTO service_group_members (group_key, practice_type_id)
    SELECT 'monthly_tax', id FROM practice_types WHERE code = 'tax_monthly_bundled_0_50'
    UNION SELECT 'annual_company_tax', id FROM practice_types WHERE code = 'tax_annual_company';
"""
SEES_ALL = Viewer(owners=None, can_change=lambda *_: True)
SEES_MINE = Viewer(owners=[ME], can_change=lambda *_: True)
SEES_PEER = Viewer(owners=[PEER], can_change=lambda *_: True)


async def build(conn: asyncpg.Connection) -> None:
    await conn.execute(DDL + SLOTS_DDL + PAPERS_DDL)
    for forward in FORWARDS:
        await conn.execute(forward)


async def _world(conn: asyncpg.Connection) -> None:
    await conn.execute(f"CREATE SCHEMA {SCHEMA}")
    await conn.execute(f"SET LOCAL search_path TO {SCHEMA}, public")
    await build(conn)


async def co(conn: asyncpg.Connection, linked: bool = True, name: str = "Test Company A") -> int:
    company = await conn.fetchval(
        "INSERT INTO companies (company_name) VALUES ($1) RETURNING id", name
    )
    if linked:
        await conn.execute(
            "INSERT INTO client_company_links (client_id, company_id, role) VALUES (1, $1, 'owner')",
            company,
        )
    return company


async def p(
    conn: asyncpg.Connection,
    code: str = MONTHLY,
    *,
    status: str = "in_progress",
    subject: int | None = None,
    assigned: str = ME,
) -> int:
    practice = await conn.fetchval(
        "INSERT INTO practices (practice_type_id, client_id, status, created_by, assigned_to) "
        "SELECT id, 1, $2, $3, $3 FROM practice_types WHERE code = $1 RETURNING id",
        code,
        status,
        assigned,
    )
    if subject is not None:
        await conn.execute(
            "INSERT INTO practice_subject_company (practice_id, company_id, set_by) VALUES ($1, $2, 'x')",
            practice,
            subject,
        )
    return practice


async def _snapshot(conn: asyncpg.Connection) -> list:
    return [
        [tuple(r.values()) for r in await conn.fetch(f"SELECT * FROM {t} ORDER BY 1, 2")]
        for t in ("practice_periods", "practice_subject_company")
    ]


async def refusal(conn: asyncpg.Connection, call, *args, **kwargs) -> PeriodRefused:
    before = await _snapshot(conn)
    with pytest.raises(PeriodRefused) as info:
        await call(conn, *args, **kwargs)
    assert await _snapshot(conn) == before
    return info.value


async def claim(conn, practice: int, key: str = "2026-11", duty: str = "monthly_tax", **kwargs):
    return await claim_period(conn, practice, duty, key, ME, **kwargs)


def live(read: dict) -> list[dict]:
    return [c for c in read["claims"] if c["live"]]


def test_the_unit_of_a_key() -> None:
    assert [unit_of(k) for k in ("2026-11", "2026-Q4", "FY2026")] == ["month", "quarter", "year"]
    for bad in ("2026-13", "2026-00", "2026-Q5", "FY26", "2026", "", "2026-11 ", "x"):
        assert unit_of(bad) is None, bad


def test_every_claim_goes_through_the_one_function() -> None:
    writers = [
        path.relative_to(BACKEND).as_posix()
        for path in BACKEND.rglob("*.py")
        if "tests" not in path.relative_to(BACKEND).parts
        and re.search(
            r"INSERT\s+INTO\s+practice_periods", path.read_text(encoding="utf-8"), re.IGNORECASE
        )
    ]
    assert writers == ["services/crm/practice_periods.py"]


@pytest.mark.asyncio
async def test_the_read_of_an_absent_practice_is_none_and_of_a_new_one_lists_what_its_type_can_claim(
    db_tx,
) -> None:
    await _world(db_tx)
    assert await periods_of_practice(db_tx, 99999) is None
    # a bundled tier is a claimer of all three duties (468, 3.3 point 3)
    assert await periods_of_practice(db_tx, await p(db_tx)) == {
        "claims": [],
        "duties": [
            {"key": "annual_company_tax", "label": "Annual company tax", "unit": "year"},
            {
                "key": "investment_report",
                "label": "Investment activity report (LKPM)",
                "unit": "quarter",
            },
            {"key": "monthly_tax", "label": "Monthly tax", "unit": "month"},
        ],
    }
    assert (await periods_of_practice(db_tx, await p(db_tx, OTHER)))["duties"] == []
    assert [
        d["key"] for d in (await periods_of_practice(db_tx, await p(db_tx, RETIRED)))["duties"]
    ] == ["monthly_tax"]


@pytest.mark.asyncio
async def test_a_claim_without_a_subject_sets_the_subject_and_the_read_shows_the_claim(
    db_tx,
) -> None:
    await _world(db_tx)
    company = await co(db_tx)
    practice = await p(db_tx)
    read = await claim(db_tx, practice, company_id=company)
    (one,) = read["claims"]
    assert (one["company_id"], one["company_name"], one["duty_key"], one["duty_label"]) == (
        company,
        "Test Company A",
        "monthly_tax",
        "Monthly tax",
    )
    assert (one["unit"], one["period_key"], one["live"], one["recorded_by"]) == (
        "month",
        "2026-11",
        True,
        ME,
    )
    assert (
        one["discharged_on"],
        one["discharge_references"],
        one["discharged_by"],
        one["released_at"],
    ) == (None, None, None, None)
    assert (
        await db_tx.fetchval(
            "SELECT company_id FROM practice_subject_company WHERE practice_id = $1", practice
        )
        == company
    )


@pytest.mark.asyncio
async def test_a_claim_on_a_practice_with_a_subject_needs_no_company_or_the_same_one(db_tx) -> None:
    await _world(db_tx)
    company = await co(db_tx)
    first, second = await p(db_tx, subject=company), await p(db_tx, subject=company)
    assert len(live(await claim(db_tx, first))) == 1
    assert len(live(await claim(db_tx, second, "2026-12", company_id=company))) == 1


@pytest.mark.asyncio
async def test_a_replay_changes_nothing(db_tx) -> None:
    await _world(db_tx)
    company = await co(db_tx)
    practice = await p(db_tx, subject=company)
    first = await claim(db_tx, practice)
    again = await claim(db_tx, practice)
    assert again == first
    assert await db_tx.fetchval("SELECT count(*) FROM practice_periods") == 1


@pytest.mark.asyncio
async def test_each_refusal_of_a_claim_has_its_code_and_writes_nothing(db_tx) -> None:
    await _world(db_tx)
    company, unlinked, other = await co(db_tx), await co(db_tx, linked=False), await co(db_tx)
    subject_practice = await p(db_tx, subject=company)
    bare = await p(db_tx)

    assert (
        await refusal(db_tx, claim_period, 99999, "monthly_tax", "2026-11", ME)
    ).code == "practice_not_found"
    for status in ("completed", "cancelled"):
        closed = await p(db_tx, status=status, subject=company)
        assert (
            await refusal(db_tx, claim_period, closed, "monthly_tax", "2026-11", ME)
        ).code == "practice_closed"
    assert (
        await refusal(db_tx, claim_period, subject_practice, "no_such_duty", "2026-11", ME)
    ).code == "duty_not_found"
    for key in ("2026-Q1", "FY2026", "2026-13", "nonsense"):
        assert (
            await refusal(db_tx, claim_period, subject_practice, "monthly_tax", key, ME)
        ).code == "period_unit_mismatch"
    assert (
        await refusal(
            db_tx,
            claim_period,
            await p(db_tx, OTHER, subject=company),
            "monthly_tax",
            "2026-11",
            ME,
        )
    ).code == "type_not_claimer"
    assert (
        await refusal(
            db_tx,
            claim_period,
            await p(db_tx, ANNUAL, subject=company),
            "monthly_tax",
            "2026-11",
            ME,
        )
    ).code == "type_not_claimer"
    assert (
        await refusal(db_tx, claim_period, bare, "monthly_tax", "2026-11", ME)
    ).code == "company_required"
    assert (
        await refusal(
            db_tx, claim_period, subject_practice, "monthly_tax", "2026-11", ME, company_id=other
        )
    ).code == "company_mismatch"
    assert (
        await refusal(db_tx, claim_period, bare, "monthly_tax", "2026-11", ME, company_id=unlinked)
    ).code == "company_not_linked"
    assert (
        await refusal(db_tx, claim_period, bare, "monthly_tax", "2026-11", ME, company_id=999999)
    ).code == "company_not_found"


@pytest.mark.asyncio
async def test_a_second_practice_on_the_key_is_refused_with_the_holder_for_a_viewer_who_sees_it(
    db_tx,
) -> None:
    await _world(db_tx)
    company = await co(db_tx)
    holder, second = await p(db_tx, subject=company), await p(db_tx, subject=company, assigned=PEER)
    await claim(db_tx, holder)
    seen = await refusal(
        db_tx, claim_period, second, "monthly_tax", "2026-11", PEER, viewer=SEES_ALL
    )
    assert (seen.code, seen.holder) == ("period_already_claimed", {"practice_id": holder})
    mine = await refusal(
        db_tx, claim_period, second, "monthly_tax", "2026-11", PEER, viewer=SEES_MINE
    )
    assert (mine.code, mine.holder) == ("period_already_claimed", {"practice_id": holder})
    blind = await refusal(
        db_tx, claim_period, second, "monthly_tax", "2026-11", PEER, viewer=SEES_PEER
    )
    assert (blind.code, blind.holder) == ("period_already_claimed", None)
    nobody = await refusal(db_tx, claim_period, second, "monthly_tax", "2026-11", PEER)
    assert nobody.holder is None


@pytest.mark.asyncio
async def test_a_holder_that_is_cancelled_loses_its_claim_to_the_next_practice(db_tx) -> None:
    await _world(db_tx)
    company = await co(db_tx)
    holder, next_one = await p(db_tx, subject=company), await p(db_tx, subject=company)
    await claim(db_tx, holder)
    await db_tx.execute("UPDATE practices SET status = 'cancelled' WHERE id = $1", holder)
    read = await claim(db_tx, next_one)
    assert [c["live"] for c in read["claims"]] == [True]
    old = (await periods_of_practice(db_tx, holder))["claims"]
    assert [(c["live"], c["released_at"] is not None) for c in old] == [(False, True)]
    assert (
        await db_tx.fetchval("SELECT count(*) FROM practice_periods WHERE released_at IS NULL") == 1
    )


@pytest.mark.asyncio
async def test_a_completed_holder_keeps_its_claim(db_tx) -> None:
    await _world(db_tx)
    company = await co(db_tx)
    holder, other = await p(db_tx, subject=company), await p(db_tx, subject=company)
    await claim(db_tx, holder)
    await db_tx.execute("UPDATE practices SET status = 'completed' WHERE id = $1", holder)
    assert (
        await refusal(db_tx, claim_period, other, "monthly_tax", "2026-11", ME)
    ).code == "period_already_claimed"


@pytest.mark.asyncio
async def test_release_then_another_practice_claims_and_releasing_twice_is_once(db_tx) -> None:
    await _world(db_tx)
    company = await co(db_tx)
    holder, other = await p(db_tx, subject=company), await p(db_tx, subject=company)
    read = await claim(db_tx, holder)
    claim_id = read["claims"][0]["id"]
    released = await release_period(db_tx, holder, claim_id)
    assert [c["live"] for c in released["claims"]] == [False]
    stamp = released["claims"][0]["released_at"]
    again = await release_period(db_tx, holder, claim_id)
    assert again["claims"][0]["released_at"] == stamp
    assert len(live(await claim(db_tx, other))) == 1
    assert await db_tx.fetchval("SELECT count(*) FROM practice_periods") == 2


@pytest.mark.asyncio
async def test_release_refusals(db_tx) -> None:
    await _world(db_tx)
    company = await co(db_tx)
    practice, other = await p(db_tx, subject=company), await p(db_tx, subject=company)
    mine = (await claim(db_tx, practice))["claims"][0]["id"]
    theirs = (await claim(db_tx, other, "2026-12"))["claims"][0]["id"]
    assert (await refusal(db_tx, release_period, 99999, mine)).code == "practice_not_found"
    assert (await refusal(db_tx, release_period, practice, theirs)).code == "claim_not_found"
    assert (await refusal(db_tx, release_period, practice, 999999)).code == "claim_not_found"
    for status in ("completed", "cancelled"):
        await db_tx.execute("UPDATE practices SET status = $2 WHERE id = $1", practice, status)
        assert (await refusal(db_tx, release_period, practice, mine)).code == "practice_closed"


@pytest.mark.asyncio
async def test_discharge_writes_the_date_the_receipts_and_the_actor_and_writing_again_corrects(
    db_tx,
) -> None:
    from datetime import date

    await _world(db_tx)
    company = await co(db_tx)
    practice = await p(db_tx, subject=company)
    claim_id = (await claim(db_tx, practice))["claims"][0]["id"]
    read = await discharge_period(
        db_tx, practice, claim_id, date(2026, 12, 5), [" LK1 ", "", "LK2"], PEER
    )
    one = read["claims"][0]
    assert (one["discharged_on"], one["discharge_references"], one["discharged_by"]) == (
        "2026-12-05",
        ["LK1", "LK2"],
        PEER,
    )
    read = await discharge_period(db_tx, practice, claim_id, date(2026, 12, 6), None, ME)
    one = read["claims"][0]
    assert (one["discharged_on"], one["discharge_references"], one["discharged_by"]) == (
        "2026-12-06",
        None,
        ME,
    )
    read = await discharge_period(db_tx, practice, claim_id, date(2026, 12, 7), ["  "], ME)
    assert read["claims"][0]["discharge_references"] is None


@pytest.mark.asyncio
async def test_discharge_on_a_completed_practice_succeeds_and_on_a_cancelled_one_is_refused(
    db_tx,
) -> None:
    from datetime import date

    await _world(db_tx)
    company = await co(db_tx)
    practice = await p(db_tx, subject=company)
    claim_id = (await claim(db_tx, practice))["claims"][0]["id"]
    await db_tx.execute("UPDATE practices SET status = 'completed' WHERE id = $1", practice)
    read = await discharge_period(db_tx, practice, claim_id, date(2026, 12, 5), ["LK9"], PEER)
    assert read["claims"][0]["discharged_by"] == PEER
    await db_tx.execute("UPDATE practices SET status = 'cancelled' WHERE id = $1", practice)
    refused = await refusal(
        db_tx, discharge_period, practice, claim_id, date(2026, 12, 6), None, ME
    )
    assert refused.code == "practice_cancelled"


@pytest.mark.asyncio
async def test_discharge_refusals(db_tx) -> None:
    from datetime import date

    await _world(db_tx)
    company = await co(db_tx)
    practice, other = await p(db_tx, subject=company), await p(db_tx, subject=company)
    mine = (await claim(db_tx, practice))["claims"][0]["id"]
    theirs = (await claim(db_tx, other, "2026-12"))["claims"][0]["id"]
    day = date(2026, 12, 5)
    assert (
        await refusal(db_tx, discharge_period, 99999, mine, day, None, ME)
    ).code == "practice_not_found"
    assert (
        await refusal(db_tx, discharge_period, practice, theirs, day, None, ME)
    ).code == "claim_not_found"
    await release_period(db_tx, practice, mine)
    assert (
        await refusal(db_tx, discharge_period, practice, mine, day, None, ME)
    ).code == "claim_released"


@pytest.mark.asyncio
async def test_a_practice_of_a_retired_tier_claims(db_tx) -> None:
    await _world(db_tx)
    company = await co(db_tx)
    read = await claim(db_tx, await p(db_tx, RETIRED, subject=company), "2026-12")
    assert [(c["duty_key"], c["period_key"]) for c in live(read)] == [("monthly_tax", "2026-12")]


@pytest.mark.asyncio
async def test_the_subject_cannot_change_or_go_while_a_claim_is_live_and_can_after_its_release(
    db_tx,
) -> None:
    await _world(db_tx)
    company, other = await co(db_tx), await co(db_tx)
    practice = await p(db_tx, subject=company)
    claim_id = (await claim(db_tx, practice))["claims"][0]["id"]
    before = await _snapshot(db_tx)
    with pytest.raises(SubjectRefused) as info:
        await set_subject(db_tx, practice, other, ME)
    assert info.value.code == "period_claimed"
    assert (
        info.value.message
        == "This practice holds a period for its company: release the period first."
    )
    with pytest.raises(SubjectRefused) as info:
        await clear_subject(db_tx, practice)
    assert info.value.code == "period_claimed"
    assert await _snapshot(db_tx) == before
    again = await set_subject(db_tx, practice, company, PEER)
    assert again["subject"]["company_id"] == company and again["subject"]["set_by"] == PEER
    await release_period(db_tx, practice, claim_id)
    assert (await set_subject(db_tx, practice, other, ME))["subject"]["company_id"] == other
    assert (await clear_subject(db_tx, practice))["subject"] is None


@pytest.mark.asyncio
async def test_a_backfilled_claim_with_no_subject_also_holds_the_subject_still(db_tx) -> None:
    await _world(db_tx)
    company, other = await co(db_tx), await co(db_tx)
    practice = await p(db_tx)
    await db_tx.execute(
        "INSERT INTO practice_periods (practice_id, company_id, duty_key, period_key, recorded_by) "
        "VALUES ($1, $2, 'monthly_tax', '2026-10', 'x')",
        practice,
        company,
    )
    with pytest.raises(SubjectRefused) as info:
        await set_subject(db_tx, practice, other, ME)
    assert info.value.code == "period_claimed"
    assert (await set_subject(db_tx, practice, company, ME))["subject"]["company_id"] == company


async def _company_with(conn: asyncpg.Connection, custom: str) -> int:
    company = await co(conn)
    await conn.execute(
        "UPDATE companies SET custom_fields = $2::jsonb WHERE id = $1", company, custom
    )
    return company


@pytest.mark.asyncio
async def test_a_claim_records_the_year_end_the_engine_reads(db_tx) -> None:
    await _world(db_tx)
    for custom, expected in (
        ("{}", "12-31"),
        ('{"fiscal_year_end": "03-31"}', "03-31"),
        ('{"fiscal_year_end": "13-40"}', "12-31"),
    ):
        company = await _company_with(db_tx, custom)
        read = await claim(db_tx, await p(db_tx, subject=company))
        (one,) = read["claims"]
        assert one["fiscal_year_end_at_claim"] == expected, custom
        assert (
            await db_tx.fetchval(
                "SELECT fiscal_year_end_at_claim FROM practice_periods WHERE id = $1", one["id"]
            )
            == expected
        )


@pytest.mark.asyncio
async def test_a_year_end_the_column_cannot_hold_is_recorded_as_null_and_the_claim_is_written(
    db_tx,
) -> None:
    await _world(db_tx)
    for value in ("０３-３１", "03-31\n"):
        company = await _company_with(db_tx, json.dumps({"fiscal_year_end": value}))
        read = await claim(db_tx, await p(db_tx, subject=company))
        (one,) = read["claims"]
        assert one["live"] and one["fiscal_year_end_at_claim"] is None, value


@pytest.mark.asyncio
async def test_a_replay_keeps_the_recorded_year_end_and_a_replacing_claim_records_the_current_one(
    db_tx,
) -> None:
    await _world(db_tx)
    company = await _company_with(db_tx, "{}")
    practice = await p(db_tx, subject=company)
    await claim(db_tx, practice)
    await db_tx.execute(
        'UPDATE companies SET custom_fields = \'{"fiscal_year_end": "03-31"}\' WHERE id = $1',
        company,
    )
    read = await claim(db_tx, practice)  # a replay: nothing is written
    assert [c["fiscal_year_end_at_claim"] for c in read["claims"]] == ["12-31"]
    # a cancelled holder's claim is replaced by a claim that records today's year end
    await db_tx.execute("UPDATE practices SET status = 'cancelled' WHERE id = $1", practice)
    other = await p(db_tx, subject=company)
    read = await claim(db_tx, other)
    assert [c["fiscal_year_end_at_claim"] for c in read["claims"] if c["live"]] == ["03-31"]
