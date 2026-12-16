"""``register_privacy_policy._register``: the ceremony that writes one irreversible row.

The table is append-only and exclusion-constrained, so every refusal has to happen before
the INSERT. No database: a fake connection answers the identity, capability, lookup and
clock queries and records whether the INSERT ran.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from backend.scripts.visa_engine import register_privacy_policy as reg
from backend.services.visa_engine.privacy_policy import ApprovedPrivacyPolicy

DB_NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
EFFECTIVE = DB_NOW + timedelta(hours=1)


def _policy() -> ApprovedPrivacyPolicy:
    return ApprovedPrivacyPolicy(
        policy_id="zz-policy-v1",
        approved_by="zz.approver",
        approved_on="2026-08-01",
        status="APPROVED",
        decision_retention_days=365,
        idempotency_retention_hours=48,
        retention_anchor="DECISION_CREATED",
        telemetry_retention_days=30,
        dsr_service_level_hours=72,
        legal_hold_review_interval_days=90,
        dpia_required_before_enforce=True,
    )


class _Conn:
    def __init__(self) -> None:
        self.current_user = "zz_policy_writer"
        self.is_superuser = False
        self.table_exists = True
        self.can_insert = True
        self.existing: dict[str, Any] | None = None
        self.now: Any = DB_NOW
        self.inserts: list[tuple[Any, ...]] = []

    async def fetchrow(self, sql: str, *args: Any) -> Any:
        if "current_user::text" in sql:
            return {
                "current_user": self.current_user,
                "session_user": self.current_user,
                "is_superuser": self.is_superuser,
            }
        return self.existing

    async def fetchval(self, sql: str, *args: Any) -> Any:
        if "to_regclass" in sql:
            return self.table_exists
        if "has_table_privilege" in sql:
            return self.can_insert
        if "clock_timestamp" in sql:
            return self.now
        if "INSERT INTO" in sql:
            self.inserts.append(args)
            return "row-new"
        raise AssertionError(sql)


def _existing(policy: ApprovedPrivacyPolicy, **override: Any) -> dict[str, Any]:
    row = {
        "id": "row-1",
        "retention_interval": timedelta(days=policy.decision_retention_days),
        "idempotency_retention_interval": timedelta(hours=policy.idempotency_retention_hours),
        "legal_hold_review_interval": timedelta(days=policy.legal_hold_review_interval_days),
        "retention_anchor": policy.retention_anchor,
        "effective_from": EFFECTIVE,
        "effective_to": None,
        "approved_by": policy.approved_by,
        "approval_reference": reg.APPROVAL_REFERENCE,
    }
    row.update(override)
    return row


async def _register(conn: _Conn, effective_from: datetime = EFFECTIVE) -> tuple[str, str]:
    return await reg._register(conn, policy=_policy(), effective_from=effective_from)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_the_serving_runtime_role_is_refused() -> None:
    conn = _Conn()
    conn.current_user = reg.FORBIDDEN_RUNTIME_ROLE
    with pytest.raises(RuntimeError, match="serving runtime role"):
        await _register(conn)
    assert conn.inserts == []


@pytest.mark.asyncio
async def test_a_superuser_session_is_refused() -> None:
    conn = _Conn()
    conn.is_superuser = True
    with pytest.raises(RuntimeError, match="superuser session"):
        await _register(conn)
    assert conn.inserts == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("capability", "message"),
    [
        ("table_exists", "migration 264 is not applied"),
        (
            "can_insert",
            "current role lacks the narrow retention-policy INSERT capability",
        ),
    ],
)
async def test_a_missing_table_or_insert_capability_is_refused(
    capability: str, message: str
) -> None:
    conn = _Conn()
    setattr(conn, capability, False)
    with pytest.raises(RuntimeError) as exc_info:
        await _register(conn)
    assert str(exc_info.value) == message
    assert conn.inserts == []


@pytest.mark.asyncio
async def test_a_first_call_inserts_and_reports_registered() -> None:
    conn = _Conn()
    row_id, result = await _register(conn)
    policy = _policy()
    assert (row_id, result) == ("row-new", "REGISTERED")
    assert conn.inserts == [
        (
            policy.policy_id,
            timedelta(days=policy.decision_retention_days),
            timedelta(hours=policy.idempotency_retention_hours),
            timedelta(days=policy.legal_hold_review_interval_days),
            policy.retention_anchor,
            EFFECTIVE,
            policy.approved_by,
            reg.APPROVAL_REFERENCE,
        )
    ]


@pytest.mark.asyncio
async def test_an_identical_second_call_is_already_registered_and_writes_nothing() -> None:
    conn = _Conn()
    conn.existing = _existing(_policy())
    assert await _register(conn) == ("row-1", "ALREADY_REGISTERED")
    assert conn.inserts == []


@pytest.mark.asyncio
async def test_an_identical_second_call_after_go_live_skips_the_window_check() -> None:
    effective_from = DB_NOW - timedelta(hours=1)
    conn = _Conn()
    conn.existing = _existing(_policy(), effective_from=effective_from)
    assert await _register(conn, effective_from) == ("row-1", "ALREADY_REGISTERED")
    assert conn.inserts == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "override",
    [
        {"retention_interval": timedelta(days=1)},
        {"idempotency_retention_interval": timedelta(hours=1)},
        {"legal_hold_review_interval": timedelta(days=1)},
        {"retention_anchor": "DECISION_UPDATED"},
        {"approved_by": "zz.someone-else"},
        {"approval_reference": "elsewhere"},
        {"effective_from": EFFECTIVE + timedelta(hours=2)},
        {"effective_to": DB_NOW + timedelta(days=400)},
    ],
)
async def test_a_mismatch_of_an_immutable_value_raises(override: dict[str, Any]) -> None:
    conn = _Conn()
    conn.existing = _existing(_policy(), **override)
    with pytest.raises(RuntimeError, match="different immutable values"):
        await _register(conn)
    assert conn.inserts == []


@pytest.mark.asyncio
async def test_a_start_before_the_approval_date_is_refused() -> None:
    conn = _Conn()
    with pytest.raises(RuntimeError, match="predates the recorded policy approval"):
        await _register(conn, datetime(2026, 7, 31, 23, 0, tzinfo=timezone.utc))
    assert conn.inserts == []


@pytest.mark.asyncio
async def test_a_backdated_start_is_refused_but_the_clock_skew_is_tolerated() -> None:
    conn = _Conn()
    with pytest.raises(RuntimeError, match="refusing to backdate"):
        await _register(conn, DB_NOW - reg.EFFECTIVE_FROM_CLOCK_SKEW - timedelta(seconds=1))
    assert conn.inserts == []
    _, result = await _register(conn, DB_NOW - reg.EFFECTIVE_FROM_CLOCK_SKEW)
    assert result == "REGISTERED"


@pytest.mark.asyncio
async def test_a_start_just_under_a_day_ahead_passes() -> None:
    conn = _Conn()
    _, result = await _register(conn, DB_NOW + reg.EFFECTIVE_FROM_MAX_LEAD - timedelta(seconds=1))
    assert result == "REGISTERED"
    assert len(conn.inserts) == 1


@pytest.mark.asyncio
async def test_a_start_exactly_at_the_forward_bound_passes() -> None:
    conn = _Conn()
    _, result = await _register(conn, DB_NOW + timedelta(hours=24))
    assert result == "REGISTERED"
    assert len(conn.inserts) == 1


@pytest.mark.asyncio
async def test_a_start_just_over_a_day_ahead_is_refused_before_the_insert() -> None:
    assert reg.EFFECTIVE_FROM_MAX_LEAD == timedelta(hours=24)
    conn = _Conn()
    with pytest.raises(RuntimeError) as exc_info:
        await _register(conn, DB_NOW + reg.EFFECTIVE_FROM_MAX_LEAD + timedelta(seconds=1))
    assert str(exc_info.value) == (
        "effective-from is more than 24 hours beyond the database clock; "
        "an append-only registration cannot be undone"
    )
    assert conn.inserts == []


@pytest.mark.asyncio
async def test_a_mistyped_far_future_year_is_refused() -> None:
    conn = _Conn()
    with pytest.raises(RuntimeError, match="more than 24 hours"):
        await _register(conn, datetime(2062, 12, 14, 12, 0, tzinfo=timezone.utc))
    assert conn.inserts == []


class _Args:
    def __init__(self, *, apply: bool) -> None:
        self.policy_file = "unused.json"
        self.effective_from = EFFECTIVE
        self.apply = apply
        self.database_url_env = "ZZ_POLICY_WRITER_DSN"


@pytest.mark.asyncio
async def test_run_dry_run_never_connects(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reg, "load_approved_privacy_policy", lambda _p: _policy())

    async def _no_connect(*_a: Any, **_k: Any) -> None:
        raise AssertionError("a dry run must not open a connection")

    monkeypatch.setattr(reg.asyncpg, "connect", _no_connect)
    assert await reg.run(_Args(apply=False)) == 0  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_run_apply_without_a_dsn_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reg, "load_approved_privacy_policy", lambda _p: _policy())
    monkeypatch.delenv("ZZ_POLICY_WRITER_DSN", raising=False)
    with pytest.raises(RuntimeError, match="ZZ_POLICY_WRITER_DSN is required with --apply"):
        await reg.run(_Args(apply=True))  # type: ignore[arg-type]
