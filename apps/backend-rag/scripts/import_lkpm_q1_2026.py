#!/usr/bin/env python3
"""
One-off import: 59 LKPM Q1 2026 rows from the Q1 2026 LKPM client PDF.

What it does:
1. For each of the 59 PMA rows in the private rows file (see `_load_pma_rows`):
   - Resolves company_id (54 pre-mapped, 5 minimal auto-create).
   - Upserts lkpm_client_config with OSS credentials.
   - Upserts lkpm_reports with Q1 2026, status='draft', lkpm_assigned_to=NULL.

SECRET HANDLING (2026-09-27, incident fix): OSS credentials used to be a
plaintext literal in this file, on public origin/main since 2026-04-07
(commit 38de0a686c) — burned. They must be rotated by the owner (pending);
exposure window 2026-04-07 -> this removal. Credentials are now loaded at
runtime from an UNTRACKED, gitignored JSON file (see
`_load_oss_credentials()` below); this script fails closed with no fallback
if that file is absent.

CLIENT ROWS (2026-12-15): the client company names and pre-mapped company_ids
used to be an inline table in this public file. They now live in an UNTRACKED,
gitignored JSON file loaded at runtime by `_load_pma_rows(path)` from
`--rows-file`, else `LKPM_Q1_2026_ROWS_FILE`, else the sibling
`.lkpm_q1_2026_rows.json`. Expected JSON shape:
    {
      "source": "the Q1 2026 LKPM client PDF",
      "rows": [
        {"pdf_row": 1, "pdf_name": "PT Example Synthetic", "company_id": 123},
        {"pdf_row": 2, "pdf_name": "PT Example Unmapped", "company_id": null}
      ]
    }
Missing or malformed files fail closed with SystemExit — no embedded fallback.

2. Idempotent: safe to re-run. UNIQUE constraints on
   (client_id) for lkpm_client_config and (client_id, quarter, year) for
   lkpm_reports guarantee no duplicates.

3. client_id source: lkpm_client_config uses the COMPANY id as client_id —
   that's how existing LKPM rows were set up (see recon: the only existing row
   has client_id=10889 which is actually a company_id in lkpm_client_config).
   Wait — NO. Verify first: re-read recon. Existing row: lkpm_client_config has
   client_id=1 (integer, no FK). The LKPM system treats client_id as an
   opaque integer — we use company_id here because the Q1 2026 LKPM client PDF
   list is all PMAs (companies), not individual clients.

4. DRY-RUN by default. Pass --commit to actually write.

Usage:
    cd apps/backend-rag
    source .venv/bin/activate
    DATABASE_URL=... PYTHONPATH=. python scripts/import_lkpm_q1_2026.py --dry-run
    DATABASE_URL=... PYTHONPATH=. python scripts/import_lkpm_q1_2026.py --commit

Non-derivable knowledge:
- Row #56 in the Q1 2026 LKPM client PDF has a typo in the company name; the
  real DB record uses the corrected spelling (id=2624). Confirmed by the user.
- Row #28 in the Q1 2026 LKPM client PDF is also a spelling typo; the DB
  record uses the corrected spelling (id=2477). Not a company mismatch.
- 5 PMAs had no match in DB and no Profil Perseroan available on 2026-04-07.
  These are created minimal here (name + type='PT PMA' only). Fully populating
  them is a separate task.
"""

import argparse
import asyncio
import json
import logging
import os
import sys
from pathlib import Path

import asyncpg

logger = logging.getLogger(__name__)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)

# Untracked, gitignored (matches `*credentials*.json` in .gitignore) local
# file — never committed. Populate it as:
#   {"<pdf_row>": ["<oss_username>", "<oss_password>"], ...}
# using the ROTATED credentials (the 2026-04-07 set is burned — public repo).
OSS_CREDENTIALS_FILE = Path(__file__).with_name(".lkpm_credentials.json")

# Untracked, gitignored client rows from the Q1 2026 LKPM client PDF.
# Never committed — see _load_pma_rows() below.
PMA_ROWS_FILE = Path(__file__).with_name(".lkpm_q1_2026_rows.json")
PMA_ROWS_ENV_VAR = "LKPM_Q1_2026_ROWS_FILE"


