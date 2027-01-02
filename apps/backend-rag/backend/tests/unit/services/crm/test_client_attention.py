"""Synthetic tests for the client "needs attention" builder (owner rules 2026-11-03).

Every rule has a guilt case (it fires) and an innocence case (it stays quiet).
No real client data: names and ids are placeholders.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

import pytest

from backend.services.crm.client_attention import (
    ENTRY,
    VISIT,
    build_client_attention,
    classify_immigration,
    read_immigration,
)
from backend.services.crm.stay_dates import StayDate, decide_stay

TODAY = date(2026, 11, 3)


def d(offset: int, base: date = TODAY) -> date:
    return base + timedelta(days=offset)


def doc(doc_id: int, doc_type: str, expiry: date | None, **kw: Any) -> dict[str, Any]:
    row = {
        "id": doc_id,
        "document_type": doc_type,
        "status": "active",
        "expiry_date": expiry,
        "issue_date": None,
        "fiscal_year": None,
        "family_member_id": None,
        "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "deleted_at": None,
        "is_archived": False,
        "ocr_extracted_data": None,
    }
    row.update(kw)
    return row


def ocr(visa_type: str) -> dict[str, Any]:
    return {"raw_response": {"visa_type": visa_type}}


def run(
    documents: list[dict[str, Any]] | None = None,
    *,
    today: date = TODAY,
    client: dict[str, Any] | None = None,
    family: list[dict[str, Any]] | None = None,
    companies: list[dict[str, Any]] | None = None,
    lkpm: list[dict[str, Any]] | None = None,
    company_docs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return build_client_attention(
        client=client or {"id": 1, "full_name": "Client A"},
        family_members=family or [],
        documents=documents or [],
        company_links=companies or [],
        lkpm_reports=lkpm or [],
        company_documents=company_docs or [],
        today=today,
    )


def of_kind(result: dict[str, Any], kind: str) -> list[dict[str, Any]]:
    return [i for i in result["attention"] if i["kind"] == kind]


# ── classifier ──────────────────────────────────────────────────────────────


def test_classifier_buckets() -> None:
    assert classify_immigration("kitas", None)[:2] == ("stay", "KITAS")
    assert classify_immigration("itap", None)[:2] == ("stay", "KITAP")
    assert classify_immigration("visa", "Visa Tinggal Terbatas (E28A)")[1:] == ("KITAS", "E28A")
    assert classify_immigration("visa", "VOA")[0] == "visit"
    assert classify_immigration("visa", "B211A Visit Visa")[0] == "visit"
    assert classify_immigration("visa", "D12 Pre-Investment")[0] == "visit"
    assert classify_immigration("e_visa", None)[0] == "visit"
    assert classify_immigration("itk", None)[0] == "itk"
    assert classify_immigration("visa", "VISIT STAY PERMIT")[0] == "itk"
    assert classify_immigration("epo", None)[0] == "epo"


def test_classifier_innocence_non_immigration_and_unknown() -> None:
    assert classify_immigration("passport", None) is None
    assert classify_immigration("misc_document", None) is None
    # A specific non-permit type must not borrow a permit from its OCR text.
    assert classify_immigration("rptka", "KITAS E28A") is None


# ── stay permits and supersession ───────────────────────────────────────────


def test_kitas_90_day_boundary() -> None:
    urgent = run([doc(1, "kitas", d(90))])["attention"]
    assert [(i["label"], i["state"], i["days"]) for i in urgent] == [("KITAS", "urgent", 90)]
    assert run([doc(1, "kitas", d(91))])["attention"] == []
    expired = run([doc(1, "kitas", d(0))])["attention"]
    assert expired[0]["state"] == "expired"
    assert run([doc(1, "kitas", d(-5))])["attention"][0]["state"] == "expired"


def test_kitap_label_and_code() -> None:
    item = run([doc(1, "visa", d(30), ocr_extracted_data=ocr("KITAP E28A"))])["attention"][0]
    assert (item["label"], item["code"], item["state"]) == ("KITAP", "E28A", "urgent")


def test_older_expired_kitas_hidden_by_newer() -> None:
    result = run([doc(1, "kitas", d(-200)), doc(2, "kitas", d(300))])
    assert result["attention"] == []


def test_lone_expired_kitas_is_shown() -> None:
    result = run([doc(1, "kitas", d(-200))])
    assert [(i["state"], i["document_id"]) for i in result["attention"]] == [("expired", 1)]


def test_supersession_ties_prefer_later_issue_then_upload() -> None:
    a = doc(1, "kitas", d(10), issue_date=d(-300))
    b = doc(2, "kitas", d(10), issue_date=d(-100))
    assert run([a, b])["attention"][0]["document_id"] == 2
    c = doc(3, "kitas", d(10), created_at=datetime(2026, 2, 1, tzinfo=timezone.utc))
    e = doc(4, "kitas", d(10), created_at=datetime(2026, 3, 1, tzinfo=timezone.utc))
    assert run([c, e])["attention"][0]["document_id"] == 4


def test_newer_visit_visa_supersedes_expired_kitas() -> None:
    result = run([doc(1, "kitas", d(-10)), doc(2, "visa", d(60), ocr_extracted_data=ocr("VOA"))])
    assert [(i["label"], i["state"]) for i in result["attention"]] == [("Visit visa", "upcoming")]


def permit(documents: list[dict[str, Any]]) -> tuple[Any, ...] | None:
    """The one permit item of these documents, as (label, date)."""
    items = of_kind(run(documents), "permit")
    assert len(items) <= 1
    return (items[0]["label"], items[0]["date"]) if items else None


def told(label: str, offset: int) -> tuple[str, str]:
    return label, d(offset).isoformat()


def test_the_last_day_to_enter_of_an_e_visa_is_never_the_end_of_a_stay() -> None:
    evisa = doc(1, "kitas", d(30), issue_date=d(-60))
    assert permit([evisa]) is None
    assert permit([doc(1, "kitas", d(30), issue_date=d(-59))]) is None  # without the first day
    assert permit([doc(1, "kitas", d(30), issue_date=d(-61))]) == told("KITAS", 30)
    titles = [("evisa", "Visa Tinggal Terbatas"), ("e-visa", "Limited Stay Visa"), ("visa", "VTT")]
    for filed, text in [*titles, ("visa", "VTT-314"), ("visa", "Visa Tinggal Terbatas")]:
        other = doc(3, filed, d(30), issue_date=d(-60), ocr_extracted_data=ocr(text))
        assert permit([other]) is None
        assert permit([other, doc(2, "kitas", d(60), issue_date=d(-300))]) == told("KITAS", 60)
    # It does not hide the permit of somebody who is here, nor the day on which it ended.
    assert permit([evisa, doc(2, "kitas", d(20), issue_date=d(-300))]) == told("KITAS", 20)
    assert permit([evisa, doc(2, "visit visa", d(5), issue_date=d(-80))]) == told("Visit visa", 5)
    assert permit([evisa, doc(2, "kitas", d(-5), issue_date=d(-300))]) == told("KITAS", -5)
    # A visit that a stamp extended, by somebody who already has the e-visa for the KITAS.
    visit = [
        doc(2, "visit visa", d(-30), issue_date=d(-120)),
        doc(3, "itk", d(16), issue_date=d(-70)),
    ]
    assert permit([*visit, evisa]) == told("Visit visa", 16)
    # The same day in the fields of a family member is not a second paper.
    son = [{"id": 5, "full_name": "Son", "current_visa_type": "E31B", "visa_expiry": d(30)}]
    assert of_kind(run([{**evisa, "family_member_id": 5}], family=son), "permit") == []
    assert len(of_kind(run([], family=son), "permit")) == 1


def test_the_permit_given_last_replaces_the_earlier_one_even_when_it_ends_first() -> None:
    kitas = doc(1, "kitas", d(300), issue_date=d(-60))
    assert permit([kitas, doc(2, "kitap", d(40), issue_date=d(-10))]) == told("KITAP", 40)
    assert permit([kitas, doc(2, "kitas", d(40), issue_date=d(-10))]) == told("KITAS", 40)
    d12 = doc(3, "visit visa", d(300), issue_date=d(-60))
    assert permit([d12, doc(2, "kitas", d(40), issue_date=d(-10))]) == told("KITAS", 40)
    # A visa for many entries outlives each visit.
    assert permit([d12, doc(2, "visit visa", d(40), issue_date=d(-10))]) == told("Visit visa", 300)
    back = doc(4, "visit visa", d(50), issue_date=d(-5))
    # Both visit visas came after this KITAS: the one that ends last, here too.
    assert permit([doc(5, "kitas", d(400), issue_date=d(-300)), d12, back]) == told(
        "Visit visa", 300
    )
    assert permit([d12, doc(2, "kitas", d(200), issue_date=d(-30)), back]) == told("Visit visa", 50)


def test_a_visit_visa_for_the_next_trip_does_not_hide_the_stay_that_is_running() -> None:
    visa = doc(2, "visit visa", d(80), issue_date=d(-10))
    near, far = (
        doc(1, "kitas", d(5), issue_date=d(-360)),
        doc(1, "kitas", d(300), issue_date=d(-65)),
    )
    assert permit([near, visa]) == told("KITAS", 5)
    assert permit([doc(1, "kitas", d(0), issue_date=d(-360)), visa]) == told("KITAS", 0)
    assert permit([far, visa]) == told("Visit visa", 80)  # they had left that KITAS
    assert permit([doc(1, "kitas", d(-1), issue_date=d(-360)), visa]) == told("Visit visa", 80)
    assert permit([near, visa, doc(3, "itk", d(50), issue_date=d(-3))]) == told("Visit visa", 50)
    first = [doc(1, "visit visa", d(90), issue_date=d(-90)), doc(3, "itk", d(9), issue_date=d(-50))]
    assert permit([*first, doc(2, "visit visa", d(120), issue_date=d(-10))]) == told(
        "Visit visa", 9
    )
    assert permit([near, doc(3, "epo", d(6), issue_date=d(-12)), visa]) == told("Visit visa", 80)


def test_a_permit_with_no_issue_date_was_given_by_the_day_it_was_uploaded() -> None:
    newer = doc(2, "kitas", d(40), issue_date=d(-10))
    assert permit([doc(1, "kitas", d(80)), newer]) == told("KITAS", 40)
    filed_today = doc(1, "kitas", d(80), created_at=datetime(2026, 11, 3, tzinfo=timezone.utc))
    assert permit([filed_today, newer]) == told("KITAS", 80)
    # No stay lasts zero days: that issue date was misread, and proves nothing.
    misread = doc(3, "kitas", d(-5), issue_date=d(-5))
    assert permit([doc(1, "kitas", d(80), issue_date=d(-90)), misread]) == told("KITAS", 80)


def test_an_exit_closes_the_stay_before_it_and_not_the_one_after() -> None:
    kitas = doc(1, "kitas", d(80), issue_date=d(-200))
    for left in (
        doc(2, "epo", d(-3), issue_date=d(-10)),
        # No issue date: its own date, or its upload when that came first, says when.
        doc(2, "epo", d(-3), created_at=datetime(2026, 11, 3, tzinfo=timezone.utc)),
        doc(2, "epo", d(90), created_at=datetime(2026, 10, 24, tzinfo=timezone.utc)),
        doc(2, "visa", d(-3), issue_date=d(-10), file_name="20261024 EPO - CLIENT A.pdf"),
        doc(2, "kitas", d(-3), issue_date=d(-10), file_name="TSP - CLIENT A.pdf"),
    ):
        assert permit([kitas, left]) is None
        new = doc(3, "kitas", d(60), issue_date=d(-3))
        assert permit([kitas, left, new]) == told("KITAS", 60)
    on_one_day = doc(3, "kitas", d(60), issue_date=d(-10))
    assert permit([kitas, doc(2, "epo", d(-3), issue_date=d(-10)), on_one_day]) == told("KITAS", 60)
    # With no issue date an exit was given in the 30 days before its own. A permit of those days
    # can be the older or the newer one: the one that ends last speaks.
    undated = doc(2, "epo", d(5), created_at=datetime(2026, 11, 15, tzinfo=timezone.utc))
    assert permit([kitas, undated]) is None
    assert permit([doc(3, "kitas", d(60), issue_date=d(0)), undated]) == told("KITAS", 60)
    assert permit([doc(3, "kitas", d(60), issue_date=d(-25)), undated]) == told("KITAS", 60)
    assert permit([doc(3, "kitas", d(60), issue_date=d(-26)), undated]) is None
    # A permit of those days is not lost behind an older one that the exit closed and that ends last.
    older, middle = (
        doc(1, "kitas", d(58), issue_date=d(-200)),
        doc(3, "kitas", d(50), issue_date=d(-20)),
    )
    assert permit([older, undated]) is None
    assert permit([older, middle, undated]) == told("KITAS", 50)
    # An exit can be given for one day. One given after its own last day was misread.
    new = doc(3, "kitas", d(60), issue_date=d(-3))
    assert permit([kitas, doc(2, "epo", d(-10), issue_date=d(-10)), new]) == told("KITAS", 60)
    misread = doc(
        2, "epo", d(-10), issue_date=d(20), created_at=datetime(2026, 11, 3, tzinfo=timezone.utc)
    )
    assert permit([kitas, misread, new]) == told("KITAS", 60)
    assert permit([kitas, misread]) is None
    filed = {"issue_date": d(-10), "file_name": "EPO - CLIENT A.pdf"}
    assert permit([kitas, doc(2, "immigration_document", d(-3), **filed)]) is None
    assert permit([kitas, doc(2, "misc_document", d(-3), **filed)]) == told("KITAS", 80)
    innocent = doc(
        2, "visa", d(70), file_name="EPOXY TRADING - visa.pdf", ocr_extracted_data=ocr("VOA")
    )
    assert permit([innocent]) == told("Visit visa", 70)


def test_the_kind_that_the_reader_of_documents_declares_wins() -> None:
    def read(kind: str, offset: int, issued: int) -> dict[str, Any]:
        reading = {"raw_response": {"visa_type": "E28A", "permit_kind": kind}}
        return doc(2, "visa", d(offset), issue_date=d(issued), ocr_extracted_data=reading)

    kitas = doc(1, "kitas", d(20), issue_date=d(-300))
    assert permit([kitas, read("imk", 700, -5)]) == told("KITAS", 20)
    assert permit([read("imk", 30, -5)]) is None
    assert permit([read("evisa", 30, -5)]) is None
    assert permit([read("itas", 30, -5)]) == told("KITAS", 30)
    assert permit([read("itas", 30, -60)]) == told("KITAS", 30)
    assert permit([read("itap", 30, -5)]) == told("KITAP", 30)
    named = {**read("evisa", 30, -60), "file_name": "EPO - CLIENT A.pdf"}
    assert permit([kitas, named]) == told("KITAS", 20)
    visit = doc(1, "visit visa", d(10), issue_date=d(-20))
    assert permit([visit, read("itk", 40, -5)]) == told("Visit visa", 40)


def test_an_old_stamp_filed_late_does_not_end_a_new_visa() -> None:
    late = datetime(2026, 11, 2, tzinfo=timezone.utc)
    visit = doc(1, "visit visa", d(60), issue_date=d(-30))
    assert permit([visit, doc(2, "itk", d(-40), created_at=late)]) == told("Visit visa", 60)
    assert permit([visit, doc(2, "itk", d(20), created_at=late)]) == told("Visit visa", 20)
    # With no issue date on the visa nothing says that the stamp is the older one.
    undated = doc(1, "visit visa", d(60), created_at=datetime(2026, 11, 1, tzinfo=timezone.utc))
    assert permit([undated, doc(2, "itk", d(-40), created_at=late)]) == told("Visit visa", -40)


def test_ignored_documents() -> None:
    for extra in (
        {"deleted_at": datetime(2026, 10, 1, tzinfo=timezone.utc)},
        {"is_archived": True},
        {"status": "rejected"},
    ):
        assert run([doc(1, "kitas", d(-5), **extra)])["attention"] == []
    # A deleted newer KITAS must not hide the live older one.
    deleted_newer = doc(2, "kitas", d(400), deleted_at=datetime(2026, 10, 1, tzinfo=timezone.utc))
    assert run([doc(1, "kitas", d(-5)), deleted_newer])["attention"][0]["document_id"] == 1


# ── visit visa and ITK ──────────────────────────────────────────────────────


def visit(doc_id: int = 1, expiry: date = d(20), **kw: Any) -> dict[str, Any]:
    return doc(doc_id, "visa", expiry, ocr_extracted_data=ocr("VOA"), **kw)


def test_visit_visa_separators_preserve_the_itk_warning_and_stay_date() -> None:
    for label in ("Visit-Visa", "Visit_Visa", "Visit   Visa", "Visit–Visa"):
        for kind, raw in ((label, None), ("visa", label)):
            assert classify_immigration(kind, raw)[0] == "visit"
            entry = doc(1, kind, d(20), ocr_extracted_data=ocr(raw or ""), issue_date=d(-30))
            missing = run([entry])["attention"][0]
            assert (missing["note"], missing["date"]) == ("itk_missing", d(20).isoformat())
            stamp = doc(2, "ITK", d(65), issue_date=d(-10))
            found = run([entry, stamp])["attention"][0]
            assert (found["note"], found["date"]) == (None, d(65).isoformat())
    assert classify_immigration("visa", "EITK / Visit-Visa")[0] == "itk"


def test_reentry_labels_are_never_stay_or_visit_dates() -> None:
    for label in ("EIMK E28A", "IMK D12", "E28A Ijin Masuk Kembali", "MERP C1", "B211 IMK"):
        assert classify_immigration("visa", label) is None
        assert classify_immigration(label, None) is None
    assert classify_immigration("visa", "EITAS E28A")[0] == "stay"


def test_combined_stay_and_reentry_keep_urgent_and_expired_alerts() -> None:
    for title, days, state in (
        ("E28A LIMITED STAY PERMIT / RE-ENTRY PERMIT", 20, "urgent"),
        ("E28A KITAS + MERP", -5, "expired"),
        ("EITAS / EIMK", 5, "urgent"),
        ("KITAS / IMK C1", 5, "urgent"),
    ):
        item = run([doc(1, "visa", d(days), ocr_extracted_data=ocr(title))])["attention"]
        assert [(i["label"], i["state"]) for i in item] == [("KITAS", state)]


def test_combined_renewal_supersedes_the_expired_stay() -> None:
    old = doc(1, "visa", d(-5), ocr_extracted_data=ocr("E28A KITAS"))
    new = doc(2, "visa", d(330), ocr_extracted_data=ocr("E28A KITAS + MERP"))
    assert run([old, new])["attention"] == []


def test_combined_itk_stamp_sets_the_visit_date() -> None:
    entry = visit(expiry=d(5), issue_date=d(-30))
    stamp = doc(2, "visa", d(100), issue_date=d(-10), ocr_extracted_data=ocr("ITK / IMK"))
    result = run([entry, stamp])["attention"][0]
    assert (result["date"], result["note"], result["document_id"]) == (d(100).isoformat(), None, 2)


def test_merp_is_not_the_only_signal_on_a_combined_visit_title() -> None:
    for title in (
        "D12 Visit Visa + MERP",
        "D12 Pre-Entry Visa",
        "VOA / IMK",
        "C1 Electronic Visa / IMK",
    ):
        assert classify_immigration("visa", title)[0] == "visit"
    assert classify_immigration("visa", "D12 Re-entry Permit") is None


def test_visit_without_itk_is_flagged_itk_missing() -> None:
    item = run([visit(expiry=d(20))])["attention"][0]
    assert (item["state"], item["note"], item["date"]) == (
        "upcoming",
        "itk_missing",
        d(20).isoformat(),
    )
    assert run([visit(expiry=d(14))])["attention"][0]["state"] == "urgent"
    assert run([visit(expiry=d(15))])["attention"][0]["state"] == "upcoming"
    assert run([visit(expiry=d(0))])["attention"][0]["state"] == "expired"


def test_visit_with_itk_uses_itk_expiry() -> None:
    v = visit(expiry=d(5), issue_date=d(-30))
    itk = doc(2, "itk", d(100), issue_date=d(-10))
    item = run([v, itk])["attention"][0]
    assert (item["state"], item["note"], item["date"], item["document_id"]) == (
        "upcoming",
        None,
        d(100).isoformat(),
        2,
    )


def test_itk_issued_before_visa_does_not_extend_it() -> None:
    v = visit(expiry=d(5), issue_date=d(-30))
    old_itk = doc(2, "itk", d(100), issue_date=d(-60))
    item = run([v, old_itk])["attention"][0]
    assert item["note"] == "itk_missing" and item["state"] == "urgent"


def test_itk_without_issue_dates_uses_upload_order() -> None:
    v = visit(created_at=datetime(2026, 5, 1, tzinfo=timezone.utc))
    later = doc(2, "itk", d(90), created_at=datetime(2026, 6, 1, tzinfo=timezone.utc))
    earlier = doc(3, "itk", d(200), created_at=datetime(2026, 4, 1, tzinfo=timezone.utc))
    item = run([v, later, earlier])["attention"][0]
    assert item["document_id"] == 2 and item["note"] is None


def test_a_later_itk_that_ends_before_the_visa_decides_the_stay() -> None:
    # INTENDED (gate #24 round 2 read it as a defect): the authorized stay of a
    # visit visa ends with its ITK, not with the e-Visa's validity (Permenkumham
    # 29/2021 art. 2). An ITK issued after the visa that ends before the visa
    # document sets the date; once it has passed, the stay is expired.
    v = visit(expiry=d(25), issue_date=d(-30))
    itk = doc(2, "itk", d(-4), issue_date=d(-20))
    item = run([v, itk])["attention"][0]
    assert (item["state"], item["date"], item["note"], item["document_id"]) == (
        "expired",
        d(-4).isoformat(),
        None,
        2,
    )
    # The same when only the upload order relates them.
    v2 = visit(expiry=d(25), created_at=datetime(2026, 5, 1, tzinfo=timezone.utc))
    itk2 = doc(3, "itk", d(-4), created_at=datetime(2026, 6, 1, tzinfo=timezone.utc))
    item2 = run([v2, itk2])["attention"][0]
    assert (item2["state"], item2["document_id"]) == ("expired", 3)


def test_company_document_model_declares_fiscal_year() -> None:
    # Gate #24 round 2: the profile selects cd.fiscal_year (smallint in prod);
    # a database bootstrapped from the models must have it too.
    from backend.app.modules.crm.company_models import CompanyDocument

    col = CompanyDocument.__table__.columns["fiscal_year"]
    assert col.nullable and col.type.python_type is int


# ── passport ────────────────────────────────────────────────────────────────


def test_passport_240_day_boundary_and_expired() -> None:
    cl = lambda n: {"id": 1, "full_name": "Client A", "passport_expiry": d(n)}  # noqa: E731
    assert run(client=cl(240))["attention"][0]["state"] == "urgent"
    assert run(client=cl(241))["attention"] == []
    assert run(client=cl(-1))["attention"][0]["state"] == "expired"


def test_a_passport_is_still_valid_on_its_last_day_and_stays_in_the_list() -> None:
    client = {"id": 1, "full_name": "Client A", "passport_expiry": d(0)}
    result = run(client=client)
    (item,) = result["attention"]
    assert (item["kind"], item["state"], item["days"]) == ("passport", "urgent", 0)
    assert result["attention_stats"]["urgent"] == 1
    assert result["attention_stats"]["expired"] == 0


def test_a_stay_permit_is_still_expired_on_its_last_day() -> None:
    """The owner's rule of 2026-11-03 for KITAS and KITAP: ``expired`` at <= 0."""
    (item,) = run([doc(1, "kitas", d(0))])["attention"]
    assert (item["kind"], item["state"], item["days"]) == ("permit", "expired", 0)


