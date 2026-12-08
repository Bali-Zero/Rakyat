"""Unit tests for the Pro→Fly CRM delivery module (backend.services.intake.crm_push).

NO database, NO network: HTTP is faked via httpx.MockTransport injected into
the module's persistent client. Asserts the request matches the REAL Fly
endpoint contract (path /api/crm/clients/{id}/documents/upload + the
DocumentUploadBase64 field names) and the response parsing
({"success", "document_id", "file_url"}).
"""

from __future__ import annotations

import base64
import json
from collections.abc import AsyncIterator, Callable
from pathlib import Path

import httpx
import pytest
import pytest_asyncio

from backend.services.intake import crm_push

pytestmark = pytest.mark.asyncio

CLIENT_ID = 77
BLOB_BYTES = b"%PDF-1.4 fake intake blob bytes"
DRIVE_FILE_ID = "1AbC2dEfG3hIjK4LmNoP"
DRIVE_URL = f"https://drive.google.com/file/d/{DRIVE_FILE_ID}/view?usp=drivesdk"


@pytest.fixture
def blob(tmp_path: Path) -> Path:
    p = tmp_path / "passport-scan.pdf"
    p.write_bytes(BLOB_BYTES)
    return p


@pytest_asyncio.fixture
async def mock_client() -> AsyncIterator[Callable[..., list[httpx.Request]]]:
    """Install a MockTransport-backed client into the module; restore after.

    Usage: ``requests = mock_client(handler)`` — returns the (live) list of
    captured requests; the handler decides each response.
    """
    captured: list[httpx.Request] = []
    saved = crm_push._client

    def install(handler: Callable[[httpx.Request], httpx.Response]) -> list[httpx.Request]:
        def _wrapped(request: httpx.Request) -> httpx.Response:
            captured.append(request)
            return handler(request)

        crm_push._client = httpx.AsyncClient(transport=httpx.MockTransport(_wrapped))
        return captured

    yield install

    if crm_push._client is not None and not crm_push._client.is_closed:
        await crm_push._client.aclose()
    crm_push._client = saved


def _push_kwargs(blob: Path, **overrides: object) -> dict:
    kwargs: dict = {
        "bearer_token": "jwt-token-abc",
        "client_id": CLIENT_ID,
        "file_name": "passport-scan.pdf",
        "document_type": "passport",
        "blob_path": str(blob),
        "practice_uuid": "11111111-2222-4333-8444-555555555555",
        "document_category": "immigration",
        "mime_type": "application/pdf",
        "notes": "intake:wa-123",
        "base_url": "http://fly.test",
        # F5 (rounds 4-5): EVERY upload — bearer included — must phone-resolve
        # the Fly id first; the defaults carry what resolution needs.
        "sender_phone": "+62 840-0022-0000",
        "crm_write_key": "service-key-abc",
    }
    kwargs.update(overrides)
    return kwargs


FLY_CLIENT_ID = 4321


