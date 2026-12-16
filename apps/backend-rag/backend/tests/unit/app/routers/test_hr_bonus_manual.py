"""Manual bonus, reject, delete and practice-type endpoints (synthetic data)."""

import uuid
from datetime import date
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.routers import hr as hr_router
from backend.app.services.hr.hr_service import (
    BonusClientRequestReuseError,
    BonusPeriodLockedError,
    OffPayrollError,
    PayrollBonusesChangedError,
    PayrollRosterChangedError,
)

ADMIN = {"user_id": "tm-admin", "email": "Asya@balizero.com", "role": "member"}
MEMBER = {"user_id": "tm-fake-7", "email": "fake.member@balizero.com", "role": "member"}
GOOD = {"employee_id": 7, "amount_idr": 150000, "reason": "Weekend filing"}


@pytest.fixture
def it_admin_in_allowlist(monkeypatch):
    """A synthetic IT account that IS a global admin: it must still not write HR data."""
    from backend.app.core.config import settings

    monkeypatch.setattr(
        settings, "admin_emails", "zero@balizero.com,asya@balizero.com,it.dev@balizero.com"
    )
    assert "it.dev@balizero.com" in settings.admin_emails_set


@pytest.fixture
def make_client():
    patchers: list[Any] = []

    def _make(user: dict[str, Any], service: Any) -> TestClient:
        app = FastAPI()
        app.include_router(hr_router.router)
        app.dependency_overrides[get_current_user] = lambda: user
        app.dependency_overrides[get_database_pool] = lambda: MagicMock()
        patcher = patch.object(hr_router, "_get_hr_service", return_value=service)
        patcher.start()
        patchers.append(patcher)
        inv = patch.object(hr_router, "invalidate_cache", new=AsyncMock())
        inv.start()
        patchers.append(inv)
        return TestClient(app)

    yield _make
    for p in reversed(patchers):  # LIFO: patches of one attribute must unwind in order
        p.stop()


def test_create_manual_bonus_passes_caller_email_and_defaults_the_date(make_client):
    svc = AsyncMock()
    svc.create_manual_bonus = AsyncMock(return_value={"id": 5, "source": "manual"})
    res = make_client(ADMIN, svc).post("/api/hr/bonuses", json=GOOD)
    assert res.status_code == 200 and res.json()["bonus"]["id"] == 5
    kw = svc.create_manual_bonus.await_args.kwargs
    assert kw["created_by"] == "asya@balizero.com"
    assert isinstance(kw["awarded_on"], date)
    assert kw["practice_type_code"] is None
    assert kw["client_request_id"] is None  # old client, no key


def test_create_manual_bonus_forwards_the_client_request_id_as_a_uuid(make_client):
    svc = AsyncMock()
    svc.create_manual_bonus = AsyncMock(return_value={"id": 5})
    key = uuid.uuid4()
    res = make_client(ADMIN, svc).post(
        "/api/hr/bonuses", json={**GOOD, "client_request_id": str(key)}
    )
    assert res.status_code == 200
    assert svc.create_manual_bonus.await_args.kwargs["client_request_id"] == key


def test_create_manual_bonus_rejects_a_malformed_client_request_id(make_client):
    svc = AsyncMock()
    res = make_client(ADMIN, svc).post(
        "/api/hr/bonuses", json={**GOOD, "client_request_id": "not-a-uuid"}
    )
    assert res.status_code == 422
    svc.create_manual_bonus.assert_not_awaited()


def test_create_manual_bonus_a_reused_key_for_a_different_bonus_is_a_409(make_client):
    svc = AsyncMock()
    svc.create_manual_bonus = AsyncMock(
        side_effect=BonusClientRequestReuseError(
            "This request was already used for a different bonus"
        )
    )
    res = make_client(ADMIN, svc).post(
        "/api/hr/bonuses", json={**GOOD, "client_request_id": str(uuid.uuid4())}
    )
    assert res.status_code == 409
    assert res.json()["detail"] == "This request was already used for a different bonus"


def test_create_manual_bonus_is_admin_only(make_client):
    svc = AsyncMock()
    assert make_client(MEMBER, svc).post("/api/hr/bonuses", json=GOOD).status_code == 403
    svc.create_manual_bonus.assert_not_awaited()


@pytest.mark.parametrize(
    "patch_body",
    [
        {"amount_idr": 0},
        {"amount_idr": -5},
        {"amount_idr": 100_000_001},
        {"reason": "ab"},
        {"reason": "   x  "},
        {"reason": "x" * 301},
        {"awarded_on": "not-a-date"},
    ],
)
def test_create_manual_bonus_validation(make_client, patch_body):
    svc = AsyncMock()
    res = make_client(ADMIN, svc).post("/api/hr/bonuses", json={**GOOD, **patch_body})
    assert res.status_code == 422
    svc.create_manual_bonus.assert_not_awaited()


def test_create_manual_bonus_boundaries_are_accepted(make_client):
    svc = AsyncMock()
    svc.create_manual_bonus = AsyncMock(return_value={"id": 1})
    body = {**GOOD, "amount_idr": 100_000_000, "reason": "abc"}
    assert make_client(ADMIN, svc).post("/api/hr/bonuses", json=body).status_code == 200


