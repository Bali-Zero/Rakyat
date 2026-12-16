"""
Router tests for the CRM Partners module.

Strategy: mock at the PartnersService / CommissionEngine level so we test
HTTP routing, RBAC guards, request validation, and response shaping without
requiring a live database.

Fixture layout:
  - mock_db_pool: from root conftest — pool + conn AsyncMocks
  - fake_admin / fake_team / fake_partner: user dicts
  - app(role): parameterisable FastAPI app with dependency overrides
  - client_for(role): TestClient helper
"""

from __future__ import annotations

import csv
import io
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import backend.app.routers.partners as partners_module
from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.setup.route_walk import iter_leaf_routes
from backend.services.crm.partners.models import Partner, PartnerCommission

# ── Helpers ──────────────────────────────────────────────────────────────────

_NOW = datetime(2026, 4, 20, 12, 0, 0, tzinfo=timezone.utc)
_PARTNER_ID = uuid.UUID("aaaaaaaa-0000-0000-0000-000000000001")
_USER_ID = uuid.UUID("bbbbbbbb-0000-0000-0000-000000000001")
_TEAM_ID = uuid.UUID("cccccccc-0000-0000-0000-000000000001")
_REFERRAL_ID = uuid.UUID("dddddddd-0000-0000-0000-000000000001")
_COMMISSION_ID = uuid.UUID("eeeeeeee-0000-0000-0000-000000000001")
_PROCESS_ID = uuid.UUID("ffffffff-0000-0000-0000-000000000001")


def _make_partner(**overrides: Any) -> Partner:
    """Return a Partner dataclass instance for router tests."""
    defaults: dict[str, Any] = {
        "id": _PARTNER_ID,
        "full_name": "Test Partner",
        "email": "partner@test.invalid",
        "entity_type": "individual",
        "tax_withholding_category": "tbd",
        "default_commission_type": "percentage",
        "default_commission_value": Decimal("10.0"),
        "onboarding_status": "pending_approval",
        "payment_currency": "IDR",
        "preferred_language": "id",
        "created_at": _NOW,
        "updated_at": _NOW,
        "assigned_to": _USER_ID,
    }
    defaults.update(overrides)
    return Partner(**defaults)


def _partner_dict(**overrides: Any) -> dict[str, Any]:
    """Return a plain dict representation for JSON responses."""
    d = {
        "id": str(_PARTNER_ID),
        "full_name": "Test Partner",
        "email": "partner@test.invalid",
        "entity_type": "individual",
        "tax_withholding_category": "tbd",
        "default_commission_type": "percentage",
        "default_commission_value": "10.0",
        "onboarding_status": "pending_approval",
        "payment_currency": "IDR",
        "preferred_language": "id",
        "created_at": _NOW.isoformat(),
        "updated_at": _NOW.isoformat(),
        "assigned_to": str(_USER_ID),
        "work_role": None,
        "company_name": None,
    }
    d.update(overrides)
    return d


# ── User fixtures ────────────────────────────────────────────────────────────


@pytest.fixture
def fake_admin() -> dict[str, Any]:
    # CRIT-3: finance.mark_paid is now load-bearing — admin role alone is
    # insufficient. Admin users that perform finance actions must hold the perm.
    return {
        "user_id": str(_USER_ID),
        "email": "admin@balizero.com",
        "role": "admin",
        "permissions": ["finance.mark_paid"],
    }


@pytest.fixture
def fake_team() -> dict[str, Any]:
    return {
        "user_id": str(_TEAM_ID),
        "email": "team@balizero.com",
        "role": "team",
        "permissions": [],
    }


@pytest.fixture
def fake_partner_user() -> dict[str, Any]:
    return {
        "user_id": str(_USER_ID),
        "email": "partner@balizero.com",
        "role": "partner",
        "permissions": [],
    }


# ── App factories ────────────────────────────────────────────────────────────


def _make_app(user: dict[str, Any], pool: MagicMock) -> FastAPI:
    application = FastAPI()
    application.include_router(partners_module.router)
    application.dependency_overrides[get_current_user] = lambda: user
    application.dependency_overrides[get_database_pool] = lambda: pool
    return application


@pytest.fixture
def admin_app(fake_admin, mock_db_pool) -> tuple[FastAPI, TestClient, MagicMock, AsyncMock]:
    pool, conn = mock_db_pool
    app = _make_app(fake_admin, pool)
    return app, TestClient(app, raise_server_exceptions=False), pool, conn


@pytest.fixture
def team_app(fake_team, mock_db_pool) -> tuple[FastAPI, TestClient, MagicMock, AsyncMock]:
    pool, conn = mock_db_pool
    app = _make_app(fake_team, pool)
    return app, TestClient(app, raise_server_exceptions=False), pool, conn


@pytest.fixture
def fake_finance() -> dict[str, Any]:
    # Finance permission holder that is NOT admin-equivalent: role is neither
    # 'admin'/'founder' nor on the admin email allowlist. Used to prove that
    # finance alone does not pass _require_admin (Q31, 2026-12-15).
    return {
        "user_id": str(_USER_ID),
        "email": "finance@balizero.com",
        "role": "finance",
        "permissions": ["finance.mark_paid"],
    }


@pytest.fixture
def finance_app(fake_finance, mock_db_pool) -> tuple[FastAPI, TestClient, MagicMock, AsyncMock]:
    pool, conn = mock_db_pool
    app = _make_app(fake_finance, pool)
    return app, TestClient(app, raise_server_exceptions=False), pool, conn


@pytest.fixture
def partner_app(
    fake_partner_user, mock_db_pool
) -> tuple[FastAPI, TestClient, MagicMock, AsyncMock]:
    pool, conn = mock_db_pool
    app = _make_app(fake_partner_user, pool)
    return app, TestClient(app, raise_server_exceptions=False), pool, conn


# ── 1. create_partner — team auto-assigns self ───────────────────────────────


class TestCreatePartner:
    @pytest.mark.unit
    def test_router_has_correct_prefix_and_routes(self) -> None:
        assert partners_module.router.prefix == "/api/partners"
        paths = {route.path for route in iter_leaf_routes(partners_module.router)}
        assert "/api/partners" in paths
        assert "/api/partners/{partner_id}" in paths

    @pytest.mark.unit
    def test_partner_create_model_validation(self) -> None:
        payload = partners_module.PartnerCreate.model_validate(
            {
                "full_name": "Hotel Kama",
                "email": "h@k.io",
                "entity_type": "corporate_pt",
            }
        )
        assert payload.full_name == "Hotel Kama"
        assert payload.default_commission_type == "percentage"
        assert payload.default_commission_value == Decimal("10.0")

    @pytest.mark.integration
    def test_create_partner_team_auto_assigns_self(self, team_app, fake_team) -> None:
        app, client, pool, conn = team_app
        # CATA-5: assigned_to is str (team_members.id VARCHAR), not UUID
        partner = _make_partner(assigned_to=fake_team["user_id"])
        with (
            patch("backend.app.routers.partners.PartnersService") as MockSvc,
        ):
            svc_instance = MockSvc.return_value
            svc_instance.create_partner = AsyncMock(return_value=_PARTNER_ID)
            svc_instance.repo = MagicMock()
            svc_instance.repo.get_partner = AsyncMock(return_value=partner)

            resp = client.post(
                "/api/partners",
                json={"full_name": "Hotel Kama", "email": "h@k.io", "entity_type": "corporate_pt"},
            )
        assert resp.status_code == 201
        # Verify create_partner was called with the team user's ID as assigned_to
        call_kwargs = svc_instance.create_partner.await_args.kwargs
        assert str(call_kwargs.get("assigned_to")) == fake_team["user_id"]

    @pytest.mark.integration
    def test_create_partner_missing_required_fields_422(self, admin_app) -> None:
        _, client, _, _ = admin_app
        resp = client.post("/api/partners", json={"full_name": "No Email"})
        assert resp.status_code == 422

    @pytest.mark.integration
    def test_create_partner_conflict_409(self, admin_app) -> None:
        _, client, pool, conn = admin_app
        from backend.services.crm.partners.service import ConflictError

        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.create_partner = AsyncMock(
                side_effect=ConflictError("email already in use: 'dupe@k.io'")
            )
            resp = client.post(
                "/api/partners",
                json={"full_name": "A", "email": "dupe@k.io", "entity_type": "individual"},
            )
        assert resp.status_code == 409

    @pytest.mark.integration
    def test_create_partner_collision_with_internal_email_409(self, admin_app) -> None:
        _, client, pool, conn = admin_app
        from backend.services.crm.partners.service import ConflictError

        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.create_partner = AsyncMock(
                side_effect=ConflictError(
                    "email belongs to an active staff member: 'admin@balizero.com'"
                )
            )
            resp = client.post(
                "/api/partners",
                json={"full_name": "A", "email": "admin@balizero.com", "entity_type": "individual"},
            )
        assert resp.status_code == 409


# ── 2. list_partners ─────────────────────────────────────────────────────────


class TestListPartners:
    @pytest.mark.integration
    def test_list_partners_admin_returns_all(self, admin_app) -> None:
        _, client, _, _ = admin_app
        partner = _make_partner()
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.list_partners = AsyncMock(return_value=[partner])
            resp = client.get("/api/partners")
        assert resp.status_code == 200
        # CRIT-8: response is now a paginated envelope, not a raw list
        data = resp.json()
        assert isinstance(data, dict)
        assert "partners" in data
        assert "total" in data
        assert len(data["partners"]) == 1
        assert data["total"] == 1

    @pytest.mark.integration
    def test_list_partners_team_scopes_to_self(self, team_app, fake_team) -> None:
        _, client, _, _ = team_app
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.list_partners = AsyncMock(return_value=[])
            resp = client.get("/api/partners")
        assert resp.status_code == 200
        # The team user is scoped to their own partners
        call_kwargs = svc_instance.list_partners.await_args.kwargs
        assert call_kwargs["scope_to"] == fake_team["user_id"]

    @pytest.mark.integration
    def test_list_partners_returns_envelope_shape(self, admin_app) -> None:
        """CRIT-8: GET /api/partners must return {partners, total, page, page_size}."""
        _, client, _, _ = admin_app
        partner = _make_partner()
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.list_partners = AsyncMock(return_value=[partner])
            resp = client.get("/api/partners")
        assert resp.status_code == 200
        data = resp.json()
        assert set(data.keys()) >= {"partners", "total", "page", "page_size"}
        assert data["page"] == 1
        assert data["page_size"] == 50

    @pytest.mark.integration
    def test_list_partners_pagination_slices_correctly(self, admin_app) -> None:
        """CRIT-8: page + page_size params slice the result set correctly."""
        _, client, _, _ = admin_app
        # Create 3 partners
        partners = [_make_partner(id=uuid.uuid4()) for _ in range(3)]
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.list_partners = AsyncMock(return_value=partners)
            resp = client.get("/api/partners?page=2&page_size=2")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 3
        assert data["page"] == 2
        assert data["page_size"] == 2
        # Page 2 with page_size=2 from 3 items → 1 item
        assert len(data["partners"]) == 1


# ── 2b. CATA-2: role gate + DTO stripping ────────────────────────────────────


