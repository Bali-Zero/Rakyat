"""A card mirrored from Kita is delivered by its uuid; only a local-only card uses its phone."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from backend.services.intake import crm_delivery, crm_push
from backend.tests.services.intake.test_practice_identity_delivery import (  # noqa: F401
    upload,
    upload_context,
)

UUID_ = "11111111-2222-4333-8444-555555555555"
KEY = "synthetic-service-key"


PHONE = {
    "full_name": "Synthetic Client",
    "phone": "+62 840-0022-0000",
    "phone_normalized": "6284000220000",
    "whatsapp": None,
}


def _pool(card_uuid):
    conn = AsyncMock()
    conn.transaction = MagicMock()
    conn.transaction.return_value.__aenter__ = AsyncMock()
    conn.transaction.return_value.__aexit__ = AsyncMock(return_value=False)
    conn.fetchval.side_effect = lambda sql, *_: card_uuid if sql.startswith("SELECT uuid") else 0
    conn.fetchrow.return_value = PHONE
    pool = MagicMock()
    pool.acquire.return_value.__aenter__ = AsyncMock(return_value=conn)
    pool.acquire.return_value.__aexit__ = AsyncMock(return_value=False)
    return pool, conn


async def _deliver(monkeypatch, *, card_uuid, kita):
    pool, conn = _pool(card_uuid)
    push = AsyncMock(return_value=crm_push.CrmPushResult(ok=True, status="pushed"))
    resolve = AsyncMock(return_value=kita)
    monkeypatch.setattr(crm_push, "push_committed_document", push)
    monkeypatch.setattr(crm_push, "resolve_client_uuid", resolve)
    plan = SimpleNamespace(client_id=7, practice_id=None, company_id=None, pipeline_version="v1")
    result = await crm_delivery._resolve_and_push_locked(
        pool=pool,
        plan=plan,
        payload={"document_type": "passport"},
        queue_id=1,
        blob_path="/synthetic/blob",
        mime_type=None,
        bearer_token=None,
        crm_write_key=KEY,
    )
    return result, push, resolve, conn


async def test_a_mirrored_card_is_delivered_to_its_kita_client_without_a_phone(monkeypatch):
    result, push, resolve, conn = await _deliver(
        monkeypatch, card_uuid=UUID_, kita={"state": "exact", "id": 98}
    )
    assert result.ok
    resolve.assert_awaited_once_with(UUID_, service_key=KEY)
    assert push.await_args.kwargs["confirmed_kita_client_id"] == 98
    assert push.await_args.kwargs["confirmed_kita_client_uuid"] == UUID_
    assert push.await_args.kwargs["sender_phone"] is None
    conn.execute.assert_not_awaited()  # no phone lock is taken


@pytest.mark.parametrize(
    ("card_uuid", "state"), [(UUID_, "not_found"), (UUID_, "no_key"), (None, "exact")]
)
async def test_a_card_kita_does_not_know_still_goes_through_its_phone(
    monkeypatch, card_uuid, state
):
    _, push, _, conn = await _deliver(monkeypatch, card_uuid=card_uuid, kita={"state": state})
    assert push.await_args.kwargs["confirmed_kita_client_id"] is None
    assert push.await_args.kwargs["confirmed_kita_client_uuid"] is None
    assert push.await_args.kwargs["sender_phone"] == "6284000220000"
    assert "pg_advisory_xact_lock" in conn.execute.await_args.args[0]


async def test_an_unreachable_kita_is_a_retry_and_never_a_guess_by_phone(monkeypatch):
    result, push, _, _ = await _deliver(monkeypatch, card_uuid=UUID_, kita={"state": "unavailable"})
    assert (result.ok, result.status) == (False, "unreachable")
    push.assert_not_awaited()


@pytest.mark.parametrize(
    ("responses", "expected"),
    [
        ([(200, {"state": "exact", "id": 98})], {"state": "exact", "id": 98}),
        ([(200, {"state": "not_found"})], {"state": "not_found"}),
        ([(503, {}), (200, {"state": "not_found"})], {"state": "not_found"}),
        ([(404, {"detail": "Not Found"})] * 2, {"state": "unavailable"}),
        ([(200, {"state": "exact", "id": "98"})] * 2, {"state": "unavailable"}),
        ([(200, {"state": "exact", "id": True})] * 2, {"state": "unavailable"}),
        ([(200, [])] * 2, {"state": "unavailable"}),
    ],
)
async def test_only_a_whole_answer_names_a_client(monkeypatch, responses, expected):
    queue = list(responses)

    def answer(request):
        assert request.url.path == "/api/crm/clients/resolve-uuid"
        assert request.headers["X-CRM-Write-Key"] == KEY
        status, body = queue.pop(0)
        return httpx.Response(status, json=body)

    monkeypatch.setattr(crm_push, "_TRANSIENT_RETRY_WAIT_SECONDS", 0)
    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
        monkeypatch.setattr(crm_push, "_get_client", lambda: client)
        assert await crm_push.resolve_client_uuid(UUID_, service_key=KEY) == expected
    assert queue == []


async def test_without_the_service_key_nothing_is_asked(monkeypatch):
    monkeypatch.setattr(crm_push, "crm_write_key_from_env", lambda: None)
    monkeypatch.setattr(crm_push, "_get_client", MagicMock(side_effect=AssertionError))
    assert await crm_push.resolve_client_uuid(UUID_) == {"state": "no_key"}


def test_the_endpoint_answers_only_to_the_key_and_only_for_a_live_client(monkeypatch):
    from backend.app.core.config import settings
    from backend.app.dependencies import get_database_pool
    from backend.app.routers import crm_clients

    app = FastAPI()
    app.include_router(crm_clients.router)
    pool = AsyncMock()
    app.dependency_overrides[get_database_pool] = lambda: pool
    monkeypatch.setattr(settings, "wa_mirror_crm_write_enabled", True)
    monkeypatch.setattr(settings, "wa_mirror_crm_write_key", KEY)
    url, headers = "/api/crm/clients/resolve-uuid", {"X-CRM-Write-Key": KEY}
    client = TestClient(app)
    assert client.post(url, json={"uuid": UUID_}).status_code == 401
    assert client.post(url, json={"uuid": "98"}, headers=headers).status_code == 422
    pool.fetchval.assert_not_awaited()
    for found, body in ((98, {"state": "exact", "id": 98}), (None, {"state": "not_found"})):
        pool.fetchval.return_value = found
        assert client.post(url, json={"uuid": UUID_}, headers=headers).json() == body
    sql, value = pool.fetchval.await_args.args
    assert "deleted_at IS NULL" in sql
    assert str(value) == UUID_


@pytest.mark.parametrize(
    ("live", "attached", "drive_used"),
    [([True, True], True, True), ([None], False, False), ([True, None], False, True)],
    ids=["same client", "gone before the upload", "archived during the upload"],
)
async def test_the_upload_attaches_only_to_the_live_client_with_that_uuid(
    upload_context,  # noqa: F811
    live,
    attached,
    drive_used,
):
    answers = iter(live)
    reads = []

    async def fetchval(sql, *args):
        if "AND uuid = $2" not in sql:
            return 7001
        reads.append((sql, args))
        return next(answers)

    upload_context.conn.fetchval.side_effect = fetchval
    if attached:
        assert (await upload(upload_context, expected_client_uuid=UUID_))["success"] is True
        assert "FOR NO KEY UPDATE" in reads[1][0]
    else:
        with pytest.raises(HTTPException) as refused:
            await upload(upload_context, expected_client_uuid=UUID_)
        assert (refused.value.status_code, refused.value.detail) == (409, "client_identity_changed")
    assert all("deleted_at IS NULL" in sql for sql, _ in reads)
    assert [(args[0], str(args[1])) for _, args in reads] == [(11, UUID_)] * len(live)
    inserted = [
        c for c in upload_context.conn.fetchval.await_args_list if "INSERT INTO" in c.args[0]
    ]
    assert bool(inserted) is attached
    assert upload_context.drive.upload_file_to_folder.await_count == drive_used


async def test_the_uuid_travels_with_the_upload_and_a_change_is_not_a_delivery(
    monkeypatch, tmp_path
):
    blob = tmp_path / "blob"
    blob.write_bytes(b"synthetic")
    sent = []

    def answer(request):
        sent.append((request.url.path, json.loads(request.content)))
        return httpx.Response(409, json={"detail": "client_identity_changed"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
        monkeypatch.setattr(crm_push, "_get_client", lambda: client)
        result = await crm_push.push_committed_document(
            bearer_token=None,
            crm_write_key=KEY,
            client_id=7,
            confirmed_kita_client_id=98,
            confirmed_kita_client_uuid=UUID_,
            file_name="synthetic.pdf",
            document_type="passport",
            blob_path=str(blob),
        )
    assert (result.ok, result.status) == (False, "identity_unresolved")
    ((path, body),) = sent
    assert path == "/api/crm/internal/clients/98/documents/upload"
    assert body["expected_client_uuid"] == UUID_
