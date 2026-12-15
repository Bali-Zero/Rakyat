"""
Unit tests for auto_practice_creator job (Q24/Q25: KITAS-only, 0-60 day Bali window).

Tests:
- Exact KITAS extension mapping and unmapped codes returning None without DB access
- Active practice type lookup (is_active = true)
- Duplicate detection SQL (source visa any status, open same type, completed within 120 days)
- Single-transaction practice + timeline creation under a per-client advisory lock
- Bali-date priority and 0-60 day catch-up window
- Full job execution, idempotence, and error accounting
"""

from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import asyncpg
import pytest
from structlog.testing import capture_logs

from backend.jobs import auto_practice_creator as apc
from backend.jobs.auto_practice_creator import (
    RENEWAL_TRIGGER_DAYS,
    check_existing_renewal_practice,
    create_renewal_practice,
    get_practice_type_id,
    run_auto_practice_creator,
)

FIXED_UTC_NOW = datetime(2026, 12, 14, 17, 0, tzinfo=timezone.utc)  # 2026-12-15 01:00 in Bali
BALI_TODAY = date(2026, 12, 15)
WINDOW_END = date(2027, 2, 13)  # 2026-12-15 + 60 days

EXPECTED_MAPPING = {
    "E28A": "kitas_investor_2yr_extend",
    "E33E": "kitas_retirement_extend",
    "E33F": "kitas_retirement_extend",
    "E33G": "kitas_remote_worker_extend",
}

EXPLICITLY_UNMAPPED_CODES = [
    # E23: the one code covers both the working KITAS and the 180-day freelance
    # (impresariat) permit, which cannot be extended; the code alone does not say
    # which product a record is, so it is ambiguous and maps to nothing.
    "E23",
    # Spouse and dependent families: two durations (1 and 2 years), ambiguous from the code
    "E31",
    *[f"E31{c}" for c in "ABCDEFGHIJ"],
    # Working variants and E25*: no extension type
    "E23A",
    "E23U",
    "E23V",
    "E23X",
    "E23Y",
    "E25",
    "E25A",
    # Investor golden visas (5/10 years) and special-zone variant: no extension type
    "E28",
    *[f"E28{c}" for c in "BCDEFG"],
    # Second home, student, and other non-mapped stay permits
    "E33",
    "E33A",
    "E33B",
    "E33C",
    "E33D",
    "E35",
    "E30",
    "E30A",
    "E26",
    "E27",
    "E29",
    "E32",
    "E32A",
    "E34",
    "E35A",
    # KITAP: only kitap_* practice types are MERP applications, not extensions
    "KITAP-DEP",
    "KITAP-INV",
    "KITAP-RET",
    # Visit, VOA, visa-free, bridging
    "A1",
    "B1",
    "C1",
    "C2",
    "D1",
    "D2",
    "F1",
    "BRIDGING",
    # Legacy synthetic keys and inactive catalogue codes
    "kitas_work",
    "kitas_spouse",
    "kitap",
    "tourist_visa",
    "business_visa",
    "social_visa",
    "other",
    "unknown",
]


class _FixedDateTime(datetime):
    @classmethod
    def now(cls, tz=None):
        if tz is None:
            return FIXED_UTC_NOW.replace(tzinfo=None)
        return FIXED_UTC_NOW.astimezone(tz)


def _make_pool(conn: AsyncMock | None = None) -> tuple[MagicMock, AsyncMock]:
    conn = conn if conn is not None else AsyncMock()
    pool = MagicMock()
    pool.acquire = MagicMock(
        return_value=AsyncMock(__aenter__=AsyncMock(return_value=conn), __aexit__=AsyncMock()),
    )
    return pool, conn


def _use_transaction(conn: AsyncMock) -> AsyncMock:
    tx = AsyncMock()
    conn.transaction = MagicMock(return_value=tx)
    return tx


