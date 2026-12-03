import base64
import hashlib
import hmac
import json
import secrets
import time
from datetime import date
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from backend.services.crm import issued_stay_delivery as stay
from backend.services.crm import issued_visa_delivery as visa
from backend.services.crm.issued_stay_fields import UnverifiedPermit, parse_stay_pdf


def pdf(lines: list[str]) -> bytes:
    # Valid, text-only PDF with one binary-independent synthetic official layout.
    from io import BytesIO

    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = PdfWriter()
    page = writer.add_blank_page(width=596, height=842)
    key = NameObject
    font = DictionaryObject(
        {
            key("/Type"): key("/Font"),
            key("/Subtype"): key("/Type1"),
            key("/BaseFont"): key("/Helvetica"),
        }
    )
    page[key("/Resources")] = DictionaryObject(
        {key("/Font"): DictionaryObject({key("/F1"): writer._add_object(font)})}
    )
    stream = DecodedStreamObject()
    stream.set_data(
        (
            "BT /F1 10 Tf 16 TL 36 793 Td "
            + " ".join("(" + line + ") Tj T*" for line in lines)
            + " ET"
        ).encode("ascii")
    )
    page[key("/Contents")] = writer._add_object(stream)
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def layout(kind: str = "itk") -> list[str]:
    return [
        "DIRECTORATE GENERAL OF IMMIGRATION",
        "VISIT STAY PERMIT" if kind == "itk" else "RE-ENTRY PERMIT",
        "Name: SAMPLE HOLDER",
        "PERMIT NUMBER: TEST00001",
        "STAY PERMIT EXPIRY: 14/05/2027",
        "STAY PERMIT INDEX: C12B14",
        "Place / Date of Birth: SYNTHETIC / 06-02-1980",
        "Passport Number: TEST12345",
        "DATE OF ISSUE: 05/11/2026",
    ]


@pytest.mark.parametrize("kind", ["itk", "imk"])
def test_official_fields_and_title(kind: str) -> None:
    raw = pdf(layout(kind))
    g = parse_stay_pdf(raw)
    assert g and (g["kind"], g["name"], g["birth_date"], g["issue_date"], g["expiry_date"]) == (
        kind,
        "SAMPLE HOLDER",
        "1980-02-06",
        "2026-11-05",
        "2027-05-14",
    )


@pytest.mark.parametrize("kind", ["itk", "imk"])
def test_legacy_ministry_header_and_numeric_city_date_are_itas_only(kind: str) -> None:
    lines = layout(kind)
    grant = parse_stay_pdf(pdf(lines + ["EXAMPLE CITY, 01-02-2025"]))
    assert grant and grant["issue_date"] == "2026-11-05"
    lines[0] = "KEMENTERIAN HUKUM DAN HAK ASASI MANUSIA"
    with pytest.raises(UnverifiedPermit, match="permit_title_unverified"):
        parse_stay_pdf(pdf(lines))
    lines.insert(1, "LIMITED STAY PERMIT")
    with pytest.raises(UnverifiedPermit, match="conflicting_titles"):
        parse_stay_pdf(pdf(lines))


def test_combined_itas_legacy_ministry_format() -> None:
    lines = layout()
    lines[0:2] = ["KEMENTERIAN HUKUM DAN HAK ASASI MANUSIA", "LIMITED STAY PERMIT"]
    lines[4] = "STAY/MULTIPLE ENTRIES PERMIT EXPIRY: 14/05/2027"
    lines[-1] = "EXAMPLE CITY, 05-11-2026"
    grant = parse_stay_pdf(pdf(lines))
    assert grant and grant["kind"] == "itas" and grant["issue_date"] == "2026-11-05"
    with pytest.raises(UnverifiedPermit, match="issue_date_unverified"):
        parse_stay_pdf(pdf(lines + ["DATE OF ISSUE: 01/02/2025"]))


