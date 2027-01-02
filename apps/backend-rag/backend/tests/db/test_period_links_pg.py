"""The D5 period links (B3-5) on a real Postgres: the practice read, the client read and the opening.

A link that is one per period keeps one practice per period of the company's duty. The world is a scratch
schema first on the search path inside the rolled-back transaction: the cards and links of 396 to 441, then
424, 428, 442, 443, 468 and 470, so ``duty_kinds``, ``duty_claimers`` and ``practice_periods`` are the real
ones. The opening is the route function over a pool double. The day of the reads is fixed at 2026-12-09.
Invented names and ``example.test`` mailboxes only.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from fastapi import BackgroundTasks, HTTPException, Response

from backend.app.core.config import settings
from backend.app.routers import crm_practices
from backend.app.routers.crm_practices import LinkOpening
from backend.services.compliance.obligations_register import profile_inputs
from backend.services.crm import period_links, service_links
from backend.services.crm.duty_reads import dates_for_period
from backend.services.crm.practice_cases import Viewer
from backend.services.crm.practice_periods import PeriodRefused
from backend.services.crm.service_links import leads_to_for_client, leads_to_for_practice
from backend.tests.db.query_counter import CountingConnection
from backend.tests.db.required_slots_ddl import PAPERS_DDL
from backend.tests.db.test_create_practice_on_pg import PoolDouble
from backend.tests.db.test_link_openings_pg import ME, ME_EMAIL, PEER, PEER_EMAIL, case_of
from backend.tests.db.test_service_links_pg import M442, M443, group, link, type_id
from backend.tests.db.test_situation_write_pg import _build, _build_committed, _forward

SCHEMA = "zz_period_links"
TODAY = date(2026, 12, 9)
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
YEAR_DUES = {"FY2025": "2026-04-30", "FY2026": "2027-04-30", "FY2027": "2028-05-01"}
QUARTER_DUES = {
    "2026-Q1": "2026-04-15",
    "2026-Q2": "2026-07-15",
    "2026-Q3": "2026-10-15",
    "2026-Q4": "2027-01-10",  # moved by OSS notice, the other years stay on the 15th
    "2027-Q1": "2027-04-15",
    "2027-Q2": "2027-07-15",
    "2027-Q3": "2027-10-15",
    "2027-Q4": "2028-01-15",
}
TOUCHED = (
    "practices",
    "practice_types",
    "clients",
    "companies",
    "client_company_links",
    "team_members",
    "timeline_events",
    "activity_log",
    "client_family_members",
    "practice_cases",
    "practice_case_members",
    "practice_case_declines",
    "practice_subject_company",
    "practice_link_decisions",
    "practice_link_openings",
    "practice_situation",
    "situation_questions",
    "service_groups",
    "service_group_members",
    "service_links",
    "service_link_conditions",
    "practice_required_documents",
    "duty_kinds",
    "duty_claimers",
    "practice_periods",
    "duty_open_requests",
)
DDL = """
ALTER TABLE practice_types ADD COLUMN name text, ADD COLUMN category text,
    ADD COLUMN base_price numeric, ADD COLUMN required_documents jsonb;
ALTER TABLE practices ADD COLUMN client_id integer, ADD COLUMN priority varchar DEFAULT 'normal',
    ADD COLUMN quoted_price numeric, ADD COLUMN notes text, ADD COLUMN internal_notes text,
    ADD COLUMN inquiry_date timestamptz, ADD COLUMN uuid uuid DEFAULT gen_random_uuid(),
    ADD COLUMN family_member_id bigint, ADD COLUMN discount_amount numeric,
    ADD COLUMN discount_reason text, ADD COLUMN invoice_company_id integer,
    ADD COLUMN metadata jsonb NOT NULL DEFAULT '{}',
    ADD COLUMN created_at timestamptz NOT NULL DEFAULT now();