def test_year_one_document_dates_are_ignored_like_null() -> None:
    client = {"id": 1, "full_name": "Client A", "passport_expiry": date(1, 1, 1)}
    passport = doc(1, "passport", date(1, 1, 1))
    kitas = doc(2, "kitas", date(1, 1, 1))

    assert run([passport, kitas], client=client)["attention"] == []


def test_only_latest_passport_counts_and_dedupes_field_and_doc() -> None:
    client = {"id": 1, "full_name": "Client A", "passport_expiry": d(-100)}
    renewed = doc(7, "passport", d(2000))
    assert run([renewed], client=client)["attention"] == []
    same = doc(8, "passport", d(-100))
    items = run([same], client=client)["attention"]
    assert len(items) == 1 and items[0]["document_id"] == 8


# ── family members ──────────────────────────────────────────────────────────


def test_family_member_label_comes_from_real_permit() -> None:
    fam = [
        {
            "id": 5,
            "full_name": "Member B",
            "current_visa_type": "KITAS E31A",
            "visa_expiry": d(40),
            "passport_expiry": None,
        }
    ]
    item = run(family=fam)["attention"][0]
    assert (item["label"], item["subject"], item["subject_id"], item["subject_name"]) == (
        "KITAS",
        "family_member",
        5,
        "Member B",
    )
    assert item["code"] == "E31A"


