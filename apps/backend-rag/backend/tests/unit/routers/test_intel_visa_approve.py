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
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

ITEM_ID = "visa_20261215_120000_1a2b3c4d"
EVIDENCE = {
    "approved_by": "admin.one@example.test",
    "ingested_at": "2026-12-15T10:00:00+00:00",
    "ingested_collection": "visa_oracle",
}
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
    rig["ingest"].assert_awaited_once()
    assert rig["ingest"].await_args.args == (ITEM_ID, "visa")
    assert rig["ingest"].await_args.kwargs["item"]["content"] == "Contoh body"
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
    data.update({"status": "approved", **EVIDENCE})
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
    assert response.json()["code"] == "ingest_not_confirmed"
    assert "still waiting for approval" in response.json()["detail"]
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


# --- round 2: the REAL ingest, only the Qdrant client and the embedder are replaced -------------


@pytest.fixture
def real(tmp_path: Path):
    """Same rig, but ``ingest_intel_to_qdrant`` is the real function."""
    from backend.app.dependencies import get_current_user
    from backend.app.routers import intel as intel_module
    from backend.app.routers import intel_scraper as scraper_module
    from backend.services.intel.intel_staging_service import IntelStagingService

    staging = IntelStagingService()
    staging.base_staging_dir = tmp_path
    staging.visa_staging_dir = tmp_path / "visa"
    staging.news_staging_dir = tmp_path / "news"
    staging.visa_staging_dir.mkdir()
    staging.news_staging_dir.mkdir()
    live = staging.visa_staging_dir / f"{ITEM_ID}.json"
    live.write_text(
        json.dumps({"title": "Contoh visa update", "content": "Contoh body", "status": "pending"})
    )

    app = FastAPI()
    app.include_router(intel_module.router)
    app.dependency_overrides[get_current_user] = lambda: ADMIN

    embedder = MagicMock()
    embedder.generate_single_embedding = AsyncMock(return_value=[0.1] * 8)
    qdrant = MagicMock()
    qdrant.upsert_documents = AsyncMock(return_value={"success": True, "documents_added": 1})
    qdrant_cls = MagicMock(return_value=qdrant)
    with (
        patch.object(intel_module, "staging_service", staging),
        patch.object(scraper_module, "staging_service", staging),
        patch.object(
            intel_module,
            "settings",
            SimpleNamespace(admin_emails_set=frozenset({"admin.one@example.test"})),
        ),
        patch.object(scraper_module, "get_embedder", return_value=embedder),
        patch.object(scraper_module, "QdrantClient", qdrant_cls),
    ):
        yield {
            "client": TestClient(app),
            "upsert": qdrant.upsert_documents,
            "qdrant_cls": qdrant_cls,
            "staging": staging,
            "live": live,
            "archived": staging.visa_staging_dir / "archived" / "approved" / f"{ITEM_ID}.json",
        }


def test_the_real_ingest_sends_a_valid_point_id_and_keeps_the_item_id_in_the_payload(real) -> None:
    import uuid

    from backend.app.routers.intel_scraper import intel_point_id

    response = real["client"].post(URL)

    assert response.status_code == 200
    real["upsert"].assert_awaited_once()
    kwargs = real["upsert"].await_args.kwargs
    assert kwargs["ids"] == [intel_point_id(ITEM_ID)]
    assert kwargs["ids"][0] != ITEM_ID
    assert str(uuid.UUID(kwargs["ids"][0])) == kwargs["ids"][0]
    assert kwargs["metadatas"][0]["item_id"] == ITEM_ID
    assert real["qdrant_cls"].call_args.kwargs["collection_name"] == "visa_oracle"
    record = json.loads(real["archived"].read_text())
    assert record["approved_by"] == "admin.one@example.test"
    assert record["ingested_collection"] == "visa_oracle"


def test_the_point_id_is_deterministic_and_differs_per_item() -> None:
    from backend.app.routers.intel_scraper import intel_point_id

    assert intel_point_id(ITEM_ID) == intel_point_id(ITEM_ID)
    assert intel_point_id(ITEM_ID) != intel_point_id("visa_20261215_120000_ffffffff")


def test_a_refused_upsert_answers_502_and_leaves_the_item_pending(real) -> None:
    real["upsert"].return_value = {"success": False, "error": "Some batches failed: HTTP 400"}

    response = real["client"].post(URL)

    assert response.status_code == 502
    assert response.json()["code"] == "ingest_not_confirmed"
    assert "still waiting for approval" in response.json()["detail"]
    live = json.loads(real["live"].read_text())
    assert live["status"] == "pending"
    assert "approved_by" not in live
    assert "ingested_at" not in live
    assert not real["archived"].exists()


