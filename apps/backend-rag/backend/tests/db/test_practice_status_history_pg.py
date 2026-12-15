"""The server names who changed a practice's status, and the staff read carries the history.

Real router functions on a real PostgreSQL, in a per-test schema built like
test_crm_practices_completed_anchor_pg.py builds its own. The status log and its trigger come from
migration 310's file (its forward half), never from a copy. Invented people and example.test
addresses only.
"""

from __future__ import annotations

import asyncio
import json
import os
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio
from fastapi import HTTPException

from backend.app.routers import crm_practices
from backend.app.routers.crm_practices import PracticeUpdate
from backend.db.migration_base import split_migration_sql
from backend.tests.db.test_invoice_company_production_shape_pg import _SCHEMA_SQL

MIGRATIONS = Path(__file__).resolve().parents[2] / "db/migrations_v2"
MIGRATION_310 = MIGRATIONS / "310_practice_status_log.sql"
MIGRATION_356 = MIGRATIONS / "356_practices_invoice_company.sql"

ADMIN = {"email": "admin@example.test", "role": "admin"}
STAFF = {"email": "consultant@example.test", "role": "consultant"}
OTHER = {"email": "colleague@example.test", "role": "consultant"}
CREATOR = {"email": "creator@example.test", "role": "consultant"}
LEAD_EMAIL = "lead@example.test"
BASE = datetime(2026, 11, 1, 3, tzinfo=UTC)


