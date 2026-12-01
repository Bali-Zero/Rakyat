"""Editorial recap: migration 450, HREditorialService and the run-close gate, on a real Postgres.

Same schema and pools as test_hr_bonus_payroll_locks (real 068 triggers, migrations 354-450).
Synthetic ids only.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import asyncpg
import pytest
import pytest_asyncio

from backend.app.services.hr import hr_editorial_service as ed
from backend.app.services.hr import hr_service
from backend.app.services.hr.hr_editorial_service import (
    EditorialConflictError,
    EditorialNotFoundError,
    EditorialValidationError,
    HREditorialService,
)
from backend.app.services.hr.hr_service import (
    BonusPeriodLockedError,
    BonusRunRefusedError,
    OffPayrollError,
    SelfApprovalError,
)
from backend.db.migration_base import split_migration_sql
from backend.tests.migrations.test_bonus_run_month_lock_pg import _BonusHold
from backend.tests.migrations.test_hr_bonus_payroll_locks import (  # noqa: F401
    SCHEMA,
    Env,
    _dsn,
    _open_followup,
    env,
)

pytestmark = pytest.mark.integration

FILE_450 = (
    Path(__file__).resolve().parents[2] / "db" / "migrations_v2" / "450_hr_editorial_recap.sql"
)
NOV1 = date(2026, 11, 1)
BOUND = 15
REVIEWER = {"reviewer_id": "tm-admin", "reviewer_email": "fake.admin@example.com"}
NEW_TABLES = (
    "hr_editorial_contributors",
    "hr_editorial_rates",
    "hr_editorial_entries",
    "hr_editorial_historical_imports",
    "hr_editorial_historical",
)


@dataclass
class Ed:
    env: Env
    svc: HREditorialService
    quick: HREditorialService  # lock_timeout 200ms
    cache: AsyncMock


def _today(monkeypatch, iso: str) -> None:
    day = date.fromisoformat(iso)
    monkeypatch.setattr(ed, "business_today", lambda: day)
    monkeypatch.setattr(hr_service, "business_today", lambda: day)


@pytest_asyncio.fixture
async def book(env: Env, monkeypatch) -> AsyncIterator[Ed]:  # noqa: F811
    _today(monkeypatch, "2026-11-30")
    cache = AsyncMock()
    monkeypatch.setattr(ed, "invalidate_cache", cache)
    svc = HREditorialService(env.pool)
    for member in ("tm-a", "tm-b"):
        await svc.set_contributor(team_member_id=member, enabled=True, updated_by="tm-admin")
    yield Ed(env, svc, HREditorialService(env.quick.db_pool), cache)


def _payload(n: int = 1, *, day: date = date(2026, 11, 20), kind: str = "article", **over) -> dict:
    return {
        "id": uuid4(),
        "published_on": day,
        "kind": kind,
        "title": f"Piece {n}",
        "proof_url": f"https://example.com/piece-{n}",
        **over,
    }


async def _create(book: Ed, n: int = 1, member: str = "tm-a", **over) -> dict:
    entry, _ = await book.svc.create_entry(team_member_id=member, entry=_payload(n, **over))
    return entry


async def _review(book: Ed, entry: dict, decision: str = "approved", **over) -> dict:
    args = {
        "entry_id": entry["id"],
        "decision": decision,
        "version": entry["version"],
        **REVIEWER,
        **over,
    }
    return await book.svc.review_entry(**args)


def _edit(entry: dict, **over) -> dict:
    keys = ("published_on", "kind", "title", "proof_url", "version")
    return {
        "entry_id": entry["id"],
        "team_member_id": entry["team_member_id"],
        **{k: entry[k] for k in keys},
        **over,
    }


async def _close_row(book: Ed, month: date = NOV1) -> None:
    await book.env.pool.execute(
        "INSERT INTO hr_bonus_runs(bonus_month, status, approved_by) VALUES ($1,'approved','tm-admin')",
        month,
    )


async def _count(book: Ed, table: str, where: str = "TRUE") -> int:
    return await book.env.pool.fetchval(f"SELECT count(*) FROM {table} WHERE {where}")


async def _conflict(awaitable, code: str, rows: list[int] | None = None) -> None:
    with pytest.raises(EditorialConflictError) as caught:
        await awaitable
    assert caught.value.code == code
    if rows is not None:
        assert caught.value.rows == rows


# ─── MIGRATION: apply, rollback, refusals ────────────────────────


def _split() -> tuple[str, str]:
    forward, rollback = split_migration_sql(FILE_450.read_text(encoding="utf-8"))
    assert rollback, "450 has no rollback marker the runner can find"
    return forward, rollback


@pytest.mark.asyncio
async def test_450_rolls_back_and_reapplies_on_an_empty_book(book: Ed) -> None:
    forward, rollback = _split()
    pool = book.env.pool
    editorial_row = (
        "INSERT INTO hr_bonus_ledger (employee_id, practice_type_code, amount_idr, status, awarded_at,"
        " source, reason) VALUES ($1,'editorial_article',1,'approved',now(),'editorial','why')"
    )
    for _ in range(2):  # the forward half is idempotent
        await pool.execute(forward)
    await pool.execute(rollback)
    for table in NEW_TABLES:
        assert await pool.fetchval("SELECT to_regclass($1)", f"{SCHEMA}.{table}") is None
    assert await pool.fetchval("SELECT to_regproc('hr_editorial_entry_lock')") is None
    with pytest.raises(asyncpg.CheckViolationError):
        await pool.execute(editorial_row, book.env.emp_id)
    await pool.execute(forward)
    for table in NEW_TABLES:
        assert await pool.fetchval("SELECT to_regclass($1)", f"{SCHEMA}.{table}") is not None
    assert await _count(book, "hr_editorial_rates") == 3
    await pool.execute(editorial_row, book.env.emp_id)


async def _seed_entry(book: Ed) -> None:
    await _create(book)


async def _seed_import(book: Ed) -> int:
    return await book.env.pool.fetchval(
        "INSERT INTO hr_editorial_historical_imports (snapshot_sha256, source_label, row_count,"
        " imported_by) VALUES (repeat('a',64),'fixture',0,'tm-admin') RETURNING id"
    )


async def _seed_archive(book: Ed) -> None:
    await book.env.pool.execute(
        "INSERT INTO hr_editorial_historical (import_id, team_member_id, source_sheet, source_row,"
        " published_on, kind, title) VALUES ($1,'tm-a','S',1,'2026-01-05','article','Old')",
        await _seed_import(book),
    )


async def _seed_ledger(book: Ed) -> None:
    await book.env.pool.execute(
        "INSERT INTO hr_bonus_ledger (employee_id, practice_type_code, amount_idr, status, awarded_at,"
        " source, reason) VALUES ($1,'editorial_article',1,'approved',now(),'editorial','why')",
        book.env.emp_id,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("seed", "message"),
    [
        (_seed_entry, "Preserve editorial entries"),
        (_seed_archive, "Preserve the editorial archive"),
        (_seed_import, "Preserve editorial import records"),
        (_seed_ledger, "Preserve editorial ledger rows"),
    ],
)
async def test_450_rollback_refuses_each_row_source(book: Ed, seed, message) -> None:
    await seed(book)
    with pytest.raises(asyncpg.exceptions.RaiseError, match=message):
        await book.env.pool.execute(_split()[1])
    for table in NEW_TABLES:
        assert await book.env.pool.fetchval("SELECT to_regclass($1)", table) is not None


@pytest.mark.asyncio
async def test_450_seeds_the_owner_rates_and_keeps_edits_on_reapply(book: Ed) -> None:
    assert (await book.svc.get_config())["rates"] == {
        "article_approved": 5000,
        "carousel_good": 50000,
        "carousel_excellent": 100000,
    }
    await book.svc.set_rates(
        article_approved=7, carousel_good=8, carousel_excellent=9, updated_by="tm-admin"
    )
    await book.env.pool.execute(_split()[0])
    assert (await book.svc.get_config())["rates"]["article_approved"] == 7


@pytest.mark.asyncio
async def test_450_ledger_shape_for_the_three_sources(book: Ed) -> None:
    insert = (
        "INSERT INTO hr_bonus_ledger (employee_id, practice_type_code, amount_idr, status,"
        " awarded_at, source, reason) VALUES ($1,'x',1,'pending',now(),$2,$3)"
    )
    for source, reason in (
        ("editorial", None),
        ("editorial", "  "),
        ("practice", "why"),
        ("other", "why"),
    ):
        with pytest.raises(asyncpg.CheckViolationError):
            await book.env.pool.execute(insert, book.env.emp_id, source, reason)


# ─── IMMUTABILITY AND THE ONE-PIECE-ONE-BONUS INDEX ──────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("decision", ["approved", "rejected"])
async def test_a_reviewed_entry_refuses_update_and_delete(book: Ed, decision) -> None:
    entry = await _create(book)
    await book.env.pool.execute(
        "UPDATE hr_editorial_entries SET title='still pending' WHERE id=$1", entry["id"]
    )
    await _review(book, entry, decision)
    for sql in (
        "UPDATE hr_editorial_entries SET title='x' WHERE id=$1",
        "DELETE FROM hr_editorial_entries WHERE id=$1",
    ):
        with pytest.raises(asyncpg.exceptions.RaiseError, match="immutable"):
            await book.env.pool.execute(sql, entry["id"])
    assert await _count(book, "hr_editorial_entries") == 1


@pytest.mark.asyncio
async def test_reject_resubmit_approve_then_no_second_live_claim(book: Ed) -> None:
    first = await _create(book)
    await _conflict(_create(book, member="tm-b"), "duplicate_url")
    await _review(book, first, "rejected")
    second = await _create(book, member="tm-b")
    await _conflict(_create(book), "duplicate_url")
    await _review(book, second)
    alias = {"proof_url": "http://www.example.com/piece-1/?utm_source=x"}
    await _conflict(_create(book, **alias), "duplicate_url")
    assert await _count(book, "hr_bonus_ledger", "source='editorial'") == 1
    # the index itself refuses a second live row, whatever the service checks
    with pytest.raises(asyncpg.UniqueViolationError) as caught:
        await book.env.pool.execute(
            "INSERT INTO hr_editorial_entries (id, team_member_id, published_on, kind, title,"
            " proof_url, canonical_proof_url) VALUES ($1,'tm-a','2026-11-20','article','t',$2,$2)",
            uuid4(),
            second["canonical_proof_url"],
        )
    assert caught.value.constraint_name == ed.CANONICAL_INDEX


@pytest.mark.asyncio
async def test_an_edit_onto_a_claimed_url_is_a_409_not_a_500(book: Ed) -> None:
    await _create(book, 1)
    other = await _create(book, 2)
    await _conflict(
        book.svc.update_entry(**_edit(other, proof_url="https://example.com/piece-1")),
        "duplicate_url",
    )


async def _wait_until_blocked(pool: asyncpg.Pool, task: asyncio.Task) -> None:
    async def blocked() -> None:
        while not await pool.fetchval(
            "SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() "
            "AND wait_event_type='Lock' AND query LIKE '%INSERT INTO hr_editorial_entries%'"
        ):
            assert not task.done(), task.exception()
            await asyncio.sleep(0.02)

    await asyncio.wait_for(blocked(), BOUND)


async def _race(book: Ed, rival: dict, mine: list[dict]) -> asyncio.Task:
    """The service's pre-check runs while `rival` is uncommitted; then `rival` commits."""
    conn = await book.env.pool.acquire()
    try:
        tx = conn.transaction()
        await tx.start()
        await conn.execute(
            "INSERT INTO hr_editorial_entries (id, team_member_id, published_on, kind, title,"
            " proof_url, canonical_proof_url) VALUES ($1,$2,$3,$4,$5,$6,$6)",
            rival["id"],
            rival.get("member", "tm-b"),
            rival["published_on"],
            rival["kind"],
            rival["title"],
            rival["proof_url"],
        )
        task = asyncio.create_task(
            book.svc.create_entries_bulk(team_member_id="tm-a", entries=mine)
        )
        await _wait_until_blocked(book.env.pool, task)
        await tx.commit()
        await asyncio.wait({task}, timeout=BOUND)
        assert task.done()
        return task
    finally:
        await book.env.pool.release(conn)