def test_a_second_approve_after_a_real_ingest_does_not_upsert_again(real) -> None:
    first = real["client"].post(URL)
    second = real["client"].post(URL)

    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json()["already_approved"] is True
    real["upsert"].assert_awaited_once()


def test_a_guarded_phrase_in_the_knowledge_base_text_blocks_the_approve(rig) -> None:
    rig["live"].write_text(
        json.dumps(
            {
                "title": "Contoh visa update",
                "content": "The Second Home Visa is valid for 5-10 years.",
                "status": "pending",
            }
        )
    )

    response = rig["client"].post(URL)

    assert response.status_code == 422
    assert response.json()["detail"]["guard"]
    rig["ingest"].assert_not_awaited()
    assert json.loads(rig["live"].read_text())["status"] == "pending"
    assert not rig["archived"].exists()


def test_a_reject_during_an_approve_is_refused(rig) -> None:
    data = json.loads(rig["live"].read_text())
    data["status"] = "approving"
    rig["live"].write_text(json.dumps(data))

    single = rig["client"].post(f"/api/intel/staging/reject/visa/{ITEM_ID}")
    bulk = rig["client"].post("/api/intel/staging/bulk-reject/visa", json=[ITEM_ID])

    assert single.status_code == 409
    assert bulk.status_code == 200
    assert bulk.json()["failed"] == 1
    assert bulk.json()["success"] == 0
    assert rig["live"].exists()
    rejected = rig["staging"].visa_staging_dir / "archived" / "rejected" / f"{ITEM_ID}.json"
    assert not rejected.exists()


def test_a_reject_of_a_pending_item_still_works(rig) -> None:
    response = rig["client"].post(f"/api/intel/staging/reject/visa/{ITEM_ID}")

    assert response.status_code == 200
    assert not rig["live"].exists()
    assert (rig["staging"].visa_staging_dir / "archived" / "rejected" / f"{ITEM_ID}.json").exists()


def test_two_concurrent_approves_of_a_staged_approved_item_do_not_500(rig) -> None:
    data = json.loads(rig["live"].read_text())
    data.update({"status": "approved", **EVIDENCE})
    rig["live"].write_text(json.dumps(data))
    staging = rig["staging"]
    original = staging.archive_item

    def racing(*args, **kwargs):
        # The winner archives the item; the loser then finds the file gone.
        original(*args, **kwargs)
        return original(*args, **kwargs)

    with patch.object(staging, "archive_item", side_effect=racing):
        response = rig["client"].post(URL)

    assert response.status_code == 200
    assert response.json()["already_approved"] is True
    rig["ingest"].assert_not_awaited()


def test_a_failed_approved_move_answers_409_and_says_so(rig) -> None:
    staging = rig["staging"]
    original = staging.compare_and_set_status

    def cas(intel_type, item_id, **kwargs):
        if kwargs.get("new_status") == "approved":
            return False, {"status": "rejected"}
        return original(intel_type, item_id, **kwargs)

    with patch.object(staging, "compare_and_set_status", side_effect=cas):
        response = rig["client"].post(URL)

    assert response.status_code == 409
    assert response.json()["code"] == "ingested_not_recorded"
    assert "WAS added to the knowledge base" in response.json()["detail"]
    assert "could not be recorded" in response.json()["detail"]
    assert not rig["archived"].exists()


def test_the_legacy_bulk_approve_refuses_visa_items(rig) -> None:
    response = rig["client"].post("/api/intel/staging/bulk-approve/visa", json=[ITEM_ID])

    assert response.status_code == 409
    assert "single approve" in response.json()["detail"]
    assert rig["live"].exists()
    assert not rig["archived"].exists()


def test_publish_answers_500_when_qdrant_refuses_the_write(real) -> None:
    """The publish route's own rule for a False ingest, now reachable with the real ingest."""
    import asyncio

    from fastapi import HTTPException

    from backend.app.routers import intel_scraper as scraper_module

    real["live"].write_text(
        json.dumps({"title": "Contoh visa update", "content": "Contoh body", "status": "pending"})
    )
    real["upsert"].return_value = {"success": False, "error": "HTTP 400"}

    with pytest.raises(HTTPException) as caught:
        asyncio.run(
            scraper_module._publish_staging_item(
                type="visa", item_id=ITEM_ID, body=None, request=None, actor="test"
            )
        )

    assert caught.value.status_code == 500
    assert caught.value.detail == "Failed to ingest article to knowledge base"
    real["upsert"].assert_awaited_once()


