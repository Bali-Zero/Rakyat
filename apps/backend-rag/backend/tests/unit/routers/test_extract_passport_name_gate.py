"""POST /extract-passport-enhanced, persist mode: a name far from the record's asks first.

Synthetic names only. The OCR (httpx and the JSON reader) and the pool are doubles: nothing reaches
Ollama, the Pro OCR service or a database. The real-PostgreSQL proof of the confirmation row is in
backend/tests/routers/test_extract_passport_name_gate_postgres.py.
"""

from __future__ import annotations

import json
import logging
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

import backend.app.routers.crm_clients_documents as ccd
from backend.app.dependencies import get_current_user, get_database_pool

RECORD = "Maria Ivanova"
FAR_READ = "Elena Petrova"
USER = {"id": "u", "role": "admin", "email": "Zz-Staff@Example.com"}
URL = "/api/crm/clients/extract-passport-enhanced"
MESSAGE = (
    "The name on the passport is very different from the client's name: "
    "nothing was saved. Confirm to save it anyway."
)


class _Ctx:
    def __init__(self, conn: AsyncMock) -> None:
        self.conn = conn

    async def __aenter__(self) -> AsyncMock:
        return self.conn

    async def __aexit__(self, *a: Any) -> None:
        return None


def _pool(
    record_name: str | None, record_birthplace: str | None = None
) -> tuple[MagicMock, AsyncMock]:
    conn = AsyncMock()
    conn.fetchval = AsyncMock(return_value=record_birthplace)
    conn.transaction = MagicMock(return_value=_Ctx(conn))
    conn.fetchrow = AsyncMock(return_value={"full_name": record_name})
    pool = MagicMock()
    pool.acquire = MagicMock(return_value=_Ctx(conn))
    return pool, conn


class _Ocr:
    """Doubles the whole reading: httpx (no PASSPORT_OCR_URL, so the Ollama post) and the parser."""

    def __init__(self, name: str | None, birthplace: str | None = None) -> None:
        self.runs = 0
        self.extracted = {
            "full_name": name,
            "passport_number": "ZZ0000001",
            "date_of_birth": "1990-05-17",
            "nationality": "Testland",
            "gender": "F",
            "confidence": 0.9,
        }
        if birthplace:
            self.extracted["birthplace"] = birthplace
        reply = MagicMock(status_code=200)
        reply.json.return_value = {"response": "{}"}
        self.http = AsyncMock()

        async def post(*args: Any, **kwargs: Any) -> MagicMock:
            self.runs += 1
            return reply

        self.http.post = post
        self.http.__aenter__ = AsyncMock(return_value=self.http)
        self.http.__aexit__ = AsyncMock(return_value=False)

    def patches(self) -> list[Any]:
        return [
            patch("httpx.AsyncClient", return_value=self.http),
            patch.object(ccd, "extract_json_from_llm_response", return_value=dict(self.extracted)),
            patch.object(ccd, "verify_client_access", new=AsyncMock(return_value=(True, None))),
            patch.object(ccd, "invalidate_cache", new=AsyncMock()),
        ]


