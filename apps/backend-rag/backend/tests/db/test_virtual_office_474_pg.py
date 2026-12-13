"""Migration 474 on a real Postgres: executed on the chain up to 472 in a scratch schema (the
arming of the 472 test), then read by what a practice leads to, the situation write and the client
read, and rolled back. Invented names only.
"""

from __future__ import annotations

import json
from uuid import uuid4

import pytest

from backend.services.crm.card_documents import CardDocumentRefused
from backend.services.crm.practice_cases import Viewer
from backend.services.crm.practice_situation import answer_situation
from backend.services.crm.service_links import (
    decide_link,
    leads_to_for_client,
    leads_to_for_practice,
)
from backend.tests.db.test_alcohol_a_card_472_pg import (
    SCHEMA,
    TABLES,
    USER,
    _arm,
    _half,
    _practice,
    _slots,
    _type_id,
)

M474 = "474_virtual_office_link.sql"
LATER = (
    "442_practice_link_decisions.sql",
    "465_situation_company_questions.sql",
    "466_situation_tax_questions.sql",
    "472_company_alcohol_a_card_and_link_holds.sql",
)
KEY, GROUP, OFFICE = "has_own_premises", "virtual_office", "company_virtual_office"
SETUP, REVISION, VISA = "company_pt_pma", "company_revision", "kitas_investor_2yr_offshore"
QUESTION = (
    "Will the company operate from physical commercial premises, owned or rented, including shared "
    "premises, rather than a virtual office?"
)
CHOICES = [{"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}]
REASON = (
    "For a company without dedicated commercial premises: a virtual office address for its "
    "registration and correspondence. Propose it only after checking the activity and the address "
    "with OSS: the governor of Bali has asked to close PT PMA licensing at virtual offices in Bali "
    "(letter of 28 January 2026), and manufacturing needs physical premises with suitable zoning."
)
ALL_TABLES = (*TABLES, "practice_link_decisions", "practice_link_openings")


async def _world(conn, monkeypatch, *, forward: bool = True, office: bool = True) -> None:
    await _arm(conn, monkeypatch, case=True, without=OFFICE)
    if office:
        await conn.execute(
            "INSERT INTO practice_types (code, name, is_active) VALUES ($1, 'Zz office', true)",
            OFFICE,
        )
    for name in LATER:
        await conn.execute(_half(name, 0))
    await conn.execute(
        "CREATE TABLE companies (id serial PRIMARY KEY, company_name text); "
        "ALTER TABLE practices ADD COLUMN created_at timestamptz NOT NULL DEFAULT now()"
    )
    await conn.execute(_half("428_practice_subject_company.sql", 0))
    if forward:
        await conn.execute(_half(M474, 0))


async def _snapshot(conn) -> dict[str, list[dict]]:
    return {
        table: [dict(r) for r in await conn.fetch(f"SELECT * FROM {SCHEMA}.{table} ORDER BY 1, 2")]
        for table in ALL_TABLES
    }


async def _say(conn, practice: int, value: str | None, source="confirmed", key=KEY) -> None:
    await conn.execute(
        "DELETE FROM practice_situation WHERE practice_id = $1 AND key = $2", practice, key
    )
    if value:
        await conn.execute(
            "INSERT INTO practice_situation (practice_id, key, value, source) "
            "VALUES ($1, $2, $3, $4)",
            practice,
            key,
            value,
            source,
        )


async def _read(conn, practice: int) -> tuple[dict[str, dict], dict[str, dict]]:
    read = await leads_to_for_practice(conn, practice, with_periods=False)
    return (
        {link["to"]["key"]: link for link in read["links"]},
        {q["key"]: q for q in read["questions"]},
    )


async def _link_id(conn) -> int:
    return await conn.fetchval("SELECT id FROM service_links WHERE to_group = $1", GROUP)


# ------------------------------------------------------------------ forward


@pytest.mark.asyncio
async def test_forward_adds_exactly_five_rows_and_a_second_one_nothing(db_tx, monkeypatch) -> None:
    await _world(db_tx, monkeypatch, forward=False)
    practice = await _practice(db_tx, SETUP)
    await _say(db_tx, practice, "yes", key="runs_food_outlet")
    await db_tx.execute(
        "INSERT INTO practice_required_documents (practice_id, document_type, document_label) "
        "VALUES ($1, 'zz_paper', 'Zz paper')",
        practice,
    )
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M474, 0))
    after = await _snapshot(db_tx)

    for table, rows in before.items():
        assert all(row in after[table] for row in rows), table
    added = {
        table: [row for row in rows if row not in before[table]]
        for table, rows in after.items()
        if len(rows) != len(before[table])
    }
    assert sum(len(after[t]) - len(before[t]) for t in ALL_TABLES) == 5
    (question,) = added.pop("situation_questions")
    question["answers"] = json.loads(question["answers"])
    (link,) = added.pop("service_links")
    link_id = link.pop("id")
    assert question == {
        "key": KEY,
        "question": QUESTION,
        "answers": CHOICES,
        "fact_of": "practice",
        "sort_order": 40,
        "active": True,
    }
    assert link == {
        "from_group": "company_setup",
        "to_group": GROUP,
        "one_per": "case",
        "period": None,
        "earliest": None,
        "needs_document_type": None,
        "reason": REASON,
        "source": "house",
        "sort_order": 20,
        "active": True,
    }
    assert added == {
        "service_groups": [{"key": GROUP, "label": "Virtual office"}],
        "service_group_members": [
            {"group_key": GROUP, "practice_type_id": await _type_id(db_tx, OFFICE)}
        ],
        "service_link_conditions": [{"link_id": link_id, "key": KEY, "answers": ["no"]}],
    }
    after = await _snapshot(db_tx)
    await db_tx.execute(_half(M474, 0))
    assert await _snapshot(db_tx) == after


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "by_hand",
    [
        "INSERT INTO situation_questions (key, question, answers, fact_of, sort_order) VALUES "
        "('has_own_premises', 'Zz own question?', "
        '\'[{"value": "a", "label": "A"}, {"value": "b", "label": "B"}]\', \'company\', 90)',
        "INSERT INTO service_groups (key, label) VALUES ('virtual_office', 'Zz own group')",
    ],
    ids=["question", "group"],
)
async def test_what_someone_wrote_by_hand_stops_the_whole_write(
    db_tx, monkeypatch, by_hand
) -> None:
    await _world(db_tx, monkeypatch, forward=False)
    await db_tx.execute(by_hand)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M474, 0))
    assert await _snapshot(db_tx) == before


