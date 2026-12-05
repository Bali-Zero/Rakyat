"""GET /api/hr/me/documents/{slot}/file: the caller's own HR paper, bytes only (STAFF_CARD.md C14)."""

import logging
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.routers import hr as hr_router
from backend.app.services.hr import hr_documents as hd
from backend.app.services.hr.hr_service import HRCardCode, HRCardError

# Synthetic data only.
MEMBER = {"id": "tm-fake-7", "email": "fake.member@example.com", "role": "member"}
OTHER = "tm-fake-8"
CLIENT = {"id": "tm-client", "email": "fake.client@example.com", "role": "client"}
FILE = "fakefile0000000001"
PDF = b"%PDF-1.7\n" + b"x" * 64
JPEG = b"\xff\xd8\xff\xe0" + b"y" * 64
PNG = b"\x89PNG\r\n\x1a\n" + b"z" * 64
_AUTO = object()  # FakeDrive: the size of the bytes; `...` means the key is absent


def _row(slot: str = "ktp", value: Any = FILE, proof: Any = FILE) -> dict[str, Any]:
    profile: dict[str, Any] = {"doc_proof": {slot: {"id": proof, "by": "x@example.com", "at": "t"}}}
    if slot == "contract":
        profile["contract"] = {"file_id": value, "number": "C-1"}
    else:
        profile["docs"] = {slot: value}
    return {
        "id": 7,
        "team_member_id": "tm-fake-7",
        "is_active": True,
        "profile": profile,
        "full_name": "Fake Member",
        "role": "staff",
    }


class HttpErr(Exception):
    def __init__(self, status: int) -> None:
        super().__init__(f"secret-ish message {FILE}")
        self.resp = type("R", (), {"status": status})()


class FakeDrive:
    def __init__(
        self,
        *,
        data: bytes = PDF,
        mime: str = "application/pdf",
        props: Any = None,
        trashed: Any = False,
        size: Any = _AUTO,
        meta_error: Exception | None = None,
        get_error: Exception | None = None,
        slot: str = "ktp",
    ) -> None:
        self.data, self.mime, self.trashed = data, mime, trashed
        self.props = {hd.MEMBER_PROP: "tm-fake-7", hd.SLOT_PROP: slot} if props is None else props
        self.size = str(len(data)) if size is _AUTO else size
        self.meta_error, self.get_error = meta_error, get_error
        self.calls: list[tuple[str, str, dict[str, Any]]] = []

    async def get_file_metadata(self, file_id: str, **kw: Any) -> dict[str, Any]:
        self.calls.append(("meta", file_id, kw))
        if self.meta_error:
            raise self.meta_error
        meta: dict[str, Any] = {"id": file_id, "mimeType": self.mime}
        if self.trashed is not ...:
            meta["trashed"] = self.trashed
        if self.size is not ...:
            meta["size"] = self.size
        if self.props is not ...:
            meta["appProperties"] = self.props
        return meta

    async def download_file_content(self, file_id: str) -> bytes:
        self.calls.append(("get", file_id, {}))
        if self.get_error:
            raise self.get_error
        return self.data


@pytest.fixture
def call():
    patchers: list[Any] = []

    def _call(
        user: dict[str, Any] = MEMBER,
        row: dict[str, Any] | None | Exception = None,
        drive: Any = None,
        slot: str = "ktp",
        drive_error: Exception | None = None,
    ):
        service = AsyncMock()
        if isinstance(row, Exception):
            service.get_card_for_member = AsyncMock(side_effect=row)
        else:
            service.get_card_for_member = AsyncMock(return_value=_row(slot) if row is None else row)
        drive = FakeDrive(slot=slot) if drive is None else drive
        factory = (
            AsyncMock(side_effect=drive_error) if drive_error else AsyncMock(return_value=drive)
        )
        app = FastAPI()
        app.include_router(hr_router.router)
        app.dependency_overrides[get_current_user] = lambda: user
        app.dependency_overrides[get_database_pool] = lambda: MagicMock()
        for p in (
            patch.object(hr_router, "_get_hr_service", return_value=service),
            patch.object(hr_router, "get_hr_drive_service", factory),
        ):
            p.start()
            patchers.append(p)
        res = TestClient(app).get(f"/api/hr/me/documents/{slot}/file")
        return res, service, drive, factory

    yield _call
    for p in reversed(patchers):  # LIFO: patches of one attribute must unwind in order
        p.stop()


def _code(res) -> str:
    return res.json()["detail"]["code"]


# ── 200 ──


