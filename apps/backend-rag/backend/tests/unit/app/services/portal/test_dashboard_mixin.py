"""Unit tests for PortalService dashboard mixin branches."""

from datetime import date, datetime, timedelta, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.services.portal._client_dates import Stay
from backend.services.portal._mixins import dashboard as dashboard_module
from backend.services.portal.portal_service import PortalService

# The day of the test: the code asks for the day in Bali, which is not the day in UTC until 08:00.
TODAY = date(2026, 12, 10)


class _AsyncCtx:
    async def __aenter__(self) -> None:
        return None

    async def __aexit__(self, *_args: object) -> None:
        return None


class UndefinedColumnError(Exception):
    sqlstate = "42703"


def _service_with_conn() -> tuple[PortalService, AsyncMock]:
    conn = AsyncMock()
    conn.transaction = MagicMock(return_value=_AsyncCtx())

    pool = MagicMock()
    pool.acquire.return_value.__aenter__ = AsyncMock(return_value=conn)
    pool.acquire.return_value.__aexit__ = AsyncMock(return_value=False)

    return PortalService(pool), conn


@pytest.fixture(autouse=True)
def papers(monkeypatch):
    """What the documents say of the stay; nothing by default. The readings are tested on
    Postgres (`test_portal_visa_card_pg.py`), here the two answers are given."""

    def say(document: dict[str, Any] | None = None) -> None:
        if document is not None:
            document = {"visa_type": None, "ocr_visa_number": None, "ocr_sponsor": None} | document
        end = document and document["expiry_date"]
        stay = Stay(end, end < TODAY, document) if end else Stay(None, False, None)
        monkeypatch.setattr(dashboard_module, "today_wita", lambda: TODAY)
        monkeypatch.setattr(dashboard_module, "fetch_stay", AsyncMock(return_value=stay))
        monkeypatch.setattr(
            PortalService, "_get_latest_visible_visa_document", AsyncMock(return_value=document)
        )

    say()
    return say


def _ctx(client_id: int = 1) -> dict[str, Any]:
    return {"client_id": client_id, "email": f"client-{client_id}@example.com"}


def _tax_row(rule: str = "pph25_installment", days: int = 6, unit: str = "month") -> dict[str, Any]:
    """One canned row of ``portal_tax_dates``: the keys the three builders read."""
    return {
        "id": f"deadline-7-{rule}-2026-11",
        "type": "PPh 25 instalment",
        "name": "Zz Test Company X · PPh 25 instalment",
        "period": "November 2026",
        "unit": unit,
        "due_date": f"2026-12-{9 + days:02d}T00:00:00+00:00"
        if days >= 0
        else "2026-12-06T00:00:00+00:00",
        "days_until": days,
        "urgency": "urgent" if days <= 14 else "normal",
    }


@pytest.mark.asyncio
async def test_get_dashboard_handles_optional_query_failures() -> None:
    service, conn = _service_with_conn()
    conn.fetchrow.side_effect = [
        {"id": 1, "full_name": "Client One", "email": "client@example.com"},
        RuntimeError("visa table unavailable"),
        RuntimeError("documents table unavailable"),
    ]
    conn.fetch.side_effect = [
        # visa_practice failed above, so get_dashboard now also tries the
        # documents-fallback query before "companies" — see
        # test_get_dashboard_falls_back_to_visa_document_when_no_practice.
        RuntimeError("visa document fallback unavailable"),
        RuntimeError("companies table unavailable"),
        RuntimeError("practices table unavailable"),
    ]
    conn.fetchval.side_effect = RuntimeError("messages table unavailable")

    result = await service.get_dashboard(1, current_user=_ctx())

    assert result["visa"]["status"] == "none"
    assert result["company"] == {
        "status": "none",
        "primaryCompanyName": None,
        "totalCompanies": 0,
    }
    assert result["documents"] == {"total": 0, "pending": 0}
    assert result["messages"] == {"unread": 0}
    assert result["actions"] == []
    # "none" above is not "nothing there": the page says these could not be checked
    assert result["not_read"] == ["company", "taxes", "visa"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("fails", "not_read"),
    [
        (None, []),
        ("pt.category = 'visa'", ["visa"]),
        ("client_company_links ccl", ["company"]),
        ("the dates", ["taxes"]),
        ("btrim(npwp)", ["taxes"]),
    ],
)
async def test_a_box_that_was_not_read_is_named_and_the_others_stay(
    papers, monkeypatch, fails, not_read
) -> None:
    """Each box has something to say. The one that fails is named, the others stay."""
    service, conn = _service_with_conn()
    papers(
        {
            "id": 9,
            "document_type": "KITAS",
            "issue_date": None,
            "expiry_date": TODAY + timedelta(days=200),
        }
    )

    def answer(by_text: dict[str, Any], otherwise: Any):
        async def read(sql: str, *_: object) -> Any:
            if fails and fails in sql:
                raise RuntimeError("the database refused this reading")
            return next((v for text, v in by_text.items() if text in sql), otherwise)

        return read

    company = {"id": 1, "role": "Director", "is_primary": True}
    company |= {"company_name": "Zz Test Company", "company_type": "PT PMA"}
    who = {"id": 1, "full_name": "Client One", "email": "client@example.com"}
    conn.fetchrow.side_effect = answer({"SELECT id, full_name": who}, None)
    conn.fetch.side_effect = answer({"client_company_links ccl": [company]}, [])
    conn.fetchval.side_effect = answer({"btrim(npwp)": True}, 0)
    # With the footprint refused the dates are read anyway, and here there are none.
    rows = [] if fails == "btrim(npwp)" else [_tax_row(days=6)]
    refused = RuntimeError("no dates") if fails == "the dates" else None
    monkeypatch.setattr(
        dashboard_module, "portal_tax_dates", AsyncMock(return_value=rows, side_effect=refused)
    )

    result = await service.get_dashboard(1, current_user=_ctx())

    assert result["not_read"] == not_read
    said = {name: result[name]["status"] for name in ("visa", "company", "taxes")}
    whole = {
        "visa": "active",
        "company": "active",
        "taxes": service._get_tax_status(_tax_row(days=6)),
    }
    assert "none" not in whole.values()
    assert said == {name: "none" if name in not_read else whole[name] for name in whole}


