"""Passive permit selection and existing reminder continuity."""

from datetime import date

import pytest

from backend.tests.unit.services.crm.test_permit_evidence import CATALOGUE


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


@pytest.mark.parametrize("holder", [None, 5])
@pytest.mark.parametrize("days", [0, 10])
@pytest.mark.parametrize("dated", [True, False])
def test_entry_and_stamp_have_one_reminder_on_the_stamp(holder, days, dated):
    from datetime import datetime, timedelta

    from backend.services.crm.client_attention import build_client_attention

    today = date(2026, 12, 17)

    def items(*docs):
        return build_client_attention(
            client={"id": 42},
            family_members=[{"id": 5}, {"id": 6}],
            documents=docs,
            company_links=[],
            lkpm_reports=[],
            today=today,
            catalogue=CATALOGUE,
        )["attention"]

    def printed(kind, index="D12"):
        return {"raw_response": {"visa_type": index, "visa_index": index, "permit_kind": kind}}

    grant = {
        "id": 1,
        "document_type": "D12",
        "family_member_id": holder,
        "status": "active",
        "expiry_date": date(2027, 6, 1),
        "issue_date": date(2026, 11, 1),
        "created_at": datetime(2026, 12, 1),
    }
    stamp = dict(
        grant,
        id=2,
        document_type="ITK",
        issue_date=date(2026, 12, 1) if dated else None,
        expiry_date=today + timedelta(days=days),
        created_at=datetime(2026, 12, 4),
        ocr_extracted_data=printed("itk"),
    )
    recovery = dict(grant, permit_tracked=True, permit_preexisting_expiry=True)
    verified = dict(
        grant, permit_tracked=True, ocr_status="completed", ocr_extracted_data=printed("evisa")
    )
    for anchor in (
        grant,
        dict(recovery, permit_reading=True),
        dict(recovery, ocr_status="review"),
        verified,
        dict(verified, expiry_date=None),
    ):
        for docs in ((stamp, anchor), (anchor, stamp)):
            (alert,) = items(*docs)
            assert alert["days"] == days and alert["subject_id"] == holder
            assert alert["document_id"] == 2 and alert["note"] is None
            assert alert["state"] == ("expired" if not days else "urgent")
            assert alert["code"] == "D12"

    for excluded in (
        dict(verified, is_archived=True),
        dict(verified, status="rejected"),
        dict(verified, subfolder="Previous Visa"),
        dict(verified, family_member_id=6),
        dict(verified, document_type="C1", ocr_extracted_data=printed("evisa", "C1")),
        dict(verified, issue_date=date(2026, 12, 6), created_at=datetime(2026, 12, 6)),
        dict(grant, permit_tracked=True, permit_reading=True),
        dict(verified, ocr_extracted_data=printed("imk")),
    ):
        assert items(stamp, excluded) == []
        assert items(verified, stamp, excluded) == items(verified, stamp)
    assert items(verified) == []
    assert items(verified, dict(stamp, issue_date=today + timedelta(days=1))) == []
    assert items(dict(verified, issue_date=today + timedelta(days=1)), stamp) == []
    for caption in ("e-Visa E28A", "E28A e-Visa"):
        entry = dict(recovery, document_type=caption, expiry_date=today, ocr_status="review")
        assert items(entry) == []
        assert items(stamp, entry) == []
    assert (
        items(
            verified, dict(stamp, permit_reading=True, permit_tracked=True, ocr_extracted_data=None)
        )
        == []
    )


