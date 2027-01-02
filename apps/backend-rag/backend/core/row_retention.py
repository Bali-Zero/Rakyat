"""Bounded row retention, enabled separately for each table at call time."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from datetime import timedelta

import asyncpg

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Period:
    table: str
    timestamp_column: str
    days: int
    # Notes about a person stay while the person is active: the days run from their newest row.
    person_column: str | None = None


PERIODS: tuple[Period, ...] = (
    Period("garuda_voa_check_idempotency", "created_at", 90),
    Period("email_send_log", "created_at", 365),
    Period("security_audit_log", "created_at", 365),
    Period("memory_facts", "created_at", 365, "user_id"),
    Period("episodic_memories", "created_at", 365, "user_id"),
)


def switched_on() -> tuple[Period, ...]:
    names = {name.strip() for name in os.getenv("ROW_RETENTION_TABLES", "").split(",")}
    names.discard("")
    known = {period.table for period in PERIODS}
    for name in sorted(names - known):
        logger.warning("Unknown ROW_RETENTION_TABLES table: %r", name)
    return tuple(period for period in PERIODS if period.table in names)


def _canonical(period: Period) -> Period:
    if period not in PERIODS:
        raise ValueError("Unknown row retention period")
    return PERIODS[PERIODS.index(period)]


def _where(period: Period) -> str:
    where = f'"{period.table}"."{period.timestamp_column}" < NOW() - $1::interval'
    if period.table == "memory_facts":
        where += " AND source = 'system'"
    if period.table == "garuda_voa_check_idempotency":
        # Migration 286 defaults to 30 days but permits a later explicit expiry.
        where += " AND expires_at <= NOW()"
    if person := period.person_column:
        where += (
            f' AND NOT EXISTS (SELECT 1 FROM "{period.table}" AS newer'
            f' WHERE newer."{person}" = "{period.table}"."{person}"'
            f' AND newer."{period.timestamp_column}" >= NOW() - $1::interval)'
        )
    return where


async def due(pool: asyncpg.Pool, period: Period) -> int:
    period = _canonical(period)
    return int(
        await pool.fetchval(
            f'SELECT COUNT(*) FROM "{period.table}" WHERE {_where(period)}',
            timedelta(days=period.days),
        )
    )


async def purge(pool: asyncpg.Pool, period: Period, limit: int) -> int:
    if period not in switched_on() or limit <= 0:
        return 0
    period = _canonical(period)
    return int(
        await pool.fetchval(
            f"""
            WITH picked AS (
                SELECT ctid FROM "{period.table}"
                WHERE {_where(period)}
                ORDER BY "{period.timestamp_column}", ctid
                LIMIT $2
                FOR UPDATE SKIP LOCKED
            ), deleted AS (
                DELETE FROM "{period.table}" AS target USING picked
                WHERE target.ctid = picked.ctid
                RETURNING 1
            )
            SELECT COUNT(*) FROM deleted
            """,
            timedelta(days=period.days),
            limit,
        )
    )
