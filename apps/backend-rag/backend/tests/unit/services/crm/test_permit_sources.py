"""Source policy at the shared legacy label and structured evidence boundary."""

import pytest

from backend.services.crm.client_attention import classify_immigration
from backend.services.crm.permit_label import (
    neutral_permit_title,
    resolve_permit_evidence,
    resolve_permit_label,
)

CAT = {
    code: code + " - Example"
    for code in (
        "D12",
        "E28A",
        "E28B",
        "E31A",
        "E33G",
        "E28D",
        "E28F",
        "E33D",
        "E23",
        "C1",
        "C2",
        "C22A",
        "BRIDGING",
        "KITAP-INV",
        "KITAP-DEP",
        "KITAP-RET",
    )
}
NEUTRAL = [
    "",
    "visa",
    "visa kunjungan",
    "immigration document",
    "other",
    "misc document",
    "document",
    "unknown",
    "misc",
    "uncategorized",
    "profile document",
    "family document",
]
READER = {"itk": "itk", "itas": "kitas", "itap": "kitap", "imk": "merp", "evisa": "evisa"}


def decision(title, **fields):
    payload = {"raw_response": dict(fields, untrusted_text="EXAMPLE PRIVATE E28A")}
    result = resolve_permit_evidence(title, payload, CAT)
    assert resolve_permit_label(title, payload, CAT) == result.label
    assert "EXAMPLE PRIVATE" not in repr(result)
    return result


@pytest.mark.parametrize("title", NEUTRAL)
def test_neutral_titles_resolve_the_source_before_the_kind(title):
    for sep in [" ", "_", "-", "—"]:
        bucket = " " + title.upper().replace(" ", sep) + "\t"
        assert neutral_permit_title(bucket)
        for kind, family in READER.items():
            values = {
                "permit_kind": " " + kind.upper() + " ",
                "visa_number": " SAMPLE ",
                "sponsor": " TEST ",
            }
            item = decision(bucket, visa_index=" D122B15 ", visa_type="C1", **values)
            assert item.settled_kind == kind and item.label["permit_family"] == family
            assert item.label["permit_label"] == "D12 — Example"
            assert item.label["permit_stay_index"] == "2B15"
            assert (
                item.label["permit_number"] == "SAMPLE" and item.label["permit_sponsor"] == "TEST"
            )
            for caption in ("EPO", "Exit Permit Only"):
                exit_record = decision(bucket, visa_type=caption, visa_index="E28A", **values)
                assert (
                    exit_record.exit_permit
                    and not exit_record.label
                    and not exit_record.settled_kind
                )
            for caption in ("BRIDGING", "Bridging Visa", "Izin Tinggal Peralihan"):
                service = decision(bucket, visa_type=caption, **values)
                assert service.label["permit_code"] == "BRIDGING"
                assert service.label["permit_family"] == "bridging" and not service.settled_kind
                assert not service.label["permit_number"] and not service.label["permit_sponsor"]
            for source in ("Invoice D12", "RPTKA KITAS", "Passport E28A"):
                assert decision(bucket, visa_type=source, visa_index="C1", **values).attachment


@pytest.mark.parametrize("service", ["BRIDGING", "KITAP-INV", "KITAP-DEP", "KITAP-RET"])
def test_service_selection_and_printed_code_are_different_evidence(service):
    raw = {"visa_index": "C1", "permit_kind": "itas", "sponsor": "TEST"}
    direct = decision(service, **raw)
    assert direct.label["permit_code"] == service
    assert not direct.label["permit_sponsor"] and not direct.settled_kind
    printed = decision("family document", visa_type=service, **raw)
    assert printed.label["permit_code"] == "C1" and not printed.settled_kind
    assert not printed.label["permit_sponsor"]


@pytest.mark.parametrize(
    "code,caption",
    [
        ("E28B", "E28B Visa Investor Pendirian Perusahaan"),
        ("E28D", "E28D Visa Investor Pendirian Cabang atau Anak Perusahaan"),
        ("E28F", "E28F Visa Investor Pendirian Cabang atau Anak Perusahaan di Ibu Kota Nusantara"),
        ("E33D", "E33D Visa Rumah Kedua Tokoh Dunia Pendirian Perusahaan"),
        ("E23", "Impresariat KITAS (E23, 180 days, impresario-sponsored)"),
        ("E23", "KITAS Impresariat (E23, 180 hari, disponsori perusahaan impresariat)"),
    ],
)
def test_legacy_product_titles_keep_their_stay_but_attachments_do_not(code, caption):
    for title, raw in [(caption, {}), ("visa", {"visa_type": caption})]:
        assert decision(title, **raw).label["permit_code"] == code
        assert classify_immigration(title, raw.get("visa_type"), CAT) == ("stay", "KITAS", code)
        read = decision(title, permit_kind="itas", visa_index=code, **raw)
        assert read.settled_kind == "itas" and read.label["permit_family"] == "kitas"
        assert read.label["permit_code"] == code
    for wrapper in (
        "Invoice ",
        "Akta ",
        "Letter ",
        "Travel itinerary ",
        "Tax receipt ",
        "RPTKA ",
        "Passport ",
        "IMTA ",
        "Address slip ",
    ):
        for title in (wrapper + caption, caption + " " + wrapper):
            for bucket, raw in [(title, {}), ("profile_document", {"visa_type": title})]:
                result = decision(
                    bucket, permit_kind="itas", visa_index=code, sponsor="TEST", **raw
                )
                assert result.attachment and not result.settled_kind and not result.label


@pytest.mark.parametrize(
    "kind", ["visit", "e-visa", "itk1", "merp", "Kitap", "", 1, ["itk"], {"kind": "imk"}]
)
def test_unsupported_reader_kinds_are_absent(kind):
    for title in ["Visit Visa (C1)", "D12", "KITAS", "IMK", "EPO", "BRIDGING", "misc_document"]:
        assert decision(title, permit_kind=kind) == decision(title)


@pytest.mark.parametrize("index", ["C22A", "E99Z", "D12 and C1", ["E28A"], {"code": "C1"}])
def test_an_invalid_printed_token_does_not_select_another_product(index):
    result = decision("ITK D12", visa_type="C1", visa_index=index)
    assert result.label["permit_code"] == "ITK" and not result.label["permit_stay_index"]


def test_nontext_fields_do_not_supply_product_or_free_text():
    nested = {"value": "EXAMPLE PRIVATE E28A"}
    raw = {"visa_type": nested, "sponsor": [nested], "visa_number": nested, "permit_kind": nested}
    assert not decision("unknown", **raw).label
    label = decision("KITAS", **raw).label
    assert label["permit_code"] == "KITAS / ITAS"
    assert label["permit_number"] is None and label["permit_sponsor"] is None


def _alert_docs(*rows):
    from datetime import date

    from backend.services.crm.client_attention import build_client_attention

    return build_client_attention(
        client={"id": 42},
        family_members=[{"id": 5}],
        documents=rows,
        company_links=[],
        lkpm_reports=[],
        company_documents=[],
        today=date(2026, 12, 17),
        catalogue=CAT,
    )["attention"]


@pytest.mark.parametrize(
    "title,code",
    [
        ("D12", "D12"),
        ("D12 Pre-Investment", "D12"),
        ("D12_visa", "D12"),
        ("C1 Tourist", "C1"),
        ("E28A", "E28A"),
        ("E31A Spouse", "E31A"),
        ("E33G Remote Worker", "E33G"),
        ("D122B15", "D12"),
    ],
)
def test_selected_product_keeps_its_legacy_fields_without_inventing_a_kind(title, code):
    for caption in (None, code, "Visit Stay Permit"):
        item = decision(title, visa_type=caption, visa_number=" N ", sponsor=" S ")
        assert item.label["permit_code"] == code
        assert item.label["permit_number"] == "N" and item.label["permit_sponsor"] == "S"
        assert not item.settled_kind
        row = {
            "id": 1,
            "document_type": title,
            "expiry_date": "2027-01-05",
            "ocr_extracted_data": {"raw_response": {"visa_type": caption}},
        }
        (alert,) = _alert_docs(row)
        assert alert["days"] == 19 and alert["code"] == code
    # A name quoted by an unrelated record grants no reader fields.
    assert not decision("Invoice " + title, visa_number="N", sponsor="S").label