class TestListPartnersCata2:
    """CATA-2: Router-level role gate and list DTO PII stripping."""

    @pytest.mark.unit
    def test_require_team_or_admin_blocks_partner_role(self) -> None:
        from fastapi import HTTPException

        user = {"role": "partner", "permissions": []}
        with pytest.raises(HTTPException) as exc_info:
            partners_module._require_team_or_admin(user)
        assert exc_info.value.status_code == 403
        assert "team or admin" in exc_info.value.detail.lower()

    @pytest.mark.unit
    def test_require_team_or_admin_blocks_unknown_role(self) -> None:
        from fastapi import HTTPException

        user = {"role": "finance", "permissions": []}
        with pytest.raises(HTTPException) as exc_info:
            partners_module._require_team_or_admin(user)
        assert exc_info.value.status_code == 403

    @pytest.mark.unit
    def test_require_team_or_admin_allows_team(self) -> None:
        user = {"role": "team", "permissions": []}
        assert partners_module._require_team_or_admin(user) is None  # no raise

    @pytest.mark.unit
    def test_require_team_or_admin_allows_admin(self) -> None:
        user = {"role": "admin", "permissions": ["finance.mark_paid"]}
        assert partners_module._require_team_or_admin(user) is None  # no raise

    @pytest.mark.integration
    def test_list_partners_forbidden_for_partner_role(self, partner_app) -> None:
        _, client, _, _ = partner_app
        resp = client.get("/api/partners")
        assert resp.status_code == 403
        assert "team or admin" in resp.json()["detail"].lower()

    @pytest.mark.integration
    def test_create_partner_forbidden_for_partner_role(self, partner_app) -> None:
        _, client, _, _ = partner_app
        resp = client.post(
            "/api/partners",
            json={"full_name": "Hotel Kama", "email": "h@k.io", "entity_type": "individual"},
        )
        assert resp.status_code == 403

    @pytest.mark.unit
    def test_partner_to_list_dict_strips_sensitive_fields(self) -> None:
        """_partner_to_list_dict must exclude all _SENSITIVE_PARTNER_FIELDS."""
        partner = _make_partner(
            npwp="01.234.567.8-901.000",
            nik="3171010101010001",
            fiscal_address="Jl. Raya Kuta 1",
            bank_name="BCA",
            bank_account_holder="Test Partner",
            bank_account_number="1234567890",
            ewallet_type="GoPay",
            ewallet_number="08123456789",
            iban="ID00BANK0000000000",
            payment_notes="wired monthly",
            payment_currency="IDR",
        )
        result = partners_module._partner_to_list_dict(partner)
        for field in partners_module._SENSITIVE_PARTNER_FIELDS:
            assert field not in result, f"Sensitive field {field!r} leaked in list view"

    @pytest.mark.unit
    def test_partner_to_list_dict_retains_non_sensitive_fields(self) -> None:
        """Non-sensitive fields (name, email, status) must still appear in list view."""
        partner = _make_partner()
        result = partners_module._partner_to_list_dict(partner)
        assert "full_name" in result
        assert "email" in result
        assert "onboarding_status" in result
        assert "entity_type" in result
        assert "id" in result

    @pytest.mark.integration
    def test_list_partners_admin_response_strips_banking_fields(self, admin_app) -> None:
        """Even admin callers must not receive banking PII in the list endpoint."""
        _, client, _, _ = admin_app
        partner = _make_partner(
            npwp="01.234.567.8-901.000",
            bank_account_number="1234567890",
            iban="ID00BANK0000000000",
        )
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.list_partners = AsyncMock(return_value=[partner])
            resp = client.get("/api/partners")
        assert resp.status_code == 200
        # CRIT-8: envelope shape
        data = resp.json()
        assert len(data["partners"]) == 1
        row = data["partners"][0]
        assert "npwp" not in row, "NPWP leaked in list view"
        assert "bank_account_number" not in row, "Bank account leaked"
        assert "iban" not in row, "IBAN leaked"

    @pytest.mark.integration
    def test_get_partner_detail_returns_full_record(self, admin_app) -> None:
        """GET /api/partners/{id} (detail, with access control) must return full fields."""
        _, client, _, _ = admin_app
        partner = _make_partner(
            npwp="01.234.567.8-901.000",
            bank_account_number="1234567890",
        )
        with patch("backend.app.routers.partners.verify_partner_access_with_role") as mock_verify:

            async def _verify(*a, **kw):
                return partner

            mock_verify.side_effect = _verify
            resp = client.get(f"/api/partners/{_PARTNER_ID}")
        assert resp.status_code == 200
        data = resp.json()
        # Detail endpoint uses _partner_to_dict (full record)
        assert data.get("npwp") == "01.234.567.8-901.000"
        assert data.get("bank_account_number") == "1234567890"


# ── 3. get_partner ────────────────────────────────────────────────────────────


class TestGetPartner:
    @pytest.mark.integration
    def test_get_partner_admin_sees_any(self, admin_app) -> None:
        _, client, _, _ = admin_app
        partner = _make_partner()
        with patch("backend.app.routers.partners.verify_partner_access_with_role") as mock_verify:

            async def _verify(*args, **kwargs):
                return partner

            mock_verify.side_effect = _verify
            resp = client.get(f"/api/partners/{_PARTNER_ID}")
        assert resp.status_code == 200

    @pytest.mark.integration
    def test_get_partner_not_found_returns_404(self, admin_app) -> None:
        from fastapi import HTTPException

        _, client, _, _ = admin_app
        with patch("backend.app.routers.partners.verify_partner_access_with_role") as mock_verify:

            async def _raise(*args, **kwargs):
                raise HTTPException(status_code=404, detail="partner not found")

            mock_verify.side_effect = _raise
            resp = client.get(f"/api/partners/{_PARTNER_ID}")
        assert resp.status_code == 404


# ── 4. update_partner ─────────────────────────────────────────────────────────


class TestUpdatePartner:
    @pytest.mark.integration
    def test_patch_partner_team_can_update_own(self, team_app) -> None:
        _, client, _, _ = team_app
        partner = _make_partner(full_name="Updated Name")
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.update_partner = AsyncMock()
            svc_instance.repo = MagicMock()
            svc_instance.repo.get_partner = AsyncMock(return_value=partner)
            resp = client.patch(
                f"/api/partners/{_PARTNER_ID}",
                json={"full_name": "Updated Name"},
            )
        assert resp.status_code == 200
        svc_instance.update_partner.assert_awaited_once()

    @pytest.mark.integration
    def test_patch_partner_team_forbidden_on_other(self, team_app) -> None:
        from fastapi import HTTPException

        _, client, _, _ = team_app
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.update_partner = AsyncMock(
                side_effect=HTTPException(status_code=403, detail="forbidden")
            )
            resp = client.patch(
                f"/api/partners/{_PARTNER_ID}",
                json={"full_name": "Hacker"},
            )
        assert resp.status_code == 403


class TestPartnerUpdateCommissionBounds:
    """default_commission_value is bounded on the PATCH request model."""

    @pytest.mark.unit
    @pytest.mark.parametrize(
        "payload",
        [
            {"default_commission_value": "-1"},
            {"default_commission_type": "percentage", "default_commission_value": "100.01"},
            {"default_commission_type": "percentage", "default_commission_value": "5000"},
            {"default_commission_type": "flat", "default_commission_value": "-0.01"},
            {"default_commission_value": "99999999999"},
        ],
    )
    def test_out_of_range_commission_is_refused(self, payload) -> None:
        from pydantic import ValidationError

        with pytest.raises(ValidationError):
            partners_module.PartnerUpdate(**payload)

    @pytest.mark.unit
    @pytest.mark.parametrize(
        "payload",
        [
            {},
            {"default_commission_value": "0"},
            {"default_commission_value": "12.5"},
            {"default_commission_type": "percentage", "default_commission_value": "100"},
            {"default_commission_type": "flat", "default_commission_value": "250000"},
        ],
    )
    def test_ordinary_commission_is_accepted(self, payload) -> None:
        partners_module.PartnerUpdate(**payload)

    @pytest.mark.integration
    def test_patch_with_negative_commission_returns_422(self, team_app) -> None:
        _, client, _, _ = team_app
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.update_partner = AsyncMock()
            resp = client.patch(
                f"/api/partners/{_PARTNER_ID}",
                json={"default_commission_value": "-5"},
            )
        assert resp.status_code == 422
        svc_instance.update_partner.assert_not_awaited()

    @pytest.mark.integration
    def test_patch_with_percentage_over_100_returns_422(self, team_app) -> None:
        _, client, _, _ = team_app
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.update_partner = AsyncMock()
            resp = client.patch(
                f"/api/partners/{_PARTNER_ID}",
                json={"default_commission_type": "percentage", "default_commission_value": "150"},
            )
        assert resp.status_code == 422
        svc_instance.update_partner.assert_not_awaited()


class TestPartnerCreateCommissionBounds:
    """default_commission_value is bounded on the POST request model too."""

    _BASE = {
        "full_name": "Test Partner",
        "email": "partner@example.com",
        "entity_type": "individual",
    }

    @pytest.mark.unit
    @pytest.mark.parametrize(
        "extra",
        [
            {"default_commission_type": "percentage", "default_commission_value": "150"},
            {"default_commission_value": "100.01"},
            {"default_commission_value": "-1"},
            {"default_commission_type": "flat", "default_commission_value": "-0.01"},
            {"default_commission_type": "flat", "default_commission_value": "99999999999"},
        ],
    )
    def test_out_of_range_commission_is_refused(self, extra) -> None:
        from pydantic import ValidationError

        with pytest.raises(ValidationError):
            partners_module.PartnerCreate(**self._BASE, **extra)

    @pytest.mark.unit
    @pytest.mark.parametrize(
        "extra",
        [
            {},
            {"default_commission_type": "percentage", "default_commission_value": "100"},
            {"default_commission_type": "percentage", "default_commission_value": "12.5"},
            {"default_commission_type": "flat", "default_commission_value": "250000"},
            {"default_commission_type": "flat", "default_commission_value": "0"},
        ],
    )
    def test_ordinary_commission_is_accepted(self, extra) -> None:
        partners_module.PartnerCreate(**self._BASE, **extra)

    @pytest.mark.integration
    def test_post_with_percentage_over_100_returns_422(self, team_app) -> None:
        _, client, _, _ = team_app
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.create_partner = AsyncMock()
            resp = client.post(
                "/api/partners",
                json={
                    **self._BASE,
                    "default_commission_type": "percentage",
                    "default_commission_value": "150",
                },
            )
        assert resp.status_code == 422
        svc_instance.create_partner.assert_not_awaited()


