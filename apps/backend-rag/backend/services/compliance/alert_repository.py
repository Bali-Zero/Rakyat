"""
AlertRepository — asyncpg CRUD on compliance_alerts (m114).

Built on BaseRepository (db/base_repository.py) for pool management.
Also exposes `with_connection(conn)` for transaction-scoped use in tests.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

import asyncpg

from backend.db.base_repository import BaseRepository


@dataclass
class AlertRow:
    """In-code mirror of compliance_alerts row."""

    alert_id: str
    client_id: int
    category: str
    severity: str
    status: str
    deadline: date
    days_until: int
    compliance_item_ref: str | None
    dedup_key: str
    message_it: str | None
    message_en: str | None
    message_id: str | None
    suggested_action: str | None
    estimated_cost_idr: int | None
    evidence_refs: list[dict]
    nb2_ref: str | None
    upgrade_count: int = 0
    created_at: datetime | None = None
    sent_at: datetime | None = None
    acknowledged_at: datetime | None = None
    resolved_at: datetime | None = None


def _row_to_alert(record: asyncpg.Record) -> AlertRow:
    d = dict(record)
    evidence = d.get("evidence_refs")
    if isinstance(evidence, str):
        evidence = json.loads(evidence)
    return AlertRow(
        alert_id=d["alert_id"],
        client_id=d["client_id"],
        category=d["category"],
        severity=d["severity"],
        status=d["status"],
        deadline=d["deadline"],
        days_until=d["days_until"],
        compliance_item_ref=d.get("compliance_item_ref"),
        dedup_key=d["dedup_key"],
        message_it=d.get("message_it"),
        message_en=d.get("message_en"),
        message_id=d.get("message_id"),
        suggested_action=d.get("suggested_action"),
        estimated_cost_idr=d.get("estimated_cost_idr"),
        evidence_refs=evidence or [],
        nb2_ref=d.get("nb2_ref"),
        upgrade_count=d.get("upgrade_count", 0),
        created_at=d.get("created_at"),
        sent_at=d.get("sent_at"),
        acknowledged_at=d.get("acknowledged_at"),
        resolved_at=d.get("resolved_at"),
    )


# Lowest first: the order alert_dedup.should_promote ranks severities by.
_SEVERITY_ORDER: tuple[str, ...] = ("info", "warning", "urgent", "critical")

_INSERT_SQL = """
    INSERT INTO compliance_alerts (
      alert_id, client_id, category, severity, status,
      deadline, days_until, compliance_item_ref, dedup_key,
      message_it, message_en, message_id,
      suggested_action, estimated_cost_idr, evidence_refs, nb2_ref
    ) VALUES (
      $1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15::jsonb,$16
    ) RETURNING *