def _load_oss_credentials() -> dict[int, tuple[str, str]]:
    """Load {pdf_row: (oss_username, oss_password)} from the local secret file.

    Fails closed: no embedded fallback, no default credentials. Rows absent
    from the file (or the whole file absent) get (None, None) — same
    behavior as the 2 originally-credential-less rows (#58, #59).
    """
    if not OSS_CREDENTIALS_FILE.exists():
        raise SystemExit(
            f"OSS credential file not found: {OSS_CREDENTIALS_FILE}\n"
            "This script no longer stores OSS credentials inline (incident "
            "fix, 2026-09-27 — the old table was public on origin/main since "
            "2026-04-07; it must be rotated by the owner (pending), exposure "
            "window 2026-04-07 -> this removal). Create the file as JSON: "
            '{"<pdf_row>": ["<oss_username>", "<oss_password>"]} with the '
            "current rotated credentials, then re-run.",
        )
    raw = json.loads(OSS_CREDENTIALS_FILE.read_text())
    return {int(k): (v[0], v[1]) for k, v in raw.items()}


def _resolve_pma_rows_file(cli_path: Path | None = None) -> Path:
    """Resolve rows path: --rows-file, else LKPM_Q1_2026_ROWS_FILE, else sibling file."""
    if cli_path is not None:
        return cli_path
    env_path = os.environ.get(PMA_ROWS_ENV_VAR)
    if env_path:
        return Path(env_path)
    return PMA_ROWS_FILE


def _load_pma_rows(path: Path) -> list[tuple[int, str, int | None]]:
    """Load (pdf_row, pdf_name, company_id_or_None) rows from the private JSON file.

    Expected shape:
        {"source": "...", "rows": [{"pdf_row": int, "pdf_name": str, "company_id": int | null}, ...]}
    Fails closed with SystemExit if the file is missing, is not valid JSON,
    does not match that exact shape, or has duplicate pdf_row values.
    """
    if not path.is_file():
        raise SystemExit(
            f"LKPM Q1 2026 client rows file not found: {path}\n"
            f"Pass --rows-file, set {PMA_ROWS_ENV_VAR}, or create {PMA_ROWS_FILE} "
            'as JSON: {"source": "...", "rows": [{"pdf_row": 1, "pdf_name": "PT ...", '
            '"company_id": 123}]} ("company_id" may be null).',
        )
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SystemExit(f"Malformed LKPM Q1 2026 client rows file {path}: {exc}") from exc

    if not isinstance(raw, dict) or set(raw) != {"source", "rows"}:
        raise SystemExit(
            f"Malformed LKPM Q1 2026 client rows file {path}: expected a JSON object "
            'with exactly the keys "source" and "rows".',
        )
    if not isinstance(raw["source"], str) or not isinstance(raw["rows"], list):
        raise SystemExit(
            f"Malformed LKPM Q1 2026 client rows file {path}: "
            '"source" must be a string and "rows" must be a list.',
        )

    pma_rows: list[tuple[int, str, int | None]] = []
    seen: set[int] = set()
    for index, item in enumerate(raw["rows"]):
        if not isinstance(item, dict) or set(item) != {"pdf_row", "pdf_name", "company_id"}:
            raise SystemExit(
                f"Malformed LKPM Q1 2026 client rows file {path}: row {index} must be "
                'an object with exactly the keys "pdf_row", "pdf_name", "company_id".',
            )
        pdf_row = item["pdf_row"]
        pdf_name = item["pdf_name"]
        company_id = item["company_id"]
        if type(pdf_row) is not int or pdf_row < 1:
            raise SystemExit(
                f"Malformed LKPM Q1 2026 client rows file {path}: "
                f"row {index} pdf_row must be a positive integer, got {pdf_row!r}.",
            )
        if pdf_row in seen:
            raise SystemExit(
                f"Malformed LKPM Q1 2026 client rows file {path}: duplicate pdf_row {pdf_row}.",
            )
        if not isinstance(pdf_name, str) or not pdf_name.strip():
            raise SystemExit(
                f"Malformed LKPM Q1 2026 client rows file {path}: "
                f"row {index} pdf_name must be a non-empty string.",
            )
        if company_id is not None and type(company_id) is not int:
            raise SystemExit(
                f"Malformed LKPM Q1 2026 client rows file {path}: "
                f"row {index} (pdf_row {pdf_row}) company_id must be an integer or null, "
                f"got {company_id!r}.",
            )
        seen.add(pdf_row)
        pma_rows.append((pdf_row, pdf_name, company_id))
    return pma_rows