@pytest.mark.parametrize(
    "result, code",
    [
        (None, 404),
        (BonusPeriodLockedError("locked"), 409),
        (ValueError("Unknown or inactive service"), 400),
    ],
)
def test_create_manual_bonus_error_mapping(make_client, result, code):
    svc = AsyncMock()
    if isinstance(result, Exception):
        svc.create_manual_bonus = AsyncMock(side_effect=result)
    else:
        svc.create_manual_bonus = AsyncMock(return_value=result)
    assert make_client(ADMIN, svc).post("/api/hr/bonuses", json=GOOD).status_code == code


def test_reject_maps_200_404_409(make_client):
    svc = AsyncMock()
    c = make_client(ADMIN, svc)
    svc.reject_bonus = AsyncMock(return_value={"id": 3, "status": "rejected"})
    assert c.post("/api/hr/bonuses/3/reject", json={"note": "dup"}).status_code == 200
    assert svc.reject_bonus.await_args.args == (3, "tm-admin", "dup")
    assert c.post("/api/hr/bonuses/3/reject").status_code == 200  # body optional
    svc.reject_bonus = AsyncMock(side_effect=LookupError("not found"))
    assert c.post("/api/hr/bonuses/999/reject").status_code == 404
    svc.reject_bonus = AsyncMock(side_effect=ValueError("not pending"))
    assert c.post("/api/hr/bonuses/3/reject").status_code == 409


@pytest.mark.parametrize("outcome, code", [("deleted", 200), ("missing", 404), ("conflict", 409)])
def test_delete_maps_200_404_409(make_client, outcome, code):
    svc = AsyncMock()
    svc.delete_manual_bonus = AsyncMock(return_value=outcome)
    assert make_client(ADMIN, svc).delete("/api/hr/bonuses/3").status_code == code


def test_reject_and_delete_are_admin_only(make_client):
    svc = AsyncMock()
    c = make_client(MEMBER, svc)
    assert c.post("/api/hr/bonuses/3/reject").status_code == 403
    assert c.delete("/api/hr/bonuses/3").status_code == 403
    svc.delete_manual_bonus.assert_not_awaited()


def test_practice_types_admin_only_and_served(make_client):
    svc = AsyncMock()
    svc.list_bonus_practice_types = AsyncMock(
        return_value=[{"code": "tax_x", "name": "X", "category": "tax", "group": "tax"}]
    )
    assert make_client(MEMBER, svc).get("/api/hr/bonus-practice-types").status_code == 403
    res = make_client(ADMIN, svc).get("/api/hr/bonus-practice-types")
    assert res.status_code == 200 and res.json()["practice_types"][0]["group"] == "tax"


def test_member_bonus_list_hides_created_by_admin_keeps_it(make_client):
    row = {"id": 1, "source": "manual", "reason": "r", "created_by": "asya@balizero.com"}
    svc = AsyncMock()
    svc.list_bonuses = AsyncMock(return_value=[row])
    svc.get_employee_by_email = AsyncMock(return_value={"id": 7})
    member = make_client(MEMBER, svc).get("/api/hr/bonuses").json()
    assert "created_by" not in member["bonuses"][0] and member["bonuses"][0]["reason"] == "r"
    assert svc.list_bonuses.await_args.args[0] == 7  # forced to the member's own rows
    admin = make_client(ADMIN, svc).get("/api/hr/bonuses").json()
    assert admin["bonuses"][0]["created_by"] == "asya@balizero.com"


def test_approve_bonus_maps_200_409_400(make_client):
    svc = AsyncMock()
    c = make_client(ADMIN, svc)
    svc.approve_bonus = AsyncMock(return_value={"id": 3, "status": "approved"})
    assert c.post("/api/hr/bonuses/3/approve").status_code == 200
    svc.approve_bonus = AsyncMock(
        side_effect=BonusPeriodLockedError("That month's payroll is already approved")
    )
    res = c.post("/api/hr/bonuses/3/approve")
    assert res.status_code == 409 and "payroll is already approved" in res.json()["detail"]
    svc.approve_bonus = AsyncMock(side_effect=ValueError("not pending"))
    assert c.post("/api/hr/bonuses/3/approve").status_code == 400


@pytest.mark.parametrize(
    "email,status",
    [
        ("zero@balizero.com", 200),
        ("asya@balizero.com", 200),
        ("it.dev@balizero.com", 403),  # global admin, not an HR writer (2026-11-13)
        ("adit@balizero.com", 403),  # HR extra admin
        ("fake.member@balizero.com", 403),
    ],
)
@pytest.mark.parametrize(
    "path,method",
    [
        ("/api/hr/payroll/calculate", "calculate_payroll"),
        ("/api/hr/payroll/1/approve", "approve_payroll"),
        ("/api/hr/payroll/1/mark-paid", "mark_payroll_paid"),
    ],
)
def test_payroll_mutations_are_for_the_hr_writers_only(
    make_client, it_admin_in_allowlist, email, status, path, method
):
    svc = AsyncMock()
    setattr(svc, method, AsyncMock(return_value={"id": 1}))
    body = {"month": 11, "year": 2026} if path.endswith("calculate") else None
    user = {"user_id": "tm-x", "email": email, "role": "member"}
    res = make_client(user, svc).post(path, json=body)
    assert res.status_code == status
    assert getattr(svc, method).await_count == (1 if status == 200 else 0)
    if status == 403:
        assert res.json()["detail"] == "Payroll write access required"


