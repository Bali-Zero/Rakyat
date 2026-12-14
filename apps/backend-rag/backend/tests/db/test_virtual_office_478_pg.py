"""Migration 478 on a real Postgres: the world of the 477 test, then 478 on top of it. In Bali the
link set-up -> virtual office applies once a person confirms that OSS accepts the activity at the
address: read by what a practice leads to, the situation write and the client read, and rolled
back. Written from the build spec. Invented names only.
"""

from __future__ import annotations

import asyncio
import itertools
import json
from uuid import uuid4

import asyncpg
import pytest

from backend.services.crm.card_documents import CardDocumentRefused
from backend.services.crm.practice_cases import Viewer
from backend.services.crm.practice_situation import answer_situation
from backend.services.crm.service_links import decide_link, leads_to_for_client
from backend.tests.db.test_alcohol_a_card_472_pg import (
    MIGRATIONS,
    USER,
    _half,
    _practice,
    _slots,
)
from backend.tests.db.test_virtual_office_474_pg import (
    ALL_TABLES,
    GROUP,
    KEY,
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
from backend.tests.db.test_virtual_office_477_pg import ACTIVITY, AREA, CHOICES, M477, WORDING

M478 = "478_virtual_office_bali_oss_check.sql"
OSS = "setup_address_oss"
OSS_QUESTION = "Where will the company's registered address be?"
OSS_CHOICES = [
    {"value": "outside_bali", "label": "Outside Bali"},
    {
        "value": "bali_oss_accepted",
        "label": "In Bali, confirmed with OSS that it accepts these activities at this address",
    },
    {"value": "bali", "label": "In Bali, OSS acceptance not confirmed"},
]
OSS_PASSES = ["outside_bali", "bali_oss_accepted"]
FACTS = (KEY, ACTIVITY, OSS)
VALUES = {
    KEY: ("no", "yes"),
    ACTIVITY: ("services_only", "other"),
    OSS: ("outside_bali", "bali_oss_accepted", "bali"),
}
SUGGESTED = [("no", "services_only", "outside_bali"), ("no", "services_only", "bali_oss_accepted")]
COMBINATIONS = list(itertools.product(*(VALUES[key] for key in FACTS)))
NO_LINK = "478: no link"
ALREADY = "478: already written: nothing to do"
BY_HAND = (
    "478: the question setup_address_oss, its condition or the address condition of 477 "
    "was changed by hand"
)
CHANGES = {
    "question": "question = 'Zz reworded?'",
    "label": """answers = jsonb_set(answers, '{1,label}', '"Zz label"')""",
    "value": """answers = jsonb_set(answers, '{2,value}', '"zz_value"')""",
    "fact_of": "fact_of = 'company'",
    "sort_order": "sort_order = 90",
    "active": "active = false",
}
AREA_CHANGES = {
    **CHANGES,
    "value": """answers = jsonb_set(answers, '{0,value}', '"zz_value"')""",
}


async def _base(conn, monkeypatch) -> None:
    await _world(conn, monkeypatch)
    await conn.execute(_half(M477, 0))


async def _armed(conn, monkeypatch) -> None:
    await _base(conn, monkeypatch)
    await conn.execute(_half(M478, 0))


async def _says(conn, name: str, half: int) -> list[str]:
    """Run one half of a migration and hand back the notices it raised."""
    said: list[str] = []

    def hear(_conn, message) -> None:
        said.append(message.message)

    conn.add_log_listener(hear)
    try:
        await conn.execute(_half(name, half))
        await asyncio.sleep(0)
    finally:
        conn.remove_log_listener(hear)
    return said


async def _forward_raises(conn) -> None:
    before = await _snapshot(conn)
    with pytest.raises(asyncpg.RaiseError) as raised:
        async with conn.transaction():
            await conn.execute(_half(M478, 0))
    assert raised.value.message.startswith(BY_HAND)
    assert await _snapshot(conn) == before


async def _writes_nothing(conn, name: str = M478) -> None:
    before = await _snapshot(conn)
    assert await _says(conn, name, 1) == []
    assert await _snapshot(conn) == before


async def _question_by_hand(conn) -> None:
    await conn.execute(
        "INSERT INTO situation_questions (key, question, answers, fact_of, sort_order) "
        "VALUES ($1, $2, $3, 'practice', 43)",
        OSS,
        OSS_QUESTION,
        json.dumps(OSS_CHOICES),
    )


async def _condition(conn, key: str, answers: list[str]) -> None:
    await conn.execute(
        "INSERT INTO service_link_conditions (link_id, key, answers) VALUES ($1, $2, $3)",
        await _link_id(conn),
        key,
        answers,
    )


async def _set_answers(conn, key: str, answers: list[str]) -> None:
    await conn.execute(
        "UPDATE service_link_conditions SET answers = $1 WHERE link_id = $2 AND key = $3",
        answers,
        await _link_id(conn),
        key,
    )


async def _other_link_condition(conn, answers: list[str]) -> None:
    status = await conn.execute(
        "INSERT INTO service_link_conditions (link_id, key, answers) "
        "SELECT id, $1, $2 FROM service_links "
        "WHERE from_group = 'company_setup' AND to_group = 'investor_permit'",
        OSS,
        answers,
    )
    assert status == "INSERT 0 1"


async def _refused(conn, practice: int, key: str, value: str) -> None:
    with pytest.raises(CardDocumentRefused) as refused:
        await answer_situation(conn, practice, key, value, USER)
    assert refused.value.code == "not_a_question"


async def _drop_condition(conn, key: str) -> None:
    await conn.execute(
        "DELETE FROM service_link_conditions WHERE link_id = $1 AND key = $2",
        await _link_id(conn),
        key,
    )


async def _conditions(conn) -> dict[str, list[str]]:
    rows = await conn.fetch(
        "SELECT key, answers FROM service_link_conditions WHERE link_id = $1", await _link_id(conn)
    )
    return {row["key"]: list(row["answers"]) for row in rows}


async def _answer_all(conn, practice: int, values: tuple[str, ...]) -> None:
    for key, value in zip(FACTS, values, strict=True):
        await answer_situation(conn, practice, key, value, USER)


async def _applies(conn, practice: int) -> str:
    links, _ = await _read(conn, practice)
    return links[GROUP]["applies"]


async def _decisions_and_openings(conn) -> dict[str, list[dict]]:
    snapshot = await _snapshot(conn)
    return {key: snapshot[key] for key in ("practice_link_decisions", "practice_link_openings")}


# ------------------------------------------------------------------ forward


def test_the_first_line_of_the_file_declares_477() -> None:
    assert (MIGRATIONS / M478).read_text().splitlines()[0] == "-- depends: 477"


@pytest.mark.asyncio
@pytest.mark.parametrize("answered", [False, True])
async def test_decisions_and_openings_survive_forward_rollback_and_forward(
    db_tx, monkeypatch, answered
) -> None:
    await _base(db_tx, monkeypatch)
    other_link = await db_tx.fetchval(
        "SELECT id FROM service_links "
        "WHERE from_group = 'company_setup' AND to_group = 'investor_permit'"
    )
    for link_id in (await _link_id(db_tx), other_link):
        practice = await _practice(db_tx, SETUP)
        await decide_link(db_tx, practice, link_id, "not_needed", "Zz reason.", USER)
        await db_tx.execute(
            "INSERT INTO practice_link_openings "
            "(practice_id, link_id, request_id, opened_practice_id, opened_by) "
            "VALUES ($1, $2, $3, $4, $5)",
            practice,
            link_id,
            uuid4(),
            await _practice(db_tx, SETUP),
            USER,
        )
    before = await _decisions_and_openings(db_tx)
    assert [len(rows) for rows in before.values()] == [2, 2]

    await db_tx.execute(_half(M478, 0))
    assert await _decisions_and_openings(db_tx) == before
    if answered:
        await answer_situation(db_tx, practice, OSS, "bali", USER)
    await db_tx.execute(_half(M478, 1))
    assert await _conditions(db_tx) == {
        KEY: ["no"],
        ACTIVITY: ["services_only"],
        AREA: ["outside_bali"],
    }
    assert await _decisions_and_openings(db_tx) == before
    await db_tx.execute(_half(M478, 0))
    assert await _conditions(db_tx) == {
        KEY: ["no"],
        ACTIVITY: ["services_only"],
        OSS: OSS_PASSES,
    }
    assert await _decisions_and_openings(db_tx) == before


@pytest.mark.asyncio
async def test_forward_swaps_one_condition_and_adds_one_question_then_nothing(
    db_tx, monkeypatch
) -> None:
    await _base(db_tx, monkeypatch)
    assert len(ALL_TABLES) == 14
    practice = await _practice(db_tx, SETUP)
    await answer_situation(db_tx, practice, KEY, "no", USER)
    await answer_situation(db_tx, practice, AREA, "bali", USER)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M478, 0))
    after = await _snapshot(db_tx)

    added = {
        table: rows
        for table in ALL_TABLES
        if (rows := [row for row in after[table] if row not in before[table]])
    }
    removed = {
        table: rows
        for table in ALL_TABLES
        if (rows := [row for row in before[table] if row not in after[table]])
    }
    link_id = await _link_id(db_tx)
    (question,) = added.pop("situation_questions")
    question = {**question, "answers": json.loads(question["answers"])}
    assert question == {
        "key": OSS,
        "question": OSS_QUESTION,
        "answers": OSS_CHOICES,
        "fact_of": "practice",
        "sort_order": 43,
        "active": True,
    }
    assert added == {
        "service_link_conditions": [{"link_id": link_id, "key": OSS, "answers": OSS_PASSES}]
    }
    assert removed == {
        "service_link_conditions": [{"link_id": link_id, "key": AREA, "answers": ["outside_bali"]}]
    }
    assert sum(len(after[t]) - len(before[t]) for t in ALL_TABLES) == 1
    assert await _conditions(db_tx) == {
        KEY: ["no"],
        ACTIVITY: ["services_only"],
        OSS: OSS_PASSES,
    }

    said = await _says(db_tx, M478, 0)
    assert len(said) == 1 and said[0].startswith(ALREADY), said
    assert await _snapshot(db_tx) == after


