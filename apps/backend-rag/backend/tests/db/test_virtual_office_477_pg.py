"""Migration 477 on a real Postgres: the world of the 474 test, then 477 on top of it. The link
set-up -> virtual office needs three confirmed answers: read by what a practice leads to, the
situation write and the client read, and rolled back. Invented names only.
"""

from __future__ import annotations

import asyncio
import itertools
import json

import asyncpg
import pytest

from backend.services.crm.card_documents import CardDocumentRefused
from backend.services.crm.practice_cases import Viewer
from backend.services.crm.practice_situation import answer_situation
from backend.services.crm.service_links import leads_to_for_client
from backend.tests.db.test_alcohol_a_card_472_pg import USER, _half, _practice, _slots
from backend.tests.db.test_virtual_office_474_pg import (
    ALL_TABLES,
    GROUP,
    KEY,
    M474,
    REASON,
    REVISION,
    SETUP,
    VISA,
    _link_id,
    _read,
    _say,
    _snapshot,
    _world,
)

M477 = "477_virtual_office_activity_address.sql"
ACTIVITY, AREA = "setup_activity_scope", "setup_address_area"
WORDING = {
    ACTIVITY: "Which activities will the company carry out?",
    AREA: "Where will the company's registered address be?",
}
CHOICES = {
    ACTIVITY: [
        {
            "value": "services_only",
            "label": "Only services, technology, consulting or similar",
        },
        {"value": "other", "label": "Other activities, manufacturing included"},
    ],
    AREA: [
        {"value": "bali", "label": "In Bali"},
        {"value": "outside_bali", "label": "Outside Bali"},
    ],
}
FACTS = (KEY, ACTIVITY, AREA)
VALUES = {
    KEY: ("no", "yes"),
    ACTIVITY: ("services_only", "other"),
    AREA: ("outside_bali", "bali"),
}
SUGGESTED = ("no", "services_only", "outside_bali")
COMBINATIONS = list(itertools.product(*(VALUES[key] for key in FACTS)))
ALREADY = "477: already written: nothing to do"
BY_HAND = (
    "477: the question setup_activity_scope or setup_address_area already exists, "
    "written by hand: nothing written"
)
CHANGES = {
    "question": "question = 'Zz reworded?'",
    "label": """answers = jsonb_set(answers, '{0,label}', '"Zz label"')""",
    "fact_of": "fact_of = 'company'",
    "sort_order": "sort_order = 90",
    "active": "active = false",
}


async def _armed(conn, monkeypatch) -> None:
    await _world(conn, monkeypatch)
    await conn.execute(_half(M477, 0))


async def _forward_says(conn) -> list[str]:
    """Run the forward half and hand back the notices it raised."""
    said: list[str] = []

    def hear(_conn, message) -> None:
        said.append(message.message)

    conn.add_log_listener(hear)
    try:
        await conn.execute(_half(M477, 0))
        await asyncio.sleep(0)
    finally:
        conn.remove_log_listener(hear)
    return said


async def _forward_raises(conn) -> None:
    before = await _snapshot(conn)
    with pytest.raises(asyncpg.RaiseError) as raised:
        async with conn.transaction():
            await conn.execute(_half(M477, 0))
    assert raised.value.message == BY_HAND
    assert await _snapshot(conn) == before


async def _write_by_hand(conn) -> None:
    """The four rows of the file, typed in one by one."""
    for key, order in ((ACTIVITY, 41), (AREA, 42)):
        await conn.execute(
            "INSERT INTO situation_questions (key, question, answers, fact_of, sort_order) "
            "VALUES ($1, $2, $3, 'practice', $4)",
            key,
            WORDING[key],
            json.dumps(CHOICES[key]),
            order,
        )
    for key, value in ((ACTIVITY, "services_only"), (AREA, "outside_bali")):
        await conn.execute(
            "INSERT INTO service_link_conditions (link_id, key, answers) VALUES ($1, $2, $3)",
            await _link_id(conn),
            key,
            [value],
        )


