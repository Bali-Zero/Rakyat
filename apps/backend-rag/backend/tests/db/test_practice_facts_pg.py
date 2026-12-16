"""The visa facts of ``practice_summary`` on a real Postgres: every rule of contract 2.b.

Rows are the test's own (codes with a ZZ prefix cannot collide with seeded ones) and the same TEMP
table of slots as the summary test shadows ``practice_required_documents``. The ``db_tx`` connection
hands jsonb over as text, so the text path of the stay options runs here.
Invented names and ``example.test`` addresses only.
"""

from __future__ import annotations

import json

import pytest
import pytest_asyncio

from backend.services.crm import practice_summary as module
from backend.tests.db.test_practice_summary_pg import PRD_DDL, Spy

MARK = "ZZ-LEGACY-MARKER-9f3a"
SHA = "a" * 64

VT_SQL = """
INSERT INTO visa_types
    (code, name, duration, requirements, restrictions, allowed_activities, family, permit_class,
     entry_type, sponsor, initial_stay_days, extendable, max_total_days, max_total_months,
     stay_options, processing_time_normal, verification_status, source_url, page_sha256,
     retrieved_at, card_sha256, law_card, valid_from, valid_until, superseded_by)
VALUES
    ($1, $2::text, $2::text, ARRAY[$2::text], ARRAY[$2::text], ARRAY[$2::text], $3, $4, $5, $6,
     $7, $8, $9, $10, $11::jsonb, $12, $13, $14, $15, now(), $16, $17::jsonb,
     CURRENT_DATE + $18::int, CURRENT_DATE + $19::int, $20)
"""


async def _vt(conn, code, **over):
    """A visa_types row; ``from_`` and ``until`` are day offsets from CURRENT_DATE, None = no date."""
    v = {
        "family": "C",
        "permit_class": "VISIT_SINGLE",
        "entry": "SINGLE",
        "sponsor": "CONDITIONAL",
        "initial": 60,
        "extendable": True,
        "max_days": 180,
        "max_months": None,
        "options": None,
        "usual": "  6-8 business days ",
        "status": "VERIFIED",
        "from_": None,
        "until": None,
        "superseded": None,
    }
    v.update(over)
    options = None if v["options"] is None else json.dumps(v["options"])
    await conn.execute(
        VT_SQL,
        code,
        MARK,
        v["family"],
        v["permit_class"],
        v["entry"],
        v["sponsor"],
        v["initial"],
        v["extendable"],
        v["max_days"],
        v["max_months"],
        options,
        v["usual"],
        v["status"],
        "https://example.test/" + code,
        SHA,
        SHA,
        json.dumps({"k": MARK}),
        v["from_"],
        v["until"],
        v["superseded"],
    )


async def _practice(conn, code, *, card=True, active=True, stage="new", link=None):
    """A practice type with its own card (or none); returns the id of a practice of that type."""
    ptype = await conn.fetchval(
        "INSERT INTO practice_types (code, name) VALUES ($1, $2) RETURNING id",
        "zz_f_" + code.lower(),
        "Zz Facts " + code,
    )
    if card:
        await conn.execute(
            "INSERT INTO service_cards (practice_type_id, block, visa_type_code, stage, active) "
            "VALUES ($1, 'visa', $2, $3, $4)",
            ptype,
            link,
            stage,
            active,
        )
    client = await conn.fetchval(
        "INSERT INTO clients (full_name) VALUES ('zz facts client') RETURNING id"
    )
    return await conn.fetchval(
        "INSERT INTO practices (client_id, practice_type_id, status) "
        "VALUES ($1, $2, 'waiting_documents') RETURNING id",
        client,
        ptype,
    )


@pytest_asyncio.fixture
async def prd(db_tx):
    await db_tx.execute(PRD_DDL)
    return db_tx


async def _facts(conn, practice, view="staff"):
    return (await module.practice_summary(conn, practice, view))["facts"]


@pytest.mark.asyncio
async def test_an_active_card_on_a_verified_row_gives_the_facts_of_that_row(prd):
    await _vt(prd, "ZZV1", options=[{"unit": "DAY", "value": 60}, {"unit": "YEAR", "value": 1}])
    me = await _practice(prd, "v1", link="ZZV1", stage="extension")
    expected = {
        "code": "ZZV1",
        "stage": "extension",
        "stay": {
            "initial_days": 60,
            "options": [{"unit": "day", "value": 60}, {"unit": "year", "value": 1}],
            "extendable": True,
            "max_total_days": 180,
            "max_total_months": None,
        },
        "entry": "single",
        "sponsor": "conditional",
        "usual_time": "6-8 business days",
        "allowed": None,
        "not_allowed": None,
    }
    assert await _facts(prd, me, "staff") == expected
    assert await _facts(prd, me, "client") == expected