@pytest.mark.asyncio
async def test_bulk_a_racing_unique_violation_is_a_409_naming_the_row(book: Ed) -> None:
    mine = [_payload(1), _payload(2)]
    task = await _race(book, _payload(2), mine)
    await _conflict(task, "duplicate_url", [1])
    assert await _count(book, "hr_editorial_entries") == 1  # nothing of the batch stayed


@pytest.mark.asyncio
async def test_the_same_id_committed_while_waiting_is_a_replay(book: Ed) -> None:
    mine = _payload(1)
    task = await _race(book, {**mine, "member": "tm-a"}, [mine])
    assert [r["id"] for r in task.result()] == [mine["id"]]


async def _until(task: asyncio.Task, ready) -> None:
    async def poll() -> None:
        while not await ready():
            assert not task.done(), task.exception() or task.result()
            await asyncio.sleep(0.02)

    await asyncio.wait_for(poll(), BOUND)


class _Pause:
    """Stops the FIRST call of an async function of `module` until `release` is set."""

    def __init__(self, monkeypatch, module, name: str, *, after: bool = False) -> None:
        self.reached, self.release, self.calls = asyncio.Event(), asyncio.Event(), 0
        real = getattr(module, name)

        async def paused(*args, **kwargs):
            self.calls += 1
            first = self.calls == 1
            result = await real(*args, **kwargs) if after else None
            if first:
                self.reached.set()
                await asyncio.wait_for(self.release.wait(), BOUND)
            return result if after else await real(*args, **kwargs)

        monkeypatch.setattr(module, name, paused)


@pytest.mark.asyncio
@pytest.mark.parametrize("bulk", [False, True])
@pytest.mark.parametrize("rival", ["identical", "same_id_other_title", "other_claim"])
async def test_a_request_committing_before_the_snapshot_is_classified_by_it(
    book: Ed, monkeypatch, bulk, rival
) -> None:
    """_lock_months runs before the one snapshot read: the retry stops there, before it has read
    anything, while a second request on another connection runs and commits."""
    rows = [_payload(1), _payload(2)] if bulk else [_payload(1)]
    theirs = {
        "identical": rows,
        "same_id_other_title": [{**rows[0], "title": "Other"}, *rows[1:]],
        "other_claim": [{**rows[0], "id": uuid4()}],
    }[rival]
    pause = _Pause(monkeypatch, ed, "_lock_months")

    async def submit(batch):
        if bulk:
            return await book.svc.create_entries_bulk(team_member_id="tm-a", entries=batch)
        return await book.svc.create_entry(team_member_id="tm-a", entry=batch[0])

    retry = asyncio.create_task(submit(rows))
    await asyncio.wait_for(pause.reached.wait(), BOUND)
    assert await _count(book, "hr_editorial_entries") == 0
    await asyncio.wait_for(submit(theirs), BOUND)
    assert await _count(book, "hr_editorial_entries") == len(theirs)
    assert not retry.done()
    pause.release.set()
    if rival == "identical":
        result = await asyncio.wait_for(retry, BOUND)
        items = result if bulk else [result[0]]
        assert [e["id"] for e in items] == [r["id"] for r in rows]
        assert bulk or result[1] is False
    else:
        code = "id_conflict" if rival == "same_id_other_title" else "duplicate_url"
        await _conflict(asyncio.wait_for(retry, BOUND), code, [0])
    assert await _count(book, "hr_editorial_entries") == len(theirs)


async def _month_lock_is_held(book: Ed, day: date) -> None:
    """A rival exclusive try-lock on the month fails: the paused retry holds it shared."""
    key = hr_service.bonus_month_lock_key(day.month, day.year)
    got = await book.env.pool.fetchval("SELECT pg_try_advisory_xact_lock(hashtext($1))", key)
    assert got is False  # a transaction-level try-lock frees itself at once if it were granted


async def _submit(book: Ed, batch: list[dict], bulk: bool, member: str = "tm-a"):
    if bulk:
        return await book.svc.create_entries_bulk(team_member_id=member, entries=batch)
    return await book.svc.create_entry(team_member_id=member, entry=batch[0])


