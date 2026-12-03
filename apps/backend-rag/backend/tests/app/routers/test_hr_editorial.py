"""/api/hr/editorial behind the REAL HybridAuthMiddleware; only the service is faked."""

import json
from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, create_autospec, patch
from uuid import UUID

import jwt
import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend.app.core.config import settings
from backend.app.routers import hr_editorial as mod
from backend.app.services.hr import hr_editorial_service as svc
from backend.app.services.hr.hr_service import (
    BonusPeriodLockedError,
    OffPayrollError,
    SelfApprovalError,
)
from backend.app.setup.exception_handlers import register_exception_handlers
from backend.app.utils import hr_utils
from backend.middleware.hybrid_auth import HybridAuthMiddleware

BASE = "/api/hr/editorial"
ME, OTHER = "member-0001", "member-0002"
ENTRY_ID = UUID("11111111-1111-4111-8111-111111111111")
LEDGER_STAMP = datetime(2026, 11, 3, 4, 5, 6, tzinfo=timezone.utc)

CONTRIBUTOR = ("contributor@example.test", "Consultant")
PLAIN = ("plain@example.test", "Consultant")
ADMIN = ("hradmin@example.test", "Consultant")
WRITER = ("writer@example.test", "Consultant")

ENTRY = {
    "id": ENTRY_ID,
    "team_member_id": ME,
    "member_name": "Sample Person",
    "published_on": date(2026, 11, 2),
    "kind": "article",
    "origin": "manual",
    "title": "A piece",
    "proof_url": "https://example.test/a",
    "canonical_proof_url": "https://example.test/a",
    "decision": None,
    "approved_idr": None,
    "decision_note": None,
    "decided_by": None,
    "decided_at": None,
    "ledger_id": None,
    "ledger_status": None,
    "status": "pending",
    "version": 1,
    "created_at": LEDGER_STAMP,
    "updated_at": LEDGER_STAMP,
}
RUN = {
    "bonus_month": date(2026, 11, 1),
    "closed": False,
    "approval_opens_on": date(2026, 12, 1),
}
RATES = {"article_approved": 5000, "carousel_good": 50000, "carousel_excellent": 100000}
TOTALS = {
    "approved_idr": 0,
    "approved_count": 0,
    "pending_count": 1,
    "rejected_count": 0,
    "articles": 1,
    "carousels": 0,
}
NEW_ENTRY = {
    "id": str(ENTRY_ID),
    "published_on": "2026-11-02",
    "kind": "article",
    "title": "A piece",
    "proof_url": "https://example.test/a",
}
UPDATE = {**{k: v for k, v in NEW_ENTRY.items() if k != "id"}, "version": 1}
REVIEW = {"decision": "approved", "version": 1}
REOPEN = {"version": 2}

#: (method, path, body): every endpoint of the router.
ENDPOINTS = [
    ("GET", "/access", None),
    ("GET", "/entries?month=2026-11", None),
    ("POST", "/entries", NEW_ENTRY),
    ("POST", "/entries/bulk", {"entries": [NEW_ENTRY]}),
    ("PUT", f"/entries/{ENTRY_ID}", UPDATE),
    ("DELETE", f"/entries/{ENTRY_ID}", None),
    ("GET", "/candidates", None),
    ("GET", "/queue", None),
    ("POST", f"/entries/{ENTRY_ID}/review", REVIEW),
    ("POST", f"/entries/{ENTRY_ID}/reopen", REOPEN),
    ("GET", "/historical", None),
    ("GET", "/config", None),
    ("PUT", f"/config/contributors/{ME}", {"enabled": True}),
    ("PUT", "/config/rates", RATES),
]


@pytest.fixture(autouse=True)
def environment(monkeypatch):
    monkeypatch.setattr(hr_utils, "HR_EXTRA_ADMIN_EMAILS", frozenset({ADMIN[0], WRITER[0]}))
    monkeypatch.setattr(hr_utils, "HR_WRITER_EMAILS", frozenset({WRITER[0]}))
    monkeypatch.setattr(settings, "csrf_enabled", True)
    monkeypatch.setattr(settings, "api_auth_bypass_db", False)
    redis = MagicMock()
    redis.exists = AsyncMock(return_value=0)
    redis.get = AsyncMock(return_value=None)
    manager = MagicMock()
    manager.get_async_client.return_value = redis
    with patch("backend.core.redis_manager.RedisManager.get_instance", return_value=manager):
        yield


@pytest.fixture
def service():
    fake = create_autospec(svc.HREditorialService, instance=True)
    fake.is_enabled_contributor.return_value = False
    fake.list_entries.return_value = {
        "month": "2026-11",
        "run": RUN,
        "items": [ENTRY],
        "totals": TOTALS,
    }
    fake.create_entry.return_value = (ENTRY, True)
    fake.create_entries_bulk.return_value = [ENTRY]
    fake.update_entry.return_value = ENTRY
    fake.delete_entry.return_value = None
    fake.list_candidates.return_value = []
    fake.review_queue.return_value = {
        "items": [{**ENTRY, "has_visa_hold": True}],
        "booked": [],
        "rates": RATES,
        "run": RUN,
    }
    fake.review_entry.return_value = ENTRY
    fake.reopen_entry.return_value = ENTRY
    fake.list_historical.return_value = {"items": [], "total": 0, "months": []}
    fake.get_config.return_value = {"contributors": [], "rates": RATES}
    fake.set_contributor.return_value = {"team_member_id": ME, "enabled": True}
    fake.set_rates.return_value = RATES
    return fake


@pytest.fixture
def seen():
    """The auth method the middleware put on each request that reached the service."""
    return []


@pytest.fixture
def client(service, seen):
    app = FastAPI()
    register_exception_handlers(app)
    app.include_router(mod.router)

    def fake_service(request: Request):
        seen.append(request.state.user["auth_method"])
        return service

    app.dependency_overrides[mod._service] = fake_service
    app.add_middleware(HybridAuthMiddleware)
    return TestClient(app)


@pytest.fixture
def real_client(service, seen, monkeypatch):
    """The production app as production builds it, the RAG proxy catch-all included."""
    from backend.app.main_api import create_api_app

    monkeypatch.setenv("RAG_PROXY_ENABLED", "true")
    app = create_api_app()

    def fake_service(request: Request):
        seen.append(request.state.user["auth_method"])
        return service

    app.dependency_overrides[mod._service] = fake_service
    return TestClient(app)


@pytest.fixture(params=["router_only", "real_app"])
def any_client(request):
    return request.getfixturevalue("client" if request.param == "router_only" else "real_client")