@pytest.mark.parametrize(
    "title",
    [
        "Visa rejection notice",
        "Visa fee quotation",
        "visa refusal",
        "A4_marriage_certificate",
        "A4_marriage_certificate - D12 Pre-Investment",
        "B1 English certificate",
        "Invitation Visa C1",
        "KITAS insurance",
        "Insurance KITAS",
        "Photo E28A",
        "E28A foto",
        "E28A photo",
        "EPO payment",
        "Rejection Visit Visa (C1)",
        "C1 invitation",
        "Birth Certificate B1",
        "A4 certificate of marriage",
        "KITAS passport photo",
        "Visa Kunjungan ditolak",
    ],
)
def test_supporting_source_vetoes_the_reader_and_the_caption(title):
    raw = {
        "visa_type": "Visit Visa (C1)",
        "permit_kind": "itas",
        "visa_number": "N",
        "sponsor": "S",
        "visa_index": "E28A",
    }
    for bucket, data in [(title, raw), ("family_document", dict(raw, visa_type=title))]:
        evidence = decision(bucket, **data)
        assert evidence.attachment and not evidence.label and not evidence.settled_kind
        assert classify_immigration(bucket, data["visa_type"], CAT) is None
        assert not _alert_docs(
            {
                "id": 4,
                "document_type": bucket,
                "expiry_date": "2027-01-05",
                "ocr_extracted_data": {"raw_response": data},
            }
        )


def test_invalid_document_type_is_not_a_caption_or_neutral_title():
    for title in ({"private": "KITAS"}, ["ITK"], 1):
        item = decision(title, visa_type="D12", visa_number="N", sponsor="S", permit_kind="itas")
        assert item.attachment and not item.label and not item.settled_kind
        assert classify_immigration(title, "D12", CAT) is None


@pytest.mark.parametrize("title", ["KITAS photo", "Foto KITAS", "KITAS E28A photo"])
def test_photograph_of_an_actual_card_keeps_its_reminder(title):
    item = decision(title, visa_type="E28A", visa_number="N", sponsor="S")
    assert item.label["permit_code"] == "E28A"
    assert item.label["permit_number"] == "N" and item.label["permit_sponsor"] == "S"
    row = {
        "id": 5,
        "document_type": title,
        "expiry_date": "2027-01-05",
        "ocr_extracted_data": {"raw_response": {"visa_type": "E28A"}},
    }
    (alert,) = _alert_docs(row)
    assert (alert["document_id"], alert["days"], alert["code"]) == (5, 19, "E28A")


@pytest.mark.parametrize("holder", [None, 5])
@pytest.mark.parametrize("title", NEUTRAL)
def test_visit_caption_is_not_a_stamp_in_any_neutral_bucket(title, holder):
    def record(number, bucket, caption, issue, expiry):
        return {
            "id": number,
            "document_type": bucket,
            "family_member_id": holder,
            "issue_date": issue,
            "expiry_date": expiry,
            "ocr_extracted_data": {"raw_response": {"visa_type": caption}},
        }

    older = record(1, "visa", "Visit Visa (C1)", "2026-10-01", "2026-12-09")
    assert _alert_docs(older)[0]["state"] == "expired"
    for sep in (" ", "-", "_", "—"):
        bucket = title.upper().replace(" ", sep)
        assert classify_immigration(bucket, "Visit Visa (C1)", CAT)[0] == "visit"
        assert classify_immigration(bucket, "BRIDGING", CAT) is None
        assert classify_immigration(bucket, "EPO", CAT)[0] == "epo"
        later = record(2, bucket, "Visit Visa (C1)", "2026-12-10", "2027-02-20")
        stamp = record(3, bucket, "ITK C1", "2026-12-11", "2026-12-25")
        for rows in [(older, later), (later, older)]:
            (item,) = _alert_docs(*rows)
            assert (item["subject_id"], item["document_id"], item["days"], item["note"]) == (
                holder,
                2,
                65,
                "itk_missing",
            )
            (item,) = _alert_docs(stamp, *rows)
            assert (item["document_id"], item["days"], item["note"]) == (3, 8, None)


@pytest.mark.parametrize("code,category", [("E33A", "Tenaga Ahli"), ("E33C", "World Figure")])
def test_published_invitation_product_is_distinct_from_an_invitation_letter(code, category):
    label = f"Second Home Visa {category} Government Invitation"
    catalogue = {code: label}
    data = {"raw_response": {"permit_kind": "itas", "visa_index": code}}
    title = f"{code} {label}"
    result = resolve_permit_evidence(title, data, catalogue)
    assert result.settled_kind == "itas" and result.label["permit_code"] == code
    assert not resolve_permit_evidence(label, None, catalogue).attachment
    assert resolve_permit_evidence("Invitation letter " + title, data, catalogue).attachment


def test_a_generic_visa_prefix_on_a_note_is_not_an_intake_receipt():
    fields = {"permit_kind": "itk", "visa_index": "D122B15", "visa_number": "SAMPLE"}
    for title in [
        "Visa price breakdown",
        "Visa rejection",
        "Visa checklist",
        "Visa cancellation",
        "Visa worksheet",
    ]:
        result = decision(title, **fields)
        assert not result.label and not result.settled_kind
    for title in [
        "Visa (60 days) 2B15",
        "Visa Kunjungan 30 HariD12 2B15",
        "Visa D12",
        "Visa on Arrival",
    ]:
        result = decision(title, **fields)
        assert result.settled_kind == "itk" and result.label["permit_number"] == "SAMPLE"


@pytest.mark.parametrize("title", NEUTRAL)
def test_no_ledger_role_from_a_structured_caption(title):
    for holder in (None, 5):
        for caption in ({"value": "KITAS E28A"}, ["E28A"], {"role": "Visit Visa (C1)"}, 25):
            raw = {"visa_type": caption}
            row = {
                "document_type": title,
                "id": 10,
                "family_member_id": holder,
                "expiry_date": "2027-01-05",
                "ocr_extracted_data": {"raw_response": raw},
            }
            assert not decision(title, **raw).label
            original = classify_immigration(title, None, CAT)
            assert classify_immigration(title, caption, CAT) == original
            assert _alert_docs(row) == _alert_docs({**row, "ocr_extracted_data": None})
        row["ocr_extracted_data"] = {"raw_response": {"visa_type": "KITAS E28A"}}
        assert _alert_docs(row)[0]["code"] == "E28A"


@pytest.mark.parametrize(
    "form",
    [
        "Visa",
        "Tourist visa",
        "Investor Visa",
        "Working Visa",
        "VOA",
        "e-VOA",
        "Visit Visa",
        "E-Visa",
        "KITAS",
        "ITK",
        "MERP",
    ],
)
def test_route_hint_does_not_authorize_a_reader(form):
    raw = {
        "permit_kind": "itas",
        "visa_type": "E28A",
        "visa_index": "E28A",
        "sponsor": "S",
        "visa_number": "N",
    }
    for paper in ["price breakdown", "memo", "draft", "refund"]:
        for title in (f"{form} {paper}", f"{form} {paper} C1", f"C1 {paper} {form}"):
            item = decision(title, **raw)
            assert item.attachment and not item.label and not item.settled_kind
            assert classify_immigration(title, "E28A", CAT) is None
    for title in (f"{form} miscellaneous text", f"{form} miscellaneous text C1"):
        item = decision(title, **raw)
        assert not item.settled_kind
        if item.label:
            assert item.label["permit_code"] != "E28A"
            assert not item.label["permit_number"] and not item.label["permit_sponsor"]
    control = decision(form, **raw)
    if form in {"Tourist visa", "VOA", "e-VOA", "Visit Visa"}:
        assert not control.settled_kind and not control.printed_index
        assert not control.label or not control.label["permit_number"]
        read = decision(form, permit_kind="itk", visa_index="C1", visa_number="N", sponsor="S")
        assert read.settled_kind == "itk" and read.label["permit_code"] == "C1"
        assert read.label["permit_number"] == "N" and read.label["permit_sponsor"] == "S"
    else:
        assert control.settled_kind == "itas" and control.label["permit_number"] == "N"