async def _change(conn, key: str, column: str) -> None:
    await conn.execute(f"UPDATE situation_questions SET {CHANGES[column]} WHERE key = $1", key)


async def _rollback_writes_nothing(conn) -> None:
    before = await _snapshot(conn)
    await conn.execute(_half(M477, 1))
    assert await _snapshot(conn) == before


async def _applies(conn, practice: int) -> str:
    links, _ = await _read(conn, practice)
    return links[GROUP]["applies"]


# ------------------------------------------------------------------ forward


@pytest.mark.asyncio
async def test_forward_adds_exactly_four_rows_and_a_second_one_nothing(db_tx, monkeypatch) -> None:
    await _world(db_tx, monkeypatch)
    practice = await _practice(db_tx, SETUP)
    await _say(db_tx, practice, "no")
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M477, 0))
    after = await _snapshot(db_tx)

    for table, rows in before.items():
        assert all(row in after[table] for row in rows), table
    added = {
        table: [row for row in rows if row not in before[table]]
        for table, rows in after.items()
        if len(rows) != len(before[table])
    }
    assert sum(len(after[t]) - len(before[t]) for t in ALL_TABLES) == 4
    questions = sorted(added.pop("situation_questions"), key=lambda row: row["key"])
    for question in questions:
        question["answers"] = json.loads(question["answers"])
    assert questions == [
        {
            "key": key,
            "question": WORDING[key],
            "answers": CHOICES[key],
            "fact_of": "practice",
            "sort_order": order,
            "active": True,
        }
        for key, order in ((ACTIVITY, 41), (AREA, 42))
    ]
    link_id = await _link_id(db_tx)
    conditions = sorted(added.pop("service_link_conditions"), key=lambda row: row["key"])
    assert conditions == [
        {"link_id": link_id, "key": ACTIVITY, "answers": ["services_only"]},
        {"link_id": link_id, "key": AREA, "answers": ["outside_bali"]},
    ]
    assert added == {}
    after = await _snapshot(db_tx)
    assert await _forward_says(db_tx) == [ALREADY]
    assert await _snapshot(db_tx) == after


@pytest.mark.asyncio
async def test_without_the_link_of_474_nothing_is_written(db_tx, monkeypatch) -> None:
    await _world(db_tx, monkeypatch, forward=False)
    before = await _snapshot(db_tx)
    said = await _forward_says(db_tx)
    assert await _snapshot(db_tx) == before
    assert said == ["477: no link from company_setup to virtual_office: nothing written"]


@pytest.mark.asyncio
@pytest.mark.parametrize("key", [ACTIVITY, AREA])
async def test_a_question_written_by_hand_stops_the_whole_write(db_tx, monkeypatch, key) -> None:
    await _world(db_tx, monkeypatch)
    await db_tx.execute(
        "INSERT INTO situation_questions (key, question, answers, fact_of, sort_order) VALUES "
        "($1, 'Zz own question?', "
        '\'[{"value": "a", "label": "A"}, {"value": "b", "label": "B"}]\', \'company\', 90)',
        key,
    )
    await _forward_raises(db_tx)


@pytest.mark.asyncio
@pytest.mark.parametrize("column", CHANGES)
@pytest.mark.parametrize("key", [ACTIVITY, AREA])
async def test_a_hand_copy_that_differs_in_one_column_is_refused_and_kept(
    db_tx, monkeypatch, key, column
) -> None:
    await _world(db_tx, monkeypatch)
    await _write_by_hand(db_tx)
    await _change(db_tx, key, column)
    await _forward_raises(db_tx)
    await _rollback_writes_nothing(db_tx)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "conditions",
    [
        "DELETE FROM service_link_conditions WHERE key LIKE 'setup_%'",
        "UPDATE service_link_conditions SET answers = '{services_only,other}' "
        "WHERE key = 'setup_activity_scope'",
        "UPDATE service_link_conditions SET answers = '{bali,outside_bali}' "
        "WHERE key = 'setup_address_area'",
        "UPDATE service_link_conditions SET link_id = (SELECT id FROM service_links "
        "WHERE from_group = 'company_setup' AND to_group = 'investor_permit') "
        "WHERE key LIKE 'setup_%'",
    ],
    ids=["none", "activity", "address", "another_link"],
)
async def test_exact_questions_without_the_exact_conditions_are_refused_and_kept(
    db_tx, monkeypatch, conditions
) -> None:
    await _world(db_tx, monkeypatch)
    await _write_by_hand(db_tx)
    await db_tx.execute(conditions)
    await _forward_raises(db_tx)
    await _rollback_writes_nothing(db_tx)