def _visa_row(
    visa_record_id: int = 1,
    client_id: int = 101,
    visa_type: str = "E33G",
    expiry_date: date = WINDOW_END,
    status: str = "active",
    assigned_to: str | None = "agent@example.invalid",
) -> dict:
    return {
        "visa_record_id": visa_record_id,
        "client_id": client_id,
        "visa_type": visa_type,
        "visa_number": "SYNTHETIC-VISA-1",
        "expiry_date": expiry_date,
        "status": status,
        "client_email": "synthetic.client@example.invalid",
        "assigned_to": assigned_to,
        "client_status": "active",
    }


@pytest.fixture(autouse=True)
def _enable_practice_auto_create(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("PRACTICE_AUTO_CREATE_ENABLED", "1")


def test_kitas_extension_mapping_is_exact_and_excludes_ambiguous_codes():
    mapping = apc.KITAS_EXTENSION_BY_VISA_CODE
    assert mapping == EXPECTED_MAPPING
    assert not (set(EXPLICITLY_UNMAPPED_CODES) & set(mapping))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("visa_type", "expected_code"),
    [
        ("E28A", "kitas_investor_2yr_extend"),
        ("e28a", "kitas_investor_2yr_extend"),
        ("E33E", "kitas_retirement_extend"),
        ("E33F", "kitas_retirement_extend"),
        ("e33f", "kitas_retirement_extend"),
        ("E33G", "kitas_remote_worker_extend"),
    ],
)
async def test_get_practice_type_id_maps_kitas_codes_and_filters_is_active(
    visa_type: str, expected_code: str
):
    mock_pool, mock_conn = _make_pool()
    mock_conn.fetchrow.return_value = {"id": 42}

    result = await get_practice_type_id(mock_pool, visa_type)

    assert result == 42
    mock_conn.fetchrow.assert_awaited_once_with(
        "SELECT id FROM practice_types WHERE code = $1 AND is_active = true",
        expected_code,
    )


@pytest.mark.asyncio
async def test_get_practice_type_id_mapped_code_missing_or_inactive_returns_none():
    mock_pool, mock_conn = _make_pool()
    mock_conn.fetchrow.return_value = None

    result = await get_practice_type_id(mock_pool, "E33G")

    assert result is None
    mock_conn.fetchrow.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "visa_type",
    [
        "E31A",
        "E31B",
        "E28B",
        "E23A",
        "E33",
        "KITAP-INV",
        "C1",
        "B1",
        "D2",
        "BRIDGING",
        "kitas_work",
    ],
)
async def test_get_practice_type_id_unmapped_returns_none_without_touching_db(visa_type: str):
    mock_pool, mock_conn = _make_pool()

    result = await get_practice_type_id(mock_pool, visa_type)

    assert result is None
    mock_pool.acquire.assert_not_called()
    mock_conn.fetchrow.assert_not_awaited()


@pytest.mark.asyncio
async def test_check_existing_renewal_practice_uses_source_open_and_recent_completed_rules():
    mock_pool, mock_conn = _make_pool()
    mock_conn.fetchrow.return_value = {"exists": True}

    result = await check_existing_renewal_practice(
        mock_pool,
        client_id=123,
        visa_record_id=456,
        practice_type_code="kitas_working_extend",
    )

    assert result is True
    mock_conn.fetchrow.assert_awaited_once()
    sql, *params = mock_conn.fetchrow.await_args[0]
    assert "LIKE '%RENEWAL%'" not in sql
    assert "source_visa_record_id" in sql
    assert "pt.code = $3" in sql
    assert "NOT IN ('cancelled','completed')" in sql
    assert "completed" in sql
    assert "120 days" in sql
    assert params == [123, "456", "kitas_working_extend"]


@pytest.mark.asyncio
async def test_check_existing_renewal_practice_returns_false_when_nothing_matches():
    mock_pool, mock_conn = _make_pool()
    mock_conn.fetchrow = AsyncMock(return_value={"exists": False})

    result = await check_existing_renewal_practice(
        mock_pool,
        client_id=123,
        visa_record_id=456,
        practice_type_code="kitas_remote_worker_extend",
    )

    assert result is False
    _, *params = mock_conn.fetchrow.await_args[0]
    assert params == [123, "456", "kitas_remote_worker_extend"]


