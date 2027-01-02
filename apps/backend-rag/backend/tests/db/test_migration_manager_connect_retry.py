"""MigrationManager.connect() retries transport-level failures with backoff.

Born 2026-09-10: four consecutive Fly release_commands died in
``asyncpg.create_pool`` with ``ConnectionResetError`` inside the TLS
handshake while Postgres itself was healthy. The bare call had no retry, so
each reset was a hard deploy failure (superscar #8).
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import asyncpg
import pytest

from backend.db.migration_base import MigrationError
from backend.db.migration_manager import MigrationManager


def _manager() -> MigrationManager:
    return MigrationManager(database_url="postgresql://u:u@d4.dxxxxx5.internal:5432/x")


@pytest.mark.asyncio
async def test_connect_retries_connection_reset_then_succeeds() -> None:
    manager = _manager()
    pool = object()
    create_pool = AsyncMock(side_effect=[ConnectionResetError("reset by peer"), pool])
    sleep = AsyncMock()

    with (
        patch("backend.db.migration_manager.asyncpg.create_pool", create_pool),
        patch("backend.db.migration_manager.asyncio.sleep", sleep),
    ):
        await manager.connect()

    assert manager.pool is pool
    assert create_pool.await_count == 2
    sleep.assert_awaited_once_with(MigrationManager.CONNECT_BACKOFF_BASE_SECONDS)


@pytest.mark.asyncio
async def test_connect_retries_target_server_attribute_not_matched() -> None:
    """asyncpg's multi-host fallback error is the OTHER shape the incident took."""
    manager = _manager()
    pool = object()
    create_pool = AsyncMock(
        side_effect=[asyncpg.exceptions.TargetServerAttributeNotMatched("no host matched"), pool]
    )

    with (
        patch("backend.db.migration_manager.asyncpg.create_pool", create_pool),
        patch("backend.db.migration_manager.asyncio.sleep", AsyncMock()),
    ):
        await manager.connect()

    assert manager.pool is pool
    assert create_pool.await_count == 2


@pytest.mark.asyncio
async def test_connect_gives_up_after_bounded_attempts_with_exponential_backoff() -> None:
    manager = _manager()
    create_pool = AsyncMock(side_effect=ConnectionResetError("reset by peer"))
    sleep = AsyncMock()

    with (
        patch("backend.db.migration_manager.asyncpg.create_pool", create_pool),
        patch("backend.db.migration_manager.asyncio.sleep", sleep),
    ):
        with pytest.raises(MigrationError) as exc_info:
            await manager.connect()

    assert isinstance(exc_info.value.__cause__, ConnectionResetError)
    assert manager.pool is None
    assert create_pool.await_count == MigrationManager.CONNECT_ATTEMPTS
    base = MigrationManager.CONNECT_BACKOFF_BASE_SECONDS
    delays = [c.args[0] for c in sleep.await_args_list]
    assert delays == [base * (2**i) for i in range(MigrationManager.CONNECT_ATTEMPTS - 1)]


@pytest.mark.asyncio
async def test_connect_does_not_retry_postgres_level_refusals() -> None:
    """A bad password / missing database is a real error, not a flap."""
    manager = _manager()
    create_pool = AsyncMock(
        side_effect=asyncpg.exceptions.InvalidPasswordError("password authentication failed")
    )
    sleep = AsyncMock()

    with (
        patch("backend.db.migration_manager.asyncpg.create_pool", create_pool),
        patch("backend.db.migration_manager.asyncio.sleep", sleep),
    ):
        with pytest.raises(MigrationError) as exc_info:
            await manager.connect()

    assert isinstance(exc_info.value.__cause__, asyncpg.exceptions.InvalidPasswordError)
    assert create_pool.await_count == 1
    sleep.assert_not_awaited()


@pytest.mark.asyncio
async def test_connect_is_idempotent_once_connected() -> None:
    manager = _manager()
    pool = object()
    create_pool = AsyncMock(return_value=pool)

    with patch("backend.db.migration_manager.asyncpg.create_pool", create_pool):
        await manager.connect()
        await manager.connect()

    assert create_pool.await_count == 1


@pytest.mark.asyncio
async def test_slow_connects_preserve_time_for_the_named_error() -> None:
    manager = MigrationManager(database_url="postgresql://db.invalid/test", dedicated=True)
    elapsed = 0.0
    waits = []

    async def slow_connect(*args, **kwargs):
        nonlocal elapsed
        elapsed += kwargs["timeout"]
        raise TimeoutError

    async def wait(seconds):
        nonlocal elapsed
        waits.append(seconds)
        elapsed += seconds

    with (
        patch("backend.db.migration_manager.monotonic", lambda: elapsed),
        patch("backend.db.migration_manager.asyncpg.create_pool", slow_connect),
        patch("backend.db.migration_manager.asyncio.sleep", wait),
        pytest.raises(MigrationError, match="via MIGRATION_DATABASE_URL") as error,
    ):
        await manager.connect()

    assert isinstance(error.value.__cause__, TimeoutError)
    assert waits == [2, 4, 8]
    assert elapsed == 254
    assert elapsed <= manager.CONNECT_BUDGET_SECONDS < 300
    assert manager.pool is None


@pytest.mark.asyncio
async def test_late_wakeup_stops_before_another_connect() -> None:
    manager = _manager()
    create_pool = AsyncMock(side_effect=ConnectionResetError())
    elapsed = 0.0

    async def delayed_wakeup(seconds):
        nonlocal elapsed
        elapsed += seconds + manager.CONNECT_BUDGET_SECONDS

    with (
        patch("backend.db.migration_manager.monotonic", lambda: elapsed),
        patch("backend.db.migration_manager.asyncpg.create_pool", create_pool),
        patch("backend.db.migration_manager.asyncio.sleep", delayed_wakeup),
        pytest.raises(MigrationError) as error,
    ):
        await manager.connect()

    create_pool.assert_awaited_once()
    assert isinstance(error.value.__cause__, ConnectionResetError)