@pytest.mark.asyncio
async def test_get_dashboard_falls_back_to_visa_document_when_no_practice(papers) -> None:
    """741 measured clients have a client-visible visa-family document and
    no matching completed visa practice (2026-09-21) — the dashboard tile
    must derive from the document instead of defaulting to 'none'."""
    service, conn = _service_with_conn()
    now = datetime.now(timezone.utc)
    conn.fetchrow.side_effect = [
        {"id": 1, "full_name": "Client One", "email": "client@example.com"},
        None,  # no visa practice
        None,  # doc_counts (optional)
    ]
    papers(
        {
            "id": 55,
            "document_type": "e_visa",
            "expiry_date": TODAY + timedelta(days=120),
            "issue_date": None,
            "created_at": now,
        }
    )
    conn.fetch.side_effect = [
        [],  # companies
        [],  # action_items
    ]
    conn.fetchval.side_effect = [False, 0]  # tax footprint, unread count

    result = await service.get_dashboard(1, current_user=_ctx())

    assert result["visa"]["status"] == "active"
    assert result["visa"]["type"] == "e visa"
    assert result["visa"]["expiryDate"] is not None


@pytest.mark.asyncio
async def test_get_dashboard_names_the_practice_but_not_its_date() -> None:
    """`practices.expiry_date` is a calculated day: with no document and no date
    on the client card the tile says "active" without a date."""
    service, conn = _service_with_conn()
    datetime.now(timezone.utc)
    conn.fetchrow.side_effect = [
        {"id": 1, "full_name": "Client One", "email": "client@example.com"},
        {
            "id": 7,
            "status": "completed",
            "completion_date": None,
            "expiry_date": TODAY + timedelta(days=60),
            "code": "E33",
            "type_name": "KITAS",
        },
        None,  # doc_counts
    ]
    conn.fetch.side_effect = [[], []]  # companies, action_items
    conn.fetchval.side_effect = [False, 0]

    result = await service.get_dashboard(1, current_user=_ctx())

    assert result["visa"] == {
        "status": "active",
        "type": "E33 - KITAS",
        "expiryDate": None,
        "daysRemaining": None,
    }


def test_build_visa_dashboard_data_accepts_a_real_date_not_only_datetime() -> None:
    """Regression: asyncpg maps `practices.expiry_date`/`documents.expiry_date`
    (both Postgres `date` columns) to plain `datetime.date`, which has no
    `.date()` method. The old code called `.date()` unconditionally and
    crashed with AttributeError on every real row with a non-null
    expiry_date — confirmed empirically against a real asyncpg connection
    2026-09-21. Only mocks using a full `datetime` (see the test below this
    one) ever exercised this line without tripping it."""
    service, _conn = _service_with_conn()

    result = service._build_visa_dashboard_data(
        {
            "status": "completed",
            "expiry_date": date(2026, 12, 1),
            "name": "KITAS",
        }
    )

    assert result["status"] in {"active", "warning", "expired"}
    assert result["expiryDate"] == "2026-12-01"


def test_build_visa_dashboard_data_completed_without_expiry_is_active() -> None:
    service, _conn = _service_with_conn()

    result = service._build_visa_dashboard_data(
        {
            "status": "completed",
            "expiry_date": None,
            "name": "KITAS",
        }
    )

    assert result["status"] == "active"
    assert result["type"] == "KITAS"
    assert result["expiryDate"] is None
    assert result["daysRemaining"] is None


def test_build_visa_dashboard_data_unknown_status_is_pending() -> None:
    service, _conn = _service_with_conn()

    result = service._build_visa_dashboard_data(
        {
            "status": "blocked",
            "expiry_date": datetime.now(timezone.utc) + timedelta(days=200),
            "name": "KITAS",
        }
    )

    assert result["status"] == "pending"