def _serve_upsert(handler):
    """Wrap a handler so the mandatory phone-first resolution succeeds
    unambiguously; the wrapped handler then sees only the UPLOAD requests."""

    def _wrapped(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/upsert-by-phone"):
            return httpx.Response(
                200,
                json={"client_id": FLY_CLIENT_ID, "was_created": False, "matched_count": 1},
            )
        return handler(request)

    return _wrapped


# --------------------------------------------------------------------------- #
async def test_success_parses_doc_id_file_url_and_drive_file_id(mock_client, blob):
    """200 → ok=True, document_id/file_url parsed, Drive file id extracted."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "success": True,
                "document_id": 321,
                "file_url": DRIVE_URL,
                "ocr_triggered": True,
                "company_document_id": None,
            },
        )

    requests = mock_client(_serve_upsert(handler))
    result = await crm_push.push_committed_document(**_push_kwargs(blob))

    assert result.ok is True
    assert result.status == "pushed"
    assert result.fly_doc_id == 321
    assert result.file_url == DRIVE_URL
    assert result.file_id == DRIVE_FILE_ID

    # Phone-resolution first, then ONE upload at the RESOLVED Fly id (never the
    # local pk — F5 applies to the bearer path too), with the reviewer JWT.
    assert len(requests) == 2
    assert requests[0].url.path == "/api/crm/clients/upsert-by-phone"
    req = requests[1]
    assert req.url.path == f"/api/crm/clients/{FLY_CLIENT_ID}/documents/upload"
    assert req.headers["authorization"] == "Bearer jwt-token-abc"

    # Body matches DocumentUploadBase64 field names exactly.
    body = json.loads(req.content)
    assert base64.b64decode(body["file"]) == BLOB_BYTES
    assert body["file_name"] == "passport-scan.pdf"
    assert body["document_type"] == "passport"
    assert body["document_category"] == "immigration"
    assert body["mime_type"] == "application/pdf"
    assert body["notes"] == "intake:wa-123"
    assert body["practice_id"] == "11111111-2222-4333-8444-555555555555"
    # Fields the endpoint does NOT accept must not be sent.
    assert "extracted_fields" not in body
    # None optionals are dropped, not sent as null.
    assert "expiry_date" not in body
    assert "family_member_id" not in body


async def test_service_key_uses_internal_upload_endpoint(mock_client, blob):
    """Service-key path: the Fly id is phone-resolved FIRST, then the internal
    upload endpoint is addressed with THAT id (never the local pk — F5)."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/upsert-by-phone"):
            return httpx.Response(
                200, json={"client_id": 4321, "was_created": False, "matched_count": 1}
            )
        return httpx.Response(
            200,
            json={"success": True, "document_id": 322, "file_url": DRIVE_URL},
        )

    requests = mock_client(handler)
    result = await crm_push.push_committed_document(
        **_push_kwargs(
            blob,
            bearer_token=None,
            crm_write_key="service-key-abc",
            sender_phone="+62 840-0022-0000",
        )
    )

    assert result.ok is True
    assert result.status == "pushed"
    assert len(requests) == 2
    assert requests[0].url.path == "/api/crm/clients/upsert-by-phone"
    req = requests[1]
    assert req.url.path == "/api/crm/internal/clients/4321/documents/upload"
    assert req.headers["x-crm-write-key"] == "service-key-abc"
    assert "authorization" not in req.headers


async def test_403_denied_rbac_no_retry(mock_client, blob):
    requests = mock_client(_serve_upsert(lambda r: httpx.Response(403, json={"detail": "nope"})))
    result = await crm_push.push_committed_document(**_push_kwargs(blob))

    assert result.ok is False
    assert result.status == "denied_rbac"
    assert "403" in (result.detail or "")
    assert len(requests) == 2  # upsert + ONE upload, no retry on auth failures


async def test_401_denied_rbac_no_retry(mock_client, blob):
    requests = mock_client(_serve_upsert(lambda r: httpx.Response(401, json={"detail": "expired"})))
    result = await crm_push.push_committed_document(**_push_kwargs(blob))

    assert result.ok is False
    assert result.status == "denied_rbac"
    assert len(requests) == 2


async def test_other_4xx_rejected_no_retry(mock_client, blob):
    requests = mock_client(
        _serve_upsert(lambda r: httpx.Response(400, json={"detail": "Invalid base64"}))
    )
    result = await crm_push.push_committed_document(**_push_kwargs(blob))

    assert result.ok is False
    assert result.status == "rejected"
    assert len(requests) == 2


async def test_500_then_200_retried_ok(mock_client, blob):
    responses = iter(
        [
            httpx.Response(500, text="upstream burp"),
            httpx.Response(200, json={"success": True, "document_id": 9, "file_url": DRIVE_URL}),
        ]
    )
    requests = mock_client(_serve_upsert(lambda r: next(responses)))
    result = await crm_push.push_committed_document(**_push_kwargs(blob))

    assert result.ok is True
    assert result.status == "pushed"
    assert result.fly_doc_id == 9
    assert len(requests) == 3  # upsert + failed upload + retried upload


async def test_500_twice_server_error(mock_client, blob):
    requests = mock_client(_serve_upsert(lambda r: httpx.Response(500, text="dead")))
    result = await crm_push.push_committed_document(**_push_kwargs(blob))

    assert result.ok is False
    assert result.status == "server_error"
    assert len(requests) == 3


async def test_connect_error_twice_unreachable(mock_client, blob):
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    requests = mock_client(_serve_upsert(handler))
    result = await crm_push.push_committed_document(**_push_kwargs(blob))

    assert result.ok is False
    assert result.status == "unreachable"
    assert "ConnectError" in (result.detail or "")
    assert len(requests) == 3  # upsert + initial upload + ONE retry