@pytest.mark.parametrize(
    "code,name",
    [
        ("D12", "Pre-Investment"),
        ("C2", "Business Visa"),
        ("E23", "Working Visa"),
        ("E28B", "Investor Golden Visa"),
        ("E28C", "Investor Golden Visa"),
        ("E28D", "Visa Investor Pendirian Cabang atau Anak Perusahaan"),
        ("E28F", "Visa Investor Pendirian Cabang atau Anak Perusahaan di Ibu Kota Nusantara"),
        ("E33D", "Visa Rumah Kedua Tokoh Dunia Pendirian Perusahaan"),
    ],
)
def test_name_and_registered_title_share_a_prefix_and_short_name_rule(code, name):
    data = {"raw_response": {"visa_type": "Visit Stay Permit", "visa_number": "N", "sponsor": "S"}}
    for prefix in ("", code + " ", code + " - ", code + " — ", code + "_"):
        catalogue = {code: f"{prefix}{name} (Sample)"}
        for desc in (name, name.removesuffix(" Visa"), name + " (Sample)", name + " Visa"):
            title = f"{code} - {desc}"
            result = resolve_permit_evidence(title, data, catalogue)
            assert result.label["permit_code"] == code
            assert result.label["permit_number"] == "N" and result.label["permit_sponsor"] == "S"
            assert result.settled_kind is None
            assert not result.label["permit_label"].startswith(code + " — " + code + " ")
            assert resolve_permit_evidence(title + " memo", data, catalogue).attachment


def test_legitimate_form_sequences_and_selected_keys_keep_their_fields():
    for title in ("eVisa C1 Page1", "Telex Visa C1 File 2", "e-Visa C1 Halaman 1"):
        value = decision(title, visa_type="D12", visa_index="D122B15")
        assert value.label["permit_code"] == "D12"
    for title in ("C22A", "C22A Example"):
        value = decision(title, visa_number="N", sponsor="S")
        assert value.label["permit_number"] == "N" and value.label["permit_sponsor"] == "S"


@pytest.mark.parametrize("holder", [None, 5])
@pytest.mark.parametrize(
    "title",
    [
        "E-Visa onboarding summary",
        "Visit Visa miscellaneous text",
        "KITAS bill",
        "Office Visa tracker",
        "D12 KITAS bill - Synthetic Holder Name",
        "KITAS E28A Synthetic Holder Name extra",
        "Unrelated ITK summary",
        "E-Visa availability matrix",
        "C1 Visa status dashboard",
        "Office KITAS",
        "Family visa notes D12",
    ],
)
def test_free_text_cannot_displace_a_dated_permit(title, holder):
    kept = {
        "id": 11,
        "document_type": "D12",
        "expiry_date": "2027-02-01",
        "family_member_id": holder,
    }
    control = _alert_docs(kept)
    assert len(control) == 1 and control[0]["document_id"] == 11
    for extra in [
        {},
        {"permit_kind": "itas"},
        {"visa_index": "E28A"},
        {"permit_kind": "itas", "visa_index": "E28A"},
        {"permit_kind": ["itas"], "visa_index": 28},
    ]:
        fields = dict(
            visa_type="KITAS E28A",
            full_name="Synthetic Holder Name",
            visa_number="NUMBER",
            sponsor="ISSUER",
            **extra,
        )
        reading = {"raw_response": fields, "extracted_at": "2026-10-07", "auto_triggered": True}
        result = resolve_permit_evidence(title, reading, CAT)
        assert not result.settled_kind and not result.label and not result.visa_type
        adverse = {
            "id": 12,
            "document_type": title,
            "expiry_date": "2027-02-15",
            "family_member_id": holder,
            "ocr_extracted_data": reading,
        }
        assert _alert_docs(kept, adverse) == _alert_docs(adverse, kept) == control


@pytest.mark.parametrize("holder", [None, 5])
def test_neutral_bucket_does_not_promote_a_mention_in_a_caption(holder):
    kept = {
        "id": 1,
        "document_type": "KITAS E28A",
        "expiry_date": "2026-12-22",
        "family_member_id": holder,
    }
    baseline = _alert_docs(kept)
    assert baseline[0]["days"] == 5
    for bucket in NEUTRAL:
        later = dict(kept, id=2, document_type=bucket, expiry_date="2027-12-31")
        for caption in ("Office KITAS", "C1 Visa status dashboard", "KITAS E28A attachment"):
            for fields in ({}, {"permit_kind": "itas", "visa_index": "E28A", "visa_number": "N"}):
                raw = dict(fields, visa_type=caption)
                item = decision(bucket, **raw)
                assert item.attachment and not item.label and not item.settled_kind
                paper = dict(later, ocr_extracted_data={"raw_response": raw})
                assert _alert_docs(kept, paper) == _alert_docs(paper, kept) == baseline
        renewal = dict(later, ocr_extracted_data={"raw_response": {"visa_type": "KITAS E28A"}})
        assert not _alert_docs(kept, renewal)


@pytest.mark.parametrize("kind", ["KITAS", "KITAP"])
def test_generated_card_label_remains_a_complete_caption(kind):
    family = decision(kind).label["permit_family_label"]
    for caption in (family, family + ".pdf", kind + " E28A.JPG"):
        assert classify_immigration("visa", caption, CAT)[:2] == ("stay", kind)
        assert classify_immigration("visa", "Office " + caption, CAT) is None


@pytest.mark.parametrize(
    ("code", "suffix", "kind", "form"),
    [
        ("D12", "2B15", "itk", "ITK"),
        ("C1", "2B14", "evisa", "E-Visa"),
        ("E28A", "2C11", "itas", "KITAS"),
        ("E28A", "2C11", "itap", "KITAP"),
        ("E28A", "2C11", "imk", "Re-entry permit"),
    ],
)
def test_the_same_reference_is_valid_around_a_whole_form(code, suffix, kind, form):
    from backend.services.crm.permit_authority import document_agrees

    for sep in ["", " ", "-", " / "]:
        ref = code + sep + suffix
        for title in [
            ref,
            ref + " " + form,
            form + " " + ref,
            code + " " + form + " " + suffix,
            suffix,
        ]:
            assert document_agrees(title, kind, (code, suffix), CAT)
            item = decision(
                title, visa_index=code + suffix, permit_kind=kind, visa_number="N", sponsor="S"
            )
            assert item.settled_kind == kind
            assert item.label["permit_code"] == code and item.label["permit_stay_index"] == suffix
            assert (item.label["permit_number"], item.label["permit_sponsor"]) == ("N", "S")


def test_short_and_full_caption_match_with_prefix_removed_on_either_side():
    for prefix in ("", "D12 - ", "D12 — ", "D12 ", "D12_"):
        name = "Pre-Investment (Multiple Entry)"
        cat = {"D12": prefix + name}
        for source in ("", "D12 - ", "D12 "):
            for caption in (name, "Pre-Investment"):
                reading = {
                    "raw_response": {"permit_kind": "evisa", "visa_index": "D12", "sponsor": "TEST"}
                }
                item = resolve_permit_evidence(source + caption, reading, cat)
                assert item.settled_kind == "evisa" and item.label["permit_sponsor"] == "TEST"
                assert item.label["permit_label"] == "D12 — " + name


def test_legacy_stamp_and_extension_are_complete_form_titles():
    for title in ["Stamp ITK 180 Days", "ITK 180 Extension", "ITK Extension 1", "ITK 2026-12-01"]:
        result = decision(title, visa_type="D12", visa_number="N", sponsor="S")
        assert not result.settled_kind
        assert result.label["permit_number"] == "N" and result.label["permit_sponsor"] == "S"
        assert result.label["permit_code"] == "D12"


def test_a_name_on_a_file_can_only_match_the_same_historical_read():
    raw = {
        "full_name": "Synthetic Holder",
        "sponsor": "TEST ISSUER",
        "visa_number": "N",
        "visa_type": "Visit Stay Permit",
    }
    saved = {"raw_response": raw, "extracted_at": "2026-10-07", "auto_triggered": True}
    for title in [
        "E-Visa Synthetic Holder",
        "eVisa D12 Multiple Pre-Investment 1 Year TEST ISSUER Synthetic Holder.pdf",
    ]:
        item = resolve_permit_evidence(title, saved, CAT)
        assert not item.settled_kind and "Synthetic Holder" not in str(item)
        assert item.label["permit_number"] == "N" and item.label["permit_sponsor"] == "TEST ISSUER"
        for record in [
            {"raw_response": raw},
            {**saved, "raw_response": {**raw, "full_name": "Different Holder"}},
            {**saved, "raw_response": {**raw, "permit_kind": "itas", "visa_index": "E28A"}},
        ]:
            assert not resolve_permit_label(title, record, CAT)
        assert not resolve_permit_label(title + " extra", saved, CAT)


