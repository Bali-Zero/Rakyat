"""Client suggestions against a scratch PostgreSQL schema."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from backend.services.crm.practice_cases import Viewer
from backend.services.crm.service_links import leads_to_for_client, leads_to_for_practice
from backend.tests.db.test_link_openings_pg import EXTRA_DDL
from backend.tests.db.test_service_links_pg import (
    M442,
    M443,
    answer,
    group,
    link,
    question,
    type_id,
)
from backend.tests.db.test_situation_write_pg import _build, _forward

OWNER = "zz@example.test"
OTHER = "zz_other@example.test"
VIEW = Viewer(owners=None, can_change=lambda _c, _a: True)


async def world(conn):
    await _build(conn, "zz_client_leads")
    await conn.execute(EXTRA_DDL)
    await conn.execute("ALTER TABLE practices ADD COLUMN created_at timestamptz DEFAULT now()")
    for name in ("424_practice_cases.sql", "428_practice_subject_company.sql", M442, M443):
        await conn.execute(_forward(name))
    source_type = await type_id(conn, "zz_source", name="Zz source")
    target_type = await type_id(conn, "zz_target", name="Zz target")
    await group(conn, "zz_source_group", source_type)
    await group(conn, "zz_target_group", target_type)
    link_id = await link(conn, "zz_source_group", "zz_target_group")
    client = await second_client(conn)
    w = {"client": client, "source_type": source_type, "target_type": target_type, "link": link_id}
    w["source"] = await practice(conn, w)
    return w


async def second_client(conn):
    return await conn.fetchval("INSERT INTO clients (full_name) VALUES ('Zz client') RETURNING id")


async def practice(conn, w, *, type_id=None, status="in_progress", owner=OWNER, client=None):
    return await conn.fetchval(
        "INSERT INTO practices (client_id, practice_type_id, status, assigned_to) "
        "VALUES ($1, $2, $3, $4) RETURNING id",
        client or w["client"],
        type_id or w["source_type"],
        status,
        owner,
    )


async def company(conn, name="Zz company"):
    return await conn.fetchval(
        "INSERT INTO companies (company_name) VALUES ($1) RETURNING id", name
    )


async def subject(conn, practice_id, company_id):
    await conn.execute(
        "INSERT INTO practice_subject_company (practice_id, company_id, set_by) VALUES ($1, $2, $3)",
        practice_id,
        company_id,
        OWNER,
    )


async def read(conn, w, viewer=VIEW):
    return await leads_to_for_client(conn, w["client"], can_act=lambda _c, _a: True, viewer=viewer)


@pytest.mark.asyncio
async def test_no_visible_practice_and_no_client_are_empty(db_tx):
    w = await world(db_tx)
    restricted = Viewer(owners=[OTHER], can_change=lambda _c, _a: True)
    assert await read(db_tx, w, restricted) == {"practices": [], "rows": []}
    assert await leads_to_for_client(db_tx, 2000000000, can_act=None, viewer=VIEW) == {
        "practices": [],
        "rows": [],
    }


@pytest.mark.asyncio
async def test_a_suggestion_is_missing_and_names_its_source(db_tx):
    w = await world(db_tx)
    result = await read(db_tx, w)
    (row,) = result["rows"]
    assert row["state"] == "missing" and row["has"] == []
    assert row["from"] == [
        {"practice_id": w["source"], "type_name": "Zz source", "link_id": w["link"]}
    ]
    assert result["practices"][0]["suggested"] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("block", ["unknown", "outside", "later", "not_needed", "opening"])
async def test_each_condition_decision_or_opening_removes_a_suggestion(db_tx, block):
    w = await world(db_tx)
    if block in ("unknown", "outside"):
        await question(db_tx, "zz_question", 1)
        await db_tx.execute(
            "INSERT INTO service_link_conditions VALUES ($1, $2, $3)",
            w["link"],
            "zz_question",
            ["yes"],
        )
        if block == "outside":
            await answer(db_tx, w["source"], "zz_question", "no")
    elif block in ("later", "not_needed"):
        await db_tx.execute(
            "INSERT INTO practice_link_decisions (practice_id, link_id, state, reason, decided_by) VALUES ($1, $2, $3, 'Zz reason', $4)",
            w["source"],
            w["link"],
            block,
            OWNER,
        )
    else:
        opened = await practice(db_tx, w, type_id=w["target_type"])
        await db_tx.execute(
            "INSERT INTO practice_link_openings (practice_id, link_id, request_id, opened_practice_id, opened_by) VALUES ($1, $2, $3, $4, $5)",
            w["source"],
            w["link"],
            uuid4(),
            opened,
            OWNER,
        )
    result = await read(db_tx, w)
    assert result["rows"] == []
    assert result["practices"][0]["unanswered"] == (1 if block == "unknown" else 0)


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["cancelled", "canceled", "completed"])
async def test_cancelled_sources_disappear_but_completed_sources_remain(db_tx, status):
    w = await world(db_tx)
    await db_tx.execute("UPDATE practices SET status = $1 WHERE id = $2", status, w["source"])
    result = await read(db_tx, w)
    assert bool(result["rows"]) == (status == "completed")
    assert bool(result["practices"]) == (status == "completed")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "source_company,target_company,status,expected",
    [
        (True, "same", "in_progress", "covered"),
        (True, "other", "in_progress", "unclear"),
        (True, "none", "in_progress", "unclear"),
        (False, "none", "in_progress", "covered"),
        (True, "same", "cancelled", "missing"),
    ],
)
async def test_case_coverage_compares_subject_companies(
    db_tx, source_company, target_company, status, expected
):
    w = await world(db_tx)
    first = await company(db_tx)
    if source_company:
        await subject(db_tx, w["source"], first)
    target = await practice(db_tx, w, type_id=w["target_type"], status=status)
    if target_company != "none":
        await subject(
            db_tx, target, first if target_company == "same" else await company(db_tx, "Zz other")
        )
    assert (await read(db_tx, w))["rows"][0]["state"] == expected


@pytest.mark.asyncio
async def test_a_source_does_not_cover_its_own_suggestion(db_tx):
    w = await world(db_tx)
    await db_tx.execute(
        "INSERT INTO service_group_members VALUES ($1, $2)", "zz_target_group", w["source_type"]
    )
    row = (await read(db_tx, w))["rows"][0]
    assert row["state"] == "missing" and row["has"] == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "one_per,empty,with_target",
    [("person", "missing", "unclear"), ("period", "periodic", "periodic")],
)
async def test_person_and_period_states_and_newest_first(db_tx, one_per, empty, with_target):
    w = await world(db_tx)
    await db_tx.execute(
        "UPDATE service_links SET one_per = $1, period = $2 WHERE id = $3",
        one_per,
        "year" if one_per == "period" else None,
        w["link"],
    )
    assert (await read(db_tx, w))["rows"][0]["state"] == empty
    old = await practice(db_tx, w, type_id=w["target_type"])
    new = await practice(db_tx, w, type_id=w["target_type"])
    await db_tx.execute(
        "UPDATE practices SET created_at = $1 WHERE id = $2",
        datetime.now(timezone.utc) - timedelta(days=1),
        old,
    )
    row = (await read(db_tx, w))["rows"][0]
    assert row["state"] == with_target
    assert [p["practice_id"] for p in row["has"]] == [new, old]


@pytest.mark.asyncio
async def test_sources_merge_by_company_and_target(db_tx):
    w = await world(db_tx)
    second = await practice(db_tx, w)
    first_company = await company(db_tx)
    await subject(db_tx, w["source"], first_company)
    await subject(db_tx, second, first_company)
    rows = (await read(db_tx, w))["rows"]
    assert len(rows) == 1 and [s["practice_id"] for s in rows[0]["from"]] == [w["source"], second]
    await db_tx.execute(
        "UPDATE practice_subject_company SET company_id = $1 WHERE practice_id = $2",
        await company(db_tx, "Zz second"),
        second,
    )
    assert len((await read(db_tx, w))["rows"]) == 2


@pytest.mark.asyncio
async def test_rows_order_by_state_company_and_link_order(db_tx):
    w = await world(db_tx)
    await group(db_tx, "zz_second_group", w["target_type"])
    await link(db_tx, "zz_source_group", "zz_second_group", sort=0)
    other = await practice(db_tx, w)
    await subject(db_tx, w["source"], await company(db_tx, "Zz beta"))
    await subject(db_tx, other, await company(db_tx, "Zz alpha"))
    rows = (await read(db_tx, w))["rows"]
    assert [(r["company"]["name"], r["to"]["key"]) for r in rows] == [
        ("Zz alpha", "zz_second_group"),
        ("Zz alpha", "zz_target_group"),
        ("Zz beta", "zz_second_group"),
        ("Zz beta", "zz_target_group"),
    ]
    await practice(db_tx, w)
    rows = (await read(db_tx, w))["rows"]
    assert rows[-1]["company"] is None
    await db_tx.execute(
        "UPDATE service_links SET one_per = 'period', period = 'year' WHERE to_group = 'zz_second_group'"
    )
    rows = (await read(db_tx, w))["rows"]
    assert [r["state"] for r in rows] == sorted(
        [r["state"] for r in rows], key={"missing": 0, "periodic": 2}.get
    )


@pytest.mark.asyncio
async def test_visibility_and_client_scope_apply_to_sources_and_coverage(db_tx):
    w = await world(db_tx)
    target = await practice(db_tx, w, type_id=w["target_type"], owner=OTHER)
    second_source = await practice(db_tx, w, owner=OTHER)
    client = await second_client(db_tx)
    await practice(db_tx, w, client=client)
    await practice(db_tx, w, client=client, type_id=w["target_type"])
    unrestricted = await read(db_tx, w)
    assert unrestricted["rows"][0]["state"] == "covered"
    assert [p["id"] for p in unrestricted["practices"]] == [w["source"], second_source]
    assert [p["practice_id"] for p in unrestricted["rows"][0]["has"]] == [target]
    restricted = Viewer(owners=[OWNER], can_change=lambda _c, _a: True)
    result = await read(db_tx, w, restricted)
    assert [p["id"] for p in result["practices"]] == [w["source"]]
    assert result["rows"][0]["state"] == "missing" and result["rows"][0]["has"] == []


@pytest.mark.asyncio
async def test_counts_match_the_practice_read_and_the_read_writes_nothing(db_tx):
    w = await world(db_tx)
    await question(db_tx, "zz_question", 1)
    await db_tx.execute(
        "INSERT INTO service_link_conditions VALUES ($1, $2, $3)", w["link"], "zz_question", ["yes"]
    )
    await practice(db_tx, w)
    tables = ("practice_link_decisions", "practice_link_openings", "practice_situation")
    before = [await db_tx.fetchval(f"SELECT count(*) FROM {table}") for table in tables]
    result = await read(db_tx, w)
    for source in result["practices"]:
        single = await leads_to_for_practice(
            db_tx, source["id"], can_act=lambda _c, _a: True, viewer=VIEW
        )
        assert source["unanswered"] == sum(q["source"] != "confirmed" for q in single["questions"])
        assert source["suggested"] == sum(
            item["applies"] == "yes"
            and item["decision"] is None
            and not (item["one_per"] == "case" and item["opened"])
            for item in single["links"]
        )
    assert before == [await db_tx.fetchval(f"SELECT count(*) FROM {table}") for table in tables]


@pytest.mark.asyncio
async def test_rows_come_missing_then_unclear_then_periodic_then_covered(db_tx):
    w = await world(db_tx)
    await practice(db_tx, w, type_id=w["target_type"])
    for sort, state in enumerate(("periodic", "unclear", "missing"), start=2):
        target_type = await type_id(db_tx, f"zz_{state}", name=f"Zz {state}")
        target_group = f"zz_{state}_group"
        await group(db_tx, target_group, target_type)
        link_id = await link(db_tx, "zz_source_group", target_group, sort=sort)
        if state == "periodic":
            await db_tx.execute(
                "UPDATE service_links SET one_per = 'period', period = 'year' WHERE id = $1",
                link_id,
            )
        elif state == "unclear":
            await db_tx.execute(
                "UPDATE service_links SET one_per = 'person' WHERE id = $1", link_id
            )
            await practice(db_tx, w, type_id=target_type)
    rows = (await read(db_tx, w))["rows"]
    assert [r["state"] for r in rows] == ["missing", "unclear", "periodic", "covered"]


@pytest.mark.asyncio
async def test_the_whole_answer_for_one_client_is_exactly_this(db_tx):
    w = await world(db_tx)
    await db_tx.execute("UPDATE practices SET status = ' Completed ' WHERE id = $1", w["source"])
    await db_tx.execute(
        "UPDATE service_links SET reason = 'Zz reason', earliest = 'Zz earliest' WHERE id = $1",
        w["link"],
    )
    company_id = await company(db_tx)
    await subject(db_tx, w["source"], company_id)
    old = await practice(db_tx, w, type_id=w["target_type"])
    new = await practice(db_tx, w, type_id=w["target_type"], status="completed")
    await subject(db_tx, new, company_id)
    await db_tx.execute(
        "UPDATE practices SET created_at = created_at - interval '1 day' WHERE id = $1", old
    )
    unrelated_type = await type_id(db_tx, "zz_unrelated", name="Zz unrelated")
    await practice(db_tx, w, type_id=unrelated_type)
    timestamps = dict(
        await db_tx.fetch(
            "SELECT id, created_at FROM practices WHERE id = ANY($1::int[])", [old, new]
        )
    )
    assert await read(db_tx, w) == {
        "practices": [
            {
                "id": w["source"],
                "type": {"code": "zz_source", "name": "Zz source"},
                "completed": True,
                "company": {"id": company_id, "name": "Zz company"},
                "unanswered": 0,
                "suggested": 1,
            }
        ],
        "rows": [
            {
                "state": "covered",
                "company": {"id": company_id, "name": "Zz company"},
                "to": {"key": "zz_target_group", "label": "L zz_target_group"},
                "reason": "Zz reason",
                "earliest": "Zz earliest",
                "one_per": "case",
                "period": None,
                "from": [
                    {"practice_id": w["source"], "type_name": "Zz source", "link_id": w["link"]}
                ],
                "has": [
                    {
                        "practice_id": new,
                        "type_name": "Zz target",
                        "completed": True,
                        "company_id": company_id,
                        "created_at": timestamps[new].isoformat(),
                    },
                    {
                        "practice_id": old,
                        "type_name": "Zz target",
                        "completed": False,
                        "company_id": None,
                        "created_at": timestamps[old].isoformat(),
                    },
                ],
            }
        ],
    }


@pytest.mark.asyncio
async def test_a_practice_whose_read_lists_no_link_is_not_a_source(db_tx):
    w = await world(db_tx)
    await db_tx.execute(
        "UPDATE practice_types SET is_active = false WHERE id = $1", w["target_type"]
    )
    result = await read(db_tx, w)
    assert result["practices"] == []
    assert result["rows"] == []
