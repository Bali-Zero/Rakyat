"""The write of the situation of a practice (D2b) on a real Postgres: an answer confirms a fact about
the case and puts on the practice the card rows it turns on.

Migrations 396, 405, 406, 408, 409, 411 and 413 are executed in a scratch schema first on the search
path, together with ``practice_types``, ``practices`` and ``practice_required_documents``: no
catalogue code is ever written to a public table, whatever the database already holds. The one
case on the real public tables inserts nothing. The concurrency case needs committed rows and
drops its own schema when it ends. Invented names only; the expectations are literals written here.
"""

from __future__ import annotations

import asyncio
import json
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

import asyncpg
import pytest
from fastapi import HTTPException

from backend.app.core.config import settings
from backend.app.routers.crm_practices import (
    CardDocumentAdd,
    RequiredDocumentCreate,
    SituationAnswer,
    add_document_from_card,
    add_required_document,
    put_practice_situation,
)
from backend.services.crm.card_documents import CardDocumentRefused, add_card_document
from backend.services.crm.practice_situation import answer_situation, situation_for_practice
from backend.services.crm.service_cards import seed_required_documents_from_card

BACKEND = Path(__file__).resolve().parents[2]
MIGRATIONS = BACKEND / "db" / "migrations_v2"
FIXTURES = BACKEND / "tests" / "unit" / "services" / "crm" / "fixtures"
MARK = "-- === ROLLBACK ==="
SCHEMA = "zz_situation_write"
REAL_SCHEMA = "zz_situation_write_real"
CONCURRENT_SCHEMA = "zz_situation_write_conc"
ROUTE_SCHEMA = "zz_situation_write_route"
MIGRATION_FILES = (
    "396_service_cards.sql",
    "405_service_cards_held_batch_1.sql",
    "406_service_cards_batch_1_followup.sql",
    "408_service_cards_held_batch_2.sql",
    "409_service_cards_wording.sql",
    "411_service_cards_batch_3.sql",
    "413_situation.sql",
    "441_service_links.sql",  # the write now asks the links (D5a): their tables must exist
)
CARD_FIXTURES = (
    "visa_cards_seed.json",
    "visa_cards_batch1.json",
    "visa_cards_batch1_followup.json",
    "visa_cards_batch2.json",
    "visa_cards_batch3.json",
)
CODES = sorted(
    {
        card["code"]
        for name in CARD_FIXTURES
        for card in json.loads((FIXTURES / name).read_text(encoding="utf-8"))["cards"]
    }
)
PAIRS = [
    (row["code"], row["document_type"], cond["key"])
    for row in json.loads((FIXTURES / "situation_413.json").read_text(encoding="utf-8"))[
        "conditions"
    ]
    for cond in row["conditions"]
]
ARMED = ",".join(CODES)
OTHER = "other_epo"
MERP = "kitap_dependent_merp"
INTERN = "visa_c22_internship_60d"
USER = "staff@example.test"
OLD = "2020-01-01 00:00:00+00"
OLD_AT = datetime(2020, 1, 1, tzinfo=timezone.utc)

DDL = """
CREATE TABLE {s}.practice_types (id serial PRIMARY KEY, code varchar UNIQUE, is_active boolean);
CREATE TABLE {s}.practices (
    id serial PRIMARY KEY,
    practice_type_id integer REFERENCES {s}.practice_types(id),
    status varchar(50) NOT NULL DEFAULT 'in_progress',
    client_notification_sent boolean DEFAULT false,
    created_by varchar(255),
    assigned_to varchar(255),
    updated_at timestamptz DEFAULT now()
);
CREATE TABLE {s}.practice_required_documents (
    id serial PRIMARY KEY,
    practice_id integer NOT NULL REFERENCES {s}.practices(id) ON DELETE CASCADE,
    document_type varchar(50) NOT NULL,
    document_label varchar(100) NOT NULL,
    description text,
    is_required boolean DEFAULT true,
    uploaded_by_client boolean DEFAULT false,
    uploaded_file_id integer,
    uploaded_at timestamptz,
    client_notes text,
    team_member_notes text,
    status varchar(20) DEFAULT 'pending',
    created_by varchar(255),
    created_at timestamptz DEFAULT now(),
    updated_at timestamptz DEFAULT now(),
    UNIQUE (practice_id, document_type)
);
"""


def _forward(name: str) -> str:
    return (MIGRATIONS / name).read_text(encoding="utf-8").split(MARK)[0]


async def _build(conn: asyncpg.Connection, schema: str) -> None:
    await conn.execute(f"CREATE SCHEMA {schema}")
    await conn.execute(f"SET LOCAL search_path TO {schema}, public")
    await conn.execute(DDL.format(s=schema))
    await conn.executemany(
        f"INSERT INTO {schema}.practice_types (code, is_active) VALUES ($1, true)",
        [(code,) for code in CODES],
    )
    for name in MIGRATION_FILES:
        await conn.execute(_forward(name))


async def _world(conn: asyncpg.Connection, monkeypatch) -> None:
    await _build(conn, SCHEMA)
    monkeypatch.setattr(settings, "service_cards_seeding_codes", ARMED)


async def _practice(conn: asyncpg.Connection, code: str, status: str = "in_progress") -> int:
    return await conn.fetchval(
        f"INSERT INTO {SCHEMA}.practices (practice_type_id, status) "
        f"VALUES ((SELECT id FROM {SCHEMA}.practice_types WHERE code = $1), $2) RETURNING id",
        code,
        status,
    )


async def _slots(conn, practice: int) -> list[str]:
    rows = await conn.fetch(
        "SELECT document_type FROM practice_required_documents WHERE practice_id = $1 ORDER BY id",
        practice,
    )
    return [r["document_type"] for r in rows]


async def _rewind(conn, practice: int) -> None:
    """NOW() is constant in the test transaction: park the practice in the past, notified."""
    await conn.execute(
        f"UPDATE practices SET updated_at = '{OLD}', client_notification_sent = true WHERE id = $1",
        practice,
    )


async def _practice_row(conn, practice: int) -> tuple:
    row = await conn.fetchrow(
        "SELECT status, client_notification_sent, updated_at, created_by, practice_type_id "
        "FROM practices WHERE id = $1",
        practice,
    )
    return tuple(row.values()) if row else ()


async def _put(conn, practice: int, key: str, value: str) -> dict:
    return await answer_situation(conn, practice, key, value, USER)


def _keys(result: dict) -> list[str]:
    return [slot["document_type"] for slot in result["added"]]


def _offered(situation: dict, key: str, answer: str) -> list[str]:
    (question,) = [q for q in situation["questions"] if q["key"] == key]
    return [a["document_type"] for a in question["adds"][answer]]


FAMILY_SPOUSE = ["marriage_certificate", "family_member_passport", "family_member_permit"]
HOST_COMPANY = [
    "company_deed",
    "establishment_decree",
    "company_npwp",
    "company_nib",
    "company_profile",
    "director_passport",
    "director_photo",
    "company_letterhead",
]


# ------------------------------------------------------------------ what an answer adds


@pytest.mark.asyncio
async def test_a_family_answer_adds_its_rows_in_card_order_and_the_child_adds_one_more(
    db_tx, monkeypatch
) -> None:
    await _world(db_tx, monkeypatch)
    practice = await _practice(db_tx, OTHER)
    await _rewind(db_tx, practice)
    first = await _put(db_tx, practice, "holder_permit_kind", "family_spouse")
    assert _keys(first) == FAMILY_SPOUSE
    assert first["no_longer_applies"] == []
    assert (first["key"], first["value"]) == ("holder_permit_kind", "family_spouse")
    assert await _slots(db_tx, practice) == FAMILY_SPOUSE
    _status, notified, touched, *_ = await _practice_row(db_tx, practice)
    assert notified is False and touched > OLD_AT
    read = await situation_for_practice(db_tx, practice)
    (permit,) = read["questions"]
    assert (permit["value"], permit["source"]) == ("family_spouse", "confirmed")
    assert permit["adds"]["family_spouse"] == []
    assert _offered(read, "holder_permit_kind", "family_child") == ["birth_certificate"]

    await _rewind(db_tx, practice)
    second = await _put(db_tx, practice, "holder_permit_kind", "family_child")
    assert _keys(second) == ["birth_certificate"]
    assert await _slots(db_tx, practice) == [*FAMILY_SPOUSE, "birth_certificate"]
    _status, notified, touched, *_ = await _practice_row(db_tx, practice)
    assert notified is False and touched > OLD_AT
    read = await situation_for_practice(db_tx, practice)
    assert _offered(read, "holder_permit_kind", "family_child") == []
    assert _offered(read, "holder_permit_kind", "family_spouse") == []