class TestPartnerUpdateMergedCommissionBounds:
    """A PATCH is checked against the stored type/value, not only the request."""

    @staticmethod
    def _patch(admin_app, stored: dict[str, Any], payload: dict[str, Any]):
        _, client, _, _ = admin_app
        partner = _make_partner(**stored)
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.update_partner = AsyncMock()
            svc_instance.repo = MagicMock()
            svc_instance.repo.get_partner = AsyncMock(return_value=partner)
            svc_instance.repo.get_commission_pair_for_update = AsyncMock(
                return_value=(partner.default_commission_type, partner.default_commission_value)
            )
            resp = client.patch(f"/api/partners/{_PARTNER_ID}", json=payload)
        return resp, svc_instance

    @pytest.mark.integration
    def test_value_only_over_100_on_stored_percentage_is_refused(self, admin_app) -> None:
        resp, svc = self._patch(
            admin_app,
            {"default_commission_type": "percentage", "default_commission_value": Decimal("10")},
            {"default_commission_value": "150"},
        )
        assert resp.status_code == 422
        svc.update_partner.assert_not_awaited()

    @pytest.mark.integration
    def test_type_only_to_percentage_on_stored_large_flat_is_refused(self, admin_app) -> None:
        resp, svc = self._patch(
            admin_app,
            {"default_commission_type": "flat", "default_commission_value": Decimal("250000")},
            {"default_commission_type": "percentage"},
        )
        assert resp.status_code == 422
        svc.update_partner.assert_not_awaited()

    @pytest.mark.integration
    @pytest.mark.parametrize(
        ("stored", "payload"),
        [
            (
                {
                    "default_commission_type": "percentage",
                    "default_commission_value": Decimal("10"),
                },
                {"default_commission_value": "50"},
            ),
            (
                {"default_commission_type": "flat", "default_commission_value": Decimal("250000")},
                {"default_commission_value": "300000"},
            ),
            (
                {"default_commission_type": "flat", "default_commission_value": Decimal("20")},
                {"default_commission_type": "percentage"},
            ),
            (
                {
                    "default_commission_type": "percentage",
                    "default_commission_value": Decimal("10"),
                },
                {"default_commission_type": "flat"},
            ),
            (
                {
                    "default_commission_type": "percentage",
                    "default_commission_value": Decimal("10"),
                },
                {"full_name": "Renamed"},
            ),
        ],
    )
    def test_valid_patch_is_accepted(self, admin_app, stored, payload) -> None:
        resp, svc = self._patch(admin_app, stored, payload)
        assert resp.status_code == 200
        svc.update_partner.assert_awaited_once()


class TestPartnerUpdateCommissionCheckRunsUnderLock:
    """The stored pair is read FOR UPDATE inside the write transaction."""

    @pytest.mark.integration
    def test_check_uses_locked_read_inside_write_transaction(self, admin_app) -> None:
        _, client, _, conn = admin_app
        events: list[str] = []

        class _Tx:
            async def __aenter__(self):
                events.append("begin")

            async def __aexit__(self, exc_type, *args):
                events.append("rollback" if exc_type else "commit")

        conn.transaction = MagicMock(side_effect=lambda: _Tx())
        # The row the unlocked read saw is (flat, 10); by the time the locked
        # read runs, a concurrent PATCH has made it (flat, 250000).
        unlocked = _make_partner(
            default_commission_type="flat", default_commission_value=Decimal("10")
        )

        async def locked_read(_pid):
            events.append("select_for_update")
            return ("flat", Decimal("250000"))

        async def write(*_a, **_k):
            events.append("update")

        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc = MockSvc.return_value
            svc.repo = MagicMock()
            svc.repo.get_partner = AsyncMock(return_value=unlocked)
            svc.repo.get_commission_pair_for_update = AsyncMock(side_effect=locked_read)
            svc.update_partner = AsyncMock(side_effect=write)
            resp = client.patch(
                f"/api/partners/{_PARTNER_ID}", json={"default_commission_type": "percentage"}
            )
        # Validated against the locked (flat, 250000), not the stale (flat, 10).
        assert resp.status_code == 422
        assert events == ["begin", "select_for_update", "rollback"]
        svc.update_partner.assert_not_awaited()

    @pytest.mark.integration
    def test_valid_half_update_locks_then_writes_in_one_transaction(self, admin_app) -> None:
        _, client, _, conn = admin_app
        events: list[str] = []

        class _Tx:
            async def __aenter__(self):
                events.append("begin")

            async def __aexit__(self, exc_type, *args):
                events.append("rollback" if exc_type else "commit")

        conn.transaction = MagicMock(side_effect=lambda: _Tx())

        async def locked_read(_pid):
            events.append("select_for_update")
            return ("percentage", Decimal("10"))

        async def write(*_a, **_k):
            events.append("update")

        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc = MockSvc.return_value
            svc.repo = MagicMock()
            svc.repo.get_partner = AsyncMock(return_value=_make_partner())
            svc.repo.get_commission_pair_for_update = AsyncMock(side_effect=locked_read)
            svc.update_partner = AsyncMock(side_effect=write)
            resp = client.patch(
                f"/api/partners/{_PARTNER_ID}", json={"default_commission_value": "50"}
            )
        assert resp.status_code == 200
        assert events == ["begin", "select_for_update", "update", "commit"]

    @pytest.mark.integration
    def test_both_fields_take_no_extra_lock_read(self, admin_app) -> None:
        _, client, _, _ = admin_app
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc = MockSvc.return_value
            svc.repo = MagicMock()
            svc.repo.get_partner = AsyncMock(return_value=_make_partner())
            svc.repo.get_commission_pair_for_update = AsyncMock()
            svc.update_partner = AsyncMock()
            resp = client.patch(
                f"/api/partners/{_PARTNER_ID}",
                json={"default_commission_type": "flat", "default_commission_value": "5"},
            )
        assert resp.status_code == 200
        svc.repo.get_commission_pair_for_update.assert_not_awaited()


# ── 5. activate / deactivate ──────────────────────────────────────────────────


class TestActivateDeactivate:
    @pytest.mark.integration
    def test_activate_requires_admin_team_gets_403(self, team_app) -> None:
        # Router-level _require_admin fires before any service call
        _, client, _, _ = team_app
        resp = client.post(f"/api/partners/{_PARTNER_ID}/activate")
        assert resp.status_code == 403

    @pytest.mark.integration
    def test_activate_admin_succeeds_204(self, admin_app) -> None:
        _, client, _, _ = admin_app
        with (
            patch("backend.app.routers.partners.PartnersService") as MockSvc,
            patch("backend.services.crm.partners.emails.enqueue_welcome", new=AsyncMock()),
        ):
            svc_instance = MockSvc.return_value
            svc_instance.activate_partner = AsyncMock(return_value=True)
            resp = client.post(f"/api/partners/{_PARTNER_ID}/activate")
        assert resp.status_code == 204

    @pytest.mark.integration
    def test_activate_on_non_pending_409_and_no_welcome(self, admin_app) -> None:
        # Q31/be-crm-q14b: activate on a partner that is not 'pending_approval'
        # is a 409 with a fixed code, and no welcome email is queued.
        _, client, _, _ = admin_app
        with (
            patch("backend.app.routers.partners.PartnersService") as MockSvc,
            patch(
                "backend.services.crm.partners.emails.enqueue_welcome", new=AsyncMock()
            ) as welcome,
        ):
            svc_instance = MockSvc.return_value
            svc_instance.activate_partner = AsyncMock(return_value=False)
            resp = client.post(f"/api/partners/{_PARTNER_ID}/activate")
        assert resp.status_code == 409
        assert resp.json() == {"detail": {"code": "partner_not_pending"}}
        welcome.assert_not_awaited()

    @pytest.mark.integration
    def test_deactivate_admin_succeeds_204(self, admin_app) -> None:
        _, client, _, _ = admin_app
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.deactivate_partner = AsyncMock()
            resp = client.post(f"/api/partners/{_PARTNER_ID}/deactivate")
        assert resp.status_code == 204

    @pytest.mark.integration
    def test_deactivate_requires_admin_team_gets_403(self, team_app) -> None:
        # Router-level _require_admin fires before any service call
        _, client, _, _ = team_app
        resp = client.post(f"/api/partners/{_PARTNER_ID}/deactivate")
        assert resp.status_code == 403


# ── 5b. reactivate (owner decision Q31, 2026-12-15) ───────────────────────────


class TestReactivate:
    @pytest.mark.integration
    def test_reactivate_requires_admin_team_gets_403(self, team_app) -> None:
        # Router-level _require_admin fires before any service call
        _, client, _, _ = team_app
        resp = client.post(f"/api/partners/{_PARTNER_ID}/reactivate")
        assert resp.status_code == 403

    @pytest.mark.integration
    def test_reactivate_finance_role_gets_403(self, finance_app) -> None:
        # Q31: reactivate uses the same guard as activate (_require_admin), and
        # activate does NOT admit finance — finance permission alone stays 403.
        _, client, _, _ = finance_app
        resp = client.post(f"/api/partners/{_PARTNER_ID}/reactivate")
        assert resp.status_code == 403

    @pytest.mark.integration
    def test_reactivate_admin_succeeds_204(self, admin_app) -> None:
        _, client, _, _ = admin_app
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.reactivate_partner = AsyncMock()
            resp = client.post(f"/api/partners/{_PARTNER_ID}/reactivate")
        assert resp.status_code == 204
        svc_instance.reactivate_partner.assert_awaited_once()

    @pytest.mark.integration
    def test_reactivate_not_inactive_409(self, admin_app) -> None:
        from fastapi import HTTPException

        _, client, _, _ = admin_app
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.reactivate_partner = AsyncMock(
                side_effect=HTTPException(status_code=409, detail={"code": "partner_not_inactive"})
            )
            resp = client.post(f"/api/partners/{_PARTNER_ID}/reactivate")
        assert resp.status_code == 409
        assert resp.json() == {"detail": {"code": "partner_not_inactive"}}

    @pytest.mark.integration
    def test_reactivate_absent_404(self, admin_app) -> None:
        from fastapi import HTTPException

        _, client, _, _ = admin_app
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.reactivate_partner = AsyncMock(
                side_effect=HTTPException(status_code=404, detail="partner not found")
            )
            resp = client.post(f"/api/partners/{_PARTNER_ID}/reactivate")
        assert resp.status_code == 404


# ── 6. reassign / bulk-reassign ───────────────────────────────────────────────


class TestReassign:
    @pytest.mark.integration
    def test_reassign_admin_succeeds_204(self, admin_app) -> None:
        _, client, _, _ = admin_app
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.reassign_partner = AsyncMock()
            resp = client.post(
                f"/api/partners/{_PARTNER_ID}/reassign",
                json={"new_user_id": str(_TEAM_ID), "reason": "reorganisation"},
            )
        assert resp.status_code == 204

    @pytest.mark.integration
    def test_reassign_requires_reason_400_on_empty(self, admin_app) -> None:
        _, client, _, _ = admin_app
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.reassign_partner = AsyncMock(
                side_effect=ValueError("reason is required for reassignment")
            )
            resp = client.post(
                f"/api/partners/{_PARTNER_ID}/reassign",
                json={"new_user_id": str(_TEAM_ID), "reason": ""},
            )
        assert resp.status_code == 400

    @pytest.mark.integration
    def test_reassign_requires_admin_team_forbidden(self, team_app) -> None:
        # Router-level _require_admin fires before any service call
        _, client, _, _ = team_app
        resp = client.post(
            f"/api/partners/{_PARTNER_ID}/reassign",
            json={"new_user_id": str(_TEAM_ID), "reason": "test"},
        )
        assert resp.status_code == 403

    @pytest.mark.integration
    def test_bulk_reassign_admin_only_success(self, admin_app) -> None:
        _, client, _, _ = admin_app
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.reassign_partner = AsyncMock()
            resp = client.post(
                "/api/partners/bulk-reassign",
                json={
                    "partner_ids": [str(_PARTNER_ID)],
                    "new_user_id": str(_TEAM_ID),
                    "reason": "bulk test",
                },
            )
        assert resp.status_code == 204

    @pytest.mark.integration
    def test_bulk_reassign_team_forbidden(self, team_app) -> None:
        # Router-level _require_admin fires before any service call
        _, client, _, _ = team_app
        resp = client.post(
            "/api/partners/bulk-reassign",
            json={
                "partner_ids": [str(_PARTNER_ID)],
                "new_user_id": str(_TEAM_ID),
                "reason": "test",
            },
        )
        assert resp.status_code == 403


