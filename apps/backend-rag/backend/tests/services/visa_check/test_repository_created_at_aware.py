"""VisaCheckRepository stamps created_at as timezone-aware UTC (visa_checks.created_at is timestamptz)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.services.visa_check.catalogue import VisaType
from backend.services.visa_check.repository import VisaCheckRepository


@pytest.mark.asyncio
async def test_save_clock_created_at_is_timezone_aware_utc() -> None:
    conn = MagicMock()
    conn.execute = AsyncMock()
    acquire = MagicMock()
    acquire.__aenter__ = AsyncMock(return_value=conn)
    acquire.__aexit__ = AsyncMock(return_value=False)
    pool = MagicMock()
    pool.acquire = MagicMock(return_value=acquire)

    await VisaCheckRepository(pool).save_clock(
        visa_type=VisaType.B1,
        entry_date=date(2026, 12, 1),
        expiry_date=date(2026, 12, 31),
        extensions_possible=1,
        extension_days=30,
        client_fp=None,
    )

    created_at = conn.execute.call_args.args[3]
    assert isinstance(created_at, datetime)
    assert created_at.utcoffset() == timedelta(0)
    assert created_at.tzinfo is timezone.utc