async def test_oversize_blob_too_large_without_http_call(mock_client, blob, monkeypatch):
    monkeypatch.setenv("INTAKE_CRM_PUSH_MAX_MB", "0.00001")  # ~10 bytes
    requests = mock_client(lambda r: httpx.Response(200, json={"success": True}))
    result = await crm_push.push_committed_document(**_push_kwargs(blob))

    assert result.ok is False
    assert result.status == "too_large"
    assert requests == []  # size guard fires BEFORE any HTTP


async def test_missing_blob_no_http_call(mock_client, tmp_path):
    requests = mock_client(lambda r: httpx.Response(200, json={"success": True}))
    result = await crm_push.push_committed_document(**_push_kwargs(tmp_path / "ghost.pdf"))

    assert result.ok is False
    assert result.status == "missing_blob"
    assert requests == []


async def test_no_token_no_http_call(mock_client, blob):
    requests = mock_client(lambda r: httpx.Response(200, json={"success": True}))
    result = await crm_push.push_committed_document(
        **_push_kwargs(blob, bearer_token=None, crm_write_key=None)
    )

    assert result.ok is False
    assert result.status == "no_token"
    assert requests == []


def test_push_enabled_default_and_kill_switch(monkeypatch):
    monkeypatch.delenv("INTAKE_CRM_PUSH_ENABLED", raising=False)
    assert crm_push.push_enabled() is True
    monkeypatch.setenv("INTAKE_CRM_PUSH_ENABLED", "0")
    assert crm_push.push_enabled() is False
    monkeypatch.setenv("INTAKE_CRM_PUSH_ENABLED", "false")
    assert crm_push.push_enabled() is False
    monkeypatch.setenv("INTAKE_CRM_PUSH_ENABLED", "1")
    assert crm_push.push_enabled() is True


def test_parse_drive_file_id():
    assert crm_push._parse_drive_file_id(DRIVE_URL) == DRIVE_FILE_ID
    assert crm_push._parse_drive_file_id(None) is None
    assert crm_push._parse_drive_file_id("https://example.com/no-drive") is None


# --------------------------------------------------------------------------- #
# Cross-DB identity bridge (F5, phone-FIRST, rounds 4-5): the local pk is NEVER #
# a valid Fly address — the same number can name a DIFFERENT person there. BOTH #
# auth modes resolve the Fly id by phone BEFORE any upload and fail CLOSED when #
# they cannot (no phone / no key / upsert failure / SHARED phone — F7).         #
# --------------------------------------------------------------------------- #


async def test_phone_first_resolution_never_addresses_local_pk(mock_client, blob):
    """GUILT (F5): the upload must NEVER be addressed with the LOCAL pk — even
    when a row with that number would exist on Fly (it could be a different
    person). Order: upsert-by-phone FIRST, then upload at the RETURNED id."""

    local_pk = 87262

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        assert f"/clients/{local_pk}/" not in path, "local pk must never reach Fly"
        if path.endswith("/upsert-by-phone"):
            return httpx.Response(
                200, json={"client_id": FLY_CLIENT_ID, "was_created": True, "matched_count": 0}
            )
        return httpx.Response(200, json={"success": True, "document_id": 55, "file_url": DRIVE_URL})

    requests = mock_client(handler)
    result = await crm_push.push_committed_document(
        **_push_kwargs(
            blob,
            bearer_token=None,
            crm_write_key="service-key-abc",
            client_id=local_pk,
            sender_phone="+62 840-0022-0000",
            client_full_name="Jane Doe",
        )
    )

    assert result.ok is True
    assert result.status == "pushed"
    assert result.fly_doc_id == 55
    paths = [r.url.path for r in requests]
    assert paths == [
        "/api/crm/clients/upsert-by-phone",
        f"/api/crm/internal/clients/{FLY_CLIENT_ID}/documents/upload",
    ]
    # the upsert body carries ONLY derived contact fields (Law 2), digits-only phone
    upsert_body = json.loads(requests[0].content)
    assert upsert_body["phone_normalized"] == "6284000220000"
    assert upsert_body["full_name"] == "Jane Doe"
    assert upsert_body["create_if_missing"] is True
    assert "file" not in upsert_body  # never the document blob


