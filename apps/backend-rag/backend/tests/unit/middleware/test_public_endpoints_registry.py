"""
Enforcement tests for the public_endpoints registry.

Two directions of drift are caught:

B1 — "No undocumented public route": HybridAuthMiddleware.is_public_endpoint
     must return True ONLY for paths that resolve to a registry entry (plus
     the infra-protected docs/metrics paths the middleware handles
     separately). A path that becomes public-by-mistake via some other
     code path will fail this test.

B2 — "No stale registry entry": every entry in PUBLIC_ENDPOINTS must
     resolve to at least one mounted FastAPI route. Entries that point to
     removed or renamed routers surface here so they can be cleaned up.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from backend.app.auth.public_endpoints import PUBLIC_ENDPOINTS, find_entry, is_public_path
from backend.app.setup.route_walk import iter_leaf_routes
from backend.tests.conftest import leave_no_sentry_client_behind


class TestRegistryInvariants:
    def test_registry_is_not_empty(self):
        assert len(PUBLIC_ENDPOINTS) > 0

    def test_no_duplicate_prefixes(self):
        prefixes = [e.prefix for e in PUBLIC_ENDPOINTS]
        assert len(prefixes) == len(set(prefixes)), "Duplicate public-endpoint prefixes"

    def test_every_entry_has_reason(self):
        for e in PUBLIC_ENDPOINTS:
            assert e.reason, f"Entry {e.prefix} has empty reason"
            assert len(e.reason) >= 10, f"Entry {e.prefix} reason too short"

    def test_exact_match_root_does_not_swallow_paths(self):
        """`/` is exact-match only — it must NOT make /foo, /api, etc. public."""
        assert is_public_path("/")
        assert is_public_path("")
        # Bare paths that happen to start with "/" must NOT be public via root.
        assert not is_public_path("/arbitrary/non-public/path/xyz")
        assert not is_public_path("/api/admin/secret")


class TestB1_NoUndocumentedPublicRoutes:
    """Middleware's public-endpoint check must agree with the registry."""

    @pytest.fixture
    def middleware(self):
        from backend.middleware.hybrid_auth import HybridAuthMiddleware

        # HybridAuthMiddleware doesn't need a live app for is_public_endpoint
        return HybridAuthMiddleware(MagicMock())

    def _mock_request(self, path: str):
        req = MagicMock()
        req.url.path = path
        # Force _is_protected_infra_endpoint to return False — we're testing
        # the registry path, not the docs/metrics side door.
        req.headers.get.return_value = None
        req.client.host = "127.0.0.1"
        return req

    def test_registry_entries_are_public(self, middleware):
        """Every registry entry's prefix must be recognized as public."""
        for entry in PUBLIC_ENDPOINTS:
            # Skip the empty-string sentinel — requests always carry at least "/"
            if entry.prefix == "":
                continue
            req = self._mock_request(entry.prefix)
            assert middleware.is_public_endpoint(req), (
                f"Registry entry {entry.prefix!r} ({entry.category.value}) "
                f"is not recognized as public by middleware"
            )

    def test_lead_capture_is_public(self, middleware):
        """Regression: /api/lead/capture missing from the registry meant every
        anonymous WhatsApp-CTA click got 401 in prod (silently masked by the
        component's bare-wa.me fallback). Pin it as public, exact-match."""
        req = self._mock_request("/api/lead/capture")
        assert middleware.is_public_endpoint(req)
        # Exact match must not open sibling paths.
        req = self._mock_request("/api/lead/capture/admin")
        assert not middleware.is_public_endpoint(req)

    def test_magic_link_endpoints_are_public(self, middleware):
        """Regression (FASE 6): the passwordless magic-link endpoints must be
        public. They were registered as routes but missing from this registry,
        so prod returned 401 to unauthenticated clients requesting a link —
        the feature was dead-on-arrival until added here."""
        # Request: exact match, must not open sibling paths.
        assert middleware.is_public_endpoint(self._mock_request("/api/auth/request-magic-link"))
        assert not middleware.is_public_endpoint(
            self._mock_request("/api/auth/request-magic-link/extra")
        )
        # Verify: prefix match (token is a path param).
        assert middleware.is_public_endpoint(
            self._mock_request("/api/auth/verify-magic/some-raw-token")
        )

    def test_crm_internal_document_upload_is_public_only_for_service_key_path(self, middleware):
        """The WA Mirror headless delivery path bypasses JWT middleware but still
        enforces X-CRM-Write-Key in-router. Do not open sibling internal paths."""
        assert middleware.is_public_endpoint(
            self._mock_request("/api/crm/internal/clients/123/documents/upload")
        )
        assert not middleware.is_public_endpoint(
            self._mock_request("/api/crm/internal/clients/123/documents/delete")
        )
        assert not middleware.is_public_endpoint(
            self._mock_request("/api/crm/internal/clients/123/documents/upload/extra")
        )

    def test_non_registered_paths_require_auth(self, middleware):
        """A selection of sensitive paths must NOT be public."""
        sensitive = [
            "/api/admin/users",
            "/api/crm/clients",
            "/api/hr/payroll/run",
            "/api/practices/123/close",
            "/api/memory/save",
            "/api/export/clients.csv",
            "/api/agentic-rag/query",  # removed 2026-04-03 F-7 fix
            "/api/agentic-rag/stream",  # removed 2026-04-03 F-7 fix
            "/api/blog/newsletter/subscribers",  # RT-01 fix
            "/api/blog/newsletter/log",  # RT-01 fix
            "/api/blog/newsletter/preferences",  # RT-01 fix
            "/api/news/bulk",  # RT-02 fix
            "/api/news/uuid-1/image",  # RT-02 fix
            "/api/news/uuid-1/status",  # RT-02 fix
            "/api/integrations/google-drive/system/status",  # RT-03 fix
            "/api/funnel/session/convert",  # RT-07 fix
        ]
        for path in sensitive:
            req = self._mock_request(path)
            assert not middleware.is_public_endpoint(req), (
                f"Sensitive path {path!r} must require auth but registry treats it as public"
            )