CREATE TABLE clients (
    id serial PRIMARY KEY, full_name varchar NOT NULL, assigned_to varchar,
    last_interaction_date timestamptz
);
CREATE TABLE client_family_members (id bigserial PRIMARY KEY, client_id integer, full_name text);
CREATE TABLE companies (
    id serial PRIMARY KEY, company_name text, company_type text, status text,
    custom_fields jsonb NOT NULL DEFAULT '{}'
);
CREATE TABLE client_company_links (
    id serial PRIMARY KEY, client_id integer NOT NULL REFERENCES clients(id),
    company_id integer NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    role text, status text, end_date date
);
CREATE TABLE timeline_events (
    id serial PRIMARY KEY, client_id integer, practice_id integer, event_type text, title text,
    description text, event_date timestamptz, client_visible boolean, color text, created_by text
);
CREATE TABLE activity_log (
    id serial PRIMARY KEY, entity_type text, entity_id integer, action text,
    performed_by text, description text, changes jsonb, performed_at timestamptz DEFAULT now()
);
CREATE TABLE team_members (
    id serial PRIMARY KEY, email text, full_name text, role text, department text, active boolean
);
"""
MIGRATIONS_OF_THE_WORLD = (
    "424_practice_cases.sql",
    "428_practice_subject_company.sql",
    M442,
    M443,
    "468_practice_periods.sql",
    "469_company_duty_decisions.sql",
    "470_duty_open_requests.sql",
    "473_company_document_reuse.sql",
)


async def company(
    conn,
    client: int | None,
    name: str,
    ctype: str = "PT PMA",
    *,
    status: str = "active",
    ended: bool = False,
    custom: str = "{}",
) -> int:
    company_id = await conn.fetchval(
        "INSERT INTO companies (company_name, company_type, status, custom_fields) "
        "VALUES ($1, $2, $3, $4::jsonb) RETURNING id",
        name,
        ctype,
        status,
        custom,
    )
    if client is not None:
        await link_company(conn, client, company_id, ended=ended)
    return company_id


async def link_company(conn, client: int, company_id: int, *, ended: bool = False) -> None:
    await conn.execute(
        "INSERT INTO client_company_links (client_id, company_id, role, status, end_date) "
        "VALUES ($1, $2, 'owner', 'active', $3)",
        client,
        company_id,
        date(2026, 1, 1) if ended else None,
    )


async def practice(
    conn,
    w: dict,
    type_key: str = "zz_from_type",
    *,
    status: str = "in_progress",
    owner: str = ME_EMAIL,
    client: int | None = None,
    about: int | None = None,
) -> int:
    practice_id = await conn.fetchval(
        "INSERT INTO practices (client_id, practice_type_id, status, created_by, assigned_to) "
        "VALUES ($1, $2, $3, $4, $4) RETURNING id",
        client or w["client"],
        w["types"][type_key],
        status,
        owner,
    )
    if about is not None:
        await conn.execute(
            "INSERT INTO practice_subject_company (practice_id, company_id, set_by) VALUES ($1, $2, $3)",
            practice_id,
            about,
            ME_EMAIL,
        )
    return practice_id


async def claim(
    conn,
    practice_id: int,
    company_id: int,
    key: str,
    duty: str = "zz_year",
    *,
    recorded: datetime = NOW,
    released: datetime | None = None,
) -> int:
    return await conn.fetchval(
        "INSERT INTO practice_periods "
        "(practice_id, company_id, duty_key, period_key, recorded_by, recorded_at, released_at) "
        "VALUES ($1, $2, $3, $4, 'x', $5, $6) RETURNING id",
        practice_id,
        company_id,
        duty,
        key,
        recorded,
        released,
    )


async def holder_of(
    conn, w: dict, key: str, duty: str = "zz_year", *, company_id: int | None = None, **kwargs
) -> int:
    """A bundled practice that holds one period."""
    held_by = await practice(conn, w, "zz_bundled", **kwargs)
    await claim(conn, held_by, company_id or w["E"], key, duty)
    return held_by


async def world(conn, monkeypatch, *, committed: bool = False, schema: str = SCHEMA) -> dict:
    """One unassigned client with six companies, a source type with a year link, a quarter link, a case
    link and a period link to a group that is no duty. ``ME`` sees everything, ``PEER`` only their own."""
    await (_build_committed if committed else _build)(conn, schema)
    await conn.execute(DDL)
    await conn.execute(PAPERS_DDL)
    for name in MIGRATIONS_OF_THE_WORLD:
        await conn.execute(_forward(name))
    found = await conn.fetchval(
        "SELECT count(*) FROM pg_tables WHERE schemaname = $1 AND tablename = ANY($2::text[])",
        schema,
        list(TOUCHED),
    )
    assert found == len(TOUCHED), "a table of the period links is missing from the scratch schema"
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "")
    monkeypatch.setenv("PROCESS_VIEW_GRANTS_JSON", json.dumps({ME_EMAIL: "all"}))

    async def no_cache(_pattern: str) -> int:
        return 0

    monkeypatch.setattr(crm_practices, "invalidate_cache", no_cache)
    await conn.execute(
        "INSERT INTO team_members (email, full_name, role, department, active) "
        "VALUES ($1, 'Fixture Me', 'team', 'setup', true), ($2, 'Fixture Peer', 'team', 'setup', true)",
        ME_EMAIL,
        PEER_EMAIL,
    )
    types = {
        code: await type_id(conn, code, name=code)
        for code in (
            "zz_from_type",
            "zz_annual",
            "zz_annual_b",
            "zz_lkpm",
            "zz_bundled",
            "zz_case_type",
            "zz_loose_type",
        )
    }
    await group(conn, "zz_from", types["zz_from_type"])
    await group(conn, "zz_year", types["zz_annual"], types["zz_annual_b"])
    await group(conn, "zz_quarter", types["zz_lkpm"])
    await group(conn, "zz_case", types["zz_case_type"])
    await group(conn, "zz_noduty", types["zz_loose_type"])
    links = {}
    for sort, (name, target, one_per) in enumerate(
        (
            ("year", "zz_year", "period"),
            ("quarter", "zz_quarter", "period"),
            ("case", "zz_case", "case"),
            ("noduty", "zz_noduty", "period"),
        ),
        start=1,
    ):
        links[name] = await link(conn, "zz_from", target, sort=sort)
        if one_per == "period":
            await conn.execute(
                "UPDATE service_links SET one_per = 'period', period = 'year' WHERE id = $1",
                links[name],
            )
    await conn.execute(
        "INSERT INTO duty_kinds (key, unit, rule_ids, opens, look_back) VALUES "
        "('zz_year', 'year', '{spt_tahunan_badan}', 'period_end', 1), "
        "('zz_quarter', 'quarter', '{lkpm_quarterly}', 'period_end', 2)"
    )
    for duty, codes in (
        ("zz_year", ("zz_annual", "zz_annual_b", "zz_bundled")),
        ("zz_quarter", ("zz_lkpm", "zz_bundled")),
    ):
        for code in codes:
            await conn.execute("INSERT INTO duty_claimers VALUES ($1, $2)", duty, types[code])
    client = await conn.fetchval(
        "INSERT INTO clients (full_name) VALUES ('Example Client') RETURNING id"
    )
    w = {"types": types, "links": links, "client": client}
    w["E"] = await company(conn, client, "Zz Company E")
    w["F"] = await company(conn, client, "Zz Company F", "PMA")
    w["G"] = await company(conn, client, "Zz Company G", ended=True)
    w["H"] = await company(conn, client, "Zz Company H", status="inactive")
    w["U"] = await company(conn, None, "Zz Company U")
    w["C"] = await company(conn, client, "Zz Company C", "CV")
    w["source"] = await practice(conn, w, about=w["E"])
    return w


def viewer(owners: list[str] | None = None) -> Viewer:
    return Viewer(owners=owners, can_change=lambda _created, _assigned: True)


async def read(conn, w: dict, source: int | None = None, *, who=None, today: date = TODAY) -> dict:
    got = await leads_to_for_practice(
        conn, source or w["source"], viewer=who if who is not None else viewer(), today=today
    )
    return {item["id"]: item for item in got["links"]}


async def periods(conn, w: dict, name: str, source: int | None = None, **kwargs) -> dict:
    return (await read(conn, w, source, **kwargs))[w["links"][name]]["periods"]


def engine_dates(rule: str, key: str, ctype: str = "PT PMA", custom: str = "{}") -> list:
    inputs = profile_inputs(None, {"company_type": ctype, "custom_fields": custom})
    return dates_for_period([rule], inputs, key, TODAY)


def entry(rule: str, key: str, due: str, held_by: dict | None = None) -> dict:
    return {
        "period_key": key,
        "period_label": key,
        "due_date": due,
        "overdue": due < TODAY.isoformat(),
        "dates": engine_dates(rule, key),
        "held_by": held_by,
    }


async def open_(
    conn,
    w: dict,
    *,
    source: int | None = None,
    link_name: str = "year",
    type_key: str = "zz_annual",
    periods: list[str] | None = None,
    company_id: int | None = None,
    request_id: UUID | None = None,
    who: dict = ME,
    notify: bool = False,
    tasks: BackgroundTasks | None = None,
    pool: object | None = None,
) -> tuple[int, dict]:
    response = Response()
    answer = await crm_practices.open_linked_service(
        response=response,
        background_tasks=tasks if tasks is not None else BackgroundTasks(),
        practice_id=source or w["source"],
        link_id=w["links"][link_name],
        payload=LinkOpening(
            practice_type_id=w["types"][type_key],
            request_id=request_id or uuid4(),
            notify_client=notify,
            periods=periods,
            company_id=company_id,
        ),
        current_user=who,
        session_user=who,
        db_pool=pool or PoolDouble(conn),
    )
    return response.status_code, answer


async def footprint(conn) -> tuple:
    return tuple(
        [
            await conn.fetchval(f"SELECT count(*) FROM {table}")
            for table in (
                "practices",
                "practice_link_openings",
                "practice_periods",
                "practice_subject_company",
                "practice_case_members",
                "timeline_events",
            )
        ]
    )


async def refused(conn, w: dict, **kwargs) -> dict:
    """The detail of a refused opening; nothing was written."""
    before = await footprint(conn)
    with pytest.raises(HTTPException) as caught:
        await open_(conn, w, **kwargs)
    assert caught.value.status_code == 409
    assert await footprint(conn) == before
    return caught.value.detail


async def live_claims(conn, practice_id: int) -> list[tuple]:
    rows = await conn.fetch(
        "SELECT company_id, duty_key, period_key, fiscal_year_end_at_claim FROM practice_periods "
        "WHERE practice_id = $1 AND released_at IS NULL ORDER BY id",
        practice_id,
    )
    return [tuple(r) for r in rows]


async def subject_company(conn, practice_id: int) -> int | None:
    return await conn.fetchval(
        "SELECT company_id FROM practice_subject_company WHERE practice_id = $1", practice_id
    )


# ------------------------------------------------------------------ the practice read


@pytest.mark.asyncio
async def test_the_year_link_offers_three_fiscal_years_of_the_subject(db_tx, monkeypatch) -> None:
    w = await world(db_tx, monkeypatch)
    assert await periods(db_tx, w, "year") == {
        "duty_key": "zz_year",
        "unit": "year",
        "company": {"id": w["E"], "name": "Zz Company E"},
        "company_candidates": [],
        "offered": [entry("spt_tahunan_badan", key, due) for key, due in YEAR_DUES.items()],
        "covered_periods": [],
    }
    assert engine_dates("spt_tahunan_badan", "FY2027")[0]["needs_review_reason"] == (
        "holiday calendar for 2028 not loaded"
    )


@pytest.mark.asyncio
async def test_a_period_is_held_by_a_live_claim_of_a_practice_that_is_not_cancelled(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    held_by = await holder_of(db_tx, w, "FY2026")
    await holder_of(db_tx, w, "FY2025", status="cancelled")
    released = await practice(db_tx, w, "zz_bundled")
    await claim(db_tx, released, w["E"], "FY2027", released=NOW)
    got = await periods(db_tx, w, "year")
    assert [o["held_by"] for o in got["offered"]] == [None, {"practice_id": held_by}, None]
    assert got["covered_periods"] == [{"period_key": "FY2026", "held_by": {"practice_id": held_by}}]


@pytest.mark.asyncio
async def test_a_holder_the_viewer_may_not_see_is_hidden_never_dropped(db_tx, monkeypatch) -> None:
    w = await world(db_tx, monkeypatch)
    mine = await practice(db_tx, w, owner=PEER_EMAIL, about=w["E"])
    await holder_of(db_tx, w, "FY2026")
    for who in (viewer([PEER_EMAIL]), None):
        got = await leads_to_for_practice(db_tx, mine, viewer=who, today=TODAY)
        found = next(i for i in got["links"] if i["id"] == w["links"]["year"])["periods"]
        assert found["offered"][1]["held_by"] == {"hidden": True}
        assert found["covered_periods"] == [{"period_key": "FY2026", "held_by": {"hidden": True}}]


@pytest.mark.asyncio
async def test_without_a_subject_the_latest_live_claim_names_the_company(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    source = await practice(db_tx, w)
    await claim(db_tx, source, w["E"], "FY2000", recorded=NOW - timedelta(days=2))
    await claim(db_tx, source, w["F"], "FY2001", recorded=NOW - timedelta(days=1))
    got = await periods(db_tx, w, "year", source)
    assert got["company"] == {"id": w["F"], "name": "Zz Company F"}
    await db_tx.execute(
        "UPDATE client_company_links SET end_date = '2026-01-01' WHERE company_id = $1", w["F"]
    )
    got = await periods(db_tx, w, "year", source)
    assert got["company"] is None
    assert [c["id"] for c in got["company_candidates"]] == [w["C"], w["E"]]


@pytest.mark.asyncio
async def test_without_a_company_the_read_lists_the_candidates_and_no_dates(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    await holder_of(db_tx, w, "FY2026")
    ended = await practice(db_tx, w, about=w["G"])
    for source in (await practice(db_tx, w), ended):
        got = await periods(db_tx, w, "year", source)
        assert got["company"] is None and got["covered_periods"] == []
        assert got["company_candidates"] == [
            {"id": w["C"], "name": "Zz Company C"},
            {"id": w["E"], "name": "Zz Company E"},
            {"id": w["F"], "name": "Zz Company F"},
        ]
        assert got["offered"] == [
            {
                "period_key": key,
                "period_label": key,
                "due_date": None,
                "overdue": False,
                "dates": [],
                "held_by": None,
            }
            for key in YEAR_DUES
        ]


@pytest.mark.asyncio
async def test_the_quarter_link_offers_the_quarters_of_this_year_and_the_next(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    got = await periods(db_tx, w, "quarter")
    assert got["unit"] == "quarter"
    assert [(o["period_key"], o["due_date"]) for o in got["offered"]] == list(QUARTER_DUES.items())
    assert [o["overdue"] for o in got["offered"]] == [True] * 3 + [False] * 5
    assert all(
        d["needs_review_reason"].startswith("investment scale is not a profile attribute")
        for o in got["offered"]
        for d in o["dates"]
    )
    pma = await practice(db_tx, w, about=w["F"])
    assert [o["due_date"] for o in (await periods(db_tx, w, "quarter", pma))["offered"]] == list(
        QUARTER_DUES.values()
    )
    cv = await practice(db_tx, w, about=w["C"])
    assert all(
        o["dates"] == [] and o["due_date"] is None
        for o in (await periods(db_tx, w, "quarter", cv))["offered"]
    )


@pytest.mark.asyncio
async def test_the_offer_follows_the_company_year_end_and_the_day(db_tx, monkeypatch) -> None:
    w = await world(db_tx, monkeypatch)
    rolled = await periods(db_tx, w, "year", today=date(2027, 1, 1))
    assert [o["period_key"] for o in rolled["offered"]] == ["FY2026", "FY2027", "FY2028"]
    quarters = await periods(db_tx, w, "quarter", today=date(2027, 1, 1))
    assert [quarters["offered"][0]["period_key"], quarters["offered"][-1]["period_key"]] == [
        "2027-Q1",
        "2028-Q4",
    ]
    custom = '{"fiscal_year_end": "03-31"}'
    await db_tx.execute(
        "UPDATE companies SET custom_fields = $2::jsonb WHERE id = $1", w["E"], custom
    )
    got = await periods(db_tx, w, "year")
    assert [o["period_key"] for o in got["offered"]] == ["FY2026", "FY2027", "FY2028"]
    for offered in got["offered"]:
        assert offered["dates"] == engine_dates(
            "spt_tahunan_badan", offered["period_key"], custom=custom
        )


@pytest.mark.asyncio
async def test_only_period_links_gain_periods_and_the_flag_reads_no_duty(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    links = await read(db_tx, w)
    assert "periods" not in links[w["links"]["case"]]
    assert links[w["links"]["noduty"]]["periods"] is None

    counting = CountingConnection(db_tx)
    got = await leads_to_for_practice(counting, w["source"], with_periods=False)
    assert not any("periods" in item for item in got["links"])
    assert not any("duty_kinds" in sql for _, sql in counting.queries)

    await group(db_tx, "zz_only", w["types"]["zz_loose_type"])
    await link(db_tx, "zz_only", "zz_case")
    plain = await practice(db_tx, w, "zz_loose_type")
    counting = CountingConnection(db_tx)
    got = await leads_to_for_practice(counting, plain, viewer=viewer())
    assert got["links"] and not any("duty_kinds" in sql for _, sql in counting.queries)


@pytest.mark.asyncio
async def test_the_seeded_links_9_and_10_read_the_unit_of_their_duty(db_tx, monkeypatch) -> None:
    w = await world(db_tx, monkeypatch)
    for group_key, code in (
        ("company_setup", "company_pt_pma"),
        ("investment_report", "tax_lkpm_yearly"),
        ("annual_company_tax", "tax_annual_company"),
        ("monthly_tax", "tax_monthly_basic_0_50"),
    ):
        w["types"][code] = await type_id(db_tx, code)
        await db_tx.execute(
            "INSERT INTO service_group_members VALUES ($1, $2) ON CONFLICT DO NOTHING",
            group_key,
            w["types"][code],
        )
    source = await practice(db_tx, w, "company_pt_pma", about=w["E"])
    got = await leads_to_for_practice(db_tx, source, viewer=viewer(), today=TODAY)
    by_target = {item["to"]["key"]: item for item in got["links"]}
    annual, report = by_target["annual_company_tax"], by_target["investment_report"]
    assert (annual["periods"]["duty_key"], annual["periods"]["unit"]) == (
        "annual_company_tax",
        "year",
    )
    assert (report["periods"]["duty_key"], report["periods"]["unit"], report["period"]) == (
        "investment_report",
        "quarter",
        "year",
    )
    assert "periods" not in by_target["monthly_tax"]


# ------------------------------------------------------------------ the client read


@pytest.mark.asyncio
async def test_the_client_read_lists_the_covered_periods_of_each_period_row(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    mine = await practice(db_tx, w, owner=PEER_EMAIL, about=w["E"])
    other = await holder_of(db_tx, w, "FY2027")
    own = await holder_of(db_tx, w, "FY2026", owner=PEER_EMAIL)
    await holder_of(db_tx, w, "2027-Q2", "zz_quarter", status="cancelled")

    async def never(*_args):
        raise AssertionError("the client read asks no periods of its sources")

    monkeypatch.setattr(service_links, "periods_for_links", never)
    got = await leads_to_for_client(db_tx, w["client"], viewer=viewer([PEER_EMAIL]))
    rows = {r["to"]["key"]: r for r in got["rows"]}
    assert [s["id"] for s in got["practices"]] == [mine]
    assert rows["zz_year"]["covered_periods"] == [
        {"period_key": "FY2026", "held_by": {"practice_id": own}},
        {"period_key": "FY2027", "held_by": {"hidden": True}},
    ]
    assert other != own
    assert rows["zz_quarter"]["covered_periods"] == []
    assert rows["zz_noduty"]["covered_periods"] == []
    assert rows["zz_year"]["state"] == "periodic"
    assert "covered_periods" not in rows["zz_case"]


@pytest.mark.asyncio
async def test_a_period_row_without_a_company_covers_nothing(db_tx, monkeypatch) -> None:
    w = await world(db_tx, monkeypatch)
    await db_tx.execute("DELETE FROM practice_subject_company")
    await holder_of(db_tx, w, "FY2026")
    got = await leads_to_for_client(db_tx, w["client"], viewer=viewer())
    rows = [r for r in got["rows"] if r["to"]["key"] == "zz_year"]
    assert [(r["company"], r["covered_periods"]) for r in rows] == [(None, [])]


# ------------------------------------------------------------------ the opening


@pytest.mark.asyncio
async def test_an_opening_creates_one_practice_and_claims_the_period(db_tx, monkeypatch) -> None:
    w = await world(db_tx, monkeypatch)
    request = uuid4()
    status, answer = await open_(db_tx, w, periods=["FY2027"], request_id=request)
    new_id = answer["practice_id"]
    assert status == 201
    assert answer == {
        "practice_id": new_id,
        "already": False,
        "case": "none",
        "subject": "carried",
        "claimed": ["FY2027"],
        "already_claimed": [],
    }
    assert await live_claims(db_tx, new_id) == [(w["E"], "zz_year", "FY2027", "12-31")]
    assert await subject_company(db_tx, new_id) == w["E"]
    rows = await db_tx.fetch("SELECT request_id, opened_practice_id FROM practice_link_openings")
    assert [tuple(r) for r in rows] == [(request, new_id)]


@pytest.mark.asyncio
@pytest.mark.parametrize("visible", [True, False])
async def test_the_free_periods_are_claimed_in_key_order_and_the_held_one_is_named(
    db_tx, monkeypatch, visible
) -> None:
    w = await world(db_tx, monkeypatch)
    who = ME if visible else PEER
    source = await practice(db_tx, w, owner=who["email"], about=w["E"])
    held_by = await holder_of(db_tx, w, "2027-Q2", "zz_quarter")
    status, answer = await open_(
        db_tx,
        w,
        source=source,
        link_name="quarter",
        type_key="zz_lkpm",
        periods=["2027-Q3", "2027-Q1", "2027-Q2", "2027-Q4"],
        who=who,
    )
    assert status == 201
    assert answer["claimed"] == ["2027-Q1", "2027-Q3", "2027-Q4"]
    assert answer["already_claimed"] == [
        {
            "period_key": "2027-Q2",
            "held_by": {"practice_id": held_by} if visible else {"hidden": True},
        }
    ]
    claimed = await live_claims(db_tx, answer["practice_id"])
    assert [c[2] for c in claimed] == ["2027-Q1", "2027-Q3", "2027-Q4"]


@pytest.mark.asyncio
async def test_when_every_period_is_held_nothing_is_created(db_tx, monkeypatch) -> None:
    w = await world(db_tx, monkeypatch)
    held_by = await holder_of(db_tx, w, "FY2026")

    async def never(*_args, **_kwargs):
        raise AssertionError("no practice may be created")

    monkeypatch.setattr(crm_practices, "create_practice_on", never)
    detail = await refused(db_tx, w, periods=["FY2026"])
    assert detail == {
        "code": "periods_already_claimed",
        "message": detail["message"],
        "already_claimed": [{"period_key": "FY2026", "held_by": {"practice_id": held_by}}],
    }


@pytest.mark.asyncio
async def test_a_period_of_a_cancelled_practice_is_claimed_again(db_tx, monkeypatch) -> None:
    w = await world(db_tx, monkeypatch)
    old = await holder_of(db_tx, w, "FY2026", status="cancelled")
    status, answer = await open_(db_tx, w, periods=["FY2026"])
    assert (status, answer["claimed"]) == (201, ["FY2026"])
    assert await db_tx.fetchval(
        "SELECT released_at IS NOT NULL FROM practice_periods WHERE practice_id = $1", old
    )


@pytest.mark.asyncio
async def test_the_company_is_the_subject_else_the_latest_claim_else_the_one_given(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    _, answer = await open_(db_tx, w, periods=["FY2025"], company_id=w["E"])
    assert await subject_company(db_tx, answer["practice_id"]) == w["E"]

    claimed_source = await practice(db_tx, w)
    await claim(db_tx, claimed_source, w["F"], "FY2000")
    _, answer = await open_(db_tx, w, source=claimed_source, periods=["FY2027"])
    assert answer["subject"] == "carried"
    assert await subject_company(db_tx, answer["practice_id"]) == w["F"]
    assert (await live_claims(db_tx, answer["practice_id"]))[0][0] == w["F"]

    bare = await practice(db_tx, w)
    _, answer = await open_(db_tx, w, source=bare, periods=["FY2027"], company_id=w["E"])
    assert answer["subject"] == "carried"
    assert await subject_company(db_tx, answer["practice_id"]) == w["E"]
    assert (await live_claims(db_tx, answer["practice_id"]))[0][0] == w["E"]

    status, _ = await open_(db_tx, w, source=bare, periods=["FY2027"], company_id=w["H"])
    assert status == 201


@pytest.mark.asyncio
async def test_the_company_refusals_leave_nothing(db_tx, monkeypatch) -> None:
    w = await world(db_tx, monkeypatch)
    detail = await refused(db_tx, w, periods=["FY2027"], company_id=w["F"])
    assert detail["code"] == "company_mismatch"
    bare = await practice(db_tx, w)
    for company_id in (w["U"], w["G"], 999_999):
        detail = await refused(db_tx, w, source=bare, periods=["FY2027"], company_id=company_id)
        assert detail["code"] == "company_not_linked"
    detail = await refused(db_tx, w, source=bare, periods=["FY2027"])
    assert detail["code"] == "company_required"


@pytest.mark.asyncio
async def test_the_link_the_unit_and_the_type_refusals_leave_nothing(db_tx, monkeypatch) -> None:
    w = await world(db_tx, monkeypatch)
    detail = await refused(db_tx, w, link_name="case", type_key="zz_case_type", periods=["FY2027"])
    assert detail["code"] == "periods_not_offered"
    detail = await refused(
        db_tx, w, link_name="noduty", type_key="zz_loose_type", periods=["FY2027"]
    )
    assert detail["code"] == "duty_not_found"
    detail = await refused(db_tx, w, periods=["FY2027", "2027-Q1"])
    assert detail["code"] == "period_unit_mismatch" and "2027-Q1" in detail["message"]
    w["types"]["zz_annual_c"] = await type_id(db_tx, "zz_annual_c")
    await db_tx.execute(
        "INSERT INTO service_group_members VALUES ('zz_year', $1)", w["types"]["zz_annual_c"]
    )
    detail = await refused(db_tx, w, type_key="zz_annual_c", periods=["FY2027"])
    assert detail["code"] == "type_not_claimer"


@pytest.mark.asyncio
async def test_an_opening_without_periods_is_the_opening_of_before(db_tx, monkeypatch) -> None:
    w = await world(db_tx, monkeypatch)
    status, answer = await open_(db_tx, w)
    assert status == 201
    assert answer == {
        "practice_id": answer["practice_id"],
        "already": False,
        "case": "none",
        "subject": "carried",
    }
    assert await live_claims(db_tx, answer["practice_id"]) == []


@pytest.mark.asyncio
async def test_a_replay_reads_the_two_lists_again(db_tx, monkeypatch) -> None:
    w = await world(db_tx, monkeypatch)
    request = uuid4()
    _, first = await open_(db_tx, w, periods=["FY2027"], request_id=request)
    new_id = first["practice_id"]
    status, again = await open_(db_tx, w, periods=["FY2027"], request_id=request)
    assert status == 200
    assert (again["already"], again["claimed"], again["already_claimed"]) == (True, ["FY2027"], [])

    await db_tx.execute("UPDATE practices SET status = 'cancelled' WHERE id = $1", new_id)
    await db_tx.execute("UPDATE practice_periods SET released_at = now()")
    taker = await holder_of(db_tx, w, "FY2027")
    status, later = await open_(db_tx, w, periods=["FY2027"], request_id=request)
    assert (status, later["claimed"]) == (200, [])
    assert later["already_claimed"] == [{"period_key": "FY2027", "held_by": {"practice_id": taker}}]

    _, bare = await open_(db_tx, w, request_id=request)
    assert set(bare) == {"practice_id", "already", "case", "subject"}
    status, other = await open_(db_tx, w, periods=["FY2026"], request_id=request)
    assert (status, other["claimed"], other["already_claimed"]) == (200, [], [])


@pytest.mark.asyncio
async def test_a_replay_with_periods_on_a_link_not_kept_by_period_answers_empty_lists(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    await db_tx.execute(
        "INSERT INTO duty_kinds (key, unit, rule_ids, opens, look_back) "
        "VALUES ('zz_case', 'year', '{spt_tahunan_badan}', 'period_end', 1)"
    )
    request = uuid4()
    status, first = await open_(
        db_tx, w, link_name="case", type_key="zz_case_type", request_id=request
    )
    assert status == 201
    await claim(db_tx, first["practice_id"], w["E"], "FY2027", "zz_case")
    await holder_of(db_tx, w, "FY2028", "zz_case")
    status, again = await open_(
        db_tx,
        w,
        link_name="case",
        type_key="zz_case_type",
        periods=["FY2027", "FY2028"],
        request_id=request,
    )
    assert status == 200
    assert again["already"] is True
    assert again["practice_id"] == first["practice_id"]
    assert (again["claimed"], again["already_claimed"]) == ([], [])

    # the control: a period link still answers its lists
    period_request = uuid4()
    _, opened = await open_(db_tx, w, periods=["FY2027"], request_id=period_request)
    holder = await holder_of(db_tx, w, "FY2028")
    status, replay = await open_(db_tx, w, periods=["FY2027", "FY2028"], request_id=period_request)
    assert status == 200
    assert replay["practice_id"] == opened["practice_id"]
    assert replay["claimed"] == ["FY2027"]
    assert replay["already_claimed"] == [
        {"period_key": "FY2028", "held_by": {"practice_id": holder}}
    ]


@pytest.mark.asyncio
async def test_a_replay_after_a_cancel_without_release_still_names_the_claim(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    request = uuid4()
    status, first = await open_(db_tx, w, periods=["FY2027"], request_id=request)
    assert status == 201
    new_id = first["practice_id"]
    await db_tx.execute("UPDATE practices SET status = 'cancelled' WHERE id = $1", new_id)

    status, again = await open_(db_tx, w, periods=["FY2027"], request_id=request)
    assert status == 200
    assert again["already"] is True
    assert (again["claimed"], again["already_claimed"]) == (["FY2027"], [])
    assert len(await live_claims(db_tx, new_id)) == 1

    status, taker = await open_(db_tx, w, periods=["FY2027"])
    assert status == 201
    status, later = await open_(db_tx, w, periods=["FY2027"], request_id=request)
    assert status == 200
    assert later["claimed"] == []
    assert later["already_claimed"] == [
        {"period_key": "FY2027", "held_by": {"practice_id": taker["practice_id"]}}
    ]


@pytest.mark.asyncio
async def test_a_replay_does_not_name_another_cancelled_holder_that_keeps_a_claim(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    request = uuid4()
    status, first = await open_(db_tx, w, periods=["FY2027"], request_id=request)
    assert status == 201
    await db_tx.execute(
        "UPDATE practices SET status = 'cancelled' WHERE id = $1", first["practice_id"]
    )
    cancelled = await holder_of(db_tx, w, "FY2028", status="cancelled")
    assert len(await live_claims(db_tx, cancelled)) == 1

    status, again = await open_(db_tx, w, periods=["FY2027", "FY2028"], request_id=request)
    assert status == 200
    assert again["already"] is True
    assert (again["claimed"], again["already_claimed"]) == (["FY2027"], [])

    live = await holder_of(db_tx, w, "FY2026")
    status, control = await open_(
        db_tx, w, periods=["FY2027", "FY2028", "FY2026"], request_id=request
    )
    assert status == 200
    assert control["claimed"] == ["FY2027"]
    assert control["already_claimed"] == [
        {"period_key": "FY2026", "held_by": {"practice_id": live}}
    ]


@pytest.mark.asyncio
async def test_a_refused_request_is_evaluated_again(db_tx, monkeypatch) -> None:
    w = await world(db_tx, monkeypatch)
    held_by = await holder_of(db_tx, w, "FY2026")
    request = uuid4()
    for _ in range(2):
        detail = await refused(db_tx, w, periods=["FY2026"], request_id=request)
        assert detail["code"] == "periods_already_claimed"
    await db_tx.execute("UPDATE practices SET status = 'cancelled' WHERE id = $1", held_by)
    status, answer = await open_(db_tx, w, periods=["FY2026"], request_id=request)
    assert (status, answer["claimed"]) == (201, ["FY2026"])


def losing(monkeypatch, code: str, keys: set[str]) -> None:
    real = period_links.claim_period

    async def claim_period(conn, practice_id, duty_key, period_key, actor, **kwargs):
        if period_key in keys:
            raise PeriodRefused(code, "lost", None)
        return await real(conn, practice_id, duty_key, period_key, actor, **kwargs)

    monkeypatch.setattr(period_links, "claim_period", claim_period)


QUARTERS = ["2027-Q1", "2027-Q2"]


@pytest.mark.asyncio
async def test_a_key_lost_to_a_race_moves_to_the_held_ones(db_tx, monkeypatch) -> None:
    w = await world(db_tx, monkeypatch)
    losing(monkeypatch, "period_already_claimed", {"2027-Q1"})
    status, answer = await open_(
        db_tx, w, link_name="quarter", type_key="zz_lkpm", periods=QUARTERS
    )
    assert (status, answer["claimed"]) == (201, ["2027-Q2"])
    assert answer["already_claimed"] == [{"period_key": "2027-Q1", "held_by": {"hidden": True}}]


@pytest.mark.asyncio
async def test_a_race_lost_key_before_a_held_key_is_listed_in_ascending_order(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    held_by = await holder_of(db_tx, w, "2027-Q3", "zz_quarter")
    losing(monkeypatch, "period_already_claimed", {"2027-Q1"})
    status, answer = await open_(
        db_tx,
        w,
        link_name="quarter",
        type_key="zz_lkpm",
        periods=["2027-Q3", "2027-Q1", "2027-Q2"],
    )
    assert status == 201
    assert answer["claimed"] == ["2027-Q2"]
    assert answer["already_claimed"] == [
        {"period_key": "2027-Q1", "held_by": {"hidden": True}},
        {"period_key": "2027-Q3", "held_by": {"practice_id": held_by}},
    ]


@pytest.mark.asyncio
async def test_the_all_held_refusal_lists_a_lost_key_before_a_held_key_in_order(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    held_by = await holder_of(db_tx, w, "2027-Q3", "zz_quarter")
    losing(monkeypatch, "period_already_claimed", {"2027-Q1"})
    detail = await refused(
        db_tx, w, link_name="quarter", type_key="zz_lkpm", periods=["2027-Q1", "2027-Q3"]
    )
    assert detail["code"] == "periods_already_claimed"
    assert detail["already_claimed"] == [
        {"period_key": "2027-Q1", "held_by": {"hidden": True}},
        {"period_key": "2027-Q3", "held_by": {"practice_id": held_by}},
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("code", "answered"),
    [
        ("period_already_claimed", "periods_already_claimed"),
        ("company_not_linked", "company_not_linked"),
    ],
)
async def test_a_refused_claim_rolls_the_whole_opening_back(
    db_tx, monkeypatch, code, answered
) -> None:
    w = await world(db_tx, monkeypatch)
    losing(monkeypatch, code, set(QUARTERS))
    detail = await refused(db_tx, w, link_name="quarter", type_key="zz_lkpm", periods=QUARTERS)
    assert detail["code"] == answered


@pytest.mark.asyncio
async def test_the_rules_of_every_opening_still_hold(db_tx, monkeypatch) -> None:
    w = await world(db_tx, monkeypatch)
    other = await practice(db_tx, w, about=w["E"])
    await case_of(db_tx, w["source"], other)
    tasks = BackgroundTasks()
    request = uuid4()
    _, answer = await open_(
        db_tx, w, periods=["FY2027"], notify=True, tasks=tasks, request_id=request
    )
    assert answer["case"] == "joined"
    assert len(tasks.tasks) == 1
    _, plain = await open_(db_tx, w)
    assigned = [
        await db_tx.fetchval("SELECT assigned_to FROM practices WHERE id = $1", a["practice_id"])
        for a in (answer, plain)
    ]
    assert assigned == [ME_EMAIL, ME_EMAIL]
    replayed = BackgroundTasks()
    status, _ = await open_(
        db_tx, w, periods=["FY2027"], notify=True, tasks=replayed, request_id=request
    )
    assert status == 200 and replayed.tasks == []