async def test_service_key_without_phone_fails_closed(mock_client, blob):
    """INNOCENCE→fail-closed: with no phone there is nothing to resolve the Fly
    identity with — NO HTTP call at all, verdict says identity_unresolved (the
    document stays committed locally; delivery is honestly not claimed)."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no HTTP call may be made without a resolved identity")

    requests = mock_client(handler)
    result = await crm_push.push_committed_document(
        **_push_kwargs(blob, bearer_token=None, crm_write_key="service-key-abc", sender_phone=None)
    )
    assert result.ok is False
    assert result.status == "identity_unresolved"
    assert len(requests) == 0


async def test_service_key_upsert_failure_fails_closed(mock_client, blob):
    """GUILT (F5): if the phone-upsert cannot resolve a Fly id, the upload is
    NOT attempted with the local pk — fail closed."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/upsert-by-phone"):
            return httpx.Response(422, json={"detail": "boom"})
        raise AssertionError("upload must not run without a resolved Fly id")

    requests = mock_client(handler)
    result = await crm_push.push_committed_document(
        **_push_kwargs(
            blob,
            bearer_token=None,
            crm_write_key="service-key-abc",
            sender_phone="+62 840-0022-0000",
        )
    )
    assert result.ok is False
    assert result.status == "identity_unresolved"
    assert [r.url.path for r in requests] == ["/api/crm/clients/upsert-by-phone"]


async def test_bearer_path_also_resolves_fly_id_first(mock_client, blob):
    """Round-5 F5: the reviewer-JWT path passes a LOCAL plan.client_id too — it
    must resolve the Fly id first exactly like the service-key path, and a 404
    on the RESOLVED id is a clean rejected (never a local-pk upload)."""

    def handler(request: httpx.Request) -> httpx.Response:
        assert f"/clients/{CLIENT_ID}/" not in request.url.path
        return httpx.Response(404, json={"detail": "Client not found"})

    requests = mock_client(_serve_upsert(handler))
    result = await crm_push.push_committed_document(**_push_kwargs(blob))  # bearer default
    assert result.ok is False
    assert result.status == "rejected"
    assert [r.url.path for r in requests] == [
        "/api/crm/clients/upsert-by-phone",
        f"/api/crm/clients/{FLY_CLIENT_ID}/documents/upload",
    ]


async def test_bearer_without_phone_fails_closed(mock_client, blob):
    """Round-5 F5 guilt: bearer + no sender phone → identity_unresolved with
    ZERO HTTP calls — the local pk must never be a fallback address."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no HTTP call may be made without a resolved identity")

    requests = mock_client(handler)
    result = await crm_push.push_committed_document(**_push_kwargs(blob, sender_phone=None))
    assert result.ok is False
    assert result.status == "identity_unresolved"
    assert len(requests) == 0


async def test_shared_phone_ambiguity_fails_closed(mock_client, blob):
    """Round-5 F7 guilt: upsert-by-phone returning matched_count > 1 (shared
    phone — spouse/agent/office line) must NOT deliver: the endpoint picked one
    row arbitrarily and that is exactly the wrong-client vector."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/upsert-by-phone"):
            return httpx.Response(
                200, json={"client_id": 777, "was_created": False, "matched_count": 3}
            )
        raise AssertionError("upload must not run on an ambiguous identity")

    requests = mock_client(handler)
    result = await crm_push.push_committed_document(**_push_kwargs(blob, bearer_token=None))
    assert result.ok is False
    assert result.status == "identity_unresolved"
    assert [r.url.path for r in requests] == ["/api/crm/clients/upsert-by-phone"]