@pytest.mark.asyncio
async def test_a_limited_work_permit_adds_both_work_rows_a_permanent_one_adds_one(
    db_tx, monkeypatch
) -> None:
    await _world(db_tx, monkeypatch)
    limited = await _put(db_tx, await _practice(db_tx, OTHER), "holder_permit_kind", "limited_work")
    assert _keys(limited) == ["work_permit_rptka", "dkptka_payment_proof"]
    permanent = await _put(
        db_tx, await _practice(db_tx, OTHER), "holder_permit_kind", "permanent_work"
    )
    assert _keys(permanent) == ["dkptka_payment_proof"]


@pytest.mark.asyncio
async def test_the_label_and_the_client_text_of_a_slot_are_the_cards(db_tx, monkeypatch) -> None:
    await _world(db_tx, monkeypatch)
    practice = await _practice(db_tx, OTHER)
    card = {
        r["document_type"]: (r["label"], r["client_text"])
        for r in await db_tx.fetch(
            "SELECT d.document_type, d.label, d.client_text FROM service_card_documents d "
            "JOIN practice_types pt ON pt.id = d.practice_type_id WHERE pt.code = $1",
            OTHER,
        )
    }
    result = await _put(db_tx, practice, "holder_permit_kind", "investor")
    assert _keys(result) == ["establishment_decree", "company_nib", "company_npwp"]
    for slot in result["added"]:
        assert (slot["document_label"], slot["description"]) == card[slot["document_type"]]
        assert slot["is_required"] is True and slot["created_by"] == USER
        assert slot["practice_id"] == practice
    stored = await db_tx.fetch(
        "SELECT * FROM practice_required_documents WHERE practice_id = $1", practice
    )
    assert "only when" not in json.dumps([dict(r) for r in stored], default=str)


@pytest.mark.asyncio
async def test_the_added_slots_follow_the_card_order_not_the_order_of_the_row_ids(
    db_tx, monkeypatch
) -> None:
    await _world(db_tx, monkeypatch)
    # In the list the card order equals the id order: exchange the position of two rows so that
    # an ORDER BY on the id cannot give the answer.
    await db_tx.execute(
        "UPDATE service_card_documents d SET sort_order = CASE d.document_type "
        "WHEN 'establishment_decree' THEN s.last WHEN 'company_npwp' THEN s.first END "
        "FROM practice_types pt, "
        "LATERAL (SELECT min(x.sort_order) AS first, max(x.sort_order) AS last "
        "         FROM service_card_documents x WHERE x.practice_type_id = pt.id "
        "         AND x.document_type IN ('establishment_decree', 'company_npwp')) s "
        "WHERE pt.id = d.practice_type_id AND pt.code = $1 "
        "AND d.document_type IN ('establishment_decree', 'company_npwp')",
        OTHER,
    )
    practice = await _practice(db_tx, OTHER)
    result = await _put(db_tx, practice, "holder_permit_kind", "investor")
    assert _keys(result) == ["company_npwp", "company_nib", "establishment_decree"]
    assert await _slots(db_tx, practice) == ["company_npwp", "company_nib", "establishment_decree"]


@pytest.mark.asyncio
async def test_the_two_key_row_waits_for_both_answers_in_either_order(db_tx, monkeypatch) -> None:
    await _world(db_tx, monkeypatch)
    first = await _practice(db_tx, MERP)
    assert _keys(await _put(db_tx, first, "family_tie", "child")) == []
    assert await _slots(db_tx, first) == []
    assert _keys(await _put(db_tx, first, "applicant_age", "unmarried_minor")) == [
        "birth_certificate"
    ]

    second = await _practice(db_tx, MERP)
    assert _keys(await _put(db_tx, second, "family_tie", "child")) == []
    both = await _put(db_tx, second, "applicant_age", "married_minor")
    assert _keys(both) == ["integration_statement", "birth_certificate"]

    third = await _practice(db_tx, MERP)
    await _put(db_tx, third, "family_tie", "child")
    adult = await _put(db_tx, third, "applicant_age", "adult")
    assert _keys(adult) == ["integration_statement"]
    assert "birth_certificate" not in await _slots(db_tx, third)

    other_order = await _practice(db_tx, MERP)
    assert _keys(await _put(db_tx, other_order, "applicant_age", "unmarried_minor")) == []
    assert _keys(await _put(db_tx, other_order, "family_tie", "child")) == ["birth_certificate"]


@pytest.mark.asyncio
async def test_a_proposed_answer_never_satisfies_the_other_key(db_tx, monkeypatch) -> None:
    await _world(db_tx, monkeypatch)
    practice = await _practice(db_tx, MERP)
    await db_tx.execute(
        "INSERT INTO practice_situation (practice_id, key, value, source) "
        "VALUES ($1, 'applicant_age', 'unmarried_minor', 'proposed')",
        practice,
    )
    result = await _put(db_tx, practice, "family_tie", "child")
    assert _keys(result) == []
    assert await _slots(db_tx, practice) == []


@pytest.mark.asyncio
async def test_the_internship_card_adds_the_host_company_papers_or_nothing(
    db_tx, monkeypatch
) -> None:
    await _world(db_tx, monkeypatch)
    yes = await _practice(db_tx, INTERN)
    added = await _put(db_tx, yes, "host_company_sponsors", "yes")
    assert _keys(added) == HOST_COMPANY
    assert await _slots(db_tx, yes) == HOST_COMPANY

    no = await _practice(db_tx, INTERN)
    await _rewind(db_tx, no)
    before = await _practice_row(db_tx, no)
    declined = await _put(db_tx, no, "host_company_sponsors", "no")
    assert declined["added"] == [] and await _slots(db_tx, no) == []
    assert await _practice_row(db_tx, no) == before


# ------------------------------------------------------------------ an answer adds, never removes


@pytest.mark.asyncio
async def test_the_same_answer_twice_adds_nothing_and_leaves_the_practice_alone(
    db_tx, monkeypatch
) -> None:
    await _world(db_tx, monkeypatch)
    practice = await _practice(db_tx, OTHER)
    await _put(db_tx, practice, "holder_permit_kind", "family_spouse")
    await _rewind(db_tx, practice)
    before = await _practice_row(db_tx, practice)
    await db_tx.execute(
        "UPDATE practice_situation SET answered_at = answered_at - interval '1 day' "
        "WHERE practice_id = $1",
        practice,
    )
    stamp = await db_tx.fetchval(
        "SELECT answered_at FROM practice_situation WHERE practice_id = $1", practice
    )
    again = await answer_situation(
        db_tx, practice, "holder_permit_kind", "family_spouse", "second@example.test"
    )
    assert again["added"] == []
    assert await _practice_row(db_tx, practice) == before
    row = await db_tx.fetchrow(
        "SELECT value, source, answered_by, answered_at FROM practice_situation "
        "WHERE practice_id = $1",
        practice,
    )
    assert (row["value"], row["source"], row["answered_by"]) == (
        "family_spouse",
        "confirmed",
        "second@example.test",
    )
    assert row["answered_at"] > stamp
    assert await _slots(db_tx, practice) == FAMILY_SPOUSE
    assert await db_tx.fetchval("SELECT count(*) FROM practice_situation") == 1


