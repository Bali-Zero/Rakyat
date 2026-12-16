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
