"""Tests for portal matters listing and detail endpoints."""

from __future__ import annotations

import asyncio
import json
from datetime import date, datetime, timezone
from unittest.mock import AsyncMock

import asyncpg
import pytest

from backend.app.routers.portal_matters import (
    _client_safe_intelligence_from_rows,
    _client_stay,
    _sanitize_client_label,
    _sanitize_client_text,
    _shape_matter,
    _shape_matter_detail,
)

RESOLVED_CLIENT = {
    "client_id": 42,
    "user_id": "zz-user-1",
    "email": "zz.client@example.test",
    "name": "Zz Client",
    "impersonating": False,
}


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
    assert matter["next_deadline"] is None  # the date of a matter is not told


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

    app.dependency_overrides[get_current_client] = lambda: dict(RESOLVED_CLIENT)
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

    app.dependency_overrides[get_current_client] = lambda: dict(RESOLVED_CLIENT)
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

    app.dependency_overrides[get_current_client] = lambda: dict(RESOLVED_CLIENT)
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

    app.dependency_overrides[get_current_client] = lambda: dict(RESOLVED_CLIENT)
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

    app.dependency_overrides[get_current_client] = lambda: dict(RESOLVED_CLIENT)
    app.dependency_overrides[get_database_pool] = lambda: _Pool()

    client = TestClient(app)
    r = client.get("/api/portal/matters/11")

    assert r.status_code == 200
    assert r.json()["matter"]["approved_intelligence"]["available"] is False
    assert not any(
        "crm_workspace_ai_snapshots" in call.args[0]
        for call in mock_conn.fetch.await_args_list
    )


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


def _detail_client(monkeypatch, *, status, helper, conn=None, hidden=False, **row):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.app.dependencies import get_database_pool
    from backend.app.routers import portal_matters
    from backend.app.routers.portal import get_current_client

    app = FastAPI()
    app.include_router(portal_matters.router)
    conn = conn or AsyncMock()
    conn.fetchval.return_value = hidden  # is the extension's practice hidden from the client
    conn.fetchrow.return_value = _row(id=11, title="Visa", category="visa", status=status, **row)

    class _Pool:
        def acquire(self):
            ctx = AsyncMock()
            ctx.__aenter__.return_value = conn
            ctx.__aexit__.return_value = False
            return ctx

    monkeypatch.setattr(portal_matters, "documents_pending", helper)
    from backend.services.crm.practice_stay import stay_of as real_stay_of

    if portal_matters.stay_of is real_stay_of:  # the clock is not what these tests are about
        monkeypatch.setattr(portal_matters, "stay_of", AsyncMock(return_value=None))
    app.dependency_overrides[get_current_client] = lambda: dict(RESOLVED_CLIENT)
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

    app.dependency_overrides[get_current_client] = lambda: dict(RESOLVED_CLIENT)
    app.dependency_overrides[get_database_pool] = lambda: _Pool()
    r = TestClient(app).get("/api/portal/matters")

    assert r.status_code == 200
    assert conn.fetch.await_args_list[0].args == (portal_matters.MATTERS_SQL, 42)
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


STAFF_STAY = {
    "entry_date": "2026-12-12",
    "entry_source": "proposed",
    "stay_days": 60,
    "end_of_stay": "2027-02-09",
    "extension": {
        "from": "2027-01-26",
        "service": {"code": "zz_c1_ext", "name": "Zz C1 Extension"},
        "answer": "opened",
        "practice_id": 77,
    },
}


def test_client_stay_of_nothing_is_nothing() -> None:
    assert _client_stay(None) is None


@pytest.mark.parametrize(
    ("source", "confirmed"),
    [("proposed", False), ("confirmed", True)],
    ids=["proposed", "confirmed"],
)
def test_client_stay_says_whether_the_entry_day_is_confirmed(source, confirmed) -> None:
    stay = _client_stay({**STAFF_STAY, "entry_source": source})

    assert stay["entry_date"] == "2026-12-12"
    assert stay["entry_confirmed"] is confirmed


def test_client_stay_without_an_entry_day_has_nothing_to_confirm() -> None:
    staff = {**STAFF_STAY, "entry_date": None, "entry_source": None, "end_of_stay": None}

    assert _client_stay(staff)["entry_confirmed"] is None