@pytest.mark.asyncio
async def test_get_visa_status_shapes_current_history_and_documents() -> None:
    service, conn = _service_with_conn()
    now = datetime(2026, 5, 10, tzinfo=timezone.utc)
    future = now + timedelta(days=180)
    past = now - timedelta(days=120)
    conn.fetchrow.side_effect = [
        {"id": 1},
        {
            "id": 7,
            "status": "completed",
            "start_date": past,
            "completion_date": past,
            "expiry_date": future,
            "notes": "Current visa",
            "code": "E33",
            "type_name": "Investor KITAS",
        },
    ]
    conn.fetch.side_effect = [
        [
            {
                "id": 7,
                "code": "E33",
                "name": "Investor KITAS",
                "start_date": past,
                "completion_date": past,
                "expiry_date": future,
                "status": "completed",
            },
            {
                "id": 8,
                "code": None,
                "name": "Old Visa",
                "start_date": None,
                "completion_date": past,
                "expiry_date": None,
                "status": "cancelled",
            },
        ],
        [
            {
                "id": 20,
                "document_type": "passport",
                "file_name": "passport.pdf",
                "status": "verified",
                "expiry_date": future,
                "file_url": None,
                "file_id": "drive_doc_20",
                "file_size_kb": 128,
                "created_at": past,
            },
            {
                "id": 21,
                "document_type": "unknown",
                "file_name": "note.txt",
                "status": "unknown",
                "expiry_date": None,
                "file_url": None,
                "file_id": None,
                "file_size_kb": None,
                "created_at": None,
            },
        ],
    ]

    result = await service.get_visa_status(1, current_user=_ctx())

    assert result["current"]["type"] == "E33 - Investor KITAS"
    assert result["current"]["status"] in {"active", "expired"}
    assert result["current"]["permitNumber"] == "-"
    assert result["history"][0]["status"] == "completed"
    assert result["history"][1]["type"] == "Old Visa"
    assert result["documents"][0]["category"] == "Identity"
    assert result["documents"][0]["downloadUrl"] == "/api/portal/documents/20/download"
    assert result["documents"][1]["category"] == "Other"
    assert result["documents"][1]["status"] == "pending"
    assert result["documents"][1]["downloadUrl"] is None


@pytest.mark.asyncio
async def test_get_visa_status_falls_back_to_visa_document_when_no_practice(papers) -> None:
    """Same 741-vs-95 gap as the dashboard tile, but for the detailed
    /api/portal/visa 'current' shape — this is the exact endpoint whose
    empty state renders "No active visa information" in the client
    portal (apps/mouth/src/app/portal/(authenticated)/visa/page.tsx)."""
    service, conn = _service_with_conn()
    now = datetime.now(timezone.utc)
    conn.fetchrow.side_effect = [
        {"id": 1},
        None,  # no completed, unexpired visa practice
    ]
    conn.fetch.side_effect = [
        [],  # visa_history
        [],  # documents (whitelist list)
    ]
    papers(
        {
            "id": 77,
            "document_type": "kitas",
            "expiry_date": TODAY + timedelta(days=90),
            "issue_date": None,
            "created_at": now,
        }
    )

    result = await service.get_visa_status(1, current_user=_ctx())

    assert result["current"] is not None
    assert result["current"]["type"] == "kitas"
    assert result["current"]["status"] == "active"
    # No OCR on the document: nothing to show, never a made-up identifier.
    assert result["current"]["permitNumber"] == "-"
    assert result["current"]["sponsor"] == "-"


@pytest.mark.asyncio
async def test_get_visa_status_document_fallback_reads_permit_and_sponsor_from_ocr(papers) -> None:
    service, conn = _service_with_conn()
    now = datetime.now(timezone.utc)
    conn.fetchrow.side_effect = [{"id": 1}, None]
    conn.fetch.side_effect = [[], []]
    papers(
        {
            "id": 78,
            "document_type": "visa",
            "expiry_date": TODAY + timedelta(days=90),
            "issue_date": None,
            "created_at": now,
            "ocr_visa_number": "TEST-PERMIT-0001",
            "ocr_sponsor": "PT Example Sponsor",
        }
    )

    result = await service.get_visa_status(1, current_user=_ctx())

    assert result["current"]["permitNumber"] == "TEST-PERMIT-0001"
    assert result["current"]["sponsor"] == "PT Example Sponsor"


@pytest.mark.asyncio
async def test_get_visa_status_document_in_grace_window_reports_real_days_since_expiry(
    papers,
) -> None:
    """A document that lapsed 12 days ago is still picked (30-day grace, as
    kita). The page must say "Expired 12d ago" like the tile, not a clamped
    "Expired 0d ago" — 30 live clients in this state (measured 2026-09-21)."""
    service, conn = _service_with_conn()
    now = datetime.now(timezone.utc)
    conn.fetchrow.side_effect = [{"id": 1}, None]
    conn.fetch.side_effect = [[], []]
    papers(
        {
            "id": 80,
            "document_type": "kitas",
            "expiry_date": TODAY - timedelta(days=12),
            "issue_date": None,
            "created_at": now,
        }
    )

    result = await service.get_visa_status(1, current_user=_ctx())

    assert result["current"]["status"] == "expired"
    assert result["current"]["daysRemaining"] == -12


