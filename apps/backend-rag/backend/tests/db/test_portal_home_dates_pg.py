"""The portal home reads the client's own dates from a real PostgreSQL.

It asked for a column that `clients` does not have: every reading failed, and the home said "no
deadlines in the next 30 days" to all. The tables are copies of the real ones, so a wrong name of
a column fails here. Invented rows only.
"""

from __future__ import annotations

import json
import sys
from datetime import date, datetime, timedelta, timezone
from typing import Any

import pytest

from backend.app.routers import portal_dashboard as home
from backend.services.crm import client_attention, stay_dates
from backend.services.crm.client_attention import build_client_attention, today_wita
from backend.services.crm.stay_dates import fetch_completed_cases, fetch_stay_dates
from backend.services.portal import _client_dates

# days from today, and "now": the clock is read when the row is written, not at collection
ISSUED = {"issue_date": -5}
ISSUED_BEFORE = {"issue_date": -50}
DELETED = {"deleted_at": "now"}
# a stamp filed under a generic type: only the reading of the document says what it is
STAMP = {"ocr_extracted_data": '{"raw_response": {"visa_type": "VISIT STAY PERMIT"}}'}
RE_ENTRY = {"ocr_extracted_data": '{"raw_response": {"visa_type": "RE-ENTRY PERMIT"}}'}
UNPLACED = {"ocr_extracted_data": '{"raw_response": {"visa_type": "MULTIPLE ENTRY"}}'}
HIDDEN = {"client_visible": False}
OTHER_PERSON = {"ocr_extracted_data": '{"raw_response": {"full_name": "SOMEBODY ELSE"}}'}
OTHER_UNPLACED = {
    "ocr_extracted_data": '{"raw_response": {"visa_type": "MULTIPLE ENTRY", "holder_name": "ELSE"}}'
}
# The last day to enter with a limited-stay e-visa; a re-entry permit with the index of a KITAS.
E_VISA = {
    "issue_date": -60,
    "ocr_extracted_data": '{"raw_response": {"visa_type": "Limited Stay Visa"}}',
}
DECLARED_RE_ENTRY = {
    "issue_date": -5,
    "ocr_extracted_data": '{"raw_response": {"visa_type": "E28A", "permit_kind": "imk"}}',
}
READ_E_VISA = {
    "issue_date": -60,
    "ocr_extracted_data": '{"raw_response": {"visa_type": "E28A", "permit_kind": "evisa",'
    ' "entry_deadline": "2100-01-01"}}',
}
EXIT_BY_NAME = {"issue_date": -5, "file_name": "EPO - PERSON ONE.pdf"}


@pytest.fixture(autouse=True)
def one_day(monkeypatch) -> None:
    """One day in Bali for the rows and for the code, also when a test runs over midnight."""
    day = client_attention.today_wita()
    for module in (client_attention, stay_dates, _client_dates, sys.modules[__name__]):
        monkeypatch.setattr(module, "today_wita", lambda: day)


def _in(days: int | None) -> date | None:
    return None if days is None else today_wita() + timedelta(days=days)


async def _client(db_tx, visa: int | None = None, passport: int | None = None) -> int:
    for table in ("clients", "documents"):
        await db_tx.execute(f"CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING DEFAULTS)")
    # production has the column, the schema of the tests does not (migration 451)
    await db_tx.execute("ALTER TABLE clients ADD COLUMN IF NOT EXISTS visa_expiry_date date")
    return await db_tx.fetchval(
        "INSERT INTO clients (full_name, visa_expiry_date, passport_expiry)"
        " VALUES ('Person One', $1, $2) RETURNING id",
        _in(visa),
        _in(passport),
    )