def test_historical_category_is_not_a_prefix_permission():
    from backend.services.crm.permit_names import HISTORICAL_NAMES

    for code, names in HISTORICAL_NAMES.items():
        for name in names:
            title = f"{code} - {name}"
            for suffix in ("Checklist", "SAMPLE EXTRA"):
                for metadata in [{"permit_kind": "itas", "visa_index": code}, {}]:
                    record = {
                        "raw_response": dict(
                            visa_type="KITAS E28A",
                            sponsor="ISSUER",
                            visa_number="NUMBER",
                            **metadata,
                        )
                    }
                    supplied = title + " " + suffix
                    item = resolve_permit_evidence(supplied, record, {code: "Example"})
                    assert not item.label and not item.settled_kind
                    assert classify_immigration(supplied, "KITAS E28A", {code: "Example"}) is None


@pytest.mark.parametrize(
    "title",
    [
        "Bupot_A1",
        "C1 fee summary",
        "KITAS bill",
        "Office Visa tracker",
        "E-Visa onboarding summary",
    ],
)
def test_explicit_paperwork_does_not_borrow_a_reader_in_either_source(title):
    for doc, caption in [(title, "E28A"), ("family document", title)]:
        item = decision(
            doc,
            visa_type=caption,
            visa_number="N",
            sponsor="S",
            permit_kind="itas",
            visa_index="E28A",
        )
        assert item.attachment and not item.settled_kind and not item.label
        assert classify_immigration(doc, caption, CAT) is None


@pytest.mark.parametrize(
    "title",
    [
        "Temporary Residence Visa E28A",
        "Residence-Visa-E28A",
        "Residence Visa / KITAS E28A",
        "Single Visa E28A",
        "Employee Visa E28A",
        "Freelance Visa E28A",
        "Visa E28A",
        "Investor Visa E28A",
        "eVisa E28A / KITAS",
        "Telex E28A / KITAP",
        "e-Visa D12 Issue1",
        "eVisa D12 Reference22",
        "electronic visa C1 June1",
        "Dependent KITAS",
        "Retirement KITAS",
        "KITAS Extension",
    ],
)
def test_existing_file_descriptions_are_complete_with_or_without_a_caption(title):
    for dtype, caption in ((title, None), ("visa", title)):
        reading = decision(dtype, visa_type=caption, visa_number="N", sponsor="S")
        assert reading.label and not reading.settled_kind
        assert (reading.label["permit_number"], reading.label["permit_sponsor"]) == ("N", "S")
        assert classify_immigration(dtype, caption, CAT)
    for junk in (" Draft1", " receipt", " extraneous"):
        for extra in ({}, {"permit_kind": "itas", "visa_index": "E28A"}):
            rejected = decision(
                title + junk, visa_type="KITAS E28A", visa_number="N", sponsor="S", **extra
            )
            assert not rejected.label and not rejected.settled_kind
            assert not classify_immigration(title + junk, "KITAS E28A", CAT)


@pytest.mark.parametrize("holder", [None, 5])
def test_exit_must_be_the_document_and_not_a_reference(holder):
    current = {
        "id": 1,
        "document_type": "Retirement KITAS",
        "expiry_date": "2027-01-05",
        "family_member_id": holder,
    }
    saved = _alert_docs(current)
    assert len(saved) == 1 and saved[0]["document_id"] == 1
    for title, exit_only in [
        ("EPO", True),
        ("Exit Permit Only (EPO)", True),
        ("EPO E28A", True),
        ("Office EPO", False),
        ("EPO miscellaneous text", False),
        ("Staff memo regarding Exit Permit Only processing timeline", False),
        ("Exit Permit Only meeting", False),
        ("eVisa E28A Draft1", False),
    ]:
        for doc, caption in [(title, "KITAS E28A"), ("misc document", title)]:
            fields = {
                "permit_kind": "itas",
                "visa_type": caption,
                "visa_index": "E28A",
                "visa_number": "N",
                "sponsor": "S",
            }
            item = decision(doc, **fields)
            assert item.exit_permit is exit_only
            assert not item.label and not item.settled_kind and not item.visa_type
            later = {
                **current,
                "id": 2,
                "document_type": doc,
                "expiry_date": "2027-01-06",
                "ocr_extracted_data": {"raw_response": fields},
            }
            assert (
                _alert_docs(current, later)
                == _alert_docs(later, current)
                == ([] if exit_only else saved)
            )


@pytest.mark.parametrize(
    ("code", "stay", "kind"), [("D12", "2B15", "itk"), ("E28A", "2C11", "itas")]
)
def test_a_split_product_remains_indexed_without_a_reader_or_catalogue(code, stay, kind):
    for sep in [" ", "_", "-", " — ", "", "/", " / ", " · ", " ("]:
        title = code + sep + stay + (")" if "(" in sep else "")
        for catalogue in [CAT, None]:
            for extra in [{}, {"visa_index": code + stay, "permit_kind": kind}]:
                raw = {"raw_response": dict(visa_number="N", sponsor="S", **extra)}
                label = resolve_permit_label(title, raw, catalogue)
                assert (label["permit_code"], label["permit_stay_index"]) == (code, stay)
                assert (label["permit_number"], label["permit_sponsor"]) == ("N", "S")
                assert classify_immigration(title, None, catalogue)
        record = {
            "id": 1,
            "document_type": title,
            "expiry_date": "2027-01-09",
            "ocr_extracted_data": {"raw_response": {"visa_index": code + stay}},
        }
        assert _alert_docs(record)[0]["code"] == code


@pytest.mark.parametrize("title", ["D12", "ITK D12", "KITAS D12", "Visa D12", "D12 Pre-Investment"])
def test_a_different_product_has_no_right_to_legacy_or_typed_fields(title):
    for kind in (None, "itas"):
        raw = {
            "permit_kind": kind,
            "visa_type": "KITAS E28A",
            "visa_index": "E28A",
            "visa_number": "N",
            "sponsor": "S",
        }
        for catalogue in (CAT, None):
            item = resolve_permit_evidence(title, {"raw_response": raw}, catalogue)
            assert item.label["permit_code"] == "D12"
            assert not item.settled_kind and not item.visa_type and not item.printed_index
            assert not item.label["permit_number"] and not item.label["permit_sponsor"]


def test_historical_family_and_named_card_keep_their_own_alert():
    for title in ("Student KITAS (Higher Education)", "B211", "B211A", "B-211"):
        row = {"id": 1, "document_type": title, "expiry_date": "2027-01-08"}
        assert _alert_docs(row)[0]["document_id"] == 1
    for title in ["Visa Synthetic Holder", "Visa D12 Synthetic Holder"]:
        data = {
            "auto_triggered": False,
            "extracted_at": "2026-12-01",
            "raw_response": {
                "full_name": "Synthetic Holder",
                "visa_type": "D12",
                "visa_number": "N",
                "sponsor": "S",
            },
        }
        item = resolve_permit_evidence(title, data, CAT)
        assert item.label["permit_code"] == "D12"
        assert item.label["permit_number"] == "N" and item.label["permit_sponsor"] == "S"
        assert not item.settled_kind and "Synthetic Holder" not in str(item)
        row = {
            "id": 1,
            "document_type": title,
            "expiry_date": "2027-01-08",
            "ocr_extracted_data": data,
        }
        assert _alert_docs(row)[0]["code"] == "D12"


def test_sequence_and_grant_descriptions_keep_the_real_printed_product():
    for title in (
        "e-Visa C1",
        "Electronic Visa C1",
        "Telex D12",
        "eVisa C1 Page1",
        "KITAS D12 Page 1",
        "Visa D12 File2",
        "ITK D12 Halaman 3",
    ):
        item = decision(title, visa_type="Visit Visa (C1)", visa_index="E28A2C11", visa_number="N")
        assert item.label["permit_code"] == "E28A" and item.label["permit_stay_index"] == "2C11"
        assert item.label["permit_number"] == "N"


@pytest.mark.parametrize("title", ["D12", "ITK D12", "Visa D12", "KITAS D12", "D12 Pre-Investment"])
def test_an_empty_or_bad_token_cannot_hide_a_different_product(title):
    for index in (None, "", "  ", ["E28A"], {"index": "E28A"}, 28, "C1 and E28A", "C22A"):
        for kind in (None, "itas"):
            item = decision(
                title,
                visa_type="KITAS E28A",
                visa_index=index,
                permit_kind=kind,
                visa_number="N",
                sponsor="S",
            )
            assert not item.visa_type and not item.printed_index and not item.settled_kind
            label = item.label or {}
            assert not label.get("permit_number") and not label.get("permit_sponsor")
            if index in (None, "", "  "):
                assert label["permit_code"] == "D12"
            else:
                assert label.get("permit_code") not in ("E28A", "C1", "D12")


