#!/usr/bin/env python3
"""Read the rows due before enabling a table with ROW_RETENTION_TABLES.

python -m scripts.row_retention_due
"""

from __future__ import annotations

import asyncio
import os

import asyncpg

from backend.core.row_retention import PERIODS, due, switched_on


async def main() -> int:
    enabled = switched_on()
    async with asyncpg.create_pool(
        os.environ["DATABASE_URL"],
        min_size=1,
        max_size=1,
        server_settings={"default_transaction_read_only": "on"},
    ) as pool:
        for period in PERIODS:
            pending = await due(pool, period)
            state = "on" if period in enabled else "off"
            print(f"{period.table} {period.days} {state} {pending}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
