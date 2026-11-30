"""D1a "the card also has" on a real Postgres: the offers of a service card, putting one on a
practice, and the staff list SQL the route runs.

Migration 396 is executed forward in a scratch schema of its own (first on the search path), the
legacy ``practice_required_documents`` table and ``practices.client_notification_sent`` are created
when absent, and everything lives in the rolled-back transaction. Invented names only.
"""

from __future__ import annotations

from pathlib import Path

import asyncpg
import pytest

from backend.app.core.config import settings
from backend.app.routers.crm_practices import REQUIRED_DOCUMENTS_SQL
from backend.services.crm.card_documents import (
    CardDocumentRefused,
    add_card_document,
    card_documents_for_practice,
)
from backend.services.crm.service_cards import seed_required_documents_from_card

BACKEND = Path(__file__).resolve().parents[2]
MIGRATION = BACKEND / "db" / "migrations_v2" / "396_service_cards.sql"
MARK = "-- === ROLLBACK ==="
SCRATCH = "zz_carddocs_scratch"

PRD_DDL = """
CREATE TABLE IF NOT EXISTS practice_required_documents (
    id SERIAL PRIMARY KEY,
    practice_id INTEGER NOT NULL REFERENCES practices(id) ON DELETE CASCADE,
    document_type VARCHAR(50) NOT NULL,
    document_label VARCHAR(100) NOT NULL,
    description TEXT,
    is_required BOOLEAN DEFAULT TRUE,
    uploaded_by_client BOOLEAN DEFAULT FALSE,
    uploaded_file_id INTEGER,
    uploaded_at TIMESTAMP,
    client_notes TEXT,
    team_member_notes TEXT,
    status VARCHAR(20) DEFAULT 'pending',
    created_by VARCHAR(255),
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    UNIQUE (practice_id, document_type),
    CONSTRAINT valid_status CHECK (status IN ('pending', 'uploaded', 'verified', 'rejected'))
)
"""
COLUMN_DDL = (
    "ALTER TABLE practices ADD COLUMN IF NOT EXISTS client_notification_sent boolean DEFAULT false"
)
OLD = "2020-01-01 00:00:00+00"
CODE = "zz_cd_card"
CODE_OFF = "zz_cd_inactive"
CODE_NONE = "zz_cd_nocard"
CODE_UNLISTED = "zz_cd_unlisted"
CODE_OTHER = "zz_cd_other"
EXTRA_KEY = "ut_only_on_other_card"

# (document_type, label, client_text, condition_text, sort_order, active). Keys and labels both
# run against sort_order, and the rows are inserted last-first, so an ORDER BY on the label, the
# key or the id cannot give the card's order.
CARD = [
    ("zz_always_one", "Z1 Always One", "Text always one", None, 1, True),
    ("yy_when_a", "Y2 When A", "Text when A", "only when A", 2, True),
    ("xx_retired", "X3 Retired", "Text retired", "only when R", 3, False),
    ("ww_always_two", "W4 Always Two", "Text always two", None, 4, True),
    ("vv_when_b", "V5 When B", "Text when B", "only when B", 5, True),
]


async def _type(
    conn: asyncpg.Connection, code: str, *, card: str | None = "active", extra: bool = False
) -> int:
    type_id = await conn.fetchval(
        "INSERT INTO practice_types (code, name) VALUES ($1, $1) RETURNING id", code
    )
    if card:
        await conn.execute(
            "INSERT INTO service_cards (practice_type_id, block, active) VALUES ($1, 'visa', $2)",
            type_id,
            card == "active",
        )
        rows = [*CARD, (EXTRA_KEY, "U6 Only Other", "Text other", None, 6, True)] if extra else CARD
        for key, label, text, condition, order, active in reversed(rows):
            await conn.execute(
                """INSERT INTO service_card_documents
                   (practice_type_id, document_type, label, client_text, provider, condition_text,
                    reuse, source, sort_order, active)
                   VALUES ($1, $2, $3, $4, 'client', $5, 'fresh', 'house', $6, $7)""",
                type_id,
                key,
                label,
                text,
                condition,
                order,
                active,
            )
    return type_id


async def _practice(
    conn: asyncpg.Connection, type_id: int | None, status: str = "in_progress"
) -> int:
    client_id = await conn.fetchval(
        "INSERT INTO clients (full_name) VALUES ('zz card docs client') RETURNING id"
    )
    return await conn.fetchval(
        "INSERT INTO practices (client_id, practice_type_id, status) VALUES ($1, $2, $3) "
        "RETURNING id",
        client_id,
        type_id,
        status,
    )