@pytest.mark.asyncio
async def test_changing_an_answer_adds_the_new_rows_and_reports_the_old_ones(
    db_tx, monkeypatch
) -> None:
    await _world(db_tx, monkeypatch)
    practice = await _practice(db_tx, OTHER)
    await _put(db_tx, practice, "holder_permit_kind", "family_spouse")
    # Two kinds of "has a file": the client uploaded through the slot, or a document is linked.
    await db_tx.execute(
        "UPDATE practice_required_documents SET uploaded_by_client = true "
        "WHERE practice_id = $1 AND document_type = 'family_member_passport'",
        practice,
    )
    await db_tx.execute(
        "UPDATE practice_required_documents SET uploaded_file_id = 41 "
        "WHERE practice_id = $1 AND document_type = 'family_member_permit'",
        practice,
    )
    frozen = await db_tx.fetch(
        "SELECT * FROM practice_required_documents WHERE practice_id = $1 "
        "AND document_type IN ('family_member_passport', 'family_member_permit') ORDER BY id",
        practice,
    )
    # Each of the two is the ONLY thing that says "has a file": both stay pending, so neither the
    # status test nor the other half of the file test can hide the half under test.
    assert [(r["uploaded_by_client"], r["uploaded_file_id"], r["status"]) for r in frozen] == [
        (True, None, "pending"),
        (False, 41, "pending"),
    ]
    label = await db_tx.fetchval(
        "SELECT document_label FROM practice_required_documents "
        "WHERE practice_id = $1 AND document_type = 'marriage_certificate'",
        practice,
    )
    changed = await _put(db_tx, practice, "holder_permit_kind", "investor")
    assert _keys(changed) == ["establishment_decree", "company_nib", "company_npwp"]
    assert await _slots(db_tx, practice) == [
        *FAMILY_SPOUSE,
        "establishment_decree",
        "company_nib",
        "company_npwp",
    ]
    assert changed["no_longer_applies"] == [
        {"document_type": "marriage_certificate", "label": label}
    ]
    now = await db_tx.fetch(
        "SELECT * FROM practice_required_documents WHERE practice_id = $1 "
        "AND document_type IN ('family_member_passport', 'family_member_permit') ORDER BY id",
        practice,
    )
    assert [dict(r) for r in now] == [dict(r) for r in frozen]
    read = await situation_for_practice(db_tx, practice)
    (permit,) = read["questions"]
    assert (permit["value"], permit["source"]) == ("investor", "confirmed")


@pytest.mark.asyncio
async def test_a_slot_staff_marked_by_hand_is_never_reported_even_with_no_file_column(
    db_tx, monkeypatch
) -> None:
    await _world(db_tx, monkeypatch)
    practice = await _practice(db_tx, OTHER)
    await _put(db_tx, practice, "holder_permit_kind", "family_spouse")
    # The paper arrived another way: staff set the status by hand, both file columns stay empty.
    for document_type, status in (
        ("marriage_certificate", "verified"),
        ("family_member_passport", "uploaded"),
    ):
        await db_tx.execute(
            "UPDATE practice_required_documents SET status = $3 "
            "WHERE practice_id = $1 AND document_type = $2",
            practice,
            document_type,
            status,
        )
    marked = await db_tx.fetch(
        "SELECT * FROM practice_required_documents WHERE practice_id = $1 "
        "AND document_type IN ('marriage_certificate', 'family_member_passport') ORDER BY id",
        practice,
    )
    assert all(r["uploaded_by_client"] is False and r["uploaded_file_id"] is None for r in marked)
    label = await db_tx.fetchval(
        "SELECT document_label FROM practice_required_documents "
        "WHERE practice_id = $1 AND document_type = 'family_member_permit'",
        practice,
    )
    changed = await _put(db_tx, practice, "holder_permit_kind", "investor")
    # Only the slot still pending is reported: the list is not empty for want of candidates.
    assert changed["no_longer_applies"] == [
        {"document_type": "family_member_permit", "label": label}
    ]
    now = await db_tx.fetch(
        "SELECT * FROM practice_required_documents WHERE practice_id = $1 "
        "AND document_type IN ('marriage_certificate', 'family_member_passport') ORDER BY id",
        practice,
    )
    assert [dict(r) for r in now] == [dict(r) for r in marked]


@pytest.mark.asyncio
async def test_a_slot_removed_by_hand_comes_back_only_with_its_own_question(
    db_tx, monkeypatch
) -> None:
    await _world(db_tx, monkeypatch)
    practice = await _practice(db_tx, MERP)
    assert _keys(await _put(db_tx, practice, "applicant_age", "adult")) == ["integration_statement"]
    await db_tx.execute(
        "DELETE FROM practice_required_documents "
        "WHERE practice_id = $1 AND document_type = 'integration_statement'",
        practice,
    )
    other = await _put(db_tx, practice, "sponsor_id_area", "outside_bali")
    assert _keys(other) == ["domicile_letter"]
    assert await _slots(db_tx, practice) == ["domicile_letter"]
    back = await _put(db_tx, practice, "applicant_age", "adult")
    assert _keys(back) == ["integration_statement"]


@pytest.mark.asyncio
async def test_a_row_already_on_the_practice_is_neither_doubled_nor_rewritten(
    db_tx, monkeypatch
) -> None:
    await _world(db_tx, monkeypatch)
    practice = await _practice(db_tx, OTHER)
    await add_card_document(db_tx, practice, "marriage_certificate", "one-click@example.test")
    await db_tx.execute(
        "UPDATE practice_required_documents SET document_label = 'Own label', "
        "description = 'Own text', team_member_notes = 'seen' "
        "WHERE practice_id = $1 AND document_type = 'marriage_certificate'",
        practice,
    )
    before = await db_tx.fetchrow(
        "SELECT * FROM practice_required_documents "
        "WHERE practice_id = $1 AND document_type = 'marriage_certificate'",
        practice,
    )
    result = await _put(db_tx, practice, "holder_permit_kind", "family_spouse")
    assert _keys(result) == ["family_member_passport", "family_member_permit"]
    assert await _slots(db_tx, practice) == [
        "marriage_certificate",
        "family_member_passport",
        "family_member_permit",
    ]
    after = await db_tx.fetchrow(
        "SELECT * FROM practice_required_documents "
        "WHERE practice_id = $1 AND document_type = 'marriage_certificate'",
        practice,
    )
    assert dict(after) == dict(before)


@pytest.mark.asyncio
async def test_between_the_two_confirmations_the_read_says_what_is_still_missing(
    db_tx, monkeypatch
) -> None:
    await _world(db_tx, monkeypatch)
    practice = await _practice(db_tx, MERP)

    def needs(read: dict, key: str, answer: str) -> dict[str, list[str]]:
        (question,) = [q for q in read["questions"] if q["key"] == key]
        return {a["document_type"]: a["also_needs"] for a in question["adds"][answer]}

    before = await situation_for_practice(db_tx, practice)
    assert needs(before, "applicant_age", "unmarried_minor") == {
        "birth_certificate": ["family_tie"]
    }

    await _put(db_tx, practice, "family_tie", "child")
    read = await situation_for_practice(db_tx, practice)
    # The age answers of a minor now add the birth certificate with nothing else to wait for.
    assert needs(read, "applicant_age", "unmarried_minor") == {"birth_certificate": []}
    assert needs(read, "applicant_age", "married_minor")["birth_certificate"] == []
    # The confirmed tie still lists the row, and says it waits for the age and nothing else.
    assert needs(read, "family_tie", "child")["birth_certificate"] == ["applicant_age"]
    assert await _slots(db_tx, practice) == []


# ------------------------------------------------------------------ one answer, all or nothing