@pytest.mark.asyncio
async def test_without_the_link_of_474_nothing_is_written(db_tx, monkeypatch) -> None:
    await _world(db_tx, monkeypatch, forward=False)
    await db_tx.execute(_half(M477, 0))
    before = await _snapshot(db_tx)
    said = await _says(db_tx, M478, 0)
    assert len(said) == 1 and said[0].startswith(NO_LINK), said
    assert await _snapshot(db_tx) == before


@pytest.mark.asyncio
async def test_our_exact_question_without_our_condition_gets_the_swap_only(
    db_tx, monkeypatch
) -> None:
    await _base(db_tx, monkeypatch)
    await _question_by_hand(db_tx)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M478, 0))
    after = await _snapshot(db_tx)
    for table in ALL_TABLES:
        if table != "service_link_conditions":
            assert after[table] == before[table], table
    assert await _conditions(db_tx) == {
        KEY: ["no"],
        ACTIVITY: ["services_only"],
        OSS: OSS_PASSES,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("column", CHANGES)
@pytest.mark.parametrize("written", [False, True], ids=["before_478", "after_478"])
async def test_our_question_in_any_other_shape_is_refused_and_kept(
    db_tx, monkeypatch, column, written
) -> None:
    await _base(db_tx, monkeypatch)
    if written:
        await db_tx.execute(_half(M478, 0))
    else:
        await _question_by_hand(db_tx)
    await db_tx.execute(f"UPDATE situation_questions SET {CHANGES[column]} WHERE key = $1", OSS)
    await _forward_raises(db_tx)
    await _writes_nothing(db_tx)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "answers",
    [["outside_bali"], ["outside_bali", "bali_oss_accepted", "bali"], ["bali"]],
    ids=["narrower", "wider", "other"],
)
@pytest.mark.parametrize("written", [False, True], ids=["beside_477", "after_478"])
async def test_our_condition_with_other_answers_is_refused_and_kept(
    db_tx, monkeypatch, answers, written
) -> None:
    await _base(db_tx, monkeypatch)
    if written:
        await db_tx.execute(_half(M478, 0))
        await _set_answers(db_tx, OSS, answers)
    else:
        await _question_by_hand(db_tx)
        await _condition(db_tx, OSS, answers)
    await _forward_raises(db_tx)
    await _writes_nothing(db_tx)