@pytest.mark.asyncio
@pytest.mark.parametrize("bulk", [False, True])
async def test_the_original_rejected_and_its_url_reclaimed_before_the_snapshot_is_a_replay(
    book: Ed, monkeypatch, bulk
) -> None:
    """The retry stops after its month locks and before its single snapshot read (the shared month
    lock is proven held by a failing try-lock). Meanwhile the original
    commits, HR rejects it and another member claims the freed URL: the retry replays the
    rejected original (bulk: and still writes its fresh row), it is not a duplicate_url."""
    mine = _payload(1)
    rows = [mine, _payload(2)] if bulk else [mine]
    pause = _Pause(monkeypatch, ed, "_lock_months", after=True)
    retry = asyncio.create_task(_submit(book, rows, bulk))
    await asyncio.wait_for(pause.reached.wait(), BOUND)
    assert await _count(book, "hr_editorial_entries") == 0  # the retry has read nothing yet
    await _month_lock_is_held(book, mine["published_on"])
    original, _ = await book.svc.create_entry(team_member_id="tm-a", entry=mine)
    await _review(book, original, "rejected")
    await book.svc.create_entry(team_member_id="tm-b", entry=_payload(1, id=uuid4()))
    assert await _count(book, "hr_editorial_entries") == 2
    assert not retry.done()
    pause.release.set()
    result = await asyncio.wait_for(retry, BOUND)
    if bulk:
        assert [e["id"] for e in result] == [r["id"] for r in rows]
        assert [e["status"] for e in result] == ["rejected", "pending"]
        assert await _count(book, "hr_editorial_entries") == 3
    else:
        entry, created = result
        assert (entry["id"], entry["status"], created) == (mine["id"], "rejected", False)
        assert await _count(book, "hr_editorial_entries") == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("bulk", [False, True])
@pytest.mark.parametrize("rival", ["identical", "same_id_other_title"])
async def test_an_id_that_commits_after_the_snapshot_reruns_the_transaction(
    book: Ed, monkeypatch, bulk, rival
) -> None:
    """The retry stops after its snapshot (which found nothing), just before its inserts. The same
    id commits meanwhile: the insert finds it, the whole transaction runs again, and the rerun
    classifies it: replay for an identical request, id_conflict for another payload."""
    rows = [_payload(1), _payload(2)] if bulk else [_payload(1)]
    theirs = [{**rows[0], "title": "Other"}] if rival == "same_id_other_title" else [rows[0]]
    pause = _Pause(monkeypatch, ed, "_refuse_closed_months")  # runs after the snapshot
    reruns = _Pause(monkeypatch, ed, "_lock_months", after=True)
    reruns.release.set()
    causes: list[str] = []

    class Spy(ed._Rerun):
        def __init__(self, cause, rows=None) -> None:
            causes.append(cause)
            super().__init__(cause, rows)

    monkeypatch.setattr(ed, "_Rerun", Spy)
    retry = asyncio.create_task(_submit(book, rows, bulk))
    await asyncio.wait_for(pause.reached.wait(), BOUND)
    assert await _count(book, "hr_editorial_entries") == 0
    await _submit(book, theirs, False)
    assert not retry.done()
    pause.release.set()
    if rival == "identical":
        result = await asyncio.wait_for(retry, BOUND)
        assert [e["id"] for e in (result if bulk else [result[0]])][0] == rows[0]["id"]
        assert bulk or result[1] is False
        assert await _count(book, "hr_editorial_entries") == (2 if bulk else 1)
    else:
        await _conflict(asyncio.wait_for(retry, BOUND), "id_conflict", [0])
        assert await _count(book, "hr_editorial_entries") == 1
    assert reruns.calls == 3  # retry, the rival, the retry again: the first attempt rolled back
    # the insert's ON CONFLICT (id) DO NOTHING returned no row: the primary-key cause, not the URL one
    assert causes == ["id"]


@pytest.mark.asyncio
@pytest.mark.parametrize("bulk", [False, True])
async def test_a_replayed_row_deleted_before_the_response_is_read_reruns_as_new(
    book: Ed, monkeypatch, bulk
) -> None:
    """The retry classifies its pending original as a replay, then stops before reading it back.
    The owner deletes it and commits: the whole transaction runs again and inserts it as new."""
    original = _payload(1)
    await book.svc.create_entry(team_member_id="tm-a", entry=original)
    rows = [original, _payload(2)] if bulk else [original]
    attempts = {"n": 0}
    real_once = book.svc._create_once

    async def counted(*args, **kwargs):
        attempts["n"] += 1
        return await real_once(*args, **kwargs)

    monkeypatch.setattr(book.svc, "_create_once", counted)
    pause = _Pause(monkeypatch, ed, "_find_entry")  # the read-back of the first row
    retry = asyncio.create_task(_submit(book, rows, bulk))
    await asyncio.wait_for(pause.reached.wait(), BOUND)
    assert attempts["n"] == 1
    await book.svc.delete_entry(entry_id=original["id"], team_member_id="tm-a")
    assert await _count(book, "hr_editorial_entries") == 0
    assert not retry.done()
    pause.release.set()
    result = await asyncio.wait_for(retry, BOUND)
    assert attempts["n"] == 2  # one rerun, no more
    if bulk:
        assert [e["id"] for e in result] == [r["id"] for r in rows]
        assert await _count(book, "hr_editorial_entries") == 2
    else:
        entry, created = result
        assert (entry["id"], entry["status"], created) == (original["id"], "pending", True)
        assert await _count(book, "hr_editorial_entries") == 1


async def _waiting_writers(book: Ed) -> int:
    return await book.env.pool.fetchval(
        "SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() "
        "AND wait_event_type='Lock' AND query LIKE '%INSERT INTO hr_editorial_entries%'"
    )


@pytest.mark.asyncio
async def test_reversed_overlapping_batches_never_deadlock(book: Ed, caplog) -> None:
    """A test-only trigger holds each writer after its first inserted row. In request order both
    would hold one claim and, once released, wait on each other's."""
    await book.env.pool.execute(
        "CREATE FUNCTION test_gate() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN"
        " PERFORM pg_advisory_xact_lock_shared(hashtext('editorial-test-gate')); RETURN NULL; END $$;"
        "CREATE TRIGGER test_gate AFTER INSERT ON hr_editorial_entries"
        " FOR EACH ROW EXECUTE FUNCTION test_gate()"
    )
    async with _BonusHold(book.env.pool, "editorial-test-gate"):
        first = asyncio.create_task(
            book.svc.create_entries_bulk(team_member_id="tm-a", entries=[_payload(1), _payload(2)])
        )

        async def one() -> bool:
            return await _waiting_writers(book) == 1

        await _until(first, one)
        second = asyncio.create_task(
            book.svc.create_entries_bulk(team_member_id="tm-b", entries=[_payload(2), _payload(1)])
        )

        async def both() -> bool:
            return await _waiting_writers(book) == 2

        await _until(second, both)  # both passed the URL pre-check: nothing is committed
    done = await asyncio.wait_for(asyncio.gather(first, second, return_exceptions=True), BOUND)
    assert "deadlocked" not in caplog.text  # ordered claims queue; the retry is not the cure here
    assert [e["title"] for e in done[0]] == ["Piece 1", "Piece 2"]
    assert isinstance(done[1], EditorialConflictError), done[1]
    assert done[1].code == "duplicate_url"
    assert done[1].rows == [0, 1]  # the rerun reads both claims: both rows sent are taken
    assert await _count(book, "hr_editorial_entries") == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("rival_commits", [True, False])
