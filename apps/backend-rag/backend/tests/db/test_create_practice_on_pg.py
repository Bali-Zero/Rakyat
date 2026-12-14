"""`create_practice_on` (D5b-0): the creation of a practice on a connection the caller owns.

The next slice creates a practice inside its own transaction, so three things must hold on a real
Postgres: a rollback of the caller's transaction leaves nothing of the creation, a commit leaves the
same rows the route leaves, and a refusal does not poison the caller's transaction.

A scratch schema first on the search path (inside the rolled-back test transaction) holds the few
tables the creation touches. The route is called with a pool double that hands out the same
connection, so both paths write into the same schema. The HTTP tests at the end read the tables
the scratch schema does not hold from the public one. Invented names only.
"""

from __future__ import annotations

from contextlib import asynccontextmanager

import asyncpg
import pytest
import pytest_asyncio
from fastapi import BackgroundTasks, FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

from backend.app.core.config import settings
from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.deps import process_access
from backend.app.routers import crm_practice_summary, crm_practices
from backend.app.routers.crm_practices import PracticeCreate, create_practice_on
from backend.services.crm.welcome import welcome_practice_service

SCHEMA = "zz_create_practice_on"
USER = {"email": "staff@example.test", "role": "admin"}
CODE = "zz_example_service"
DDL = """
CREATE TABLE practice_types (
    id serial PRIMARY KEY, code text NOT NULL UNIQUE, name text NOT NULL, category text,
    base_price numeric, is_active boolean NOT NULL DEFAULT true, required_documents jsonb
);
CREATE TABLE clients (
    id serial PRIMARY KEY, full_name varchar NOT NULL, assigned_to varchar,
    last_interaction_date timestamptz, email text, phone text, nationality text,
    deleted_at timestamptz
);
CREATE TABLE client_family_members (id bigserial PRIMARY KEY, client_id integer, full_name text);
CREATE TABLE practices (
    id serial PRIMARY KEY, uuid uuid NOT NULL DEFAULT gen_random_uuid(),
    client_id integer, practice_type_code varchar, title varchar, description text,
    status varchar DEFAULT 'inquiry', priority varchar DEFAULT 'normal',
    quoted_price numeric, final_price numeric, currency varchar DEFAULT 'USD',
    assigned_to varchar, start_date date, expected_completion_date date,
    actual_completion_date date, notes text, metadata jsonb DEFAULT '{}'::jsonb,
    created_at timestamptz DEFAULT CURRENT_TIMESTAMP, created_by varchar,
    updated_at timestamptz DEFAULT CURRENT_TIMESTAMP, updated_by varchar,
    practice_type_id integer, expiry_date date, next_renewal_date date,
    inquiry_date timestamptz DEFAULT now(), completion_date timestamptz,
    actual_price numeric, payment_status varchar DEFAULT 'unpaid',
    paid_amount numeric DEFAULT 0, documents jsonb DEFAULT '[]'::jsonb,
    missing_documents jsonb DEFAULT '[]'::jsonb, custom_fields jsonb DEFAULT '{}'::jsonb,
    internal_notes text, user_profile_id uuid, client_visible boolean DEFAULT true,
    client_summary text, client_notification_sent boolean DEFAULT false,
    family_member_id bigint, discount_amount numeric, discount_reason text,
    source_idempotency_key text
);
CREATE TABLE timeline_events (
    id serial PRIMARY KEY, client_id integer, practice_id integer, event_type text, title text,
    description text, event_date timestamptz, client_visible boolean, color text, created_by text
);
CREATE TABLE practice_required_documents (
    id serial PRIMARY KEY, practice_id integer, document_type text, is_required boolean,
    status text
);
CREATE TABLE activity_log (
    id serial PRIMARY KEY, entity_type text, entity_id integer, action text,
    performed_by text, description text, changes jsonb, performed_at timestamptz DEFAULT now()
);
"""


class PoolDouble:
    """The route acquires a connection from a pool: hand out the test's own connection."""

    def __init__(self, conn: asyncpg.Connection) -> None:
        self.conn = conn

    @asynccontextmanager
    async def acquire(self):
        yield self.conn


