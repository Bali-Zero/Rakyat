"""The team login shares the main login's failed-attempt budget (be-crm-h16b).

Both routes sign a person in with the same e-mail and PIN, so both must answer
to the same BruteForceDetector: the same thresholds and the same keys, so a
failure recorded on one route counts on the other, and the same 429 once the
budget is spent. Where the counter arithmetic itself is under test the detector
runs for real on its in-memory fallback (the state a Redis outage reaches), not
on a stand-in mock.
"""

from __future__ import annotations

import logging
import sys
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import backend.app.modules.identity.router as _identity_router  # noqa: F401  # registers the real module in sys.modules (the package __init__ shadows it)
import backend.app.routers.auth as auth_module
from backend.app.dependencies import get_database_pool
from backend.app.modules.identity.router import router as team_router
from backend.services.pii.violation_store import hash_subject
from backend.services.security.brute_force import _reset_armed_state_for_tests

# The package __init__ re-exports the APIRouter as ``router``, shadowing the
# submodule; patch targets need the real module object.
identity_module = sys.modules["backend.app.modules.identity.router"]

TEAM_EMAIL = "synthetic.person@example.com"
TEAM_PIN = "1234"

# The detector arms the block when a failure EXCEEDS the budget (count > 5),
# so the sixth refusal still runs (and is recorded) and only the call after
# it is answered 429 — the same arithmetic the main login has always had.
BUDGET = 5
FIRST_BLOCKED_CALL = BUDGET + 2


@pytest.fixture(autouse=True)
def _reset_limiter_state():
    _reset_armed_state_for_tests()
    yield
    _reset_armed_state_for_tests()


@pytest.fixture
def app(mock_db_pool) -> FastAPI:
    pool, _conn = mock_db_pool
    application = FastAPI()
    application.include_router(auth_module.router)
    application.include_router(team_router, prefix="/api/auth")
    application.dependency_overrides[get_database_pool] = lambda: pool
    return application


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def refused_identity_service():
    """authenticate_user refuses, as an unknown e-mail, a wrong PIN or an
    inactive row each refuse."""
    with patch.object(identity_module, "get_identity_service") as get_service:
        service = MagicMock()
        service.authenticate_user = AsyncMock(return_value=None)
        get_service.return_value = service
        yield service


def _successful_user() -> MagicMock:
    user = MagicMock()
    user.id = "user_123"
    user.name = "Synthetic User"
    user.role = "Tax Care"
    user.department = "tax"
    user.language = "en"
    user.email = TEAM_EMAIL
    user.personalized_response = False
    return user


def _armed_redis_manager() -> MagicMock:
    redis_manager = MagicMock()
    redis_manager.get_async_client.return_value = AsyncMock()
    return redis_manager


