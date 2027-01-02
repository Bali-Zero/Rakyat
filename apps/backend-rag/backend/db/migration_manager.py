"""
NUZANTARA PRIME - Migration Manager
Centralized migration management system
"""

import asyncio
import hashlib
import logging
import re
import ssl
from collections.abc import Awaitable, Callable
from functools import partial
from pathlib import Path
from time import monotonic
from urllib.parse import parse_qs, urlparse

import asyncpg

from backend.db.migration_base import (
    ROLLBACK_MARKER_RE,
    BaseMigration,
    MigrationError,
    assume_runtime_role,
    extract_dependencies,
    migration_dsn_is_dedicated,
    resolve_migration_dsn,
    run_with_lock_retry,
    split_migration_sql,
)

logger = logging.getLogger(__name__)

# Re-export for backwards compatibility with existing tests/callers.
# `__all__` advertises the re-export so static analyzers don't flag it
# as dead code (CodeQL: py/unused-global-variable).
_ROLLBACK_MARKER_RE = ROLLBACK_MARKER_RE
__all__ = [
    "_ROLLBACK_MARKER_RE",
    "MigrationManager",
    "_assert_unique_migration_numbers",
    "_extract_rollback_sql",
]


def _assert_unique_migration_numbers(sql_files: list[Path]) -> None:
    """Raise MigrationError if any two paths in `sql_files` share a numeric
    prefix (e.g. `129_a.sql` + `129_b.sql`).

    Pulled out of `MigrationManager.discover_migrations` so unit tests can
    exercise the rule without instantiating the manager (which requires
    DATABASE_URL). Files that don't start with `NNN_` are ignored — the
    parser falls back to logging a warning later.
    """
    seen: dict[int, str] = {}
    duplicates: dict[int, list[str]] = {}
    for sql_file in sql_files:
        try:
            num = int(sql_file.stem.split("_")[0])
        except (ValueError, IndexError):
            continue
        if num in seen:
            duplicates.setdefault(num, [seen[num]]).append(sql_file.name)
        else:
            seen[num] = sql_file.name
    if duplicates:
        details = ", ".join(
            f"{num}: [{', '.join(files)}]" for num, files in sorted(duplicates.items())
        )
        raise MigrationError(
            "Duplicate migration numbers in migrations_v2/: "
            f"{details}. Two files cannot share a prefix — the runner "
            "applies one and silently skips the other. Resolution: "
            "rename the not-yet-applied file to the next free number. "
            "See cicatrix STRUCTURAL 2026-04-29 P0-7."
        )


def _extract_rollback_sql(sql_text: str) -> str | None:
    """Extract the rollback SQL block from a migration file.

    Thin wrapper over `migration_base.split_migration_sql` that returns only
    the rollback portion (None if the marker is absent).
    """
    _, rollback = split_migration_sql(sql_text)
    return rollback


def _dsn_has_sslmode(url: str) -> bool:
    """True when `url`'s query string carries an explicit `sslmode`."""
    try:
        return "sslmode" in parse_qs(urlparse(url).query)
    except ValueError:
        return False