@pytest.mark.asyncio
async def test_a_failure_on_the_second_slot_leaves_the_whole_footprint_as_it_was(
    db_tx, monkeypatch
) -> None:
    await _world(db_tx, monkeypatch)
    await db_tx.execute(
        """
        CREATE FUNCTION zz_refuse_nib() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.document_type = 'company_nib' THEN RAISE EXCEPTION 'zz_refused'; END IF;
            RETURN NEW;
        END $$
        """
    )
    await db_tx.execute(
        "CREATE TRIGGER zz_refuse_nib BEFORE INSERT ON practice_required_documents "
        "FOR EACH ROW EXECUTE FUNCTION zz_refuse_nib()"
    )
    practice = await _practice(db_tx, OTHER)
    await _rewind(db_tx, practice)
    before = await _footprint(db_tx, practice)
    # The investor answer inserts establishment_decree first, then company_nib, which fails.
    with pytest.raises(asyncpg.PostgresError, match="zz_refused"):
        await _put(db_tx, practice, "holder_permit_kind", "investor")
    assert await _footprint(db_tx, practice) == before
    answers = await db_tx.fetchval(
        "SELECT count(*) FROM practice_situation WHERE practice_id = $1", practice
    )
    assert before[1] == [] and answers == 0
    assert (await _practice_row(db_tx, practice))[1:3] == (True, OLD_AT)


@pytest.mark.asyncio
async def test_a_slot_whose_card_row_does_not_name_the_question_is_never_reported(
    db_tx, monkeypatch
) -> None:
    await _world(db_tx, monkeypatch)
    practice = await _practice(db_tx, MERP)
    await add_card_document(db_tx, practice, "birth_certificate", "one-click@example.test")
    adult = await _put(db_tx, practice, "applicant_age", "adult")
    # The row names this question and the answer contradicts it: it is reported.
    assert [r["document_type"] for r in adult["no_longer_applies"]] == ["birth_certificate"]
    # Another question is answered: the row does not name it, so it is not this answer's to report.
    area = await _put(db_tx, practice, "sponsor_id_area", "outside_bali")
    assert _keys(area) == ["domicile_letter"]
    assert area["no_longer_applies"] == []


@pytest.mark.asyncio
async def test_an_answer_that_is_only_proposed_never_contradicts_a_slot(db_tx, monkeypatch) -> None:
    await _world(db_tx, monkeypatch)
    practice = await _practice(db_tx, MERP)
    await add_card_document(db_tx, practice, "birth_certificate", "one-click@example.test")
    await db_tx.execute(
        "INSERT INTO practice_situation (practice_id, key, value, source, answered_by, answered_at) "
        "VALUES ($1, 'applicant_age', 'adult', 'proposed', 'file@example.test', now())",
        practice,
    )
    tie = await _put(db_tx, practice, "family_tie", "child")
    assert tie["added"] == [] and tie["no_longer_applies"] == []
    # Confirmed, the same answer does contradict the slot (the control of this case).
    confirmed = await _put(db_tx, practice, "applicant_age", "adult")
    assert [r["document_type"] for r in confirmed["no_longer_applies"]] == ["birth_certificate"]


@pytest.mark.asyncio
async def test_a_slot_with_no_status_at_all_is_reported_as_untouched(db_tx, monkeypatch) -> None:
    # The real column is ``status varchar DEFAULT 'pending'`` without NOT NULL (legacy directory,
    # ``migrations/037_add_practice_required_docs.sql`` and
    # ``migrations/migration_054_practice_required_documents.sql``; the CHECK of 054 lets a NULL
    # through), so a NULL status can exist. It is not a state that staff set: it is a slot nobody
    # touched.
    await _world(db_tx, monkeypatch)
    practice = await _practice(db_tx, OTHER)
    await _put(db_tx, practice, "holder_permit_kind", "family_spouse")
    await db_tx.execute(
        "UPDATE practice_required_documents SET status = NULL "
        "WHERE practice_id = $1 AND document_type = 'marriage_certificate'",
        practice,
    )
    assert await db_tx.fetchval(
        "SELECT status IS NULL FROM practice_required_documents "
        "WHERE practice_id = $1 AND document_type = 'marriage_certificate'",
        practice,
    )
    changed = await _put(db_tx, practice, "holder_permit_kind", "investor")
    assert [r["document_type"] for r in changed["no_longer_applies"]] == FAMILY_SPOUSE


@pytest.mark.asyncio
async def test_a_slot_that_came_from_seeding_is_not_added_twice_by_an_answer(
    db_tx, monkeypatch
) -> None:
    await _world(db_tx, monkeypatch)
    practice = await _practice(db_tx, MERP)
    type_id = await db_tx.fetchval("SELECT practice_type_id FROM practices WHERE id = $1", practice)
    seeded = await seed_required_documents_from_card(db_tx, practice, type_id, USER)
    assert seeded and seeded > 0
    after_seed = await db_tx.fetch(
        "SELECT * FROM practice_required_documents WHERE practice_id = $1 ORDER BY id", practice
    )
    first = await _put(db_tx, practice, "applicant_age", "adult")
    assert _keys(first) == ["integration_statement"]
    seeded_rows = [dict(r) for r in after_seed]
    now = await db_tx.fetch(
        "SELECT * FROM practice_required_documents WHERE practice_id = $1 ORDER BY id", practice
    )
    assert [dict(r) for r in now][: len(seeded_rows)] == seeded_rows
    # Seeding again and answering again add nothing: the keys are one each.
    await seed_required_documents_from_card(db_tx, practice, type_id, USER)
    assert _keys(await _put(db_tx, practice, "applicant_age", "adult")) == []
    kinds = await _slots(db_tx, practice)
    assert len(kinds) == len(set(kinds)) == len(seeded_rows) + 1


@pytest.mark.asyncio
async def test_answers_recorded_before_a_change_of_practice_type_count_on_the_new_card(
    db_tx, monkeypatch
) -> None:
    # By design: an answer is a fact about the case, kept per practice and key. The new card reads
    # the answers of the keys it shares, so a recorded answer completes a two-key row there.
    await _world(db_tx, monkeypatch)
    practice = await _practice(db_tx, "kitas_dependent_1yr_extend")
    old = await _put(db_tx, practice, "applicant_age", "unmarried_minor")
    assert old["added"] == []
    await db_tx.execute(
        "UPDATE practices SET practice_type_id = "
        "(SELECT id FROM practice_types WHERE code = $2) WHERE id = $1",
        practice,
        MERP,
    )
    read = await situation_for_practice(db_tx, practice)
    (age,) = [q for q in read["questions"] if q["key"] == "applicant_age"]
    assert (age["value"], age["source"]) == ("unmarried_minor", "confirmed")
    # On the new card birth_certificate needs the tie AND a minor: the old answer is the second key.
    tie = await _put(db_tx, practice, "family_tie", "child")
    assert _keys(tie) == ["birth_certificate"]


# ------------------------------------------------------------------ refusals write nothing


async def _footprint(conn, practice: int) -> tuple:
    """Every column of the practice's answers (by key) and of its slots (by id), and the row."""
    answers = await conn.fetch(
        "SELECT * FROM practice_situation WHERE practice_id = $1 ORDER BY key", practice
    )
    slots = await conn.fetch(
        "SELECT * FROM practice_required_documents WHERE practice_id = $1 ORDER BY id", practice
    )
    return (
        [tuple(r.values()) for r in answers],
        [tuple(r.values()) for r in slots],
        await _practice_row(conn, practice),
    )


async def _refused(conn, practice: int, key: str, value: str) -> str:
    before = await _footprint(conn, practice)
    with pytest.raises(CardDocumentRefused) as caught:
        await _put(conn, practice, key, value)
    assert caught.value.message
    assert await _footprint(conn, practice) == before
    return caught.value.code


