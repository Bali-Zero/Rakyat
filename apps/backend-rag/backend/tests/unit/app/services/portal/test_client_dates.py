"""Use the real portal date selection with synthetic rows and no database."""

from datetime import date, timedelta
from unittest.mock import AsyncMock

import pytest

from backend.services.crm.document_requests import derive_document_type
from backend.services.portal._client_dates import fetch_client_dates, fetch_stay, gives_no_stay
from backend.services.portal._mixins import dashboard

TODAY = date(2026, 12, 17)


def paper(kind, days, caption=None, **extra):
    return {
        "id": 2,
        "document_type": kind,
        "expiry_date": TODAY + timedelta(days=days) if days is not None else None,
        "issue_date": TODAY - timedelta(days=10),
        "status": "active",
        "shown": True,
        "visa_type": caption,
        "ocr_visa_number": None,
        "ocr_sponsor": None,
        **extra,
    }


def connection(*rows, card=None, passport=None):
    conn = AsyncMock()
    conn.fetchrow.return_value = {"visa_expiry_date": card, "passport_expiry": passport}
    conn.fetch.return_value = list(rows)
    return conn


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "heading",
    [
        "IMKC1/2B15",
        "E28AIMK",
        "ReentryPermitC1",
        "IzinMasukKembaliE28A",
        "WorkingIMK",
        "InvestorIMK",
        "Ijin MasukKembali",
        "IzinMasukKembali Elektronik / Re-entry Permit",
        "re-entry visa",
    ],
)
async def test_return_is_not_an_unread_visa_and_does_not_replace_the_card(heading):
    independent = TODAY + timedelta(days=9)
    for title in (heading, derive_document_type(heading)):
        for doc in (paper("visa", 715, title), paper(title, 715)):
            assert gives_no_stay(doc), title
            assert await fetch_stay(connection(doc), 42, TODAY) == (None, False, None)
            assert await fetch_stay(connection(doc, card=independent), 42, TODAY) == (
                independent,
                False,
                None,
            )
            reminders = await fetch_client_dates(connection(doc, card=independent), 42, today=TODAY)
            assert [(r["document_id"], r["days"]) for r in reminders] == [(None, 9)]
            for days in (-7, 5, 25, 135):
                stay = paper("KITAS E28A", days, id=1)
                expected = await fetch_stay(connection(stay), 42, TODAY)
                assert expected.end == stay["expiry_date"] and expected.paper["id"] == 1
                assert await fetch_stay(connection(doc, stay), 42, TODAY) == expected


@pytest.mark.asyncio
async def test_visible_stay_keeps_its_date_with_a_compact_return_on_the_upload_key():
    card = "Electronic Limited Stay Permit E28A"
    old = paper("KITAS E28A", 5, id=1, issue_date=TODAY - timedelta(days=95))
    for form in ("IjinMasukKembali", "MultipleExitReentryPermit", "IzinMasukKembaliC1"):
        full = f"{card} / {form}"
        for heading in (full, derive_document_type(full)):
            for doc in (paper("visa", 25, heading), paper(heading, 25)):
                stay = await fetch_stay(connection(old, doc), 42, TODAY)
                assert stay.end == doc["expiry_date"] and stay.paper["id"] == 2
                reminders = await fetch_client_dates(connection(old, doc), 42, today=TODAY)
                assert [(r["document_id"], r["days"], r["code"]) for r in reminders] == [
                    (2, 25, "E28A")
                ]


@pytest.mark.asyncio
async def test_typed_return_with_only_a_product_is_not_a_blank_visa():
    for caption in (None, "E28A"):
        doc = paper("visa", 715, caption, ocr_permit_kind="imk", ocr_visa_index="E28A")
        assert gives_no_stay(doc)
        assert await fetch_stay(connection(doc), 42, TODAY) == (None, False, None)
        stay = paper("KITAS E28A", 5, id=1)
        assert (await fetch_stay(connection(doc, stay), 42, TODAY)).paper["id"] == 1
    named = paper("visa", 25, "Employee Visa C1", ocr_permit_kind="imk", ocr_visa_index="C1")
    assert not gives_no_stay(named)
    assert (await fetch_stay(connection(named), 42, TODAY)).paper["id"] == 2


