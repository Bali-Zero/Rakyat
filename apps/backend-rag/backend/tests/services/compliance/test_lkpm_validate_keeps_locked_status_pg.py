"""Validating an LKPM report never demotes one that is already locked (real PostgreSQL).

``validate_draft`` wrote ``status = validated | draft`` unconditionally, so re-validating a
report that was approved, submitted to OSS or archived turned it back into a draft. A locked
report keeps its status; its validation fields are still refreshed. The open statuses move as
before: valid -> validated, invalid -> draft.

Every expected value is a literal of this file.
"""

from __future__ import annotations

import pytest

from backend.services.compliance.lkpm_service import LKPMService
from backend.tests.services.compliance.test_lkpm_config_per_company_pg import (  # noqa: F401
    ALPHA,
    BETA,
    CLIENT,
    _config,
    _report,
    pool,
    pytestmark,
)

_STALE_ALERTS = "[]"


async def _configure(pool, *, valid: bool) -> int:
    """Alpha's configuration verifies against the KBLI graph; Beta's holds no KBLI code at all."""
    if valid:
        await _config(pool, ALPHA, company=ALPHA["id"])
        return ALPHA["id"]
    await pool.execute(
        "INSERT INTO lkpm_client_config (client_id, company_id, company_name, jurnal_api_key) "
        "VALUES ($1, $2, 'PT Zz Beta', 'zz-jurnal')",
        CLIENT,
        BETA["id"],
    )
    return BETA["id"]


@pytest.mark.parametrize("valid", [True, False], ids=["valid", "invalid"])
@pytest.mark.parametrize("locked", ["approved", "submitted", "archived"])
async def test_a_locked_report_keeps_its_status_and_gets_its_validation_refreshed(
    pool, locked: str, valid: bool
) -> None:
    company = await _configure(pool, valid=valid)
    report = await _report(pool, company, status=locked, alerts=_STALE_ALERTS)

    result = await LKPMService(pool).validate_draft(report)

    assert result.is_valid is valid
    row = await pool.fetchrow(
        "SELECT status, validation_status, validation_alerts::text AS alerts, validated_at "
        "FROM lkpm_reports WHERE id = $1",
        report,
    )
    assert row["status"] == locked
    assert row["validation_status"] == ("valid" if valid else "invalid")
    assert row["validated_at"] is not None
    assert row["alerts"] != _STALE_ALERTS
    assert ("No KBLI codes registered" in row["alerts"]) is (not valid)


@pytest.mark.parametrize("valid", [True, False], ids=["valid", "invalid"])
@pytest.mark.parametrize("open_status", ["draft", "validated", "client_review"])
async def test_an_open_report_moves_exactly_as_before(pool, open_status: str, valid: bool) -> None:
    company = await _configure(pool, valid=valid)
    report = await _report(pool, company, status=open_status)

    result = await LKPMService(pool).validate_draft(report)

    assert result.is_valid is valid
    row = await pool.fetchrow(
        "SELECT status, validation_status FROM lkpm_reports WHERE id = $1", report
    )
    assert (row["status"], row["validation_status"]) == (
        ("validated", "valid") if valid else ("draft", "invalid")
    )


@pytest.mark.parametrize("valid", [True, False], ids=["valid", "invalid"])
@pytest.mark.parametrize("flag", ["client_approved", "oss_submitted"])
@pytest.mark.parametrize("open_status", ["draft", "validated", "client_review"])
async def test_a_report_approved_by_the_client_or_submitted_to_oss_keeps_its_status(
    pool, open_status: str, flag: str, valid: bool
) -> None:
    company = await _configure(pool, valid=valid)
    report = await _report(pool, company, status=open_status)
    await pool.execute(f"UPDATE lkpm_reports SET {flag} = TRUE WHERE id = $1", report)

    result = await LKPMService(pool).validate_draft(report)

    assert result.is_valid is valid
    row = await pool.fetchrow(
        "SELECT status, validation_status, validated_at FROM lkpm_reports WHERE id = $1", report
    )
    assert row["status"] == open_status
    assert row["validation_status"] == ("valid" if valid else "invalid")
    assert row["validated_at"] is not None