# ── 7. referrals ──────────────────────────────────────────────────────────────


class TestReferrals:
    def _make_referral(self) -> MagicMock:
        r = MagicMock()
        r.id = _REFERRAL_ID
        r.partner_id = _PARTNER_ID
        r.practice_id = _PROCESS_ID
        r.share_percent = Decimal("100.00")
        r.referred_at = _NOW
        r.referred_by_user_id = _USER_ID
        r.notes = None
        return r

    @pytest.mark.integration
    def test_list_referrals_scoped_by_role(self, admin_app) -> None:
        _, client, _, _ = admin_app
        ref = self._make_referral()
        with (
            patch("backend.app.routers.partners.verify_partner_access_with_role") as mock_verify,
            patch("backend.app.routers.partners.PartnersService") as MockSvc,
        ):

            async def _verify(*a, **kw):
                return _make_partner()

            mock_verify.side_effect = _verify
            svc_instance = MockSvc.return_value
            svc_instance.repo = MagicMock()
            svc_instance.repo.list_referrals_for_partner = AsyncMock(return_value=[ref])
            resp = client.get(f"/api/partners/{_PARTNER_ID}/referrals")
        assert resp.status_code == 200
        assert len(resp.json()) == 1

    @pytest.mark.integration
    def test_create_referral_success_201(self, admin_app) -> None:
        # CATA-3: create_referral no longer calls verify_partner_access_with_role.
        # Admin role: _require_team_or_admin passes, then directly checks partner exists.
        _, client, _, _ = admin_app
        partner = _make_partner()
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.repo = MagicMock()
            svc_instance.repo.get_partner = AsyncMock(return_value=partner)
            svc_instance.repo.insert_referral = AsyncMock(return_value=_REFERRAL_ID)
            resp = client.post(
                f"/api/partners/{_PARTNER_ID}/referrals",
                json={"practice_id": 1},
            )
        assert resp.status_code == 201
        data = resp.json()
        assert data["id"] == str(_REFERRAL_ID)

    @pytest.mark.integration
    def test_create_referral_process_conflict_409(self, admin_app) -> None:
        # asyncpg.UniqueViolationError has a non-standard constructor — use a
        # plain Exception with "unique" in the message to trigger the fallback.
        _, client, _, _ = admin_app
        partner = _make_partner()
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.repo = MagicMock()
            svc_instance.repo.get_partner = AsyncMock(return_value=partner)
            svc_instance.repo.insert_referral = AsyncMock(
                side_effect=Exception(
                    "unique constraint violation on partner_referrals_practice_unique_v1"
                )
            )
            resp = client.post(
                f"/api/partners/{_PARTNER_ID}/referrals",
                json={"practice_id": 1},
            )
        assert resp.status_code == 409

    @pytest.mark.integration
    def test_swap_referral_admin_only(self, admin_app) -> None:
        _, client, _, _ = admin_app
        new_partner_id = uuid.uuid4()
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.repo = MagicMock()
            svc_instance.repo.update_referral_partner = AsyncMock()
            resp = client.patch(
                f"/api/partners/referrals/{_REFERRAL_ID}",
                json={"new_partner_id": str(new_partner_id)},
            )
        assert resp.status_code == 204

    @pytest.mark.integration
    def test_swap_referral_team_forbidden(self, team_app) -> None:
        _, client, _, _ = team_app
        new_partner_id = uuid.uuid4()
        resp = client.patch(
            f"/api/partners/referrals/{_REFERRAL_ID}",
            json={"new_partner_id": str(new_partner_id)},
        )
        assert resp.status_code == 403

    @pytest.mark.integration
    def test_delete_referral_admin_success(self, admin_app) -> None:
        _, client, _, _ = admin_app
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.repo = MagicMock()
            svc_instance.repo.delete_referral = AsyncMock()
            resp = client.delete(f"/api/partners/referrals/{_REFERRAL_ID}")
        assert resp.status_code == 204

    @pytest.mark.integration
    def test_delete_referral_blocked_when_commissions_exist_409(self, admin_app) -> None:
        _, client, _, _ = admin_app
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.repo = MagicMock()
            svc_instance.repo.delete_referral = AsyncMock(
                side_effect=RuntimeError("Cannot delete referral with commissions recorded")
            )
            resp = client.delete(f"/api/partners/referrals/{_REFERRAL_ID}")
        assert resp.status_code == 409

    @pytest.mark.integration
    def test_delete_referral_team_forbidden(self, team_app) -> None:
        _, client, _, _ = team_app
        resp = client.delete(f"/api/partners/referrals/{_REFERRAL_ID}")
        assert resp.status_code == 403


# ── 7b. CATA-3: Forbid partner self-assignment to referrals ──────────────────


class TestCreateReferralCata3:
    """CATA-3: partner role cannot self-assign to referrals; team must own partner."""

    @pytest.mark.integration
    def test_create_referral_forbidden_for_partner_role(self, partner_app) -> None:
        """Partner-role user cannot POST to /referrals endpoint at all."""
        _, client, _, _ = partner_app
        resp = client.post(
            f"/api/partners/{_PARTNER_ID}/referrals",
            json={"practice_id": 1, "notes": "fraud attempt"},
        )
        assert resp.status_code == 403
        assert "team or admin" in resp.json()["detail"].lower()

    @pytest.mark.integration
    def test_create_referral_team_cannot_attach_unowned_partner(self, team_app) -> None:
        """Team member A cannot create a referral for a partner owned by team member B."""
        _, client, pool, conn = team_app
        # Partner is assigned to a DIFFERENT user (_USER_ID), not the team member (_TEAM_ID)
        partner_owned_by_other = _make_partner(assigned_to=_USER_ID)
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.repo = MagicMock()
            svc_instance.repo.get_partner = AsyncMock(return_value=partner_owned_by_other)
            resp = client.post(
                f"/api/partners/{_PARTNER_ID}/referrals",
                json={"practice_id": 1},
            )
        assert resp.status_code == 403
        assert (
            "team members may only create referrals for partners they own" in resp.json()["detail"]
        )

    @pytest.mark.integration
    def test_create_referral_team_own_partner_no_practice_client_forbidden(
        self, team_app, fake_team
    ) -> None:
        """Q12: a practice with no client is unassigned, so only an admin may attach a referral."""
        _, client, pool, conn = team_app
        partner_owned_by_team = _make_partner(assigned_to=fake_team["user_id"])
        practice_row = {"id": _PROCESS_ID, "client_id": None}
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.repo = MagicMock()
            svc_instance.repo.get_partner = AsyncMock(return_value=partner_owned_by_team)
            svc_instance.repo.insert_referral = AsyncMock(return_value=_REFERRAL_ID)
            conn.fetchrow = AsyncMock(return_value=practice_row)
            resp = client.post(
                f"/api/partners/{_PARTNER_ID}/referrals",
                json={"practice_id": 1},
            )
        assert resp.status_code == 403
        assert resp.json()["detail"] == "practices of unassigned clients are admin-only"
        svc_instance.repo.insert_referral.assert_not_awaited()

    @pytest.mark.integration
    def test_create_referral_admin_bypasses_ownership_check(self, admin_app) -> None:
        """Admin can create referrals for any partner without ownership check."""
        _, client, pool, conn = admin_app
        partner = _make_partner(assigned_to=_TEAM_ID)  # owned by team, not admin
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.repo = MagicMock()
            svc_instance.repo.get_partner = AsyncMock(return_value=partner)
            svc_instance.repo.insert_referral = AsyncMock(return_value=_REFERRAL_ID)
            resp = client.post(
                f"/api/partners/{_PARTNER_ID}/referrals",
                json={"practice_id": 1},
            )
        assert resp.status_code == 201


class TestCreateReferralJobTitleStaff:
    """Ownership checks bind every non-admin staff member, whatever the role title."""

    @staticmethod
    def _job_title_app(mock_db_pool) -> tuple[TestClient, AsyncMock, dict[str, Any]]:
        pool, conn = mock_db_pool
        staff = {
            "user_id": str(_TEAM_ID),
            "email": "staff@test.invalid",
            "role": "Tax Lead",
            "permissions": [],
        }
        app = _make_app(staff, pool)
        return TestClient(app, raise_server_exceptions=False), conn, staff

    @pytest.mark.integration
    def test_job_title_staff_cannot_attach_unowned_partner(self, mock_db_pool) -> None:
        client, _, _ = self._job_title_app(mock_db_pool)
        partner_owned_by_other = _make_partner(assigned_to=str(_USER_ID))
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.repo = MagicMock()
            svc_instance.repo.get_partner = AsyncMock(return_value=partner_owned_by_other)
            svc_instance.repo.insert_referral = AsyncMock(return_value=_REFERRAL_ID)
            resp = client.post(f"/api/partners/{_PARTNER_ID}/referrals", json={"practice_id": 1})
        assert resp.status_code == 403
        svc_instance.repo.insert_referral.assert_not_awaited()

    @pytest.mark.integration
    def test_job_title_staff_cannot_attach_practice_of_another_owner(self, mock_db_pool) -> None:
        client, conn, staff = self._job_title_app(mock_db_pool)
        own_partner = _make_partner(assigned_to=staff["user_id"])
        conn.fetchrow = AsyncMock(
            side_effect=[
                {"id": 1, "client_id": 7},
                {"assigned_to": str(_USER_ID)},
            ]
        )
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.repo = MagicMock()
            svc_instance.repo.get_partner = AsyncMock(return_value=own_partner)
            svc_instance.repo.insert_referral = AsyncMock(return_value=_REFERRAL_ID)
            resp = client.post(f"/api/partners/{_PARTNER_ID}/referrals", json={"practice_id": 1})
        assert resp.status_code == 403
        svc_instance.repo.insert_referral.assert_not_awaited()

    @pytest.mark.integration
    def test_job_title_staff_owning_partner_and_practice_passes(self, mock_db_pool) -> None:
        client, conn, staff = self._job_title_app(mock_db_pool)
        own_partner = _make_partner(assigned_to=staff["user_id"])
        conn.fetchrow = AsyncMock(
            side_effect=[
                {"id": 1, "client_id": 7},
                {"assigned_to": f"  {staff['email'].upper()}  "},
            ]
        )
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.repo = MagicMock()
            svc_instance.repo.get_partner = AsyncMock(return_value=own_partner)
            svc_instance.repo.insert_referral = AsyncMock(return_value=_REFERRAL_ID)
            resp = client.post(f"/api/partners/{_PARTNER_ID}/referrals", json={"practice_id": 1})
        assert resp.status_code == 201


