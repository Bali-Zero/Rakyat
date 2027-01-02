"""Which case under way is of the client's next stay, read through PostgreSQL."""

from __future__ import annotations

import pytest

from backend.services.crm.stay_dates import fetch_open_cases


@pytest.mark.asyncio
async def test_the_newest_open_case_of_the_client_own_stay_is_read(db_tx) -> None:
    await db_tx.execute("""
        CREATE TEMP TABLE practice_types (id int, code text, category text, name text);
        CREATE TEMP TABLE practices (id int, client_id int, family_member_id int,
            practice_type_id int, practice_type_code text, status text, created_at timestamptz);
        INSERT INTO practice_types VALUES (1, 'kitas_x', 'kitas', 'Sample KITAS'),
            (2, 'tax_x', 'tax', 'Sample tax'), (3, 'other_epo', 'other', 'Sample exit'),
            (4, 'kitas_born', 'kitas', 'Sample newborn');
        INSERT INTO practices VALUES
            (10, 1, NULL, 1, NULL, 'on_process', now() - interval '2 days'),
            (11, 1, NULL, 1, NULL, 'inquiry', now() - interval '1 day'),
            (12, 1, NULL, 2, NULL, 'on_process', now()),
            (20, 2, 5, 1, NULL, 'on_process', now()),
            (30, 3, NULL, 1, NULL, 'completed', now()),
            (40, 4, NULL, 4, NULL, 'on_process', now()),
            (50, 5, NULL, 3, NULL, 'on_process', now()),
            (60, 6, NULL, NULL, 'kitas_x', 'on_process', now())
    """)
    # not a tax case, one of a relative, a completed one or the KITAS of a newborn
    found = await fetch_open_cases(db_tx, None)
    assert {client: case["id"] for client, case in found.items()} == {1: 11, 5: 50, 6: 60}
    assert found[1]["name"] == "Sample KITAS"
    assert list(await fetch_open_cases(db_tx, [5])) == [5]
