"""Q37 (be-crm-h42 / be-crm-h69): the shared gate for a NEW client/company link.

Truth table of ``require_company_link_right`` on a mocked connection, plus the
one countable log line every refusal leaves. Synthetic data only (@example.test).
"""

from __future__ import annotations

import logging
import re
from typing import Any

import pytest

from backend.app.utils import client_pools
from backend.services.crm.company_link_access import (
    LINK_REFUSAL,
    CompanyLinkRefused,
    require_company_link_right,
)

A = "creator.person@example.test"
B = "pool.peer@example.test"
OTHER = "other.owner@example.test"
THIRD = "third.colleague@example.test"
IMPORT_LABEL = "company_extract_import"
DOORS = ["company_link_route", "practice_invoice_company"]
ADMIN = {"email": "director@example.test", "role": "admin"}
COMPANY_NAME = "PT Synthetic Secret"
CLIENT_ID = 987654321


def _user(email: str = A, role: str = "Tax Consultant") -> dict[str, str]:
    return {"email": email, "role": role}


def _owner(assigned=None, created=None, tax=None) -> dict[str, Any]:
    return {"assigned_to": assigned, "created_by": created, "tax_consultant": tax}


class _Conn:
    """The two reads the gate makes, in order: link row, then created_by; owners via fetch."""

    def __init__(self, *, linked: bool = False, created_by: Any = None, owners=()):
        self._linked = linked
        self._created_by = created_by
        self._owners = list(owners)
        self.queries: list[str] = []

    async def fetchrow(self, query: str, *args: Any) -> Any:
        self.queries.append(query)
        if "client_company_links" in query:
            return {"one": 1} if self._linked else None
        return {"created_by": self._created_by}

    async def fetch(self, query: str, *args: Any) -> list[Any]:
        self.queries.append(query)
        return self._owners


@pytest.fixture
def pool_ab(monkeypatch):
    monkeypatch.setattr(client_pools, "_VALIDATED", (frozenset({A, B}),))


@pytest.fixture(autouse=True)
def no_pools_by_default(monkeypatch):
    monkeypatch.setattr(client_pools, "_VALIDATED", ())
    monkeypatch.setattr(client_pools, "_LAST_ATTEMPT", None)


async def test_admin_passes_without_any_query():
    conn = _Conn(created_by=OTHER, owners=[_owner(assigned=THIRD)])
    await require_company_link_right(conn, 55, CLIENT_ID, ADMIN, door="company_link_route")
    assert conn.queries == []


async def test_existing_link_row_passes_regardless_of_ownership():
    # The caller has no other right on the company: only the link row lets them through.
    conn = _Conn(linked=True, created_by=OTHER, owners=[_owner(assigned=THIRD)])
    await require_company_link_right(conn, 55, CLIENT_ID, _user(A), door="company_link_route")
    assert len(conn.queries) == 1  # the link row; ownership is never read


@pytest.mark.parametrize("created_by", [None, "", "   "])
async def test_free_company_passes_for_a_non_admin_human(created_by):
    conn = _Conn(created_by=created_by, owners=[])
    await require_company_link_right(conn, 55, CLIENT_ID, _user(), door="company_link_route")
    # free was decided from created_by + owners: both reads happened, nothing more
    assert len(conn.queries) == 3


@pytest.mark.parametrize("door", DOORS)
@pytest.mark.parametrize("label", [IMPORT_LABEL, f" {IMPORT_LABEL} ", "manual_creation"])
async def test_import_label_without_clients_is_free_through_both_doors(caplog, label, door):
    conn = _Conn(created_by=label, owners=[])
    with caplog.at_level(logging.INFO, logger="backend.services.crm.company_link_access"):
        await require_company_link_right(conn, 55, CLIENT_ID, _user(), door=door)
    assert [r for r in caplog.records if r.msg == "company_link_refused"] == []


@pytest.mark.parametrize("door", DOORS)
@pytest.mark.parametrize(
    "owners",
    [
        [_owner(assigned=OTHER)],
        [_owner()],
        [_owner(created=IMPORT_LABEL)],
    ],
    ids=["followed_by_another", "followed_by_nobody", "client_imported_too"],
)
async def test_import_label_with_an_active_client_is_refused(owners, door):
    conn = _Conn(created_by=IMPORT_LABEL, owners=owners)
    with pytest.raises(CompanyLinkRefused) as caught:
        await require_company_link_right(conn, 55, CLIENT_ID, _user(), door=door)
    assert caught.value.detail == LINK_REFUSAL[door]


@pytest.mark.parametrize("created_by", [OTHER, f"  {OTHER.upper()} "], ids=["plain", "spaces"])
async def test_a_person_as_creator_still_owns_a_company_without_clients(created_by):
    conn = _Conn(created_by=created_by, owners=[])
    with pytest.raises(CompanyLinkRefused):
        await require_company_link_right(conn, 55, CLIENT_ID, _user(), door="company_link_route")


async def test_creator_equal_to_caller_up_to_case_and_spaces_passes():
    conn = _Conn(created_by=f"  {A.upper()} ", owners=[])
    await require_company_link_right(conn, 55, CLIENT_ID, _user(), door="company_link_route")


