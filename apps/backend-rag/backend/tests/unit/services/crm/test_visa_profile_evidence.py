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


@pytest.mark.parametrize("holder", [None, 5])
def test_grant_stamp_never_competes_with_a_primary_permit(holder):
    from backend.services.crm.client_attention import build_client_attention

    def items(*docs):
        return build_client_attention(
            client={"id": 42},
            family_members=[{"id": 5}],
            documents=docs,
            company_links=[],
            lkpm_reports=[],
            catalogue=CATALOGUE,
            today=date(2026, 12, 17),
        )["attention"]

    grant = {
        "id": 1,
        "family_member_id": holder,
        "status": "active",
        "document_type": "e-Visa",
        "issue_date": date(2026, 9, 1),
        "ocr_status": "completed",
        "ocr_extracted_data": {"raw_response": {"permit_kind": "evisa", "visa_index": "D12"}},
    }
    stamp = {
        "id": 2,
        "family_member_id": holder,
        "status": "active",
        "document_type": "ITK D12",
        "issue_date": date(2026, 10, 1),
        "expiry_date": date(2027, 1, 25),
    }
    urgent = dict(
        stamp,
        id=3,
        document_type="KITAS E28A",
        issue_date=date(2026, 12, 1),
        expiry_date=date(2026, 12, 20),
    )
    exit_record = dict(urgent, document_type="EPO")
    for pair in ([grant, stamp], [stamp, grant]):
        assert not items(stamp) and not items(grant)
        (visit,) = items(*pair)
        assert (visit["document_id"], visit["subject_id"]) == (2, holder)
        for primary in (urgent, exit_record):
            assert items(*pair, primary) == items(primary) == items(primary, *pair)
    (item,) = items(urgent)
    assert (item["state"], item["days"], item["document_id"]) == ("urgent", 3, 3)
    assert not items(exit_record)


@pytest.mark.parametrize(
    "raw,role", [({"visa_type": "Visit Visa (C1)"}, "visit"), ({"visa_index": "E28A"}, "stay")]
)
def test_empty_printed_kind_is_legacy(raw, role):
    from backend.services.crm.client_attention import document_permit

    def resolve(extra):
        row = {"document_type": "visa", "ocr_extracted_data": {"raw_response": {**raw, **extra}}}
        return document_permit(row, CATALOGUE)

    expected = resolve({})
    assert expected.date_role == role
    assert resolve({"permit_kind": " \t "}) == expected


@pytest.mark.parametrize(
    "caption",
    [
        "Spouse Visa E31A",
        "Temporary Residence Visa E28A",
        "Residence Visa / KITAS E28A",
        "Employee Visa E28A",
        "Single Visa E28A",
        "Freelance Visa E28A",
        "evisa kitas",
        "e-Visa KITAP",
        "Investor Visa E28A",
    ],
)
@pytest.mark.parametrize("holder", [None, 5])
def test_word_ending_in_e_before_visa_does_not_veto_a_recorded_stay(caption, holder):
    from backend.services.crm.client_attention import build_client_attention, document_permit

    cat = {**CATALOGUE, "E31A": "E31A - Family"}
    for title, raw in ((caption, {}), ("visa", {"visa_type": caption})):
        for recovery in (True, False):
            row = {
                "id": 1,
                "status": "active",
                "family_member_id": holder,
                "document_type": title,
                "ocr_extracted_data": {"raw_response": raw},
                "expiry_date": date(2027, 1, 6),
                "permit_reading": recovery,
                "permit_preexisting_expiry": recovery,
            }
            assert document_permit(row, cat).date_role == "stay"
            (item,) = build_client_attention(
                client={"id": 42},
                family_members=[{"id": 5}],
                documents=[row],
                company_links=[],
                lkpm_reports=[],
                today=date(2026, 12, 17),
                catalogue=cat,
            )["attention"]
            assert (item["subject_id"], item["document_id"], item["days"]) == (holder, 1, 20)


def test_empty_or_untrusted_ocr_cannot_suppress_named_services():
    from backend.services.crm.permit_label import resolve_permit_label

    for service in ("BRIDGING", "KITAP-INV", "KITAP-DEP", "KITAP-RET"):
        cat = {**CATALOGUE, service: "Sample"}
        raw = {"visa_index": " \t " if service != "BRIDGING" else "C1"}
        assert resolve_permit_label(service, {"raw_response": raw}, cat)["permit_code"] == service
    raw = {"visa_index": "C1", "visa_type": "BRIDGING"}
    assert resolve_permit_label("visa", {"raw_response": raw}, cat)["permit_code"] == "C1"


@pytest.mark.parametrize(
    "kind", ["visit", "im-k", "kitas", " e-visa ", "itk1", ["imk"], {"kind": "itap"}, 1, True]
)
def test_noncanonical_kind_has_no_authority(kind):
    from backend.services.crm.client_attention import document_permit

    for title, raw, role in (
        ("Visit Visa (C1)", {}, "visit"),
        ("visa", {"visa_type": "E28A"}, "stay"),
        ("ITK", {"visa_index": "D122B15"}, "itk"),
        ("EPO", {}, None),
    ):

        def resolve(title=title, raw=raw, **extra):
            data = {"raw_response": {**raw, **extra}}
            return document_permit({"document_type": title, "ocr_extracted_data": data}, CATALOGUE)

        expected = resolve()
        assert expected.date_role == role
        assert resolve(permit_kind=kind) == expected


@pytest.mark.parametrize(
    "name", ["BRIDGING", "Bridging Visa", "KITAP-INV", "KITAP-DEP", "KITAP-RET"]
)
def test_named_product_does_not_authorize_a_reader_kind(name):
    from backend.services.crm.client_attention import document_permit

    code = "BRIDGING" if name == "Bridging Visa" else name
    cat = {**CATALOGUE, code: "Sample product"}
    for title, extra in ((name, {}), ("visa", {"visa_type": name})):
        for kind in ("imk", "evisa", "itas", "itk", "itap"):
            raw = {"permit_kind": kind, "visa_index": "  ", **extra}
            row = {"document_type": title, "ocr_extracted_data": {"raw_response": raw}}
            result = document_permit(row, cat)
            assert result.label["permit_code"] == code
            assert result.settled_kind is None
            assert result.date_role == (None if code == "BRIDGING" else "stay")


def test_structured_fields_do_not_supply_text_or_a_product():
    from backend.services.crm.client_attention import document_permit

    nested = {"ignored": "RAW_OCR_SENTINEL E28A"}
    raw = {"visa_type": nested, "visa_index": ["D12"], "visa_number": nested, "sponsor": nested}
    for title in ("visa", "KITAS E28A"):
        row = {"document_type": title, "ocr_extracted_data": {"raw_response": raw}}
        resolved = document_permit(row, CATALOGUE)
        assert "RAW_OCR_SENTINEL" not in str(resolved)
        assert not resolved.label or resolved.label["permit_code"] == "KITAS / ITAS"
