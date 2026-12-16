"""Migration 401 and the summary's two new keys on a real Postgres: contract 2.c, 3 and acceptance 6.b.

The same file runs on a database where 401 is not applied yet (the column and the CHECK are added
inside the rolled-back transaction by the forward part itself) and on one where it is. Rows of the
twelve real codes are only touched inside ``db_tx``, which rolls back; the summary cases use their
own codes with a ZZ prefix. Invented names and ``example.test`` addresses only.
"""

from __future__ import annotations

import json
import re

import asyncpg
import pytest
import pytest_asyncio

from backend.services.crm import practice_summary as module
from backend.services.crm import visa_activities as va
from backend.tests.db.test_practice_facts_pg import MARK, _practice, _vt
from backend.tests.db.test_practice_summary_pg import PRD_DDL, Spy

INITIAL, REBIND = [
    (va.MIGRATIONS_DIR / name).read_text().split(f"\n{va.ROLLBACK_MARKER}\n", 1)
    for name, _ in va.MIGRATIONS[:2]
]
FORWARD = INITIAL[0] + "\n" + REBIND[0]
#: Everything before the first UPDATE: lock settings, the column and the CHECK.
DDL = INITIAL[0].split("\n-- B1\n", 1)[0]
STATEMENTS = va.forward_statements()
MASTER = va.load_master()
SHA = "a" * 64
OTHER = "c" * 64
PAGE = "d" * 64


def _code_of(stmt: str) -> str:
    return re.search(r"WHERE code = '([^']+)'", stmt).group(1)


def _decoded(raw):
    return json.loads(raw) if isinstance(raw, (str, bytes)) else raw


async def _house(conn, code):
    raw = await conn.fetchval(
        "SELECT to_jsonb(vt) -> 'house_activities' FROM visa_types vt WHERE code = $1", code
    )
    return _decoded(raw)


async def _count(conn, code):
    return await conn.fetchval("SELECT count(*) FROM visa_types WHERE code = $1", code)


def _stored(code: str, sha: str = SHA) -> dict:
    item = MASTER["visas"][code]
    return {
        "allowed": item["allowed"],
        "card_sha256": sha,
        "lang": "en",
        "not_allowed": item["not_allowed"],
    }


@pytest_asyncio.fixture
async def prd(db_tx):
    await db_tx.execute(PRD_DDL)
    return db_tx


@pytest.mark.asyncio
async def test_d12_house_texts_survive_the_law_change_and_reverse_in_order(db_tx):
    law = (va.MIGRATIONS_DIR / "457_visa_types_d12_extension_2026_12_05.sql").read_text()
    law_forward, law_rollback = law.split(f"\n{va.ROLLBACK_MARKER}\n")
    await db_tx.execute(law_rollback)
    await db_tx.execute(INITIAL[0])
    prior = await _house(db_tx, "D12")
    assert prior["allowed"] and prior["not_allowed"]
    await db_tx.execute(law_forward)
    expected = {**prior, "card_sha256": va.card_sha256("D", "D12")}
    assert expected != prior
    for _ in range(2):
        await db_tx.execute(REBIND[0])
        assert await _house(db_tx, "D12") == expected
    for _ in range(2):
        await db_tx.execute(REBIND[1])
        assert await _house(db_tx, "D12") == prior
    await db_tx.execute(law_rollback)
    assert (
        await db_tx.fetchval("SELECT card_sha256 FROM visa_types WHERE code='D12'")
        == prior["card_sha256"]
    )


@pytest.mark.asyncio
async def test_the_forward_part_runs_twice_without_error(db_tx):
    await db_tx.execute(FORWARD)
    await db_tx.execute(FORWARD)
    assert (
        await db_tx.fetchval(
            "SELECT count(*) FROM pg_constraint WHERE conname = 'vt_house_activities_chk' "
            "AND conrelid = 'visa_types'::regclass"
        )
        == 1
    )


