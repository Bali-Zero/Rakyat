"""Tests for predictive_engine.py — engine logic without DB (unit layer)."""

from __future__ import annotations

from datetime import date, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.services.compliance import predictive_engine
from backend.services.compliance.predictive_engine import (
    PredictiveComplianceEngine,
    is_engine_enabled,
)
from backend.services.compliance.renewal_rules import RENEWAL_RULES
from backend.services.crm.client_attention import today_wita
from backend.services.crm.stay_dates import StayDate

# ── Pricing fixture ────────────────────────────────────────────────────────────

SAMPLE_PRICES: dict = {
    "services": {
        "kitas_permits": {
            "Investor KITAS 2 Years (Extend)": {"price": "18.000.000 IDR"},
            "Spouse 1 Year (Extend)": {"price": "9.000.000 IDR"},
            "E33G Remote Worker (Extend)": {"price": "10.000.000 IDR"},
            "Retirement (Extend)": {"price": "10.000.000 IDR"},
            "Dependent 1 Year (Extend)": {"price": "9.000.000 IDR"},
            "Working KITAS (Extend)": {"price": "31.500.000 IDR"},
        },
        "kitap_permits": {
            "Investor KITAP + MERP": {"price": "55.000.000 IDR"},
        },
        "visa_extensions": {
            "C1 Tourism Extension": {"price": "1.700.000 IDR"},
        },
    }
}


# ── Helpers ────────────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _stay_rule(monkeypatch: pytest.MonkeyPatch) -> None:
    """The one rule of the stay answers from what the mock connection holds."""

    async def stays(conn, client_ids=None, *, today=None):
        return conn.stays

    async def open_cases(conn, client_ids=None):
        return {cid: case for cid, case in conn.open_cases.items() if cid in client_ids}

    monkeypatch.setattr(predictive_engine, "fetch_stay_dates", stays)
    monkeypatch.setattr(predictive_engine, "fetch_open_cases", open_cases)


def _make_mock_pool(
    client_rows: list[dict],
    practice_rows: list[dict],
    has_active_renewal: bool = False,
    kill_switch_value: str | None = "true",
    stays: dict[int, StayDate] | None = None,
    open_cases: dict[int, dict] | None = None,
) -> AsyncMock:
    """Build a mock asyncpg pool that returns given rows.

    A visa or KITAS row is a client whose stay the rule knows to end on ``expiry_date``.
    ``stays`` replaces that answer.
    """
    stay_rows = [r for r in client_rows if r["document_type"] != "passport"]
    if stays is None:
        stays = {
            r["client_id"]: StayDate("known", r["expiry_date"], r["document_type"].upper())
            for r in stay_rows
        }

    async def fetch(sql: str, *args):
        if sql == predictive_engine._STAY_CLIENTS_SQL:
            return [
                _dict_to_record({k: v for k, v in r.items() if k != "expiry_date"})
                for r in stay_rows
                if r["client_id"] in args[0]
            ]
        if sql == predictive_engine._PASSPORTS_SQL:
            return [_dict_to_record(r) for r in client_rows if r["document_type"] == "passport"]
        assert sql == predictive_engine._PRACTICES_EXPIRY_SQL
        return [_dict_to_record(r) for r in practice_rows]

    conn = AsyncMock()
    conn.stays = stays
    conn.open_cases = open_cases or {}
    conn.fetch = AsyncMock(side_effect=fetch)
    conn.fetchval = AsyncMock(return_value=1 if has_active_renewal else None)

    pool = AsyncMock()
    pool.acquire = MagicMock(
        return_value=AsyncMock(
            __aenter__=AsyncMock(return_value=conn),
            __aexit__=AsyncMock(return_value=None),
        )
    )
    return pool


def _dict_to_record(d: dict):
    """Minimal asyncpg record-like object."""

    class FakeRecord(dict):
        def __getitem__(self, key):
            return super().__getitem__(key)

        def get(self, key, default=None):
            return super().get(key, default)

    return FakeRecord(d)