class TestB2_RegistryEntriesResolveToRoutes:
    """Every public prefix must correspond to at least one mounted route."""

    @pytest.fixture(scope="class")
    def mounted_paths(self) -> set[str]:
        """
        Collect all paths FastAPI has mounted by booting a FastAPI app and
        walking app.routes. Using the real app is necessary because some
        routers are included with a runtime-computed prefix (e.g.,
        API_V1_STR → /api/v1 for visa_oracle, kbli_notebook*), which the
        manifest alone does not expose.
        """
        from fastapi import FastAPI

        from backend.app.setup.router_registration import include_routers

        app = FastAPI()
        try:
            include_routers(app)
        except Exception as exc:  # noqa: BLE001
            pytest.skip(f"include_routers failed in this env: {exc}")

        paths: set[str] = set()
        for route in iter_leaf_routes(app):
            route_path = getattr(route, "path", None)
            if route_path:
                paths.add(route_path)

        return paths

    def test_every_entry_resolves(self, mounted_paths: set[str]):
        if len(mounted_paths) == 0:
            pytest.skip("Could not collect any mounted routes — router imports failed in this env")

        # FastAPI mounts dynamic-segment routes with literal `{name}` in the
        # path string (e.g. `/api/channels/{name}/health`). Registry entries
        # are concrete paths (e.g. `/api/channels/whatsapp/health`). To resolve
        # a literal entry against a templated mounted path, build a set of
        # regex patterns from mounted_paths and check whether each entry
        # matches any of them. This was a pre-existing bug in the test
        # surfaced when Sprint 0 fixed the earlier blocker that made pytest
        # stop before reaching this case.
        import re

        compiled_mounts: list[re.Pattern[str]] = []
        for p in mounted_paths:
            # Replace `{anything}` with a non-empty path-segment match.
            pattern = re.sub(r"\{[^/}]+\}", r"[^/]+", p)
            compiled_mounts.append(re.compile(rf"^{pattern}(?:/.*)?$"))

        unresolved: list[str] = []
        for entry in PUBLIC_ENDPOINTS:
            if entry.prefix in ("", "/"):
                # Root sentinels aren't declared as app routes
                continue
            hit = any(
                p == entry.prefix or p.startswith(entry.prefix) or pat.match(entry.prefix)
                for p in mounted_paths
                for pat in compiled_mounts
            ) or any(pat.match(entry.prefix) for pat in compiled_mounts)
            if not hit:
                unresolved.append(entry.prefix)

        if unresolved:
            pytest.fail(
                "Registry entries with no mounted route — either the router "
                "was renamed/removed, or the entry is stale:\n  "
                + "\n  ".join(unresolved)
                + f"\n\nTotal mounted paths collected: {len(mounted_paths)}",
            )