class TestTeamLoginSharesTheLimiter:
    @pytest.mark.integration
    def test_team_login_blocks_once_the_failure_budget_is_spent(
        self,
        client: TestClient,
        refused_identity_service,
    ) -> None:
        with patch(
            "backend.core.redis_manager.RedisManager.get_instance",
            return_value=_no_client_manager(),
        ):
            for attempt in range(1, FIRST_BLOCKED_CALL):
                response = client.post(
                    "/api/auth/team/login",
                    json={"email": TEAM_EMAIL, "pin": TEAM_PIN},
                )
                assert response.status_code == 401, f"attempt {attempt} should still refuse"

            blocked = client.post(
                "/api/auth/team/login",
                json={"email": TEAM_EMAIL, "pin": TEAM_PIN},
            )

        assert blocked.status_code == 429
        assert blocked.json()["detail"] == "Too many failed attempts. Please try again later."
        # The 429 fired before any database read.
        assert refused_identity_service.authenticate_user.await_count == FIRST_BLOCKED_CALL - 1

    @pytest.mark.integration
    def test_main_login_failures_count_on_the_team_login(
        self,
        client: TestClient,
        mock_db_pool,
        refused_identity_service,
    ) -> None:
        _pool, conn = mock_db_pool
        conn.fetchrow = AsyncMock(return_value=None)

        audit_service = MagicMock()
        audit_service.pool = object()
        audit_service.connect = AsyncMock()
        audit_service.log_auth_event = AsyncMock()

        with (
            patch(
                "backend.services.monitoring.audit_service.get_audit_service",
                return_value=audit_service,
            ),
            patch(
                "backend.core.redis_manager.RedisManager.get_instance",
                return_value=_no_client_manager(),
            ),
        ):
            for attempt in range(1, FIRST_BLOCKED_CALL):
                response = client.post(
                    "/api/auth/login",
                    json={"email": TEAM_EMAIL, "pin": TEAM_PIN},
                )
                assert response.status_code == 401, f"main-login attempt {attempt} should refuse"

            blocked = client.post(
                "/api/auth/team/login",
                json={"email": TEAM_EMAIL, "pin": TEAM_PIN},
            )

        assert blocked.status_code == 429
        assert refused_identity_service.authenticate_user.await_count == 0

    @pytest.mark.integration
    def test_team_login_failures_count_on_the_main_login(
        self,
        client: TestClient,
        mock_db_pool,
        refused_identity_service,
    ) -> None:
        _pool, conn = mock_db_pool
        conn.fetchrow = AsyncMock(return_value=None)

        audit_service = MagicMock()
        audit_service.pool = object()
        audit_service.connect = AsyncMock()
        audit_service.log_auth_event = AsyncMock()

        with (
            patch(
                "backend.services.monitoring.audit_service.get_audit_service",
                return_value=audit_service,
            ),
            patch(
                "backend.core.redis_manager.RedisManager.get_instance",
                return_value=_no_client_manager(),
            ),
        ):
            for attempt in range(1, FIRST_BLOCKED_CALL):
                response = client.post(
                    "/api/auth/team/login",
                    json={"email": TEAM_EMAIL, "pin": TEAM_PIN},
                )
                assert response.status_code == 401, f"team-login attempt {attempt} should refuse"

            blocked = client.post(
                "/api/auth/login",
                json={"email": TEAM_EMAIL, "pin": TEAM_PIN},
            )

        assert blocked.status_code == 429
        assert blocked.json()["detail"] == "Too many failed attempts. Please try again later."

    @pytest.mark.integration
    def test_a_success_clears_what_the_main_login_success_clears(
        self,
        client: TestClient,
    ) -> None:
        outcomes: list = [None] * BUDGET + [_successful_user()] + [None] * BUDGET
        with (
            patch(
                "backend.core.redis_manager.RedisManager.get_instance",
                return_value=_no_client_manager(),
            ),
            patch.object(identity_module, "get_identity_service") as get_service,
            patch.object(identity_module, "set_auth_cookies", return_value="csrf_token_123"),
        ):
            service = MagicMock()
            service.authenticate_user = AsyncMock(side_effect=outcomes)
            service.create_access_token = MagicMock(return_value="mock_jwt_token")
            service.get_permissions_for_role = MagicMock(return_value=["clients"])
            get_service.return_value = service

            statuses = [
                client.post(
                    "/api/auth/team/login",
                    json={"email": TEAM_EMAIL, "pin": TEAM_PIN},
                ).status_code
                for _ in outcomes
            ]

        assert statuses[:BUDGET] == [401] * BUDGET
        assert statuses[BUDGET] == 200
        # Without the clear, the counter would still hold BUDGET failures and
        # the block would arm on the second refusal after the success: the
        # full fresh budget of refusals proves the pair keys were cleared.
        assert statuses[BUDGET + 1 :] == [401] * BUDGET


class TestEveryRefusalIsRecorded:
    @pytest.mark.integration
    @pytest.mark.parametrize(
        "scenario",
        ["unknown_email", "wrong_pin", "inactive_account"],
    )
    def test_each_401_is_recorded(
        self,
        client: TestClient,
        refused_identity_service,
        scenario: str,
    ) -> None:
        detector = MagicMock()
        detector.is_blocked = AsyncMock(return_value=False)
        detector.record_failure = AsyncMock()
        detector.clear_on_success = AsyncMock()

        with (
            patch(
                "backend.services.security.brute_force.BruteForceDetector",
                return_value=detector,
            ),
            patch(
                "backend.core.redis_manager.RedisManager.get_instance",
                return_value=_armed_redis_manager(),
            ),
        ):
            response = client.post(
                "/api/auth/team/login",
                json={"email": TEAM_EMAIL, "pin": TEAM_PIN},
            )

        assert response.status_code == 401
        detector.record_failure.assert_awaited_once_with("testclient", TEAM_EMAIL)

    @pytest.mark.integration
    def test_the_malformed_pin_400_is_recorded_before_any_database_read(
        self,
        client: TestClient,
        refused_identity_service,
    ) -> None:
        detector = MagicMock()
        detector.is_blocked = AsyncMock(return_value=False)
        detector.record_failure = AsyncMock()
        detector.clear_on_success = AsyncMock()

        with (
            patch(
                "backend.services.security.brute_force.BruteForceDetector",
                return_value=detector,
            ),
            patch(
                "backend.core.redis_manager.RedisManager.get_instance",
                return_value=_armed_redis_manager(),
            ),
        ):
            response = client.post(
                "/api/auth/team/login",
                json={"email": TEAM_EMAIL, "pin": "abcd"},
            )

        assert response.status_code == 400
        assert "PIN" in response.json()["detail"]
        detector.record_failure.assert_awaited_once_with("testclient", TEAM_EMAIL)
        refused_identity_service.authenticate_user.assert_not_awaited()