def _client_row(
    *,
    client_id: int = 1,
    full_name: str = "Test Client",
    assigned_to: str = "surya@balizero.com",
    current_visa_type: str = "KITAS Investor",
    passport_expiry: date | None = None,
    document_type: str = "kitas",
    expiry_date: date | None = None,
) -> dict:
    if expiry_date is None:
        expiry_date = today_wita() + timedelta(days=120)
    return {
        "client_id": client_id,
        "full_name": full_name,
        "assigned_to": assigned_to,
        "current_visa_type": current_visa_type,
        "passport_expiry": passport_expiry,
        "document_type": document_type,
        "expiry_date": expiry_date,
        "practice_type_code": None,
    }


# ── Tests ──────────────────────────────────────────────────────────────────────


class TestPredictiveEngineBasic:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(("days", "suggested"), [(60, True), (120, False)])
    async def test_investor_near_expiry_is_told_the_real_kitap_conditions(
        self, days: int, suggested: bool
    ) -> None:
        expiry = today_wita() + timedelta(days=days)
        pool = _make_mock_pool(client_rows=[_client_row(expiry_date=expiry)], practice_rows=[])
        result = await PredictiveComplianceEngine(pool, SAMPLE_PRICES, scan_window_days=365).scan()
        notes = result.forecasts[0].notes
        assert ("Suggested: Consider KITAP upgrade" in notes) is suggested
        assert ("3+ years continuous KITAS" in notes and "Rp 15 billion" in notes) is suggested
        assert "5+ years" not in notes

    @pytest.mark.asyncio
    async def test_scan_returns_forecast_for_investor_kitas(self) -> None:
        expiry = today_wita() + timedelta(days=120)
        pool = _make_mock_pool(
            client_rows=[_client_row(document_type="kitas", expiry_date=expiry)],
            practice_rows=[],
        )

        engine = PredictiveComplianceEngine(pool, SAMPLE_PRICES, scan_window_days=365)
        result = await engine.scan()

        assert result.summary.total_forecasts == 1
        forecast = result.forecasts[0]
        assert forecast.matched_rule_id == "kitas_investor_extend"
        assert forecast.expiry_date == expiry
        assert forecast.days_until_expiry == 120

    @pytest.mark.asyncio
    async def test_scan_skips_when_active_renewal_exists(self) -> None:
        pool = _make_mock_pool(
            client_rows=[_client_row()],
            practice_rows=[],
            has_active_renewal=True,
        )

        engine = PredictiveComplianceEngine(pool, SAMPLE_PRICES)
        result = await engine.scan()

        assert result.summary.total_forecasts == 0
        assert result.summary.clients_with_active_practice_skipped == 1

    @pytest.mark.asyncio
    async def test_revenue_estimated_from_pricing_service(self) -> None:
        expiry = today_wita() + timedelta(days=120)
        pool = _make_mock_pool(
            client_rows=[_client_row(document_type="kitas", expiry_date=expiry)],
            practice_rows=[],
        )

        engine = PredictiveComplianceEngine(pool, SAMPLE_PRICES)
        result = await engine.scan()

        forecast = result.forecasts[0]
        assert forecast.estimated_revenue_idr == 18_000_000

    @pytest.mark.asyncio
    async def test_the_run_of_the_morning_counts_the_days_of_bali(self, monkeypatch) -> None:
        """At 06:30 in Bali the clock of the server is still on the day before."""
        bali = date(2027, 1, 3)
        monkeypatch.setattr(predictive_engine, "today_wita", lambda: bali)
        row = _client_row(document_type="kitas", expiry_date=bali + timedelta(days=100))
        pool = _make_mock_pool(client_rows=[row], practice_rows=[])
        asked = AsyncMock(return_value={1: StayDate("known", row["expiry_date"], "KITAS")})
        monkeypatch.setattr(predictive_engine, "fetch_stay_dates", asked)

        result = await PredictiveComplianceEngine(pool, SAMPLE_PRICES).scan()

        assert result.forecasts[0].days_until_expiry == 100
        assert asked.await_args.kwargs == {"today": bali}
        conn = pool.acquire.return_value.__aenter__.return_value
        windows = [call.args for call in conn.fetch.await_args_list if len(call.args) == 3]
        assert windows == [
            (predictive_engine._PASSPORTS_SQL, 365, bali),
            (predictive_engine._PRACTICES_EXPIRY_SQL, 365, bali),
        ]

    @pytest.mark.asyncio
    async def test_timeline_calculations_correct(self) -> None:
        today = today_wita()
        expiry = today + timedelta(days=100)
        pool = _make_mock_pool(
            client_rows=[_client_row(document_type="kitas", expiry_date=expiry)],
            practice_rows=[],
        )

        engine = PredictiveComplianceEngine(pool, SAMPLE_PRICES)
        result = await engine.scan()
        forecast = result.forecasts[0]

        rule = RENEWAL_RULES["kitas_investor_extend"]
        expected_action_by = expiry - timedelta(days=rule.recommended_start_days)
        expected_lead_start = expiry - timedelta(days=rule.lead_time_days)

        assert forecast.recommended_action_by == expected_action_by
        assert forecast.lead_time_start == expected_lead_start
        assert forecast.days_until_action == (expected_action_by - today).days

    @pytest.mark.asyncio
    async def test_passport_expiry_before_visa_detected(self) -> None:
        today = today_wita()
        expiry = today + timedelta(days=365)
        passport_expiry = today + timedelta(days=200)  # passport expires before visa

        pool = _make_mock_pool(
            client_rows=[
                _client_row(
                    document_type="kitas",
                    expiry_date=expiry,
                    passport_expiry=passport_expiry,
                )
            ],
            practice_rows=[],
        )

        engine = PredictiveComplianceEngine(pool, SAMPLE_PRICES)
        result = await engine.scan()

        forecast = result.forecasts[0]
        assert forecast.passport_expires_before_visa is True

    @pytest.mark.asyncio
    async def test_passport_not_expiring_before_visa(self) -> None:
        today = today_wita()
        expiry = today + timedelta(days=200)
        passport_expiry = today + timedelta(days=365)  # passport valid longer

        pool = _make_mock_pool(
            client_rows=[
                _client_row(
                    document_type="kitas",
                    expiry_date=expiry,
                    passport_expiry=passport_expiry,
                )
            ],
            practice_rows=[],
        )

        engine = PredictiveComplianceEngine(pool, SAMPLE_PRICES)
        result = await engine.scan()

        forecast = result.forecasts[0]
        assert forecast.passport_expires_before_visa is False

    @pytest.mark.asyncio
    async def test_forecasts_sorted_by_priority_score_descending(self) -> None:
        today = today_wita()
        # Two clients: one urgent (30d), one planning (300d)
        rows = [
            _client_row(client_id=1, expiry_date=today + timedelta(days=30)),
            _client_row(client_id=2, expiry_date=today + timedelta(days=300)),
        ]
        pool = _make_mock_pool(client_rows=rows, practice_rows=[])

        engine = PredictiveComplianceEngine(pool, SAMPLE_PRICES)
        result = await engine.scan()

        scores = [f.priority_score for f in result.forecasts]
        assert scores == sorted(scores, reverse=True)

    @pytest.mark.asyncio
    async def test_summary_totals_revenue(self) -> None:
        today = today_wita()
        rows = [
            _client_row(client_id=1, expiry_date=today + timedelta(days=100)),
            _client_row(client_id=2, expiry_date=today + timedelta(days=200)),
        ]
        pool = _make_mock_pool(client_rows=rows, practice_rows=[])

        engine = PredictiveComplianceEngine(pool, SAMPLE_PRICES)
        result = await engine.scan()

        assert result.summary.total_estimated_revenue_idr == 18_000_000 * 2

    @pytest.mark.asyncio
    async def test_empty_result_when_no_rows(self) -> None:
        pool = _make_mock_pool(client_rows=[], practice_rows=[])

        engine = PredictiveComplianceEngine(pool, SAMPLE_PRICES)
        result = await engine.scan()

        assert result.summary.total_forecasts == 0
        assert result.summary.total_estimated_revenue_idr == 0

    @pytest.mark.asyncio
    async def test_assigned_to_preserved(self) -> None:
        pool = _make_mock_pool(
            client_rows=[_client_row(assigned_to="ari.firda@balizero.com")],
            practice_rows=[],
        )

        engine = PredictiveComplianceEngine(pool, SAMPLE_PRICES)
        result = await engine.scan()

        assert result.forecasts[0].assigned_to == "ari.firda@balizero.com"

    @pytest.mark.asyncio
    async def test_required_docs_populated(self) -> None:
        pool = _make_mock_pool(
            client_rows=[_client_row(document_type="kitas", current_visa_type="KITAS Investor")],
            practice_rows=[],
        )

        engine = PredictiveComplianceEngine(pool, SAMPLE_PRICES)
        result = await engine.scan()

        forecast = result.forecasts[0]
        assert len(forecast.required_docs) > 0
        assert "valid_passport" in forecast.required_docs

    @pytest.mark.asyncio
    async def test_scan_result_has_generated_at(self) -> None:
        pool = _make_mock_pool(client_rows=[], practice_rows=[])
        engine = PredictiveComplianceEngine(pool, SAMPLE_PRICES)
        result = await engine.scan()
        assert result.generated_at is not None
        assert "T" in result.generated_at  # ISO format


