"""HTTP default of include_inactive on GET /api/hr/employees (synthetic data only)."""

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.routers import hr as hr_router

ADMIN = {"user_id": "tm-admin", "email": "hr-admin@example.test", "role": "member"}


@pytest.fixture
def service():
    svc = AsyncMock()
    svc.list_employees = AsyncMock(return_value=[])
    return svc


@pytest.fixture
def client(service):
    app = FastAPI()
    app.include_router(hr_router.router)
    app.dependency_overrides[get_current_user] = lambda: ADMIN
    app.dependency_overrides[get_database_pool] = lambda: MagicMock()
    # HR-admin status is granted by a stub, not by a real staff address.
    with (
        patch.object(hr_router, "_get_hr_service", return_value=service),
        patch.object(hr_router, "is_hr_admin", side_effect=lambda u: u is ADMIN),
    ):
        yield TestClient(app)


def test_a_non_admin_is_refused_before_the_service(service: Any):
    app = FastAPI()
    app.include_router(hr_router.router)
    app.dependency_overrides[get_current_user] = lambda: {
        "user_id": "tm-x",
        "email": "staff@example.test",
        "role": "member",
    }
    app.dependency_overrides[get_database_pool] = lambda: MagicMock()
    with (
        patch.object(hr_router, "_get_hr_service", return_value=service),
        patch.object(hr_router, "is_hr_admin", return_value=False),
    ):
        res = TestClient(app).get("/api/hr/employees?include_inactive=true")
    assert res.status_code == 403
    service.list_employees.assert_not_awaited()


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("", False),
        ("?include_inactive=true", True),
        ("?include_inactive=false", False),
    ],
)
def test_include_inactive_over_http(client: TestClient, service: Any, query: str, expected: bool):
    res = client.get(f"/api/hr/employees{query}")
    assert res.status_code == 200
    service.list_employees.assert_awaited_once_with(include_inactive=expected)
