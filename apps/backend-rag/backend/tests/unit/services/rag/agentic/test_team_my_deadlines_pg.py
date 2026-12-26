"""Real PostgreSQL coverage for the team deadlines look-ahead interval."""

from __future__ import annotations

import json
import os
from datetime import date
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

from backend.services.rag.agentic import team_crm_tools
from backend.services.rag.agentic.team_crm_tools import TeamMyDeadlinesTool

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
if not TEST_DATABASE_URL:
    pytest.skip("TEST_DATABASE_URL is not configured", allow_module_level=True)


CALLER_PROFILE = {"role": "team", "email": "deadlines@example.test"}
TODAY = date(2027, 1, 1)  # the day in Bali; the database keeps its own clock


@pytest_asyncio.fixture
async def deadline_pool(monkeypatch):
    schema = f"team_deadlines_{uuid4().hex}"
    conn = await asyncpg.connect(TEST_DATABASE_URL)
    await conn.execute(f'CREATE SCHEMA "{schema}"')
    await conn.execute(
        f'SET search_path TO "{schema}";'
        "CREATE TABLE client_expiry_alerts_view ("
        "client_name TEXT, document_type TEXT, expiry_date DATE, "
        "days_until_expiry INTEGER, assigned_to TEXT);"
        "CREATE TABLE clients (id INTEGER PRIMARY KEY, full_name TEXT, assigned_to TEXT);"
        "CREATE TABLE compliance_alerts ("
        "client_id INTEGER, category TEXT, deadline DATE, days_until INTEGER, status TEXT);"
    )
    pool = await asyncpg.create_pool(
        TEST_DATABASE_URL,
        min_size=1,
        max_size=1,
        server_settings={"search_path": schema},
    )
    monkeypatch.setenv("WA_TEAM_CRM_TOOLS_ENABLED", "true")
    monkeypatch.setattr(team_crm_tools, "today_wita", lambda: TODAY)
    try:
        yield pool, conn
    finally:
        await pool.close()
        await conn.execute(f'DROP SCHEMA "{schema}" CASCADE')
        await conn.close()


@pytest.mark.asyncio
async def test_team_my_deadlines_returns_expiry_and_compliance_rows(deadline_pool):
    pool, conn = deadline_pool
    await conn.execute(
        "INSERT INTO client_expiry_alerts_view VALUES "
        "('Synthetic Expiry', 'visa', '2027-01-11', 10, 'deadlines@example.test')"
    )
    await conn.execute(
        "INSERT INTO clients VALUES (1, 'Synthetic Compliance', 'deadlines@example.test');"
        "INSERT INTO compliance_alerts VALUES "
        "(1, 'tax', '2027-01-11', 10, 'open')"
    )

    answer = json.loads(
        await TeamMyDeadlinesTool(pool).execute(
            days_ahead=30, _caller_profile=CALLER_PROFILE
        )
    )

    assert {deadline["client_name"] for deadline in answer["deadlines"]} == {
        "Synthetic Expiry",
        "Synthetic Compliance",
    }


@pytest.mark.asyncio
async def test_team_my_deadlines_respects_look_ahead_window(deadline_pool):
    pool, conn = deadline_pool
    await conn.execute(
        "INSERT INTO client_expiry_alerts_view VALUES "
        "('Synthetic Later', 'passport', '2027-07-20', 200, 'deadlines@example.test')"
    )

    tool = TeamMyDeadlinesTool(pool)
    within_thirty_days = json.loads(
        await tool.execute(days_ahead=30, _caller_profile=CALLER_PROFILE)
    )
    within_year = json.loads(
        await tool.execute(days_ahead=365, _caller_profile=CALLER_PROFILE)
    )

    assert within_thirty_days["deadlines"] == []
    assert [deadline["client_name"] for deadline in within_year["deadlines"]] == [
        "Synthetic Later"
    ]


@pytest.mark.asyncio
async def test_team_my_deadlines_include_today_and_count_from_the_date(deadline_pool):
    """Yesterday is out, today is in with 0 days, and no stored count is repeated."""
    pool, conn = deadline_pool
    await conn.execute(
        "INSERT INTO client_expiry_alerts_view VALUES "
        "('Passport Yesterday', 'passport', '2026-12-31', 0, 'deadlines@example.test'),"
        "('Passport Today', 'passport', '2027-01-01', 1, 'deadlines@example.test'),"
        "('Visa Today', 'visa', '2027-01-01', 1, 'deadlines@example.test'),"
        "('Visa Last In Window', 'visa', '2027-01-31', 31, 'deadlines@example.test'),"
        "('Visa Out Of Window', 'visa', '2027-02-01', 32, 'deadlines@example.test')"
    )
    await conn.execute(
        "INSERT INTO clients VALUES (1, 'Alert', 'deadlines@example.test');"
        "INSERT INTO compliance_alerts VALUES "
        "(1, 'yesterday', '2026-12-31', 60, 'pending'),"
        "(1, 'today', '2027-01-01', 60, 'pending'),"
        "(1, 'in three days', '2027-01-04', 90, 'pending')"
    )

    answer = json.loads(
        await TeamMyDeadlinesTool(pool).execute(days_ahead=30, _caller_profile=CALLER_PROFILE)
    )

    rows = [
        (d["days_until"], d["client_name"], d["category"], d["deadline"])
        for d in answer["deadlines"]
    ]
    assert sorted(rows) == [
        (0, "Alert", "today", "2027-01-01"),
        (0, "Passport Today", "passport", "2027-01-01"),
        (0, "Visa Today", "visa", "2027-01-01"),
        (3, "Alert", "in three days", "2027-01-04"),
        (30, "Visa Last In Window", "visa", "2027-01-31"),
    ]
    assert [r[0] for r in rows] == [0, 0, 0, 3, 30]  # soonest first