def _token(who, sub=ME):
    email, role = who
    payload = {
        "sub": sub,
        "email": email,
        "role": role,
        "exp": datetime.now(timezone.utc) + timedelta(hours=1),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def _call(client, method, path, who=CONTRIBUTOR, body=None):
    headers = {"Authorization": f"Bearer {_token(who)}"}
    return client.request(method, BASE + path, json=body, headers=headers)


def _assert_private(response):
    assert response.headers["cache-control"] == "private, no-store"
    assert "Cookie, Authorization" in response.headers["vary"]


def test_the_endpoint_list_covers_every_route_and_each_carries_the_gate():
    routes = mod.router.routes
    *endpoints, bare, below = routes
    assert all(isinstance(r, APIRoute) for r in endpoints)
    assert sum(len(r.methods) for r in endpoints) == len(ENDPOINTS)
    for route in endpoints:
        assert mod.editorial_user in [d.call for d in route.dependant.dependencies]
    # the last two routes are the prefix catch-alls: method-independent, no gate, out of the schema
    for route in (bare, below):
        assert (route.methods, route.endpoint) == (None, mod.editorial_catch_all)
    assert (bare.path, below.path) == (BASE, f"{BASE}/{{rest:path}}")


# ─── AUTH GATE ───────────────────────────────────────────────────


@pytest.mark.parametrize(("method", "path", "body"), ENDPOINTS)
@pytest.mark.parametrize("channel", ["admin_key", "internal_key", "api_key"])
def test_machine_credentials_are_refused_everywhere(
    client, service, monkeypatch, channel, method, path, body
):
    monkeypatch.setattr(settings, "admin_api_key", "test-admin-key")
    monkeypatch.setattr(settings, "wa_mirror_internal_key", "test-internal-key")
    monkeypatch.setattr(
        "backend.app.services.api_key_auth.APIKeyAuth.validate_api_key",
        lambda self, key: {"role": "admin", "email": ADMIN[0], "auth_method": "api_key"},
    )
    header = {
        "admin_key": {"X-Debug-Key": "test-admin-key"},
        "internal_key": {"X-Internal-Key": "test-internal-key"},
        "api_key": {"X-API-Key": "test-api-key"},
    }[channel]
    r = client.request(method, BASE + path, json=body, headers=header)
    assert r.status_code == 403
    assert r.json() == {"detail": "A staff session is required", "code": "forbidden"}
    _assert_private(r)
    assert not service.method_calls


@pytest.mark.parametrize("role", ["client", "partner", "monitoring", "user", ""])
def test_non_staff_roles_are_refused(client, service, role):
    r = _call(client, "GET", "/access", ("outsider@example.test", role))
    assert r.status_code == 403
    assert not service.method_calls


@pytest.mark.parametrize("method_name", [None, "api_key", "public"])
@pytest.mark.parametrize("role", ["Consultant", "client"])
def test_the_gate_alone_refuses_a_missing_or_machine_auth_method(role, method_name):
    request = MagicMock()
    request.state.user = {"auth_method": method_name} if method_name else {}
    with pytest.raises(mod._ApiError) as refused:
        mod.editorial_user(request, {"role": role, "user_id": ME})
    assert refused.value.status == 403


def test_a_header_session_reaches_the_endpoint(client, seen):
    r = _call(client, "GET", "/access")
    assert r.status_code == 200
    assert seen == ["jwt_header"]


def test_a_cookie_session_reads_and_writes_with_csrf(client, seen):
    client.cookies.set("nz_access_token", _token(CONTRIBUTOR))
    assert client.get(f"{BASE}/access").status_code == 200
    client.cookies.set("nz_csrf_token", "csrf-value")
    r = client.post(f"{BASE}/entries", json=NEW_ENTRY, headers={"X-CSRF-Token": "csrf-value"})
    assert r.status_code == 201
    assert seen == ["jwt_cookie", "jwt_cookie"]
    assert client.post(f"{BASE}/entries", json=NEW_ENTRY).status_code == 401


# ─── RBAC ────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("who", "enabled", "flags"),
    [
        (PLAIN, False, (False, False, False)),
        (CONTRIBUTOR, True, (True, False, False)),
        (ADMIN, False, (False, True, False)),
        (WRITER, False, (False, True, True)),
    ],
)
def test_access_flags(client, service, who, enabled, flags):
    service.is_enabled_contributor.return_value = enabled
    r = _call(client, "GET", "/access", who)
    assert r.json() == dict(
        zip(("can_contribute", "can_review", "can_configure"), flags, strict=True)
    )
    service.is_enabled_contributor.assert_awaited_once_with(ME)


@pytest.mark.parametrize("path", ["/entries?month=2026-11", "/historical"])
def test_a_contributor_reads_only_their_own_rows(client, service, path):
    service.is_enabled_contributor.return_value = True
    listing = service.list_entries if "entries" in path else service.list_historical
    joiner = "&" if "?" in path else "?"
    assert _call(client, "GET", path).status_code == 200
    assert listing.await_args.kwargs["team_member_id"] == ME
    assert _call(client, "GET", f"{path}{joiner}team_member_id={ME}").status_code == 200
    r = _call(client, "GET", f"{path}{joiner}team_member_id={OTHER}")
    assert (r.status_code, r.json()["code"]) == (403, "forbidden")
    assert listing.await_count == 2


@pytest.mark.parametrize(
    "path",
    [
        "/entries?month=2026-11",
        f"/entries?month=2026-11&team_member_id={OTHER}",
        "/historical",
        "/candidates",
    ],
)
def test_neither_contributor_nor_admin_gets_404(client, service, path):
    r = _call(client, "GET", path, PLAIN)
    assert (r.status_code, r.json()["code"]) == (404, "not_found")
    service.list_entries.assert_not_awaited()
    service.list_historical.assert_not_awaited()
    service.list_candidates.assert_not_awaited()


@pytest.mark.parametrize("path", ["/entries?month=2026-11", "/historical"])
def test_an_hr_admin_reads_everyone_or_one_member(client, service, path):
    listing = service.list_entries if "entries" in path else service.list_historical
    joiner = "&" if "?" in path else "?"
    assert _call(client, "GET", path, ADMIN).status_code == 200
    assert listing.await_args.kwargs["team_member_id"] is None
    assert _call(client, "GET", f"{path}{joiner}team_member_id={OTHER}", ADMIN).status_code == 200
    assert listing.await_args.kwargs["team_member_id"] == OTHER


@pytest.mark.parametrize(("who", "enabled"), [(CONTRIBUTOR, True), (ADMIN, False)])
def test_candidates_for_contributor_or_admin(client, service, who, enabled):
    service.is_enabled_contributor.return_value = enabled
    assert _call(client, "GET", "/candidates", who).json() == {"items": []}


