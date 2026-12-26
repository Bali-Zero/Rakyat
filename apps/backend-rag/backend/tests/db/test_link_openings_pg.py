"""Opening a linked service with one click (D5b-B) on a real Postgres.

The route ``open_linked_service`` is called as a function, with a pool double that hands out the test's
own connection, in a scratch schema first on the search path inside the rolled-back transaction: the
tables of the opening (practices, clients, cases, subjects, links, decisions, openings) are the test's
own, built from the committed migrations 413, 424, 428, 441, 442 and 443 plus the few columns the
creation core writes. A guard checks that every table the opening touches is in the scratch schema, so
nothing reaches the public tables. The kickoff is never run: only the task that would run it is read.
Invented names and ``example.test`` mailboxes only.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID, uuid4

import asyncpg
import pytest
from fastapi import BackgroundTasks, HTTPException, Response

from backend.app.core.config import settings
from backend.app.routers import crm_practices
from backend.app.routers.crm_practices import LinkOpening
from backend.services.crm.practice_cases import CaseRefused, Viewer
from backend.services.crm.practice_subject_company import SubjectRefused
from backend.services.crm.service_links import leads_to_for_practice
from backend.tests.db.required_slots_ddl import PAPERS_DDL
from backend.tests.db.test_create_practice_on_pg import PoolDouble
from backend.tests.db.test_service_links_pg import M442, M443, group, link, question, type_id
from backend.tests.db.test_situation_write_pg import _build, _build_committed, _forward

SCHEMA = "zz_link_openings"
ME_EMAIL = "me@example.test"
PEER_EMAIL = "peer@example.test"
OTHER_EMAIL = "someone@example.test"
CONSULTANT = "consultant@example.test"
CACHES = ["zantara:crm_practices_stats:*", "zantara:crm_clients_stats:*"]
NOW = datetime(2026, 1, 10, 12, 0, tzinfo=timezone.utc)


def user(email: str, role: str = "team") -> dict:
    return {"id": f"id-{email}", "email": email, "role": role, "full_name": "Fixture"}


ME, PEER, OTHER = user(ME_EMAIL), user(PEER_EMAIL), user(OTHER_EMAIL)
TOUCHED = (
    "practices",
    "practice_types",
    "clients",
    "client_family_members",
    "timeline_events",
    "activity_log",
    "practice_cases",
    "practice_case_members",
    "practice_case_declines",
    "practice_subject_company",
    "companies",
    "client_company_links",
    "team_members",
    "practice_link_decisions",
    "practice_link_openings",
    "practice_situation",
    "situation_questions",
    "service_groups",
    "service_group_members",
    "service_links",
    "service_link_conditions",
    "practice_required_documents",
    "duty_kinds",
)
EXTRA_DDL = """
ALTER TABLE practice_types ADD COLUMN name text, ADD COLUMN category text,
    ADD COLUMN base_price numeric, ADD COLUMN required_documents jsonb;
ALTER TABLE practices ADD COLUMN client_id integer, ADD COLUMN priority varchar DEFAULT 'normal',
    ADD COLUMN quoted_price numeric, ADD COLUMN notes text, ADD COLUMN internal_notes text,
    ADD COLUMN inquiry_date timestamptz, ADD COLUMN uuid uuid DEFAULT gen_random_uuid(),
    ADD COLUMN family_member_id bigint, ADD COLUMN discount_amount numeric,
    ADD COLUMN discount_reason text, ADD COLUMN invoice_company_id integer;