def test_family_member_documents_do_not_leak_to_client() -> None:
    fam = [{"id": 5, "full_name": "Member B", "current_visa_type": None, "visa_expiry": None}]
    result = run([doc(1, "kitas", d(-3), family_member_id=5)], family=fam)
    assert [(i["subject"], i["subject_id"]) for i in result["attention"]] == [("family_member", 5)]


def test_family_visit_permit_from_fields_takes_its_itk() -> None:
    # Gate #24 round 1: the permit read from the member's fields had no issue
    # or upload time, so no ITK could ever extend it.
    fam = [{"id": 5, "full_name": "Member B", "current_visa_type": "VOA", "visa_expiry": d(-3)}]
    itk = doc(9, "itk", d(27), family_member_id=5)
    item = run([itk], family=fam)["attention"][0]
    assert (item["state"], item["date"], item["note"], item["document_id"]) == (
        "upcoming",
        d(27).isoformat(),
        None,
        9,
    )


def test_family_visit_permit_ignores_an_itk_that_ends_before_it() -> None:
    fam = [{"id": 5, "full_name": "Member B", "current_visa_type": "VOA", "visa_expiry": d(-3)}]
    old_itk = doc(9, "itk", d(-40), family_member_id=5)
    item = run([old_itk], family=fam)["attention"][0]
    assert (item["state"], item["note"]) == ("expired", "itk_missing")