async def _document(db_tx, client: int, kind: str, ends: int | None, **columns: Any) -> None:
    row = {
        "client_id": client,
        "document_type": kind,
        "expiry_date": _in(ends),
        "client_visible": True,
        **columns,
        "issue_date": _in(columns.get("issue_date")),
        "deleted_at": datetime.now(timezone.utc) if "deleted_at" in columns else None,
    }
    await db_tx.execute(
        f"INSERT INTO documents ({', '.join(row)})"
        f" VALUES ({', '.join(f'${n}' for n in range(1, len(row) + 1))})",
        *row.values(),
    )


async def _told(db_tx, client: int) -> list[tuple[str, int]]:
    # not through `_fetch_deadlines`: a refused reading must fail the test, not read as "none"
    told = await home._fetch_client_deadlines(db_tx, client)
    assert len({d["id"] for d in told}) == len(told)
    # the dates only: the end of stay that has none is the subject of its own test
    days = [
        (d["label"], (date.fromisoformat(d["due_date"]) - today_wita()).days)
        for d in told
        if d["due_date"]
    ]
    return sorted(days, key=lambda d: d[1])


async def _kita(db_tx, client: int) -> list[int]:
    """Days to the end of the permit, by the client card of kita on the same documents."""
    rows = await db_tx.fetch("SELECT * FROM documents WHERE client_id = $1", client)
    documents = [
        {**d, "ocr_extracted_data": json.loads(d["ocr_extracted_data"] or "{}")} for d in rows
    ]
    card = build_client_attention(
        client={}, family_members=[], documents=documents, company_links=[], lkpm_reports=[]
    )
    return [
        i["days"] for i in card["attention"] if i["kind"] == "permit" and i["subject"] == "client"
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("visa", "passport", "told"),
    [
        (0, 30, [("Visa expiry", 0), ("Passport expiry", 30)]),
        (30, 0, [("Passport expiry", 0), ("Visa expiry", 30)]),
        (31, 31, []),
        (-1, -1, []),
        (None, None, []),
    ],
)
async def test_the_dates_of_the_card_within_30_days(db_tx, visa, passport, told) -> None:
    assert await _told(db_tx, await _client(db_tx, visa, passport)) == told


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("card", "documents", "told"),
    [
        # a document wins over the card, behind it or ahead of it
        (9, [("kitas", 200, {})], []),
        (9, [("kitas", 20, {})], [("End of stay", 20)]),
        (90, [("kitas", 5, {})], [("End of stay", 5)]),
        (90, [("kitap", 5, {})], [("End of stay", 5)]),
        # a visit visa says the last day to enter: its stamp says when the stay ends
        (30, [("visit visa", 20, {})], []),
        (20, [("visit visa", 20, {})], []),
        (None, [("visit visa", 20, {}), ("itk", 20, {})], [("End of stay", 20)]),
        (9, [("kitas", 5, {"issue_date": -360}), ("visit visa", 20, ISSUED)], [("End of stay", 5)]),
        (9, [("epo", 5, {})], []),
        # but not one that is deleted, archived, rejected or of a family member
        (9, [("kitas", 200, {"status": "rejected"})], [("Visa expiry", 9)]),
        (9, [("kitas", 200, {"is_archived": True})], [("Visa expiry", 9)]),
        (9, [("kitas", 200, DELETED)], [("Visa expiry", 9)]),
        (9, [("kitas", 200, {"family_member_id": 1})], [("Visa expiry", 9)]),
        # the stamp of the stay sets the end of a visit, before the visa's own
        (9, [("visit visa", 300, {}), ("itk", 12, {})], [("End of stay", 12)]),
        # a stamp given before the visa is of the visit before it
        (30, [("visit visa", 20, ISSUED), ("itk", -1, ISSUED_BEFORE)], []),
        # a stamp alone says when the stay ends, and one that is past leaves no later date
        (None, [("itk", 5, {})], [("End of stay", 5)]),
        (30, [("itk", 5, {})], [("End of stay", 5)]),
        (30, [("itk", -1, {})], []),
        # a "visa" that nobody has read is a visa, unless a permit that was read says otherwise
        (None, [("visa", 5, {})], []),
        (9, [("visa", 300, {})], []),
        (9, [("visa", 300, {}), ("document", 12, STAMP)], [("End of stay", 12)]),
        (9, [("kitas", 5, {}), ("visa", 300, {})], [("End of stay", 5)]),
        (9, [("kitas", 5, {"issue_date": -360}), ("visa", 80, ISSUED)], [("End of stay", 5)]),
        (90, [("visa", 5, {})], []),
        (9, [("visa", 300, RE_ENTRY)], [("Visa expiry", 9)]),
        # and so is one read with words that kita cannot place
        (25, [("visa", 5, UNPLACED)], []),
        # the last day to enter is no end of stay, on the paper or repeated on the card
        (None, [("visa", 30, E_VISA)], []),
        (30, [("visa", 30, E_VISA)], []),
        (None, [("epo", -35, {"issue_date": -40}), ("itk", 20, ISSUED)], [("End of stay", 20)]),
        (25, [("visa", 30, E_VISA)], [("Visa expiry", 25)]),
        (None, [("kitas", 20, {"issue_date": -345}), ("visa", 30, E_VISA)], [("End of stay", 20)]),
        (
            None,
            [
                ("visit visa", -33, {"issue_date": -123}),
                ("itk", 16, {"issue_date": -74}),
                ("visa", 30, E_VISA),
            ],
            [("End of stay", 16)],
        ),
        # the kind that was read on the paper, and the name that the team gave to the file
        (
            None,
            [("kitas", 20, {"issue_date": -345}), ("visa", 50, DECLARED_RE_ENTRY)],
            [("End of stay", 20)],
        ),
        (None, [("kitas", 20, {"issue_date": -345}), ("visa", 10, EXIT_BY_NAME)], []),
        # a document the client may not see gives no date, unless another one says the same
        (9, [("kitas", 20, HIDDEN)], []),
        (9, [("kitas", 20, HIDDEN), ("kitas", 5, {})], []),
        (9, [("kitas", 20, HIDDEN), ("kitas", 20, {})], [("End of stay", 20)]),
        (9, [("kitas", 20, {}), ("kitas", 20, HIDDEN)], [("End of stay", 20)]),
        (9, [("kitas", 20, HIDDEN), ("kitas", 20, {"is_archived": True})], []),
        (9, [("itk", 20, HIDDEN)], []),
        (9, [("visa", 20, HIDDEN)], []),
        (9, [("kitas", 20, HIDDEN), ("passport", 20, {})], [("Passport expiry", 20)]),
    ],
    ids=str,
)
async def test_the_documents_say_the_date_before_the_card(db_tx, card, documents, told) -> None:
    client = await _client(db_tx, visa=card)
    for uploaded, (kind, ends, columns) in enumerate(documents):
        created = await db_tx.fetchval("SELECT now() + $1 * interval '1 hour'", uploaded)
        await _document(db_tx, client, kind, ends, created_at=created, **columns)
    assert await _told(db_tx, client) == told
    if kita := await _kita(db_tx, client):
        assert [days for _, days in told] in ([], kita)