class TestCreateReferralPositiveOwnership:
    """Q12 (2026-12-15): non-admins attach referrals only to clients assigned to their e-mail."""

    @pytest.mark.integration
    def test_team_owner_client_assigned_to_their_email_passes(self, team_app, fake_team) -> None:
        _, client, _, conn = team_app
        own_partner = _make_partner(assigned_to=fake_team["user_id"])
        conn.fetchrow = AsyncMock(
            side_effect=[
                {"id": 1, "client_id": 7},
                {"assigned_to": "  TEAM@BALIZERO.COM  "},
            ]
        )
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.repo = MagicMock()
            svc_instance.repo.get_partner = AsyncMock(return_value=own_partner)
            svc_instance.repo.insert_referral = AsyncMock(return_value=_REFERRAL_ID)
            resp = client.post(f"/api/partners/{_PARTNER_ID}/referrals", json={"practice_id": 1})
        assert resp.status_code == 201
        assert resp.json()["id"] == str(_REFERRAL_ID)
        svc_instance.repo.insert_referral.assert_awaited_once()

    @pytest.mark.integration
    def test_team_owner_client_assigned_to_another_email_forbidden(
        self, team_app, fake_team
    ) -> None:
        _, client, _, conn = team_app
        own_partner = _make_partner(assigned_to=fake_team["user_id"])
        conn.fetchrow = AsyncMock(
            side_effect=[
                {"id": 1, "client_id": 7},
                {"assigned_to": "other.consultant@test.invalid"},
            ]
        )
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.repo = MagicMock()
            svc_instance.repo.get_partner = AsyncMock(return_value=own_partner)
            svc_instance.repo.insert_referral = AsyncMock(return_value=_REFERRAL_ID)
            resp = client.post(f"/api/partners/{_PARTNER_ID}/referrals", json={"practice_id": 1})
        assert resp.status_code == 403
        assert resp.json()["detail"] == (
            "team members may only attach referrals to practices they own"
        )
        svc_instance.repo.insert_referral.assert_not_awaited()

    @pytest.mark.integration
    @pytest.mark.parametrize("assigned_to", [None, "   "])
    def test_team_owner_unassigned_client_forbidden(self, team_app, fake_team, assigned_to) -> None:
        _, client, _, conn = team_app
        own_partner = _make_partner(assigned_to=fake_team["user_id"])
        conn.fetchrow = AsyncMock(
            side_effect=[
                {"id": 1, "client_id": 7},
                {"assigned_to": assigned_to},
            ]
        )
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.repo = MagicMock()
            svc_instance.repo.get_partner = AsyncMock(return_value=own_partner)
            svc_instance.repo.insert_referral = AsyncMock(return_value=_REFERRAL_ID)
            resp = client.post(f"/api/partners/{_PARTNER_ID}/referrals", json={"practice_id": 1})
        assert resp.status_code == 403
        assert resp.json()["detail"] == "practices of unassigned clients are admin-only"
        svc_instance.repo.insert_referral.assert_not_awaited()

    @pytest.mark.integration
    def test_admin_unassigned_client_passes(self, admin_app) -> None:
        _, client, _, conn = admin_app
        partner = _make_partner(assigned_to=_TEAM_ID)
        conn.fetchrow = AsyncMock(return_value={"id": 1, "client_id": 7})
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.repo = MagicMock()
            svc_instance.repo.get_partner = AsyncMock(return_value=partner)
            svc_instance.repo.insert_referral = AsyncMock(return_value=_REFERRAL_ID)
            resp = client.post(f"/api/partners/{_PARTNER_ID}/referrals", json={"practice_id": 1})
        assert resp.status_code == 201
        svc_instance.repo.insert_referral.assert_awaited_once()
        conn.fetchrow.assert_not_awaited()

    @pytest.mark.integration
    @pytest.mark.parametrize("email", [None, "", "   "])
    def test_caller_without_email_forbidden(self, mock_db_pool, email) -> None:
        pool, conn = mock_db_pool
        caller: dict[str, Any] = {
            "user_id": str(_TEAM_ID),
            "role": "team",
            "permissions": [],
        }
        if email is not None:
            caller["email"] = email
        client = TestClient(_make_app(caller, pool), raise_server_exceptions=False)
        own_partner = _make_partner(assigned_to=caller["user_id"])
        conn.fetchrow = AsyncMock(
            side_effect=[
                {"id": 1, "client_id": 7},
                {"assigned_to": "other.consultant@test.invalid"},
            ]
        )
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.repo = MagicMock()
            svc_instance.repo.get_partner = AsyncMock(return_value=own_partner)
            svc_instance.repo.insert_referral = AsyncMock(return_value=_REFERRAL_ID)
            resp = client.post(f"/api/partners/{_PARTNER_ID}/referrals", json={"practice_id": 1})
        assert resp.status_code == 403
        assert resp.json()["detail"] == (
            "team members may only attach referrals to practices they own"
        )
        svc_instance.repo.insert_referral.assert_not_awaited()


# ── 8. commissions ────────────────────────────────────────────────────────────


class TestJobTitleStaffListAndCreate:
    """Every non-admin staff member lists and creates partners as their owner."""

    @staticmethod
    def _client(mock_db_pool, role: str, email: str) -> tuple[TestClient, dict[str, Any]]:
        pool, _ = mock_db_pool
        user = {"user_id": str(_TEAM_ID), "email": email, "role": role, "permissions": []}
        return TestClient(_make_app(user, pool), raise_server_exceptions=False), user

    @pytest.mark.integration
    @pytest.mark.parametrize("query", ["", f"?assigned_to={_USER_ID}"])
    def test_job_title_staff_list_is_scoped_to_their_own_partners(
        self, mock_db_pool, query
    ) -> None:
        client, staff = self._client(mock_db_pool, "Tax Lead", "staff@test.invalid")
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.list_partners = AsyncMock(return_value=[])
            resp = client.get(f"/api/partners{query}")
        assert resp.status_code == 200
        assert svc_instance.list_partners.await_args.kwargs["scope_to"] == staff["user_id"]

    @pytest.mark.integration
    def test_admin_list_keeps_the_owner_filter_it_names(self, admin_app) -> None:
        _, client, _, _ = admin_app
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.list_partners = AsyncMock(return_value=[])
            named = client.get(f"/api/partners?assigned_to={_TEAM_ID}")
            unfiltered = client.get("/api/partners")
        assert named.status_code == 200 and unfiltered.status_code == 200
        calls = svc_instance.list_partners.await_args_list
        assert calls[0].kwargs["assigned_to"] == str(_TEAM_ID)
        assert calls[1].kwargs["assigned_to"] is None
        assert calls[0].kwargs["scope_to"] is None
        assert calls[1].kwargs["scope_to"] is None

    @pytest.mark.integration
    @pytest.mark.parametrize("named_owner", [None, str(_USER_ID)])
    def test_job_title_staff_owns_the_partner_they_create(self, mock_db_pool, named_owner) -> None:
        client, staff = self._client(mock_db_pool, "Tax Lead", "staff@test.invalid")
        body = {"full_name": "Hotel Kama", "email": "h@k.io", "entity_type": "corporate_pt"}
        if named_owner is not None:
            body["assigned_to"] = named_owner
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.create_partner = AsyncMock(return_value=_PARTNER_ID)
            svc_instance.repo = MagicMock()
            svc_instance.repo.get_partner = AsyncMock(
                return_value=_make_partner(assigned_to=staff["user_id"])
            )
            resp = client.post("/api/partners", json=body)
        assert resp.status_code == 201
        assert svc_instance.create_partner.await_args.kwargs["assigned_to"] == staff["user_id"]

    @pytest.mark.integration
    @pytest.mark.parametrize("named_owner", [None, str(_TEAM_ID)])
    def test_admin_create_keeps_the_owner_it_names(self, admin_app, named_owner) -> None:
        _, client, _, _ = admin_app
        body = {"full_name": "Hotel Kama", "email": "h@k.io", "entity_type": "corporate_pt"}
        if named_owner is not None:
            body["assigned_to"] = named_owner
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.create_partner = AsyncMock(return_value=_PARTNER_ID)
            svc_instance.repo = MagicMock()
            svc_instance.repo.get_partner = AsyncMock(return_value=_make_partner())
            resp = client.post("/api/partners", json=body)
        assert resp.status_code == 201
        assert svc_instance.create_partner.await_args.kwargs["assigned_to"] == named_owner


class TestPartnerStaffRolesAreTheTeamRoster:
    """The staff roles admitted to the partner routes are the canonical team roster."""

    @pytest.mark.unit
    def test_the_partner_staff_roles_are_the_team_roster(self) -> None:
        from backend.app.utils.service_accounts import TEAM_ROLES

        assert partners_module._INTERNAL_ROLES_ALWAYS_ALLOWED == TEAM_ROLES

    @pytest.mark.unit
    @pytest.mark.parametrize(
        "role", ["Consultant", "Marketing Advisory", "Finance & Client Services Coordinator"]
    )
    def test_every_roster_title_reaches_the_partner_routes(self, role) -> None:
        user = {"role": role, "email": "staff@test.invalid", "permissions": []}
        assert partners_module._require_team_or_admin(user) is None  # no raise

    @pytest.mark.unit
    @pytest.mark.parametrize("role", ["client", "partner", "user", "", "monitoring", "group_staff"])
    def test_a_role_outside_the_roster_stays_refused(self, role) -> None:
        from fastapi import HTTPException

        user = {"role": role, "email": "someone@test.invalid", "permissions": []}
        with pytest.raises(HTTPException) as exc_info:
            partners_module._require_team_or_admin(user)
        assert exc_info.value.status_code == 403

    @pytest.mark.integration
    def test_a_roster_title_lists_only_its_own_partners(self, mock_db_pool) -> None:
        pool, _ = mock_db_pool
        staff = {
            "user_id": str(_TEAM_ID),
            "email": "staff@test.invalid",
            "role": "Finance & Client Services Coordinator",
            "permissions": [],
        }
        client = TestClient(_make_app(staff, pool), raise_server_exceptions=False)
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.list_partners = AsyncMock(return_value=[])
            resp = client.get("/api/partners")
        assert resp.status_code == 200
        assert svc_instance.list_partners.await_args.kwargs["scope_to"] == staff["user_id"]


class _NoopTransaction:
    async def __aenter__(self) -> None:
        return None

    async def __aexit__(self, *exc: Any) -> bool:
        return False