def test_a_visa_titled_vtt_hides_no_permit_when_it_can_not_be_a_last_day_to_enter() -> None:
    kitas = doc(1, "kitas", d(20), issue_date=d(-345))
    for issued in (None, d(-30), d(70)):
        vtt = doc(2, "visa", d(60), issue_date=issued, ocr_extracted_data=ocr("VTT-314"))
        assert [i["date"] for i in of_kind(run([kitas, vtt]), "permit")] == [d(20).isoformat()]
        assert of_kind(run([vtt]), "permit") == []


@pytest.mark.parametrize("text", ["VTT", "VTT-314"])
def test_an_older_reading_titled_vtt_says_a_last_day_to_enter(text: str) -> None:
    def read(days: int) -> Any:  # no kind was declared: the days from issue to expiry tell
        paper = doc(1, "visa", d(30), issue_date=d(30 - days), ocr_extracted_data=ocr(text))
        return read_immigration(paper)

    assert [(read(days).bucket, read(days).expiry) for days in (89, 90)] == [(ENTRY, d(30))] * 2
    assert read(88) is read(91) is None


def test_the_last_day_to_enter_in_its_own_field_is_read_for_a_visa_to_enter_with() -> None:
    def read(kind: str | None, text: str) -> Any:
        reading = {"visa_type": text, "permit_kind": kind, "entry_deadline": d(40).isoformat()}
        raw = {"raw_response": reading}
        return read_immigration(doc(1, "visa", None, issue_date=d(-50), ocr_extracted_data=raw))

    for text in ("E31B", "VTT"):
        assert (read("evisa", text).bucket, read("evisa", text).expiry) == (ENTRY, d(40))
    assert (read("evisa", "D12").bucket, read("evisa", "D12").expiry) == (VISIT, d(40))
    assert read("itas", "E31B") is None  # a permit says its own end