@pytest.mark.asyncio
async def test_a_database_without_the_code_gets_no_member_and_lists_nothing(
    db_tx, monkeypatch
) -> None:
    await _world(db_tx, monkeypatch, office=False)
    assert (
        await db_tx.fetchval(
            "SELECT count(*) FROM service_group_members WHERE group_key = $1", GROUP
        )
        == 0
    )
    assert await db_tx.fetchval("SELECT question FROM situation_questions WHERE key = $1", KEY) == (
        QUESTION
    )
    assert await db_tx.fetchval("SELECT label FROM service_groups WHERE key = $1", GROUP)
    assert await db_tx.fetchval(
        "SELECT answers FROM service_link_conditions WHERE link_id = $1 AND key = $2",
        await _link_id(db_tx),
        KEY,
    ) == ["no"]
    links, questions = await _read(db_tx, await _practice(db_tx, SETUP))
    assert "investor_permit" in links
    assert GROUP not in links
    assert KEY not in questions


# ------------------------------------------------------------------ the readers


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("value", "source", "applies"),
    [
        (None, "confirmed", "unknown"),
        ("no", "confirmed", "yes"),
        ("yes", "confirmed", "no"),
        ("no", "proposed", "unknown"),
    ],
)
async def test_the_read_of_a_set_up(db_tx, monkeypatch, value, source, applies) -> None:
    await _world(db_tx, monkeypatch)
    practice = await _practice(db_tx, SETUP)
    await _say(db_tx, practice, value, source)
    links, questions = await _read(db_tx, practice)
    link = links[GROUP]
    assert list(links)[-1] == GROUP
    assert link["applies"] == applies
    assert [t["code"] for t in link["to"]["types"]] == [OFFICE]
    assert questions[KEY] == {
        "key": KEY,
        "question": QUESTION,
        "fact_of": "practice",
        "answers": CHOICES,
        "value": value,
        "source": source if value else None,
    }


@pytest.mark.asyncio
async def test_the_answer_is_taken_without_a_card_row_and_only_after_474(
    db_tx, monkeypatch
) -> None:
    await _world(db_tx, monkeypatch, forward=False)
    practice = await _practice(db_tx, SETUP)
    with pytest.raises(CardDocumentRefused) as refused:
        await answer_situation(db_tx, practice, KEY, "no", USER)
    assert refused.value.code == "not_a_question"
    await db_tx.execute(_half(M474, 0))
    assert await answer_situation(db_tx, practice, KEY, "no", USER) == {
        "key": KEY,
        "value": "no",
        "added": [],
        "no_longer_applies": [],
    }
    assert await _slots(db_tx, practice) == []
    links, _ = await _read(db_tx, practice)
    assert links[GROUP]["applies"] == "yes"


@pytest.mark.asyncio
async def test_the_other_links_of_a_set_up_keep_their_state(db_tx, monkeypatch) -> None:
    await _world(db_tx, monkeypatch, forward=False)
    practice = await _practice(db_tx, SETUP)
    await _say(db_tx, practice, "yes", key="runs_food_outlet")
    before = {key: link["applies"] for key, link in (await _read(db_tx, practice))[0].items()}
    assert before["hygiene_certificate"] == "yes"
    assert before["investor_permit"] == "unknown"
    await db_tx.execute(_half(M474, 0))
    for value in (None, "yes", "no"):
        await _say(db_tx, practice, value)
        links, _ = await _read(db_tx, practice)
        assert {k: v["applies"] for k, v in links.items() if k != GROUP} == before


