"""
Auto-Practice Creation Job.

OFF by default (Q38): run_auto_practice_creator creates nothing unless
PRACTICE_AUTO_CREATE_ENABLED is explicitly truthy ("1", "true", "yes", "on",
read from the environment at each run). When off, it opens no database
connection, runs no query and writes nothing: it logs one INFO line naming the
variable and returns every counter at 0 with enabled=False (the route answers
200 with those stats).

Nothing in this repository schedules it; POST /api/admin/practice/auto-create
may be called from outside, so every run must be safe to repeat. The route is
API-key only.

Business Logic:
- Only KITAS visa codes in KITAS_EXTENSION_BY_VISA_CODE are eligible; every other
  visa (KITAP, visit/VOA/visa-free, business, social, ambiguous KITAS families)
  creates nothing until the catalogue has an unambiguous extension type.
- Window: active/expiring_soon visas of active clients expiring from today
  (Asia/Makassar) through today + 60 days, inclusive on both ends.
- Only active practice types (practice_types.is_active = true) are used; there is
  no general fallback practice type.
- A visa is skipped (not an error) when any of these holds:
  * Any practice in ANY status (cancelled included) already carries this visa
    record in custom_fields->>'source_visa_record_id'.
  * The client has an open practice (COALESCE(status, 'inquiry') not cancelled or
    completed) of the same practice type, of any age.
  * The client has a completed practice of the same practice type created in the
    last 120 days.
- Each creation runs under pg_advisory_xact_lock per client and re-checks for
  duplicates inside the same transaction as the practice + timeline inserts.
- Links practice to client and creates one client-visible timeline event.
- Sends NO e-mail, WhatsApp or outbox notification.
- Assigns to client's assigned_to agent, or leaves assigned_to NULL (unassigned)
  when the client has none; never invents a fallback address.
- Sets priority based on urgency from today (Asia/Makassar): high if <30 days,
  normal otherwise.

Features:
- Duplicate prevention and idempotent daily/manual re-runs
- Automatic assignment to client's agent (NULL when unassigned)
- Prometheus metrics for monitoring
- Structured logging
"""

import asyncio
import os
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import structlog
from prometheus_client import Counter, Gauge

logger = structlog.get_logger(__name__)

# Metrics
practices_checked = Counter(
    "auto_practice_creator_visas_checked",
    "Total visas checked for renewal",
)
practices_created = Counter(
    "auto_practice_creator_practices_created",
    "Renewal practices created",
    ["visa_type"],
)
practices_skipped = Counter(
    "auto_practice_creator_practices_skipped",
    "Practices skipped (already exists)",
    ["reason"],
)
job_last_run = Gauge("auto_practice_creator_last_run_timestamp", "Last successful run")

# Business rules
RENEWAL_TRIGGER_DAYS = 60  # Inclusive window: today (Asia/Makassar) through today + 60 days
URGENT_THRESHOLD_DAYS = 30  # Set high priority if <30 days
BALI_TZ = ZoneInfo("Asia/Makassar")

# Q24: Only KITAS visa codes whose family has exactly ONE active extension practice type.
# Explicitly NOT mapped (each creates nothing until the catalogue or visa code can tell):
# - E23 (Working KITAS): the one code also covers the 180-day freelance (impresariat)
#   permit, which is not extendable (services/compliance/renewal_rules.py), and the
#   code alone does not say which product a record is: ambiguous, so it creates nothing.
# - Spouse and dependent families E31, E31A-E31J: two durations exist (1 and 2 years,
#   kitas_spouse_1yr_extend / kitas_spouse_2yr_extend and kitas_dependent_1yr_extend /
#   kitas_dependent_2yr_extend) and the visa code cannot tell which duration applies.
# - Working variants E23A, E23U, E23V, E23X, E23Y and E25*: no extension type.
# - Investor E28, E28B-E28G (5/10-year golden visas, special-zone variant): no extension type.
# - Second home E33, E33A-E33D, E35; student E30*; E26, E27, E29, E32*, E34, E35A.
# - KITAP (KITAP-DEP, KITAP-INV, KITAP-RET): the only kitap_* types are MERP applications,
#   not extensions.
# - Every visit/VOA/visa-free code (A*, B*, C*, D*, F*, BRIDGING).
# Inactive catalogue codes (extension_kitas, extension_visa, kitas, kitas_application)
# are never used.
KITAS_EXTENSION_BY_VISA_CODE: dict[str, str] = {
    "E28A": "kitas_investor_2yr_extend",
    "E33E": "kitas_retirement_extend",
    "E33F": "kitas_retirement_extend",
    "E33G": "kitas_remote_worker_extend",
}


