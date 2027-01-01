"""Tests for PR 1: open_practices, handler projection, missing required docs,
5-language preferences, and broken /portal/documents action link fix.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from backend.app.routers.portal import UpdatePreferencesRequest
from backend.app.routers.portal_dashboard import _fetch_open_practices
from backend.services.portal._handler_and_slots import (
    derive_baton,
    derive_next_step,
    fetch_client_case_officer,
    fetch_pending_required_slots,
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


def test_derive_baton_and_next_step() -> None:
    assert derive_baton("on_process", False) == "our_turn"
    assert derive_baton("inquiry", False) == "our_turn"
    assert derive_baton("sending_invoice", False) == "your_turn"
    assert derive_baton("waiting_documents", False) == "your_turn"
    assert derive_baton("on_process", True) == "your_turn"

    assert derive_next_step("on_process", [{"slot_id": 1}], [], None)[0] == "upload_documents"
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


@pytest.mark.parametrize("lang", ["en", "it", "id", "fr", "ru"])
def test_update_preferences_accepts_five_languages(lang: str) -> None:
    req = UpdatePreferencesRequest(language=lang)  # type: ignore[arg-type]
    assert req.language == lang


def test_update_preferences_rejects_unsupported_language() -> None:
    with pytest.raises(ValidationError):
        UpdatePreferencesRequest(language="xx")  # type: ignore[arg-type]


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
