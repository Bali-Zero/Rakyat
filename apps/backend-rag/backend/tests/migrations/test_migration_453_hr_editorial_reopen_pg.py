"""Editorial reopen: migration 453's trigger and HREditorialService.reopen_entry, on a real Postgres.

Same schema, pools and helpers as test_migration_450_hr_editorial_pg. Synthetic ids only.
"""

from __future__ import annotations

from pathlib import Path

import asyncpg
import pytest

from backend.app.services.hr.hr_service import (
    BonusPeriodLockedError,
    SelfApprovalError,
)
from backend.db.migration_base import split_migration_sql
from backend.tests.migrations.test_hr_bonus_payroll_locks import env  # noqa: F401
from backend.tests.migrations.test_migration_450_hr_editorial_pg import (  # noqa: F401
    NOV1,
    REVIEWER,
    Ed,
    _close_row,
    _conflict,
    _count,
    _create,
    _logged,
    _positions,
    _review,
    book,
)

pytestmark = pytest.mark.integration

FILE_453 = (
    Path(__file__).resolve().parents[2] / "db" / "migrations_v2" / "453_hr_editorial_reopen.sql"
)
BACK_TO_PENDING = """UPDATE hr_editorial_entries
    SET decision = NULL, approved_idr = NULL, decision_note = NULL, decided_by = NULL,
        decided_at = NULL, ledger_id = NULL, version = version + 1, updated_at = NOW()
    WHERE id = $1"""
ADMIN = {"reviewer_id": "tm-admin", "reviewer_email": "fake.admin@example.com"}


async def _reopen(book: Ed, entry: dict, **over) -> dict:
    args = {"entry_id": entry["id"], "version": entry["version"], **ADMIN, **over}
    return await book.svc.reopen_entry(**args)


async def _ledger(book: Ed, ledger_id: int):
    return await book.env.pool.fetchrow("SELECT * FROM hr_bonus_ledger WHERE id=$1", ledger_id)


# ─── THE TRIGGER ─────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_trigger_allows_only_back_to_pending_once_the_ledger_row_is_withdrawn(
    book: Ed,
) -> None:
    pool = book.env.pool
    entry = await _create(book)
    decided = await _review(book, entry)
    # Back to pending while the ledger row is still approved: refused.
    with pytest.raises(asyncpg.exceptions.RaiseError, match="immutable"):
        await pool.execute(BACK_TO_PENDING, entry["id"])
    await pool.execute(
        "UPDATE hr_bonus_ledger SET status='rejected' WHERE id=$1", decided["ledger_id"]
    )
    await pool.execute(BACK_TO_PENDING, entry["id"])
    row = await pool.fetchrow("SELECT * FROM hr_editorial_entries WHERE id=$1", entry["id"])
    assert row["decision"] is None
    assert row["ledger_id"] is None
    assert row["version"] == decided["version"] + 1


@pytest.mark.asyncio
async def test_trigger_still_refuses_every_other_change_to_a_decided_row(book: Ed) -> None:
    pool = book.env.pool
    entry = await _create(book)
    await _review(book, entry, "rejected")
    for sql in (
        "UPDATE hr_editorial_entries SET title='x' WHERE id=$1",
        "UPDATE hr_editorial_entries SET decision_note='x' WHERE id=$1",
        "UPDATE hr_editorial_entries SET decision=NULL, decided_at=NULL, decided_by=NULL,"
        " title='x', version=version+1 WHERE id=$1",
        "UPDATE hr_editorial_entries SET decision=NULL, decided_at=NULL, decided_by=NULL WHERE id=$1",
        "DELETE FROM hr_editorial_entries WHERE id=$1",
    ):
        with pytest.raises(asyncpg.exceptions.RaiseError, match="immutable"):
            await pool.execute(sql, entry["id"])
    # The one allowed shape works for a rejected entry (it has no ledger row).
    await pool.execute(BACK_TO_PENDING, entry["id"])


@pytest.mark.asyncio
async def test_453_rolls_back_to_the_450_body_and_reapplies(book: Ed) -> None:
    pool = book.env.pool
    forward, rollback = split_migration_sql(FILE_453.read_text(encoding="utf-8"))
    assert rollback, "453 has no rollback marker the runner can find"
    entry = await _create(book)
    await _review(book, entry, "rejected")
    for _ in range(2):  # idempotent
        await pool.execute(forward)
    await pool.execute(rollback)
    with pytest.raises(asyncpg.exceptions.RaiseError, match="immutable"):
        await pool.execute(BACK_TO_PENDING, entry["id"])
    await pool.execute(forward)
    await pool.execute(BACK_TO_PENDING, entry["id"])


