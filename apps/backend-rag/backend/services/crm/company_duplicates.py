"""Does a company like this one already exist? Read by every route that creates or renames one.

Two answers of different strength. The same NIB or NPWP, compared by its digits, is the
same legal entity: the write is refused. The same name (case, spacing, punctuation and a
leading PT / CV ignored) is only a warning: two legal entities may share a name (One Sponsor
Policy, SE 3/836/2026), so a name is never used to pick or link a company here.
"""

from __future__ import annotations

from typing import Any

from backend.company_names import company_name_key, nib_digits


async def find_nib_owner(conn: Any, nib: str | None, exclude_id: int | None = None) -> int | None:
    """Id of another company holding this NIB (digits compared), oldest first."""
    digits = nib_digits(nib)
    if not digits:
        return None
    rows = await conn.fetch(
        "SELECT id FROM companies WHERE regexp_replace(nib, '[^0-9]', '', 'g') = $1 ORDER BY id",
        digits,
    )
    return next((row["id"] for row in rows if row["id"] != exclude_id), None)


async def find_npwp_owner(conn: Any, npwp: str | None, exclude_id: int | None = None) -> int | None:
    """Id of another company holding this NPWP (digits compared), oldest first."""
    digits = nib_digits(npwp)
    if not digits:
        return None
    rows = await conn.fetch(
        "SELECT id FROM companies WHERE regexp_replace(npwp_company, '[^0-9]', '', 'g') = $1"
        " ORDER BY id",
        digits,
    )
    return next((row["id"] for row in rows if row["id"] != exclude_id), None)


async def find_same_name(conn: Any, name: str | None, exclude_id: int | None = None) -> list[int]:
    """Ids of the other companies whose name has the same key. The table is ~2k rows."""
    key = company_name_key(name)
    if not key:
        return []
    rows = await conn.fetch("SELECT id, company_name FROM companies ORDER BY id")
    return [
        row["id"]
        for row in rows
        if row["id"] != exclude_id and company_name_key(row["company_name"]) == key
    ]


def same_name_message(ids: list[int]) -> str:
    """Names the matching companies by id only: names and identifiers stay out of messages."""
    listed = ", ".join(f"#{company_id}" for company_id in ids[:5])
    more = f" and {len(ids) - 5} more" if len(ids) > 5 else ""
    return f"A company with the same name already exists (company {listed}{more})."