@pytest.mark.parametrize(
    "owners",
    [
        [_owner(assigned=A)],
        [_owner(created=A)],
        [_owner(tax=A)],
        [_owner(assigned=OTHER), _owner(tax=A.upper())],
    ],
    ids=["assignee", "creator", "tax_consultant", "one_of_two_links"],
)
async def test_ties_of_an_active_linked_client_pass(owners):
    conn = _Conn(created_by=OTHER, owners=owners)
    await require_company_link_right(conn, 55, CLIENT_ID, _user(), door="company_link_route")


async def test_pool_peer_of_an_owner_passes(pool_ab):
    conn = _Conn(created_by=OTHER, owners=[_owner(assigned=B)])
    await require_company_link_right(conn, 55, CLIENT_ID, _user(A), door="company_link_route")


@pytest.mark.parametrize("door", ["company_link_route", "practice_invoice_company"])
async def test_owned_company_without_any_tie_is_refused(door):
    conn = _Conn(created_by=OTHER, owners=[_owner(assigned=THIRD)])
    with pytest.raises(CompanyLinkRefused) as caught:
        await require_company_link_right(conn, 55, CLIENT_ID, _user(), door=door)
    assert caught.value.detail == LINK_REFUSAL[door]
    assert isinstance(caught.value.detail, str)


async def test_ended_link_admits_no_one_and_does_not_make_the_company_free():
    # The owners query returned nothing because the only link ended; a creator
    # elsewhere still owns the company.
    conn = _Conn(created_by=OTHER, owners=[])
    with pytest.raises(CompanyLinkRefused):
        await require_company_link_right(conn, 55, CLIENT_ID, _user(), door="company_link_route")


async def test_ended_link_on_a_company_with_no_creator_is_free():
    conn = _Conn(created_by=None, owners=[])
    await require_company_link_right(conn, 55, CLIENT_ID, _user(), door="company_link_route")


async def test_machine_role_is_refused_on_an_owned_company_even_as_owner(pool_ab):
    conn = _Conn(created_by=OTHER, owners=[_owner(assigned=A)])
    with pytest.raises(CompanyLinkRefused):
        await require_company_link_right(
            conn, 55, CLIENT_ID, _user(A, "internal"), door="company_link_route"
        )


# --- the one countable log line per refusal ---------------------------------


async def test_refusal_logs_exactly_one_countable_record(caplog):
    conn = _Conn(created_by=OTHER, owners=[_owner(assigned=THIRD)])
    with caplog.at_level(logging.INFO, logger="backend.services.crm.company_link_access"):
        with pytest.raises(CompanyLinkRefused):
            await require_company_link_right(
                conn, 55, CLIENT_ID, _user(), door="company_link_route"
            )
    records = [r for r in caplog.records if r.name == "backend.services.crm.company_link_access"]
    assert len(records) == 1
    rec = records[0]
    assert rec.msg == "company_link_refused"
    context = rec.__dict__.get("context")
    assert context["event"] == "company_link_refused"
    assert context["door"] == "company_link_route"
    assert context["company_id"] == 55
    assert isinstance(context["company_id"], int)
    assert re.fullmatch(r"actor:[0-9a-f]{10}", context["actor"])


async def test_refusal_record_names_no_one_and_nothing(caplog):
    conn = _Conn(created_by=OTHER, owners=[_owner(assigned=THIRD)])
    with caplog.at_level(logging.INFO, logger="backend.services.crm.company_link_access"):
        with pytest.raises(CompanyLinkRefused):
            await require_company_link_right(
                conn, 55, CLIENT_ID, _user(), door="practice_invoice_company"
            )
    rec = [r for r in caplog.records if r.name == "backend.services.crm.company_link_access"][0]
    context = rec.__dict__.get("context")
    whole = f"{rec.getMessage()} {rec.args!r} {context!r}"
    assert A not in whole
    assert "creator.person" not in whole  # the caller's local part
    assert COMPANY_NAME not in whole
    assert str(CLIENT_ID) not in whole
    assert "@" not in whole


@pytest.mark.parametrize(
    "conn,door",
    [
        (_Conn(created_by=OTHER, owners=[_owner(assigned=A)]), "company_link_route"),
        (_Conn(created_by=None, owners=[]), "company_link_route"),
        (_Conn(created_by=None, owners=[]), "practice_invoice_company"),
    ],
    ids=["pass_with_tie", "free_company", "free_company_form_door"],
)
async def test_pass_and_free_company_log_nothing(caplog, conn, door):
    with caplog.at_level(logging.INFO, logger="backend.services.crm.company_link_access"):
        await require_company_link_right(conn, 55, CLIENT_ID, _user(), door=door)
    records = [r for r in caplog.records if r.name == "backend.services.crm.company_link_access"]
    assert records == []


@pytest.mark.parametrize("door", ["company_link_route", "practice_invoice_company"])
async def test_refusal_texts_carry_no_identity(door):
    text = LINK_REFUSAL[door]
    assert "@" not in text
    assert re.search(r"\d{6,}", text) is None


@pytest.mark.parametrize("door", DOORS)
async def test_refusal_texts_state_the_rule_and_not_who_follows_the_company(door):
    # One text serves a company with a creator and no client, with clients of a colleague
    # and with clients nobody follows: a claim about who follows it would be false in some.
    text = LINK_REFUSAL[door].lower()
    assert "followed" not in text
    assert "only an admin, or a colleague who already manages" in text
    assert "ask an admin" in text
