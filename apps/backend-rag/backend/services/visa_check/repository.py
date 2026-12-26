"""Persistence for the visa_checks table.

Append-only semantics for result rows. Edits happen only to
`view_count` and `share_count`. Rows older than `VISA_DATA_MAX_AGE_DAYS` are
deleted by the hourly purge in `main_api.py`; a reminder stays until its visa date.
"""

from __future__ import annotations

import json
import logging
import secrets
import string
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any

from backend.services.visa_check.catalogue import DEFAULT_DURATION_DAYS, VisaType

logger = logging.getLogger(__name__)

_HASH_ALPHABET = string.ascii_lowercase + string.digits

# The privacy pages promise 90 days at the latest. The purge runs about once an hour and may miss a few turns during a
# release, so it deletes a day earlier.
VISA_DATA_MAX_AGE_DAYS = 89


def new_visa_hash(length: int = 16) -> str:
    """16-char alphanumeric hash. 36^16 ≈ 7.9×10^24 collision space."""
    return "".join(secrets.choice(_HASH_ALPHABET) for _ in range(length))


@dataclass(frozen=True)
class VisaClockResult:
    hash: str
    visa_type: VisaType
    entry_date: date
    expiry_date: date
    extensions_possible: int
    extension_days: int
    created_at: datetime


@dataclass(frozen=True)
class VisaMatchResult:
    hash: str
    nationality: str
    purpose: str
    duration_months: int
    budget_band: str
    recommended_visa: VisaType | None
    recommendation_reason: str
    pre_arrival_steps: list[str]
    alternatives: list[str]
    expected_arrival_date: date | None
    estimated_cost_idr: int | None
    created_at: datetime


class VisaCheckRepository:
    def __init__(self, pool: Any) -> None:
        self._pool = pool

    async def save_clock(
        self,
        *,
        visa_type: VisaType,
        entry_date: date,
        expiry_date: date,
        extensions_possible: int,
        extension_days: int,
        client_fp: str | None,
    ) -> VisaClockResult:
        hash_ = new_visa_hash()
        created_at = datetime.now(timezone.utc)
        async with self._pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO visa_checks
                    (hash, branch, client_fp, created_at,
                     visa_type, entry_date, expiry_date,
                     extensions_possible, extension_days)
                VALUES ($1, 'clock', $2, $3, $4, $5, $6, $7, $8)
                """,
                hash_,
                client_fp,
                created_at,
                visa_type.value,
                entry_date,
                expiry_date,
                extensions_possible,
                extension_days,
            )
        return VisaClockResult(
            hash=hash_,
            visa_type=visa_type,
            entry_date=entry_date,
            expiry_date=expiry_date,
            extensions_possible=extensions_possible,
            extension_days=extension_days,
            created_at=created_at,
        )

    async def save_match(
        self,
        *,
        nationality: str,
        purpose: str,
        duration_months: int,
        budget_band: str,
        recommended_visa: VisaType | None,
        recommendation_reason: str,
        pre_arrival_steps: list[str],
        alternatives: list[str],
        expected_arrival_date: date | None,
        estimated_cost_idr: int | None,
        client_fp: str | None,
    ) -> VisaMatchResult:
        hash_ = new_visa_hash()
        created_at = datetime.now(timezone.utc)
        async with self._pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO visa_checks
                    (hash, branch, client_fp, created_at,
                     nationality, purpose, duration_months, budget_band,
                     recommended_visa, recommendation_reason,
                     pre_arrival_steps, alternatives,
                     expected_arrival_date, estimated_cost_idr)
                VALUES ($1, 'match', $2, $3,
                        $4, $5, $6, $7,
                        $8, $9,
                        $10::jsonb, $11::jsonb,
                        $12, $13)
                """,
                hash_,
                client_fp,
                created_at,
                nationality,
                purpose,
                duration_months,
                budget_band,
                recommended_visa.value if recommended_visa else None,
                recommendation_reason,
                json.dumps(pre_arrival_steps),
                json.dumps(alternatives),
                expected_arrival_date,
                estimated_cost_idr,
            )
        return VisaMatchResult(
            hash=hash_,
            nationality=nationality,
            purpose=purpose,
            duration_months=duration_months,
            budget_band=budget_band,
            recommended_visa=recommended_visa,
            recommendation_reason=recommendation_reason,
            pre_arrival_steps=pre_arrival_steps,
            alternatives=alternatives,
            expected_arrival_date=expected_arrival_date,
            estimated_cost_idr=estimated_cost_idr,
            created_at=created_at,
        )

    async def load_clock(self, hash_: str) -> VisaClockResult | None:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT hash, visa_type, entry_date, expiry_date,
                       extensions_possible, extension_days, created_at
                  FROM visa_checks
                 WHERE hash = $1 AND branch = 'clock'
                """,
                hash_,
            )
        if not row:
            return None
        return VisaClockResult(
            hash=row["hash"],
            visa_type=VisaType(row["visa_type"]),
            entry_date=row["entry_date"],
            expiry_date=row["expiry_date"],
            extensions_possible=row["extensions_possible"] or 0,
            extension_days=row["extension_days"] or 0,
            created_at=row["created_at"],
        )

    async def load_match(self, hash_: str) -> VisaMatchResult | None:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT hash, nationality, purpose, duration_months, budget_band,
                       recommended_visa, recommendation_reason,
                       pre_arrival_steps, alternatives,
                       expected_arrival_date, estimated_cost_idr, created_at
                  FROM visa_checks
                 WHERE hash = $1 AND branch = 'match'
                """,
                hash_,
            )
        if not row:
            return None

        rec = VisaType(row["recommended_visa"]) if row["recommended_visa"] else None
        steps = row["pre_arrival_steps"]
        if isinstance(steps, str):
            steps = json.loads(steps)
        alts = row["alternatives"]
        if isinstance(alts, str):
            alts = json.loads(alts)

        return VisaMatchResult(
            hash=row["hash"],
            nationality=row["nationality"],
            purpose=row["purpose"],
            duration_months=row["duration_months"],
            budget_band=row["budget_band"],
            recommended_visa=rec,
            recommendation_reason=row["recommendation_reason"] or "",
            pre_arrival_steps=list(steps or []),
            alternatives=list(alts or []),
            expected_arrival_date=row["expected_arrival_date"],
            estimated_cost_idr=row["estimated_cost_idr"],
            created_at=row["created_at"],
        )

    async def bump_view_count(self, hash_: str) -> None:
        async with self._pool.acquire() as conn:
            await conn.execute(
                "UPDATE visa_checks SET view_count = view_count + 1 WHERE hash = $1",
                hash_,
            )


