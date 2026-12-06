"""GET /api/hr/me/folder and /me/folder/{item_id}/file: the caller's whole HR folder (STAFF_CARD.md C15)."""

import logging
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.routers import hr as hr_router
from backend.app.services.hr import hr_documents as hd
from backend.app.services.hr import hr_folder as hf
from backend.app.services.hr.hr_service import HRCardCode, HRCardError

# Synthetic data only.
MEMBER = {"id": "tm-fake-7", "email": "fake.member@example.com", "role": "member"}
CLIENT = {"id": "tm-client", "email": "fake.client@example.com", "role": "client"}
PERSON = "personFolder01"
SUBS = {name: f"sub{key}Folder01" for key, name in hf.SECTIONS}
SUB_OF = {key: SUBS[name] for key, name in hf.SECTIONS}
PDF = b"%PDF-1.7\n" + b"x" * 64
JPEG = b"\xff\xd8\xff\xe0" + b"y" * 64
PNG = b"\x89PNG\r\n\x1a\n" + b"z" * 64
PDF_MIME, XLSX = (
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
)
SHEET, SHORTCUT = "application/vnd.google-apps.spreadsheet", hf.SHORTCUT_MIME


def raw(item_id, name, mime=PDF_MIME, size="100", target=None):
    out: dict[str, Any] = {"id": item_id, "name": name, "mimeType": mime}
    if size is not None:
        out["size"] = size
    if target:
        out["shortcutDetails"] = {"targetMimeType": target, "targetId": "secretTarget001"}
    return out


class HttpErr(Exception):
    def __init__(self, status: int) -> None:
        super().__init__("secret-ish message fileAAAAAAAAAA1")
        self.resp = type("R", (), {"status": status})()


class FakeDrive:
    def __init__(self, *, persons=None, missing=(), items=None, files=None, **errors) -> None:
        self.persons = [{"id": PERSON}] if persons is None else persons
        self.missing = set(missing)
        self.items = items or {}  # section key -> list of raw items
        self.files = files or {}  # id -> (meta, bytes)
        self.errors = errors
        self.calls: list[tuple[str, ...]] = []
        self.sub_parents: list[str] = []

    def _fail(self, where: str) -> None:
        if where in self.errors:
            raise self.errors[where]

    async def find_folders_by_app_property(self, key, value, strict=False):
        self.calls.append(("person", key, value, str(strict)))
        self._fail("person")
        return self.persons

    async def find_folder(self, name, parent):
        self.calls.append(("sub", name))
        self.sub_parents.append(parent)
        self._fail("sub")
        if name in self.missing:
            return None
        return {"id": SUBS[name]}

    async def list_folder_items(self, parent, limit=500):
        self.calls.append(("list", parent))
        self._fail("list")
        key = next(k for k, v in SUB_OF.items() if v == parent)
        rows = self.items.get(key, [])
        return rows[:limit], len(rows) > limit

    async def get_file_metadata(self, file_id, **kw):
        self.calls.append(("meta", file_id))
        self._fail("meta")
        return self.files[file_id][0]

    async def download_file_content(self, file_id):
        self.calls.append(("get", file_id))
        self._fail("get")
        return self.files[file_id][1]


def meta(parent="personal", mime=PDF_MIME, data=PDF, trashed=False, **kw):
    out: dict[str, Any] = {"mimeType": mime, "size": str(len(data)), "trashed": trashed}
    out["parents"] = [SUB_OF.get(parent, parent)]
    out.update(kw)
    return out


@pytest.fixture
def call():
    patchers: list[Any] = []

    def _call(path="/api/hr/me/folder", user=MEMBER, row=None, drive=None, drive_error=None):
        service = AsyncMock()
        if isinstance(row, Exception):
            service.get_card_for_member = AsyncMock(side_effect=row)
        else:
            service.get_card_for_member = AsyncMock(return_value={"id": 7} if row is None else row)
        drive = FakeDrive() if drive is None else drive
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
        return TestClient(app).get(path), service, drive, factory

    yield _call
    for p in reversed(patchers):
        p.stop()


def _app_logs(caplog) -> str:
    """The log text of the app's own loggers (the test client's request line names the URL)."""
    return " ".join(r.getMessage() for r in caplog.records if r.name.startswith("backend"))