def test_a_stamp_uploaded_with_its_visa_extends_the_visit_when_it_ends_later() -> None:
    visa, stamp = doc(1, "visit visa", d(20)), doc(2, "itk", d(60))  # one upload, no issue dates
    assert [i["date"] for i in of_kind(run([visa, stamp]), "permit")] == [d(60).isoformat()]
    shorter = {**stamp, "expiry_date": d(10)}
    assert [i["date"] for i in of_kind(run([visa, shorter]), "permit")] == [d(20).isoformat()]


def test_a_family_field_copied_from_a_paper_does_not_outlive_it() -> None:
    def told_of(field: str, offset: int, *papers: dict[str, Any]) -> list[tuple[str, str]]:
        son = {"id": 5, "full_name": "Son", "current_visa_type": field, "visa_expiry": d(offset)}
        result = run([{**p, "family_member_id": 5} for p in papers], family=[son])
        return [(i["label"], i["date"]) for i in of_kind(result, "permit")]

    d12 = doc(1, "visit visa", d(300), issue_date=d(-60))
    kitas = doc(2, "kitas", d(40), issue_date=d(-10))
    assert told_of("D12", 300, d12, kitas) == [told("KITAS", 40)]
    assert told_of("D12", 300, d12) == [told("Visit visa", 300)]
    closed = doc(3, "epo", d(-3), issue_date=d(-5))
    assert told_of("E31B", 40, kitas, closed) == []
    assert told_of("E31B", 50, kitas) == [told("KITAS", 50)]
    # Copied from the stamp of a stay whose permit was never filed: as old as the stamp.
    stamp = doc(4, "itk", d(40), issue_date=d(-50))
    assert told_of("E31B", 40, stamp) == [told("KITAS", 40)]
    assert told_of("B211A", 40, stamp) == [told("Visit visa", 40)]
    assert told_of("E31B", 40, stamp, closed) == told_of("B211A", 40, stamp, closed) == []
    # An e-visa with the same last day to enter takes nothing from the stamp. Alone, it says it all,
    # also when the day is where the reader of documents keeps it.
    evisa = doc(5, "visa", d(40), issue_date=d(-50), ocr_extracted_data=ocr("Limited Stay Visa"))
    assert told_of("B211A", 40, stamp, evisa) == [told("Visit visa", 40)]
    reading = {"visa_type": "E31B", "permit_kind": "evisa", "entry_deadline": d(40).isoformat()}
    read = {**evisa, "expiry_date": None, "ocr_extracted_data": {"raw_response": reading}}
    assert told_of("E31B", 40, evisa) == told_of("E31B", 40, read)
    assert ("KITAS", d(40).isoformat()) not in told_of("E31B", 40, read)