async def purge_old_visa_checks(pool: Any, *, limit: int = 500) -> int:
    """Delete the saved visa checks older than `VISA_DATA_MAX_AGE_DAYS`, at most `limit` at a time. Returns how many.

    A saved reminder (visa clock) whose visa has not expired stays until that date, the day included, because it is the
    service the person asked for (owner's order, 2026-12-25). The date is the one its page shows: `clock_timeline` counts
    it again from the entry date with the durations of today, and the date saved in the row may come from an older
    duration. The saved one decides only when that count is not possible. Only a reminder has these dates. A shared
    result link stops working with its row. No client record points here. A database error is logged by its class name and never
    raised: the next turn tries again.
    """
    try:
        async with pool.acquire() as conn:
            result = await conn.execute(
                """
                DELETE FROM visa_checks
                 WHERE hash IN (
                    SELECT v.hash
                      FROM visa_checks v
                      LEFT JOIN unnest($3::text[], $4::int[]) AS d(visa_type, days)
                             ON d.visa_type = v.visa_type
                     WHERE v.created_at < NOW() - make_interval(days => $2)
                       AND COALESCE(v.entry_date + d.days - 1, v.expiry_date, '-infinity') < CURRENT_DATE
                     LIMIT $1
                 )
                """,
                limit,
                VISA_DATA_MAX_AGE_DAYS,
                [visa.value for visa in DEFAULT_DURATION_DAYS],
                list(DEFAULT_DURATION_DAYS.values()),
            )
    except Exception as exc:
        logger.warning("visa checks purge failed: %s", type(exc).__name__)
        return 0
    count = str(result).split()[-1:]
    deleted = int(count[0]) if count and count[0].isdigit() else 0
    if deleted:
        logger.info("visa checks purge: deleted=%d", deleted)
    return deleted
