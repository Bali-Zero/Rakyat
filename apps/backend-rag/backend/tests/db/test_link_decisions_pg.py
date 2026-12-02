"""A decision on a link of a practice (D5b-A) on a real Postgres: migrations 396 to 413, 441 and 442
executed in the scratch schema of ``test_service_links_pg.py`` (first on the search path, inside the
rolled-back transaction), the service ``decide_link`` / ``clear_decision`` and the richer read.

Nothing here touches the public tables. Invented names and ``example.test`` mailboxes only.
"""

from __future__ import annotations

import re
from datetime import datetime

import asyncpg
import pytest

from backend.app.routers.crm_practices import _may_decide_on
from backend.services.crm.service_links import (
    LinkRefused,
    clear_decision,
    decide_link,
    leads_to_for_practice,
)
from backend.tests.db.test_service_links_pg import build, group, link, question, type_id

USER = "staff@example.test"
CREATOR = "creator@example.test"
ASSIGNEE = "assignee@example.test"


async def _practice(
    conn,
    tid: int | None,
    status: str = "in_progress",
    created_by: str | None = None,
    assigned_to: str | None = None,
) -> int:
    return await conn.fetchval(
        "INSERT INTO practices (practice_type_id, status, created_by, assigned_to) "
        "VALUES ($1, $2, $3, $4) RETURNING id",
        tid,
        status,
        created_by,
        assigned_to,
    )


async def _world(conn) -> dict:
    """One from-group of one type, one target with an active type, one listed link."""
    await build(conn)
    await question(conn, "zz_q1", 101)
    await question(conn, "zz_q2", 102)
    source = await type_id(conn, "zz_from_type")
    await group(conn, "zz_from", source)
    await group(conn, "zz_to", await type_id(conn, "zz_to_type"))
    live = await link(conn, "zz_from", "zz_to")
    return {"source": source, "link": live}


async def _decision(conn, practice_id: int, link_id: int):
    row = await conn.fetchrow(
        "SELECT state, reason, decided_by FROM practice_link_decisions "
        "WHERE practice_id = $1 AND link_id = $2",
        practice_id,
        link_id,
    )
    return tuple(row.values()) if row else None


async def _count(conn) -> int:
    return await conn.fetchval("SELECT count(*) FROM practice_link_decisions")


async def _refusal(conn, practice_id: int, link_id: int, state="later", reason=None) -> str:
    before = await _count(conn)
    with pytest.raises(LinkRefused) as caught:
        await decide_link(conn, practice_id, link_id, state, reason, USER)
    assert await _count(conn) == before
    return caught.value.code


# ------------------------------------------------------------------ the upsert


@pytest.mark.asyncio
async def test_the_first_write_the_second_write_and_a_later_without_reason(db_tx) -> None:
    w = await _world(db_tx)
    pid = await _practice(db_tx, w["source"])
    await decide_link(db_tx, pid, w["link"], "not_needed", "Already has it", USER)
    assert await _decision(db_tx, pid, w["link"]) == ("not_needed", "Already has it", USER)
    await decide_link(db_tx, pid, w["link"], "later", "Next month", "second@example.test")
    assert await _decision(db_tx, pid, w["link"]) == ("later", "Next month", "second@example.test")
    await decide_link(db_tx, pid, w["link"], "not_needed", "Other reason", USER)
    await decide_link(db_tx, pid, w["link"], "later", None, USER)
    assert await _decision(db_tx, pid, w["link"]) == ("later", None, USER)
    assert await _count(db_tx) == 1


@pytest.mark.asyncio
async def test_a_second_decision_takes_a_new_time_and_the_read_shows_it(db_tx) -> None:
    w = await _world(db_tx)
    pid = await _practice(db_tx, w["source"])
    await decide_link(db_tx, pid, w["link"], "later", None, USER)
    # Inside one transaction now() does not move: age the first row by hand.
    await db_tx.execute("UPDATE practice_link_decisions SET decided_at = now() - interval '1 day'")
    old = await db_tx.fetchval("SELECT decided_at FROM practice_link_decisions")
    await decide_link(db_tx, pid, w["link"], "not_needed", "Changed my mind", USER)
    new = await db_tx.fetchval("SELECT decided_at FROM practice_link_decisions")
    assert new > old
    shown = (await leads_to_for_practice(db_tx, pid))["links"][0]["decision"]
    assert datetime.fromisoformat(shown["decided_at"]) == new


