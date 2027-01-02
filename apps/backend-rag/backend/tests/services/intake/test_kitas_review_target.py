"""A confirmed KITAS belongs to the same client on both sides of approval."""

from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import pytest

from backend.services.intake import crm_push, writer

HOLDER_UUID = UUID(int=41)
OTHER_UUID = UUID(int=42)
EXACT = {"state": "exact", "id": 90, "uuid": str(HOLDER_UUID)}
FIELDS = {"name": {"value": "Holder Example"}, "passport_no": {"value": "T12345678"}}


def review_case(selected_uuid):
    prop = {
        "id": 40,
        "queue_id": 41,
        "status": "review_claimed",
        "routing": {"doc_type": "kitas", "client_id": 11, "fields": FIELDS},
        "entity_resolution": {"decision": "LINK_CANDIDATE", "reason": {"kita_holder": EXACT}},
    }
    queue = {
        "source": "drive",
        "source_ref": "fixture",
        "blob_hash": "f" * 64,
        "stage_output": {},
        "pipeline_version": "v2",
    }
    conn = AsyncMock()
    conn.transaction = MagicMock()

    async def read(sql, *args):
        if "FROM document_routing_proposal" in sql:
            return prop
        if "FROM intake_queue" in sql:
            return queue
        if "deleted_at FROM clients" in sql:
            return {"id": args[0], "deleted_at": None}
        return None

    conn.fetchrow.side_effect = read
    conn.fetchval.return_value = selected_uuid
    return prop, queue, conn


@pytest.mark.parametrize(
    ("stamp", "selected_uuid", "edits", "live", "blocked"),
    [
        (EXACT, OTHER_UUID, {}, EXACT, True),
        (EXACT, HOLDER_UUID, {}, EXACT, False),
        (EXACT, HOLDER_UUID, {"passport_no": None}, {"state": "invalid"}, True),
        (EXACT, HOLDER_UUID, {"name": "Other Example"}, {"state": "name_conflict"}, True),
        (EXACT, HOLDER_UUID, {}, {"state": "unavailable"}, True),
        (EXACT, None, {}, EXACT, True),
        ({"state": "not_found"}, OTHER_UUID, {}, EXACT, True),
        ({"state": "not_found"}, HOLDER_UUID, {}, EXACT, False),
        ({"state": "not_found"}, OTHER_UUID, {}, {"state": "not_found"}, False),
    ],
)
async def test_reviewed_target_has_to_agree_before_document_write(
    monkeypatch, stamp, selected_uuid, edits, live, blocked
):
    prop, queue, conn = review_case(selected_uuid)
    prop["entity_resolution"]["reason"]["kita_holder"] = stamp
    lookup = AsyncMock(return_value=live)
    monkeypatch.setattr(crm_push, "lookup_kitas_holder", lookup)
    plan = await writer.plan_commit(
        prop,
        conn,
        committed_by="reviewer",
        override_client_id=12,
        client_explicit=True,
        final_fields=edits,
        locked_queue=queue,
    )
    assert plan.blocked is blocked
    if blocked:
        assert plan.ops == []
        assert any("KITAS" in reason for reason in plan.block_reasons)
    elif live == EXACT:
        assert plan.payload["kita_holder"] == EXACT
        lock_query, locked_client = conn.fetchval.await_args.args
        assert "FOR NO KEY UPDATE" in lock_query and locked_client == plan.client_id
    conn.execute.assert_not_awaited()


def test_approve_conflict_keeps_claim_and_returns_message_without_filing(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.app.dependencies import get_current_user, get_database_pool
    from backend.app.routers import intake_review

    prop, _, conn = review_case(OTHER_UUID)
    pool = MagicMock()
    pool.acquire.return_value.__aenter__.return_value = conn
    app = FastAPI()
    app.include_router(intake_review.router)
    app.dependency_overrides[get_database_pool] = lambda: pool
    app.dependency_overrides[get_current_user] = lambda: {"email": "reviewer@example.invalid"}
    monkeypatch.setattr(intake_review, "_require_active_claim", AsyncMock())
    monkeypatch.setattr(writer, "writer_enabled", lambda: True)
    audit = AsyncMock(return_value=3)
    monkeypatch.setattr(writer, "_write_audit", audit)
    monkeypatch.setattr(crm_push, "lookup_kitas_holder", AsyncMock(return_value=EXACT))
    deliver = AsyncMock()
    monkeypatch.setattr(intake_review, "_deliver_committed_to_crm", deliver)
    result = TestClient(app).post("/api/intake/review/40/approve", json={"client_id": 12})
    assert result.status_code == 409
    assert result.json()["code"] == "kitas_holder_conflict"
    assert "KITAS" in result.json()["detail"]
    assert prop["status"] == "review_claimed" and audit.await_args.kwargs["outcome"] == "blocked"
    conn.execute.assert_not_awaited()
    deliver.assert_not_awaited()


@pytest.mark.parametrize("doc_type", ["itk", "itap"])
@pytest.mark.parametrize(("selected_uuid", "blocked"), [(OTHER_UUID, True), (HOLDER_UUID, False)])
async def test_every_stay_permit_is_filed_on_its_holder(
    monkeypatch, doc_type, selected_uuid, blocked
):
    prop, queue, conn = review_case(selected_uuid)
    prop["routing"]["doc_type"] = doc_type
    prop["entity_resolution"]["reason"] = {}
    monkeypatch.setattr(crm_push, "lookup_kitas_holder", AsyncMock(return_value=EXACT))
    plan = await writer.plan_commit(
        prop,
        conn,
        committed_by="reviewer",
        override_client_id=12,
        client_explicit=True,
        locked_queue=queue,
    )
    assert plan.blocked is blocked
    assert plan.payload.get("kita_holder") == (None if blocked else EXACT)


async def test_clearing_fields_cannot_hide_a_newly_confirmed_holder(monkeypatch):
    prop, queue, conn = review_case(OTHER_UUID)
    prop["entity_resolution"]["reason"] = {}
    lookup = AsyncMock(return_value=EXACT)
    monkeypatch.setattr(crm_push, "lookup_kitas_holder", lookup)
    plan = await writer.plan_commit(
        prop,
        conn,
        committed_by="reviewer",
        override_client_id=12,
        client_explicit=True,
        final_fields={"name": None, "passport_no": None},
        locked_queue=queue,
    )
    assert plan.blocked and not plan.ops
    lookup.assert_awaited_once_with("Holder Example", "T12345678")


def test_inline_portal_validity_uses_end_of_issued_period():
    from backend.services.intake.kitas_holder import permit_expiry

    assert permit_expiry("Valid From Valid Until 01/01/2027 12/03/2028") == "12/03/2028"
    assert permit_expiry("Valid From Valid Until 01/01/2027") is None