@pytest.mark.asyncio
@pytest.mark.parametrize("question", [False, True], ids=["no_question", "our_question"])
async def test_the_address_condition_of_477_missing_is_refused(
    db_tx, monkeypatch, question
) -> None:
    await _base(db_tx, monkeypatch)
    if question:
        await _question_by_hand(db_tx)
    await _drop_condition(db_tx, AREA)
    await _forward_raises(db_tx)
    await _writes_nothing(db_tx)


@pytest.mark.asyncio
@pytest.mark.parametrize("answers", [["bali"], ["outside_bali", "bali"]], ids=["other", "wider"])
@pytest.mark.parametrize("question", [False, True], ids=["no_question", "our_question"])
async def test_the_address_condition_of_477_changed_is_refused_and_kept(
    db_tx, monkeypatch, answers, question
) -> None:
    await _base(db_tx, monkeypatch)
    if question:
        await _question_by_hand(db_tx)
    await _set_answers(db_tx, AREA, answers)
    await _forward_raises(db_tx)
    await _writes_nothing(db_tx)


@pytest.mark.asyncio
async def test_both_address_conditions_together_are_refused_and_kept(db_tx, monkeypatch) -> None:
    await _armed(db_tx, monkeypatch)
    await _condition(db_tx, AREA, ["outside_bali"])
    await _forward_raises(db_tx)
    await _writes_nothing(db_tx)