@pytest.fixture(autouse=True)
def _no_pro_ocr(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PASSPORT_OCR_URL", raising=False)
    monkeypatch.delenv("PASSPORT_OCR_TOKEN", raising=False)


async def _call(
    record_name: str | None,
    read_name: str | None,
    *,
    confirm: bool | None = None,
    client_id: int | None = 7,
    read_birthplace: str | None = None,
    record_birthplace: str | None = None,
    read_parts: dict[str, str] | None = None,
) -> tuple[Any, AsyncMock, _Ocr]:
    pool, conn = _pool(record_name, record_birthplace)
    ocr = _Ocr(read_name, read_birthplace)
    ocr.extracted.update(read_parts or {})
    kwargs: dict[str, Any] = {}
    if confirm is not None:
        kwargs["confirm_name_mismatch"] = confirm
    request = ccd.PassportPreviewRequest(
        image_base64="aGk=", mime_type="image/jpeg", client_id=client_id, **kwargs
    )
    for p in ocr.patches():
        p.start()
    try:
        out = await ccd.extract_passport_enhanced(request=request, current_user=USER, db_pool=pool)
    finally:
        patch.stopall()
    return out, conn, ocr


def _updates(conn: AsyncMock) -> list[Any]:
    return [c for c in conn.execute.await_args_list if "UPDATE clients" in c.args[0]]


def _activity(conn: AsyncMock) -> list[Any]:
    return [c for c in conn.execute.await_args_list if "INSERT INTO activity_log" in c.args[0]]


def _stored_ocr_data(call: Any) -> dict[str, Any]:
    return json.loads(call.args[1])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("record", "read", "warning_as_on_main"),
    [
        (RECORD, "Maria Elena Ivanova", True),  # extra middle name
        (RECORD, "IVANOVA MARIA", True),  # inverted order
        ("Maria Iván", "Maria Ivan", False),  # accent: the old ratio is 0.5, the warning stays
        ("Ivanova", "Maria Ivanova", False),  # a person with a single name (ratio 0.67)
        ("Maria Ivanova", "Ivanova", False),  # single name on the passport (ratio 0.67)
    ],
)
async def test_innocent_pairs_save_without_a_question(
    record: str, read: str, warning_as_on_main: bool
) -> None:
    out, conn, _ = await _call(record, read)
    assert out.success is True
    assert out.name_confirmation_required is False
    # name_match is the old ratio (>= 0.8), not the gate: the warning is as on main
    assert out.name_match is warning_as_on_main
    assert out.existing_full_name is None
    assert out.message == "Passport data extracted and saved successfully"
    assert len(_updates(conn)) == 1
    assert _activity(conn) == []
    assert "name_check" not in _stored_ocr_data(_updates(conn)[0])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("record", "read"),
    [
        ("Aleksandr Ivanov", "Aleksandra Ivanova"),
        ("Daniel Rossi", "Daniela Rossi"),
        ("Maria", "Maria Petrova"),
        ("Maria Ivanova", "Maria Elena Sofia Ivanova"),
        ("\u0418\u0432\u0430\u043d \u0418\u0432\u0430\u043d\u043e\u0432", "John Smith"),
    ],
)
async def test_a_near_but_different_name_is_saved_with_the_warning_as_on_main(
    record: str, read: str
) -> None:
    """Q45 (A): only far names ask; every other difference stays a warning, as before the gate."""
    out, conn, _ = await _call(record, read)
    assert out.success is True
    assert out.name_confirmation_required is False
    assert out.existing_full_name is None
    assert out.name_match is False  # the page shows "Name mismatch" on this
    assert out.message == "Passport data extracted and saved successfully"
    assert len(_updates(conn)) == 1
    assert _activity(conn) == []
    data = _stored_ocr_data(_updates(conn)[0])
    assert "name_check" not in data
    assert data["name_match_ratio"] < 0.8


@pytest.mark.asyncio
@pytest.mark.parametrize(("record", "read"), [(RECORD, FAR_READ), (FAR_READ, RECORD)])
async def test_far_names_write_nothing_and_ask(record: str, read: str) -> None:
    out, conn, _ = await _call(record, read)
    assert out.success is False
    assert out.name_confirmation_required is True
    assert out.name_match is False
    assert out.existing_full_name == record
    assert out.full_name == read
    assert out.passport_number == "ZZ0000001"
    assert out.date_of_birth == "1990-05-17"
    assert out.message == MESSAGE
    conn.execute.assert_not_awaited()  # not even passport_ocr_data


@pytest.mark.asyncio
async def test_a_reading_without_the_full_name_still_asks() -> None:
    """The OCR can fill surname and given names only: another person must not pass in silence."""
    parts = {"surname": "Petrova", "given_names": "Elena"}
    out, conn, _ = await _call(RECORD, None, read_parts=parts)
    assert (out.success, out.name_confirmation_required) == (False, True)
    assert out.full_name == "Elena Petrova"
    conn.execute.assert_not_awaited()
    same = {"surname": "Ivanova", "given_names": "Maria"}
    out, conn, _ = await _call(RECORD, None, read_parts=same)
    assert (out.success, out.name_confirmation_required) == (True, False)
    assert _updates(conn)


@pytest.mark.asyncio
async def test_confirmed_far_name_saves_and_records_who_confirmed() -> None:
    out, conn, _ = await _call(RECORD, FAR_READ, confirm=True)
    assert out.success is True
    assert out.name_confirmation_required is False
    assert out.name_match is False
    assert out.message == "Passport data extracted and saved successfully"
    updates = _updates(conn)
    assert len(updates) == 1
    raw = updates[0].args[1]
    data = json.loads(raw)
    check = data["name_check"]
    assert check["far"] is True
    assert check["confirmed_by"] == "zz-staff@example.com"
    assert check["confirmed_at"]
    for name in (RECORD, FAR_READ, "Maria", "Ivanova", "Elena", "Petrova"):
        assert name not in raw
    # the confirmation row is written in the same transaction, with no names in it
    rows = _activity(conn)
    assert len(rows) == 1
    args = rows[0].args
    assert args[1:4] == ("client", 7, "passport_name_mismatch_confirmed")
    assert args[4] == "zz-staff@example.com"
    for text in args[5:]:
        for name in ("Maria", "Ivanova", "Elena", "Petrova"):
            assert name not in text
    assert json.loads(args[6])["name_check"] == "far"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("record", "read"),
    [(RECORD, "Maria Elena Ivanova"), (RECORD, RECORD), ("Ivanova", RECORD)],
)
async def test_a_confirm_flag_on_a_near_pair_is_ignored(record: str, read: str) -> None:
    out, conn, _ = await _call(record, read, confirm=True)
    assert out.success is True
    assert out.name_confirmation_required is False
    assert len(_updates(conn)) == 1
    assert _activity(conn) == []
    assert "name_check" not in _stored_ocr_data(_updates(conn)[0])


