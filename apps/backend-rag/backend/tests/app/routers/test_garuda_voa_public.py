"""Tests for the GARUDA VOA public eligibility funnel (L2).

Each guard here is proven to bite: the companion PR description records, for
every test in this file, the literal red produced by breaking the guarded
line and the literal green produced by restoring it — a test that stays
green either way is worthless (contract: modus VERIFY discipline).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.routers import garuda_voa_public as router_mod
from backend.services.garuda_flow.civil_clock import garuda_today
from backend.services.garuda_flow.public_api import (
    CheckStore,
    EligibilityCheckOutcome,
    IdempotencyConflict,
    StoredCheck,
    UnconfiguredCheckStore,
)

TODAY = garuda_today()
ACCEPT_ENTRY_DATE = TODAY + timedelta(days=7)
ACCEPT_PASSPORT_EXPIRY = ACCEPT_ENTRY_DATE + timedelta(days=200)

VALID_ISSUANCE_BODY: dict[str, object] = {
    "case_type": "issuance",
    "nationality": "USA",
    "entry_date": ACCEPT_ENTRY_DATE.isoformat(),
    "passport_expiry_date": ACCEPT_PASSPORT_EXPIRY.isoformat(),
    "purpose": "tourism",
    "travellers": 1,
    "self_pay": True,
    "extension_already_used": False,
    "retention_notice_acknowledged": True,
}

VALID_IDEMPOTENCY_KEY = "test-key-0123456789abcdef"


def _app() -> FastAPI:
    app = FastAPI()
    app.include_router(router_mod.router)
    return app


def _client() -> TestClient:
    return TestClient(_app())


class _FakeStore:
    """Minimal in-memory `CheckStore` double for the tests that need one."""

    def __init__(self) -> None:
        self.checks: dict[str, StoredCheck] = {}
        self.deleted: set[str] = set()

    async def create(
        self,
        *,
        idempotency_key: str,
        canonical_request: dict[str, object],
        outcome: EligibilityCheckOutcome | Callable[[], EligibilityCheckOutcome],
    ) -> StoredCheck:
        if callable(outcome):
            outcome = outcome()
        result_id = "r" * 22
        stored = StoredCheck(
            result_id=result_id,
            outcome=outcome,
            idempotency_replayed=False,
            session_secret="s" * 43,
        )
        self.checks[result_id] = stored
        return stored

    async def get(self, *, result_id: str, session_secret: str) -> StoredCheck | None:
        stored = self.checks.get(result_id)
        if stored is None or stored.session_secret != session_secret:
            return None
        return stored

    async def delete(
        self,
        *,
        result_id: str,
        session_secret: str | None,
        idempotency_key: str,
    ) -> bool:
        self.deleted.add(result_id)
        return True


def _override_store(app: FastAPI, store: CheckStore) -> None:
    app.dependency_overrides[router_mod.get_garuda_check_store] = lambda: store


# ============================================================
# Feature flag gate
# ============================================================


def test_flag_disabled_by_default_returns_404_for_all_three_ops(monkeypatch) -> None:
    monkeypatch.delenv("GARUDA_PUBLIC_ENABLED", raising=False)
    client = _client()

    post_response = client.post(
        "/api/visa/voa/eligibility-checks",
        json=VALID_ISSUANCE_BODY,
        headers={"Idempotency-Key": VALID_IDEMPOTENCY_KEY},
    )
    get_response = client.get("/api/visa/voa/eligibility-checks/" + "r" * 22)
    delete_response = client.delete(
        "/api/visa/voa/eligibility-checks/" + "r" * 22,
        headers={"Idempotency-Key": VALID_IDEMPOTENCY_KEY},
    )

    for response in (post_response, get_response, delete_response):
        assert response.status_code == 404
        assert response.json()["code"] == "GARUDA_PUBLIC_DISABLED"


def test_flag_enabled_true_stops_the_disabled_short_circuit(monkeypatch) -> None:
    """Bite proof for the flag check itself: with the flag on and a working
    store, create no longer 404s — it reaches persistence."""
    monkeypatch.setenv("GARUDA_PUBLIC_ENABLED", "true")
    app = _app()
    _override_store(app, _FakeStore())
    response = TestClient(app).post(
        "/api/visa/voa/eligibility-checks",
        json=VALID_ISSUANCE_BODY,
        headers={"Idempotency-Key": VALID_IDEMPOTENCY_KEY},
    )
    assert response.status_code != 404


# ============================================================
# Idempotency-Key required (POST + DELETE)
# ============================================================


@pytest.mark.parametrize("method", ["post", "delete"])
def test_missing_idempotency_key_returns_400(monkeypatch, method: str) -> None:
    monkeypatch.setenv("GARUDA_PUBLIC_ENABLED", "true")
    client = _client()
    call = getattr(client, method)
    kwargs = {"json": VALID_ISSUANCE_BODY} if method == "post" else {}
    path = "/api/visa/voa/eligibility-checks" if method == "post" else (
        "/api/visa/voa/eligibility-checks/" + "r" * 22
    )
    response = call(path, **kwargs)
    assert response.status_code == 400
    assert response.json()["code"] == "IDEMPOTENCY_KEY_REQUIRED"


def test_malformed_idempotency_key_is_rejected_same_as_missing(monkeypatch) -> None:
    monkeypatch.setenv("GARUDA_PUBLIC_ENABLED", "true")
    client = _client()
    response = client.post(
        "/api/visa/voa/eligibility-checks",
        json=VALID_ISSUANCE_BODY,
        headers={"Idempotency-Key": "short"},  # below the 16-char minimum
    )
    assert response.status_code == 400
    assert response.json()["code"] == "IDEMPOTENCY_KEY_REQUIRED"


# ============================================================
# Request-shape validation (allOf issuance/extension guard)
# ============================================================


def test_extension_missing_voa_expiry_date_is_invalid_request(monkeypatch) -> None:
    monkeypatch.setenv("GARUDA_PUBLIC_ENABLED", "true")
    body = {**VALID_ISSUANCE_BODY, "case_type": "extension"}
    client = _client()
    response = client.post(
        "/api/visa/voa/eligibility-checks",
        json=body,
        headers={"Idempotency-Key": VALID_IDEMPOTENCY_KEY},
    )
    assert response.status_code == 422
    assert response.json()["code"] == "INVALID_REQUEST"


def test_issuance_with_voa_expiry_date_is_invalid_request(monkeypatch) -> None:
    monkeypatch.setenv("GARUDA_PUBLIC_ENABLED", "true")
    body = {**VALID_ISSUANCE_BODY, "voa_expiry_date": ACCEPT_ENTRY_DATE.isoformat()}
    client = _client()
    response = client.post(
        "/api/visa/voa/eligibility-checks",
        json=body,
        headers={"Idempotency-Key": VALID_IDEMPOTENCY_KEY},
    )
    assert response.status_code == 422
    assert response.json()["code"] == "INVALID_REQUEST"


def test_unknown_field_is_invalid_request(monkeypatch) -> None:
    monkeypatch.setenv("GARUDA_PUBLIC_ENABLED", "true")
    body = {**VALID_ISSUANCE_BODY, "full_name": "leaked applicant name"}
    client = _client()
    response = client.post(
        "/api/visa/voa/eligibility-checks",
        json=body,
        headers={"Idempotency-Key": VALID_IDEMPOTENCY_KEY},
    )
    assert response.status_code == 422
    assert response.json()["code"] == "INVALID_REQUEST"
    # No echo of the rejected field/value anywhere in the error body.
    assert "full_name" not in response.text
    assert "leaked applicant name" not in response.text


def test_notice_acknowledgement_required_when_false(monkeypatch) -> None:
    monkeypatch.setenv("GARUDA_PUBLIC_ENABLED", "true")
    body = {**VALID_ISSUANCE_BODY, "retention_notice_acknowledged": False}
    client = _client()
    response = client.post(
        "/api/visa/voa/eligibility-checks",
        json=body,
        headers={"Idempotency-Key": VALID_IDEMPOTENCY_KEY},
    )
    assert response.status_code == 422
    assert response.json()["code"] == "NOTICE_ACKNOWLEDGEMENT_REQUIRED"


# ============================================================
# Persistence seam — fails closed with the shipped default store
# ============================================================


def test_default_store_is_unconfigured_and_fails_closed(monkeypatch) -> None:
    monkeypatch.setenv("GARUDA_PUBLIC_ENABLED", "true")
    no_state_request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace()))
    assert isinstance(
        router_mod.get_garuda_check_store(no_state_request), UnconfiguredCheckStore
    )
    client = _client()
    response = client.post(
        "/api/visa/voa/eligibility-checks",
        json=VALID_ISSUANCE_BODY,
        headers={"Idempotency-Key": VALID_IDEMPOTENCY_KEY},
    )
    assert response.status_code == 503
    assert response.json()["code"] == "PERSISTENCE_POLICY_UNAVAILABLE"


def test_idempotency_conflict_maps_to_409(monkeypatch) -> None:
    monkeypatch.setenv("GARUDA_PUBLIC_ENABLED", "true")

    class _ConflictingStore(_FakeStore):
        async def create(self, **_kwargs):
            raise IdempotencyConflict("bound to a different payload")

    app = _app()
    _override_store(app, _ConflictingStore())
    response = TestClient(app).post(
        "/api/visa/voa/eligibility-checks",
        json=VALID_ISSUANCE_BODY,
        headers={"Idempotency-Key": VALID_IDEMPOTENCY_KEY},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "IDEMPOTENCY_CONFLICT"


# ============================================================
# Full success path (create -> get -> delete) with a working fake store
# ============================================================


def test_accept_create_then_get_then_delete_round_trip(monkeypatch) -> None:
    monkeypatch.setenv("GARUDA_PUBLIC_ENABLED", "true")
    app = _app()
    store = _FakeStore()
    _override_store(app, store)
    # The result-session bearer is Secure-by-default. Exercise the real
    # browser contract: a Secure cookie is sent back only over HTTPS.
    client = TestClient(app, base_url="https://testserver")

    create_response = client.post(
        "/api/visa/voa/eligibility-checks",
        json=VALID_ISSUANCE_BODY,
        headers={"Idempotency-Key": VALID_IDEMPOTENCY_KEY},
    )
    assert create_response.status_code == 201
    body = create_response.json()
    assert body["verdict"] == "ACCEPT"
    assert body["price_idr"] == 750_000
    assert body["reason_codes"] == []
    assert create_response.headers["Location"] == f"/visa/voa/{'r' * 22}"
    assert "garuda_result_session" in create_response.cookies

    get_response = client.get(f"/api/visa/voa/eligibility-checks/{'r' * 22}")
    assert get_response.status_code == 200
    assert get_response.json()["verdict"] == "ACCEPT"

    delete_response = client.delete(
        f"/api/visa/voa/eligibility-checks/{'r' * 22}",
        headers={"Idempotency-Key": VALID_IDEMPOTENCY_KEY},
    )
    assert delete_response.status_code == 204
    assert "r" * 22 in store.deleted


# ============================================================
# Result-session cookie Secure attribute (CodeQL py/clear-text-storage-
# sensitive-data, 2026-08-26 — `_result_session_cookie_secure`)
#
# Mirrors `test_garuda_portal_auth.py`'s three tests for the sibling
# `_account_session_cookie_secure` guard, adapted to this router's
# `garuda_result_session` cookie. The round-trip test above already
# exercises the HTTPS path (`base_url="https://testserver"`); these three
# are the guilt/innocence pair the Gear-3 gate found missing — a
# hardcoded `secure=False` at the `set_cookie` call passed all 21 tests
# that existed before this addition.
# ============================================================


def test_result_session_cookie_is_secure_on_non_production_non_localhost_host(
    monkeypatch,
) -> None:
    """A non-production environment reached over a non-loopback host (the
    staging/preview/container shape) must still get `Secure` on the
    result-session cookie. This is the exact CodeQL
    `py/clear-text-storage-sensitive-data` regression at
    `_set_result_session_cookie` — asserting `Secure` is present is what
    would have caught it."""
    monkeypatch.setenv("GARUDA_PUBLIC_ENABLED", "true")
    app = _app()
    _override_store(app, _FakeStore())
    client = TestClient(app)  # default base_url is http://testserver — non-loopback

    response = client.post(
        "/api/visa/voa/eligibility-checks",
        json=VALID_ISSUANCE_BODY,
        headers={"Idempotency-Key": VALID_IDEMPOTENCY_KEY},
    )

    assert response.status_code == 201
    set_cookie_headers = response.headers.get_list("set-cookie")
    result_cookie = next(
        h for h in set_cookie_headers if h.startswith("garuda_result_session=")
    )
    assert "Secure" in result_cookie, result_cookie


def test_result_session_cookie_ignores_spoofed_host_header(monkeypatch) -> None:
    """The Host header is client-supplied and must never drive this policy.
    Posting to a NON-loopback ASGI socket (`example.com`) with a spoofed
    `Host: localhost` header must still get `Secure` — this is the exact
    shape a MITM on a staging/preview deploy could exploit against a
    hostname-based check."""
    monkeypatch.setenv("GARUDA_PUBLIC_ENABLED", "true")
    app = _app()
    _override_store(app, _FakeStore())
    client = TestClient(app)

    response = client.post(
        "http://example.com/api/visa/voa/eligibility-checks",
        json=VALID_ISSUANCE_BODY,
        headers={
            "Idempotency-Key": VALID_IDEMPOTENCY_KEY,
            "Host": "localhost",
        },
    )

    assert response.status_code == 201
    set_cookie_headers = response.headers.get_list("set-cookie")
    result_cookie = next(
        h for h in set_cookie_headers if h.startswith("garuda_result_session=")
    )
    assert "Secure" in result_cookie, result_cookie


def test_result_session_cookie_relaxes_only_on_genuine_localhost(monkeypatch) -> None:
    """The one legitimate relaxation: a request whose ASGI socket is
    genuinely loopback (real local dev, `uvicorn --host 127.0.0.1`, no TLS)
    may skip `Secure`."""
    monkeypatch.setenv("GARUDA_PUBLIC_ENABLED", "true")
    app = _app()
    _override_store(app, _FakeStore())
    client = TestClient(app)

    response = client.post(
        "http://127.0.0.1/api/visa/voa/eligibility-checks",
        json=VALID_ISSUANCE_BODY,
        headers={"Idempotency-Key": VALID_IDEMPOTENCY_KEY},
    )

    assert response.status_code == 201
    set_cookie_headers = response.headers.get_list("set-cookie")
    result_cookie = next(
        h for h in set_cookie_headers if h.startswith("garuda_result_session=")
    )
    assert "Secure" not in result_cookie, result_cookie


def test_decline_case_never_carries_a_price_or_deadline(monkeypatch) -> None:
    monkeypatch.setenv("GARUDA_PUBLIC_ENABLED", "true")
    body = {**VALID_ISSUANCE_BODY, "nationality": "XXX"}
    app = _app()
    _override_store(app, _FakeStore())
    response = TestClient(app).post(
        "/api/visa/voa/eligibility-checks",
        json=body,
        headers={"Idempotency-Key": VALID_IDEMPOTENCY_KEY},
    )
    assert response.status_code == 201
    payload = response.json()
    assert payload["verdict"] == "DECLINE"
    assert "NATIONALITY_NOT_ELIGIBLE" in payload["reason_codes"]
    assert "price_idr" not in payload
    assert "published_filing_deadline" not in payload


@pytest.mark.parametrize("iso3", ["KOR", "JPN", "BRA", "ZAF"])
def test_voa_eligible_iso3_nationalities_beyond_top_9_return_201_accept(
    monkeypatch, iso3: str
) -> None:
    """Regression P17 / NC-09: all 97 decree-listed ISO-3 codes pass schema validation."""
    from backend.services.garuda_flow import freshness, pricing

    monkeypatch.setattr(
        pricing,
        "price_catalogue_freshness",
        lambda *, today, **_: freshness.FreshnessReport(
            source="price_catalogue",
            verdict=freshness.FreshnessVerdict.FRESH,
            stamp="2026-01-01",
            age_days=0,
            max_age_days=freshness.MAX_AGE_DAYS["price_catalogue"],
            detail="synthetic fresh",
        ),
    )
    monkeypatch.setenv("GARUDA_PUBLIC_ENABLED", "true")
    app = _app()
    _override_store(app, _FakeStore())
    response = TestClient(app).post(
        "/api/visa/voa/eligibility-checks",
        json={**VALID_ISSUANCE_BODY, "nationality": iso3},
        headers={"Idempotency-Key": f"{VALID_IDEMPOTENCY_KEY}-{iso3}"},
    )
    assert response.status_code == 201
    assert response.json()["verdict"] == "ACCEPT"


@pytest.mark.parametrize("iso3", ["NGA", "AFG", "PAK"])
def test_non_voa_iso3_nationalities_return_201_decline_never_422(
    monkeypatch, iso3: str
) -> None:
    """Regression P16 / NC-09: non-VOA countries submit real ISO-3 codes and get 201 DECLINE."""
    monkeypatch.setenv("GARUDA_PUBLIC_ENABLED", "true")
    app = _app()
    _override_store(app, _FakeStore())
    response = TestClient(app).post(
        "/api/visa/voa/eligibility-checks",
        json={**VALID_ISSUANCE_BODY, "nationality": iso3},
        headers={"Idempotency-Key": f"{VALID_IDEMPOTENCY_KEY}-{iso3}"},
    )
    assert response.status_code == 201
    payload = response.json()
    assert payload["verdict"] == "DECLINE"
    assert "NATIONALITY_NOT_ELIGIBLE" in payload["reason_codes"]


# ============================================================
# GET — non-enumerating result-not-found
# ============================================================


def test_get_malformed_result_id_returns_404_result_not_found(monkeypatch) -> None:
    monkeypatch.setenv("GARUDA_PUBLIC_ENABLED", "true")
    client = _client()
    response = client.get(
        "/api/visa/voa/eligibility-checks/short",
        cookies={"garuda_result_session": "whatever"},
    )
    assert response.status_code == 404
    assert response.json()["code"] == "RESULT_NOT_FOUND"


def test_get_missing_cookie_returns_404_result_not_found(monkeypatch) -> None:
    monkeypatch.setenv("GARUDA_PUBLIC_ENABLED", "true")
    client = _client()
    response = client.get("/api/visa/voa/eligibility-checks/" + "r" * 22)
    assert response.status_code == 404
    assert response.json()["code"] == "RESULT_NOT_FOUND"


def test_get_valid_id_wrong_session_returns_404_not_500(monkeypatch) -> None:
    monkeypatch.setenv("GARUDA_PUBLIC_ENABLED", "true")
    app = _app()
    store = _FakeStore()
    _override_store(app, store)
    client = TestClient(app)
    client.post(
        "/api/visa/voa/eligibility-checks",
        json=VALID_ISSUANCE_BODY,
        headers={"Idempotency-Key": VALID_IDEMPOTENCY_KEY},
    )
    response = client.get(
        f"/api/visa/voa/eligibility-checks/{'r' * 22}",
        cookies={"garuda_result_session": "wrong-secret"},
    )
    assert response.status_code == 404
    assert response.json()["code"] == "RESULT_NOT_FOUND"


# ============================================================
# Privacy headers on every response, success and error alike
# ============================================================


@pytest.mark.parametrize(
    ("method", "path", "kwargs"),
    [
        ("get", "/api/visa/voa/eligibility-checks/" + "r" * 22, {}),
        (
            "post",
            "/api/visa/voa/eligibility-checks",
            {"json": VALID_ISSUANCE_BODY},
        ),
    ],
)
def test_privacy_headers_present_when_flag_disabled(method, path, kwargs) -> None:
    client = _client()
    response = getattr(client, method)(path, **kwargs)
    assert response.headers["Cache-Control"] == "no-store, private"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert response.headers["X-Robots-Tag"] == "noindex, nofollow, noarchive"


def test_privacy_headers_present_on_successful_create(monkeypatch) -> None:
    monkeypatch.setenv("GARUDA_PUBLIC_ENABLED", "true")
    app = _app()
    _override_store(app, _FakeStore())
    response = TestClient(app).post(
        "/api/visa/voa/eligibility-checks",
        json=VALID_ISSUANCE_BODY,
        headers={"Idempotency-Key": VALID_IDEMPOTENCY_KEY},
    )
    assert response.status_code == 201
    assert response.headers["Cache-Control"] == "no-store, private"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert response.headers["X-Robots-Tag"] == "noindex, nofollow, noarchive"


def test_a_stale_price_catalogue_reaches_the_wire_as_503_price_unresolvable(
    monkeypatch,
) -> None:
    """The router's half of G-FRESHNESS-FAIL-CLOSED.

    The package conftest pins every truth source fresh, because a test that reads the
    real catalogue against the real clock is a clock, not a test — the real catalogue
    is stale today (owner decision 7) and four tests here went red for a reason none of
    them was about. But pinning it away everywhere would leave the router's own
    behaviour uncovered, so this test deliberately re-patches on top of the fixture and
    forces STALE with a synthetic stamp.

    What it asserts is the thing that matters on the wire: a stale catalogue does not
    quote a remembered price, does not quote zero, and does not 500. It fails closed as
    the same 503 the router already emits when a price cannot be resolved for any other
    reason — one behaviour, one code, nothing new for a client to learn.
    """
    from backend.services.garuda_flow import freshness, pricing

    def _stale(*, today: object, **_: object) -> freshness.FreshnessReport:
        return freshness.FreshnessReport(
            source="price_catalogue",
            verdict=freshness.FreshnessVerdict.STALE,
            stamp="2020-01-01",
            age_days=9_999,
            max_age_days=freshness.MAX_AGE_DAYS["price_catalogue"],
            detail="synthetic: forced stale for this test only",
        )

    monkeypatch.setattr(pricing, "price_catalogue_freshness", _stale)
    monkeypatch.setenv("GARUDA_PUBLIC_ENABLED", "true")
    app = _app()
    _override_store(app, _FakeStore())

    response = TestClient(app).post(
        "/api/visa/voa/eligibility-checks",
        json=VALID_ISSUANCE_BODY,
        headers={"Idempotency-Key": VALID_IDEMPOTENCY_KEY},
    )

    assert response.status_code == 503, (
        f"a stale price catalogue answered {response.status_code} — the funnel quoted "
        "from a source it knows it has not re-verified"
    )
    assert response.json()["code"] == "PRICE_UNRESOLVABLE"
    body = response.text
    assert "790" not in body and "850" not in body, (
        "a price leaked into a fail-closed response"
    )


def test_a_fresh_price_catalogue_reaches_the_wire_as_a_real_quote(monkeypatch) -> None:
    """The other direction of the same gate, previously uncovered in this file.

    `test_privacy_headers_present_on_successful_create` proves a 201 status but never
    inspects the body, and every other create test in this file is about a DIFFERENT
    guard (flag/idempotency/shape) tripping BEFORE pricing ever runs. Nothing here
    proved that a genuinely fresh price actually reaches the wire as a real quote — a
    fail-closed test with no matching fail-open test can pass on a funnel that never
    quotes at all, which is exactly the state this file's own history records (see the
    stale test above, and the sibling report this test was requested alongside).

    Forces FRESH explicitly via `price_catalogue_freshness` (the same seam the stale
    test above patches) rather than relying on the real catalogue/row happening to be
    fresh today: the two VOA rows carry a real `verified_on` stamp that is fresh right
    now (owner decision 7, 2026-08-25), but that stamp ages out on its own 90-day clock
    — this test must not silently start asserting nothing once it does, the same
    coupling the stale test above is careful to avoid.
    """
    from backend.services.garuda_flow import freshness, pricing

    def _fresh(*, today: object, **_: object) -> freshness.FreshnessReport:
        return freshness.FreshnessReport(
            source="price_catalogue",
            verdict=freshness.FreshnessVerdict.FRESH,
            stamp="2026-01-01",
            age_days=0,
            max_age_days=freshness.MAX_AGE_DAYS["price_catalogue"],
            detail="synthetic: forced fresh for this test only",
        )

    monkeypatch.setattr(pricing, "price_catalogue_freshness", _fresh)
    monkeypatch.setenv("GARUDA_PUBLIC_ENABLED", "true")
    app = _app()
    _override_store(app, _FakeStore())

    response = TestClient(app).post(
        "/api/visa/voa/eligibility-checks",
        json=VALID_ISSUANCE_BODY,
        headers={"Idempotency-Key": VALID_IDEMPOTENCY_KEY},
    )

    assert response.status_code == 201, (
        f"a fresh price catalogue answered {response.status_code} — the funnel "
        "refused to quote despite a genuinely fresh price"
    )
    body = response.json()
    assert body["verdict"] == "ACCEPT"
    # The real ISSUANCE catalogue amount, not a stub value — proves the router's
    # ACCEPT path actually plumbs `price_for_case`'s real result to the wire.
    assert body["price_idr"] == 750_000


# ============================================================
# Printed expiry beyond the base stay = extension already used (owner Q3)
# ============================================================


def _extension_body(stay_days: int) -> dict[str, object]:
    entry = TODAY - timedelta(days=10)
    return {
        **VALID_ISSUANCE_BODY,
        "case_type": "extension",
        "entry_date": entry.isoformat(),
        "voa_expiry_date": (entry + timedelta(days=stay_days)).isoformat(),
        "extension_already_used": False,
    }


def _post_extension(monkeypatch, stay_days: int):
    monkeypatch.setenv("GARUDA_PUBLIC_ENABLED", "true")
    app = _app()
    _override_store(app, _FakeStore())
    return TestClient(app).post(
        "/api/visa/voa/eligibility-checks",
        json=_extension_body(stay_days),
        headers={"Idempotency-Key": VALID_IDEMPOTENCY_KEY},
    )


def test_extension_with_printed_expiry_31_days_after_entry_declines_as_already_used(
    monkeypatch,
) -> None:
    response = _post_extension(monkeypatch, 31)
    assert response.status_code == 201
    payload = response.json()
    assert payload["verdict"] == "DECLINE"
    assert "EXTENSION_ALREADY_USED" in payload["reason_codes"]
    assert "price_idr" not in payload


def test_extension_with_printed_expiry_30_days_after_entry_still_accepts(monkeypatch) -> None:
    response = _post_extension(monkeypatch, 30)
    assert response.status_code == 201
    assert response.json()["verdict"] == "ACCEPT"


# ============================================================
# Replay is answered from the stored row, never re-evaluated or re-priced
# ============================================================


class _KeyedStore(_FakeStore):
    """A fake with the real store's key rule: first sight evaluates and stores,
    the same key and payload replays, the same key and another payload conflicts."""

    def __init__(self) -> None:
        super().__init__()
        self.by_key: dict[str, tuple[dict[str, object], StoredCheck]] = {}

    async def create(self, *, idempotency_key, canonical_request, outcome) -> StoredCheck:
        seen = self.by_key.get(idempotency_key)
        if seen is not None:
            payload, stored = seen
            if payload != canonical_request:
                raise IdempotencyConflict("bound to a different payload")
            return StoredCheck(
                result_id=stored.result_id,
                outcome=stored.outcome,
                idempotency_replayed=True,
                session_secret=None,
            )
        stored = await super().create(
            idempotency_key=idempotency_key,
            canonical_request=canonical_request,
            outcome=outcome,
        )
        self.by_key[idempotency_key] = (canonical_request, stored)
        return stored


def _fresh_price(monkeypatch) -> None:
    from backend.services.garuda_flow import freshness, pricing

    monkeypatch.setattr(
        pricing,
        "price_catalogue_freshness",
        lambda *, today, **_: freshness.FreshnessReport(
            source="price_catalogue",
            verdict=freshness.FreshnessVerdict.FRESH,
            stamp="2026-01-01",
            age_days=0,
            max_age_days=freshness.MAX_AGE_DAYS["price_catalogue"],
            detail="synthetic fresh",
        ),
    )


def _stale_price(monkeypatch) -> None:
    from backend.services.garuda_flow import freshness, pricing

    monkeypatch.setattr(
        pricing,
        "price_catalogue_freshness",
        lambda *, today, **_: freshness.FreshnessReport(
            source="price_catalogue",
            verdict=freshness.FreshnessVerdict.STALE,
            stamp="2026-01-01",
            age_days=freshness.MAX_AGE_DAYS["price_catalogue"] + 1,
            max_age_days=freshness.MAX_AGE_DAYS["price_catalogue"],
            detail="synthetic stale",
        ),
    )


def _post(app: FastAPI, body: dict[str, object], key: str = VALID_IDEMPOTENCY_KEY):
    return TestClient(app).post(
        "/api/visa/voa/eligibility-checks",
        json=body,
        headers={"Idempotency-Key": key},
    )


def test_replay_of_a_stored_accept_survives_the_price_going_stale(monkeypatch) -> None:
    monkeypatch.setenv("GARUDA_PUBLIC_ENABLED", "true")
    app = _app()
    _override_store(app, _KeyedStore())

    _fresh_price(monkeypatch)
    first = _post(app, VALID_ISSUANCE_BODY)
    assert first.status_code == 201
    assert first.headers["Idempotency-Replayed"] == "false"

    _stale_price(monkeypatch)
    replay = _post(app, VALID_ISSUANCE_BODY)
    assert replay.status_code == 201
    assert replay.headers["Idempotency-Replayed"] == "true"
    assert replay.json() == first.json()


def test_fresh_request_with_a_stale_price_still_answers_503(monkeypatch) -> None:
    monkeypatch.setenv("GARUDA_PUBLIC_ENABLED", "true")
    app = _app()
    store = _KeyedStore()
    _override_store(app, store)

    _stale_price(monkeypatch)
    response = _post(app, VALID_ISSUANCE_BODY)
    assert response.status_code == 503
    assert response.json()["code"] == "PRICE_UNRESOLVABLE"
    assert store.by_key == {}


def test_same_key_different_payload_conflicts_even_with_a_stale_price(monkeypatch) -> None:
    monkeypatch.setenv("GARUDA_PUBLIC_ENABLED", "true")
    app = _app()
    _override_store(app, _KeyedStore())

    _fresh_price(monkeypatch)
    assert _post(app, VALID_ISSUANCE_BODY).status_code == 201

    _stale_price(monkeypatch)
    other = _post(app, {**VALID_ISSUANCE_BODY, "nationality": "KOR"})
    assert other.status_code == 409
    assert other.json()["code"] == "IDEMPOTENCY_CONFLICT"
