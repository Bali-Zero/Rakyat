"""The duty reads and the D5 reads keep every key and value: one fixed world each, compared with the payload
the code BEFORE the change it guards produced (a golden JSON file, list order kept).

``duty_reads_8468df37c4.json`` was written by the B3-3 code (8468df37c46f8d88227bc166cea2ded76ba07390) and
``leads_to_1f2681bd7d.json`` by the B3-4 code (1f2681bd7dd84d4dce4a1d6ad3f7f61a07ecea6f). To write one again,
in a real checkout of that sha holding this file (CI never does)::

    READ_PAYLOAD_GOLDEN_OUT=<out>.json pytest backend/tests/db/test_read_payloads_pg.py -k duty_reads
    READ_PAYLOAD_GOLDEN_OUT=<out>.json pytest backend/tests/db/test_read_payloads_pg.py -k leads_to

In the duty reads, the LKPM of 2026-Q4 was changed by hand on 2027-01-01: due 10 January 2027, and the review
note names Semester II 2026 (OSS notice of 14 December 2026). That is a change of fact, not of the reads.

This file imports nothing that is missing at either sha. Invented names and ``example.test`` mailboxes only.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

import pytest

from backend.services.crm.practice_cases import Viewer
from backend.services.crm.service_links import leads_to_for_client, leads_to_for_practice
from backend.tests.db.test_duty_reads_pg import (
    ANNUAL,
    LKPM,
    MONTHLY,
    OTHER,
    A,
    B,
    claim,
    co,
    day,
    decide,
    desk,
    history,
    prac,
    world,
)
from backend.tests.db.test_service_links_pg import M442, M443, group, link, question, type_id
from backend.tests.db.test_situation_write_pg import _build, _forward

GOLDEN = Path(__file__).resolve().parents[1] / "fixtures" / "read_payloads"
D5_SCHEMA = "zz_read_payloads"
OWNER = "owner@example.test"
OTHER_OWNER = "other@example.test"
D5_DDL = """
ALTER TABLE practice_types ADD COLUMN name text, ADD COLUMN category text;
ALTER TABLE practices ADD COLUMN client_id integer, ADD COLUMN invoice_company_id integer,
    ADD COLUMN created_at timestamptz;