@pytest.mark.asyncio
async def test_get_visa_status_document_without_expiry_is_active_not_expired(papers) -> None:
    """407 of the 691 fallback clients (measured 2026-09-21) have a visa
    document with no expiry_date and no OCR. The dashboard tile already
    reads that as "active" with no countdown (and kita as "Valid"); the visa
    page must not tell the same client "Expired 0d ago"."""
    service, conn = _service_with_conn()
    now = datetime.now(timezone.utc)
    conn.fetchrow.side_effect = [{"id": 1}, None]
    conn.fetch.side_effect = [[], []]
    papers(
        {
            "id": 79,
            "document_type": "visa",
            "expiry_date": None,
            "issue_date": None,
            "created_at": now,
        }
    )

    result = await service.get_visa_status(1, current_user=_ctx())

    assert result["current"]["status"] == "active"
    assert result["current"]["daysRemaining"] is None
    assert result["current"]["expiryDate"] == "-"


@pytest.mark.asyncio
async def test_get_visa_status_completed_practice_without_expiry_is_active() -> None:
    """34 of 97 completed visa practices have no expiry_date (measured
    2026-09-21): same rule as the document fallback and the dashboard tile."""
    service, conn = _service_with_conn()
    now = datetime.now(timezone.utc)
    conn.fetchrow.side_effect = [
        {"id": 1},
        {
            "id": 8,
            "status": "completed",
            "start_date": now,
            "completion_date": now,
            "expiry_date": None,
            "notes": None,
            "code": "E33",
            "type_name": "Investor KITAS",
        },
    ]
    conn.fetch.side_effect = [[], []]

    result = await service.get_visa_status(1, current_user=_ctx())

    assert result["current"]["status"] == "active"
    assert result["current"]["daysRemaining"] is None


@pytest.mark.asyncio
async def test_get_visa_status_falls_back_when_client_visible_column_missing() -> None:
    service, conn = _service_with_conn()
    now = datetime(2026, 5, 10, tzinfo=timezone.utc)
    conn.fetchrow.side_effect = [
        {"id": 1},
        UndefinedColumnError("client_visible missing"),
        None,
    ]
    conn.fetch.side_effect = [
        UndefinedColumnError("client_visible missing"),
        [
            {
                "id": 9,
                "code": "B211",
                "name": "Visit Visa",
                "start_date": now,
                "completion_date": None,
                "expiry_date": None,
                "status": "expired",
            },
        ],
        [],
    ]

    result = await service.get_visa_status(1, current_user=_ctx())

    fallback_call = conn.fetch.await_args_list[1]
    assert "p.status = ANY($2::text[])" in fallback_call.args[0]
    assert fallback_call.args[2] == ["completed", "expiring_soon", "pending_renewal", "expired"]
    assert result["current"] is None
    assert result["history"] == [
        {
            "id": "9",
            "type": "B211 - Visit Visa",
            "period": "May 2026",
            "status": "expired",
        },
    ]
    assert result["documents"] == []


@pytest.mark.asyncio
async def test_get_visa_status_raises_on_unexpected_current_query_error() -> None:
    service, conn = _service_with_conn()
    conn.fetchrow.side_effect = [
        {"id": 1},
        RuntimeError("database unavailable"),
    ]

    with pytest.raises(RuntimeError, match="database unavailable"):
        await service.get_visa_status(1, current_user=_ctx())


@pytest.mark.asyncio
async def test_get_visa_status_raises_on_unexpected_history_query_error() -> None:
    service, conn = _service_with_conn()
    conn.fetchrow.side_effect = [
        {"id": 1},
        None,
    ]
    conn.fetch.side_effect = RuntimeError("history query failed")

    with pytest.raises(RuntimeError, match="history query failed"):
        await service.get_visa_status(1, current_user=_ctx())


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "expiry_delta", "expected_status"),
    [
        ("completed", -1, "active"),
        ("completed", 60, "active"),
        ("in_progress", 60, "pending"),
    ],
)
async def test_get_visa_status_current_status_edges(
    status: str,
    expiry_delta: int,
    expected_status: str,
) -> None:
    service, conn = _service_with_conn()
    now = datetime.now(timezone.utc)
    conn.fetchrow.side_effect = [
        {"id": 1},
        {
            "id": 7,
            "status": status,
            "start_date": now - timedelta(days=30),
            "completion_date": now - timedelta(days=20),
            "expiry_date": now + timedelta(days=expiry_delta),
            "notes": None,
            "code": None,
            "type_name": "KITAS",
        },
    ]
    conn.fetch.side_effect = [[], []]

    result = await service.get_visa_status(1, current_user=_ctx())

    # the date of the practice is not told, whatever it is
    assert result["current"]["status"] == expected_status
    assert (result["current"]["expiryDate"], result["current"]["daysRemaining"]) == ("-", None)