class TestHelperFunctions:
    def test_find_entry_returns_matching_entry(self):
        entry = find_entry("/api/blog/ask")
        assert entry is not None
        assert entry.prefix == "/api/blog/ask"
        prefix_entry = find_entry("/api/auth/verify-magic/sample-token")
        assert prefix_entry is not None
        assert prefix_entry.prefix == "/api/auth/verify-magic/"
        assert find_entry("/api/blog/posts/123") is None

    def test_find_entry_returns_none_for_unknown(self):
        assert find_entry("/api/nonexistent/route") is None

    def test_find_entry_exact_match(self):
        entry = find_entry("/")
        assert entry is not None
        assert entry.match == "exact"
        assert entry.prefix == "/"

    def test_workspace_marketing_template_matches_exactly_one_segment(self):
        route_auth_prefixes = {
            endpoint.prefix for endpoint in PUBLIC_ENDPOINTS if endpoint.requires_route_auth
        }
        assert route_auth_prefixes == {
            "/api/crm/clients/resolve-kitas-holder",
            "/api/crm/clients/resolve-uuid",
            "/api/workspace-marketing/capabilities",
            "/api/workspace-marketing/news/pending",
            "/api/workspace-marketing/news/import",
            "/api/workspace-marketing/news/{item_id}",
            "/api/workspace-marketing/news/{item_id}/editorial",
            "/api/workspace-marketing/news/{item_id}/cover",
            "/api/workspace-marketing/news/{item_id}/publish",
            "/api/workspace-marketing/news/{item_id}/publication-status",
            "/api/workspace-marketing/news/{item_id}/confirm-live",
        }
        pending_entry = next(
            endpoint
            for endpoint in PUBLIC_ENDPOINTS
            if endpoint.prefix == "/api/workspace-marketing/news/pending"
        )
        entry = next(
            endpoint
            for endpoint in PUBLIC_ENDPOINTS
            if endpoint.prefix == "/api/workspace-marketing/news/{item_id}"
        )
        publish_entry = next(
            endpoint
            for endpoint in PUBLIC_ENDPOINTS
            if endpoint.prefix == "/api/workspace-marketing/news/{item_id}/publish"
        )
        assert pending_entry.requires_route_auth
        assert entry.requires_route_auth
        assert entry.match == "template"
        assert entry.matches("/api/workspace-marketing/news/news_123")
        assert not entry.matches("/api/workspace-marketing/news/")
        assert not entry.matches("/api/workspace-marketing/news/news_123/extra")
        assert not entry.matches("/api/workspace-marketing/news/news_123/delete")
        assert publish_entry.requires_route_auth
        assert publish_entry.match == "template"
        assert publish_entry.matches("/api/workspace-marketing/news/news_123/publish")
        assert not publish_entry.matches("/api/workspace-marketing/news/news_123/publish/extra")


