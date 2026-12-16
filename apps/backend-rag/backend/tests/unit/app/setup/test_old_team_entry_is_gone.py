"""An old unused entry was removed; the main sign-in is unchanged."""

from __future__ import annotations

import logging
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import backend.app.routers.auth as auth_module
from backend.app.auth.public_endpoints import find_entry, is_public_path
from backend.app.dependencies import get_database_pool
from backend.app.setup.route_walk import iter_leaf_routes
from backend.app.setup.router_registration import include_heavy_routers, include_light_routers
from backend.services.security.brute_force import _reset_armed_state_for_tests

OLD_PATH = "/api/auth/team/login"
MAIN_PATH = "/api/auth/login"
SYNTHETIC_EMAIL = "synthetic.person@example.com"


def _post_paths(app: FastAPI) -> list[str]:
    return [
        route.path
        for route in iter_leaf_routes(app)
        if "POST" in (getattr(route, "methods", None) or set())
    ]


@pytest.fixture(scope="module")
def api_post_paths() -> list[str]:
    app = FastAPI()
    include_light_routers(app)
    return _post_paths(app)


@pytest.fixture(scope="module")
def rag_post_paths() -> list[str]:
    app = FastAPI()
    include_heavy_routers(app)
    return _post_paths(app)


def test_old_team_entry_is_not_mounted_in_api_or_rag(
    api_post_paths: list[str], rag_post_paths: list[str]
) -> None:
    assert OLD_PATH not in api_post_paths
    assert OLD_PATH not in rag_post_paths


def test_old_team_entry_is_not_public() -> None:
    assert find_entry(OLD_PATH, method="POST") is None
    assert not is_public_path(OLD_PATH, method="POST")


def test_main_login_is_registered_once_in_api_and_public(
    api_post_paths: list[str], rag_post_paths: list[str]
) -> None:
    assert api_post_paths.count(MAIN_PATH) == 1
    assert MAIN_PATH not in rag_post_paths
    entry = find_entry(MAIN_PATH, method="POST")
    assert entry is not None
    assert entry.prefix == MAIN_PATH
    assert is_public_path(MAIN_PATH, method="POST")


def _user_row(**overrides: object) -> dict[str, object]:
    return {
        "id": 1,
        "email": SYNTHETIC_EMAIL,
        "name": "Synthetic User",
        "password_hash": "x",
        "role": "admin",
        "status": "active",
        "metadata": None,
        "language_preference": "en",
        "active": True,
        "avatar": None,
        "linked_client_id": None,
        "portal_access": False,
        **overrides,
    }


@pytest.fixture
def app(mock_db_pool) -> FastAPI:
    pool, _conn = mock_db_pool
    application = FastAPI()
    application.include_router(auth_module.router)
    application.dependency_overrides[get_database_pool] = lambda: pool
    return application


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


def _fakes():
    audit_service = MagicMock()
    audit_service.pool = object()
    audit_service.connect = AsyncMock()
    audit_service.log_auth_event = AsyncMock()

    detector = MagicMock()
    detector.is_blocked = AsyncMock(return_value=False)
    detector.clear_on_success = AsyncMock()
    detector.record_failure = AsyncMock()

    redis_manager = MagicMock()
    redis_manager.get_async_client.return_value = AsyncMock()
    return audit_service, detector, redis_manager


def test_main_login_right_sign_in_sets_cookies_and_clears_attempts(
    client: TestClient, mock_db_pool
) -> None:
    _pool, conn = mock_db_pool
    conn.fetchrow = AsyncMock(return_value=_user_row())
    conn.execute = AsyncMock(return_value="UPDATE 1")
    audit_service, detector, redis_manager = _fakes()

    with (
        patch(
            "backend.services.monitoring.audit_service.get_audit_service",
            return_value=audit_service,
        ),
        patch(
            "backend.services.security.brute_force.BruteForceDetector",
            return_value=detector,
        ),
        patch(
            "backend.core.redis_manager.RedisManager.get_instance",
            return_value=redis_manager,
        ),
        patch("backend.app.routers.auth.verify_password", return_value=True),
    ):
        response = client.post(MAIN_PATH, json={"email": SYNTHETIC_EMAIL, "pin": "123456"})

    assert response.status_code == 200
    assert response.json()["success"] is True
    assert response.cookies.get("nz_access_token")
    assert response.cookies.get("nz_csrf_token")
    detector.clear_on_success.assert_awaited_once_with("testclient", SYNTHETIC_EMAIL)
    detector.record_failure.assert_not_awaited()