async def _world(conn: asyncpg.Connection, monkeypatch) -> dict[str, int]:
    await conn.execute(PRD_DDL)
    await conn.execute(COLUMN_DDL)
    forward, _rollback = MIGRATION.read_text(encoding="utf-8").split(MARK)
    await conn.execute(f"CREATE SCHEMA {SCRATCH}")
    await conn.execute(f"SET LOCAL search_path TO {SCRATCH}, public")
    await conn.execute(forward)
    armed = f"{CODE},{CODE_OFF},{CODE_NONE},{CODE_OTHER}"
    monkeypatch.setattr(settings, "service_cards_seeding_codes", armed)
    ids = {
        "card": await _type(conn, CODE),
        "off": await _type(conn, CODE_OFF, card="inactive"),
        "none": await _type(conn, CODE_NONE, card=None),
        "unlisted": await _type(conn, CODE_UNLISTED),
        "other": await _type(conn, CODE_OTHER, extra=True),
    }
    ids["practice"] = await _practice(conn, ids["card"])
    await seed_required_documents_from_card(conn, ids["practice"], ids["card"], "seeder")
    return ids


async def _slots(conn: asyncpg.Connection, practice: int) -> list[dict]:
    rows = await conn.fetch(
        "SELECT * FROM public.practice_required_documents WHERE practice_id = $1 ORDER BY id",
        practice,
    )
    return [dict(r) for r in rows]


async def _snapshot(conn: asyncpg.Connection, practice: int) -> tuple:
    row = await conn.fetchrow(
        "SELECT status, client_notification_sent, updated_at FROM practices WHERE id = $1",
        practice,
    )
    return (await _slots(conn, practice), dict(row) if row else None)


async def _age(conn: asyncpg.Connection, practice: int) -> None:
    """NOW() is constant inside the test transaction: park the practice in the past, notified."""
    await conn.execute(
        f"UPDATE practices SET updated_at = '{OLD}', client_notification_sent = true WHERE id = $1",
        practice,
    )


def _keys(offers: dict) -> list[str]:
    return [d["document_type"] for d in offers["documents"]]


@pytest.mark.asyncio
async def test_offers_are_the_active_card_rows_not_on_the_practice_in_card_order(
    db_tx, monkeypatch
) -> None:
    ids = await _world(db_tx, monkeypatch)
    assert [s["document_type"] for s in await _slots(db_tx, ids["practice"])] == [
        "zz_always_one",
        "ww_always_two",
    ]
    offers = await card_documents_for_practice(db_tx, ids["practice"])
    assert offers["available"] is True
    assert _keys(offers) == ["yy_when_a", "vv_when_b"]
    assert offers["documents"][0] == {
        "document_type": "yy_when_a",
        "label": "Y2 When A",
        "client_text": "Text when A",
        "condition_text": "only when A",
        "provider": "client",
    }
    assert "xx_retired" not in _keys(offers)
    assert EXTRA_KEY not in _keys(offers)
    on_other_card = await _practice(db_tx, ids["other"])
    assert EXTRA_KEY in _keys(await card_documents_for_practice(db_tx, on_other_card))


@pytest.mark.asyncio
async def test_an_always_asked_row_deleted_by_hand_is_offered_again_and_added_from_the_card(
    db_tx, monkeypatch
) -> None:
    ids = await _world(db_tx, monkeypatch)
    practice = ids["practice"]
    await db_tx.execute(
        "DELETE FROM public.practice_required_documents "
        "WHERE practice_id = $1 AND document_type = 'zz_always_one'",
        practice,
    )
    offers = await card_documents_for_practice(db_tx, practice)
    assert _keys(offers) == ["zz_always_one", "yy_when_a", "vv_when_b"]
    assert offers["documents"][0]["condition_text"] is None

    await _age(db_tx, practice)
    slot = await add_card_document(db_tx, practice, "yy_when_a", "staff@example.test")
    assert _keys(await card_documents_for_practice(db_tx, practice)) == [
        "zz_always_one",
        "vv_when_b",
    ]
    assert slot["document_type"] == "yy_when_a"
    assert slot["document_label"] == "Y2 When A"
    assert slot["description"] == "Text when A"
    assert slot["is_required"] is True and slot["status"] == "pending"
    assert slot["created_by"] == "staff@example.test"
    stored = [s for s in await _slots(db_tx, practice) if s["document_type"] == "yy_when_a"]
    assert len(stored) == 1 and stored[0]["id"] == slot["id"]
    assert "only when A" not in {str(v) for v in stored[0].values()}
    practice_row = await db_tx.fetchrow(
        "SELECT client_notification_sent, updated_at FROM practices WHERE id = $1", practice
    )
    assert practice_row["client_notification_sent"] is False
    assert practice_row["updated_at"].year > 2020


async def _refused(conn, practice: int, key: str) -> str:
    before = await _snapshot(conn, practice)
    with pytest.raises(CardDocumentRefused) as caught:
        await add_card_document(conn, practice, key, "staff@example.test")
    assert caught.value.message
    assert await _snapshot(conn, practice) == before
    return caught.value.code