@pytest.mark.parametrize(
    "slot, data, mime, ext",
    [
        ("ktp", PDF, "application/pdf", "pdf"),
        ("kk", JPEG, "image/jpeg", "jpg"),
        ("npwp", PNG, "image/png", "png"),
        ("bpjs_kes", PDF, "application/pdf", "pdf"),
        ("bpjs_tk", PDF, "application/pdf", "pdf"),
        ("contract", PDF, "application/pdf", "pdf"),
    ],
)
def test_own_verified_paper_streams_inline_with_a_slot_only_filename(call, slot, data, mime, ext):
    drive = FakeDrive(data=data, mime=mime, slot=slot)
    res, service, _, _ = call(drive=drive, slot=slot)
    assert res.status_code == 200 and res.content == data
    assert res.headers["content-type"] == mime
    assert res.headers["content-disposition"] == f'inline; filename="{slot}.{ext}"'
    assert res.headers["cache-control"] == "private, no-store"
    assert res.headers["x-content-type-options"] == "nosniff"
    assert "Fake" not in res.headers["content-disposition"]
    service.get_card_for_member.assert_awaited_once_with("tm-fake-7")
    assert drive.calls == [("meta", FILE, {"app_properties": True}), ("get", FILE, {})]


# ── refused before Drive ──


def test_a_client_is_refused_before_any_read(call):
    res, service, drive, factory = call(user=CLIENT)
    assert res.status_code == 403
    service.get_card_for_member.assert_not_awaited()
    factory.assert_not_awaited()
    assert drive.calls == []


@pytest.mark.parametrize("slot", ["passport", "KTP", "docs", "ktp%20", "contract.file_id"])
def test_an_unknown_slot_is_a_fixed_422_before_any_read(call, slot):
    res, service, drive, factory = call(slot=slot)
    assert res.status_code == 422
    assert res.json()["detail"] == [
        {"field": "slot", "code": "unknown_slot", "message": "Unknown document slot"}
    ]
    service.get_card_for_member.assert_not_awaited()
    factory.assert_not_awaited()


def test_no_hr_record_is_404_without_drive(call):
    res, _, drive, factory = call(row={})
    assert res.status_code == 404
    factory.assert_not_awaited()
    assert drive.calls == []


def test_a_database_failure_is_a_fixed_500(call):
    res, _, drive, factory = call(row=HRCardError(HRCardCode.DB_ERROR))
    assert res.status_code == 500 and res.json() == {"detail": "Card operation failed"}
    factory.assert_not_awaited()


@pytest.mark.parametrize(
    "row",
    [
        _row(value="fakefile0000000001", proof="fakefile0000000002"),  # unverified
        _row(value="fakefile0000000001", proof=None),  # removed proof
        _row(value=None, proof=None),  # absent
        _row(value=7, proof=7),  # not a string
        {**_row(), "profile": "not an object"},
    ],
)
def test_an_unverified_or_absent_slot_is_404_and_never_reaches_drive(call, row):
    res, _, drive, factory = call(row=row)
    assert res.status_code == 404 and _code(res) == "not_on_file"
    factory.assert_not_awaited()
    assert drive.calls == []


def test_another_slot_verified_does_not_open_this_one(call):
    res, _, drive, factory = call(row=_row(slot="kk"), slot="ktp")
    assert res.status_code == 404 and _code(res) == "not_on_file"
    factory.assert_not_awaited()


# ── Drive must agree ──


@pytest.mark.parametrize(
    "props",
    [
        {hd.MEMBER_PROP: OTHER, hd.SLOT_PROP: "ktp"},
        {hd.MEMBER_PROP: "tm-fake-7", hd.SLOT_PROP: "kk"},
        {hd.SLOT_PROP: "ktp"},
        {},
        "not a dict",
        ...,
    ],
)
def test_a_file_without_this_members_slot_properties_is_404_and_not_downloaded(call, props):
    drive = FakeDrive(props=props)
    res, *_ = call(drive=drive)
    assert res.status_code == 404 and _code(res) == "not_on_file"
    assert [c[0] for c in drive.calls] == ["meta"]


@pytest.mark.parametrize("trashed", [True, None, "false", ...])
def test_a_trashed_or_unclear_file_is_404(call, trashed):
    drive = FakeDrive(trashed=trashed)
    res, *_ = call(drive=drive)
    assert res.status_code == 404 and _code(res) == "not_on_file"
    assert [c[0] for c in drive.calls] == ["meta"]


@pytest.mark.parametrize(
    "mime", ["text/html", "application/msword", "image/svg+xml", "application/octet-stream", None]
)
def test_a_type_that_is_not_pdf_jpeg_png_is_415_and_not_downloaded(call, mime):
    drive = FakeDrive(mime=mime)
    res, *_ = call(drive=drive)
    assert res.status_code == 415 and _code(res) == "not_viewable"
    assert [c[0] for c in drive.calls] == ["meta"]