@pytest.mark.asyncio
async def test_our_exact_condition_beside_477s_is_refused_and_kept(db_tx, monkeypatch) -> None:
    await _base(db_tx, monkeypatch)
    await _question_by_hand(db_tx)
    await _condition(db_tx, OSS, OSS_PASSES)
    await _forward_raises(db_tx)
    await _writes_nothing(db_tx)


@pytest.mark.asyncio
@pytest.mark.parametrize("answers", [OSS_PASSES, ["bali"]], ids=["ours", "other"])
async def test_our_condition_on_another_link_is_refused_and_kept(
    db_tx, monkeypatch, answers
) -> None:
    await _base(db_tx, monkeypatch)
    await _question_by_hand(db_tx)
    await _other_link_condition(db_tx, answers)
    await _forward_raises(db_tx)
    await _writes_nothing(db_tx)


@pytest.mark.asyncio
async def test_once_written_another_links_condition_is_still_already_written(
    db_tx, monkeypatch
) -> None:
    await _armed(db_tx, monkeypatch)
    await _other_link_condition(db_tx, OSS_PASSES)
    before = await _snapshot(db_tx)
    said = await _says(db_tx, M478, 0)
    assert len(said) == 1 and said[0].startswith(ALREADY), said
    assert await _snapshot(db_tx) == before


@pytest.mark.asyncio
@pytest.mark.parametrize("by_hand", ["active = false", "reason = 'Zz reworded.'"])
async def test_forward_on_a_switched_off_or_reworded_link_still_swaps(
    db_tx, monkeypatch, by_hand
) -> None:
    await _base(db_tx, monkeypatch)
    await db_tx.execute(f"UPDATE service_links SET {by_hand} WHERE to_group = $1", GROUP)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M478, 0))
    after = await _snapshot(db_tx)
    assert after["service_links"] == before["service_links"]
    assert await _conditions(db_tx) == {
        KEY: ["no"],
        ACTIVITY: ["services_only"],
        OSS: OSS_PASSES,
    }


# ------------------------------------------------------------------ the readers