@pytest.mark.parametrize("stamp_code", [None, "E28A", "D12"])
@pytest.mark.parametrize("holder", [None, 5])
@pytest.mark.parametrize("source", ["verified", "recovery", "review"])
def test_e_index_grants_cannot_establish_a_visit(stamp_code, holder, source):
    from backend.services.crm.client_attention import build_client_attention

    def read(*docs):
        return build_client_attention(
            client={"id": 42},
            family_members=[{"id": 5}],
            company_links=[],
            documents=docs,
            lkpm_reports=[],
            catalogue=CATALOGUE,
            today=date(2026, 12, 17),
        )["attention"]

    stamp = {
        "id": 1,
        "family_member_id": holder,
        "status": "active",
        "document_type": "ITK",
        "issue_date": date(2026, 12, 1),
        "expiry_date": date(2026, 12, 27),
    }
    if stamp_code:
        stamp["ocr_extracted_data"] = {
            "raw_response": {
                "permit_kind": "itk",
                "visa_index": stamp_code,
                "visa_type": stamp_code,
            }
        }
    grant = dict(
        stamp,
        id=2,
        document_type="e-Visa E28A",
        issue_date=date(2026, 11, 1),
        expiry_date=date(2027, 1, 5),
        permit_tracked=True,
        ocr_extracted_data=None,
    )
    if source == "verified":
        grant.update(
            ocr_status="completed",
            ocr_extracted_data={
                "raw_response": {"permit_kind": "evisa", "visa_type": "E28A", "visa_index": "E28A"}
            },
        )
    else:
        grant.update(
            permit_preexisting_expiry=True, permit_reading=source == "recovery", ocr_status=source
        )
    assert read(stamp) == read(grant) == []
    assert read(stamp, grant) == read(grant, stamp) == []
    for joined in ("E28AeVisa", "eVisaE28A", "E99ZeVisa", "eVisaE99Z"):
        legacy = dict(grant, document_type=joined, ocr_extracted_data=None)
        assert read(stamp, legacy) == []
    unknown = dict(
        grant,
        ocr_extracted_data={
            "raw_response": {"permit_kind": "evisa", "visa_type": "E99Z", "visa_index": "E99Z"}
        },
    )
    assert read(stamp, unknown) == []


@pytest.mark.parametrize("slug", ["KITAP-INV", "KITAP-RET", "KITAP-DEP", "BRIDGING"])
def test_named_catalogue_products_are_display_only(slug):
    from backend.services.crm.permit_label import catalogue_index, resolve_permit_label

    cat = {**CATALOGUE, slug: "Sample product"}
    ocr = {"raw_response": {"visa_type": slug}}
    for caption, prior in ((slug, None), ("visa", ocr)):
        result = resolve_permit_label(caption, prior, catalogue=cat)
        assert result["permit_label"] == slug + " — Sample product"
        assert result["permit_code"] == slug
        assert result["permit_stay_index"] is None
    assert catalogue_index(slug, cat) is None
    for caption, prior in (
        ("passport", ocr),
        ("visa", {"raw_response": {"visa_type": slug + " copy"}}),
        ("invoice", ocr),
    ):
        item = resolve_permit_label(caption, prior, catalogue=cat)
        assert not item or item["permit_code"] != slug


def test_ambiguous_printed_index_is_not_resolved_by_preference():
    from backend.services.crm.permit_label import catalogue_index, resolve_permit_label

    cat = {"C2": "Business", "C22A": "Academic internship"}
    assert resolve_permit_label("C22A", None, catalogue=cat)["permit_code"] == "C22A"
    assert catalogue_index("C22A", cat) is None
    assert catalogue_index("C22A2B15", cat) == ("C22A", "2B15")


@pytest.mark.parametrize(
    "caption,code",
    [
        ("e-Visa D12 Page1", "D12"),
        ("e-Visa C1 File2", "C1"),
        ("e-Visa D12 Issue1", "D12"),
        ("eVisa D12 Reference22", "D12"),
        ("eVisa Page2", None),
        ("electronic visa C1 June1", "C1"),
    ],
)
def test_label_suffix_cannot_turn_a_recorded_visit_into_an_entry(caption, code):
    from backend.services.crm.client_attention import build_client_attention, document_permit

    today = date(2026, 12, 17)
    visit = {
        "id": 3,
        "document_type": caption,
        "status": "active",
        "issue_date": date(2026, 11, 1),
        "expiry_date": today,
    }
    stamp = {
        "id": 4,
        "document_type": "ITK",
        "status": "active",
        "issue_date": date(2026, 12, 1),
        "expiry_date": today,
    }

    def alerts(*docs):
        return build_client_attention(
            client={"id": 42},
            family_members=[],
            documents=docs,
            company_links=[],
            lkpm_reports=[],
            today=today,
            catalogue=CATALOGUE,
        )["attention"]

    assert document_permit(visit, CATALOGUE).date_role == "visit"
    (original,) = alerts(visit)
    assert original["code"] == code and original["document_id"] == 3
    for pair in ((visit, stamp), (stamp, visit)):
        (paired,) = alerts(*pair)
        assert paired["document_id"] == 4 and paired["days"] == 0


