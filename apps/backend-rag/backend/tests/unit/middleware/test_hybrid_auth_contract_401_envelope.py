"""`HybridAuthMiddleware`'s frozen-contract 401 envelope (GARUDA VOA W3C).

The middleware refuses an unauthenticated staff request BEFORE
`garuda_staff_router` runs, so its generic `{"detail": "Authentication
required"}` body used to reach the kita client on a path whose frozen
contract (`products/garuda-voa/contracts/openapi.yaml`) declares
`401 -> {"code": "SESSION_REQUIRED", "retryable": false, "message_key":
"garuda_voa.error.session_required"}` plus three privacy headers. The client
reads `code` for its error boundary and saw `undefined`.

These tests check how `contract_401_envelope()` maps a path to a
`(body, headers)` pair. The decision to admit a request is outside their scope.

The HEADERS are contract, not decoration: `Cache-Control: no-store, private`
is what keeps a shared cache from storing a refusal for an authenticated
surface.

TWO ANCHORS, both derived and neither hand-typed, so this file cannot drift
into agreeing with itself (the failure mode `test_garuda_voa_openapi_parity.py`
was written for): the operation templates and the privacy headers are both
read back out of the frozen YAML and compared to what the middleware ships.

GUILT + INNOCENCE on the ENTITY and never on a prefix (cicatrix #3): the
matcher is template-based, so the bare `/api/visa/voa/staff`, the
trailing-slash-only `/api/visa/voa/staff/`, the malformed
`/api/visa/voa/staff//practices` and any arbitrary descendant all fail by
SEGMENT COUNT rather than by vigilance.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from backend.middleware.hybrid_auth import (
    _GARUDA_VOA_CUSTOMER_DOCUMENTS_OPERATIONS,
    _GARUDA_VOA_STAFF_OPERATIONS,
    contract_401_envelope,
)

_CONTRACT_PATH = (
    Path(__file__).resolve().parents[6] / "products" / "garuda-voa" / "contracts" / "openapi.yaml"
)

_PRIVACY_HEADERS = {
    "Cache-Control": "no-store, private",
    "Referrer-Policy": "no-referrer",
    "X-Robots-Tag": "noindex, nofollow, noarchive",
}

_SESSION_REQUIRED = {
    "code": "SESSION_REQUIRED",
    "retryable": False,
    "message_key": "garuda_voa.error.session_required",
}

# CONCRETE paths, written the way a real request arrives (no `{param}`), one
# per frozen staff operation.
_STAFF_PATHS = [
    "/api/visa/voa/staff/practices",
    "/api/visa/voa/staff/practices/prc_abc123",
    "/api/visa/voa/staff/practices/prc_abc123/assignment",
    "/api/visa/voa/staff/practices/prc_abc123/transitions",
    "/api/visa/voa/staff/orders/ord_abc123/late-resolution",
    # Trailing-slash variants of two entries above; same assertions as every entry.
    "/api/visa/voa/staff/practices/",
    "/api/visa/voa/staff/practices/prc_abc123/transitions/",
]

_NON_STAFF_PATHS = [
    # Same product, PUBLIC lanes — they never reach the 401 branch, and their
    # contract code is not SESSION_REQUIRED on every one of them anyway
    # (receivePaymentWebhook is WEBHOOK_SIGNATURE_INVALID).
    "/api/visa/voa/orders/ord_abc123",
    "/api/visa/voa/webhooks/payment",
    "/api/visa/voa/eligibility-checks",
    # SUBSTRING-but-not-ENTITY: shares the `/api/visa/voa/staff` prefix as raw
    # text, is a different path segment.
    "/api/visa/voa/staffroom",
    "/api/visa/voa/staff-directory",
    # The BARE prefix. No frozen operation lives there, while `garuda_voa.py`'s
    # owner-archive route `/api/visa/voa/{hash}` pattern-matches it — claiming
    # it would stamp another router's refusal with this contract's code.
    "/api/visa/voa/staff",
    # Trailing slash only, and the malformed double slash: a prefix matcher
    # accepts both, a template matcher cannot (segment count).
    "/api/visa/voa/staff/",
    "/api/visa/voa/staff//practices",
    # Arbitrary descendants of the prefix that the contract never declares.
    "/api/visa/voa/staff/nope",
    "/api/visa/voa/staff/practices/prc_abc123/not-an-operation",
    "/api/visa/voa/staff/practices/prc_abc123/assignment/extra",
    # An empty path param — `{practice_id}` must be non-empty.
    "/api/visa/voa/staff/practices//assignment",
    # Unrelated surfaces keep the generic body.
    "/api/protected",
    "/health",
    "",
]


def _response_codes(doc: dict, response: dict) -> list[str]:
    """Follow local OpenAPI response components. Unresolved references fail the check."""
    seen = set()
    prefix = "#/components/responses/"
    while "$ref" in response:
        ref = response["$ref"]
        assert ref.startswith(prefix) and ref not in seen, f"Unsupported or cyclic 401 ref: {ref}"
        seen.add(ref)
        response = doc["components"]["responses"][ref.removeprefix(prefix)]
    return response.get("x-error-codes", [])


def _frozen_401_session_required_paths(prefix: str) -> set[str]:
    """Every path the frozen contract declares with a 401 SESSION_REQUIRED
    response under `prefix` — derived from the YAML, never typed here."""
    doc = yaml.safe_load(_CONTRACT_PATH.open())
    found = set()
    for path, methods in doc["paths"].items():
        if not isinstance(methods, dict) or not path.startswith(prefix):
            continue
        for op in methods.values():
            if not isinstance(op, dict):
                continue
            response = op.get("responses", {}).get("401", {})
            if "SESSION_REQUIRED" in _response_codes(doc, response):
                found.add(path)
    return found


def _frozen_staff_operation_paths() -> set[str]:
    return _frozen_401_session_required_paths("/api/visa/voa/staff/")


def test_staff_anchor_counts_referenced_responses(tmp_path: Path, monkeypatch) -> None:
    path = "/api/visa/voa/staff/synthetic"
    response = {"$ref": "#/components/responses/Shared"}
    doc = {
        "paths": {path: {"get": {"responses": {"401": response}}}},
        "components": {
            "responses": {
                "Shared": {"$ref": "#/components/responses/SignIn"},
                "SignIn": {"x-error-codes": ["SESSION_REQUIRED"]},
            }
        },
    }
    contract = tmp_path / "openapi.yaml"
    contract.write_text(yaml.safe_dump(doc), encoding="utf-8")
    monkeypatch.setitem(globals(), "_CONTRACT_PATH", contract)
    assert _frozen_staff_operation_paths() == {path}


def test_cyclic_401_reference_fails_the_anchor() -> None:
    response = {"$ref": "#/components/responses/Loop"}
    with pytest.raises(AssertionError, match="cyclic"):
        _response_codes({"components": {"responses": {"Loop": response}}}, response)


@pytest.mark.parametrize("path", _STAFF_PATHS)
def test_staff_paths_get_the_frozen_contract_envelope(path: str) -> None:
    result = contract_401_envelope(path)
    assert result is not None, f"{path} must carry the frozen contract's 401 envelope"
    body, headers = result
    assert body == _SESSION_REQUIRED
    assert headers == _PRIVACY_HEADERS


@pytest.mark.parametrize("path", _NON_STAFF_PATHS)
def test_other_paths_keep_the_generic_body(path: str) -> None:
    assert contract_401_envelope(path) is None, (
        f"{path} must fall through to the middleware's generic "
        f"{{'detail': 'Authentication required'}} body"
    )


def test_returned_envelope_is_a_copy_not_the_registry_entry() -> None:
    """A caller mutating the returned dicts must not poison every later 401."""
    first = contract_401_envelope("/api/visa/voa/staff/practices")
    assert first is not None
    first[0]["code"] = "MUTATED"
    first[1]["Cache-Control"] = "MUTATED"
    second = contract_401_envelope("/api/visa/voa/staff/practices")
    assert second == (_SESSION_REQUIRED, _PRIVACY_HEADERS)


def test_operation_templates_equal_the_frozen_contracts_staff_paths() -> None:
    """ANCHOR 1, derived: the middleware's copy of the operation templates must
    be exactly the set of staff paths the contract declares with a 401
    SESSION_REQUIRED. A new staff operation landing in the contract without
    landing here fails this, instead of silently getting the generic body."""
    frozen = _frozen_staff_operation_paths()
    assert frozen, "parsed no staff operations out of the frozen contract — fixture is broken"
    assert set(_GARUDA_VOA_STAFF_OPERATIONS) == frozen, (
        f"middleware templates {sorted(_GARUDA_VOA_STAFF_OPERATIONS)} != frozen contract "
        f"{sorted(frozen)}"
    )


# L1999 (2026-09-24): the same defect #6235 cured for `/staff/**` was still
# live on the CUSTOMER documents lane — `uploadIntakeDocument` (POST) and
# `listIntakeDocuments` (GET) share one path template, both declaring
# 401 SESSION_REQUIRED.
_DOCUMENTS_PATHS = [
    "/api/visa/voa/eligibility-checks/res_abc123/documents",
    "/api/visa/voa/eligibility-checks/res_abc123/documents/",
]

_NON_DOCUMENTS_PATHS = [
    # The bare result route — a different operation, different error code.
    "/api/visa/voa/eligibility-checks/res_abc123",
    # An empty path param.
    "/api/visa/voa/eligibility-checks//documents",
    # A descendant the contract never declares.
    "/api/visa/voa/eligibility-checks/res_abc123/documents/doc_1",
]


@pytest.mark.parametrize("path", _DOCUMENTS_PATHS)
def test_documents_paths_get_the_frozen_contract_envelope(path: str) -> None:
    result = contract_401_envelope(path)
    assert result is not None, f"{path} must carry the frozen contract's 401 envelope"
    body, headers = result
    assert body == _SESSION_REQUIRED
    assert headers == _PRIVACY_HEADERS


@pytest.mark.parametrize("path", _NON_DOCUMENTS_PATHS)
def test_non_documents_paths_keep_the_generic_body(path: str) -> None:
    assert contract_401_envelope(path) is None, (
        f"{path} must fall through to the middleware's generic "
        f"{{'detail': 'Authentication required'}} body"
    )


def test_operation_templates_equal_the_frozen_contracts_documents_paths() -> None:
    """Same anchor discipline as the staff operations above, scoped to the
    customer documents lane."""
    frozen = _frozen_401_session_required_paths("/api/visa/voa/eligibility-checks/")
    assert frozen, "parsed no documents operations out of the frozen contract — fixture is broken"
    assert set(_GARUDA_VOA_CUSTOMER_DOCUMENTS_OPERATIONS) == frozen, (
        f"middleware templates {sorted(_GARUDA_VOA_CUSTOMER_DOCUMENTS_OPERATIONS)} != frozen "
        f"contract {sorted(frozen)}"
    )


def test_privacy_headers_equal_the_frozen_contracts_anchor() -> None:
    """ANCHOR 2, derived: the three headers must be the `const` values the
    contract's `x-public-privacy-response-headers` anchor declares — read out
    of the YAML, not compared against another Python copy of themselves."""
    doc = yaml.safe_load(_CONTRACT_PATH.open())
    anchor = doc["x-public-privacy-response-headers"]
    frozen = {name: spec["schema"]["const"] for name, spec in anchor.items()}
    result = contract_401_envelope("/api/visa/voa/staff/practices")
    assert result is not None
    assert result[1] == frozen, f"middleware serves {result[1]}, contract declares {frozen}"


def test_envelope_matches_the_frozen_error_catalog() -> None:
    """Compare the body with the staff router's SESSION_REQUIRED entry.
    Imported inside the test rather than at module scope on purpose — the
    middleware must not import a router."""
    from backend.app.routers.garuda_staff_router import _ERROR_CATALOG

    status_code, retryable, message_key = _ERROR_CATALOG["SESSION_REQUIRED"]
    assert status_code == 401
    result = contract_401_envelope("/api/visa/voa/staff/practices")
    assert result is not None
    assert result[0] == {
        "code": "SESSION_REQUIRED",
        "retryable": retryable,
        "message_key": message_key,
    }


def test_privacy_headers_match_the_staff_router_they_stand_in_for() -> None:
    """Asserts after == before + middleware as Counters of (lower-cased name, value) pairs."""
    from collections import Counter

    from fastapi import Response

    from backend.app.routers.garuda_staff_router import _privacy_headers

    def pairs(raw: list[tuple[bytes, bytes]]) -> Counter[tuple[str, str]]:
        return Counter(
            (name.decode("latin-1").lower(), value.decode("latin-1")) for name, value in raw
        )

    probe = Response()
    before = pairs(list(probe.headers.raw))
    _privacy_headers(probe)
    after = pairs(list(probe.headers.raw))
    result = contract_401_envelope("/api/visa/voa/staff/practices")
    assert result is not None
    middleware = Counter((name.lower(), value) for name, value in result[1].items())
    expected = before + middleware
    assert after == expected, (
        f"after _privacy_headers: {sorted(after.items())} != before + middleware "
        f"{sorted(expected.items())} — only after: {sorted((after - expected).items())}, "
        f"only expected: {sorted((expected - after).items())}"
    )


@pytest.mark.parametrize(
    ("method", "path", "router_module"),
    [
        ("GET", "/api/visa/voa/staff/practices/", "garuda_staff_router"),
        ("POST", "/api/visa/voa/staff/practices/prc_abc123/transitions/", "garuda_staff_router"),
        (
            "POST",
            "/api/visa/voa/staff/orders/ord_abc123/late-resolution/",
            "garuda_orders_router",
        ),
    ],
)
def test_a_trailing_slash_answers_307_to_the_slash_less_path_with_the_same_envelope(
    method: str, path: str, router_module: str
) -> None:
    """Asserts the app built here answers 307 with Location == "http://testserver" + the slash-less
    path, and that both paths carry the same contract envelope. Nothing else."""
    import importlib

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    router = importlib.import_module(f"backend.app.routers.{router_module}").router

    app = FastAPI()
    app.include_router(router)
    response = TestClient(app).request(method, path, follow_redirects=False)
    assert response.status_code == 307, f"{method} {path} -> {response.status_code}"
    assert response.headers["location"] == f"http://testserver{path.rstrip('/')}"
    assert contract_401_envelope(path) == contract_401_envelope(path.rstrip("/"))
