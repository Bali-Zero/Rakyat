"""Q22: from "sending invoice" onward only admins change a practice's prices, and every
price change is logged to metadata.price_log — in every status.

Owner decision 2026-12-15 (be-crm-3): a practice whose status is sending_invoice,
on_process or completed has its prices (quoted_price, discount_amount, discount_reason,
actual_price) corrected only by CRM admins ("admin and administration" = the accounting
gate is_crm_admin). A PATCH that resends the stored value is not a change and passes.
Every real change appends one metadata.price_log entry per changed field, before the
invoice exactly like after it. Database fully mocked; every value is synthetic.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import asyncpg
import pytest
from fastapi import HTTPException

from backend.app.routers import crm_practices as router

CREATOR = {"email": "creator@example.invalid", "role": "consultant"}
ADMIN = {"email": "admin@example.invalid", "role": "admin"}
GUARD_DETAIL = "From invoice sending onward only admin and administration can change prices."


def _row(status: str, **overrides: Any) -> dict[str, Any]:
    row = {
        "id": 7,
        "status": status,
        "client_id": 42,
        "client_visible": True,
        "created_by": CREATOR["email"],
        "assigned_to": CREATOR["email"],
        "start_date": None,
        "completion_date": None,
        "discount_amount": None,
        "discount_reason": None,
        "metadata": {},
        "quoted_price": Decimal("2500000"),
        "actual_price": None,
        "client_lead": None,
        "practice_type_code": "ext_b1_voa",
    }
    return {**row, **overrides}


def _wire_conn(
    conn,
    *,
    status: str,
    locked_row: dict[str, Any] | None = None,
    append_error: Exception | None = None,
) -> list[dict[str, Any]]:
    """Simulate the row's metadata across the PATCH: the discount_log overwrite via
    execute, then the SQL jsonb_set price_log append via fetchrow."""
    locked = locked_row if locked_row is not None else _row(status)
    stored_meta: dict[str, Any] = dict(locked.get("metadata") or {})
    writes: list[dict[str, Any]] = []

    async def fetchrow(sql: str, *args: Any):
        if "UPDATE practices SET metadata = jsonb_set(" in sql:
            if append_error is not None:
                raise append_error
            entries = args[0]
            assert isinstance(entries, list), "price_log must bind a Python list, not json.dumps"
            log = stored_meta.get("price_log")
            stored_meta["price_log"] = [*(log if isinstance(log, list) else []), *entries]
            writes.append(dict(stored_meta))
            return {"metadata": dict(stored_meta)}
        if "FROM practices WHERE id = $1 FOR UPDATE" in sql and "actual_price" in sql:
            return locked
        if "SELECT p.status, p.client_id" in sql:
            return _row(status)
        return _row(status)

    async def execute(sql: str, *args: Any):
        if "UPDATE practices SET metadata = $1" in sql:
            stored_meta.clear()
            stored_meta.update(args[0])
            writes.append(dict(stored_meta))
        return "OK"

    conn.fetchrow = AsyncMock(side_effect=fetchrow)
    conn.execute = AsyncMock(side_effect=execute)
    conn._metadata_writes = writes
    return writes


async def _patch(
    mock_db_pool,
    mock_db_conn,
    *,
    status: str = "on_process",
    admin: bool = False,
    locked_row: dict[str, Any] | None = None,
    append_error: Exception | None = None,
    **fields: Any,
):
    txn = MagicMock()
    txn.__aenter__ = AsyncMock()
    txn.__aexit__ = AsyncMock(return_value=False)
    mock_db_conn.transaction = MagicMock(return_value=txn)
    _wire_conn(mock_db_conn, status=status, locked_row=locked_row, append_error=append_error)
    user = ADMIN if admin else CREATOR
    with (
        patch.object(router, "process_assignees", AsyncMock(return_value=None)),
        patch.object(router, "invalidate_cache", new=AsyncMock()),
        patch.object(router, "spawn"),
    ):
        try:
            await router.update_practice(
                request=MagicMock(),
                practice_id=7,
                updates=router.PracticeUpdate(**fields),
                db_pool=mock_db_pool,
                current_user=user,
            )
        except HTTPException as exc:
            return exc
    return None


def _wrote(conn) -> list[str]:
    calls = [str(c.args[0]) for c in conn.execute.await_args_list + conn.fetchrow.await_args_list]
    return [sql for sql in calls if "UPDATE practices" in sql or "INSERT INTO activity_log" in sql]


def _metadata_writes(conn) -> list[dict[str, Any]]:
    """Every metadata state written by the PATCH, in order (discount_log then price_log)."""
    return conn._metadata_writes


# (1) a non-admin who owns the practice is refused from "sending invoice" onward.


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status",
    ["sending_invoice", "on_process", "completed"],
)
@pytest.mark.parametrize(
    "fields",
    [
        {"quoted_price": Decimal("2700000")},
        {"discount_amount": Decimal("100000")},
        {"actual_price": Decimal("2400000")},
    ],
)
async def test_a_non_admin_cannot_change_a_price_from_invoice_onward(
    mock_db_pool, mock_db_conn, status, fields
):
    caught = await _patch(mock_db_pool, mock_db_conn, status=status, **fields)
    assert caught is not None and caught.status_code == 403
    assert caught.detail == GUARD_DETAIL
    assert _wrote(mock_db_conn) == []


@pytest.mark.asyncio
async def test_a_non_admin_cannot_change_the_discount_reason_on_completed(
    mock_db_pool, mock_db_conn
):
    caught = await _patch(
        mock_db_pool,
        mock_db_conn,
        status="completed",
        discount_reason="synthetic reason",
    )
    assert caught is not None and caught.status_code == 403
    assert caught.detail == GUARD_DETAIL
    assert _wrote(mock_db_conn) == []


# (2) an admin corrects the price: allowed, one price_log entry per changed field.


@pytest.mark.asyncio
async def test_an_admin_change_is_allowed_and_writes_one_log_entry_per_field(
    mock_db_pool, mock_db_conn
):
    caught = await _patch(
        mock_db_pool,
        mock_db_conn,
        admin=True,
        quoted_price=Decimal("2700000"),
        actual_price=Decimal("2400000"),
    )
    assert caught is None
    assert any("UPDATE practices" in sql for sql in _wrote(mock_db_conn))
    (meta,) = _metadata_writes(mock_db_conn)
    entries = meta["price_log"]
    assert [e["field"] for e in entries] == ["quoted_price", "actual_price"]
    by_field = {e["field"]: e for e in entries}
    assert by_field["quoted_price"]["previous"] == "2500000"
    assert by_field["quoted_price"]["value"] == "2700000"
    assert by_field["actual_price"]["previous"] is None
    assert by_field["actual_price"]["value"] == "2400000"
    for entry in entries:
        assert entry["changed_by"] == ADMIN["email"]
        assert entry["changed_at"]
        assert entry["status_at_change"] == "on_process"


@pytest.mark.asyncio
async def test_an_admin_discount_change_keeps_the_discount_log_and_adds_price_log(
    mock_db_pool, mock_db_conn
):
    caught = await _patch(
        mock_db_pool,
        mock_db_conn,
        admin=True,
        discount_amount=Decimal("100000"),
        discount_reason="synthetic reason",
    )
    assert caught is None
    # two writes: discount_log first, then price_log appended in SQL on top of it
    writes = _metadata_writes(mock_db_conn)
    assert len(writes) == 2
    meta = writes[-1]
    assert meta["discount_log"][-1]["amount"] == "100000"
    assert [e["field"] for e in meta["price_log"]] == ["discount_amount", "discount_reason"]
    entry = meta["price_log"][0]
    assert entry["previous"] is None
    assert entry["value"] == "100000"
    assert entry["changed_by"] == ADMIN["email"]


# (3) before the invoice the owner still changes the price — and the change is logged.


@pytest.mark.asyncio
async def test_an_owner_change_before_the_invoice_is_allowed_and_logged(mock_db_pool, mock_db_conn):
    caught = await _patch(
        mock_db_pool,
        mock_db_conn,
        status="waiting_documents",
        quoted_price=Decimal("2600000"),
    )
    assert caught is None
    assert any("UPDATE practices" in sql for sql in _wrote(mock_db_conn))
    (meta,) = _metadata_writes(mock_db_conn)
    (entry,) = meta["price_log"]
    assert entry["field"] == "quoted_price"
    assert entry["previous"] == "2500000"
    assert entry["value"] == "2600000"
    assert entry["changed_by"] == CREATOR["email"]
    assert entry["status_at_change"] == "waiting_documents"


# (4) resending the unchanged price is not a change: allowed, no log row.


@pytest.mark.asyncio
async def test_resending_the_same_price_on_process_is_allowed_and_unlogged(
    mock_db_pool, mock_db_conn
):
    caught = await _patch(
        mock_db_pool,
        mock_db_conn,
        status="on_process",
        quoted_price=Decimal("2500000"),
    )
    assert caught is None
    assert any("UPDATE practices" in sql for sql in _wrote(mock_db_conn))
    assert _metadata_writes(mock_db_conn) == []


# (5) a non-price field on a gated practice is unaffected.


@pytest.mark.asyncio
async def test_a_non_price_field_on_process_is_unaffected(mock_db_pool, mock_db_conn):
    caught = await _patch(
        mock_db_pool,
        mock_db_conn,
        status="on_process",
        notes="synthetic note",
    )
    assert caught is None
    assert any("UPDATE practices" in sql for sql in _wrote(mock_db_conn))
    assert _metadata_writes(mock_db_conn) == []


# (6) the decision is re-taken on the LOCKED row, and the history write is atomic.


@pytest.mark.asyncio
async def test_a_concurrent_move_to_sending_invoice_is_refused_on_the_locked_row(
    mock_db_pool, mock_db_conn
):
    caught = await _patch(
        mock_db_pool,
        mock_db_conn,
        status="waiting_documents",
        locked_row=_row("sending_invoice"),
        quoted_price=Decimal("2700000"),
    )
    assert caught is not None and caught.status_code == 403
    assert caught.detail == GUARD_DETAIL
    assert _wrote(mock_db_conn) == []
    assert mock_db_conn.fetchrow.await_count == 2  # early read + locked read, no UPDATE


@pytest.mark.asyncio
async def test_a_failing_price_log_append_fails_the_patch_and_rolls_back(
    mock_db_pool, mock_db_conn
):
    caught = await _patch(
        mock_db_pool,
        mock_db_conn,
        admin=True,
        quoted_price=Decimal("2700000"),
        append_error=asyncpg.CheckViolationError("synthetic price_log rejected"),
    )
    assert caught is not None and caught.status_code == 400
    txn = mock_db_conn.transaction.return_value
    exc_type, exc, _ = txn.__aexit__.await_args.args
    assert exc_type is asyncpg.CheckViolationError
    assert isinstance(exc, asyncpg.CheckViolationError)
    assert not any("INSERT INTO activity_log" in sql for sql in _wrote(mock_db_conn))


@pytest.mark.asyncio
async def test_price_log_uses_the_locked_values_and_returns_the_merged_metadata(
    mock_db_pool, mock_db_conn
):
    locked = _row(
        "on_process",
        quoted_price=Decimal("2600000"),
        metadata={"price_log": [{"field": "quoted_price", "value": "2600000"}], "keep": "yes"},
    )
    writes = _wire_conn(mock_db_conn, status="on_process", locked_row=locked)
    txn = MagicMock()
    txn.__aenter__ = AsyncMock()
    txn.__aexit__ = AsyncMock(return_value=False)
    mock_db_conn.transaction = MagicMock(return_value=txn)
    with (
        patch.object(router, "process_assignees", AsyncMock(return_value=None)),
        patch.object(router, "invalidate_cache", new=AsyncMock()),
        patch.object(router, "spawn"),
    ):
        result = await router.update_practice(
            request=MagicMock(),
            practice_id=7,
            updates=router.PracticeUpdate(quoted_price=Decimal("2700000")),
            db_pool=mock_db_pool,
            current_user=ADMIN,
        )
    (meta,) = writes
    assert meta["keep"] == "yes"
    assert [e["value"] for e in meta["price_log"]] == ["2600000", "2700000"]
    assert meta["price_log"][-1]["previous"] == "2600000"
    assert result["metadata"] == meta