@pytest.mark.asyncio
async def test_create_renewal_practice_unmapped_visa_returns_none_and_inserts_nothing():
    mock_pool, mock_conn = _make_pool()

    result = await create_renewal_practice(
        db_pool=mock_pool,
        client_id=123,
        visa_record_id=456,
        visa_type="C1",
        visa_number="SYNTHETIC-C1",
        expiry_date=BALI_TODAY + timedelta(days=10),
        assigned_to=None,
    )

    assert result is None
    mock_pool.acquire.assert_not_called()
    mock_conn.fetchrow.assert_not_awaited()
    mock_conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_renewal_practice_success_writes_practice_and_timeline_in_one_transaction():
    mock_pool, mock_conn = _make_pool()
    tx = _use_transaction(mock_conn)
    mock_conn.fetchrow.side_effect = [
        {"id": 42},  # get_practice_type_id
        {"exists": False},  # in-transaction duplicate check
        {"id": 999, "uuid": "synthetic-uuid-123"},  # INSERT practice RETURNING
    ]

    with patch("backend.jobs.auto_practice_creator.datetime", _FixedDateTime):
        result = await create_renewal_practice(
            db_pool=mock_pool,
            client_id=123,
            visa_record_id=456,
            visa_type="E33G",
            visa_number="SYNTHETIC-E33G",
            expiry_date=BALI_TODAY + timedelta(days=60),
            assigned_to="agent@example.invalid",
        )

    assert result == 999
    mock_conn.transaction.assert_called_once_with()
    tx.__aenter__.assert_awaited_once()
    tx.__aexit__.assert_awaited_once()

    # First statement inside the transaction is the per-client advisory lock
    lock_sql, lock_client_id = mock_conn.execute.await_args_list[0][0]
    assert "pg_advisory_xact_lock" in lock_sql
    assert lock_client_id == 123

    # Practice insert columns and values are unchanged
    practice_sql, *practice_args = mock_conn.fetchrow.await_args_list[2][0]
    assert "INSERT INTO practices" in practice_sql
    assert practice_args[0] == 123
    assert practice_args[1] == 42
    assert practice_args[2] == "inquiry"
    assert practice_args[3] == "normal"
    assert practice_args[4] == "agent@example.invalid"
    assert practice_args[5] == BALI_TODAY + timedelta(days=60)
    # A native dict: the pool's jsonb codec does the only encoding.
    assert practice_args[8] == {
        "source_visa_record_id": 456,
        "auto_created": True,
        "created_at_days_before_expiry": 60,
    }
    assert practice_args[9] == "system_auto_practice_creator"

    # Timeline insert keeps client_visible = true, the 'milestone' event type
    # production's chk_timeline_event_type allows, and the exact existing text
    timeline_sql, *timeline_args = mock_conn.execute.await_args_list[1][0]
    assert "INSERT INTO timeline_events" in timeline_sql
    assert "'milestone'" in timeline_sql
    assert "'info', true" in timeline_sql
    assert timeline_args == [
        123,
        999,
        "Visa Renewal Practice Created: E33G",
        "We've initiated your visa renewal process for E33G (expires 2027-02-13). "
        "Our team will contact you shortly with next steps.",
    ]


@pytest.mark.asyncio
async def test_create_renewal_practice_rolls_back_and_returns_none_when_timeline_insert_fails():
    mock_pool, mock_conn = _make_pool()
    tx = _use_transaction(mock_conn)
    mock_conn.fetchrow.side_effect = [
        {"id": 42},
        {"exists": False},
        {"id": 999, "uuid": "synthetic-uuid-123"},
    ]
    mock_conn.execute.side_effect = [None, RuntimeError("synthetic timeline failure")]

    result = await create_renewal_practice(
        db_pool=mock_pool,
        client_id=123,
        visa_record_id=456,
        visa_type="E33G",
        visa_number="SYNTHETIC-E33G",
        expiry_date=BALI_TODAY + timedelta(days=10),
        assigned_to=None,
    )

    assert result is None
    tx.__aenter__.assert_awaited_once()
    exc_type, exc_value, _ = tx.__aexit__.await_args[0]
    assert exc_type is RuntimeError
    assert str(exc_value) == "synthetic timeline failure"