@pytest.mark.parametrize("writer", ["bulk", "update"])
async def test_a_real_deadlock_is_retried_and_never_surfaces(
    book: Ed, caplog, writer, rival_commits
) -> None:
    """The rival claims the service's second URL, then (once the service waits on it) the URL the
    service holds. The rival's long deadlock_timeout makes the service the 40P01 victim."""
    held = _payload(1)["proof_url"]
    wanted = _payload(2)["proof_url"]
    entry = await _create(book, 1) if writer == "update" else None
    claim = (
        "INSERT INTO hr_editorial_entries (id, team_member_id, published_on, kind, title,"
        " proof_url, canonical_proof_url) VALUES ($1,'tm-b','2026-11-20','article','Rival',$2,$2)"
    )
    conn = await book.env.pool.acquire()
    try:
        tx = conn.transaction()
        await tx.start()
        await conn.execute("SET LOCAL deadlock_timeout = '20s'")
        await conn.execute(claim, uuid4(), wanted)
        if writer == "bulk":
            call = book.svc.create_entries_bulk(
                team_member_id="tm-a", entries=[_payload(1), _payload(2)]
            )
            statement = "%INSERT INTO hr_editorial_entries%"
        else:
            call = book.svc.update_entry(**_edit(entry, proof_url=wanted))
            statement = "%UPDATE hr_editorial_entries%"
        task = asyncio.create_task(call)

        async def blocked() -> bool:
            return bool(
                await book.env.pool.fetchval(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() "
                    "AND wait_event_type='Lock' AND query LIKE $1",
                    statement,
                )
            )

        await _until(task, blocked)
        with caplog.at_level(logging.WARNING, logger=ed.__name__):
            # closes the cycle; returns only once Postgres has aborted the service's attempt
            try:
                async with conn.transaction():  # savepoint: the first claim survives a refusal
                    await asyncio.wait_for(conn.execute(claim, uuid4(), held), BOUND)
                refused = False
            except asyncpg.UniqueViolationError:
                refused = True
            # the victim's rollback restores the row an update was replacing; a new row just vanishes
            assert refused is (writer == "update")
            await (tx.commit() if rival_commits else tx.rollback())
            outcome = (await asyncio.wait_for(asyncio.gather(task, return_exceptions=True), BOUND))[
                0
            ]
    finally:
        await book.env.pool.release(conn)
    assert "deadlocked, attempt 1" in caplog.text
    if rival_commits:
        assert isinstance(outcome, EditorialConflictError), outcome
        assert outcome.code == "duplicate_url"
        assert await _count(book, "hr_editorial_entries", "team_member_id='tm-a'") == (
            1 if writer == "update" else 0
        )
    elif writer == "bulk":
        assert [e["status"] for e in outcome] == ["pending", "pending"]
    else:
        assert (outcome["proof_url"], outcome["version"]) == (wanted, 2)


# ─── CONTRIBUTOR: create, replay, bulk, edit, delete, list ───────


@pytest.mark.asyncio
async def test_only_an_enabled_contributor_creates(book: Ed) -> None:
    await book.svc.set_contributor(team_member_id="tm-a", enabled=False, updated_by="tm-admin")
    assert await book.svc.is_enabled_contributor("tm-a") is False
    assert await book.svc.is_enabled_contributor("tm-admin") is False
    assert await book.svc.is_enabled_contributor("tm-b") is True
    await _conflict(_create(book), "not_contributor")
    await _conflict(
        book.svc.create_entries_bulk(team_member_id="tm-a", entries=[_payload()]),
        "not_contributor",
    )


@pytest.mark.asyncio
async def test_single_replay_is_idempotent_even_after_the_month_closed(book: Ed) -> None:
    payload = _payload()
    first, created = await book.svc.create_entry(team_member_id="tm-a", entry=payload)
    assert created and first["status"] == "pending" and first["member_name"] == "Fake A"
    await _close_row(book)
    again, created = await book.svc.create_entry(team_member_id="tm-a", entry=payload)
    assert not created and again == first
    await _conflict(
        book.svc.create_entry(team_member_id="tm-a", entry={**payload, "title": "Other"}),
        "id_conflict",
        [0],
    )
    await _conflict(book.svc.create_entry(team_member_id="tm-b", entry=payload), "id_conflict")


@pytest.mark.asyncio
async def test_bulk_replay_is_idempotent_and_may_add_new_rows(book: Ed) -> None:
    rows = [_payload(1), _payload(2, origin="excel_bulk")]
    first = await book.svc.create_entries_bulk(team_member_id="tm-a", entries=rows)
    assert await book.svc.create_entries_bulk(team_member_id="tm-a", entries=rows) == first
    more = await book.svc.create_entries_bulk(team_member_id="tm-a", entries=[*rows, _payload(3)])
    assert [r["id"] for r in more] == [*(r["id"] for r in rows), more[2]["id"]]
    assert await _count(book, "hr_editorial_entries") == 3
    await _conflict(
        book.svc.create_entries_bulk(
            team_member_id="tm-a", entries=[_payload(4), {**rows[1], "title": "changed"}]
        ),
        "id_conflict",
        [1],
    )
    assert await _count(book, "hr_editorial_entries") == 3


@pytest.mark.asyncio
async def test_bulk_response_keeps_request_order_though_claims_go_in_url_order(book: Ed) -> None:
    rows = [_payload(3), _payload(1), _payload(2)]
    out = await book.svc.create_entries_bulk(team_member_id="tm-a", entries=rows)
    assert [e["id"] for e in out] == [r["id"] for r in rows]
    assert [e["title"] for e in out] == ["Piece 3", "Piece 1", "Piece 2"]


@pytest.mark.asyncio
async def test_bulk_batch_duplicate_refuses_everything_and_names_both_rows(book: Ed) -> None:
    rows = [
        _payload(1),
        _payload(2),
        _payload(3, proof_url="http://www.example.com/piece-1/"),
    ]
    await _conflict(
        book.svc.create_entries_bulk(team_member_id="tm-a", entries=rows),
        "batch_duplicate_url",
        [0, 2],
    )
    same_id = [_payload(1), _payload(2)]
    same_id[1]["id"] = same_id[0]["id"]
    await _conflict(
        book.svc.create_entries_bulk(team_member_id="tm-a", entries=same_id), "id_conflict", [0, 1]
    )
    assert await _count(book, "hr_editorial_entries") == 0


@pytest.mark.asyncio
async def test_bulk_names_every_row_claimed_elsewhere_and_writes_nothing(book: Ed) -> None:
    await _create(book, 2, member="tm-b")
    await _create(book, 3, member="tm-b")
    await _conflict(
        book.svc.create_entries_bulk(
            team_member_id="tm-a", entries=[_payload(1), _payload(2), _payload(3)]
        ),
        "duplicate_url",
        [1, 2],
    )
    assert await _count(book, "hr_editorial_entries", "team_member_id='tm-a'") == 0


@pytest.mark.asyncio
async def test_bulk_size_and_row_validation(book: Ed) -> None:
    for entries in ([], [_payload(n) for n in range(201)]):
        with pytest.raises(EditorialValidationError):
            await book.svc.create_entries_bulk(team_member_id="tm-a", entries=entries)
    with pytest.raises(EditorialValidationError) as caught:
        await book.svc.create_entries_bulk(
            team_member_id="tm-a", entries=[_payload(1), _payload(2, kind="video")]
        )
    assert caught.value.rows == [1]
    full = await book.svc.create_entries_bulk(
        team_member_id="tm-a", entries=[_payload(n) for n in range(200)]
    )
    assert len(full) == 200


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", ["a\ud800b", "a\x00b"])
async def test_unstorable_text_is_a_validation_error_never_a_driver_error(book: Ed, bad) -> None:
    entry = await _create(book)
    for call in (
        _create(book, 2, title=bad),
        _create(book, 3, proof_url=f"https://example.com/{bad}"),
        book.svc.create_entries_bulk(team_member_id="tm-a", entries=[_payload(4, title=bad)]),
        book.svc.update_entry(**_edit(entry, title=bad)),
        book.svc.update_entry(**_edit(entry, proof_url=f"https://example.com/{bad}")),
        _review(book, entry, note=bad),
        _review(book, entry, "rejected", note=bad),
        book.svc.list_historical(q=bad),
    ):
        with pytest.raises(EditorialValidationError):
            await call
    assert await _count(book, "hr_editorial_entries", "decision IS NULL AND version = 1") == 1
    assert await _count(book, "hr_bonus_ledger") == 0


