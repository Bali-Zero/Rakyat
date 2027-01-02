"""Passport-name enrichment tests for intake client cards."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from backend.services.intake import client_enricher
from backend.services.intake.client_enricher import enrich_client_from_extracted_fields


class FakeConn:
    def __init__(self, current_name: str | None) -> None:
        self.current_name = current_name
        self.execute_calls: list[tuple[str, tuple[Any, ...]]] = []

    async def fetch(self, _query: str, *args: Any) -> list[dict[str, str]]:
        assert args == ()
        return [
            {"column_name": "full_name"},
            {"column_name": "passport_number"},
            {"column_name": "passport_expiry"},
            {"column_name": "date_of_birth"},
            {"column_name": "nationality"},
            {"column_name": "kitas_number"},
            {"column_name": "kitas_expiry_date"},
        ]

    async def fetchrow(self, _query: str, *args: Any) -> dict[str, str | None]:
        assert args == (123,)
        return {"full_name": self.current_name}

    async def execute(self, query: str, *args: Any) -> str:
        self.execute_calls.append((query, args))
        return "UPDATE 1"

    async def fetchval(self, query: str, *args: Any, timeout: float | None = None) -> None:
        # pg_advisory_xact_lock taken before strong-id column writes — record it
        # so tests can assert the lock protocol without a real Postgres.
        self.lock_calls = getattr(self, "lock_calls", [])
        self.lock_calls.append((query, args))
        return None


@pytest.mark.asyncio
async def test_passport_name_replaces_placeholder_client_name() -> None:
    conn = FakeConn("Lead +6284000651000")

    written = await enrich_client_from_extracted_fields(
        conn,
        123,
        "passport",
        {
            "name": {"value": "Maria Rossi"},
            "passport_no": {"value": "YC0000001"},
        },
    )

    assert written["full_name"] == "Maria Rossi"
    assert written["passport_number"] == "YC0000001"
    sql, args = conn.execute_calls[0]
    assert "full_name =" in sql
    assert args[:2] == ("Maria Rossi", "YC0000001")


@pytest.mark.asyncio
async def test_passport_name_does_not_overwrite_real_client_name() -> None:
    conn = FakeConn("Existing Client")

    written = await enrich_client_from_extracted_fields(
        conn,
        123,
        "passport",
        {
            "name": {"value": "Different Passport Name"},
            "passport_no": {"value": "YC0000001"},
        },
    )

    assert "full_name" not in written
    assert written["passport_number"] == "YC0000001"
    sql, args = conn.execute_calls[0]
    assert "full_name =" not in sql
    assert args[0] == "YC0000001"


@pytest.mark.asyncio
async def test_kitas_name_replaces_placeholder_client_name() -> None:
    conn = FakeConn("Lead +6284000651000")

    written = await enrich_client_from_extracted_fields(
        conn,
        123,
        "kitas",
        {
            "name": {"value": "Maria Rossi"},
            "kitas_no": {"value": "2C11AB98765"},
        },
    )

    assert written["full_name"] == "Maria Rossi"
    assert written["kitas_number"] == "2C11AB98765"
    sql, args = conn.execute_calls[0]
    assert "full_name =" in sql
    assert args[:2] == ("Maria Rossi", "2C11AB98765")


@pytest.mark.asyncio
async def test_kitas_name_does_not_overwrite_real_client_name() -> None:
    conn = FakeConn("Existing Client")

    written = await enrich_client_from_extracted_fields(
        conn,
        123,
        "kitas",
        {
            "name": {"value": "Different Kitas Name"},
            "kitas_no": {"value": "2C11AB98765"},
        },
    )

    assert "full_name" not in written
    assert written["kitas_number"] == "2C11AB98765"
    sql, args = conn.execute_calls[0]
    assert "full_name =" not in sql
    assert args[0] == "2C11AB98765"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("number", "expiry", "on_card", "written"),
    [
        # It ended, whatever the card says: also the very permit that the card names.
        ("OLD-1", "2026-06-01", ("OLD-1", date(2027, 6, 1)), ()),
        ("OLD-1", "2026-06-01", (None, date(2027, 6, 1)), ()),
        ("OLD-1", "2026-06-01", (None, None), ()),
        ("OLD-1", "2026-06-01", (None, date(2025, 6, 1)), ()),
        # It is still good, but the card has a later one.
        ("OLD-1", "2027-03-01", ("OLD-1", date(2027, 6, 1)), ()),
        ("OLD-1", "2027-03-01", (None, date(2027, 6, 1)), ()),
        # A renewal, the same date again, the last day, a card without a date.
        ("NEW-2", "2028-06-01", ("OLD-1", date(2027, 6, 1)), ("kitas_expiry_date",)),
        ("NEW-2", "2027-06-01", (None, date(2027, 6, 1)), ("kitas_number", "kitas_expiry_date")),
        ("NEW-2", "2027-01-10", (None, None), ("kitas_number", "kitas_expiry_date")),
        ("NEW-2", None, (None, date(2027, 6, 1)), ("kitas_number",)),
    ],
)
async def test_an_old_permit_sent_again_leaves_the_card_alone(
    monkeypatch, number, expiry, on_card, written
):
    class Today(date):
        @classmethod
        def today(cls):
            return date(2027, 1, 10)

    class Card(FakeConn):
        async def fetchrow(self, query: str, *args: Any) -> dict[str, Any]:
            card = dict(zip(("kitas_number", "kitas_expiry_date"), on_card, strict=True))
            asked = query.split("SELECT ")[1].split(" FROM ")[0].split(", ")
            return {column: card.get(column) for column in asked}

    monkeypatch.setattr(client_enricher, "date", Today)
    conn = Card(None)
    fields = {"kitas_no": {"value": number}, "expiry": {"value": expiry}}
    out = await enrich_client_from_extracted_fields(conn, 123, "kitas", fields)

    assert tuple(c for c in ("kitas_number", "kitas_expiry_date") if c in out) == written
    sent = " ".join(query for query, _ in conn.execute_calls)
    assert all((c in sent) == (c in written) for c in ("kitas_number", "kitas_expiry_date"))
