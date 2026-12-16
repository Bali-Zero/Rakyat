"""Automatic staff and Drive permit routing. The data is synthetic."""

from datetime import date
from unittest.mock import AsyncMock

import pytest

from backend.tests.unit.services.crm.test_permit_evidence import CATALOGUE


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("dtype", "filename"),
    [
        ("visa", "scan.pdf"),
        ("itk", "scan.pdf"),
        ("visa D12", "scan.pdf"),
        ("ITKD122B15", "scan.pdf"),
        ("EITASE28A", "form.pdf"),
        ("re_entry_permit E28A", "scan.pdf"),
        ("Multiple Exit Re-Entry Permit", "scan.pdf"),
        ("Izin Tinggal Tetap", "scan.pdf"),
        ("other", "ElectronicVisaD12.png"),
        ("family_document", "MERP.pdf"),
        ("profile_document", "D12.png"),
        ("ITK - 180 days", "scan.pdf"),
        ("e visa D12", "scan.pdf"),
        ("visa", "passport attachment.pdf"),
        ("IMK", "scan.pdf"),
        ("e-visa", "scan.pdf"),
        ("", "ITK 123.pdf"),
        ("", "IMK-2026.pdf"),
        ("ITAS", "scan.jpg"),
        ("MERP", "scan.pdf"),
        ("Investor KITAS", "scan.pdf"),
        ("Kartu Izin Tinggal Terbatas", "scan.pdf"),
        ("Kartu Ijin Tinggal Tetap", "scan.pdf"),
        ("Investor Visa Example", "scan.pdf"),
        ("Working Visa Researcher", "scan.pdf"),
        ("Family Visa Example", "scan.pdf"),
        ("Repatriation Visa 2 Tahun", "scan.pdf"),
        ("EITAS 2 years", "scan.pdf"),
        ("Electronic Visa", "scan.pdf"),
        ("evoa", "scan.pdf"),
        ("E28A - Investor KITAS", "scan.pdf"),
        ("C1", "paper.pdf"),
        ("D12StayPermit", "paper.pdf"),
        ("E28ALimitedStayPermit", "paper.pdf"),
        ("D12ElectronicVisa", "paper.pdf"),
        ("other", "copy-2026_stay_permit.pdf"),
        ("Visit Visa", "paper.pdf"),
        ("VisaKunjungan", "paper.pdf"),
        ("Kartu Visa Tinggal Terbatas", "paper.pdf"),
        ("Residence Permit", "paper.pdf"),
        ("other", "C1 tourist.pdf"),
        ("other", "scan-E28A.pdf"),
        ("document", "D122B15 copy.pdf"),
        ("", "F4.pdf"),
        ("misc_document", "F1.pdf"),
    ],
)
async def test_dispatches_without_content_classifier(monkeypatch, dtype, filename):
    from backend.app.routers import crm_enhanced
    from backend.services.documents.ocr_dispatcher_service import dispatch_ocr_by_folder

    handler = AsyncMock(return_value={"success": True})
    classifier = AsyncMock(side_effect=AssertionError("wrong path"))
    monkeypatch.setattr(crm_enhanced, "_auto_ocr_visa", handler)
    monkeypatch.setattr(crm_enhanced, "_auto_classify_content", classifier)
    result = await dispatch_ocr_by_folder(AsyncMock(), 42, "file-42", "misc", filename, 9, dtype)
    assert result["handler"] == "visa"
    handler.assert_awaited_once()
    assert handler.await_args.kwargs == {"manual": False}
    classifier.assert_not_awaited()