@pytest.mark.asyncio
async def test_every_refusal_code_writes_nothing(db_tx, monkeypatch) -> None:
    await _world(db_tx, monkeypatch)
    practice = await _practice(db_tx, OTHER)
    # An answer and its slots already exist: a refusal that rewrote any column of them would show.
    await _put(db_tx, practice, "holder_permit_kind", "family_spouse")
    await _rewind(db_tx, practice)

    assert await _refused(db_tx, 2_000_000_000, "holder_permit_kind", "investor") == (
        "practice_not_found"
    )
    closed = await _practice(db_tx, OTHER, "completed")
    await _rewind(db_tx, closed)
    assert await _refused(db_tx, closed, "holder_permit_kind", "investor") == "practice_closed"
    assert await _refused(db_tx, practice, "family_tie", "child") == "not_a_question"
    assert await _refused(db_tx, practice, "zz_unknown_key", "child") == "not_a_question"
    assert await _refused(db_tx, practice, "holder_permit_kind", "none_of_them") == "invalid_answer"
    assert await _refused(db_tx, practice, "holder_permit_kind", "family") == "invalid_answer"

    await db_tx.execute(
        "UPDATE situation_questions SET active = false WHERE key = 'holder_permit_kind'"
    )
    assert await _refused(db_tx, practice, "holder_permit_kind", "investor") == "not_a_question"
    await db_tx.execute(
        "UPDATE situation_questions SET active = true WHERE key = 'holder_permit_kind'"
    )

    await db_tx.execute(
        "UPDATE service_cards sc SET active = false FROM practice_types pt "
        "WHERE pt.id = sc.practice_type_id AND pt.code = $1",
        OTHER,
    )
    assert await _refused(db_tx, practice, "holder_permit_kind", "investor") == "no_card"
    await db_tx.execute(
        "UPDATE service_cards sc SET active = true FROM practice_types pt "
        "WHERE pt.id = sc.practice_type_id AND pt.code = $1",
        OTHER,
    )
    monkeypatch.setattr(settings, "service_cards_seeding_codes", INTERN)
    assert await _refused(db_tx, practice, "holder_permit_kind", "investor") == "no_card"
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "")
    assert await _refused(db_tx, practice, "holder_permit_kind", "investor") == "no_card"


@pytest.mark.asyncio
async def test_a_row_naming_a_switched_off_question_is_never_added_on_any_of_its_keys(
    db_tx, monkeypatch
) -> None:
    await _world(db_tx, monkeypatch)
    await db_tx.execute("UPDATE situation_questions SET active = false WHERE key = 'applicant_age'")
    practice = await _practice(db_tx, MERP)
    assert await _refused(db_tx, practice, "applicant_age", "adult") == "not_a_question"
    # birth_certificate is the only row that names family_tie: with its other key off, the row is
    # a one-click offer again, so the key it alone names is no longer a question either.
    assert await _refused(db_tx, practice, "family_tie", "child") == "not_a_question"
    other = await _put(db_tx, practice, "sponsor_id_area", "outside_bali")
    assert _keys(other) == ["domicile_letter"]
    assert "birth_certificate" not in await _slots(db_tx, practice)


@pytest.mark.asyncio
async def test_the_other_key_switched_off_retires_the_two_key_row_whatever_was_stored(
    db_tx, monkeypatch
) -> None:
    await _world(db_tx, monkeypatch)
    practice = await _practice(db_tx, MERP)
    assert _keys(await _put(db_tx, practice, "family_tie", "child")) == []
    await db_tx.execute("UPDATE situation_questions SET active = false WHERE key = 'family_tie'")
    result = await _put(db_tx, practice, "applicant_age", "married_minor")
    assert _keys(result) == ["integration_statement"]
    assert await _slots(db_tx, practice) == ["integration_statement"]
    assert await _refused(db_tx, practice, "family_tie", "child") == "not_a_question"


# ------------------------------------------------------------------ the tables around the write


@pytest.mark.asyncio
async def test_deleting_a_practice_removes_its_answers_and_the_key_is_a_foreign_key(
    db_tx, monkeypatch
) -> None:
    await _world(db_tx, monkeypatch)
    practice = await _practice(db_tx, OTHER)
    await _put(db_tx, practice, "holder_permit_kind", "investor")
    assert await db_tx.fetchval("SELECT count(*) FROM practice_situation") == 1
    await db_tx.execute("SAVEPOINT s")
    with pytest.raises(asyncpg.ForeignKeyViolationError):
        await db_tx.execute(
            "INSERT INTO practice_situation (practice_id, key, value, source) "
            "VALUES ($1, 'zz_not_a_question', 'a', 'confirmed')",
            practice,
        )
    await db_tx.execute("ROLLBACK TO SAVEPOINT s")
    await db_tx.execute("DELETE FROM practices WHERE id = $1", practice)
    assert await db_tx.fetchval("SELECT count(*) FROM practice_situation") == 0


@pytest.mark.asyncio
async def test_a_practice_without_a_service_type_has_no_situation_and_no_answer(
    db_tx, monkeypatch
) -> None:
    await _world(db_tx, monkeypatch)
    practice = await db_tx.fetchval(
        "INSERT INTO practices (practice_type_id, status) VALUES (NULL, 'in_progress') RETURNING id"
    )
    assert await situation_for_practice(db_tx, practice) == {"available": False, "questions": []}
    assert await _refused(db_tx, practice, "holder_permit_kind", "investor") == "no_card"


# ------------------------------------------------------------------ two answers at once


def _url() -> str:
    return os.environ.get(
        "TEST_DATABASE_URL", "postgresql://nuzantara@localhost:5432/nuzantara_test"
    )


async def _both_waiting_on_a_lock(setup, pids: list[int], tasks: list) -> None:
    """Wait (bounded) until both backends wait on a lock inside the service's own lock query
    (``SELECT status, practice_type_id ... FOR UPDATE`` on the practice), not on the INSERT; fail if an answer ends
    first. Without the service's lock the helper fails by itself, whatever the scheduling."""
    for _ in range(200):
        if any(task.done() for task in tasks):
            raise AssertionError("an answer finished without waiting for the practice lock")
        # The poll runs inside the holder's open transaction, where the statistics snapshot is
        # frozen at the first read: state and query would stay as they were. Read a fresh one.
        await setup.execute("SELECT pg_stat_clear_snapshot()")
        waiting = await setup.fetchval(
            "SELECT count(*) FROM pg_stat_activity "
            "WHERE pid = ANY($1::int[]) AND wait_event_type = 'Lock' "
            "AND query LIKE 'SELECT status, practice_type_id FROM practices WHERE id = $1 FOR UPDATE%'",
            pids,
        )
        if waiting == 2:
            return
        await asyncio.sleep(0.05)
    raise AssertionError("the two answers never both waited on FOR UPDATE of the practice")


@pytest.mark.asyncio
async def test_locked_two_concurrent_answers_on_one_practice_end_with_each_slot_once(
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "service_cards_seeding_codes", ARMED)
    setup = await asyncpg.connect(_url())
    first = second = None
    tasks: list = []
    try:
        await setup.execute(f"DROP SCHEMA IF EXISTS {CONCURRENT_SCHEMA} CASCADE")
        await _build_committed(setup)
        practice = await setup.fetchval(
            f"INSERT INTO {CONCURRENT_SCHEMA}.practices (practice_type_id) "
            f"VALUES ((SELECT id FROM {CONCURRENT_SCHEMA}.practice_types WHERE code = $1)) "
            f"RETURNING id",
            MERP,
        )
        first = await asyncpg.connect(_url())
        second = await asyncpg.connect(_url())
        for conn in (first, second):
            await conn.execute(f"SET search_path TO {CONCURRENT_SCHEMA}, public")
        # The practice row is held locked: both answers are started, and the test proceeds only
        # once the server shows both of them blocked on that lock, so no scheduling decides it.
        holder = setup.transaction()
        await holder.start()
        try:
            await setup.fetchval(
                f"SELECT id FROM {CONCURRENT_SCHEMA}.practices WHERE id = $1 FOR UPDATE", practice
            )
            tasks = [
                asyncio.create_task(_put(first, practice, "family_tie", "child")),
                asyncio.create_task(_put(second, practice, "applicant_age", "unmarried_minor")),
            ]
            await _both_waiting_on_a_lock(
                setup, [first.get_server_pid(), second.get_server_pid()], tasks
            )
        finally:
            await holder.commit()
            outcomes = await asyncio.gather(*tasks, return_exceptions=True)
        for outcome in outcomes:
            if isinstance(outcome, BaseException):
                raise outcome
        assert await _slots(setup, practice) == ["birth_certificate"]
        assert sorted(k for r in outcomes for k in _keys(r)) == ["birth_certificate"]
    finally:
        for conn in (first, second):
            if conn is not None:
                await conn.close()
        await setup.execute(f"DROP SCHEMA IF EXISTS {CONCURRENT_SCHEMA} CASCADE")
        await setup.close()