async def _world(conn: asyncpg.Connection, monkeypatch: pytest.MonkeyPatch) -> list[int]:
    await conn.execute(f"CREATE SCHEMA {SCHEMA}")
    await conn.execute(f"SET LOCAL search_path TO {SCHEMA}, public")
    await conn.execute(DDL)
    await conn.execute(
        "INSERT INTO practice_types (code, name, category) VALUES ($1, 'Example service', 'misc')",
        CODE,
    )
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "")

    async def no_cache(*_args: object, **_kwargs: object) -> int:
        return 0

    monkeypatch.setattr(crm_practices, "invalidate_cache", no_cache)
    return [
        await conn.fetchval(
            "INSERT INTO clients (full_name, assigned_to) VALUES ($1, 'owner@example.test') "
            "RETURNING id",
            f"Example Client {n}",
        )
        for n in (1, 2)
    ]


def _body(client: int, code: str = CODE) -> PracticeCreate:
    return PracticeCreate(
        client_id=client, practice_type_code=code, status="inquiry", notes="example note"
    )


async def _counts(conn: asyncpg.Connection) -> tuple[int, int, int]:
    return (
        await conn.fetchval("SELECT count(*) FROM practices"),
        await conn.fetchval("SELECT count(*) FROM timeline_events"),
        await conn.fetchval("SELECT count(*) FROM activity_log"),
    )


async def _rows_of(conn: asyncpg.Connection, client: int) -> dict:
    """What a creation leaves for one client, without ids, uuids and clocks."""
    return {
        "practice": [
            tuple(r.values())
            for r in await conn.fetch(
                "SELECT practice_type_code, status, priority, quoted_price, assigned_to, "
                "notes, created_by, client_visible, practice_type_id FROM practices "
                "WHERE client_id = $1 ORDER BY id",
                client,
            )
        ],
        "timeline": [
            tuple(r.values())
            for r in await conn.fetch(
                "SELECT event_type, title, description, client_visible, color, "
                "created_by FROM timeline_events WHERE client_id = $1 ORDER BY id",
                client,
            )
        ],
        "activity": [
            tuple(r.values())
            for r in await conn.fetch(
                "SELECT a.entity_type, a.action, a.performed_by, a.description "
                "FROM activity_log a JOIN practices p ON p.id = a.entity_id "
                "WHERE p.client_id = $1 ORDER BY a.id",
                client,
            )
        ],
        "touched": await conn.fetchval(
            "SELECT last_interaction_date IS NOT NULL FROM clients WHERE id = $1", client
        ),
    }


@pytest.mark.asyncio
async def test_a_rolled_back_outer_transaction_leaves_no_practice_no_timeline_no_activity(
    db_tx, monkeypatch
) -> None:
    client, _ = await _world(db_tx, monkeypatch)
    outer = db_tx.transaction()
    await outer.start()
    created = await create_practice_on(db_tx, _body(client), USER)
    assert created["id"] and created["client_id"] == client
    assert await _counts(db_tx) == (1, 1, 1)
    await outer.rollback()
    assert await _counts(db_tx) == (0, 0, 0)
    assert (
        await db_tx.fetchval("SELECT last_interaction_date FROM clients WHERE id = $1", client)
        is None
    )