ADMIN_ONLY = [
    e for e in ENDPOINTS if e[1] in ("/queue", "/config") or e[1].endswith(("/review", "/reopen"))
]
WRITER_ONLY = [e for e in ENDPOINTS if e[1].startswith("/config/")]


@pytest.mark.parametrize(("method", "path", "body"), ADMIN_ONLY + WRITER_ONLY)
def test_a_contributor_cannot_review_or_configure(client, service, method, path, body):
    service.is_enabled_contributor.return_value = True
    r = _call(client, method, path, CONTRIBUTOR, body)
    assert (r.status_code, r.json()["code"]) == (403, "forbidden")
    assert not service.method_calls


@pytest.mark.parametrize(("method", "path", "body"), ADMIN_ONLY)
def test_an_hr_admin_reviews_and_reads_config(client, method, path, body):
    assert _call(client, method, path, ADMIN, body).status_code == 200


@pytest.mark.parametrize(("method", "path", "body"), WRITER_ONLY)
def test_only_an_hr_writer_changes_config(client, service, method, path, body):
    assert _call(client, method, path, ADMIN, body).status_code == 403
    assert not service.method_calls
    assert _call(client, method, path, WRITER, body).status_code == 200


def test_the_actor_comes_from_the_session(client, service):
    assert _call(client, "POST", f"/entries/{ENTRY_ID}/review", ADMIN, REVIEW).status_code == 200
    service.review_entry.assert_awaited_once_with(
        entry_id=ENTRY_ID,
        reviewer_id=ME,
        reviewer_email=ADMIN[0],
        decision="approved",
        version=1,
        amount_idr=None,
        note=None,
    )
    _call(client, "PUT", "/config/rates", WRITER, RATES)
    service.set_rates.assert_awaited_once_with(**RATES, updated_by=WRITER[0])
    _call(client, "PUT", f"/config/contributors/{OTHER}", WRITER, {"enabled": False})
    service.set_contributor.assert_awaited_once_with(
        team_member_id=OTHER, enabled=False, updated_by=WRITER[0]
    )
    _call(client, "PUT", f"/entries/{ENTRY_ID}", body=UPDATE)
    assert service.update_entry.await_args.kwargs["team_member_id"] == ME
    r = _call(client, "DELETE", f"/entries/{ENTRY_ID}")
    assert (r.status_code, r.content) == (204, b"")
    _assert_private(r)
    service.delete_entry.assert_awaited_once_with(entry_id=ENTRY_ID, team_member_id=ME)


# ─── CONTRACT ────────────────────────────────────────────────────

ENTRY_JSON = {
    **ENTRY,
    "id": str(ENTRY_ID),
    "published_on": "2026-11-02",
    "created_at": "2026-11-03T04:05:06Z",
    "updated_at": "2026-11-03T04:05:06Z",
}
RUN_JSON = {"bonus_month": "2026-11-01", "closed": False, "approval_opens_on": "2026-12-01"}


def test_entry_run_and_rates_json_shape(client, service):
    listed = _call(client, "GET", "/entries?month=2026-11&status=pending", ADMIN)
    _assert_private(listed)
    assert listed.json() == {
        "month": "2026-11",
        "run": RUN_JSON,
        "items": [ENTRY_JSON],
        "totals": TOTALS,
    }
    service.list_entries.assert_awaited_once_with(
        month=date(2026, 11, 1), team_member_id=None, status="pending"
    )
    assert _call(client, "GET", "/queue?month=2026-11", ADMIN).json() == {
        "items": [{**ENTRY_JSON, "has_visa_hold": True}],
        "booked": [],
        "rates": RATES,
        "run": RUN_JSON,
    }
    service.review_queue.assert_awaited_once_with(month=date(2026, 11, 1))
    assert _call(client, "GET", "/config", ADMIN).json() == {
        "contributors": [],
        "rates": RATES,
        "can_configure": False,
    }
    assert _call(client, "GET", "/config", WRITER).json()["can_configure"] is True


def test_booked_candidate_and_historical_shapes(client, service):
    booked = {
        "ledger_id": 7,
        "entry_id": ENTRY_ID,
        "member_name": "Sample Person",
        "kind": "carousel",
        "decision": "good",
        "amount_idr": 50000,
        "ledger_status": "approved",
        "bonus_month": date(2026, 11, 1),
    }
    service.review_queue.return_value = {**service.review_queue.return_value, "booked": [booked]}
    assert _call(client, "GET", "/queue", ADMIN).json()["booked"] == [
        {**booked, "entry_id": str(ENTRY_ID), "bonus_month": "2026-11-01"}
    ]
    candidate = {
        k: ENTRY[k]
        for k in ("kind", "origin", "published_on", "title", "proof_url", "canonical_proof_url")
    } | {"origin": "wr2"}
    service.list_candidates.return_value = [candidate]
    assert _call(client, "GET", "/candidates", ADMIN).json() == {
        "items": [{**candidate, "published_on": "2026-11-02"}]
    }
    row = {
        "id": 3,
        "team_member_id": ME,
        "member_name": "Sample Person",
        "source_sheet": "Sheet",
        "source_row": 2,
        "published_on": None,
        "kind": "article",
        "title": "Old piece",
        "proof_url": None,
        "decision": None,
        "source_idr": None,
        "needs_reconciliation": True,
    }
    service.list_historical.return_value = {"items": [row], "total": 1, "months": ["2026-10"]}
    r = _call(client, "GET", "/historical?month=2026-10&q=old&limit=200&offset=5", ADMIN)
    assert r.json() == {"items": [row], "total": 1, "months": ["2026-10"]}
    service.list_historical.assert_awaited_once_with(
        month=date(2026, 10, 1), team_member_id=None, q="old", limit=200, offset=5
    )


@pytest.mark.parametrize(("created", "status"), [(True, 201), (False, 200)])
def test_single_create_is_201_and_its_replay_200(client, service, created, status):
    service.create_entry.return_value = (ENTRY, created)
    r = _call(client, "POST", "/entries", body=NEW_ENTRY)
    assert (r.status_code, r.json()) == (status, ENTRY_JSON)
    _assert_private(r)
    service.create_entry.assert_awaited_once_with(
        team_member_id=ME,
        entry={**NEW_ENTRY, "id": ENTRY_ID, "published_on": date(2026, 11, 2), "origin": None},
    )


def test_bulk_and_its_replay_answer_alike(client, service):
    body = {"entries": [{**NEW_ENTRY, "origin": "excel_bulk"}]}
    first, replay = (_call(client, "POST", "/entries/bulk", body=body) for _ in range(2))
    assert (first.status_code, replay.status_code) == (201, 201)
    assert first.json() == replay.json() == {"items": [ENTRY_JSON]}
    assert service.create_entries_bulk.await_args.kwargs["entries"][0]["origin"] == "excel_bulk"