async def _build_committed(conn: asyncpg.Connection, schema: str = CONCURRENT_SCHEMA) -> None:
    await conn.execute(f"CREATE SCHEMA {schema}")
    await conn.execute(f"SET search_path TO {schema}, public")
    await conn.execute(DDL.format(s=schema))
    await conn.executemany(
        f"INSERT INTO {schema}.practice_types (code, is_active) VALUES ($1, true)",
        [(code,) for code in CODES],
    )
    for name in MIGRATION_FILES:
        await conn.execute(_forward(name))


# ------------------------------------------------------------------ the route decides under the lock

MEMBER_A = "member.a@example.test"
MEMBER_B = "member.b@example.test"
CREATOR_OF = "creator@example.test"


async def _wait_for_the_route_lock(setup, pid: int, task) -> None:
    """Wait (bounded) until the route's backend waits on a lock inside the locked read of
    ``_practice_locked_for_write`` and in no other statement: not the service's own lock, not an
    insert."""
    for _ in range(200):
        if task.done():
            raise AssertionError("the route ended without waiting for the practice lock")
        await setup.execute("SELECT pg_stat_clear_snapshot()")  # fresh, see the helper above
        waiting = await setup.fetchval(
            "SELECT count(*) FROM pg_stat_activity "
            "WHERE pid = $1 AND wait_event_type = 'Lock' "
            "AND query LIKE 'SELECT id, created_by, assigned_to FROM practices "
            "WHERE id = $1 FOR UPDATE%'",
            pid,
        )
        if waiting == 1:
            return
        await asyncio.sleep(0.05)
    await setup.execute("SELECT pg_stat_clear_snapshot()")
    seen = await setup.fetchrow(
        "SELECT state, wait_event_type, wait_event, pg_blocking_pids(pid) AS blocked_by, "
        "left(query, 90) AS query FROM pg_stat_activity WHERE pid = $1",
        pid,
    )
    raise AssertionError(
        f"the route never waited on the locked read of the practice; last seen {seen}"
    )


MEMBER = {
    "id": "id-a",
    "email": MEMBER_A,
    "role": "team",
    "full_name": "Fixture",
    "auth_method": "jwt_header",
}


@asynccontextmanager
async def _route_world(monkeypatch, pool_size: int = 1):
    """A committed scratch schema of its own, a one-connection pool whose connections have it
    first on the search path, and a roster (``team_members``) for the wider scopes. Yields
    ``(setup, pool)``; the schema is dropped when the block ends."""
    monkeypatch.setattr(settings, "service_cards_seeding_codes", ARMED)
    setup = await asyncpg.connect(_url())
    pool = None
    try:
        await setup.execute(f"DROP SCHEMA IF EXISTS {ROUTE_SCHEMA} CASCADE")
        await _build_committed(setup, ROUTE_SCHEMA)
        await setup.execute(
            f"CREATE TABLE {ROUTE_SCHEMA}.team_members "
            f"(email text, role text, department text, active boolean)"
        )
        pool = await asyncpg.create_pool(
            _url(),
            min_size=1,
            max_size=pool_size,
            server_settings={"search_path": f"{ROUTE_SCHEMA},public"},
        )
        yield setup, pool
    finally:
        if pool is not None:
            await pool.close()
        await setup.execute(f"DROP SCHEMA IF EXISTS {ROUTE_SCHEMA} CASCADE")
        await setup.close()


async def _route_practice(
    setup, code: str = OTHER, assigned_to: str = MEMBER_A, status: str = "in_progress"
) -> int:
    return await setup.fetchval(
        f"INSERT INTO {ROUTE_SCHEMA}.practices "
        f"(practice_type_id, status, created_by, assigned_to, client_notification_sent, "
        f"updated_at) "
        f"VALUES ((SELECT id FROM {ROUTE_SCHEMA}.practice_types WHERE code = $1), $2, $3, $4, "
        f"true, '{OLD}') RETURNING id",
        code,
        status,
        CREATOR_OF,
        assigned_to,
    )


async def _while_the_practice_is_locked(
    monkeypatch, reassign_to: str | None, make_call, user: dict = MEMBER, wide: bool = False
):
    """Member A (the assignee) sends a request through a ROUTE FUNCTION while another transaction
    holds the practice locked; that transaction then optionally reassigns the practice and
    commits. ``make_call(practice, pool, user)`` returns the coroutine of the route call. With
    ``wide`` the caller has the "setup" scope: a roster of two members of that department, so the
    practice stays visible to the caller after it is reassigned to the other one.
    Returns what happened: (outcome, the practice row, answers, slots, the cache mock, whether the
    whole footprint is as it was before the request)."""
    cache = AsyncMock()
    holder = None
    async with _route_world(monkeypatch) as (setup, pool):
        try:
            if wide:
                monkeypatch.setenv("PROCESS_VIEW_GRANTS_JSON", json.dumps({user["email"]: "setup"}))
                await setup.executemany(
                    f"INSERT INTO {ROUTE_SCHEMA}.team_members VALUES ($1, 'team', 'setup', true)",
                    [(user["email"],), (MEMBER_B,)],
                )
            practice = await _route_practice(setup, assigned_to=user["email"])
            footprint = await _footprint(setup, practice)
            async with pool.acquire() as probe:
                pid = probe.get_server_pid()
            holder = setup.transaction()
            await holder.start()
            await setup.fetchval(
                f"SELECT id FROM {ROUTE_SCHEMA}.practices WHERE id = $1 FOR UPDATE", practice
            )
            with patch("backend.app.routers.crm_practices.invalidate_cache", new=cache):
                task = asyncio.create_task(make_call(practice, pool, user))
                try:
                    await _wait_for_the_route_lock(setup, pid, task)
                    if reassign_to:
                        await setup.execute(
                            f"UPDATE {ROUTE_SCHEMA}.practices SET assigned_to = $2 WHERE id = $1",
                            practice,
                            reassign_to,
                        )
                finally:
                    await holder.commit()
                    holder = None
                    outcome = (await asyncio.gather(task, return_exceptions=True))[0]
            left = await setup.fetchrow(
                f"SELECT client_notification_sent, updated_at, assigned_to "
                f"FROM {ROUTE_SCHEMA}.practices WHERE id = $1",
                practice,
            )
            answers = await setup.fetchval(
                f"SELECT count(*) FROM {ROUTE_SCHEMA}.practice_situation WHERE practice_id = $1",
                practice,
            )
            slots = await setup.fetch(
                f"SELECT document_type FROM {ROUTE_SCHEMA}.practice_required_documents "
                f"WHERE practice_id = $1 ORDER BY id",
                practice,
            )
            unchanged = await _footprint(setup, practice) == footprint
            return outcome, left, answers, [r["document_type"] for r in slots], cache, unchanged
        finally:
            if holder is not None:
                await holder.rollback()


HAND_DOC = RequiredDocumentCreate(
    document_type="marriage_certificate",
    document_label="Hand label",
    description="Hand text",
    is_required=True,
)


def _the_put(practice: int, pool, user: dict = MEMBER):
    return put_practice_situation(
        practice_id=practice,
        key="holder_permit_kind",
        payload=SituationAnswer(value="family_spouse"),
        current_user=user,
        session_user=user,
        db_pool=pool,
    )


def _the_one_click_add(practice: int, pool, user: dict = MEMBER):
    return add_document_from_card(
        practice_id=practice,
        payload=CardDocumentAdd(document_type="marriage_certificate"),
        current_user=user,
        session_user=user,
        db_pool=pool,
    )


def _the_hand_add(practice: int, pool, user: dict = MEMBER):
    return add_required_document(
        practice_id=practice,
        doc=HAND_DOC,
        current_user=user,
        session_user=user,
        db_pool=pool,
    )


async def _put_while_the_practice_is_locked(monkeypatch, reassign_to: str | None):
    return await _while_the_practice_is_locked(monkeypatch, reassign_to, _the_put)