@pytest.mark.asyncio
async def test_edit_and_delete_are_owner_pending_and_versioned(book: Ed) -> None:
    entry = await _create(book)
    stranger = _edit(entry, team_member_id="tm-b")
    for call in (
        book.svc.update_entry(**stranger),
        book.svc.delete_entry(entry_id=entry["id"], team_member_id="tm-b"),
        book.svc.delete_entry(entry_id=uuid4(), team_member_id="tm-a"),
    ):
        with pytest.raises(EditorialNotFoundError):
            await call
    changed = await book.svc.update_entry(**_edit(entry, title="New", kind="carousel"))
    assert (changed["title"], changed["kind"], changed["version"]) == ("New", "carousel", 2)
    await _conflict(book.svc.update_entry(**_edit(entry)), "version_conflict")
    await _review(book, changed, "good")
    await _conflict(
        book.svc.update_entry(**_edit(changed, version=3)),
        "already_reviewed",
    )
    await _conflict(
        book.svc.delete_entry(entry_id=entry["id"], team_member_id="tm-a"), "already_reviewed"
    )
    pending = await _create(book, 2)
    await book.svc.delete_entry(entry_id=pending["id"], team_member_id="tm-a")
    assert await _count(book, "hr_editorial_entries") == 1


@pytest.mark.asyncio
async def test_list_entries_totals_status_and_a_reversed_ledger_row(book: Ed) -> None:
    approved = await _review(book, await _create(book, 1))
    reversed_one = await _review(book, await _create(book, 2, kind="carousel"), "excellent")
    await _create(book, 3)
    await _review(book, await _create(book, 4), "rejected")
    await _create(book, 5, member="tm-b")
    await book.env.pool.execute(
        "UPDATE hr_bonus_ledger SET status='reversed' WHERE id=$1", reversed_one["ledger_id"]
    )
    out = await book.svc.list_entries(month=date(2026, 11, 17), team_member_id="tm-a")
    assert out["month"] == "2026-11"
    assert out["run"] == {
        "bonus_month": NOV1,
        "closed": False,
        "approval_opens_on": date(2026, 12, 6),
    }
    assert out["totals"] == {
        "approved_idr": approved["approved_idr"],
        "approved_count": 1,
        "pending_count": 1,
        "rejected_count": 1,
        "articles": 2,
        "carousels": 1,
    }
    only = await book.svc.list_entries(month=NOV1, team_member_id="tm-a", status="reversed")
    assert [e["id"] for e in only["items"]] == [reversed_one["id"]]
    assert only["totals"] == out["totals"]
    assert len((await book.svc.list_entries(month=NOV1))["items"]) == 5
    await _close_row(book)
    assert (await book.svc.list_entries(month=NOV1))["run"]["closed"] is True


# ─── LOCKS AND CLOSED MONTHS ─────────────────────────────────────


@pytest.mark.asyncio
async def test_a_closed_month_refuses_post_bulk_put_and_positive_review(book: Ed) -> None:
    entry = await _create(book)
    await _close_row(book)
    for call in (
        _create(book, 2),
        book.svc.create_entries_bulk(team_member_id="tm-a", entries=[_payload(3)]),
        book.svc.update_entry(**_edit(entry, title="late")),
        _review(book, entry),
    ):
        with pytest.raises(BonusPeriodLockedError, match="bonus run"):
            await call
    assert await _count(book, "hr_bonus_ledger") == 0
    rejected = await _review(book, entry, "rejected", note=" late ")
    assert (rejected["status"], rejected["decision_note"], rejected["ledger_id"]) == (
        "rejected",
        "late",
        None,
    )
    assert await _count(book, "hr_bonus_ledger") == 0
    assert await _count(book, "hr_editorial_entries") == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("closed", "start", "target"),
    [
        (NOV1, date(2026, 11, 20), date(2026, 12, 2)),
        (date(2026, 12, 1), date(2026, 11, 20), date(2026, 12, 2)),
    ],
)
async def test_a_move_between_months_refuses_if_either_is_closed(
    book: Ed, monkeypatch, closed, start, target
) -> None:
    _today(monkeypatch, "2026-12-20")
    entry = await _create(book, day=start)
    await _close_row(book, closed)
    with pytest.raises(BonusPeriodLockedError):
        await book.svc.update_entry(**_edit(entry, published_on=target))


@pytest.mark.asyncio
async def test_each_writer_waits_for_the_month_lock(book: Ed) -> None:
    entry = await _create(book)
    async with _BonusHold(book.env.pool, hr_service.bonus_month_lock_key(11, 2026)):
        for call in (
            book.quick.create_entry(team_member_id="tm-a", entry=_payload(2)),
            book.quick.create_entries_bulk(team_member_id="tm-a", entries=[_payload(3)]),
            book.quick.update_entry(**_edit(entry, title="x")),
            book.quick.review_entry(
                entry_id=entry["id"], decision="approved", version=1, **REVIEWER
            ),
        ):
            with pytest.raises(asyncpg.exceptions.LockNotAvailableError):
                await call
        out = await book.quick.review_entry(
            entry_id=entry["id"], decision="rejected", version=1, **REVIEWER
        )
        assert out["status"] == "rejected"


async def _logged(book: Ed, call) -> list[tuple[str, tuple]]:
    """Every statement `call(service)` sends, in order, on a one-connection pool."""
    seen: list[tuple[str, tuple]] = []

    def log(record) -> None:
        seen.append((" ".join(record.query.split()), tuple(record.args or ())))

    async def init(conn) -> None:
        conn.add_query_logger(log)

    pool = await asyncpg.create_pool(
        _dsn(),
        server_settings={"search_path": SCHEMA},
        statement_cache_size=0,
        min_size=1,
        max_size=1,
        init=init,
    )
    try:
        await call(HREditorialService(pool))
        await asyncio.sleep(0)
    finally:
        await pool.close()
    return seen


def _positions(seen: list[tuple[str, tuple]], markers: list[str]) -> list[int]:
    return [next(i for i, (q, _) in enumerate(seen) if marker in q) for marker in markers]


@pytest.mark.asyncio
async def test_review_takes_its_locks_in_the_order_of_approve_bonus(book: Ed) -> None:
    entry = await _create(book)
    seen = await _logged(
        book,
        lambda s: s.review_entry(entry_id=entry["id"], decision="approved", version=1, **REVIEWER),
    )
    order = _positions(
        seen,
        [
            "hr_bonus_payout_allocation",
            "FROM hr_editorial_entries WHERE id = $1 FOR UPDATE",
            "pg_advisory_xact_lock_shared(hashtext($1))",
            "hr_bonus_month_closed",
            "FOR SHARE OF e, tm",
            "INSERT INTO hr_bonus_ledger",
            "UPDATE hr_editorial_entries",
        ],
    )
    assert order == sorted(order)
    assert "pg_advisory_xact_lock_shared" in seen[order[0]][0]


def _month_keys(seen: list[tuple[str, tuple]]) -> list[str]:
    return [a[0] for q, a in seen if "xact_lock_shared(hashtext($1))" in q and a]


@pytest.mark.asyncio
async def test_bulk_and_put_lock_months_in_ascending_order(book: Ed, monkeypatch) -> None:
    _today(monkeypatch, "2026-12-20")
    rows = [
        _payload(1, day=date(2026, 12, 3)),
        _payload(2, day=date(2026, 11, 3)),
        _payload(3, day=date(2026, 12, 4)),
    ]
    expected = ["hr_bonus_month:2026-11", "hr_bonus_month:2026-12"]
    seen = await _logged(book, lambda s: s.create_entries_bulk(team_member_id="tm-a", entries=rows))
    assert _month_keys(seen) == expected
    entry = await _create(book, 4, day=date(2026, 12, 10))
    seen = await _logged(
        book, lambda s: s.update_entry(**_edit(entry, published_on=date(2026, 11, 10)))
    )
    assert _month_keys(seen) == expected
    order = _positions(
        seen,
        ["hr_bonus_payout_allocation", "FOR UPDATE", "xact_lock_shared(hashtext($1))"],
    )
    assert order == sorted(order)