def _code(res) -> str:
    return res.json()["detail"]["code"]


def _sections(res) -> dict[str, Any]:
    return {s["key"]: s for s in res.json()["sections"]}


def _open(call, item_id, **kw):
    return call(path=f"/api/hr/me/folder/{item_id}/file", **kw)


# ── listing ──


def test_four_sections_in_order_with_exact_titles_and_the_session_id(call):
    res, service, drive, _ = call()
    assert res.status_code == 200
    body = res.json()
    assert body["team_member_id"] == "tm-fake-7"
    assert [(s["key"], s["title"]) for s in body["sections"]] == list(hf.SECTIONS)
    assert all(s["present"] and not s["truncated"] and s["items"] == [] for s in body["sections"])
    service.get_card_for_member.assert_awaited_once_with("tm-fake-7")
    assert drive.calls[0] == ("person", hd.MEMBER_PROP, "tm-fake-7", "True")
    # the four subfolders are looked up under the tagged person folder, nowhere else
    assert [c[1] for c in drive.calls if c[0] == "sub"] == [name for _, name in hf.SECTIONS]
    assert drive.sub_parents == [PERSON] * 4


def test_a_missing_subfolder_is_present_false_and_never_listed(call):
    drive = FakeDrive(missing={hf.SECTIONS[3][1]})
    res, *_ = call(drive=drive)
    other = _sections(res)["other"]
    assert other["present"] is False and other["items"] == []
    assert ("list", SUB_OF["other"]) not in drive.calls


def test_openable_only_for_a_direct_pdf_jpeg_png_with_a_numeric_size_within_4mb(call):
    items = [
        raw("fileAAAAAAAAAA1", "a.pdf"),
        raw("fileAAAAAAAAAA2", "b.jpg", "image/jpeg"),
        raw("fileAAAAAAAAAA3", "c.png", "image/png"),
        raw("fileAAAAAAAAAA4", "edge.pdf", size=str(hd.MAX_BYTES)),
        raw("fileAAAAAAAAAA5", "big.pdf", size=str(hd.MAX_BYTES + 1)),
        raw("fileAAAAAAAAAA6", "nosize.pdf", size=None),
        raw("fileAAAAAAAAAA7", "odd.pdf", size="12x"),
        raw("fileAAAAAAAAAA8", "sheet", SHEET, size=None),
        raw("fileAAAAAAAAAA9", "book.xlsx", XLSX),
        raw("fileAAAAAAAAAB1", "letter.docx", "application/msword"),
        raw("fileAAAAAAAAAB2", "page.html", "text/html"),
        raw("fileAAAAAAAAAB3", "sub", hd.FOLDER_MIME, size=None),
        raw("fileAAAAAAAAAB4", "link.pdf", SHORTCUT, size=None, target=PDF_MIME),
        raw("fileAAAAAAAAAB5", "link-sheet", SHORTCUT, size=None, target=SHEET),
        raw("fileAAAAAAAAAB6", "link-nothing", SHORTCUT, size=None),
    ]
    res, *_ = call(drive=FakeDrive(items={"other": items}))
    by_name = {i["name"]: i for i in _sections(res)["other"]["items"]}
    openable = {n for n, i in by_name.items() if i["openable"]}
    assert openable == {"a.pdf", "b.jpg", "c.png", "edge.pdf"}
    assert by_name["a.pdf"] == {
        "id": "fileAAAAAAAAAA1",
        "name": "a.pdf",
        "kind": "pdf",
        "openable": True,
    }
    assert by_name["b.jpg"]["kind"] == by_name["c.png"]["kind"] == "image"
    for name, kind in [
        ("big.pdf", "pdf"),
        ("nosize.pdf", "pdf"),
        ("odd.pdf", "pdf"),
        ("sheet", "spreadsheet"),
        ("book.xlsx", "spreadsheet"),
        ("letter.docx", "document"),
        ("page.html", "document"),
        ("sub", "folder"),
        ("link.pdf", "pdf"),
        ("link-sheet", "spreadsheet"),
        ("link-nothing", "other"),
    ]:
        assert by_name[name]["kind"] == kind and by_name[name]["id"] is None, name
        assert by_name[name]["openable"] is False
    assert "secretTarget001" not in res.text