class MigrationManager:
    """
    Centralized migration manager.

    Provides:
    - List all migrations (applied and pending)
    - Apply migrations in order
    - Check migration status
    - Rollback migrations
    - Connection pooling for performance
    """

    def __init__(self, database_url: str | None = None, *, dedicated: bool | None = None) -> None:
        """
        Initialize migration manager.

        Args:
            database_url: Database URL (defaults to `resolve_migration_dsn()`:
                MIGRATION_DATABASE_URL, else DATABASE_URL)
            dedicated: force the mode instead of classifying `database_url`.
                An ALTERNATE dedicated DSN is not recognisable from the string
                and must declare itself here; an explicit legacy URL needs
                nothing, because it classifies as legacy on its own.
        """
        # Option D (RULED 2026-09-11): `MIGRATION_DATABASE_URL` wins over
        # `DATABASE_URL` for the RUNNER only; see `resolve_migration_dsn`.
        #
        # URL and MODE are FROZEN TOGETHER, here, once. Everything downstream
        # -- the pool's `setup` hook, `apply_migration`, the connect-failure
        # diagnostic -- reads these two attributes and never re-asks
        # `settings`. A manager can therefore not be built against one DSN and
        # then run under another's mode because something mutated the settings
        # object in between; and the diagnostic cannot name a source that is
        # not the one it dialled.
        self.database_url = database_url or resolve_migration_dsn()
        self._dedicated = (
            migration_dsn_is_dedicated(self.database_url) if dedicated is None else dedicated
        )
        if not self.database_url:
            raise MigrationError("DATABASE_URL not configured")
        self.pool: asyncpg.Pool | None = None

    # Transport-level failures while the pool is being created. Each of these
    # means "the socket died before Postgres said anything", which is what a
    # cold release_command machine sees when the private network resets the
    # TLS handshake. Postgres-level refusals (bad password, no such database,
    # role missing) are NOT in this set and still fail on the first attempt.
    CONNECT_RETRY_EXCEPTIONS: tuple[type[BaseException], ...] = (
        ConnectionError,  # ConnectionResetError, ConnectionRefusedError, ...
        OSError,
        asyncio.TimeoutError,
        asyncpg.exceptions.InterfaceError,
        asyncpg.exceptions.TargetServerAttributeNotMatched,
    )
    # Leave 30 seconds of the 300-second release window for reporting a failed dial.
    CONNECT_BUDGET_SECONDS = 270.0
    CONNECT_TIMEOUT_SECONDS = 60.0
    CONNECT_ATTEMPTS = 5
    CONNECT_BACKOFF_BASE_SECONDS = 2.0

    async def connect(self) -> None:
        """
        Create connection pool, retrying transport-level failures.

        Should be called before using the manager.

        Born 2026-09-10 19:13Z-19:57Z: four consecutive Fly release_commands
        died in this call with ``ConnectionResetError`` inside asyncpg's TLS
        ``start_tls`` (plus ``TargetServerAttributeNotMatched`` from its
        multi-host fallback) while the Postgres cluster reported 3/3 checks
        passing and ~36/300 connections. A single bare ``create_pool`` turned
        every such reset into a hard deploy failure; this is the bounded
        retry that was missing (superscar #8, network flap).
        """
        if self.pool is None:
            self.pool = await self._create_pool()
            logger.info("Migration manager connection pool created")

    async def _create_pool(self) -> asyncpg.Pool:
        """Create the asyncpg pool, retrying transport-level failures, or
        raise a `MigrationError` that names which DSN source was used and
        hints at `sslmode` when relevant.

        2026-09-10 incident: four consecutive Fly release_command failures
        surfaced only a bare `ConnectionResetError` from inside asyncpg's TLS
        handshake, with no hint which DSN was even in play. Name the source
        (already known, not re-derived from env) and the exception, so the
        next operator does not lose an hour reading a stack trace. Only
        transport-level failures (`CONNECT_RETRY_EXCEPTIONS`) are retried
        with bounded backoff; Postgres-level refusals (bad password, no such
        database, role missing) still fail on the first attempt.
        """
        deadline = monotonic() + self.CONNECT_BUDGET_SECONDS
        last_error: BaseException | None = None
        for attempt in range(1, self.CONNECT_ATTEMPTS + 1):
            # A delayed wake-up can exhaust the budget even after a short backoff.
            remaining = deadline - monotonic()
            if remaining <= 0:
                if last_error is None:
                    last_error = TimeoutError("Connection budget exhausted")
                break
            timeout = min(self.CONNECT_TIMEOUT_SECONDS, remaining)
            try:
                # Bound the whole pool setup as well as asyncpg's individual dial.
                async with asyncio.timeout(timeout):
                    return await asyncpg.create_pool(
                        self.database_url,
                        min_size=1,
                        max_size=5,
                        timeout=timeout,
                        command_timeout=60,
                        # Every ACQUIRE assumes the runtime role (not just connection
                        # creation): the ledger tables (`_ensure_migration_log`) and the
                        # advisory lock go through this pool, and a `CREATE TABLE IF NOT
                        # EXISTS` here must not mint a migrator-owned table. What the
                        # hook heals is an explicit `RESET ROLE` by a borrower -- NOT
                        # asyncpg's release-time `RESET ALL`, which PRESERVES the role
                        # (PG 17.10, measured 2026-09-11; `DISCARD ALL` would reset it).
                        # The hook is idempotent either way. Mode travels with the URL
                        # frozen in `__init__`, never re-read from `settings` here.
                        setup=partial(assume_runtime_role, dedicated=self._dedicated),
                    )
            except self.CONNECT_RETRY_EXCEPTIONS as exc:
                last_error = exc
                if attempt == self.CONNECT_ATTEMPTS:
                    break
                delay = self.CONNECT_BACKOFF_BASE_SECONDS * (2 ** (attempt - 1))
                if delay + self.CONNECT_TIMEOUT_SECONDS > deadline - monotonic():
                    break
                logger.warning(
                    "Migration manager connect attempt %d/%d failed (%s); retrying in %.0fs",
                    attempt,
                    self.CONNECT_ATTEMPTS,
                    type(exc).__name__,
                    delay,
                )
                await asyncio.sleep(delay)
            except Exception as exc:
                last_error = exc
                break

        assert last_error is not None
        # The frozen mode, not the ambient setting: the message must name the
        # DSN this manager actually dialled (2026-09-10 incident: the bare
        # ConnectionResetError never said which source was in play).
        source = "MIGRATION_DATABASE_URL" if self._dedicated else "DATABASE_URL"
        safe_url = self._sanitize_db_url(self.database_url)
        message = (
            f"Migration runner cannot connect via {source} ({safe_url}): "
            f"{type(last_error).__name__}: {last_error}"
        )
        if isinstance(
            last_error, (ConnectionResetError, OSError, ssl.SSLError)
        ) and not _dsn_has_sslmode(self.database_url):
            message += (
                "\nhint: DATABASE_URL uses sslmode=disable; add "
                "?sslmode=disable to this DSN if the server does not speak TLS"
            )
        raise MigrationError(message) from last_error

    async def close(self) -> None:
        """Close connection pool"""
        if self.pool:
            await self.pool.close()
            self.pool = None
            logger.info("Migration manager connection pool closed")

    async def __aenter__(self):
        """Async context manager entry"""
        await self.connect()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit"""
        await self.close()

    def _sanitize_db_url(self, url: str) -> str:
        """Sanitize database URL for logging"""
        parsed = urlparse(url)
        if parsed.password:
            safe_url = f"{parsed.scheme}://{parsed.username}:***@{parsed.hostname}"
            if parsed.port:
                safe_url += f":{parsed.port}"
            safe_url += parsed.path
            return safe_url
        return url

    async def _ensure_migration_log(self, conn: asyncpg.Connection) -> None:
        """Ensure _schema_versions table exists"""
        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS _schema_versions (
                id SERIAL PRIMARY KEY,
                migration_name VARCHAR(255) UNIQUE NOT NULL,
                migration_number INTEGER NOT NULL,
                executed_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
                checksum VARCHAR(64) NOT NULL,
                description TEXT,
                execution_time_ms INTEGER,
                rollback_sql TEXT,
                applied_by VARCHAR(255) DEFAULT 'system'
            );
        """,
        )

    async def get_applied_migrations(self) -> list[dict]:
        """
        Get list of all applied migrations.

        Returns:
            List of migration dictionaries with keys:
            - migration_name
            - migration_number
            - executed_at
            - description
            - checksum (historical placeholders remain unchanged)
        """
        if not self.pool:
            await self.connect()

        async with self.pool.acquire() as conn:
            await self._ensure_migration_log(conn)
            rows = await conn.fetch(
                """
                SELECT migration_name, migration_number, executed_at, description, checksum
                FROM _schema_versions
                ORDER BY migration_number
            """,
            )
            return [
                {
                    "migration_name": row["migration_name"],
                    "migration_number": row["migration_number"],
                    "executed_at": row["executed_at"],
                    "description": row["description"],
                    "checksum": row.get("checksum"),
                }
                for row in rows
            ]

    @staticmethod
    def _applied_checksum_findings(
        discovered: list[dict], applied: list[dict]
    ) -> tuple[list[int], list[int]]:
        """Compare full-file digests without rebasing either migration ledger.

        The execution ledger remains authoritative for applied numbers. A row
        without an on-disk file is still ledger-only, and legacy placeholders
        (including fake-applied baseline 001) are not integrity evidence. Only
        actual SHA-256 values can be compared. This matches BaseMigration's
        UTF-8 text checksum, including the rollback section and newline decoding.
        """
        # schema_audit imports this manager. Import its existing pure policy
        # only when the fully initialized manager validates an execution.
        # Never copy/extend the baseline or downgrade an unknown mismatch.
        from backend.db.schema_audit import _checksum_severity, _enforcement_armed

        _enforcement_armed()  # Reject a typo even when no checksum differs.
        by_number = {item["number"]: item for item in discovered}
        mismatches = []
        legacy_warnings = []
        for row in applied:
            number = row["migration_number"]
            info = by_number.get(number)
            checksum = row.get("checksum")
            if info is None or not isinstance(checksum, str):
                continue
            if re.fullmatch(r"[0-9a-fA-F]{64}", checksum) is None:
                continue
            try:
                sql = info["path"].read_text(encoding="utf-8")
            except (OSError, UnicodeError) as exc:
                raise MigrationError("Failed to read SQL file for checksum validation") from exc
            recomputed = hashlib.sha256(sql.encode("utf-8")).hexdigest()
            if recomputed != checksum.lower():
                # The exact stored ledger name/value and recomputed full-file
                # digest are the SSOT's keys. No additional normalization.
                severity = _checksum_severity(
                    number, row.get("migration_name"), checksum, recomputed
                )
                if severity == "warning":
                    legacy_warnings.append(number)
                else:
                    mismatches.append(number)
        return sorted(set(mismatches)), sorted(set(legacy_warnings))

    async def is_applied(self, migration_name: str) -> bool:
        """
        Check if a migration has been applied.

        Args:
            migration_name: Migration filename (without .py) to check

        Returns:
            True if migration is applied, False otherwise
        """
        if not self.pool:
            await self.connect()

        async with self.pool.acquire() as conn:
            await self._ensure_migration_log(conn)
            result = await conn.fetchval(
                """
                SELECT EXISTS(
                    SELECT 1 FROM _schema_versions
                    WHERE migration_name = $1
                )
            """,
                migration_name,
            )
            return bool(result)

    async def rollback_migration(self, migration_name: str) -> bool:
        """
        Rollback a specific migration.

        Clears the migration from BOTH ledgers. Until 2026-09-01 it cleared only
        `_schema_versions`, and the consequence was not merely untidy — it made
        the rollback silently ineffective AND self-concealing:

          1. `BaseMigration._is_applied` reads `schema_migrations`, by NAME
             (migration_base.py). With that row still present, the next
             `apply-all` takes the "already applied" early-return branch, so the
             forward SQL NEVER re-runs — whatever the rollback tore down stays
             torn down.
          2. That same branch calls `_log_migration`, which re-INSERTs the
             missing `_schema_versions` row. So the two ledgers re-converge and
             `schema_audit`'s `tracking_divergence_canonical_only` check goes
             green again — the one signal that could have reported the problem
             is erased by the very run that should have fixed it.

        Migrations 277 and 278 already carry a hand-written
        `DELETE FROM schema_migrations` inside their own rollback SQL, added
        2026-08-21 after a refuter found this by reading `_is_applied`. Those
        stay: a second DELETE here matches zero rows and is harmless, and the
        per-migration line documents the defect at the place someone will read
        it. What was missing is the GENERIC fix, so migration 279 onwards does
        not each have to remember.

        Both DELETEs run inside the transaction that executes the rollback SQL,
        so a failure leaves both ledgers untouched rather than half-cleared.

        Args:
            migration_name: Name of migration to rollback

        Returns:
            True if rollback successful, False otherwise
        """
        if not self.pool:
            await self.connect()

        async with self.pool.acquire() as conn:
            await self._ensure_migration_log(conn)

            # Get rollback SQL
            row = await conn.fetchrow(
                """
                SELECT rollback_sql
                FROM _schema_versions
                WHERE migration_name = $1
            """,
                migration_name,
            )

            if not row or not row["rollback_sql"]:
                logger.warning("No rollback SQL for %s", migration_name)
                return False

            async def _attempt() -> bool:
                # Execute rollback
                await conn.execute(row["rollback_sql"])

                # Remove from BOTH ledgers. `_schema_versions` is what
                # `get_applied_migrations` reads when computing pending work;
                # `schema_migrations` is what `BaseMigration._is_applied` reads
                # when deciding to skip. Clearing only the first re-queues the
                # migration and then has it skipped — see the docstring.
                await conn.execute(
                    """
                    DELETE FROM _schema_versions
                    WHERE migration_name = $1
                """,
                    migration_name,
                )
                await conn.execute(
                    """
                    DELETE FROM schema_migrations
                    WHERE migration_name = $1
                """,
                    migration_name,
                )
                return True

            # Same lock-timeout-retry primitive as BaseMigration.apply(): a
            # rollback's DDL is exposed to the identical nightly pg_dump /
            # long-reader lock contention.
            await run_with_lock_retry(conn, migration_name, _attempt)

        logger.info("✅ Rolled back migration: %s", migration_name)
        return True

    async def discover_migrations(self) -> list[dict]:
        """
        Discover all migration files in migrations directory.

        Returns:
            Migration metadata dictionaries consumed by the apply methods.
        """
        # SWITCH TO V2 DIRECTORY
        migrations_dir = Path(__file__).parent / "migrations_v2"
        # Create directory if it doesn't exist (first run)
        migrations_dir.mkdir(exist_ok=True)

        sql_files = sorted(migrations_dir.glob("*.sql"))

        # P0-7 (zero-crash audit 2026-04-29): reject duplicate migration
        # numbers. Two files sharing the same prefix make
        # `discover_migrations` order undefined — the runner applies one
        # alphabetically and silently skips the other on the next deploy.
        # See cicatrix STRUCTURAL 2026-04-29 P0-7 (PRs #254 + #258).
        _assert_unique_migration_numbers(sql_files)

        migrations = []
        for sql_file in sql_files:
            # Extract migration number from filename (e.g., "001_baseline_v2.sql" -> 1)
            try:
                migration_number = int(sql_file.stem.split("_")[0])
            except (ValueError, IndexError):
                logger.warning(f"Could not parse migration number from {sql_file.name}, skipping")
                continue

            try:
                sql_text = sql_file.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                # A present but unreadable file is not a ledger-only migration.
                # Skipping it would hide applied-file corruption from checksum
                # admission and could allow pending SQL to execute afterwards.
                raise MigrationError(
                    f"Failed to read SQL file for migration {migration_number}"
                ) from exc

            migrations.append(
                {
                    "number": migration_number,
                    "file": sql_file.name,
                    "path": sql_file,
                    "rollback_sql": _extract_rollback_sql(sql_text),
                    "dependencies": extract_dependencies(sql_text),
                }
            )

        return migrations

    async def apply_migration(self, migration: BaseMigration) -> bool:
        """
        Apply a single migration.

        Args:
            migration: BaseMigration instance to apply

        Returns:
            True if successful, False otherwise

        Raises:
            MigrationError: If migration fails
        """
        return await migration.apply(database_url=self.database_url, dedicated=self._dedicated)

    # Process-wide advisory lock id used to serialise concurrent migration
    # runs. `pg_advisory_lock` / `pg_advisory_unlock` are *session-scoped* —
    # a lock acquired on connection A must be released on the same
    # connection A. Releasing on a different connection silently no-ops
    # (the function returns false / NULL) and the original session keeps
    # the lock until it terminates.
    _APPLY_ALL_LOCK_ID = 73491

    async def _run_under_apply_lock(
        self,
        body: Callable[[], Awaitable[dict]],
        *,
        busy_result: dict,
    ) -> dict:
        """Run `body` while holding the process-wide migration advisory lock.

        The ONE serialisation primitive for every path that applies SQL:
        `apply_all_pending` and `apply_single` both go through here, so a
        single-migration invocation can never interleave with an `apply-all`
        running from another process (the Fly `release_command`, CI, or a
        second operator shell).

        `busy_result` is returned, untouched, when another session already
        holds the lock. Each caller supplies a refusal result. The three
        historical list keys remain, with an additive refusal code so a
        blocked run cannot be mistaken for successful schema readiness.
        """
        if not self.pool:
            await self.connect()

        # Hold a single dedicated connection for the entire run so the
        # session-scoped `pg_advisory_lock` is acquired and released on the
        # *same* session. Anything else (including individual migration
        # `apply()` calls) keeps using fresh connections from the pool —
        # they don't need to share this session because the lock only
        # serialises the orchestrator, not the SQL it dispatches.
        #
        # We deliberately do NOT use `pg_advisory_xact_lock`: that variant
        # auto-releases on transaction commit, but `apply_all_pending`
        # spans many independent migrations (each with its own commit), so
        # an xact-scoped lock would be released after the first migration
        # and concurrent runners could interleave from migration #2 onward.
        async with self.pool.acquire() as lock_conn:
            try:
                locked = await lock_conn.fetchval(
                    "SELECT pg_try_advisory_lock($1)",
                    self._APPLY_ALL_LOCK_ID,
                )
            except Exception as exc:
                logger.error("Failed to acquire migration advisory lock: %s", exc)
                raise

            if not locked:
                logger.warning("Another migration process is running, skipping")
                return busy_result

            try:
                return await body()
            finally:
                # Same session — guaranteed to release the lock when the
                # explicit call succeeds. If it fails, do not return a
                # potentially lock-bearing session to the pool: terminating
                # that connection makes PostgreSQL release all session locks.
                try:
                    await lock_conn.execute(
                        "SELECT pg_advisory_unlock($1)",
                        self._APPLY_ALL_LOCK_ID,
                    )
                except Exception as exc:
                    lock_conn.terminate()
                    logger.warning(
                        "Advisory lock release raised %s; terminated the lock session",
                        type(exc).__name__,
                    )

    async def apply_all_pending(self, dry_run: bool = False) -> dict:
        """
        Apply all pending migrations in order.

        Args:
            dry_run: If True, only show what would be applied without executing

        Returns:
            Dictionary with:
            - applied: List of applied migration numbers
            - skipped: List of skipped migration numbers
            - failed: List of failed migration numbers with errors
            - refused: checksum_mismatch (before pending SQL, including dry-run),
              or when another session holds the advisory lock:
              `{"code": "lock_busy"}`. Additive (Kimi round 3, F1): before
              this key existed a lock-busy run was indistinguishable from
              "nothing pending", so the Fly release_command exited 0 with
              pending migrations unapplied. Consumers that read the three
              list keys are unaffected; a consumer comparing the whole dict
              by equality must include the new key.
        """
        return await self._run_under_apply_lock(
            partial(self._apply_all_pending_locked, dry_run),
            busy_result={
                "applied": [],
                "skipped": [],
                "failed": [],
                "refused": {"code": "lock_busy"},
            },
        )

    async def _apply_all_pending_locked(self, dry_run: bool = False) -> dict:
        """Internal: apply pending migrations while holding advisory lock."""
        discovered = await self.discover_migrations()
        applied_migrations = await self.get_applied_migrations()
        mismatches, legacy_warnings = self._applied_checksum_findings(
            discovered, applied_migrations
        )
        warning_result = {"legacy_checksum_warnings": legacy_warnings} if legacy_warnings else {}
        if mismatches:
            return {
                "applied": [],
                "skipped": [],
                "failed": [],
                "refused": {"code": "checksum_mismatch", "numbers": mismatches},
                **warning_result,
            }
        applied_numbers = {m["migration_number"] for m in applied_migrations}

        # Orphan tolerance: log applied migrations that no longer have files
        discovered_numbers = {m["number"] for m in discovered}
        orphan_numbers = applied_numbers - discovered_numbers
        if orphan_numbers:
            logger.warning(
                f"Orphan migrations in _schema_versions (files removed): {sorted(orphan_numbers)}. "
                "These are already applied and will be ignored."
            )

        pending = [m for m in discovered if m["number"] not in applied_numbers]

        if not pending:
            logger.info("No pending migrations")
            return {"applied": [], "skipped": [], "failed": [], **warning_result}

        logger.info(f"Found {len(pending)} pending migrations")

        if dry_run:
            logger.info("DRY RUN - Would apply:")
            for m in pending:
                logger.info(f"  - {m['number']:03d}: {m['file']}")
            return {"applied": [], "skipped": [], "failed": [], **warning_result}

        applied = []
        failed = []

        # CHECK FOR LEGACY DB STATE (FAKE APPLY STRATEGY)
        # If we have pending migration 001 AND the DB already has tables (e.g. users)
        # We skip the SQL execution of 001 but mark it as applied.
        is_migration_001_pending = any(m["number"] == 1 for m in pending)
        is_schema_empty = len(applied_numbers) == 0  # Based on _schema_versions table

        if is_migration_001_pending and is_schema_empty:
            # Check if real user tables exist (to distinguish from fresh DB)
            async with self.pool.acquire() as conn:
                tables_exist = await conn.fetchval(
                    """
                    SELECT EXISTS (
                        SELECT FROM information_schema.tables
                        WHERE table_schema = 'public'
                        AND table_name = 'clients'
                    );
                """,
                )

                if tables_exist:
                    logger.warning("🚀 DETECTED LEGACY DATABASE! FAKE-APPLYING BASELINE (001)...")

                    # Manually insert into _schema_versions
                    await conn.execute(
                        """
                        INSERT INTO _schema_versions (migration_name, migration_number, description, applied_by, checksum)
                        VALUES ($1, $2, $3, $4, $5)
                    """,
                        "001_baseline_v2.sql",
                        1,
                        "Baseline V2 (Fake Applied on Legacy DB)",
                        "system-auto",
                        "legacy_fake_checksum",
                    )

                    logger.info("✅ Baseline V2 marked as applied (SQL execution skipped).")

                    # Add to results and remove from pending list to execute
                    applied.append(1)
                    pending = [m for m in pending if m["number"] != 1]

        ordered_pending = sorted(pending, key=lambda x: x["number"])
        for index, migration_info in enumerate(ordered_pending):
            migration_number = migration_info["number"]
            sql_file = migration_info["file"]

            # Create migration instance (will be subclassed in actual migrations)
            # For now, we'll use BaseMigration directly
            migration = BaseMigration(
                migration_number=migration_number,
                sql_file=sql_file,
                description=f"Migration {migration_number}",
                dependencies=migration_info.get("dependencies"),
                rollback_sql=migration_info.get("rollback_sql"),
            )

            try:
                success = await self.apply_migration(migration)
                if success:
                    applied.append(migration_number)
                else:
                    failed.append({"number": migration_number, "error": "Migration returned False"})
            except Exception as e:
                logger.error("Failed to apply migration %s: %s", migration_number, e)
                failed.append({"number": migration_number, "error": str(e)})

            if failed:
                # Stop at the first failure: a later migration must never commit
                # after an earlier one failed (out-of-order ledger gap, and it
                # would run against a schema missing the failed one).
                not_attempted = [m["number"] for m in ordered_pending[index + 1 :]]
                logger.error(
                    "Migration %s failed; stopping. Not attempted: %s",
                    migration_number,
                    not_attempted,
                )
                break

        return {"applied": applied, "skipped": [], "failed": failed, **warning_result}

    # Result shape of `apply_single` / `_apply_single_locked`. `applied`,
    # `skipped` and `failed` mirror `apply_all_pending` so the CLI reports both
    # through one formatter; the three extra keys exist because a single
    # requested number can be REFUSED without anything failing, and a refusal
    # must travel as data (numbers only), never as exception text that a CLI
    # would then have to print.
    @staticmethod
    def _single_result() -> dict:
        return {
            "applied": [],
            "skipped": [],
            "failed": [],
            "refused": None,
            "would_apply": [],
            "file": None,
        }

    async def apply_single(self, migration_number: int, dry_run: bool = False) -> dict:
        """Apply exactly ONE migration by number, under the same advisory lock.

        Goes through the identical `discover_migrations` → `BaseMigration` →
        `apply_migration` path as `apply_all_pending`, so the rollback marker
        split, the full-file checksum, both-ledger bookkeeping and the
        lock-timeout retry all apply unchanged. What differs is the guard set,
        evaluated in this order:

          0. a changed digest classified as error by the existing audit policy →
             `refused: checksum_mismatch`, without rewriting either ledger;
             exact legacy warnings remain explicitly nonverified;
          1. already recorded in `_schema_versions` → `skipped` (idempotent;
             includes a ledger row whose file is no longer on disk);
          2. no file with that number on disk → `refused: unknown_number`;
          3. any LOWER-numbered migration still pending → `refused:
             earlier_pending` listing them. Files apply in number order and a
             later file may depend on an earlier one, so a single apply never
             jumps the queue — run `apply-all`, or apply the earlier numbers
             first, explicitly;
          4. `dry_run` → `would_apply` and nothing is executed;
          5. otherwise apply, recording `applied` or `failed` exactly as
             `apply_all_pending` would.

        Duplicate numbers on disk raise `MigrationError` from
        `discover_migrations` before anything runs (same as `apply-all`).

        Returns the `_single_result` shape; `refused["code"]` is one of
        `unknown_number`, `earlier_pending`, `lock_busy`, `checksum_mismatch`.
        """
        busy = self._single_result()
        busy["refused"] = {"code": "lock_busy", "number": migration_number}
        return await self._run_under_apply_lock(
            partial(self._apply_single_locked, migration_number, dry_run),
            busy_result=busy,
        )

    async def _apply_single_locked(self, migration_number: int, dry_run: bool) -> dict:
        """Internal: apply one migration while holding the advisory lock."""
        result = self._single_result()
        discovered = await self.discover_migrations()
        by_number = {m["number"]: m for m in discovered}
        applied_migrations = await self.get_applied_migrations()
        mismatches, legacy_warnings = self._applied_checksum_findings(
            discovered, applied_migrations
        )
        if legacy_warnings:
            result["legacy_checksum_warnings"] = legacy_warnings
        if mismatches:
            result["refused"] = {"code": "checksum_mismatch", "numbers": mismatches}
            return result
        applied_numbers = {m["migration_number"] for m in applied_migrations}

        info = by_number.get(migration_number)
        result["file"] = info["file"] if info else None

        if migration_number in applied_numbers:
            logger.info("Migration %s already applied; nothing to do", migration_number)
            result["skipped"].append(migration_number)
            return result

        if info is None:
            known = sorted(by_number)
            result["refused"] = {
                "code": "unknown_number",
                "number": migration_number,
                "known_count": len(known),
                "known_min": known[0] if known else None,
                "known_max": known[-1] if known else None,
            }
            return result

        earlier_pending = sorted(
            n for n in by_number if n < migration_number and n not in applied_numbers
        )
        if earlier_pending:
            result["refused"] = {
                "code": "earlier_pending",
                "number": migration_number,
                "earlier_pending": earlier_pending,
            }
            return result

        if dry_run:
            result["would_apply"].append(migration_number)
            return result

        try:
            # Constructed INSIDE the try, unlike the apply-all loop: a file
            # above 111 without a rollback marker raises ValueError from the
            # constructor, and for a single requested number that is this
            # number's failure to report, not a crash of the whole command.
            migration = BaseMigration(
                migration_number=migration_number,
                sql_file=info["file"],
                description=f"Migration {migration_number}",
                dependencies=info.get("dependencies"),
                rollback_sql=info.get("rollback_sql"),
            )
            success = await self.apply_migration(migration)
        except Exception as e:
            logger.error("Failed to apply migration %s: %s", migration_number, e)
            result["failed"].append({"number": migration_number, "error": str(e)})
            return result

        if success:
            result["applied"].append(migration_number)
        else:
            result["failed"].append(
                {"number": migration_number, "error": "Migration returned False"}
            )
        return result

    async def get_status(self) -> dict:
        """
        Get migration status summary.

        Returns:
            Dictionary with:
            - total: Total number of migrations discovered
            - applied: Number of applied migrations
            - pending: Number of pending migrations
            - applied_list: List of applied migration numbers
            - pending_list: List of pending migration numbers
        """
        discovered = await self.discover_migrations()
        applied_migrations = await self.get_applied_migrations()
        applied_numbers = {m["migration_number"] for m in applied_migrations}

        total = len(discovered)
        applied = len(applied_numbers)
        pending = total - applied

        discovered_numbers = {m["number"] for m in discovered}
        pending_numbers = sorted(discovered_numbers - applied_numbers)

        return {
            "total": total,
            "applied": applied,
            "pending": pending,
            "applied_list": sorted(applied_numbers),
            "pending_list": pending_numbers,
        }