@pytest.mark.asyncio
async def test_get_company_detail_shapes_payload() -> None:
    service, conn = _service_with_conn()
    created = datetime(2026, 1, 2, tzinfo=timezone.utc)
    expiry = datetime(2027, 1, 2, tzinfo=timezone.utc)
    conn.fetchrow.side_effect = [
        {"role": "director", "is_primary": True, "ownership_percentage": 75},
        {
            "id": 10,
            "company_name": "PT Test",
            "company_type": "PMA",
            "nib": "123",
            "npwp_company": "01.234",
            "kbli_code": "62010",
            "status": "active",
            "registered_address": "Jl Test",
            "company_email": "pt@example.com",
            "company_phone": "+62",
            "akta_pendirian_no": "AKTA-1",
            "akta_pendirian_date": created,
            "sk_menhumkam_no": "SK-1",
            "custom_fields": '{"tax_office": "KPP", "company_status": "valid", "investment_type": "foreign"}',
        },
    ]
    conn.fetch.side_effect = [
        [
            {
                "id": 1,
                "code": "NIB",
                "name": "Business License",
                "status": "completed",
                "expiry_date": expiry,
                "completion_date": created,
                "tied_to_company": True,
            },
        ],
        [
            {
                "id": 30,
                "document_type": "nib",
                "file_name": "nib.pdf",
                "status": "verified",
                "file_url": None,
                "file_id": "drive_doc_30",
            },
        ],
        [
            {"full_name": "Alice", "role": "director", "ownership_percentage": 75},
            {"full_name": "Bob", "role": "shareholder", "ownership_percentage": 25},
        ],
    ]

    result = await service.get_company_detail(1, 10, current_user=_ctx())

    assert result["id"] == 10
    assert result["name"] == "PT Test"
    assert result["tax_office"] == "KPP"
    assert result["ownership"] == {"role": "director", "is_primary": True, "pct": 75.0}
    assert result["licenses"][0]["expiry_date"] is None  # the date of a matter is not told
    assert result["licenses"][0]["tied_to_company"] is True
    practices_call, documents_call = conn.fetch.await_args_list[0], conn.fetch.await_args_list[1]
    for call in (practices_call, documents_call):
        assert "psc.company_id = $2 OR psc.company_id IS NULL" in call.args[0]
        assert call.args[1:] == (1, 10)
    assert result["documents"][0]["downloadable"] is True
    assert result["directors"] == ["Alice"]
    assert result["shareholders"] == [
        {"name": "Alice", "pct": 75.0},
        {"name": "Bob", "pct": 25.0},
    ]


@pytest.mark.asyncio
async def test_get_company_detail_falls_back_for_missing_client_visible_column() -> None:
    service, conn = _service_with_conn()
    conn.fetchrow.side_effect = [
        {"role": "director", "is_primary": False, "ownership_percentage": None},
        {
            "id": 10,
            "company_name": "PT Test",
            "company_type": "PMA",
            "nib": None,
            "npwp_company": None,
            "kbli_code": None,
            "status": "active",
            "registered_address": None,
            "company_email": None,
            "company_phone": None,
            "akta_pendirian_no": None,
            "akta_pendirian_date": None,
            "sk_menhumkam_no": None,
            "custom_fields": "{not json",
        },
    ]
    conn.fetch.side_effect = [
        UndefinedColumnError("client_visible missing"),
        [
            {
                "id": 1,
                "code": None,
                "name": "License",
                "status": "pending",
                "expiry_date": None,
                "completion_date": None,
                "tied_to_company": False,
            },
        ],
        [],
        [],
    ]

    result = await service.get_company_detail(1, 10, current_user=_ctx())

    fallback_call = conn.fetch.await_args_list[1]
    assert "psc.company_id = $2 OR psc.company_id IS NULL" in fallback_call.args[0]
    assert fallback_call.args[1:] == (1, 10)

    assert result["tax_office"] is None
    assert result["ownership"] == {"role": "director", "is_primary": False, "pct": None}
    assert result["licenses"] == [
        {
            "id": 1,
            "code": None,
            "name": "License",
            "status": "pending",
            "expiry_date": None,
            "tied_to_company": False,
        },
    ]


@pytest.mark.asyncio
async def test_get_company_detail_sanitizes_non_dict_custom_fields() -> None:
    service, conn = _service_with_conn()
    conn.fetchrow.side_effect = [
        {"role": "shareholder", "is_primary": False, "ownership_percentage": None},
        {
            "id": 10,
            "company_name": "PT Test",
            "company_type": "PMA",
            "nib": None,
            "npwp_company": None,
            "kbli_code": None,
            "status": "active",
            "registered_address": None,
            "company_email": None,
            "company_phone": None,
            "akta_pendirian_no": None,
            "akta_pendirian_date": None,
            "sk_menhumkam_no": None,
            "custom_fields": ["not", "a", "dict"],
        },
    ]
    conn.fetch.side_effect = [[], [], []]

    result = await service.get_company_detail(1, 10, current_user=_ctx())

    assert result["tax_office"] is None
    assert result["company_status"] is None
    assert result["investment_type"] is None


@pytest.mark.asyncio
async def test_get_company_detail_raises_on_unexpected_practice_query_error() -> None:
    service, conn = _service_with_conn()
    conn.fetchrow.side_effect = [
        {"role": "director", "is_primary": True, "ownership_percentage": 50},
        {"id": 10, "custom_fields": {}, "company_name": "PT Test"},
    ]
    conn.fetch.side_effect = RuntimeError("practices unavailable")

    with pytest.raises(RuntimeError, match="practices unavailable"):
        await service.get_company_detail(1, 10, current_user=_ctx())