def test_client_stay_keeps_the_service_name_only_and_drops_the_code_and_the_practice() -> None:
    stay = _client_stay(STAFF_STAY)

    assert stay == {
        "entry_date": "2026-12-12",
        "entry_confirmed": False,
        "stay_days": 60,
        "end_of_stay": "2027-02-09",
        "extension": {"from": "2027-01-26", "service": "Zz C1 Extension", "answer": "opened"},
    }
    assert "zz_c1_ext" not in str(stay)
    assert "77" not in str(stay)


def test_client_stay_without_an_extension() -> None:
    assert _client_stay({**STAFF_STAY, "extension": None})["extension"] is None


def _list_client(monkeypatch, rows, stay_of, hidden=False):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.app.dependencies import get_database_pool
    from backend.app.routers import portal_matters
    from backend.app.routers.portal import get_current_client

    app = FastAPI()
    app.include_router(portal_matters.router)
    conn = AsyncMock()
    conn.fetch.return_value = rows
    conn.fetchval.return_value = hidden  # is the extension's practice hidden from the client

    class _Pool:
        def acquire(self):
            ctx = AsyncMock()
            ctx.__aenter__.return_value = conn
            ctx.__aexit__.return_value = False
            return ctx

    monkeypatch.setattr(portal_matters, "stay_of", stay_of)
    app.dependency_overrides[get_current_client] = lambda: dict(RESOLVED_CLIENT)
    app.dependency_overrides[get_database_pool] = lambda: _Pool()
    return TestClient(app).get("/api/portal/matters"), conn


def test_list_matters_reads_the_clock_of_the_completed_ones_only(monkeypatch) -> None:
    stay_of = AsyncMock(return_value=STAFF_STAY)
    rows = [
        _row(id=5, status="completed"),
        _row(id=6, status="in_progress"),
        _row(id=7, status="on_process", **FILED),
        _row(id=8, status="completed"),
        _row(id=9, status="approved"),
    ]

    r, conn = _list_client(monkeypatch, rows, stay_of)

    assert r.status_code == 200
    assert [c.args for c in stay_of.await_args_list] == [(conn, 5), (conn, 8)]
    stays = {m["id"]: m["stay"] for m in r.json()["matters"]}
    assert stays[5] == _client_stay(STAFF_STAY)
    assert stays[8] == _client_stay(STAFF_STAY)
    assert stays[6] is None
    assert stays[7] is None
    assert stays[9] is None


def test_list_matters_keeps_every_other_key_and_the_order(monkeypatch) -> None:
    rows = [_row(id=5, status="completed"), _row(id=6, status="in_progress")]

    r, _ = _list_client(monkeypatch, rows, AsyncMock(return_value=STAFF_STAY))

    got = r.json()["matters"]
    assert [m["id"] for m in got] == [5, 6]
    for m, row in zip(got, rows, strict=True):
        assert {k: v for k, v in m.items() if k != "stay"} == json.loads(
            json.dumps(_shape_matter(row))
        )


def test_list_matters_a_failed_clock_costs_that_matter_its_clock_only(monkeypatch, caplog) -> None:
    async def stay_of(_conn, practice_id):
        if practice_id == 5:
            raise asyncpg.exceptions.UndefinedTableError("zz secret detail")
        return STAFF_STAY

    rows = [_row(id=5, status="completed"), _row(id=8, status="completed")]

    r, _ = _list_client(monkeypatch, rows, stay_of)

    assert r.status_code == 200
    stays = {m["id"]: m["stay"] for m in r.json()["matters"]}
    assert stays[5] is None
    assert stays[8] == _client_stay(STAFF_STAY)
    assert "matter 5 stay read failed" in caplog.text


def test_matter_detail_route_carries_the_clock_of_a_completed_matter(monkeypatch) -> None:
    from backend.app.routers import portal_matters

    stay_of = AsyncMock(return_value=STAFF_STAY)
    monkeypatch.setattr(portal_matters, "stay_of", stay_of)
    conn = AsyncMock()

    r = _detail_client(monkeypatch, status="completed", helper=AsyncMock(), conn=conn)

    assert r.status_code == 200
    stay_of.assert_awaited_once_with(conn, 11)
    matter = r.json()["matter"]
    assert matter["stay"] == _client_stay(STAFF_STAY)
    expected = _shape_matter_detail(_row(id=11, title="Visa", category="visa", status="completed"))
    assert {k: v for k, v in matter.items() if k != "stay"} == json.loads(json.dumps(expected))