@pytest.mark.asyncio
async def test_create_renewal_practice_rechecks_duplicates_under_advisory_lock():
    mock_pool, mock_conn = _make_pool()
    tx = _use_transaction(mock_conn)
    mock_conn.fetchrow.side_effect = [{"id": 42}, {"exists": True}]

    result = await create_renewal_practice(
        db_pool=mock_pool,
        client_id=123,
        visa_record_id=456,
        visa_type="E33G",
        visa_number="SYNTHETIC-E33G",
        expiry_date=BALI_TODAY + timedelta(days=10),
        assigned_to=None,
    )

    assert result is None
    tx.__aenter__.assert_awaited_once()
    assert mock_conn.fetchrow.await_count == 2
    assert all("INSERT" not in call[0][0] for call in mock_conn.fetchrow.await_args_list)
    assert mock_conn.execute.await_count == 1  # advisory lock only, no timeline insert


@pytest.mark.asyncio
async def test_create_renewal_practice_no_practice_type():
    mock_pool, mock_conn = _make_pool()
    mock_conn.fetchrow.return_value = None

    result = await create_renewal_practice(
        db_pool=mock_pool,
        client_id=123,
        visa_record_id=456,
        visa_type="E33G",
        visa_number="SYNTHETIC-E33G",
        expiry_date=BALI_TODAY + timedelta(days=60),
        assigned_to=None,
    )

    assert result is None
    mock_conn.execute.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("days_ahead", "expected_priority"),
    [(0, "high"), (29, "high"), (30, "normal"), (60, "normal")],
)
async def test_create_renewal_practice_priority_uses_bali_date(
    days_ahead: int, expected_priority: str
):
    mock_pool, mock_conn = _make_pool()
    _use_transaction(mock_conn)
    mock_conn.fetchrow.side_effect = [
        {"id": 42},
        {"exists": False},
        {"id": 999, "uuid": "synthetic-uuid"},
    ]

    with patch("backend.jobs.auto_practice_creator.datetime", _FixedDateTime):
        await create_renewal_practice(
            db_pool=mock_pool,
            client_id=123,
            visa_record_id=456,
            visa_type="E33G",
            visa_number="SYNTHETIC-E33G",
            expiry_date=BALI_TODAY + timedelta(days=days_ahead),
            assigned_to=None,
        )

    practice_args = mock_conn.fetchrow.await_args_list[2][0]
    assert practice_args[4] == expected_priority
    assert practice_args[5] is None


@pytest.mark.asyncio
async def test_run_auto_practice_creator_no_visas_uses_inclusive_0_to_60_bali_window():
    mock_pool, mock_conn = _make_pool()
    mock_conn.fetch.return_value = []

    with patch("backend.jobs.auto_practice_creator.datetime", _FixedDateTime):
        stats = await run_auto_practice_creator(mock_pool)

    assert stats == {
        "visas_checked": 0,
        "practices_created": 0,
        "practices_skipped": 0,
        "errors": 0,
        "enabled": True,
    }
    sql, *params = mock_conn.fetch.await_args[0]
    assert "vr.expiry_date BETWEEN $1 AND $3" in sql
    assert "vr.visa_type = ANY($2::text[])" in sql
    assert "vr.status IN ('active', 'expiring_soon')" in sql
    assert "c.status = 'active'" in sql
    assert "ORDER BY vr.expiry_date, vr.id" in sql
    assert params == [BALI_TODAY, list(EXPECTED_MAPPING), WINDOW_END]
    assert RENEWAL_TRIGGER_DAYS == 60