class TestClawbackAmountThroughTheRoute:
    """The real engine behind the route: a refused amount is a 400 and nothing is written.

    The repository is a stub because the route runs on the TestClient's own event loop, which
    cannot share an asyncpg connection with the test; the setting read finds no row.
    """

    @staticmethod
    def _paid() -> PartnerCommission:
        now = datetime.now(timezone.utc)
        return PartnerCommission(
            id=_COMMISSION_ID,
            partner_id=_PARTNER_ID,
            entry_type="accrual",
            base_amount_idr=Decimal("10000000"),
            commission_type_snapshot="percentage",
            commission_value_snapshot=Decimal("10.0"),
            rule_source="partner_default",
            gross_amount_idr=Decimal("1000000"),
            withholding_category="pph23",
            withholding_rate=Decimal("2.0"),
            withholding_amount_idr=Decimal("20000"),
            net_amount_idr=Decimal("980000.00"),
            status="paid",
            accrued_at=now,
            eligible_for_approval_at=now,
            created_at=now,
        )

    def _post(self, admin_app, amount: str) -> tuple[Any, list[dict[str, Any]]]:
        _, client, _, conn = admin_app
        inserted: list[dict[str, Any]] = []
        paid = self._paid()
        conn.transaction = MagicMock(return_value=_NoopTransaction())

        class _StubRepo:
            def __init__(self, conn: Any) -> None:
                pass

            async def get_commission(self, commission_id: Any) -> PartnerCommission:
                return paid

            async def get_commission_for_update(self, commission_id: Any) -> PartnerCommission:
                return paid

            async def transaction_isolation(self) -> str:
                return "read committed"

            async def sum_active_clawbacks(self, commission_id: Any) -> Decimal:
                return Decimal("0")

            async def insert_commission(self, **kwargs: Any) -> uuid.UUID:
                inserted.append(kwargs)
                return uuid.UUID("ffffffff-0000-0000-0000-000000000001")

        with patch("backend.services.crm.partners.commission_engine.PartnersRepository", _StubRepo):
            resp = client.post(
                f"/api/partners/commissions/{_COMMISSION_ID}/clawback",
                json={"reason": "refund", "amount_idr": amount},
            )
        return resp, inserted

    @pytest.mark.integration
    @pytest.mark.parametrize("amount", ["0.001", "1E+30"])
    def test_a_refused_amount_is_a_400_and_nothing_is_written(self, admin_app, amount) -> None:
        resp, inserted = self._post(admin_app, amount)
        assert resp.status_code == 400
        assert "at most the commission net amount" in resp.json()["detail"]
        assert inserted == []

    @pytest.mark.integration
    def test_a_half_cent_is_stored_as_the_ledger_rounds_it(self, admin_app) -> None:
        resp, inserted = self._post(admin_app, "0.005")
        assert resp.status_code == 201
        assert len(inserted) == 1
        assert inserted[0]["gross_amount_idr"] == Decimal("-0.01")
        assert inserted[0]["net_amount_idr"] == Decimal("-0.01")


class TestCommissions:
    @pytest.mark.integration
    def test_list_commissions_scoped(self, admin_app) -> None:
        _, client, _, _ = admin_app
        with (
            patch("backend.app.routers.partners.verify_partner_access_with_role") as mock_verify,
            patch("backend.app.routers.partners.PartnersService") as MockSvc,
        ):

            async def _verify(*a, **kw):
                return _make_partner()

            mock_verify.side_effect = _verify
            svc_instance = MockSvc.return_value
            svc_instance.repo = MagicMock()
            svc_instance.repo.list_commissions_for_partner = AsyncMock(return_value=[])
            resp = client.get(f"/api/partners/{_PARTNER_ID}/commissions")
        assert resp.status_code == 200
        assert resp.json() == []

    @pytest.mark.integration
    def test_approve_commission_admin_and_finance(self, admin_app) -> None:
        _, client, _, _ = admin_app
        with patch("backend.app.routers.partners.CommissionEngine") as MockEngine:
            engine_instance = MockEngine.return_value
            engine_instance.approve = AsyncMock()
            resp = client.post(f"/api/partners/commissions/{_COMMISSION_ID}/approve")
        assert resp.status_code == 204

    @pytest.mark.integration
    def test_approve_commission_team_forbidden(self, team_app) -> None:
        _, client, _, _ = team_app
        resp = client.post(f"/api/partners/commissions/{_COMMISSION_ID}/approve")
        assert resp.status_code == 403

    @pytest.mark.integration
    def test_mark_paid_admin_succeeds_204(self, admin_app) -> None:
        _, client, _, _ = admin_app
        with (
            patch("backend.app.routers.partners.CommissionEngine") as MockEngine,
            patch(
                "backend.services.crm.partners.emails.enqueue_commission_earned", new=AsyncMock()
            ),
        ):
            engine_instance = MockEngine.return_value
            engine_instance.mark_paid = AsyncMock()
            resp = client.post(
                f"/api/partners/commissions/{_COMMISSION_ID}/mark-paid",
                json={"paid_via": "BCA", "payment_reference": "TX123"},
            )
        assert resp.status_code == 204

    @pytest.mark.integration
    def test_mark_paid_requires_finance_perm_non_admin_403(self, team_app) -> None:
        _, client, _, _ = team_app
        resp = client.post(
            f"/api/partners/commissions/{_COMMISSION_ID}/mark-paid",
            json={"paid_via": "BCA", "payment_reference": "TX123"},
        )
        # team role hits _require_admin first → 403
        assert resp.status_code == 403

    @pytest.mark.integration
    def test_clawback_admin_returns_new_commission_id(self, admin_app) -> None:
        new_cid = uuid.uuid4()
        _, client, _, _ = admin_app
        with patch("backend.app.routers.partners.CommissionEngine") as MockEngine:
            engine_instance = MockEngine.return_value
            engine_instance.clawback = AsyncMock(return_value=new_cid)
            resp = client.post(
                f"/api/partners/commissions/{_COMMISSION_ID}/clawback",
                json={"reason": "client cancelled"},
            )
        assert resp.status_code == 201
        assert resp.json()["id"] == str(new_cid)

    @pytest.mark.integration
    def test_clawback_team_forbidden(self, team_app) -> None:
        _, client, _, _ = team_app
        resp = client.post(
            f"/api/partners/commissions/{_COMMISSION_ID}/clawback",
            json={"reason": "test"},
        )
        assert resp.status_code == 403

    @pytest.mark.integration
    def test_waive_admin_succeeds_204(self, admin_app) -> None:
        _, client, _, _ = admin_app
        with patch("backend.app.routers.partners.CommissionEngine") as MockEngine:
            engine_instance = MockEngine.return_value
            engine_instance.waive_clawback = AsyncMock()
            resp = client.post(
                f"/api/partners/commissions/{_COMMISSION_ID}/waive",
                json={"reason": "goodwill"},
            )
        assert resp.status_code == 204

    @pytest.mark.integration
    def test_waive_team_forbidden(self, team_app) -> None:
        _, client, _, _ = team_app
        resp = client.post(
            f"/api/partners/commissions/{_COMMISSION_ID}/waive",
            json={"reason": "test"},
        )
        assert resp.status_code == 403


class TestPartnerAuditLogAccess:
    """The audit log of a partner record is an internal view: staff only."""

    @staticmethod
    def _get_audit_log(client: TestClient):
        partner = _make_partner()

        async def _verify(*args, **kwargs):
            return partner

        with (
            patch("backend.app.routers.partners.verify_partner_access_with_role") as mock_verify,
            patch("backend.app.routers.partners.PartnersService") as MockSvc,
        ):
            mock_verify.side_effect = _verify
            MockSvc.return_value.list_audit = AsyncMock(return_value=[])
            return client.get(f"/api/partners/{_PARTNER_ID}/audit-log")

    @pytest.mark.integration
    def test_partner_role_cannot_read_own_audit_log(self, partner_app) -> None:
        _, client, _, _ = partner_app
        resp = self._get_audit_log(client)
        assert resp.status_code == 403

    @pytest.mark.integration
    def test_admin_can_read_audit_log(self, admin_app) -> None:
        _, client, _, _ = admin_app
        resp = self._get_audit_log(client)
        assert resp.status_code == 200

    @pytest.mark.integration
    def test_owning_staff_can_read_audit_log(self, team_app) -> None:
        _, client, _, _ = team_app
        resp = self._get_audit_log(client)
        assert resp.status_code == 200

    @pytest.mark.integration
    def test_partner_role_still_reads_own_record(self, partner_app) -> None:
        _, client, _, _ = partner_app
        partner = _make_partner()

        async def _verify(*args, **kwargs):
            return partner

        with patch("backend.app.routers.partners.verify_partner_access_with_role") as mock_verify:
            mock_verify.side_effect = _verify
            resp = client.get(f"/api/partners/{_PARTNER_ID}")
        assert resp.status_code == 200


# ── 9. /me endpoints ──────────────────────────────────────────────────────────


class TestMeEndpoints:
    @pytest.mark.integration
    def test_me_team_role_forbidden(self, team_app) -> None:
        _, client, _, _ = team_app
        resp = client.get("/api/partners/me")
        assert resp.status_code == 403

    @pytest.mark.integration
    def test_me_partner_returns_own_profile(self, partner_app) -> None:
        _, client, pool, conn = partner_app
        partner = _make_partner()
        # asyncpg Record-like dict for "SELECT partner_id FROM team_members ..."
        # CATA-5: router queries team_members.partner_id (not users — doesn't exist in prod)
        conn.fetchrow = AsyncMock(return_value={"partner_id": _PARTNER_ID})
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.repo = MagicMock()
            svc_instance.repo.get_partner = AsyncMock(return_value=partner)
            resp = client.get("/api/partners/me")
        assert resp.status_code == 200
        conn.fetchrow.assert_awaited_once_with(
            "SELECT partner_id FROM team_members WHERE id::text = $1",
            str(_USER_ID),
        )

    @pytest.mark.integration
    def test_me_no_partner_id_linked_403(self, partner_app) -> None:
        _, client, pool, conn = partner_app
        conn.fetchrow = AsyncMock(return_value={"partner_id": None})
        resp = client.get("/api/partners/me")
        assert resp.status_code == 403

    @pytest.mark.integration
    def test_me_referrals_team_forbidden(self, team_app) -> None:
        _, client, _, _ = team_app
        resp = client.get("/api/partners/me/referrals")
        assert resp.status_code == 403

    @pytest.mark.integration
    def test_me_referrals_sterilizes_client_name(self, partner_app) -> None:
        """Happy-path: single JOIN returns rows, client_display is sterilized."""
        _, client, pool, conn = partner_app
        # First fetchrow: partner_id lookup
        conn.fetchrow = AsyncMock(return_value={"partner_id": _PARTNER_ID})
        # fetch: single-JOIN referrals result
        mock_row = MagicMock()
        mock_row.__getitem__ = MagicMock(
            side_effect=lambda k: {
                "id": _REFERRAL_ID,
                "practice_id": _PROCESS_ID,
                "referred_at": _NOW,
                "process_status": "in_progress",
                "service_type": "pt_pma",
                "client_name": "Mario Rossi",
            }[k]
        )
        conn.fetch = AsyncMock(return_value=[mock_row])
        resp = client.get("/api/partners/me/referrals")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["client_display"] == "Mario R."
        # Verify no sensitive fields leaked
        row = data[0]
        assert row["service_type"] == "Company setup"
        assert "pt_pma" not in row.values()
        for sensitive in ("passport", "phone", "email", "npwp", "nik"):
            assert sensitive not in row
        conn.fetchrow.assert_awaited_once_with(
            "SELECT partner_id FROM team_members WHERE id::text = $1",
            str(_USER_ID),
        )

    @pytest.mark.integration
    def test_me_commissions_team_forbidden(self, team_app) -> None:
        _, client, _, _ = team_app
        resp = client.get("/api/partners/me/commissions")
        assert resp.status_code == 403

    @pytest.mark.integration
    def test_me_commissions_uses_text_identity_and_canonical_amounts(self, partner_app) -> None:
        _, client, _pool, conn = partner_app
        conn.fetchrow = AsyncMock(return_value={"partner_id": _PARTNER_ID})
        commission = {
            "id": _COMMISSION_ID,
            "partner_id": _PARTNER_ID,
            "base_amount_idr": Decimal("20000000"),
            "gross_amount_idr": Decimal("2000000"),
            "withholding_amount_idr": Decimal("200000"),
            "net_amount_idr": Decimal("1800000"),
            "status": "paid",
            "created_at": _NOW,
        }
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.repo = MagicMock()
            svc_instance.repo.list_commissions_for_partner = AsyncMock(return_value=[commission])
            resp = client.get("/api/partners/me/commissions")

        assert resp.status_code == 200
        assert resp.json()[0]["base_amount_idr"] == 20_000_000
        assert resp.json()[0]["gross_amount_idr"] == 2_000_000
        assert resp.json()[0]["withholding_amount_idr"] == 200_000
        assert resp.json()[0]["net_amount_idr"] == 1_800_000
        conn.fetchrow.assert_awaited_once_with(
            "SELECT partner_id FROM team_members WHERE id::text = $1",
            str(_USER_ID),
        )