@pytest.mark.asyncio
async def test_a_row_holding_the_cards_hash_gets_the_masters_texts_and_no_other_column_moves(db_tx):
    await db_tx.execute(DDL)
    await db_tx.execute("UPDATE visa_types SET house_activities = NULL")
    snapshot = (
        "SELECT code, (to_jsonb(vt) - 'house_activities')::text AS j "
        "FROM visa_types vt ORDER BY code"
    )
    before = {r["code"]: r["j"] for r in await db_tx.fetch(snapshot)}
    for stmt in STATEMENTS:
        assert await db_tx.execute(stmt) == "UPDATE 1", _code_of(stmt)
    for code, item in MASTER["visas"].items():
        sha = va.card_sha256(item["family"], code)
        assert (
            await db_tx.fetchval("SELECT card_sha256 FROM visa_types WHERE code = $1", code) == sha
        )
        assert await _house(db_tx, code) == _stored(code, sha)
    after = {r["code"]: r["j"] for r in await db_tx.fetch(snapshot)}
    assert after == before
    others = await db_tx.fetchval(
        "SELECT count(*) FROM visa_types WHERE house_activities IS NOT NULL AND code <> ALL($1)",
        sorted(MASTER["visas"]),
    )
    assert others == 0


@pytest.mark.asyncio
async def test_a_row_of_the_same_code_holding_another_hash_is_left_null(db_tx):
    await db_tx.execute(DDL)
    stmt = next(s for s in STATEMENTS if _code_of(s) == "C1")
    real = await db_tx.fetchval("SELECT card_sha256 FROM visa_types WHERE code = 'C1'")
    await db_tx.execute("UPDATE visa_types SET house_activities = NULL WHERE code = 'C1'")
    await db_tx.execute("UPDATE visa_types SET card_sha256 = $1 WHERE code = 'C1'", OTHER)
    assert await db_tx.execute(stmt) == "UPDATE 0"
    assert await _house(db_tx, "C1") is None
    assert await db_tx.fetchval("SELECT card_sha256 FROM visa_types WHERE code = 'C1'") == OTHER
    # the same row with its own hash back is written
    await db_tx.execute("UPDATE visa_types SET card_sha256 = $1 WHERE code = 'C1'", real)
    assert await db_tx.execute(stmt) == "UPDATE 1"
    assert (await _house(db_tx, "C1"))["card_sha256"] == real


@pytest.mark.asyncio
async def test_a_code_with_no_row_matches_nothing_and_does_not_fail(db_tx):
    await db_tx.execute(DDL)
    await db_tx.execute("UPDATE visa_types SET house_activities = NULL")
    await db_tx.execute(
        "UPDATE visa_types SET code = 'ZZMOVED' WHERE code = 'D2'",
    )
    stmt = next(s for s in STATEMENTS if _code_of(s) == "D2")
    assert await db_tx.execute(stmt) == "UPDATE 0"
    assert (
        await db_tx.fetchval("SELECT count(*) FROM visa_types WHERE house_activities IS NOT NULL")
        == 0
    )
    await db_tx.execute(FORWARD)  # the rest of the forward part still runs to the end


@pytest.mark.asyncio
async def test_a_second_run_updates_no_row_each_statement_on_its_own(db_tx):
    await db_tx.execute(FORWARD)
    for stmt in STATEMENTS:
        assert await db_tx.execute(stmt) == "UPDATE 0", _code_of(stmt)


@pytest.mark.asyncio
async def test_a_text_changed_in_the_row_is_written_back_by_the_statement(db_tx):
    await db_tx.execute(FORWARD)
    stmt = next(s for s in STATEMENTS if _code_of(s) == "B1")
    await db_tx.execute(
        "UPDATE visa_types SET house_activities = jsonb_set(house_activities, '{lang}', '\"en\"') "
        "|| '{\"allowed\": null}'::jsonb WHERE code = 'B1'"
    )
    assert await db_tx.execute(stmt) == "UPDATE 1"