@pytest.mark.asyncio
async def test_a_committed_outer_transaction_leaves_the_rows_the_route_leaves(
    db_tx, monkeypatch
) -> None:
    by_route, by_core = await _world(db_tx, monkeypatch)
    answer = await crm_practices.create_practice(
        request=None,
        practice=_body(by_route),
        background_tasks=BackgroundTasks(),
        db_pool=PoolDouble(db_tx),
        current_user=USER,
    )
    outer = db_tx.transaction()
    await outer.start()
    created = await create_practice_on(db_tx, _body(by_core), USER)
    await outer.commit()
    assert answer.id != created["id"]
    route_rows, core_rows = await _rows_of(db_tx, by_route), await _rows_of(db_tx, by_core)
    assert [len(v) for k, v in route_rows.items() if k != "touched"] == [1, 1, 1]
    assert route_rows["touched"] is True

    # Same rows for the same input (the client id is not selected: it is the one thing that differs).
    for key in ("practice", "timeline", "activity"):
        assert route_rows[key] == core_rows[key], key
    assert core_rows["touched"] is True
    assert {k: created[k] for k in ("status", "priority", "notes", "created_by")} == {
        "status": "inquiry",
        "priority": "normal",
        "notes": "example note",
        "created_by": "staff@example.test",
    }
    assert isinstance(created["uuid"], str)


@pytest.mark.asyncio
async def test_a_refusal_inside_it_leaves_the_outer_transaction_usable(db_tx, monkeypatch) -> None:
    client, _ = await _world(db_tx, monkeypatch)
    outer = db_tx.transaction()
    await outer.start()
    with pytest.raises(HTTPException) as unknown:
        await create_practice_on(db_tx, _body(client, code="zz_no_such_service"), USER)
    assert unknown.value.status_code == 404

    # A failure after the insert, inside its own savepoint, takes the insert with it and nothing more.
    async def boom(*_args: object, **_kwargs: object) -> int:
        raise HTTPException(status_code=500, detail="seeding failed")

    monkeypatch.setattr(crm_practices, "_seed_practice_required_documents", boom)
    with pytest.raises(HTTPException) as late:
        await create_practice_on(db_tx, _body(client), USER)
    assert late.value.status_code == 500
    assert await _counts(db_tx) == (0, 0, 0)

    monkeypatch.undo()
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "")
    await db_tx.execute(
        "UPDATE clients SET full_name = 'Written after the refusals' WHERE id = $1", client
    )
    kept = await create_practice_on(db_tx, _body(client), USER)
    await outer.commit()
    assert await _counts(db_tx) == (1, 1, 1)
    assert await db_tx.fetchval("SELECT id FROM practices") == kept["id"]
    assert (
        await db_tx.fetchval("SELECT full_name FROM clients WHERE id = $1", client)
        == "Written after the refusals"
    )


@pytest.mark.asyncio
async def test_the_route_clears_both_caches_and_schedules_the_kickoff_after_the_creation(
    db_tx, monkeypatch
) -> None:
    _, client = await _world(db_tx, monkeypatch)  # client 2: the first practice will be 1
    cleared: list[tuple[str, int]] = []

    async def recording_cache(pattern: str) -> int:
        cleared.append((pattern, await db_tx.fetchval("SELECT count(*) FROM activity_log")))
        return 0

    monkeypatch.setattr(crm_practices, "invalidate_cache", recording_cache)
    pool, background = PoolDouble(db_tx), BackgroundTasks()
    answer = await crm_practices.create_practice(
        request=None,
        practice=_body(client),
        background_tasks=background,
        db_pool=pool,
        current_user=USER,
    )
    # Both caches, after the rows were written (the activity row is the last write of the creation).
    assert cleared == [
        ("zantara:crm_practices_stats:*", 1),
        ("zantara:crm_clients_stats:*", 1),
    ]
    # One kickoff, for the practice that now exists.
    (task,) = background.tasks
    assert task.func.__name__ == "send_practice_kickoff"
    assert answer.id != client  # the two ids must be tellable apart
    assert task.args == (answer.id, client, CODE, pool)
    assert await db_tx.fetchval("SELECT count(*) FROM practices WHERE id = $1", answer.id) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("fields", "role", "status_code"),
    [
        ({"status": "on_process"}, "admin", 409),
        ({"status": "waiting_documents", "practice_type_code": None}, "admin", 400),
    ],
    ids=["status needing a workflow action", "open inquiry in a status that needs a service"],
)
async def test_the_core_refuses_what_the_route_refuses_and_writes_nothing(
    db_tx, monkeypatch, fields: dict, role: str, status_code: int
) -> None:
    client, _ = await _world(db_tx, monkeypatch)
    body = PracticeCreate(client_id=client, **{"practice_type_code": CODE, **fields})
    with pytest.raises(HTTPException) as refused:
        await create_practice_on(db_tx, body, {**USER, "role": role})
    assert refused.value.status_code == status_code
    assert await _counts(db_tx) == (0, 0, 0)


