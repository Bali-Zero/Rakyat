"""Two syncs of one company at once: the write loop is serialised per company.

The loop that registers Drive files runs inside one transaction whose first
statement is a transaction-scoped advisory lock keyed on the company, so a
second concurrent sync of the same company waits for the first and then finds
every file already tracked. Here the pool is a stand-in that records the order
of its statements, the transaction boundaries and the OCR spawn.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.app.modules.crm import company_router
from backend.tests.unit.app.modules.crm.test_the_company_drive_sync_does_not_hold_the_loop import (
    COMPANY,
    _Database,
    _Transaction,
)

pytestmark = pytest.mark.asyncio

NPWP_A = "zz npwp a.pdf"
NPWP_B = "zz npwp b.pdf"
FILES = [
    {"id": "zz-file-a", "name": NPWP_A, "mimeType": "application/pdf"},
    {"id": "zz-file-b", "name": NPWP_B, "mimeType": "application/pdf"},
]


class _Drive:
    """A stand-in Drive client listing two npwp files, no folders."""

    def files(self) -> _Drive:
        return self

    def list(self, **kwargs: Any) -> MagicMock:
        request = MagicMock()
        request.execute = lambda: {"files": FILES}
        return request


class _OrderedDatabase(_Database):
    """The stand-in pool, recording the order of statements and boundaries."""

    def __init__(self) -> None:
        super().__init__()
        self.events: list[str] = []

    def transaction(self) -> _Transaction:
        database = self

        class _OrderedTransaction(_Transaction):
            async def __aenter__(self) -> _OrderedTransaction:
                database.events.append("transaction-enter")
                await super().__aenter__()
                return self

            async def __aexit__(self, *exc: object) -> bool:
                database.events.append("transaction-exit")
                return await super().__aexit__(*exc)

        return _OrderedTransaction(self)

    async def execute(self, sql: str, *args: Any) -> str:
        self.events.append("lock" if "pg_advisory_xact_lock" in sql else f"execute:{sql}")
        return await super().execute(sql, *args)

    async def fetchval(self, sql: str, *args: Any) -> Any:
        if "INSERT INTO company_documents" in sql:
            self.events.append("insert")
            return await super().fetchval(sql, *args)
        if "client_company_links" in sql:
            self.events.append("primary-client")
            return 5
        self.events.append("select-check")
        return await super().fetchval(sql, *args)


@pytest.fixture
def database(monkeypatch: pytest.MonkeyPatch) -> _OrderedDatabase:
    from google.oauth2 import service_account
    from googleapiclient import discovery

    monkeypatch.setenv("GOOGLE_CREDENTIALS_JSON", '{"type": "service_account"}')
    monkeypatch.delenv("GOOGLE_APPLICATION_CREDENTIALS", raising=False)
    monkeypatch.setattr(
        service_account.Credentials,
        "from_service_account_info",
        lambda *_a, **_k: MagicMock(name="credentials"),
    )
    monkeypatch.setattr(discovery, "build", lambda *_a, **_k: _Drive())
    monkeypatch.setattr(company_router, "_require_company_editor", AsyncMock())
    return _OrderedDatabase()


async def test_the_write_loop_runs_in_one_lock_held_transaction_before_any_ocr(
    database: _OrderedDatabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    spawned: list[Any] = []

    def _spawn(coro: Any, name: str) -> None:
        database.events.append("spawn")
        spawned.append(name)
        coro.close()

    monkeypatch.setattr(company_router, "spawn", _spawn)

    result = await company_router.sync_company_drive_folder(
        company_id=COMPANY, db=database, current_user={"email": "staff@example.test"}
    )

    # The lock is taken first inside the transaction, the tracked-check follows,
    # every insert stays inside the transaction, and the OCR spawn comes after it.
    assert database.events == [
        "primary-client",
        "transaction-enter",
        "lock",
        "select-check",
        "insert",
        "select-check",
        "insert",
        "transaction-exit",
        "spawn",
    ]
    assert database.executed == [
        ("SELECT pg_advisory_xact_lock(hashtext($1))", (f"company-drive-sync:{COMPANY}",))
    ]
    assert spawned == ["company_router_ocr_tasks"]
    assert result["added"] == 2 and result["ocr_queued"] == 2
    assert database.transaction_entered and database.transaction_exited