def _dsn() -> str:
    dsn = os.environ.get("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    if not dsn or url.hostname not in {"localhost", "127.0.0.1", "::1"} or "test" not in url.path:
        pytest.skip("Requires a local test database, provided by the backend CI shard")
    return dsn


async def _build_schema(db: asyncpg.Pool) -> None:
    await db.execute(_SCHEMA_SQL)
    for migration in (MIGRATION_356, MIGRATION_310):
        up, _ = split_migration_sql(migration.read_text(encoding="utf-8"))
        await db.execute(up)
    await db.execute(
        "INSERT INTO practice_types (code, name, category, base_price)"
        " VALUES ('ext_b1_voa','Extension','visa_extension',1000000)"
    )
    for who, name in ((ADMIN, "Ada Admin"), (STAFF, "Sam Consultant"), (OTHER, "Olive Colleague")):
        await db.execute(
            "INSERT INTO team_members (email, active, role, full_name) VALUES ($1, true, $2, $3)",
            who["email"],
            who["role"],
            name,
        )


@pytest_asyncio.fixture
async def schema_name(monkeypatch: pytest.MonkeyPatch):
    dsn = _dsn()
    schema = "status_history_" + uuid4().hex
    admin = await asyncpg.connect(dsn)
    await admin.execute(f"CREATE SCHEMA {schema}")
    monkeypatch.setenv("PROCESS_VIEW_GRANTS_JSON", json.dumps({ADMIN["email"]: "all"}))
    monkeypatch.setattr(crm_practices, "invalidate_cache", AsyncMock(return_value=0))
    monkeypatch.setattr(crm_practices, "spawn", MagicMock())
    try:
        yield schema
    finally:
        await admin.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        await admin.close()


@pytest_asyncio.fixture
async def pool(schema_name: str):
    db = await asyncpg.create_pool(
        _dsn(), min_size=1, max_size=4, server_settings={"search_path": schema_name}
    )
    try:
        await _build_schema(db)
        yield db
    finally:
        await db.close()


async def make_practice(
    pool: asyncpg.Pool,
    *,
    status: str = "on_process",
    assigned: str = STAFF["email"],
    created_by: str = STAFF["email"],
    lead: str = LEAD_EMAIL,
    nationality: str | None = "Examplandian",
) -> int:
    person = await pool.fetchval(
        "INSERT INTO clients (full_name, email, assigned_to, nationality)"
        " VALUES ('Synthetic Person','p@example.test',$1,$2) RETURNING id",
        lead,
        nationality,
    )
    return await pool.fetchval(
        """INSERT INTO practices (client_id, practice_type_id, practice_type_code, status,
               assigned_to, created_by, quoted_price)
           SELECT $1, id, code, $2, $3, $4, 1000000 FROM practice_types WHERE code = 'ext_b1_voa'
           RETURNING id""",
        person,
        status,
        assigned,
        created_by,
    )


async def patch(pool: Any, practice_id: int, *, user: dict = STAFF, **fields):
    return await crm_practices.update_practice(
        request=None,
        practice_id=practice_id,
        updates=PracticeUpdate(**fields),
        db_pool=pool,
        current_user=user,
    )


async def read(pool: Any, practice_id: int, *, user: dict = ADMIN):
    return await crm_practices.get_practice(
        request=None, practice_id=practice_id, db_pool=pool, current_user=user
    )


async def log_rows(pool: asyncpg.Pool, practice_id: int) -> list[asyncpg.Record]:
    return await pool.fetch(
        "SELECT old_status, new_status, changed_by FROM practice_status_log"
        " WHERE practice_id = $1 ORDER BY id",
        practice_id,
    )


async def add_log(
    pool: asyncpg.Pool,
    practice_id: int,
    old: str | None,
    new: str | None,
    at: datetime,
    by: str | None,
) -> None:
    await pool.execute(
        "INSERT INTO practice_status_log (practice_id, old_status, new_status, changed_at, changed_by)"
        " VALUES ($1, $2, $3, $4, $5)",
        practice_id,
        old,
        new,
        at,
        by,
    )


async def add_member(
    pool: asyncpg.Pool, email: str, *, active: bool | None, full_name: str | None, name: str | None
) -> None:
    await pool.execute(
        "INSERT INTO team_members (email, active, role, full_name, name) VALUES ($1,$2,'consultant',$3,$4)",
        email,
        active,
        full_name,
        name,
    )


# --- recording the actor -------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_p1_a_status_change_logs_the_caller_stripped_and_lower_cased(pool) -> None:
    practice_id = await make_practice(pool, status="waiting_documents")
    caller = {"email": " Consultant@Example.Test ", "role": "consultant"}
    await patch(pool, practice_id, user=caller, status="inquiry")
    rows = await log_rows(pool, practice_id)
    assert [(r["old_status"], r["new_status"], r["changed_by"]) for r in rows] == [
        ("waiting_documents", "inquiry", "consultant@example.test")
    ]


@pytest.mark.asyncio
async def test_p2_the_actor_does_not_outlive_the_request_on_a_pooled_connection(
    pool, schema_name: str
) -> None:
    practice_id = await make_practice(pool)

    async def keep_session_state(_connection: asyncpg.Connection) -> None:
        return None

    one = await asyncpg.create_pool(
        _dsn(),
        min_size=1,
        max_size=1,
        reset=keep_session_state,
        server_settings={"search_path": schema_name},
    )
    try:
        await asyncio.wait_for(patch(one, practice_id, notes="a note"), 30)
        assert not await one.fetchval("SELECT current_setting('app.actor', true)")
        # Control: the pool really keeps a session-level setting between borrowers.
        await one.fetchval("SELECT set_config('app.actor', 'x', false)")
        assert await one.fetchval("SELECT current_setting('app.actor', true)") == "x"
    finally:
        await one.close()


@pytest.mark.asyncio
async def test_p3_a_patch_of_another_field_writes_no_log_row(pool) -> None:
    practice_id = await make_practice(pool)
    await patch(pool, practice_id, notes="only a note")
    assert await log_rows(pool, practice_id) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("literal", ["unknown", "system"])
async def test_p4_the_placeholder_callers_are_never_stored_through_patch(
    pool, literal: str
) -> None:
    practice_id = await make_practice(
        pool, status="waiting_documents", assigned=literal, created_by=literal
    )
    await patch(pool, practice_id, user={"email": literal, "role": "consultant"}, status="inquiry")
    rows = await log_rows(pool, practice_id)
    assert [(r["new_status"], r["changed_by"]) for r in rows] == [("inquiry", None)]


@pytest.mark.asyncio
async def test_p4_a_caller_with_an_empty_address_writes_a_null_actor_through_delete(pool) -> None:
    practice_id = await make_practice(pool)
    await crm_practices.delete_practice(
        request=None,
        practice_id=practice_id,
        db_pool=pool,
        current_user={"email": "", "role": "admin"},
    )
    rows = await log_rows(pool, practice_id)
    assert [(r["new_status"], r["changed_by"]) for r in rows] == [("cancelled", None)]


@pytest.mark.asyncio
async def test_p5_delete_logs_the_caller_and_one_activity_row(pool) -> None:
    practice_id = await make_practice(pool)
    caller = {"email": "Consultant@Example.Test", "role": "consultant"}
    result = await crm_practices.delete_practice(
        request=None, practice_id=practice_id, db_pool=pool, current_user=caller
    )
    assert result["success"] is True
    rows = await log_rows(pool, practice_id)
    assert [(r["old_status"], r["new_status"], r["changed_by"]) for r in rows] == [
        ("on_process", "cancelled", "consultant@example.test")
    ]
    assert (
        await pool.fetchval(
            "SELECT count(*) FROM activity_log WHERE entity_type='practice' AND entity_id=$1"
            " AND action='deleted'",
            practice_id,
        )
        == 1
    )


@pytest.mark.asyncio
async def test_p6_a_failing_activity_insert_leaves_the_practice_uncancelled(pool) -> None:
    practice_id = await make_practice(pool)
    await pool.execute("ALTER TABLE activity_log RENAME TO activity_log_renamed")
    with pytest.raises(Exception):  # noqa: B017 - whatever the route maps the database error to
        await crm_practices.delete_practice(
            request=None, practice_id=practice_id, db_pool=pool, current_user=STAFF
        )
    assert (
        await pool.fetchval("SELECT status FROM practices WHERE id=$1", practice_id) == "on_process"
    )
    assert await log_rows(pool, practice_id) == []


# --- the history read ----------------------------------------------------------------------------

KEYS = {"from", "to", "at", "by"}


@pytest.mark.asyncio
async def test_p7_the_single_read_lists_the_history_newest_first_with_a_name(pool) -> None:
    practice_id = await make_practice(pool)
    await add_member(
        pool, "blank.name@example.test", active=True, full_name="  ", name="Nina Fallback"
    )
    await add_log(pool, practice_id, "inquiry", "waiting_documents", BASE, STAFF["email"].upper())
    await add_log(
        pool,
        practice_id,
        "waiting_documents",
        "on_process",
        BASE + timedelta(hours=1),
        "blank.name@example.test",
    )
    # Two rows stamped alike: the later row id comes first.
    tie = BASE + timedelta(hours=2)
    await add_log(pool, practice_id, "on_process", "completed", tie, STAFF["email"])
    await add_log(pool, practice_id, "completed", "on_process", tie, OTHER["email"])

    history = (await read(pool, practice_id))["status_history"]

    assert all(set(entry) == KEYS for entry in history)
    assert [(e["from"], e["to"], e["by"]) for e in history] == [
        ("completed", "on_process", "Olive Colleague"),
        ("on_process", "completed", "Sam Consultant"),
        ("waiting_documents", "on_process", "Nina Fallback"),
        ("inquiry", "waiting_documents", "Sam Consultant"),
    ]
    assert history[-1]["at"] == BASE and isinstance(history[-1]["at"], datetime)


@pytest.mark.asyncio
async def test_p8_by_is_null_without_a_matching_member_and_the_active_member_wins(pool) -> None:
    practice_id = await make_practice(pool)
    shared = "shared@example.test"
    # Lowest id first: NULL active, then inactive, then the active one.
    await add_member(pool, shared, active=None, full_name="Null Active", name=None)
    await add_member(pool, shared, active=False, full_name="Inactive Name", name=None)
    await add_member(pool, shared, active=True, full_name="Active Name", name=None)
    # The chosen row has no name at all: `by` stays null though another row has one.
    nameless = "nameless@example.test"
    await add_member(pool, nameless, active=False, full_name="Former Holder", name=None)
    await add_member(pool, nameless, active=True, full_name="", name=" ")
    # Two active rows of one address: the lower id.
    twin = "twin@example.test"
    await add_member(pool, twin, active=True, full_name="Earlier Active", name=None)
    await add_member(pool, twin, active=True, full_name="Later Active", name=None)
    await add_log(pool, practice_id, "a", "b", BASE, None)
    await add_log(pool, practice_id, "b", "c", BASE + timedelta(minutes=1), "stranger@example.test")
    await add_log(pool, practice_id, "c", "d", BASE + timedelta(minutes=2), shared)
    await add_log(pool, practice_id, "d", "e", BASE + timedelta(minutes=3), nameless)
    await add_log(pool, practice_id, "e", "f", BASE + timedelta(minutes=4), twin)

    history = (await read(pool, practice_id))["status_history"]

    assert [e["by"] for e in history] == ["Earlier Active", None, "Active Name", None, None]


@pytest.mark.asyncio
async def test_p9_other_practices_are_not_returned_and_only_the_fifty_newest_are(pool) -> None:
    practice_id = await make_practice(pool)
    other_id = await make_practice(pool)
    await add_log(pool, other_id, "x", "y", BASE + timedelta(days=9), STAFF["email"])
    await pool.execute(
        "INSERT INTO practice_status_log (practice_id, old_status, new_status, changed_at)"
        " SELECT $1, 'a', 'b', $2::timestamptz + n * interval '1 minute' FROM generate_series(1, 53) n",
        practice_id,
        BASE,
    )

    history = (await read(pool, practice_id))["status_history"]

    assert len(history) == 50
    assert history[0]["at"] == BASE + timedelta(minutes=53)
    assert history[-1]["at"] == BASE + timedelta(minutes=4)
    assert {(e["from"], e["to"]) for e in history} == {("a", "b")}


@pytest.mark.asyncio
async def test_p10_no_address_leaves_the_history(pool) -> None:
    practice_id = await make_practice(pool)
    await add_log(pool, practice_id, "a", "b", BASE, STAFF["email"])
    await add_log(pool, practice_id, "b", "c", BASE + timedelta(minutes=1), "stranger@example.test")
    await add_log(pool, practice_id, "c", "d", BASE + timedelta(minutes=2), None)
    history = (await read(pool, practice_id))["status_history"]
    assert len(history) == 3
    assert "@" not in json.dumps(history, default=str)


@pytest.mark.asyncio
async def test_p11_the_patch_answer_ends_with_the_change_it_just_made(pool) -> None:
    practice_id = await make_practice(pool, status="waiting_documents")
    await add_log(pool, practice_id, "inquiry", "waiting_documents", BASE, OTHER["email"])

    answer = await patch(pool, practice_id, status="inquiry")

    first = answer["status_history"][0]
    assert set(first) == KEYS
    assert (first["from"], first["to"], first["by"]) == (
        "waiting_documents",
        "inquiry",
        "Sam Consultant",
    )
    assert len(answer["status_history"]) == 2
    assert "@" not in json.dumps(answer["status_history"], default=str)


class _RecordingConn:
    def __init__(self, conn: asyncpg.Connection, sent: list[str]) -> None:
        self._conn = conn
        self._sent = sent

    def __getattr__(self, name: str) -> Any:
        target = getattr(self._conn, name)
        if name not in {"fetch", "fetchrow", "fetchval", "execute", "executemany"}:
            return target

        def record(query: str, *args: Any, **kwargs: Any) -> Any:
            self._sent.append(query)
            return target(query, *args, **kwargs)

        return record


class _RecordingPool:
    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool
        self.sent: list[str] = []

    @asynccontextmanager
    async def acquire(self):
        async with self._pool.acquire() as conn:
            yield _RecordingConn(conn, self.sent)


@pytest.mark.asyncio
@pytest.mark.parametrize("route", ["get", "patch"])
async def test_p12_a_caller_who_may_not_see_the_practice_never_reaches_the_log(
    pool, route: str
) -> None:
    practice_id = await make_practice(pool, assigned=OTHER["email"], created_by=OTHER["email"])
    await add_log(pool, practice_id, "a", "b", BASE, OTHER["email"])
    recording = _RecordingPool(pool)

    with pytest.raises(HTTPException) as caught:
        if route == "get":
            await read(recording, practice_id, user=STAFF)
        else:
            await patch(recording, practice_id, user=STAFF, notes="nope")

    assert caught.value.status_code == 404
    assert recording.sent, "the recorder saw no statement: the case is empty"
    assert not [sql for sql in recording.sent if "practice_status_log" in sql]


@pytest.mark.asyncio
async def test_p13_the_detail_keeps_nationality_to_creator_client_lead_and_full_viewers(
    pool,
) -> None:
    by_grant = await make_practice(pool)
    by_creator = await make_practice(pool, assigned=CREATOR["email"], created_by=CREATOR["email"])
    by_client_lead = await make_practice(
        pool, assigned=LEAD_EMAIL, created_by=STAFF["email"], lead=LEAD_EMAIL
    )
    hidden = await make_practice(pool, assigned=OTHER["email"], created_by=CREATOR["email"])
    for practice_id in (by_grant, by_creator, by_client_lead, hidden):
        await add_log(pool, practice_id, "a", "b", BASE, OTHER["email"])
    await add_member(pool, CREATOR["email"], active=True, full_name="Cleo Creator", name=None)

    contacts = {
        "client_name": "Synthetic Person",
        "client_email": "p@example.test",
        "client_phone": None,
        "client_lead": LEAD_EMAIL,
    }
    for practice_id, viewer in (
        (by_grant, ADMIN),
        (by_creator, CREATOR),
        (by_client_lead, {"email": LEAD_EMAIL, "role": "consultant"}),
    ):
        seen = await read(pool, practice_id, user=viewer)
        assert seen["client_nationality"] == "Examplandian"
        for field, value in contacts.items():
            assert seen[field] == value
        assert len(seen["status_history"]) == 1

    restricted = await read(pool, hidden, user=OTHER)
    for field, value in contacts.items():
        assert restricted[field] == value
    assert "client_nationality" not in restricted
    assert [e["by"] for e in restricted["status_history"]] == ["Olive Colleague"]

    await pool.execute(
        "CREATE TABLE client_family_members"
        " (id BIGINT PRIMARY KEY, client_id INTEGER, full_name VARCHAR, relationship VARCHAR)"
    )
    listed = await crm_practices.list_practices(db_pool=pool, current_user=OTHER)
    assert [item["id"] for item in listed] == [hidden]
    for field, value in contacts.items():
        assert listed[0][field] == value
    assert "client_nationality" not in listed[0]


# --- cases the final gate of #1117 asked for (its conditions and its surviving mutants) ---------


@pytest.mark.asyncio
async def test_p14_a_patch_by_someone_who_is_neither_assignee_nor_creator_names_the_caller(
    pool,
) -> None:
    practice_id = await make_practice(pool, status="waiting_documents")  # assigned + created: STAFF
    answer = await patch(pool, practice_id, user=ADMIN, status="inquiry")
    rows = await log_rows(pool, practice_id)
    assert [(r["new_status"], r["changed_by"]) for r in rows] == [("inquiry", ADMIN["email"])]
    assert answer["status_history"][0]["by"] == "Ada Admin"


@pytest.mark.asyncio
async def test_p15_a_failing_history_read_fails_the_patch_and_rolls_it_back(pool) -> None:
    practice_id = await make_practice(pool)
    await pool.execute("ALTER TABLE practice_status_log RENAME TO practice_status_log_renamed")
    with pytest.raises(HTTPException) as caught:
        await patch(pool, practice_id, notes="must not be kept")
    assert caught.value.status_code >= 500
    assert await pool.fetchval("SELECT notes FROM practices WHERE id=$1", practice_id) is None


@pytest.mark.asyncio
async def test_p16_a_failing_history_read_fails_the_single_read(pool) -> None:
    practice_id = await make_practice(pool)
    await pool.execute("ALTER TABLE practice_status_log RENAME TO practice_status_log_renamed")
    with pytest.raises(HTTPException) as caught:
        await read(pool, practice_id)
    assert caught.value.status_code >= 500


@pytest.mark.asyncio
async def test_p17_a_member_address_stored_with_spaces_still_gives_the_name(pool) -> None:
    practice_id = await make_practice(pool)
    await add_member(pool, "  Padded@Example.Test ", active=True, full_name="Pat Padded", name=None)
    await add_log(pool, practice_id, "a", "b", BASE, "padded@example.test")
    assert [e["by"] for e in (await read(pool, practice_id))["status_history"]] == ["Pat Padded"]


@pytest.mark.asyncio
async def test_p18_a_restricted_editors_patch_answer_has_no_nationality(pool) -> None:
    # assigned to OTHER, created by someone else, lead someone else: OTHER may edit and
    # receives the client contacts, as in the list, but never the nationality.
    practice_id = await make_practice(pool, assigned=OTHER["email"], created_by=CREATOR["email"])
    answer = await patch(pool, practice_id, user=OTHER, notes="a note")
    assert answer["client_name"] == "Synthetic Person"
    assert answer["client_email"] == "p@example.test"
    assert answer["client_phone"] is None
    assert answer["client_lead"] == LEAD_EMAIL
    assert "client_nationality" not in answer
    assert "status_history" in answer