MARKER_CREATED_BY = "lkpm_q1_2026_minimal_import"
MARKER_UPDATED_BY = "lkpm_q1_2026_import"


async def create_minimal_company(conn: asyncpg.Connection, name: str) -> int:
    """Create a minimal PT PMA row for an unresolved PMA."""
    cid = await conn.fetchval(
        """
        INSERT INTO companies (
            company_name, company_type, status,
            created_at, created_by, updated_at, updated_by
        ) VALUES (
            $1, 'PT PMA', 'active',
            NOW(), $2, NOW(), $2
        )
        RETURNING id
        """,
        name,
        MARKER_CREATED_BY,
    )
    logger.info(f"  + MINIMAL company created: id={cid}  {name}")
    return cid


async def upsert_lkpm_config(
    conn: asyncpg.Connection,
    client_id: int,
    company_name: str,
    oss_username: str | None,
    oss_password: str | None,
) -> tuple[str, int]:
    """
    Upsert into lkpm_client_config. Returns ('inserted'|'updated', id).
    UNIQUE constraint: uq_lkpm_client on (client_id).
    """
    existing = await conn.fetchrow(
        "SELECT id FROM lkpm_client_config WHERE client_id = $1",
        client_id,
    )
    if existing:
        # UPDATE only OSS credentials + touch updated_at (don't overwrite plan fields)
        if oss_username is not None or oss_password is not None:
            await conn.execute(
                """
                UPDATE lkpm_client_config SET
                    oss_username = COALESCE($2, oss_username),
                    oss_password = COALESCE($3, oss_password),
                    oss_creds_updated_at = NOW(),
                    oss_creds_updated_by = $4,
                    updated_at = NOW()
                WHERE id = $1
                """,
                existing["id"],
                oss_username,
                oss_password,
                MARKER_UPDATED_BY,
            )
        return "updated", existing["id"]
    new_id = await conn.fetchval(
        """
        INSERT INTO lkpm_client_config (
            client_id, company_name,
            oss_username, oss_password,
            oss_creds_updated_at, oss_creds_updated_by,
            created_at, updated_at
        ) VALUES (
            $1, $2,
            $3, $4,
            NOW(), $5,
            NOW(), NOW()
        )
        RETURNING id
        """,
        client_id,
        company_name,
        oss_username,
        oss_password,
        MARKER_UPDATED_BY,
    )
    return "inserted", new_id


async def upsert_lkpm_report(
    conn: asyncpg.Connection,
    client_id: int,
    quarter: str = "Q1",
    year: int = 2026,
) -> tuple[str, int]:
    """
    Upsert a draft LKPM report for Q1 2026.
    UNIQUE: uq_lkpm_report on (client_id, quarter, year).
    """
    existing = await conn.fetchrow(
        """
        SELECT id FROM lkpm_reports
        WHERE client_id = $1 AND quarter = $2 AND year = $3
        """,
        client_id,
        quarter,
        year,
    )
    if existing:
        return "exists", existing["id"]
    new_id = await conn.fetchval(
        """
        INSERT INTO lkpm_reports (
            client_id, quarter, year, status,
            created_at, updated_at
        ) VALUES (
            $1, $2, $3, 'draft',
            NOW(), NOW()
        )
        RETURNING id
        """,
        client_id,
        quarter,
        year,
    )
    return "inserted", new_id


async def _process_rows(
    conn: asyncpg.Connection,
    stats: dict[str, int],
    oss_credentials: dict[int, tuple[str, str]],
    pma_rows: list[tuple[int, str, int | None]],
) -> None:
    """Core loop: process all rows from the Q1 2026 LKPM client PDF. Caller owns the transaction."""
    for pdf_row, pdf_name, cid in pma_rows:
        oss_user, oss_pass = oss_credentials.get(pdf_row, (None, None))
        try:
            # Resolve company
            if cid is None:
                cid = await create_minimal_company(conn, pdf_name)
                stats["companies_minimal_created"] += 1
            else:
                real_name = await conn.fetchval(
                    "SELECT company_name FROM companies WHERE id = $1",
                    cid,
                )
                if not real_name:
                    logger.error(
                        f"  ✗ row {pdf_row}: company_id={cid} NOT FOUND in DB — skip",
                    )
                    stats["errors"] += 1
                    continue

            cfg_action, _ = await upsert_lkpm_config(
                conn,
                cid,
                pdf_name,
                oss_user,
                oss_pass,
            )
            stats[f"lkpm_config_{cfg_action}"] += 1

            rep_action, _ = await upsert_lkpm_report(conn, cid, "Q1", 2026)
            stats[f"lkpm_reports_{rep_action}"] += 1

            oss_marker = ""
            if oss_user and oss_pass:
                oss_marker = "  OSS=set"  # presence only — never the value (R4 cure, 2026-09-27)
            logger.info(
                f"  {pdf_row:2d} ✓ company={cid:>5}  cfg={cfg_action}  rep={rep_action}  {pdf_name}{oss_marker}",
            )
        except Exception as e:
            logger.error(f"  ✗ row {pdf_row}: {pdf_name} — {e}")
            stats["errors"] += 1