@pytest.mark.asyncio
async def test_run_auto_practice_creator_window_bounds_today_and_plus_60_inside():
    """With a fixed clock, a BETWEEN-aware fake DB admits today and +60, not -1 or +61."""
    mock_pool, mock_conn = _make_pool()
    candidates = [
        _visa_row(visa_record_id=1, client_id=101, expiry_date=BALI_TODAY - timedelta(days=1)),
        _visa_row(visa_record_id=2, client_id=102, expiry_date=BALI_TODAY),
        _visa_row(visa_record_id=3, client_id=103, expiry_date=WINDOW_END),
        _visa_row(visa_record_id=4, client_id=104, expiry_date=WINDOW_END + timedelta(days=1)),
    ]

    async def _filter_by_window(sql, start, mapped_codes, end):
        assert "vr.expiry_date BETWEEN $1 AND $3" in sql
        assert "vr.visa_type = ANY($2::text[])" in sql
        return [
            v
            for v in candidates
            if start <= v["expiry_date"] <= end and v["visa_type"] in mapped_codes
        ]

    mock_conn.fetch.side_effect = _filter_by_window

    with (
        patch("backend.jobs.auto_practice_creator.datetime", _FixedDateTime),
        patch(
            "backend.jobs.auto_practice_creator.check_existing_renewal_practice",
            return_value=False,
        ),
        patch(
            "backend.jobs.auto_practice_creator.create_renewal_practice",
            side_effect=[1001, 1002],
        ) as mock_create,
    ):
        stats = await run_auto_practice_creator(mock_pool)

    assert stats == {
        "visas_checked": 2,
        "practices_created": 2,
        "practices_skipped": 0,
        "errors": 0,
        "enabled": True,
    }
    assert [c.kwargs["visa_record_id"] for c in mock_create.await_args_list] == [2, 3]


@pytest.mark.asyncio
async def test_run_auto_practice_creator_creates_practices():
    mock_pool, mock_conn = _make_pool()
    mock_conn.fetch.return_value = [
        _visa_row(visa_record_id=1, client_id=101, visa_type="E28A", status="active"),
        _visa_row(
            visa_record_id=2,
            client_id=102,
            visa_type="E33G",
            status="expiring_soon",
            assigned_to=None,
        ),
    ]

    with (
        patch(
            "backend.jobs.auto_practice_creator.check_existing_renewal_practice",
            return_value=False,
        ) as mock_exists,
        patch(
            "backend.jobs.auto_practice_creator.create_renewal_practice",
            side_effect=[999, 1000],
        ) as mock_create,
    ):
        stats = await run_auto_practice_creator(mock_pool)

    assert stats == {
        "visas_checked": 2,
        "practices_created": 2,
        "practices_skipped": 0,
        "errors": 0,
        "enabled": True,
    }
    assert [c.kwargs["visa_type"] for c in mock_create.await_args_list] == ["E28A", "E33G"]
    assert [c.args[3] for c in mock_exists.await_args_list] == [
        "kitas_investor_2yr_extend",
        "kitas_remote_worker_extend",
    ]


@pytest.mark.asyncio
async def test_run_auto_practice_creator_skips_existing():
    mock_pool, mock_conn = _make_pool()
    mock_conn.fetch.return_value = [_visa_row()]

    with (
        patch(
            "backend.jobs.auto_practice_creator.check_existing_renewal_practice",
            return_value=True,
        ) as mock_exists,
        patch("backend.jobs.auto_practice_creator.create_renewal_practice") as mock_create,
    ):
        stats = await run_auto_practice_creator(mock_pool)

    assert stats == {
        "visas_checked": 1,
        "practices_created": 0,
        "practices_skipped": 1,
        "errors": 0,
        "enabled": True,
    }
    mock_exists.assert_awaited_once_with(mock_pool, 101, 1, "kitas_remote_worker_extend")
    mock_create.assert_not_called()