# ── 10. finance export ────────────────────────────────────────────────────────


class TestFinanceExport:
    @pytest.mark.integration
    def test_finance_export_admin_only_returns_csv(self, admin_app) -> None:
        _, client, pool, conn = admin_app
        # conn.fetch should return list of records
        mock_row = MagicMock()
        mock_row.keys = MagicMock(
            return_value=[
                "id",
                "full_name",
                "npwp",
                "entity_type",
                "entry_type",
                "gross_amount_idr",
                "withholding_category",
                "withholding_amount_idr",
                "net_amount_idr",
                "status",
                "paid_at",
                "paid_via",
                "payment_reference",
            ]
        )
        mock_row.__getitem__ = MagicMock(
            side_effect=lambda k: {
                "id": str(_COMMISSION_ID),
                "full_name": "Test Partner",
                "npwp": None,
                "entity_type": "individual",
                "entry_type": "accrual",
                "gross_amount_idr": Decimal("1000000"),
                "withholding_category": "tbd",
                "withholding_amount_idr": Decimal("0"),
                "net_amount_idr": Decimal("1000000"),
                "status": "approved",
                "paid_at": None,
                "paid_via": None,
                "payment_reference": None,
            }[k]
        )
        conn.fetch = AsyncMock(return_value=[mock_row])
        resp = client.get("/api/partners/finance/export?from=2026-01-01&to=2026-04-30")
        assert resp.status_code == 200
        assert "text/csv" in resp.headers["content-type"]
        assert "commission_id" in resp.text  # CSV header

    @pytest.mark.integration
    def test_finance_export_csv_has_expected_headers(self, admin_app) -> None:
        _, client, pool, conn = admin_app
        conn.fetch = AsyncMock(return_value=[])
        resp = client.get("/api/partners/finance/export?from=2026-01-01&to=2026-04-30")
        assert resp.status_code == 200
        first_line = resp.text.splitlines()[0]
        assert "commission_id" in first_line
        assert "partner" in first_line
        assert "net_idr" in first_line

    @pytest.mark.integration
    def test_finance_export_escapes_formula_prefixes(self, admin_app) -> None:
        _, client, pool, conn = admin_app
        values = {
            "id": str(_COMMISSION_ID),
            "full_name": "=SUM(1,1)",
            "npwp": None,
            "entity_type": "individual",
            "entry_type": "accrual",
            "gross_amount_idr": Decimal("1000000"),
            "withholding_category": "tbd",
            "withholding_amount_idr": Decimal("0"),
            "net_amount_idr": Decimal("1000000"),
            "status": "approved",
            "paid_at": None,
            "paid_via": None,
            "payment_reference": "@synthetic-ref",
        }
        mock_row = MagicMock()
        mock_row.keys = MagicMock(return_value=list(values))
        mock_row.__getitem__ = MagicMock(side_effect=values.__getitem__)
        conn.fetch = AsyncMock(return_value=[mock_row])

        resp = client.get("/api/partners/finance/export?from=2026-01-01&to=2026-04-30")

        assert resp.status_code == 200
        row = list(csv.reader(io.StringIO(resp.text)))[1]
        assert row[1] == "'=SUM(1,1)"
        assert row[12] == "'@synthetic-ref"

    @pytest.mark.integration
    def test_finance_export_preserves_safe_text_numbers_and_none(self, admin_app) -> None:
        _, client, pool, conn = admin_app
        values = {
            "id": str(_COMMISSION_ID),
            "full_name": "Synthetic Partner",
            "npwp": None,
            "entity_type": "individual",
            "entry_type": "accrual",
            "gross_amount_idr": Decimal("1000000"),
            "withholding_category": "tbd",
            "withholding_amount_idr": Decimal("0"),
            "net_amount_idr": Decimal("-2500"),
            "status": "approved",
            "paid_at": None,
            "paid_via": None,
            "payment_reference": None,
        }
        mock_row = MagicMock()
        mock_row.keys = MagicMock(return_value=list(values))
        mock_row.__getitem__ = MagicMock(side_effect=values.__getitem__)
        conn.fetch = AsyncMock(return_value=[mock_row])

        resp = client.get("/api/partners/finance/export?from=2026-01-01&to=2026-04-30")

        assert resp.status_code == 200
        row = list(csv.reader(io.StringIO(resp.text)))[1]
        assert row[1] == "Synthetic Partner"
        assert row[8] == "-2500"
        assert row[2] == ""

    @pytest.mark.integration
    def test_finance_export_team_forbidden(self, team_app) -> None:
        _, client, _, _ = team_app
        resp = client.get("/api/partners/finance/export?from=2026-01-01&to=2026-04-30")
        assert resp.status_code == 403

    @pytest.mark.integration
    def test_finance_export_content_disposition(self, admin_app) -> None:
        _, client, pool, conn = admin_app
        conn.fetch = AsyncMock(return_value=[])
        resp = client.get("/api/partners/finance/export?from=2026-01-01&to=2026-04-30")
        assert resp.status_code == 200
        assert "attachment" in resp.headers["content-disposition"]
        assert "partners-2026-01-01-to-2026-04-30.csv" in resp.headers["content-disposition"]

    @pytest.mark.integration
    def test_finance_export_bad_date_400(self, admin_app) -> None:
        _, client, pool, conn = admin_app
        resp = client.get("/api/partners/finance/export?from=yesterday&to=tomorrow")
        assert resp.status_code == 400
        assert "invalid date format" in resp.json()["detail"]

    @pytest.mark.integration
    def test_finance_export_binds_aware_datetimes_for_offset_isos(self, admin_app) -> None:
        _, client, _, conn = admin_app
        conn.fetch = AsyncMock(return_value=[])
        resp = client.get(
            "/api/partners/finance/export",
            params={"from": "2026-01-01T00:00:00+00:00", "to": "2026-02-01T12:30:00+07:00"},
        )
        assert resp.status_code == 200
        _, start, end = conn.fetch.call_args.args
        assert isinstance(start, datetime) and start.utcoffset() is not None
        assert isinstance(end, datetime) and end.utcoffset() is not None
        assert start == datetime(2026, 1, 1, tzinfo=timezone.utc)
        assert end == datetime(2026, 2, 1, 5, 30, tzinfo=timezone.utc)
        assert "<  $2" in conn.fetch.call_args.args[0]  # exclusive upper bound

    @pytest.mark.integration
    def test_finance_export_naive_datetimes_read_as_wita(self, admin_app) -> None:
        _, client, _, conn = admin_app
        conn.fetch = AsyncMock(return_value=[])
        resp = client.get(
            "/api/partners/finance/export",
            params={"from": "2026-01-01T08:00:00", "to": "2026-01-31T09:00:00"},
        )
        assert resp.status_code == 200
        _, start, end = conn.fetch.call_args.args
        assert start.utcoffset() is not None and end.utcoffset() is not None
        assert start == datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc)  # 08:00 WITA
        assert end == datetime(2026, 1, 31, 1, 0, tzinfo=timezone.utc)  # 09:00 WITA

    @pytest.mark.integration
    def test_finance_export_date_only_to_covers_whole_day(self, admin_app) -> None:
        _, client, _, conn = admin_app
        conn.fetch = AsyncMock(return_value=[])
        resp = client.get(
            "/api/partners/finance/export", params={"from": "2026-01-01", "to": "2026-01-31"}
        )
        assert resp.status_code == 200
        _, start, end = conn.fetch.call_args.args
        assert isinstance(start, datetime) and start.utcoffset() is not None
        assert isinstance(end, datetime) and end.utcoffset() is not None
        # WITA is UTC+8: 2026-01-01 00:00 WITA, and the exclusive end is 2026-02-01 00:00 WITA.
        assert start == datetime(2025, 12, 31, 16, 0, tzinfo=timezone.utc)
        assert end == datetime(2026, 1, 31, 16, 0, tzinfo=timezone.utc)

    @pytest.mark.integration
    def test_finance_export_same_day_range_is_valid(self, admin_app) -> None:
        _, client, _, conn = admin_app
        conn.fetch = AsyncMock(return_value=[])
        resp = client.get(
            "/api/partners/finance/export", params={"from": "2026-03-05", "to": "2026-03-05"}
        )
        assert resp.status_code == 200
        _, start, end = conn.fetch.call_args.args
        assert end - start == timedelta(days=1)

    @pytest.mark.integration
    def test_finance_export_from_after_to_is_422(self, admin_app) -> None:
        _, client, _, conn = admin_app
        conn.fetch = AsyncMock(return_value=[])
        resp = client.get(
            "/api/partners/finance/export", params={"from": "2026-02-01", "to": "2026-01-01"}
        )
        assert resp.status_code == 422
        conn.fetch.assert_not_called()

    @pytest.mark.integration
    @pytest.mark.parametrize("bad", ["", "2026-13-45", "not-a-date", "2026-01-01T99:00"])
    def test_finance_export_garbage_is_400_never_500(self, admin_app, bad: str) -> None:
        _, client, _, conn = admin_app
        conn.fetch = AsyncMock(return_value=[])
        resp = client.get("/api/partners/finance/export", params={"from": bad, "to": "2026-01-01"})
        assert resp.status_code in (400, 422)
        conn.fetch.assert_not_called()


# ── 11. sterilize helpers ─────────────────────────────────────────────────────


class TestSterilizeServiceTypeForPartner:
    """Unit tests for _sterilize_service_type_for_partner (CRIT-6)."""

    @pytest.mark.unit
    def test_kitas_e33g(self) -> None:
        from backend.app.routers.partners import _sterilize_service_type_for_partner as st

        assert st("KITAS E33G") == "Visa / KITAS service"

    @pytest.mark.unit
    def test_visa_keyword(self) -> None:
        from backend.app.routers.partners import _sterilize_service_type_for_partner as st

        assert st("B211 Visa Extension") == "Visa / KITAS service"

    @pytest.mark.unit
    def test_kitap_service(self) -> None:
        from backend.app.routers.partners import _sterilize_service_type_for_partner as st

        assert st("KITAP application") == "KITAP service"

    @pytest.mark.unit
    def test_pt_pma_setup(self) -> None:
        from backend.app.routers.partners import _sterilize_service_type_for_partner as st

        assert st("PT PMA setup") == "Company setup"

    @pytest.mark.unit
    def test_tax_pph21(self) -> None:
        from backend.app.routers.partners import _sterilize_service_type_for_partner as st

        assert st("Tax PPh21 filing") == "Tax service"

    @pytest.mark.unit
    def test_property_sertifikat(self) -> None:
        from backend.app.routers.partners import _sterilize_service_type_for_partner as st

        assert st("Property sertifikat") == "Property service"

    @pytest.mark.unit
    def test_none_returns_generic(self) -> None:
        from backend.app.routers.partners import _sterilize_service_type_for_partner as st

        assert st(None) == "Service"

    @pytest.mark.unit
    def test_empty_string_returns_generic(self) -> None:
        from backend.app.routers.partners import _sterilize_service_type_for_partner as st

        assert st("") == "Service"

    @pytest.mark.unit
    def test_unknown_type_returns_other(self) -> None:
        from backend.app.routers.partners import _sterilize_service_type_for_partner as st

        assert st("something completely new v99") == "Other service"