CREATE TABLE clients (
    id serial PRIMARY KEY, full_name varchar NOT NULL, assigned_to varchar,
    last_interaction_date timestamptz
);
CREATE TABLE client_family_members (id bigserial PRIMARY KEY, client_id integer, full_name text);
CREATE TABLE companies (id serial PRIMARY KEY, company_name text);
CREATE TABLE client_company_links (
    id serial PRIMARY KEY, client_id integer NOT NULL REFERENCES clients(id),
    company_id integer NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    role text, status text, end_date date
);
CREATE TABLE timeline_events (
    id serial PRIMARY KEY, client_id integer, practice_id integer, event_type text, title text,
    description text, event_date timestamptz, client_visible boolean, color text, created_by text
);
CREATE TABLE activity_log (
    id serial PRIMARY KEY, entity_type text, entity_id integer, action text,
    performed_by text, description text, changes jsonb, performed_at timestamptz DEFAULT now()
);
CREATE TABLE team_members (email text, role text, department text, active boolean);
-- set_subject asks whether the practice holds a live period (B3-2): only the columns it reads.
CREATE TABLE practice_periods (
    id bigserial PRIMARY KEY, practice_id integer NOT NULL, company_id integer NOT NULL, released_at timestamptz
);
-- The reads ask which period links have a duty (B3-5): empty here, so none has, and the public table is not read.
CREATE TABLE duty_kinds (key varchar(40) PRIMARY KEY, unit text NOT NULL, rule_ids text[] NOT NULL);
"""


async def world(conn, monkeypatch, *, committed: bool = False, schema: str = SCHEMA) -> dict:
    """The scratch schema, one client, one from-group with one type, one target group with two types
    and one listed link (one per case). The caller ``ME`` has the widest view and is creator and
    assignee of the source practice."""
    await (_build_committed if committed else _build)(conn, schema)
    await conn.execute(EXTRA_DDL + PAPERS_DDL)
    for name in (
        "424_practice_cases.sql",
        "428_practice_subject_company.sql",
        M442,
        M443,
        "473_company_document_reuse.sql",
    ):
        await conn.execute(_forward(name))
    found = await conn.fetchval(
        "SELECT count(*) FROM pg_tables WHERE schemaname = $1 AND tablename = ANY($2::text[])",
        schema,
        list(TOUCHED),
    )
    assert found == len(TOUCHED), "a table of the opening is missing from the scratch schema"
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "")
    monkeypatch.setenv("PROCESS_VIEW_GRANTS_JSON", json.dumps({ME_EMAIL: "all"}))
    cleared: list[str] = []

    async def recording_cache(pattern: str) -> int:
        cleared.append(pattern)
        return 0

    monkeypatch.setattr(crm_practices, "invalidate_cache", recording_cache)
    await conn.execute(
        "INSERT INTO team_members VALUES ($1, 'team', 'setup', true), ($2, 'team', 'setup', true)",
        ME_EMAIL,
        PEER_EMAIL,
    )
    source_type = await type_id(conn, "zz_from_type", name="From type")
    to_a = await type_id(conn, "zz_to_a", name="Target A")
    to_b = await type_id(conn, "zz_to_b", name="Target B")
    await conn.execute(
        "UPDATE practice_types SET base_price = 150, category = 'misc' WHERE id = $1", to_a
    )
    await group(conn, "zz_from", source_type)
    await group(conn, "zz_to", to_a, to_b)
    client = await conn.fetchval(
        "INSERT INTO clients (full_name, assigned_to) VALUES ('Example Client', $1) RETURNING id",
        CONSULTANT,
    )
    w = {
        "source_type": source_type,
        "to_a": to_a,
        "to_b": to_b,
        "link": await link(conn, "zz_from", "zz_to"),
        "client": client,
        "cleared": cleared,
    }
    w["source"] = await practice(conn, w)
    return w


async def practice(
    conn,
    w: dict,
    *,
    type_of: int | None = None,
    status: str = "in_progress",
    created_by: str | None = ME_EMAIL,
    assigned_to: str | None = ME_EMAIL,
    client: int | None = None,
) -> int:
    return await conn.fetchval(
        "INSERT INTO practices (client_id, practice_type_id, status, created_by, assigned_to) "
        "VALUES ($1, $2, $3, $4, $5) RETURNING id",
        client or w["client"],
        type_of or w["source_type"],
        status,
        created_by,
        assigned_to,
    )


async def another(conn, w: dict, tag: str, **kwargs) -> int:
    """A second link from the same from-group, to a group of its own that holds target A."""
    await group(conn, f"zz_to_{tag}", w["to_a"])
    return await link(conn, "zz_from", f"zz_to_{tag}", **kwargs)


async def case_of(conn, *practice_ids: int) -> int:
    case_id = await conn.fetchval(
        "INSERT INTO practice_cases (title, created_by) VALUES ('Example case', $1) RETURNING id",
        ME_EMAIL,
    )
    for practice_id in practice_ids:
        await conn.execute(
            "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, $3)",
            case_id,
            practice_id,
            ME_EMAIL,
        )
    return case_id


async def seed_opening(
    conn,
    w: dict,
    source: int,
    *,
    opened_status: str = "inquiry",
    opened_assigned_to: str | None = ME_EMAIL,
    at: datetime | None = None,
    request_id: UUID | None = None,
    link_id: int | None = None,
    type_of: int | None = None,
) -> tuple[int, UUID]:
    """An opening written directly: the practice it opened and the row that records it."""
    opened = await practice(
        conn,
        w,
        type_of=type_of or w["to_a"],
        status=opened_status,
        assigned_to=opened_assigned_to,
    )
    request = request_id or uuid4()
    await conn.execute(
        "INSERT INTO practice_link_openings "
        "(practice_id, link_id, request_id, opened_practice_id, opened_by, opened_at) "
        "VALUES ($1, $2, $3, $4, $5, $6)",
        source,
        link_id or w["link"],
        request,
        opened,
        ME_EMAIL,
        at or NOW,
    )
    return opened, request


async def subject_of(conn, w: dict, source: int, *, linked: bool = True) -> int:
    company = await conn.fetchval(
        "INSERT INTO companies (company_name) VALUES ('Example Company') RETURNING id"
    )
    await conn.execute(
        "INSERT INTO client_company_links (client_id, company_id, role, status, end_date) "
        "VALUES ($1, $2, 'owner', 'active', $3)",
        w["client"],
        company,
        None if linked else NOW.date(),
    )
    await conn.execute(
        "INSERT INTO practice_subject_company (practice_id, company_id, set_by) VALUES ($1, $2, $3)",
        source,
        company,
        ME_EMAIL,
    )
    return company


async def footprint(conn) -> tuple:
    counts = [
        await conn.fetchval(f"SELECT count(*) FROM {table}")
        for table in (
            "practices",
            "timeline_events",
            "activity_log",
            "practice_link_openings",
            "practice_case_members",
            "practice_cases",
            "practice_subject_company",
            "practice_link_decisions",
        )
    ]
    return (*counts, await conn.fetchval("SELECT count(last_interaction_date) FROM clients"))


async def open_(
    conn,
    w: dict,
    practice_id: int | None = None,
    link_id: int | None = None,
    *,
    type_of: int | None = None,
    request_id: UUID | None = None,
    who: dict = ME,
    acknowledged: bool = False,
    notify: bool = False,
    tasks: BackgroundTasks | None = None,
    pool: object | None = None,
) -> tuple[int, dict]:
    response = Response()
    answer = await crm_practices.open_linked_service(
        response=response,
        background_tasks=tasks if tasks is not None else BackgroundTasks(),
        practice_id=practice_id or w["source"],
        link_id=link_id or w["link"],
        payload=LinkOpening(
            practice_type_id=type_of or w["to_a"],
            request_id=request_id or uuid4(),
            acknowledged=acknowledged,
            notify_client=notify,
        ),
        current_user=who,
        session_user=who,
        db_pool=pool or PoolDouble(conn),
    )
    return response.status_code, answer


async def refusal(conn, w: dict, *args, **kwargs) -> tuple[int, dict | str]:
    """The status and the detail of a refused click; nothing was written."""
    before = await footprint(conn)
    with pytest.raises(HTTPException) as caught:
        await open_(conn, w, *args, **kwargs)
    assert await footprint(conn) == before
    return caught.value.status_code, caught.value.detail


async def code_of(conn, w: dict, *args, **kwargs) -> str:
    status, detail = await refusal(conn, w, *args, **kwargs)
    assert status == 409 and set(detail) == {"code", "message"}, (status, detail)
    return detail["code"]


def everyone() -> Viewer:
    return Viewer(owners=None, can_change=lambda _created, _assigned: True)


async def opened_of(conn, source: int, viewer: Viewer | None = None, link_id: int | None = None):
    read = await leads_to_for_practice(conn, source, viewer=viewer or everyone())
    return [item for item in read["links"] if link_id is None or item["id"] == link_id][0]["opened"]


# ------------------------------------------------------------------ one click, one practice


@pytest.mark.asyncio
async def test_the_first_click_creates_one_practice_with_the_creations_defaults(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    request = uuid4()
    tasks = BackgroundTasks()
    status, answer = await open_(db_tx, w, request_id=request, tasks=tasks)
    new_id = answer["practice_id"]
    assert status == 201
    assert answer == {"practice_id": new_id, "already": False, "case": "none", "subject": "none"}
    new = await db_tx.fetchrow("SELECT * FROM practices WHERE id = $1", new_id)
    assert (new["client_id"], new["practice_type_id"], new["status"], new["priority"]) == (
        w["client"],
        w["to_a"],
        "inquiry",
        "normal",
    )
    assert (new["assigned_to"], new["created_by"], new["quoted_price"]) == (
        ME_EMAIL,
        ME_EMAIL,
        Decimal("150"),
    )
    row = await db_tx.fetchrow("SELECT * FROM practice_link_openings")
    assert (row["practice_id"], row["link_id"], row["request_id"], row["opened_practice_id"]) == (
        w["source"],
        w["link"],
        request,
        new_id,
    )
    assert (row["acknowledged_early"], row["notify_requested"], row["opened_by"]) == (
        False,
        False,
        ME_EMAIL,
    )
    assert (
        await db_tx.fetchval("SELECT count(*) FROM timeline_events WHERE practice_id = $1", new_id)
        == 1
    )
    assert (
        await db_tx.fetchval(
            "SELECT count(*) FROM activity_log WHERE entity_type = 'practice' AND entity_id = $1",
            new_id,
        )
        == 1
    )
    assert w["cleared"] == CACHES
    assert tasks.tasks == []


@pytest.mark.asyncio
async def test_the_type_the_person_picks_is_the_type_of_the_practice_created(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    tasks = BackgroundTasks()
    _, answer = await open_(db_tx, w, type_of=w["to_b"], notify=True, tasks=tasks)
    assert (
        await db_tx.fetchval(
            "SELECT practice_type_id FROM practices WHERE id = $1", answer["practice_id"]
        )
        == w["to_b"]
    )
    assert tasks.tasks[0].args[2] == "zz_to_b"
    (shown,) = await opened_of(db_tx, w["source"])
    assert (shown["code"], shown["name"]) == ("zz_to_b", "Target B")


@pytest.mark.asyncio
async def test_nothing_is_copied_from_the_source_but_the_client_and_the_assignee(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    member = await db_tx.fetchval(
        "INSERT INTO client_family_members (client_id, full_name) VALUES ($1, 'Example Member') "
        "RETURNING id",
        w["client"],
    )
    company = await db_tx.fetchval(
        "INSERT INTO companies (company_name) VALUES ('Invoice Company') RETURNING id"
    )
    await db_tx.execute(
        "UPDATE practices SET notes = 'source note', internal_notes = 'source internal', "
        "quoted_price = 999, discount_amount = 5, discount_reason = 'source reason', "
        "family_member_id = $2, invoice_company_id = $3, priority = 'urgent', "
        "assigned_to = $4 WHERE id = $1",
        w["source"],
        member,
        company,
        PEER_EMAIL,
    )
    _, answer = await open_(db_tx, w)
    new = await db_tx.fetchrow("SELECT * FROM practices WHERE id = $1", answer["practice_id"])
    assert new["assigned_to"] == PEER_EMAIL and new["client_id"] == w["client"]
    assert (new["notes"], new["internal_notes"], new["discount_amount"]) == (None, None, None)
    assert (new["discount_reason"], new["family_member_id"], new["invoice_company_id"]) == (
        None,
        None,
        None,
    )
    assert (new["quoted_price"], new["priority"], new["created_by"]) == (
        Decimal("150"),
        "normal",
        ME_EMAIL,
    )


@pytest.mark.asyncio
async def test_without_an_assignee_the_creation_falls_back_to_the_consultant_then_the_creator(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    await db_tx.execute("UPDATE practices SET assigned_to = NULL WHERE id = $1", w["source"])
    _, answer = await open_(db_tx, w)
    assert (
        await db_tx.fetchval(
            "SELECT assigned_to FROM practices WHERE id = $1", answer["practice_id"]
        )
        == CONSULTANT
    )
    await db_tx.execute("UPDATE clients SET assigned_to = NULL WHERE id = $1", w["client"])
    other = await practice(db_tx, w, assigned_to=None)
    _, answer = await open_(db_tx, w, other)
    assert (
        await db_tx.fetchval(
            "SELECT assigned_to FROM practices WHERE id = $1", answer["practice_id"]
        )
        == ME_EMAIL
    )


@pytest.mark.asyncio
async def test_notify_client_schedules_the_kickoff_for_a_created_practice_and_only_then(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    quiet, loud = BackgroundTasks(), BackgroundTasks()
    await open_(db_tx, w, tasks=quiet)
    assert quiet.tasks == []
    request = uuid4()
    other = await practice(db_tx, w)
    _, answer = await open_(db_tx, w, other, request_id=request, notify=True, tasks=loud)
    (task,) = loud.tasks
    assert task.func.__name__ == "send_practice_kickoff"
    assert task.args[:3] == (answer["practice_id"], w["client"], "zz_to_a")
    assert (
        await db_tx.fetchval(
            "SELECT notify_requested FROM practice_link_openings WHERE request_id = $1", request
        )
        is True
    )
    again = BackgroundTasks()
    status, replay = await open_(db_tx, w, other, request_id=request, notify=True, tasks=again)
    assert status == 200 and replay["already"] is True and again.tasks == []


# ------------------------------------------------------------------ replay


@pytest.mark.asyncio
async def test_a_second_request_with_the_same_id_answers_the_same_practice_and_writes_nothing(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    request = uuid4()
    _, first = await open_(db_tx, w, request_id=request)
    before, cleared = await footprint(db_tx), list(w["cleared"])
    tasks = BackgroundTasks()
    status, second = await open_(db_tx, w, request_id=request, notify=True, tasks=tasks)
    assert status == 200
    assert second == {
        "practice_id": first["practice_id"],
        "already": True,
        "case": "none",
        "subject": "none",
    }
    assert await footprint(db_tx) == before
    assert w["cleared"] == cleared and tasks.tasks == []


@pytest.mark.asyncio
async def test_a_replay_survives_a_cancelled_practice_and_a_switched_off_link(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    request = uuid4()
    _, first = await open_(db_tx, w, request_id=request)
    await db_tx.execute(
        "UPDATE practices SET status = 'cancelled' WHERE id = $1", first["practice_id"]
    )
    await db_tx.execute("UPDATE service_links SET active = false WHERE id = $1", w["link"])
    status, second = await open_(db_tx, w, request_id=request)
    assert status == 200 and second["practice_id"] == first["practice_id"] and second["already"]
    await db_tx.execute("UPDATE practices SET status = 'cancelled' WHERE id = $1", w["source"])
    status, third = await open_(db_tx, w, request_id=request)
    assert status == 200 and third["practice_id"] == first["practice_id"]


@pytest.mark.asyncio
async def test_the_same_request_id_for_another_link_or_another_source_is_refused(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    request = uuid4()
    await open_(db_tx, w, request_id=request)
    await group(db_tx, "zz_to2", await type_id(db_tx, "zz_to2_type", name="Target Two"))
    second_link = await link(db_tx, "zz_from", "zz_to2")
    assert await code_of(db_tx, w, link_id=second_link, request_id=request) == "request_id_reused"
    other = await practice(db_tx, w)
    assert await code_of(db_tx, w, other, request_id=request) == "request_id_reused"
    assert await db_tx.fetchval("SELECT count(*) FROM practice_link_openings") == 1


@pytest.mark.asyncio
async def test_a_replay_of_a_practice_the_caller_cannot_see_is_refused_without_an_identifier(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    mine = await practice(db_tx, w, assigned_to=PEER_EMAIL)
    hidden, hidden_request = await seed_opening(db_tx, w, mine, opened_assigned_to=OTHER_EMAIL)
    visible, visible_request = await seed_opening(
        db_tx, w, await practice(db_tx, w, assigned_to=PEER_EMAIL), opened_assigned_to=PEER_EMAIL
    )
    source_of_visible = await db_tx.fetchval(
        "SELECT practice_id FROM practice_link_openings WHERE request_id = $1", visible_request
    )
    status, detail = await refusal(db_tx, w, mine, request_id=hidden_request, who=PEER)
    assert (status, detail["code"]) == (409, "link_already_opened")
    assert str(hidden) not in json.dumps(detail)
    status, answer = await open_(db_tx, w, source_of_visible, request_id=visible_request, who=PEER)
    assert status == 200 and answer["practice_id"] == visible


# ------------------------------------------------------------------ the refusals


@pytest.mark.asyncio
async def test_each_refusal_has_its_code_and_writes_nothing(db_tx, monkeypatch) -> None:
    w = await world(db_tx, monkeypatch)
    for state in ("cancelled", "canceled"):
        closed = await practice(db_tx, w, status=state)
        assert await code_of(db_tx, w, closed) == "practice_closed", state

    outsider_group_type = await type_id(db_tx, "zz_elsewhere_type", name="Elsewhere")
    await group(db_tx, "zz_elsewhere", outsider_group_type)
    elsewhere = await practice(db_tx, w, type_of=outsider_group_type)
    assert await code_of(db_tx, w, elsewhere) == "link_not_available"
    assert await code_of(db_tx, w, link_id=2_000_000_000) == "link_not_available"
    off = await another(db_tx, w, "off", active=False)
    assert await code_of(db_tx, w, link_id=off) == "link_not_available"
    await question(db_tx, "zz_off", 1, active=False)
    hidden_by_question = await another(db_tx, w, "q", conditions=(("zz_off", ["yes"]),))
    assert await code_of(db_tx, w, link_id=hidden_by_question) == "link_not_available"
    await group(db_tx, "zz_empty", await type_id(db_tx, "zz_empty_type", name="Gone", active=False))
    to_empty = await link(db_tx, "zz_from", "zz_empty")
    assert await code_of(db_tx, w, link_id=to_empty) == "link_not_available"

    assert await code_of(db_tx, w, type_of=outsider_group_type) == "type_not_in_group"
    assert await code_of(db_tx, w, type_of=2_000_000_000) == "type_not_in_group"
    await db_tx.execute("UPDATE practice_types SET is_active = false WHERE id = $1", w["to_b"])
    assert await code_of(db_tx, w, type_of=w["to_b"]) == "type_not_in_group"

    await db_tx.execute(
        "UPDATE service_links SET earliest = 'after the permit' WHERE id = $1", w["link"]
    )
    assert await code_of(db_tx, w) == "acknowledgement_required"
    assert await db_tx.fetchval("SELECT count(*) FROM practice_link_openings") == 0


@pytest.mark.asyncio
async def test_a_link_that_says_no_is_refused_and_one_that_says_unknown_may_be_opened(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    await question(db_tx, "zz_q", 1)
    conditional = await another(db_tx, w, "cond", conditions=(("zz_q", ["yes"]),))
    status, answer = await open_(db_tx, w, link_id=conditional)
    assert status == 201 and answer["already"] is False  # unknown: waits for an answer
    other = await practice(db_tx, w)
    await db_tx.execute(
        "INSERT INTO practice_situation (practice_id, key, value, source) "
        "VALUES ($1, 'zz_q', 'no', 'confirmed')",
        other,
    )
    assert await code_of(db_tx, w, other, conditional) == "link_does_not_apply"
    await db_tx.execute("UPDATE practice_situation SET value = 'yes' WHERE practice_id = $1", other)
    status, _ = await open_(db_tx, w, other, conditional)
    assert status == 201


@pytest.mark.asyncio
async def test_the_refusals_come_in_the_stated_order(db_tx, monkeypatch) -> None:
    w = await world(db_tx, monkeypatch)
    await question(db_tx, "zz_q", 1)
    conditional = await another(db_tx, w, "cond", conditions=(("zz_q", ["yes"]),))
    await db_tx.execute("UPDATE service_links SET earliest = 'later' WHERE id = $1", conditional)
    stranger = await type_id(db_tx, "zz_stranger_type", name="Stranger")
    closed = await practice(db_tx, w, status="cancelled")
    await db_tx.execute(
        "INSERT INTO practice_situation (practice_id, key, value, source) "
        "VALUES ($1, 'zz_q', 'no', 'confirmed')",
        closed,
    )
    # closed beats an unlisted link, a link that says no, a wrong type and a missing acknowledgement
    assert await code_of(db_tx, w, closed, 2_000_000_000, type_of=stranger) == "practice_closed"
    assert await code_of(db_tx, w, closed, conditional, type_of=stranger) == "practice_closed"
    # not listed beats everything after it
    open_one = await practice(db_tx, w)
    assert (
        await code_of(db_tx, w, open_one, 2_000_000_000, type_of=stranger) == "link_not_available"
    )
    await db_tx.execute(
        "INSERT INTO practice_situation (practice_id, key, value, source) "
        "VALUES ($1, 'zz_q', 'no', 'confirmed')",
        open_one,
    )
    # says no beats a wrong type and a missing acknowledgement
    assert await code_of(db_tx, w, open_one, conditional, type_of=stranger) == "link_does_not_apply"
    # a wrong type beats a missing acknowledgement
    await db_tx.execute("UPDATE service_links SET earliest = 'later' WHERE id = $1", w["link"])
    assert await code_of(db_tx, w, open_one, w["link"], type_of=stranger) == "type_not_in_group"
    assert await code_of(db_tx, w, open_one, w["link"]) == "acknowledgement_required"
    # an acknowledgement that is there lets the opening go on to the one-per-case rule
    first, _ = await seed_opening(db_tx, w, open_one)
    # and the acknowledgement is asked before the one-per-case rule answers
    assert await code_of(db_tx, w, open_one, w["link"]) == "acknowledgement_required"
    status, answer = await open_(db_tx, w, open_one, w["link"], acknowledged=True)
    assert status == 200 and answer["practice_id"] == first


@pytest.mark.asyncio
async def test_an_acknowledged_early_opening_is_recorded_and_the_flag_is_false_without_a_text(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    await open_(db_tx, w)
    await db_tx.execute(
        "UPDATE service_links SET earliest = 'after the permit' WHERE id = $1", w["link"]
    )
    other = await practice(db_tx, w)
    await open_(db_tx, w, other, acknowledged=True)
    flags = [
        r["acknowledged_early"]
        for r in await db_tx.fetch(
            "SELECT acknowledged_early FROM practice_link_openings ORDER BY id"
        )
    ]
    assert flags == [False, True]


# ------------------------------------------------------------------ one per case


@pytest.mark.asyncio
async def test_one_per_case_from_one_practice_and_a_practice_outside_the_case_opens_its_own(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    _, first = await open_(db_tx, w)
    before = await footprint(db_tx)
    status, second = await open_(db_tx, w)
    assert status == 200 and second["practice_id"] == first["practice_id"] and second["already"]
    assert await footprint(db_tx) == before
    stranger = await practice(db_tx, w)  # same type, same client, in no case with the source
    status, third = await open_(db_tx, w, stranger)
    assert status == 201 and third["practice_id"] != first["practice_id"]


@pytest.mark.asyncio
async def test_one_per_case_from_two_practices_of_one_case(db_tx, monkeypatch) -> None:
    w = await world(db_tx, monkeypatch)
    second_source = await practice(db_tx, w)
    case_id = await case_of(db_tx, w["source"], second_source)
    _, first = await open_(db_tx, w, second_source)
    before = await footprint(db_tx)
    status, again = await open_(db_tx, w, w["source"])
    assert status == 200 and again["practice_id"] == first["practice_id"]
    assert again["case"] == "joined"  # the practice it answers is in the source's case today
    assert await footprint(db_tx) == before
    assert (
        await db_tx.fetchval(
            "SELECT count(*) FROM practice_case_members WHERE case_id = $1", case_id
        )
        == 3
    )


@pytest.mark.asyncio
async def test_the_oldest_counting_opening_is_the_one_answered(db_tx, monkeypatch) -> None:
    w = await world(db_tx, monkeypatch)
    newer, _ = await seed_opening(db_tx, w, w["source"], at=NOW)
    older, _ = await seed_opening(db_tx, w, w["source"], at=NOW - timedelta(days=2))
    tied, _ = await seed_opening(db_tx, w, w["source"], at=NOW - timedelta(days=2))
    status, answer = await open_(db_tx, w)
    assert status == 200 and answer["practice_id"] == older
    await db_tx.execute("UPDATE practices SET status = 'cancelled' WHERE id = $1", older)
    _, answer = await open_(db_tx, w)
    assert answer["practice_id"] == tied
    assert newer not in (older, tied)


@pytest.mark.asyncio
async def test_a_cancelled_opened_practice_frees_the_link_and_a_completed_one_does_not(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    for spelling in ("cancelled", "canceled"):
        _, first = await open_(db_tx, w)
        await db_tx.execute(
            "UPDATE practices SET status = $2 WHERE id = $1", first["practice_id"], spelling
        )
        assert await opened_of(db_tx, w["source"]) == []
        assert (
            await db_tx.fetchval(
                "SELECT count(*) FROM practice_link_openings WHERE opened_practice_id = $1",
                first["practice_id"],
            )
            == 1
        )
    status, fresh = await open_(db_tx, w)
    assert status == 201
    await db_tx.execute(
        "UPDATE practices SET status = 'completed' WHERE id = $1", fresh["practice_id"]
    )
    status, kept = await open_(db_tx, w)
    assert status == 200 and kept["practice_id"] == fresh["practice_id"]
    assert [e["practice_id"] for e in await opened_of(db_tx, w["source"])] == [fresh["practice_id"]]


@pytest.mark.asyncio
async def test_an_opening_the_caller_cannot_see_still_counts_and_is_link_already_opened(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    mine = await practice(db_tx, w, assigned_to=PEER_EMAIL)
    hidden, _ = await seed_opening(db_tx, w, mine, opened_assigned_to=OTHER_EMAIL)
    status, detail = await refusal(db_tx, w, mine, who=PEER)
    assert (status, detail["code"]) == (409, "link_already_opened")
    assert str(hidden) not in json.dumps(detail)
    # an older opening whose opened practice is visible but whose source is hidden: it is the
    # oldest that counts, the caller may not see it, so the answer is still the refusal
    other = await practice(db_tx, w, assigned_to=OTHER_EMAIL)
    await case_of(db_tx, mine, other)
    await seed_opening(db_tx, w, other, opened_assigned_to=PEER_EMAIL, at=NOW - timedelta(days=9))
    status, detail = await refusal(db_tx, w, mine, who=PEER)
    assert (status, detail["code"]) == (409, "link_already_opened")


@pytest.mark.asyncio
async def test_one_per_person_and_one_per_period_get_no_rule_beyond_the_replay(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    await db_tx.execute("UPDATE service_links SET one_per = 'person' WHERE id = $1", w["link"])
    _, first = await open_(db_tx, w)
    status, second = await open_(db_tx, w)
    assert status == 201 and second["practice_id"] != first["practice_id"]
    await db_tx.execute(
        "UPDATE service_links SET one_per = 'period', period = 'year' WHERE id = $1", w["link"]
    )
    status, third = await open_(db_tx, w)
    assert status == 201 and third["practice_id"] not in (
        first["practice_id"],
        second["practice_id"],
    )
    assert await db_tx.fetchval("SELECT count(*) FROM practice_link_openings") == 3


# ------------------------------------------------------------------ the case, the subject, the decision


@pytest.mark.asyncio
async def test_a_completed_source_whose_case_has_no_open_member_opens_outside_the_case(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    sibling = await practice(db_tx, w, status="completed")
    case_id = await case_of(db_tx, w["source"], sibling)
    await db_tx.execute("UPDATE practices SET status = 'completed' WHERE id = $1", w["source"])
    request = uuid4()
    status, answer = await open_(db_tx, w, request_id=request)
    assert status == 201 and answer["case"] == "none"
    assert (
        await db_tx.fetchval(
            "SELECT count(*) FROM practice_case_members WHERE practice_id = $1",
            answer["practice_id"],
        )
        == 0
    )
    members = {
        r["practice_id"]
        for r in await db_tx.fetch(
            "SELECT practice_id FROM practice_case_members WHERE case_id = $1", case_id
        )
    }
    assert members == {w["source"], sibling}
    assert await db_tx.fetchval("SELECT count(*) FROM practice_link_openings") == 1
    status, replay = await open_(db_tx, w, request_id=request)
    assert status == 200 and replay["practice_id"] == answer["practice_id"]
    status, again = await open_(db_tx, w)
    assert status == 200 and again["practice_id"] == answer["practice_id"]


@pytest.mark.asyncio
async def test_a_completed_source_whose_case_still_has_an_open_member_joins_it(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    sibling = await practice(db_tx, w)
    case_id = await case_of(db_tx, w["source"], sibling)
    await db_tx.execute("UPDATE practices SET status = 'completed' WHERE id = $1", w["source"])
    status, answer = await open_(db_tx, w)
    assert status == 201 and answer["case"] == "joined"
    assert (
        await db_tx.fetchval(
            "SELECT count(*) FROM practice_case_members WHERE case_id = $1 AND practice_id = $2",
            case_id,
            answer["practice_id"],
        )
        == 1
    )


@pytest.mark.asyncio
async def test_the_new_practice_joins_the_sources_case_and_no_case_is_made_otherwise(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    _, alone = await open_(db_tx, w)
    assert alone["case"] == "none"
    assert await db_tx.fetchval("SELECT count(*) FROM practice_cases") == 0
    sibling = await practice(db_tx, w)
    case_id = await case_of(db_tx, sibling)
    member = await practice(db_tx, w)
    await db_tx.execute(
        "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, 'x')",
        case_id,
        member,
    )
    status, answer = await open_(db_tx, w, member)
    assert status == 201 and answer["case"] == "joined"
    members = {
        r["practice_id"]
        for r in await db_tx.fetch(
            "SELECT practice_id FROM practice_case_members WHERE case_id = $1", case_id
        )
    }
    assert members == {sibling, member, answer["practice_id"]}
    assert await db_tx.fetchval("SELECT count(*) FROM practice_cases") == 1


@pytest.mark.asyncio
async def test_the_subject_company_is_carried_when_it_is_still_linked_and_not_otherwise(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    company = await subject_of(db_tx, w, w["source"])
    status, answer = await open_(db_tx, w)
    assert status == 201 and answer["subject"] == "carried"
    assert (
        await db_tx.fetchval(
            "SELECT company_id FROM practice_subject_company WHERE practice_id = $1",
            answer["practice_id"],
        )
        == company
    )
    again = await open_(db_tx, w)
    assert again[1]["subject"] == "carried"  # the replay-like answer says it has one today
    await db_tx.execute("UPDATE client_company_links SET end_date = current_date")
    other = await practice(db_tx, w)
    await db_tx.execute(
        "INSERT INTO practice_subject_company (practice_id, company_id, set_by) VALUES ($1, $2, 'x')",
        other,
        company,
    )
    status, no_subject = await open_(db_tx, w, other)
    assert status == 201 and no_subject["subject"] == "none"
    assert (
        await db_tx.fetchval(
            "SELECT count(*) FROM practice_subject_company WHERE practice_id = $1",
            no_subject["practice_id"],
        )
        == 0
    )
    plain = await practice(db_tx, w)
    status, none = await open_(db_tx, w, plain)
    assert status == 201 and none["subject"] == "none"


@pytest.mark.asyncio
async def test_an_opening_takes_back_the_decision_on_that_source_and_link_only(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    other_link = await another(db_tx, w, "other")
    sibling = await practice(db_tx, w)
    for practice_id, link_id in (
        (w["source"], w["link"]),
        (w["source"], other_link),
        (sibling, w["link"]),
    ):
        await db_tx.execute(
            "INSERT INTO practice_link_decisions (practice_id, link_id, state, decided_by) "
            "VALUES ($1, $2, 'later', 'x')",
            practice_id,
            link_id,
        )
    await open_(db_tx, w)
    left = {
        (r["practice_id"], r["link_id"])
        for r in await db_tx.fetch("SELECT practice_id, link_id FROM practice_link_decisions")
    }
    assert left == {(w["source"], other_link), (sibling, w["link"])}


# ------------------------------------------------------------------ all or nothing


@pytest.mark.asyncio
@pytest.mark.parametrize("failing", ["creation", "case", "subject", "insert"])
async def test_a_failure_of_a_later_step_leaves_no_practice_no_row_no_timeline_no_activity(
    db_tx, monkeypatch, failing: str
) -> None:
    w = await world(db_tx, monkeypatch)
    await case_of(db_tx, w["source"])
    await subject_of(db_tx, w, w["source"])
    request = uuid4()
    expected: tuple[int, str]
    if failing == "creation":

        async def boom(*_a: object, **_k: object) -> int:
            raise HTTPException(status_code=500, detail="seeding failed")

        monkeypatch.setattr(crm_practices, "_seed_practice_required_documents", boom)
        expected = (500, "seeding failed")
    elif failing == "case":

        async def refused_case(*_a: object, **_k: object) -> None:
            raise CaseRefused("already_in_a_case", "This practice is already in a case.")

        monkeypatch.setattr(crm_practices, "join_case", refused_case)
        expected = (409, "already_in_a_case")
    elif failing == "subject":

        async def refused_subject(*_a: object, **_k: object) -> None:
            raise SubjectRefused("company_not_linked", "Not linked.")

        monkeypatch.setattr(crm_practices, "set_subject", refused_subject)
        expected = (409, "company_not_linked")
    else:
        await seed_opening(db_tx, w, await practice(db_tx, w), request_id=request)

        async def no_replay(*_a: object, **_k: object) -> None:
            return None

        monkeypatch.setattr(crm_practices, "replay_of", no_replay)
        expected = (409, "request_id_reused")
    status, detail = await refusal(db_tx, w, request_id=request)
    assert (status, detail if isinstance(detail, str) else detail["code"]) == expected
    assert w["cleared"] == []


# ------------------------------------------------------------------ access


@pytest.mark.asyncio
async def test_access_is_the_access_of_the_case_writes(db_tx, monkeypatch) -> None:
    w = await world(db_tx, monkeypatch)
    # creator who is not the assignee, assignee who is not the creator, and a person who is neither
    monkeypatch.setenv(
        "PROCESS_VIEW_GRANTS_JSON",
        json.dumps({ME_EMAIL: "all", PEER_EMAIL: "all", OTHER_EMAIL: "all"}),
    )
    await db_tx.execute("INSERT INTO team_members VALUES ($1, 'team', 'setup', true)", OTHER_EMAIL)
    by_creator = await practice(db_tx, w, created_by=PEER_EMAIL, assigned_to=OTHER_EMAIL)
    by_assignee = await practice(db_tx, w, created_by=OTHER_EMAIL, assigned_to=PEER_EMAIL)
    neither = await practice(db_tx, w, created_by=OTHER_EMAIL, assigned_to=OTHER_EMAIL)
    assert (await open_(db_tx, w, by_creator, who=PEER))[0] == 201
    assert (await open_(db_tx, w, by_assignee, who=PEER))[0] == 201
    before = await footprint(db_tx)
    status, detail = await refusal(db_tx, w, neither, who=PEER)
    assert status == 403 and "permission" in detail
    assert await footprint(db_tx) == before


@pytest.mark.asyncio
async def test_a_practice_the_caller_cannot_see_and_one_that_does_not_exist_are_404(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    hidden = await practice(db_tx, w, created_by=PEER_EMAIL, assigned_to=OTHER_EMAIL)
    assert await refusal(db_tx, w, hidden, who=PEER) == (404, "Practice not found")
    assert await refusal(db_tx, w, 2_000_000_000) == (404, "Practice not found")


# ------------------------------------------------------------------ the read


@pytest.mark.asyncio
async def test_the_read_lists_what_was_opened_in_order_with_the_type_of_each(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    assert await opened_of(db_tx, w["source"]) == []
    later, _ = await seed_opening(db_tx, w, w["source"], at=NOW, type_of=w["to_b"])
    first, _ = await seed_opening(db_tx, w, w["source"], at=NOW - timedelta(days=1))
    tied, _ = await seed_opening(db_tx, w, w["source"], at=NOW - timedelta(days=1))
    shown = await opened_of(db_tx, w["source"])
    assert [e["practice_id"] for e in shown] == [first, tied, later]
    assert shown[0] == {
        "practice_id": first,
        "from_practice_id": w["source"],
        "code": "zz_to_a",
        "name": "Target A",
        "status": "inquiry",
        "opened_at": (NOW - timedelta(days=1)).isoformat(),
    }
    assert (shown[2]["code"], shown[2]["name"]) == ("zz_to_b", "Target B")
    other_link = await another(db_tx, w, "other")
    assert await opened_of(db_tx, w["source"], link_id=other_link) == []


@pytest.mark.asyncio
async def test_the_read_follows_the_case_for_a_one_per_case_link_only(db_tx, monkeypatch) -> None:
    w = await world(db_tx, monkeypatch)
    sibling = await practice(db_tx, w)
    outsider = await practice(db_tx, w)
    await case_of(db_tx, w["source"], sibling)
    from_sibling, _ = await seed_opening(db_tx, w, sibling)
    await seed_opening(db_tx, w, outsider)
    own, _ = await seed_opening(db_tx, w, w["source"], at=NOW + timedelta(days=1))
    shown = await opened_of(db_tx, w["source"])
    assert [(e["practice_id"], e["from_practice_id"]) for e in shown] == [
        (from_sibling, sibling),
        (own, w["source"]),
    ]
    await db_tx.execute("UPDATE service_links SET one_per = 'person' WHERE id = $1", w["link"])
    assert [e["practice_id"] for e in await opened_of(db_tx, w["source"])] == [own]


@pytest.mark.asyncio
async def test_the_read_hides_what_the_viewer_cannot_see_and_shows_nothing_without_a_viewer(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    mine = await practice(db_tx, w, assigned_to=PEER_EMAIL)
    elsewhere = await practice(db_tx, w, assigned_to=OTHER_EMAIL)
    await case_of(db_tx, mine, elsewhere)
    visible, _ = await seed_opening(db_tx, w, mine, opened_assigned_to=PEER_EMAIL)
    await seed_opening(db_tx, w, mine, opened_assigned_to=OTHER_EMAIL)  # opened practice hidden
    await seed_opening(db_tx, w, elsewhere, opened_assigned_to=PEER_EMAIL)  # source hidden
    peer = Viewer(owners=[PEER_EMAIL], can_change=lambda _c, _a: True)
    assert [e["practice_id"] for e in await opened_of(db_tx, mine, peer)] == [visible]
    assert len(await opened_of(db_tx, mine, everyone())) == 3
    bare = await leads_to_for_practice(db_tx, mine)
    assert [item["opened"] for item in bare["links"]] == [[]]


@pytest.mark.asyncio
async def test_the_routes_of_the_read_carry_the_same_openings_as_the_service(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    _, answer = await open_(db_tx, w)
    pool = PoolDouble(db_tx)
    read = await crm_practices.get_practice_leads_to(
        practice_id=w["source"], session_user=ME, current_user=ME, db_pool=pool
    )
    assert [e["practice_id"] for e in read["links"][0]["opened"]] == [answer["practice_id"]]
    put = await crm_practices.put_practice_link_decision(
        practice_id=w["source"],
        link_id=w["link"],
        payload=crm_practices.LinkDecision(state="later"),
        current_user=ME,
        session_user=ME,
        db_pool=pool,
    )
    assert [e["practice_id"] for e in put["links"][0]["opened"]] == [answer["practice_id"]]
    gone = await crm_practices.delete_practice_link_decision(
        practice_id=w["source"], link_id=w["link"], current_user=ME, session_user=ME, db_pool=pool
    )
    assert [e["practice_id"] for e in gone["links"][0]["opened"]] == [answer["practice_id"]]


@pytest.mark.asyncio
async def test_an_error_out_of_the_route_names_only_the_exception_type(
    db_tx, monkeypatch, caplog
) -> None:
    w = await world(db_tx, monkeypatch)

    row_text = "private value about a person"  # not in the raise: the log quotes that line

    async def explode(*_a: object, **_k: object) -> None:
        raise asyncpg.DataError(row_text)

    monkeypatch.setattr(crm_practices, "create_practice_on", explode)
    with pytest.raises(HTTPException):
        await open_(db_tx, w)
    assert row_text not in caplog.text and "DataError" in caplog.text


@pytest.mark.asyncio
async def test_opened_at_is_the_iso_format_of_the_stored_time(db_tx, monkeypatch) -> None:
    w = await world(db_tx, monkeypatch)
    await open_(db_tx, w)
    row = await db_tx.fetchrow("SELECT opened_at FROM practice_link_openings")
    (shown,) = await opened_of(db_tx, w["source"])
    assert shown["opened_at"] == row["opened_at"].isoformat()


@pytest.mark.asyncio
async def test_a_cache_that_raises_after_the_commit_still_answers_201_with_the_rows_in_place(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)

    async def broken(_pattern: str) -> int:
        raise ConnectionError("cache host down")

    monkeypatch.setattr(crm_practices, "invalidate_cache", broken)
    tasks = BackgroundTasks()
    status, answer = await open_(db_tx, w, notify=True, tasks=tasks)
    assert status == 201 and answer["already"] is False
    assert (
        await db_tx.fetchval(
            "SELECT count(*) FROM practice_link_openings WHERE opened_practice_id = $1",
            answer["practice_id"],
        )
        == 1
    )
    assert (
        await db_tx.fetchval("SELECT count(*) FROM practices WHERE id = $1", answer["practice_id"])
        == 1
    )
    (task,) = tasks.tasks  # the kickoff is still scheduled
    assert task.args[0] == answer["practice_id"]


@pytest.mark.asyncio
async def test_acknowledged_true_on_a_link_without_a_timing_text_is_not_an_early_opening(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    await open_(db_tx, w, acknowledged=True)
    assert await db_tx.fetchval("SELECT acknowledged_early FROM practice_link_openings") is False
    await db_tx.execute(
        "UPDATE service_links SET earliest = 'after the permit' WHERE id = $1", w["link"]
    )
    other = await practice(db_tx, w)
    await open_(db_tx, w, other, acknowledged=True)
    flags = [
        r["acknowledged_early"]
        for r in await db_tx.fetch(
            "SELECT acknowledged_early FROM practice_link_openings ORDER BY id"
        )
    ]
    assert flags == [False, True]


@pytest.mark.asyncio
async def test_a_source_without_a_client_is_refused_before_every_later_refusal_and_writes_nothing(
    db_tx, monkeypatch
) -> None:
    w = await world(db_tx, monkeypatch)
    await db_tx.execute("UPDATE practices SET client_id = NULL WHERE id = $1", w["source"])
    assert await code_of(db_tx, w) == "practice_without_client"
    # it comes before the refusals of step 5: closed, unlisted link, wrong type
    stranger = await type_id(db_tx, "zz_stranger_type", name="Stranger")
    assert await code_of(db_tx, w, link_id=2_000_000_000, type_of=stranger) == (
        "practice_without_client"
    )
    await db_tx.execute("UPDATE practices SET status = 'cancelled' WHERE id = $1", w["source"])
    assert await code_of(db_tx, w) == "practice_without_client"


@pytest.mark.asyncio
async def test_a_completed_practice_opens_once_and_replays(db_tx, monkeypatch) -> None:
    w = await world(db_tx, monkeypatch)
    await db_tx.execute("UPDATE practices SET status = 'completed' WHERE id = $1", w["source"])
    request = uuid4()
    status, first = await open_(db_tx, w, request_id=request)
    assert status == 201
    status, replay = await open_(db_tx, w, request_id=request)
    assert status == 200 and replay["practice_id"] == first["practice_id"]
    status, again = await open_(db_tx, w)
    assert status == 200 and again["practice_id"] == first["practice_id"]
    assert await db_tx.fetchval("SELECT count(*) FROM practice_link_openings") == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("cell", ["hidden-owner", "other-client"])
async def test_completed_source_with_unusable_open_member_opens_outside(db_tx, monkeypatch, cell):
    w = await world(db_tx, monkeypatch)
    if cell == "hidden-owner":
        # The caller sees only their own practices and the open member is someone else's.
        sibling = await practice(db_tx, w, assigned_to=OTHER_EMAIL)
        monkeypatch.setenv("PROCESS_VIEW_GRANTS_JSON", "{}")
    else:
        # The caller sees every practice; the open member is another client's.
        other = await db_tx.fetchval(
            "INSERT INTO clients (full_name) VALUES ('Zz other client') RETURNING id"
        )
        sibling = await practice(db_tx, w, client=other)
    case_id = await case_of(db_tx, w["source"], sibling)
    await db_tx.execute("UPDATE practices SET status = 'completed' WHERE id = $1", w["source"])
    assert (
        await db_tx.fetchval(
            "SELECT m.case_id FROM practice_case_members m "
            "JOIN practices p ON p.id = m.practice_id "
            "WHERE p.id = $1 AND p.status = 'in_progress'",
            sibling,
        )
        == case_id
    )
    before_case = [tuple(r) for r in await db_tx.fetch("SELECT * FROM practice_cases ORDER BY id")]
    before_members = [
        tuple(r)
        for r in await db_tx.fetch("SELECT * FROM practice_case_members ORDER BY practice_id")
    ]
    request_id = uuid4()
    status, result = await open_(db_tx, w, request_id=request_id)
    assert status == 201 and result["case"] == "none"
    assert (
        await db_tx.fetchval(
            "SELECT count(*) FROM practice_case_members WHERE practice_id = $1",
            result["practice_id"],
        )
        == 0
    )
    assert [
        tuple(r) for r in await db_tx.fetch("SELECT * FROM practice_cases ORDER BY id")
    ] == before_case
    assert [
        tuple(r)
        for r in await db_tx.fetch("SELECT * FROM practice_case_members ORDER BY practice_id")
    ] == before_members
    status, replay = await open_(db_tx, w, request_id=request_id)
    assert (
        status == 200
        and replay["practice_id"] == result["practice_id"]
        and replay["case"] == "none"
    )


@pytest.mark.asyncio
async def test_outside_opening_carries_subject_preserves_declines_and_counts_from_siblings(
    db_tx, monkeypatch
):
    w = await world(db_tx, monkeypatch)
    completed = await practice(db_tx, w, status="completed")
    cancelled = await practice(db_tx, w, status="cancelled")
    await case_of(db_tx, w["source"], completed, cancelled)
    await db_tx.execute("UPDATE practices SET status = 'completed' WHERE id = $1", w["source"])
    company_id = await db_tx.fetchval(
        "INSERT INTO companies (company_name) VALUES ('Zz company') RETURNING id"
    )
    await db_tx.execute(
        "INSERT INTO client_company_links (client_id, company_id, role, status) VALUES ($1, $2, 'owner', 'active')",
        w["client"],
        company_id,
    )
    await db_tx.execute(
        "INSERT INTO practice_subject_company (practice_id, company_id, set_by) VALUES ($1, $2, $3)",
        w["source"],
        company_id,
        ME_EMAIL,
    )
    await db_tx.execute(
        "INSERT INTO practice_case_declines (practice_id, declined_by) VALUES ($1, $2)",
        w["source"],
        ME_EMAIL,
    )
    declines = [
        tuple(r)
        for r in await db_tx.fetch("SELECT * FROM practice_case_declines ORDER BY practice_id")
    ]
    status, result = await open_(db_tx, w)
    assert status == 201 and result["case"] == "none" and result["subject"] == "carried"
    assert (
        await db_tx.fetchval(
            "SELECT company_id FROM practice_subject_company WHERE practice_id = $1",
            result["practice_id"],
        )
        == company_id
    )
    assert [
        tuple(r)
        for r in await db_tx.fetch("SELECT * FROM practice_case_declines ORDER BY practice_id")
    ] == declines
    status, sibling = await open_(db_tx, w, completed)
    assert (
        status == 200
        and sibling["already"]
        and sibling["practice_id"] == result["practice_id"]
        and sibling["case"] == "none"
    )
    assert await code_of(db_tx, w, cancelled) == "practice_closed"
    assert await db_tx.fetchval("SELECT count(*) FROM practice_link_openings") == 1
