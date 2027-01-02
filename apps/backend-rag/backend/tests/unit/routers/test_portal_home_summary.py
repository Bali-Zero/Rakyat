"""Tests for PR 1: open_practices, handler projection, missing required docs,
/matters enrichment, and broken /portal/documents action link fix.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from unittest.mock import AsyncMock

import pytest

from backend.app.routers import portal_matters
from backend.app.routers.portal_dashboard import (
    _STATUS_TO_PROGRESS,
    _fetch_open_practices,
)
from backend.services.portal._handler_and_slots import (
    derive_baton,
    derive_next_step,
    fetch_client_case_officer,
    fetch_pending_required_slots,
    fetch_practice_handlers,
    format_handler,
)
from backend.services.portal._mixins.dashboard import PortalDashboardMixin


def test_format_handler_never_leaks_email_or_unsafe_avatar() -> None:
    assert format_handler("person@balizero.com", None, "Consultant", "/static/team/a.jpg") is None
    assert format_handler("", "person@balizero.com", "Consultant", "/static/team/a.jpg") is None
    assert format_handler("", "", "Consultant", None) is None

    safe = format_handler(
        "Sari Example",
        "Sari",
        "Team Leader",
        "/static/team/sari.jpg",
    )
    assert safe == {
        "name": "Sari Example",
        "role": "Team Leader",
        "avatar_url": "/static/team/sari.jpg",
    }
    assert "@" not in str(safe)

    bad_avatar = format_handler("Budi Example", None, "client", "javascript:alert(1)")
    assert bad_avatar == {"name": "Budi Example", "role": None, "avatar_url": None}

    email_in_role = format_handler(
        "Candra Example", None, "candra@balizero.com", "/static/team/candra.jpg"
    )
    assert email_in_role == {
        "name": "Candra Example",
        "role": None,
        "avatar_url": "/static/team/candra.jpg",
    }

    email_in_avatar = format_handler(
        "Dian Example", None, "Consultant", "https://cdn.example.com/dian@balizero.com.jpg"
    )
    assert email_in_avatar == {"name": "Dian Example", "role": "Consultant", "avatar_url": None}

    encoded_email_in_avatar = format_handler(
        "Eka Example", None, "Consultant", "https://cdn.example.com/eka%40balizero.com.jpg"
    )
    assert encoded_email_in_avatar == {
        "name": "Eka Example",
        "role": "Consultant",
        "avatar_url": None,
    }


def test_derive_baton_and_next_step() -> None:
    assert derive_baton("on_process", False) == "our_turn"
    assert derive_baton("inquiry", False) == "our_turn"
    assert derive_baton("sending_invoice", False) == "your_turn"
    assert derive_baton("waiting_documents", False) == "your_turn"
    assert derive_baton("voa_blocked", False) == "your_turn"
    assert derive_baton("on_process", True) == "your_turn"

    assert derive_next_step("on_process", [{"slot_id": 1}], [], None)[0] == "upload_documents"
    assert derive_next_step("voa_blocked", [], [], None)[0] == "action_needed"
    assert derive_next_step("sending_invoice", [], [], None)[0] == "review_invoice"
    assert derive_next_step("quotation_sent", [], [], None)[0] == "review_quote"
    assert (
        derive_next_step("on_process", [], [], {"filed_on": "2027-01-01", "expected_by": None})[0]
        == "waiting_authority"
    )
    assert derive_next_step("on_process", [], [], None)[0] == "team_working"
    assert derive_next_step("inquiry", [], [], None)[0] == "reviewing_request"


@pytest.mark.asyncio
async def test_fetch_pending_required_slots_excludes_on_file_and_waits_for(monkeypatch) -> None:
    from backend.services.portal import _handler_and_slots as mod

    mock_conn = AsyncMock()
    mock_conn.fetch.return_value = [
        {
            "id": 101,
            "practice_id": 10,
            "document_type": "passport",
            "document_label": "Passport copy",
            "status": "pending",
            "is_required": True,
        },
        {
            "id": 102,
            "practice_id": 10,
            "document_type": "npwp",
            "document_label": "NPWP",
            "status": "pending",
            "is_required": True,
        },
        {
            "id": 103,
            "practice_id": 10,
            "document_type": "photo",
            "document_label": "ID Photo",
            "status": "rejected",
            "is_required": False,
        },
    ]
    mock_conn.fetchrow.return_value = {"in_case": [10], "carried": []}
    monkeypatch.setattr(
        mod,
        "reuse_proposals_for_practice",
        AsyncMock(return_value={"proposals": [{"slot_id": 102}]}),
    )
    monkeypatch.setattr(
        mod,
        "waits_for_practice",
        AsyncMock(return_value={"slots": [{"slot_id": 103}]}),
    )

    got = await fetch_pending_required_slots(mock_conn, [10])
    assert got == {
        10: [
            {
                "slot_id": 101,
                "document_type": "passport",
                "document_label": "Passport copy",
                "status": "pending",
                "is_required": True,
            }
        ]
    }


@pytest.mark.asyncio
async def test_open_practices_returns_all_four_live_statuses_client_turn_first() -> None:
    now = datetime(2027, 1, 2, 1, 0, tzinfo=timezone.utc)
    older = datetime(2027, 1, 1, 1, 0, tzinfo=timezone.utc)

    async def fake_fetch(sql: str, *args):
        if "FROM practices p" in sql and "practice_types" in sql:
            return [
                {
                    "id": 1,
                    "title": "PT PMA Setup",
                    "type": "company_pt_pma",
                    "category": "company",
                    "missing_documents": [],
                    "status": "inquiry",
                    "updated_at": now,
                },
                {
                    "id": 2,
                    "title": "KITAS Renewal",
                    "type": "kitas_renewal",
                    "category": "visa",
                    "missing_documents": [],
                    "status": "on_process",
                    "updated_at": now,
                },
                {
                    "id": 3,
                    "title": "Monthly Tax",
                    "type": "tax_monthly",
                    "category": "tax",
                    "missing_documents": [],
                    "status": "sending_invoice",
                    "updated_at": older,
                },
                {
                    "id": 4,
                    "title": "Visit Visa",
                    "type": "visit_visa",
                    "category": "visa",
                    "missing_documents": [],
                    "status": "waiting_documents",
                    "updated_at": older,
                },
            ]
        if "FROM practice_required_documents" in sql:
            return [
                {
                    "id": 501,
                    "practice_id": 2,
                    "document_type": "passport",
                    "document_label": "Passport scan",
                    "status": "pending",
                    "is_required": True,
                }
            ]
        if "practice_id, tm.full_name" in sql or "tm.full_name, tm.name, tm.role, tm.avatar" in sql:
            return [
                {
                    "practice_id": pid,
                    "full_name": f"Handler {pid}",
                    "name": f"Handler {pid}",
                    "role": "Consultant",
                    "avatar": "/static/team/adi.jpg",
                }
                for pid in (1, 2, 3, 4)
            ]
        if "FROM practice_filings" in sql:
            return [
                {
                    "practice_id": 2,
                    "filed_on": date(2027, 1, 1),
                    "expected_by": date(2027, 1, 10),
                }
            ]
        return []

    mock_conn = AsyncMock()
    mock_conn.fetch.side_effect = fake_fetch
    mock_conn.fetchrow.return_value = None

    not_read: set[str] = set()
    items = await _fetch_open_practices(mock_conn, 42, not_read)
    assert not_read == set()
    assert [i["id"] for i in items] == [2, 3, 4, 1]
    assert [i["baton"] for i in items] == ["your_turn", "your_turn", "your_turn", "our_turn"]
    assert items[0]["missing_docs"][0]["document_label"] == "Passport scan"
    assert items[0]["pending_from_client"] == ["Passport scan"]
    assert items[0]["next_step_code"] == "upload_documents"
    assert items[0]["filing"] == {"filed_on": "2027-01-01", "expected_by": "2027-01-10"}
    assert items[0]["handler"] == {
        "name": "Handler 2",
        "role": "Consultant",
        "avatar_url": "/static/team/adi.jpg",
    }
    assert "@" not in str(items)


@pytest.mark.asyncio
async def test_fetch_client_case_officer_safe_and_graceful() -> None:
    mock_conn = AsyncMock()
    mock_conn.fetchrow.return_value = {
        "full_name": "Zero Team",
        "name": "Zero Team",
        "role": "Supervisor",
        "avatar": "/static/team/adi.jpg",
    }
    officer = await fetch_client_case_officer(mock_conn, 42)
    assert officer == {
        "name": "Zero Team",
        "role": "Supervisor",
        "avatar_url": "/static/team/adi.jpg",
    }

    mock_conn.fetchrow.side_effect = RuntimeError("table missing")
    assert await fetch_client_case_officer(mock_conn, 42) is None


@pytest.mark.asyncio
async def test_open_practices_promotes_client_turn_past_20_newer_rows() -> None:
    now = datetime(2027, 1, 2, 1, 0, tzinfo=timezone.utc)
    older = datetime(2026, 12, 1, 1, 0, tzinfo=timezone.utc)
    practices = [
        {
            "id": 100 + i,
            "title": f"Ongoing {i}",
            "type": "kitas_renewal",
            "category": "visa",
            "missing_documents": [],
            "status": "on_process",
            "updated_at": now,
        }
        for i in range(20)
    ]
    practices.append(
        {
            "id": 999,
            "title": "Older Needs Docs",
            "type": "company_pt_pma",
            "category": "company",
            "missing_documents": [],
            "status": "on_process",
            "updated_at": older,
        }
    )

    async def fake_fetch(sql: str, *args):
        if "FROM practices p" in sql and "practice_types" in sql:
            return practices
        if "FROM practice_required_documents" in sql:
            return [
                {
                    "id": 700,
                    "practice_id": 999,
                    "document_type": "passport",
                    "document_label": "Passport copy",
                    "status": "pending",
                    "is_required": True,
                }
            ]
        return []

    mock_conn = AsyncMock()
    mock_conn.fetch.side_effect = fake_fetch
    mock_conn.fetchrow.return_value = None

    not_read: set[str] = set()
    items = await _fetch_open_practices(mock_conn, 42, not_read)
    assert not_read == set()
    assert len(items) == 10
    assert items[0]["id"] == 999
    assert items[0]["baton"] == "your_turn"
    assert items[0]["pending_from_client"] == ["Passport copy"]


@pytest.mark.asyncio
async def test_matters_enriches_handler_missing_docs_and_clears_terminal_voa(monkeypatch) -> None:
    rows = [
        {
            "id": 11,
            "title": "PT PMA Setup",
            "category": "company",
            "status": "on_process",
            "missing_documents": None,
            "updated_at": datetime(2027, 1, 2, tzinfo=timezone.utc),
            "practice_creator": "staff",
            "service_code": "company_pt_pma",
        },
        {
            "id": 12,
            "title": "KITAS",
            "category": "visa",
            "status": "on_process",
            "missing_documents": ["legacy_doc"],
            "updated_at": datetime(2027, 1, 2, tzinfo=timezone.utc),
            "practice_creator": "staff",
            "service_code": "kitas",
        },
        {
            "id": 13,
            "title": "VOA",
            "category": "visa",
            "status": "on_process",
            "missing_documents": None,
            "updated_at": datetime(2027, 1, 2, tzinfo=timezone.utc),
            "practice_creator": "garuda_voa",
            "service_code": "voa",
        },
    ]

    async def fake_fetch(sql: str, *args):
        if sql == portal_matters.MATTERS_SQL:
            return rows
        if "FROM practice_required_documents" in sql:
            return [
                {
                    "id": 801,
                    "practice_id": 11,
                    "document_type": "passport",
                    "document_label": "Passport copy",
                    "status": "pending",
                    "is_required": True,
                },
                {
                    "id": 802,
                    "practice_id": 12,
                    "document_type": "photo",
                    "document_label": "ID Photo",
                    "status": "pending",
                    "is_required": True,
                },
                {
                    "id": 803,
                    "practice_id": 13,
                    "document_type": "passport",
                    "document_label": "Passport copy",
                    "status": "pending",
                    "is_required": True,
                },
            ]
        if "tm.full_name, tm.name, tm.role, tm.avatar" in sql:
            return [
                {
                    "practice_id": 11,
                    "full_name": "Sari Team",
                    "name": "Sari",
                    "role": "Team Leader",
                    "avatar": "/static/team/sari.jpg",
                }
            ]
        return []

    conn = AsyncMock()
    conn.fetch.side_effect = fake_fetch
    conn.fetchrow.return_value = None

    class _Pool:
        def acquire(self):
            ctx = AsyncMock()
            ctx.__aenter__.return_value = conn
            ctx.__aexit__.return_value = False
            return ctx

    monkeypatch.setattr(portal_matters, "stay_of", AsyncMock(return_value=None))
    monkeypatch.setattr(portal_matters, "stages_for_cases", AsyncMock(return_value={13: "delivered"}))

    resp = await portal_matters.list_matters(client={"client_id": 42}, pool=_Pool())
    by_id = {m["id"]: m for m in resp["matters"]}
    assert by_id[11]["handler"] == {
        "name": "Sari Team",
        "role": "Team Leader",
        "avatar_url": "/static/team/sari.jpg",
    }
    assert by_id[11]["pending_docs"] == ["Passport copy"]
    assert by_id[11]["missing_docs"][0]["slot_id"] == 801
    # Legacy non-empty pending_docs preserved while missing_docs is still attached.
    assert by_id[12]["pending_docs"] == ["legacy_doc"]
    assert by_id[12]["missing_docs"][0]["slot_id"] == 802
    assert by_id[12]["handler"] is None
    # Terminal VOA stage clears both pending_docs and missing_docs.
    assert by_id[13]["pending_docs"] == []
    assert by_id[13]["missing_docs"] == []


def test_build_action_items_links_to_portal_process_not_documents() -> None:
    mixin = PortalDashboardMixin()
    actions = mixin._build_action_items(
        [
            {
                "id": 99,
                "practice_name": "PT PMA Setup",
                "missing_documents": ["passport"],
                "status": "waiting_documents",
            }
        ],
        {"status": "none", "daysRemaining": None},
    )
    assert len(actions) == 1
    assert actions[0]["href"] == "/portal/process"


@pytest.mark.asyncio
async def test_best_effort_reads_use_savepoint_when_in_transaction() -> None:
    """Missing optional tables inside an open transaction must roll back only
    to a savepoint, never aborting the caller's outer transaction.
    """
    import asyncpg

    events: list[str] = []

    class _TxCtx:
        async def __aenter__(self):
            events.append("savepoint_enter")
            return self

        async def __aexit__(self, exc_type, exc, tb):
            events.append("savepoint_rollback" if exc_type else "savepoint_release")
            return False

    class _FakeConn:
        def is_in_transaction(self) -> bool:
            return True

        def transaction(self):
            return _TxCtx()

        async def fetch(self, sql: str, *args):
            raise asyncpg.UndefinedTableError("missing optional table")

        async def fetchrow(self, sql: str, *args):
            raise asyncpg.UndefinedTableError("missing optional table")

    conn = _FakeConn()
    assert await fetch_pending_required_slots(conn, [11]) == {}  # type: ignore[arg-type]
    assert await fetch_practice_handlers(conn, 42, [11]) == {}  # type: ignore[arg-type]
    assert await fetch_client_case_officer(conn, 42) is None  # type: ignore[arg-type]
    assert events == [
        "savepoint_enter",
        "savepoint_rollback",
        "savepoint_enter",
        "savepoint_rollback",
        "savepoint_enter",
        "savepoint_rollback",
    ]


@pytest.mark.asyncio
async def test_completed_non_voa_matter_skips_required_slots_in_list_and_detail(
    monkeypatch,
) -> None:
    completed_row = {
        "id": 77,
        "title": "PT PMA Annual Tax",
        "category": "tax",
        "status": "completed",
        "missing_documents": None,
        "updated_at": datetime(2027, 1, 2, tzinfo=timezone.utc),
        "practice_creator": "staff",
        "service_code": "tax_annual",
    }
    queried_slot_ids: list[list[int]] = []

    async def fake_fetch(sql: str, *args):
        if sql == portal_matters.MATTERS_SQL:
            return [completed_row]
        if "FROM practice_required_documents" in sql:
            queried_slot_ids.append(list(args[0]))
            return [
                {
                    "id": 901,
                    "practice_id": 77,
                    "document_type": "passport",
                    "document_label": "Passport copy",
                    "status": "pending",
                    "is_required": True,
                }
            ]
        return []

    conn = AsyncMock()
    conn.fetch.side_effect = fake_fetch
    conn.fetchrow.return_value = completed_row

    class _Pool:
        def acquire(self):
            ctx = AsyncMock()
            ctx.__aenter__.return_value = conn
            ctx.__aexit__.return_value = False
            return ctx

    monkeypatch.setattr(portal_matters, "stay_of", AsyncMock(return_value=None))
    monkeypatch.setattr(portal_matters, "stages_for_cases", AsyncMock(return_value={}))
    monkeypatch.setattr(portal_matters, "documents_pending", AsyncMock(return_value=None))

    listed = await portal_matters.list_matters(client={"client_id": 42}, pool=_Pool())
    assert listed["matters"][0]["missing_docs"] == []
    assert listed["matters"][0]["pending_docs"] == []

    detail = await portal_matters.get_matter_detail(
        matter_id=77, client={"client_id": 42}, pool=_Pool()
    )
    assert detail["matter"]["missing_docs"] == []
    assert detail["matter"]["pending_docs"] == []
    assert queried_slot_ids == []


def test_sending_invoice_progress_and_approved_next_step() -> None:
    assert _STATUS_TO_PROGRESS["sending_invoice"] == 40
    assert derive_next_step("approved", [], [], None) == (
        "approved",
        "Approved — preparing final handover",
    )