async def test_archived_fly_match_fails_closed(mock_client, blob):
    """Round-8 F11 archive gap guilt: the sole Fly match is an ARCHIVED row
    (restore disabled by the resolution body) — an archived card cannot prove
    the selected identity, so delivery must fail closed with no upload."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/upsert-by-phone"):
            body = json.loads(request.content)
            assert body["restore_if_archived"] is False  # never resurrect during resolution
            assert body["reject_ambiguous"] is True
            return httpx.Response(
                200,
                json={
                    "client_id": 555,
                    "was_created": False,
                    "matched_count": 1,
                    "was_archived": True,
                },
            )
        raise AssertionError("upload must not run on an archived identity")

    requests = mock_client(handler)
    result = await crm_push.push_committed_document(**_push_kwargs(blob, bearer_token=None))
    assert result.ok is False
    assert result.status == "identity_unresolved"
    assert [r.url.path for r in requests] == ["/api/crm/clients/upsert-by-phone"]


async def test_upload_carries_expected_phone_core_ownership_token(mock_client, blob):
    """Round-12 F12 gap 3: the resolve and the upload are separate requests —
    the upload body must carry the resolved phone core so the Fly endpoint can
    re-prove ownership atomically with its documents INSERT."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"success": True, "document_id": 1, "file_url": None},
        )

    requests = mock_client(_serve_upsert(handler))
    await crm_push.push_committed_document(**_push_kwargs(blob))

    body = json.loads(requests[1].content)
    # "+62 840-0022-0000" → digits 6284000220000 → core (62 stripped)
    assert body["expected_phone_core"] == "84000220000"


async def test_local_numeric_practice_cannot_cross_database_boundary(mock_client, blob):
    requests = mock_client(_serve_upsert(lambda r: httpx.Response(200, json={})))
    result = await crm_push.push_committed_document(
        **_push_kwargs(blob, practice_uuid=None, practice_id=12)
    )
    assert result.status == "practice_identity_unresolved"
    assert requests == []


async def test_no_practice_upload_omits_the_practice_key(mock_client, blob):
    requests = mock_client(
        _serve_upsert(lambda r: httpx.Response(200, json={"success": True, "document_id": 1}))
    )
    result = await crm_push.push_committed_document(**_push_kwargs(blob, practice_uuid=None))
    assert result.ok is True
    assert "practice_id" not in json.loads(requests[-1].content)


async def test_invalid_practice_uuid_fails_before_network(mock_client, blob):
    requests = mock_client(_serve_upsert(lambda r: httpx.Response(200, json={})))
    result = await crm_push.push_committed_document(
        **_push_kwargs(blob, practice_uuid="invalid-uuid")
    )
    assert result.status == "practice_identity_unresolved"
    assert requests == []


async def test_remote_practice_identity_refusal_is_preserved_without_retry(mock_client, blob):
    requests = mock_client(
        _serve_upsert(
            lambda r: httpx.Response(409, json={"detail": "practice_identity_unresolved"})
        )
    )
    result = await crm_push.push_committed_document(**_push_kwargs(blob))
    assert result.status == "practice_identity_unresolved"
    assert len(requests) == 2


async def test_uuid_upload_fails_closed_on_old_integer_server(mock_client, blob):
    from pydantic import BaseModel, ValidationError

    class LegacyUpload(BaseModel):
        practice_id: int | None = None

    uploads = []

    def old_upload(request):
        try:
            LegacyUpload.model_validate_json(request.content)
        except ValidationError:
            return httpx.Response(422, json={"detail": "invalid practice_id"})
        uploads.append(request)
        return httpx.Response(200, json={"success": True, "document_id": 1})

    requests = mock_client(_serve_upsert(old_upload))
    result = await crm_push.push_committed_document(**_push_kwargs(blob))
    assert result.status == "rejected"
    assert len(requests) == 2
    assert uploads == []


async def test_confirmed_kitas_holder_upload_uses_canonical_id_without_lead_upsert(
    mock_client, blob
):
    """The existing phone-owner guard remains on the upload for the matched Kita identity."""
    seen = []

    def handler(request):
        seen.append(request.url.path)
        assert json.loads(request.content)["expected_phone_core"]
        return httpx.Response(
            200, json={"success": True, "document_id": 123, "file_url": DRIVE_URL}
        )

    mock_client(handler)
    result = await crm_push.push_committed_document(
        **_push_kwargs(blob, bearer_token=None, confirmed_kita_client_id=723, document_type="kitas")
    )
    assert result.ok
    assert seen == ["/api/crm/internal/clients/723/documents/upload"]


ATTEST_KEY = "ik:" + "ab" * 8


def _expected_attestation(kind, scope, key=ATTEST_KEY, write_key="zz-test-write-key"):
    import hashlib
    import hmac

    return hmac.new(
        write_key.encode(), f"{kind}:{scope}:{key}".encode(), hashlib.sha256
    ).hexdigest()


