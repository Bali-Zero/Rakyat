"""Visa Oracle approve: one admin approver ingests the item and the approver is recorded.

Owner decision 2026-12-15 (Q2): the "Approve" button on the Visa Oracle screen ingests
the staged item into the knowledge base directly, with one admin approver, and records
who approved. Telegram stays retired.

These tests use a real ``IntelStagingService`` on a temp directory (the item file, its
status transitions and the archive move are real); only the Qdrant ingest is replaced.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

ITEM_ID = "visa_20261215_120000_1a2b3c4d"
ADMIN = {"email": "Admin.One@example.test", "user_id": "admin-1", "role": "admin"}
NON_ADMIN = {"email": "staff@example.test", "user_id": "staff-1", "role": "consultant"}
URL = f"/api/intel/staging/approve/visa/{ITEM_ID}"


@pytest.fixture
def rig(tmp_path: Path):
    from backend.app.dependencies import get_current_user
    from backend.app.routers import intel as intel_module
    from backend.services.intel.intel_staging_service import IntelStagingService

    staging = IntelStagingService()
    staging.base_staging_dir = tmp_path
    staging.visa_staging_dir = tmp_path / "visa"
    staging.news_staging_dir = tmp_path / "news"
    staging.visa_staging_dir.mkdir()
    staging.news_staging_dir.mkdir()
    item = {"title": "Contoh visa update", "content": "Contoh body", "status": "pending"}
    (staging.visa_staging_dir / f"{ITEM_ID}.json").write_text(json.dumps(item))

    state = {"user": ADMIN}
    app = FastAPI()
    app.include_router(intel_module.router)
    app.dependency_overrides[get_current_user] = lambda: state["user"]

    ingest = AsyncMock(return_value=True)
    with (
        patch.object(intel_module, "staging_service", staging),
        patch.object(
            intel_module,
            "settings",
            SimpleNamespace(
                admin_emails_set=frozenset({"admin.one@example.test", "second.admin@example.test"})
            ),
        ),
        patch("backend.app.routers.intel_scraper.ingest_intel_to_qdrant", ingest),
    ):
        yield {
            "client": TestClient(app),
            "ingest": ingest,
            "staging": staging,
            "state": state,
            "live": staging.visa_staging_dir / f"{ITEM_ID}.json",
            "archived": staging.visa_staging_dir / "archived" / "approved" / f"{ITEM_ID}.json",
        }


def test_admin_approve_ingests_once_and_records_the_approver(rig) -> None:
    response = rig["client"].post(URL)

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["already_approved"] is False
    assert body["approved_by"] == "admin.one@example.test"
    rig["ingest"].assert_awaited_once_with(ITEM_ID, "visa")
    assert not rig["live"].exists()
    record = json.loads(rig["archived"].read_text())
    assert record["status"] == "approved"
    assert record["approved_by"] == "admin.one@example.test"
    assert record["approved_by_id"] == "admin-1"
    assert record["approved_at"] == body["approved_at"]
    assert record["ingested_at"]
    assert record["ingested_collection"] == "visa_oracle"


def test_a_second_approve_does_not_ingest_again(rig) -> None:
    first = rig["client"].post(URL)
    rig["state"]["user"] = {**ADMIN, "email": "second.admin@example.test"}
    second = rig["client"].post(URL)

    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json()["already_approved"] is True
    assert second.json()["approved_by"] == "admin.one@example.test"
    rig["ingest"].assert_awaited_once()
    assert json.loads(rig["archived"].read_text())["approved_by"] == "admin.one@example.test"


def test_an_item_left_approved_in_staging_is_archived_without_a_new_ingest(rig) -> None:
    data = json.loads(rig["live"].read_text())
    data.update({"status": "approved", "approved_by": "admin.one@example.test"})
    rig["live"].write_text(json.dumps(data))

    response = rig["client"].post(URL)

    assert response.status_code == 200
    assert response.json()["already_approved"] is True
    rig["ingest"].assert_not_awaited()
    assert rig["archived"].exists()


def test_a_non_admin_gets_403_and_nothing_is_ingested(rig) -> None:
    rig["state"]["user"] = NON_ADMIN

    response = rig["client"].post(URL)

    assert response.status_code == 403
    rig["ingest"].assert_not_awaited()
    assert json.loads(rig["live"].read_text())["status"] == "pending"
    assert not rig["archived"].exists()


def test_a_failed_ingest_leaves_the_item_unapproved_with_a_clear_error(rig) -> None:
    rig["ingest"].return_value = False

    response = rig["client"].post(URL)

    assert response.status_code == 502
    assert "still unapproved" in response.json()["detail"]
    live = json.loads(rig["live"].read_text())
    assert live["status"] == "pending"
    assert "approved_by" not in live
    assert "ingested_at" not in live
    assert not rig["archived"].exists()


def test_a_raising_ingest_is_treated_as_a_failure_and_the_item_can_be_retried(rig) -> None:
    rig["ingest"].side_effect = [RuntimeError("qdrant down"), True]

    failed = rig["client"].post(URL)
    retried = rig["client"].post(URL)

    assert failed.status_code == 502
    assert json.loads(rig["archived"].read_text())["approved_by"] == "admin.one@example.test"
    assert retried.status_code == 200
    assert retried.json()["already_approved"] is False


def test_an_item_that_is_not_pending_is_refused(rig) -> None:
    data = json.loads(rig["live"].read_text())
    data["status"] = "approving"
    rig["live"].write_text(json.dumps(data))

    response = rig["client"].post(URL)

    assert response.status_code == 409
    rig["ingest"].assert_not_awaited()


def test_an_unknown_item_is_404(rig) -> None:
    response = rig["client"].post("/api/intel/staging/approve/visa/visa_20261215_120000_ffffffff")

    assert response.status_code == 404
    rig["ingest"].assert_not_awaited()
