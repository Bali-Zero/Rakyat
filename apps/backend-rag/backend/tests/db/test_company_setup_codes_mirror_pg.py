"""Kita copies by hand the type codes of the service group `company_setup` (migration 441).

`COMPANY_SETUP_TYPE_CODES` in the frontend must be the members of that group plus the retired type
`new_pt`. The migrations resolve members by `practice_types.code`, and a database built from them
alone lacks the codes of the group, so the test adds the missing types and runs the member insert
of 441 again, all inside the rolled-back transaction.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[2]
TS_FILE = BACKEND.parents[1] / "mouth" / "src" / "lib" / "types" / "practice-subject.ts"
MIGRATION = BACKEND / "db" / "migrations_v2" / "441_service_links.sql"
RETIRED = {"new_pt"}


def _frontend_codes() -> set[str]:
    found = re.search(
        r"COMPANY_SETUP_TYPE_CODES: readonly string\[\] = \[(.*?)\];",
        TS_FILE.read_text(encoding="utf-8"),
        re.DOTALL,
    )
    assert found, f"COMPANY_SETUP_TYPE_CODES not found in {TS_FILE}: update this test's parse"
    body = found.group(1)
    codes = re.findall(r'"([a-z0-9_]+)"', body)
    rest = re.sub(r'"[a-z0-9_]+"|//[^\n]*|[\s,]', "", body)
    assert codes and not rest, f"{TS_FILE}: the list must hold plain string literals, got {rest!r}"
    return set(codes)


@pytest.mark.asyncio
async def test_the_frontend_company_setup_codes_are_the_members_of_the_group(db_tx) -> None:
    seed = re.search(
        r"INSERT INTO service_group_members \(group_key, practice_type_id\)\s+"
        r"SELECT v\.group_key.*?DO NOTHING;",
        MIGRATION.read_text(encoding="utf-8"),
        re.DOTALL,
    )
    assert seed, f"member insert not found in {MIGRATION.name}"
    await db_tx.executemany(
        "INSERT INTO practice_types (code, name) VALUES ($1::varchar, $1::text) "
        "ON CONFLICT (code) DO NOTHING",
        [(code,) for _, code in re.findall(r"\('(\w+)', '(\w+)'\)", seed.group(0))],
    )
    await db_tx.execute(seed.group(0))
    rows = await db_tx.fetch(
        "SELECT pt.code FROM service_group_members m "
        "JOIN practice_types pt ON pt.id = m.practice_type_id WHERE m.group_key = 'company_setup'"
    )
    members = {row["code"] for row in rows}
    assert members, "the group company_setup has no members"
    assert RETIRED <= _frontend_codes(), (
        "COMPANY_SETUP_TYPE_CODES in apps/mouth/src/lib/types/practice-subject.ts lost the retired "
        f"type(s) {sorted(RETIRED - _frontend_codes())}: old practices of that type still count"
    )
    mirrored = _frontend_codes() - RETIRED
    assert mirrored == members, (
        "Edit COMPANY_SETUP_TYPE_CODES in apps/mouth/src/lib/types/practice-subject.ts: "
        f"missing {sorted(members - mirrored)}, not in the group {sorted(mirrored - members)}"
    )