@pytest.mark.asyncio
async def test_locked_an_assignee_replaced_while_the_put_waits_for_the_lock_writes_nothing(
    monkeypatch,
) -> None:
    outcome, left, answers, slots, cache, unchanged = await _put_while_the_practice_is_locked(
        monkeypatch, reassign_to=MEMBER_B
    )
    # With the default personal scope the visibility asked again under the lock answers first:
    # the practice is no longer A's, so it is a 404 (the ownership check would also refuse, 403).
    assert isinstance(outcome, HTTPException), outcome
    assert outcome.status_code == 404
    assert left["assigned_to"] == MEMBER_B
    assert answers == 0 and slots == [] and unchanged
    assert (left["client_notification_sent"], left["updated_at"]) == (True, OLD_AT)
    cache.assert_not_awaited()


@pytest.mark.asyncio
async def test_locked_the_same_put_answers_when_the_practice_stays_with_its_assignee(
    monkeypatch,
) -> None:
    outcome, left, answers, slots, cache, unchanged = await _put_while_the_practice_is_locked(
        monkeypatch, reassign_to=None
    )
    assert not isinstance(outcome, BaseException), outcome
    assert (outcome["key"], outcome["value"]) == ("holder_permit_kind", "family_spouse")
    assert [s["document_type"] for s in outcome["added"]] == FAMILY_SPOUSE
    assert slots == FAMILY_SPOUSE and answers == 1
    assert left["client_notification_sent"] is False and left["updated_at"] > OLD_AT
    cache.assert_awaited_once_with("zantara:crm_practices_stats:*")


@pytest.mark.asyncio
async def test_locked_an_assignee_replaced_while_the_one_click_add_waits_for_the_lock_adds_nothing(
    monkeypatch,
) -> None:
    outcome, left, answers, slots, cache, unchanged = await _while_the_practice_is_locked(
        monkeypatch, MEMBER_B, _the_one_click_add
    )
    # The visibility asked again under the lock answers first: the practice is no longer A's.
    assert isinstance(outcome, HTTPException), outcome
    assert outcome.status_code == 404
    assert left["assigned_to"] == MEMBER_B
    assert slots == [] and answers == 0 and unchanged
    assert (left["client_notification_sent"], left["updated_at"]) == (True, OLD_AT)
    cache.assert_not_awaited()


@pytest.mark.asyncio
async def test_locked_the_same_one_click_add_works_when_the_practice_stays_with_its_assignee(
    monkeypatch,
) -> None:
    outcome, left, answers, slots, cache, unchanged = await _while_the_practice_is_locked(
        monkeypatch, None, _the_one_click_add
    )
    assert not isinstance(outcome, BaseException), outcome
    assert outcome["document_type"] == "marriage_certificate"
    assert slots == ["marriage_certificate"] and answers == 0
    assert left["client_notification_sent"] is False and left["updated_at"] > OLD_AT
    cache.assert_awaited_once_with("zantara:crm_practices_stats:*")


WIDE_MEMBER = {**MEMBER, "id": "id-c", "email": "member.c@example.test"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "make_call",
    [_the_put, _the_one_click_add, _the_hand_add],
    ids=["put", "one_click_add", "hand_add"],
)
async def test_locked_a_wide_scope_assignee_replaced_while_the_request_waits_gets_403_and_writes_nothing(
    monkeypatch, make_call
) -> None:
    # The caller sees every practice of its department, so the visibility asked again under the
    # lock still passes after the reassignment to a colleague: only the ownership decision, taken
    # on the locked row, refuses (403). Nothing is written and the cache is not touched.
    outcome, left, answers, slots, cache, unchanged = await _while_the_practice_is_locked(
        monkeypatch, MEMBER_B, make_call, user=WIDE_MEMBER, wide=True
    )
    assert isinstance(outcome, HTTPException), outcome
    assert outcome.status_code == 403
    assert left["assigned_to"] == MEMBER_B
    assert answers == 0 and slots == [] and unchanged
    assert (left["client_notification_sent"], left["updated_at"]) == (True, OLD_AT)
    cache.assert_not_awaited()


# ------------------------------------------------------------------ a refused PUT through the route


async def _seed_an_answer_and_its_slots(setup, practice: int) -> None:
    """An answer and two slots with a value in every column a rewrite could touch."""
    await setup.execute(
        f"INSERT INTO {ROUTE_SCHEMA}.practice_situation "
        f"(practice_id, key, value, source, answered_by, answered_at) "
        f"VALUES ($1, 'holder_permit_kind', 'family_spouse', 'confirmed', 'seed@example.test', "
        f"'2021-02-03 04:05:06+00')",
        practice,
    )
    await setup.execute(
        f"INSERT INTO {ROUTE_SCHEMA}.practice_required_documents "
        f"(practice_id, document_type, document_label, description, is_required, "
        f"uploaded_by_client, uploaded_file_id, uploaded_at, client_notes, team_member_notes, "
        f"status, created_by, created_at, updated_at) VALUES "
        f"($1, 'marriage_certificate', 'Seed label', 'Seed text', false, true, 41, "
        f"'2021-02-03 04:05:06+00', 'seed client note', 'seed team note', 'uploaded', "
        f"'seed@example.test', '2021-02-03 04:05:06+00', '2021-02-04 04:05:06+00'), "
        f"($1, 'family_member_passport', 'Seed label 2', NULL, true, false, NULL, NULL, NULL, "
        f"NULL, 'pending', 'seed@example.test', '2021-02-03 04:05:06+00', "
        f"'2021-02-03 04:05:06+00')",
        practice,
    )


@pytest.mark.asyncio
async def test_a_put_the_route_refuses_leaves_the_whole_footprint_as_it_was(monkeypatch) -> None:
    cache = AsyncMock()
    visible_non_owner = {**MEMBER, "email": "member.c@example.test"}
    async with _route_world(monkeypatch) as (setup, pool):
        monkeypatch.setenv(
            "PROCESS_VIEW_GRANTS_JSON", json.dumps({visible_non_owner["email"]: "setup"})
        )
        await setup.executemany(
            f"INSERT INTO {ROUTE_SCHEMA}.team_members VALUES ($1, 'team', 'setup', true)",
            [(visible_non_owner["email"],), (MEMBER_B,)],
        )
        closed = await _route_practice(setup, status="completed")
        open_ = await _route_practice(setup)
        theirs = await _route_practice(setup, assigned_to=MEMBER_B)
        for practice in (closed, open_, theirs):
            await _seed_an_answer_and_its_slots(setup, practice)
            assert (await _footprint(setup, practice))[0] and (await _footprint(setup, practice))[1]

        async def attempt(practice: int, user: dict, value: str) -> HTTPException:
            before = await _footprint(setup, practice)
            with patch("backend.app.routers.crm_practices.invalidate_cache", new=cache):
                with pytest.raises(HTTPException) as caught:
                    await put_practice_situation(
                        practice_id=practice,
                        key="holder_permit_kind",
                        payload=SituationAnswer(value=value),
                        current_user=user,
                        session_user=user,
                        db_pool=pool,
                    )
            assert await _footprint(setup, practice) == before
            return caught.value

        refused = await attempt(closed, MEMBER, "family_spouse")
        assert refused.status_code == 409 and refused.detail["code"] == "practice_closed"
        refused = await attempt(open_, MEMBER, "none_of_them")
        assert refused.status_code == 422 and refused.detail["code"] == "invalid_answer"
        refused = await attempt(theirs, visible_non_owner, "family_spouse")
        assert refused.status_code == 403
    cache.assert_not_awaited()


# ------------------------------------------------------------------ the hand add, a slot writer too


@pytest.mark.asyncio
async def test_locked_an_assignee_replaced_while_the_hand_add_waits_for_the_lock_adds_nothing(
    monkeypatch,
) -> None:
    outcome, left, answers, slots, cache, unchanged = await _while_the_practice_is_locked(
        monkeypatch, MEMBER_B, _the_hand_add
    )
    # Personal scope: the visibility asked again under the lock answers first, a 404.
    assert isinstance(outcome, HTTPException), outcome
    assert outcome.status_code == 404
    assert left["assigned_to"] == MEMBER_B
    assert slots == [] and answers == 0 and unchanged
    assert (left["client_notification_sent"], left["updated_at"]) == (True, OLD_AT)
    cache.assert_not_awaited()


