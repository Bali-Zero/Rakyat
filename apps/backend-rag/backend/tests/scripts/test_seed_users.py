"""Exercise the staff seeder against the name constraint retained by migration 137."""

import sqlite3
import sys
from contextlib import closing
from unittest.mock import AsyncMock, Mock, sentinel

import pytest


@pytest.mark.asyncio
async def test_new_member_populates_both_name_columns(monkeypatch: pytest.MonkeyPatch) -> None:
    # The CLI normally extends sys.path and supplies a local connection string on import.
    monkeypatch.setattr(sys, "path", sys.path.copy())
    monkeypatch.setenv("DATABASE_URL", "postgresql://localhost/test")
    from backend.scripts import seed_users

    row = {
        "name": "Example",
        "email": "test@example.invalid",
        "role": "member",
        "department": "test",
    }
    monkeypatch.setattr(seed_users, "load_team_roster", lambda: [row])
    monkeypatch.setattr(seed_users, "load_pins", lambda: {row["email"]: sentinel.pin})
    connection = AsyncMock()
    connection.fetchval.return_value = True
    connection.fetchrow.return_value = None
    identity = Mock()
    identity.get_db_connection = AsyncMock(return_value=connection)
    identity.get_password_hash.return_value = "test-digest"
    monkeypatch.setattr(seed_users, "IdentityService", lambda: identity)

    with closing(sqlite3.connect(":memory:")) as db:
        db.create_function("NOW", 0, lambda: "now")
        db.execute(
            """CREATE TABLE team_members (
                name TEXT NOT NULL, full_name TEXT, email TEXT UNIQUE, pin_hash TEXT NOT NULL,
                role TEXT, department TEXT, notes TEXT, active BOOLEAN, created_at TEXT, updated_at TEXT
            )"""
        )

        def execute(sql: str, *args: object) -> None:
            # Bind by placeholder number, including repeated PostgreSQL parameters.
            db.execute(sql, {str(n): value for n, value in enumerate(args, start=1)})

        connection.execute.side_effect = execute
        assert await seed_users.seed_users()
        result = db.execute(
            "SELECT name, full_name, email, pin_hash, role, department, active FROM team_members"
        ).fetchall()
        assert result == [
            (row["name"], row["name"], row["email"], "test-digest", "member", "test", True)
        ]

    identity.get_password_hash.assert_called_once_with(sentinel.pin)
    connection.close.assert_awaited_once()