@pytest.mark.asyncio
@pytest.mark.parametrize(("record", "read"), [("", "Maria Ivanova"), (RECORD, ""), (RECORD, None)])
async def test_an_empty_name_saves_as_before_with_no_comparison(
    record: str, read: str | None
) -> None:
    out, conn, _ = await _call(record, read)
    assert out.success is True
    assert out.name_match is None
    assert out.name_confirmation_required is False
    assert len(_updates(conn)) == 1
    assert _activity(conn) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("confirm", [None, True])
async def test_preview_mode_is_unchanged_with_the_flag(confirm: bool | None) -> None:
    out, conn, _ = await _call(RECORD, FAR_READ, confirm=confirm, client_id=None)
    assert out.success is True
    assert out.message == "Preview — fields extracted but not saved"
    assert out.name_match is None
    assert out.name_confirmation_required is False
    assert out.existing_full_name is None
    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("record_birthplace", "listed"),
    [(None, True), ("", True), ("  ", True), ("Testville", False)],
)
async def test_fields_written_lists_birthplace_only_when_it_was_filled(
    record_birthplace: str | None, listed: bool
) -> None:
    out, conn, _ = await _call(
        RECORD,
        FAR_READ,
        confirm=True,
        read_birthplace="Otherville",
        record_birthplace=record_birthplace,
    )
    assert out.success is True
    fields = json.loads(_activity(conn)[0].args[6])["fields_written"]
    assert ("birthplace" in fields) is listed
    assert "passport_number" in fields  # the other fields are listed as before
    assert len(_updates(conn)) == 1  # the UPDATE is unchanged: COALESCE keeps the value


@pytest.mark.asyncio
async def test_the_confirming_request_runs_the_ocr_again() -> None:
    """The browser sends no extracted field: every request reads the image and judges the names."""
    _, _, first = await _call(RECORD, FAR_READ)
    _, _, second = await _call(RECORD, FAR_READ, confirm=True)
    assert first.runs == 1
    assert second.runs == 1


@pytest.mark.asyncio
async def test_the_second_reading_is_judged_again() -> None:
    out, conn, _ = await _call(RECORD, "Maria Elena Ivanova", confirm=True)
    assert out.success is True
    assert _activity(conn) == []
    assert "name_check" not in _stored_ocr_data(_updates(conn)[0])


@pytest.mark.asyncio
async def test_a_failing_confirmation_row_raises_inside_the_transaction() -> None:
    pool, conn = _pool(RECORD)

    async def execute(sql: str, *args: Any) -> None:
        if "INSERT INTO activity_log" in sql:
            raise RuntimeError("insert failed")

    conn.execute = AsyncMock(side_effect=execute)
    ocr = _Ocr(FAR_READ)
    request = ccd.PassportPreviewRequest(
        image_base64="aGk=", client_id=7, confirm_name_mismatch=True
    )
    for p in ocr.patches():
        p.start()
    try:
        out = await ccd.extract_passport_enhanced(request=request, current_user=USER, db_pool=pool)
    finally:
        patch.stopall()
    assert out.success is False  # the route's generic failure answer
    assert conn.transaction.called  # UPDATE and row ran inside one transaction (rolled back by PG)


def _client(pool: MagicMock, user: dict[str, Any]) -> TestClient:
    app = FastAPI()
    app.include_router(ccd.router)
    app.dependency_overrides[get_database_pool] = lambda: pool
    app.dependency_overrides[get_current_user] = lambda: user
    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.parametrize("confirm", [False, True])
def test_a_user_without_write_access_is_refused_on_every_call(confirm: bool) -> None:
    pool, conn = _pool(RECORD)
    ocr = _Ocr(FAR_READ)
    deny = AsyncMock(side_effect=HTTPException(status_code=403, detail="Access denied"))
    with (
        patch("httpx.AsyncClient", return_value=ocr.http),
        patch.object(ccd, "verify_client_access", new=deny),
    ):
        response = _client(pool, {"email": "other@example.com", "role": "team"}).post(
            URL,
            json={
                "client_id": 7,
                "image_base64": "aGk=",
                "confirm_name_mismatch": confirm,
            },
        )
    assert response.status_code == 403
    assert deny.await_args.kwargs["write"] is True
    assert ocr.runs == 0
    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_no_log_record_carries_either_name(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    await _call(RECORD, FAR_READ)
    await _call(RECORD, FAR_READ, confirm=True)
    text = "\n".join(
        r.getMessage() + " " + repr(getattr(r, "__dict__", {})) for r in caplog.records
    )
    for name in ("Maria", "Ivanova", "Elena", "Petrova"):
        assert name not in text