class TestLimiterUnavailable:
    @pytest.mark.integration
    def test_team_login_without_the_detector_behaves_like_the_main_login(
        self,
        client: TestClient,
        mock_db_pool,
        refused_identity_service,
        caplog,
    ) -> None:
        _pool, conn = mock_db_pool
        conn.fetchrow = AsyncMock(return_value=None)

        audit_service = MagicMock()
        audit_service.pool = object()
        audit_service.connect = AsyncMock()
        audit_service.log_auth_event = AsyncMock()

        with (
            patch(
                "backend.services.monitoring.audit_service.get_audit_service",
                return_value=audit_service,
            ),
            patch(
                "backend.core.redis_manager.RedisManager.get_instance",
                side_effect=RuntimeError("redis manager unavailable"),
            ),
            caplog.at_level(logging.ERROR),
        ):
            for _ in range(BUDGET + 2):
                team_response = client.post(
                    "/api/auth/team/login",
                    json={"email": TEAM_EMAIL, "pin": TEAM_PIN},
                )
                main_response = client.post(
                    "/api/auth/login",
                    json={"email": TEAM_EMAIL, "pin": TEAM_PIN},
                )
                # Fail open, exactly like the main login: the refusal is
                # served, no 429 is ever fabricated.
                assert team_response.status_code == 401
                assert main_response.status_code == 401

        not_armed = [r for r in caplog.records if "NOT ARMED" in r.getMessage()]
        assert not_armed, "the disarmed state must be logged, not silent"
        assert refused_identity_service.authenticate_user.await_count == BUDGET + 2


class TestBlockedLoginLogsCarryHashesOnly:
    @pytest.mark.integration
    def test_blocked_team_login_logs_only_pseudonymous_subjects(
        self,
        client: TestClient,
        refused_identity_service,
    ) -> None:
        detector = MagicMock()
        detector.is_blocked = AsyncMock(return_value=True)

        with (
            patch(
                "backend.services.security.brute_force.BruteForceDetector",
                return_value=detector,
            ),
            patch(
                "backend.core.redis_manager.RedisManager.get_instance",
                return_value=_armed_redis_manager(),
            ),
            patch.object(identity_module, "logger") as mock_logger,
        ):
            response = client.post(
                "/api/auth/team/login",
                json={"email": TEAM_EMAIL, "pin": TEAM_PIN},
            )

        assert response.status_code == 429
        call = mock_logger.warning.call_args
        rendered = call.args[0] % call.args[1:]
        assert TEAM_EMAIL not in rendered
        assert "testclient" not in rendered
        assert hash_subject(TEAM_EMAIL) in rendered
        assert hash_subject("testclient") in rendered
        refused_identity_service.authenticate_user.assert_not_awaited()