@pytest.mark.asyncio
@pytest.mark.parametrize("values", COMBINATIONS, ids="-".join)
async def test_twelve_confirmed_combinations_suggest_in_two_only(
    db_tx, monkeypatch, values
) -> None:
    assert len(COMBINATIONS) == 12
    await _armed(db_tx, monkeypatch)
    practice = await _practice(db_tx, SETUP)
    for key, value in zip(FACTS, values, strict=True):
        await _say(db_tx, practice, value, key=key)
    links, _ = await _read(db_tx, practice)
    link = links[GROUP]
    assert link["applies"] == ("yes" if values in SUGGESTED else "no")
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
    good = {KEY: ("no",), ACTIVITY: ("services_only",), OSS: tuple(OSS_PASSES)}
    for first, second in itertools.product(*(VALUES[key] for key in others)):
        await _say(db_tx, practice, first, key=others[0])
        await _say(db_tx, practice, second, key=others[1])
        passing = first in good[others[0]] and second in good[others[1]]
        for proposed in (None, *VALUES[open_fact]):
            await _say(db_tx, practice, proposed, "proposed", key=open_fact)
            links, _ = await _read(db_tx, practice)
            assert links[GROUP]["applies"] == ("unknown" if passing else "no"), (
                first,
                second,
                proposed,
            )
            assert links[GROUP]["waits_for"] == [open_fact]


@pytest.mark.asyncio
@pytest.mark.parametrize("old", ["outside_bali", "bali"])
async def test_an_old_address_answer_decides_nothing(db_tx, monkeypatch, old) -> None:
    await _base(db_tx, monkeypatch)
    practice = await _practice(db_tx, SETUP)
    await answer_situation(db_tx, practice, KEY, "no", USER)
    await answer_situation(db_tx, practice, ACTIVITY, "services_only", USER)
    await answer_situation(db_tx, practice, AREA, old, USER)
    await db_tx.execute(_half(M478, 0))
    links, questions = await _read(db_tx, practice)
    assert links[GROUP]["applies"] == "unknown"
    assert links[GROUP]["waits_for"] == [OSS]
    assert AREA not in questions
    for value, applies in (("bali_oss_accepted", "yes"), ("bali", "no"), ("outside_bali", "yes")):
        await answer_situation(db_tx, practice, OSS, value, USER)
        assert await _applies(db_tx, practice) == applies


@pytest.mark.asyncio
async def test_a_set_up_is_asked_the_three_questions_in_order_word_for_word(
    db_tx, monkeypatch
) -> None:
    await _armed(db_tx, monkeypatch)
    practice = await _practice(db_tx, SETUP)
    links, questions = await _read(db_tx, practice)
    assert links[GROUP]["applies"] == "unknown"
    assert links[GROUP]["waits_for"] == list(FACTS)
    assert [key for key in questions if key in (*FACTS, AREA)] == list(FACTS)
    assert questions[KEY]["question"] == (
        "Will the company operate from physical commercial premises, owned or rented, including "
        "shared premises, rather than a virtual office?"
    )
    for key, wording, choices in (
        (ACTIVITY, WORDING[ACTIVITY], CHOICES[ACTIVITY]),
        (OSS, OSS_QUESTION, OSS_CHOICES),
    ):
        assert questions[key] == {
            "key": key,
            "question": wording,
            "fact_of": "practice",
            "answers": choices,
            "value": None,
            "source": None,
        }


@pytest.mark.asyncio
@pytest.mark.parametrize("code", [REVISION, VISA])
async def test_revision_and_visa_practices_are_asked_none(db_tx, monkeypatch, code) -> None:
    await _armed(db_tx, monkeypatch)
    practice = await _practice(db_tx, code)
    links, questions = await _read(db_tx, practice)
    assert GROUP not in links
    for key, value in zip(FACTS, SUGGESTED[1], strict=True):
        assert key not in questions
        with pytest.raises(CardDocumentRefused):
            await answer_situation(db_tx, practice, key, value, USER)
    assert AREA not in questions