# ─── VALIDATION AND ERRORS ───────────────────────────────────────


@pytest.mark.parametrize(("method", "path", "body"), [e for e in ENDPOINTS if e[2] is not None])
def test_unknown_fields_are_refused(client, service, method, path, body):
    r = _call(client, method, path, WRITER, {**body, "surprise": "SENT-VALUE"})
    assert (r.status_code, r.json()["code"]) == (422, "validation_error")
    assert "surprise" in r.json()["detail"]
    assert "SENT-VALUE" not in r.text
    _assert_private(r)
    assert not service.method_calls


def test_a_bad_bulk_row_is_named(client):
    body = {"entries": [NEW_ENTRY, {**NEW_ENTRY, "extra": 1}, {**NEW_ENTRY, "kind": "video"}]}
    r = _call(client, "POST", "/entries/bulk", body=body)
    assert (r.status_code, r.json()["rows"]) == (422, [1, 2])


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("POST", "/entries/bulk", {"entries": []}),
        ("POST", "/entries/bulk", {"entries": [NEW_ENTRY] * 201}),
        ("POST", f"/entries/{ENTRY_ID}/review", {**REVIEW, "amount_idr": True}),
        ("POST", f"/entries/{ENTRY_ID}/review", {**REVIEW, "amount_idr": 100_000_001}),
        ("POST", f"/entries/{ENTRY_ID}/review", {"decision": "approved"}),
        ("POST", f"/entries/{ENTRY_ID}/reopen", {}),
        ("POST", f"/entries/{ENTRY_ID}/reopen", {"version": True}),
        ("POST", f"/entries/{ENTRY_ID}/reopen", {"version": 0}),
        ("POST", f"/entries/{ENTRY_ID}/reopen", {"version": "2"}),
        ("POST", f"/entries/{ENTRY_ID}/reopen", {"version": 2, "decision": "approved"}),
        ("PUT", "/config/rates", {**RATES, "carousel_good": 0}),
        ("PUT", "/config/rates", {**RATES, "carousel_good": "50000"}),
        ("PUT", f"/config/contributors/{ME}", {"enabled": "yes"}),
        ("PUT", "/entries/not-a-uuid", UPDATE),
        ("GET", "/entries", None),
        ("GET", "/entries?month=2026-13", None),
        ("GET", "/entries?month=0000-01", None),
        ("GET", "/entries?month=20%D9%A1%D9%A2-11", None),  # Arabic-Indic digits
        ("GET", "/queue?month=20%D9%A1%D9%A2-11", None),
        ("GET", "/historical?month=20%D9%A1%D9%A2-11", None),
        ("GET", "/historical?month=2026-%EF%BC%91%EF%BC%91", None),  # full-width digits
        ("GET", "/entries?month=2026-11&status=other", None),
        ("GET", "/historical?limit=201", None),
        ("GET", "/historical?q=%00", None),
        ("GET", "/historical?offset=99999999999999999999", None),
    ],
)
def test_out_of_contract_requests_are_422(client, service, method, path, body):
    r = _call(client, method, path, WRITER, body)
    assert (r.status_code, r.json()["code"]) == (422, "validation_error")
    _assert_private(r)
    assert not service.method_calls


ERRORS = [
    (svc.EditorialValidationError("bad"), 422, "validation_error", None),
    (svc.EditorialValidationError("bad", [2]), 422, "validation_error", [2]),
    (svc.EditorialNotFoundError("bad"), 404, "not_found", None),
    *[
        (svc.EditorialConflictError(code, "bad"), 409, code, None)
        for code in (
            "duplicate_url",
            "version_conflict",
            "already_reviewed",
            "id_conflict",
            "not_contributor",
        )
    ],
    (
        svc.EditorialConflictError("batch_duplicate_url", "bad", [0, 1]),
        409,
        "batch_duplicate_url",
        [0, 1],
    ),
    (BonusPeriodLockedError("bad"), 409, "bonus_period_locked", None),
    (OffPayrollError("bad"), 409, "off_payroll", None),
    (SelfApprovalError("bad"), 403, "self_approval", None),
]


@pytest.mark.parametrize(("error", "status", "code", "rows"), ERRORS)
def test_service_errors_map_to_status_code_and_rows(client, service, error, status, code, rows):
    service.create_entries_bulk.side_effect = error
    r = _call(client, "POST", "/entries/bulk", body={"entries": [NEW_ENTRY]})
    expected = {"detail": "bad", "code": code}
    if rows is not None:
        expected["rows"] = rows
    assert (r.status_code, r.json()) == (status, expected)
    _assert_private(r)


def test_an_unavailable_database_is_still_private(client):
    def unavailable():
        raise HTTPException(status_code=503, detail="Database unavailable")

    client.app.dependency_overrides[mod._service] = unavailable
    r = _call(client, "GET", "/access")
    assert (r.status_code, r.json()) == (
        503,
        {"detail": "Database unavailable", "code": "service_unavailable"},
    )
    _assert_private(r)


def test_the_real_pool_dependency_failure_keeps_the_envelope(client):
    client.app.dependency_overrides.pop(mod._service)
    r = _call(client, "GET", "/access")
    assert r.status_code == 503
    assert r.json()["code"] == "service_unavailable"
    assert "detail" in r.json()
    _assert_private(r)


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (400, "bad_request"),
        (401, "unauthorized"),
        (403, "forbidden"),
        (404, "not_found"),
        (409, "conflict"),
        (422, "validation_error"),
        (413, "payload_too_large"),
        (415, "unsupported_media_type"),
        (429, "rate_limited"),
        (503, "service_unavailable"),
        (418, "http_error"),
    ],
)
@pytest.mark.parametrize("exception", [HTTPException, StarletteHTTPException])
def test_every_http_exception_is_normalised_keeping_status_and_headers(
    client, status, code, exception
):
    def refuse():
        raise exception(status_code=status, detail="No.", headers={"X-Probe": "kept"})

    client.app.dependency_overrides[mod._service] = refuse
    r = _call(client, "GET", "/access")
    assert (r.status_code, r.json()) == (status, {"detail": "No.", "code": code})
    assert r.headers["x-probe"] == "kept"
    _assert_private(r)


def test_a_structured_http_detail_is_not_echoed(client):
    def refuse():
        raise HTTPException(status_code=503, detail={"pool": object.__name__, "dsn": "secret"})

    client.app.dependency_overrides[mod._service] = refuse
    r = _call(client, "GET", "/access")
    assert r.json() == {"detail": "Request refused", "code": "service_unavailable"}