def test_a_family_field_copied_from_a_stamp_has_its_stamp() -> None:
    son = {"id": 5, "full_name": "Son", "current_visa_type": "B211A", "visa_expiry": d(40)}
    for issue in (None, d(-50)):
        stamp = doc(4, "itk", d(40), issue_date=issue, family_member_id=5)
        item = run([stamp], family=[son])["attention"][0]
        assert (item["date"], item["note"], item["document_id"]) == (d(40).isoformat(), None, 4)


def test_unclassifiable_family_visa_gives_no_item() -> None:
    fam = [{"id": 5, "full_name": "Member B", "current_visa_type": "???", "visa_expiry": d(-3)}]
    assert run(family=fam)["attention"] == []


# ── LKPM ────────────────────────────────────────────────────────────────────

CO = [{"company_id": 9, "company_name": "PT Synthetic"}]


def rep(quarter: str, year: int, **kw: Any) -> dict[str, Any]:
    row = {
        "company_id": 9,
        "quarter": quarter,
        "year": year,
        "status": "draft",
        "oss_submitted": False,
        "has_receipts": False,
    }
    row.update(kw)
    return row


def lkpm_state(today: date, **kw: Any) -> dict[str, Any] | None:
    items = of_kind(
        run(today=today, companies=CO, lkpm=[rep("Q3", 2026, status="approved")], **kw), "lkpm"
    )
    return items[0] if items else None


def test_lkpm_boundaries_q4() -> None:
    assert lkpm_state(date(2026, 12, 21)) is None  # Q3 done+closed, Q4 countdown not begun
    up = lkpm_state(date(2026, 12, 22))
    assert (up["label"], up["state"], up["days"], up["opens_on"], up["date"]) == (
        "LKPM Q4 2026",
        "upcoming",
        10,
        "2027-01-01",
        "2027-01-10",
    )
    # OSS moved Q4 2026 to 1-10 January 2027.
    first = lkpm_state(date(2027, 1, 1))
    assert (first["state"], first["days"]) == ("open", 9)
    last = lkpm_state(date(2027, 1, 10))
    assert (last["state"], last["days"], last["date"]) == ("open", 0, "2027-01-10")
    over = lkpm_state(date(2027, 1, 11))
    assert (over["state"], over["days"]) == ("overdue", -1)
    # Overdue is time-boxed: close + 30 days still shown, +31 nothing.
    assert lkpm_state(date(2027, 2, 9))["state"] == "overdue"
    assert lkpm_state(date(2027, 2, 10)) is None
    assert lkpm_state(date(2027, 3, 21)) is None
    assert lkpm_state(date(2027, 3, 22))["label"] == "LKPM Q1 2027"


def test_lkpm_done_until_close_then_silent() -> None:
    reports = [rep("Q3", 2026, status="approved"), rep("Q4", 2026, oss_submitted=True)]
    kw = {"companies": CO, "lkpm": reports}
    assert of_kind(run(today=date(2027, 1, 10), **kw), "lkpm")[0]["state"] == "done"
    assert of_kind(run(today=date(2027, 1, 11), **kw), "lkpm") == []


def test_lkpm_done_by_status_or_receipt() -> None:
    for flag in ({"status": "submitted"}, {"has_receipts": True}):
        got = of_kind(
            run(
                today=date(2027, 1, 5),
                companies=CO,
                lkpm=[rep("Q3", 2026, status="approved"), rep("Q4", 2026, **flag)],
            ),
            "lkpm",
        )
        assert got[0]["state"] == "done"
    pending = of_kind(
        run(
            today=date(2027, 1, 5),
            companies=CO,
            lkpm=[rep("Q3", 2026, status="approved"), rep("Q4", 2026, status="pending")],
        ),
        "lkpm",
    )
    assert pending[0]["state"] == "open"


def test_no_lkpm_rows_no_lkpm_item() -> None:
    assert of_kind(run(today=date(2027, 1, 5), companies=CO), "lkpm") == []


# ── SPT ─────────────────────────────────────────────────────────────────────

TAX = {"id": 1, "full_name": "Client A", "tax_consultant": "staff@example.test"}


def spt(kind: str, today: date, docs: list[dict[str, Any]] | None = None) -> dict[str, Any] | None:
    r = run(docs, today=today, client=TAX, companies=CO)
    items = of_kind(r, kind)
    return items[0] if items else None


def test_spt_personal_boundaries() -> None:
    assert spt("spt_personal", date(2026, 2, 28)) is None
    first = spt("spt_personal", date(2026, 3, 1))
    assert (first["state"], first["days"], first["label"]) == ("upcoming", 30, "SPT personal 2025")
    assert spt("spt_personal", date(2026, 3, 20))["state"] == "upcoming"
    assert spt("spt_personal", date(2026, 3, 21))["state"] == "urgent"
    assert spt("spt_personal", date(2026, 3, 31))["state"] == "urgent"
    assert spt("spt_personal", date(2026, 4, 1))["state"] == "overdue"
    assert spt("spt_personal", date(2026, 4, 30))["state"] == "overdue"  # deadline + 30
    assert spt("spt_personal", date(2026, 5, 1)) is None  # deadline + 31
    assert spt("spt_personal", date(2026, 12, 31)) is None
    assert spt("spt_personal", date(2027, 1, 5)) is None


def test_spt_personal_done_needs_matching_fiscal_year() -> None:
    ok = doc(1, "spt_personal", None, fiscal_year=2025)
    assert spt("spt_personal", date(2026, 4, 10), [ok])["state"] == "done"
    wrong_year = doc(1, "spt_personal", None, fiscal_year=2024)
    assert spt("spt_personal", date(2026, 4, 10), [wrong_year])["state"] == "overdue"
    deleted = doc(
        1,
        "spt_personal",
        None,
        fiscal_year=2025,
        deleted_at=datetime(2026, 4, 1, tzinfo=timezone.utc),
    )
    assert spt("spt_personal", date(2026, 4, 10), [deleted])["state"] == "overdue"


