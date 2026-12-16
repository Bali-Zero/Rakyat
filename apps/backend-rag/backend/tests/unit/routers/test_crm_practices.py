"""
Unit tests for backend/app/routers/crm_practices.py

Tests route handler functions directly (no TestClient) with mocked dependencies.
Covers all endpoints:
- POST /             -> create_practice
- GET  /             -> list_practices
- GET  /active       -> get_active_practices
- GET  /renewals/upcoming -> get_upcoming_renewals
- GET  /types/catalog     -> get_practice_types_catalog
- GET  /{id}         -> get_practice
- PATCH /{id}        -> update_practice
- DELETE /{id}       -> delete_practice
- POST /{id}/documents/add -> add_document_to_practice
- GET  /stats/overview     -> get_practices_stats
- POST /{id}/regenerate-invoice -> regenerate_invoice
- GET  /{id}/required-documents -> get_required_documents
- POST /{id}/required-documents -> create_required_document
- DELETE /{id}/required-documents/{doc_id} -> delete_required_document
- PATCH  /{id}/required-documents/{doc_id} -> update_required_document

Plus helper functions:
- resolve_query_param
- _parse_month_param
- _build_status_transitions
- _create_hr_bonus_on_completed
- _notify_hr_bonus_pending
"""

import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def admin_user() -> dict[str, Any]:
    """Admin user that passes is_crm_admin check."""
    return {
        "id": "admin-uuid-1",
        "email": "zero@balizero.com",
        "role": "admin",
        "full_name": "Admin User",
    }


@pytest.fixture
def team_user() -> dict[str, Any]:
    """Non-admin team member."""
    return {
        "id": "team-uuid-2",
        "email": "team@balizero.com",
        "role": "team",
        "full_name": "Team User",
    }


@pytest.fixture
def practice_row() -> dict[str, Any]:
    """Mock practice row as returned from asyncpg."""
    return {
        "id": 1,
        "uuid": str(uuid.uuid4()),
        "client_id": 42,
        "practice_type_id": 10,
        "status": "inquiry",
        "priority": "normal",
        "quoted_price": Decimal("10000012"),
        "actual_price": None,
        "payment_status": "unpaid",
        "assigned_to": "team@balizero.com",
        "start_date": None,
        "completion_date": None,
        "expiry_date": None,
        "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "updated_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "created_by": "team@balizero.com",
        "client_visible": True,
        "notes": None,
        "internal_notes": None,
        "documents": [],
        "missing_documents": [],
        "client_summary": None,
        "client_name": "Test Client",
        "client_email": "client@example.com",
        "client_phone": "+620000003",
        "client_lead": "team@balizero.com",
        "practice_type_name": "KITAS Sponsor",
        "practice_type_code": "kitas_sponsor",
        "practice_category": "kitas",
        "required_documents": None,
    }


# ---------------------------------------------------------------------------
# Helper function tests
# ---------------------------------------------------------------------------


class TestResolveQueryParam:
    def test_returns_value_when_plain(self) -> None:
        from backend.app.routers.crm_practices import resolve_query_param

        assert resolve_query_param("hello") == "hello"

    def test_returns_default_when_none(self) -> None:
        from backend.app.routers.crm_practices import resolve_query_param

        assert resolve_query_param(None, "fallback") == "fallback"

    def test_extracts_default_from_query_object(self) -> None:
        from backend.app.routers.crm_practices import resolve_query_param

        obj = MagicMock()
        obj.default = "inner_default"
        assert resolve_query_param(obj) == "inner_default"

    def test_none_with_no_default(self) -> None:
        from backend.app.routers.crm_practices import resolve_query_param

        assert resolve_query_param(None) is None


class TestParseMonthParam:
    def test_valid_month(self) -> None:
        from backend.app.routers.crm_practices import _parse_month_param

        result = _parse_month_param("2026-03")
        assert result is not None
        start, end = result
        assert start.month == 3
        assert end.month == 4

    def test_december(self) -> None:
        from backend.app.routers.crm_practices import _parse_month_param

        result = _parse_month_param("2026-12")
        assert result is not None
        start, end = result
        assert start.month == 12
        assert end.year == 2027
        assert end.month == 1

    def test_invalid_month(self) -> None:
        from fastapi import HTTPException

        from backend.app.routers.crm_practices import _parse_month_param

        with pytest.raises(HTTPException) as caught:
            _parse_month_param("bad")
        assert caught.value.status_code == 422

    @pytest.mark.asyncio
    async def test_list_practices_refuses_a_bad_month_before_the_database(self) -> None:
        from fastapi import HTTPException

        from backend.app.routers.crm_practices import list_practices

        pool = MagicMock()
        pool.acquire = MagicMock(side_effect=AssertionError("database touched"))
        with pytest.raises(HTTPException) as caught:
            await list_practices(
                db_pool=pool,
                current_user={"email": "admin@example.test", "role": "admin"},
                month="2026-13",
            )
        assert caught.value.status_code == 422
        pool.acquire.assert_not_called()

    def test_none(self) -> None:
        from backend.app.routers.crm_practices import _parse_month_param

        assert _parse_month_param(None) is None


class TestBuildStatusTransitions:
    def test_valid_rows(self) -> None:
        from backend.app.routers.crm_practices import _build_status_transitions

        rows = [
            {"entity_id": 1, "changes": '{"status": "on_process"}', "performed_at": "2026-01-01"},
            {"entity_id": 1, "changes": '{"status": "completed"}', "performed_at": "2026-01-02"},
            {"entity_id": 2, "changes": '{"status": "inquiry"}', "performed_at": "2026-01-01"},
        ]
        result = _build_status_transitions(rows)
        assert len(result[1]) == 2
        assert len(result[2]) == 1

    def test_no_status_in_changes(self) -> None:
        from backend.app.routers.crm_practices import _build_status_transitions

        rows = [{"entity_id": 1, "changes": '{"priority": "high"}', "performed_at": "2026-01-01"}]
        result = _build_status_transitions(rows)
        assert result == {}

    def test_changes_already_dict(self) -> None:
        from backend.app.routers.crm_practices import _build_status_transitions

        rows = [{"entity_id": 1, "changes": {"status": "on_process"}, "performed_at": "2026-01-01"}]
        result = _build_status_transitions(rows)
        assert 1 in result


class TestRecordStatusActor:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "address", [None, "", "  ", "unknown", "System", 42, b"a@example.test"]
    )
    async def test_a_caller_without_an_address_sends_nothing(self, address: Any) -> None:
        from backend.app.routers.crm_practices import _record_status_actor

        conn = MagicMock()
        conn.execute = AsyncMock()
        await _record_status_actor(conn, address)
        conn.execute.assert_not_called()

    @pytest.mark.asyncio
    async def test_an_address_is_sent_stripped_and_lower_cased_as_a_local_setting(self) -> None:
        from backend.app.routers.crm_practices import _record_status_actor

        conn = MagicMock()
        conn.execute = AsyncMock()
        await _record_status_actor(conn, " A@Example.Test ")
        conn.execute.assert_awaited_once_with(
            "SELECT set_config('app.actor', $1, true)", "a@example.test"
        )


# ---------------------------------------------------------------------------
# Pydantic model validation tests
# ---------------------------------------------------------------------------


class TestPracticeCreate:
    def test_valid_model(self) -> None:
        from backend.app.routers.crm_practices import PracticeCreate

        p = PracticeCreate(
            client_id=1,
            practice_type_code="kitas_sponsor",
            status="inquiry",
            priority="normal",
        )
        assert p.client_id == 1

    def test_invalid_status(self) -> None:
        from backend.app.routers.crm_practices import PracticeCreate

        with pytest.raises(ValueError, match="status must be one of"):
            PracticeCreate(client_id=1, practice_type_code="x", status="bad")

    def test_invalid_priority(self) -> None:
        from backend.app.routers.crm_practices import PracticeCreate

        with pytest.raises(ValueError, match="priority must be one of"):
            PracticeCreate(client_id=1, practice_type_code="x", priority="extreme")

    def test_negative_client_id(self) -> None:
        from backend.app.routers.crm_practices import PracticeCreate

        with pytest.raises(ValueError, match="client_id must be positive"):
            PracticeCreate(client_id=-1, practice_type_code="x")

    def test_negative_quoted_price(self) -> None:
        from backend.app.routers.crm_practices import PracticeCreate

        with pytest.raises(ValueError, match="quoted_price must be non-negative"):
            PracticeCreate(client_id=1, practice_type_code="x", quoted_price=Decimal("-100"))

    def test_practice_type_code_is_optional_for_open_inquiry(self) -> None:
        from backend.app.routers.crm_practices import PracticeCreate

        p = PracticeCreate(client_id=1)
        assert p.practice_type_code is None
        assert p.status == "inquiry"


class TestPracticeUpdate:
    def test_valid_update(self) -> None:
        from backend.app.routers.crm_practices import PracticeUpdate

        u = PracticeUpdate(status="completed")
        assert u.status == "completed"

    def test_practice_type_code_accepted(self) -> None:
        from backend.app.routers.crm_practices import PracticeUpdate

        u = PracticeUpdate(practice_type_code="kitas_working_onshore")
        assert u.practice_type_code == "kitas_working_onshore"
        assert "practice_type_code" in u.model_fields_set

    def test_invalid_status(self) -> None:
        from backend.app.routers.crm_practices import PracticeUpdate

        with pytest.raises(ValueError, match="status must be one of"):
            PracticeUpdate(status="bogus")

    def test_invalid_priority(self) -> None:
        from backend.app.routers.crm_practices import PracticeUpdate

        with pytest.raises(ValueError, match="priority must be one of"):
            PracticeUpdate(priority="bogus")

    def test_negative_price_fields(self) -> None:
        from backend.app.routers.crm_practices import PracticeUpdate

        with pytest.raises(ValueError, match="Price fields must be non-negative"):
            PracticeUpdate(actual_price=Decimal("-500"))


# ---------------------------------------------------------------------------
# Endpoint: list_practices
# ---------------------------------------------------------------------------