# --- round 3: one snapshot, edits refused, honest post-ingest errors, no false "already ingested" ---


def _edit(client, content="Edited body"):
    return client.put(f"/api/intel/staging/visa/{ITEM_ID}", json={"content": content})


def test_an_edit_of_a_pending_item_still_works(rig) -> None:
    response = _edit(rig["client"])

    assert response.status_code == 200
    assert json.loads(rig["live"].read_text())["content"] == "Edited body"


@pytest.mark.parametrize("status", ["approving", "approved"])
def test_an_edit_is_refused_while_the_item_is_approving_or_approved(rig, status) -> None:
    data = json.loads(rig["live"].read_text())
    data["status"] = status
    rig["live"].write_text(json.dumps(data))

    response = _edit(rig["client"])

    assert response.status_code == 409
    assert response.json()["code"] == "item_busy"
    assert json.loads(rig["live"].read_text())["content"] == "Contoh body"


def test_an_edit_during_the_upsert_is_refused_and_the_archive_matches_the_point(real) -> None:
    seen = {}

    async def upsert(**kwargs):
        seen["edit"] = _edit(real["client"], "Edited during the upsert")
        seen["chunks"] = kwargs["chunks"]
        return {"success": True, "documents_added": 1}

    real["upsert"].side_effect = upsert

    response = real["client"].post(URL)

    assert response.status_code == 200
    assert seen["edit"].status_code == 409
    archived = json.loads(real["archived"].read_text())
    assert archived["content"] == "Contoh body"
    assert seen["chunks"] == [f"{archived['title']}\n\n{archived['content']}"]


def test_an_edit_between_the_guard_and_the_ingest_cannot_put_guarded_text_in_the_upsert(
    real,
) -> None:
    from backend.app.routers import intel_scraper as scraper_module

    bad = "The Second Home Visa is valid for 5-10 years."
    original = scraper_module.enforce_staging_guards
    seen = {}

    def guard_then_edit(data, item_id):
        original(data, item_id)
        seen["edit"] = _edit(real["client"], bad)

    with patch.object(scraper_module, "enforce_staging_guards", guard_then_edit):
        response = real["client"].post(URL)

    assert response.status_code == 200
    assert seen["edit"].status_code == 409
    assert bad not in real["upsert"].await_args.kwargs["chunks"][0]
    assert bad not in json.loads(real["archived"].read_text())["content"]


def test_the_ingest_does_not_read_the_file_again(real) -> None:
    reads = {}

    async def upsert(**kwargs):
        reads["at_upsert"] = load.call_count
        return {"success": True, "documents_added": 1}

    real["upsert"].side_effect = upsert
    with patch.object(
        real["staging"], "load_staging_item", wraps=real["staging"].load_staging_item
    ) as load:
        response = real["client"].post(URL)

    assert response.status_code == 200
    # before the upsert: one read to decide the route and one inside the locked move to
    # approving; the ingest itself reads nothing
    assert reads["at_upsert"] == 2


def test_the_guard_judges_the_locked_snapshot_not_the_earlier_read(rig) -> None:
    bad = {
        "title": "T",
        "content": "The Second Home Visa is valid for 5-10 years.",
        "status": "pending",
    }
    clean = {"title": "T", "content": "Contoh body", "status": "pending"}
    rig["live"].write_text(json.dumps(bad))
    original = rig["staging"].load_staging_item
    calls = {"n": 0}

    def load(intel_type, item_id):
        calls["n"] += 1
        # the first read (before the lock) sees the clean text, as if the edit landed after it
        return dict(clean) if calls["n"] == 1 else original(intel_type, item_id)

    with patch.object(rig["staging"], "load_staging_item", side_effect=load):
        response = rig["client"].post(URL)

    assert response.status_code == 422
    rig["ingest"].assert_not_awaited()
    assert json.loads(rig["live"].read_text())["status"] == "pending"


def test_a_guard_hit_on_the_snapshot_puts_the_item_back_to_pending(rig) -> None:
    rig["live"].write_text(
        json.dumps(
            {
                "title": "T",
                "content": "The Second Home Visa is valid for 5-10 years.",
                "status": "pending",
            }
        )
    )

    response = rig["client"].post(URL)

    assert response.status_code == 422
    assert json.loads(rig["live"].read_text())["status"] == "pending"
    rig["ingest"].assert_not_awaited()