class TestTheStayComesFromTheOneRule:
    @staticmethod
    async def _scan(stay: StayDate, **pool_args) -> int:
        row = _client_row()
        pool = _make_mock_pool([row], [], stays={row["client_id"]: stay}, **pool_args)
        result = await PredictiveComplianceEngine(pool, SAMPLE_PRICES, scan_window_days=365).scan()
        assert result.failed_queries == ()
        return result.summary.total_forecasts

    @pytest.mark.asyncio
    async def test_a_known_end_inside_the_window_is_forecast(self) -> None:
        stay = StayDate("known", today_wita() + timedelta(days=100), "KITAS")
        assert await self._scan(stay) == 1

    @pytest.mark.asyncio
    @pytest.mark.parametrize("days", [-1, 366])
    async def test_a_known_end_outside_the_window_is_not(self, days: int) -> None:
        stay = StayDate("known", today_wita() + timedelta(days=days), "KITAS")
        assert await self._scan(stay) == 0

    @pytest.mark.asyncio
    @pytest.mark.parametrize("state", ["renewed", "closed", "entry", "misfiled", "unknown"])
    async def test_a_stay_with_no_true_end_is_not_forecast(self, state: str) -> None:
        old = today_wita() + timedelta(days=100)
        assert await self._scan(StayDate(state, None, "KITAS", old_date=old)) == 0

    @pytest.mark.asyncio
    async def test_a_client_whose_next_case_is_under_way_is_not_forecast(self) -> None:
        stay = StayDate("known", today_wita() + timedelta(days=100), "KITAS")
        assert await self._scan(stay, open_cases={1: {"id": 5}}) == 0

    @pytest.mark.asyncio
    async def test_that_client_is_counted_as_already_in_hand(self) -> None:
        pool = _make_mock_pool([_client_row()], [], open_cases={1: {"id": 5}})
        result = await PredictiveComplianceEngine(pool, SAMPLE_PRICES).scan()
        assert result.summary.clients_with_active_practice_skipped == 1
        # Its open alert is still held to the true day.
        assert result.stay_ends == {1: _client_row()["expiry_date"]}


