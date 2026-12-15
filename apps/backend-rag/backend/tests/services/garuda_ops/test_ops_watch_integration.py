"""Real-database tests for `ops_watch.read_ops_snapshot` (read-only reader).

DSN resolution follows `test_adapters_pg.py`: in CI a connection failure FAILS
rather than skips. Synthetic rows only (placeholder applicant columns).
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

import pytest

asyncpg = pytest.importorskip("asyncpg")

from backend.services.garuda_ops.ops_watch import read_ops_snapshot  # noqa: E402

_DSN = (
    os.environ.get("GARUDA_L3_TEST_DSN")
    or os.environ.get("INTAKE_TEST_DSN")
    or "postgresql://localhost:5432/nuzantara_test"
)
_NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
_TABLES = "garuda_practices, garuda_order_journal, garuda_orders"


@pytest.fixture
async def conn():
    try:
        c = await asyncpg.connect(_DSN)
    except (OSError, asyncpg.PostgresError) as exc:
        if os.environ.get("CI"):
            pytest.fail(f"no reachable Postgres in CI at {_DSN}: {exc}")
        pytest.skip(f"no reachable Postgres at {_DSN}: {exc}")
        raise AssertionError("unreachable") from exc
    try:
        await c.execute(f"TRUNCATE {_TABLES} CASCADE")
    except asyncpg.PostgresError as exc:
        await c.close()
        pytest.skip(f"garuda tables not migrated here: {exc}")
        raise AssertionError("unreachable") from exc
    try:
        yield c
    finally:
        await c.execute(f"TRUNCATE {_TABLES} CASCADE")
        await c.close()


async def _order(conn, order_id: str) -> None:
    await conn.execute(
        """
        INSERT INTO garuda_orders
            (order_id, result_id_ref, case_type, applicant_full_name, applicant_email,
             applicant_phone, applicant_passport_number, price_idr, price_catalogue_key, state)
        VALUES ($1, $2, 'issuance', 'PLACEHOLDER', 'placeholder', 'placeholder',
                'placeholder', 1000001, 'test.key', 'paid')
        """,
        order_id,
        f"res_{order_id}",
    )


async def _journal(conn, event_id: str, order_id: str, name: str, at: datetime) -> None:
    await conn.execute(
        """
        INSERT INTO garuda_order_journal
            (event_id, event_name, occurred_at, aggregate_type, aggregate_id,
             transition_id, customer_visible)
        VALUES ($1, $2, $3, 'order', $4, 'OP-02', false)
        """,
        event_id,
        name,
        at,
        order_id,
    )


async def _practice(conn, practice_id: str, order_id: str, event_id: str, state: str, at) -> None:
    await conn.execute(
        """
        INSERT INTO garuda_practices
            (practice_id, order_id, state, source_paid_journal_event_id, created_at, updated_at)
        VALUES ($1, $2, $3, $4, $5, $5)
        """,
        practice_id,
        order_id,
        state,
        event_id,
        at,
    )


async def test_no_paid_event_ever_reads_as_disarmed(conn) -> None:
    await _order(conn, "order_aaaaaaaaaaaaaaaa")
    await _journal(conn, "evt_aaaaaaaaaaaaaaaa1", "order_aaaaaaaaaaaaaaaa", "order.created", _NOW)
    snap = await read_ops_snapshot(conn, now=_NOW)
    assert snap.last_paid_at is None
    assert snap.practices == ()


async def test_last_paid_is_the_newest_paid_event_only(conn) -> None:
    await _order(conn, "order_aaaaaaaaaaaaaaaa")
    await _order(conn, "order_bbbbbbbbbbbbbbbb")
    old = _NOW - timedelta(days=3)
    new = _NOW - timedelta(hours=7)
    await _journal(conn, "evt_aaaaaaaaaaaaaaaa1", "order_aaaaaaaaaaaaaaaa", "payment.paid", old)
    await _journal(conn, "evt_bbbbbbbbbbbbbbbb1", "order_bbbbbbbbbbbbbbbb", "payment.paid", new)
    await _journal(conn, "evt_bbbbbbbbbbbbbbbb2", "order_bbbbbbbbbbbbbbbb", "payment.expired", _NOW)
    snap = await read_ops_snapshot(conn, now=_NOW)
    assert snap.last_paid_at == new


async def test_practices_are_non_terminal_old_enough_oldest_first_and_limited(conn) -> None:
    rows = [
        ("prac_aaaaaaaaaaaaaaaa", "Received", timedelta(hours=9)),
        ("prac_bbbbbbbbbbbbbbbb", "In_review", timedelta(hours=30)),
        ("prac_cccccccccccccccc", "Delivered", timedelta(days=9)),
        ("prac_dddddddddddddddd", "Received", timedelta(hours=1)),
    ]
    for i, (pid, state, age) in enumerate(rows):
        oid, eid = f"order_{i:016d}", f"evt_{i:016d}"
        await _order(conn, oid)
        await _journal(conn, eid, oid, "payment.paid", _NOW - age)
        if state == "Delivered":
            await conn.execute(
                "INSERT INTO garuda_practices (practice_id, order_id, state, "
                "source_paid_journal_event_id, artifact_id, artifact_digest, "
                "artifact_available, created_at, updated_at) "
                "VALUES ($1,$2,$3,$4,'art','dig',true,$5,$5)",
                pid,
                oid,
                state,
                eid,
                _NOW - age,
            )
        else:
            await _practice(conn, pid, oid, eid, state, _NOW - age)
    snap = await read_ops_snapshot(conn, now=_NOW)
    assert [p.practice_aggregate_id for p in snap.practices] == [
        "prac_bbbbbbbbbbbbbbbb",
        "prac_aaaaaaaaaaaaaaaa",
    ]
    assert all(p.filing_deadline is None for p in snap.practices)
    limited = await read_ops_snapshot(conn, now=_NOW, limit=1)
    assert [p.practice_aggregate_id for p in limited.practices] == ["prac_bbbbbbbbbbbbbbbb"]
