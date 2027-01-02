"""The relatives' stay dates on a real PostgreSQL: whose papers, whose cases, whose typed date.

The tables live in the transaction of the test and hide the real ones. Invented rows only.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from backend.services.crm.client_attention import today_wita
from backend.services.crm.stay_dates import StayDate, fetch_stay_dates

pytestmark = pytest.mark.asyncio


async def test_relatives_are_answered_from_their_own_rows(db_tx) -> None:
    await db_tx.execute("""
        CREATE TEMP TABLE clients (id int, full_name text, client_type text,
            visa_expiry_date date, deleted_at timestamptz);
        CREATE TEMP TABLE client_family_members (id int, client_id int, full_name text,
            visa_expiry date, current_visa_type text);
        CREATE TEMP TABLE practice_types (id int, code text, category text);
        CREATE TEMP TABLE practices (id int, client_id int, family_member_id int,
            practice_type_id int, practice_type_code text, status text, start_date date,
            inquiry_date timestamptz,
            completion_date timestamptz, created_at timestamptz);
        CREATE TEMP TABLE documents (id int, client_id int, family_member_id int,
            document_type text, file_name text, status text DEFAULT 'active', expiry_date date,
            issue_date date, created_at timestamptz DEFAULT now(), deleted_at timestamptz,
            is_archived bool DEFAULT false, ocr_extracted_data jsonb DEFAULT '{}'::jsonb);
        INSERT INTO practice_types VALUES (1, 'other_epo', 'other'), (2, 'kitas_born', 'kitas');
    """)
    today = today_wita()
    card, own, typed = (today + timedelta(days=n) for n in (10, 40, 70))
    await db_tx.execute("INSERT INTO clients VALUES (1, 'Sample One', NULL, $1, NULL)", card)
    await db_tx.execute("INSERT INTO clients VALUES (2, 'Sample Gone', NULL, NULL, now())")
    await db_tx.execute(
        "INSERT INTO client_family_members (id, client_id, full_name, visa_expiry) VALUES"
        " (5, 1, 'Child A', NULL), (6, 1, 'Child B', $1), (7, 1, 'Child C', NULL),"
        " (8, 1, 'Child D', NULL), (9, 2, 'Child E', $1)",
        typed,
    )
    await db_tx.execute(
        "INSERT INTO documents (id, client_id, family_member_id, document_type, issue_date,"
        " expiry_date) VALUES (20, 1, 5, 'kitas', $1, $2), (21, 1, NULL, 'kitas', $1, $3),"
        " (22, 1, 7, 'kitas', $1, $2), (23, 1, 8, 'kitas', $1, $2)",
        today - timedelta(days=300),
        own,
        card,
    )
    await db_tx.execute("UPDATE client_family_members SET current_visa_type = 'E31B' WHERE id = 6")
    # An exit of relative 7, the birth of relative 8, and an exit of the client, not of a relative.
    await db_tx.execute(
        "INSERT INTO practices (id, client_id, family_member_id, practice_type_id, status,"
        " completion_date) VALUES (30, 1, 7, 1, 'completed', now() - interval '2 days'),"
        " (31, 1, 8, 2, 'completed', now() - interval '2 days'),"
        " (32, 1, NULL, 1, 'completed', now() - interval '2 days')"
    )

    stays = await fetch_stay_dates(db_tx, [1, 2], today=today, relatives=True)

    assert sorted(stays) == [5, 6, 7, 8]
    assert stays[5] == StayDate("known", own, "KITAS", 20)
    assert stays[6] == StayDate("known", typed, "KITAS")
    assert (stays[7].state, stays[7].case_id) == ("closed", 30)
    # the birth case of a relative is theirs, and gives a permit that is not on file
    assert (stays[8].state, stays[8].case_id) == ("renewed", 31)
    assert (await fetch_stay_dates(db_tx, [1], today=today))[1].case_id == 32