# ─── REVIEW ──────────────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("kind", "decision", "amount"),
    [("article", "approved", 5000), ("carousel", "good", 50000), ("carousel", "excellent", 100000)],
)
async def test_a_positive_review_books_one_approved_ledger_row(
    book: Ed, kind, decision, amount
) -> None:
    entry = await _create(book, kind=kind, title="T" * 2000)
    out = await _review(book, entry, decision, note="fine")
    assert (out["status"], out["approved_idr"], out["version"]) == ("approved", amount, 2)
    assert (out["decided_by"], out["ledger_status"]) == ("tm-admin", "approved")
    row = await book.env.pool.fetchrow(
        "SELECT * FROM hr_bonus_ledger WHERE id=$1", out["ledger_id"]
    )
    assert (row["employee_id"], row["practice_id"], row["source"]) == (
        book.env.emp_id,
        None,
        "editorial",
    )
    assert (row["practice_type_code"], row["amount_idr"], row["status"]) == (
        f"editorial_{kind}",
        amount,
        "approved",
    )
    assert row["awarded_at"] == datetime(2026, 11, 20, 4, 0, tzinfo=timezone.utc)
    assert (row["awarded_by"], row["approved_by"]) == ("tm-admin", "tm-admin")
    assert row["approved_at"] is not None
    assert (row["created_by"], row["notes"]) == ("fake.admin@example.com", "fine")
    assert row["reason"] == f"[Editorial {kind.title()} · {decision.title()}] " + "T" * 220
    book.cache.assert_awaited_with("zantara:hr_bonuses:*")


async def _blocked_on_the_entry_row(book: Ed, task: asyncio.Task) -> None:
    async def ready() -> bool:
        return bool(
            await book.env.pool.fetchval(
                "SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() "
                "AND wait_event_type='Lock' AND query LIKE '%FROM hr_editorial_entries WHERE id = $1 FOR UPDATE%'"
            )
        )

    await _until(task, ready)


@pytest.mark.asyncio
async def test_two_reviewers_of_one_entry_book_exactly_one_ledger_row(
    book: Ed, monkeypatch
) -> None:
    """The first reviewer stops after its ledger insert, still holding the entry row. The second
    reviewer waits on that row; once the first commits it finds the entry decided and is refused."""
    entry = await _create(book)
    real_book = book.svc._book
    reached, release = asyncio.Event(), asyncio.Event()

    async def paused_book(*args, **kwargs):
        result = await real_book(*args, **kwargs)
        reached.set()
        await asyncio.wait_for(release.wait(), BOUND)
        return result

    monkeypatch.setattr(book.svc, "_book", paused_book)
    first = asyncio.create_task(_review(book, entry))
    await asyncio.wait_for(reached.wait(), BOUND)
    assert await _count(book, "hr_bonus_ledger") == 0  # inserted but not committed
    second = asyncio.create_task(
        _review(book, entry, reviewer_id="tm-b", reviewer_email="other.admin@example.com")
    )
    await _blocked_on_the_entry_row(book, second)
    release.set()
    assert (await asyncio.wait_for(first, BOUND))["status"] == "approved"
    await _conflict(asyncio.wait_for(second, BOUND), "already_reviewed")
    assert await _count(book, "hr_bonus_ledger") == 1
    assert await _count(book, "hr_editorial_entries", "decision = 'approved'") == 1


@pytest.mark.asyncio
async def test_a_failure_after_the_ledger_insert_rolls_the_booking_back(
    book: Ed, monkeypatch
) -> None:
    entry = await _create(book)

    async def boom(*_args, **_kwargs):
        raise RuntimeError("failure after the ledger insert and the entry update")

    monkeypatch.setattr(ed, "_fetch_entry", boom)  # the step after both writes, inside the tx
    with pytest.raises(RuntimeError, match="after the ledger insert"):
        await _review(book, entry)
    assert await _count(book, "hr_bonus_ledger") == 0
    assert await _count(book, "hr_editorial_entries", "decision IS NULL AND ledger_id IS NULL") == 1
    book.cache.assert_not_awaited()  # no cache invalidation for a rolled-back booking


@pytest.mark.asyncio
async def test_review_amount_override_bounds_mismatch_and_guards(book: Ed) -> None:
    article = await _create(book, 1)
    carousel = await _create(book, 2, kind="carousel")
    for entry, decision, over in (
        (article, "good", {}),
        (article, "excellent", {}),
        (carousel, "approved", {}),
        (article, "maybe", {}),
        (article, "approved", {"amount_idr": 0}),
        (article, "approved", {"amount_idr": 100_000_001}),
        (article, "approved", {"note": "x" * 301}),
    ):
        with pytest.raises(EditorialValidationError):
            await _review(book, entry, decision, **over)
    assert await _count(book, "hr_bonus_ledger") == 0
    book.cache.assert_not_awaited()
    with pytest.raises(EditorialNotFoundError):
        await _review(book, {"id": uuid4(), "version": 1})
    await _conflict(_review(book, article, version=2), "version_conflict")
    out = await _review(book, article, amount_idr=12345)
    assert out["approved_idr"] == 12345
    await _conflict(_review(book, article), "already_reviewed")
    assert await _count(book, "hr_bonus_ledger") == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("amount", [1, 100_000_000])
async def test_the_amount_bounds_themselves_book(book: Ed, amount) -> None:
    out = await _review(book, await _create(book), amount_idr=amount)
    booked = await book.env.pool.fetchval(
        "SELECT amount_idr FROM hr_bonus_ledger WHERE id=$1", out["ledger_id"]
    )
    assert (out["approved_idr"], booked) == (amount, amount)


@pytest.mark.asyncio
@pytest.mark.parametrize("decision", ["approved", "rejected"])
async def test_nobody_reviews_their_own_entry(book: Ed, decision) -> None:
    entry = await _create(book)
    with pytest.raises(SelfApprovalError):
        await _review(book, entry, decision, reviewer_id="tm-a")
    assert await _count(book, "hr_editorial_entries", "decision IS NULL") == 1
    assert await _count(book, "hr_bonus_ledger") == 0


@pytest.mark.asyncio
async def test_off_payroll_and_cardless_people_get_no_ledger_row(book: Ed) -> None:
    entry = await _create(book)
    await book.env.pool.execute(
        "UPDATE hr_employees SET profile='{\"on_payroll\": false}' WHERE id=$1", book.env.emp_id
    )
    with pytest.raises(OffPayrollError, match="This person is not on payroll"):
        await _review(book, entry)
    await book.env.pool.execute(
        "INSERT INTO hr_editorial_contributors (team_member_id) VALUES ('tm-admin')"
    )
    cardless = await _create(book, 2, member="tm-admin")
    with pytest.raises(OffPayrollError):
        await _review(book, cardless, reviewer_id="tm-b")
    assert await _count(book, "hr_bonus_ledger") == 0
    assert await _count(book, "hr_editorial_entries", "decision IS NULL") == 2


@pytest.mark.asyncio
async def test_bonus_month_bucketing_is_the_published_wita_month(book: Ed, monkeypatch) -> None:
    _today(monkeypatch, "2026-12-20")
    ids = {}
    for n, day in enumerate((date(2026, 11, 1), date(2026, 11, 30), date(2026, 12, 1))):
        ids[day] = (await _review(book, await _create(book, n, day=day)))["ledger_id"]
    rows = await book.env.pool.fetch(
        "SELECT id, awarded_at, date_trunc('month', awarded_at AT TIME ZONE 'Asia/Makassar')::date"
        " AS bucket FROM hr_bonus_ledger ORDER BY awarded_at"
    )
    assert [r["awarded_at"].hour for r in rows] == [4, 4, 4]
    assert [r["bucket"] for r in rows] == [NOV1, NOV1, date(2026, 12, 1)]
    for month, expected in (
        (NOV1, {ids[date(2026, 11, 1)], ids[date(2026, 11, 30)]}),
        (date(2026, 12, 1), {ids[date(2026, 12, 1)]}),
    ):
        found = await book.env.pool.fetch(
            "SELECT bonus_id FROM hr_bonus_run_inputs($1, '2026-12-20')", month
        )
        assert {r["bonus_id"] for r in found} == expected


# ─── RUN CLOSE ───────────────────────────────────────────────────