@pytest.mark.parametrize("holder", [None, 5])
def test_a_named_neutral_receipt_keeps_the_same_role_and_reminders(holder):
    earlier = {
        "id": 1,
        "family_member_id": holder,
        "document_type": "D12",
        "expiry_date": "2027-01-10",
    }
    for title in ("Visa", "Visa Kunjungan"):
        for text in ("Visit Visa (C1)", "VOA", "B211A", "KITAS MERP E28A", "VISIT STAY PERMIT"):
            data = {
                "auto_triggered": False,
                "extracted_at": "2026-11-30",
                "raw_response": {
                    "full_name": "Synthetic Holder",
                    "visa_type": text,
                    "visa_number": "N",
                    "sponsor": "Issuer",
                },
            }
            plain = {
                "id": 2,
                "family_member_id": holder,
                "document_type": title,
                "expiry_date": "2027-01-18",
                "ocr_extracted_data": data,
            }
            named = dict(plain, document_type=title + " Issuer Synthetic Holder.pdf")
            if text == "Visit Visa (C1)":
                assert _alert_docs(named)[0]["code"] == "C1"
            assert _alert_docs(named) == _alert_docs(plain)
            assert _alert_docs(earlier, named) == _alert_docs(plain, earlier)
            assert "Synthetic Holder" not in str(
                resolve_permit_evidence(named["document_type"], data, CAT)
            )
            paper = dict(plain, document_type=title + " Summary Synthetic Holder")
            assert _alert_docs(paper, earlier) == _alert_docs(earlier)


def test_a_partial_caption_keeps_the_complete_card_reference():
    for code, form, stay in [
        ("E28A", "KITAS", "2C11"),
        ("D12", "ITK", "2B15"),
        ("C1", "eVisa", "2B14"),
    ]:
        for title in [f"{code} {form} {stay}", f"{form} {code}/{stay}", code + form + stay]:
            for text in (None, code):
                item = decision(title, visa_type=text, visa_number="N", sponsor="S")
                assert (item.label["permit_code"], item.label["permit_stay_index"]) == (code, stay)
                assert item.label["permit_number"] == "N" and item.label["permit_sponsor"] == "S"
    cat = dict(CAT, E28E="Registered")
    record = {"raw_response": {"visa_index": "D12", "visa_number": "X"}}
    item = resolve_permit_evidence("E28E Visa", record, cat)
    assert item.label["permit_code"] == "E28E" and not item.label["permit_number"]


@pytest.mark.parametrize(
    "title", ["eVisa D12", "Telex D12", "Visa D12 File2", "KITAS D12 Page 1", "ITK D12 June 2"]
)
def test_only_a_valid_print_can_override_the_product_on_a_scan(title):
    for index in [None, "", " ", ["E28A"], False, 28, "C22A", "C1 or E28A"]:
        for kind in [None, "itas"]:
            item = decision(
                title,
                visa_type="KITAS E28A",
                permit_kind=kind,
                visa_index=index,
                visa_number="N",
                sponsor="S",
            )
            assert not item.visa_type and not item.printed_index and not item.settled_kind
            label = item.label or {}
            assert not label.get("permit_number") and not label.get("permit_sponsor")
            if index in (None, "", " "):
                assert label["permit_code"] == "D12"
            else:
                assert label.get("permit_code") not in ("D12", "E28A", "C1")
    item = decision(title, visa_index="E28A2C11", visa_number="N", sponsor="S")
    if title == "ITK D12 June 2":
        assert item.label["permit_code"] == "D12"
        assert not item.label["permit_number"] and not item.label["permit_sponsor"]
        own = decision(title, visa_index="D122B15", visa_number="N", sponsor="S")
        assert own.label["permit_stay_index"] == "2B15"
        assert own.label["permit_number"] == "N" and own.label["permit_sponsor"] == "S"
    else:
        assert item.label["permit_code"] == "E28A" and item.label["permit_number"] == "N"


@pytest.mark.parametrize("holder", [None, 5])
def test_recognized_duration_orders_keep_historical_details_and_reminder(holder):
    for form, code in [("KITAS", "E28A"), ("Visa", "D12"), ("eVisa", "D12"), ("ITK", "D12")]:
        row = {
            "id": 1,
            "family_member_id": holder,
            "document_type": f"{form} {code}",
            "expiry_date": "2027-01-14",
            "ocr_extracted_data": {"raw_response": {"visa_number": "N", "sponsor": "S"}},
        }
        # In the existing ledger a visit anchors an ITK stamp.
        visit = {
            "id": 2,
            "document_type": "D12",
            "expiry_date": "2027-01-09",
            "family_member_id": holder,
        }
        paired = [visit] if form == "ITK" else []
        expected = _alert_docs(*paired, row)
        assert expected and expected[0]["code"] == code
        for duration in ["1 year", "2 years", "180 days", "6 bulan", "1 tahun"]:
            for title in (
                f"{form} {code} {duration}",
                f"{form} {duration} {code}",
                f"{code} {duration} {form}",
            ):
                item = decision(title, visa_number="N", sponsor="S")
                assert item.label["permit_number"] == "N" and item.label["permit_sponsor"] == "S"
                assert _alert_docs(*paired, dict(row, document_type=title)) == expected
                assert not _alert_docs(dict(row, document_type=title + " notes"))


def test_authenticate_the_whole_historical_name_before_checking_for_paperwork():
    for person in ("Synthetic Price", "Bill Synthetic", "Example Holder"):
        for title in (
            "KITAS E28A",
            "Visa E28A",
            "eVisa D12 Multiple Pre-Investment 1 year",
            "Visa",
        ):
            code = "E28A" if "E28A" in title else "D12"
            raw = {
                "full_name": person,
                "sponsor": "Example Flight",
                "visa_number": "N",
                "visa_type": code,
                "permit_kind": " ",
                "visa_index": "  ",
            }
            data = {"auto_triggered": True, "extracted_at": "2026-11-30", "raw_response": raw}
            row = {
                "id": 1,
                "expiry_date": "2027-01-18",
                "document_type": title,
                "ocr_extracted_data": data,
            }
            named = f"{title} Example Flight {person}.pdf"
            item = resolve_permit_evidence(named, data, CAT)
            assert item.label["permit_code"] == code and item.label["permit_number"] == "N"
            assert person not in repr(item)
            assert _alert_docs(row) == _alert_docs(dict(row, document_type=named))
            for paper in (named + " unrelated", f"{title} invoice Example Flight {person}"):
                assert not resolve_permit_label(paper, data, CAT)
                assert not _alert_docs(dict(row, document_type=paper))
            for key in ("visa_index", "permit_kind"):
                for invalid in (False, 0, [], {}):
                    bad = {**data, "raw_response": {**raw, key: invalid}}
                    assert not resolve_permit_label(named, bad, CAT)


def test_a_historical_family_cannot_lend_its_details_to_a_different_product():
    title = "Student KITAS (Higher Education)"
    catalogue = dict(CAT, E30B=title)
    fields = {"sponsor": "S", "visa_number": "N"}
    for extra in ({"visa_type": "eVisa D12"}, {"visa_index": "D12", "permit_kind": "evisa"}):
        result = resolve_permit_evidence(title, {"raw_response": {**fields, **extra}}, catalogue)
        assert result.label["permit_family"] == "kitas" and not result.settled_kind
        assert not result.label["permit_number"] and not result.label["permit_sponsor"]
    for extra in ({}, {"visa_index": "E30B", "permit_kind": "itas"}):
        label = resolve_permit_label(title, {"raw_response": {**fields, **extra}}, catalogue)
        assert label["permit_number"] == "N" and label["permit_sponsor"] == "S"


@pytest.mark.parametrize("holder", [None, 5])
def test_an_explicit_exit_can_name_its_card_or_verified_holder(holder):
    older = {
        "id": 1,
        "document_type": "D12",
        "expiry_date": "2027-01-04",
        "family_member_id": holder,
    }
    data = {
        "auto_triggered": False,
        "extracted_at": "2026-12-10",
        "raw_response": {"full_name": "Synthetic Holder", "visa_number": "N"},
    }
    for title in (
        "EPO KITAS E28A",
        "KITAS E28A EPO",
        "EPO Page 1",
        "Exit Permit Only Synthetic Holder",
    ):
        newer = {
            **older,
            "id": 2,
            "document_type": title,
            "expiry_date": "2027-01-09",
            "ocr_extracted_data": data,
        }
        assert not _alert_docs(older, newer)
        assert _alert_docs(dict(newer, document_type="Office " + title), older) == _alert_docs(
            older
        )