@pytest.mark.asyncio
async def test_a_hidden_practice_and_another_client_give_no_date(db_tx) -> None:
    client = await _client(db_tx)
    await db_tx.execute("CREATE TEMP TABLE practices (LIKE public.practices INCLUDING DEFAULTS)")
    await db_tx.execute(
        "INSERT INTO practices (id, client_id, client_visible) VALUES (1, $1, false)", client
    )
    await _document(db_tx, client, "kitas", 5, practice_id=1)
    await _document(db_tx, client + 1, "kitas", 6)
    assert await _told(db_tx, client) == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("card", "documents", "told"),
    [
        (9, [("kitas", 20, OTHER_PERSON)], [("Visa expiry", 9)]),
        # the date on the client card was copied from it
        (20, [("kitas", 20, OTHER_PERSON)], []),
        (None, [("visa", 20, OTHER_UNPLACED)], []),
        (9, [("kitas", 5, {}), ("kitas", 9, OTHER_PERSON)], [("End of stay", 5)]),
        (None, [("kitas", 5, {}), ("epo", 3, OTHER_PERSON)], [("End of stay", 5)]),
        (None, [("visit visa", 20, OTHER_PERSON)], []),
        # a stamp extends nobody else's visit, and an exit closes nobody else's stay
        (None, [("visit visa", 5, {}), ("itk", 20, OTHER_PERSON)], []),
        (20, [("itk", 20, OTHER_PERSON)], []),
        (9, [("epo", 20, OTHER_PERSON)], [("Visa expiry", 9)]),
        (20, [("epo", 20, OTHER_PERSON)], []),
        # the last day to enter of their e-visa, and the day of their re-entry permit
        (20, [("kitas", 20, {**OTHER_PERSON, "issue_date": -70})], []),
        (20, [("merp", 20, OTHER_PERSON)], []),
        (None, [("passport", 20, OTHER_PERSON)], [("Passport expiry", 20)]),
    ],
)
async def test_a_permit_of_somebody_else_says_nothing(db_tx, card, documents, told) -> None:
    client = await _client(db_tx, visa=card)
    for kind, ends, columns in documents:
        await _document(db_tx, client, kind, ends, **columns)
    assert await _told(db_tx, client) == told


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("category", "code", "completed", "told"),
    [
        ("kitas", "kitas_x_extend", -2, []),  # renewed: the old date is no longer true
        ("visa_extension", "ext_x", -2, []),
        ("kitap", "kitap_x_merp", -2, []),
        ("kitas", "kitas_x_offshore", -2, [("End of stay", 5)]),  # an e-visa: still here until then
        ("kitas", "kitas_x_onshore", -2, [("End of stay", 5)]),  # an e-visa: the permit comes later
        ("single_entry_visa", "visa_x", -2, [("End of stay", 5)]),
        ("other", "other_epo", -2, []),  # left
        ("other", "other_erp", -2, []),
        ("other", "other_epo", -400, [("End of stay", 5)]),  # left before this stay
        ("other", "any", -2, [("End of stay", 5)]),  # a case that gives no stay
        ("kitas", "kitas_x_extend", -300, [("End of stay", 5)]),  # the case that gave this permit
        (
            "kitas",
            "kitas_x_extend",
            2,
            [("End of stay", 5)],
        ),  # not completed yet, whatever was typed
        ("other", "other_epo", 2, [("End of stay", 5)]),
        ("kitas", "kitas_born", -2, [("End of stay", 5)]),  # of a newborn, not of the parent
    ],
)
@pytest.mark.parametrize(
    ("seen", "type_id"),
    [
        (True, 1),
        (False, 1),  # a case that the client may not see counts too
        (True, None),  # an old case has the code of its type only
    ],
)
async def test_a_completed_case_newer_than_the_permit_silences_it(
    db_tx, category, code, completed, told, seen, type_id
) -> None:
    client = await _client(db_tx)
    await _document(db_tx, client, "kitas", 5, issue_date=-360)
    for table in ("practices", "practice_types"):
        await db_tx.execute(f"CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING DEFAULTS)")
    # production keeps the moment with its time zone, the schema of the tests without
    await db_tx.execute("ALTER TABLE practices ALTER completion_date TYPE timestamptz")
    await db_tx.execute(
        "INSERT INTO practice_types (id, code, name, category) VALUES (1, $1, 'Type', $2)",
        code,
        category,
    )
    await db_tx.execute(
        "INSERT INTO practices"
        " (id, client_id, status, practice_type_id, practice_type_code, completion_date,"
        "  client_visible)"
        " VALUES (1, $1, 'completed', $2, $3, $4, $5)",
        client,
        type_id,
        code,
        datetime.now(timezone.utc) + timedelta(days=completed),
        seen,
    )
    assert await _told(db_tx, client) == told