@pytest.mark.asyncio
async def test_the_situation_write_takes_the_new_question_and_makes_no_slot(
    db_tx, monkeypatch
) -> None:
    await _base(db_tx, monkeypatch)
    practice = await _practice(db_tx, SETUP)
    await _refused(db_tx, practice, OSS, "bali_oss_accepted")
    await db_tx.execute(_half(M478, 0))
    for value in ("outside_bali", "bali"):
        await _refused(db_tx, practice, AREA, value)
    for value in VALUES[OSS]:
        assert await answer_situation(db_tx, practice, OSS, value, USER) == {
            "key": OSS,
            "value": value,
            "added": [],
            "no_longer_applies": [],
        }
    assert await _slots(db_tx, practice) == []


@pytest.mark.asyncio
async def test_the_client_read_lists_the_row_in_two_combinations_only(db_tx, monkeypatch) -> None:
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
    for values in COMBINATIONS:
        await _answer_all(db_tx, setup, values)
        listed = await rows()
        if values not in SUGGESTED:
            assert listed == [], values
            continue
        (row,) = listed
        assert (row["state"], row["reason"], row["has"]) == ("missing", REASON, [])
        assert [source["practice_id"] for source in row["from"]] == [setup]


@pytest.mark.asyncio
async def test_the_other_links_keep_their_state(db_tx, monkeypatch) -> None:
    await _base(db_tx, monkeypatch)
    practice = await _practice(db_tx, SETUP)
    await _say(db_tx, practice, "yes", key="runs_food_outlet")
    before = {k: v["applies"] for k, v in (await _read(db_tx, practice))[0].items() if k != GROUP}
    assert before["hygiene_certificate"] == "yes"
    assert before["investor_permit"] == "unknown"
    await db_tx.execute(_half(M478, 0))
    for values in (None, *COMBINATIONS):
        for key, value in zip(FACTS, values or (None, None, None), strict=True):
            await _say(db_tx, practice, value, key=key)
        links, _ = await _read(db_tx, practice)
        assert {k: v["applies"] for k, v in links.items() if k != GROUP} == before


# ------------------------------------------------------------------ the rollback


@pytest.mark.asyncio
async def test_rollback_with_no_answers_restores_477_and_forward_again_writes_the_same(
    db_tx, monkeypatch
) -> None:
    await _base(db_tx, monkeypatch)
    practice = await _practice(db_tx, SETUP)
    await answer_situation(db_tx, practice, AREA, "outside_bali", USER)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M478, 0))
    written = await _snapshot(db_tx)
    await db_tx.execute(_half(M478, 1))
    assert await _snapshot(db_tx) == before
    await _writes_nothing(db_tx)
    await db_tx.execute(_half(M478, 0))
    assert await _snapshot(db_tx) == written