WRITES = [
    ("POST", "/entries", NEW_ENTRY),
    ("POST", "/entries/bulk", {"entries": [NEW_ENTRY]}),
    ("PUT", f"/entries/{ENTRY_ID}", UPDATE),
    ("DELETE", f"/entries/{ENTRY_ID}", None),
    ("POST", f"/entries/{ENTRY_ID}/review", REVIEW),
    ("POST", f"/entries/{ENTRY_ID}/reopen", REOPEN),
    ("PUT", "/config/rates", RATES),
    ("PUT", f"/config/contributors/{ME}", {"enabled": True}),
]


@pytest.mark.parametrize(("method", "path", "body"), WRITES)
def test_a_cookie_session_needs_csrf_on_every_write(client, service, method, path, body):
    client.cookies.set("nz_access_token", _token(WRITER))
    client.cookies.set("nz_csrf_token", "csrf-value")
    refused = client.request(method, BASE + path, json=body)
    assert refused.status_code == 401
    assert not service.method_calls
    allowed = client.request(method, BASE + path, json=body, headers={"X-CSRF-Token": "csrf-value"})
    assert allowed.status_code < 300


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (SelfApprovalError("bad"), 403, "self_approval"),
        (OffPayrollError("bad"), 409, "off_payroll"),
        (BonusPeriodLockedError("bad"), 409, "bonus_period_locked"),
    ],
)
def test_the_review_endpoint_maps_its_own_refusals(client, service, error, status, code):
    service.review_entry.side_effect = error
    r = _call(client, "POST", f"/entries/{ENTRY_ID}/review", ADMIN, REVIEW)
    assert (r.status_code, r.json()) == (status, {"detail": "bad", "code": code})
    _assert_private(r)


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (SelfApprovalError("bad"), 403, "self_approval"),
        (BonusPeriodLockedError("bad"), 409, "bonus_period_locked"),
        (svc.EditorialNotFoundError("bad"), 404, "not_found"),
        (svc.EditorialConflictError("version_conflict", "bad"), 409, "version_conflict"),
        (svc.EditorialConflictError("not_reviewed", "bad"), 409, "not_reviewed"),
        (svc.EditorialConflictError("not_reopenable", "bad"), 409, "not_reopenable"),
        (svc.EditorialConflictError("duplicate_url", "bad"), 409, "duplicate_url"),
    ],
)
def test_the_reopen_endpoint_maps_its_refusals(client, service, error, status, code):
    service.reopen_entry.side_effect = error
    r = _call(client, "POST", f"/entries/{ENTRY_ID}/reopen", ADMIN, REOPEN)
    assert (r.status_code, r.json()) == (status, {"detail": "bad", "code": code})
    _assert_private(r)


def test_reopen_takes_the_actor_from_the_session(client, service):
    assert _call(client, "POST", f"/entries/{ENTRY_ID}/reopen", ADMIN, REOPEN).status_code == 200
    service.reopen_entry.assert_awaited_once_with(
        entry_id=ENTRY_ID, reviewer_id=ME, reviewer_email=ADMIN[0], version=2
    )


@pytest.fixture
def real_service(client):
    """The REAL service validation, with no database behind it: these refusals come before any query."""
    pool = MagicMock()
    client.app.dependency_overrides[mod._service] = lambda: svc.HREditorialService(pool)
    yield
    pool.acquire.assert_not_called()


def _row(n, **over):
    return {
        **NEW_ENTRY,
        "id": f"11111111-1111-4111-8111-{n:012d}",
        "proof_url": f"https://example.test/piece-{n}",
        **over,
    }


@pytest.mark.usefixtures("real_service")
def test_rows_are_zero_based_indexes_into_the_submitted_entries(client):
    body = {"entries": [_row(1), _row(2, proof_url="https://example.test/piece-1")]}
    r = _call(client, "POST", "/entries/bulk", body=body)
    assert (r.status_code, r.json()["code"], r.json()["rows"]) == (
        409,
        "batch_duplicate_url",
        [0, 1],
    )
    same_id = {"entries": [_row(1), _row(2), _row(1, proof_url="https://example.test/other")]}
    r = _call(client, "POST", "/entries/bulk", body=same_id)
    assert (r.status_code, r.json()["code"], r.json()["rows"]) == (409, "id_conflict", [0, 2])
    _assert_private(r)


@pytest.mark.usefixtures("real_service")
@pytest.mark.parametrize(
    "bad",
    [{"title": "a\ud800b"}, {"proof_url": "https://example.test/\ud800"}, {"title": "a\x00b"}],
)
def test_text_postgres_cannot_store_is_a_422_naming_the_row(client, bad):
    # a lone surrogate only travels as a JSON escape: the test client cannot encode it itself
    wire = json.dumps({"entries": [_row(1), _row(2, **bad)]}).encode("ascii")
    headers = {"Authorization": f"Bearer {_token(CONTRIBUTOR)}", "Content-Type": "application/json"}
    r = client.post(BASE + "/entries/bulk", content=wire, headers=headers)
    assert (r.status_code, r.json()["code"], r.json()["rows"]) == (422, "validation_error", [1])
    _assert_private(r)


def test_an_unparsable_body_keeps_the_envelope_and_the_privacy_headers(client, service):
    """FastAPI's body parser raises the Starlette base class: still {detail, code} and no-store."""
    headers = {"Authorization": f"Bearer {_token(CONTRIBUTOR)}", "Content-Type": "application/json"}
    r = client.post(BASE + "/entries", content=b"\xff", headers=headers)
    assert (r.status_code, r.json()["code"]) == (400, "bad_request")
    _assert_private(r)
    assert not service.method_calls


class _Tx:
    async def __aenter__(self):
        return None

    async def __aexit__(self, *exc):
        return False


def _connection(**results):
    """A connection whose reads are scripted; every statement it was sent is kept in `sent`."""
    conn = MagicMock()
    conn.sent = []

    def spy(name, default):
        async def run(sql, *args):
            conn.sent.append(sql)
            return results.get(name, default)

        return run

    conn.transaction = lambda: _Tx()
    conn.execute = spy("execute", None)
    conn.fetchval = spy("fetchval", True)
    conn.fetchrow = spy("fetchrow", None)
    conn.fetch = spy("fetch", [])
    pool = MagicMock()
    holder = MagicMock()
    holder.__aenter__ = AsyncMock(return_value=conn)
    holder.__aexit__ = AsyncMock(return_value=False)
    pool.acquire.return_value = holder
    return pool, conn


def _real_service(client, pool):
    client.app.dependency_overrides[mod._service] = lambda: svc.HREditorialService(pool)