def test_odd_drive_rows_list_as_other_never_openable_and_never_fail(call):
    rows = [
        {"id": "oddMimeInt0001", "name": "a", "mimeType": 123, "size": "100"},
        {"id": "oddMimeNone001", "name": "b", "mimeType": None, "size": "100"},
        {"id": "oddMimeDict001", "name": "c", "mimeType": {}, "size": "100"},
        {"id": "oddShortcut001", "name": "d", "mimeType": SHORTCUT, "shortcutDetails": "x"},
        {"id": "oddName0000001", "name": 42, "mimeType": PDF_MIME, "size": "100"},
        {"id": 99, "name": "e", "mimeType": PDF_MIME, "size": "100"},
        "not a row",
    ]
    res, *_ = call(drive=FakeDrive(items={"other": rows}))
    assert res.status_code == 200
    items = {i["name"]: i for i in _sections(res)["other"]["items"]}
    assert set(items) == {"a", "b", "c", "d", ""}
    for name in ("a", "b", "c", "d"):
        assert items[name] == {"id": None, "name": name, "kind": "other", "openable": False}
    assert items[""] == {"id": "oddName0000001", "name": "", "kind": "pdf", "openable": True}


def test_ordering_payslips_newest_first_others_ascending_casefold(call):
    names = ["2024-01 - Slip.pdf", "2026-11 - Slip.pdf", "2025 - THR.pdf"]
    drive = FakeDrive(
        items={
            "payslips": [raw(f"slip00000000{i}", n) for i, n in enumerate(names)],
            "other": [raw("fileAAAAAAAAAA1", "b.pdf"), raw("fileAAAAAAAAAA2", "A.pdf")],
        }
    )
    res, *_ = call(drive=drive)
    sections = _sections(res)
    assert [i["name"] for i in sections["payslips"]["items"]] == sorted(names, reverse=True)
    assert [i["name"] for i in sections["other"]["items"]] == ["A.pdf", "b.pdf"]


def test_names_lose_control_characters_and_are_capped(call):
    drive = FakeDrive(items={"other": [raw("fileAAAAAAAAAA1", "a\x00b\nc" + "x" * 300)]})
    res, *_ = call(drive=drive)
    name = _sections(res)["other"]["items"][0]["name"]
    assert len(name) == hf.NAME_CAP and name.startswith("a b c") and "\x00" not in name


def test_names_lose_bidi_and_c1_controls_so_none_fakes_its_extension(call):
    spoof = "slip\u202egpj.fdp"  # a right-to-left override shows it as "slippdf.jpg"
    marks = "\u2066a\u2069\u200e\u0085b\u061c.pdf"
    drive = FakeDrive(
        items={"other": [raw("fileAAAAAAAAAA1", spoof), raw("fileAAAAAAAAAA2", marks)]}
    )
    res, *_ = call(drive=drive)
    names = sorted(i["name"] for i in _sections(res)["other"]["items"])
    assert names == ["ab.pdf", "slipgpj.fdp"]


# The 12 Bidi_Control characters (ALM, LRM, RLM, LRE..RLO, LRI..PDI) and the C1 range's ends.
_DROPPED = (
    "\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\u0080\u0085\u009f"
)


@pytest.mark.parametrize("ch", list(_DROPPED), ids=lambda c: f"U+{ord(c):04X}")
def test_every_bidi_control_and_c1_end_is_dropped_and_the_name_restripped(call, ch):
    # "invoice<ch>pdf." can render as "invoice.pdf"; the leading space is left by the drop
    drive = FakeDrive(items={"other": [raw("fileAAAAAAAAAA1", f"{ch} invoice{ch}pdf.{ch}")]})
    res, *_ = call(drive=drive)
    assert _sections(res)["other"]["items"][0]["name"] == "invoicepdf."


def test_a_listing_longer_than_500_is_cut_and_marked_truncated(call):
    rows = [raw(f"file{i:010d}", f"n{i:04d}.pdf") for i in range(501)]
    res, *_ = call(drive=FakeDrive(items={"other": rows}))
    other = _sections(res)["other"]
    assert other["truncated"] is True and len(other["items"]) == 500


def test_a_client_is_refused_before_any_read(call):
    res, service, drive, factory = call(user=CLIENT)
    assert res.status_code == 403
    service.get_card_for_member.assert_not_awaited()
    factory.assert_not_awaited()
    assert drive.calls == []