def test_profile_attention_understands_stay_permits_and_reentry():
    from backend.services.crm.client_attention import build_client_attention

    def document(number, kind, value):
        return {
            "id": number,
            "document_type": "visa",
            "status": "active",
            "expiry_date": date(2027, 1, 13),
            "issue_date": date(2026, 11, 12),
            "ocr_extracted_data": {
                "raw_response": {"visa_type": value, "visa_index": value, "permit_kind": kind}
            },
        }

    def items(*docs):
        return build_client_attention(
            client={"id": 42},
            family_members=[],
            documents=docs,
            company_links=[],
            lkpm_reports=[],
            company_documents=[],
            today=date(2026, 12, 16),
            catalogue=CATALOGUE,
        )["attention"]

    itk = document(1, "itk", "D122B15")
    imk = document(2, "imk", "E28A")
    assert items(itk, imk) == []  # no phantom grant with "ITK missing"
    stay = document(3, "itas", "E28A2C11")
    (alert,) = items(imk, stay)
    assert alert["document_id"] == 3 and alert["code"] == "E28A"
    assert "Investor KITAS" in alert["label"]
    assert items(dict(stay, subfolder="Previous Visa")) == []
    assert items(dict(stay, subfolder=" previous visa ")) == []

    for category in ("e_visa", "D12", "kitas"):
        upload = {
            "id": 4,
            "document_type": category,
            "status": "active",
            "expiry_date": date(2027, 1, 20),
        }
        assert items(upload)  # legacy evidence is still usable
        for pending in (
            dict(upload, permit_tracked=True, permit_reading=True),
            dict(upload, permit_tracked=True, ocr_status="review"),
        ):
            assert items(pending) == []
            assert items(stay, pending) == [alert]
            retained = items(dict(pending, permit_preexisting_expiry=True))
            if category == "kitas":
                assert retained == items(upload)
            else:
                assert retained == []


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("KITAP_2026.pdf", "kitap"),
        ("ITAP_2026.png", "kitap"),
        ("ITAS_2026.pdf", "kitas"),
        ("EITASE28A.pdf", "kitas"),
        ("MERP.jpg", "imk"),
        ("IMK E28A.pdf", "imk"),
        ("Re-entry Permit.png", "imk"),
        ("Izin Masuk Kembali.pdf", "imk"),
        ("Izin Tinggal Tetap.jpg", "kitap"),
        ("ITKD122B15.png", "itk"),
        ("D122B15.pdf", "visa"),
        ("C1.pdf", "visa"),
        ("F4.pdf", "visa"),
        ("Visit Stay Permit.jpg", "itk"),
        ("2026_stay_permit.pdf", "visa"),
        ("ElectronicStayPermit.pdf", "visa"),
        ("support_D12.pdf", "visa"),
    ],
)
def test_drive_registration_uses_the_same_permit_family(filename, expected):
    from backend.app.routers.admin_drive_health import _infer_type, _is_schema_compliant
    from backend.services.crm.drive_poll_service import _infer_document_type

    assert _is_schema_compliant(filename)[0] == "immigration"
    assert _infer_type(filename) == _infer_document_type(filename, "01_Immigration") == expected


@pytest.mark.parametrize(
    "filename,dtype,category",
    [
        ("NPWP_2026_A4.pdf", "npwp", "pma"),
        ("PPort-D12.pdf", "passport", "personal"),
        ("front_C1_PPORT_2.pdf", "passport", "personal"),
        ("NIB_C1_company.pdf", "nib", "pma"),
        ("Akta_A1_2026.pdf", "akta", "pma"),
        ("SPT_1770_A4.pdf", "spt", "tax"),
        ("LKPM_Q1_B2.pdf", "lkpm", "tax"),
        ("visa_sponsor_nib.pdf", "nib", "pma"),
        ("D12 payment receipt.pdf", "other", None),
        ("KITAS_invoice_2026.pdf", "other", None),
        ("E28A_sponsor_letter.pdf", "other", None),
    ],
)
def test_competing_filename_evidence(filename, dtype, category):
    from backend.app.routers.admin_drive_health import _infer_type, _is_schema_compliant
    from backend.services.crm.drive_poll_service import _infer_document_type
    from backend.services.crm.permit_label import permit_upload_bucket

    assert permit_upload_bucket(filename, filename=True) is None
    assert _infer_document_type(filename, "01_Immigration") == _infer_type(filename) == dtype
    assert _is_schema_compliant(filename)[0] == category


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "dtype,filename,expected",
    [
        ("other", "NPWP_A4.pdf", "npwp"),
        ("other", "PPORT_D12.pdf", "passport"),
        ("profile document", "NIB_C1_company.pdf", "nib"),
        ("unknown", "visa_sponsor_nib.pdf", "nib"),
        ("other", "D12 payment receipt.pdf", None),
        ("visa", "D12_invoice.pdf", None),
        ("other", "E28A_sponsor_letter.pdf", None),
    ],
)
async def test_competing_evidence_never_dispatches_visa(monkeypatch, dtype, filename, expected):
    from backend.app.routers import crm_enhanced as route
    from backend.services.documents import ocr_dispatcher_service as dispatcher

    for name in ("nib", "npwp", "visa", "passport"):
        monkeypatch.setattr(route, "_auto_ocr_" + name, AsyncMock(return_value={"success": True}))
    monkeypatch.setattr(
        route,
        "_auto_classify_content",
        AsyncMock(side_effect=AssertionError("unexpected classification")),
    )
    monkeypatch.setattr(dispatcher, "_kg_link_after_ocr", AsyncMock())
    result = await dispatcher.dispatch_ocr_by_folder(
        AsyncMock(), 42, "file-test-01", "misc", filename, 9, dtype
    )
    assert result.get("handler") == expected
    route._auto_ocr_visa.assert_not_awaited()
    route._auto_classify_content.assert_not_awaited()