def test_main_login_wrong_sign_in_sets_no_cookies_and_records_attempt(
    client: TestClient, mock_db_pool
) -> None:
    _pool, conn = mock_db_pool
    conn.fetchrow = AsyncMock(return_value=_user_row())
    conn.execute = AsyncMock(return_value="UPDATE 1")
    audit_service, detector, redis_manager = _fakes()

    with (
        patch(
            "backend.services.monitoring.audit_service.get_audit_service",
            return_value=audit_service,
        ),
        patch(
            "backend.services.security.brute_force.BruteForceDetector",
            return_value=detector,
        ),
        patch(
            "backend.core.redis_manager.RedisManager.get_instance",
            return_value=redis_manager,
        ),
        patch("backend.app.routers.auth.verify_password", return_value=False),
    ):
        response = client.post(MAIN_PATH, json={"email": SYNTHETIC_EMAIL, "pin": "000000"})

    assert response.status_code == 401
    assert not response.cookies.get("nz_access_token")
    assert not response.cookies.get("nz_csrf_token")
    detector.record_failure.assert_awaited_once_with("testclient", SYNTHETIC_EMAIL)
    detector.clear_on_success.assert_not_awaited()


def test_main_login_still_answers_when_the_attempt_counter_cannot_start(
    client: TestClient, mock_db_pool, caplog: pytest.LogCaptureFixture
) -> None:
    _pool, conn = mock_db_pool
    conn.fetchrow = AsyncMock(return_value=None)
    audit_service, _detector, _redis_manager = _fakes()
    _reset_armed_state_for_tests()

    try:
        with (
            patch(
                "backend.services.monitoring.audit_service.get_audit_service",
                return_value=audit_service,
            ),
            patch(
                "backend.core.redis_manager.RedisManager.get_instance",
                side_effect=RuntimeError("synthetic: no counter"),
            ),
            caplog.at_level(logging.ERROR),
        ):
            answers = [
                client.post(MAIN_PATH, json={"email": SYNTHETIC_EMAIL, "pin": "000000"}).status_code
                for _ in range(7)
            ]
    finally:
        _reset_armed_state_for_tests()

    assert answers == [401] * 7
    assert any("NOT ARMED" in record.getMessage() for record in caplog.records)


@pytest.fixture
def real_counter():
    """The real attempt counter, kept in memory because no central store answers."""
    audit_service, _detector, redis_manager = _fakes()
    redis_manager.get_async_client.return_value = None
    _reset_armed_state_for_tests()
    with (
        patch(
            "backend.services.monitoring.audit_service.get_audit_service",
            return_value=audit_service,
        ),
        patch(
            "backend.core.redis_manager.RedisManager.get_instance",
            return_value=redis_manager,
        ),
    ):
        yield
    _reset_armed_state_for_tests()


def _wrong_sign_in(client: TestClient):
    return client.post(MAIN_PATH, json={"email": SYNTHETIC_EMAIL, "pin": "000000"})


@pytest.mark.parametrize("row", [None, _user_row(), _user_row(active=False)])
def test_main_login_stops_answering_after_the_attempt_budget(
    client: TestClient, mock_db_pool, real_counter, row
) -> None:
    _pool, conn = mock_db_pool
    conn.fetchrow = AsyncMock(return_value=row)
    with patch("backend.app.routers.auth.verify_password", return_value=False):
        answers = [_wrong_sign_in(client) for _ in range(7)]

    assert [answer.status_code for answer in answers] == [401] * 6 + [429]
    assert answers[-1].json()["detail"] == "Too many failed attempts. Please try again later."


def test_main_login_right_sign_in_starts_the_budget_again(
    client: TestClient, mock_db_pool, real_counter
) -> None:
    _pool, conn = mock_db_pool
    conn.fetchrow = AsyncMock(return_value=_user_row())
    conn.execute = AsyncMock(return_value="UPDATE 1")
    with patch("backend.app.routers.auth.verify_password", return_value=False) as verify:
        before = [_wrong_sign_in(client).status_code for _ in range(5)]
        verify.return_value = True
        right = client.post(MAIN_PATH, json={"email": SYNTHETIC_EMAIL, "pin": "123456"})
        verify.return_value = False
        client.cookies.clear()
        after = [_wrong_sign_in(client).status_code for _ in range(7)]

    assert before == [401] * 5
    assert right.status_code == 200
    assert after == [401] * 6 + [429]
