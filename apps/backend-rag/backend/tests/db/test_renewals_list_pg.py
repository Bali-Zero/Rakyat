"""The renewals list on a real PostgreSQL: whose clients, which cases, which papers.

The tables live in the transaction of the test and hide the real ones. Invented rows only.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pytest
import pytest_asyncio

from backend.services.crm.client_attention import today_wita
from backend.services.crm.renewals import _fetch_visit_docs_missing_stamp, fetch_renewals

pytestmark = pytest.mark.asyncio
LEAD = "synthetic-lead"


async def _files(conn) -> None:
    """The file of every paper, the one that was read unless the reading says another."""
    await conn.execute("""
        UPDATE documents SET file_id = 'file-' || id
        WHERE google_drive_file_url IS NULL AND file_url IS NULL;
        UPDATE documents SET ocr_extracted_data = jsonb_set(
            ocr_extracted_data, '{archive_reading,file_id}', to_jsonb(file_id))
        WHERE ocr_extracted_data ? 'archive_reading'
          AND NOT ocr_extracted_data->'archive_reading' ? 'file_id'
    """)


@pytest_asyncio.fixture
async def book(db_tx):
    await db_tx.execute("""
        CREATE TEMP TABLE clients (id int, full_name text, assigned_to text, status text,
            deleted_at timestamptz, visa_expiry_date date, current_visa_type text, client_type text);
        CREATE TEMP TABLE practice_types (id int, code text, category text, name text);
        CREATE TEMP TABLE practices (id int, client_id int, family_member_id int,
            practice_type_id int, practice_type_code text, status text, start_date date,
            inquiry_date timestamptz, completion_date timestamptz,
            created_at timestamptz DEFAULT now());
        CREATE TEMP TABLE client_family_members (id int, client_id int, full_name text,
            visa_expiry date, current_visa_type text);
        CREATE TEMP TABLE documents (id int, client_id int, family_member_id int,
            document_type text, file_name text, status text DEFAULT 'active', file_id text,
            expiry_date date, issue_date date, created_at timestamptz DEFAULT now(),
            deleted_at timestamptz, is_archived bool DEFAULT false,
            ocr_extracted_data jsonb DEFAULT '{}'::jsonb, file_url text, google_drive_file_url text);
        INSERT INTO practice_types VALUES
            (1, 'kitas_e23', 'kitas', 'Sample KITAS'),
            (2, 'pt_setup', 'company', 'Sample Company'),
            (3, 'kitas_born', 'kitas', 'Sample Newborn');
    """)
    today = today_wita()

    async def client(
        number: int,
        days: int | None = None,
        *,
        status: str = "active",
        assigned_to: str = LEAD,
        current_visa_type: str | None = None,
    ) -> None:
        end = None if days is None else today + timedelta(days=days)
        await db_tx.execute(
            "INSERT INTO clients VALUES ($1, $2, $3, $4, NULL, $5, $6, 'individual')",
            number,
            f"Sample {number}",
            assigned_to,
            status,
            end,
            current_visa_type,
        )

    async def read(owners: list[str] | None = None) -> dict[int, dict[str, Any]]:
        rows = await fetch_renewals(db_tx, owners, today=today)
        return {row["client_id"]: row for row in rows if row["relative_id"] is None}

    return db_tx, client, read, today


async def test_only_active_clients_in_scope_ordered_nearest_first(book) -> None:
    _, client, read, _ = book
    await client(1, 20)
    await client(2, 10, assigned_to="synthetic-other")
    await client(3, 10, status="inactive")
    assert list(await read([LEAD])) == [1]
    assert await read([]) == {}
    rows = await read(None)
    assert list(rows) == [2, 1]
    assert (rows[1]["owner"], rows[1]["days_left"]) == (LEAD, 20)


async def test_an_open_stay_case_is_followed_and_another_case_is_not(book) -> None:
    conn, client, read, _ = book
    for number in (1, 2, 3, 4):
        await client(number, 20)
    await conn.execute("""
        INSERT INTO practices (id, client_id, family_member_id, practice_type_id, status) VALUES
            (10, 1, NULL, 1, 'on_process'),
            (11, 2, NULL, 2, 'on_process'),
            (12, 3, 5, 1, 'on_process'),
            (13, 4, NULL, 1, 'cancelled')
    """)
    rows = await read()
    assert rows[1]["action"] == "follow_case"
    assert rows[1]["case"] == {"id": 10, "status": "on_process", "name": "Sample KITAS"}
    assert {rows[n]["action"] for n in (2, 3, 4)} == {"contact"}


async def test_a_permit_without_a_date_is_looked_for(book) -> None:
    conn, client, read, _ = book
    await client(1)
    await client(2, current_visa_type="ITAS E28A")
    await client(3)
    await client(4)
    await conn.execute("""
        INSERT INTO documents (id, client_id, family_member_id, document_type, file_name) VALUES
            (20, 1, NULL, 'kitas', '2028-02-22 ITAS sample.pdf'),
            (21, 3, 5, 'kitas', 'child.pdf'),
            (22, 4, NULL, 'other', 'habitas contract.pdf')
    """)
    rows = await read()
    found = {n: (r["action"], r["document_id"], r["suggested_date"]) for n, r in rows.items()}
    assert found == {1: ("find_date", 20, date(2028, 2, 22)), 2: ("find_date", None, None)}


async def test_a_permit_read_in_the_archive_is_opened_by_a_person(book) -> None:
    """Nobody has checked whose permit it is: it is a paper to open, and no day is proposed."""
    conn, client, read, _ = book
    for number in range(1, 16):
        await client(number)
    await conn.execute("""
        INSERT INTO documents (id, client_id, document_type, file_name, ocr_extracted_data) VALUES
            (30, 1, 'visa', 'scan.pdf', '{"archive_reading":
                {"reader": 5, "permit_kind": "evisa", "entry_deadline": "2026-03-01"}}'),
            (31, 1, 'misc_document', 'older.pdf', '{"archive_reading":
                {"reader": 5, "permit_kind": "itk", "expiry_date": "2025-03-01"}}'),
            (32, 2, 'kitas', '2028-02-22 ITAS sample.pdf', '{"archive_reading":
                {"reader": 5, "permit_kind": "itas", "expiry_date": "2028-02-22"}}'),
            (33, 3, 'visa', 'not a permit.pdf', '{"archive_reading": {"reader": 5}}'),
            (34, 4, 'visa', 'first readers.pdf', '{"archive_reading":
                {"reader": 4, "permit_kind": "evisa", "entry_deadline": "2026-03-01"}}'),
            (35, 5, 'visa', 'never read.pdf', '{}'),
            (36, 6, 'visa', 'open case.pdf', '{"archive_reading":
                {"reader": 5, "permit_kind": "evisa", "entry_deadline": "2026-03-01"}}'),
            (37, 7, 'kitas', '2027-01-01 ITAS sample.pdf', NULL),
            (38, 7, 'other', 'later.pdf', '{"archive_reading":
                {"reader": 5, "permit_kind": "itas", "expiry_date": "2099-03-01"}}'),
            (39, 8, 'kitas', 'nobody read it.jpg', NULL),
            (40, 8, 'visa', 'over.pdf', '{"archive_reading":
                {"reader": 5, "permit_kind": "evisa", "entry_deadline": "2019-03-01"}}'),
            (41, 9, 'merp', 're-entry.pdf', '{"archive_reading":
                {"reader": 5, "permit_kind": "imk", "expiry_date": "2099-03-01"}}'),
            (42, 10, 'kitas', '2099-03-01 KITAS re-entry.pdf', '{"archive_reading":
                {"reader": 5, "permit_kind": "imk", "expiry_date": "2099-03-01"}}'),
            (43, 11, 'visa', 'another file now.pdf', '{"archive_reading":
                {"reader": 5, "file_id": "old", "permit_kind": "itk"}}'),
            (44, 12, 'kitas', '2028-02-22 ITAS new file.pdf', '{"archive_reading":
                {"reader": 5, "file_id": "old", "permit_kind": "imk"}}'),
            (47, 15, 'kitas', '2028-02-22 ITAS not understood.pdf', '{"archive_reading":
                {"reader": 5}}')
    """)
    await conn.execute("""
        INSERT INTO documents (id, client_id, status, document_type, file_id,
                               google_drive_file_url, file_url, ocr_extracted_data) VALUES
            (45, 13, 'verified', 'visa', ' ', 'https://drive.test/file/d/a_1/view', 'https://x.test/?id=b-2',
             '{"archive_reading": {"reader": 5, "file_id": "a_1", "permit_kind": "itk"}}'),
            (46, 14, NULL, 'visa', NULL, NULL, 'https://x.test/open?id=b-2',
             '{"archive_reading": {"reader": 5, "file_id": "b-2", "permit_kind": "itk"}}')
    """)
    await _files(conn)
    await conn.execute(
        "INSERT INTO practices (id, client_id, practice_type_id, status) VALUES (9, 6, 1, 'new')"
    )
    rows = await read()
    found = {n: (r["action"], r["document_id"], r["suggested_date"]) for n, r in rows.items()}
    assert found == {
        1: ("find_date", 30, None),
        2: ("find_date", 32, None),
        7: ("find_date", 38, None),
        8: ("find_date", 39, None),
        12: ("find_date", 44, date(2028, 2, 22)),
        13: ("find_date", 45, None),
        14: ("find_date", 46, None),
        15: ("find_date", 47, date(2028, 2, 22)),
    }


async def test_the_permit_of_a_relative_read_in_the_archive_is_on_their_row(book) -> None:
    conn, client, _, today = book
    await client(1)
    await conn.execute("INSERT INTO client_family_members VALUES (1, 1, 'Sample Child')")
    await conn.execute("""
        INSERT INTO documents (id, client_id, family_member_id, document_type, ocr_extracted_data)
        VALUES (45, 1, 1, 'visa', '{"archive_reading":
            {"reader": 5, "permit_kind": "itas", "expiry_date": "2026-03-01"}}')
    """)
    await _files(conn)
    rows = await fetch_renewals(conn, None, today=today)
    found = [(r["relative_id"], r["action"], r["document_id"], r["suggested_date"]) for r in rows]
    assert found == [(1, "find_date", 45, None)]


async def test_a_deleted_or_dated_paper_of_the_archive_is_not_opened(book) -> None:
    conn, client, read, today = book
    for number in range(1, 8):
        await client(number)
    await conn.execute(
        """
        INSERT INTO documents (id, client_id, document_type, file_name, expiry_date, deleted_at,
                               is_archived, status, ocr_extracted_data)
        SELECT id, id, type, 'a.pdf', day, gone, hidden, state, '{"archive_reading":
            {"reader": 5, "permit_kind": "itk", "expiry_date": "2026-03-01"}}'::jsonb
        FROM (VALUES (1, 'other', NULL::date, now(), false, 'active'),
                     (2, 'other', $1, NULL, false, 'active'),
                     (3, 'other', NULL, NULL, true, 'active'),
                     (4, 'other', NULL, NULL, false, 'deleted'),
                     (5, 'other', NULL, NULL, false, 'rejected'),
                     (6, 'kitas', NULL, NULL, false, 'deleted'),
                     (7, 'kitas', NULL, NULL, false, 'rejected')
             ) AS v (id, type, day, gone, hidden, state)
        """,
        today + timedelta(days=20),
    )
    await _files(conn)
    assert await read() == {}


async def test_the_row_has_the_file_of_the_paper_to_open(book) -> None:
    conn, client, read, _ = book
    for number in range(1, 6):
        await client(number)
    await conn.execute("""
        INSERT INTO documents (id, client_id, document_type, file_name, google_drive_file_url,
                               file_url) VALUES
            (50, 1, 'kitas', 'one.pdf', 'https://drive.test/one', 'https://x.test/old'),
            (51, 2, 'kitas', 'two.pdf', '', 'https://x.test/two'),
            (52, 3, 'kitas', 'three.pdf', 'javascript:alert(1)', NULL)
    """)
    await conn.execute("UPDATE clients SET visa_expiry_date = current_date + 9 WHERE id = 4")
    await conn.execute("UPDATE clients SET current_visa_type = 'ITAS' WHERE id = 5")
    rows = await read()
    assert {n: (r["document_name"], r["document_url"]) for n, r in rows.items()} == {
        1: ("one.pdf", "https://drive.test/one"),
        2: ("two.pdf", "https://x.test/two"),
        3: ("three.pdf", None),
        4: (None, None),
        5: (None, None),
    }


async def test_a_relative_has_their_own_row_papers_and_cases(book) -> None:
    conn, client, _, today = book
    await client(1, 400)
    await client(2, 20, status="inactive")
    await client(3, 400, assigned_to="synthetic-other")
    await conn.execute(
        """
        INSERT INTO client_family_members VALUES
            (1, 1, 'Sample Child', $1, 'E31B'),
            (5, 1, 'Sample Baby', $1, 'E31B'),
            (6, 1, 'Sample Wife', NULL, 'ITAS'),
            (7, 2, 'Of Nobody', $1, 'E31B'),
            (8, 3, 'Of Another', $1, 'E31B'),
            (9, 1, 'Sample Son', NULL, NULL)
        """,
        today + timedelta(days=50),
    )
    await conn.execute(
        "INSERT INTO documents (id, client_id, family_member_id, document_type, file_name,"
        " expiry_date, issue_date) VALUES (40, 1, 1, 'kitas', 'a.pdf', $1, $2),"
        " (41, 1, 6, 'kitas', '2028-02-22 ITAS sample.pdf', NULL, NULL)",
        today + timedelta(days=30),
        today - timedelta(days=335),
    )
    await conn.execute(
        "INSERT INTO practices (id, client_id, family_member_id, practice_type_id, status)"
        " VALUES (50, 1, 1, 1, 'on_process'), (51, 1, NULL, 1, 'on_process'),"
        " (52, 1, 5, 3, 'on_process')"
    )
    rows = await fetch_renewals(conn, [LEAD], today=today)
    assert [
        (r["client_id"], r["relative_id"], r["relative_name"], r["action"], r["document_id"])
        for r in rows
    ] == [
        (1, 1, "Sample Child", "follow_case", 40),
        (1, 5, "Sample Baby", "follow_case", None),
        (1, 6, "Sample Wife", "find_date", 41),
    ]
    assert (rows[0]["case"]["id"], rows[0]["days_left"], rows[0]["owner"]) == (50, 30, LEAD)
    assert rows[2]["suggested_date"] == date(2028, 2, 22)


async def test_visit_visa_without_itk_asks_to_confirm_stamp_not_certain_expiry(book) -> None:
    conn, client, read, today = book
    await client(1)
    await client(2)
    visa_end = today + timedelta(days=25)
    itk_end = today + timedelta(days=18)
    await conn.execute(
        """
        INSERT INTO documents (id, client_id, document_type, file_name, issue_date, expiry_date)
        VALUES
            (60, 1, 'visit visa', 'visit-1.pdf', $1, $2),
            (61, 2, 'visit visa', 'visit-2.pdf', $1, $2),
            (62, 2, 'itk', 'itk-2.pdf', $3, $4)
        """,
        visa_end - timedelta(days=90),
        visa_end,
        today - timedelta(days=12),
        itk_end,
    )
    rows = await read()
    assert rows[1]["action"] == "file_stamp"
    assert rows[1]["date"] is None
    assert rows[1]["days_left"] is None
    assert rows[1]["old_date"] == visa_end
    assert rows[1]["permit"] == "Visit visa"
    assert rows[1]["document_id"] == 60
    assert rows[2]["action"] == "contact"
    assert rows[2]["date"] == itk_end
    assert rows[2]["days_left"] == 18
    assert rows[2]["document_id"] == 62


async def test_the_stamp_that_only_the_archive_reader_saw_is_a_stamp(book) -> None:
    conn, *_ = book
    await conn.execute("""
        INSERT INTO documents (id, client_id, document_type, file_name, ocr_extracted_data) VALUES
            (70, 1, 'visa', 'a.pdf', '{"archive_reading": {"reader": 5, "permit_kind": "itk"}}'),
            (71, 1, 'visa', 'b.pdf', '{"raw_response": {"permit_kind": "evisa"},
                "archive_reading": {"reader": 5, "permit_kind": "itk"}}'),
            (72, 1, 'visa', 'c.pdf', '{"archive_reading": {"reader": 5, "permit_kind": "evisa"}}'),
            (73, 1, 'visa', 'd.pdf', '{"raw_response": {"permit_kind": "itk"}}'),
            (74, 1, 'visa', 'e.pdf', '{"archive_reading": {"reader": 4, "permit_kind": "itk"}}'),
            (75, 1, 'visa', 'f.pdf', '{"archive_reading":
                {"reader": 5, "file_id": "old", "permit_kind": "itk"}}')
    """)
    await _files(conn)
    missing = await _fetch_visit_docs_missing_stamp(conn, list(range(70, 76)))
    assert missing == {71, 72, 74, 75}