@pytest.mark.asyncio
async def test_unread_visa_exit_stamp_hidden_paper_and_passport_keep_their_own_rules():
    card = TODAY + timedelta(days=9)
    back = paper("visa", 5, "IMKC1/2B15")
    for caption in (None, "MULTIPLE ENTRY", "unread"):
        unread = paper("visa", 25, caption, id=3)
        stay = await fetch_stay(connection(back, unread, card=card), 42, TODAY)
        assert stay.end == unread["expiry_date"] and stay.paper["id"] == 3
    hidden = paper("KITAS E28A", 5, id=1, shown=False)
    assert await fetch_stay(connection(back, hidden, card=card), 42, TODAY) == (None, False, None)
    assert await fetch_client_dates(connection(back, hidden), 42, today=TODAY) == []
    exit_doc = paper("EPO", 5, id=1)
    assert await fetch_stay(connection(back, exit_doc, card=card), 42, TODAY) == (None, True, None)
    stamp = paper("ITK", 15, id=1)
    assert (await fetch_stay(connection(back, stamp, card=card), 42, TODAY)).end == stamp[
        "expiry_date"
    ]
    dates = await fetch_client_dates(connection(back, passport=card), 42, today=TODAY)
    assert [(r["kind"], r["days"]) for r in dates] == [("passport", 9)]


@pytest.mark.asyncio
async def test_rejected_captions_and_services_are_not_unread_visas():
    for caption in (
        "passport",
        "EPO payment",
        "IMK C1 / MERP E28A",
        "letter about IzinMasukKembali",
        "Visa document mentions IMK",
        "IMK C1 / ITAS E28A / KITAP",
        "ITAS / C1 / IMK",
        "ElectronicReentryPermit",
        "BRIDGING",
    ):
        doc = paper("visa", 25, caption)
        assert gives_no_stay(doc), caption
        assert await fetch_stay(connection(doc), 42, TODAY) == (None, False, None)


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["visa", "VOA"])
async def test_unindexed_visit_keeps_its_own_number_but_never_a_companions(kind, monkeypatch):
    monkeypatch.setattr(dashboard, "today_wita", lambda: TODAY)
    service = dashboard.PortalDashboardMixin()
    for form, printed, expected in (
        ("VOA", None, "SAMPLE"),
        ("VOA", "not read", "-"),
        ("VOA / IMKC1", None, "-"),
        ("IMKC1 / VOA", "C1", "-"),
    ):
        doc = paper(
            "visa" if kind == "visa" else form,
            25,
            form if kind == "visa" else None,
            ocr_visa_index=printed,
            ocr_visa_number="SAMPLE",
            ocr_sponsor="SAMPLE",
        )
        result = await service._current_permit(connection(doc), 42, None)
        assert result["expiry_date"] == doc["expiry_date"]
        assert (result["permit_number"], result["sponsor"]) == (expected, expected)


@pytest.mark.asyncio
@pytest.mark.parametrize("days", [25, None])
@pytest.mark.parametrize("primary", ["ITASE28A", "VOA"])
async def test_portal_number_and_sponsor_must_belong_to_the_visible_card(
    days, primary, monkeypatch
):
    monkeypatch.setattr(dashboard, "today_wita", lambda: TODAY)
    service = dashboard.PortalDashboardMixin()
    for kind, token, expected in (
        ("imk", "C1", "-"),
        ("itas" if primary == "ITASE28A" else "itk", "C1", "-"),
        ("itas" if primary == "ITASE28A" else "itk", "E28A", "SAMPLE"),
    ):
        doc = paper(
            "visa",
            days,
            f"{primary} / IzinMasukKembaliC1",
            ocr_permit_kind=kind,
            ocr_visa_index=token,
            ocr_visa_number="SAMPLE",
            ocr_sponsor="SAMPLE",
        )
        conn = connection(doc)
        if days is None:
            conn.fetch.side_effect = [[], [doc]]
        result = await service._current_permit(conn, 42, None)
        assert result["expiry_date"] == doc["expiry_date"]
        assert (result["permit_number"], result["sponsor"]) == (expected, expected)