@pytest.mark.asyncio
async def test_the_core_refuses_a_pph_from_someone_who_may_not_set_it(db_tx, monkeypatch) -> None:
    client, _ = await _world(db_tx, monkeypatch)
    body = PracticeCreate(client_id=client, practice_type_code=CODE, status="inquiry", pph=None)
    assert "pph" in body.model_fields_set
    with pytest.raises(HTTPException) as refused:
        await create_practice_on(db_tx, body, {**USER, "role": "consultant"})
    assert refused.value.status_code == 403
    assert await _counts(db_tx) == (0, 0, 0)


@pytest.mark.asyncio
async def test_the_route_refuses_before_it_acquires_a_connection(db_tx, monkeypatch) -> None:
    client, _ = await _world(db_tx, monkeypatch)
    acquired: list[int] = []

    class CountingPool(PoolDouble):
        @asynccontextmanager
        async def acquire(self):
            acquired.append(1)
            yield self.conn

    body = PracticeCreate(client_id=client, practice_type_code=CODE, status="on_process")
    with pytest.raises(HTTPException) as refused:
        await crm_practices.create_practice(
            request=None,
            practice=body,
            background_tasks=BackgroundTasks(),
            db_pool=CountingPool(db_tx),
            current_user=USER,
        )
    assert refused.value.status_code == 409
    assert acquired == []


def test_an_identity_without_an_email_fails_on_the_email_line_before_any_refusal() -> None:
    """The line `current_user.get("email", "").lower()` keeps the failure of an identity whose
    email is None exactly where it always was: an AttributeError, ahead of the refusals."""
    body = PracticeCreate(client_id=7, practice_type_code=CODE, status="on_process")
    with pytest.raises(AttributeError):
        crm_practices._prepare_practice_create(body, {"email": None, "role": "admin"})


@pytest.mark.asyncio
async def test_the_route_fails_the_same_way_and_acquires_no_connection() -> None:
    acquired: list[int] = []

    class CountingPool:
        @asynccontextmanager
        async def acquire(self):
            acquired.append(1)
            yield None

    body = PracticeCreate(client_id=7, practice_type_code=CODE, status="on_process")
    with pytest.raises(AttributeError):
        await crm_practices.create_practice(
            request=None,
            practice=body,
            background_tasks=BackgroundTasks(),
            db_pool=CountingPool(),
            current_user={"email": None, "role": "admin"},
        )
    assert acquired == []


@pytest.mark.asyncio
async def test_inherit_assignee_false_stores_the_assignee_as_given_none_included(
    db_tx, monkeypatch
) -> None:
    client, _ = await _world(
        db_tx, monkeypatch
    )  # the client has an assignee; the creator has an address
    none = await create_practice_on(db_tx, _body(client), USER, inherit_assignee=False)
    assert none["assigned_to"] is None
    body = _body(client)
    body.assigned_to = "chosen@example.test"
    given = await create_practice_on(db_tx, body, USER, inherit_assignee=False)
    assert given["assigned_to"] == "chosen@example.test"


@pytest.mark.asyncio
async def test_the_default_still_inherits_the_clients_assignee(db_tx, monkeypatch) -> None:
    client, _ = await _world(db_tx, monkeypatch)
    inherited = await create_practice_on(db_tx, _body(client), USER)
    assert inherited["assigned_to"] == "owner@example.test"


@pytest.mark.asyncio
@pytest.mark.parametrize("given", [None, "", "   "], ids=["absent", "empty", "blank"])
async def test_no_title_or_a_blank_one_leaves_the_column_null(
    db_tx, monkeypatch, given: str | None
) -> None:
    client, _ = await _world(db_tx, monkeypatch)
    fields = {} if given is None else {"title": given}
    created = await create_practice_on(
        db_tx, PracticeCreate(**{**_body(client).model_dump(), **fields}), USER
    )
    assert created["title"] is None
    assert await db_tx.fetchval("SELECT title FROM practices WHERE id = $1", created["id"]) is None