def test_no_hr_record_is_404_and_a_card_failure_is_500_without_drive(call):
    res, _, drive, factory = call(row={})
    assert res.status_code == 404 and drive.calls == []
    factory.assert_not_awaited()
    res, *_ = call(row=HRCardError(HRCardCode.DB_ERROR))
    assert res.status_code == 500 and res.json() == {"detail": "Card operation failed"}


def test_no_person_folder_is_404_no_folder(call):
    res, *_ = call(drive=FakeDrive(persons=[]))
    assert res.status_code == 404 and _code(res) == "no_folder"


@pytest.mark.parametrize("path", ["/api/hr/me/folder", "/api/hr/me/folder/fileAAAAAAAAAA1/file"])
def test_two_person_folders_is_502_never_a_guess(call, path):
    drive = FakeDrive(persons=[{"id": "a"}, {"id": "b"}], files={"fileAAAAAAAAAA1": (meta(), PDF)})
    res, *_ = call(path=path, drive=drive)
    assert res.status_code == 502 and _code(res) == "drive_unavailable"
    assert not any(c[0] in ("meta", "get", "list") for c in drive.calls)


@pytest.mark.parametrize("where", ["person", "sub", "list", "client"])
def test_a_drive_failure_is_a_fixed_502_and_logs_the_class_only(call, where, caplog):
    kw: dict[str, Any] = {}
    if where == "client":
        kw["drive_error"] = RuntimeError("no credentials for fileAAAAAAAAAA1")
    else:
        kw["drive"] = FakeDrive(
            items={"other": [raw("fileAAAAAAAAAA1", "Slip 2026-11.pdf")]}, **{where: HttpErr(500)}
        )
    with caplog.at_level(logging.DEBUG):
        res, *_ = call(**kw)
    assert res.status_code == 502 and _code(res) == "drive_unavailable"
    assert "fileAAAAAAAAAA1" not in _app_logs(caplog) + res.text
    assert "secret-ish" not in _app_logs(caplog)


def test_an_ambiguous_subfolder_is_502(call):
    res, *_ = call(drive=FakeDrive(sub=RuntimeError("Ambiguous Drive folder name")))
    assert res.status_code == 502 and _code(res) == "drive_unavailable"


def test_listing_logs_carry_no_id_or_name(call, caplog):
    drive = FakeDrive(items={"other": [raw("fileAAAAAAAAAA1", "Slip 2026-11.pdf")]})
    with caplog.at_level(logging.DEBUG):
        call(drive=drive)
        call(drive=FakeDrive(persons=[{"id": "a"}, {"id": "b"}]))
    assert _app_logs(caplog)
    assert "fileAAAAAAAAAA1" not in _app_logs(caplog) and "Slip 2026-11" not in _app_logs(caplog)


# ── open ──

ITEM = "fileAAAAAAAAAA1"


@pytest.mark.parametrize(
    "parent, data, mime, ext",
    [
        ("personal", PDF, PDF_MIME, "pdf"),
        ("contract", JPEG, "image/jpeg", "jpg"),
        ("payslips", PNG, "image/png", "png"),
        ("other", PDF, PDF_MIME, "pdf"),
    ],
)
def test_a_direct_file_streams_inline_with_a_fixed_filename(call, parent, data, mime, ext):
    drive = FakeDrive(files={ITEM: (meta(parent, mime, data), data)})
    res, *_ = _open(call, ITEM, drive=drive)
    assert res.status_code == 200 and res.content == data
    assert res.headers["content-type"] == mime
    assert res.headers["content-disposition"] == f'inline; filename="document.{ext}"'
    assert res.headers["cache-control"] == "private, no-store"
    assert res.headers["x-content-type-options"] == "nosniff"
    assert drive.calls[0] == ("person", hd.MEMBER_PROP, "tm-fake-7", "True")
    assert drive.sub_parents == [PERSON] * 4
    assert drive.calls[-2:] == [("meta", ITEM), ("get", ITEM)]