@pytest.mark.asyncio
async def test_the_reason_is_trimmed_and_blank_means_none(db_tx) -> None:
    w = await _world(db_tx)
    pid = await _practice(db_tx, w["source"])
    await decide_link(db_tx, pid, w["link"], "later", "  Wait for the file \n", USER)
    assert (await _decision(db_tx, pid, w["link"]))[1] == "Wait for the file"
    await decide_link(db_tx, pid, w["link"], "later", "   \t ", USER)
    assert (await _decision(db_tx, pid, w["link"]))[1] is None
    await decide_link(db_tx, pid, w["link"], "later", "x" * 500, USER)
    assert len((await _decision(db_tx, pid, w["link"]))[1]) == 500


@pytest.mark.asyncio
async def test_not_needed_needs_a_reason(db_tx) -> None:
    w = await _world(db_tx)
    pid = await _practice(db_tx, w["source"])
    for reason in (None, "", "   "):
        assert await _refusal(db_tx, pid, w["link"], "not_needed", reason) == "reason_required"
    assert await _decision(db_tx, pid, w["link"]) is None


# ------------------------------------------------------------------ the refusals


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["cancelled", "canceled", " Cancelled"])
async def test_a_closed_practice_refuses_every_spelling(db_tx, status) -> None:
    w = await _world(db_tx)
    pid = await _practice(db_tx, w["source"], status=status)
    assert await _refusal(db_tx, pid, w["link"]) == "practice_closed"
    read = await leads_to_for_practice(db_tx, pid)
    assert read["closed"] is True


@pytest.mark.asyncio
async def test_an_open_status_is_not_closed(db_tx) -> None:
    w = await _world(db_tx)
    for status in ("in_progress", "waiting_documents", "new"):
        pid = await _practice(db_tx, w["source"], status=status)
        assert (await leads_to_for_practice(db_tx, pid))["closed"] is False


@pytest.mark.asyncio
async def test_a_practice_that_does_not_exist_is_refused(db_tx) -> None:
    w = await _world(db_tx)
    assert await _refusal(db_tx, 2_000_000_000, w["link"]) == "practice_not_found"


@pytest.mark.asyncio
async def test_a_link_the_read_does_not_list_is_refused_for_each_reason(db_tx) -> None:
    w = await _world(db_tx)
    pid = await _practice(db_tx, w["source"])
    # another from-group
    other = await type_id(db_tx, "zz_other_type")
    await group(db_tx, "zz_other_from", other)
    elsewhere = await link(db_tx, "zz_other_from", "zz_to")
    assert await _refusal(db_tx, pid, elsewhere) == "link_not_available"
    # switched off
    await group(db_tx, "zz_to2", await type_id(db_tx, "zz_to2_type"))
    off = await link(db_tx, "zz_from", "zz_to2", active=False)
    assert await _refusal(db_tx, pid, off) == "link_not_available"
    # a condition on a switched-off question
    await question(db_tx, "zz_off", 103, active=False)
    await group(db_tx, "zz_to3", await type_id(db_tx, "zz_to3_type"))
    hidden_q = await link(db_tx, "zz_from", "zz_to3", conditions=(("zz_off", ["yes"]),))
    assert await _refusal(db_tx, pid, hidden_q) == "link_not_available"
    # a target group with no active type
    await group(db_tx, "zz_to4", await type_id(db_tx, "zz_to4_type", active=False))
    hidden_t = await link(db_tx, "zz_from", "zz_to4")
    assert await _refusal(db_tx, pid, hidden_t) == "link_not_available"
    # an id that does not exist, and a practice with no service type
    assert await _refusal(db_tx, pid, 2_000_000_000) == "link_not_available"
    typeless = await _practice(db_tx, None)
    assert await _refusal(db_tx, typeless, w["link"]) == "link_not_available"
    # none of the hidden links is in the read either: the refusal and the read agree
    read = await leads_to_for_practice(db_tx, pid)
    assert [item["id"] for item in read["links"]] == [w["link"]]