@pytest.mark.asyncio
async def test_a_visit_after_an_exit_that_is_only_a_case_has_the_day_of_its_stamp(db_tx) -> None:
    client = await _client(db_tx)
    await _document(db_tx, client, "kitas", 200, issue_date=-200)
    await _document(db_tx, client, "itk", 20, issue_date=-10)
    for table in ("practices", "practice_types"):
        await db_tx.execute(f"CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING DEFAULTS)")
    await db_tx.execute(
        "INSERT INTO practice_types (id, code, name, category)"
        " VALUES (1, 'other_epo', 'Type', 'other')"
    )
    await db_tx.execute(
        "INSERT INTO practices (id, client_id, practice_type_id, status, completion_date)"
        " VALUES (1, $1, 1, 'completed', now() - interval '40 days')",
        client,
    )
    assert await _told(db_tx, client) == [("End of stay", 20)]


@pytest.mark.asyncio
async def test_every_type_of_case_that_gives_or_ends_a_stay_is_read(db_tx) -> None:
    client = await _client(db_tx)
    for table in ("practices", "practice_types"):
        await db_tx.execute(f"CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING DEFAULTS)")
    types = {  # closes, to_reside, to_enter: None when the case is not read
        ("kitas", "kitas_x_offshore"): (False, True, True),
        ("kitas", "kitas_x_onshore"): (False, True, True),
        ("kitas", "kitas_x_extend"): (False, True, False),
        ("kitap", "kitap_x_merp"): (False, True, False),
        ("visa", "visa"): (False, False, True),
        ("single_entry_visa", "visa_x"): (False, False, True),
        ("multiple_entry_visa", "visa_x_1yr"): (False, False, True),
        ("visa_extension", "ext_x"): (False, False, False),
        ("other", "other_epo"): (True, False, True),
        ("other", "other_erp"): (True, False, True),
        ("other", "other_epassport"): None,
        ("tax", "tax_x"): None,
        ("kitas", "kitas_born"): None,
    }
    for number, (category, code) in enumerate(types, 1):
        await db_tx.execute(
            "INSERT INTO practice_types (id, code, name, category) VALUES ($1, $2, 'Type', $3)",
            number,
            code,
            category,
        )
        await db_tx.execute(
            "INSERT INTO practices (id, client_id, practice_type_id, status, completion_date)"
            " VALUES ($1, $2, $1, 'completed', now() - interval '2 days')",
            number,
            client,
        )
    cases = (await fetch_completed_cases(db_tx, [client], today=today_wita()))[client]
    assert {case.id: (case.closes, case.to_reside, case.to_enter) for case in cases} == {
        number: of for number, of in enumerate(types.values(), 1) if of
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("code", ["kitas_x_extend", "other_epo"])
@pytest.mark.parametrize(
    ("status", "relative", "before_midnight", "told"),
    [
        ("completed", None, 1, []),  # the last second of today in Bali
        ("completed", None, 86_399, []),  # the first one: in UTC it is still yesterday
        ("completed", None, 0, [("End of stay", 5)]),  # already tomorrow there, not in UTC
        ("cancelled", None, 1, [("End of stay", 5)]),
        ("on_process", None, 1, [("End of stay", 5)]),
        ("completed", 7, 1, [("End of stay", 5)]),  # of a relative
    ],
)
async def test_only_the_client_own_cases_completed_by_today_in_bali_are_read(
    db_tx, code, status, relative, before_midnight, told
) -> None:
    await db_tx.execute("SET LOCAL timezone TO 'UTC'")  # as in production
    client = await _client(db_tx)
    await _document(db_tx, client, "kitas", 5, issue_date=-360)
    for table in ("practices", "practice_types"):
        await db_tx.execute(f"CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING DEFAULTS)")
    for moment in ("completion_date", "created_at", "inquiry_date"):
        await db_tx.execute(f"ALTER TABLE practices ALTER {moment} TYPE timestamptz")
    await db_tx.execute(
        "INSERT INTO practice_types (id, code, name, category) VALUES (1, $1, 'Type', 'kitas')",
        code,
    )
    await db_tx.execute(
        "INSERT INTO practices"
        " (id, client_id, practice_type_id, status, family_member_id, completion_date)"
        " VALUES (1, $1, 1, $2, $3, ($4::date + 1)::timestamp AT TIME ZONE 'Asia/Makassar'"
        "  - $5 * interval '1 second')",
        client,
        status,
        relative,
        today_wita(),
        before_midnight,
    )
    assert await _told(db_tx, client) == told
    for case in (await fetch_completed_cases(db_tx, [client], today=today_wita()))[client]:
        assert (case.began_on, case.completed_on) == (today_wita(), today_wita())


@pytest.mark.asyncio
@pytest.mark.parametrize("first", ["start_date", "inquiry_date", "created_at", "completion_date"])
async def test_a_case_begins_on_the_first_day_that_it_has(db_tx, first) -> None:
    """A permit given after that day came after an exit that was closed late."""
    client = await _client(db_tx)
    for table in ("practices", "practice_types"):
        await db_tx.execute(f"CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING DEFAULTS)")
    await db_tx.execute(
        "INSERT INTO practice_types (id, code, name, category)"
        " VALUES (1, 'other_epo', 'Type', 'other')"
    )
    await db_tx.execute(
        "INSERT INTO practices (id, client_id, practice_type_id, status, start_date,"
        " inquiry_date, created_at, completion_date)"
        " VALUES (1, $1, 1, 'completed', now() - interval '3 days', now() - interval '3 days',"
        " now() - interval '3 days', now() - interval '3 days')",
        client,
    )
    await db_tx.execute(f"UPDATE practices SET {first} = now() - interval '60 days'")
    cases = (await fetch_completed_cases(db_tx, [client], today=today_wita()))[client]
    assert abs((today_wita() - cases[0].began_on).days - 60) <= 1  # the schema here has no zone


@pytest.mark.asyncio
@pytest.mark.parametrize("seen", [True, False])
async def test_a_passport_is_told_as_before_whatever_name_was_read(db_tx, seen) -> None:
    client = await _client(db_tx, passport=20)
    await _document(db_tx, client, "passport", 20, client_visible=seen, **OTHER_PERSON)
    assert await _told(db_tx, client) == ([("Passport expiry", 20)] if seen else [])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("issued", "ends"),
    [(-360, -1), (-70, 20)],  # a KITAS that is over, a last day to enter
)
async def test_the_home_tells_the_card_when_the_card_knows_more(db_tx, issued, ends) -> None:
    client = await _client(db_tx, visa=25)
    await _document(db_tx, client, "kitas", ends, issue_date=issued)
    assert await _told(db_tx, client) == [("Visa expiry", 25)]


