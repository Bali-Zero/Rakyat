"""POST /api/pricing/scenario belongs to the rag process, never the api one.

THE DEFECT THIS GUARDS. ``dynamic_pricing`` was a single ``process_groups=_BOTH``
router, so the light ``api`` process mounted POST /api/pricing/scenario itself
and answered 503 "Pricing dependencies not initialized" on every call: its
``initialize_services_light`` sets ``app.state.search_service = None`` and never
wires ``cross_oracle_synthesis_service``. The api process's catch-all rag_proxy
(for ``HEAVY_PREFIXES`` paths, ``/api/pricing`` among them) never saw the
request because a local route matched first.

THE CURE. POST /scenario moved to ``scenario_router``, registered _RAG-only in
router_manifest; the GET lookups (/all, /search, /service) stay _BOTH so the
public website keeps reading prices from the light process. On the api process
the POST is no longer a local route, so the proxy forwards it — Authorization
header included (``rag_proxy._build_forward_headers`` strips only hop-by-hop
headers, not Authorization).

WHY STATIC-ISH. Like test_api_process_wires_the_state_its_routers_read.py, the
defect lives in the seam between the manifest and the two process entry points;
a single TestClient app cannot see it. These tests therefore build the two
surfaces with the same helpers production uses (``include_light_routers`` for
api, ``include_heavy_routers`` for rag) and assert on the mounted routes.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI

from backend.app import rag_proxy
from backend.app.setup.route_walk import iter_leaf_routes

SCENARIO_PATH = "/api/pricing/scenario"
PUBLIC_LOOKUP_PATH = "/api/pricing/service"


def _method_paths(app: FastAPI) -> set[tuple[str, str]]:
    """(method, path) pairs over every concrete route, tree-shape safe."""
    out: set[tuple[str, str]] = set()
    for route in iter_leaf_routes(app):
        path = getattr(route, "path", None)
        for method in getattr(route, "methods", None) or ():
            if path:
                out.add((method, path))
    return out


def _build(target: str) -> FastAPI:
    from backend.app.setup import router_registration as rr

    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
    if target == "api":
        rr.include_light_routers(app)
    else:
        rr.include_heavy_routers(app)
    return app


@pytest.fixture(scope="module")
def api_routes() -> set[tuple[str, str]]:
    try:
        return _method_paths(_build("api"))
    except Exception as exc:  # noqa: BLE001 - env-dependent imports
        pytest.skip(f"include_light_routers failed in this env: {exc}")


@pytest.fixture(scope="module")
def rag_routes() -> set[tuple[str, str]]:
    try:
        return _method_paths(_build("rag"))
    except Exception as exc:  # noqa: BLE001 - env-dependent imports
        pytest.skip(f"include_heavy_routers failed in this env: {exc}")


class TestTheApiProcessDoesNotServeScenarioLocally:
    def test_scenario_post_is_not_a_local_route(self, api_routes: set[tuple[str, str]]) -> None:
        """GUILT on the base: while dynamic_pricing was _BOTH this pair existed."""
        assert ("POST", SCENARIO_PATH) not in api_routes, (
            "the api process mounts POST /api/pricing/scenario itself, so its "
            "503 from unwired search_service/cross_oracle shadows the rag_proxy"
        )

    def test_public_get_lookup_stays_local(self, api_routes: set[tuple[str, str]]) -> None:
        """INNOCENCE: the light process must keep serving the public lookups."""
        assert ("GET", PUBLIC_LOOKUP_PATH) in api_routes
        assert ("GET", "/api/pricing/all") in api_routes
        assert ("GET", "/api/pricing/search") in api_routes


class TestTheRagProcessServesTheWholeFamily:
    def test_scenario_post_is_a_local_route(self, rag_routes: set[tuple[str, str]]) -> None:
        assert ("POST", SCENARIO_PATH) in rag_routes

    def test_get_lookups_stay_local_too(self, rag_routes: set[tuple[str, str]]) -> None:
        assert ("GET", PUBLIC_LOOKUP_PATH) in rag_routes


class TestTheProxySeesWhatTheApiProcessNoLongerServes:
    def test_scenario_path_is_a_heavy_route(self) -> None:
        assert rag_proxy.is_heavy_route(SCENARIO_PATH) is True

    def test_forward_headers_keep_authorization(self) -> None:
        """The proxy must not strip the credential the route depends on."""
        from starlette.requests import Request

        scope = {
            "type": "http",
            "method": "POST",
            "path": SCENARIO_PATH,
            "headers": [
                (b"authorization", b"Bearer test-token"),
                (b"host", b"api.example"),
                (b"connection", b"keep-alive"),
            ],
            "query_string": b"",
            "client": ("127.0.0.1", 1234),
        }
        headers = rag_proxy._build_forward_headers(Request(scope))
        assert headers.get("authorization") == "Bearer test-token"
        assert "host" not in headers
        assert "connection" not in headers