class TestSterilizeClientName:
    @pytest.mark.unit
    def test_sterilize_two_part_name(self) -> None:
        assert partners_module._sterilize_client_for_partner("Mario Rossi") == "Mario R."

    @pytest.mark.unit
    def test_sterilize_single_name(self) -> None:
        assert partners_module._sterilize_client_for_partner("Siti") == "Siti"

    @pytest.mark.unit
    def test_sterilize_three_part_name(self) -> None:
        result = partners_module._sterilize_client_for_partner("Maria Angela Gomez")
        assert result == "Maria G."

    @pytest.mark.unit
    def test_sterilize_empty_string(self) -> None:
        assert partners_module._sterilize_client_for_partner("") == ""


# ── 12. audit log endpoint ───────────────────────────────────────────────────


class TestAuditLog:
    @pytest.mark.integration
    def test_list_audit_log_admin_sees_entries(self, admin_app) -> None:
        _, client, _, _ = admin_app
        entry1 = MagicMock()
        entry1.id = uuid.uuid4()
        entry1.partner_id = _PARTNER_ID
        entry1.action = "activated"
        entry1.at = _NOW
        entry1.actor_user_id = _USER_ID
        entry1.before_json = None
        entry1.after_json = None
        entry1.reason = None
        entry2 = MagicMock()
        entry2.id = uuid.uuid4()
        entry2.partner_id = _PARTNER_ID
        entry2.action = "reassigned"
        entry2.at = _NOW
        entry2.actor_user_id = _USER_ID
        entry2.before_json = None
        entry2.after_json = None
        entry2.reason = "reorganisation"
        with (
            patch("backend.app.routers.partners.verify_partner_access_with_role") as mock_verify,
            patch("backend.app.routers.partners.PartnersService") as MockSvc,
        ):

            async def _verify(*a, **kw):
                return _make_partner()

            mock_verify.side_effect = _verify
            svc_instance = MockSvc.return_value
            svc_instance.list_audit = AsyncMock(return_value=[entry1, entry2])
            resp = client.get(f"/api/partners/{_PARTNER_ID}/audit-log")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 2

    @pytest.mark.integration
    def test_list_audit_log_team_forbidden_for_other_partner(self, team_app) -> None:
        from fastapi import HTTPException

        _, client, _, _ = team_app
        with (
            patch("backend.app.routers.partners.verify_partner_access_with_role") as mock_verify,
            patch("backend.app.routers.partners.PartnersService"),
        ):

            async def _raise(*a, **kw):
                raise HTTPException(status_code=403, detail="forbidden")

            mock_verify.side_effect = _raise
            resp = client.get(f"/api/partners/{_PARTNER_ID}/audit-log")
        assert resp.status_code == 403


# ── 13. require_finance helper ────────────────────────────────────────────────


class TestRequireFinance:
    @pytest.mark.unit
    def test_admin_with_finance_perm_passes(self) -> None:
        # CRIT-3: admin role alone no longer bypasses — must hold the explicit perm.
        user = {"role": "admin", "permissions": ["finance.mark_paid"]}
        assert partners_module._require_finance(user) is None  # no raise

    @pytest.mark.unit
    def test_admin_without_finance_perm_raises_403(self) -> None:
        # CRIT-3: admin without the perm must be rejected (this was the broken fallback).
        from fastapi import HTTPException

        user = {"role": "admin", "permissions": []}
        with pytest.raises(HTTPException) as exc_info:
            partners_module._require_finance(user)
        assert exc_info.value.status_code == 403

    @pytest.mark.unit
    def test_non_admin_with_finance_perm_passes(self) -> None:
        user = {"role": "team", "permissions": ["finance.mark_paid"]}
        assert partners_module._require_finance(user) is None  # no raise

    @pytest.mark.unit
    def test_non_admin_without_finance_perm_raises_403(self) -> None:
        from fastapi import HTTPException

        user = {"role": "team", "permissions": []}
        with pytest.raises(HTTPException) as exc_info:
            partners_module._require_finance(user)
        assert exc_info.value.status_code == 403

    @pytest.mark.unit
    def test_finance_perm_passes_regardless_of_role(self) -> None:
        # Anyone with the perm — regardless of role — should pass.
        for role in ("admin", "team", "finance", "accountant"):
            user = {"role": role, "permissions": ["finance.mark_paid"]}
            assert partners_module._require_finance(user) is None  # no raise

    @pytest.mark.unit
    def test_perm_check_tolerates_missing_permissions_key(self) -> None:
        # Defensive: JWT without 'permissions' key at all → reject.
        from fastapi import HTTPException

        user = {"role": "admin"}
        with pytest.raises(HTTPException) as exc_info:
            partners_module._require_finance(user)
        assert exc_info.value.status_code == 403

    @pytest.mark.unit
    def test_perm_check_tolerates_none_permissions(self) -> None:
        # Defensive: JWT with permissions=None → reject (not crash).
        from fastapi import HTTPException

        user = {"role": "admin", "permissions": None}
        with pytest.raises(HTTPException) as exc_info:
            partners_module._require_finance(user)
        assert exc_info.value.status_code == 403


# ── A field sent as null is emptied ──────────────────────────────────────────

# Written by hand, not read from the router: a field added to the update must be put
# in one of the two lists before these tests pass.
_NEVER_EMPTIED = [
    "full_name",
    "email",
    "entity_type",
    "preferred_language",
    "tax_withholding_category",
    "payment_currency",
    "default_commission_type",
    "default_commission_value",
    "pdp_consent_version",
    "terms_version",
]
_CAN_BE_EMPTIED = [
    "work_role",
    "company_name",
    "office_address",
    "phone",
    "npwp",
    "nik",
    "fiscal_address",
    "bank_name",
    "bank_account_holder",
    "bank_account_number",
    "ewallet_type",
    "ewallet_number",
    "iban",
    "payment_notes",
]


class TestUpdatePartnerEmptiesAField:
    """A field sent as null is emptied; one that is not sent is left as it is."""

    @staticmethod
    def _update(client: TestClient, body: dict[str, Any]) -> tuple[Any, AsyncMock]:
        with patch("backend.app.routers.partners.PartnersService") as MockSvc:
            svc_instance = MockSvc.return_value
            svc_instance.update_partner = AsyncMock()
            svc_instance.repo = MagicMock()
            svc_instance.repo.get_partner = AsyncMock(return_value=_make_partner())
            resp = client.patch(f"/api/partners/{_PARTNER_ID}", json=body)
        return resp, svc_instance.update_partner

    @staticmethod
    def _fields(update: AsyncMock) -> dict[str, Any]:
        sent = dict(update.await_args.kwargs)
        sent.pop("actor_user")
        sent.pop("actor_role")
        return sent

    def test_a_field_sent_as_null_is_emptied(self, team_app) -> None:
        _, client, _, _ = team_app

        resp, update = self._update(client, {"bank_account_number": None, "phone": None})

        assert resp.status_code == 200
        assert self._fields(update) == {"bank_account_number": None, "phone": None}

    def test_a_field_that_is_not_sent_is_left_as_it_is(self, team_app) -> None:
        _, client, _, _ = team_app

        resp, update = self._update(client, {"full_name": "Updated Name"})

        assert resp.status_code == 200
        assert self._fields(update) == {"full_name": "Updated Name"}

    def test_a_new_value_and_an_emptied_field_travel_together(self, team_app) -> None:
        _, client, _, _ = team_app

        resp, update = self._update(
            client, {"bank_name": "Bank Baru", "bank_account_number": None, "iban": None}
        )

        assert resp.status_code == 200
        assert self._fields(update) == {
            "bank_name": "Bank Baru",
            "bank_account_number": None,
            "iban": None,
        }

    def test_every_field_that_can_be_empty_is_emptied_when_sent_as_null(self, team_app) -> None:
        _, client, _, _ = team_app

        resp, update = self._update(client, dict.fromkeys(_CAN_BE_EMPTIED))

        assert resp.status_code == 200
        assert self._fields(update) == dict.fromkeys(_CAN_BE_EMPTIED)

    @pytest.mark.parametrize("name", _NEVER_EMPTIED)
    def test_a_field_every_partner_has_is_never_emptied(self, team_app, name: str) -> None:
        _, client, _, _ = team_app

        resp, update = self._update(client, {name: None, "phone": None})

        assert resp.status_code == 422
        update.assert_not_awaited()

    def test_the_edit_pages_whole_request_is_saved_and_audited(self, team_app) -> None:
        """The real service and repository under the handler: only the connection is a
        stand-in. The page always sends the commission value, a number, with the rest."""
        import json

        _, client, _, conn = team_app
        stored = _make_partner(
            phone="+62 811 000 000",
            company_name="Zz Agency",
            bank_name="Bank Lama",
            bank_account_number="1234567890",
            bank_account_holder="Zz Holder",
        )
        body = {
            "full_name": "Test Partner",
            "phone": "+62 811 000 000",
            "company_name": "Zz Agency",
            "work_role": None,
            "npwp": None,
            "bank_name": "Bank Lama",
            "bank_account_number": None,
            "bank_account_holder": "Zz Holder",
            "tax_withholding_category": "tbd",
            "default_commission_type": "percentage",
            "default_commission_value": 12.5,
        }
        with (
            patch(
                "backend.services.crm.partners.service.verify_partner_access_with_role",
                AsyncMock(return_value=stored),
            ),
            patch(
                "backend.services.crm.partners.repository.PartnersRepository.get_partner",
                AsyncMock(return_value=stored),
            ),
        ):
            resp = client.patch(f"/api/partners/{_PARTNER_ID}", json=body)

        assert resp.status_code == 200, resp.text
        statements = [call.args for call in conn.execute.await_args_list]
        update = next(args for args in statements if args[0].startswith("UPDATE partners SET"))
        audit = next(args for args in statements if "INSERT INTO partner_audit_log" in args[0])
        assert "bank_account_number = $" in update[0]
        assert Decimal("12.5") in update[1:]
        assert audit[3] == "updated"
        assert json.loads(audit[4]) == {
            "full_name": "Test Partner",
            "phone": "+62 811 000 000",
            "company_name": "Zz Agency",
            "work_role": None,
            "bank_name": "Bank Lama",
            "bank_account_number": "\u2022\u2022\u2022\u20227890",
            "tax_withholding_category": "tbd",
            "default_commission_type": "percentage",
            "default_commission_value": "10.0",
        }
        # the holder and the npwp were sent unchanged: a sensitive field is audited only
        # when its value really changed
        assert json.loads(audit[5]) == {
            **{k: v for k, v in body.items() if k not in ("npwp", "bank_account_holder")},
            "default_commission_value": "12.5",
        }

    def test_every_field_of_the_update_is_in_one_of_the_two_lists(self) -> None:
        fields = set(partners_module.PartnerUpdate.model_fields)

        assert fields == set(_NEVER_EMPTIED) | set(_CAN_BE_EMPTIED)
        assert not set(_NEVER_EMPTIED) & set(_CAN_BE_EMPTIED)