@pytest.mark.asyncio
async def test_a_hand_copy_identical_in_every_column_cannot_be_told_apart(
    db_tx, monkeypatch
) -> None:
    await _world(db_tx, monkeypatch)
    await _write_by_hand(db_tx)
    before = await _snapshot(db_tx)
    assert await _forward_says(db_tx) == [ALREADY]
    assert await _snapshot(db_tx) == before


# ------------------------------------------------------------------ the readers


@pytest.mark.asyncio
@pytest.mark.parametrize("values", COMBINATIONS, ids="-".join)
async def test_three_confirmed_answers_suggest_in_one_combination_only(
    db_tx, monkeypatch, values
) -> None:
    await _armed(db_tx, monkeypatch)
    practice = await _practice(db_tx, SETUP)
    for key, value in zip(FACTS, values, strict=True):
        await _say(db_tx, practice, value, key=key)
    links, _ = await _read(db_tx, practice)
    link = links[GROUP]
    assert link["applies"] == ("yes" if values == SUGGESTED else "no")
    assert link["waits_for"] == []
    assert link["reason"] == REASON


@pytest.mark.asyncio
@pytest.mark.parametrize("open_fact", FACTS)
async def test_a_missing_or_proposed_fact_leaves_it_unknown_unless_another_says_no(
    db_tx, monkeypatch, open_fact
) -> None:
    await _armed(db_tx, monkeypatch)
    practice = await _practice(db_tx, SETUP)
    others = [key for key in FACTS if key != open_fact]
    good = dict(zip(FACTS, SUGGESTED, strict=True))
    for first, second in itertools.product(*(VALUES[key] for key in others)):
        await _say(db_tx, practice, first, key=others[0])
        await _say(db_tx, practice, second, key=others[1])
        expected = "unknown" if (first, second) == (good[others[0]], good[others[1]]) else "no"
        for proposed in (None, *VALUES[open_fact]):
            await _say(db_tx, practice, proposed, "proposed", key=open_fact)
            links, _ = await _read(db_tx, practice)
            assert links[GROUP]["applies"] == expected, (first, second, proposed)
            assert links[GROUP]["waits_for"] == [open_fact]


@pytest.mark.asyncio
async def test_the_read_of_a_set_up_asks_the_three_questions_in_order(db_tx, monkeypatch) -> None:
    await _armed(db_tx, monkeypatch)
    practice = await _practice(db_tx, SETUP)
    links, questions = await _read(db_tx, practice)
    assert links[GROUP]["applies"] == "unknown"
    assert links[GROUP]["waits_for"] == list(FACTS)
    assert [key for key in questions if key in FACTS] == list(FACTS)
    for key in (ACTIVITY, AREA):
        assert questions[key] == {
            "key": key,
            "question": WORDING[key],
            "fact_of": "practice",
            "answers": CHOICES[key],
            "value": None,
            "source": None,
        }


