"""Run the Visa Oracle referral-counter expiry pass with the retention executor."""

import argparse
import asyncio
import logging
import os

import asyncpg

from backend.scripts.visa_engine.retention_worker import (
    RETENTION_DSN_ENV,
    _assert_operator_boundary,
)

logger = logging.getLogger(__name__)
BATCH_SIZE = 1_000  # Upper bound per table per SQL function call.
MAX_BATCHES = 20


async def run_cycle(pool: asyncpg.Pool, *, apply: bool) -> int:
    await _assert_operator_boundary(pool, apply=False, scopes=())
    if not await pool.fetchval(
        """SELECT p.prosecdef AND p.proowner = to_regrole('visa_ledger_owner')
                  AND has_function_privilege(current_user, p.oid, 'EXECUTE')
             FROM pg_proc p WHERE p.oid = to_regprocedure('public.purge_visa_referral_metrics()')"""
    ):
        raise RuntimeError("retention executor lacks the referral expiry capability")
    if not apply:
        logger.info("referral_retention apply=false executor_ready=true")
        return 0

    deleted_dedup = deleted_buckets = 0
    for _ in range(MAX_BATCHES):
        # Each bounded call commits independently. A later tick can resume after interruption.
        row = await pool.fetchrow(
            "SELECT deleted_dedup, deleted_buckets FROM public.purge_visa_referral_metrics()"
        )
        dedup, buckets = row["deleted_dedup"], row["deleted_buckets"]
        deleted_dedup += dedup
        deleted_buckets += buckets
        if max(dedup, buckets) < BATCH_SIZE:
            logger.info(
                "referral_retention deleted_dedup=%d deleted_buckets=%d",
                deleted_dedup,
                deleted_buckets,
            )
            return 0
    logger.warning(
        "referral_retention batch_cap=true deleted_dedup=%d deleted_buckets=%d",
        deleted_dedup,
        deleted_buckets,
    )
    return 2


async def run(*, apply: bool) -> int:
    dsn = os.environ.get(RETENTION_DSN_ENV)
    if not dsn:
        raise RuntimeError(f"{RETENTION_DSN_ENV} is required")
    pool = await asyncpg.create_pool(dsn, min_size=1, max_size=1, command_timeout=30)
    try:
        return await run_cycle(pool, apply=apply)
    finally:
        await pool.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    raise SystemExit(asyncio.run(run(apply=parser.parse_args().apply)))