async def _close_run(book: Ed, svc=None, *, idr: int = 0) -> dict:
    return await (svc or book.env.svc).approve_bonus_run(
        NOV1, "tm-admin", expected_approved_idr=idr, expected_pending=0
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("decision", ["approved", "rejected"])
async def test_the_run_close_waits_for_every_editorial_decision(
    book: Ed, monkeypatch, decision
) -> None:
    first = await _create(book, 1, day=date(2026, 11, 1))
    last = await _create(book, 2, day=date(2026, 11, 30))
    _today(monkeypatch, "2026-12-06")
    await _create(book, 3, day=date(2026, 12, 1))  # another month never blocks November
    with pytest.raises(BonusRunRefusedError, match="2 editorial entries for November 2026") as e:
        await _close_run(book)
    assert e.value.code == "bonus_run_editorial_pending"
    await _review(book, first, "rejected")
    with pytest.raises(BonusRunRefusedError, match="1 editorial"):
        await _close_run(book)
    assert await _count(book, "hr_bonus_runs") == 0
    out = await _review(book, last, decision)
    closed = await _close_run(book, idr=out["approved_idr"] or 0)
    assert closed["run"]["bonus_month"] == NOV1
    assert await _count(book, "hr_bonus_ledger", "bonus_run_id='2026-11-01'") == (
        1 if decision == "approved" else 0
    )


async def _waits_on_a_lock(book: Ed, task: asyncio.Task) -> None:
    async def ready() -> bool:
        return bool(
            await book.env.pool.fetchval(
                "SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() "
                "AND wait_event_type='Lock' AND wait_event='advisory'"
            )
        )

    await _until(task, ready)


@pytest.mark.asyncio
async def test_a_submission_that_commits_first_makes_the_close_refuse(
    book: Ed, monkeypatch
) -> None:
    _today(monkeypatch, "2026-12-06")
    pause = _Pause(monkeypatch, ed, "_lock_months", after=True)  # holds the month shared
    submit = asyncio.create_task(_create(book))
    await asyncio.wait_for(pause.reached.wait(), BOUND)
    close = asyncio.create_task(_close_run(book))
    await _waits_on_a_lock(book, close)
    assert await _count(book, "hr_editorial_entries") == 0
    pause.release.set()
    assert (await asyncio.wait_for(submit, BOUND))["status"] == "pending"
    with pytest.raises(BonusRunRefusedError) as caught:
        await asyncio.wait_for(close, BOUND)
    assert caught.value.code == "bonus_run_editorial_pending"
    assert await _count(book, "hr_bonus_runs") == 0


@pytest.mark.asyncio
async def test_a_close_that_commits_first_makes_the_submission_refuse(
    book: Ed, monkeypatch
) -> None:
    _today(monkeypatch, "2026-12-06")
    # the last step of the close, before its commit: the run row exists, the locks are held
    pause = _Pause(monkeypatch, hr_service, "bonus_run_ledger_totals", after=True)
    close = asyncio.create_task(_close_run(book))
    await asyncio.wait_for(pause.reached.wait(), BOUND)
    submit = asyncio.create_task(_create(book))
    await _waits_on_a_lock(book, submit)
    assert await _count(book, "hr_bonus_runs") == 0  # not committed yet
    pause.release.set()
    assert (await asyncio.wait_for(close, BOUND))["run"]["bonus_month"] == NOV1
    with pytest.raises(BonusPeriodLockedError, match="bonus run"):
        await asyncio.wait_for(submit, BOUND)
    assert await _count(book, "hr_editorial_entries") == 0


# ─── CANDIDATES ──────────────────────────────────────────────────


async def _war_room(book: Ed) -> None:
    await book.env.pool.execute(
        "CREATE TABLE war_room_drafts (id UUID PRIMARY KEY, topic TEXT NOT NULL);"
        "CREATE TABLE war_room_posts (draft_id UUID NOT NULL, platform TEXT NOT NULL,"
        " post_url TEXT, published_at TIMESTAMPTZ NOT NULL)"
    )


async def _news_room(book: Ed) -> None:
    await book.env.pool.execute(
        "CREATE TABLE post_publish_queue (slug TEXT NOT NULL, title TEXT, category TEXT NOT NULL,"
        " source TEXT NOT NULL DEFAULT 'intel', status TEXT NOT NULL,"
        " created_at TIMESTAMPTZ NOT NULL, completed_at TIMESTAMPTZ)"
    )


async def _post(
    book: Ed, url: str | None, at: datetime | None = None, platform="instagram"
) -> None:
    draft: UUID = uuid4()
    await book.env.pool.execute("INSERT INTO war_room_drafts VALUES ($1,'Carousel topic')", draft)
    await book.env.pool.execute(
        "INSERT INTO war_room_posts VALUES ($1,$2,$3,COALESCE($4, now() - interval '1 minute'))",
        draft,
        platform,
        url,
        at,
    )


async def _article(book: Ed, slug: str, status="done", age_days=0, completed=True) -> None:
    await book.env.pool.execute(
        "INSERT INTO post_publish_queue (slug, title, category, status, created_at, completed_at)"
        " VALUES ($1,'Article title','business_regulations',$2,"
        " now() - make_interval(days => $3, mins => 1),"
        " CASE WHEN $4 THEN now() - make_interval(days => $3, mins => 1) END)",
        slug,
        status,
        age_days,
        completed,
    )


@pytest.fixture
def real_clock(monkeypatch) -> None:
    """The candidate window is measured by Postgres NOW(): the service reads the real date too."""
    real = (datetime.now(timezone.utc)).date()
    monkeypatch.setattr(ed, "business_today", lambda: date.fromordinal(real.toordinal() + 1))


@pytest.mark.asyncio
async def test_candidates_sources_filters_and_article_urls(book: Ed, real_clock) -> None:
    await _war_room(book)
    await _news_room(book)
    await _post(book, "https://www.instagram.com/reel/Keep1/")
    await _post(book, None)
    await _post(book, "https://example.com/x-post", platform="x")
    await _post(book, "https://instagram.com/p/Old", datetime(2026, 10, 31, 4, tzinfo=timezone.utc))
    await _article(book, "kept")
    await _article(book, "no-completion-date", completed=False)
    await _article(book, "too-old", age_days=46)
    await _article(book, "not-done", status="pending")
    items = await book.svc.list_candidates()
    got = {(i["kind"], i["origin"], i["canonical_proof_url"], i["title"]) for i in items}
    assert got == {
        ("carousel", "wr2", "https://instagram.com/p/Keep1", "Carousel topic"),
        ("article", "news_room", "https://balizero.com/business/kept", "Article title"),
        (
            "article",
            "news_room",
            "https://balizero.com/business/no-completion-date",
            "Article title",
        ),
    }
    assert all(isinstance(i["published_on"], date) for i in items)
    by_url = {i["canonical_proof_url"]: i["proof_url"] for i in items}
    assert by_url["https://balizero.com/business/kept"] == "https://balizero.com/business/kept"


@pytest.mark.asyncio
async def test_candidates_without_a_usable_title_never_break_the_list(book: Ed, real_clock) -> None:
    """Nullable topic / title / slug columns: a carousel falls back to a fixed title, an article to
    its slug, and an article with no slug is left out. The list stays a list of non-empty titles."""
    await book.env.pool.execute(
        "CREATE TABLE war_room_drafts (id UUID PRIMARY KEY, topic TEXT);"
        "CREATE TABLE war_room_posts (draft_id UUID NOT NULL, platform TEXT NOT NULL,"
        " post_url TEXT, published_at TIMESTAMPTZ NOT NULL);"
        "CREATE TABLE post_publish_queue (slug TEXT, title TEXT, category TEXT NOT NULL,"
        " source TEXT NOT NULL DEFAULT 'intel', status TEXT NOT NULL,"
        " created_at TIMESTAMPTZ NOT NULL, completed_at TIMESTAMPTZ)"
    )
    for n, topic in enumerate([None, "", "   ", "Real topic"]):
        draft = uuid4()
        await book.env.pool.execute("INSERT INTO war_room_drafts VALUES ($1,$2)", draft, topic)
        await book.env.pool.execute(
            "INSERT INTO war_room_posts VALUES ($1,'instagram',$2, now() - interval '1 minute')",
            draft,
            f"https://instagram.com/p/T{n}",
        )
    for slug, title in [("untitled", None), ("blank", "  "), (None, "No slug"), ("", "Empty slug")]:
        await book.env.pool.execute(
            "INSERT INTO post_publish_queue (slug, title, category, status, created_at)"
            " VALUES ($1,$2,'business_regulations','done', now() - interval '1 minute')",
            slug,
            title,
        )
    items = await book.svc.list_candidates()
    titles = {i["canonical_proof_url"].rsplit("/", 1)[-1]: i["title"] for i in items}
    assert titles == {
        "T0": ed.CAROUSEL_TITLE_FALLBACK,
        "T1": ed.CAROUSEL_TITLE_FALLBACK,
        "T2": ed.CAROUSEL_TITLE_FALLBACK,
        "T3": "Real topic",
        "untitled": "untitled",
        "blank": "blank",
    }
    assert all(isinstance(i["title"], str) and i["title"].strip() for i in items)


@pytest.mark.asyncio
async def test_candidates_published_after_today_are_dropped(book: Ed, monkeypatch) -> None:
    await _war_room(book)
    await _news_room(book)
    await _post(book, "https://instagram.com/p/Future")
    monkeypatch.setattr(ed, "business_today", lambda: NOV1)
    assert await book.svc.list_candidates() == []


@pytest.mark.asyncio
async def test_candidates_anti_join_uses_the_index_predicate(book: Ed, real_clock) -> None:
    await _war_room(book)
    await _news_room(book)
    await _post(book, "https://www.instagram.com/reel/Claim/")

    async def urls() -> list[str]:
        return [i["canonical_proof_url"] for i in await book.svc.list_candidates()]

    claim = {"kind": "carousel", "proof_url": "https://instagram.com/some.account/p/Claim/?igsh=1"}
    pending = await _create(book, 1, **claim)
    assert await urls() == []  # a pending claim holds it
    await _review(book, pending, "rejected")
    assert await urls() == ["https://instagram.com/p/Claim"]  # a rejected row holds nothing
    approved = await _review(book, await _create(book, 2, **claim), "good")
    assert await urls() == []
    await book.env.pool.execute(
        "UPDATE hr_bonus_ledger SET status='reversed' WHERE id=$1", approved["ledger_id"]
    )
    assert await urls() == []  # the entry stays decided, so the index still holds the URL


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("present", "missing", "left"),
    [
        (_war_room, "post_publish_queue", []),
        (_news_room, "war_room_posts", []),
        (None, "post_publish_queue", []),
    ],
)
async def test_a_missing_candidate_table_is_logged_and_never_silent(
    book: Ed, real_clock, caplog, present, missing, left
) -> None:
    if present:
        await present(book)
    with caplog.at_level(logging.WARNING, logger=ed.__name__):
        assert await book.svc.list_candidates() == left
    assert any(missing in r.getMessage() and r.levelno == logging.WARNING for r in caplog.records)