@pytest.mark.asyncio
async def test_run_auto_practice_creator_is_idempotent_across_two_runs():
    mock_pool, mock_conn = _make_pool()
    mock_conn.fetch.return_value = [_visa_row()]

    with (
        patch(
            "backend.jobs.auto_practice_creator.check_existing_renewal_practice",
            side_effect=[False, True],
        ),
        patch(
            "backend.jobs.auto_practice_creator.create_renewal_practice",
            return_value=999,
        ) as mock_create,
    ):
        run_1 = await run_auto_practice_creator(mock_pool)
        run_2 = await run_auto_practice_creator(mock_pool)

    assert run_1 == {
        "visas_checked": 1,
        "practices_created": 1,
        "practices_skipped": 0,
        "errors": 0,
        "enabled": True,
    }
    assert run_2 == {
        "visas_checked": 1,
        "practices_created": 0,
        "practices_skipped": 1,
        "errors": 0,
        "enabled": True,
    }
    mock_create.assert_awaited_once()


@pytest.mark.asyncio
async def test_run_auto_practice_creator_counts_unmapped_visa_as_skipped_not_error():
    mock_pool, mock_conn = _make_pool()
    mock_conn.fetch.return_value = [_visa_row(visa_type="C1")]

    with patch("backend.jobs.auto_practice_creator.create_renewal_practice") as mock_create:
        stats = await run_auto_practice_creator(mock_pool)

    assert stats == {
        "visas_checked": 1,
        "practices_created": 0,
        "practices_skipped": 1,
        "errors": 0,
        "enabled": True,
    }
    mock_create.assert_not_called()
    mock_conn.fetchrow.assert_not_awaited()
    mock_conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_run_auto_practice_creator_counts_concurrent_duplicate_as_skipped_not_error():
    """If another run wins the advisory lock between the pre-check and insert, skip, not error."""
    mock_pool, mock_conn = _make_pool()
    mock_conn.fetch.return_value = [_visa_row()]

    with (
        patch(
            "backend.jobs.auto_practice_creator.check_existing_renewal_practice",
            side_effect=[False, True],
        ),
        patch(
            "backend.jobs.auto_practice_creator.create_renewal_practice",
            return_value=None,
        ),
    ):
        stats = await run_auto_practice_creator(mock_pool)

    assert stats == {
        "visas_checked": 1,
        "practices_created": 0,
        "practices_skipped": 1,
        "errors": 0,
        "enabled": True,
    }