def test_an_explicit_stay_reference_does_not_take_fields_from_another_suffix():
    for fields in ({"visa_index": "D122B14", "permit_kind": "itk"}, {"visa_type": "D12 2B14"}):
        item = decision("ITK D12/2B15", visa_number="OTHER", sponsor="OTHER", **fields)
        assert item.label["permit_code"] == "D12" and item.label["permit_stay_index"] == "2B15"
        assert not item.label["permit_number"] and not item.label["permit_sponsor"]
        assert not item.settled_kind and not item.printed_index


def test_partial_print_cannot_erase_a_stay_reference_or_mask_a_conflict():
    raw = {"visa_index": "D12", "permit_kind": "itk", "visa_number": "N", "sponsor": "S"}
    for title in ("ITK D12/2B15", "D12 ITK 2B15", "ITK D122B15"):
        for caption in ("D12", "ITK D12 2B15", None):
            own = decision(title, visa_type=caption, **raw)
            assert own.label["permit_stay_index"] == "2B15" and own.label["permit_number"] == "N"
        other = decision(title, visa_type="ITK D12 2B14", **raw)
        assert other.label["permit_stay_index"] == "2B15"
        assert not other.label["permit_number"] and not other.label["permit_sponsor"]
        assert not other.settled_kind and not other.printed_index
    for title in ("ITK 2B15", "2B15 ITK", "ITK 2B15 Extension"):
        match = decision(title, **dict(raw, visa_index="D122B15"))
        assert match.label["permit_number"] == "N" and match.label["permit_stay_index"] == "2B15"
        other = decision(title, **dict(raw, visa_index="D122B14"))
        assert not other.label["permit_number"] and not other.label["permit_sponsor"]
        assert not other.settled_kind and not other.printed_index


def test_a_file_extension_or_duration_preserves_the_complete_registered_product():
    for title, code in [
        ("D12 Pre-Investment (Multiple Entry) 2 years.pdf", "D12"),
        ("C1 Tourist Visa.jpg", "C1"),
        ("Investor E28A 1 year", "E28A"),
        ("E28A Investor KITAS Page 1.PNG", "E28A"),
        ("E33F Visa Rumah Kedua Lansia Untuk 1 Tahun", "E33F"),
    ]:
        cat = dict(CAT, E33F="Second Home Visa Elderly for 1 Year")
        label = resolve_permit_label(title, None, cat)
        assert label["permit_code"] == code
        assert not resolve_permit_label("Invoice " + title, None, cat)
        assert not resolve_permit_label(title + " summary", None, cat)


@pytest.mark.parametrize("holder", [None, 5])
def test_a_decorated_card_keeps_its_details_and_ignores_a_later_attachment(holder):
    from itertools import permutations

    for suffix in permutations(["photo", "2 Tahun", "Page 1"]):
        title = "KITAS E28A 2C11 " + " ".join(suffix)
        payload = {
            "raw_response": {
                "permit_kind": "itas",
                "visa_index": "E28A2C11",
                "visa_number": "N",
                "sponsor": "S",
            }
        }
        valid = {
            "id": 2,
            "family_member_id": holder,
            "expiry_date": "2027-01-16",
            "document_type": title,
            "ocr_extracted_data": payload,
        }
        label = resolve_permit_label(title, payload, CAT)
        assert label["permit_stay_index"] == "2C11"
        assert label["permit_number"] == "N" and label["permit_sponsor"] == "S"
        for bad in ("Work Permit Letter Foto Page 2", "E28A photo Page 1", title + " invoice"):
            other = dict(valid, id=3, document_type=bad, expiry_date="2027-12-11")
            assert not resolve_permit_label(bad, payload, CAT)
            for rows in [(valid, other), (other, valid)]:
                (alert,) = _alert_docs(*rows)
                assert (alert["document_id"], alert["code"], alert["days"]) == (2, "E28A", 30)


@pytest.mark.parametrize("holder", [None, 5])
def test_a_specific_visit_cannot_turn_into_an_unrelated_stay_or_reentry(holder):
    for title in (
        "B211",
        "B-211A",
        "Visa B211A",
        "Visa on arrival",
        "VOA",
        "e-VOA",
        "Visit Visa",
        "Visitor Visa",
    ):
        for kind in ("itas", "itap", "imk"):
            raw = {
                "permit_kind": kind,
                "visa_type": "KITAS E28A",
                "visa_index": "E28A",
                "visa_number": "N",
                "sponsor": "S",
            }
            item = decision(title, **raw)
            assert not item.settled_kind and not item.printed_index
            assert not item.label or not (
                item.label["permit_number"] or item.label["permit_sponsor"]
            )
            visit = {
                "id": 1,
                "document_type": title,
                "family_member_id": holder,
                "expiry_date": "2027-04-16",
                "ocr_extracted_data": {"raw_response": raw},
            }
            other = dict(visit, id=2, document_type="Visa fee C1", expiry_date="2027-12-23")
            for rows in [(visit, other), (other, visit)]:
                (alert,) = _alert_docs(*rows)
                assert (alert["document_id"], alert["days"], alert["code"]) == (1, 120, None)


@pytest.mark.parametrize("holder", [None, 5])
def test_an_explicit_work_permit_card_is_a_stamp_but_a_work_permit_alone_is_not(holder):
    visit = {
        "id": 1,
        "family_member_id": holder,
        "document_type": "Visa D12",
        "issue_date": "2026-10-01",
        "expiry_date": "2027-07-05",
    }
    payload = {
        "raw_response": {
            "permit_kind": "itk",
            "visa_index": "D12",
            "visa_number": "N",
            "sponsor": "S",
        }
    }
    for title in ("ITK_work_permit", "ITK Work Permit D12", "ITK Work Permit foto File 2"):
        stamp = dict(
            visit,
            id=2,
            document_type=title,
            issue_date="2026-12-01",
            expiry_date="2026-12-22",
            ocr_extracted_data=payload,
        )
        assert resolve_permit_label(title, payload, CAT)["permit_number"] == "N"
        for rows in [(visit, stamp), (stamp, visit)]:
            (alert,) = _alert_docs(*rows)
            assert (alert["document_id"], alert["days"], alert["state"]) == (2, 5, "urgent")
        for name in ("Work Permit", "ITK Work permit letter D12"):
            paper = dict(stamp, document_type=name)
            for rows in [(visit, paper), (paper, visit)]:
                assert _alert_docs(*rows)[0]["document_id"] == 1
    assert (
        decision("KITAS Work Permit", permit_kind="itas", visa_index="E28A").label["permit_code"]
        == "E28A"
    )


@pytest.mark.parametrize("holder", [None, 5])
def test_a_named_service_preserves_only_the_compatible_legacy_record(holder):
    for service in ("BRIDGING", "KITAP-INV", "KITAP-DEP", "KITAP-RET"):
        name = " Bill Price"
        caption = "Bridging Visa" if service == "BRIDGING" else "KITAP"
        raw = {
            "visa_type": caption,
            "visa_index": " ",
            "visa_number": "N",
            "sponsor": "PT Flight",
            "full_name": name,
        }
        data = {"auto_triggered": False, "extracted_at": "2026-12-01", "raw_response": raw}
        original = resolve_permit_label(service, data, CAT)
        assert original["permit_number"] == "N" and original["permit_sponsor"] == "PT Flight"
        titled = service + " PT Flight" + name + ".pdf"
        assert resolve_permit_label(titled, data, CAT) == original
        wrong = decision(service, **dict(raw, visa_type="KITAS E28A"))
        assert not wrong.label["permit_number"] and not wrong.label["permit_sponsor"]
        row = {
            "id": 3,
            "document_type": titled,
            "expiry_date": "2027-01-16",
            "family_member_id": holder,
            "ocr_extracted_data": data,
        }
        other = dict(row, id=5, document_type="invoice " + titled, expiry_date="2028-12-31")
        for rows in [(row, other), (other, row)]:
            alerts = _alert_docs(*rows)
            if service == "BRIDGING":
                assert not alerts
            else:
                assert (
                    len(alerts) == 1 and alerts[0]["document_id"] == 3 and alerts[0]["days"] == 30
                )