@pytest.mark.asyncio
@pytest.mark.parametrize("source", ["confirmed", "proposed"])
async def test_rollback_with_answers_keeps_the_question_and_every_answer(
    db_tx, monkeypatch, source
) -> None:
    await _base(db_tx, monkeypatch)
    practice = await _practice(db_tx, SETUP)
    other = await _practice(db_tx, SETUP)
    await answer_situation(db_tx, practice, AREA, "bali", USER)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M478, 0))
    await _say(db_tx, practice, "bali_oss_accepted", source, key=OSS)
    await _say(db_tx, other, "bali", source, key=OSS)
    written = await _snapshot(db_tx)

    await db_tx.execute(_half(M478, 1))
    after = await _snapshot(db_tx)
    assert after["practice_situation"] == written["practice_situation"]
    assert after["situation_questions"] == written["situation_questions"]
    assert after["service_link_conditions"] == before["service_link_conditions"]
    for table in ALL_TABLES:
        if table not in ("practice_situation", "situation_questions"):
            assert after[table] == before[table], table
    await _writes_nothing(db_tx)

    await db_tx.execute(_half(M478, 0))
    assert await _snapshot(db_tx) == written
    assert await _conditions(db_tx) == {
        KEY: ["no"],
        ACTIVITY: ["services_only"],
        OSS: OSS_PASSES,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("source", ["confirmed", "proposed"])
async def test_after_a_rollback_that_kept_answers_the_write_is_477s_again(
    db_tx, monkeypatch, source
) -> None:
    await _armed(db_tx, monkeypatch)
    practice = await _practice(db_tx, SETUP)
    await _say(db_tx, practice, "bali", source, key=OSS)
    await db_tx.execute(_half(M478, 1))
    await _refused(db_tx, practice, OSS, "bali_oss_accepted")
    assert (await answer_situation(db_tx, practice, AREA, "outside_bali", USER))["key"] == AREA
    await _writes_nothing(db_tx)


@pytest.mark.asyncio
async def test_rollback_writes_nothing_while_another_link_uses_our_question(
    db_tx, monkeypatch
) -> None:
    await _armed(db_tx, monkeypatch)
    await _other_link_condition(db_tx, ["bali"])
    await _writes_nothing(db_tx)


@pytest.mark.asyncio
async def test_rollback_writes_nothing_while_a_card_row_uses_our_question(
    db_tx, monkeypatch
) -> None:
    await _armed(db_tx, monkeypatch)
    status = await db_tx.execute(
        "INSERT INTO service_card_document_conditions (document_id, key, answers) "
        "SELECT id, $1, '{bali}' FROM service_card_documents ORDER BY id LIMIT 1",
        OSS,
    )
    assert status == "INSERT 0 1"
    await _writes_nothing(db_tx)


@pytest.mark.asyncio
@pytest.mark.parametrize("column", AREA_CHANGES)
async def test_rollback_writes_nothing_after_477s_question_was_changed(
    db_tx, monkeypatch, column
) -> None:
    await _armed(db_tx, monkeypatch)
    status = await db_tx.execute(
        f"UPDATE situation_questions SET {AREA_CHANGES[column]} WHERE key = $1", AREA
    )
    assert status == "UPDATE 1"
    await _writes_nothing(db_tx)


@pytest.mark.asyncio
@pytest.mark.parametrize("column", CHANGES)
async def test_rollback_leaves_a_question_changed_by_hand_and_all_the_rest(
    db_tx, monkeypatch, column
) -> None:
    await _armed(db_tx, monkeypatch)
    await db_tx.execute(f"UPDATE situation_questions SET {CHANGES[column]} WHERE key = $1", OSS)
    await _writes_nothing(db_tx)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "by_hand", ["condition_changed", "condition_gone", "area_condition_back", "area_question_gone"]
)
async def test_rollback_leaves_a_hand_changed_row_alone(db_tx, monkeypatch, by_hand) -> None:
    await _armed(db_tx, monkeypatch)
    if by_hand == "condition_changed":
        await _set_answers(db_tx, OSS, ["outside_bali"])
    elif by_hand == "condition_gone":
        await _drop_condition(db_tx, OSS)
    elif by_hand == "area_condition_back":
        await _condition(db_tx, AREA, ["bali"])
    else:
        await db_tx.execute("DELETE FROM situation_questions WHERE key = $1", AREA)
    await _writes_nothing(db_tx)


@pytest.mark.asyncio
@pytest.mark.parametrize("answered", [False, True])
async def test_the_rollback_of_477_after_478_writes_nothing(db_tx, monkeypatch, answered) -> None:
    await _armed(db_tx, monkeypatch)
    if answered:
        practice = await _practice(db_tx, SETUP)
        await _answer_all(db_tx, practice, SUGGESTED[1])
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M477, 1))
    assert await _snapshot(db_tx) == before


@pytest.mark.asyncio
async def test_478_rolled_back_first_lets_477_roll_back_and_both_go_forward_again(
    db_tx, monkeypatch
) -> None:
    await _world(db_tx, monkeypatch)
    before_477 = await _snapshot(db_tx)
    await db_tx.execute(_half(M477, 0))
    await db_tx.execute(_half(M478, 0))
    written = await _snapshot(db_tx)
    await db_tx.execute(_half(M478, 1))
    await db_tx.execute(_half(M477, 1))
    assert await _snapshot(db_tx) == before_477
    await db_tx.execute(_half(M477, 0))
    await db_tx.execute(_half(M478, 0))
    assert await _snapshot(db_tx) == written
