"""The client leads-to route uses the same staff session and viewer as the practice read."""

from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.routers import crm_practices
from backend.tests.unit.routers.test_practice_leads_to_route import FakeConn, FakePool

URL = "/api/crm/practices/leads-to/by-client/7"
USER = {"id": "zz", "email": "zz@example.test", "role": "team"}


def request(path, service, *, auth=None, assignees=None):
    app = FastAPI()
    app.include_router(crm_practices.router)
    if auth:

        @app.middleware("http")
        async def channel(request: Request, call_next):
            request.state.auth_type = auth
            return await call_next(request)

    app.dependency_overrides[get_current_user] = lambda: USER
    app.dependency_overrides[get_database_pool] = lambda: FakePool(FakeConn())
    with (
        patch.object(crm_practices, "leads_to_for_client", service),
        patch.object(crm_practices, "process_assignees", AsyncMock(return_value=assignees)),
    ):
        return TestClient(app).get(path)


def test_the_client_path_passes_the_answer_and_viewer_through():
    answer = {"practices": [], "rows": []}
    service = AsyncMock(return_value=answer)
    response = request(URL, service, assignees=["zz@example.test"])
    assert response.status_code == 200 and response.json() == answer
    assert service.await_args.args[1] == 7
    assert service.await_args.kwargs["viewer"].owners == ["zz@example.test"]
    assert callable(service.await_args.kwargs["can_act"])


def test_the_practice_path_still_reaches_its_handler():
    old = AsyncMock(return_value={"questions": [], "links": []})
    with patch.object(crm_practices, "leads_to_for_practice", old):
        response = request("/api/crm/practices/7/leads-to", AsyncMock())
    assert response.status_code == 200
    old.assert_awaited_once()


@pytest.mark.parametrize("auth", ["api_key", "service_token", "unknown_channel"])
def test_non_session_authentication_is_refused(auth):
    service = AsyncMock()
    assert request(URL, service, auth=auth).status_code == 404
    service.assert_not_awaited()


def test_an_error_names_only_the_exception_type(caplog):
    service = AsyncMock(side_effect=RuntimeError("zz@example.test"))
    response = request(URL, service)
    assert response.status_code == 500
    assert "RuntimeError" in caplog.text and "zz@example.test" not in caplog.text


def test_the_client_id_must_be_positive():
    service = AsyncMock()
    assert request(URL[:-1] + "0", service).status_code == 422
    service.assert_not_awaited()


def test_the_client_id_must_fit_a_signed_32_bit_integer():
    service = AsyncMock()
    assert request(URL[:-1] + "2147483648", service).status_code == 422
    service.assert_not_awaited()


@pytest.mark.parametrize("role", ["client", "partner"])
def test_non_staff_roles_receive_404(role):
    service = AsyncMock()
    with patch.dict(USER, {"role": role}):
        response = request(URL, service)
    assert response.status_code == 404
    assert response.json() == {"detail": "Practice not found"}
    service.assert_not_awaited()
