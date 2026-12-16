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
