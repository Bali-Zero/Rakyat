"""The case of a practice (D3a) on a real Postgres: migration 424 executed in a scratch schema first on
the search path, inside the rolled-back transaction, and the service that reads and writes it.

The practices, their types and the family members are scratch tables with only the columns the service
reads. Nothing here touches the public tables. A refusal is proved three ways: it is the one code, it
issued no write statement at all (a spy on the connection, so a rollback cannot hide a write), and the
full rows of the three tables are the same afterwards. Invented names only.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import asyncpg
import pytest

from backend.services.crm.practice_cases import (
    CaseRefused,
    Viewer,
    case_of_practice,
    create_case,
    decline_case,
    join_case,
    leave_case,
)

MIGRATION = (
    Path(__file__).resolve().parents[2] / "db" / "migrations_v2" / "424_practice_cases.sql"
).read_text(encoding="utf-8")
FORWARD = MIGRATION.split("-- === ROLLBACK ===")[0]
SCHEMA = "zz_cases_service"
ME = "me@example.test"
PEER = "peer@example.test"
STRANGER = "stranger@example.test"
DDL = """
CREATE TABLE practice_types (id serial PRIMARY KEY, name text);
CREATE TABLE client_family_members (id serial PRIMARY KEY, full_name text);
CREATE TABLE practices (
    id serial PRIMARY KEY,
    client_id integer,
    status varchar(50) NOT NULL DEFAULT 'in_progress',
    practice_type_id integer REFERENCES practice_types(id),
    family_member_id integer REFERENCES client_family_members(id),
    created_by varchar(255),
    assigned_to varchar(255)
);
"""
WRITE = re.compile(r"^\s*(insert|update|delete)\b", re.IGNORECASE)


class Spy:
    """The connection, recording every statement that writes and every locking statement."""

    def __init__(self, conn: asyncpg.Connection) -> None:
        self._conn = conn
        self.writes: list[str] = []
        self.locks: list[tuple[str, tuple]] = []

    def __getattr__(self, name: str) -> Any:
        return getattr(self._conn, name)

    def _note(self, sql: str, args: tuple) -> None:
        if WRITE.match(sql):
            self.writes.append(sql)
        if "FOR UPDATE" in sql:
            self.locks.append((sql, args))

    async def execute(self, sql: str, *args: Any) -> Any:
        self._note(sql, args)
        return await self._conn.execute(sql, *args)

    async def fetch(self, sql: str, *args: Any) -> Any:
        self._note(sql, args)
        return await self._conn.fetch(sql, *args)

    async def fetchrow(self, sql: str, *args: Any) -> Any:
        self._note(sql, args)
        return await self._conn.fetchrow(sql, *args)

    async def fetchval(self, sql: str, *args: Any) -> Any:
        self._note(sql, args)
        return await self._conn.fetchval(sql, *args)


def _viewer(owners: list[str] | None = (ME,), changes: tuple[str, ...] = (ME,)) -> Viewer:
    mine = {e.lower() for e in changes}

    def can_change(created_by: str | None, assigned_to: str | None) -> bool:
        return (created_by or "").lower() in mine or (assigned_to or "").lower() in mine

    return Viewer(owners=None if owners is None else list(owners), can_change=can_change)


async def _world(conn: asyncpg.Connection) -> None:
    await conn.execute(f"CREATE SCHEMA {SCHEMA}")
    await conn.execute(f"SET LOCAL search_path TO {SCHEMA}, public")
    await conn.execute(DDL)
    await conn.execute(FORWARD)
    await conn.execute("INSERT INTO practice_types (name) VALUES ('Example permit')")
    await conn.execute("INSERT INTO client_family_members (full_name) VALUES ('Example Relative')")


async def _p(
    conn: asyncpg.Connection,
    client: int = 1,
    *,
    status: str = "in_progress",
    assigned: str | None = ME,
    created: str | None = PEER,
    family: int | None = None,
) -> int:
    return await conn.fetchval(
        "INSERT INTO practices (client_id, status, practice_type_id, family_member_id, "
        "created_by, assigned_to) VALUES ($1, $2, 1, $3, $4, $5) RETURNING id",
        client,
        status,
        family,
        created,
        assigned,
    )


async def _snapshot(conn: asyncpg.Connection) -> list[list[tuple]]:
    return [
        [tuple(r.values()) for r in await conn.fetch(f"SELECT * FROM {table} ORDER BY 1, 2")]
        for table in ("practice_cases", "practice_case_members", "practice_case_declines")
    ]


async def _refusal(conn: asyncpg.Connection, call, *args: Any) -> str:
    """The code of the refusal; a refusal issues no write statement and leaves the rows as they were."""
    before = await _snapshot(conn)
    spy = Spy(conn)
    with pytest.raises(CaseRefused) as info:
        await call(spy, *args)
    assert spy.writes == []
    assert await _snapshot(conn) == before
    return info.value.code


async def _make(conn, practice: int, others: list[int], viewer: Viewer | None = None) -> dict:
    return await create_case(conn, practice, "Example case", others, ME, viewer or _viewer())


def _ids(read: dict) -> list[int]:
    return [m["practice_id"] for m in read["case"]["members"]]


# ------------------------------------------------------------------ the read


@pytest.mark.asyncio
async def test_a_practice_alone_has_no_case_and_nothing_to_propose(db_tx) -> None:
    await _world(db_tx)
    alone = await _p(db_tx)
    await _p(db_tx, client=2)
    assert await case_of_practice(db_tx, alone, _viewer()) == {"case": None, "proposal": None}
    assert await case_of_practice(db_tx, alone + 1000, _viewer()) is None


@pytest.mark.asyncio
async def test_another_open_practice_of_the_client_is_proposed_with_its_family_name(db_tx) -> None:
    await _world(db_tx)
    this, other, relative = await _p(db_tx), await _p(db_tx), await _p(db_tx, family=1)
    read = await case_of_practice(db_tx, this, _viewer())
    assert read["case"] is None
    assert read["proposal"] == {
        "declined": False,
        "cases": [],
        "candidates": [
            {
                "practice_id": other,
                "practice_type_name": "Example permit",
                "status": "in_progress",
                "for": None,
            },
            {
                "practice_id": relative,
                "practice_type_name": "Example permit",
                "status": "in_progress",
                "for": "Example Relative",
            },
        ],
    }


@pytest.mark.asyncio
async def test_candidates_leave_out_closed_other_client_grouped_invisible_and_unchangeable(
    db_tx,
) -> None:
    await _world(db_tx)
    this = await _p(db_tx)
    good = await _p(db_tx)
    await _p(db_tx, status="completed")
    await _p(db_tx, status="Cancelled")
    await _p(db_tx, status=" canceled ")
    await _p(db_tx, client=2)
    grouped_with = await _p(db_tx)
    grouped = await _p(db_tx)
    case = await db_tx.fetchval(
        "INSERT INTO practice_cases (title, created_by) VALUES ('Existing', $1) RETURNING id", ME
    )
    for member in (grouped_with, grouped):
        await db_tx.execute(
            "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, $3)",
            case,
            member,
            ME,
        )
    await _p(db_tx, assigned=STRANGER, created=STRANGER)
    scoped = await case_of_practice(db_tx, this, _viewer())
    assert [c["practice_id"] for c in scoped["proposal"]["candidates"]] == [good]

    # Visible to a viewer that sees everything, but not changeable by this one.
    unchangeable = await _p(db_tx, assigned=STRANGER, created=STRANGER)
    wide = await case_of_practice(db_tx, this, _viewer(owners=None))
    assert unchangeable not in [c["practice_id"] for c in wide["proposal"]["candidates"]]
    assert [c["practice_id"] for c in wide["proposal"]["candidates"]] == [good]
    assert [c["id"] for c in wide["proposal"]["cases"]] == [case]


@pytest.mark.asyncio
async def test_a_case_of_the_client_with_an_open_member_is_offered_to_join(db_tx) -> None:
    await _world(db_tx)
    this, first, second = await _p(db_tx), await _p(db_tx), await _p(db_tx, status="completed")
    await _p(db_tx, client=2)
    seeded = await db_tx.fetchval(
        "INSERT INTO practice_cases (title, created_by) VALUES ('Existing', $1) RETURNING id", ME
    )
    for member in (first, second):
        await db_tx.execute(
            "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, $3)",
            seeded,
            member,
            ME,
        )
    read = await case_of_practice(db_tx, this, _viewer())
    assert read["proposal"]["cases"] == [{"id": seeded, "title": "Existing", "total": 2}]
    assert read["proposal"]["candidates"] == []


@pytest.mark.asyncio
async def test_a_decline_is_reported_and_keeps_the_proposal_quiet(db_tx) -> None:
    await _world(db_tx)
    this, other = await _p(db_tx), await _p(db_tx)
    assert await decline_case(db_tx, this, ME) == {"declined": True}
    read = await case_of_practice(db_tx, this, _viewer())
    assert read["proposal"]["declined"] is True
    assert [c["practice_id"] for c in read["proposal"]["candidates"]] == [other]
    # The decline of one practice silences nobody else.
    assert (await case_of_practice(db_tx, other, _viewer()))["proposal"]["declined"] is False
    # Declined with nothing left to propose: no proposal at all.
    lone = await _p(db_tx, client=9)
    await decline_case(db_tx, lone, ME)
    assert await case_of_practice(db_tx, lone, _viewer()) == {"case": None, "proposal": None}


@pytest.mark.asyncio
async def test_a_closed_practice_gets_no_proposal(db_tx) -> None:
    await _world(db_tx)
    done = await _p(db_tx, status="completed")
    await _p(db_tx)
    assert await case_of_practice(db_tx, done, _viewer()) == {"case": None, "proposal": None}


@pytest.mark.asyncio
async def test_done_and_total_count_a_completed_member_and_leave_a_cancelled_one_out(db_tx) -> None:
    await _world(db_tx)
    this, finished, dropped, relative = (
        await _p(db_tx),
        await _p(db_tx, status="completed"),
        await _p(db_tx, status="canceled"),
        await _p(db_tx, family=1),
    )
    case = await db_tx.fetchval(
        "INSERT INTO practice_cases (title, created_by) VALUES ('Existing', $1) RETURNING id", ME
    )
    for member in (relative, dropped, this, finished):
        await db_tx.execute(
            "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, $3)",
            case,
            member,
            ME,
        )
    read = await case_of_practice(db_tx, this, _viewer())
    assert read["proposal"] is None
    assert (read["case"]["id"], read["case"]["title"]) == (case, "Existing")
    assert (read["case"]["done"], read["case"]["total"]) == (1, 3)
    assert [
        (m["practice_id"], m["state"], m["is_this"], m["for"]) for m in read["case"]["members"]
    ] == [
        (this, "open", True, None),
        (finished, "done", False, None),
        (dropped, "cancelled", False, None),
        (relative, "open", False, "Example Relative"),
    ]
    assert _ids(read) == sorted(_ids(read))
    assert read["case"]["members"][1]["status"] == "completed"


@pytest.mark.asyncio
async def test_a_member_the_viewer_cannot_see_is_neither_listed_nor_counted(db_tx) -> None:
    await _world(db_tx)
    this = await _p(db_tx)
    hidden = await _p(db_tx, assigned=STRANGER, created=STRANGER)
    hidden_done = await _p(db_tx, assigned=STRANGER, created=STRANGER, status="completed")
    case = await db_tx.fetchval(
        "INSERT INTO practice_cases (title, created_by) VALUES ('Existing', $1) RETURNING id", ME
    )
    for member in (this, hidden, hidden_done):
        await db_tx.execute(
            "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, $3)",
            case,
            member,
            ME,
        )
    narrow = await case_of_practice(db_tx, this, _viewer())
    assert _ids(narrow) == [this]
    assert (narrow["case"]["done"], narrow["case"]["total"]) == (0, 1)
    wide = await case_of_practice(db_tx, this, _viewer(owners=None))
    assert _ids(wide) == [this, hidden, hidden_done]
    assert (wide["case"]["done"], wide["case"]["total"]) == (1, 3)


# ------------------------------------------------------------------ create


@pytest.mark.asyncio
async def test_create_makes_the_case_of_the_practice_and_the_others_and_clears_their_declines(
    db_tx,
) -> None:
    await _world(db_tx)
    this, second, third = await _p(db_tx), await _p(db_tx), await _p(db_tx)
    outside = await _p(db_tx)
    for practice in (this, second):
        await decline_case(db_tx, practice, ME)
    await decline_case(db_tx, outside, ME)
    read = await create_case(db_tx, this, "  Family move  ", [third, second], PEER, _viewer())
    assert read["proposal"] is None
    assert (read["case"]["title"], read["case"]["done"], read["case"]["total"]) == (
        "Family move",
        0,
        3,
    )
    assert _ids(read) == sorted([this, second, third])
    stored = await db_tx.fetch("SELECT practice_id, added_by FROM practice_case_members ORDER BY 1")
    assert [(r["practice_id"], r["added_by"]) for r in stored] == [
        (this, PEER),
        (second, PEER),
        (third, PEER),
    ]
    assert await db_tx.fetchval("SELECT created_by FROM practice_cases") == PEER
    left = await db_tx.fetch("SELECT practice_id FROM practice_case_declines")
    assert [r["practice_id"] for r in left] == [outside]


@pytest.mark.asyncio
async def test_create_locks_the_practices_in_ascending_id_order(db_tx) -> None:
    await _world(db_tx)
    first, second, third = await _p(db_tx), await _p(db_tx), await _p(db_tx)
    spy = Spy(db_tx)
    await create_case(spy, third, "Example case", [first, second], ME, _viewer())
    (sql, args), *rest = spy.locks
    assert args == ([first, second, third],)
    assert "ORDER BY p.id" in sql and sql.index("ORDER BY") < sql.index("FOR UPDATE")
    assert [a for _s, a in rest] == []


@pytest.mark.asyncio
async def test_each_rule_on_the_others_is_the_same_single_refusal_and_writes_nothing(db_tx) -> None:
    await _world(db_tx)
    this = await _p(db_tx)
    good = await _p(db_tx)
    other_client = await _p(db_tx, client=2)
    closed = await _p(db_tx, status="completed")
    invisible = await _p(db_tx, assigned=STRANGER, created=STRANGER)
    # Not visible to the caller, yet one he created: only the visibility rule can refuse it.
    invisible_but_changeable = await _p(db_tx, assigned=STRANGER, created=ME)
    grouped = await _p(db_tx)
    mate = await _p(db_tx)
    await _make(db_tx, mate, [grouped])
    cases = {
        "missing": [good, 999_999],
        "invisible": [good, invisible],
        "invisible but changeable": [good, invisible_but_changeable],
        "other client": [good, other_client],
        "closed": [good, closed],
        "already grouped": [good, grouped],
        "itself": [good, this],
        "twice": [good, good],
        "none": [],
        "twenty one": [good, *range(2_000_000, 2_000_020)],
    }
    for name, others in cases.items():
        assert await _refusal(db_tx, create_case, this, "Example case", others, ME, _viewer()) == (
            "not_available"
        ), name
    # A practice that is visible but that the caller may not change is the same refusal.
    wide = _viewer(owners=None)
    assert (
        await _refusal(db_tx, create_case, this, "Example case", [good, invisible], ME, wide)
        == "not_available"
    )
    # No client on the practice: nothing to match.
    nobody = await db_tx.fetchval(
        "INSERT INTO practices (client_id, assigned_to) VALUES (NULL, $1) RETURNING id", ME
    )
    assert await _refusal(db_tx, create_case, nobody, "Example case", [good], ME, _viewer()) == (
        "not_available"
    )


@pytest.mark.asyncio
async def test_the_practice_itself_must_exist_be_open_and_be_in_no_case(db_tx) -> None:
    await _world(db_tx)
    good, closed = await _p(db_tx), await _p(db_tx, status="completed")
    mate, grouped = await _p(db_tx), await _p(db_tx)
    await _make(db_tx, mate, [grouped])
    assert await _refusal(db_tx, create_case, 999_999, "T", [good], ME, _viewer()) == (
        "practice_not_found"
    )
    assert await _refusal(db_tx, create_case, closed, "T", [good], ME, _viewer()) == (
        "practice_closed"
    )
    assert await _refusal(db_tx, create_case, grouped, "T", [good], ME, _viewer()) == (
        "already_in_a_case"
    )


# ------------------------------------------------------------------ join


@pytest.mark.asyncio
async def test_join_puts_the_practice_in_the_case_and_clears_its_decline(db_tx) -> None:
    await _world(db_tx)
    first, second, joiner = await _p(db_tx), await _p(db_tx), await _p(db_tx)
    made = await _make(db_tx, first, [second])
    case = made["case"]["id"]
    await decline_case(db_tx, joiner, ME)
    read = await join_case(db_tx, joiner, case, PEER, _viewer())
    assert _ids(read) == [first, second, joiner]
    assert read["case"]["total"] == 3 and read["proposal"] is None
    assert (
        await db_tx.fetchval(
            "SELECT added_by FROM practice_case_members WHERE practice_id = $1", joiner
        )
        == PEER
    )
    assert await db_tx.fetchval("SELECT count(*) FROM practice_case_declines") == 0


@pytest.mark.asyncio
async def test_join_is_refused_for_a_case_that_is_not_available(db_tx) -> None:
    await _world(db_tx)
    first, second, joiner = await _p(db_tx), await _p(db_tx), await _p(db_tx)
    made = await _make(db_tx, first, [second])
    other_first, other_second = await _p(db_tx, client=2), await _p(db_tx, client=2)
    foreign = (await _make(db_tx, other_first, [other_second]))["case"]["id"]
    closed_first, closed_second = (
        await _p(db_tx, status="completed"),
        await _p(db_tx, status="canceled"),
    )
    closed_case = await db_tx.fetchval(
        "INSERT INTO practice_cases (title, created_by) VALUES ('Closed', $1) RETURNING id", ME
    )
    for member in (closed_first, closed_second):
        await db_tx.execute(
            "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, $3)",
            closed_case,
            member,
            ME,
        )
    hidden_open = await _p(db_tx, assigned=STRANGER, created=STRANGER)
    hidden_case = await db_tx.fetchval(
        "INSERT INTO practice_cases (title, created_by) VALUES ('Hidden', $1) RETURNING id", ME
    )
    await db_tx.execute(
        "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, $3)",
        hidden_case,
        hidden_open,
        ME,
    )
    for case in (999_999, foreign, closed_case, hidden_case):
        assert await _refusal(db_tx, join_case, joiner, case, ME, _viewer()) == (
            "case_not_available"
        ), case
    # The same case is available to a viewer that sees its open member.
    assert (await join_case(db_tx, joiner, made["case"]["id"], ME, _viewer()))["case"]["total"] == 3


@pytest.mark.asyncio
async def test_join_refuses_a_closed_missing_or_grouped_practice_first(db_tx) -> None:
    await _world(db_tx)
    first, second, grouped = await _p(db_tx), await _p(db_tx), await _p(db_tx)
    case = (await _make(db_tx, first, [second]))["case"]["id"]
    closed = await _p(db_tx, status="canceled")
    assert await _refusal(db_tx, join_case, 999_999, case, ME, _viewer()) == "practice_not_found"
    assert await _refusal(db_tx, join_case, closed, case, ME, _viewer()) == "practice_closed"
    assert await _refusal(db_tx, join_case, first, case, ME, _viewer()) == "already_in_a_case"
    assert grouped not in _ids(await case_of_practice(db_tx, first, _viewer()))


# ------------------------------------------------------------------ leave and decline


@pytest.mark.asyncio
async def test_leave_keeps_the_case_until_its_last_member_and_moves_nobody_else(db_tx) -> None:
    await _world(db_tx)
    first, second, third = await _p(db_tx), await _p(db_tx), await _p(db_tx)
    other_a, other_b = await _p(db_tx, client=2), await _p(db_tx, client=2)
    case = (await _make(db_tx, first, [second, third]))["case"]["id"]
    elsewhere = (await _make(db_tx, other_a, [other_b]))["case"]["id"]
    before = await db_tx.fetch(
        "SELECT * FROM practice_case_members WHERE case_id = $1 AND practice_id <> $2 ORDER BY 2",
        case,
        first,
    )
    assert await leave_case(db_tx, first) == {"left": True, "case_deleted": False}
    after = await db_tx.fetch(
        "SELECT * FROM practice_case_members WHERE case_id = $1 ORDER BY 2", case
    )
    assert [tuple(r.values()) for r in after] == [tuple(r.values()) for r in before]
    assert await leave_case(db_tx, second) == {"left": True, "case_deleted": False}
    assert await leave_case(db_tx, third) == {"left": True, "case_deleted": True}
    assert await db_tx.fetchval("SELECT count(*) FROM practice_cases WHERE id = $1", case) == 0
    still = await db_tx.fetch("SELECT case_id FROM practice_case_members ORDER BY practice_id")
    assert [r["case_id"] for r in still] == [elsewhere, elsewhere]


@pytest.mark.asyncio
async def test_a_closed_practice_may_leave_and_one_that_is_in_no_case_may_not(db_tx) -> None:
    await _world(db_tx)
    first, second = await _p(db_tx), await _p(db_tx)
    await _make(db_tx, first, [second])
    await db_tx.execute("UPDATE practices SET status = 'completed' WHERE id = $1", second)
    assert await leave_case(db_tx, second) == {"left": True, "case_deleted": False}
    assert await _refusal(db_tx, leave_case, second) == "not_in_a_case"
    assert await _refusal(db_tx, leave_case, 999_999) == "practice_not_found"


@pytest.mark.asyncio
async def test_decline_twice_changes_nothing_and_a_closed_or_grouped_practice_cannot(db_tx) -> None:
    await _world(db_tx)
    this, closed, first, second = (
        await _p(db_tx),
        await _p(db_tx, status="completed"),
        await _p(db_tx),
        await _p(db_tx),
    )
    await _make(db_tx, first, [second])
    assert await decline_case(db_tx, this, ME) == {"declined": True}
    once = await _snapshot(db_tx)
    assert await decline_case(db_tx, this, PEER) == {"declined": True}
    assert await _snapshot(db_tx) == once
    assert await db_tx.fetchval("SELECT declined_by FROM practice_case_declines") == ME
    assert await _refusal(db_tx, decline_case, closed, ME) == "practice_closed"
    assert await _refusal(db_tx, decline_case, first, ME) == "already_in_a_case"
    assert await _refusal(db_tx, decline_case, 999_999, ME) == "practice_not_found"


# ------------------------------------------------------------------ rules that need their own case


async def _seed_case(conn: asyncpg.Connection, members: list[int], title: str = "Existing") -> int:
    case = await conn.fetchval(
        "INSERT INTO practice_cases (title, created_by) VALUES ($1, $2) RETURNING id", title, ME
    )
    for member in members:
        await conn.execute(
            "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, $3)",
            case,
            member,
            ME,
        )
    return case


@pytest.mark.asyncio
async def test_a_viewer_who_may_not_change_the_practice_gets_no_proposal(db_tx) -> None:
    await _world(db_tx)
    this = await _p(db_tx, assigned=STRANGER, created=STRANGER)
    await _p(db_tx)
    await _seed_case(db_tx, [await _p(db_tx)])
    sees_all = _viewer(owners=None)
    assert await case_of_practice(db_tx, this, sees_all) == {"case": None, "proposal": None}
    # The same practice, once the viewer may change it, has something to propose.
    await db_tx.execute("UPDATE practices SET created_by = $2 WHERE id = $1", this, ME)
    assert (await case_of_practice(db_tx, this, sees_all))["proposal"] is not None


@pytest.mark.asyncio
async def test_a_case_whose_only_visible_member_is_closed_is_not_offered_and_not_joinable(
    db_tx,
) -> None:
    await _world(db_tx)
    this = await _p(db_tx)
    visible_closed = await _p(db_tx, status="completed")
    hidden_open = await _p(db_tx, assigned=STRANGER, created=STRANGER)
    case = await _seed_case(db_tx, [visible_closed, hidden_open])
    assert await case_of_practice(db_tx, this, _viewer()) == {"case": None, "proposal": None}
    assert await _refusal(db_tx, join_case, this, case, ME, _viewer()) == "case_not_available"
    # A viewer that does see the open member is offered it.
    wide = await case_of_practice(db_tx, this, _viewer(owners=None))
    assert [c["id"] for c in wide["proposal"]["cases"]] == [case]


@pytest.mark.asyncio
async def test_the_total_offered_with_a_case_counts_the_visible_members_only(db_tx) -> None:
    await _world(db_tx)
    this = await _p(db_tx)
    visible_open = await _p(db_tx)
    visible_closed = await _p(db_tx, status="completed")
    hidden = [await _p(db_tx, assigned=STRANGER, created=STRANGER) for _ in range(2)]
    case = await _seed_case(db_tx, [visible_open, visible_closed, *hidden])
    narrow = await case_of_practice(db_tx, this, _viewer())
    assert narrow["proposal"]["cases"] == [{"id": case, "title": "Existing", "total": 2}]
    wide = await case_of_practice(db_tx, this, _viewer(owners=None))
    assert wide["proposal"]["cases"] == [{"id": case, "title": "Existing", "total": 4}]


@pytest.mark.asyncio
async def test_an_invisible_practice_the_viewer_created_is_not_a_candidate(db_tx) -> None:
    await _world(db_tx)
    this, good = await _p(db_tx), await _p(db_tx)
    await _p(db_tx, assigned=STRANGER, created=ME)
    read = await case_of_practice(db_tx, this, _viewer())
    assert [c["practice_id"] for c in read["proposal"]["candidates"]] == [good]


@pytest.mark.asyncio
async def test_two_practices_without_a_client_are_never_grouped(db_tx) -> None:
    await _world(db_tx)
    first = await _p(db_tx, client=None)  # type: ignore[arg-type]
    second = await _p(db_tx, client=None)  # type: ignore[arg-type]
    assert await _refusal(db_tx, create_case, first, "Example case", [second], ME, _viewer()) == (
        "not_available"
    )