async def test_bearer_push_with_ik_key_sends_attestation(mock_client, blob):
    requests = mock_client(
        _serve_upsert(lambda r: httpx.Response(200, json={"success": True, "document_id": 9}))
    )
    result = await crm_push.push_committed_document(
        **_push_kwargs(blob, crm_write_key="zz-test-write-key", intake_idempotency_key=ATTEST_KEY)
    )
    assert result.ok is True
    assert requests[1].headers["x-intake-attestation"] == _expected_attestation(
        "client", FLY_CLIENT_ID
    )


async def test_bearer_push_with_ik_key_and_no_write_key_fails_closed(
    mock_client, blob, monkeypatch
):
    for name in ("INTAKE_CRM_PUSH_WRITE_KEY", "WA_MIRROR_CRM_WRITE_KEY"):
        monkeypatch.delenv(name, raising=False)
    requests = mock_client(_serve_upsert(lambda r: httpx.Response(200, json={"success": True})))
    result = await crm_push.push_committed_document(
        **_push_kwargs(blob, crm_write_key=None, intake_idempotency_key=ATTEST_KEY)
    )
    assert result.ok is False
    assert result.status == "attestation_unavailable"
    assert requests == []


async def test_bearer_push_without_ik_key_sends_no_attestation(mock_client, blob):
    requests = mock_client(
        _serve_upsert(lambda r: httpx.Response(200, json={"success": True, "document_id": 9}))
    )
    result = await crm_push.push_committed_document(
        **_push_kwargs(blob, intake_idempotency_key="case-delivery:1:0:slot:abc")
    )
    assert result.ok is True
    assert "x-intake-attestation" not in requests[1].headers


async def test_company_bearer_push_attests_over_the_company_uuid(mock_client, blob, monkeypatch):
    for name in ("INTAKE_CRM_PUSH_WRITE_KEY", "WA_MIRROR_CRM_WRITE_KEY"):
        monkeypatch.delenv(name, raising=False)
    uuid = "11111111-2222-4333-8444-555555555555"
    requests = mock_client(lambda r: httpx.Response(200, json={"success": True, "document_id": 9}))
    kwargs = {
        "bearer_token": "jwt-token-abc",
        "crm_write_key": "zz-test-write-key",
        "company_uuid": uuid,
        "file_name": "deed.pdf",
        "document_type": "deed",
        "blob_path": str(blob),
        "base_url": "http://fly.test",
        "intake_idempotency_key": ATTEST_KEY,
    }
    result = await crm_push.push_committed_company_document(**kwargs)
    assert result.ok is True
    assert requests[0].headers["x-intake-attestation"] == _expected_attestation("company", uuid)
    requests.clear()
    result = await crm_push.push_committed_company_document(**{**kwargs, "crm_write_key": None})
    assert result.status == "attestation_unavailable"
    assert requests == []


_ENV_KEY = "zz-env-write-key"
_COMPANY_UUID = "11111111-2222-4333-8444-555555555555"


def _clear_write_key_env(monkeypatch):
    for name in ("INTAKE_CRM_PUSH_WRITE_KEY", "WA_MIRROR_CRM_WRITE_KEY"):
        monkeypatch.delenv(name, raising=False)


def _company_kwargs(blob: Path, **overrides: object) -> dict:
    kwargs: dict = {
        "bearer_token": "jwt-token-abc",
        "company_uuid": _COMPANY_UUID,
        "file_name": "deed.pdf",
        "document_type": "deed",
        "blob_path": str(blob),
        "base_url": "http://fly.test",
        "intake_idempotency_key": ATTEST_KEY,
    }
    kwargs.update(overrides)
    return kwargs


async def test_client_bearer_push_falls_back_to_the_env_write_key(mock_client, blob, monkeypatch):
    _clear_write_key_env(monkeypatch)
    monkeypatch.setenv("INTAKE_CRM_PUSH_WRITE_KEY", _ENV_KEY)
    requests = mock_client(
        _serve_upsert(lambda r: httpx.Response(200, json={"success": True, "document_id": 9}))
    )
    result = await crm_push.push_committed_document(
        **_push_kwargs(blob, crm_write_key=None, intake_idempotency_key=ATTEST_KEY)
    )
    assert result.ok is True
    assert requests[1].headers["x-intake-attestation"] == _expected_attestation(
        "client", FLY_CLIENT_ID, write_key=_ENV_KEY
    )