class TestVisaCheckPublicRegistration:
    """Guilt+innocence for the /api/visa/* Visa Check v1 funnel.

    Regression (PR #108, 2026-04-25): routers/visa_check.py was mounted but
    never registered here, so HybridAuthMiddleware 401'd every anonymous
    call and the public funnel was dead in prod. The 5 routes must resolve
    as public via exact/template matches only — no blanket /api/visa/ prefix.
    """

    @pytest.fixture
    def middleware(self):
        from backend.middleware.hybrid_auth import HybridAuthMiddleware

        return HybridAuthMiddleware(MagicMock())

    def _mock_request(self, path: str, method: str = "GET"):
        req = MagicMock()
        req.url.path = path
        req.method = method
        req.headers.get.return_value = None
        req.client.host = "127.0.0.1"
        return req

    def test_visa_check_endpoints_are_public(self, middleware):
        """Guilt: all 5 visa_check routes resolve as public."""
        public_paths = [
            "/api/visa/check/start",
            "/api/visa/clock",
            "/api/visa/match",
            "/api/visa/clock/a1b2c3d4e5f6",
            "/api/visa/match/a1b2c3d4e5f6",
        ]
        for path in public_paths:
            assert middleware.is_public_endpoint(self._mock_request(path)), (
                f"Visa Check path {path!r} must be public"
            )

    def test_visa_check_entries_use_exact_or_template_match(self):
        """Entries must not be prefix matches — no blanket /api/visa/ opening."""
        for prefix, expected_match in (
            ("/api/visa/check/start", "exact"),
            ("/api/visa/clock", "exact"),
            ("/api/visa/match", "exact"),
            ("/api/visa/clock/{hash}", "template"),
            ("/api/visa/match/{hash}", "template"),
        ):
            entry = next(e for e in PUBLIC_ENDPOINTS if e.prefix == prefix)
            assert entry.match == expected_match
            assert entry.category.value == "visa_oracle"

    def test_visa_check_near_miss_paths_are_not_public(self, middleware):
        """Innocence: sibling/lookalike paths must still require auth."""
        not_public = [
            "/api/visaevil/match",  # near-miss prefix lookalike
            "/api/visa",  # bare root, not a route
            "/api/visa/",  # trailing-slash root, not a route
            "/api/visa/clockadmin",  # exact-match sibling of /api/visa/clock
            "/api/visa/match/abc/def",  # template is single-segment only
            "/api/visa/unknown",  # unregistered sibling under /api/visa/
        ]
        for path in not_public:
            assert not middleware.is_public_endpoint(self._mock_request(path)), (
                f"Path {path!r} must NOT be public"
            )

    def test_visa_check_rate_limit_class(self):
        """Anonymous visa_check traffic is rate-limited per-IP via the generic
        "/api/" bucket (120 req/min) — same class as /api/v1/visa-oracle/*."""
        from backend.middleware.rate_limiter import RateLimitMiddleware

        rl = RateLimitMiddleware(app=MagicMock())
        for path in (
            "/api/visa/check/start",
            "/api/visa/clock",
            "/api/visa/match",
            "/api/visa/clock/a1b2c3d4e5f6",
            "/api/visa/match/a1b2c3d4e5f6",
        ):
            assert rl._get_rate_limit(path) == (120, 60)

    @pytest.mark.asyncio
    async def test_anonymous_post_passes_dispatch_without_csrf(self, middleware):
        """CSRF posture: validate_csrf() is only invoked inside the cookie-JWT
        branch of authenticate_request, which dispatch() never reaches for
        registered-public paths (Step 1 short-circuit). An anonymous POST with
        no cookie and no X-CSRF-Token header must therefore pass the middleware.
        """
        from unittest.mock import AsyncMock

        req = self._mock_request("/api/visa/match", method="POST")
        req.headers = {}  # real dict: no cookies, no X-CSRF-Token, no user-agent
        req.cookies = {}
        response = MagicMock()
        response.headers = {}
        call_next = AsyncMock(return_value=response)

        result = await middleware.dispatch(req, call_next)

        call_next.assert_awaited_once()
        assert result is response
        assert result.headers["X-Auth-Type"] == "public"


class TestGarudaVoaAuthAllowlistIsExactNotPrefix:
    """Gear-3 gate finding E (PR #4959): the block comment above the GARUDA
    VOA entries claims "Every entry below is EXACT or TEMPLATE, never
    PREFIX" -- the `/api/visa/voa/auth/` entry used to omit `match=`, which
    defaults to "prefix", directly contradicting that claim. No live leak
    (the staff late-resolution path is a disjoint literal string), but any
    future route mounted under `/api/visa/voa/auth/` would have become
    anonymous with no review.
    """

    def test_the_two_real_auth_routes_are_public(self):
        assert is_public_path("/api/visa/voa/auth/magic-links")
        assert is_public_path("/api/visa/voa/auth/sessions")

    def test_the_preview_lookup_route_is_public(self):
        """previewMagicLink (not in the frozen contract, see
        garuda_portal_auth.py's module docstring) must be reachable by an
        anonymous caller exactly like its two frozen siblings — it is the
        route that lets the continue page show the recipient before the
        customer spends the token."""
        assert is_public_path("/api/visa/voa/auth/magic-links/preview")

    def test_an_unrelated_future_path_under_the_same_root_is_not_public(self):
        """The literal repro from the finding -- this must be False now."""
        assert not is_public_path("/api/visa/voa/auth/anything-future-added-here")

    def test_no_entry_under_the_garuda_voa_auth_root_uses_prefix_matching(self):
        for entry in PUBLIC_ENDPOINTS:
            if entry.prefix.startswith("/api/visa/voa/auth"):
                assert entry.match in ("exact", "template"), (
                    f"{entry.prefix!r} uses match={entry.match!r} -- a PREFIX "
                    f"entry under this root can leak any future route mounted "
                    f"under it, exactly the finding-E defect this test guards."
                )