@pytest.mark.asyncio
async def test_a_row_with_null_columns_and_null_options_gives_null_and_empty(prd):
    await _vt(
        prd,
        "ZZV2",
        entry=None,
        sponsor=None,
        initial=None,
        extendable=None,
        max_days=None,
        max_months=72,
        options=None,
        usual=None,
    )
    me = await _practice(prd, "v2", link="ZZV2")
    got = await _facts(prd, me)
    assert got["stay"] == {
        "initial_days": None,
        "options": [],
        "extendable": None,
        "max_total_days": None,
        "max_total_months": 72,
    }
    assert got["entry"] is None and got["sponsor"] is None and got["usual_time"] is None


@pytest.mark.asyncio
async def test_the_cases_that_give_null(prd):
    await _vt(prd, "ZZN1")
    await _vt(prd, "ZZN2", status="TO_VERIFY")
    await _vt(prd, "ZZN3", superseded="ZZN1")
    await _vt(prd, "ZZN4", until=-1)  # ended yesterday
    await _vt(prd, "ZZN5", from_=1)  # starts tomorrow
    cases = {
        "no card": await _practice(prd, "n0", card=False),
        "inactive card": await _practice(prd, "n1", link="ZZN1", active=False),
        "no code": await _practice(prd, "n2", link=None),
        "code without a row": await _practice(prd, "n3", link="ZZNONE"),
        "to verify": await _practice(prd, "n4", link="ZZN2"),
        "superseded": await _practice(prd, "n5", link="ZZN3"),
        "ended yesterday": await _practice(prd, "n6", link="ZZN4"),
        "starts tomorrow": await _practice(prd, "n7", link="ZZN5"),
    }
    for name, practice in cases.items():
        assert await _facts(prd, practice) is None, name
    got = await module.practice_summary(prd, cases["to verify"], "staff")
    assert set(got) == {"practice_id", "status", "stage", "turn", "counts", "facts", "filing"}


@pytest.mark.asyncio
async def test_a_row_that_ends_today_or_later_or_starts_today_or_earlier_gives_the_facts(prd):
    await _vt(prd, "ZZD1", until=0)
    await _vt(prd, "ZZD2", until=30)
    await _vt(prd, "ZZD3", from_=0)
    await _vt(prd, "ZZD4", from_=-30, until=30)
    for code in ("ZZD1", "ZZD2", "ZZD3", "ZZD4"):
        me = await _practice(prd, code.lower(), link=code)
        got = await _facts(prd, me)
        assert got is not None and got["code"] == code, code


@pytest.mark.asyncio
async def test_the_card_of_another_practice_type_is_never_the_one_read(prd):
    await _vt(prd, "ZZO1", initial=11)
    await _vt(prd, "ZZO2", initial=22)
    one = await _practice(prd, "o1", link="ZZO1")
    two = await _practice(prd, "o2", link="ZZO2")
    assert (await _facts(prd, one))["stay"]["initial_days"] == 11
    assert (await _facts(prd, one))["code"] == "ZZO1"
    assert (await _facts(prd, two))["stay"]["initial_days"] == 22
    assert (await _facts(prd, two))["code"] == "ZZO2"


@pytest.mark.asyncio
async def test_no_legacy_column_nor_the_law_card_reaches_the_answer(prd):
    await _vt(prd, "ZZM1")
    me = await _practice(prd, "m1", link="ZZM1")
    got = await module.practice_summary(prd, me, "staff")
    assert got["facts"] is not None
    assert MARK not in json.dumps(got)
    assert "example.test" not in json.dumps(got)


@pytest.mark.asyncio
async def test_at_most_two_statements_each_with_the_practice_id_as_the_only_filter(prd):
    await _vt(prd, "ZZS1")
    me = await _practice(prd, "s1", link="ZZS1")
    spy = Spy(prd)
    await module.practice_summary(spy, me, "staff")
    assert len(spy.sql) == 2
    for sql, args in spy.sql:
        assert args == (me,)
        assert "SELECT" in sql.upper()
        for word in ("INSERT", "DELETE", "law_card", "allowed_activities", "restrictions"):
            assert word.lower() not in sql.lower()