CHECK_BAD = {
    "a list": [],
    "a string": "x",
    "a number": 7,
    "a hash in capitals": {**_stored("C1"), "card_sha256": "A" * 64},
    "a short hash": {**_stored("C1"), "card_sha256": "a" * 63},
    "a non-string hash": {**_stored("C1"), "card_sha256": 5},
    "no card_sha256": {k: v for k, v in _stored("C1").items() if k != "card_sha256"},
    "no allowed": {k: v for k, v in _stored("C1").items() if k != "allowed"},
    "no not_allowed": {k: v for k, v in _stored("C1").items() if k != "not_allowed"},
    "no lang": {k: v for k, v in _stored("C1").items() if k != "lang"},
    "another lang": {**_stored("C1"), "lang": "id"},
    "lang in capitals": {**_stored("C1"), "lang": "EN"},
}


@pytest.mark.asyncio
@pytest.mark.parametrize("name", sorted(CHECK_BAD))
async def test_the_check_refuses_a_malformed_object(db_tx, name):
    await db_tx.execute(DDL)
    await _vt(db_tx, "ZZH1")
    with pytest.raises(asyncpg.CheckViolationError):
        async with db_tx.transaction():
            await db_tx.execute(
                "UPDATE visa_types SET house_activities = $1::jsonb WHERE code = 'ZZH1'",
                json.dumps(CHECK_BAD[name]),
            )


@pytest.mark.asyncio
async def test_the_check_takes_null_and_a_well_formed_object_with_null_cells(db_tx):
    await db_tx.execute(DDL)
    await _vt(db_tx, "ZZH2")
    good = {**_stored("C1"), "allowed": None}
    await db_tx.execute(
        "UPDATE visa_types SET house_activities = $1::jsonb WHERE code = 'ZZH2'", json.dumps(good)
    )
    await db_tx.execute("UPDATE visa_types SET house_activities = NULL WHERE code = 'ZZH2'")
    assert await _house(db_tx, "ZZH2") is None


# ---- through practice_summary -----------------------------------------------------------------


async def _store(conn, code, obj):
    await conn.execute(
        "UPDATE visa_types SET house_activities = $1::jsonb WHERE code = $2", json.dumps(obj), code
    )


@pytest.mark.asyncio
async def test_a_current_row_gives_the_two_texts_as_stored_for_both_views(prd):
    await prd.execute(DDL)
    await _vt(prd, "ZZH3")
    await _store(prd, "ZZH3", _stored("C1", SHA))
    me = await _practice(prd, "h3", link="ZZH3")
    for view in ("staff", "client"):
        facts = (await module.practice_summary(prd, me, view))["facts"]
        assert facts["allowed"] == MASTER["visas"]["C1"]["allowed"]
        assert facts["not_allowed"] == MASTER["visas"]["C1"]["not_allowed"]


@pytest.mark.asyncio
async def test_a_row_whose_bound_hash_differs_gives_null_cells_and_the_rest_unchanged(prd):
    await prd.execute(DDL)
    await _vt(prd, "ZZH4")
    me = await _practice(prd, "h4", link="ZZH4")
    await _store(prd, "ZZH4", _stored("C1", SHA))
    current = await module.practice_summary(prd, me, "staff")
    await _store(prd, "ZZH4", _stored("C1", OTHER))
    stale = await module.practice_summary(prd, me, "staff")
    assert current["facts"]["allowed"] is not None
    assert stale["facts"]["allowed"] is None and stale["facts"]["not_allowed"] is None
    drop = ("allowed", "not_allowed")
    assert {k: v for k, v in stale["facts"].items() if k not in drop} == {
        k: v for k, v in current["facts"].items() if k not in drop
    }
    assert {k: v for k, v in stale.items() if k != "facts"} == {
        k: v for k, v in current.items() if k != "facts"
    }


async def _row_with_a_page_hash_apart_from_its_card_hash(conn, code):
    """A row whose page_sha256 is not its card_sha256 (``_vt`` writes one value into both)."""
    await _vt(conn, code)
    await conn.execute("UPDATE visa_types SET page_sha256 = $1 WHERE code = $2", PAGE, code)
    assert await conn.fetchval(
        "SELECT card_sha256 = $1 AND page_sha256 = $2 FROM visa_types WHERE code = $3",
        SHA,
        PAGE,
        code,
    )