def test_approve_payroll_maps_200_409_400(make_client):
    svc = AsyncMock()
    c = make_client(ADMIN, svc)
    svc.approve_payroll = AsyncMock(return_value={"id": 1, "status": "approved"})
    assert c.post("/api/hr/payroll/1/approve").status_code == 200
    svc.approve_payroll = AsyncMock(
        side_effect=PayrollBonusesChangedError(
            "Bonuses changed since this payroll was calculated; recalculate before approving"
        )
    )
    res = c.post("/api/hr/payroll/1/approve")
    assert res.status_code == 409 and "recalculate" in res.json()["detail"]
    svc.approve_payroll = AsyncMock(side_effect=ValueError("not calculated"))
    assert c.post("/api/hr/payroll/1/approve").status_code == 400


def test_bonus_rate_without_effective_from_reaches_the_service_with_a_date(make_client):
    svc = AsyncMock()
    svc.upsert_bonus_rate = AsyncMock(return_value={"id": 1})
    c = make_client(ADMIN, svc)
    body = {"practice_type_code": "tax_fake", "amount_idr": 300000}
    assert c.post("/api/hr/bonus-rates", json=body).status_code == 200
    assert isinstance(svc.upsert_bonus_rate.await_args.args[0]["effective_from"], date)
    # the Settings form sends an explicit null
    assert c.post("/api/hr/bonus-rates", json={**body, "effective_from": None}).status_code == 200
    assert isinstance(svc.upsert_bonus_rate.await_args.args[0]["effective_from"], date)
    # an edit that sends its dates keeps them
    kept = {**body, "effective_from": "2026-03-01", "effective_to": "2026-12-31"}
    assert c.post("/api/hr/bonus-rates", json=kept).status_code == 200
    sent = svc.upsert_bonus_rate.await_args.args[0]
    assert (sent["effective_from"], sent["effective_to"]) == (date(2026, 3, 1), date(2026, 12, 31))


def test_manual_bonus_for_an_off_payroll_person_is_a_409_with_a_fixed_code(make_client):
    svc = AsyncMock()
    svc.create_manual_bonus = AsyncMock(side_effect=OffPayrollError("x"))
    res = make_client(ADMIN, svc).post("/api/hr/bonuses", json=GOOD)
    assert res.status_code == 409
    assert res.json() == {"detail": "This person is not on payroll", "code": "off_payroll"}


def test_an_off_payroll_member_gets_no_personal_bonuses_or_payslips(make_client):
    svc = AsyncMock()
    svc.get_employee_by_email = AsyncMock(return_value={"id": 7})
    svc.is_on_payroll = AsyncMock(return_value=False)
    client = make_client(MEMBER, svc)
    assert client.get("/api/hr/bonuses").json() == {"bonuses": [], "count": 0}
    assert client.get("/api/hr/payslips").json() == {"payslips": [], "count": 0}
    svc.list_bonuses.assert_not_awaited()
    svc.get_payslips.assert_not_awaited()


def test_approving_a_bonus_of_an_off_payroll_person_is_a_409_off_payroll(make_client):
    svc = AsyncMock()
    svc.approve_bonus = AsyncMock(side_effect=OffPayrollError("x"))
    res = make_client(ADMIN, svc).post("/api/hr/bonuses/3/approve")
    assert res.status_code == 409 and res.json()["code"] == "off_payroll"


def test_approving_a_payroll_whose_roster_changed_is_a_fixed_409(make_client):
    svc = AsyncMock()
    svc.approve_payroll = AsyncMock(side_effect=PayrollRosterChangedError("driver text"))
    res = make_client(ADMIN, svc).post("/api/hr/payroll/4/approve")
    assert res.status_code == 409
    assert res.json()["code"] == "payroll_roster_changed"


def test_an_off_payroll_member_reading_their_own_record_gets_no_salary(make_client):
    svc = AsyncMock()
    svc.get_employee_by_email = AsyncMock(return_value={"id": 7})
    svc.get_employee = AsyncMock(
        return_value={"id": 7, "base_salary_idr": 5_000_000, "notes": "n", "full_name": "Made"}
    )
    svc.is_on_payroll = AsyncMock(return_value=False)
    own = make_client(MEMBER, svc).get("/api/hr/employees/7").json()
    assert own["base_salary_idr"] is None and "notes" not in own
    svc.is_on_payroll = AsyncMock(return_value=True)
    assert (
        make_client(MEMBER, svc).get("/api/hr/employees/7").json()["base_salary_idr"] == 5_000_000
    )
    # an HR admin reading the same record is unchanged
    svc.is_on_payroll = AsyncMock(return_value=False)
    assert make_client(ADMIN, svc).get("/api/hr/employees/7").json()["base_salary_idr"] == 5_000_000