@pytest.mark.parametrize(
    ("path", "template", "expected"),
    [
        # Exact, trailing-slash and leading+trailing-slash paths: match.
        ("/a/b", "/a/b", True),
        ("/a/b/", "/a/b", True),
        ("//a/b//", "/a/b", True),
        # Inner double slash: no match.
        ("/a//b", "/a/b", False),
        # One segment too many or too few: no match.
        ("/a/b/c", "/a/b", False),
        ("/a", "/a/b", False),
        # `{param}`: a non-empty segment matches, an empty one does not.
        ("/a/x", "/a/{p}", True),
        ("/a//", "/a/{p}", False),
        ("/a/x/y", "/a/{p}/y", True),
        ("/a//y", "/a/{p}/y", False),
    ],
)
def test_path_matches_template_trailing_and_inner_slashes(
    path: str, template: str, expected: bool
) -> None:
    """Asserts path_matches_template(path, template) is expected, for each case."""
    from backend.app.auth.public_endpoints import path_matches_template

    assert path_matches_template(path, template) is expected


class TestFunnelEmailUnsubscribeIsPublic:
    """The one-click unsubscribe link carried by every funnel reminder e-mail must work
    without login (its router documents it as public), while the sibling admin cron trigger
    stays behind auth. The token is a capability: it never reaches a log, a metric or Sentry."""

    TOKEN = "x" * 28  # low entropy on purpose: a fake, never a real credential
    PATH = f"/api/funnel_email/unsubscribe/{TOKEN}"
    KBLI_TOKEN = "kbli" + "x" * 24  # "kbli" triggers the KBLI diagnostic log
    REDACTED = "/api/funnel_email/unsubscribe/[REDACTED]"

    def test_get_on_the_template_path_is_public(self):
        assert is_public_path(self.PATH, "GET")
        entry = find_entry(self.PATH)
        assert entry is not None
        assert entry.prefix == "/api/funnel_email/unsubscribe/{token}"
        assert entry.match == "template"
        assert entry.methods == ("GET",)
        assert not entry.requires_route_auth

    def test_other_methods_are_not_public(self):
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            assert not is_public_path(self.PATH, method), method

    def test_fire_due_and_lookalikes_stay_private(self):
        for path in (
            "/api/funnel_email/fire-due",
            "/api/funnel_email",
            "/api/funnel_email/unsubscribe",  # no token
            "/api/funnel_email/unsubscribe/",  # empty token
            f"{self.PATH}/extra",  # extra segment
        ):
            for method in ("GET", "POST"):
                assert not is_public_path(path, method), (method, path)

    @staticmethod
    def _app(repo_cls):
        from fastapi import FastAPI

        from backend.app.dependencies import get_database_pool
        from backend.app.routers import funnel_email
        from backend.middleware.hybrid_auth import HybridAuthMiddleware

        app = FastAPI()
        app.include_router(funnel_email.router)
        app.dependency_overrides[get_database_pool] = lambda: object()
        app.add_middleware(HybridAuthMiddleware)
        return app, funnel_email, repo_cls

    def _client(self, monkeypatch, result):
        from fastapi.testclient import TestClient

        class _FakeRepo:
            def __init__(self, pool):
                pass

            async def unsubscribe_by_token(self, token):
                if isinstance(result, BaseException):
                    raise result
                return result

        app, funnel_email, repo_cls = self._app(_FakeRepo)
        monkeypatch.setattr(funnel_email, "EmailSubscriptionRepository", repo_cls)
        return TestClient(app, raise_server_exceptions=False)

    def test_anonymous_request_reaches_the_handler_and_fire_due_is_refused(self, monkeypatch):
        client = self._client(monkeypatch, 0)
        resp = client.get(self.PATH)
        assert resp.status_code == 200
        assert "Unsubscribed" in resp.text
        assert client.post("/api/funnel_email/fire-due").status_code == 401

    def test_known_and_unknown_token_get_byte_identical_pages(self, monkeypatch):
        hit = self._client(monkeypatch, 1).get(self.PATH)
        miss = self._client(monkeypatch, 0).get(self.PATH)
        assert hit.status_code == miss.status_code == 200
        assert hit.content == miss.content

    @pytest.mark.parametrize("token", [TOKEN, KBLI_TOKEN])
    def test_token_is_not_logged_and_endpoint_is_redacted(self, monkeypatch, caplog, token):
        import logging

        client = self._client(monkeypatch, 1)
        with caplog.at_level(logging.DEBUG):
            assert client.get(f"/api/funnel_email/unsubscribe/{token}").status_code == 200
        backend_records = [r for r in caplog.records if r.name.startswith("backend")]
        accessed = [r for r in backend_records if r.getMessage() == "Public endpoint accessed"]
        assert accessed
        assert all(getattr(r, "endpoint", None) == self.REDACTED for r in accessed)
        if token == self.KBLI_TOKEN:
            assert any("KBLI endpoint check" in r.getMessage() for r in backend_records)
        for record in backend_records:
            assert token not in record.getMessage()
            assert all(token not in str(v) for v in vars(record).values())

    def test_a_database_error_logs_no_part_of_the_token(self, monkeypatch, caplog):
        import logging

        import asyncpg

        client = self._client(monkeypatch, asyncpg.PostgresError("synthetic"))
        with caplog.at_level(logging.DEBUG):
            resp = client.get(f"/api/funnel_email/unsubscribe/{self.KBLI_TOKEN}")
        assert resp.status_code == 200
        backend_records = [r for r in caplog.records if r.name.startswith("backend")]
        assert any("DB error" in r.getMessage() for r in backend_records)
        for record in backend_records:
            assert self.KBLI_TOKEN[:8] not in record.getMessage()
            assert all(self.KBLI_TOKEN not in str(v) for v in vars(record).values())

    def test_two_tokens_share_one_metric_label(self, monkeypatch):
        from backend.app.metrics import public_endpoint_access_total

        child = public_endpoint_access_total.labels(endpoint=self.REDACTED, method="GET")
        before = child._value.get()
        client = self._client(monkeypatch, 0)
        for token in ("x" * 28, "y" * 28):
            assert client.get(f"/api/funnel_email/unsubscribe/{token}").status_code == 200
        assert child._value.get() == before + 2

    @pytest.fixture
    def sentry_events(self):
        import sentry_sdk
        from sentry_sdk.transport import Transport

        from backend.app.setup import sentry_config

        captured: list = []

        class MemoryTransport(Transport):
            def capture_envelope(self, envelope):
                captured.append(envelope)

        sentry_sdk.init(
            dsn="https://public@o0.ingest.sentry.io/0",
            transport=MemoryTransport,
            traces_sample_rate=0.0,
            send_default_pii=False,
            include_local_variables=False,
            max_request_body_size="never",
            before_send=sentry_config._before_send,
            before_breadcrumb=sentry_config._before_breadcrumb,
            before_send_transaction=sentry_config._before_send_transaction,
        )
        try:
            yield captured
        finally:
            sentry_sdk.flush()
            sentry_sdk.get_client().close()
            # NOT `sentry_sdk.init()`: with no DSN that binds an ACTIVE client (see the helper).
            leave_no_sentry_client_behind()

    @pytest.mark.parametrize(
        ("error", "status"),
        [("db", 200), ("unexpected", 500)],
    )
    def test_token_is_absent_from_sentry_through_the_middleware(
        self, monkeypatch, sentry_events, error, status
    ):
        import json

        import asyncpg
        import sentry_sdk

        exc = asyncpg.PostgresError("boom") if error == "db" else RuntimeError("unexpected")
        client = self._client(monkeypatch, exc)
        resp = client.get(f"/api/funnel_email/unsubscribe/{self.KBLI_TOKEN}")
        assert resp.status_code == status
        sentry_sdk.flush()
        errors = 0
        blob = ""
        for env in sentry_events:
            headers = getattr(env, "headers", None)
            blob += json.dumps(headers, default=str)
            for item in env.items:
                payload = (
                    item.payload.json if item.payload.json is not None else str(item.payload.bytes)
                )
                if isinstance(payload, dict) and "exception" in payload:
                    errors += 1
                blob += json.dumps(item.headers, default=str) + json.dumps(payload, default=str)
        assert errors >= 1, "an error event must have been captured"
        assert self.KBLI_TOKEN not in blob