def test_other_document_and_conflicting_fields() -> None:
    assert (
        parse_stay_pdf(pdf(["ORDINARY CORRESPONDENCE", "Please upload your stay permit."])) is None
    )
    with pytest.raises(UnverifiedPermit):
        parse_stay_pdf(pdf(layout() + ["Passport Number: TEST99999"]))
    with pytest.raises(UnverifiedPermit):
        parse_stay_pdf(pdf(layout()[1:]))
    with pytest.raises(UnverifiedPermit):
        parse_stay_pdf(pdf(layout()[:1] + ["RE-ENTRY PERMIT"] + layout()[1:]))


def test_itas_requires_printed_multiple_entries_expiry() -> None:
    lines = layout()
    lines[1] = "ELECTRONIC LIMITED STAY PERMIT"
    assert parse_stay_pdf(pdf(lines)) is None
    lines[4] = "STAY/MULTIPLE ENTRIES PERMIT EXPIRY: 14/05/2027"
    grant = parse_stay_pdf(pdf(lines))
    assert grant and (grant["kind"], grant["embedded_reentry"], grant["reentry_expiry_date"]) == (
        "itas",
        "multiple",
        "2027-05-14",
    )
    with pytest.raises(UnverifiedPermit):
        parse_stay_pdf(pdf(lines + ["MULTIPLE RE-ENTRY PERMIT EXPIRY: 15/05/2027"]))
    lines[4] = "STAY PERMIT EXPIRY: 14/05/2027"
    assert (
        parse_stay_pdf(pdf(lines + ["MULTIPLE RE-ENTRY PERMIT EXPIRY: 01/04/2027"]))[
            "reentry_expiry_date"
        ]
        == "2027-04-01"
    )
    with pytest.raises(UnverifiedPermit):
        parse_stay_pdf(pdf(lines + ["MULTIPLE RE-ENTRY PERMIT EXPIRY: 15/05/2027"]))
    lines[1] = "VISIT STAY PERMIT"
    with pytest.raises(UnverifiedPermit):
        parse_stay_pdf(pdf(lines + ["MULTIPLE RE-ENTRY PERMIT EXPIRY: 01/04/2027"]))


@pytest.mark.asyncio
async def test_combined_itas_links_only_the_stay_output(monkeypatch) -> None:
    conn = AsyncMock()
    conn.fetchrow.return_value = {
        "client_id": 2,
        "family_member_id": None,
        "status": "on_process",
        "payment_status": "paid",
        "code": "example",
    }
    slots = [
        {"key": key, "label": label, "document_id": None, "waiver_reason": None}
        for key, label in (
            ("stay", "e-ITAS — Limited Stay Permit"),
            ("reentry", "IMK — Re-entry Permit"),
        )
    ]
    monkeypatch.setattr(visa.final, "state", AsyncMock(return_value={"slots": slots}))
    monkeypatch.setattr(visa.final, "completed_company", AsyncMock(return_value=False))
    write = AsyncMock(return_value="slot_verified")
    monkeypatch.setattr(visa, "write_slot", write)
    assert (
        await stay.link_slot(conn, 1, (2, None), 3, {"kind": "itas"}, "sha", "test")
        == "slot_verified"
    )
    assert write.await_args.kwargs["key"] == "stay"