@pytest.mark.asyncio
async def test_the_answers_are_taken_only_after_477_and_make_no_slot(db_tx, monkeypatch) -> None:
    await _world(db_tx, monkeypatch)
    practice = await _practice(db_tx, SETUP)
    await answer_situation(db_tx, practice, KEY, "no", USER)
    assert await _applies(db_tx, practice) == "yes"
    for key, value in ((ACTIVITY, "services_only"), (AREA, "outside_bali")):
        with pytest.raises(CardDocumentRefused) as refused:
            await answer_situation(db_tx, practice, key, value, USER)
        assert refused.value.code == "not_a_question"
    await db_tx.execute(_half(M477, 0))
    assert await _applies(db_tx, practice) == "unknown"
    for key, value in ((ACTIVITY, "services_only"), (AREA, "outside_bali")):
        assert await answer_situation(db_tx, practice, key, value, USER) == {
            "key": key,
            "value": value,
            "added": [],
            "no_longer_applies": [],
        }
    assert await _slots(db_tx, practice) == []
    assert await _applies(db_tx, practice) == "yes"


@pytest.mark.asyncio
async def test_the_other_links_of_a_set_up_keep_their_state(db_tx, monkeypatch) -> None:
    await _world(db_tx, monkeypatch)
    practice = await _practice(db_tx, SETUP)
    await _say(db_tx, practice, "yes", key="runs_food_outlet")
    before = {k: v["applies"] for k, v in (await _read(db_tx, practice))[0].items() if k != GROUP}
    assert before["hygiene_certificate"] == "yes"
    assert before["investor_permit"] == "unknown"
    await db_tx.execute(_half(M477, 0))
    for values in (None, *COMBINATIONS):
        for key, value in zip(FACTS, values or (None, None, None), strict=True):
            await _say(db_tx, practice, value, key=key)
        links, _ = await _read(db_tx, practice)
        assert {k: v["applies"] for k, v in links.items() if k != GROUP} == before


@pytest.mark.asyncio
@pytest.mark.parametrize("code", [REVISION, VISA])
async def test_other_services_are_asked_nothing(db_tx, monkeypatch, code) -> None:
    await _armed(db_tx, monkeypatch)
    practice = await _practice(db_tx, code)
    links, questions = await _read(db_tx, practice)
    assert GROUP not in links
    for key, value in zip(FACTS, SUGGESTED, strict=True):
        assert key not in questions
        with pytest.raises(CardDocumentRefused):
            await answer_situation(db_tx, practice, key, value, USER)


@pytest.mark.asyncio
async def test_the_client_read_lists_the_row_in_one_combination_only(db_tx, monkeypatch) -> None:
    await _armed(db_tx, monkeypatch)
    # Period links need the periods tables, which this chain does not build.
    await db_tx.execute("UPDATE service_links SET active = false WHERE one_per = 'period'")
    client = await db_tx.fetchval(
        "INSERT INTO clients (full_name) VALUES ('Zz client') RETURNING id"
    )
    setup = await _practice(db_tx, SETUP)
    await db_tx.execute("UPDATE practices SET client_id = $1 WHERE id = $2", client, setup)

    async def rows() -> list[dict]:
        read = await leads_to_for_client(
            db_tx, client, viewer=Viewer(owners=None, can_change=lambda _c, _a: True)
        )
        return [row for row in read["rows"] if row["to"]["key"] == GROUP]

    assert await rows() == []
    await answer_situation(db_tx, setup, KEY, "no", USER)
    assert await rows() == []
    for values in COMBINATIONS:
        for key, value in zip(FACTS, values, strict=True):
            await answer_situation(db_tx, setup, key, value, USER)
        listed = await rows()
        if values != SUGGESTED:
            assert listed == [], values
            continue
        (row,) = listed
        assert (row["state"], row["reason"], row["has"]) == ("missing", REASON, [])
        assert [source["practice_id"] for source in row["from"]] == [setup]


# ------------------------------------------------------------------ the rollback


