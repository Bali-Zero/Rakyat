"""Closed company accounts on real Postgres: the reading, and a new contact's assignee."""

from __future__ import annotations

from contextlib import asynccontextmanager
from unittest.mock import AsyncMock
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

import backend.app.routers.crm_clients as crm_clients
from backend.services.notifications.closed_mailboxes import (
    UNREADABLE_MAILBOXES,
    closed_accounts,
    closed_mailboxes,
)

pytestmark = pytest.mark.asyncio


class _OneConnection:
    """The pool both callers expect, over the test's rolled-back transaction."""

    def __init__(self, conn: asyncpg.Connection) -> None:
        self.conn = conn

    @asynccontextmanager
    async def acquire(self):
        yield self.conn


async def _member(
    conn, email: str, active: bool | None, full_name: str = "Some One", role: str = "member"
) -> None:
    await conn.execute(
        "INSERT INTO team_members (id, email, full_name, active, role, pin_hash) "
        "VALUES ($1, $2, $3, $4, $5, 'x')",
        str(uuid4()),
        email,
        full_name,
        active,
        role,
    )


@pytest_asyncio.fixture
async def clients_tx(db_tx):
    """Columns production has from legacy migrations; added inside the rolled-back transaction."""
    await db_tx.execute(
        "ALTER TABLE clients ADD COLUMN IF NOT EXISTS lead_source VARCHAR(100), "
        "ADD COLUMN IF NOT EXISTS updated_by VARCHAR(255)"
    )
    return db_tx


def _address(stem: str) -> str:
    return f"{stem}.{uuid4().hex[:8]}@balizero.com"


async def test_closed_means_an_inactive_row_and_no_active_one(db_tx) -> None:
    closed, reopened, unset, opened, nameless, shared, group = (
        _address(s) for s in ("closed", "reopened", "unset", "open", "nameless", "shared", "group")
    )
    await _member(db_tx, closed.upper(), False, "Closed\r\nOne")
    await _member(db_tx, reopened, False)
    await _member(db_tx, reopened.upper(), True)
    await _member(db_tx, unset, None)
    await _member(db_tx, opened, True)
    await _member(db_tx, nameless, False, "")
    # The card of a group company's staff is inactive from its first day: nobody left.
    await _member(db_tx, group, False, "Group Staff", role="group_staff")

    found = await closed_mailboxes(
        _OneConnection(db_tx),
        [f" {closed.title()} ", reopened, unset, opened, nameless, shared, group, None],
    )

    assert found == {closed: "Closed One", nameless: nameless.partition("@")[0]}


@pytest.mark.parametrize(
    ("kind", "kept"), [("closed", False), ("open", True), ("unknown", True), ("empty", True)]
)
async def test_a_new_contact_is_not_given_to_a_closed_account(
    clients_tx, monkeypatch, kind, kept
) -> None:
    db_tx = clients_tx
    monkeypatch.setattr(crm_clients, "invalidate_cache", AsyncMock())
    assignee = None if kind == "empty" else _address(kind)
    if kind in ("closed", "open"):
        await _member(db_tx, assignee, kind == "open")
    payload = crm_clients.ClientUpsertByPhone(
        phone_normalized=str(uuid4().int)[:13],
        full_name="New Contact",
        assigned_to=assignee.upper() if assignee else None,
    )

    result = await crm_clients.upsert_client_by_phone(
        payload, request=None, actor="test", db_pool=_OneConnection(db_tx)
    )

    stored = await db_tx.fetchval(
        "SELECT assigned_to FROM clients WHERE id = $1", result["client_id"]
    )
    assert result["was_created"] is True
    assert stored == (payload.assigned_to if kept else None)


async def test_an_existing_contact_keeps_its_closed_assignee(clients_tx, monkeypatch) -> None:
    db_tx = clients_tx
    monkeypatch.setattr(crm_clients, "invalidate_cache", AsyncMock())
    assignee = _address("closed")
    await _member(db_tx, assignee, False)
    phone = str(uuid4().int)[:13]
    cid = await db_tx.fetchval(
        "INSERT INTO clients (full_name, phone_normalized, assigned_to) "
        "VALUES ('Old Contact', $1, $2) RETURNING id",
        phone,
        assignee,
    )
    payload = crm_clients.ClientUpsertByPhone(
        phone_normalized=phone,
        full_name="Old Contact",
        assigned_to=assignee,
        strategic_recap="recap",
    )

    result = await crm_clients.upsert_client_by_phone(
        payload, request=None, actor="test", db_pool=_OneConnection(db_tx)
    )

    assert (result["client_id"], result["action"]) == (cid, "enriched")
    assert await db_tx.fetchval("SELECT assigned_to FROM clients WHERE id = $1", cid) == assignee


async def test_an_unreadable_mailbox_is_closed_for_mail_and_its_account_stays_open(
    clients_tx, monkeypatch
) -> None:
    """The person keeps the clients they are given: only the mail stops."""
    db_tx = clients_tx
    monkeypatch.setattr(crm_clients, "invalidate_cache", AsyncMock())
    pool = _OneConnection(db_tx)
    shared = _address("shared")
    for address in UNREADABLE_MAILBOXES:
        await db_tx.execute("DELETE FROM team_members WHERE lower(email) = $1", address)
        await _member(db_tx, address, True)

        assert await closed_mailboxes(pool, [address.upper(), shared]) == {
            address: address.partition("@")[0]
        }
        assert await closed_accounts(pool, [address, shared]) == {}
        payload = crm_clients.ClientUpsertByPhone(
            phone_normalized=str(uuid4().int)[:13], full_name="New Contact", assigned_to=address
        )
        result = await crm_clients.upsert_client_by_phone(
            payload, request=None, actor="test", db_pool=pool
        )
        stored = await db_tx.fetchval(
            "SELECT assigned_to FROM clients WHERE id = $1", result["client_id"]
        )
        assert stored == address