@pytest.mark.asyncio
async def test_set_primary_company_success_and_not_found() -> None:
    service, conn = _service_with_conn()
    conn.execute.side_effect = ["UPDATE 1", "UPDATE 1"]

    result = await service.set_primary_company(1, 10, current_user=_ctx())

    assert result == {"success": True, "primary_company_id": 10}
    assert conn.execute.await_count == 2

    service, conn = _service_with_conn()
    conn.execute.side_effect = ["UPDATE 1", "UPDATE 0"]

    with pytest.raises(ValueError, match="Company not found"):
        await service.set_primary_company(1, 99, current_user=_ctx())


@pytest.mark.asyncio
async def test_get_tax_overview_shapes_obligations_and_history() -> None:
    service, conn = _service_with_conn()
    created = datetime(2026, 4, 1, tzinfo=timezone.utc)
    conn.fetch.return_value = [
        {
            "id": 1,
            "code": "SPT",
            "name": "Annual Tax Filing",
            "status": "completed",
            "expiry_date": None,
            "created_at": created,
        },
    ]
    service._tax_deadlines = AsyncMock(
        return_value=[
            _tax_row("pph25_installment"),
            _tax_row("pph23_26_payment"),
            _tax_row("spt_masa_ppn"),
        ]
    )

    result = await service.get_tax_overview(1, current_user=_ctx())

    assert result["summary"]["status"] in {"none", "upcoming", "attention", "overdue"}
    assert result["summary"]["status"] != "compliant"
    # None, not 0: no payment tracking exists, so there is no figure to
    # assert — the portal prints "Not tracked" rather than "Rp 0" (ux F2).
    assert result["summary"]["totalDue"] is None
    assert len(result["obligations"]) == 3
    assert result["history"] == [
        {
            "id": "1",
            "name": "Annual Tax Filing",
            "period": "Apr 2026",
            "filedDate": created.isoformat(),
            "amount": 0,
        },
    ]


@pytest.mark.asyncio
async def test_get_tax_overview_is_empty_for_a_client_with_no_tax_footprint() -> None:
    """No company, no tax practice, no NPWP -> no obligations at all.

    Portal audit finding F-05: the deadlines are a pure calendar generated
    from today's date, and a brand-new client with nothing registered was
    shown three dated obligations marked "Pending" plus a live countdown,
    reading as real per-client data.
    """
    service, conn = _service_with_conn()
    conn.fetch.return_value = []
    conn.fetchval.return_value = False  # _has_tax_footprint

    result = await service.get_tax_overview(1, current_user=_ctx())

    assert result["obligations"] == []
    assert result["summary"]["status"] == "none"
    assert result["summary"]["nextDeadline"] is None
    assert result["summary"]["daysToDeadline"] is None


@pytest.mark.asyncio
async def test_get_tax_overview_keeps_the_calendar_when_the_footprint_query_fails(
    monkeypatch,
) -> None:
    """The gate fails OPEN: the footprint query raising still lets the date read run."""
    service, conn = _service_with_conn()
    conn.fetch.return_value = []
    conn.fetchval.side_effect = RuntimeError("clients table unavailable")
    read = AsyncMock(return_value=[_tax_row()])
    monkeypatch.setattr(dashboard_module, "portal_tax_dates", read)

    result = await service.get_tax_overview(1, current_user=_ctx())

    read.assert_awaited_once()
    assert len(result["obligations"]) == 1


@pytest.mark.asyncio
async def test_get_dashboard_shows_no_tax_countdown_without_a_tax_footprint() -> None:
    """Same gate on the dashboard widget (F-05): no footprint, no countdown."""
    service, conn = _service_with_conn()
    conn.fetchrow.side_effect = [
        {"id": 1, "full_name": "Client One", "email": "client@example.com"},
        None,
        None,
    ]
    conn.fetch.return_value = []
    conn.fetchval.return_value = False

    result = await service.get_dashboard(1, current_user=_ctx())

    assert result["taxes"]["status"] == "none"
    assert result["taxes"]["nextDeadline"] is None
    assert result["taxes"]["daysToDeadline"] is None


@pytest.mark.asyncio
async def test_get_tax_overview_handles_query_failure_and_overdue_deadline() -> None:
    service, conn = _service_with_conn()
    conn.fetch.side_effect = RuntimeError("tax practices unavailable")
    service._tax_deadlines = AsyncMock(return_value=[_tax_row(days=-3)])

    result = await service.get_tax_overview(1, current_user=_ctx())

    assert result["summary"]["status"] == "overdue"
    assert result["history"] == []


@pytest.mark.asyncio
async def test_get_tax_overview_marks_near_deadline_attention() -> None:
    service, conn = _service_with_conn()
    conn.fetch.return_value = []
    service._tax_deadlines = AsyncMock(return_value=[_tax_row(days=7)])

    result = await service.get_tax_overview(1, current_user=_ctx())

    assert result["summary"]["status"] == "attention"