@pytest.mark.asyncio
async def test_an_object_bound_to_the_card_hash_of_a_row_with_another_page_hash_gives_the_texts(
    prd,
):
    await prd.execute(DDL)
    await _row_with_a_page_hash_apart_from_its_card_hash(prd, "ZZH9")
    await _store(prd, "ZZH9", _stored("C1", SHA))
    me = await _practice(prd, "h9", link="ZZH9")
    for view in ("staff", "client"):
        facts = (await module.practice_summary(prd, me, view))["facts"]
        assert facts["allowed"] == MASTER["visas"]["C1"]["allowed"]
        assert facts["not_allowed"] == MASTER["visas"]["C1"]["not_allowed"]


@pytest.mark.asyncio
async def test_an_object_bound_to_the_page_hash_of_a_row_gives_null_cells_and_the_rest_unchanged(
    prd,
):
    await prd.execute(DDL)
    await _row_with_a_page_hash_apart_from_its_card_hash(prd, "ZZHA")
    me = await _practice(prd, "ha", link="ZZHA")
    without = await module.practice_summary(prd, me, "staff")
    await _store(prd, "ZZHA", _stored("C1", PAGE))
    for view in ("staff", "client"):
        got = await module.practice_summary(prd, me, view)
        assert got["facts"]["allowed"] is None and got["facts"]["not_allowed"] is None
    bound = await module.practice_summary(prd, me, "staff")
    assert bound == without


@pytest.mark.asyncio
async def test_a_row_with_no_object_gives_null_cells(prd):
    await prd.execute(DDL)
    await _vt(prd, "ZZH5")
    me = await _practice(prd, "h5", link="ZZH5")
    facts = (await module.practice_summary(prd, me, "staff"))["facts"]
    assert facts is not None and facts["allowed"] is None and facts["not_allowed"] is None
    assert facts["code"] == "ZZH5"


@pytest.mark.asyncio
async def test_a_marker_in_the_legacy_columns_never_appears(prd):
    await prd.execute(DDL)
    await _vt(prd, "ZZH6")  # _vt fills allowed_activities and restrictions with the marker
    await _store(prd, "ZZH6", _stored("C1", SHA))
    me = await _practice(prd, "h6", link="ZZH6")
    for view in ("staff", "client"):
        got = await module.practice_summary(prd, me, view)
        assert got["facts"]["allowed"] is not None
        assert MARK not in json.dumps(got)


@pytest.mark.asyncio
async def test_a_row_that_gives_null_facts_still_gives_null_with_a_house_text(prd):
    await prd.execute(DDL)
    await _vt(prd, "ZZH7", status="TO_VERIFY")
    await _store(prd, "ZZH7", _stored("C1", SHA))
    me = await _practice(prd, "h7", link="ZZH7")
    assert (await module.practice_summary(prd, me, "staff"))["facts"] is None


@pytest.mark.asyncio
async def test_the_summary_still_answers_on_a_visa_types_without_the_column(prd):
    # A temporary table shadows the real one (pg_temp comes first in the search path): the same
    # columns, without house_activities, as the table is for a few minutes after a deploy.
    await prd.execute(
        "CREATE TEMP TABLE visa_types (LIKE public.visa_types INCLUDING DEFAULTS) ON COMMIT DROP"
    )
    await prd.execute("ALTER TABLE pg_temp.visa_types DROP COLUMN IF EXISTS house_activities")
    assert (
        await prd.fetchval(
            "SELECT count(*) FROM information_schema.columns WHERE table_name = 'visa_types' "
            "AND column_name = 'house_activities' AND table_schema LIKE 'pg_temp%'"
        )
        == 0
    )
    with pytest.raises(asyncpg.UndefinedColumnError):
        async with prd.transaction():
            await prd.fetchval("SELECT house_activities FROM visa_types")
    await _vt(prd, "ZZH8")
    me = await _practice(prd, "h8", link="ZZH8")
    spy = Spy(prd)
    got = await module.practice_summary(spy, me, "staff")
    assert len(spy.sql) == 2
    assert got["facts"] is not None and got["facts"]["code"] == "ZZH8"
    assert got["facts"]["allowed"] is None and got["facts"]["not_allowed"] is None
    assert got["facts"]["stay"]["initial_days"] == 60