def test_a_bulk_replay_through_the_real_service_writes_nothing(client):
    stored = {
        "src": "id",
        "id": ENTRY_ID,
        "team_member_id": ME,
        "published_on": date(2026, 11, 2),
        "kind": "article",
        "title": "A piece",
        "canonical_proof_url": svc.canonicalize_proof_url("https://example.test/a"),
    }
    entry = {k: v for k, v in ENTRY.items() if k != "status"} | {"ledger_status": None}
    pool, conn = _connection(fetch=[stored], fetchrow=entry)
    _real_service(client, pool)
    r = _call(client, "POST", "/entries/bulk", body={"entries": [NEW_ENTRY]})
    assert (r.status_code, [i["id"] for i in r.json()["items"]]) == (201, [str(ENTRY_ID)])
    assert not any("INSERT" in sql for sql in conn.sent)
    _assert_private(r)


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [("PUT", f"/entries/{ENTRY_ID}", UPDATE), ("DELETE", f"/entries/{ENTRY_ID}", None)],
)
def test_a_foreign_owners_entry_is_a_404_through_the_real_service(client, method, path, body):
    foreign = {"id": ENTRY_ID, "team_member_id": OTHER, "decision": None, "version": 1}
    pool, conn = _connection(fetchrow=foreign)
    _real_service(client, pool)
    r = _call(client, method, path, body=body)
    assert (r.status_code, r.json()["code"]) == (404, "not_found")
    assert not any(sql.lstrip().startswith(("UPDATE", "DELETE")) for sql in conn.sent)
    _assert_private(r)


# ─── DISPATCH: the closed envelope boundary (§10.1, §10.5) ───────