@pytest.mark.asyncio
async def test_the_order_of_the_refusals(db_tx) -> None:
    w = await _world(db_tx)
    closed = await _practice(db_tx, w["source"], status="cancelled")
    # closed before not available, and before reason_required
    assert await _refusal(db_tx, closed, 2_000_000_000, "not_needed", None) == "practice_closed"
    open_ = await _practice(db_tx, w["source"])
    # not available before reason_required
    assert await _refusal(db_tx, open_, 2_000_000_000, "not_needed", None) == "link_not_available"
    assert await _refusal(db_tx, open_, w["link"], "not_needed", None) == "reason_required"


# ------------------------------------------------------------------ the delete


@pytest.mark.asyncio
async def test_a_decision_can_always_be_taken_back(db_tx) -> None:
    w = await _world(db_tx)
    pid = await _practice(db_tx, w["source"])
    await clear_decision(db_tx, pid, w["link"])  # nothing to delete
    await clear_decision(db_tx, pid, 2_000_000_000)  # a link that does not exist
    await decide_link(db_tx, pid, w["link"], "later", None, USER)
    await clear_decision(db_tx, pid, w["link"])
    assert await _decision(db_tx, pid, w["link"]) is None
    await clear_decision(db_tx, pid, w["link"])  # twice


@pytest.mark.asyncio
async def test_taking_a_decision_back_leaves_the_other_practices_decision_alone(db_tx) -> None:
    w = await _world(db_tx)
    first = await _practice(db_tx, w["source"])
    second = await _practice(db_tx, w["source"])
    await decide_link(db_tx, first, w["link"], "later", None, USER)
    await decide_link(db_tx, second, w["link"], "later", "Keep me", USER)
    await clear_decision(db_tx, first, w["link"])
    assert await _decision(db_tx, first, w["link"]) is None
    assert await _decision(db_tx, second, w["link"]) == ("later", "Keep me", USER)


@pytest.mark.asyncio
async def test_a_decision_is_taken_back_on_a_closed_practice_and_on_a_link_no_longer_listed(
    db_tx,
) -> None:
    w = await _world(db_tx)
    pid = await _practice(db_tx, w["source"])
    await decide_link(db_tx, pid, w["link"], "later", None, USER)
    await db_tx.execute("UPDATE practices SET status = 'cancelled' WHERE id = $1", pid)
    await clear_decision(db_tx, pid, w["link"])
    assert await _decision(db_tx, pid, w["link"]) is None
    other = await _practice(db_tx, w["source"])
    await decide_link(db_tx, other, w["link"], "later", None, USER)
    await db_tx.execute("UPDATE service_links SET active = false WHERE id = $1", w["link"])
    await clear_decision(db_tx, other, w["link"])
    assert await _decision(db_tx, other, w["link"]) is None


# ------------------------------------------------------------------ the read