def test_an_archive_failure_after_the_ingest_says_the_item_was_added(rig) -> None:
    with patch.object(rig["staging"], "archive_item", side_effect=FileNotFoundError("gone")):
        response = rig["client"].post(URL)

    assert response.status_code == 409
    assert response.json()["code"] == "ingested_not_recorded"
    assert "WAS added to the knowledge base" in response.json()["detail"]
    rig["ingest"].assert_awaited_once()


def _status_on_disk(rig) -> str | None:
    if rig["live"].exists():
        return json.loads(rig["live"].read_text())["status"]
    if rig["archived"].exists():
        return "archived:" + json.loads(rig["archived"].read_text())["status"]
    return None


def _assert_added_but_unfinished(response, rig) -> None:
    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "ingested_not_recorded"
    assert "WAS added to the knowledge base" in body["detail"]
    assert "An operator must check it" in body["detail"]
    rig["ingest"].assert_awaited_once()


def test_an_oserror_saving_approved_answers_the_added_code_and_leaves_approving(
    rig, caplog
) -> None:
    original = rig["staging"].compare_and_set_status

    def cas(intel_type, item_id, **kwargs):
        if kwargs.get("new_status") == "approved":
            raise OSError("disk full")
        return original(intel_type, item_id, **kwargs)

    with (
        caplog.at_level("ERROR"),
        patch.object(rig["staging"], "compare_and_set_status", side_effect=cas),
    ):
        response = rig["client"].post(URL)

    _assert_added_but_unfinished(response, rig)
    assert _status_on_disk(rig) == "approving"
    record = next(r for r in caplog.records if r.levelname == "ERROR")
    assert record.item_id == ITEM_ID
    assert record.step == "record_approved"


def test_a_permissionerror_on_the_archive_move_answers_the_added_code_and_leaves_approved(
    rig, caplog
) -> None:
    with (
        caplog.at_level("ERROR"),
        patch.object(rig["staging"], "archive_item", side_effect=PermissionError("denied")),
    ):
        response = rig["client"].post(URL)

    _assert_added_but_unfinished(response, rig)
    assert _status_on_disk(rig) == "approved"
    record = next(r for r in caplog.records if r.levelname == "ERROR")
    assert record.item_id == ITEM_ID
    assert record.step == "archive_move"


def test_a_generic_exception_after_the_write_answers_the_added_code(rig, caplog) -> None:
    with (
        caplog.at_level("ERROR"),
        patch.object(
            rig["staging"], "update_staging_queue_metrics", side_effect=RuntimeError("boom")
        ),
    ):
        response = rig["client"].post(URL)

    _assert_added_but_unfinished(response, rig)
    assert _status_on_disk(rig) == "archived:approved"
    record = next(r for r in caplog.records if r.levelname == "ERROR")
    assert record.item_id == ITEM_ID
    assert record.step == "after_archive"


def test_a_failed_ingest_answers_502_not_confirmed_and_never_says_nothing_was_added(
    rig, caplog
) -> None:
    rig["ingest"].return_value = False

    with caplog.at_level("ERROR"):
        response = rig["client"].post(URL)

    body = response.json()
    assert response.status_code == 502
    assert body["code"] == "ingest_not_confirmed"
    assert "did not confirm the write" in body["detail"]
    assert "may or may not have been added" in body["detail"]
    assert "Approving it again is safe" in body["detail"]
    assert "Nothing was added" not in body["detail"]
    assert "WAS added" not in body["detail"]
    record = next(r for r in caplog.records if r.getMessage().startswith("Visa approve ingest"))
    assert record.item_id == ITEM_ID
    assert record.step == "ingest"


def _accepted_then(real, effect) -> None:
    """The upsert is accepted by Qdrant (the point is stored), then ``effect`` happens."""
    stored: list[str] = []

    async def upsert(**kwargs):
        stored.extend(kwargs["ids"])
        return effect()

    real["stored"] = stored
    real["upsert"].side_effect = upsert