def practice_auto_create_enabled() -> bool:
    """True only if PRACTICE_AUTO_CREATE_ENABLED is explicitly truthy (default OFF).

    Read at call time so ops / tests can flip it per-process (Q38).
    """
    return os.environ.get("PRACTICE_AUTO_CREATE_ENABLED", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


async def get_practice_type_id(db_pool, visa_type: str) -> int | None:
    """
    Get practice_type_id for a KITAS extension based on visa_types.code.

    Args:
        db_pool: Database connection pool
        visa_type: Visa type code from visa_records table (upper-cased before lookup)

    Returns:
        practice_type_id if mapped and active, None otherwise (no DB query when unmapped)
    """
    practice_type_code = KITAS_EXTENSION_BY_VISA_CODE.get(visa_type.upper())
    if practice_type_code is None:
        return None

    async with db_pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT id FROM practice_types WHERE code = $1 AND is_active = true",
            practice_type_code,
        )

        if not row:
            logger.warning(
                "Practice type not found",
                visa_type=visa_type,
                practice_type_code=practice_type_code,
            )
            return None

        return row["id"]


async def check_existing_renewal_practice(
    db_pool,
    client_id: int,
    visa_record_id: int,
    practice_type_code: str,
) -> bool:
    """
    Check if a renewal practice already exists for this visa or client.

    Duplicate when any of:
    (a) any practice references visa_record_id: any status, cancelled included, any
        practice type or none, and whoever the practice belongs to now;
    (b) the client has an open practice of the same practice type (any age);
    (c) the client has a completed practice of the same type created in the last 120 days.

    Args:
        db_pool: Database connection pool
        client_id: Client ID
        visa_record_id: Visa record ID
        practice_type_code: Mapped practice_types.code

    Returns:
        True if a duplicate exists, False otherwise
    """
    async with db_pool.acquire() as conn:
        return await _check_existing_renewal_practice(
            conn, client_id, visa_record_id, practice_type_code
        )


async def _check_existing_renewal_practice(
    conn,
    client_id: int,
    visa_record_id: int,
    practice_type_code: str,
) -> bool:
    row = await conn.fetchrow(
        """
        SELECT EXISTS (
            SELECT 1
            FROM practices p
            LEFT JOIN practice_types pt ON p.practice_type_id = pt.id
            WHERE p.custom_fields->>'source_visa_record_id' = $2::text
               OR (
                   p.client_id = $1
                   AND pt.code = $3
                   AND (
                       COALESCE(p.status, 'inquiry') NOT IN ('cancelled','completed')
                       OR (
                           p.status = 'completed'
                           AND p.created_at >= NOW() - INTERVAL '120 days'
                       )
                   )
               )
        ) AS exists
        """,
        client_id,
        str(visa_record_id),
        practice_type_code,
    )

    return bool(row["exists"])