@pytest.mark.asyncio
async def test_the_read_says_the_from_group_the_conditions_and_the_decision(db_tx) -> None:
    w = await _world(db_tx)
    await group(db_tx, "zz_to5", await type_id(db_tx, "zz_to5_type"))
    # sort_order of the questions is zz_q1 (101) then zz_q2 (102): the order of waits_for
    both = await link(
        db_tx,
        "zz_from",
        "zz_to5",
        sort=2,
        conditions=(("zz_q2", ["no"]), ("zz_q1", ["yes", "no"])),
    )
    pid = await _practice(db_tx, w["source"])
    await decide_link(db_tx, pid, both, "not_needed", "Done elsewhere", USER)
    read = await leads_to_for_practice(db_tx, pid)
    plain, with_conditions = read["links"]
    assert plain["id"] == w["link"] and plain["from_group"] == "zz_from"
    assert plain["conditions"] == [] and plain["decision"] is None
    assert with_conditions["id"] == both
    assert with_conditions["conditions"] == [
        {"key": "zz_q1", "answers": ["yes", "no"]},
        {"key": "zz_q2", "answers": ["no"]},
    ]
    assert with_conditions["waits_for"] == ["zz_q1", "zz_q2"]
    decision = with_conditions["decision"]
    assert set(decision) == {"state", "reason", "decided_by", "decided_at"}
    assert (decision["state"], decision["reason"], decision["decided_by"]) == (
        "not_needed",
        "Done elsewhere",
        USER,
    )
    assert re.search(r"[+-]\d\d:\d\d$", decision["decided_at"])
    assert datetime.fromisoformat(decision["decided_at"]).tzinfo is not None
    await decide_link(db_tx, pid, both, "later", None, USER)
    again = (await leads_to_for_practice(db_tx, pid))["links"][1]["decision"]
    assert again["reason"] is None and again["state"] == "later"


@pytest.mark.asyncio
async def test_the_read_keeps_every_key_and_value_of_d5a(db_tx) -> None:
    w = await _world(db_tx)
    pid = await _practice(db_tx, w["source"])
    read = await leads_to_for_practice(db_tx, pid)
    assert set(read) == {"questions", "links", "closed", "can_act"}
    (item,) = read["links"]
    assert {
        key: item[key]
        for key in (
            "id",
            "to",
            "one_per",
            "period",
            "earliest",
            "needs_document_type",
            "reason",
            "source",
            "applies",
            "waits_for",
        )
    } == {
        "id": w["link"],
        "to": {
            "key": "zz_to",
            "label": "L zz_to",
            "types": [
                {"id": item["to"]["types"][0]["id"], "code": "zz_to_type", "name": "zz_to_type"}
            ],
        },
        "one_per": "case",
        "period": None,
        "earliest": None,
        "needs_document_type": None,
        "reason": "Reason zz_from to zz_to.",
        "source": "house",
        "applies": "yes",
        "waits_for": [],
    }
    assert set(item) == {
        "id",
        "from_group",
        "to",
        "one_per",
        "period",
        "earliest",
        "needs_document_type",
        "reason",
        "source",
        "applies",
        "waits_for",
        "conditions",
        "decision",
        "opened",
    }


@pytest.mark.asyncio
async def test_a_decision_changes_nothing_else_in_the_read(db_tx) -> None:
    w = await _world(db_tx)
    await group(db_tx, "zz_to6", await type_id(db_tx, "zz_to6_type"))
    await link(db_tx, "zz_from", "zz_to6", sort=2, conditions=(("zz_q1", ["yes"]),))
    pid = await _practice(db_tx, w["source"])
    before = await leads_to_for_practice(db_tx, pid)
    for item in before["links"]:
        await decide_link(db_tx, pid, item["id"], "not_needed", "Because", USER)
    after = await leads_to_for_practice(db_tx, pid)

    def strip(read: dict) -> list[dict]:
        return [{k: v for k, v in item.items() if k != "decision"} for item in read["links"]]

    assert strip(after) == strip(before)
    assert after["questions"] == before["questions"]


@pytest.mark.asyncio
async def test_a_decision_on_one_practice_does_not_show_on_another_of_the_same_type(
    db_tx,
) -> None:
    w = await _world(db_tx)
    first = await _practice(db_tx, w["source"])
    second = await _practice(db_tx, w["source"])
    await decide_link(db_tx, first, w["link"], "later", "Only here", USER)
    assert (await leads_to_for_practice(db_tx, first))["links"][0]["decision"] is not None
    assert (await leads_to_for_practice(db_tx, second))["links"][0]["decision"] is None