def test_spt_company_boundaries_and_done() -> None:
    assert spt("spt_company", date(2026, 3, 30)) is None
    first = spt("spt_company", date(2026, 3, 31))
    assert (first["state"], first["days"]) == ("upcoming", 30)
    assert spt("spt_company", date(2026, 4, 1))["state"] == "upcoming"
    assert spt("spt_company", date(2026, 4, 19))["state"] == "upcoming"
    assert spt("spt_company", date(2026, 4, 20))["state"] == "urgent"
    assert spt("spt_company", date(2026, 5, 1))["state"] == "overdue"
    assert spt("spt_company", date(2026, 5, 30))["state"] == "overdue"  # deadline + 30
    assert spt("spt_company", date(2026, 5, 31)) is None  # deadline + 31
    item = spt("spt_company", date(2026, 5, 1), [doc(1, "spt", None, fiscal_year=2025)])
    assert (item["state"], item["label"], item["subject_id"]) == ("done", "SPT company 2025", 9)


def test_non_tax_client_gets_no_spt() -> None:
    r = run(today=date(2026, 4, 10), client={"id": 1, "full_name": "Client A"}, companies=CO)
    assert of_kind(r, "spt_personal") == [] and of_kind(r, "spt_company") == []


def test_lkpm_rows_make_a_tax_client() -> None:
    r = run(today=date(2026, 4, 10), companies=CO, lkpm=[rep("Q1", 2026)])
    assert of_kind(r, "spt_personal")[0]["state"] == "overdue"
    assert of_kind(r, "spt_company")[0]["state"] == "upcoming"


# ── ordering and stats ──────────────────────────────────────────────────────


def test_sort_and_stats() -> None:
    docs = [
        doc(1, "kitas", d(-5)),  # expired
        doc(2, "visa", d(100), ocr_extracted_data=ocr("VOA"), family_member_id=5),  # upcoming
        doc(3, "passport", d(50), family_member_id=5),  # urgent
        doc(4, "spt_personal", None, fiscal_year=2025),  # done
    ]
    fam = [{"id": 5, "full_name": "Member B", "current_visa_type": None, "visa_expiry": None}]
    r = run(docs, client=TAX, family=fam)
    states = [i["state"] for i in r["attention"]]
    assert states == sorted(
        states, key=["expired", "overdue", "urgent", "open", "upcoming", "done"].index
    )
    assert r["attention_stats"] == {"expired": 1, "urgent": 1, "upcoming": 1, "done": 1}
    # every item carries the full contract shape
    keys = {
        "kind",
        "subject",
        "subject_id",
        "subject_name",
        "label",
        "code",
        "state",
        "date",
        "opens_on",
        "days",
        "note",
        "document_id",
    }
    assert all(set(i) == keys for i in r["attention"])


def test_lkpm_overdue_only_for_companies_that_track_lkpm() -> None:
    draft_only = [rep("Q3", 2026)]
    tracked = [rep("Q3", 2026), rep("Q2", 2026, oss_submitted=True)]
    receipt = [rep("Q3", 2026), rep("Q2", 2026, has_receipts=True)]
    after_close = date(2026, 10, 20)
    assert of_kind(run(today=after_close, companies=CO, lkpm=draft_only), "lkpm") == []
    for reports in (tracked, receipt):
        got = of_kind(run(today=after_close, companies=CO, lkpm=reports), "lkpm")
        assert [(i["label"], i["state"]) for i in got] == [("LKPM Q3 2026", "overdue")]
    # Untracked companies still get the countdown and the open window.
    assert (
        of_kind(run(today=date(2026, 9, 25), companies=CO, lkpm=draft_only), "lkpm")[0]["state"]
        == "upcoming"
    )
    assert (
        of_kind(run(today=date(2026, 10, 5), companies=CO, lkpm=draft_only), "lkpm")[0]["state"]
        == "open"
    )


def test_lkpm_tracking_expires_after_twelve_months() -> None:
    stale = [rep("Q3", 2025, status="approved"), rep("Q3", 2026)]
    # Q3 2025 window closed 2025-10-15; on 2026-10-20 that is 370 days ago.
    assert of_kind(run(today=date(2026, 10, 20), companies=CO, lkpm=stale), "lkpm") == []
    recent = [rep("Q4", 2025, status="approved"), rep("Q3", 2026)]
    got = of_kind(run(today=date(2026, 10, 20), companies=CO, lkpm=recent), "lkpm")
    assert got[0]["state"] == "overdue"


def test_lkpm_tax_client_company_without_reports_gets_countdown_and_open() -> None:
    # GUILT (gate 2026-11-05 r6): a linked company of a tax client that has no
    # LKPM report on kita used to get no item at all, even in an open window.
    up = of_kind(run(today=date(2026, 9, 25), client=TAX, companies=CO), "lkpm")
    assert [(i["subject_id"], i["label"], i["state"]) for i in up] == [
        (9, "LKPM Q3 2026", "upcoming")
    ]
    opened = of_kind(run(today=date(2026, 10, 5), client=TAX, companies=CO), "lkpm")
    assert [(i["subject_name"], i["state"]) for i in opened] == [("PT Synthetic", "open")]
    # It does not track LKPM here, so it is never overdue.
    assert of_kind(run(today=date(2026, 10, 20), client=TAX, companies=CO), "lkpm") == []


def test_lkpm_every_linked_company_of_a_tax_client_gets_its_window() -> None:
    two = [
        {"company_id": 10, "company_name": "PT Alpha Synthetic"},
        {"company_id": 20, "company_name": "PT Beta Synthetic"},
    ]
    filed = [rep("Q3", 2026, company_id=10, status="submitted")]
    got = of_kind(run(today=date(2026, 10, 5), client=TAX, companies=two, lkpm=filed), "lkpm")
    assert sorted((i["subject_id"], i["state"]) for i in got) == [(10, "done"), (20, "open")]


def test_lkpm_client_level_report_belongs_to_the_only_company() -> None:
    # INNOCENCE: a client-level report (company_id NULL) of a single-company
    # client stays ONE item for that company, never a second anonymous one.
    client_level = [rep("Q3", 2026, company_id=None, status="approved")]
    got = of_kind(run(today=date(2026, 10, 5), client=TAX, companies=CO, lkpm=client_level), "lkpm")
    assert [(i["subject_id"], i["state"]) for i in got] == [(9, "done")]


def test_lkpm_non_tax_client_without_reports_gets_nothing() -> None:
    # INNOCENCE: no tax consultant and no report -> not a tax client, no LKPM.
    assert of_kind(run(today=date(2026, 10, 5), companies=CO), "lkpm") == []


# ── SPT company: evidence must belong to THAT company (gate 2026-11-05) ─────