def test_a_historical_description_does_not_select_a_suggested_replacement():
    from backend.services.crm.permit_names import HISTORICAL_NAMES

    for note in HISTORICAL_NAMES["E28G"][:2]:
        assert not resolve_permit_label(note, None, CAT)
        assert not decision("visa", visa_type=note).label
        selected = resolve_permit_label("E28G " + note, None, {**CAT, "E28G": note})
        assert selected["permit_code"] == "E28G"


@pytest.mark.parametrize("owner", [None, 5])
def test_a_current_card_or_extension_clears_a_false_expired_alert(owner):
    old = {
        "id": 1,
        "document_type": "KITAS E28A",
        "expiry_date": "2026-12-14",
        "family_member_id": owner,
    }
    assert _alert_docs(old)[0]["state"] == "expired"
    for title in (
        "kitas_card",
        "itap_card",
        "current_itas_card",
        "current_kitas_card",
        "KITAS E28A card",
        "KITAS E28A extension",
        "ITAS E28A Investor",
        "KITAS E31A Spouse",
        "KITAS E28A 2025",
        "KITAS 2025-2026",
    ):
        renewal = dict(old, id=2, document_type=title, expiry_date="2027-12-12")
        for rows in ((old, renewal), (renewal, old)):
            assert not _alert_docs(*rows)
        current = dict(renewal, expiry_date="2026-12-27")
        assert _alert_docs(current)[0]["days"] == 10
        for extra in ("invoice", "replacement fee", "application", "letter", "checklist"):
            paper = dict(renewal, document_type=title + " " + extra)
            assert _alert_docs(old, paper) == _alert_docs(paper, old) == _alert_docs(old)


@pytest.mark.parametrize("holder", [None, 5])
def test_the_reference_can_precede_follow_or_divide_an_extension(holder):
    visit = {
        "id": 1,
        "document_type": "Visa D12",
        "expiry_date": "2027-07-05",
        "issue_date": "2026-10-01",
        "family_member_id": holder,
    }
    for title in (
        "ITK D12 extension 1",
        "ITK_card",
        "ITK extension 2 D12",
        "D12 ITK 2nd extension",
        "ITK D12 Perpanjangan 2",
        "Perpanjangan ITK D12 ke-2",
        "Perpanjangan ITK D12 ke-2 card",
        "perpanjangan_itk_d12_ke_2",
        "Perpanjangan ITK ke-2",
        "Perpanjangan Izin Tinggal Kunjungan ke-2",
        "ITK D12 Extension No. 2",
        "Perpanjangan ITK D12 2",
        "Perpanjangan ITK D12 2B15",
        "Perpanjangan ITK D12 2 bulan",
    ):
        payload = {
            "raw_response": {
                "visa_index": "D122B15",
                "permit_kind": "itk",
                "sponsor": "S",
                "visa_number": "N",
            }
        }
        stamp = dict(
            visit,
            id=2,
            document_type=title,
            issue_date="2026-12-01",
            expiry_date="2026-12-22",
            ocr_extracted_data=payload,
        )
        result = resolve_permit_label(title, payload, CAT)
        assert result["permit_stay_index"] == "2B15"
        assert result["permit_number"] == "N" and result["permit_sponsor"] == "S"
        for rows in ((visit, stamp), (stamp, visit)):
            (alert,) = _alert_docs(*rows)
            assert (alert["document_id"], alert["days"], alert["state"]) == (2, 5, "urgent")
        for suffix in (" fee", " letter", " kwitansi", " invoice"):
            paper = dict(stamp, document_type=title + suffix)
            assert _alert_docs(visit, paper) == _alert_docs(paper, visit) == _alert_docs(visit)


def test_reference_dates_do_not_allow_overriding_a_selected_product():
    for tail in ("2025", "2025-2026", "May 2025", "issue 2", "reference 42", "2026-01-28"):
        title = "KITAS E28A " + tail
        wrong = decision(title, permit_kind="itas", visa_index="E33G", visa_number="N", sponsor="S")
        assert not wrong.settled_kind and wrong.label["permit_code"] == "E28A"
        assert not wrong.label["permit_number"] and not wrong.label["permit_sponsor"]
        own = decision(title, permit_kind="itas", visa_index="E28A", visa_number="N", sponsor="S")
        assert own.settled_kind == "itas"
        assert own.label["permit_number"] == "N" and own.label["permit_sponsor"] == "S"


@pytest.mark.parametrize("code", ["C22A", "C22B"])
def test_an_ambiguous_print_neither_erases_an_explicit_selection_nor_donates_fields(code):
    catalogue = {**CAT, code: "Example"}
    data = {
        "raw_response": {
            "visa_index": code,
            "visa_number": "N",
            "sponsor": "S",
            "permit_kind": "evisa",
            "visa_type": code,
        }
    }
    for title in (code, "Visa " + code, "eVisa " + code + " 2025"):
        item = resolve_permit_evidence(title, data, catalogue)
        assert item.label["permit_code"] == code
        assert not item.settled_kind and not item.printed_index
        assert not item.label["permit_number"] and not item.label["permit_sponsor"]
    for title in ("visa", "Visa C2 2" + code[-1], "Visa C22 " + code[-1] + " 2025-2026"):
        item = resolve_permit_evidence(title, data, catalogue)
        assert not item.label or item.label["permit_code"] not in ("C2", code)


@pytest.mark.parametrize("holder", [None, 5])
@pytest.mark.parametrize(
    "visit", ["VOA", "e-VOA", "Visa on Arrival", "Visa Kunjungan", "B211", "B211A", "Visitor Visa"]
)
def test_unindexed_visit_remains_a_visit_on_a_copy_or_a_derived_slot(visit, holder):
    from backend.services.crm.document_requests import derive_document_type

    expired = {
        "id": 1,
        "document_type": "KITAS E28A",
        "expiry_date": "2026-11-27",
        "family_member_id": holder,
    }
    ref = dict(expired, id=2, document_type=visit, expiry_date="2027-01-11")
    (expected,) = _alert_docs(ref)
    assert expected["document_id"] == 2 and expected["days"] == 25
    for title in (
        "Copy of " + visit,
        "photo " + visit,
        "current " + visit,
        "scan " + visit,
        visit + " original",
        visit + " scan",
        visit + " copy",
        visit + " foto",
        visit + " new",
    ):
        for t in (title, derive_document_type(title)):
            new = dict(ref, document_type=t)
            assert _alert_docs(expired, new) == _alert_docs(new, expired) == [expected]
            paper = dict(new, document_type=t + " application")
            assert (
                _alert_docs(expired, paper) == _alert_docs(paper, expired) == _alert_docs(expired)
            )


@pytest.mark.parametrize("holder", [None, 5])
@pytest.mark.parametrize(
    "prefix", ["Perpanjangan", "Extension", "Renewal", "1st extension", "Perpanjangan ke 2"]
)
def test_renewal_title_order_preserves_the_short_stamp_and_rejects_the_service_fee(prefix, holder):
    visit = {
        "id": 1,
        "document_type": "Visa D12",
        "issue_date": "2026-10-01",
        "expiry_date": "2027-07-05",
        "family_member_id": holder,
    }
    for title in (prefix + " ITK", prefix + " ITK D12", prefix + "_itk", "ITK D12 " + prefix):
        stamp = dict(
            visit, id=2, document_type=title, issue_date="2026-12-01", expiry_date="2026-12-22"
        )
        for rows in ((visit, stamp), (stamp, visit)):
            (item,) = _alert_docs(*rows)
            assert (item["document_id"], item["days"], item["state"]) == (2, 5, "urgent")
        fee = dict(stamp, document_type=title + " kwitansi")
        assert _alert_docs(visit, fee) == _alert_docs(fee, visit) == _alert_docs(visit)