@pytest.mark.asyncio
async def test_the_copy_of_a_last_day_to_enter_on_the_card_is_not_told(db_tx) -> None:
    client = await _client(db_tx, visa=20)
    reading = READ_E_VISA["ocr_extracted_data"].replace("2100-01-01", _in(20).isoformat())
    await _document(db_tx, client, "visa", None, **{**READ_E_VISA, "ocr_extracted_data": reading})
    assert await _told(db_tx, client) == []


@pytest.mark.asyncio
async def test_a_paper_of_somebody_else_does_not_reveal_a_hidden_one(db_tx) -> None:
    client = await _client(db_tx)
    await _document(db_tx, client, "kitas", 5, **HIDDEN)
    await _document(db_tx, client, "kitas", 5, **OTHER_PERSON)
    assert await _told(db_tx, client) == []


@pytest.mark.asyncio
async def test_a_company_is_told_the_dates_of_its_people(db_tx) -> None:
    client = await _client(db_tx)
    await _document(db_tx, client, "kitas", 5, **OTHER_PERSON)
    assert await _told(db_tx, client) == []
    await db_tx.execute("UPDATE clients SET client_type = 'company' WHERE id = $1", client)
    assert await _told(db_tx, client) == [("End of stay", 5)]


@pytest.mark.asyncio
async def test_many_clients_are_read_at_once(db_tx) -> None:
    permit = await _client(db_tx)
    for table in ("practices", "practice_types"):
        await db_tx.execute(f"CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING DEFAULTS)")
    evisa, gone = [
        await db_tx.fetchval(
            "INSERT INTO clients (full_name, deleted_at) VALUES ('Person Two', $1) RETURNING id",
            deleted,
        )
        for deleted in (None, datetime.now(timezone.utc))
    ]
    await _document(db_tx, permit, "kitas", 5, issue_date=-360)
    await _document(db_tx, evisa, "visa", None, **READ_E_VISA)
    await _document(db_tx, gone, "kitas", 5)
    # the paper of somebody else gives no date, unless the client is a company
    wrong, company = [
        await db_tx.fetchval(
            "INSERT INTO clients (full_name, client_type) VALUES ('Person Three', $1) RETURNING id",
            kind,
        )
        for kind in ("individual", "company")
    ]
    for client in (wrong, company):
        await _document(db_tx, client, "kitas", 5, **OTHER_PERSON)
    # the permit of a relative is not the client's
    await _document(db_tx, permit, "kitas", 300, family_member_id=1, issue_date=-1)
    await _document(db_tx, evisa, "kitas", 300, family_member_id=2, issue_date=-1)

    stays = await fetch_stay_dates(db_tx)

    assert {client: (s.state, s.end) for client, s in stays.items()} == {
        permit: ("known", _in(5)),
        evisa: ("entry", None),
        wrong: ("misfiled", None),
        company: ("known", _in(5)),
    }
    assert await fetch_stay_dates(db_tx, [permit]) == {permit: stays[permit]}

    # a completed extension reaches the rule, for the clients that are asked for and for all
    await db_tx.execute(
        "INSERT INTO practice_types (id, code, name, category)"
        " VALUES (1, 'kitas_x_extend', 'Zz extension', 'kitas')"
    )
    await db_tx.execute(
        "INSERT INTO practices (id, client_id, practice_type_id, status, completion_date)"
        " VALUES (1, $1, 1, 'completed', now() - interval '2 days')",
        permit,
    )
    for clients in (None, [permit]):
        renewed = (await fetch_stay_dates(db_tx, clients))[permit]
        assert (renewed.state, renewed.end, renewed.case_id) == ("renewed", None, 1)
    assert await fetch_stay_dates(db_tx, []) == {}