TWO_CO = [
    {"company_id": 10, "company_name": "PT Alpha Synthetic"},
    {"company_id": 20, "company_name": "PT Beta Synthetic"},
]


def company_spt_states(
    today: date,
    *,
    docs: list[dict[str, Any]] | None = None,
    company_docs: list[dict[str, Any]] | None = None,
    companies: list[dict[str, Any]] | None = None,
) -> dict[Any, str]:
    r = run(docs, today=today, client=TAX, companies=companies or TWO_CO, company_docs=company_docs)
    return {i["subject_id"]: i["state"] for i in of_kind(r, "spt_company")}


def cdoc(company_id: int, doc_type: str, fiscal_year: int | None) -> dict[str, Any]:
    return {"company_id": company_id, "document_type": doc_type, "fiscal_year": fiscal_year}


def test_one_company_spt_does_not_close_the_other_company() -> None:
    states = company_spt_states(
        date(2026, 5, 1), company_docs=[cdoc(10, "spt_tahunan_badan", 2025)]
    )
    assert states == {10: "done", 20: "overdue"}


def test_bpe_receipt_counts_as_filed_for_its_company() -> None:
    states = company_spt_states(date(2026, 5, 1), company_docs=[cdoc(20, "bpe_spt_badan", 2025)])
    assert states == {10: "overdue", 20: "done"}


def test_company_spt_of_another_fiscal_year_is_not_done() -> None:
    states = company_spt_states(
        date(2026, 5, 1), company_docs=[cdoc(10, "spt_tahunan_badan", 2024)]
    )
    assert states == {10: "overdue", 20: "overdue"}


def test_client_level_spt_never_closes_two_companies() -> None:
    states = company_spt_states(date(2026, 5, 1), docs=[doc(1, "spt", None, fiscal_year=2025)])
    assert states == {10: "overdue", 20: "overdue"}


def test_client_level_spt_still_closes_a_single_company() -> None:
    states = company_spt_states(
        date(2026, 5, 1),
        docs=[doc(1, "spt", None, fiscal_year=2025)],
        companies=[TWO_CO[0]],
    )
    assert states == {10: "done"}


def _permits(documents: list[dict[str, Any]], stay: StayDate) -> list[tuple[str, str, Any, Any]]:
    told = build_client_attention(
        client={"full_name": "Sample Person"},
        family_members=[],
        documents=documents,
        company_links=[],
        lkpm_reports=[],
        today=TODAY,
        stay=stay,
    )
    return [(i["label"], i["date"], i["document_id"], i["note"]) for i in of_kind(told, "permit")]


def test_with_the_stay_date_the_permit_item_tells_that_day_and_no_other() -> None:
    paper = doc(1, "kitas", d(20))
    day, later = d(20).isoformat(), d(60).isoformat()
    assert _permits([paper], StayDate("known", d(20), "KITAS", 1)) == [("KITAS", day, 1, None)]
    assert _permits([paper], StayDate("closed", document_id=1)) == []
    assert _permits([paper], StayDate("entry", None, "E31A", 1, d(20))) == []
    assert _permits([paper], StayDate("misfiled", None, "KITAS", 1, d(20))) == []
    assert _permits([paper], StayDate("unknown")) == []
    # the client card knows more than an ended permit
    assert _permits([paper], StayDate("known", d(60), "KITAS")) == [("KITAS", later, None, None)]
    # fallback without a known permit label stays neutral and never emits a false itk_missing note
    assert _permits([], StayDate("known", d(60))) == [("Stay permit", later, None, None)]
    # a lone ITK stamp fallback never blames itself for a missing ITK
    itk = doc(7, "itk", d(10))
    assert _permits([itk], StayDate("known", d(10), "Visit visa", 7)) == [
        ("Visit visa", d(10).isoformat(), 7, None)
    ]
    # same expiry date on another document id never borrows that document's metadata
    other = doc(2, "kitas", d(20), ocr_extracted_data=ocr("E31A"))
    assert _permits([other], StayDate("known", d(20), "KITAS", 1)) == [("KITAS", day, 1, None)]
    # a visit visa without its stamp tells no day to the client, and asks staff for the stamp, also
    # when its text says nothing to kita
    visa = doc(3, "visit visa", d(80), issue_date=d(-10))
    unread = doc(3, "visa", d(80), ocr_extracted_data=ocr("MULTIPLE ENTRY"))
    asks = ("Visit visa", d(80).isoformat(), 3, "itk_missing")
    ended = doc(1, "kitas", d(-4), issue_date=d(-360))
    left, evisa = (
        doc(1, "kitas", d(300), issue_date=d(-65)),
        doc(2, "kitas", d(89), issue_date=d(-1)),
    )
    for papers in (
        [visa],
        [unread],
        [visa, ended],
        [visa, left],
        [visa, left, evisa],
        [visa, evisa],
    ):
        said = decide_stay(
            {"full_name": "Sample Person", "visa_expiry_date": None}, papers, today=TODAY
        )
        assert (said.state, _permits(papers, said)) == ("entry", [asks])
        past = [
            {**p, "expiry_date": d(-2), "issue_date": d(-92)} if p["id"] == 3 else p for p in papers
        ]
        if left not in papers:  # the last day to enter goes by, and the request stays
            said = decide_stay(
                {"full_name": "Sample Person", "visa_expiry_date": None}, past, today=TODAY
            )
            assert _permits(past, said) == [("Visit visa", d(-2).isoformat(), 3, "itk_missing")]
    stamped = [visa, doc(4, "itk", d(50), issue_date=d(-3))]
    said = decide_stay(
        {"full_name": "Sample Person", "visa_expiry_date": None}, stamped, today=TODAY
    )
    assert _permits(stamped, said) == [("Visit visa", d(50).isoformat(), 4, None)]
    # a stay permit far from its end asks for nothing
    assert _permits([paper], StayDate("known", d(300), "KITAS")) == []


def test_the_stay_of_the_client_leaves_the_family_alone() -> None:
    told = build_client_attention(
        client={"full_name": "Sample Person"},
        family_members=[{"id": 5, "full_name": "Small Person"}],
        documents=[doc(1, "kitas", d(20), family_member_id=5)],
        company_links=[],
        lkpm_reports=[],
        today=TODAY,
        stay=StayDate("closed", document_id=2),
    )
    assert [i["subject"] for i in of_kind(told, "permit")] == ["family_member"]