@pytest.mark.parametrize("holder", [None, 5])
def test_a_complete_purpose_and_card_can_coexist_with_an_authenticated_name(holder):
    raw = {
        "full_name": "Bill Price",
        "visa_number": "N",
        "sponsor": "PT Flight",
        "visa_index": "",
        "permit_kind": None,
    }
    ocr = {"auto_triggered": True, "extracted_at": "2026-12-12", "raw_response": raw}
    for form in (
        "KITAS E28A Investor card",
        "KITAS E31A Spouse extension 1",
        "Perpanjangan ITAS E28A Investor",
        "Investor E28A KITAS card",
    ):
        title = form + " Bill Price"
        row = {
            "id": 1,
            "family_member_id": holder,
            "document_type": title,
            "expiry_date": "2026-12-27",
            "ocr_extracted_data": ocr,
        }
        item = resolve_permit_evidence(title, ocr, CAT)
        assert item.label["permit_number"] == "N" and item.label["permit_sponsor"] == "PT Flight"
        assert "Bill Price" not in str(item)
        assert _alert_docs(row)[0]["days"] == 10
        for bad in ("Receipt " + title, "Fee " + title, form + " approval letter Bill Price"):
            other = dict(row, id=2, document_type=bad, expiry_date="2027-12-17")
            assert not resolve_permit_label(bad, ocr, CAT)
            assert _alert_docs(row, other) == _alert_docs(other, row) == _alert_docs(row)


def test_a_current_stay_slot_needs_evidence_of_its_product():
    assert not resolve_permit_label("current_stay_permit", None, CAT)
    for kind in ("itk", "itas", "itap"):
        item = decision(
            "current_stay_permit", permit_kind=kind, visa_index="D122B15", visa_number="N"
        )
        assert item.settled_kind == kind and item.label["permit_number"] == "N"
        assert (item.label["permit_code"], item.label["permit_stay_index"]) == ("D12", "2B15")
    for title in (
        "E28A photo",
        "visa photo",
        "all_previous_kitas_cards",
        "sponsor_kitas_or_kitap",
        "Application VOA copy",
    ):
        assert not decision(title, permit_kind="itas", visa_index="E28A").label


@pytest.mark.parametrize(
    "pattern", ["Copy of {}", "{} scan", "photo {}", "{} card", "Foto {} halaman 2", "{} 2026"]
)
def test_presentation_keeps_an_exit_but_cannot_make_one_from_a_filing(pattern):
    for owner in (None, 5):
        current = {
            "id": 1,
            "family_member_id": owner,
            "document_type": "KITAS E28A",
            "expiry_date": "2026-12-05",
        }
        baseline = _alert_docs(current)
        assert len(baseline) == 1
        for title in ("EPO", "Exit Permit Only", "KITAS E28A EPO", "EPO KITAS E28A"):
            shown = pattern.format(title)
            for source in (shown, shown + " request", "Previous " + shown):
                closes = source == shown
                later = dict(current, id=2, document_type=source, expiry_date="2026-12-18")
                assert decision(source).exit_permit is closes
                assert decision("visa", visa_type=source).exit_permit is closes
                assert (
                    _alert_docs(current, later)
                    == _alert_docs(later, current)
                    == ([] if closes else baseline)
                )
    for text in (
        "exit card permit only",
        "renewal EPO",
        "EPO instructions",
        "EPO refusal",
        "EPO reference 1",
    ):
        assert not decision(pattern.format(text)).exit_permit


@pytest.mark.parametrize("pattern", ["Original {} copy", "{} card", "Foto {} Page 1", "{} scan"])
def test_presentation_around_a_registered_name_or_service_is_not_another_product(pattern):
    for code, role in [("E33A", "Tenaga Ahli"), ("E33C", "World Figure")]:
        name = f"Second Home Visa {role} Government Invitation"
        data = {"raw_response": {"permit_kind": "itas", "visa_index": code, "visa_number": "N"}}
        for text in (name, f"{code} {name}", f"{name} {code}"):
            shown = pattern.format(text)
            resolved = resolve_permit_evidence(shown, data, {code: name})
            assert resolved.label["permit_code"] == code and resolved.label["permit_number"] == "N"
            assert resolve_permit_evidence("Letter " + shown, data, {code: name}).attachment
    for service in ("KITAP-DEP", "KITAP-RET", "KITAP-INV", "BRIDGING"):
        shown = pattern.format(service)
        assert decision(shown, visa_type=service, visa_number="N").label["permit_number"] == "N"
        other = decision(shown, permit_kind="itas", visa_index="E28A", visa_number="N")
        assert other.label["permit_code"] == service and not other.label["permit_number"]


def test_unsupported_kind_is_ignored_only_for_the_kind_veto():
    for title in ("Visit Visa", "visit_visa_copy"):
        for words in ("D12", "Visit Visa C1", "KITAS E28A", "MERP E28A"):
            data = {"visa_type": words, "visa_number": "N"}
            assert decision(title, **data, permit_kind="unknown") == decision(title, **data)
    receipt = {
        "auto_triggered": True,
        "extracted_at": "2026-01-01",
        "raw_response": {
            "visa_number": "N",
            "visa_type": "C1",
            "full_name": "Test Holder",
            "permit_kind": "unknown",
        },
    }
    assert resolve_permit_evidence("Visit Visa Test Holder", receipt, CAT).attachment
    del receipt["raw_response"]["permit_kind"]
    assert (
        resolve_permit_evidence("Visit Visa Test Holder", receipt, CAT).label["permit_number"]
        == "N"
    )


def test_standalone_title_retains_an_unlisted_key_without_trusting_an_unknown_print():
    assert "C31" not in CAT
    for label in ("C31", "C31 copy", "Scan C31"):
        assert decision(label).label["permit_label"] == "C31"
        assert classify_immigration(label, None, CAT) == ("visit", "Visit visa", "C31")
        assert not decision(label, visa_index="C31", permit_kind="itk", visa_number="N").label
    for label in ("C31 photo", "Meeting C31", "C31 request"):
        assert not decision(label, visa_type="C31").label


def test_qualified_title_has_priority_over_codes_in_the_published_description():
    from backend.services.crm.permit_names import HISTORICAL_NAMES

    for note in HISTORICAL_NAMES["E28G"][:2]:
        catalogue = {**CAT, "E28G": note}
        assert not resolve_permit_label("Copy of " + note, None, catalogue)
        for shown in (f"Copy of {note} E28G", f"E28G {note} scan"):
            assert resolve_permit_label(shown, None, catalogue)["permit_code"] == "E28G"
    receipt = {"raw_response": {"visa_number": "N", "visa_index": "C1", "permit_kind": "evisa"}}
    catalogue = {"C1": "C1 - Tourism", "A1": "A1 - Tourism"}
    for title in ("Foto Tourism", "Tourism C1 photo", "Foto C1 Tourism"):
        assert resolve_permit_label(title, receipt, catalogue)["permit_number"] == "N"
    for title in ("Foto C1", "Visa Photo", "Foto Tourism receipt", "Foto Tourism costs"):
        assert resolve_permit_label(title, receipt, catalogue) is None


@pytest.mark.parametrize("owner", [None, 5])
def test_a_dated_copy_still_replaces_the_expired_card(owner):
    from backend.services.crm.document_requests import derive_document_type

    old = {
        "id": 1,
        "document_type": "KITAS E28A",
        "family_member_id": owner,
        "expiry_date": "2026-11-27",
    }
    baseline = _alert_docs(old)
    assert baseline[0]["state"] == "expired"
    for form in ("KITAS E28A", "VOA", "Visitor Visa", "KITAP", "ITAS", "B211A"):
        for pattern in (
            "{} 12 March 2026",
            "{} March 12, 2026",
            "{} scan copy",
            "Scan copy of {}",
            "{} 12 Maret 2026",
            "{} Februari 2026",
            "12 Desember 2026 {}",
            "1st extension {}",
            "Scanned copy of {}",
            "Foto {} 13 Agustus 2026 Page 1",
            "Current {} 15th October 2026 copy",
        ):
            title = pattern.format(form)
            for value in (title, derive_document_type(title)):
                new = dict(old, id=2, document_type=value, expiry_date="2027-01-11")
                for pair in [(new, old), (old, new)]:
                    (alert,) = _alert_docs(*pair)
                    assert (alert["document_id"], alert["days"]) == (2, 25)
                assert _alert_docs(old, dict(new, document_type=value + " receipt")) == baseline
    for value in ("KITAS E28A 12 March 2026", "Scan copy of KITAS E28A"):
        item = decision(value, visa_index="E33G", permit_kind="itas", visa_number="N")
        assert item.label["permit_code"] == "E28A" and not item.label["permit_number"]
    for value in ("Family card KITAS E31A", "Copy of Family Card KITAS", "Kartu Keluarga E31A"):
        assert decision(value, visa_index="E31A", permit_kind="itas").attachment
    assert (
        decision("Family KITAS E31A card", visa_index="E31A", permit_kind="itas").settled_kind
        == "itas"
    )
