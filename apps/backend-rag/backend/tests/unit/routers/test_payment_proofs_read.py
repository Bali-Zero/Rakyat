"""The accountant's two proof routes: admin only, bytes through the app, never a store address (synthetic data)."""

import hashlib
import logging
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.routers import accounting_proofs as routes
from backend.services.accounting import payment_proofs as proofs

PNG = b"\x89PNG\r\n\x1a\n" + b"synthetic proof bytes"
ADMIN = {"email": "admin@example.invalid", "role": "admin"}
STAFF = {"email": "staff@example.invalid", "role": "consultant"}


def row(**over):
    base = {"drive_file_id": "drive-id-1", "file_mime": "image/png", "source_sha256": hashlib.sha256(PNG).hexdigest()}
    return {**base, **over}


@pytest.fixture
def rig(monkeypatch):
    conn = MagicMock(name="conn")
    conn.fetchrow = AsyncMock(return_value=row())
    conn.fetch = AsyncMock(return_value=[])
    pool = MagicMock(name="pool")
    pool.acquire.return_value.__aenter__ = AsyncMock(return_value=conn)
    pool.acquire.return_value.__aexit__ = AsyncMock(return_value=False)
    drive = MagicMock(name="drive")
    drive.download_file_content = AsyncMock(return_value=PNG)
    monkeypatch.setattr(routes, "get_proofs_drive_service", AsyncMock(return_value=drive))
    state = {"user": ADMIN}
    app = FastAPI()
    app.include_router(routes.router)
    app.dependency_overrides[get_database_pool] = lambda: pool
    app.dependency_overrides[get_current_user] = lambda: state["user"]
    client = TestClient(app, raise_server_exceptions=False)
    client.conn, client.drive, client.state = conn, drive, state
    return client


def test_list_is_for_admins_only(rig):
    rig.state["user"] = STAFF
    assert rig.get("/api/crm/accounting/payment-proofs").status_code == 403
    assert rig.get("/api/crm/accounting/payment-proofs/1/file").status_code == 403
    rig.conn.fetch.assert_not_called()
    rig.drive.download_file_content.assert_not_called()


def test_list_defaults_to_to_link_and_refuses_another_state(rig):
    assert rig.get("/api/crm/accounting/payment-proofs").json() == []
    assert "link_invoice_id IS NULL AND p.link_bank_txn_id IS NULL" in rig.conn.fetch.call_args_list[0].args[0]
    assert rig.get("/api/crm/accounting/payment-proofs?state=all").status_code == 422


def test_the_other_posts_are_listed_only_on_request_and_only_those(rig):
    assert rig.get("/api/crm/accounting/payment-proofs?state=other").json() == []
    assert "p.capture_section = 'not_a_proof'" in rig.conn.fetch.call_args_list[0].args[0]


def test_file_is_served_inline_with_nosniff_and_no_store_address(rig):
    resp = rig.get("/api/crm/accounting/payment-proofs/1/file")
    assert resp.status_code == 200 and resp.content == PNG
    assert resp.headers["content-type"] == "image/png"
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["cache-control"].startswith("private")
    assert "drive-id-1" not in str(resp.headers)


@pytest.mark.parametrize("stored", [None, row(drive_file_id=None)])
def test_unknown_or_not_yet_stored_file_is_404_and_asks_no_store(rig, stored):
    rig.conn.fetchrow.return_value = stored
    resp = rig.get("/api/crm/accounting/payment-proofs/1/file")
    assert resp.status_code == 404 and resp.json()["detail"] == "File not available"
    rig.drive.download_file_content.assert_not_called()


def test_bytes_that_no_longer_match_their_hash_are_refused(rig, caplog):
    rig.drive.download_file_content.return_value = PNG + b"tampered"
    with caplog.at_level(logging.INFO):
        resp = rig.get("/api/crm/accounting/payment-proofs/1/file")
    assert resp.status_code == 404 and b"tampered" not in resp.content


def test_a_store_failure_is_404_not_a_leak(rig):
    rig.drive.download_file_content.side_effect = RuntimeError("drive-id-1 exploded")
    resp = rig.get("/api/crm/accounting/payment-proofs/1/file")
    assert resp.status_code == 404 and "drive-id-1" not in resp.text


def test_proofs_and_the_other_posts_open_but_nothing_else(rig):
    rig.get("/api/crm/accounting/payment-proofs/1/file")
    assert "capture_section IN ('proof', 'not_a_proof')" in rig.conn.fetchrow.call_args.args[0]
    assert proofs.INLINE_MIMES == {"image/jpeg", "image/png", "image/webp", "application/pdf"}