@pytest.mark.asyncio
async def test_every_refusal_code_writes_nothing(db_tx, monkeypatch) -> None:
    ids = await _world(db_tx, monkeypatch)
    practice = ids["practice"]
    await _age(db_tx, practice)

    missing = await db_tx.fetchval("SELECT COALESCE(MAX(id), 0) + 1000 FROM practices")
    with pytest.raises(CardDocumentRefused) as caught:
        await add_card_document(db_tx, missing, "yy_when_a", "staff@example.test")
    assert caught.value.code == "practice_not_found"

    assert await _refused(db_tx, practice, "not_a_row_of_the_card") == "not_on_card"
    assert await _refused(db_tx, practice, "xx_retired") == "not_on_card"

    # An existing slot is never rewritten, whatever its text or status.
    await db_tx.execute(
        "UPDATE public.practice_required_documents SET document_label = 'Own label', "
        "description = 'Own text', status = 'uploaded', team_member_notes = 'seen' "
        "WHERE practice_id = $1 AND document_type = 'zz_always_one'",
        practice,
    )
    assert await _refused(db_tx, practice, "zz_always_one") == "already_on_practice"
    kept = [s for s in await _slots(db_tx, practice) if s["document_type"] == "zz_always_one"][0]
    assert (kept["document_label"], kept["description"], kept["status"]) == (
        "Own label",
        "Own text",
        "uploaded",
    )

    for status in ("completed", "cancelled", "canceled", "  Completed  ", "CANCELLED"):
        await db_tx.execute("UPDATE practices SET status = $2 WHERE id = $1", practice, status)
        assert await _refused(db_tx, practice, "yy_when_a") == "practice_closed", status
    await db_tx.execute("UPDATE practices SET status = 'in_progress' WHERE id = $1", practice)

    # A key that exists only on another service's card is not on this one.
    assert await _refused(db_tx, practice, EXTRA_KEY) == "not_on_card"

    # The refusal comes before any write: each practice is aged, so a write would show.
    for type_key in ("none", "off", "unlisted", None):
        parked = await _practice(db_tx, ids[type_key] if type_key else None)
        await _age(db_tx, parked)
        assert await _refused(db_tx, parked, "yy_when_a") == "no_card", type_key


@pytest.mark.asyncio
async def test_a_card_that_cannot_be_used_offers_nothing(db_tx, monkeypatch) -> None:
    ids = await _world(db_tx, monkeypatch)
    for type_key in ("none", "off", "unlisted", None):
        practice = await _practice(db_tx, ids[type_key] if type_key else None)
        assert await card_documents_for_practice(db_tx, practice) == {
            "available": False,
            "documents": [],
        }, type_key
    for status in ("completed", "cancelled", "canceled", " Cancelled "):
        await db_tx.execute(
            "UPDATE practices SET status = $2 WHERE id = $1", ids["practice"], status
        )
        assert await card_documents_for_practice(db_tx, ids["practice"]) == {
            "available": False,
            "documents": [],
        }, status
    await db_tx.execute(
        "UPDATE practices SET status = 'in_progress' WHERE id = $1", ids["practice"]
    )
    assert (await card_documents_for_practice(db_tx, ids["practice"]))["available"] is True
    missing = await db_tx.fetchval("SELECT COALESCE(MAX(id), 0) + 1000 FROM practices")
    assert await card_documents_for_practice(db_tx, missing) is None


async def _slot(conn, practice: int, key: str, label: str, required: bool = True) -> int:
    return await conn.fetchval(
        "INSERT INTO public.practice_required_documents "
        "(practice_id, document_type, document_label, is_required) VALUES ($1, $2, $3, $4) "
        "RETURNING id",
        practice,
        key,
        label,
        required,
    )


@pytest.mark.asyncio
async def test_the_staff_list_follows_the_card_and_never_doubles_a_slot(db_tx, monkeypatch) -> None:
    ids = await _world(db_tx, monkeypatch)
    practice = await _practice(db_tx, ids["card"])
    # Labels in the reverse of the card order, a slot off the card, and an optional one.
    created = [
        await _slot(db_tx, practice, "vv_when_b", "Aa first by label"),
        await _slot(db_tx, practice, "ww_always_two", "Bb second by label"),
        await _slot(db_tx, practice, "zz_always_one", "Cc third by label"),
        await _slot(db_tx, practice, "own_extra", "Ab own extra"),
        await _slot(db_tx, practice, "own_zzz", "Aaa own other"),
        await _slot(db_tx, practice, "yy_when_a", "Zz optional", required=False),
    ]
    rows = await db_tx.fetch(REQUIRED_DOCUMENTS_SQL, practice)
    assert [r["document_type"] for r in rows] == [
        "zz_always_one",
        "ww_always_two",
        "vv_when_b",
        "own_zzz",
        "own_extra",
        "yy_when_a",
    ]
    assert sorted(r["id"] for r in rows) == sorted(created)

    bare = await _practice(db_tx, ids["none"])
    await _slot(db_tx, bare, "zz_always_one", "Cc label")
    await _slot(db_tx, bare, "yy_when_a", "Aa label")
    assert [r["document_label"] for r in await db_tx.fetch(REQUIRED_DOCUMENTS_SQL, bare)] == [
        "Aa label",
        "Cc label",
    ]

    untyped = await _practice(db_tx, None)
    await _slot(db_tx, untyped, "yy_when_a", "Zz label")
    await _slot(db_tx, untyped, "zz_always_one", "Aa label")
    assert [r["document_label"] for r in await db_tx.fetch(REQUIRED_DOCUMENTS_SQL, untyped)] == [
        "Aa label",
        "Zz label",
    ]