CREATE TABLE clients (id serial PRIMARY KEY, full_name text);
CREATE TABLE companies (
    id serial PRIMARY KEY, company_name text, company_type text, status text,
    custom_fields jsonb NOT NULL DEFAULT '{}'
);
CREATE TABLE client_company_links (
    id serial PRIMARY KEY, client_id integer NOT NULL REFERENCES clients(id),
    company_id integer NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    role text, status text, end_date date
);
"""


def compare(name: str, payload: object) -> None:
    """Write the golden when ``READ_PAYLOAD_GOLDEN_OUT`` names a file, else compare with the committed one."""
    out = os.environ.get("READ_PAYLOAD_GOLDEN_OUT")
    if out:
        Path(out).write_text(json.dumps(payload, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        pytest.skip("golden written")
    assert payload == json.loads((GOLDEN / name).read_text(encoding="utf-8"))


def drop(rows: list[dict], keys: tuple[str, ...], seen: list[tuple[bool, ...]]) -> None:
    """Take the added keys off every row, noting which rows had which."""
    for row in rows:
        seen.append(tuple(key in row for key in keys))
        for key in keys:
            row.pop(key, None)


def all_or_nothing(seen: list[tuple[bool, ...]]) -> None:
    """An added key is on every row it belongs to.

    Compared against a golden: every key on every row. While a golden is WRITTEN (an older commit, before
    the keys existed) all or none is accepted.
    """
    assert seen, "the world must hold rows of every kind that gained a key"
    if not os.environ.get("READ_PAYLOAD_GOLDEN_OUT"):
        assert all(all(flags) for flags in seen), seen
        return
    assert len(set(seen)) == 1 and len(set(seen[0])) == 1, seen


# ------------------------------------------------------------------ the duty reads (B3-3's payload)


def strip_duties(payload: dict) -> dict:
    reviews: list = []
    companies: list = []
    claims: list = []
    for read in (payload["desk"], payload["desk_own"]):
        drop(read["to_review"], ("reasons", "fiscal_year_end_at_claim", "fiscal_year_end"), reviews)
    for read in (payload["history"], payload["history_own"]):
        drop(read["companies"], ("fiscal_year_end",), companies)
        for company in read["companies"]:
            for duty in company["duties"]:
                drop(duty["claims"], ("fiscal_year_end_at_claim", "review_reasons"), claims)
    for seen in (reviews, companies, claims):
        all_or_nothing(seen)
    return payload


async def duty_world(conn) -> None:
    await world(conn)
    early = datetime(2026, 1, 5, 12, 0, tzinfo=timezone.utc)
    first = await co(conn, "Test Company A")
    second = await co(conn, "Test Company B", "PMA")
    third = await co(conn, "Test Company C", client=2)
    quiet = await co(conn, "Test Company D", status="inactive")
    monthly = await prac(conn, MONTHLY, subject=first, created=early)
    await claim(conn, monthly, first, "2026-09", recorded=day(9, 3))
    report = await prac(conn, LKPM, subject=second, assigned=B, created=early)
    await claim(conn, report, second, "2026-Q2", "investment_report", recorded=day(7, 2))
    annual = await prac(conn, ANNUAL, subject=third, assigned=None, client=2, created=early)
    await claim(conn, annual, third, "FY2024", "annual_company_tax", recorded=day(4, 2))
    unplaced = await prac(conn, MONTHLY, subject=first, created=day(2, 1))
    await prac(conn, LKPM, assigned=None, invoice=second, created=day(2, 2))
    stranger = await prac(conn, OTHER, subject=first, created=day(2, 3))
    await claim(conn, stranger, first, "2026-08", recorded=day(8, 3))
    sleeping = await prac(conn, MONTHLY, subject=quiet, created=early)
    await claim(conn, sleeping, quiet, "2026-10", recorded=day(10, 3))
    await decide(conn, first, "not_needed", "2026-10", day(10, 5))
    await decide(conn, second, "stop_from", "2026-Q4", day(10, 6), "investment_report")
    await decide(conn, second, "resume", "2026-Q4", day(10, 7), "investment_report")
    assert unplaced


@pytest.mark.asyncio
async def test_the_duty_reads_keep_every_key_and_value(db_tx) -> None:
    await duty_world(db_tx)
    payload = {
        "desk": await desk(db_tx),
        "desk_own": await desk(db_tx, owners=[A], grant="own"),
        "history": await history(db_tx),
        "history_own": await history(db_tx, owners=[A]),
    }
    read = payload["desk"]
    for name in (
        "proposals",
        "practices_without_period",
        "inactive_company_open_duty",
        "to_review",
    ):
        assert read[name], f"the world of the golden must fill {name}"
    compare("duty_reads_8468df37c4.json", strip_duties(payload))


# ------------------------------------------------------------------ the D5 reads (B3-4's payload)


def strip_leads_to(payload: dict) -> dict:
    links: list = []
    rows: list = []
    for read in payload["practices"]:
        for item in read["links"]:
            if item["one_per"] == "period":
                drop([item], ("periods",), links)
            else:
                assert "periods" not in item
    for row in payload["client"]["rows"]:
        if row["one_per"] == "period":
            drop([row], ("covered_periods",), rows)
        else:
            assert "covered_periods" not in row
    all_or_nothing(links)
    all_or_nothing(rows)
    return payload


async def d5_world(conn) -> dict:
    await _build(conn, D5_SCHEMA)
    await conn.execute(D5_DDL)
    for name in (
        "424_practice_cases.sql",
        "428_practice_subject_company.sql",
        M442,
        M443,
        "468_practice_periods.sql",
        "470_duty_open_requests.sql",
    ):
        await conn.execute(_forward(name))
    types = {
        code: await type_id(conn, code, name=f"Name {code}")
        for code in ("zz_from_type", "zz_to_a", "zz_to_b", "zz_person", "zz_annual", "zz_lkpm")
    }
    await group(conn, "zz_from", types["zz_from_type"])
    await group(conn, "zz_to", types["zz_to_a"], types["zz_to_b"])
    await group(conn, "zz_people", types["zz_person"])
    await group(conn, "zz_year", types["zz_annual"])
    await group(conn, "zz_quarter", types["zz_lkpm"])
    await question(conn, "zz_question", 90)
    links = {
        "case": await link(
            conn, "zz_from", "zz_to", sort=1, conditions=(("zz_question", ["yes"]),)
        ),
        "person": await link(conn, "zz_from", "zz_people", sort=2),
        "year": await link(conn, "zz_from", "zz_year", sort=3),
        "quarter": await link(conn, "zz_from", "zz_quarter", sort=4),
    }
    await conn.execute("UPDATE service_links SET one_per = 'person' WHERE id = $1", links["person"])
    await conn.execute(
        "UPDATE service_links SET one_per = 'period', period = 'year' WHERE id = ANY($1::bigint[])",
        [links["year"], links["quarter"]],
    )
    await conn.execute(
        "INSERT INTO duty_kinds (key, unit, rule_ids, opens, look_back) VALUES "
        "('zz_year', 'year', '{spt_tahunan_badan}', 'period_end', 1), "
        "('zz_quarter', 'quarter', '{lkpm_quarterly}', 'period_end', 2)"
    )
    await conn.execute(
        "INSERT INTO duty_claimers VALUES ('zz_year', $1), ('zz_quarter', $2)",
        types["zz_annual"],
        types["zz_lkpm"],
    )
    client = await conn.fetchval(
        "INSERT INTO clients (full_name) VALUES ('Example Client') RETURNING id"
    )
    company = await conn.fetchval(
        "INSERT INTO companies (company_name, company_type, status) "
        "VALUES ('Zz Company E', 'PT PMA', 'active') RETURNING id"
    )
    await conn.execute(
        "INSERT INTO client_company_links (client_id, company_id, role) VALUES ($1, $2, 'owner')",
        client,
        company,
    )

    async def practice(type_key: str, hour: int, owner: str = OWNER) -> int:
        return await conn.fetchval(
            "INSERT INTO practices (client_id, practice_type_id, status, created_by, assigned_to, created_at) "
            "VALUES ($1, $2, 'in_progress', $3, $3, $4) RETURNING id",
            client,
            types[type_key],
            owner,
            datetime(2026, 3, 1, hour, tzinfo=timezone.utc),
        )

    source = await practice("zz_from_type", 1)
    second = await practice("zz_from_type", 2, OTHER_OWNER)
    opened = await practice("zz_to_a", 3)
    held = await practice("zz_annual", 4)
    await conn.execute(
        "INSERT INTO practice_subject_company (practice_id, company_id, set_by) VALUES ($1, $2, 'x')",
        source,
        company,
    )
    case_id = await conn.fetchval(
        "INSERT INTO practice_cases (title, created_by) VALUES ('Example case', 'x') RETURNING id"
    )
    for member in (source, second):
        await conn.execute(
            "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, 'x')",
            case_id,
            member,
        )
    await conn.execute(
        "INSERT INTO practice_situation (practice_id, key, value, source, answered_by) "
        "VALUES ($1, 'zz_question', 'yes', 'confirmed', 'x')",
        source,
    )
    await conn.execute(
        "INSERT INTO practice_link_decisions (practice_id, link_id, state, reason, decided_by, decided_at) "
        "VALUES ($1, $2, 'later', 'because', 'x', $3)",
        second,
        links["person"],
        datetime(2026, 3, 2, tzinfo=timezone.utc),
    )
    await conn.execute(
        "INSERT INTO practice_link_openings "
        "(practice_id, link_id, request_id, opened_practice_id, opened_by, opened_at) "
        "VALUES ($1, $2, '3f2b8c1e-6a4d-4f70-9b1e-5d2c7a8e9f01', $3, 'x', $4)",
        source,
        links["case"],
        opened,
        datetime(2026, 3, 3, tzinfo=timezone.utc),
    )
    await conn.execute(
        "INSERT INTO practice_periods "
        "(practice_id, company_id, duty_key, period_key, recorded_by, recorded_at) "
        "VALUES ($1, $2, 'zz_year', 'FY2026', 'x', $3)",
        held,
        company,
        datetime(2026, 3, 4, tzinfo=timezone.utc),
    )
    return {"client": client, "sources": (source, second)}


@pytest.mark.asyncio
async def test_the_leads_to_reads_keep_every_key_and_value(db_tx) -> None:
    w = await d5_world(db_tx)
    viewer = Viewer(owners=None, can_change=lambda _created, _assigned: True)

    def can_act(created_by: str | None, assigned_to: str | None) -> bool:
        return OWNER in (created_by, assigned_to)

    payload = {
        "practices": [
            await leads_to_for_practice(db_tx, source, can_act=can_act, viewer=viewer)
            for source in w["sources"]
        ],
        "client": await leads_to_for_client(db_tx, w["client"], can_act=can_act, viewer=viewer),
    }
    first = payload["practices"][0]
    assert first["questions"] and any(item["opened"] for item in first["links"])
    assert {item["one_per"] for item in first["links"]} == {"case", "person", "period"}
    compare("leads_to_1f2681bd7d.json", strip_leads_to(payload))