"""


def _insert_args(row: AlertRow) -> tuple[Any, ...]:
    return (
        row.alert_id,
        row.client_id,
        row.category,
        row.severity,
        row.status,
        row.deadline,
        row.days_until,
        row.compliance_item_ref,
        row.dedup_key,
        row.message_it,
        row.message_en,
        row.message_id,
        row.suggested_action,
        row.estimated_cost_idr,
        json.dumps(row.evidence_refs or []),
        row.nb2_ref,
    )


class AlertRepository(BaseRepository):
    """CRUD for compliance_alerts."""

    def __init__(self, db_pool: asyncpg.Pool) -> None:
        super().__init__(db_pool)
        self._conn: asyncpg.Connection | None = None

    @classmethod
    def with_connection(cls, conn: asyncpg.Connection) -> AlertRepository:
        """Bind the repo to a single pre-acquired connection (tests)."""
        inst = cls.__new__(cls)
        inst.db_pool = None  # type: ignore[assignment]
        inst.logger = logging.getLogger(cls.__qualname__)
        inst._conn = conn
        return inst

    async def _exec(self, fn_name: str, query: str, *args: Any) -> Any:
        if self._conn is not None:
            return await getattr(self._conn, fn_name)(query, *args)
        async with self.db_pool.acquire() as conn:
            return await getattr(conn, fn_name)(query, *args)

    async def insert(self, row: AlertRow) -> AlertRow:
        record = await self._exec("fetchrow", _INSERT_SQL, *_insert_args(row))
        return _row_to_alert(record)

    async def replace_passed(self, stored_alert_id: str, row: AlertRow) -> AlertRow | None:
        """Close an open alert whose deadline has passed and insert ``row`` in its place.

        Both statements run in one transaction, so an insert that fails leaves the stored
        alert open. The stored alert is closed as ``expired`` only while it is open, its
        deadline is before today in Bali (the day the forecast window is read with) and before
        ``row.deadline``; otherwise nothing changes and None is returned.
        """
        if self._conn is not None:
            return await _replace_passed_on(self._conn, stored_alert_id, row)
        async with self.db_pool.acquire() as conn:
            return await _replace_passed_on(conn, stored_alert_id, row)

    async def find_active_by_dedup_key(self, dedup_key: str) -> AlertRow | None:
        record = await self._exec(
            "fetchrow",
            """
            SELECT * FROM compliance_alerts
            WHERE dedup_key = $1
              AND status IN ('pending','sent','acknowledged')
            LIMIT 1
            """,
            dedup_key,
        )
        return _row_to_alert(record) if record else None

    async def get(self, alert_id: str) -> AlertRow | None:
        record = await self._exec(
            "fetchrow",
            "SELECT * FROM compliance_alerts WHERE alert_id = $1",
            alert_id,
        )
        return _row_to_alert(record) if record else None

    async def promote(
        self,
        alert_id: str,
        *,
        new_severity: str,
        new_days_until: int,
        deadline: date | None = None,
        message_it: str | None = None,
        message_en: str | None = None,
        message_id: str | None = None,
        suggested_action: str | None = None,
        estimated_cost_idr: int | None = None,
    ) -> AlertRow | None:
        """Raise an open alert's severity; every other value left as None keeps the stored one.

        The rise is decided by the statement itself, against the row as it is when written:
        only an open alert whose stored severity is strictly lower changes. Returns None when
        that is not so (another run raised it first, or it was closed), and raises
        LookupError when the alert does not exist.
        """
        record = await self._exec(
            "fetchrow",
            """
            UPDATE compliance_alerts
               SET severity = $2,
                   days_until = $3,
                   deadline = COALESCE($4::date, deadline),
                   message_it = COALESCE($5::text, message_it),
                   message_en = COALESCE($6::text, message_en),
                   message_id = COALESCE($7::text, message_id),
                   suggested_action = COALESCE($8::text, suggested_action),
                   estimated_cost_idr = COALESCE($9::bigint, estimated_cost_idr),
                   upgrade_count = upgrade_count + 1
             WHERE alert_id = $1
               AND status IN ('pending','sent','acknowledged')
               AND array_position($10::text[], severity) < array_position($10::text[], $2::text)
            RETURNING *
            """,
            alert_id,
            new_severity,
            new_days_until,
            deadline,
            message_it,
            message_en,
            message_id,
            suggested_action,
            estimated_cost_idr,
            list(_SEVERITY_ORDER),
        )
        if record is None:
            if await self.get(alert_id) is not None:
                return None
            raise LookupError(f"alert_id {alert_id} not found")
        return _row_to_alert(record)

    async def correct_deadline(
        self,
        alert_id: str,
        *,
        stored: date,
        deadline: date,
        days_until: int,
        severity: str,
        message_it: str,
        message_en: str,
        message_id: str,
        suggested_action: str,
        stored_severity: str | None = None,
        stored_upgrade_count: int | None = None,
    ) -> AlertRow | None:
        """Give an open alert the true day, with its severity and texts.

        None when it is no longer as the caller read it (closed, or another run has changed its
        ``stored`` day, severity, or upgrade count): that run knew as much, and may have raised
        and sent it.
        """
        record = await self._exec(
            "fetchrow",
            """
            UPDATE compliance_alerts
               SET deadline = $3::date, days_until = $4, severity = $5, message_it = $6,
                   message_en = $7, message_id = $8, suggested_action = $9
             WHERE alert_id = $1 AND deadline = $2::date
               AND ($10::text IS NULL OR severity = $10)
               AND ($11::int IS NULL OR upgrade_count = $11)
               AND status IN ('pending','sent','acknowledged')
            RETURNING *
            """,
            alert_id,
            stored,
            deadline,
            days_until,
            severity,
            message_it,
            message_en,
            message_id,
            suggested_action,
            stored_severity,
            stored_upgrade_count,
        )
        return _row_to_alert(record) if record else None

    async def close_untrue_stays(self, ends: Mapping[int, date | None]) -> int:
        """Close each open stay alert whose day is not the one on which the stay really ends.

        ``ends`` has the true day of each client, None when there is none to remind of (renewed,
        left, only a last day to enter). The stay alerts of a deleted client are closed too.
        """
        closed = await self._exec(
            "fetch",
            """
            UPDATE compliance_alerts a SET status = 'expired'
              FROM clients c
              LEFT JOIN unnest($1::int[], $2::date[]) AS t(client_id, ends) ON t.client_id = c.id
             WHERE a.client_id = c.id AND a.category = 'visa_expiry'
               AND a.status IN ('pending','sent','acknowledged')
               AND (c.deleted_at IS NOT NULL
                    OR t.client_id IS NOT NULL AND a.deadline IS DISTINCT FROM t.ends)
            RETURNING a.alert_id
            """,
            list(ends),
            list(ends.values()),
        )
        return len(closed)

    async def update_status(self, alert_id: str, *, new_status: str) -> AlertRow:
        timestamp_column = {
            "sent": "sent_at",
            "acknowledged": "acknowledged_at",
            "resolved": "resolved_at",
        }.get(new_status)

        if timestamp_column:
            query = f"""
                UPDATE compliance_alerts
                   SET status = $2, {timestamp_column} = NOW()
                 WHERE alert_id = $1
                RETURNING *
            """
        else:
            query = """
                UPDATE compliance_alerts
                   SET status = $2
                 WHERE alert_id = $1
                RETURNING *
            """
        record = await self._exec("fetchrow", query, alert_id, new_status)
        if record is None:
            raise LookupError(f"alert_id {alert_id} not found")
        return _row_to_alert(record)

    async def list_by_client(
        self,
        client_id: int,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[AlertRow]:
        records = await self._exec(
            "fetch",
            """
            SELECT * FROM compliance_alerts
             WHERE client_id = $1
             ORDER BY created_at DESC
             LIMIT $2 OFFSET $3
            """,
            client_id,
            limit,
            offset,
        )
        return [_row_to_alert(r) for r in records]


async def _replace_passed_on(
    conn: asyncpg.Connection, stored_alert_id: str, row: AlertRow
) -> AlertRow | None:
    async with conn.transaction():
        closed = await conn.fetchval(
            """
            UPDATE compliance_alerts
               SET status = 'expired'
             WHERE alert_id = $1
               AND status IN ('pending','sent','acknowledged')
               AND deadline < (now() AT TIME ZONE 'Asia/Makassar')::date
               AND deadline < $2::date
            RETURNING alert_id
            """,
            stored_alert_id,
            row.deadline,
        )
        if closed is None:
            return None
        record = await conn.fetchrow(_INSERT_SQL, *_insert_args(row))
    return _row_to_alert(record)


__all__ = ["AlertRepository", "AlertRow"]