@pytest.mark.asyncio
@pytest.mark.parametrize(("card", "ends"), [(50, -10), (51, 51)])
async def test_a_deleted_paper_gives_no_date_also_through_the_card(db_tx, card, ends) -> None:
    client = await _client(db_tx, visa=card)
    for table in ("practices", "practice_types"):
        await db_tx.execute(f"CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING DEFAULTS)")
    await _document(db_tx, client, "kitas", -10, issue_date=-360)
    deleted = datetime.now(timezone.utc)
    await _document(db_tx, client, "kitas", 50, issue_date=-5, deleted_at=deleted)
    assert (await fetch_stay_dates(db_tx, [client]))[client].end == _in(ends)


@pytest.mark.asyncio
async def test_a_newer_passport_wins_over_the_card(db_tx) -> None:
    client = await _client(db_tx, passport=9)
    await _document(db_tx, client, "passport", 3000)
    assert await _told(db_tx, client) == []


@pytest.mark.asyncio
async def test_the_database_accepts_every_reading_of_the_home(db_tx, monkeypatch) -> None:
    refused: list[Any] = []
    not_read: set[str] = set()
    monkeypatch.setattr(home.logger, "warning", lambda *why: refused.append(why))
    client = await _client(db_tx)
    await home._fetch_open_actions(db_tx, client, not_read)
    await home._fetch_deadlines(db_tx, client, not_read)
    await home._fetch_unread_count(db_tx, client, not_read)
    assert (refused, not_read) == ([], set())

    await db_tx.execute("ALTER TABLE clients DROP COLUMN visa_expiry_date")
    await home._fetch_deadlines(db_tx, client, not_read)
    assert refused[0] == ("client expiry fetch failed: %s", "UndefinedColumnError")
    assert not_read == {"upcoming_deadlines"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("documents", "case", "kind", "undated"),
    [
        ([("visit visa", 20, {})], None, "individual", True),  # a last day to enter
        ([("kitas", 20, OTHER_PERSON)], None, "individual", True),  # misfiled
        ([("kitas", 5, {"issue_date": -360})], "kitas_x_extend", "individual", True),  # renewed
        ([], "kitas_x_extend", "individual", True),  # a case of ours, its permit never filed
        ([("visit visa", 20, HIDDEN)], None, "individual", True),  # nothing of the paper is told
        # no stay, a stay that is over, a date that is known
        ([], None, "individual", False),
        ([("passport", 900, {})], None, "individual", False),
        ([("epo", -5, {})], None, "individual", False),
        ([("kitas", 200, {})], None, "individual", False),
        # a company has no stay, whatever is filed under it
        ([("visit visa", 20, {})], None, "company", False),
        ([], "kitas_x_extend", "company", False),
    ],
    ids=str,
)
async def test_an_end_of_stay_that_nobody_knows_is_not_no_deadline(
    db_tx, documents, case, kind, undated
) -> None:
    client = await _client(db_tx)
    await db_tx.execute("UPDATE clients SET client_type = $1 WHERE id = $2", kind, client)
    for table in ("practices", "practice_types"):
        await db_tx.execute(f"CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING DEFAULTS)")
    if case:
        await db_tx.execute(
            "INSERT INTO practice_types (id, code, name, category) VALUES (1, $1, 'Type', 'kitas')",
            case,
        )
        await db_tx.execute(
            "INSERT INTO practices (id, client_id, practice_type_id, status, completion_date)"
            " VALUES (1, $1, 1, 'completed', now() - interval '2 days')",
            client,
        )
    for type_, ends, columns in documents:
        await _document(db_tx, client, type_, ends, **columns)

    told = await home._fetch_client_deadlines(db_tx, client)

    item = {
        "id": f"visa-{client}",
        "label": "End of stay: date not confirmed",
        "due_date": None,
        "kind": "visa",
    }
    assert [d for d in told if not d["due_date"]] == ([item] if undated else [])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("card", "paper", "kind", "passed"),
    [
        (None, ("kitas", -1, {}), "individual", True),
        (None, ("itk", -30, {}), "individual", True),
        (None, ("kitas", -31, {}), "individual", False),
        (None, ("kitas", 0, {}), "individual", False),  # ends today: not over
        (None, ("kitas", -1, HIDDEN), "individual", False),
        (None, ("kitas", -1, {}), "company", False),
        (-1, None, "individual", False),  # the client card alone: no paper says it
    ],
    ids=str,
)
async def test_a_stay_just_over_is_told_without_a_day(db_tx, card, paper, kind, passed) -> None:
    client = await _client(db_tx, visa=card)
    await db_tx.execute("UPDATE clients SET client_type = $1 WHERE id = $2", kind, client)
    if paper:
        type_, ends, columns = paper
        await _document(db_tx, client, type_, ends, **columns)

    told = await home._fetch_client_deadlines(db_tx, client)

    item = {
        "id": f"visa-{client}",
        "label": "End of stay: the date on our records has passed",
        "due_date": None,
        "kind": "visa",
    }
    assert [d for d in told if not d["due_date"]] == ([item] if passed else [])
