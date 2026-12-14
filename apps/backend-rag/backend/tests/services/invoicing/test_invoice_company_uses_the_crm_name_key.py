"""An invoice's company is matched by the CRM's company-name key, not a looser normaliser.

`company_name_key` folds the dotted "P.T." to "PT" on top of the affix rule; the invoice
resolver and search used to skip that fold, so "P.T. Example Nusa" missed "PT Example Nusa"
and a second company row appeared. Synthetic, clearly fictional names only.
"""

from __future__ import annotations

from typing import Any

import pytest

from backend.company_names import company_name_key
from backend.services.invoicing import invoice_company
from backend.services.invoicing.invoice_company import (
    InvoiceCompanyError,
    parse_search_query,
    resolve_invoice_company,
    search_companies,
)

EXISTING = "PT Example Nusa"
# The spellings of the legal form that `company_name_key` folds to "PT" and the plain
# normaliser does not: the dotted form, with or without inner or trailing spaces and dot.
DOTTED_SPELLINGS = [
    "P.T. Example Nusa",
    "p.t. example nusa",
    "P. T. Example Nusa",
    "P.T Example Nusa",
    "P .T. EXAMPLE NUSA",
]


class FakeConn:
    """Just enough of an asyncpg connection for the resolver and the search."""

    def __init__(self, companies: list[tuple[int, str, str | None]]) -> None:
        self.companies = [
            {"id": i, "company_name": n, "npwp_company": npwp} for i, n, npwp in companies
        ]
        self.inserted: list[str] = []
        self.links: list[tuple[int, int]] = []

    async def fetch(self, sql: str, *args: Any) -> list[dict[str, Any]]:
        if "FROM client_company_links" in sql:
            return []
        if "FROM companies" in sql and "WHERE" not in sql:
            return [dict(c) for c in self.companies]
        raise AssertionError(f"unexpected fetch: {sql}")

    async def fetchval(self, sql: str, *args: Any) -> Any:
        if sql.startswith("INSERT INTO companies"):
            new_id = max(c["id"] for c in self.companies) + 1
            self.companies.append({"id": new_id, "company_name": args[0], "npwp_company": args[2]})
            self.inserted.append(args[0])
            return new_id
        raise AssertionError(f"unexpected fetchval: {sql}")

    async def execute(self, sql: str, *args: Any) -> None:
        if sql.startswith("INSERT INTO client_company_links"):
            self.links.append((args[0], args[1]))


async def resolve(conn: FakeConn, typed: str) -> int:
    return await resolve_invoice_company(
        conn,  # type: ignore[arg-type]
        1,
        company_id=None,
        name=typed,
        npwp=None,
        actor="synthetic.actor@example.invalid",
    )


@pytest.mark.parametrize("typed", DOTTED_SPELLINGS)
async def test_dotted_legal_form_resolves_to_the_existing_company(typed: str) -> None:
    assert company_name_key(typed) == company_name_key(EXISTING)
    conn = FakeConn([(7, EXISTING, None), (8, "PT Example Lain", None)])
    assert await resolve(conn, typed) == 7
    assert conn.inserted == []
    assert len(conn.companies) == 2


async def test_existing_dotted_name_is_found_by_the_plain_spelling() -> None:
    conn = FakeConn([(7, "P.T. Example Nusa", None)])
    assert await resolve(conn, "PT Example Nusa") == 7
    assert conn.inserted == []


async def test_two_dotted_rows_of_one_key_are_ambiguous_not_silently_picked() -> None:
    conn = FakeConn([(7, EXISTING, None), (9, "P.T. Example Nusa", None)])
    with pytest.raises(InvoiceCompanyError) as raised:
        await resolve(conn, "P.T. Example Nusa")
    assert raised.value.status_code == 409


async def test_a_genuinely_different_name_still_creates_its_own_company() -> None:
    conn = FakeConn([(7, EXISTING, None)])
    created = await resolve(conn, "P.T. Example Samudra")
    assert created != 7
    assert conn.inserted == ["P.T. Example Samudra"]


@pytest.mark.parametrize("typed", DOTTED_SPELLINGS)
def test_search_words_for_a_dotted_spelling_are_the_company_words(typed: str) -> None:
    assert parse_search_query(typed) == (["example", "nusa"], None)


async def test_search_ranks_the_company_of_the_dotted_spelling() -> None:
    conn = FakeConn(
        [(7, EXISTING, None), (8, "PT Example Lain", None), (9, "Nusa Example Baru", None)]
    )
    found = await search_companies(conn, 1, "P.T. Example Nusa")  # type: ignore[arg-type]
    assert [row["id"] for row in found] == [7, 9]


async def test_search_finds_a_company_stored_with_the_dotted_form() -> None:
    conn = FakeConn([(7, "P.T. Example Nusa", None), (8, "PT Example Lain", None)])
    found = await search_companies(conn, 1, "PT Example Nusa")  # type: ignore[arg-type]
    assert [row["id"] for row in found] == [7]


def test_match_tier_takes_the_crm_key_of_a_stored_name() -> None:
    key = company_name_key("P.T. Example Nusa")
    assert invoice_company.match_tier(key, ["example", "nusa"]) == 0