@pytest.mark.asyncio
async def test_locked_the_same_hand_add_works_when_the_practice_stays_with_its_assignee(
    monkeypatch,
) -> None:
    outcome, left, answers, slots, cache, unchanged = await _while_the_practice_is_locked(
        monkeypatch, None, _the_hand_add
    )
    assert not isinstance(outcome, BaseException), outcome
    assert (outcome["document_type"], outcome["document_label"]) == (
        "marriage_certificate",
        "Hand label",
    )
    assert slots == ["marriage_certificate"] and not unchanged
    assert left["client_notification_sent"] is False and left["updated_at"] > OLD_AT
    cache.assert_awaited_once_with("zantara:crm_practices_stats:*")


@pytest.mark.asyncio
async def test_a_hand_add_for_a_practice_that_is_gone_or_not_visible_is_404_and_writes_nothing(
    monkeypatch,
) -> None:
    cache = AsyncMock()
    async with _route_world(monkeypatch) as (setup, pool):
        theirs = await _route_practice(setup, assigned_to=MEMBER_B)
        await _seed_an_answer_and_its_slots(setup, theirs)
        before = await _footprint(setup, theirs)
        with patch("backend.app.routers.crm_practices.invalidate_cache", new=cache):
            for practice in (theirs, 2_000_000_000):
                with pytest.raises(HTTPException) as caught:
                    await _the_hand_add(practice, pool)
                assert caught.value.status_code == 404
        assert await _footprint(setup, theirs) == before
        assert await setup.fetchval(
            f"SELECT count(*) FROM {ROUTE_SCHEMA}.practice_required_documents"
        ) == len(before[1])
    cache.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("make_call", [_the_hand_add, _the_one_click_add], ids=["hand", "card"])
async def test_an_add_for_a_key_that_exists_is_409_and_rewrites_nothing(
    monkeypatch, make_call
) -> None:
    cache = AsyncMock()
    async with _route_world(monkeypatch) as (setup, pool):
        practice = await _route_practice(setup)
        await _seed_an_answer_and_its_slots(setup, practice)
        before = await _footprint(setup, practice)
        with patch("backend.app.routers.crm_practices.invalidate_cache", new=cache):
            with pytest.raises(HTTPException) as caught:
                await make_call(practice, pool)
        assert caught.value.status_code == 409
        assert caught.value.detail["code"] == "already_on_practice"
        assert caught.value.detail["message"] == "This document is already on this practice."
        assert await _footprint(setup, practice) == before
    cache.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_write_that_fails_after_the_insert_leaves_no_slot_behind(monkeypatch) -> None:
    # The practice update that follows the insert is made to fail: the insert must not stay.
    async with _route_world(monkeypatch) as (setup, pool):
        await setup.execute(
            """
            CREATE FUNCTION zz_refuse_flag() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                IF NEW.client_notification_sent IS NOT TRUE THEN RAISE EXCEPTION 'zz_refused'; END IF;
                RETURN NEW;
            END $$
            """
        )
        await setup.execute(
            "CREATE TRIGGER zz_refuse_flag BEFORE UPDATE ON practices "
            "FOR EACH ROW EXECUTE FUNCTION zz_refuse_flag()"
        )
        practice = await _route_practice(setup)
        before = await _footprint(setup, practice)
        with patch("backend.app.routers.crm_practices.invalidate_cache", new=AsyncMock()):
            with pytest.raises(HTTPException) as caught:
                await _the_hand_add(practice, pool)
        assert caught.value.status_code >= 500
        assert await _footprint(setup, practice) == before
        assert before[1] == []


async def _started_together(make_a, make_b, rounds: int, monkeypatch):
    """``rounds`` times: a fresh practice, two requests for the same document type released at the
    same moment. Returns the outcomes of each round and the number of slots of that type."""
    cache = AsyncMock()
    rounds_out = []
    async with _route_world(monkeypatch, pool_size=2) as (setup, pool):
        with patch("backend.app.routers.crm_practices.invalidate_cache", new=cache):
            for _ in range(rounds):
                practice = await _route_practice(setup)
                go = asyncio.Event()

                async def released(make, go=go, practice=practice):
                    await go.wait()
                    return await make(practice, pool)

                tasks = [asyncio.create_task(released(make)) for make in (make_a, make_b)]
                await asyncio.sleep(0)
                go.set()
                outcomes = await asyncio.gather(*tasks, return_exceptions=True)
                slots = await setup.fetchval(
                    f"SELECT count(*) FROM {ROUTE_SCHEMA}.practice_required_documents "
                    f"WHERE practice_id = $1 AND document_type = 'marriage_certificate'",
                    practice,
                )
                rounds_out.append((outcomes, slots))
    return rounds_out


@pytest.mark.asyncio
async def test_locked_the_hand_add_and_the_one_click_add_for_one_document_never_deadlock(
    monkeypatch,
) -> None:
    for outcomes, slots in await _started_together(
        _the_hand_add, _the_one_click_add, 20, monkeypatch
    ):
        assert slots == 1
        done = [o for o in outcomes if not isinstance(o, BaseException)]
        refused = [o for o in outcomes if isinstance(o, HTTPException)]
        # No 5xx and nothing else: one wins, the other is told it is already there.
        assert len(done) == 1 and len(refused) == 1, outcomes
        assert refused[0].status_code == 409
        assert refused[0].detail["code"] == "already_on_practice"


@pytest.mark.asyncio
async def test_locked_the_hand_add_and_a_put_that_adds_the_same_document_never_deadlock(
    monkeypatch,
) -> None:
    for outcomes, slots in await _started_together(_the_hand_add, _the_put, 20, monkeypatch):
        assert slots == 1
        hand, put = outcomes
        assert not isinstance(put, BaseException), outcomes  # an answer never fails on a slot
        put_added = [s["document_type"] for s in put["added"]]
        if isinstance(hand, BaseException):
            assert isinstance(hand, HTTPException) and hand.status_code == 409, outcomes
            assert "marriage_certificate" in put_added
        else:
            assert "marriage_certificate" not in put_added


# ------------------------------------------------------------------ the real public tables


@pytest.mark.asyncio
async def test_the_foreign_keys_bind_to_the_real_public_tables_and_the_conditions_land(
    db_tx,
) -> None:
    present = {
        r["code"]
        for r in await db_tx.fetch(
            "SELECT code FROM public.practice_types WHERE code = ANY($1::text[])", CODES
        )
    }
    if not present:
        pytest.skip(
            "the public practice_types holds none of the card codes: not a migrated database"
        )
    await db_tx.execute(f"CREATE SCHEMA {REAL_SCHEMA}")
    await db_tx.execute(f"SET LOCAL search_path TO {REAL_SCHEMA}, public")
    for name in MIGRATION_FILES:
        await db_tx.execute(_forward(name))
    targets = {
        (r["tbl"], r["target"])
        for r in await db_tx.fetch(
            "SELECT c.relname AS tbl, tn.nspname || '.' || t.relname AS target "
            "FROM pg_constraint k JOIN pg_class c ON c.oid = k.conrelid "
            "JOIN pg_class t ON t.oid = k.confrelid JOIN pg_namespace tn ON tn.oid = t.relnamespace "
            "WHERE k.contype = 'f' "
            "AND c.relnamespace = (SELECT oid FROM pg_namespace WHERE nspname = $1)",
            REAL_SCHEMA,
        )
    }
    assert ("service_cards", "public.practice_types") in targets
    assert ("practice_situation", "public.practices") in targets
    landed = await db_tx.fetchval(
        f"SELECT count(*) FROM {REAL_SCHEMA}.service_card_document_conditions"
    )
    assert landed == sum(1 for code, _doc, _key in PAIRS if code in present)