def test_matter_detail_route_asks_no_clock_of_an_open_matter(monkeypatch) -> None:
    from backend.app.routers import portal_matters

    stay_of = AsyncMock(side_effect=AssertionError("asked"))
    monkeypatch.setattr(portal_matters, "stay_of", stay_of)

    r = _detail_client(monkeypatch, status="in_progress", helper=AsyncMock())

    assert r.status_code == 200
    assert r.json()["matter"]["stay"] is None
    stay_of.assert_not_awaited()


def test_matter_detail_route_a_failed_clock_leaves_stay_null_and_200(monkeypatch, caplog) -> None:
    from backend.app.routers import portal_matters

    monkeypatch.setattr(
        portal_matters,
        "stay_of",
        AsyncMock(side_effect=asyncpg.exceptions.UndefinedTableError("zz gone")),
    )

    r = _detail_client(monkeypatch, status="completed", helper=AsyncMock())

    assert r.status_code == 200
    assert r.json()["matter"]["stay"] is None
    assert r.json()["matter"]["description"] == "This matter is complete."
    assert "matter 11 stay read failed" in caplog.text


def test_a_cancelled_clock_query_costs_that_matter_its_clock_only_in_the_list(
    monkeypatch, caplog
) -> None:
    async def stay_of(_conn, practice_id):
        if practice_id == 5:
            raise asyncpg.exceptions.QueryCanceledError("zz timeout")
        return STAFF_STAY

    rows = [_row(id=5, status="completed"), _row(id=8, status="completed")]

    r, _ = _list_client(monkeypatch, rows, stay_of)

    assert r.status_code == 200
    stays = {m["id"]: m["stay"] for m in r.json()["matters"]}
    assert stays[5] is None
    assert stays[8] == _client_stay(STAFF_STAY)
    assert "matter 5 stay read failed: QueryCanceledError" in caplog.text


def test_a_cancelled_clock_query_leaves_the_detail_stay_null_and_200(monkeypatch) -> None:
    from backend.app.routers import portal_matters

    monkeypatch.setattr(
        portal_matters,
        "stay_of",
        AsyncMock(side_effect=asyncpg.exceptions.QueryCanceledError("zz timeout")),
    )

    r = _detail_client(monkeypatch, status="completed", helper=AsyncMock())

    assert r.status_code == 200
    assert r.json()["matter"]["stay"] is None


def test_an_interface_error_while_reading_the_clock_makes_the_list_answer_503(monkeypatch) -> None:
    stay_of = AsyncMock(side_effect=asyncpg.InterfaceError("zz connection lost"))

    r, _ = _list_client(monkeypatch, [_row(id=5, status="completed")], stay_of)

    assert r.status_code == 503
    assert r.json()["detail"] == "Matters are temporarily unavailable"


def test_an_interface_error_while_reading_the_clock_makes_the_detail_answer_503(
    monkeypatch,
) -> None:
    from backend.app.routers import portal_matters

    monkeypatch.setattr(
        portal_matters, "stay_of", AsyncMock(side_effect=asyncpg.InterfaceError("zz lost"))
    )

    r = _detail_client(monkeypatch, status="completed", helper=AsyncMock())

    assert r.status_code == 503
    assert r.json()["detail"] == "Matter details are temporarily unavailable"


def test_the_failed_clock_warning_carries_the_matter_id_and_the_class_name_only(
    monkeypatch,
) -> None:
    from unittest.mock import MagicMock

    from backend.app.routers import portal_matters

    warning = MagicMock()
    monkeypatch.setattr(portal_matters.logger, "warning", warning)
    stay_of = AsyncMock(side_effect=asyncpg.exceptions.UndefinedTableError("zz secret detail"))

    r, _ = _list_client(monkeypatch, [_row(id=5, status="completed")], stay_of)

    assert r.status_code == 200
    warning.assert_called_once_with("matter %s stay read failed: %s", 5, "UndefinedTableError")