class TestIsEngineEnabled:
    @pytest.mark.asyncio
    async def test_returns_true_when_enabled(self) -> None:
        conn = AsyncMock()
        conn.fetchval = AsyncMock(return_value="true")
        pool = AsyncMock()
        pool.acquire = MagicMock(
            return_value=AsyncMock(
                __aenter__=AsyncMock(return_value=conn),
                __aexit__=AsyncMock(return_value=None),
            )
        )
        assert await is_engine_enabled(pool) is True

    @pytest.mark.asyncio
    async def test_returns_false_when_disabled(self) -> None:
        conn = AsyncMock()
        conn.fetchval = AsyncMock(return_value="false")
        pool = AsyncMock()
        pool.acquire = MagicMock(
            return_value=AsyncMock(
                __aenter__=AsyncMock(return_value=conn),
                __aexit__=AsyncMock(return_value=None),
            )
        )
        assert await is_engine_enabled(pool) is False

    @pytest.mark.asyncio
    async def test_returns_false_when_key_missing(self) -> None:
        conn = AsyncMock()
        conn.fetchval = AsyncMock(return_value=None)
        pool = AsyncMock()
        pool.acquire = MagicMock(
            return_value=AsyncMock(
                __aenter__=AsyncMock(return_value=conn),
                __aexit__=AsyncMock(return_value=None),
            )
        )
        assert await is_engine_enabled(pool) is False
