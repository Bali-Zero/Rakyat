"""HTTP default of include_inactive on GET /api/hr/employees (synthetic data only)."""

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.routers import hr as hr_router

ADMIN = {"user_id": "tm-admin", "email": "Asya@balizero.com", "role": "member"}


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
    with patch.object(hr_router, "_get_hr_service", return_value=service):
        yield TestClient(app)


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