def _propose(monkeypatch, *, propose=None, client=None, body=None, lookup=False):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.app.dependencies import get_database_pool
    from backend.app.routers import portal_matters
    from backend.app.routers.portal import get_current_client

    app = FastAPI()
    app.include_router(portal_matters.router)
    conn = AsyncMock()
    if isinstance(lookup, Exception):
        conn.fetchval.side_effect = lookup
    else:
        conn.fetchval.return_value = lookup  # is the extension's practice hidden from the client

    class _Pool:
        def acquire(self):
            ctx = AsyncMock()
            ctx.__aenter__.return_value = conn
            ctx.__aexit__.return_value = False
            return ctx

    pool = _Pool()
    propose = propose if propose is not None else AsyncMock(return_value={"stay": STAFF_STAY})
    monkeypatch.setattr(portal_matters, "propose_entry", propose)
    app.dependency_overrides[get_current_client] = client or (lambda: dict(RESOLVED_CLIENT))
    app.dependency_overrides[get_database_pool] = lambda: pool
    r = TestClient(app).post(
        "/api/portal/matters/11/entry-day",
        json={"entry_date": "2026-12-12"} if body is None else body,
    )
    return r, conn, propose, pool


def test_entry_day_route_answers_the_client_shape_and_writes_as_the_client(monkeypatch) -> None:
    from backend.app.routers import portal_matters

    r, conn, propose, pool = _propose(monkeypatch)

    assert r.status_code == 200
    assert r.json() == {"stay": _client_stay(STAFF_STAY)}
    assert "zz_c1_ext" not in r.text
    propose.assert_awaited_once()
    args = propose.await_args.args
    assert args[:4] == (pool, 11, "client:42", date(2026, 12, 12))
    scope = AsyncMock()
    scope.fetchrow.return_value = {"id": 11}
    assert asyncio.run(args[4](scope)) == {"id": 11}
    assert scope.fetchrow.await_args.args == (portal_matters.MATTER_SQL, 11, 42)


@pytest.mark.parametrize(
    ("code", "detail"),
    [
        (404, "Matter not found"),
        (409, "The entry day is already confirmed"),
        (422, "The entry day cannot be earlier than the practice"),
    ],
)
def test_entry_day_route_passes_the_services_refusal_through(monkeypatch, code, detail) -> None:
    from fastapi import HTTPException

    propose = AsyncMock(side_effect=HTTPException(code, detail))
    r, *_ = _propose(monkeypatch, propose=propose)

    assert r.status_code == code
    assert r.json()["detail"] == detail


def test_entry_day_route_never_answers_200_for_a_failed_write(monkeypatch, caplog) -> None:
    from unittest.mock import MagicMock

    from backend.app.routers import portal_matters

    log = MagicMock()
    monkeypatch.setattr(portal_matters, "logger", log)
    propose = AsyncMock(side_effect=asyncpg.exceptions.CheckViolationError("zz secret 2026-12-12"))
    r, *_ = _propose(monkeypatch, propose=propose)

    log.error.assert_called_once_with("entry day proposal failed: %s", "CheckViolationError")
    assert r.status_code == 503
    assert "zz secret" not in r.text
    assert "zz secret" not in caplog.text
    assert "2026-12-12" not in caplog.text


@pytest.mark.parametrize(
    "body",
    [{}, {"entry_date": "soon"}, {"entry_date": "2026-13-45"}, {"entry_date": None}, []],
)
def test_entry_day_route_refuses_a_malformed_body(monkeypatch, body) -> None:
    r, _conn, propose, _pool = _propose(monkeypatch, body=body)

    assert r.status_code == 422
    propose.assert_not_awaited()


def test_entry_day_route_is_refused_under_view_as_before_the_proposal(monkeypatch) -> None:
    import httpx
    from fastapi import FastAPI

    from backend.app.dependencies import get_database_pool
    from backend.app.routers import portal as portal_mod
    from backend.app.routers import portal_matters

    superuser = {"id": "staff-1", "email": "viewer@example.test", "role": "admin"}
    monkeypatch.setattr(portal_mod, "_superuser_emails", lambda: frozenset({superuser["email"]}))
    monkeypatch.setattr(portal_mod, "_log_impersonation", AsyncMock())
    propose = AsyncMock()
    monkeypatch.setattr(portal_matters, "propose_entry", propose)
    conn = AsyncMock()
    conn.fetchrow.return_value = {"id": 42, "email": "c@example.test", "full_name": "Zz Client"}

    class _Pool:
        def acquire(self):
            ctx = AsyncMock()
            ctx.__aenter__.return_value = conn
            ctx.__aexit__.return_value = False
            return ctx

    app = FastAPI()
    app.include_router(portal_matters.router)
    app.dependency_overrides[get_database_pool] = lambda: _Pool()

    async def asgi(scope, receive, send):
        if scope["type"] == "http":
            scope["state"] = {"user": superuser}
        await app(scope, receive, send)

    async def fire():
        transport = httpx.ASGITransport(app=asgi)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            return await http.post(
                "/api/portal/matters/11/entry-day?as_client=42", json={"entry_date": "2026-12-12"}
            )

    r = asyncio.run(fire())

    assert r.status_code == 403
    assert r.json()["detail"] == portal_mod.VIEW_AS_READ_ONLY_DETAIL
    propose.assert_not_awaited()


