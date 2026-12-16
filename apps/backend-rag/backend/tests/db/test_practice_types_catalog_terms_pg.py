"""The practice-types catalogue carries match_terms (V8a), on a scratch schema.

The scratch tables stand in for practice_types and service_cards: the real card table has the
type as its primary key, so a type with two active cards cannot exist there; the scratch one has
no key, which is what lets the test prove the lateral join still gives one row per type.
"""

from __future__ import annotations

from contextlib import asynccontextmanager

import pytest

from backend.app.routers.crm_practices import get_practice_types_catalog

SCRATCH = "zz_catalog_terms_scratch"


class _Pool:
    def __init__(self, conn) -> None:
        self._conn = conn

    @asynccontextmanager
    async def acquire(self):
        yield self._conn


async def _world(conn) -> dict[str, int]:
    await conn.execute(f"CREATE SCHEMA {SCRATCH}")
    await conn.execute(f"SET LOCAL search_path TO {SCRATCH}, pg_catalog")
    await conn.execute(
        """CREATE TABLE practice_types (
               id serial PRIMARY KEY, code text, name text, description text, category text,
               base_price numeric, typical_duration_days integer, is_active boolean)"""
    )
    await conn.execute(
        """CREATE TABLE service_cards (
               practice_type_id integer, visa_type_code text, stage text, active boolean)"""
    )
    ids: dict[str, int] = {}
    for code, name, category in [
        ("zz_new", "Zz New", "kitas"),
        ("zz_ext", "Zz Ext", "kitas"),
        ("zz_off", "Zz Off", "kitas"),
        ("zz_two", "Zz Two", "kitas"),
        ("zz_plain", "Zz Plain", "other"),
        ("zz_alpha", "Zz Alpha", "other"),
        ("open_inquiry", "Open inquiry", "other"),
    ]:
        ids[code] = await conn.fetchval(
            "INSERT INTO practice_types (code, name, description, category, is_active) "
            "VALUES ($1, $2, '', $3, true) RETURNING id",
            code,
            name,
            category,
        )
    ids["zz_retired"] = await conn.fetchval(
        "INSERT INTO practice_types (code, name, description, category, is_active) "
        "VALUES ('zz_retired', 'Zz Retired', '', 'kitas', false) RETURNING id"
    )
    cards = [
        ("zz_new", "D12", "new", True),
        ("zz_ext", "D12", "extension", True),
        ("zz_off", "D12", "new", False),
        ("zz_two", "D12", "new", True),
        ("zz_two", "D12", "new", True),
        ("zz_retired", "D12", "new", True),
    ]
    for code, law, stage, active in cards:
        await conn.execute(
            "INSERT INTO service_cards VALUES ($1, $2, $3, $4)", ids[code], law, stage, active
        )
    return ids


async def _services(conn) -> dict[str, dict]:
    result = await get_practice_types_catalog(db_pool=_Pool(conn), current_user={})
    return {s["code"]: s for c in result["categories"] for s in c["services"]}


@pytest.mark.asyncio
async def test_a_type_with_an_active_new_card_carries_its_law_code(db_tx) -> None:
    await _world(db_tx)
    assert "d12" in (await _services(db_tx))["zz_new"]["match_terms"]


@pytest.mark.asyncio
async def test_a_card_of_another_stage_gives_no_law_code(db_tx) -> None:
    await _world(db_tx)
    assert (await _services(db_tx))["zz_ext"]["match_terms"] == ["zz ext"]


@pytest.mark.asyncio
async def test_an_inactive_card_gives_no_law_code(db_tx) -> None:
    await _world(db_tx)
    assert (await _services(db_tx))["zz_off"]["match_terms"] == ["zz off"]


@pytest.mark.asyncio
async def test_an_inactive_type_with_match_terms_is_not_in_the_catalogue(db_tx) -> None:
    await _world(db_tx)
    assert "zz_retired" not in await _services(db_tx)


@pytest.mark.asyncio
async def test_two_active_cards_on_a_type_give_one_catalogue_row(db_tx) -> None:
    await _world(db_tx)
    result = await get_practice_types_catalog(db_pool=_Pool(db_tx), current_user={})
    codes = [s["code"] for c in result["categories"] for s in c["services"]]
    assert codes.count("zz_two") == 1
    assert result["total_services"] == len(codes) == 6


@pytest.mark.asyncio
async def test_the_catalogue_order_and_shape_are_unchanged(db_tx) -> None:
    await _world(db_tx)
    result = await get_practice_types_catalog(db_pool=_Pool(db_tx), current_user={})
    assert [c["code"] for c in result["categories"]] == ["kitas", "other"]
    assert [s["code"] for s in result["categories"][0]["services"]] == [
        "zz_ext",
        "zz_new",
        "zz_off",
        "zz_two",
    ]
    assert [s["code"] for s in result["categories"][1]["services"]] == ["zz_alpha", "zz_plain"]
    assert set(result["categories"][1]["services"][0]) == {
        "code",
        "name",
        "description",
        "base_price",
        "typical_duration_days",
        "match_terms",
    }