@pytest.mark.asyncio
async def test_can_act_is_the_access_rule_of_the_writes_for_admin_creator_assignee_and_none(
    db_tx,
) -> None:
    w = await _world(db_tx)
    pid = await _practice(db_tx, w["source"], created_by=CREATOR, assigned_to=ASSIGNEE)
    people = {
        "admin": ({"email": "admin@example.test", "role": "admin"}, True),
        "creator": ({"email": CREATOR, "role": "team"}, True),
        "assignee": ({"email": ASSIGNEE, "role": "team"}, True),
        "none": ({"email": "nobody@example.test", "role": "team"}, False),
    }
    for _name, (user, expected) in people.items():
        read = await leads_to_for_practice(db_tx, pid, can_act=_may_decide_on(user))
        assert read["can_act"] is expected
    # no function given: False
    assert (await leads_to_for_practice(db_tx, pid))["can_act"] is False
    # a practice with no creator and no assignee: only an admin
    orphan = await _practice(db_tx, w["source"])
    admin, _ = people["admin"]
    none, _ = people["none"]
    assert (await leads_to_for_practice(db_tx, orphan, can_act=_may_decide_on(admin)))["can_act"]
    assert not (await leads_to_for_practice(db_tx, orphan, can_act=_may_decide_on(none)))["can_act"]


# ------------------------------------------------------------------ the table


@pytest.mark.asyncio
async def test_deleting_the_practice_deletes_its_decisions_and_a_decided_link_cannot_go(
    db_tx,
) -> None:
    w = await _world(db_tx)
    pid = await _practice(db_tx, w["source"])
    await decide_link(db_tx, pid, w["link"], "later", None, USER)
    await db_tx.execute("SAVEPOINT attempt")
    with pytest.raises(asyncpg.ForeignKeyViolationError):
        await db_tx.execute("DELETE FROM service_links WHERE id = $1", w["link"])
    await db_tx.execute("ROLLBACK TO SAVEPOINT attempt")
    assert await _count(db_tx) == 1
    await db_tx.execute("DELETE FROM practices WHERE id = $1", pid)
    assert await _count(db_tx) == 0
    await db_tx.execute("DELETE FROM service_links WHERE id = $1", w["link"])


@pytest.mark.asyncio
async def test_decided_at_is_the_iso_format_of_the_stored_time(db_tx) -> None:
    w = await _world(db_tx)
    pid = await _practice(db_tx, w["source"])
    await decide_link(db_tx, pid, w["link"], "later", None, USER)
    row = await db_tx.fetchrow("SELECT decided_at FROM practice_link_decisions")
    shown = (await leads_to_for_practice(db_tx, pid))["links"][0]["decision"]
    assert shown["decided_at"] == row["decided_at"].isoformat()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status,closed",
    [
        ("completed", False),
        ("Completed ", False),
        ("in_progress", False),
        (None, False),
        ("cancelled", True),
        ("canceled", True),
        (" Cancelled", True),
    ],
)
async def test_closed_in_the_read_is_true_only_for_a_cancelled_practice(
    db_tx, status, closed
) -> None:
    w = await _world(db_tx)
    if status is None:
        await db_tx.execute("ALTER TABLE practices ALTER COLUMN status DROP NOT NULL")
    pid = await _practice(db_tx, w["source"], status=status)
    assert (await leads_to_for_practice(db_tx, pid))["closed"] is closed


@pytest.mark.asyncio
async def test_a_completed_practice_takes_decisions_and_gives_them_back(db_tx) -> None:
    w = await _world(db_tx)
    pid = await _practice(db_tx, w["source"], status="completed")
    for state, reason in (("later", None), ("not_needed", "Not required")):
        await decide_link(db_tx, pid, w["link"], state, reason, USER)
        assert await _decision(db_tx, pid, w["link"]) == (state, reason, USER)
        shown = (await leads_to_for_practice(db_tx, pid))["links"][0]["decision"]
        assert (shown["state"], shown["reason"]) == (state, reason)
    await clear_decision(db_tx, pid, w["link"])
    assert await _decision(db_tx, pid, w["link"]) is None
    assert (await leads_to_for_practice(db_tx, pid))["links"][0]["decision"] is None