async def main(dry_run: bool, rows_file: Path | None = None) -> int:
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        logger.error("DATABASE_URL not set")
        return 2

    pma_rows = _load_pma_rows(_resolve_pma_rows_file(rows_file))
    oss_credentials = _load_oss_credentials()

    logger.info("=" * 70)
    logger.info(f"LKPM Q1 2026 import (dry_run={dry_run})")
    logger.info("=" * 70)
    logger.info(f"Total PDF rows: {len(pma_rows)}")

    stats = {
        "companies_minimal_created": 0,
        "lkpm_config_inserted": 0,
        "lkpm_config_updated": 0,
        "lkpm_reports_inserted": 0,
        "lkpm_reports_exists": 0,
        "errors": 0,
    }

    conn = await asyncpg.connect(dsn, timeout=15)
    try:
        if dry_run:
            # Run inside transaction, then force rollback.
            try:
                async with conn.transaction():
                    await _process_rows(conn, stats, oss_credentials, pma_rows)
                    logger.info("\n⏪ DRY RUN — rolling back transaction (no changes saved)")
                    raise _DryRunRollback()
            except _DryRunRollback:
                pass  # expected
        else:
            async with conn.transaction():
                await _process_rows(conn, stats, oss_credentials, pma_rows)

        logger.info("\n" + "=" * 70)
        logger.info("STATS")
        logger.info("=" * 70)
        for k, v in stats.items():
            logger.info(f"  {k}: {v}")

        if not dry_run:
            logger.info("\n" + "=" * 70)
            logger.info("POST-COMMIT VERIFICATION")
            logger.info("=" * 70)
            total_cfg = await conn.fetchval(
                "SELECT count(*) FROM lkpm_client_config WHERE oss_creds_updated_by = $1",
                MARKER_UPDATED_BY,
            )
            total_rep = await conn.fetchval(
                "SELECT count(*) FROM lkpm_reports WHERE quarter = 'Q1' AND year = 2026",
            )
            total_min_co = await conn.fetchval(
                "SELECT count(*) FROM companies WHERE created_by = $1",
                MARKER_CREATED_BY,
            )
            logger.info(f"  lkpm_client_config rows touched this import: {total_cfg}")
            logger.info(f"  lkpm_reports Q1 2026 total: {total_rep}")
            logger.info(f"  minimal companies created: {total_min_co}")
    finally:
        await conn.close()

    total_ok = stats["lkpm_reports_inserted"] + stats["lkpm_reports_exists"]
    logger.info(
        f"\n{'DRY-RUN' if dry_run else 'COMMIT'} complete: {total_ok}/{len(pma_rows)} rows processed",
    )
    return 0 if stats["errors"] == 0 else 1


class _DryRunRollback(Exception):
    """Sentinel to abort dry-run transaction cleanly."""


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Import 59 LKPM Q1 2026 rows")
    parser.add_argument(
        "--commit",
        action="store_true",
        help="Actually write to DB. Default is dry-run.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Rollback after pretending to write (default).",
    )
    parser.add_argument(
        "--rows-file",
        type=Path,
        default=None,
        help=(
            "Private JSON rows file from the Q1 2026 LKPM client PDF "
            f"(default: ${PMA_ROWS_ENV_VAR} or {PMA_ROWS_FILE})."
        ),
    )
    return parser.parse_args(argv)


if __name__ == "__main__":
    args = _parse_args()
    dry = not args.commit
    sys.exit(asyncio.run(main(dry_run=dry, rows_file=args.rows_file)))