async def create_renewal_practice(
    db_pool,
    client_id: int,
    visa_record_id: int,
    visa_type: str,
    visa_number: str,
    expiry_date: date,
    assigned_to: str | None,
) -> int | None:
    """
    Create a KITAS extension practice and its timeline event in one transaction.

    The duplicate check runs inside the transaction after a per-client advisory
    lock so two concurrent runs cannot both insert for the same visa.

    Args:
        db_pool: Database connection pool
        client_id: Client ID
        visa_record_id: Visa record ID
        visa_type: Visa type code
        visa_number: Visa number
        expiry_date: Visa expiry date
        assigned_to: Agent email, or None to leave the practice unassigned (NULL)

    Returns:
        Practice ID if created, None if unmapped, duplicate or on error
    """
    practice_type_code = KITAS_EXTENSION_BY_VISA_CODE.get(visa_type.upper())
    if practice_type_code is None:
        return None

    practice_type_id = await get_practice_type_id(db_pool, visa_type)
    if not practice_type_id:
        logger.error("Cannot create practice: practice type not found", visa_type=visa_type)
        return None

    # Calculate priority against the Bali date so it agrees with the window
    days_until_expiry = (expiry_date - datetime.now(tz=BALI_TZ).date()).days
    priority = "high" if days_until_expiry < URGENT_THRESHOLD_DAYS else "normal"

    # No fallback address: a client without an assignee (missing or blank) gets an
    # unassigned (NULL) practice.
    assignee = (assigned_to or "").strip() or None

    async with db_pool.acquire() as conn:
        try:
            async with conn.transaction():
                await conn.execute(
                    "SELECT pg_advisory_xact_lock(hashtext('auto_practice_creator'), $1)",
                    client_id,
                )
                exists = await _check_existing_renewal_practice(
                    conn, client_id, visa_record_id, practice_type_code
                )
                if exists:
                    return None

                practice_row = await conn.fetchrow(
                    """
                    INSERT INTO practices (
                        client_id,
                        practice_type_id,
                        status,
                        priority,
                        assigned_to,
                        inquiry_date,
                        expiry_date,
                        notes,
                        internal_notes,
                        custom_fields,
                        created_by
                    )
                    VALUES ($1, $2, $3, $4, $5, NOW(), $6, $7, $8, $9::jsonb, $10)
                    RETURNING id, uuid
                """,
                    client_id,
                    practice_type_id,
                    "inquiry",  # Initial status
                    priority,
                    assignee,
                    expiry_date,
                    f"Visa renewal for {visa_type} expiring on {expiry_date}",
                    f"Auto-created by system at T-{days_until_expiry} days. Source visa: {visa_number}",
                    # A native dict: the pool's jsonb codec encodes once. A string here would be
                    # stored as a JSON string, and the source_visa_record_id lookup would miss it.
                    {
                        "source_visa_record_id": visa_record_id,
                        "auto_created": True,
                        "created_at_days_before_expiry": days_until_expiry,
                    },
                    "system_auto_practice_creator",
                )

                practice_id = practice_row["id"]
                practice_uuid = practice_row["uuid"]

                # Create timeline event for client
                await conn.execute(
                    """
                    INSERT INTO timeline_events (
                        client_id,
                        practice_id,
                        event_type,
                        title,
                        description,
                        event_date,
                        color,
                        client_visible
                    )
                    VALUES ($1, $2, 'milestone', $3, $4, NOW(), 'info', true)
                """,
                    client_id,
                    practice_id,
                    f"Visa Renewal Practice Created: {visa_type}",
                    f"We've initiated your visa renewal process for {visa_type} (expires {expiry_date}). Our team will contact you shortly with next steps.",
                )

            practices_created.labels(visa_type=visa_type).inc()
            logger.info(
                "Renewal practice created",
                client_id=client_id,
                practice_id=practice_id,
                practice_uuid=practice_uuid,
                visa_type=visa_type,
                expiry_date=str(expiry_date),
                days_until_expiry=days_until_expiry,
                priority=priority,
                has_assignee=assignee is not None,
            )

            return practice_id

        except Exception as e:
            logger.error(
                "Failed to create renewal practice",
                client_id=client_id,
                visa_type=visa_type,
                error_type=type(e).__name__,
                constraint_name=getattr(e, "constraint_name", None),
            )
            return None