async def test_company_bearer_push_falls_back_to_the_env_write_key(mock_client, blob, monkeypatch):
    _clear_write_key_env(monkeypatch)
    monkeypatch.setenv("INTAKE_CRM_PUSH_WRITE_KEY", _ENV_KEY)
    requests = mock_client(lambda r: httpx.Response(200, json={"success": True, "document_id": 9}))
    result = await crm_push.push_committed_company_document(**_company_kwargs(blob))
    assert result.ok is True
    assert requests[0].headers["x-intake-attestation"] == _expected_attestation(
        "company", _COMPANY_UUID, write_key=_ENV_KEY
    )


async def test_a_padded_write_key_attests_like_the_stripped_one(mock_client, blob, monkeypatch):
    _clear_write_key_env(monkeypatch)
    requests = mock_client(
        _serve_upsert(lambda r: httpx.Response(200, json={"success": True, "document_id": 9}))
    )
    await crm_push.push_committed_document(
        **_push_kwargs(
            blob, crm_write_key="  zz-test-write-key \n", intake_idempotency_key=ATTEST_KEY
        )
    )
    assert requests[1].headers["x-intake-attestation"] == _expected_attestation(
        "client", FLY_CLIENT_ID
    )
    requests.clear()
    await crm_push.push_committed_company_document(
        **_company_kwargs(blob, crm_write_key="  zz-test-write-key \n")
    )
    assert requests[0].headers["x-intake-attestation"] == _expected_attestation(
        "company", _COMPANY_UUID
    )


async def test_a_padded_write_key_reaches_the_internal_route_stripped(mock_client, blob):
    requests = mock_client(lambda r: httpx.Response(200, json={"success": True, "document_id": 9}))
    result = await crm_push.push_committed_company_document(
        **_company_kwargs(blob, bearer_token=None, crm_write_key=" zz-test-write-key ")
    )
    assert result.ok is True
    assert requests[0].headers["x-crm-write-key"] == "zz-test-write-key"


async def test_company_attestation_403_logs_a_distinct_warning_then_falls_back(
    mock_client, blob, monkeypatch, caplog
):
    _clear_write_key_env(monkeypatch)

    def handler(request):
        if "/internal/" in request.url.path:
            return httpx.Response(200, json={"success": True, "document_id": 9})
        return httpx.Response(403, json={"detail": "intake_key_requires_attestation"})

    requests = mock_client(handler)
    with caplog.at_level("WARNING", logger=crm_push.logger.name):
        result = await crm_push.push_committed_company_document(
            **_company_kwargs(blob, crm_write_key="zz-test-write-key", company_id=31)
        )
    assert result.ok is True
    assert len(requests) == 2
    assert "intake.crm_push.company_attestation_refused company=31" in caplog.text


async def test_company_rbac_403_falls_back_without_the_attestation_warning(
    mock_client, blob, monkeypatch, caplog
):
    _clear_write_key_env(monkeypatch)

    def handler(request):
        if "/internal/" in request.url.path:
            return httpx.Response(200, json={"success": True, "document_id": 9})
        return httpx.Response(403, json={"detail": "forbidden"})

    requests = mock_client(handler)
    with caplog.at_level("WARNING", logger=crm_push.logger.name):
        result = await crm_push.push_committed_company_document(
            **_company_kwargs(blob, crm_write_key="zz-test-write-key", company_id=31)
        )
    assert result.ok is True
    assert len(requests) == 2
    assert "company_attestation_refused" not in caplog.text


@pytest.mark.parametrize(
    ("status", "content", "expected"),
    [
        (403, b'{"detail": "intake_key_requires_attestation"}', True),
        (401, b'{"detail": "intake_key_requires_attestation"}', False),
        (403, b'{"detail": "Insufficient permissions"}', False),
        (403, b"not json", False),
        (403, b"[" * 5000 + b"]" * 5000, False),
        (403, b'["intake_key_requires_attestation"]', False),
        (403, b"null", False),
    ],
    ids=[
        "attestation-403",
        "same-detail-401",
        "rbac-403",
        "not-json",
        "deeply-nested",
        "list-body",
        "null-body",
    ],
)
def test_only_a_403_naming_the_attestation_is_an_attestation_refusal(status, content, expected):
    resp = httpx.Response(status, content=content)
    assert crm_push._is_attestation_refusal(resp) is expected