@pytest.mark.asyncio
async def test_get_timeline_merges_persisted_and_derived_entries() -> None:
    service, conn = _service_with_conn()
    now = datetime.now(timezone.utc)
    conn.fetch.side_effect = [
        [
            {
                "id": 1,
                "practice_id": 10,
                "event_type": "document_received",
                "title": "Document received",
                "description": "Passport uploaded",
                "event_date": now,
            },
            {
                "id": 2,
                "practice_id": None,
                "event_type": "payment_due",
                "title": "Payment due",
                "description": "Invoice due",
                "event_date": now + timedelta(days=1),
            },
            {
                "id": 3,
                "practice_id": 11,
                "event_type": "status_change",
                "title": "Status changed",
                "description": "Practice updated",
                "event_date": now - timedelta(days=1),
            },
        ],
        [
            {
                "id": 4,
                "subject": None,
                "content": "A" * 120,
                "direction": "team_to_client",
                "created_at": now,
                "read_at": None,
            },
        ],
        [
            {
                "id": 5,
                "document_type": "passport",
                "file_name": "passport.pdf",
                "status": "received",
                "created_at": now,
            },
        ],
        [
            {
                "id": 6,
                "name": "KITAS",
                "category": "visa",
                "status": "in_progress",
                "updated_at": None,
            },
        ],
    ]

    result = await service.get_timeline(1, limit=20, current_user=_ctx())

    ids = {entry["id"] for entry in result["entries"]}
    assert {"event-1", "event-2", "event-3", "msg-4", "doc-5", "practice-6"}.issubset(ids)
    message = next(entry for entry in result["entries"] if entry["id"] == "msg-4")
    assert message["title"] == "New Message"
    assert message["description"].endswith("...")
    assert message["unread"] is True
    practice = next(entry for entry in result["entries"] if entry["id"] == "practice-6")
    assert practice["entity"] == {"practiceId": 6, "practiceCategory": "visa"}


@pytest.mark.asyncio
async def test_get_timeline_continues_when_optional_sources_fail() -> None:
    service, conn = _service_with_conn()
    conn.fetch.side_effect = [
        RuntimeError("timeline unavailable"),
        RuntimeError("messages unavailable"),
        RuntimeError("documents unavailable"),
        RuntimeError("practices unavailable"),
    ]
    service._tax_deadlines = AsyncMock(return_value=[_tax_row()])

    result = await service.get_timeline(1, limit=10, current_user=_ctx())

    assert result["scope"] == "portal"
    assert result["entries"]
    assert all(entry["type"] == "deadline" for entry in result["entries"])


# ---------------------------------------------------------------------------
# Ghost-document regression — the dashboard's document reads must use the
# SAME visibility predicate as the vault (client_visible AND deleted_at IS
# NULL AND COALESCE(is_archived, FALSE) = FALSE), not client_visible alone.
#
# Before the fix: an operator archiving a document, or a client soft-deleting
# their own, correctly vanished it from the vault (services/portal/_mixins/
# documents.py) and correctly 404'd on download — but it kept counting on
# the dashboard tile, kept listing on the visa tab, the company tab, and the
# activity timeline. Root cause per migration db/migrations_v2/236_portal_
# documents_purpose_softdelete.sql:11-16 ("The vault list query filters
# deleted_at IS NULL"): the invariant was documented for one consumer and
# never backfilled into these four.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_dashboard_document_count_hides_archived_and_deleted() -> None:
    service, conn = _service_with_conn()
    conn.fetchrow.side_effect = [
        {"id": 1, "full_name": "Client One", "email": "client@example.com"},
        None,  # visa_practice
        {"total": 2, "pending": 1},  # doc_counts
    ]
    conn.fetch.side_effect = [[], []]  # companies, action_items
    conn.fetchval.return_value = 0

    result = await service.get_dashboard(1, current_user=_ctx())

    assert result["documents"] == {"total": 2, "pending": 1}
    doc_counts_sql = conn.fetchrow.call_args_list[2].args[0]
    assert "client_visible = true" in doc_counts_sql
    assert "deleted_at IS NULL" in doc_counts_sql
    assert "COALESCE(is_archived, FALSE) = FALSE" in doc_counts_sql


@pytest.mark.asyncio
async def test_get_visa_status_documents_hide_archived_and_deleted() -> None:
    service, conn = _service_with_conn()
    conn.fetchrow.side_effect = [
        {"id": 1},
        None,  # current_visa
    ]
    conn.fetch.side_effect = [
        [],  # visa_history
        [],  # documents
    ]

    result = await service.get_visa_status(1, current_user=_ctx())

    assert result["documents"] == []
    docs_sql = conn.fetch.call_args_list[1].args[0]
    assert "d.client_visible = true" in docs_sql
    assert "d.deleted_at IS NULL" in docs_sql
    assert "COALESCE(d.is_archived, FALSE) = FALSE" in docs_sql


@pytest.mark.asyncio
async def test_get_company_detail_documents_hide_archived_and_deleted() -> None:
    service, conn = _service_with_conn()
    conn.fetchrow.side_effect = [
        {"role": "director", "is_primary": True, "ownership_percentage": 50},
        {
            "id": 10,
            "company_name": "PT Test",
            "company_type": "PMA",
            "nib": None,
            "npwp_company": None,
            "kbli_code": None,
            "status": "active",
            "registered_address": None,
            "company_email": None,
            "company_phone": None,
            "akta_pendirian_no": None,
            "akta_pendirian_date": None,
            "sk_menhumkam_no": None,
            "custom_fields": {},
        },
    ]
    conn.fetch.side_effect = [
        [],  # practices
        [],  # documents
        [],  # directors
    ]

    result = await service.get_company_detail(1, 10, current_user=_ctx())

    assert result["documents"] == []
    docs_sql = conn.fetch.call_args_list[1].args[0]
    assert "d.client_visible = true" in docs_sql
    assert "d.deleted_at IS NULL" in docs_sql
    assert "COALESCE(d.is_archived, FALSE) = FALSE" in docs_sql