class TestListPractices:
    @pytest.mark.asyncio
    async def test_list_basic(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_practices import list_practices

        row = MagicMock()
        row.__iter__ = MagicMock(return_value=iter([("id", 1), ("status", "inquiry")]))
        row.items = MagicMock(return_value=[("id", 1), ("status", "inquiry")])
        row.__getitem__ = lambda self, k: {"id": 1, "status": "inquiry"}[k]

        mock_db_conn.fetch = AsyncMock(return_value=[{"id": 1, "status": "inquiry"}])

        with patch("backend.app.routers.crm_practices.process_assignees", return_value=None):
            result = await list_practices(
                client_id=None,
                status=None,
                assigned_to=None,
                practice_type=None,
                priority=None,
                month=None,
                include_history=False,
                limit=50,
                offset=0,
                db_pool=mock_db_pool,
                current_user=admin_user,
            )
        assert isinstance(result, list)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("smart", "available", "expect_in", "expect_not_in", "expect_params"),
        [
            ("clause", True, "AND SMART($3::text)", "ILIKE", "acme"),
            (None, True, "c.full_name ILIKE $3", "SMART", "%5\\%%"),
            ("unused", False, "c.full_name ILIKE $3", "SMART", "%5\\%%"),
        ],
    )
    async def test_list_search_paths(
        self,
        mock_db_pool: MagicMock,
        mock_db_conn: AsyncMock,
        admin_user: dict,
        smart: Any,
        available: bool,
        expect_in: str,
        expect_not_in: str,
        expect_params: str,
    ) -> None:
        from backend.app.routers.crm_practices import list_practices
        from backend.services.crm.entity_search import EntitySearch

        mock_db_conn.fetch = AsyncMock(return_value=[])
        built = EntitySearch(" AND SMART($3::text)", ["acme"], 4) if smart == "clause" else None
        build = AsyncMock(return_value=built)
        with (
            patch("backend.app.routers.crm_practices.process_assignees", return_value=None),
            patch(
                "backend.app.routers.crm_practices.smart_search_available",
                AsyncMock(return_value=available),
            ),
            patch("backend.app.routers.crm_practices.build_practice_search", build),
        ):
            result = await list_practices(
                client_id=None,
                status="inquiry",
                assigned_to=None,
                practice_type=None,
                priority=None,
                month=None,
                search="5%" if smart != "clause" else "Acme",
                include_history=False,
                limit=10,
                offset=0,
                db_pool=mock_db_pool,
                current_user=admin_user,
            )
        assert result == []
        if not available:
            build.assert_not_awaited()
        sql, *params = mock_db_conn.fetch.await_args.args
        assert expect_in in sql
        assert expect_not_in not in sql
        assert params[1:3] == ["inquiry", expect_params]

    @pytest.mark.asyncio
    async def test_list_blank_search_adds_no_clause(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_practices import list_practices

        mock_db_conn.fetch = AsyncMock(return_value=[])
        build = AsyncMock()
        with (
            patch("backend.app.routers.crm_practices.process_assignees", return_value=None),
            patch("backend.app.routers.crm_practices.build_practice_search", build),
        ):
            await list_practices(
                client_id=None,
                status=None,
                assigned_to=None,
                practice_type=None,
                priority=None,
                month=None,
                search="   ",
                include_history=False,
                limit=10,
                offset=0,
                db_pool=mock_db_pool,
                current_user=admin_user,
            )
        build.assert_not_awaited()
        assert "ILIKE" not in mock_db_conn.fetch.await_args.args[0]

    @pytest.mark.asyncio
    async def test_list_with_all_filters(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_practices import list_practices

        mock_db_conn.fetch = AsyncMock(return_value=[])

        with patch("backend.app.routers.crm_practices.process_assignees", return_value=None):
            result = await list_practices(
                client_id=1,
                status="inquiry",
                assigned_to="team@balizero.com",
                practice_type="kitas_sponsor",
                priority="high",
                month="2026-03",
                include_history=False,
                limit=10,
                offset=0,
                db_pool=mock_db_pool,
                current_user=admin_user,
            )
        assert result == []

    @pytest.mark.asyncio
    async def test_list_with_history(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_practices import list_practices

        row = {"id": 5, "status": "on_process"}
        mock_db_conn.fetch = AsyncMock(
            side_effect=[
                [row],  # main query
                [],  # history query
            ]
        )

        with patch("backend.app.routers.crm_practices.process_assignees", return_value=None):
            result = await list_practices(
                client_id=None,
                status=None,
                assigned_to=None,
                practice_type=None,
                priority=None,
                month=None,
                include_history=True,
                limit=50,
                offset=0,
                db_pool=mock_db_pool,
                current_user=admin_user,
            )
        assert len(result) == 1
        assert result[0].get("status_transitions") == []

    @pytest.mark.asyncio
    async def test_list_rbac_team_user(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, team_user: dict
    ) -> None:
        from backend.app.routers.crm_practices import list_practices

        mock_db_conn.fetch = AsyncMock(return_value=[])

        with patch(
            "backend.app.routers.crm_practices.process_assignees",
            return_value=[team_user["email"]],
        ):
            result = await list_practices(
                client_id=None,
                status=None,
                assigned_to=None,
                practice_type=None,
                priority=None,
                month=None,
                include_history=False,
                limit=50,
                offset=0,
                db_pool=mock_db_pool,
                current_user=team_user,
            )
        assert result == []

    @pytest.mark.asyncio
    async def test_list_non_dict_user(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock
    ) -> None:
        """When called directly and current_user is not a dict, RBAC is skipped."""
        from backend.app.routers.crm_practices import list_practices

        mock_db_conn.fetch = AsyncMock(return_value=[])

        with patch("backend.app.routers.crm_practices.process_assignees", return_value=None):
            result = await list_practices(
                client_id=None,
                status=None,
                assigned_to=None,
                practice_type=None,
                priority=None,
                month=None,
                include_history=False,
                limit=50,
                offset=0,
                db_pool=mock_db_pool,
                current_user="not-a-dict",
            )
        assert result == []

    @pytest.mark.asyncio
    async def test_direct_list_without_staff_identity_cannot_see_records(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock
    ) -> None:
        from backend.app.routers.crm_practices import list_practices

        mock_db_conn.fetch.return_value = []
        assert await list_practices(db_pool=mock_db_pool, current_user=None) == []
        assert [] in mock_db_conn.fetch.call_args.args


# ---------------------------------------------------------------------------
# Endpoint: get_active_practices
# ---------------------------------------------------------------------------


class TestGetActivePractices:
    @pytest.mark.asyncio
    async def test_active_admin(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_practices import get_active_practices

        mock_db_conn.fetch = AsyncMock(return_value=[{"id": 1, "status": "on_process"}])

        with patch("backend.app.routers.crm_practices.process_assignees", return_value=None):
            result = await get_active_practices(
                request=MagicMock(),
                assigned_to=None,
                db_pool=mock_db_pool,
                current_user=admin_user,
            )
        assert len(result) == 1

    @pytest.mark.asyncio
    async def test_active_team_filtered(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, team_user: dict
    ) -> None:
        from backend.app.routers.crm_practices import get_active_practices

        mock_db_conn.fetch = AsyncMock(return_value=[])

        with patch(
            "backend.app.routers.crm_practices.process_assignees",
            return_value=[team_user["email"]],
        ):
            result = await get_active_practices(
                request=MagicMock(),
                assigned_to=None,
                db_pool=mock_db_pool,
                current_user=team_user,
            )
        assert result == []

    @pytest.mark.asyncio
    async def test_active_with_explicit_assigned_to(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_practices import get_active_practices

        mock_db_conn.fetch = AsyncMock(return_value=[])

        with patch("backend.app.routers.crm_practices.process_assignees", return_value=None):
            result = await get_active_practices(
                request=MagicMock(),
                assigned_to="specific@balizero.com",
                db_pool=mock_db_pool,
                current_user=admin_user,
            )
        assert result == []


# ---------------------------------------------------------------------------
# Endpoint: get_upcoming_renewals
# ---------------------------------------------------------------------------


class TestUpcomingRenewals:
    @pytest.mark.asyncio
    async def test_renewals_success(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_practices import get_upcoming_renewals

        mock_db_conn.fetch = AsyncMock(return_value=[{"id": 1, "days_until_expiry": 30}])

        with patch("backend.app.routers.crm_practices.process_assignees", return_value=None):
            result = await get_upcoming_renewals(
                request=MagicMock(),
                days=90,
                db_pool=mock_db_pool,
                current_user=admin_user,
            )
        assert len(result) == 1

    @pytest.mark.asyncio
    async def test_renewals_team_user(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, team_user: dict
    ) -> None:
        from backend.app.routers.crm_practices import get_upcoming_renewals

        mock_db_conn.fetch = AsyncMock(return_value=[])

        with patch(
            "backend.app.routers.crm_practices.process_assignees",
            return_value=[team_user["email"]],
        ):
            result = await get_upcoming_renewals(
                request=MagicMock(),
                days=30,
                db_pool=mock_db_pool,
                current_user=team_user,
            )
        assert result == []


# ---------------------------------------------------------------------------
# Endpoint: get_practice_types_catalog
# ---------------------------------------------------------------------------


class TestPracticeTypesCatalog:
    @pytest.mark.asyncio
    async def test_catalog_success(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_practices import get_practice_types_catalog

        rows = [
            {
                "id": 1,
                "code": "kitas_sponsor",
                "name": "KITAS Sponsor",
                "description": "desc",
                "category": "kitas",
                "base_price": Decimal("10000012"),
                "typical_duration_days": 30,
                "law_code": None,
            },
            {
                "id": 2,
                "code": "pt_pma",
                "name": "PT PMA",
                "description": "desc",
                "category": "company",
                "base_price": None,
                "typical_duration_days": 60,
                "law_code": None,
            },
        ]
        mock_db_conn.fetch = AsyncMock(return_value=rows)

        result = await get_practice_types_catalog(
            db_pool=mock_db_pool,
            current_user=admin_user,
        )
        assert "categories" in result
        assert "total_services" in result
        assert result["total_services"] == 2

    @pytest.mark.asyncio
    async def test_catalog_services_carry_match_terms(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_practices import get_practice_types_catalog

        def row(i: int, code: str, name: str, law_code: str | None) -> dict:
            return {
                "id": i,
                "code": code,
                "name": name,
                "description": "",
                "category": "other",
                "base_price": None,
                "typical_duration_days": None,
                "law_code": law_code,
            }

        mock_db_conn.fetch = AsyncMock(
            return_value=[
                row(1, "visa_zz_one", "ZZ One", "D12"),
                row(2, "ext_d12", "D12 Extension", "D12"),
                row(3, "other_custom", "Custom", None),
            ]
        )
        result = await get_practice_types_catalog(db_pool=mock_db_pool, current_user=admin_user)
        services = {s["code"]: s for c in result["categories"] for s in c["services"]}
        assert services["visa_zz_one"]["match_terms"] == ["zz one", "d12"]
        assert services["ext_d12"]["match_terms"] == []
        assert services["other_custom"]["match_terms"] == []
        assert result["total_services"] == 3

    @pytest.mark.asyncio
    async def test_catalog_empty(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_practices import get_practice_types_catalog

        mock_db_conn.fetch = AsyncMock(return_value=[])

        result = await get_practice_types_catalog(
            db_pool=mock_db_pool,
            current_user=admin_user,
        )
        assert result["categories"] == []
        assert result["total_services"] == 0

    @pytest.mark.asyncio
    async def test_catalog_other_category(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_practices import get_practice_types_catalog

        rows = [
            {
                "id": 1,
                "code": "misc",
                "name": "Misc",
                "description": "",
                "category": None,
                "base_price": None,
                "typical_duration_days": None,
                "law_code": None,
            },
        ]
        mock_db_conn.fetch = AsyncMock(return_value=rows)

        result = await get_practice_types_catalog(
            db_pool=mock_db_pool,
            current_user=admin_user,
        )
        # category=None maps to "other"
        cat_codes = [c["code"] for c in result["categories"]]
        assert "other" in cat_codes


# ---------------------------------------------------------------------------
# Endpoint: get_practice
# ---------------------------------------------------------------------------


class TestGetPractice:
    @pytest.mark.asyncio
    async def test_visible_voa_case_reads_its_stage_without_altering_payment(
        self, mock_db_pool, mock_db_conn, admin_user, practice_row
    ):
        from backend.app.routers.crm_practices import get_practice
        from backend.services.garuda_ops.adapters_pg import CREATED_BY_GARUDA

        record = dict(
            practice_row, practice_type_code="visa_b1_voa", payment_status="paid",
            created_by=CREATED_BY_GARUDA,
        )
        mock_db_conn.fetchrow = AsyncMock(return_value=record)
        with (
            patch("backend.app.routers.crm_practices.process_assignees", return_value=None),
            patch(
                "backend.services.garuda_portal.case_progress.stages_for_cases",
                new=AsyncMock(return_value={1: "refunded"}),
            ) as stages,
        ):
            result = await get_practice(
                request=MagicMock(), practice_id=1, db_pool=mock_db_pool, current_user=admin_user
            )
        stages.assert_awaited_once_with(mock_db_conn, record["client_id"], [1], staff=True)
        assert result["voa_stage"] == "refunded"
        assert result["payment_status"] == "paid" and result["status"] == record["status"]

    @pytest.mark.asyncio
    async def test_get_practice_admin(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict, practice_row: dict
    ) -> None:
        from backend.app.routers.crm_practices import get_practice

        mock_db_conn.fetchrow = AsyncMock(return_value=practice_row)

        with patch("backend.app.routers.crm_practices.process_assignees", return_value=None):
            result = await get_practice(
                request=MagicMock(),
                practice_id=1,
                db_pool=mock_db_pool,
                current_user=admin_user,
            )
        assert result["id"] == 1

    @pytest.mark.asyncio
    async def test_get_practice_not_found(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from fastapi import HTTPException

        from backend.app.routers.crm_practices import get_practice

        mock_db_conn.fetchrow = AsyncMock(return_value=None)

        with patch("backend.app.routers.crm_practices.process_assignees", return_value=None):
            with pytest.raises(HTTPException) as exc_info:
                await get_practice(
                    request=MagicMock(),
                    practice_id=999,
                    db_pool=mock_db_pool,
                    current_user=admin_user,
                )
            assert exc_info.value.status_code == 404

    @pytest.mark.asyncio
    async def test_get_practice_rbac_filtered(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, team_user: dict
    ) -> None:
        from fastapi import HTTPException

        from backend.app.routers.crm_practices import get_practice

        # RBAC filter applied, fetchrow returns None (not visible)
        mock_db_conn.fetchrow = AsyncMock(return_value=None)

        with patch(
            "backend.app.routers.crm_practices.process_assignees",
            return_value=[team_user["email"]],
        ):
            with pytest.raises(HTTPException) as exc_info:
                await get_practice(
                    request=MagicMock(),
                    practice_id=1,
                    db_pool=mock_db_pool,
                    current_user=team_user,
                )
            assert exc_info.value.status_code == 404
        query = mock_db_conn.fetchrow.await_args.args[0]
        assert "LOWER(BTRIM(p.assigned_to)) = ANY($3::text[])" in query
        assert "OR p.created_by" not in query

    @pytest.mark.asyncio
    async def test_get_practice_shows_client_contacts_but_not_nationality_to_non_owner(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, team_user: dict
    ) -> None:
        from backend.app.routers.crm_practices import (
            PRACTICE_CLIENT_NATIONALITY_FIELD,
            get_practice,
        )

        mock_db_conn.fetchrow = AsyncMock(
            return_value={
                "id": 1,
                "created_by": "other@balizero.com",
                "assigned_to": "team@balizero.com",
                "client_lead": "lead@balizero.com",
                "client_name": "Synthetic Client",
                "client_email": "synthetic@example.com",
                "client_phone": "+620000001",
                "client_nationality": "ID",
            }
        )

        with patch(
            "backend.app.routers.crm_practices.process_assignees",
            return_value=[team_user["email"]],
        ):
            result = await get_practice(
                request=MagicMock(),
                practice_id=1,
                db_pool=mock_db_pool,
                current_user=team_user,
            )

        assert result["id"] == 1
        assert result["client_name"] == "Synthetic Client"
        assert result["client_email"] == "synthetic@example.com"
        assert result["client_phone"] == "+620000001"
        assert result["client_lead"] == "lead@balizero.com"
        assert PRACTICE_CLIENT_NATIONALITY_FIELD not in result

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("current_email", "created_by", "client_lead", "owners"),
        [
            (
                "creator@balizero.com",
                " Creator@Balizero.com ",
                "lead@balizero.com",
                ["creator@balizero.com"],
            ),
            (
                "lead@balizero.com",
                "creator@balizero.com",
                " Lead@Balizero.com ",
                ["lead@balizero.com"],
            ),
            ("admin@balizero.com", "creator@balizero.com", "lead@balizero.com", None),
        ],
    )
    async def test_get_practice_keeps_nationality_for_creator_client_lead_and_full_viewers(
        self,
        mock_db_pool: MagicMock,
        mock_db_conn: AsyncMock,
        team_user: dict,
        current_email: str,
        created_by: str,
        client_lead: str,
        owners: list[str] | None,
    ) -> None:
        from backend.app.routers.crm_practices import (
            PRACTICE_CLIENT_NATIONALITY_FIELD,
            get_practice,
        )

        mock_db_conn.fetchrow = AsyncMock(
            return_value={
                "id": 1,
                "created_by": created_by,
                "assigned_to": "assignee@balizero.com",
                "client_lead": client_lead,
                "client_name": "Synthetic Client",
                "client_email": "synthetic@example.com",
                "client_phone": "+620000001",
                "client_nationality": "ID",
            }
        )

        with patch(
            "backend.app.routers.crm_practices.process_assignees",
            return_value=owners,
        ):
            result = await get_practice(
                request=MagicMock(),
                practice_id=1,
                db_pool=mock_db_pool,
                current_user={**team_user, "email": current_email},
            )

        assert result[PRACTICE_CLIENT_NATIONALITY_FIELD] == "ID"
        for field in ("client_name", "client_email", "client_phone", "client_lead"):
            assert field in result

    @pytest.mark.asyncio
    async def test_list_and_detail_return_same_client_contact_fields(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, team_user: dict
    ) -> None:
        from backend.app.routers.crm_practices import (
            PRACTICE_CLIENT_NATIONALITY_FIELD,
            get_practice,
            list_practices,
        )

        contacts = {
            "client_name": "Synthetic Client",
            "client_email": "synthetic@example.com",
            "client_phone": "+620000001",
            "client_lead": "lead@balizero.com",
        }
        detail_row = {
            "id": 1,
            "created_by": "other@balizero.com",
            "assigned_to": "team@balizero.com",
            **contacts,
            "client_nationality": "ID",
        }
        list_row = {
            "id": 1,
            "created_by": "other@balizero.com",
            "assigned_to": "team@balizero.com",
            **contacts,
        }
        mock_db_conn.fetchrow = AsyncMock(return_value=detail_row)
        mock_db_conn.fetch = AsyncMock(return_value=[])  # status history

        with patch(
            "backend.app.routers.crm_practices.process_assignees",
            return_value=[team_user["email"]],
        ):
            detail = await get_practice(
                request=MagicMock(),
                practice_id=1,
                db_pool=mock_db_pool,
                current_user=team_user,
            )

        mock_db_conn.fetch = AsyncMock(return_value=[list_row])
        with patch(
            "backend.app.routers.crm_practices.process_assignees",
            return_value=[team_user["email"]],
        ):
            practices = await list_practices(
                db_pool=mock_db_pool,
                current_user=team_user,
            )

        list_item = practices[0]
        for field, value in contacts.items():
            assert detail[field] == value
            assert list_item[field] == value
        assert PRACTICE_CLIENT_NATIONALITY_FIELD not in detail
        assert PRACTICE_CLIENT_NATIONALITY_FIELD not in list_item
        list_query = mock_db_conn.fetch.await_args.args[0]
        assert "nationality" not in list_query.lower()


# ---------------------------------------------------------------------------
# Open inquiry: create without a service, gate on leaving inquiry
# ---------------------------------------------------------------------------


class TestOpenInquiry:
    @pytest.mark.asyncio
    async def test_create_without_service_uses_placeholder_type(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        """No practice_type_code → the row is created against `open_inquiry`."""
        from backend.app.routers.crm_practices import PracticeCreate, create_practice
        from backend.services.crm.practice_state_machine import OPEN_INQUIRY_TYPE_CODE

        practice = PracticeCreate(client_id=42)
        with pytest.raises(HTTPException) as exc_info:
            # First fetchrow = practice type lookup. Returning None makes the
            # handler 404 right after the lookup, which is enough to observe
            # WHICH code it resolved without simulating the full insert.
            mock_db_conn.fetchrow = AsyncMock(return_value=None)
            await create_practice(
                request=MagicMock(),
                practice=practice,
                background_tasks=MagicMock(),
                db_pool=mock_db_pool,
                current_user=admin_user,
            )
        assert exc_info.value.status_code == 503
        lookup_args = mock_db_conn.fetchrow.call_args_list[0].args
        assert lookup_args[1] == OPEN_INQUIRY_TYPE_CODE
        assert "migration 311" in exc_info.value.detail

    @pytest.mark.asyncio
    async def test_create_without_service_refused_past_inquiry(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_practices import PracticeCreate, create_practice

        practice = PracticeCreate(client_id=42, status="waiting_documents")
        with pytest.raises(HTTPException) as exc_info:
            await create_practice(
                request=MagicMock(),
                practice=practice,
                background_tasks=MagicMock(),
                db_pool=mock_db_pool,
                current_user=admin_user,
            )
        assert exc_info.value.status_code == 400
        assert "practice_type_code is required" in exc_info.value.detail
        mock_db_conn.fetchrow.assert_not_called()

    @pytest.mark.asyncio
    async def test_update_to_waiting_documents_blocked_on_placeholder(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_practices import PracticeUpdate, update_practice

        old_row = {
            "status": "inquiry",
            "client_id": 42,
            "client_visible": True,
            "created_by": "admin@balizero.com",
            "assigned_to": "team@balizero.com",
            "practice_type_code": "open_inquiry",
        }
        mock_db_conn.fetchrow = AsyncMock(return_value=old_row)
        mock_db_conn.execute = AsyncMock(return_value=None)

        with (
            patch("backend.app.routers.crm_practices.is_crm_admin", return_value=True),
            pytest.raises(HTTPException) as exc_info,
        ):
            await update_practice(
                request=MagicMock(),
                practice_id=1,
                updates=PracticeUpdate(status="waiting_documents"),
                db_pool=mock_db_pool,
                current_user=admin_user,
            )
        assert exc_info.value.status_code == 400
        assert "select a service" in exc_info.value.detail
        # The UPDATE itself runs through conn.fetchrow(...RETURNING...), so the
        # only fetchrow call allowed here is the old-row read.
        assert mock_db_conn.fetchrow.call_count == 1

    @pytest.mark.asyncio
    async def test_update_sets_service_and_advances_in_one_patch(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        """practice_type_code in the same PATCH satisfies the gate and is
        written as practice_type_id (never as a raw column)."""
        from backend.app.routers.crm_practices import PracticeUpdate, update_practice

        old_row = {
            "status": "inquiry",
            "client_id": 42,
            "client_visible": True,
            "created_by": "admin@balizero.com",
            "assigned_to": "team@balizero.com",
            "practice_type_code": "open_inquiry",
        }
        type_row = {"id": 24, "base_price": None}
        canonical_row = {
            "id": 1,
            "status": "waiting_documents",
            "client_visible": True,
            "practice_type_id": 24,
            "client_id": 42,
            "practice_type_code": "kitas_working_onshore",
            "practice_type_name": "Working KITAS (Altus/Onshore)",
            "completion_date": None,
        }
        mock_db_conn.fetchrow = AsyncMock(side_effect=[old_row, type_row, canonical_row])
        mock_db_conn.execute = AsyncMock(return_value=None)

        with (
            patch("backend.app.routers.crm_practices.is_crm_admin", return_value=True),
            patch("backend.app.routers.crm_practices.invalidate_cache", new=AsyncMock()),
            patch("backend.app.routers.crm_practices.to_jsonb", return_value="{}"),
        ):
            result = await update_practice(
                request=MagicMock(),
                practice_id=1,
                updates=PracticeUpdate(
                    status="waiting_documents",
                    practice_type_code="kitas_working_onshore",
                ),
                db_pool=mock_db_pool,
                current_user=admin_user,
            )

        assert result["practice_type_code"] == "kitas_working_onshore"
        type_lookup = mock_db_conn.fetchrow.call_args_list[1].args
        assert "FROM practice_types" in type_lookup[0]
        assert type_lookup[1] == "kitas_working_onshore"
        update_sql = mock_db_conn.fetchrow.call_args_list[2].args[0]
        assert "practice_type_id = $" in update_sql
        assert "practice_type_code = $" not in update_sql

    @pytest.mark.asyncio
    async def test_update_unknown_service_is_404(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_practices import PracticeUpdate, update_practice

        old_row = {
            "status": "inquiry",
            "client_id": 42,
            "client_visible": True,
            "created_by": "admin@balizero.com",
            "assigned_to": "team@balizero.com",
            "practice_type_code": "open_inquiry",
        }
        mock_db_conn.fetchrow = AsyncMock(side_effect=[old_row, None])

        with (
            patch("backend.app.routers.crm_practices.is_crm_admin", return_value=True),
            pytest.raises(HTTPException) as exc_info,
        ):
            await update_practice(
                request=MagicMock(),
                practice_id=1,
                updates=PracticeUpdate(practice_type_code="nope"),
                db_pool=mock_db_pool,
                current_user=admin_user,
            )
        assert exc_info.value.status_code == 404

    @pytest.mark.asyncio
    async def test_update_cannot_regress_live_practice_to_placeholder(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        """A PATCH with only practice_type_code='open_inquiry' (no status change)
        must be refused on any practice past inquiry — the status gate alone
        would not fire (spalla finding 1)."""
        from backend.app.routers.crm_practices import PracticeUpdate, update_practice

        old_row = {
            "status": "on_process",
            "client_id": 42,
            "client_visible": True,
            "created_by": "admin@balizero.com",
            "assigned_to": "team@balizero.com",
            "quoted_price": Decimal("10000012"),
            "practice_type_code": "kitas_working_onshore",
        }
        mock_db_conn.fetchrow = AsyncMock(return_value=old_row)

        with (
            patch("backend.app.routers.crm_practices.is_crm_admin", return_value=True),
            pytest.raises(HTTPException) as exc_info,
        ):
            await update_practice(
                request=MagicMock(),
                practice_id=1,
                updates=PracticeUpdate(practice_type_code="open_inquiry"),
                db_pool=mock_db_pool,
                current_user=admin_user,
            )
        assert exc_info.value.status_code == 400
        assert "only inquiry/cancelled" in exc_info.value.detail
        assert mock_db_conn.fetchrow.call_count == 1

    @pytest.mark.asyncio
    async def test_update_service_backfills_quoted_price_from_base_price(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        """An open inquiry has quoted_price NULL; choosing a service with a
        base_price must back-fill it so the invoice step never sees NULL
        (spalla finding 2). An explicit quoted_price in the same PATCH wins."""
        from backend.app.routers.crm_practices import PracticeUpdate, update_practice

        old_row = {
            "status": "inquiry",
            "client_id": 42,
            "client_visible": True,
            "created_by": "admin@balizero.com",
            "assigned_to": "team@balizero.com",
            "quoted_price": None,
            "practice_type_code": "open_inquiry",
        }
        type_row = {"id": 24, "base_price": Decimal("36000000")}
        canonical_row = {
            "id": 1,
            "status": "inquiry",
            "client_visible": True,
            "practice_type_id": 24,
            "client_id": 42,
            "practice_type_code": "kitas_working_onshore",
            "quoted_price": Decimal("36000000"),
            "completion_date": None,
        }
        mock_db_conn.fetchrow = AsyncMock(side_effect=[old_row, type_row, canonical_row])

        with (
            patch("backend.app.routers.crm_practices.is_crm_admin", return_value=True),
            patch("backend.app.routers.crm_practices.invalidate_cache", new=AsyncMock()),
            patch("backend.app.routers.crm_practices.to_jsonb", return_value="{}"),
        ):
            await update_practice(
                request=MagicMock(),
                practice_id=1,
                updates=PracticeUpdate(practice_type_code="kitas_working_onshore"),
                db_pool=mock_db_pool,
                current_user=admin_user,
            )

        update_sql, *update_params = mock_db_conn.fetchrow.call_args_list[2].args
        assert "practice_type_id = $1" in update_sql
        assert "quoted_price = COALESCE(quoted_price, $2)" in update_sql
        assert update_params[0] == 24
        assert update_params[1] == Decimal("36000000")

    @pytest.mark.asyncio
    async def test_update_explicit_null_quoted_price_is_rejected_not_backfilled(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        """codex finding: an explicit quoted_price: null next to a service pick
        must not slip past the back-fill and leave the price NULL — it is
        refused (quoted_price is not a clearable field) before any SQL."""
        from backend.app.routers.crm_practices import PracticeUpdate, update_practice

        old_row = {
            "status": "inquiry",
            "client_id": 42,
            "client_visible": True,
            "created_by": "admin@balizero.com",
            "assigned_to": "team@balizero.com",
            "quoted_price": None,
            "practice_type_code": "open_inquiry",
        }
        type_row = {"id": 24, "base_price": Decimal("36000000")}
        mock_db_conn.fetchrow = AsyncMock(side_effect=[old_row, type_row])

        with (
            patch("backend.app.routers.crm_practices.is_crm_admin", return_value=True),
            pytest.raises(HTTPException) as exc_info,
        ):
            await update_practice(
                request=MagicMock(),
                practice_id=1,
                updates=PracticeUpdate(
                    practice_type_code="kitas_working_onshore", quoted_price=None
                ),
                db_pool=mock_db_pool,
                current_user=admin_user,
            )
        assert exc_info.value.status_code == 400
        assert "quoted_price cannot be null" in exc_info.value.detail
        assert mock_db_conn.fetchrow.call_count == 2  # old row + type lookup, no UPDATE

    @pytest.mark.asyncio
    async def test_catalog_hides_placeholder(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_practices import get_practice_types_catalog
        from backend.services.crm.practice_state_machine import OPEN_INQUIRY_TYPE_CODE

        mock_db_conn.fetch = AsyncMock(return_value=[])
        await get_practice_types_catalog(db_pool=mock_db_pool, current_user=admin_user)
        sql, code = mock_db_conn.fetch.call_args.args
        assert "code <> $1" in sql
        assert code == OPEN_INQUIRY_TYPE_CODE


# ---------------------------------------------------------------------------
# Endpoint: update_practice
# ---------------------------------------------------------------------------


class TestUpdatePractice:
    @pytest.mark.asyncio
    async def test_update_status_admin(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_practices import PracticeUpdate, update_practice

        old_row = {
            "status": "inquiry",
            "client_id": 42,
            "client_visible": True,
            "created_by": "admin@balizero.com",
            "assigned_to": "team@balizero.com",
        }
        canonical_row = {
            "id": 1,
            "status": "waiting_documents",
            "client_visible": True,
            "practice_type_id": 10,
            "client_id": 42,
            "practice_type_code": "ext_b1_voa",
            "practice_type_name": "B1 Visa on Arrival",
            "completion_date": None,
        }
        mock_db_conn.fetchrow = AsyncMock(side_effect=[old_row, canonical_row])
        mock_db_conn.execute = AsyncMock(return_value=None)

        updates = PracticeUpdate(status="waiting_documents")

        with (
            patch("backend.app.routers.crm_practices.is_crm_admin", return_value=True),
            patch("backend.app.routers.crm_practices.validate_transition"),
            patch("backend.app.routers.crm_practices.invalidate_cache", new=AsyncMock()),
            patch("backend.app.routers.crm_practices.to_jsonb", return_value="{}"),
        ):
            result = await update_practice(
                request=MagicMock(),
                practice_id=1,
                updates=updates,
                db_pool=mock_db_pool,
                current_user=admin_user,
            )
        assert result["status"] == "waiting_documents"
        assert result["practice_type_code"] == "ext_b1_voa"

    @pytest.mark.asyncio
    async def test_update_returns_canonical_joined_row_and_clears_nullable_fields(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_practices import PracticeUpdate, update_practice

        old_row = {
            "status": "on_process",
            "client_id": 42,
            "client_visible": True,
            "created_by": "admin@balizero.com",
            "assigned_to": "team@balizero.com",
            "start_date": datetime(2026, 7, 1, tzinfo=timezone.utc),
            "completion_date": None,
            "discount_amount": None,
            "metadata": {},
            "quoted_price": Decimal("10000012"),
        }
        canonical_row = {
            "id": 1,
            "status": "on_process",
            "client_visible": True,
            "practice_type_id": 10,
            "client_id": 42,
            "assigned_to": None,
            "start_date": None,
            "client_name": "Synthetic Client",
            "client_email": "synthetic@example.com",
            "client_phone": "+620000001",
            "client_lead": "lead@balizero.com",
            "practice_type_code": "ext_b1_voa",
            "practice_type_name": "B1 Visa on Arrival",
            "required_documents": [],
        }
        mock_db_conn.fetchrow = AsyncMock(side_effect=[old_row, canonical_row])
        mock_db_conn.execute = AsyncMock(return_value=None)
        invalidate_cache_mock = AsyncMock()

        updates = PracticeUpdate(assigned_to=None, start_date=None)

        with (
            patch("backend.app.routers.crm_practices.is_crm_admin", return_value=True),
            patch(
                "backend.app.routers.crm_practices.invalidate_cache",
                new=invalidate_cache_mock,
            ),
            patch("backend.app.routers.crm_practices.to_jsonb", return_value="{}"),
        ):
            result = await update_practice(
                request=MagicMock(),
                practice_id=1,
                updates=updates,
                db_pool=mock_db_pool,
                current_user=admin_user,
            )

        update_query = mock_db_conn.fetchrow.await_args_list[1].args[0]
        update_params = mock_db_conn.fetchrow.await_args_list[1].args[1:]
        assert "assigned_to = $1" in update_query
        assert "start_date = $2" in update_query
        assert update_params[:2] == (None, None)
        assert result["assigned_to"] is None
        assert result["start_date"] is None
        assert result["client_name"] == "Synthetic Client"
        assert result["client_email"] == "synthetic@example.com"
        assert result["client_phone"] == "+620000001"
        assert result["client_lead"] == "lead@balizero.com"
        assert result["practice_type_code"] == "ext_b1_voa"
        assert "WITH updated AS" in update_query
        assert "LEFT JOIN practice_types" in update_query
        invalidate_cache_mock.assert_any_await("zantara:crm_practices_revenue_growth:*")

    @pytest.mark.asyncio
    async def test_update_assignee_receives_client_contacts_without_nationality(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, team_user: dict
    ) -> None:
        from backend.app.routers.crm_practices import (
            PRACTICE_CLIENT_NATIONALITY_FIELD,
            PracticeUpdate,
            update_practice,
        )

        old_row = {
            "status": "inquiry",
            "client_id": 42,
            "client_visible": True,
            "created_by": "creator@balizero.com",
            "assigned_to": "team@balizero.com",
            "client_lead": "lead@balizero.com",
        }
        canonical_row = {
            "id": 1,
            "status": "inquiry",
            "priority": "high",
            "client_id": 42,
            "client_visible": True,
            "client_name": "Synthetic Client",
            "client_email": "synthetic@example.com",
            "client_phone": "+620000001",
            "client_lead": "lead@balizero.com",
            "practice_type_code": "ext_b1_voa",
        }
        mock_db_conn.fetchrow = AsyncMock(side_effect=[old_row, canonical_row])
        mock_db_conn.execute = AsyncMock(return_value=None)

        with (
            patch("backend.app.routers.crm_practices.is_crm_admin", return_value=False),
            patch("backend.app.routers.crm_practices.invalidate_cache", new=AsyncMock()),
            patch("backend.app.routers.crm_practices.to_jsonb", return_value="{}"),
        ):
            result = await update_practice(
                request=MagicMock(),
                practice_id=1,
                updates=PracticeUpdate(priority="high"),
                db_pool=mock_db_pool,
                current_user=team_user,
            )

        assert result["practice_type_code"] == "ext_b1_voa"
        assert result["client_name"] == "Synthetic Client"
        assert result["client_email"] == "synthetic@example.com"
        assert result["client_phone"] == "+620000001"
        assert result["client_lead"] == "lead@balizero.com"
        assert PRACTICE_CLIENT_NATIONALITY_FIELD not in result

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("current_email", "created_by", "assigned_to", "client_lead"),
        [
            (
                "creator@balizero.com",
                "creator@balizero.com",
                "other@balizero.com",
                "lead@balizero.com",
            ),
            (
                "lead@balizero.com",
                "creator@balizero.com",
                "lead@balizero.com",
                "lead@balizero.com",
            ),
        ],
    )
    async def test_update_creator_and_client_lead_keep_client_contact_fields(
        self,
        mock_db_pool: MagicMock,
        mock_db_conn: AsyncMock,
        team_user: dict,
        current_email: str,
        created_by: str,
        assigned_to: str,
        client_lead: str,
    ) -> None:
        from backend.app.routers.crm_practices import (
            PRACTICE_CLIENT_NATIONALITY_FIELD,
            PracticeUpdate,
            update_practice,
        )

        current_user = {**team_user, "email": current_email}
        old_row = {
            "status": "inquiry",
            "client_id": 42,
            "client_visible": True,
            "created_by": created_by,
            "assigned_to": assigned_to,
            "client_lead": client_lead,
        }
        canonical_row = {
            "id": 1,
            "status": "inquiry",
            "priority": "high",
            "client_id": 42,
            "client_visible": True,
            "client_name": "Synthetic Client",
            "client_email": "synthetic@example.com",
            "client_phone": "+620000001",
            "client_lead": client_lead,
            "practice_type_code": "ext_b1_voa",
        }
        mock_db_conn.fetchrow = AsyncMock(side_effect=[old_row, canonical_row])
        mock_db_conn.execute = AsyncMock(return_value=None)

        with (
            patch("backend.app.routers.crm_practices.is_crm_admin", return_value=False),
            patch("backend.app.routers.crm_practices.invalidate_cache", new=AsyncMock()),
            patch("backend.app.routers.crm_practices.to_jsonb", return_value="{}"),
        ):
            result = await update_practice(
                request=MagicMock(),
                practice_id=1,
                updates=PracticeUpdate(priority="high"),
                db_pool=mock_db_pool,
                current_user=current_user,
            )

        assert result["client_name"] == "Synthetic Client"
        assert result["client_email"] == "synthetic@example.com"
        assert result["client_phone"] == "+620000001"
        assert result["client_lead"] == client_lead
        assert PRACTICE_CLIENT_NATIONALITY_FIELD not in result

    @pytest.mark.asyncio
    async def test_update_applies_explicit_null_to_nullable_fields(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_practices import PracticeUpdate, update_practice

        old_row = {
            "status": "on_process",
            "client_id": 42,
            "client_visible": True,
            "created_by": "admin@balizero.com",
            "assigned_to": "team@balizero.com",
        }
        canonical_row = {
            "id": 1,
            "status": "on_process",
            "client_id": 42,
            "notes": None,
            "expiry_date": None,
        }
        mock_db_conn.fetchrow = AsyncMock(side_effect=[old_row, canonical_row])
        mock_db_conn.execute = AsyncMock(return_value=None)

        with (
            patch("backend.app.routers.crm_practices.is_crm_admin", return_value=True),
            patch("backend.app.routers.crm_practices.invalidate_cache", new=AsyncMock()),
            patch("backend.app.routers.crm_practices.to_jsonb", return_value="{}"),
        ):
            result = await update_practice(
                request=MagicMock(),
                practice_id=1,
                updates=PracticeUpdate(notes=None, expiry_date=None),
                db_pool=mock_db_pool,
                current_user=admin_user,
            )

        update_query = mock_db_conn.fetchrow.await_args_list[1].args[0]
        update_params = mock_db_conn.fetchrow.await_args_list[1].args[1:]
        assert "expiry_date = $1" in update_query
        assert "notes = $2" in update_query
        assert update_params[:2] == (None, None)
        assert result["notes"] is None
        assert result["expiry_date"] is None

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "field",
        [
            "status",
            "priority",
            "quoted_price",
            "discount_amount",
            "discount_reason",
            "actual_price",
            "payment_status",
            "paid_amount",
            "client_visible",
            "documents",
            "missing_documents",
        ],
    )
    async def test_update_rejects_null_for_non_clearable_fields(
        self,
        mock_db_pool: MagicMock,
        mock_db_conn: AsyncMock,
        admin_user: dict,
        field: str,
    ) -> None:
        from fastapi import HTTPException

        from backend.app.routers.crm_practices import PracticeUpdate, update_practice

        mock_db_conn.fetchrow = AsyncMock(
            return_value={
                "status": "inquiry",
                "client_id": 42,
                "client_visible": True,
                "created_by": "admin@balizero.com",
                "assigned_to": "team@balizero.com",
            }
        )

        with (
            patch("backend.app.routers.crm_practices.is_crm_admin", return_value=True),
        ):
            with pytest.raises(HTTPException) as exc_info:
                await update_practice(
                    request=MagicMock(),
                    practice_id=1,
                    updates=PracticeUpdate(**{field: None}),
                    db_pool=mock_db_pool,
                    current_user=admin_user,
                )

        assert exc_info.value.status_code == 400
        assert exc_info.value.detail == f"{field} cannot be null"

    @pytest.mark.asyncio
    async def test_update_no_fields(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from fastapi import HTTPException

        from backend.app.routers.crm_practices import PracticeUpdate, update_practice

        old_row = {
            "status": "inquiry",
            "client_id": 42,
            "client_visible": True,
            "created_by": "admin@balizero.com",
            "assigned_to": "team@balizero.com",
        }
        mock_db_conn.fetchrow = AsyncMock(return_value=old_row)

        updates = PracticeUpdate()

        with (
            patch("backend.app.routers.crm_practices.is_crm_admin", return_value=True),
        ):
            with pytest.raises(HTTPException) as exc_info:
                await update_practice(
                    request=MagicMock(),
                    practice_id=1,
                    updates=updates,
                    db_pool=mock_db_pool,
                    current_user=admin_user,
                )
            assert exc_info.value.status_code == 400

    @pytest.mark.asyncio
    async def test_update_non_admin_forbidden(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, team_user: dict
    ) -> None:
        from fastapi import HTTPException

        from backend.app.routers.crm_practices import PracticeUpdate, update_practice

        old_row = {
            "status": "inquiry",
            "client_id": 42,
            "client_visible": True,
            "created_by": "other@balizero.com",
            "assigned_to": "other@balizero.com",
        }
        mock_db_conn.fetchrow = AsyncMock(return_value=old_row)

        updates = PracticeUpdate(status="on_process")

        with (
            patch("backend.app.routers.crm_practices.is_crm_admin", return_value=False),
        ):
            with pytest.raises(HTTPException) as exc_info:
                await update_practice(
                    request=MagicMock(),
                    practice_id=1,
                    updates=updates,
                    db_pool=mock_db_pool,
                    current_user=team_user,
                )
            assert exc_info.value.status_code == 403

    @pytest.mark.asyncio
    async def test_update_invalid_transition(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from fastapi import HTTPException

        from backend.app.routers.crm_practices import PracticeUpdate, update_practice
        from backend.services.crm.practice_state_machine import InvalidTransitionError

        old_row = {
            "status": "inquiry",
            "client_id": 42,
            "client_visible": True,
            "created_by": "admin@balizero.com",
            "assigned_to": "team@balizero.com",
        }
        mock_db_conn.fetchrow = AsyncMock(return_value=old_row)

        updates = PracticeUpdate(status="sending_invoice")

        with (
            patch("backend.app.routers.crm_practices.is_crm_admin", return_value=True),
            patch(
                "backend.app.routers.crm_practices.validate_transition",
                side_effect=InvalidTransitionError("inquiry", "sending_invoice", "bad"),
            ),
        ):
            with pytest.raises(HTTPException) as exc_info:
                await update_practice(
                    request=MagicMock(),
                    practice_id=1,
                    updates=updates,
                    db_pool=mock_db_pool,
                    current_user=admin_user,
                )
            assert exc_info.value.status_code == 400
            assert "Invalid status transition" in exc_info.value.detail

    @pytest.mark.asyncio
    async def test_update_not_found(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from fastapi import HTTPException

        from backend.app.routers.crm_practices import PracticeUpdate, update_practice

        old_row = {
            "status": "inquiry",
            "client_id": 42,
            "client_visible": True,
            "created_by": "admin@balizero.com",
            "assigned_to": "team@balizero.com",
        }
        mock_db_conn.fetchrow = AsyncMock(side_effect=[old_row, None])
        mock_db_conn.execute = AsyncMock(return_value=None)

        updates = PracticeUpdate(priority="high")

        with (
            patch("backend.app.routers.crm_practices.is_crm_admin", return_value=True),
            patch("backend.app.routers.crm_practices.to_jsonb", return_value="{}"),
        ):
            with pytest.raises(HTTPException) as exc_info:
                await update_practice(
                    request=MagicMock(),
                    practice_id=999,
                    updates=updates,
                    db_pool=mock_db_pool,
                    current_user=admin_user,
                )
            assert exc_info.value.status_code == 404


# ---------------------------------------------------------------------------
# Endpoint: delete_practice
# ---------------------------------------------------------------------------


class TestDeletePractice:
    @pytest.mark.asyncio
    async def test_delete_admin(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_practices import delete_practice

        mock_db_conn.fetchrow = AsyncMock(
            side_effect=[
                {"created_by": "someone", "assigned_to": "someone", "status": "on_process"},
                {"id": 1},
            ]
        )
        mock_db_conn.execute = AsyncMock(return_value=None)

        with (
            patch("backend.app.routers.crm_practices.is_crm_admin", return_value=True),
            patch("backend.app.routers.crm_practices.invalidate_cache", new=AsyncMock()),
        ):
            result = await delete_practice(
                request=MagicMock(),
                practice_id=1,
                db_pool=mock_db_pool,
                current_user=admin_user,
            )
        assert result["success"] is True

    @pytest.mark.asyncio
    async def test_delete_invalidates_stats_and_growth_caches(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_practices import delete_practice

        mock_db_conn.fetchrow = AsyncMock(
            side_effect=[
                {"created_by": "someone", "assigned_to": "someone", "status": "on_process"},
                {"id": 1},
            ]
        )
        mock_db_conn.execute = AsyncMock(return_value=None)
        invalidate_cache_mock = AsyncMock()

        with (
            patch("backend.app.routers.crm_practices.is_crm_admin", return_value=True),
            patch(
                "backend.app.routers.crm_practices.invalidate_cache",
                new=invalidate_cache_mock,
            ),
        ):
            result = await delete_practice(
                request=MagicMock(),
                practice_id=1,
                db_pool=mock_db_pool,
                current_user=admin_user,
            )

        assert result["success"] is True
        # Deleting sets status to 'cancelled', which feeds the growth query as
        # much as the stats one: both namespaces must be dropped, exactly the
        # pair update_practice invalidates.
        invalidate_cache_mock.assert_any_await("zantara:crm_practices_stats:*")
        invalidate_cache_mock.assert_any_await("zantara:crm_practices_revenue_growth:*")

    @pytest.mark.asyncio
    async def test_delete_not_found(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from fastapi import HTTPException

        from backend.app.routers.crm_practices import delete_practice

        mock_db_conn.fetchrow = AsyncMock(return_value=None)

        with pytest.raises(HTTPException) as exc_info:
            await delete_practice(
                request=MagicMock(),
                practice_id=999,
                db_pool=mock_db_pool,
                current_user=admin_user,
            )
        assert exc_info.value.status_code == 404

    @pytest.mark.asyncio
    async def test_delete_non_admin_forbidden(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, team_user: dict
    ) -> None:
        from fastapi import HTTPException

        from backend.app.routers.crm_practices import delete_practice

        mock_db_conn.fetchrow = AsyncMock(
            return_value={
                "created_by": "other@balizero.com",
                "assigned_to": "other@balizero.com",
                "status": "on_process",
            }
        )

        with patch("backend.app.routers.crm_practices.is_crm_admin", return_value=False):
            with pytest.raises(HTTPException) as exc_info:
                await delete_practice(
                    request=MagicMock(),
                    practice_id=1,
                    db_pool=mock_db_pool,
                    current_user=team_user,
                )
            assert exc_info.value.status_code == 403

    @pytest.mark.asyncio
    async def test_delete_non_admin_owner_allowed(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, team_user: dict
    ) -> None:
        from backend.app.routers.crm_practices import delete_practice

        mock_db_conn.fetchrow = AsyncMock(
            side_effect=[
                {"created_by": "team@balizero.com", "assigned_to": None, "status": "on_process"},
                {"id": 1},
            ]
        )
        mock_db_conn.execute = AsyncMock(return_value=None)

        with (
            patch("backend.app.routers.crm_practices.is_crm_admin", return_value=False),
            patch("backend.app.routers.crm_practices.invalidate_cache", new=AsyncMock()),
        ):
            result = await delete_practice(
                request=MagicMock(),
                practice_id=1,
                db_pool=mock_db_pool,
                current_user=team_user,
            )
        assert result["success"] is True


# ---------------------------------------------------------------------------
# Endpoint: add_document_to_practice
# ---------------------------------------------------------------------------


class TestAddDocument:
    @pytest.mark.asyncio
    async def test_add_document_success(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_practices import add_document_to_practice

        mock_db_conn.fetchrow = AsyncMock(return_value={"documents": []})
        mock_db_conn.execute = AsyncMock(return_value=None)

        with patch("backend.app.routers.crm_practices.invalidate_cache", new=AsyncMock()):
            result = await add_document_to_practice(
                request=MagicMock(),
                practice_id=1,
                document_name="Passport Copy",
                drive_file_id="drive12345",
                uploaded_by="team@balizero.com",
                db_pool=mock_db_pool,
                current_user=admin_user,
            )
        assert result["success"] is True
        assert result["document"]["name"] == "Passport Copy"

    @pytest.mark.asyncio
    async def test_add_document_not_found(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from fastapi import HTTPException

        from backend.app.routers.crm_practices import add_document_to_practice

        mock_db_conn.fetchrow = AsyncMock(return_value=None)

        with pytest.raises(HTTPException) as exc_info:
            await add_document_to_practice(
                request=MagicMock(),
                practice_id=999,
                document_name="Test",
                drive_file_id="drive12345",
                uploaded_by="v@b.com",
                db_pool=mock_db_pool,
                current_user=admin_user,
            )
        assert exc_info.value.status_code == 404

    # -- crm-mutation-scope (2026-08-25): RBAC gate --------------------------
    # add_document_to_practice had NO scope check at all before this fix
    # (reconciliation F7). These tests prove the admin-or-owner gate now
    # mirrors update_practice's proven pattern.

    @pytest.mark.asyncio
    async def test_add_document_owner_created_by_allowed(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, team_user: dict
    ) -> None:
        """INNOCENCE: the practice's creator (non-admin) may add documents."""
        from backend.app.routers.crm_practices import add_document_to_practice

        mock_db_conn.fetchrow = AsyncMock(
            return_value={
                "documents": [],
                "created_by": team_user["email"],
                "assigned_to": "someone-else@balizero.com",
            }
        )
        mock_db_conn.execute = AsyncMock(return_value=None)

        with patch("backend.app.routers.crm_practices.invalidate_cache", new=AsyncMock()):
            result = await add_document_to_practice(
                request=MagicMock(),
                practice_id=1,
                document_name="Passport Copy",
                drive_file_id="drive12345",
                uploaded_by=team_user["email"],
                db_pool=mock_db_pool,
                current_user=team_user,
            )
        assert result["success"] is True
        mock_db_conn.execute.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_add_document_owner_assigned_to_allowed(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, team_user: dict
    ) -> None:
        """INNOCENCE: the practice's assignee (non-admin) may add documents."""
        from backend.app.routers.crm_practices import add_document_to_practice

        mock_db_conn.fetchrow = AsyncMock(
            return_value={
                "documents": [],
                "created_by": "someone-else@balizero.com",
                "assigned_to": team_user["email"],
            }
        )
        mock_db_conn.execute = AsyncMock(return_value=None)

        with patch("backend.app.routers.crm_practices.invalidate_cache", new=AsyncMock()):
            result = await add_document_to_practice(
                request=MagicMock(),
                practice_id=1,
                document_name="Passport Copy",
                drive_file_id="drive12345",
                uploaded_by=team_user["email"],
                db_pool=mock_db_pool,
                current_user=team_user,
            )
        assert result["success"] is True
        mock_db_conn.execute.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_add_document_denied_non_owner(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, team_user: dict, caplog
    ) -> None:
        """GUILT: a non-admin who neither created nor is assigned to the
        practice gets 403, no write happens, and the attempt is logged
        (auditable) — the exact gap the reconciliation found."""
        import logging

        from fastapi import HTTPException

        from backend.app.routers.crm_practices import add_document_to_practice

        mock_db_conn.fetchrow = AsyncMock(
            return_value={
                "documents": [],
                "created_by": "owner@balizero.com",
                "assigned_to": "other-owner@balizero.com",
            }
        )
        mock_db_conn.execute = AsyncMock(return_value=None)

        with caplog.at_level(logging.WARNING, logger="backend.app.routers.crm_practices"):
            with pytest.raises(HTTPException) as exc_info:
                await add_document_to_practice(
                    request=MagicMock(),
                    practice_id=1,
                    document_name="Passport Copy",
                    drive_file_id="drive12345",
                    uploaded_by=team_user["email"],
                    db_pool=mock_db_pool,
                    current_user=team_user,
                )
        assert exc_info.value.status_code == 403
        mock_db_conn.execute.assert_not_awaited()
        assert any("crm.rbac_practice_write_denied" in r.message for r in caplog.records)


# ---------------------------------------------------------------------------
# update_required_document — RBAC gate (crm-mutation-scope, 2026-08-25)
# ---------------------------------------------------------------------------
# update_required_document had NO scope check at all before this fix
# (reconciliation F7: it is the backing route for the bot's would-be
# `mark_document_received` tool). These tests prove the admin-or-owner
# gate now mirrors update_practice's proven pattern.


class TestUpdateRequiredDocument:
    @pytest.mark.asyncio
    async def test_update_required_document_admin_allowed(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_practices import (
            RequiredDocumentUpdate,
            update_required_document,
        )

        practice_row = {"created_by": "owner@balizero.com", "assigned_to": "other@balizero.com"}
        doc_row = {
            "id": 5,
            "practice_id": 1,
            "document_type": "passport",
            "document_label": "Passport",
            "description": None,
            "is_required": True,
            "uploaded_by_client": False,
            "uploaded_file_id": None,
            "uploaded_at": None,
            "client_notes": None,
            "team_member_notes": None,
            "status": "verified",
            "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
            "updated_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
        }
        mock_db_conn.fetchrow = AsyncMock(side_effect=[practice_row, doc_row])

        with patch("backend.app.routers.crm_practices.invalidate_cache", new=AsyncMock()):
            result = await update_required_document(
                practice_id=1,
                doc_id=5,
                update=RequiredDocumentUpdate(status="verified"),
                current_user=admin_user,
                db_pool=mock_db_pool,
            )
        assert result["status"] == "verified"

    @pytest.mark.asyncio
    async def test_update_required_document_owner_created_by_allowed(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, team_user: dict
    ) -> None:
        """INNOCENCE: the practice's creator (non-admin) may review documents."""
        from backend.app.routers.crm_practices import (
            RequiredDocumentUpdate,
            update_required_document,
        )

        practice_row = {"created_by": team_user["email"], "assigned_to": "other@balizero.com"}
        doc_row = {
            "id": 5,
            "practice_id": 1,
            "document_type": "passport",
            "document_label": "Passport",
            "description": None,
            "is_required": True,
            "uploaded_by_client": False,
            "uploaded_file_id": None,
            "uploaded_at": None,
            "client_notes": None,
            "team_member_notes": "looks good",
            "status": "verified",
            "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
            "updated_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
        }
        mock_db_conn.fetchrow = AsyncMock(side_effect=[practice_row, doc_row])

        with patch("backend.app.routers.crm_practices.invalidate_cache", new=AsyncMock()):
            result = await update_required_document(
                practice_id=1,
                doc_id=5,
                update=RequiredDocumentUpdate(status="verified", team_member_notes="looks good"),
                current_user=team_user,
                db_pool=mock_db_pool,
            )
        assert result["status"] == "verified"

    @pytest.mark.asyncio
    async def test_update_required_document_owner_assigned_to_allowed(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, team_user: dict
    ) -> None:
        """INNOCENCE: the practice's assignee (non-admin) may review documents."""
        from backend.app.routers.crm_practices import (
            RequiredDocumentUpdate,
            update_required_document,
        )

        practice_row = {"created_by": "other@balizero.com", "assigned_to": team_user["email"]}
        doc_row = {
            "id": 5,
            "practice_id": 1,
            "document_type": "passport",
            "document_label": "Passport",
            "description": None,
            "is_required": True,
            "uploaded_by_client": False,
            "uploaded_file_id": None,
            "uploaded_at": None,
            "client_notes": None,
            "team_member_notes": None,
            "status": "verified",
            "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
            "updated_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
        }
        mock_db_conn.fetchrow = AsyncMock(side_effect=[practice_row, doc_row])

        with patch("backend.app.routers.crm_practices.invalidate_cache", new=AsyncMock()):
            result = await update_required_document(
                practice_id=1,
                doc_id=5,
                update=RequiredDocumentUpdate(status="verified"),
                current_user=team_user,
                db_pool=mock_db_pool,
            )
        assert result["status"] == "verified"

    @pytest.mark.asyncio
    async def test_update_required_document_denied_non_owner(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, team_user: dict, caplog
    ) -> None:
        """GUILT: a non-admin who neither created nor is assigned to the
        practice gets 403, no write happens, and the attempt is logged
        (auditable) — the exact gap the reconciliation found (backing
        route for the would-be bot tool `mark_document_received`)."""
        import logging

        from fastapi import HTTPException

        from backend.app.routers.crm_practices import (
            RequiredDocumentUpdate,
            update_required_document,
        )

        practice_row = {
            "created_by": "owner@balizero.com",
            "assigned_to": "other-owner@balizero.com",
        }
        mock_db_conn.fetchrow = AsyncMock(return_value=practice_row)

        with caplog.at_level(logging.WARNING, logger="backend.app.routers.crm_practices"):
            with pytest.raises(HTTPException) as exc_info:
                await update_required_document(
                    practice_id=1,
                    doc_id=5,
                    update=RequiredDocumentUpdate(status="verified"),
                    current_user=team_user,
                    db_pool=mock_db_pool,
                )
        assert exc_info.value.status_code == 403
        # Only the practice-ownership SELECT ran; the doc UPDATE never fired.
        assert mock_db_conn.fetchrow.await_count == 1
        assert any("crm.rbac_practice_write_denied" in r.message for r in caplog.records)

    @pytest.mark.asyncio
    async def test_update_required_document_practice_not_found(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        """A nonexistent practice_id 404s before any ownership check or
        document lookup runs."""
        from fastapi import HTTPException

        from backend.app.routers.crm_practices import (
            RequiredDocumentUpdate,
            update_required_document,
        )

        mock_db_conn.fetchrow = AsyncMock(return_value=None)

        with pytest.raises(HTTPException) as exc_info:
            await update_required_document(
                practice_id=999,
                doc_id=5,
                update=RequiredDocumentUpdate(status="verified"),
                current_user=admin_user,
                db_pool=mock_db_pool,
            )
        assert exc_info.value.status_code == 404
        assert mock_db_conn.fetchrow.await_count == 1


# ---------------------------------------------------------------------------
# add_required_document / delete_required_document — RBAC gate
# (crm-mutation-scope, 2026-08-25, widening round)
# ---------------------------------------------------------------------------
# Both had NO scope check at all before this fix. update_required_document
# (the PATCH sibling on the same sub-resource) was closed in the prior round;
# leaving these two open would have been an incoherent half-fix on the same
# RequiredDocumentsCard.tsx card. Caller census re-verified independently for
# each — not assumed from the PATCH sibling: useRequiredDocuments.ts is the
# only caller of either, consumed only by RequiredDocumentsCard.tsx on the
# same /process/[id] page, with no client-side ownership gating and no
# intake-pipeline or internal-Python caller of either route function.


class TestAddRequiredDocument:
    @pytest.mark.asyncio
    async def test_add_required_document_admin_allowed(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_practices import (
            RequiredDocumentCreate,
            add_required_document,
        )

        practice_row = {
            "id": 1,
            "client_id": 42,
            "created_by": "owner@balizero.com",
            "assigned_to": "other@balizero.com",
        }
        doc_row = {
            "id": 5,
            "practice_id": 1,
            "document_type": "passport",
            "document_label": "Passport",
            "description": None,
            "is_required": True,
            "uploaded_by_client": False,
            "uploaded_file_id": None,
            "uploaded_at": None,
            "client_notes": None,
            "team_member_notes": None,
            "status": "pending",
            "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
            "updated_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
        }
        mock_db_conn.fetchrow = AsyncMock(side_effect=[practice_row, doc_row])
        mock_db_conn.execute = AsyncMock(return_value=None)
        mock_db_conn.fetchval = AsyncMock(return_value=1)  # the visibility recheck sees it

        with patch("backend.app.routers.crm_practices.invalidate_cache", new=AsyncMock()):
            result = await add_required_document(
                practice_id=1,
                doc=RequiredDocumentCreate(document_type="passport", document_label="Passport"),
                current_user=admin_user,
                session_user=admin_user,
                db_pool=mock_db_pool,
            )
        assert result["document_type"] == "passport"

    @pytest.mark.asyncio
    async def test_add_required_document_owner_created_by_allowed(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, team_user: dict
    ) -> None:
        """INNOCENCE: the practice's creator (non-admin) may add a required doc."""
        from backend.app.routers.crm_practices import (
            RequiredDocumentCreate,
            add_required_document,
        )

        practice_row = {
            "id": 1,
            "client_id": 42,
            "created_by": team_user["email"],
            "assigned_to": "other@balizero.com",
        }
        doc_row = {
            "id": 5,
            "practice_id": 1,
            "document_type": "passport",
            "document_label": "Passport",
            "description": None,
            "is_required": True,
            "uploaded_by_client": False,
            "uploaded_file_id": None,
            "uploaded_at": None,
            "client_notes": None,
            "team_member_notes": None,
            "status": "pending",
            "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
            "updated_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
        }
        mock_db_conn.fetchrow = AsyncMock(side_effect=[practice_row, doc_row])
        mock_db_conn.execute = AsyncMock(return_value=None)
        mock_db_conn.fetchval = AsyncMock(return_value=1)  # the visibility recheck sees it

        with patch("backend.app.routers.crm_practices.invalidate_cache", new=AsyncMock()):
            result = await add_required_document(
                practice_id=1,
                doc=RequiredDocumentCreate(document_type="passport", document_label="Passport"),
                current_user=team_user,
                session_user=team_user,
                db_pool=mock_db_pool,
            )
        assert result["document_type"] == "passport"

    @pytest.mark.asyncio
    async def test_add_required_document_owner_assigned_to_allowed(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, team_user: dict
    ) -> None:
        """INNOCENCE: the practice's assignee (non-admin) may add a required doc."""
        from backend.app.routers.crm_practices import (
            RequiredDocumentCreate,
            add_required_document,
        )

        practice_row = {
            "id": 1,
            "client_id": 42,
            "created_by": "other@balizero.com",
            "assigned_to": team_user["email"],
        }
        doc_row = {
            "id": 5,
            "practice_id": 1,
            "document_type": "passport",
            "document_label": "Passport",
            "description": None,
            "is_required": True,
            "uploaded_by_client": False,
            "uploaded_file_id": None,
            "uploaded_at": None,
            "client_notes": None,
            "team_member_notes": None,
            "status": "pending",
            "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
            "updated_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
        }
        mock_db_conn.fetchrow = AsyncMock(side_effect=[practice_row, doc_row])
        mock_db_conn.execute = AsyncMock(return_value=None)
        mock_db_conn.fetchval = AsyncMock(return_value=1)  # the visibility recheck sees it

        with patch("backend.app.routers.crm_practices.invalidate_cache", new=AsyncMock()):
            result = await add_required_document(
                practice_id=1,
                doc=RequiredDocumentCreate(document_type="passport", document_label="Passport"),
                current_user=team_user,
                session_user=team_user,
                db_pool=mock_db_pool,
            )
        assert result["document_type"] == "passport"

    @pytest.mark.asyncio
    async def test_add_required_document_denied_non_owner(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, team_user: dict, caplog
    ) -> None:
        """GUILT: a non-admin who neither created nor is assigned to the
        practice gets 403, no insert happens, and the attempt is logged
        (auditable)."""
        import logging

        from fastapi import HTTPException

        from backend.app.routers.crm_practices import (
            RequiredDocumentCreate,
            add_required_document,
        )

        practice_row = {
            "id": 1,
            "client_id": 42,
            "created_by": "owner@balizero.com",
            "assigned_to": "other-owner@balizero.com",
        }
        mock_db_conn.fetchrow = AsyncMock(return_value=practice_row)
        mock_db_conn.execute = AsyncMock(return_value=None)
        mock_db_conn.fetchval = AsyncMock(return_value=1)  # the visibility recheck sees it

        with caplog.at_level(logging.WARNING, logger="backend.app.routers.crm_practices"):
            with pytest.raises(HTTPException) as exc_info:
                await add_required_document(
                    practice_id=1,
                    doc=RequiredDocumentCreate(document_type="passport", document_label="Passport"),
                    current_user=team_user,
                    session_user=team_user,
                    db_pool=mock_db_pool,
                )
        assert exc_info.value.status_code == 403
        # Only the practice-ownership SELECT ran; the INSERT never fired.
        assert mock_db_conn.fetchrow.await_count == 1
        mock_db_conn.execute.assert_not_awaited()
        assert any("crm.rbac_practice_write_denied" in r.message for r in caplog.records)

    @pytest.mark.asyncio
    async def test_add_required_document_practice_not_found(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from fastapi import HTTPException

        from backend.app.routers.crm_practices import (
            RequiredDocumentCreate,
            add_required_document,
        )

        mock_db_conn.fetchrow = AsyncMock(return_value=None)

        with pytest.raises(HTTPException) as exc_info:
            await add_required_document(
                practice_id=999,
                doc=RequiredDocumentCreate(document_type="passport", document_label="Passport"),
                current_user=admin_user,
                session_user=admin_user,
                db_pool=mock_db_pool,
            )
        assert exc_info.value.status_code == 404


class TestDeleteRequiredDocument:
    @pytest.mark.asyncio
    async def test_delete_required_document_admin_allowed(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_practices import delete_required_document

        practice_row = {"created_by": "owner@balizero.com", "assigned_to": "other@balizero.com"}
        mock_db_conn.fetchrow = AsyncMock(return_value=practice_row)
        mock_db_conn.execute = AsyncMock(return_value="DELETE 1")

        with patch("backend.app.routers.crm_practices.invalidate_cache", new=AsyncMock()):
            result = await delete_required_document(
                practice_id=1,
                doc_id=5,
                current_user=admin_user,
                db_pool=mock_db_pool,
            )
        assert result["success"] is True

    @pytest.mark.asyncio
    async def test_delete_required_document_owner_created_by_allowed(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, team_user: dict
    ) -> None:
        """INNOCENCE: the practice's creator (non-admin) may delete a required doc."""
        from backend.app.routers.crm_practices import delete_required_document

        practice_row = {"created_by": team_user["email"], "assigned_to": "other@balizero.com"}
        mock_db_conn.fetchrow = AsyncMock(return_value=practice_row)
        mock_db_conn.execute = AsyncMock(return_value="DELETE 1")

        with patch("backend.app.routers.crm_practices.invalidate_cache", new=AsyncMock()):
            result = await delete_required_document(
                practice_id=1,
                doc_id=5,
                current_user=team_user,
                db_pool=mock_db_pool,
            )
        assert result["success"] is True

    @pytest.mark.asyncio
    async def test_delete_required_document_owner_assigned_to_allowed(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, team_user: dict
    ) -> None:
        """INNOCENCE: the practice's assignee (non-admin) may delete a required doc."""
        from backend.app.routers.crm_practices import delete_required_document

        practice_row = {"created_by": "other@balizero.com", "assigned_to": team_user["email"]}
        mock_db_conn.fetchrow = AsyncMock(return_value=practice_row)
        mock_db_conn.execute = AsyncMock(return_value="DELETE 1")

        with patch("backend.app.routers.crm_practices.invalidate_cache", new=AsyncMock()):
            result = await delete_required_document(
                practice_id=1,
                doc_id=5,
                current_user=team_user,
                db_pool=mock_db_pool,
            )
        assert result["success"] is True

    @pytest.mark.asyncio
    async def test_delete_required_document_denied_non_owner(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, team_user: dict, caplog
    ) -> None:
        """GUILT: a non-admin who neither created nor is assigned to the
        practice gets 403, no delete happens, and the attempt is logged
        (auditable)."""
        import logging

        from fastapi import HTTPException

        from backend.app.routers.crm_practices import delete_required_document

        practice_row = {
            "created_by": "owner@balizero.com",
            "assigned_to": "other-owner@balizero.com",
        }
        mock_db_conn.fetchrow = AsyncMock(return_value=practice_row)
        mock_db_conn.execute = AsyncMock(return_value="DELETE 1")

        with caplog.at_level(logging.WARNING, logger="backend.app.routers.crm_practices"):
            with pytest.raises(HTTPException) as exc_info:
                await delete_required_document(
                    practice_id=1,
                    doc_id=5,
                    current_user=team_user,
                    db_pool=mock_db_pool,
                )
        assert exc_info.value.status_code == 403
        mock_db_conn.execute.assert_not_awaited()
        assert any("crm.rbac_practice_write_denied" in r.message for r in caplog.records)

    @pytest.mark.asyncio
    async def test_delete_required_document_practice_not_found(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        """A nonexistent practice_id 404s before any ownership check or
        delete attempt runs."""
        from fastapi import HTTPException

        from backend.app.routers.crm_practices import delete_required_document

        mock_db_conn.fetchrow = AsyncMock(return_value=None)

        with pytest.raises(HTTPException) as exc_info:
            await delete_required_document(
                practice_id=999,
                doc_id=5,
                current_user=admin_user,
                db_pool=mock_db_pool,
            )
        assert exc_info.value.status_code == 404
        mock_db_conn.execute.assert_not_awaited()


# ---------------------------------------------------------------------------
# Helper: _create_hr_bonus_on_completed
# ---------------------------------------------------------------------------


class TestRouterErrorLogsCarryNoPII:
    @pytest.mark.asyncio
    async def test_required_documents_error_log_has_type_only(
        self,
        mock_db_pool: MagicMock,
        mock_db_conn: AsyncMock,
        admin_user: dict,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        import logging

        from backend.app.routers import crm_practices

        mock_db_conn.fetchval.return_value = 1
        mock_db_conn.fetch = AsyncMock(
            side_effect=RuntimeError("Key (email)=(zyxwv@example.com) amount 987654")
        )
        with caplog.at_level(logging.DEBUG, logger=crm_practices.logger.name):
            with pytest.raises(HTTPException):
                await crm_practices.get_required_documents(
                    practice_id=7, current_user=admin_user, db_pool=mock_db_pool
                )

        parts = []
        for r in caplog.records:
            if r.name.startswith("backend."):
                parts += [r.getMessage(), r.exc_text or "", repr(r.exc_info)]
        text = " ".join(parts)
        assert "Failed to get required documents: RuntimeError" in text
        assert "zyxwv" not in text
        assert "987654" not in text
        assert all(r.exc_info is None for r in caplog.records if r.name.startswith("backend."))


class TestHRBonus:
    @pytest.mark.asyncio
    async def test_hr_bonus_no_assigned_to(self, mock_db_pool: MagicMock) -> None:
        from backend.app.routers.crm_practices import _create_hr_bonus_on_completed

        # Should return silently if no assigned_to
        await _create_hr_bonus_on_completed(mock_db_pool, 1, None)
        mock_db_pool.acquire.assert_not_called()

    @pytest.mark.asyncio
    async def test_hr_bonus_table_not_exists(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock
    ) -> None:
        from backend.app.routers.crm_practices import _create_hr_bonus_on_completed

        mock_db_conn.fetchval = AsyncMock(return_value=False)

        await _create_hr_bonus_on_completed(mock_db_pool, 1, "team@balizero.com")
        mock_db_conn.fetchval.assert_awaited_once()
        mock_db_conn.fetchrow.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_hr_bonus_no_practice_type(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock
    ) -> None:
        from backend.app.routers.crm_practices import _create_hr_bonus_on_completed

        mock_db_conn.fetchval = AsyncMock(return_value=True)
        mock_db_conn.fetchrow = AsyncMock(return_value=None)  # no practice type

        await _create_hr_bonus_on_completed(mock_db_pool, 1, "team@balizero.com")
        mock_db_conn.fetchrow.assert_awaited_once()
        mock_db_conn.execute.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_hr_bonus_no_rate(self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock) -> None:
        from backend.app.routers.crm_practices import _create_hr_bonus_on_completed

        mock_db_conn.fetchval = AsyncMock(return_value=True)
        mock_db_conn.fetchrow = AsyncMock(
            side_effect=[
                {"code": "kitas_sponsor", "name": "KITAS Sponsor"},  # practice type
                None,  # no rate
            ]
        )

        await _create_hr_bonus_on_completed(mock_db_pool, 1, "team@balizero.com")
        assert mock_db_conn.fetchrow.await_count == 2
        mock_db_conn.execute.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_hr_bonus_no_employee(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock
    ) -> None:
        from backend.app.routers.crm_practices import _create_hr_bonus_on_completed

        mock_db_conn.fetchval = AsyncMock(return_value=True)
        mock_db_conn.fetchrow = AsyncMock(
            side_effect=[
                {"code": "kitas_sponsor", "name": "KITAS Sponsor"},  # practice type
                {"id": 1, "amount_idr": 500000},  # rate
                None,  # no employee
            ]
        )

        await _create_hr_bonus_on_completed(mock_db_pool, 1, "team@balizero.com")
        assert mock_db_conn.fetchrow.await_count == 3
        mock_db_conn.execute.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_hr_bonus_created_log_carries_ids_only(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, caplog: pytest.LogCaptureFixture
    ) -> None:
        import logging

        from backend.app.routers import crm_practices
        from backend.app.routers.crm_practices import _create_hr_bonus_on_completed

        mock_db_conn.fetchval = AsyncMock(side_effect=[True, None])
        mock_db_conn.fetchrow = AsyncMock(
            side_effect=[
                {"code": "kitas_sponsor", "name": "KITAS Sponsor"},
                {"id": 11, "amount_idr": 987654},
                {"id": 7},
            ]
        )
        with (
            patch.object(crm_practices, "_notify_hr_bonus_pending", new=AsyncMock()),
            caplog.at_level(logging.INFO, logger=crm_practices.logger.name),
        ):
            await _create_hr_bonus_on_completed(mock_db_pool, 1, "synthetic.staff@example.test")

        text = " ".join(r.getMessage() for r in caplog.records if r.name.startswith("backend."))
        assert "HR bonus created" in text
        assert "hr_employee=7" in text
        assert "synthetic.staff" not in text
        assert "987654" not in text
        assert "@" not in text

    @pytest.mark.asyncio
    async def test_hr_bonus_existing_entry(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock
    ) -> None:
        from backend.app.routers.crm_practices import _create_hr_bonus_on_completed

        mock_db_conn.fetchval = AsyncMock(side_effect=[True, 99])  # table exists, existing entry
        mock_db_conn.fetchrow = AsyncMock(
            side_effect=[
                {"code": "kitas_sponsor", "name": "KITAS Sponsor"},  # practice type
                {"id": 1, "amount_idr": 500000},  # rate
                {"id": 7},  # employee
            ]
        )

        await _create_hr_bonus_on_completed(mock_db_pool, 1, "team@balizero.com")
        assert mock_db_conn.fetchval.await_count == 2
        mock_db_conn.execute.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_hr_bonus_success(self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock) -> None:
        from backend.app.routers.crm_practices import _create_hr_bonus_on_completed

        mock_db_conn.fetchval = AsyncMock(side_effect=[True, None])  # table exists, no existing
        mock_db_conn.fetchrow = AsyncMock(
            side_effect=[
                {"code": "kitas_sponsor", "name": "KITAS Sponsor"},
                {"id": 1, "amount_idr": 500000},
                {"id": 7},
            ]
        )
        mock_db_conn.execute = AsyncMock(return_value=None)

        with patch("backend.app.routers.crm_practices._notify_hr_bonus_pending", new=AsyncMock()):
            await _create_hr_bonus_on_completed(mock_db_pool, 1, "team@balizero.com")
        mock_db_conn.execute.assert_called_once()


# ---------------------------------------------------------------------------
# Helper: _notify_hr_bonus_pending
# ---------------------------------------------------------------------------


class TestNotifyHRBonus:
    @pytest.mark.asyncio
    async def test_notify_sends_email(self) -> None:
        from backend.app.routers.crm_practices import _notify_hr_bonus_pending

        # After HIGH-7 the recipient comes from settings.hr_notification_email
        # (default: asya@balizero.com). We patch both the send helper and the
        # settings attribute so this test pins the "asya@" contract without
        # depending on the env var's real value.
        # 2026-04-21: db_pool is now a required first arg (for email_send_log
        # audit); we pass a MagicMock — send_internal_email is patched so the
        # pool is never actually touched.
        mock_pool = MagicMock()
        with (
            patch(
                "backend.app.routers.crm_practices.send_internal_email",
                new=AsyncMock(),
            ) as mock_send,
            patch(
                "backend.app.routers.crm_practices.settings.hr_notification_email",
                "asya@balizero.com",
            ),
        ):
            await _notify_hr_bonus_pending(
                mock_pool,
                "team@balizero.com",
                "KITAS Sponsor",
                500000,
                42,
            )
        mock_send.assert_called_once()
        call_kwargs = mock_send.call_args
        assert call_kwargs.kwargs["to"] == "asya@balizero.com"
        # New contract: audit kwargs thread through
        assert call_kwargs.kwargs["email_type"] == "hr_bonus"
        assert call_kwargs.kwargs["practice_id"] == 42
        assert call_kwargs.kwargs["pool"] is mock_pool
        assert call_kwargs.kwargs["subject"] == "HR Bonus Pending: KITAS Sponsor — Rp 500.000"
        assert "KITAS Sponsor" in call_kwargs.kwargs["body"]

    @pytest.mark.parametrize("missing", [None, "", "   "])
    @pytest.mark.asyncio
    async def test_notify_never_shows_the_code_when_the_name_is_missing(
        self, missing: str | None
    ) -> None:
        from backend.app.routers.crm_practices import _notify_hr_bonus_pending

        with patch(
            "backend.app.routers.crm_practices.send_internal_email", new=AsyncMock()
        ) as mock_send:
            await _notify_hr_bonus_pending(MagicMock(), "team@balizero.com", missing, 500000, 42)
        kwargs = mock_send.call_args.kwargs
        assert kwargs["subject"] == "HR Bonus Pending: Unnamed service — Rp 500.000"
        assert "Unnamed service (#42)" in kwargs["body"]
        assert "_" not in kwargs["subject"].split(":", 1)[1].split("—")[0]

    @pytest.mark.asyncio
    async def test_notify_escapes_the_name_in_the_body_but_not_the_subject_text(self) -> None:
        from backend.app.routers.crm_practices import _notify_hr_bonus_pending

        with patch(
            "backend.app.routers.crm_practices.send_internal_email", new=AsyncMock()
        ) as mock_send:
            await _notify_hr_bonus_pending(
                MagicMock(), "team@balizero.com", "R&D <b>Visa</b>", 1000, 7
            )
        kwargs = mock_send.call_args.kwargs
        assert "R&amp;D &lt;b&gt;Visa&lt;/b&gt;" in kwargs["body"]
        assert "<b>" not in kwargs["body"].split("<strong>Practice:</strong>")[1].split("<br>")[0]

    @pytest.mark.asyncio
    async def test_hook_passes_the_service_name_from_practice_types_to_the_mail(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock
    ) -> None:
        from backend.app.routers import crm_practices

        mock_db_conn.fetchval = AsyncMock(side_effect=[True, None])
        mock_db_conn.fetchrow = AsyncMock(
            side_effect=[
                {"code": "kitas_sponsor", "name": "KITAS Sponsor"},
                {"id": 1, "amount_idr": 500000},
                {"id": 7},
            ]
        )
        mock_db_conn.execute = AsyncMock(return_value=None)
        with patch.object(crm_practices, "_notify_hr_bonus_pending", new=AsyncMock()) as notify:
            await crm_practices._create_hr_bonus_on_completed(mock_db_pool, 5, "team@balizero.com")
        first_sql = mock_db_conn.fetchrow.await_args_list[0].args[0]
        assert "pt.name" in first_sql and "pt.code AS name" not in first_sql
        assert notify.await_args.args[2] == "KITAS Sponsor"
        assert "kitas_sponsor" not in [str(a) for a in notify.await_args.args[2:]]


# ---------------------------------------------------------------------------
# Endpoint: upload_client_document
# ---------------------------------------------------------------------------


class TestUploadClientDocument:
    @pytest.mark.asyncio
    async def test_uses_canonical_document_upload_and_updates_required_doc(
        self,
        mock_db_pool: MagicMock,
        mock_db_conn: AsyncMock,
        admin_user: dict,
    ) -> None:
        from backend.app.routers import crm_practices

        mock_db_conn.fetchrow = AsyncMock(
            side_effect=[
                {
                    "id": 11,
                    "practice_id": 7,
                    "client_id": 42,
                    "client_name": "Client One",
                    "document_type": "passport",
                },
                {"id": 42},
            ]
        )
        mock_db_conn.execute = AsyncMock(return_value="UPDATE 1")

        canonical_upload = AsyncMock(return_value={"success": True, "document_id": 501})

        request = crm_practices.ClientDocumentUploadRequest(
            required_doc_id=11,
            file="ZmlsZQ==",
            file_name="passport.pdf",
            notes="client note",
        )

        with (
            patch.object(crm_practices, "upload_document_base64", canonical_upload, create=True),
            patch.object(crm_practices, "invalidate_cache", new=AsyncMock()),
        ):
            result = await crm_practices.upload_client_document(
                practice_id=7,
                request=request,
                current_user=admin_user,
                db_pool=mock_db_pool,
            )

        assert result["success"] is True
        assert result["document_id"] == 501

        upload_kwargs = canonical_upload.await_args.kwargs
        assert upload_kwargs["client_id"] == 42
        assert upload_kwargs["pool"] is mock_db_pool
        assert upload_kwargs["current_user"] is admin_user
        assert upload_kwargs["access_already_verified"] is True
        assert upload_kwargs["data"].file_name == "passport.pdf"
        assert upload_kwargs["data"].document_type == "passport"
        assert upload_kwargs["data"].practice_id == 7

        update_args = mock_db_conn.execute.await_args.args
        assert "UPDATE practice_required_documents" in update_args[0]
        assert update_args[1] == 501
        assert update_args[2] == "client note"
        assert update_args[3] == 11

    @staticmethod
    async def _upload_as(
        crm_practices: Any,
        mock_db_pool: MagicMock,
        mock_db_conn: AsyncMock,
        current_user: dict,
        client_row: dict | None,
        file_name: str = "scan.pdf",
    ) -> AsyncMock:
        mock_db_conn.fetchrow = AsyncMock(
            side_effect=[
                {
                    "id": 11,
                    "practice_id": 7,
                    "client_id": 42,
                    "client_name": "Client One",
                    "document_type": "passport",
                    "status": "pending",
                    "practice_status": "waiting_documents",
                },
                client_row,
            ]
        )
        mock_db_conn.execute = AsyncMock(return_value="UPDATE 1")
        canonical_upload = AsyncMock(return_value={"success": True, "document_id": 501})
        request = crm_practices.ClientDocumentUploadRequest(
            required_doc_id=11, file="ZmlsZQ==", file_name=file_name
        )
        with (
            patch.object(crm_practices, "upload_document_base64", canonical_upload, create=True),
            patch.object(crm_practices, "invalidate_cache", new=AsyncMock()),
        ):
            await crm_practices.upload_client_document(
                practice_id=7,
                request=request,
                current_user=current_user,
                db_pool=mock_db_pool,
            )
        return canonical_upload

    @staticmethod
    async def _upload_with_practice_owners(
        crm_practices: Any,
        mock_db_pool: MagicMock,
        mock_db_conn: AsyncMock,
        current_user: dict[str, Any],
        *,
        practice_created_by: str | None,
        practice_assigned_to: str | None,
        slot_created_by: str = "slot-owner@example.test",
        client_row: dict[str, Any] | None = None,
        visible_process: AsyncMock | None = None,
    ) -> tuple[dict[str, Any], AsyncMock, AsyncMock, AsyncMock]:
        req_doc = {
            "id": 11,
            "practice_id": 7,
            "client_id": 42,
            "client_name": "Test Client",
            "document_type": "passport",
            "created_by": slot_created_by,
            "practice_created_by": practice_created_by,
            "practice_assigned_to": practice_assigned_to,
        }
        mock_db_conn.fetchrow = AsyncMock(side_effect=[req_doc, client_row])
        mock_db_conn.execute = AsyncMock(return_value="UPDATE 1")
        canonical_upload = AsyncMock(return_value={"success": True, "document_id": 501})
        mark_uploaded = AsyncMock()
        visible_process = visible_process or AsyncMock()
        request = crm_practices.ClientDocumentUploadRequest(
            required_doc_id=11, file="ZmlsZQ==", file_name="scan.pdf"
        )

        with (
            patch.object(crm_practices, "upload_document_base64", canonical_upload),
            patch.object(crm_practices, "mark_required_slot_uploaded", mark_uploaded),
            patch.object(crm_practices, "require_visible_process", visible_process),
            patch.object(crm_practices, "invalidate_cache", new=AsyncMock()),
        ):
            result = await crm_practices.upload_client_document(
                practice_id=7,
                request=request,
                current_user=current_user,
                db_pool=mock_db_pool,
            )
        return result, canonical_upload, mark_uploaded, visible_process

    @staticmethod
    @contextmanager
    def _nothing_written(crm_practices: Any):
        """Patch the handler's two writes; when the block ends, neither was awaited."""
        upload = AsyncMock()
        marked = AsyncMock()
        with (
            patch.object(crm_practices, "upload_document_base64", upload),
            patch.object(crm_practices, "mark_required_slot_uploaded", marked),
        ):
            yield
        upload.assert_not_awaited()
        marked.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_non_admin_human_assignee_uploads_as_team_after_visibility_check(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock
    ) -> None:
        from backend.app.routers import crm_practices

        assignee = {"email": "assignee@example.test", "role": "consultant"}
        result, upload, marked, visible = await self._upload_with_practice_owners(
            crm_practices,
            mock_db_pool,
            mock_db_conn,
            assignee,
            practice_created_by="creator@example.test",
            practice_assigned_to="assignee@example.test",
        )

        assert result["success"] is True
        visible.assert_awaited_once_with(mock_db_conn, 7, assignee)
        assert upload.await_args.kwargs["uploaded_source"] == "team"
        marked.assert_awaited_once_with(
            mock_db_conn, slot_id=11, document_id=501, notes=None, client_id=None
        )

    @pytest.mark.asyncio
    async def test_non_admin_human_creator_uploads_after_visibility_check(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock
    ) -> None:
        """A creator reaches the upload only after visibility is explicitly granted."""
        from backend.app.routers import crm_practices

        creator = {"email": "creator@example.test", "role": "consultant"}
        result, upload, marked, visible = await self._upload_with_practice_owners(
            crm_practices,
            mock_db_pool,
            mock_db_conn,
            creator,
            practice_created_by="creator@example.test",
            practice_assigned_to="assignee@example.test",
        )

        assert result["success"] is True
        visible.assert_awaited_once_with(mock_db_conn, 7, creator)
        upload.assert_awaited_once()
        assert upload.await_args.kwargs["uploaded_source"] == "team"
        marked.assert_awaited_once_with(
            mock_db_conn, slot_id=11, document_id=501, notes=None, client_id=None
        )

    @pytest.mark.asyncio
    async def test_non_admin_human_without_practice_ownership_is_denied_through_mutation_guard(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock
    ) -> None:
        from backend.app.routers import crm_practices

        stranger = {"email": "stranger@example.test", "role": "consultant"}
        denied = MagicMock(wraps=crm_practices._deny_practice_mutation)
        request = crm_practices.ClientDocumentUploadRequest(
            required_doc_id=11, file="ZmlsZQ==", file_name="scan.pdf"
        )
        mock_db_conn.fetchrow = AsyncMock(
            side_effect=[
                {
                    "id": 11,
                    "client_id": 42,
                    "document_type": "passport",
                    "practice_created_by": "creator@example.test",
                    "practice_assigned_to": "assignee@example.test",
                },
                None,
            ]
        )
        upload = AsyncMock()
        marked = AsyncMock()

        with (
            patch.object(crm_practices, "_deny_practice_mutation", denied),
            patch.object(crm_practices, "upload_document_base64", upload),
            patch.object(crm_practices, "mark_required_slot_uploaded", marked),
        ):
            with pytest.raises(HTTPException, match="Not authorized") as exc_info:
                await crm_practices.upload_client_document(7, request, stranger, mock_db_pool)

        assert exc_info.value.status_code == 403
        denied.assert_called_once_with(7, stranger, "Not authorized")
        upload.assert_not_awaited()
        marked.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_client_role_creator_is_denied_through_mutation_guard(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock
    ) -> None:
        from backend.app.routers import crm_practices

        client_creator = {"email": "creator@example.test", "role": "client"}
        denied = MagicMock(wraps=crm_practices._deny_practice_mutation)
        mock_db_conn.fetchrow = AsyncMock(
            side_effect=[
                {
                    "id": 11,
                    "client_id": 42,
                    "document_type": "passport",
                    "practice_created_by": "creator@example.test",
                    "practice_assigned_to": "assignee@example.test",
                },
                None,
            ]
        )
        request = crm_practices.ClientDocumentUploadRequest(
            required_doc_id=11, file="ZmlsZQ==", file_name="scan.pdf"
        )

        with (
            self._nothing_written(crm_practices),
            patch.object(crm_practices, "_deny_practice_mutation", denied),
        ):
            with pytest.raises(HTTPException, match="Not authorized") as exc_info:
                await crm_practices.upload_client_document(7, request, client_creator, mock_db_pool)

        assert exc_info.value.status_code == 403
        denied.assert_called_once_with(7, client_creator, "Not authorized")

    @pytest.mark.asyncio
    @pytest.mark.parametrize("role", ["partner", "unknown-role", None])
    async def test_non_human_assignee_roles_are_denied_through_mutation_guard(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, role: str | None
    ) -> None:
        from backend.app.routers import crm_practices

        caller = {"email": "assignee@example.test", "role": role}
        denied = MagicMock(wraps=crm_practices._deny_practice_mutation)
        mock_db_conn.fetchrow = AsyncMock(
            side_effect=[
                {
                    "id": 11,
                    "client_id": 42,
                    "document_type": "passport",
                    "practice_created_by": "creator@example.test",
                    "practice_assigned_to": "assignee@example.test",
                },
                None,
            ]
        )
        request = crm_practices.ClientDocumentUploadRequest(
            required_doc_id=11, file="ZmlsZQ==", file_name="scan.pdf"
        )

        with (
            self._nothing_written(crm_practices),
            patch.object(crm_practices, "_deny_practice_mutation", denied),
        ):
            with pytest.raises(HTTPException, match="Not authorized") as exc_info:
                await crm_practices.upload_client_document(7, request, caller, mock_db_pool)

        assert exc_info.value.status_code == 403
        denied.assert_called_once_with(7, caller, "Not authorized")

    @pytest.mark.asyncio
    async def test_non_owner_admin_uploads_after_visibility_check(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock
    ) -> None:
        from backend.app.routers import crm_practices

        admin = {"email": "admin@example.test", "role": "admin"}
        result, upload, _, visible = await self._upload_with_practice_owners(
            crm_practices,
            mock_db_pool,
            mock_db_conn,
            admin,
            practice_created_by="creator@example.test",
            practice_assigned_to="assignee@example.test",
        )

        assert result["success"] is True
        visible.assert_awaited_once_with(mock_db_conn, 7, admin)
        upload.assert_awaited_once()

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("current_user", "practice_created_by", "practice_assigned_to"),
        [
            (
                {"email": "assignee@example.test", "role": "consultant"},
                "creator@example.test",
                "assignee@example.test",
            ),
            (
                {"email": "creator@example.test", "role": "consultant"},
                "creator@example.test",
                "assignee@example.test",
            ),
            (
                {"email": "admin@example.test", "role": "admin"},
                "creator@example.test",
                "assignee@example.test",
            ),
        ],
    )
    async def test_admitted_non_client_callers_stop_before_upload_when_visibility_is_not_found(
        self,
        mock_db_pool: MagicMock,
        mock_db_conn: AsyncMock,
        current_user: dict[str, Any],
        practice_created_by: str,
        practice_assigned_to: str,
    ) -> None:
        from backend.app.routers import crm_practices

        visibility_missing = AsyncMock(
            side_effect=HTTPException(status_code=404, detail="Practice not found")
        )
        mock_db_conn.fetchrow = AsyncMock(
            side_effect=[
                {
                    "id": 11,
                    "client_id": 42,
                    "document_type": "passport",
                    "practice_created_by": practice_created_by,
                    "practice_assigned_to": practice_assigned_to,
                },
                None,
            ]
        )
        request = crm_practices.ClientDocumentUploadRequest(
            required_doc_id=11, file="ZmlsZQ==", file_name="scan.pdf"
        )
        upload = AsyncMock()

        with (
            patch.object(crm_practices, "require_visible_process", visibility_missing),
            patch.object(crm_practices, "upload_document_base64", upload),
        ):
            with pytest.raises(HTTPException) as exc_info:
                await crm_practices.upload_client_document(7, request, current_user, mock_db_pool)

        assert exc_info.value.status_code == 404
        visibility_missing.assert_awaited_once_with(mock_db_conn, 7, current_user)
        upload.assert_not_awaited()

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "current_user",
        [
            {"email": "admin@example.test", "role": "admin"},
            {"email": "stranger@example.test", "role": "consultant"},
            {"email": "someone@example.test", "role": "client"},
        ],
    )
    async def test_foreign_slot_is_not_found_before_authorization_or_upload(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, current_user: dict[str, Any]
    ) -> None:
        from backend.app.routers import crm_practices

        denied = MagicMock(wraps=crm_practices._deny_practice_mutation)
        mock_db_conn.fetchrow = AsyncMock(return_value=None)
        request = crm_practices.ClientDocumentUploadRequest(
            required_doc_id=11, file="ZmlsZQ==", file_name="scan.pdf"
        )
        visibility = AsyncMock()
        upload = AsyncMock()

        with (
            patch.object(crm_practices, "_deny_practice_mutation", denied),
            patch.object(crm_practices, "require_visible_process", visibility),
            patch.object(crm_practices, "upload_document_base64", upload),
        ):
            with pytest.raises(HTTPException) as exc_info:
                await crm_practices.upload_client_document(7, request, current_user, mock_db_pool)

        assert exc_info.value.status_code == 404
        denied.assert_not_called()
        visibility.assert_not_awaited()
        upload.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_slot_creator_without_practice_ownership_is_denied(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock
    ) -> None:
        from backend.app.routers import crm_practices

        slot_creator = {"email": "slot-owner@example.test", "role": "consultant"}
        denied = MagicMock(wraps=crm_practices._deny_practice_mutation)
        mock_db_conn.fetchrow = AsyncMock(
            side_effect=[
                {
                    "id": 11,
                    "client_id": 42,
                    "document_type": "passport",
                    "created_by": "slot-owner@example.test",
                    "practice_created_by": "creator@example.test",
                    "practice_assigned_to": "assignee@example.test",
                },
                None,
            ]
        )
        request = crm_practices.ClientDocumentUploadRequest(
            required_doc_id=11, file="ZmlsZQ==", file_name="scan.pdf"
        )

        with (
            self._nothing_written(crm_practices),
            patch.object(crm_practices, "_deny_practice_mutation", denied),
        ):
            with pytest.raises(HTTPException, match="Not authorized"):
                await crm_practices.upload_client_document(7, request, slot_creator, mock_db_pool)

        denied.assert_called_once_with(7, slot_creator, "Not authorized")

    @pytest.mark.asyncio
    async def test_required_document_query_reads_practice_owners_under_aliases(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock
    ) -> None:
        from backend.app.routers import crm_practices

        assignee = {"email": "assignee@example.test", "role": "consultant"}
        await self._upload_with_practice_owners(
            crm_practices,
            mock_db_pool,
            mock_db_conn,
            assignee,
            practice_created_by="creator@example.test",
            practice_assigned_to="assignee@example.test",
        )

        query = mock_db_conn.fetchrow.await_args_list[0].args[0]
        assert "p.created_by AS practice_created_by" in query
        assert "p.assigned_to AS practice_assigned_to" in query

    @pytest.mark.asyncio
    async def test_validated_pool_peer_of_assignee_passes_the_rule_and_uploads_once_visible(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock
    ) -> None:
        """The peer passes the RULE. Visibility is patched: under the grant "own" the real
        check answers 404 to a peer who is not the assignee, as on the sibling routes."""
        from backend.app.routers import crm_practices
        from backend.app.utils import client_pools

        peer = {"email": "peer@example.test", "role": "consultant"}
        with patch.object(
            client_pools,
            "_VALIDATED",
            (frozenset({"peer@example.test", "assignee@example.test"}),),
        ):
            result, upload, _, visible = await self._upload_with_practice_owners(
                crm_practices,
                mock_db_pool,
                mock_db_conn,
                peer,
                practice_created_by="creator@example.test",
                practice_assigned_to="assignee@example.test",
            )

        assert result["success"] is True
        visible.assert_awaited_once_with(mock_db_conn, 7, peer)
        assert upload.await_args.kwargs["uploaded_source"] == "team"

    @pytest.mark.asyncio
    async def test_client_role_pool_peer_of_assignee_is_denied(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock
    ) -> None:
        from backend.app.routers import crm_practices
        from backend.app.utils import client_pools

        client_peer = {"email": "peer@example.test", "role": "client"}
        denied = MagicMock(wraps=crm_practices._deny_practice_mutation)
        mock_db_conn.fetchrow = AsyncMock(
            side_effect=[
                {
                    "id": 11,
                    "client_id": 42,
                    "document_type": "passport",
                    "practice_created_by": "creator@example.test",
                    "practice_assigned_to": "assignee@example.test",
                },
                None,
            ]
        )
        request = crm_practices.ClientDocumentUploadRequest(
            required_doc_id=11, file="ZmlsZQ==", file_name="scan.pdf"
        )

        with (
            patch.object(
                client_pools,
                "_VALIDATED",
                (frozenset({"peer@example.test", "assignee@example.test"}),),
            ),
            self._nothing_written(crm_practices),
            patch.object(crm_practices, "_deny_practice_mutation", denied),
        ):
            with pytest.raises(HTTPException, match="Not authorized"):
                await crm_practices.upload_client_document(7, request, client_peer, mock_db_pool)

        denied.assert_called_once_with(7, client_peer, "Not authorized")

    @pytest.mark.asyncio
    async def test_portal_client_upload_is_attributed_to_the_client(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock
    ) -> None:
        """Champion Round 2 scores documents.uploaded_source='client'; this route
        used to leave the column default 'team' on every client upload."""
        from backend.app.routers import crm_practices

        client_user = {"email": "client-42@example.test", "user_id": "u-42", "role": "client"}
        upload = await self._upload_as(
            crm_practices, mock_db_pool, mock_db_conn, client_user, {"id": 42}
        )

        kwargs = upload.await_args.kwargs
        assert kwargs["uploaded_source"] == "client"
        assert kwargs["current_user"] is client_user

    @pytest.mark.asyncio
    async def test_staff_upload_on_behalf_of_the_client_stays_team(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers import crm_practices

        mock_db_conn.fetchval.return_value = 1
        upload = await self._upload_as(crm_practices, mock_db_pool, mock_db_conn, admin_user, None)

        kwargs = upload.await_args.kwargs
        assert kwargs["uploaded_source"] == "team"
        assert kwargs["current_user"] is admin_user

    @pytest.mark.asyncio
    async def test_staff_session_whose_email_owns_the_client_stays_team(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        """Owning the client's email is not enough: only a portal client session
        earns 'client', so staff cannot mint Round 2 points for themselves."""
        from backend.app.routers import crm_practices

        upload = await self._upload_as(
            crm_practices, mock_db_pool, mock_db_conn, admin_user, {"id": 42}
        )

        assert upload.await_args.kwargs["uploaded_source"] == "team"

    @pytest.mark.asyncio
    async def test_category_follows_the_required_document_type_like_the_vault(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock
    ) -> None:
        """A passport whose file name says nothing used to land in 'other' (99_Misc)."""
        from backend.app.routers import crm_practices
        from backend.services.portal._mixins.documents import PortalDocumentsMixin

        client_user = {"email": "client-42@example.test", "user_id": "u-42", "role": "client"}
        upload = await self._upload_as(
            crm_practices, mock_db_pool, mock_db_conn, client_user, {"id": 42}, "IMG_0042.jpg"
        )

        category = upload.await_args.kwargs["data"].document_category
        assert category == "personal"
        assert category == PortalDocumentsMixin._classify_document_category(
            "passport", "IMG_0042.jpg"
        )

    @pytest.mark.asyncio
    async def test_portal_client_upload_reaches_the_documents_insert_as_client(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock
    ) -> None:
        """End to end through the real upload helper: the row Round 2 reads."""
        from backend.app.routers import crm_enhanced_documents, crm_practices

        mock_db_conn.fetchrow = AsyncMock(
            side_effect=[
                {
                    "id": 11,
                    "practice_id": 7,
                    "client_id": 42,
                    "client_name": "Client One",
                    "document_type": "passport",
                    "status": "pending",
                    "practice_status": "waiting_documents",
                },
                {"id": 42},
                {
                    "id": 42,
                    "full_name": "Client One",
                    "google_drive_folder_id": "root",
                    "client_type": "individual",
                    "phone": None,
                    "phone_normalized": None,
                },
                {"id": 7},  # Practice belongs to this client before Drive upload.
                {"id": 7},  # Same practice at the locked check before INSERT.
            ]
        )
        mock_db_conn.fetchval = AsyncMock(side_effect=[None, 501])
        mock_db_conn.execute = AsyncMock(return_value="UPDATE 1")
        drive_service = AsyncMock()
        drive_service.get_file_metadata.return_value = {
            "id": "root",
            "name": "Root",
            "mimeType": "application/vnd.google-apps.folder",
            "trashed": False,
            "parents": ["individuals"],
        }
        drive_service.get_folder_structure.return_value = {
            "folders": [{"id": "profile", "name": "00_Profile"}],
        }
        drive_service.upload_file_to_folder.return_value = {
            "id": "drive-file",
            "webViewLink": "https://drive.test/doc",
        }
        client_user = {"email": "client-42@example.test", "user_id": "u-42", "role": "client"}
        request = crm_practices.ClientDocumentUploadRequest(
            required_doc_id=11, file="ZmlsZQ==", file_name="IMG_0042.jpg"
        )

        with (
            patch("backend.app.core.config.settings.gdrive_individuals_folder_id", "individuals"),
            patch("backend.app.core.config.settings.gdrive_companies_folder_id", "companies"),
            patch.object(crm_practices, "invalidate_cache", new=AsyncMock()),
            patch.object(crm_enhanced_documents, "invalidate_cache", new=AsyncMock()),
            patch.object(
                crm_enhanced_documents, "ServiceAccountDriveService", return_value=drive_service
            ),
        ):
            result = await crm_practices.upload_client_document(
                practice_id=7,
                request=request,
                current_user=client_user,
                db_pool=mock_db_pool,
            )

        assert result["document_id"] == 501
        precheck, recheck = mock_db_conn.fetchrow.await_args_list[-2:]
        assert precheck.args[1:] == recheck.args[1:] == (7, 42)
        assert "client_id = $2" in precheck.args[0]
        assert "FOR SHARE" in recheck.args[0]
        insert = next(
            c for c in mock_db_conn.fetchval.await_args_list if "INSERT INTO documents" in c.args[0]
        )
        sql = insert.args[0]
        cols = [c.strip() for c in sql.split("(", 1)[1].split(")", 1)[0].split(",")]
        vals = [v.strip() for v in sql.split("VALUES (", 1)[1].split(")", 1)[0].split(",")]
        row = {
            col: insert.args[int(val[1:])] if val.startswith("$") else val.strip("'")
            for col, val in zip(cols, vals, strict=True)
        }
        assert row["uploaded_source"] == "client"
        assert row["uploaded_by"] == "client-42@example.test"
        assert row["document_category"] == "personal"
        assert row["practice_id"] == 7


# ---------------------------------------------------------------------------
# Constants / module-level
# ---------------------------------------------------------------------------


class TestModuleConstants:
    def test_status_values(self) -> None:
        from backend.app.routers.crm_practices import STATUS_VALUES

        assert "completed" in STATUS_VALUES
        assert "inquiry" in STATUS_VALUES

    def test_priority_values(self) -> None:
        from backend.app.routers.crm_practices import PRIORITY_VALUES

        assert "high" in PRIORITY_VALUES
        assert "urgent" in PRIORITY_VALUES

    def test_category_labels(self) -> None:
        from backend.app.routers.crm_practices import CATEGORY_LABELS

        assert "kitas" in CATEGORY_LABELS
        assert "company" in CATEGORY_LABELS


class TestRenewalReview:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("owners", [None, [], ["operator@example.test"]])
    async def test_review_uses_action_dates_and_process_scope(
        self, mock_db_pool, mock_db_conn, team_user, owners
    ):
        from backend.app.routers import crm_practices as crm

        mock_db_conn.fetch = AsyncMock(return_value=[])
        with patch.object(crm, "process_assignees", return_value=owners) as scope:
            response = await crm.get_renewal_review(db_pool=mock_db_pool, current_user=team_user)
        scope.assert_awaited_once_with(mock_db_conn, team_user)
        sql, *params = mock_db_conn.fetch.await_args.args
        assert response["rows"] == []
        assert (response["through"] - response["today"]).days == 29
        assert params[:2] == [response["today"], response["through"]]
        assert "p.next_renewal_date BETWEEN $1 AND $2" in sql
        assert "p.expiry_date" in sql and "p.status = 'completed'" in sql
        assert "c.deleted_at IS NULL" in sql
        assert "ORDER BY p.next_renewal_date, p.id" in sql
        assert "p.*" not in sql and "c.email" not in sql
        assert ("LOWER(BTRIM(p.assigned_to)) = ANY($4::text[])" in sql) == (owners is not None)
        assert params[3:] == ([] if owners is None else [owners])


@pytest.mark.asyncio
async def test_refunded_voa_request_stops_before_storage_or_notice(mock_db_pool, mock_db_conn):
    from fastapi import BackgroundTasks, HTTPException

    from backend.app.routers import crm_practices
    from backend.services.garuda_ops.adapters_pg import CREATED_BY_GARUDA

    mock_db_conn.fetchrow.side_effect = [
        {
            "id": 11,
            "client_id": 42,
            "practice_created_by": CREATED_BY_GARUDA,
            "status": "pending",
            "practice_status": "waiting_documents",
            "document_type": "passport",
        },
        {"id": 42},
    ]
    mock_db_conn.fetch.return_value = [
        {
            "id": 7,
            "status": "waiting_documents",
            "practice_type_code": "visa_b1_voa",
            "case_type": "issuance",
            "stage": "refunded",
        }
    ]
    tasks = BackgroundTasks()
    request = crm_practices.ClientDocumentUploadRequest(
        required_doc_id=11, file="ZmlsZQ==", file_name="sample.pdf"
    )
    with (
        patch.object(crm_practices, "upload_document_base64", new=AsyncMock()) as upload,
        pytest.raises(HTTPException) as error,
    ):
        await crm_practices.upload_client_document(
            7, request, {"role": "client", "email": "test@example.invalid"}, mock_db_pool, tasks
        )
    assert error.value.status_code == 409
    assert not tasks.tasks
    upload.assert_not_awaited()


@pytest.mark.asyncio
async def test_manual_voa_never_reads_order_history(mock_db_pool, mock_db_conn, team_user, practice_row):
    from backend.app.routers.crm_practices import get_practice

    mock_db_conn.fetchrow.return_value = dict(practice_row, practice_type_code="ext_b1_voa")
    with patch(
        "backend.services.garuda_portal.case_progress.stages_for_cases",
        new=AsyncMock(return_value={}),
    ) as stages:
        result = await get_practice(
            request=None, practice_id=1, db_pool=mock_db_pool, current_user=team_user
        )
    stages.assert_not_awaited()
    assert "voa_stage" not in result