class TestDetectorMethodFailuresKeepTheAnswer:
    """A failing detector method must not change the answer the route serves.

    Same contract as the main login: the limiter is best-effort around the
    sign-in itself, and an unavailable authentication service is a 500 that
    spends nothing of the shared failure budget — only a real refusal does.
    """

    @pytest.mark.integration
    def test_a_failed_is_blocked_check_still_lets_the_right_pin_in(
        self,
        client: TestClient,
        caplog,
    ) -> None:
        detector = MagicMock()
        detector.is_blocked = AsyncMock(side_effect=RuntimeError("limiter store unavailable"))
        detector.record_failure = AsyncMock()
        detector.clear_on_success = AsyncMock()

        with (
            patch(
                "backend.services.security.brute_force.BruteForceDetector",
                return_value=detector,
            ),
            patch(
                "backend.core.redis_manager.RedisManager.get_instance",
                return_value=_armed_redis_manager(),
            ),
            patch.object(identity_module, "get_identity_service") as get_service,
            patch.object(identity_module, "set_auth_cookies", return_value="csrf_token_123"),
            caplog.at_level(logging.INFO),
        ):
            service = MagicMock()
            service.authenticate_user = AsyncMock(return_value=_successful_user())
            service.create_access_token = MagicMock(return_value="mock_jwt_token")
            service.get_permissions_for_role = MagicMock(return_value=["clients"])
            get_service.return_value = service

            response = client.post(
                "/api/auth/team/login",
                json={"email": TEAM_EMAIL, "pin": TEAM_PIN},
            )

        assert response.status_code == 200
        detector.record_failure.assert_not_awaited()
        rendered = "\n".join(record.getMessage() for record in caplog.records)
        assert TEAM_EMAIL not in rendered
        assert "testclient" not in rendered

    @pytest.mark.integration
    def test_a_failed_record_failure_still_refuses(
        self,
        client: TestClient,
        refused_identity_service,
    ) -> None:
        detector = MagicMock()
        detector.is_blocked = AsyncMock(return_value=False)
        detector.record_failure = AsyncMock(side_effect=RuntimeError("limiter store unavailable"))
        detector.clear_on_success = AsyncMock()

        with (
            patch(
                "backend.services.security.brute_force.BruteForceDetector",
                return_value=detector,
            ),
            patch(
                "backend.core.redis_manager.RedisManager.get_instance",
                return_value=_armed_redis_manager(),
            ),
        ):
            response = client.post(
                "/api/auth/team/login",
                json={"email": TEAM_EMAIL, "pin": TEAM_PIN},
            )

        assert response.status_code == 401

    @pytest.mark.integration
    def test_a_failed_clear_still_signs_in(
        self,
        client: TestClient,
    ) -> None:
        detector = MagicMock()
        detector.is_blocked = AsyncMock(return_value=False)
        detector.record_failure = AsyncMock()
        detector.clear_on_success = AsyncMock(side_effect=RuntimeError("limiter store unavailable"))

        with (
            patch(
                "backend.services.security.brute_force.BruteForceDetector",
                return_value=detector,
            ),
            patch(
                "backend.core.redis_manager.RedisManager.get_instance",
                return_value=_armed_redis_manager(),
            ),
            patch.object(identity_module, "get_identity_service") as get_service,
            patch.object(identity_module, "set_auth_cookies", return_value="csrf_token_123"),
        ):
            service = MagicMock()
            service.authenticate_user = AsyncMock(return_value=_successful_user())
            service.create_access_token = MagicMock(return_value="mock_jwt_token")
            service.get_permissions_for_role = MagicMock(return_value=["clients"])
            get_service.return_value = service

            response = client.post(
                "/api/auth/team/login",
                json={"email": TEAM_EMAIL, "pin": TEAM_PIN},
            )

        assert response.status_code == 200

    @pytest.mark.integration
    def test_a_service_error_is_a_500_that_spends_nothing(
        self,
        client: TestClient,
    ) -> None:
        from backend.app.modules.identity.service import IdentityService

        service = IdentityService()
        service.get_db_connection = AsyncMock(  # type: ignore[method-assign]
            side_effect=RuntimeError("database unavailable"),
        )

        with (
            patch(
                "backend.core.redis_manager.RedisManager.get_instance",
                return_value=_no_client_manager(),
            ),
            patch.object(identity_module, "get_identity_service", return_value=service),
        ):
            # Well past the refusal budget: if any of these were recorded the
            # in-memory counter would arm and a later call would be a 429.
            for attempt in range(1, FIRST_BLOCKED_CALL + 2):
                response = client.post(
                    "/api/auth/team/login",
                    json={"email": TEAM_EMAIL, "pin": TEAM_PIN},
                )
                assert response.status_code == 500, f"attempt {attempt} should be a 500"

        assert response.json()["detail"] == "Authentication service unavailable"


def _no_client_manager() -> MagicMock:
    """RedisManager serving a None client: the detector falls back to its
    bounded in-memory store, so the real counter arithmetic runs."""
    redis_manager = MagicMock()
    redis_manager.get_async_client.return_value = None
    return redis_manager