@pytest.mark.parametrize(
    "data, mime",
    [
        (b"<html><script>alert(1)</script></html>", "application/pdf"),
        (JPEG, "application/pdf"),
        (PDF, "image/png"),
        (b"", "application/pdf"),
    ],
)
def test_bytes_that_do_not_match_the_declared_type_are_415(call, data, mime):
    drive = FakeDrive(data=data, mime=mime)
    res, *_ = call(drive=drive)
    assert res.status_code == 415 and _code(res) == "not_viewable"


@pytest.mark.parametrize("size", [None, ..., "", "12a", "\u00b2", "\u0661\u0662", -1, 12])
def test_a_missing_or_malformed_size_is_415_and_not_downloaded(call, size):
    drive = FakeDrive(size=size)
    res, *_ = call(drive=drive)
    assert res.status_code == 415 and _code(res) == "not_viewable"
    assert [c[0] for c in drive.calls] == ["meta"]


def test_the_size_cap_is_inclusive_by_metadata(call):
    at_cap = PDF + b"x" * (hd.MAX_BYTES - len(PDF))
    res, *_ = call(drive=FakeDrive(data=at_cap))
    assert res.status_code == 200 and len(res.content) == hd.MAX_BYTES
    drive = FakeDrive(data=at_cap, size=str(hd.MAX_BYTES + 1))
    res, *_ = call(drive=drive)
    assert res.status_code == 413 and _code(res) == "too_large"
    assert [c[0] for c in drive.calls] == ["meta"]


def test_bytes_over_the_cap_are_413_even_when_the_metadata_said_less(call):
    drive = FakeDrive(data=PDF + b"x" * hd.MAX_BYTES, size="100")
    res, *_ = call(drive=drive)
    assert res.status_code == 413 and _code(res) == "too_large"


@pytest.mark.parametrize("status", [404, 410])
@pytest.mark.parametrize("where", ["meta", "get"])
def test_a_file_gone_from_drive_is_404(call, status, where):
    err = HttpErr(status)
    drive = FakeDrive(meta_error=err) if where == "meta" else FakeDrive(get_error=err)
    res, *_ = call(drive=drive)
    assert res.status_code == 404 and _code(res) == "not_on_file"


@pytest.mark.parametrize("where", ["meta", "get", "client"])
def test_a_drive_failure_is_a_fixed_502_and_logs_the_class_only(call, where, caplog):
    err = HttpErr(500)
    kw: dict[str, Any] = {}
    if where == "client":
        kw["drive_error"] = RuntimeError(f"no credentials for {FILE}")
    else:
        kw["drive"] = FakeDrive(meta_error=err) if where == "meta" else FakeDrive(get_error=err)
    with caplog.at_level(logging.DEBUG):
        res, *_ = call(**kw)
    assert res.status_code == 502 and _code(res) == "drive_unavailable"
    assert FILE not in caplog.text and "secret-ish" not in caplog.text
    assert FILE not in res.text


def test_metadata_that_is_not_an_object_is_404_and_not_downloaded(call):
    drive = FakeDrive()
    drive.get_file_metadata = AsyncMock(return_value=["not", "a", "dict"])
    res, *_ = call(drive=drive)
    assert res.status_code == 404 and _code(res) == "not_on_file"


def test_a_bytearray_download_is_served(call):
    drive = FakeDrive()
    drive.download_file_content = AsyncMock(return_value=bytearray(PDF))
    res, *_ = call(drive=drive)
    assert res.status_code == 200 and res.content == PDF


def test_a_non_bytes_download_is_502(call):
    drive = FakeDrive()
    drive.download_file_content = AsyncMock(return_value="not bytes")
    res, *_ = call(drive=drive)
    assert res.status_code == 502 and _code(res) == "drive_unavailable"


def test_no_refusal_echoes_the_file_id_and_logs_never_carry_it(call, caplog):
    with caplog.at_level(logging.DEBUG):
        for drive in (
            FakeDrive(props={hd.MEMBER_PROP: OTHER, hd.SLOT_PROP: "ktp"}),
            FakeDrive(mime="text/html"),
            FakeDrive(size=str(hd.MAX_BYTES + 1)),
        ):
            res, *_ = call(drive=drive)
            assert FILE not in res.text
    assert FILE not in caplog.text


# ── the Drive service asks for appProperties only when told ──


@pytest.mark.parametrize("flag, expect", [(False, False), (True, True)])
@pytest.mark.asyncio
async def test_get_file_metadata_requests_app_properties_on_demand(flag, expect):
    from backend.services.integrations.service_account_drive_service import (
        ServiceAccountDriveService,
    )

    svc = ServiceAccountDriveService.__new__(ServiceAccountDriveService)
    svc.service = MagicMock()
    svc.service.files.return_value.get.return_value.execute.return_value = {"id": "x"}
    await svc.get_file_metadata("x", app_properties=flag)
    fields = svc.service.files.return_value.get.call_args.kwargs["fields"]
    assert ("appProperties" in fields) is expect
    assert fields.startswith("id, name, mimeType, parents, trashed, size")