ALL_METHODS = (
    *("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "TRACE", "CONNECT"),
    *("PURGE", "PROPFIND", "M-SEARCH", "FOO"),
)
API_ROUTES = [r for r in mod.router.routes if isinstance(r, APIRoute)]
TEMPLATES = [r.path for r in API_ROUTES]


def _concrete(template: str) -> str:
    return template.replace("{entry_id}", str(ENTRY_ID)).replace("{team_member_id}", ME)


#: One probe per template (the literal /entries/bulk is one of them: it is also a value of
#: {entry_id}), the bare prefix, the prefix with a slash, a trailing-slash variant of a real route
#: and of a parameterised one, and an unknown subpath.
PROBES = [
    *dict.fromkeys(_concrete(t) for t in TEMPLATES),
    BASE,
    f"{BASE}/",
    f"{BASE}/access/",
    f"{BASE}/entries/{ENTRY_ID}/",
    f"{BASE}/no-such-endpoint",
]


def _taken(path: str) -> list[str]:
    """Every method registered on ANY template that matches the concrete path, sorted."""
    return sorted({m for r in API_ROUTES if r.path_regex.match(path) for m in r.methods})


def _resolved(path: str, method: str) -> APIRoute:
    """The route Starlette dispatches (path, method) to: the first that matches both."""
    return next(r for r in API_ROUTES if r.path_regex.match(path) and method in r.methods)


MATRIX = [(path, m) for path in PROBES for m in ALL_METHODS]

#: A VALID call of every route, keyed (template, method): the query, the JSON body, the success
#: status and the one service method that must be awaited exactly once. The service is mocked to a
#: contract-valid result (fixture `service`).
VALID_CALLS = {
    (f"{BASE}/access", "GET"): (None, None, 200, "is_enabled_contributor"),
    (f"{BASE}/entries", "GET"): ("month=2026-11", None, 200, "list_entries"),
    (f"{BASE}/entries", "POST"): (None, NEW_ENTRY, 201, "create_entry"),
    (f"{BASE}/entries/bulk", "POST"): (None, {"entries": [NEW_ENTRY]}, 201, "create_entries_bulk"),
    (f"{BASE}/entries/{{entry_id}}", "PUT"): (None, UPDATE, 200, "update_entry"),
    (f"{BASE}/entries/{{entry_id}}", "DELETE"): (None, None, 204, "delete_entry"),
    (f"{BASE}/candidates", "GET"): (None, None, 200, "list_candidates"),
    (f"{BASE}/queue", "GET"): (None, None, 200, "review_queue"),
    (f"{BASE}/entries/{{entry_id}}/review", "POST"): (None, REVIEW, 200, "review_entry"),
    (f"{BASE}/entries/{{entry_id}}/reopen", "POST"): (None, REOPEN, 200, "reopen_entry"),
    (f"{BASE}/historical", "GET"): (None, None, 200, "list_historical"),
    (f"{BASE}/config", "GET"): (None, None, 200, "get_config"),
    (f"{BASE}/config/contributors/{{team_member_id}}", "PUT"): (
        None,
        {"enabled": True},
        200,
        "set_contributor",
    ),
    (f"{BASE}/config/rates", "PUT"): (None, RATES, 200, "set_rates"),
}
#: The one declared exception: /entries/bulk is also a value of {entry_id}.
BULK_LITERAL = f"{BASE}/entries/bulk"


def _cell(path: str, method: str) -> str:
    """Classified from the route table BEFORE any request."""
    if method in _taken(path):
        shadowed = path == BULK_LITERAL and method in ("PUT", "DELETE")
        return "dispatch_422" if shadowed else "dispatch"
    return "405" if _taken(path) else "404"


#: A HAND-WRITTEN oracle, deliberately not computed from the routes, `_taken` or `_concrete`:
#: the dispatch cells of the matrix, the class counts and the probes no template matches.
EXPECTED_DISPATCH = {
    (f"{BASE}/access", "GET"),
    (f"{BASE}/entries", "GET"),
    (f"{BASE}/entries", "POST"),
    (f"{BASE}/entries/bulk", "POST"),
    (f"{BASE}/entries/bulk", "PUT"),  # dispatch_422: bulk is also a value of {entry_id}
    (f"{BASE}/entries/bulk", "DELETE"),  # dispatch_422
    (f"{BASE}/entries/{ENTRY_ID}", "PUT"),
    (f"{BASE}/entries/{ENTRY_ID}", "DELETE"),
    (f"{BASE}/candidates", "GET"),
    (f"{BASE}/queue", "GET"),
    (f"{BASE}/entries/{ENTRY_ID}/review", "POST"),
    (f"{BASE}/entries/{ENTRY_ID}/reopen", "POST"),
    (f"{BASE}/historical", "GET"),
    (f"{BASE}/config", "GET"),
    (f"{BASE}/config/contributors/{ME}", "PUT"),
    (f"{BASE}/config/rates", "PUT"),
}
EXPECTED_CLASSES = {"dispatch": 14, "dispatch_422": 2, "405": 140, "404": 65}
EXPECTED_NO_MATCH = [
    BASE,
    f"{BASE}/",
    f"{BASE}/access/",
    f"{BASE}/entries/{ENTRY_ID}/",
    f"{BASE}/no-such-endpoint",
]


def test_the_matrix_is_the_full_product_and_each_cell_has_exactly_one_class():
    assert len(PROBES) == len(set(PROBES)) == 17
    assert len(ALL_METHODS) == len(set(ALL_METHODS)) == 13
    assert set(MATRIX) == {(p, m) for p in PROBES for m in ALL_METHODS}
    assert len(MATRIX) == len(PROBES) * len(ALL_METHODS) == 221
    dispatch = {c for c in MATRIX if _cell(*c) in ("dispatch", "dispatch_422")}
    assert dispatch == {(p, m) for p in PROBES for m in _taken(p)}
    classes = {"dispatch": 0, "dispatch_422": 0, "405": 0, "404": 0}
    for cell in MATRIX:
        classes[_cell(*cell)] += 1
    assert sum(classes.values()) == len(MATRIX) and classes["dispatch_422"] == 2
    # the hand-written oracle: it does not share `_taken` with the code under test
    assert dispatch == EXPECTED_DISPATCH
    assert classes == EXPECTED_CLASSES
    assert [p for p in PROBES if _taken(p) == []] == EXPECTED_NO_MATCH
    # every registered (template, method) has a declared valid call, and nothing else does
    assert set(VALID_CALLS) == {(r.path, m) for r in API_ROUTES for m in r.methods}
    # each dispatch cell resolves to a route that has one (the declared exception aside)
    for path, method in dispatch:
        if _cell(path, method) == "dispatch":
            assert (_resolved(path, method).path, method) in VALID_CALLS


@pytest.mark.parametrize(("path", "method"), MATRIX)
def test_every_cell_of_the_full_matrix_is_what_the_route_table_says_in_both_apps(
    any_client, service, path, method
):
    """Dispatch cells are VALID calls (status, response model, service awaited once); 405 and 404
    cells are enveloped. A WRITER session: HR admin and can_write_hr_card."""
    kind = _cell(path, method)
    headers = {"Authorization": f"Bearer {_token(WRITER)}"}
    if kind == "dispatch":
        route = _resolved(path, method)
        query, body, status, called = VALID_CALLS[(route.path, method)]
        r = any_client.request(
            method,
            path + (f"?{query}" if query else ""),
            json=body,
            headers=headers,
            follow_redirects=False,
        )
        assert r.status_code == status
        _assert_private(r)
        if route.response_model is not None:
            route.response_model.model_validate(r.json())
        else:
            assert r.content == b""
        getattr(service, called).assert_awaited_once()
        return
    # the PUT of the declared exception carries the VALID update body: only the id can fail
    body = UPDATE if (kind == "dispatch_422" and method == "PUT") else None
    r = any_client.request(method, path, json=body, headers=headers, follow_redirects=False)
    _assert_private(r)
    assert not service.method_calls
    if kind == "dispatch_422":
        assert (r.status_code, r.json()["code"]) == (422, "validation_error")
        return
    allowed = _taken(path)
    assert r.status_code == (405 if kind == "405" else 404)
    if allowed:
        assert r.headers["allow"] == ", ".join(allowed)
    if method != "HEAD":  # a HEAD response has no body
        want = (
            {"detail": "Method Not Allowed", "code": "method_not_allowed"}
            if allowed
            else {"detail": "Not found", "code": "not_found"}
        )
        assert r.json() == want


@pytest.mark.parametrize("path", ["/access", "/entries/bulk", ""])
def test_an_anonymous_options_is_the_declared_enveloped_405_in_both_apps(any_client, service, path):
    r = any_client.options(BASE + path)
    allowed = _taken(BASE + path)
    assert r.status_code == (405 if allowed else 404)
    if allowed:
        assert r.headers["allow"] == ", ".join(allowed)
    assert r.json()["code"] == ("method_not_allowed" if allowed else "not_found")
    _assert_private(r)
    assert not service.method_calls


@pytest.mark.parametrize(
    ("method", "status", "called"), [("PUT", 200, "update_entry"), ("DELETE", 204, "delete_entry")]
)
def test_a_registered_sibling_method_still_reaches_its_route(
    any_client, service, method, status, called
):
    """PUT and DELETE of /entries/bulk are PUT and DELETE of /entries/{entry_id}: a 422 on the id.
    The paired control sends the SAME method and body to /entries/{ENTRY_ID}: it succeeds and the
    service runs once, so the id is the only thing that differs and the only thing refused."""
    headers = {"Authorization": f"Bearer {_token(WRITER)}"}
    body = UPDATE if method == "PUT" else None
    r = any_client.request(method, f"{BASE}/entries/bulk", json=body, headers=headers)
    assert (r.status_code, r.json()["code"]) == (422, "validation_error")
    assert "path.entry_id" in r.json()["detail"]  # the location is the path id, not the body
    assert "body" not in r.json()["detail"]
    _assert_private(r)
    assert not service.method_calls
    ok = any_client.request(method, f"{BASE}/entries/{ENTRY_ID}", json=body, headers=headers)
    assert ok.status_code == status
    getattr(service, called).assert_awaited_once()


def test_a_request_without_a_session_gets_the_middleware_401_in_both_apps(any_client, service):
    r = any_client.get(BASE + "/access")
    assert r.status_code == 401
    assert not service.method_calls


@pytest.mark.parametrize("body", [b"{", b"[1,", b"not json"])
def test_malformed_json_is_a_400_bad_request_in_both_apps(any_client, service, body):
    headers = {"Authorization": f"Bearer {_token(CONTRIBUTOR)}", "Content-Type": "application/json"}
    r = any_client.post(BASE + "/entries", content=body, headers=headers)
    assert (r.status_code, r.json()["code"]) == (400, "bad_request")
    _assert_private(r)
    assert not service.method_calls


def test_well_formed_json_with_a_bad_field_stays_a_422(any_client, service):
    r = _call(any_client, "POST", "/entries", body={**NEW_ENTRY, "kind": "podcast"})
    assert (r.status_code, r.json()["code"]) == (422, "validation_error")


@pytest.mark.parametrize("exception", [HTTPException, StarletteHTTPException])
def test_the_boundary_merges_an_exceptions_own_vary_with_the_routers(client, exception):
    def refuse():
        raise exception(status_code=503, detail="No.", headers={"Vary": "Accept-Language, cookie"})

    client.app.dependency_overrides[mod._service] = refuse
    r = _call(client, "GET", "/access")
    assert r.headers["vary"] == "Accept-Language, cookie, Authorization"
    assert r.headers["cache-control"] == "private, no-store"


# ─── EXEMPTIONS, asserted as-is (§10.1, §10.6(c)) ────────────────
# What is NOT the router's to envelope: answered before the router sees the request (CORS, rate
# limit), an unhandled exception, non-HTTP scopes. Each is pinned so a review checks a list.


def _is_real(client) -> bool:
    return any(m.cls.__name__ == "CORSMiddleware" for m in client.app.user_middleware)


def _preflight(client, origin: str):
    return client.options(
        BASE + "/access",
        headers={"Origin": origin, "Access-Control-Request-Method": "GET"},
    )


def test_a_cors_preflight_is_answered_by_the_middleware_where_there_is_one(any_client, service):
    """Real app: CORS answers (200, no envelope, Vary: Origin). The router-only app has no CORS
    middleware, so the same request is the router's enveloped 405 with `Allow: GET`."""
    from backend.app.setup.cors_config import get_allowed_origins

    r = _preflight(any_client, get_allowed_origins()[0])
    if _is_real(any_client):
        assert r.status_code == 200
        assert "code" not in r.text
        assert "origin" in r.headers["vary"].lower()
    else:
        assert (r.status_code, r.json()["code"], r.headers["allow"]) == (
            405,
            "method_not_allowed",
            "GET",
        )
    assert not service.method_calls


def test_a_preflight_from_a_disallowed_origin_in_both_apps(any_client, service):
    """Per app, via `_is_real`. Real app: the CORS middleware's 400, no envelope. Router-only app:
    no CORS middleware, so the router's own enveloped 405 with `Allow: GET`."""
    r = _preflight(any_client, "https://not-allowed.example.invalid")
    if _is_real(any_client):
        assert r.status_code == 400
        assert "code" not in r.text
    else:
        assert (r.status_code, r.json()["code"], r.headers["allow"]) == (
            405,
            "method_not_allowed",
            "GET",
        )
        _assert_private(r)
    assert not service.method_calls


def test_a_rate_limit_refusal_in_both_apps(any_client, service, monkeypatch):
    """Per app, via `_is_real`. The decision point is `rate_limiter.is_allowed`: refuse this one
    request. Real app: the middleware's 429 with Retry-After, no envelope, no service call.
    Router-only app: no rate-limit middleware, so the forced refusal never applies and the
    request succeeds: 200 with the Access shape, `is_enabled_contributor` awaited once."""
    from backend.middleware import rate_limiter as limiter

    info = {"limit": 1, "remaining": 0, "reset": 0}
    monkeypatch.setattr(limiter.rate_limiter, "is_allowed", lambda *_a, **_k: (False, info))
    r = _call(any_client, "GET", "/access", WRITER)
    if _is_real(any_client):
        assert r.status_code == 429
        assert "code" not in r.json() and r.json()["error"] == "Rate limit exceeded"
        assert "retry-after" in r.headers
        assert not service.method_calls
    else:
        assert r.status_code == 200
        assert set(r.json()) == {"can_contribute", "can_review", "can_configure"}
        service.is_enabled_contributor.assert_awaited_once()


def test_an_unhandled_exception_is_the_generic_500_not_the_envelope(any_client, service):
    service.is_enabled_contributor.side_effect = RuntimeError("boom")
    quiet = TestClient(any_client.app, raise_server_exceptions=False)
    r = _call(quiet, "GET", "/access", CONTRIBUTOR)
    assert r.status_code == 500
    assert "code" not in r.text


def test_a_response_that_breaks_its_model_is_the_generic_500_not_the_envelope(any_client, service):
    service.is_enabled_contributor.return_value = {"not": "a bool"}
    quiet = TestClient(any_client.app, raise_server_exceptions=False)
    r = _call(quiet, "GET", "/access", CONTRIBUTOR)
    assert r.status_code == 500
    assert "code" not in r.text


@pytest.mark.parametrize("path", ["/access", "/nope"])
def test_a_websocket_is_refused_and_never_reaches_the_service(any_client, service, path):
    from starlette.websockets import WebSocketDisconnect

    headers = {"Authorization": f"Bearer {_token(WRITER)}"}
    with pytest.raises(WebSocketDisconnect):
        with any_client.websocket_connect(BASE + path, headers=headers):
            pass
    assert not service.method_calls


# ─── A 422 never quotes the submitted input (any part of it) ─────

BAD = "zq9-xkvj"  # no 3-character piece of it occurs in any message pydantic writes


def _bulk(**over):
    return {"entries": [{**NEW_ENTRY, **over}]}


QUOTING_CASES = [
    # (method, path, query, body, field location the detail must name)
    ("PUT", f"/entries/{BAD}", None, UPDATE, "path.entry_id"),
    ("POST", f"/entries/{BAD}/review", None, REVIEW, "path.entry_id"),
    ("POST", f"/entries/{BAD}/reopen", None, REOPEN, "path.entry_id"),
    ("POST", f"/entries/{ENTRY_ID}/reopen", None, {"version": BAD}, "body.version"),
    ("POST", "/entries", None, {**NEW_ENTRY, "id": BAD}, "body.id"),
    ("POST", "/entries", None, {**NEW_ENTRY, "published_on": BAD}, "body.published_on"),
    ("POST", "/entries/bulk", None, _bulk(id=BAD), "body.entries.0.id"),
    ("POST", "/entries/bulk", None, _bulk(published_on=BAD), "body.entries.0.published_on"),
    ("GET", "/entries", f"month={BAD}", None, "query.month"),
    ("GET", "/historical", f"month={BAD}", None, "query.month"),
    ("POST", f"/entries/{ENTRY_ID}/review", None, {**REVIEW, "amount_idr": BAD}, "body.amount_idr"),
    ("PUT", "/config/rates", None, {**RATES, "carousel_good": BAD}, "body.carousel_good"),
    ("POST", "/entries", None, {**NEW_ENTRY, "kind": BAD}, "body.kind"),
    ("POST", "/entries", None, {**NEW_ENTRY, "note_to_self": BAD}, "body.note_to_self"),
]


@pytest.mark.parametrize(("method", "path", "query", "body", "where"), QUOTING_CASES)
def test_a_422_never_quotes_any_part_of_the_input_in_both_apps(
    any_client, service, method, path, query, body, where
):
    """The detail names the field and says what was wrong, nothing of what was sent: no backtick
    (pydantic quotes the offending piece in backticks) and no 3-character piece of the value.
    For an extra field the NAME is the location, so its value is what must stay out."""
    url = BASE + path + (f"?{query}" if query else "")
    headers = {"Authorization": f"Bearer {_token(WRITER)}"}
    r = any_client.request(method, url, json=body, headers=headers)
    assert (r.status_code, r.json()["code"]) == (422, "validation_error")
    detail = r.json()["detail"]
    assert where in detail
    assert "`" not in detail
    tail = detail.replace(where, "")  # the location may carry the submitted key itself
    assert not any(BAD[i : i + 3] in tail for i in range(len(BAD) - 2)), detail
    _assert_private(r)
    assert not service.method_calls