# ─── THE SERVICE ─────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_reopen_an_approved_entry_withdraws_the_bonus_then_it_books_a_new_one(
    book: Ed,
) -> None:
    entry = await _create(book)
    decided = await _review(book, entry, note="ok")
    old_ledger = decided["ledger_id"]
    out = await _reopen(book, decided)
    assert out["status"] == "pending"
    assert (out["decision"], out["approved_idr"], out["decision_note"]) == (None, None, None)
    assert (out["decided_by"], out["decided_at"], out["ledger_id"]) == (None, None, None)
    assert out["version"] == decided["version"] + 1
    row = await _ledger(book, old_ledger)
    assert row["status"] == "rejected"
    assert row["approved_by"] == "tm-admin"
    assert row["approved_at"] is not None
    assert row["notes"].startswith("ok\n[editorial reopened by fake.admin@example.com at ")
    book.cache.assert_awaited_with("zantara:hr_bonuses:*")
    # Decided again with the bumped version: a NEW ledger row, the old one stays as audit.
    again = await _review(book, out, "approved")
    assert again["ledger_id"] != old_ledger
    assert again["ledger_status"] == "approved"
    assert await _count(book, "hr_bonus_ledger") == 2
    assert (await _ledger(book, old_ledger))["status"] == "rejected"


@pytest.mark.asyncio
async def test_reopen_a_rejected_entry_and_decide_it_the_other_way(book: Ed) -> None:
    entry = await _create(book)
    decided = await _review(book, entry, "rejected", note="no")
    out = await _reopen(book, decided)
    assert (out["status"], out["version"]) == ("pending", decided["version"] + 1)
    assert await _count(book, "hr_bonus_ledger") == 0
    again = await _review(book, out, "approved")
    assert again["ledger_status"] == "approved"


@pytest.mark.asyncio
async def test_reopen_refuses_a_ledger_row_that_is_no_longer_approved(book: Ed) -> None:
    for status in ("reversed", "rejected"):
        entry = await _create(book, n={"reversed": 1, "rejected": 2}[status])
        decided = await _review(book, entry)
        await book.env.pool.execute(
            "UPDATE hr_bonus_ledger SET status=$2 WHERE id=$1", decided["ledger_id"], status
        )
        await _conflict(_reopen(book, decided), "not_reopenable")
        row = await book.env.pool.fetchrow(
            "SELECT decision, version, ledger_id FROM hr_editorial_entries WHERE id=$1",
            entry["id"],
        )
        assert (row["decision"], row["version"], row["ledger_id"]) == (
            "approved",
            decided["version"],
            decided["ledger_id"],
        )


@pytest.mark.asyncio
async def test_reopen_refuses_a_closed_month_and_leaves_everything_alone(book: Ed) -> None:
    entry = await _create(book)
    decided = await _review(book, entry)
    await _close_row(book)
    with pytest.raises(BonusPeriodLockedError, match="bonus run"):
        await _reopen(book, decided)
    assert (await _ledger(book, decided["ledger_id"]))["status"] == "approved"
    assert await _count(book, "hr_editorial_entries", "decision IS NOT NULL") == 1


@pytest.mark.asyncio
async def test_reopen_refuses_a_paid_row(book: Ed) -> None:
    entry = await _create(book)
    decided = await _review(book, entry)
    await _close_row(book)  # a paid bonus belongs to a run, and a run closes its month
    await book.env.pool.execute(
        "UPDATE hr_bonus_ledger SET status='paid', bonus_run_id=$2 WHERE id=$1",
        decided["ledger_id"],
        NOV1,
    )
    with pytest.raises(BonusPeriodLockedError):
        await _reopen(book, decided)
    assert (await _ledger(book, decided["ledger_id"]))["status"] == "paid"


@pytest.mark.asyncio
async def test_reopen_refuses_a_stale_version_the_author_and_a_pending_entry(book: Ed) -> None:
    entry = await _create(book)
    await _conflict(_reopen(book, entry), "not_reviewed")
    decided = await _review(book, entry)
    await _conflict(_reopen(book, decided, version=decided["version"] - 1), "version_conflict")
    with pytest.raises(SelfApprovalError):
        await _reopen(book, decided, reviewer_id="tm-a")
    assert await _count(book, "hr_editorial_entries", "decision IS NOT NULL") == 1
    assert (await _ledger(book, decided["ledger_id"]))["status"] == "approved"


@pytest.mark.asyncio
async def test_reopen_of_a_rejected_entry_whose_url_is_live_elsewhere_is_duplicate_url(
    book: Ed,
) -> None:
    first = await _create(book, 1)
    rejected = await _review(book, first, "rejected")
    # Same published piece, claimed again by someone else once the first was rejected.
    await _create(book, 1, member="tm-b")
    await _conflict(_reopen(book, rejected), "duplicate_url")
    assert await _count(book, "hr_editorial_entries", "decision = 'rejected'") == 1


@pytest.mark.asyncio
async def test_reopen_takes_its_locks_in_the_order_of_review(book: Ed) -> None:
    entry = await _create(book)
    decided = await _review(book, entry)
    seen = await _logged(
        book,
        lambda s: s.reopen_entry(entry_id=entry["id"], version=decided["version"], **ADMIN),
    )
    order = _positions(
        seen,
        [
            "hr_bonus_payout_allocation",
            "FROM hr_editorial_entries WHERE id = $1 FOR UPDATE",
            "pg_advisory_xact_lock_shared(hashtext($1))",
            "hr_bonus_month_closed",
            "UPDATE hr_bonus_ledger",
            "UPDATE hr_editorial_entries",
        ],
    )
    assert order == sorted(order)