@pytest.mark.parametrize("item", ["short", "a b" * 5, "x" * 201, "a.b.c.d.e.f.g", "ab%20cdefghij"])
def test_a_malformed_item_id_is_a_fixed_422_before_any_read(call, item):
    res, service, drive, factory = _open(call, item)
    assert res.status_code == 422
    assert res.json()["detail"] == [
        {"field": "item_id", "code": "bad_item_id", "message": "Invalid item id"}
    ]
    service.get_card_for_member.assert_not_awaited()
    factory.assert_not_awaited()


def test_open_by_a_client_is_403_before_any_read(call):
    res, service, _, factory = _open(call, ITEM, user=CLIENT)
    assert res.status_code == 403
    service.get_card_for_member.assert_not_awaited()
    factory.assert_not_awaited()


def test_open_with_no_record_404_and_card_failure_500(call):
    res, _, drive, factory = _open(call, ITEM, row={})
    assert res.status_code == 404 and drive.calls == []
    factory.assert_not_awaited()
    res, *_ = _open(call, ITEM, row=HRCardError(HRCardCode.DB_ERROR))
    assert res.status_code == 500


def test_open_with_no_person_folder_is_404_not_on_file(call):
    res, *_ = _open(call, ITEM, drive=FakeDrive(persons=[]))
    assert res.status_code == 404 and _code(res) == "not_on_file"


@pytest.mark.parametrize(
    "parents",
    [
        ["someoneElseFolder1"],  # another person's subfolder
        [PERSON],  # the person folder itself
        [],
        None,
        "subpersonalFolder01",  # not a list
        [7, None],
    ],
)
def test_an_item_outside_the_four_subfolders_is_404_and_never_downloaded(call, parents):
    m = meta()
    m["parents"] = parents
    drive = FakeDrive(files={ITEM: (m, PDF)})
    res, *_ = _open(call, ITEM, drive=drive)
    assert res.status_code == 404 and _code(res) == "not_on_file"
    assert ("get", ITEM) not in drive.calls


@pytest.mark.parametrize("target", ["personFolder01", "subpersonalFolder01"])
def test_the_person_folder_or_a_subfolder_id_is_not_an_item(call, target):
    drive = FakeDrive(files={target: (meta(parent=PERSON, mime=hd.FOLDER_MIME, size=None), b"")})
    drive.files[target][0].pop("size", None)
    drive.files[target][0]["parents"] = ["entityFolder0001"]
    res, *_ = _open(call, target, drive=drive)
    assert res.status_code == 404 and ("get", target) not in drive.calls


@pytest.mark.parametrize("mime", [SHORTCUT, hd.FOLDER_MIME])
def test_a_shortcut_or_folder_is_415_and_never_downloaded(call, mime):
    drive = FakeDrive(files={ITEM: (meta(mime=mime), PDF)})
    res, *_ = _open(call, ITEM, drive=drive)
    assert res.status_code == 415 and _code(res) == "not_viewable"
    assert ("get", ITEM) not in drive.calls


@pytest.mark.parametrize("trashed", [True, None, "false", ...])
def test_a_trashed_or_unknown_state_is_404(call, trashed):
    m = meta()
    if trashed is ...:
        m.pop("trashed")
    else:
        m["trashed"] = trashed
    res, *_ = _open(call, ITEM, drive=FakeDrive(files={ITEM: (m, PDF)}))
    assert res.status_code == 404 and _code(res) == "not_on_file"


@pytest.mark.parametrize("status", [404, 410])
def test_a_file_gone_from_drive_is_404(call, status):
    res, *_ = _open(call, ITEM, drive=FakeDrive(files={ITEM: (meta(), PDF)}, meta=HttpErr(status)))
    assert res.status_code == 404 and _code(res) == "not_on_file"


@pytest.mark.parametrize("where", ["meta", "get"])
def test_an_open_drive_failure_is_502_and_logs_the_class_only(call, where, caplog):
    drive = FakeDrive(files={ITEM: (meta(), PDF)}, **{where: HttpErr(500)})
    with caplog.at_level(logging.DEBUG):
        res, *_ = _open(call, ITEM, drive=drive)
    assert res.status_code == 502 and _code(res) == "drive_unavailable"
    assert ITEM not in _app_logs(caplog) + res.text and "secret-ish" not in _app_logs(caplog)


@pytest.mark.parametrize("mime", ["text/html", "application/msword", XLSX])
def test_html_word_and_sheets_are_415_and_never_downloaded(call, mime):
    drive = FakeDrive(files={ITEM: (meta(mime=mime), PDF)})
    res, *_ = _open(call, ITEM, drive=drive)
    assert res.status_code == 415 and ("get", ITEM) not in drive.calls


