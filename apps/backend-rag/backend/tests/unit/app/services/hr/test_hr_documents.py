"""HR document door service (STAFF_CARD.md C13) with a fake Drive. Synthetic data only."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from datetime import date
from typing import Any
from unittest.mock import AsyncMock

import pytest

from backend.app.services.hr import hr_documents as hd
from backend.app.services.hr.hr_documents import (
    HRDocCode,
    HRDocError,
    HRDocumentService,
    detect_type,
    document_title,
    entity_folder_name,
    slot_folder_name,
)

MEMBER = "11111111-1111-4111-8111-111111111111"
ROOT = "rootKaryawan01"


@pytest.fixture(autouse=True)
def _root(monkeypatch):
    monkeypatch.setattr(hd.settings, "hr_documents_drive_root_id", ROOT)


class FakeDrive:
    def __init__(self) -> None:
        self.folders: dict[str, dict[str, Any]] = {}
        self.files: dict[str, dict[str, Any]] = {}
        self.trashed: list[str] = []
        self.fail_upload = False
        self._n = 0

    def _id(self, p: str) -> str:
        self._n += 1
        return f"{p}{self._n}"

    async def find_folder(self, name: str, parent_id: str) -> dict[str, Any] | None:
        for f in self.folders.values():
            if f["name"] == name and parent_id in f["parents"]:
                return f
        return None

    async def create_folder(self, name, parent_id=None, user_id=None, app_properties=None):
        fid = self._id("fo")
        self.folders[fid] = {
            "id": fid,
            "name": name,
            "parents": [parent_id],
            "appProperties": dict(app_properties or {}),
        }
        return self.folders[fid]

    async def find_folders_by_app_property(self, key: str, value: str):
        return [f for f in self.folders.values() if f["appProperties"].get(key) == value]

    async def upload_file_to_folder(
        self, folder_id, file_content, file_name, mime_type=None, user_id=None, app_properties=None
    ):
        if self.fail_upload:
            raise RuntimeError("boom Made Contoh")
        fid = self._id("fi")
        self.files[fid] = {
            "name": file_name,
            "parent": folder_id,
            "mime": mime_type,
            "appProperties": dict(app_properties or {}),
        }
        return {"id": fid}

    async def list_files_by_app_properties(self, props, parent_id, mimes):
        """What the Drive query returns: live files in the folder with ALL these appProperties and
        an allowed type. (A folder id in `files` is excluded by the type filter, as in Drive.)"""
        self.listed = getattr(self, "listed", [])
        self.listed.append((dict(props), parent_id))
        return [
            {
                "id": fid,
                "mimeType": f["mime"],
                "parents": [f["parent"]],
                "appProperties": dict(f["appProperties"]),
            }
            for fid, f in self.files.items()
            if f["parent"] == parent_id
            and fid not in self.trashed
            and not f.get("trashed")
            and f["mime"] in mimes
            and all(f["appProperties"].get(k) == v for k, v in props.items())
        ]

    def seed_person_folder(self, entity: str = "PT CONTOH", member: str = MEMBER) -> str:
        """HR's layout: an entity folder, the member's tagged person folder and its 01 / 02."""
        self.folders["e-seed"] = {
            "id": "e-seed",
            "name": entity,
            "parents": [ROOT],
            "appProperties": {},
        }
        self.folders["pf-seed"] = {
            "id": "pf-seed",
            "name": "Made Contoh",
            "parents": ["e-seed"],
            "appProperties": {hd.MEMBER_PROP: member},
        }
        for fid, name in (("p01", hd.PERSONAL_FOLDER), ("p02", hd.CONTRACT_FOLDER)):
            self.folders[fid] = {
                "id": fid,
                "name": name,
                "parents": ["pf-seed"],
                "appProperties": {},
            }
        return "pf-seed"

    def add_file(self, fid, *, member=MEMBER, slot="kk", mime="application/pdf", parent="p01"):
        props = {}
        if member:
            props[hd.MEMBER_PROP] = member
        if slot:
            props[hd.SLOT_PROP] = slot
        self.files[fid] = {"name": "o", "parent": parent, "mime": mime, "appProperties": props}

    async def trash_file(self, file_id):
        self.trashed.append(file_id)


class _Conn:
    def __init__(self, pool: _Pool) -> None:
        self.pool = pool

    async def execute(self, sql: str, *a: Any) -> None:
        self.pool.sql.append((sql, a))
        self.pool.events.append(
            "lock:member"
            if "hr_docs_folder" in sql
            else "lock:tree"
            if "hr_docs_tree" in sql
            else "x"
        )

    async def fetchrow(self, sql: str, *a: Any) -> Any:
        self.pool.events.append("context")
        row = self.pool.row
        self.pool.after_context()
        return row

    @asynccontextmanager
    async def transaction(self):
        yield


class _Pool:
    def __init__(self, entity: str, name: str) -> None:
        self.row: Any = {"full_name": name, "employee_id": 1, "entity": entity}
        self.events: list[str] = []
        self.sql: list[tuple[str, tuple[Any, ...]]] = []
        self.after_context = lambda: None

    @asynccontextmanager
    async def acquire(self):
        yield _Conn(self)


def _svc(
    drive: FakeDrive, entity: str = "PT Contoh", name: str = "Made Contoh"
) -> HRDocumentService:
    return HRDocumentService(_Pool(entity, name), drive)


# ── magic bytes ──


@pytest.mark.parametrize(
    "data,expected",
    [
        (b"%PDF-1.7 x", ("application/pdf", "pdf")),
        (b"\xff\xd8\xff\xe0 x", ("image/jpeg", "jpg")),
        (b"\x89PNG\r\n\x1a\nx", ("image/png", "png")),
        (b"GIF89a", None),
        (b"<html>", None),
        (b"", None),
        (b"\x89PNG\r\n", None),
    ],
)
def test_detect_type_reads_the_bytes(data, expected):
    assert detect_type(data) == expected


def test_a_pdf_is_a_pdf_whatever_the_client_called_it():
    # the router never passes a filename or MIME: only bytes reach detect_type
    assert detect_type(b"%PDF-1.4 renamed.png content")[1] == "pdf"


# ── names ──


def test_entity_and_slot_folder_names():
    assert entity_folder_name("  PT Contoh Satu ") == "PT CONTOH SATU"
    assert entity_folder_name(None) == "" and entity_folder_name("   ") == ""
    assert entity_folder_name("a\nb") == "A B"
    assert slot_folder_name("contract") == "02 Kontrak"
    personal = {slot_folder_name(s) for s in ("ktp", "kk", "npwp", "bpjs_kes", "bpjs_tk")}
    assert personal == {"01 Dokumen Pribadi"}


def test_title():
    assert (
        document_title("bpjs_kes", "Made Contoh", date(2026, 11, 12), "pdf")
        == "BPJS Kesehatan - Made Contoh - 2026-11-12.pdf"
    )
    assert document_title("contract", "X", date(2026, 1, 2), "png").startswith("Kontrak - X - ")


# ── folders ──


@pytest.mark.asyncio
async def test_the_tagged_person_folder_is_used_where_hr_keeps_it_and_never_moved():
    d = FakeDrive()
    pf = d.seed_person_folder()
    before = {k: dict(v) for k, v in d.folders.items()}
    svc = _svc(d, entity="PT Other")  # the card's entity no longer matches HR's folder
    assert (await svc.ensure_folder(MEMBER, "kk"))[0] == "p01"
    assert (await svc.ensure_folder(MEMBER, "contract"))[0] == "p02"
    assert d.folders == before and d.folders[pf]["parents"] == ["e-seed"]
    assert not hasattr(d, "move_file")  # the door has no move left to make


@pytest.mark.asyncio
async def test_a_missing_subfolder_is_created_once_inside_the_person_folder():
    d = FakeDrive()
    d.seed_person_folder()
    del d.folders["p02"]
    svc = _svc(d)
    first, _ = await svc.ensure_folder(MEMBER, "contract")
    again, _ = await svc.ensure_folder(MEMBER, "contract")
    assert first == again != "p02"
    assert d.folders[first] == {
        "id": first,
        "name": "02 Kontrak",
        "parents": ["pf-seed"],
        "appProperties": {},
    }


@pytest.mark.asyncio
async def test_a_member_without_a_folder_gets_one_in_their_entity_folder():
    d = FakeDrive()
    d.folders["e1"] = {"id": "e1", "name": "PT CONTOH", "parents": [ROOT], "appProperties": {}}
    fid, _ = await _svc(d, entity=" pt contoh ").ensure_folder(MEMBER, "ktp")
    person = d.folders[fid]["parents"][0]
    assert d.folders[fid]["name"] == "01 Dokumen Pribadi"
    assert d.folders[person]["parents"] == ["e1"]
    assert d.folders[person]["name"] == "Made Contoh"
    assert d.folders[person]["appProperties"] == {hd.MEMBER_PROP: MEMBER}


@pytest.mark.asyncio
@pytest.mark.parametrize("entity", ["PT Belum Ada", "", "   "])
@pytest.mark.parametrize("fallback_exists", [True, False])
async def test_an_entity_hr_has_no_folder_for_goes_to_the_fallback_folder(entity, fallback_exists):
    d = FakeDrive()
    if fallback_exists:
        d.folders["fb"] = {
            "id": "fb",
            "name": "_PT BELUM JELAS",
            "parents": [ROOT],
            "appProperties": {},
        }
    fid, _ = await _svc(d, entity=entity).ensure_folder(MEMBER, "ktp")
    person = d.folders[fid]["parents"][0]
    fallback = [f for f in d.folders.values() if f["name"] == "_PT BELUM JELAS"]
    assert len(fallback) == 1 and fallback[0]["parents"] == [ROOT]
    assert d.folders[person]["parents"] == [fallback[0]["id"]]
    assert not any(f["name"] == "PT BELUM ADA" for f in d.folders.values())  # never an entity


@pytest.mark.asyncio
async def test_two_folders_for_one_member_is_a_drive_error_not_a_guess():
    d = FakeDrive()
    for i in ("a", "b"):
        d.folders[i] = {
            "id": i,
            "name": "x",
            "parents": [ROOT],
            "appProperties": {hd.MEMBER_PROP: MEMBER},
        }
    with pytest.raises(HRDocError) as exc:
        await _svc(d).ensure_folder(MEMBER, "ktp")
    assert exc.value.code is HRDocCode.DRIVE_UNAVAILABLE
    assert len(d.folders) == 2  # nothing created beside them


# ── upload flow ──

DOCS = {
    k: {"present": False, "file_id": None}
    for k in ("ktp", "kk", "npwp", "bpjs_kes", "bpjs_tk", "contract")
}
ACTOR = "zero@balizero.com"


async def _up(svc: HRDocumentService, **kw: Any) -> dict[str, Any]:
    return await svc.upload(
        actor_email=ACTOR,
        member_id=MEMBER,
        email="dea@balizero.com",
        slot=kw.get("slot", "ktp"),
        data=b"%PDF-1.7",
        mime="application/pdf",
        ext="pdf",
        today=date(2026, 11, 12),
    )


def _step(verified: str | None) -> AsyncMock:
    return AsyncMock(return_value=(verified, DOCS))


@pytest.mark.asyncio
async def test_upload_title_properties_and_result():
    d = FakeDrive()
    svc = _svc(d)
    svc._db_step = _step(None)  # type: ignore[method-assign]
    res = await _up(svc)
    f = d.files[next(iter(d.files))]
    assert d.folders[f["parent"]]["name"] == "01 Dokumen Pribadi"
    assert f["name"] == "KTP - Made Contoh - 2026-11-12.pdf"
    assert f["appProperties"] == {hd.MEMBER_PROP: MEMBER, hd.SLOT_PROP: "ktp"}
    assert f["mime"] == "application/pdf"
    assert res == {"slot": "ktp", "documents": DOCS}  # N5: no `previous`, no file id of the past
    assert svc._db_step.await_args.kwargs["actor_email"] == ACTOR
    assert svc._db_step.await_args.kwargs["new_id"] in d.files


@pytest.mark.asyncio
async def test_a_verified_previous_upload_of_the_same_slot_is_trashed_by_its_listing_id():
    d = FakeDrive()
    d.seed_person_folder()
    d.add_file("prevfile12345", slot="kk")
    svc = _svc(d)
    svc._db_step = _step("prevfile12345")  # type: ignore[method-assign]
    await _up(svc, slot="kk")
    assert d.trashed == ["prevfile12345"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "kind",
    [
        "folder",
        "other_slot",
        "other_subfolder",
        "other_folder",
        "foreign",
        "other_member",
        "trashed",
        "bad_mime",
        "gone",
    ],
)
async def test_a_verified_previous_that_the_listing_does_not_return_is_kept(kind):
    d = FakeDrive()
    pf = d.seed_person_folder()
    d.folders["other-folder"] = {
        "id": "other-folder",
        "name": "z",
        "parents": [ROOT],
        "appProperties": {},
    }
    if kind == "folder":  # a folder id as the proof id: it carries nz_hr_member too
        d.files["prevfile12345"] = {
            "name": "f",
            "parent": "p01",
            "mime": "application/vnd.google-apps.folder",
            "appProperties": {hd.MEMBER_PROP: MEMBER, hd.SLOT_PROP: "kk"},
        }
    elif kind == "other_slot":
        d.add_file("prevfile12345", slot="ktp")
    elif kind == "other_subfolder":  # a kk file HR filed under 02 Kontrak stays where it is
        d.add_file("prevfile12345", slot="kk", parent="p02")
    elif kind == "other_folder":
        d.add_file("prevfile12345", slot="kk", parent="other-folder")
    elif kind == "foreign":
        d.add_file("prevfile12345", member=None, slot=None)
    elif kind == "other_member":
        d.add_file("prevfile12345", member="someone-else", slot="kk")
    elif kind == "trashed":
        d.add_file("prevfile12345", slot="kk")
        d.files["prevfile12345"]["trashed"] = True
    elif kind == "bad_mime":
        d.add_file("prevfile12345", slot="kk", mime="text/html")
    svc = _svc(d)
    svc._db_step = _step("prevfile12345")  # type: ignore[method-assign]
    await _up(svc, slot="kk")
    assert d.trashed == [] and pf in d.folders


@pytest.mark.asyncio
async def test_an_unverified_previous_makes_no_drive_call_at_all():
    d = FakeDrive()
    d.seed_person_folder()
    d.add_file("somefile12345", slot="kk")
    svc = _svc(d)
    svc._db_step = _step(None)  # the DB step returns a previous ONLY when it was verified
    await _up(svc, slot="kk")
    assert d.trashed == [] and getattr(d, "listed", []) == []


@pytest.mark.asyncio
async def test_db_failure_trashes_the_new_file_and_raises():
    d = FakeDrive()
    svc = _svc(d)
    svc._db_step = AsyncMock(side_effect=HRDocError(HRDocCode.DB_ERROR))  # type: ignore[method-assign]
    with pytest.raises(HRDocError) as exc:
        await _up(svc)
    assert exc.value.code is HRDocCode.DB_ERROR
    assert len(d.trashed) == 1 and d.trashed[0] in d.files


@pytest.mark.asyncio
async def test_drive_upload_error_is_a_fixed_code_without_the_message():
    d = FakeDrive()
    d.fail_upload = True
    svc = _svc(d)
    svc._db_step = AsyncMock()  # type: ignore[method-assign]
    with pytest.raises(HRDocError) as exc:
        await _up(svc)
    assert exc.value.code is HRDocCode.DRIVE_UNAVAILABLE
    assert "Contoh" not in str(exc.value) and exc.value.__cause__ is None
    svc._db_step.assert_not_awaited()


@pytest.mark.asyncio
async def test_remove_trashes_the_verified_file_only_and_an_unverified_one_touches_nothing():
    d = FakeDrive()
    d.seed_person_folder()
    d.add_file("fileid1234567", slot="kk")
    svc = _svc(d)
    svc._db_step = _step("fileid1234567")  # type: ignore[method-assign]
    res = await svc.remove(actor_email=ACTOR, member_id=MEMBER, email="e", slot="kk")
    assert res == {"slot": "kk", "documents": DOCS} and d.trashed == ["fileid1234567"]
    d.trashed.clear()
    d.listed = []
    svc._db_step = _step(None)  # legacy / unverified: the slot is cleared, Drive is not called
    await svc.remove(actor_email=ACTOR, member_id=MEMBER, email="e", slot="kk")
    assert d.trashed == [] and d.listed == []


@pytest.mark.asyncio
async def test_a_contract_upload_lands_in_02_and_trashes_only_the_previous_contract_there():
    d = FakeDrive()
    d.seed_person_folder()
    d.add_file("oldcontract12", slot="contract", parent="p02")
    svc = _svc(d)
    svc._db_step = _step("oldcontract12")  # type: ignore[method-assign]
    await _up(svc, slot="contract")
    new = [f for fid, f in d.files.items() if fid != "oldcontract12"]
    assert [f["parent"] for f in new] == ["p02"] and d.trashed == ["oldcontract12"]


@pytest.mark.asyncio
async def test_a_remove_without_the_slot_subfolder_trashes_nothing_and_creates_nothing():
    d = FakeDrive()
    d.seed_person_folder()
    del d.folders["p01"]
    d.add_file("fileid1234567", slot="kk", parent="pf-seed")
    before = dict(d.folders)
    svc = _svc(d)
    svc._db_step = _step("fileid1234567")  # type: ignore[method-assign]
    await svc.remove(actor_email=ACTOR, member_id=MEMBER, email="e", slot="kk")
    assert d.trashed == [] and getattr(d, "listed", []) == [] and d.folders == before


@pytest.mark.asyncio
async def test_a_remove_with_two_tagged_folders_picks_neither_and_writes_into_neither():
    d = FakeDrive()
    d.seed_person_folder()
    d.folders["pf-two"] = {
        "id": "pf-two",
        "name": "x",
        "parents": [ROOT],
        "appProperties": {hd.MEMBER_PROP: MEMBER},
    }
    d.folders["q01"] = {
        "id": "q01",
        "name": hd.PERSONAL_FOLDER,
        "parents": ["pf-two"],
        "appProperties": {},
    }
    d.add_file("fileid1234567", slot="kk")
    before = dict(d.folders)
    svc = _svc(d)
    svc._db_step = _step("fileid1234567")  # type: ignore[method-assign]
    await svc.remove(actor_email=ACTOR, member_id=MEMBER, email="e", slot="kk")
    assert d.trashed == [] and getattr(d, "listed", []) == [] and d.folders == before
    assert list(d.files) == ["fileid1234567"]


@pytest.mark.asyncio
@pytest.mark.parametrize("unset", ["", "  \t"])
async def test_with_no_root_configured_the_door_is_unavailable_and_makes_no_drive_call(
    monkeypatch, unset
):
    monkeypatch.setattr(hd.settings, "hr_documents_drive_root_id", unset)
    d = FakeDrive()
    calls: list[str] = []
    for name in ("find_folder", "create_folder"):
        real = getattr(d, name)

        async def spy(*a, _n=name, _r=real, **k):
            calls.append(_n)
            return await _r(*a, **k)

        setattr(d, name, spy)
    with pytest.raises(HRDocError) as exc:
        await _svc(d).ensure_folder(MEMBER, "ktp")  # no tagged folder: needs the root
    assert exc.value.code is HRDocCode.DRIVE_UNAVAILABLE
    assert calls == [] and d.folders == {}


@pytest.mark.asyncio
@pytest.mark.parametrize("unset", ["", "  \t"])
async def test_with_no_root_configured_the_drive_client_is_never_built(monkeypatch, unset):
    from unittest.mock import patch

    monkeypatch.setattr(hd.settings, "hr_documents_drive_root_id", unset)
    with patch(
        "backend.services.integrations.service_account_drive_service.ServiceAccountDriveService"
    ) as built:
        with pytest.raises(RuntimeError):
            await hd.get_hr_drive_service()
    built.assert_not_called()


@pytest.mark.asyncio
async def test_the_drive_client_gets_the_root_stripped(monkeypatch):
    from unittest.mock import patch

    monkeypatch.setattr(hd.settings, "hr_documents_drive_root_id", " rootKaryawan01\n")
    with patch(
        "backend.services.integrations.service_account_drive_service.ServiceAccountDriveService"
    ) as built:
        await hd.get_hr_drive_service()
    assert built.call_args.kwargs["root_folder_id"] == "rootKaryawan01"


def test_slot_set_is_the_five_docs_plus_contract():
    assert hd.ALL_SLOTS == ("ktp", "kk", "npwp", "bpjs_kes", "bpjs_tk", "contract")
    assert set(hd.SLOT_LABELS) == set(hd.ALL_SLOTS)


# ── lock order: member, then context (same transaction), then the tree lock to create ──


@pytest.mark.asyncio
async def test_member_lock_then_context_then_tree_lock_only_to_create_a_person_folder():
    d = FakeDrive()
    svc = _svc(d)
    await svc.ensure_folder(MEMBER, "ktp")  # no folder yet: one is created
    assert [e for e in svc.db_pool.events if e != "x"] == ["lock:member", "context", "lock:tree"]
    tree = [(s, a) for s, a in svc.db_pool.sql if "hr_docs_tree" in s]
    assert tree == [("SELECT pg_advisory_xact_lock(hashtext('hr_docs_tree'))", ())]  # ONE key
    svc.db_pool.events.clear()
    await svc.ensure_folder(MEMBER, "kk")  # the tagged folder exists: no tree lock
    assert [e for e in svc.db_pool.events if e != "x"] == ["lock:member", "context"]


@pytest.mark.asyncio
async def test_the_entity_is_the_one_read_after_the_member_lock():
    d = FakeDrive()
    for fid, name in (("e1", "PT SATU"), ("e2", "PT DUA")):
        d.folders[fid] = {"id": fid, "name": name, "parents": [ROOT], "appProperties": {}}
    svc = _svc(d, entity="PT Satu")
    # the entity changed BEFORE this request got the member lock: the read after it decides
    svc.db_pool.row = {"full_name": "Made Contoh", "employee_id": 1, "entity": "PT Dua"}
    fid, ctx = await svc.ensure_folder(MEMBER, "ktp")
    assert ctx.entity == "PT Dua"
    assert d.folders[d.folders[fid]["parents"][0]]["parents"] == ["e2"]


@pytest.mark.asyncio
async def test_context_errors_surface_from_inside_the_lock():
    svc = _svc(FakeDrive())
    svc.db_pool.row = None
    with pytest.raises(HRDocError) as e1:
        await svc.ensure_folder(MEMBER, "ktp")
    assert e1.value.code is HRDocCode.NOT_FOUND
    svc.db_pool.row = {"full_name": "x", "employee_id": None, "entity": ""}
    with pytest.raises(HRDocError) as e2:
        await svc.ensure_folder(MEMBER, "ktp")
    assert e2.value.code is HRDocCode.HR_RECORD_REQUIRED


# ── nothing stored reaches the logs, Drive or a response ──

NIKISH = "3171234567890001"


def test_the_door_keeps_no_hash_and_no_audit_insert():
    assert not hasattr(hd, "value_sha") and not hasattr(hd, "_AUDIT_SQL")


@pytest.mark.asyncio
async def test_a_drive_error_while_trashing_is_swallowed_and_not_logged(caplog):
    d = FakeDrive()
    d.seed_person_folder()
    prev = "A" * 33

    async def boom(*_a, **_k):
        raise RuntimeError(f"drive says {prev} {NIKISH}")

    d.list_files_by_app_properties = boom  # type: ignore[method-assign]
    svc = _svc(d)
    svc._db_step = _step(prev)  # type: ignore[method-assign]
    with caplog.at_level(logging.DEBUG):
        res = await _up(svc)
    assert res["slot"] == "ktp"
    assert NIKISH not in caplog.text and prev not in caplog.text


# ── commit outcome unknown ──


def _unknown(svc: HRDocumentService, verified: str | None, holds: bool | None) -> None:
    async def step(**kw: Any) -> None:
        kw["state"]["verified"] = verified
        raise HRDocError(HRDocCode.COMMIT_UNKNOWN)

    svc._db_step = step  # type: ignore[method-assign,assignment]
    svc._reconcile = AsyncMock(  # type: ignore[method-assign]
        return_value=(holds, DOCS if holds is not None else None)
    )


@pytest.mark.asyncio
async def test_commit_unknown_and_the_write_landed_is_a_success_and_trashes_ours():
    d = FakeDrive()
    d.seed_person_folder()
    d.add_file("oldfile12345", slot="ktp")
    svc = _svc(d)
    _unknown(svc, "oldfile12345", True)
    res = await _up(svc)
    assert res == {"slot": "ktp", "documents": DOCS}
    assert d.trashed == ["oldfile12345"]  # the NEW file was not trashed


@pytest.mark.asyncio
async def test_commit_unknown_and_the_write_did_not_land_trashes_the_new_file():
    d = FakeDrive()
    svc = _svc(d)
    _unknown(svc, None, False)
    with pytest.raises(HRDocError):
        await _up(svc)
    assert len(d.trashed) == 1 and d.trashed[0] in d.files


@pytest.mark.asyncio
async def test_commit_unknown_and_unverifiable_leaves_the_upload_in_place():
    d = FakeDrive()
    svc = _svc(d)
    _unknown(svc, None, None)
    with pytest.raises(HRDocError):
        await _up(svc)
    assert d.trashed == []


@pytest.mark.asyncio
async def test_a_certain_rollback_still_compensates():
    d = FakeDrive()
    svc = _svc(d)
    svc._db_step = AsyncMock(side_effect=HRDocError(HRDocCode.LOCK_TIMEOUT))  # type: ignore[method-assign]
    with pytest.raises(HRDocError):
        await _up(svc)
    assert len(d.trashed) == 1


@pytest.mark.asyncio
async def test_reconcile_failing_to_read_never_returns_a_null_map_as_success():
    """The map comes from the reconciliation read itself: when that read fails the upload raises,
    it never reports success with `documents: None`."""
    d = FakeDrive()
    svc = _svc(d)

    async def step(**kw: Any) -> None:
        raise HRDocError(HRDocCode.COMMIT_UNKNOWN)

    class _Broken:
        def acquire(self) -> Any:
            raise RuntimeError("pool down")

    svc._db_step = step  # type: ignore[method-assign,assignment]
    svc.db_pool = _Broken()  # type: ignore[assignment]
    with pytest.raises(HRDocError):
        await _up(svc)


class _TxConn:
    """A connection whose transaction is driven by start/commit/rollback, as in _db_step."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def transaction(self) -> _TxConn:
        return self

    async def start(self) -> None:
        self.calls.append("start")

    async def commit(self) -> None:
        self.calls.append("commit")

    async def rollback(self) -> None:
        self.calls.append("rollback")

    async def execute(self, sql: str, *a: Any) -> None:
        self.calls.append("lock:member" if "hr_docs_folder" in sql else "set")

    async def fetchrow(self, sql: str, *a: Any) -> Any:
        self.calls.append("read")
        return None  # no HR record: the step stops right after reading the slot


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "folder_check,code,read",
    [
        ("p01", HRDocCode.HR_RECORD_REQUIRED, True),
        ("elsewhere00", HRDocCode.DRIVE_UNAVAILABLE, False),
    ],
)
async def test_the_commit_step_reads_the_slot_only_when_the_upload_folder_is_still_ours(
    monkeypatch, folder_check, code, read
):
    d = FakeDrive()
    d.seed_person_folder()
    conn = _TxConn()

    class Pool:
        @asynccontextmanager
        async def acquire(self):
            yield conn

    monkeypatch.setattr(hd.HRService, "lock_visible_person", AsyncMock(return_value=True))
    svc = HRDocumentService(Pool(), d)
    with pytest.raises(HRDocError) as exc:
        await svc._db_step(
            actor_email=ACTOR,
            member_id=MEMBER,
            email="a@example.com",
            slot="ktp",
            new_id="newfile0001",
            folder_check=folder_check,
        )
    assert exc.value.code is code
    assert ("read" in conn.calls) is read
    assert conn.calls[:3] == ["start", "set", "lock:member"]  # checked under the member lock
    assert "commit" not in conn.calls and conn.calls[-1] == "rollback"