@pytest.mark.asyncio
@pytest.mark.parametrize("code", [REVISION, VISA])
async def test_other_services_get_neither_the_question_nor_the_link(
    db_tx, monkeypatch, code
) -> None:
    await _world(db_tx, monkeypatch)
    practice = await _practice(db_tx, code)
    links, questions = await _read(db_tx, practice)
    assert GROUP not in links
    assert KEY not in questions
    with pytest.raises(CardDocumentRefused):
        await answer_situation(db_tx, practice, KEY, "no", USER)


@pytest.mark.asyncio
async def test_the_client_read_is_missing_then_covered(db_tx, monkeypatch) -> None:
    await _world(db_tx, monkeypatch)
    # Period links need the periods tables, which this chain does not build.
    await db_tx.execute("UPDATE service_links SET active = false WHERE one_per = 'period'")
    client = await db_tx.fetchval(
        "INSERT INTO clients (full_name) VALUES ('Zz client') RETURNING id"
    )
    company = await db_tx.fetchval(
        "INSERT INTO companies (company_name) VALUES ('Zz company') RETURNING id"
    )

    async def about_the_company(code: str) -> int:
        practice = await _practice(db_tx, code)
        await db_tx.execute("UPDATE practices SET client_id = $1 WHERE id = $2", client, practice)
        await db_tx.execute(
            "INSERT INTO practice_subject_company (practice_id, company_id, set_by) "
            "VALUES ($1, $2, $3)",
            practice,
            company,
            USER,
        )
        return practice

    async def rows() -> list[dict]:
        read = await leads_to_for_client(
            db_tx, client, viewer=Viewer(owners=None, can_change=lambda _c, _a: True)
        )
        return [row for row in read["rows"] if row["to"]["key"] == GROUP]

    setup = await about_the_company(SETUP)
    assert await rows() == []
    await answer_situation(db_tx, setup, KEY, "no", USER)
    (row,) = await rows()
    assert (row["state"], row["reason"], row["has"]) == ("missing", REASON, [])
    assert row["company"] == {"id": company, "name": "Zz company"}
    assert [source["practice_id"] for source in row["from"]] == [setup]
    office = await about_the_company(OFFICE)
    (row,) = await rows()
    assert row["state"] == "covered"
    assert [has["practice_id"] for has in row["has"]] == [office]


# ------------------------------------------------------------------ the rollback


@pytest.mark.asyncio
@pytest.mark.parametrize("answered", [False, True])
async def test_rollback_of_an_unused_link_restores_the_state_before(
    db_tx, monkeypatch, answered
) -> None:
    await _world(db_tx, monkeypatch, forward=False)
    practice = await _practice(db_tx, SETUP)
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M474, 0))
    if answered:
        await answer_situation(db_tx, practice, KEY, "no", USER)
    for _ in range(2):
        await db_tx.execute(_half(M474, 1))
        assert await _snapshot(db_tx) == before
    await db_tx.execute(_half(M474, 0))
    links, _questions = await _read(db_tx, practice)
    assert links[GROUP]["applies"] == "unknown"


@pytest.mark.asyncio
@pytest.mark.parametrize("use", ["decision", "opening"])
async def test_rollback_switches_off_a_link_a_practice_has_used(db_tx, monkeypatch, use) -> None:
    await _world(db_tx, monkeypatch)
    practice = await _practice(db_tx, SETUP)
    await answer_situation(db_tx, practice, KEY, "no", USER)
    link_id = await _link_id(db_tx)
    if use == "decision":
        await decide_link(db_tx, practice, link_id, "later", None, USER)
    else:
        await db_tx.execute(
            "INSERT INTO practice_link_openings "
            "(practice_id, link_id, request_id, opened_practice_id, opened_by) "
            "VALUES ($1, $2, $3, $4, $5)",
            practice,
            link_id,
            uuid4(),
            await _practice(db_tx, OFFICE),
            USER,
        )
    expected = await _snapshot(db_tx)
    for link in expected["service_links"]:
        if link["id"] == link_id:
            link["active"] = False
    await db_tx.execute(_half(M474, 1))
    assert await _snapshot(db_tx) == expected
    await db_tx.execute(_half(M474, 0))
    assert await _snapshot(db_tx) == expected


@pytest.mark.asyncio
async def test_rollback_leaves_a_reworded_link_as_it_is(db_tx, monkeypatch) -> None:
    await _world(db_tx, monkeypatch)
    await db_tx.execute(
        "UPDATE service_links SET reason = 'Zz reworded.' WHERE to_group = $1", GROUP
    )
    before = await _snapshot(db_tx)
    await db_tx.execute(_half(M474, 1))
    assert await _snapshot(db_tx) == before