def test_a_magic_mismatch_is_415(call):
    drive = FakeDrive(files={ITEM: (meta(mime="image/png", data=PDF), PDF)})
    res, *_ = _open(call, ITEM, drive=drive)
    assert res.status_code == 415 and _code(res) == "not_viewable"


def test_the_4mb_cap_is_inclusive_and_enforced_before_and_after_the_download(call):
    pdf = b"%PDF-" + b"x" * (hd.MAX_BYTES - 5)
    res, *_ = _open(call, ITEM, drive=FakeDrive(files={ITEM: (meta(data=pdf), pdf)}))
    assert res.status_code == 200 and len(res.content) == hd.MAX_BYTES
    big = pdf + b"x"
    drive = FakeDrive(files={ITEM: (meta(data=big), big)})
    res, *_ = _open(call, ITEM, drive=drive)
    assert res.status_code == 413 and _code(res) == "too_large" and ("get", ITEM) not in drive.calls
    liar = meta(data=pdf)  # metadata says it fits, the bytes do not
    res, *_ = _open(call, ITEM, drive=FakeDrive(files={ITEM: (liar, big)}))
    assert res.status_code == 413


def test_open_logs_never_carry_the_item_id(call, caplog):
    with caplog.at_level(logging.DEBUG):
        for m in (meta("someoneElseFolder1"), meta(mime="text/html"), meta(mime=SHORTCUT)):
            res, *_ = _open(call, ITEM, drive=FakeDrive(files={ITEM: (m, PDF)}))
            assert ITEM not in res.text
    assert _app_logs(caplog) and ITEM not in _app_logs(caplog)


# ── the Drive service's listing ──


def _svc(pages):
    from backend.services.integrations.service_account_drive_service import (
        ServiceAccountDriveService,
    )

    svc = ServiceAccountDriveService.__new__(ServiceAccountDriveService)
    svc.service = MagicMock()
    lister = svc.service.files.return_value.list
    lister.return_value.execute.side_effect = list(pages)
    return svc, lister


def _page(n, token=None, start=0):
    page: dict[str, Any] = {"files": [{"id": f"f{start + i}"} for i in range(n)]}
    if token:
        page["nextPageToken"] = token
    return page


@pytest.mark.asyncio
async def test_list_folder_items_asks_live_children_with_the_fields_and_follows_pages():
    svc, lister = _svc([_page(100, "t1"), _page(5, None, 100)])
    items, truncated = await svc.list_folder_items("par'ent")
    assert len(items) == 105 and truncated is False
    first, second = (c.kwargs for c in lister.call_args_list)
    assert first["q"] == "'par\\'ent' in parents and trashed = false"
    assert first["fields"] == (
        "nextPageToken, files(id, name, mimeType, size, shortcutDetails(targetMimeType))"
    )
    assert first["pageSize"] == 100 and first["supportsAllDrives"] is True
    assert first["includeItemsFromAllDrives"] is True and "pageToken" not in first
    assert second["pageToken"] == "t1"


@pytest.mark.asyncio
async def test_list_folder_items_stops_at_the_limit_and_says_so():
    svc, _ = _svc([_page(100, "t1"), _page(100, "t2", 100)])
    items, truncated = await svc.list_folder_items("p", limit=150)
    assert len(items) == 150 and truncated is True
    svc, _ = _svc([_page(100)])  # exactly the limit, nothing pending: not truncated
    items, truncated = await svc.list_folder_items("p", limit=100)
    assert len(items) == 100 and truncated is False
    svc, _ = _svc([_page(100, "t1")])  # exactly the limit with a page pending: truncated
    assert (await svc.list_folder_items("p", limit=100))[1] is True


@pytest.mark.asyncio
async def test_list_folder_items_refuses_a_looping_or_endless_pagination():
    svc, _ = _svc([_page(1, "t1"), _page(1, "t1")])
    with pytest.raises(RuntimeError):
        await svc.list_folder_items("p")
    svc, _ = _svc([_page(1, f"t{i}") for i in range(25)])
    with pytest.raises(RuntimeError):
        await svc.list_folder_items("p", limit=500)