@pytest.mark.asyncio
async def test_one_missing_candidate_table_keeps_the_other_source(book: Ed, real_clock) -> None:
    await _news_room(book)
    await _article(book, "alone")
    assert [i["origin"] for i in await book.svc.list_candidates()] == ["news_room"]


# ─── QUEUE, HISTORICAL, CONFIG ───────────────────────────────────


@pytest.mark.asyncio
async def test_the_queue_lists_pending_first_oldest_first_with_booked_rows(book: Ed) -> None:
    done = await _review(book, await _create(book, 1, day=date(2026, 11, 2)))
    newer = await _create(book, 2, day=date(2026, 11, 25))
    older = await _create(book, 3, day=date(2026, 11, 5), member="tm-b")
    out = await book.svc.review_queue(month=NOV1)
    assert [e["id"] for e in out["items"]] == [older["id"], newer["id"], done["id"]]
    assert [e["member_name"] for e in out["items"]] == ["Fake B", "Fake A", "Fake A"]
    assert out["booked"] == [
        {
            "ledger_id": done["ledger_id"],
            "entry_id": done["id"],
            "member_name": "Fake A",
            "kind": "article",
            "decision": "approved",
            "amount_idr": 5000,
            "ledger_status": "approved",
            "bonus_month": NOV1,
        }
    ]
    assert out["rates"]["carousel_good"] == 50000
    assert out["run"]["bonus_month"] == NOV1
    assert len((await book.svc.review_queue())["items"]) == 3
    empty = await book.svc.review_queue(month=date(2026, 12, 1))
    assert (empty["items"], empty["booked"]) == ([], [])


@pytest.mark.asyncio
async def test_has_visa_hold_flags_only_the_held_person_and_blocks_nothing(book: Ed) -> None:
    await _open_followup(book.env.pool, book.env.emp_id, date(2026, 10, 1))
    mine = await _create(book, 1)
    await _create(book, 2, member="tm-b")
    flags = {
        e["team_member_id"]: e["has_visa_hold"]
        for e in (await book.svc.review_queue(month=NOV1))["items"]
    }
    assert flags == {"tm-a": True, "tm-b": False}
    assert (await _review(book, mine))["status"] == "approved"  # advisory only


@pytest.mark.asyncio
async def test_historical_filters_pages_and_never_touches_the_ledger(book: Ed) -> None:
    batch = await _seed_import(book)
    rows = [
        ("tm-a", 1, date(2026, 1, 5), "Alpha 100% guide"),
        ("tm-a", 2, date(2026, 2, 5), "Beta"),
        ("tm-a", 3, None, "Undated"),
        ("tm-b", 4, date(2026, 3, 5), "Gamma 1000 tips"),
    ]
    for member, n, day, title in rows:
        await book.env.pool.execute(
            "INSERT INTO hr_editorial_historical (import_id, team_member_id, source_sheet,"
            " source_row, published_on, kind, title, needs_reconciliation)"
            " VALUES ($1,$2,'S',$3,$4,'article',$5,$4::date IS NULL)",
            batch,
            member,
            n,
            day,
            title,
        )
    everyone = await book.svc.list_historical()
    assert everyone["total"] == 4
    assert [r["title"] for r in everyone["items"]][-1] == "Undated"
    assert everyone["months"] == ["2026-03", "2026-02", "2026-01"]
    own = await book.svc.list_historical(team_member_id="tm-a", month=date(2026, 2, 1))
    assert [r["title"] for r in own["items"]] == ["Beta"]
    assert own["months"] == ["2026-02", "2026-01"]
    assert own["items"][0]["member_name"] == "Fake A"
    literal = await book.svc.list_historical(q="100%")
    assert [r["title"] for r in literal["items"]] == ["Alpha 100% guide"]
    page = await book.svc.list_historical(limit=1, offset=1)
    assert (page["total"], len(page["items"])) == (4, 1)
    for over in ({"limit": 0}, {"limit": 201}, {"offset": -1}):
        with pytest.raises(EditorialValidationError):
            await book.svc.list_historical(**over)
    assert await _count(book, "hr_bonus_ledger") == 0


@pytest.mark.asyncio
async def test_config_lists_staff_with_a_card_and_switches_them(book: Ed) -> None:
    await book.svc.set_contributor(team_member_id="tm-b", enabled=False, updated_by="tm-admin")
    people = (await book.svc.get_config())["contributors"]
    assert [(p["team_member_id"], p["enabled"], p["role_label"]) for p in people] == [
        ("tm-a", True, "staff"),
        ("tm-b", False, "staff"),
    ]
    with pytest.raises(EditorialValidationError, match="no HR card"):
        await book.svc.set_contributor(
            team_member_id="tm-admin", enabled=True, updated_by="tm-admin"
        )


@pytest.mark.asyncio
async def test_rates_are_bounded_all_or_nothing_and_never_reprice_the_ledger(book: Ed) -> None:
    out = await _review(book, await _create(book))
    with pytest.raises(EditorialValidationError):
        await book.svc.set_rates(
            article_approved=1, carousel_good=2, carousel_excellent=0, updated_by="tm-admin"
        )
    assert (await book.svc.get_config())["rates"]["article_approved"] == 5000
    await book.svc.set_rates(
        article_approved=6000, carousel_good=2, carousel_excellent=3, updated_by="tm-admin"
    )
    assert (await _review(book, await _create(book, 2)))["approved_idr"] == 6000
    assert (
        await book.env.pool.fetchval(
            "SELECT amount_idr FROM hr_bonus_ledger WHERE id=$1", out["ledger_id"]
        )
        == 5000
    )