@pytest.mark.parametrize(
    "caption,legacy_type,legacy_index",
    [
        ("TelexE28A", None, None),
        ("TELEXE99Z", None, None),
        ("E28ATelex", None, None),
        ("e-Visa", "eVisaE99Z", None),
        ("e-Visa", "TelexE28A", None),
        ("e-Visa", None, "E28A"),
        ("e-Visa", None, "E99Z"),
        ("e_visa", "E28AeVisa", None),
        ("Telex", "E99ZTelex", None),
        ("visa", "TelexE28A", None),
        ("immigration_document", "eVisaE99Z", None),
    ],
)
def test_legacy_entry_caption_and_trusted_ocr_cannot_turn_an_e_grant_into_a_visit(
    caption, legacy_type, legacy_index
):
    from backend.services.crm.client_attention import build_client_attention, document_permit

    for holder in (None, 5):
        stamp = {
            "id": 4,
            "document_type": "ITK",
            "status": "active",
            "family_member_id": holder,
            "issue_date": date(2026, 12, 1),
            "expiry_date": date(2026, 12, 17),
        }
        grant = {
            **stamp,
            "id": 5,
            "document_type": caption,
            "issue_date": date(2026, 10, 1),
            "expiry_date": date(2027, 6, 1),
            "ocr_extracted_data": {
                "raw_response": {"visa_type": legacy_type, "visa_index": legacy_index}
            },
        }
        for state in (
            {},
            {"permit_reading": True},
            {"permit_tracked": True, "ocr_status": "review"},
        ):
            row = {**grant, **state, "permit_preexisting_expiry": bool(state)}
            assert document_permit(row, CATALOGUE).date_role == "entry"
            for docs in ([row], [row, stamp], [stamp, row]):
                assert not build_client_attention(
                    client={"id": 42},
                    family_members=[{"id": 5}],
                    documents=docs,
                    company_links=[],
                    lkpm_reports=[],
                    today=date(2026, 12, 17),
                    catalogue=CATALOGUE,
                )["attention"]


@pytest.mark.parametrize(
    "caption,typed,printed,code,role",
    [
        ("e-Visa", "Visit Visa (C1)", "E28A", "E28A", "entry"),
        ("e-Visa C1", None, "E28A2C11", "E28A", "entry"),
        ("e-Visa", "Visit Visa (C1)", "E99Z", "e-Visa", "entry"),
        ("TelexE28A", "C1", "C1", "C1", "entry"),
        ("e-Visa", "E28A", "C1", "C1", "entry"),
        ("visa", None, "E28A", "E28A", "stay"),
        ("D12", "E28A", "E28A", "D12", "visit"),
        ("visa_kunjungan", "TelexE99Z", "C1", "C1", "entry"),
        ("visa", None, "D122B15", "D12", "visit"),
        ("e-Visa ITK", None, "D12", "D12", "itk"),
        ("ITK / IMK", "C1", "D122B15", "D12", "itk"),
        ("IMK", "C1", "E28A", "E28A", "reentry"),
        ("RPTKA", "KITAS E28A", "E28A", None, None),
        ("eVisa C1 Page1", "D12", "D122B15", "D12", "visit"),
    ],
)
def test_legacy_label_and_date_use_the_same_product(caption, typed, printed, code, role):
    from backend.services.crm.client_attention import document_permit

    row = {
        "document_type": caption,
        "ocr_extracted_data": {"raw_response": {"visa_type": typed, "visa_index": printed}},
    }
    projected = document_permit(row, CATALOGUE)
    assert projected.date_role == role
    assert (projected.label and projected.label["permit_code"]) == code
    if role in {"stay", "visit", "itk"}:
        assert projected.attention and projected.attention[2] == code
    if role in {"itk", "stay", "entry"}:
        row.update(permit_reading=True, permit_preexisting_expiry=True)
        assert document_permit(row, CATALOGUE).date_role == role
    row.update(permit_reading=True, permit_preexisting_expiry=False)
    assert document_permit(row, CATALOGUE).date_role is None