def test_a_read_timeout_after_the_point_was_stored_is_not_confirmed_and_a_retry_is_idempotent(
    real,
) -> None:
    import httpx

    def timeout():
        raise httpx.ReadTimeout("slow answer")

    _accepted_then(real, timeout)
    first = real["client"].post(URL)

    assert first.status_code == 502
    assert first.json()["code"] == "ingest_not_confirmed"
    assert "Nothing was added" not in first.json()["detail"]
    assert real["stored"]  # the point WAS stored: the answer must not deny it
    live = json.loads(real["live"].read_text())
    assert live["status"] == "pending"
    assert "approved_by" not in live

    real["upsert"].side_effect = None
    real["upsert"].return_value = {"success": True, "documents_added": 1}
    retry = real["client"].post(URL)
    assert retry.status_code == 200
    ids = [c.kwargs["ids"] for c in real["upsert"].await_args_list]
    assert ids[0] == ids[-1]  # same uuid5 point id: the retry overwrites, never duplicates


def test_an_upstream_502_after_acceptance_is_not_confirmed(real) -> None:
    _accepted_then(real, lambda: {"success": False, "error": "HTTP 502 upstream"})

    response = real["client"].post(URL)

    assert response.status_code == 502
    assert response.json()["code"] == "ingest_not_confirmed"
    assert real["stored"]
    assert json.loads(real["live"].read_text())["status"] == "pending"


def test_an_exception_in_a_helper_after_the_write_is_not_confirmed(real) -> None:
    from backend.app.routers import intel_scraper as scraper_module

    with patch.object(scraper_module.logger, "info", side_effect=RuntimeError("log sink down")):
        response = real["client"].post(URL)

    assert response.status_code == 502
    assert response.json()["code"] == "ingest_not_confirmed"
    real["upsert"].assert_awaited_once()
    assert json.loads(real["live"].read_text())["status"] == "pending"


def test_a_failed_compare_and_set_after_the_write_logs_the_step(rig, caplog) -> None:
    original = rig["staging"].compare_and_set_status

    def cas(intel_type, item_id, **kwargs):
        if kwargs.get("new_status") == "approved":
            return False, {"status": "rejected"}
        return original(intel_type, item_id, **kwargs)

    with (
        caplog.at_level("ERROR"),
        patch.object(rig["staging"], "compare_and_set_status", side_effect=cas),
    ):
        response = rig["client"].post(URL)

    assert response.json()["code"] == "ingested_not_recorded"
    record = next(r for r in caplog.records if r.levelname == "ERROR")
    assert record.item_id == ITEM_ID
    assert record.step == "record_approved"


def test_an_archive_file_not_found_after_the_write_logs_the_step(rig, caplog) -> None:
    with (
        caplog.at_level("ERROR"),
        patch.object(rig["staging"], "archive_item", side_effect=FileNotFoundError("gone")),
    ):
        response = rig["client"].post(URL)

    assert response.json()["code"] == "ingested_not_recorded"
    record = next(r for r in caplog.records if r.levelname == "ERROR")
    assert record.item_id == ITEM_ID
    assert record.step == "archive_move"


LEGACY = {
    "title": "Contoh visa update",
    "status": "pending",
    "approved_at": "2026-11-01T00:00:00+00:00",
}


def _legacy(rig, record):
    rig["live"].unlink()
    rig["archived"].parent.mkdir(parents=True)
    rig["archived"].write_text(json.dumps(record))


def test_a_legacy_approved_archive_is_not_reported_as_ingested(rig) -> None:
    _legacy(rig, LEGACY)

    response = rig["client"].post(URL)

    assert response.status_code == 409
    assert response.json()["code"] == "approved_without_ingest"
    assert "never added to the knowledge base" in response.json()["detail"]
    rig["ingest"].assert_not_awaited()


@pytest.mark.parametrize("missing", ["approved_by", "ingested_at", "ingested_collection"])
def test_an_archive_missing_any_piece_of_ingest_evidence_is_refused(rig, missing) -> None:
    _legacy(rig, {**LEGACY, **EVIDENCE, missing: None})

    response = rig["client"].post(URL)

    assert response.status_code == 409
    assert response.json()["code"] == "approved_without_ingest"


def test_an_archive_written_for_another_collection_is_refused(rig) -> None:
    _legacy(rig, {**LEGACY, **EVIDENCE, "ingested_collection": "other"})

    assert rig["client"].post(URL).json()["code"] == "approved_without_ingest"


def test_a_staged_approved_item_without_evidence_is_refused_and_stays_staged(rig) -> None:
    data = json.loads(rig["live"].read_text())
    data["status"] = "approved"
    rig["live"].write_text(json.dumps(data))

    response = rig["client"].post(URL)

    assert response.status_code == 409
    assert response.json()["code"] == "approved_without_ingest"
    assert rig["live"].exists()
    assert not rig["archived"].exists()