@pytest.mark.asyncio
async def test_foreign_group_cannot_use_even_a_valid_signed_pdf(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret = secrets.token_hex(32)
    monkeypatch.setenv("ISSUED_EVISA_GRANT_KEY", secret)
    monkeypatch.setenv("ISSUED_STAY_PERMIT_GROUP_SHA256", "b" * 64)
    raw = pdf(layout())
    body = json.dumps(
        {"group_hash": "a" * 64, "file_content": base64.b64encode(raw).decode(), "apply": False}
    ).encode()
    ts = str(int(time.time()))
    sig = hmac.new(
        secret.encode(),
        (
            "POST /api/crm/internal/stay-permits/reconcile\n"
            + ts
            + "."
            + hashlib.sha256(body).hexdigest()
        ).encode(),
        hashlib.sha256,
    ).hexdigest()
    req = Request(
        {
            "type": "http",
            "headers": [
                (b"x-issued-evisa-signature", sig.encode()),
                (b"x-issued-evisa-time", ts.encode()),
            ],
        },
        AsyncMock(return_value={"type": "http.request", "body": body}),
    )
    with pytest.raises(HTTPException) as err:
        await visa.signed_pdf(req, stay.Instruction, "ISSUED_STAY_PERMIT_GROUP_SHA256")
    assert err.value.status_code == 403


@pytest.mark.asyncio
async def test_verified_holder_and_unique_case_only(monkeypatch: pytest.MonkeyPatch) -> None:
    g = parse_stay_pdf(pdf(layout()))
    assert g
    card = {
        "cid": 11,
        "fid": 7,
        "name": g["name"],
        "passport": g["passport"],
        "scan": None,
        "dob": date(1980, 2, 6),
        "dob2": None,
    }
    conn = AsyncMock()
    monkeypatch.setattr(stay, "receipt_owners", AsyncMock(return_value=set()))
    monkeypatch.setattr(stay, "registry_owners", AsyncMock(return_value=set()))
    conn.fetch.return_value = [card]
    owner = await stay.subject(conn, g)
    assert owner == (11, 7)
    for other in (
        [card, dict(card, cid=13)],
        [dict(card, dob=date(1980, 2, 7))],
        [dict(card, name="OTHER HOLDER")],
    ):
        conn.fetch.return_value = other
        with pytest.raises(visa.Hold):
            await stay.subject(conn, g)
    conn.fetch.side_effect = None
    case = {
        "id": 12,
        "indexes": ["C1"],
        "code": "visa_c1_tourism",
        "status": "on_process",
        "started": date(2026, 1, 1),
        "ended": None,
    }
    conn.fetch.return_value = [case]
    assert await stay.case_for(conn, owner, g) == 12
    conn.fetch.return_value.append({**case, "id": 13, "code": "ext_c1_tourism", "indexes": []})
    assert await stay.case_for(conn, owner, g) is None
    conn.fetch.return_value = [{**case, "status": "completed", "ended": date(2026, 2, 5)}]
    assert await stay.case_for(conn, owner, g) is None


@pytest.mark.asyncio
async def test_existing_drive_issuance_under_other_bytes_is_adopted() -> None:
    raw = pdf(layout())
    other = raw + b"\n"
    g = parse_stay_pdf(raw)
    assert g
    sha = visa.digest(other)
    drive = MagicMock()
    drive.service.files.return_value.list.return_value.execute.return_value = {
        "files": [{"id": "original", "sha256Checksum": sha, "size": len(other)}]
    }
    drive.download_file_content = AsyncMock(return_value=other)
    assert await stay.find_original(drive, "synthetic-folder", g, visa.digest(raw)) == (
        "original",
        sha,
    )


@pytest.mark.asyncio
async def test_receipt_proves_same_holder_only_with_both_original_bindings() -> None:
    grant = parse_stay_pdf(pdf(layout()))
    assert grant
    known = {
        **grant,
        "visa_type": "C1",
        "visa_number": "TESTVISA",
        "reference": "TESTREF",
        "issue_date": "2026-10-01",
    }
    row = {
        "client_id": 9,
        "family_member_id": 3,
        "issue_date": date(2026, 10, 1),
        "printed": {
            "visa_type": "C1",
            "visa_number": "TESTVISA",
            "application_reference": "TESTREF",
        },
        "emission_key": visa.token(known, ("visa_number", "reference", "passport")),
        "holder_binding": visa.token(known, ("name", "birth_date", "visa_type", "issue_date")),
    }
    conn = AsyncMock()
    conn.fetch.return_value = [row]
    assert await stay.receipt_owners(conn, grant) == {(9, 3)}
    for field, other in (
        ("name", "OTHER HOLDER"),
        ("birth_date", "1981-01-01"),
        ("passport", "OTHERPASS"),
    ):
        assert not await stay.receipt_owners(conn, {**grant, field: other})


@pytest.mark.asyncio
async def test_saved_original_proves_one_practice_and_rejects_a_sibling() -> None:
    conn = AsyncMock()
    row = {
        "practice_id": 18,
        "client_id": 9,
        "family_member_id": 3,
        "case_client": 9,
        "case_member": 3,
        "status": "completed",
    }
    conn.fetch.return_value = [row]
    assert await stay.case_for(conn, (9, 3), {}, "fixture-file") == 18
    for other in ([dict(row, case_member=4)], [row, dict(row, practice_id=19)]):
        conn.fetch.return_value = other
        with pytest.raises(visa.Hold):
            await stay.case_for(conn, (9, 3), {}, "fixture-file")


@pytest.mark.asyncio
async def test_non_entry_slot_uses_its_own_workflow_issue_date(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The canonical helper rejects supplying an e-Visa issue date on an ITK slot.
    final = visa.final
    view = {
        "slots": [
            {
                "key": "document_2",
                "label": "ITK",
                "document_id": None,
                "waiver_reason": None,
                "issued_on": None,
            }
        ],
        "bonus_slot": "electronic_visa",
    }
    conn = AsyncMock()
    conn.fetchval.return_value = 7
    monkeypatch.setattr(final, "state", AsyncMock(return_value=view))
    monkeypatch.setattr(final, "completed_company", AsyncMock(return_value=False))
    for method in ("check_fingerprint", "apply_document_milestone", "audit", "lock_slot_documents"):
        monkeypatch.setattr(final, method, AsyncMock())
    monkeypatch.setattr(final, "proof_kind", lambda _: None)
    outcome = await visa.write_slot(
        conn,
        {"id": 1, "code": "visa_c1_tourism", "status": "on_process", "payment_status": "paid"},
        7,
        {"issue_date": "2026-01-02"},
        "f" * 64,
        "fixture",
        key="document_2",
    )
    assert outcome == "slot_verified"
    assert conn.fetchval.await_args.args[-1] is None
    final.apply_document_milestone.assert_awaited_once()


def test_unreadable_pdf_is_a_stable_hold_and_imk_has_a_canonical_label() -> None:
    from backend.services.crm.permit_label import resolve_permit_label

    with pytest.raises(UnverifiedPermit):
        parse_stay_pdf(b"%PDF-broken")
    label = resolve_permit_label("imk", {"raw_response": {"visa_number": "TESTPERMIT"}})
    assert label and label["permit_family"] == "merp"


@pytest.mark.asyncio
async def test_attested_page_requires_exact_card_name_and_current_source(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    grant = parse_stay_pdf(pdf(layout()))
    assert grant
    conn = AsyncMock()
    conn.fetch.return_value = []
    conn.fetchrow.return_value = {
        "name": grant["name"],
        "dob": None,
        "dob2": None,
        "passport": None,
        "scan": None,
    }
    for name in ("receipt_owners", "registry_owners"):
        monkeypatch.setattr(stay, name, AsyncMock(return_value=set()))
    page = stay.PassportPage(client_id=7, document_id=8, md5="b" * 32)
    verify = AsyncMock(return_value=True)
    monkeypatch.setattr(visa, "canonical_passport_page", verify)
    assert await stay.subject(conn, grant, page, object()) == (7, None)
    conn.fetchrow.return_value = {**conn.fetchrow.return_value, "name": "DIFFERENT PERSON"}
    with pytest.raises(visa.Hold):
        await stay.subject(conn, grant, page, object())
    verify.return_value = False
    with pytest.raises(visa.Hold, match="passport_source_changed"):
        await stay.subject(conn, grant, page, object())
