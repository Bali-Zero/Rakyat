"""Health probes are public and exact; every other health route needs a credential.

The routes are read from the application as `include_routers` mounts it, so a
health route added tomorrow is judged without editing this file. Only the auth
decision is under test: each mounted path is served by a stub handler behind the
real middleware, so no case needs a database, Redis or Qdrant.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import jwt
import pytest
import tomllib
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.auth.public_endpoints import find_entry
from backend.app.core.config import settings
from backend.app.services.api_key_auth import APIKeyAuth
from backend.app.setup.route_walk import iter_leaf_routes
from backend.app.setup.router_registration import include_routers
from backend.middleware.hybrid_auth import ROLE_BOUNDARY_DETAIL, HybridAuthMiddleware

FLY_TOML = Path(__file__).resolve().parents[4] / "fly.toml"
PROBES = frozenset(
    {"/health", "/health/", "/health/ready", "/health/live", "/health/garuda-outbox"}
)
SENSITIVE = ("/health/detailed", "/health/metrics/prometheus")
ADMIN_KEY = "unit-test-admin-key"


def _mounted_health_routes() -> list[tuple[str, str]]:
    app = FastAPI()
    include_routers(app)
    found = {
        (method, re.sub(r"\{[^/}]+\}", "x", route.path))
        for route in iter_leaf_routes(app)
        if getattr(route, "path", "").startswith("/health")
        for method in getattr(route, "methods", None) or ()
        if method not in ("HEAD", "OPTIONS")
    }
    return sorted(found, key=lambda item: (item[1], item[0]))


HEALTH_ROUTES = _mounted_health_routes()
GATED_ROUTES = [(method, path) for method, path in HEALTH_ROUTES if path not in PROBES]


def _stub() -> dict[str, bool]:
    return {"reached": True}


@pytest.fixture
def app(monkeypatch: pytest.MonkeyPatch) -> FastAPI:
    monkeypatch.setenv("ENVIRONMENT", "production")
    stub_app = FastAPI(redirect_slashes=False)
    for method, path in [*HEALTH_ROUTES, ("GET", "/metrics")]:
        stub_app.add_api_route(path, _stub, methods=[method])
    stub_app.add_middleware(HybridAuthMiddleware)
    return stub_app


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


@pytest.fixture
def admin_key():
    def validate(_self, api_key: str):
        if api_key == ADMIN_KEY:
            return {"role": "admin", "auth_method": "api_key"}
        return None

    with patch.object(APIKeyAuth, "validate_api_key", validate):
        yield {"X-API-Key": ADMIN_KEY}


@pytest.fixture
def revocation_store():
    redis = MagicMock()
    redis.exists = AsyncMock(return_value=0)
    redis.get = AsyncMock(return_value=None)
    manager = MagicMock()
    manager.get_async_client.return_value = redis
    with patch("backend.core.redis_manager.RedisManager.get_instance", return_value=manager):
        yield


def _bearer(role: str) -> dict[str, str]:
    token = jwt.encode(
        {
            "sub": "unit-test-subject",
            "email": "caller@example.invalid",
            "role": role,
            "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
        },
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    return {"Authorization": f"Bearer {token}"}


def test_the_enumeration_sees_the_health_router():
    paths = {path for _, path in HEALTH_ROUTES}
    assert PROBES <= paths
    assert set(SENSITIVE) <= paths


def test_every_fly_check_path_is_public_and_exact():
    config = tomllib.loads(FLY_TOML.read_text())
    paths: list[str] = []

    def walk(node, under_checks: bool) -> None:
        if isinstance(node, dict):
            if under_checks and isinstance(node.get("path"), str):
                paths.append(node["path"])
            for key, value in node.items():
                walk(value, under_checks or key in ("checks", "http_checks"))
        elif isinstance(node, list):
            for item in node:
                walk(item, under_checks)

    walk(config, False)
    assert paths, f"no health-check path found in {FLY_TOML}"
    for path in paths:
        entry = find_entry(path, method="GET")
        assert entry is not None, f"fly.toml checks {path!r}, which is not public"
        assert (entry.match, entry.prefix) == ("exact", path)


@pytest.mark.parametrize(("method", "path"), GATED_ROUTES)
def test_anonymous_caller_is_refused(client: TestClient, method: str, path: str):
    assert find_entry(path, method=method) is None
    assert client.request(method, path).status_code in (401, 403)


@pytest.mark.parametrize("path", [*SENSITIVE, "/health/not-mounted-yet", "/metrics"])
def test_anonymous_caller_is_refused_by_name(client: TestClient, path: str):
    assert client.get(path).status_code == 401


@pytest.mark.parametrize("path", sorted(PROBES))
def test_anonymous_probe_is_public(client: TestClient, path: str):
    entry = find_entry(path, method="GET")
    assert entry is not None
    assert (entry.match, entry.prefix) == ("exact", path)
    response = client.get(path)
    assert response.status_code == 200
    assert response.headers["X-Auth-Type"] == "public"


@pytest.mark.parametrize("path", SENSITIVE)
def test_admin_api_key_reaches_the_route(client: TestClient, admin_key, path: str):
    assert client.get(path, headers=admin_key).status_code == 200


def test_wrong_api_key_is_refused(client: TestClient, admin_key):
    response = client.get("/health/detailed", headers={"X-API-Key": "not-the-key"})
    assert response.status_code == 401


@pytest.mark.parametrize("host", ["fdaa:0:1::3", "127.0.0.1", "::1"])
@pytest.mark.parametrize("path", SENSITIVE)
def test_private_network_caller_reaches_the_route(app: FastAPI, host: str, path: str):
    assert TestClient(app, client=(host, 50000)).get(path).status_code == 200


@pytest.mark.parametrize("path", SENSITIVE)
def test_public_address_is_refused(app: FastAPI, path: str):
    assert TestClient(app, client=("203.0.113.7", 50000)).get(path).status_code == 401


@pytest.mark.parametrize("role", ["client", "partner"])
@pytest.mark.parametrize("path", SENSITIVE)
def test_portal_role_jwt_is_refused(client: TestClient, revocation_store, role: str, path: str):
    response = client.get(path, headers=_bearer(role))
    assert response.status_code == 403
    assert response.json() == {"detail": ROLE_BOUNDARY_DETAIL}


@pytest.mark.parametrize("path", SENSITIVE)
def test_staff_jwt_reaches_the_route(client: TestClient, revocation_store, path: str):
    assert client.get(path, headers=_bearer("member")).status_code == 200
