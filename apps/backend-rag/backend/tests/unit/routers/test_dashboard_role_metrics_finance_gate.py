"""Company-finance gate for GET /api/dashboard/role-metrics (owner decisions Q3 and Q39)."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from backend.app.utils import crm_utils


def _make_pool(mock_conn):
    """Create a mock pool that works with `async with pool.acquire() as conn:`."""
    mock_pool = MagicMock()
    ctx = MagicMock()
    ctx.__aenter__ = AsyncMock(return_value=mock_conn)
    ctx.__aexit__ = AsyncMock(return_value=False)
    mock_pool.acquire.return_value = ctx
    return mock_pool


PLAIN_STAFF = {"email": "staff@example.test", "role": "Tax Consultant"}
ADMIN_USER = {"email": "admin@example.test", "role": "admin"}
EXTRA_ADMIN_USER = {"email": "extra-admin@example.test", "role": "Tax Consultant"}
FULL_VIEW_USER = {"email": "full-view@example.test", "role": "Tax Consultant"}
SERVICE_ACCOUNT = {"role": "monitoring"}

# fetchval order shared by every role: active_practices, overdue_invoices,
# revenue_mtd, expiring_soon
COMMON_VALUES = [5, 2, 10000, 1]

EXPECTED_ZERO = {
    "revenue_mtd": 10000.0,
    "visti_scadenza": 1,
    "fatture_overdue": 2,
    "agenti_count": 8,
}

EXPECTED_ACCOUNTING = {
    "fatture_pagate_mtd": 4,
    "fatture_overdue": 2,
    "fatture_pending": 5,
    "ricavi_mtd": 10000.0,
    "overdue_total": 2500000.0,
}


@pytest.fixture(autouse=True)
def _synthetic_lists(monkeypatch):
    """The two lists are never empty: the full-view user must be refused as such."""
    monkeypatch.setattr(
        crm_utils,
        "crm_extra_admin_emails",
        lambda: frozenset({EXTRA_ADMIN_USER["email"]}),
    )
    monkeypatch.setattr(
        crm_utils,
        "_practices_full_view_emails",
        lambda: frozenset({FULL_VIEW_USER["email"]}),
    )


class TestRoleMetricsAccountingGate:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("user", [PLAIN_STAFF, FULL_VIEW_USER, SERVICE_ACCOUNT])
    async def test_unauthorised_accounting_raises_403_before_any_query(self, user):
        from backend.app.routers.dashboard_summary import get_role_metrics

        mock_conn = AsyncMock()
        mock_pool = _make_pool(mock_conn)

        with pytest.raises(HTTPException) as exc_info:
            await get_role_metrics(
                role="accounting", user_id="", _current_user=user, db_pool=mock_pool
            )

        assert exc_info.value.status_code == 403
        assert exc_info.value.detail == "Accounting access denied"
        mock_pool.acquire.assert_not_called()
        mock_conn.fetchval.assert_not_called()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("user", [ADMIN_USER, EXTRA_ADMIN_USER])
    async def test_authorised_users_get_full_accounting_metrics(self, user):
        from backend.app.routers.dashboard_summary import get_role_metrics

        mock_conn = AsyncMock()
        mock_conn.fetchval = AsyncMock(side_effect=[*COMMON_VALUES, 4, 2500000])
        mock_pool = _make_pool(mock_conn)

        result = await get_role_metrics(
            role="accounting", user_id="", _current_user=user, db_pool=mock_pool
        )

        assert result == {"role": "accounting", "metrics": EXPECTED_ACCOUNTING, "alerts": []}


class TestRoleMetricsZeroAndFallbackGate:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("role", ["zero", "bogus"])
    @pytest.mark.parametrize("user", [PLAIN_STAFF, FULL_VIEW_USER, SERVICE_ACCOUNT])
    async def test_unauthorised_user_gets_non_finance_keys_only(self, role, user):
        from backend.app.routers.dashboard_summary import get_role_metrics

        mock_conn = AsyncMock()
        mock_conn.fetchval = AsyncMock(side_effect=[*COMMON_VALUES, 8])
        mock_pool = _make_pool(mock_conn)

        result = await get_role_metrics(
            role=role, user_id="", _current_user=user, db_pool=mock_pool
        )

        assert result == {
            "role": role,
            "metrics": {"visti_scadenza": 1, "agenti_count": 8},
            "alerts": [],
        }

    @pytest.mark.asyncio
    @pytest.mark.parametrize("role", ["zero", "bogus"])
    @pytest.mark.parametrize("user", [ADMIN_USER, EXTRA_ADMIN_USER])
    async def test_authorised_users_get_full_zero_and_fallback_metrics(self, role, user):
        from backend.app.routers.dashboard_summary import get_role_metrics

        mock_conn = AsyncMock()
        mock_conn.fetchval = AsyncMock(side_effect=[*COMMON_VALUES, 8])
        mock_pool = _make_pool(mock_conn)

        result = await get_role_metrics(
            role=role, user_id="", _current_user=user, db_pool=mock_pool
        )

        assert result == {"role": role, "metrics": EXPECTED_ZERO, "alerts": []}


class TestRoleMetricsTeamGate:
    @pytest.mark.asyncio
    async def test_plain_user_reads_own_assignments_not_colleagues(self):
        from backend.app.routers.dashboard_summary import get_role_metrics

        caller = {"email": "Staff@Example.Test", "role": "Tax Consultant"}
        mock_conn = AsyncMock()
        mock_conn.fetchval = AsyncMock(
            side_effect=[*COMMON_VALUES, 3, 0, "20/03/2026"],
        )
        mock_pool = _make_pool(mock_conn)

        result = await get_role_metrics(
            role="team",
            user_id="colleague@example.test",
            _current_user=caller,
            db_pool=mock_pool,
        )

        assert result["metrics"] == {
            "assigned_cases": 3,
            "prossima_scadenza": "20/03/2026",
            "clienti_assegnati": 3,
            "stalled_count": 0,
        }
        team_calls = mock_conn.fetchval.call_args_list[4:]
        assert len(team_calls) == 3
        for call in team_calls:
            assert call.args[1:] == ("staff@example.test",)

    @pytest.mark.asyncio
    async def test_service_account_without_email_matches_nobody_else(self):
        from backend.app.routers.dashboard_summary import get_role_metrics

        mock_conn = AsyncMock()
        mock_conn.fetchval = AsyncMock(
            side_effect=[*COMMON_VALUES, 0, 0, None],
        )
        mock_pool = _make_pool(mock_conn)

        await get_role_metrics(
            role="team",
            user_id="colleague@example.test",
            _current_user=SERVICE_ACCOUNT,
            db_pool=mock_pool,
        )

        for call in mock_conn.fetchval.call_args_list[4:]:
            assert call.args[1:] == ("",)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("user", [ADMIN_USER, EXTRA_ADMIN_USER, FULL_VIEW_USER])
    async def test_who_sees_every_practice_can_read_colleagues_assignments(self, user):
        from backend.app.routers.dashboard_summary import get_role_metrics

        mock_conn = AsyncMock()
        mock_conn.fetchval = AsyncMock(
            side_effect=[*COMMON_VALUES, 3, 1, "20/03/2026"],
        )
        mock_pool = _make_pool(mock_conn)

        result = await get_role_metrics(
            role="team",
            user_id="colleague@example.test",
            _current_user=user,
            db_pool=mock_pool,
        )

        assert result["metrics"]["assigned_cases"] == 3
        for call in mock_conn.fetchval.call_args_list[4:]:
            assert call.args[1:] == ("colleague@example.test",)


class TestRoleMetricsUnchangedRoles:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("role", "extra_values", "expected_metrics"),
        [
            (
                "tax",
                [14, 4],
                {
                    "clienti_compliant": 14,
                    "scadenze_7gg": 1,
                    "dichiarazioni_pending": 5,
                    "alert_pajak": 4,
                    "prossima_scadenza": None,
                },
            ),
            (
                "marketing",
                [6, 2, 11],
                {
                    "articoli_pubblicati": 6,
                    "articoli_in_review": 2,
                    "lead_nuovi": 11,
                },
            ),
        ],
    )
    async def test_tax_and_marketing_outputs_identical_for_staff_and_admin(
        self, role, extra_values, expected_metrics
    ):
        from backend.app.routers.dashboard_summary import get_role_metrics

        outputs = []
        for user in (PLAIN_STAFF, SERVICE_ACCOUNT, ADMIN_USER, EXTRA_ADMIN_USER, FULL_VIEW_USER):
            mock_conn = AsyncMock()
            mock_conn.fetchval = AsyncMock(side_effect=[*COMMON_VALUES, *extra_values])
            mock_pool = _make_pool(mock_conn)

            result = await get_role_metrics(
                role=role, user_id="", _current_user=user, db_pool=mock_pool
            )

            assert result == {"role": role, "metrics": expected_metrics, "alerts": []}
            outputs.append(result)

        assert all(output == outputs[0] for output in outputs)