@pytest.mark.asyncio
@pytest.mark.parametrize("answered", ["none", "confirmed", "proposed"])
async def test_rollback_restores_the_state_before_477(db_tx, monkeypatch, answered) -> None:
    await _world(db_tx, monkeypatch, forward=False)
    practice = await _practice(db_tx, SETUP)
    before_474 = await _snapshot(db_tx)
    await db_tx.execute(_half(M474, 0))
    await answer_situation(db_tx, practice, KEY, "no", USER)
    await _say(db_tx, practice, "yes", key="runs_food_outlet")
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M477, 0))
    if answered == "confirmed":
        await answer_situation(db_tx, practice, ACTIVITY, "other", USER)
        await answer_situation(db_tx, practice, AREA, "bali", USER)
    if answered == "proposed":
        await _say(db_tx, practice, "other", "proposed", key=ACTIVITY)
        await _say(db_tx, practice, "bali", "proposed", key=AREA)
    for _ in range(2):
        await db_tx.execute(_half(M477, 1))
        assert await _snapshot(db_tx) == before
    assert await _applies(db_tx, practice) == "yes"
    await db_tx.execute(_half(M477, 0))
    assert await _applies(db_tx, practice) == "unknown"
    await db_tx.execute(_half(M477, 1))
    await db_tx.execute(_half(M474, 1))
    after = await _snapshot(db_tx)
    # The answer about the food outlet was given after the first snapshot: it stays.
    assert [row["key"] for row in after.pop("practice_situation")] == ["runs_food_outlet"]
    before_474.pop("practice_situation")
    assert after == before_474


@pytest.mark.asyncio
@pytest.mark.parametrize("column", CHANGES)
@pytest.mark.parametrize("key", [ACTIVITY, AREA])
async def test_rollback_leaves_a_question_changed_by_hand_and_all_the_rest(
    db_tx, monkeypatch, key, column
) -> None:
    await _armed(db_tx, monkeypatch)
    practice = await _practice(db_tx, SETUP)
    for fact, value in zip(FACTS, SUGGESTED, strict=True):
        await answer_situation(db_tx, practice, fact, value, USER)
    await _change(db_tx, key, column)
    await _rollback_writes_nothing(db_tx)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("key", "answers"),
    [(ACTIVITY, ["services_only", "other"]), (AREA, ["bali", "outside_bali"])],
)
async def test_rollback_writes_nothing_after_a_condition_changed_by_hand(
    db_tx, monkeypatch, key, answers
) -> None:
    await _armed(db_tx, monkeypatch)
    practice = await _practice(db_tx, SETUP)
    for fact, value in zip(FACTS, SUGGESTED, strict=True):
        await answer_situation(db_tx, practice, fact, value, USER)
    await db_tx.execute(
        "UPDATE service_link_conditions SET answers = $1 WHERE link_id = $2 AND key = $3",
        answers,
        await _link_id(db_tx),
        key,
    )
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M477, 1))
    assert await _snapshot(db_tx) == before


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "by_hand",
    [
        "UPDATE service_links SET active = false WHERE to_group = 'virtual_office'",
        "UPDATE service_links SET reason = 'Zz reworded.' WHERE to_group = 'virtual_office'",
    ],
    ids=["switched_off", "reworded"],
)
async def test_forward_keeps_a_link_someone_changed(db_tx, monkeypatch, by_hand) -> None:
    await _world(db_tx, monkeypatch)
    await db_tx.execute(by_hand)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M477, 0))
    after = await _snapshot(db_tx)
    assert after["service_links"] == before["service_links"]
    assert sum(len(after[t]) - len(before[t]) for t in ALL_TABLES) == 4


@pytest.mark.asyncio
async def test_rollback_writes_nothing_while_another_link_uses_a_question(
    db_tx, monkeypatch
) -> None:
    await _armed(db_tx, monkeypatch)
    practice = await _practice(db_tx, SETUP)
    await answer_situation(db_tx, practice, ACTIVITY, "services_only", USER)
    await db_tx.execute(
        "INSERT INTO service_link_conditions (link_id, key, answers) "
        "SELECT id, $1, '{other}' FROM service_links "
        "WHERE from_group = 'company_setup' AND to_group = 'investor_permit'",
        ACTIVITY,
    )
    before = await _snapshot(db_tx)
    with pytest.raises(asyncpg.ForeignKeyViolationError):
        async with db_tx.transaction():
            await db_tx.execute(_half(M477, 1))
    assert await _snapshot(db_tx) == before