# ---- the extension line of a practice hidden from the client ------------------------------------


def _without_the_extension():
    return {**_client_stay(STAFF_STAY), "extension": None}


@pytest.mark.parametrize("hidden", [False, None])
def test_list_keeps_the_extension_line_of_a_visible_or_unset_practice(monkeypatch, hidden) -> None:
    # the lookup says `client_visible IS FALSE`: false for true and NULL, NULL for no such row
    r, conn = _list_client(
        monkeypatch, [_row(id=5, status="completed")], AsyncMock(return_value=STAFF_STAY), hidden
    )

    assert r.json()["matters"][0]["stay"] == _client_stay(STAFF_STAY)
    conn.fetchval.assert_awaited_once()
    assert conn.fetchval.await_args.args[1] == 77


def test_list_drops_the_extension_line_of_a_hidden_practice_and_keeps_the_rest(monkeypatch) -> None:
    r, _ = _list_client(
        monkeypatch, [_row(id=5, status="completed")], AsyncMock(return_value=STAFF_STAY), True
    )

    stay = r.json()["matters"][0]["stay"]
    assert stay == _without_the_extension()
    assert stay["entry_date"] == "2026-12-12" and stay["end_of_stay"] == "2027-02-09"


def test_detail_drops_the_extension_line_of_a_hidden_practice(monkeypatch) -> None:
    from backend.app.routers import portal_matters

    monkeypatch.setattr(portal_matters, "stay_of", AsyncMock(return_value=STAFF_STAY))

    r = _detail_client(monkeypatch, status="completed", helper=AsyncMock(), hidden=True)

    assert r.json()["matter"]["stay"] == _without_the_extension()


@pytest.mark.parametrize("extension", [None, {**STAFF_STAY["extension"], "practice_id": None}])
def test_no_extension_practice_means_no_lookup(monkeypatch, extension) -> None:
    stay = {**STAFF_STAY, "extension": extension}
    r, conn = _list_client(
        monkeypatch, [_row(id=5, status="completed")], AsyncMock(return_value=stay), True
    )

    assert r.json()["matters"][0]["stay"] == _client_stay(stay)
    conn.fetchval.assert_not_awaited()


def test_a_failed_lookup_leaves_that_matter_without_a_clock_and_warns(monkeypatch) -> None:
    from unittest.mock import MagicMock

    from backend.app.routers import portal_matters

    warning = MagicMock()
    monkeypatch.setattr(portal_matters.logger, "warning", warning)

    async def stay_of_then_a_failing_lookup(conn, _id):
        conn.fetchval.side_effect = asyncpg.exceptions.UndefinedTableError("zz secret detail")
        return STAFF_STAY

    r, _ = _list_client(
        monkeypatch, [_row(id=5, status="completed")], stay_of_then_a_failing_lookup
    )

    assert r.status_code == 200
    assert r.json()["matters"][0]["stay"] is None
    warning.assert_called_once_with("matter %s stay read failed: %s", 5, "UndefinedTableError")


def test_entry_day_route_drops_the_extension_line_of_a_hidden_practice(monkeypatch) -> None:
    r, _conn, _propose_mock, _pool = _propose(monkeypatch, lookup=True)

    assert r.json() == {"stay": _without_the_extension()}
    assert "Zz C1 Extension" not in r.text


def test_entry_day_route_with_a_failed_lookup_answers_no_stay(monkeypatch) -> None:
    r, *_ = _propose(monkeypatch, lookup=asyncpg.exceptions.UndefinedTableError("zz"))

    assert r.status_code == 200
    assert r.json() == {"stay": None}