@pytest.mark.parametrize("title", ["x" * 120, " " + "x" * 120 + " "], ids=["bare", "padded"])
def test_the_length_of_a_title_is_counted_after_the_trim(title: str) -> None:
    assert PracticeCreate(client_id=1, title=title).title == "x" * 120


@pytest.mark.parametrize("title", ["x" * 121, " " + "x" * 121 + " "], ids=["bare", "padded"])
def test_a_title_of_121_characters_after_the_trim_is_refused_by_the_model(title: str) -> None:
    with pytest.raises(ValidationError, match="title must be at most 120 characters"):
        PracticeCreate(client_id=1, title=title)


# The routes over HTTP. The Custom service takes the id the migrations gave `other_custom`, so the
# tables outside the scratch schema (the service cards among them) answer for it as they are.


@pytest_asyncio.fixture
async def http(db_tx, monkeypatch):
    custom_id = await db_tx.fetchval("SELECT id FROM practice_types WHERE code = 'other_custom'")
    await _world(db_tx, monkeypatch)
    await db_tx.execute(
        "INSERT INTO practice_types (id, code, name, category) "
        "VALUES ($1, 'other_custom', 'Custom', 'other')",
        custom_id,
    )

    async def no_op(*_args: object, **_kwargs: object) -> None:
        return None

    monkeypatch.setattr(welcome_practice_service, "send_practice_kickoff", no_op)
    monkeypatch.setattr(process_access, "OWNER_EMAILS", {USER["email"]})
    app = FastAPI()
    app.include_router(crm_practices.router)
    app.include_router(crm_practice_summary.router)
    app.dependency_overrides[get_current_user] = lambda: {**USER, "role": "consultant"}
    app.dependency_overrides[get_database_pool] = lambda: PoolDouble(db_tx)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


async def _post_custom(http: AsyncClient, conn: asyncpg.Connection, title: str):
    client = await conn.fetchval("SELECT min(id) FROM clients")
    body = {"client_id": client, "practice_type_code": "other_custom", "title": title}
    return client, await http.post("/api/crm/practices/", json=body)


@pytest.mark.asyncio
async def test_the_route_stores_a_padded_title_of_120_and_the_detail_route_returns_it(
    db_tx, http
) -> None:
    _, created = await _post_custom(http, db_tx, " " + "x" * 120 + " ")
    assert created.status_code == 200, created.text
    practice_id = created.json()["id"]
    assert (
        await db_tx.fetchval("SELECT title FROM practices WHERE id = $1", practice_id) == "x" * 120
    )
    read = await http.get(f"/api/crm/practices/{practice_id}")
    assert read.status_code == 200, read.text
    assert read.json()["title"] == "x" * 120
    assert read.json()["practice_type_code"] == "other_custom"


@pytest.mark.asyncio
async def test_the_route_answers_422_to_121_characters_after_the_trim_and_writes_nothing(
    db_tx, http
) -> None:
    client, refused = await _post_custom(http, db_tx, " " + "x" * 121 + " ")
    assert refused.status_code == 422, refused.text
    assert refused.json()["detail"][0]["loc"] == ["body", "title"]
    assert await db_tx.fetchval("SELECT count(*) FROM practices WHERE client_id = $1", client) == 0


@pytest.mark.asyncio
async def test_the_summary_route_sends_no_card_facts_for_a_custom_practice(db_tx, http) -> None:
    _, created = await _post_custom(http, db_tx, "Example custom service")
    assert created.status_code == 200, created.text
    practice_id = created.json()["id"]
    read = await http.get(f"/api/crm/practices/{practice_id}/summary")
    assert read.status_code == 200, read.text
    assert read.json()["practice_id"] == practice_id
    assert read.json()["facts"] is None