async def run_auto_practice_creator(db_pool) -> dict:
    """
    Main job execution. OFF by default (Q38): creates nothing unless
    PRACTICE_AUTO_CREATE_ENABLED is truthy in the environment at each run.

    When off, acquires no connection, runs no query and writes nothing; logs one
    INFO line naming PRACTICE_AUTO_CREATE_ENABLED and returns all counters at 0
    with enabled=False (job_last_run is not set). When on, runs the job and
    returns enabled=True.

    Nothing in this repository schedules it; POST /api/admin/practice/auto-create
    may be called from outside, so every run must be safe to repeat.

    Checks active/expiring_soon visas of active clients whose expiry_date falls
    between today (Asia/Makassar) and today + 60 days (inclusive), restricted to
    the KITAS codes in KITAS_EXTENSION_BY_VISA_CODE, most urgent first. Unmapped
    visas are excluded in SQL and create nothing. Mapped visas with an existing
    source-visa practice (any status), an open practice of the same extension
    type, or a completed practice of that type in the last 120 days are skipped.

    Returns:
        dict with job statistics (visas_checked, practices_created, practices_skipped, errors, enabled)
    """
    stats = {
        "visas_checked": 0,
        "practices_created": 0,
        "practices_skipped": 0,
        "errors": 0,
        "enabled": practice_auto_create_enabled(),
    }
    if not stats["enabled"]:
        logger.info(
            "Auto-practice-creator disabled by PRACTICE_AUTO_CREATE_ENABLED; nothing was created"
        )
        return stats

    logger.info("Starting auto-practice-creator job")

    # Use Bali timezone — visa expiry dates are stored in local Bali dates (WITA/UTC+8)
    today = datetime.now(tz=BALI_TZ).date()
    window_end = today + timedelta(days=RENEWAL_TRIGGER_DAYS)

    try:
        # Find mapped KITAS visas expiring from today through today + 60 days.
        # The fetch connection is released before the loop: the helpers below
        # acquire their own connections, so the run must not hold one while they wait.
        async with db_pool.acquire() as conn:
            visas = await conn.fetch(
                """
                SELECT
                    vr.id as visa_record_id,
                    vr.client_id,
                    vr.visa_type,
                    vr.visa_number,
                    vr.expiry_date,
                    vr.status,
                    c.email as client_email,
                    c.assigned_to,
                    c.status as client_status
                FROM visa_records vr
                JOIN clients c ON vr.client_id = c.id
                WHERE vr.expiry_date BETWEEN $1 AND $3
                  AND vr.visa_type = ANY($2::text[])
                  AND vr.status IN ('active', 'expiring_soon')
                  AND c.status = 'active'
                ORDER BY vr.expiry_date, vr.id
            """,
                today,
                list(KITAS_EXTENSION_BY_VISA_CODE),
                window_end,
            )

        logger.info(f"Found {len(visas)} mapped visas expiring in 0 to {RENEWAL_TRIGGER_DAYS} days")

        for visa in visas:
            stats["visas_checked"] += 1
            practices_checked.inc()

            practice_type_code = KITAS_EXTENSION_BY_VISA_CODE.get(visa["visa_type"].upper())
            if practice_type_code is None:
                practices_skipped.labels(reason="unmapped_visa_type").inc()
                stats["practices_skipped"] += 1
                continue

            # Check if practice already exists
            exists = await check_existing_renewal_practice(
                db_pool,
                visa["client_id"],
                visa["visa_record_id"],
                practice_type_code,
            )

            if exists:
                practices_skipped.labels(reason="already_exists").inc()
                stats["practices_skipped"] += 1
                logger.info(
                    "Skipping: renewal practice already exists",
                    client_id=visa["client_id"],
                    visa_type=visa["visa_type"],
                )
                continue

            # Create renewal practice
            practice_id = await create_renewal_practice(
                db_pool=db_pool,
                client_id=visa["client_id"],
                visa_record_id=visa["visa_record_id"],
                visa_type=visa["visa_type"],
                visa_number=visa["visa_number"] or "N/A",
                expiry_date=visa["expiry_date"],
                assigned_to=visa["assigned_to"],
            )

            if practice_id:
                stats["practices_created"] += 1
            elif await check_existing_renewal_practice(
                db_pool,
                visa["client_id"],
                visa["visa_record_id"],
                practice_type_code,
            ):
                # A concurrent run won the advisory lock after our pre-check
                practices_skipped.labels(reason="already_exists").inc()
                stats["practices_skipped"] += 1
            else:
                stats["errors"] += 1

        # Update last run metric only when the run had no errors
        if stats["errors"] == 0:
            job_last_run.set(datetime.now(timezone.utc).timestamp())

        logger.info(
            "Auto-practice-creator job completed",
            visas_checked=stats["visas_checked"],
            practices_created=stats["practices_created"],
            practices_skipped=stats["practices_skipped"],
            errors=stats["errors"],
        )

        return stats

    except Exception as e:
        logger.error(
            "Auto-practice-creator job failed",
            error_type=type(e).__name__,
            constraint_name=getattr(e, "constraint_name", None),
        )
        raise


async def main():
    """Entry point for direct execution (no pool is created while the job is switched off)."""
    if not practice_auto_create_enabled():
        return await run_auto_practice_creator(None)

    import asyncpg

    from backend.app.core.config import settings
    from backend.core.pg_json_codec import init_asyncpg_connection

    db_pool = await asyncpg.create_pool(
        settings.database_url, min_size=1, max_size=3, init=init_asyncpg_connection
    )

    try:
        stats = await run_auto_practice_creator(db_pool)
        return stats
    finally:
        await db_pool.close()


if __name__ == "__main__":
    asyncio.run(main())