@pytest.mark.asyncio
async def test_get_timeline_recent_documents_hide_archived_and_deleted() -> None:
    service, conn = _service_with_conn()
    conn.fetch.side_effect = [
        [],  # timeline_events
        [],  # messages
        [],  # documents
        [],  # practices
    ]

    result = await service.get_timeline(1, limit=30, current_user=_ctx())

    # No document entries synthesized (only derived deadline entries remain —
    # see test_get_timeline_continues_when_optional_sources_fail for that shape).
    assert not [e for e in result["entries"] if e["type"] == "document"]
    docs_sql = conn.fetch.call_args_list[2].args[0]
    assert "client_visible = true" in docs_sql
    assert "deleted_at IS NULL" in docs_sql
    assert "COALESCE(is_archived, FALSE) = FALSE" in docs_sql


# ---------------------------------------------------------------------------
# DAI-152 — the portal "Recent activity" timeline never shows a UUID file
# name. Storage keys like ``3f2b…-….png`` were frozen into the upload event
# sentence and echoed in the documents feed; the client saw the raw key.
# Display text is built at READ time: label → real original name → fallback
# "Document received (<EXT>)". No stored row is rewritten.
# ---------------------------------------------------------------------------

# Deterministic, obviously fake keys (low entropy: no secret-scanner noise).
_UUID_NAME = "00000000-0000-4000-8000-000000000001.png"
_HEX32_PDF = "00000000000040008000000000000002.PDF"
_UUID_JPEG = "00000000-0000-4000-8000-000000000003.jpeg"
_HEX32_BARE = "00000000000040008000000000000004"
_KEY_MARKERS = ("-0000-4000-8000-", "000040008000")


@pytest.mark.asyncio
async def test_get_timeline_upload_event_never_shows_uuid_file_name() -> None:
    service, conn = _service_with_conn()
    now = datetime.now(timezone.utc)
    conn.fetch.side_effect = [
        [
            {
                "id": 1,
                "practice_id": None,
                "event_type": "document_received",
                "title": "Document received",
                "description": f"{_UUID_NAME} uploaded successfully",
                "event_date": now,
            },
            {
                "id": 2,
                "practice_id": None,
                "event_type": "document_received",
                "title": "Document received",
                "description": (
                    f"{_HEX32_PDF} uploaded successfully (Expiry detected: 2030-01-01)"
                ),
                "event_date": now,
            },
            {
                "id": 3,
                "practice_id": None,
                "event_type": "document_received",
                "title": "Document received",
                "description": "my-lease.pdf uploaded successfully",
                "event_date": now,
            },
            {
                "id": 4,
                "practice_id": None,
                "event_type": "document_removed",
                "title": "Document removed",
                "description": f"{_UUID_NAME} removed by client (recoverable for 30 days)",
                "event_date": now,
            },
        ],
        [],
        [],
        [],
    ]

    result = await service.get_timeline(1, limit=20, current_user=_ctx())

    by_id = {e["id"]: e for e in result["entries"]}
    assert by_id["event-1"]["description"] == "Document received (PNG)"
    assert by_id["event-2"]["description"] == (
        "Document received (PDF) (Expiry detected: 2030-01-01)"
    )
    # A real original name is kept as-is.
    assert by_id["event-3"]["description"] == "my-lease.pdf uploaded successfully"
    assert by_id["event-4"]["description"] == (
        "Document (PNG) removed by client (recoverable for 30 days)"
    )
    blob = repr(result)
    assert not any(marker in blob for marker in _KEY_MARKERS)


@pytest.mark.asyncio
async def test_get_timeline_document_feed_label_wins_and_uuid_falls_back() -> None:
    service, conn = _service_with_conn()
    now = datetime.now(timezone.utc)
    conn.fetch.side_effect = [
        [],
        [],
        [
            {  # label wins over any file name
                "id": 5,
                "document_type": "passport",
                "file_name": _UUID_NAME,
                "status": "received",
                "created_at": now,
            },
            {  # no label, real original name
                "id": 6,
                "document_type": None,
                "file_name": "bank-statement.pdf",
                "status": "received",
                "created_at": now,
            },
            {  # no label, UUID name → extension fallback
                "id": 7,
                "document_type": "other",
                "file_name": _UUID_JPEG,
                "status": "received",
                "created_at": now,
            },
            {  # nothing usable at all
                "id": 8,
                "document_type": None,
                "file_name": _HEX32_BARE,
                "status": "received",
                "created_at": now,
            },
        ],
        [],
    ]

    result = await service.get_timeline(1, limit=30, current_user=_ctx())

    by_id = {e["id"]: e for e in result["entries"]}
    assert by_id["doc-5"]["title"] == "Document: Passport"
    assert by_id["doc-6"]["title"] == "Document: bank-statement.pdf"
    assert by_id["doc-7"]["title"] == "Document received (JPEG)"
    assert by_id["doc-8"]["title"] == "Document received"
    blob = repr(result)
    assert not any(marker in blob for marker in _KEY_MARKERS)
