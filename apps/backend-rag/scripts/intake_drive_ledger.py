#!/usr/bin/env python3
"""Record, verify, skip or restore a Drive intake changes ledger.

Stop the Drive drain before applying a skip or restore. Record creates a ledger;
skip and restore are dry runs unless --apply is supplied.

Never restore once any file of the ledger has been re-enqueued under another
pipeline tag: intake_key includes pipeline_version, so re-draining from T0 would
queue the same files again under the drain's tag. Record and skip never
overwrite: an existing ledger, a partial one, or a leftover FILE.skip.json
(after a restore, or a crash between the receipt and the cursor update) blocks
the next record or skip on that path; use a new --out, and resolve a leftover
receipt by reading the cursor first.
"""

import argparse
import asyncio
import json
import logging
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import asyncpg

from backend.services.intake import drive_ledger as ledger
from backend.services.intake.drive_adapter import _SCOPE_ENV, _failure_summary
from scripts import intake_drive_reenqueue as cli

logger = logging.getLogger("intake_drive_ledger")


def _parser():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    record = commands.add_parser("record")
    record.add_argument("--out", type=Path, default=Path("~/.nuzantara/intake-ledgers/drive.jsonl"))
    for name in ("verify", "skip", "restore"):
        sub = commands.add_parser(name)
        sub.add_argument("file", type=Path)
        if name != "verify":
            sub.add_argument("--apply", action="store_true")
        if name == "restore":
            sub.add_argument("--force", action="store_true")
    return parser


async def _run(args):
    path = (args.out if args.command == "record" else args.file).expanduser()
    if args.command == "verify":
        return ledger.verify(path)["counts"]
    scope = os.environ.get(_SCOPE_ENV, "").strip()
    if args.command == "record" and not scope:
        raise ValueError("scope required")
    pool = await asyncpg.create_pool(
        dsn=os.environ.get("LOCAL_DATABASE_URL", cli.DEFAULT_DSN), min_size=1, max_size=2
    )
    try:
        if args.command == "record":
            from backend.services.integrations.service_account_drive_service import (
                ServiceAccountDriveService,
            )

            return await ledger.record(pool, ServiceAccountDriveService(), scope, path)
        if args.command == "skip":
            return await ledger.skip(pool, path, apply=args.apply)
        return await ledger.restore(pool, path, apply=args.apply, force=args.force)
    finally:
        await pool.close()


def main(argv=None):
    args = _parser().parse_args(argv)
    cli._SAFE_LOGGERS = cli._SAFE_LOGGERS | {logger.name, ledger.logger.name}
    cli._install_safe_logging()
    try:
        result = asyncio.run(_run(args))
    except Exception as exc:
        logger.error("operation failed (%s)", _failure_summary(exc))
        return (
            cli.EXIT_BAD_INPUT
            if isinstance(exc, (ValueError, json.JSONDecodeError))
            else cli.EXIT_ERRORS
        )
    print(json.dumps(result, sort_keys=True))
    return cli.EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
