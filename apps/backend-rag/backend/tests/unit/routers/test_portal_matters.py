"""Tests for portal matters listing and detail endpoints."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from unittest.mock import AsyncMock

import asyncpg
import pytest

from backend.app.routers.portal_matters import (
    _client_safe_intelligence_from_rows,
    _sanitize_client_label,
    _sanitize_client_text,
    _shape_matter,
    _shape_matter_detail,
)


def _row(**overrides) -> dict:
    base = {
        "id": 1,
        "title": "KITAS",
        "category": "visa",
        "status": "in_progress",
        "missing_documents": "passport_scan, bank_statement",
        "expiry_date": datetime(2026, 12, 31, tzinfo=timezone.utc),
        "updated_at": datetime.now(timezone.utc),
    }
    base.update(overrides)
    return base


def test_shape_matter_maps_category_and_progress() -> None:
    matter = _shape_matter(_row())
    assert matter["type"] == "visa"
    assert matter["status"] == "in_progress"
    assert matter["progress"] == 60  # 'in_progress' → 60
    assert matter["pending_docs"] == ["passport_scan", "bank_statement"]
    assert matter["next_deadline"].startswith("2026-12-31")


def test_shape_matter_unknown_category_becomes_other() -> None:
    matter = _shape_matter(_row(category="random"))
    assert matter["type"] == "other"


def test_shape_matter_empty_docs() -> None:
    matter = _shape_matter(_row(missing_documents=None))
    assert matter["pending_docs"] == []


def test_shape_matter_docs_as_list() -> None:
    matter = _shape_matter(_row(missing_documents=["passport", "visa"]))
    assert matter["pending_docs"] == ["passport", "visa"]


def test_shape_matter_next_step_uses_human_copy() -> None:
    matter = _shape_matter(_row(status="waiting_documents"))

    assert matter["next_step"] == "Upload requested documents"


def test_shape_matter_next_step_defaults_without_changing_detail() -> None:
    matter = _shape_matter(_row(status="synthetic_unmapped_status"))
    detail = _shape_matter_detail(_row(status="waiting_documents"))

    assert matter["next_step"] == "Wait for the next update"
    assert detail["next_step"] == "Upload requested documents"


def test_shape_matter_detail_adds_plain_language_status() -> None:
    matter = _shape_matter_detail(_row(status="waiting_documents"))

    assert matter["status_label"] == "Waiting for documents"
    assert matter["description"] == "We are waiting for the documents listed below."
    assert matter["next_step"] == "Upload requested documents"


def test_client_safe_intelligence_hides_source_fields_and_backend_jargon() -> None:
    rows = [
        {
            "company_name": "PT Safe Client Story",
            "approved_at": datetime(2026, 5, 17, tzinfo=timezone.utc),
            "facts": [
                {
                    "category": "identity",
                    "label": "Drive source",
                    "detail": (
                        "KG/OCR found this in https://drive.google.com/file/d/raw-id/view "
                        "and drive.google.com/file/d/bare-id/view from source_file_ids and NotebookLM."
                    ),
                    "source_file_ids": ["raw-drive-id"],
                    "confidence": "confirmed",
                    "client_safe": True,
                },
                {
                    "category": "gap",
                    "label": "Internal source gap",
                    "detail": "Run OCR on the source folder before client approval.",
                    "source_file_ids": ["raw-gap-id"],
                    "confidence": "medium",
                    "client_safe": True,
                },
                {
                    "category": "next_action",
                    "label": "Backend task",
                    "detail": "Review the company status with the client.",
                    "source_file_ids": ["raw-next-id"],
                    "confidence": "medium",
                    "client_safe": True,
                },
            ],
        }
    ]

    result = _client_safe_intelligence_from_rows(rows)
    serialized = json.dumps(result)

    assert result["available"] is True
    assert result["company_name"] == "PT Safe Client Story"
    assert result["summary"]
    assert result["facts"][0]["label"] == "Document record"
    assert result["missing_items"] == [
        "Review the document on the document record before client approval."
    ]
    assert result["next_steps"] == ["Review the company status with the client."]
    assert "drive.google.com" not in serialized
    assert "source_file_ids" not in serialized
    assert "raw-drive-id" not in serialized
    assert "Drive source" not in serialized
    assert "KG" not in serialized
    assert "OCR" not in serialized
    assert "NotebookLM" not in serialized
    assert "Backend" not in serialized


def test_client_safe_sanitizers_preserve_ordinary_words() -> None:
    assert _sanitize_client_text("Please bring your drive license copy.") == (
        "Please bring your drive license copy."
    )
    assert _sanitize_client_label("Backend office status") == "Backend office status"


def test_client_safe_intelligence_preserves_plain_company_name_and_confidence() -> None:
    rows = [
        {
            "company_name": "Backend Office PT",
            "approved_at": datetime(2026, 5, 17, tzinfo=timezone.utc),
            "facts": [
                {
                    "category": "identity",
                    "label": "Backend office status",
                    "detail": "The company is ready for client review.",
                    "confidence": "kg-verified",
                    "approved_for_client": True,
                }
            ],
        }
    ]

    result = _client_safe_intelligence_from_rows(rows)

    assert result["company_name"] == "Backend Office PT"
    assert result["facts"][0]["label"] == "Backend office status"
    assert result["facts"][0]["confidence"] == "medium"


def test_client_safe_intelligence_skips_unapproved_or_raw_evidence_facts() -> None:
    rows = [
        {
            "company_name": "PT Internal Draft",
            "approved_at": datetime(2026, 5, 17, tzinfo=timezone.utc),
            "facts": [
                {
                    "category": "identity",
                    "label": "Internal raw note",
                    "detail": "Raw evidence id 1ABCDEFghijklmnopqrstuvwxyz987654321.",
                    "confidence": "confirmed",
                },
                {
                    "category": "identity",
                    "label": "Client safe but raw",
                    "detail": "Use document id abcdefghijklmnopqrstuvwxyz123456.",
                    "confidence": "confirmed",
                    "client_safe": True,
                },
            ],
        }
    ]

    result = _client_safe_intelligence_from_rows(rows)

    assert result["available"] is False
    assert result["facts"] == []


def test_client_safe_intelligence_withholds_when_multiple_companies_match() -> None:
    rows = [
        {
            "company_name": "PT One",
            "approved_at": datetime(2026, 5, 17, tzinfo=timezone.utc),
            "facts": [{"category": "identity", "detail": "One", "label": "Company"}],
        },
        {
            "company_name": "PT Two",
            "approved_at": datetime(2026, 5, 17, tzinfo=timezone.utc),
            "facts": [{"category": "identity", "detail": "Two", "label": "Company"}],
        },
    ]

    result = _client_safe_intelligence_from_rows(rows)

    assert result["available"] is False
    assert result["summary"] is None
    assert result["facts"] == []


@pytest.mark.asyncio
async def test_list_matters_endpoint_keeps_database_failure_distinct_from_empty() -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.app.dependencies import get_database_pool
    from backend.app.routers.portal import get_current_client
    from backend.app.routers.portal_matters import router

    app = FastAPI()
    app.include_router(router)

    mock_conn = AsyncMock()
    mock_conn.fetch.side_effect = asyncpg.UndefinedTableError("relation 'practices' does not exist")

    class _PoolCtx:
        async def __aenter__(self):
            return mock_conn

        async def __aexit__(self, *a):
            return False

    class _Pool:
        def acquire(self):
            return _PoolCtx()

    app.dependency_overrides[get_current_client] = lambda: {"client_id": 42}
    app.dependency_overrides[get_database_pool] = lambda: _Pool()

    client = TestClient(app)
    r = client.get("/api/portal/matters")
    assert r.status_code == 503
    assert r.json() == {"detail": "Matters are temporarily unavailable"}
    assert "practices" not in r.text


@pytest.mark.asyncio
async def test_get_matter_detail_keeps_database_failure_client_safe() -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.app.dependencies import get_database_pool
    from backend.app.routers.portal import get_current_client
    from backend.app.routers.portal_matters import router

    app = FastAPI()
    app.include_router(router)

    mock_conn = AsyncMock()
    mock_conn.fetchrow.side_effect = asyncpg.InterfaceError(
        "connection contains private infrastructure detail"
    )

    class _PoolCtx:
        async def __aenter__(self):
            return mock_conn

        async def __aexit__(self, *a):
            return False

    class _Pool:
        def acquire(self):
            return _PoolCtx()

    app.dependency_overrides[get_current_client] = lambda: {"client_id": 42}
    app.dependency_overrides[get_database_pool] = lambda: _Pool()

    client = TestClient(app)
    r = client.get("/api/portal/matters/9")

    assert r.status_code == 503
    assert r.json() == {"detail": "Matter details are temporarily unavailable"}
    assert "private infrastructure" not in r.text


@pytest.mark.asyncio
async def test_get_matter_detail_does_not_hide_intelligence_database_failure() -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.app.dependencies import get_database_pool
    from backend.app.routers.portal import get_current_client
    from backend.app.routers.portal_matters import router

    app = FastAPI()
    app.include_router(router)

    mock_conn = AsyncMock()
    mock_conn.fetchrow.return_value = _row(
        id=9,
        title="Company Setup",
        category="company",
    )
    mock_conn.fetch.side_effect = asyncpg.UndefinedTableError(
        "relation 'crm_workspace_ai_snapshots' does not exist"
    )

    class _PoolCtx:
        async def __aenter__(self):
            return mock_conn

        async def __aexit__(self, *a):
            return False

    class _Pool:
        def acquire(self):
            return _PoolCtx()

    app.dependency_overrides[get_current_client] = lambda: {"client_id": 42}
    app.dependency_overrides[get_database_pool] = lambda: _Pool()

    client = TestClient(app)
    r = client.get("/api/portal/matters/9")

    assert r.status_code == 503
    assert r.json() == {"detail": "Matter details are temporarily unavailable"}
    assert "crm_workspace_ai_snapshots" not in r.text


@pytest.mark.asyncio
async def test_get_matter_detail_returns_client_safe_approved_intelligence() -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.app.dependencies import get_database_pool
    from backend.app.routers.portal import get_current_client
    from backend.app.routers.portal_matters import router

    app = FastAPI()
    app.include_router(router)

    mock_conn = AsyncMock()
    mock_conn.fetchrow.return_value = _row(id=9, title="Company Setup", category="company")
    mock_conn.fetch.return_value = [
        {
            "company_name": "PT Safe Client Story",
            "approved_at": datetime(2026, 5, 17, tzinfo=timezone.utc),
            "facts": [
                {
                    "category": "identity",
                    "label": "Company status",
                    "detail": "The company profile is approved for client review.",
                    "source_file_ids": ["hidden-source"],
                    "confidence": "confirmed",
                    "approved_for_client": True,
                },
                {
                    "category": "next_action",
                    "label": "Next step",
                    "detail": "Confirm the next filing date.",
                    "source_file_ids": ["hidden-next"],
                    "confidence": "medium",
                    "approved_for_client": True,
                },
            ],
        }
    ]

    class _PoolCtx:
        async def __aenter__(self):
            return mock_conn

        async def __aexit__(self, *a):
            return False

    class _Pool:
        def acquire(self):
            return _PoolCtx()

    app.dependency_overrides[get_current_client] = lambda: {"client_id": 42}
    app.dependency_overrides[get_database_pool] = lambda: _Pool()

    client = TestClient(app)
    r = client.get("/api/portal/matters/9")

    assert r.status_code == 200
    payload = r.json()
    assert payload["matter"]["id"] == 9
    assert payload["matter"]["approved_intelligence"]["available"] is True
    assert payload["matter"]["approved_intelligence"]["facts"] == [
        {
            "category": "identity",
            "label": "Company status",
            "detail": "The company profile is approved for client review.",
            "confidence": "confirmed",
        }
    ]
    assert "source_file_ids" not in json.dumps(payload)
    fetch_sql = mock_conn.fetch.await_args.args[0]
    assert "snap.client_id = $1" in fetch_sql
    assert "active_company_scope" in fetch_sql
    assert "ccl.status = 'active'" in fetch_sql
    assert "ccl.end_date IS NULL" in fetch_sql
    assert "HAVING (SELECT COUNT(*) FROM active_company_scope) = 1" in fetch_sql
    assert "LIMIT 1" in fetch_sql


@pytest.mark.asyncio
async def test_get_matter_detail_does_not_fetch_intelligence_for_tax_matter() -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.app.dependencies import get_database_pool
    from backend.app.routers.portal import get_current_client
    from backend.app.routers.portal_matters import router

    app = FastAPI()
    app.include_router(router)

    mock_conn = AsyncMock()
    mock_conn.fetchrow.return_value = _row(id=11, title="Monthly Tax", category="tax")

    class _PoolCtx:
        async def __aenter__(self):
            return mock_conn

        async def __aexit__(self, *a):
            return False

    class _Pool:
        def acquire(self):
            return _PoolCtx()

    app.dependency_overrides[get_current_client] = lambda: {"client_id": 42}
    app.dependency_overrides[get_database_pool] = lambda: _Pool()

    client = TestClient(app)
    r = client.get("/api/portal/matters/11")

    assert r.status_code == 200
    assert r.json()["matter"]["approved_intelligence"]["available"] is False
    mock_conn.fetch.assert_not_awaited()


# ── completed matter: the wording follows which final documents are visible ──────


def test_shape_matter_detail_partial_completion_says_the_rest_will_follow() -> None:
    detail = _shape_matter_detail(_row(status="completed"), "partial")
    assert detail["status_label"] == "Completed"
    assert detail["description"] == (
        "The first documents are delivered; the remaining documents will follow."
    )


@pytest.mark.parametrize("wording", [None, "full", "neutral", "legacy"])
def test_shape_matter_detail_other_wordings_keep_the_complete_text(wording) -> None:
    detail = _shape_matter_detail(_row(status="completed"), wording)
    assert detail["description"] == "This matter is complete."


def test_shape_matter_detail_partial_only_changes_a_completed_matter() -> None:
    detail = _shape_matter_detail(_row(status="in_progress"), "partial")
    assert detail["description"] == "We are working on this now."


def _detail_client(monkeypatch, *, status, helper, conn=None, **row):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.app.dependencies import get_database_pool
    from backend.app.routers import portal_matters
    from backend.app.routers.portal import get_current_client

    app = FastAPI()
    app.include_router(portal_matters.router)
    conn = conn or AsyncMock()
    conn.fetchrow.return_value = _row(id=11, title="Visa", category="visa", status=status, **row)

    class _Pool:
        def acquire(self):
            ctx = AsyncMock()
            ctx.__aenter__.return_value = conn
            ctx.__aexit__.return_value = False
            return ctx

    monkeypatch.setattr(portal_matters, "documents_pending", helper)
    app.dependency_overrides[get_current_client] = lambda: {"client_id": 42}
    app.dependency_overrides[get_database_pool] = lambda: _Pool()
    return TestClient(app).get("/api/portal/matters/11")


def test_matter_detail_route_partial(monkeypatch) -> None:
    from backend.services.crm.delivery_progress import DeliveryProgress

    r = _detail_client(
        monkeypatch,
        status="completed",
        helper=AsyncMock(return_value=DeliveryProgress(True, True, False)),
    )
    assert r.status_code == 200
    assert r.json()["matter"]["description"].startswith("The first documents are delivered")


def test_matter_detail_route_full_and_no_policy_keep_the_text(monkeypatch) -> None:
    from backend.services.crm.delivery_progress import DeliveryProgress

    for answer in (DeliveryProgress(False, True, True), None):
        r = _detail_client(monkeypatch, status="completed", helper=AsyncMock(return_value=answer))
        assert r.status_code == 200
        assert r.json()["matter"]["description"] == "This matter is complete."


def test_matter_detail_route_helper_failure_keeps_the_text_and_200(monkeypatch) -> None:
    r = _detail_client(
        monkeypatch, status="completed", helper=AsyncMock(side_effect=RuntimeError("db gone"))
    )
    assert r.status_code == 200
    assert r.json()["matter"]["description"] == "This matter is complete."


def test_matter_detail_route_asks_nothing_of_an_open_matter(monkeypatch) -> None:
    helper = AsyncMock(side_effect=AssertionError("asked"))
    r = _detail_client(monkeypatch, status="in_progress", helper=helper)
    assert r.status_code == 200
    helper.assert_not_awaited()


FILED = {"filing_filed_on": date(2026, 11, 20), "filing_expected_by": date(2026, 12, 2)}


@pytest.mark.parametrize("status", ["on_process", "in_progress", "submitted_to_gov", "approved"])
def test_shape_matter_carries_a_waiting_filing_of_an_on_process_practice(status) -> None:
    matter = _shape_matter(_row(status=status, **FILED))

    assert matter["filing"] == {"filed_on": "2026-11-20", "expected_by": "2026-12-02"}
    assert matter["next_step"] == "Wait for the authority's answer"


@pytest.mark.parametrize("status", ["waiting_documents", "completed", "inquiry", "sending_invoice"])
def test_shape_matter_shows_no_filing_off_on_process(status) -> None:
    plain = _shape_matter(_row(status=status))
    filed = _shape_matter(_row(status=status, **FILED))

    assert filed["filing"] is None
    assert filed == plain


@pytest.mark.parametrize("status", ["on_process", "waiting_documents", "completed"])
def test_shape_matter_without_a_filing_is_unchanged_but_for_the_null_key(status) -> None:
    matter = _shape_matter(_row(status=status, filing_filed_on=None, filing_expected_by=None))

    assert matter["filing"] is None
    assert matter == {**_shape_matter(_row(status=status)), "filing": None}


def test_shape_matter_detail_says_when_it_was_submitted_and_when_an_answer_usually_comes() -> None:
    detail = _shape_matter_detail(_row(status="on_process", **FILED))

    assert detail["status_label"] == "In progress"
    assert detail["description"] == (
        "Submitted to the authority on 20 Nov 2026. An answer usually comes by 2 Dec 2026."
    )
    assert detail["next_step"] == "Wait for the authority's answer"
    assert detail["filing"] == {"filed_on": "2026-11-20", "expected_by": "2026-12-02"}


def test_shape_matter_detail_without_an_expected_day_names_only_the_submission() -> None:
    detail = _shape_matter_detail(
        _row(status="on_process", filing_filed_on=date(2027, 1, 6), filing_expected_by=None)
    )

    assert detail["description"] == "Submitted to the authority on 6 Jan 2027."
    assert detail["filing"] == {"filed_on": "2027-01-06", "expected_by": None}


def test_shape_matter_detail_of_a_completed_practice_ignores_a_filing() -> None:
    detail = _shape_matter_detail(_row(status="completed", **FILED), "partial")

    assert detail["description"] == (
        "The first documents are delivered; the remaining documents will follow."
    )
    assert detail["next_step"] == "Completed"


def test_list_matters_route_sends_the_shared_statement_and_the_filing() -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.app.dependencies import get_database_pool
    from backend.app.routers import portal_matters
    from backend.app.routers.portal import get_current_client

    app = FastAPI()
    app.include_router(portal_matters.router)
    conn = AsyncMock()
    conn.fetch.return_value = [_row(id=5, status="on_process", **FILED)]

    class _Pool:
        def acquire(self):
            ctx = AsyncMock()
            ctx.__aenter__.return_value = conn
            ctx.__aexit__.return_value = False
            return ctx

    app.dependency_overrides[get_current_client] = lambda: {"client_id": 42}
    app.dependency_overrides[get_database_pool] = lambda: _Pool()
    r = TestClient(app).get("/api/portal/matters")

    assert r.status_code == 200
    assert conn.fetch.await_args.args == (portal_matters.MATTERS_SQL, 42)
    assert r.json()["matters"][0]["filing"] == {
        "filed_on": "2026-11-20",
        "expected_by": "2026-12-02",
    }


def test_matter_detail_route_sends_the_shared_statement_and_the_filing(monkeypatch) -> None:
    from backend.app.routers import portal_matters

    conn = AsyncMock()
    r = _detail_client(monkeypatch, status="on_process", helper=AsyncMock(), conn=conn, **FILED)

    assert r.status_code == 200
    assert conn.fetchrow.await_args.args == (portal_matters.MATTER_SQL, 11, 42)
    assert r.json()["matter"]["description"].startswith(
        "Submitted to the authority on 20 Nov 2026."
    )
    assert r.json()["matter"]["filing"] == {"filed_on": "2026-11-20", "expected_by": "2026-12-02"}