@pytest.mark.asyncio
async def test_run_auto_practice_creator_handles_errors():
    mock_pool, mock_conn = _make_pool()
    mock_conn.fetch.return_value = [_visa_row()]

    with (
        patch(
            "backend.jobs.auto_practice_creator.check_existing_renewal_practice",
            return_value=False,
        ),
        patch(
            "backend.jobs.auto_practice_creator.create_renewal_practice",
            return_value=None,
        ),
    ):
        stats = await run_auto_practice_creator(mock_pool)

    assert stats == {
        "visas_checked": 1,
        "practices_created": 0,
        "practices_skipped": 0,
        "errors": 1,
        "enabled": True,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("value", [None, "", "false", "0", "off", "no"])
async def test_run_disabled_when_switch_unset_empty_or_falsy(
    monkeypatch: pytest.MonkeyPatch, value: str | None
):
    if value is None:
        monkeypatch.delenv("PRACTICE_AUTO_CREATE_ENABLED", raising=False)
    else:
        monkeypatch.setenv("PRACTICE_AUTO_CREATE_ENABLED", value)
    mock_pool, mock_conn = _make_pool()

    with (
        patch.object(apc, "job_last_run") as mock_last_run,
        capture_logs() as logs,
    ):
        stats = await run_auto_practice_creator(mock_pool)

    assert stats == {
        "visas_checked": 0,
        "practices_created": 0,
        "practices_skipped": 0,
        "errors": 0,
        "enabled": False,
    }
    mock_pool.acquire.assert_not_called()
    mock_conn.fetch.assert_not_awaited()
    mock_conn.fetchrow.assert_not_awaited()
    mock_conn.execute.assert_not_awaited()
    mock_last_run.set.assert_not_called()
    assert len(logs) == 1
    assert logs[0]["log_level"] == "info"
    assert set(logs[0]) == {"event", "log_level"}
    assert "PRACTICE_AUTO_CREATE_ENABLED" in logs[0]["event"]
    assert "nothing was created" in logs[0]["event"]


@pytest.mark.asyncio
@pytest.mark.parametrize("value", ["1", "true", "yes", "on", "TRUE", " Yes "])
async def test_run_enabled_for_each_truthy_form(monkeypatch: pytest.MonkeyPatch, value: str):
    monkeypatch.setenv("PRACTICE_AUTO_CREATE_ENABLED", value)
    mock_pool, mock_conn = _make_pool()
    mock_conn.fetch.return_value = []

    with patch.object(apc, "job_last_run") as mock_last_run:
        stats = await run_auto_practice_creator(mock_pool)

    assert stats == {
        "visas_checked": 0,
        "practices_created": 0,
        "practices_skipped": 0,
        "errors": 0,
        "enabled": True,
    }
    mock_pool.acquire.assert_called_once()
    mock_last_run.set.assert_called_once()


@pytest.mark.asyncio
async def test_run_reads_switch_from_environment_at_each_run(monkeypatch: pytest.MonkeyPatch):
    mock_pool, mock_conn = _make_pool()
    mock_conn.fetch.return_value = []

    monkeypatch.delenv("PRACTICE_AUTO_CREATE_ENABLED", raising=False)
    off_first = await run_auto_practice_creator(mock_pool)
    monkeypatch.setenv("PRACTICE_AUTO_CREATE_ENABLED", "yes")
    on_run = await run_auto_practice_creator(mock_pool)
    monkeypatch.setenv("PRACTICE_AUTO_CREATE_ENABLED", "0")
    off_second = await run_auto_practice_creator(mock_pool)

    assert off_first["enabled"] is False
    assert on_run["enabled"] is True
    assert off_second["enabled"] is False
    mock_pool.acquire.assert_called_once()


@pytest.mark.asyncio
async def test_create_renewal_practice_without_assignee_writes_null_and_keeps_created_by():
    mock_pool, mock_conn = _make_pool()
    _use_transaction(mock_conn)
    mock_conn.fetchrow.side_effect = [
        {"id": 42},
        {"exists": False},
        {"id": 999, "uuid": "synthetic-uuid-unassigned"},
    ]

    with capture_logs() as logs:
        result = await create_renewal_practice(
            db_pool=mock_pool,
            client_id=123,
            visa_record_id=456,
            visa_type="E33G",
            visa_number="SYNTHETIC-E33G",
            expiry_date=BALI_TODAY + timedelta(days=10),
            assigned_to=None,
        )

    assert result == 999
    _, *practice_args = mock_conn.fetchrow.await_args_list[2][0]
    assert practice_args[4] is None
    assert practice_args[9] == "system_auto_practice_creator"
    created_logs = [log for log in logs if log["event"] == "Renewal practice created"]
    assert len(created_logs) == 1
    assert created_logs[0]["has_assignee"] is False
    assert "assigned_to" not in created_logs[0]


@pytest.mark.asyncio
async def test_main_off_returns_zero_stats_without_creating_pool(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("PRACTICE_AUTO_CREATE_ENABLED", raising=False)
    mock_pool, _ = _make_pool()
    mock_pool.close = AsyncMock()

    with (
        patch.object(asyncpg, "create_pool", new=AsyncMock(return_value=mock_pool)) as mock_create,
        capture_logs() as logs,
    ):
        stats = await apc.main()

    assert stats == {
        "visas_checked": 0,
        "practices_created": 0,
        "practices_skipped": 0,
        "errors": 0,
        "enabled": False,
    }
    mock_create.assert_not_called()
    mock_pool.acquire.assert_not_called()
    mock_pool.close.assert_not_awaited()
    assert len(logs) == 1
    assert logs[0]["log_level"] == "info"
