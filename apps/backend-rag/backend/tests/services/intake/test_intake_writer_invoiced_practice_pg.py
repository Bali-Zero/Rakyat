"""An invoiced practice keeps its ``practices.documents`` object through intake commit and rollback.

``practices.documents`` starts as a JSON array; when an invoice is issued,
``services/invoicing/invoice_service.py`` replaces it with ``{"invoice": ...}``.
The intake writer's append and rollback-detach paths used to pass that object
through ``_load_json_list`` (which returns ``[]``) and store a list over the
invoice. These tests run the real ``plan_commit`` / ``execute_commit`` /
``rollback_commit`` path on a per-test schema whose ``practices.documents`` is
``JSONB`` (the production type), on both the app's codec pool
(``init_asyncpg_connection``) and a codec-less pool, and compare the stored jsonb
before and after. Synthetic rows only.
"""

from __future__ import annotations

import json
import os
from collections.abc import AsyncIterator
from unittest.mock import AsyncMock
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

from backend.core.pg_json_codec import init_asyncpg_connection
from backend.services.intake import writer as intake_writer

pytestmark = pytest.mark.asyncio

ADMIN = {"email": "synthetic.admin@example.invalid", "role": "admin"}
PIPELINE = "test-5b-invoice"

_SCHEMA_SQL = """
CREATE TABLE clients (
    id BIGSERIAL PRIMARY KEY,
    full_name VARCHAR NOT NULL,
    assigned_to VARCHAR,
    deleted_at TIMESTAMPTZ,
    npwp VARCHAR,
    passport_number VARCHAR,
    kitas_number VARCHAR,
    nib VARCHAR,
    custom_fields JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ DEFAULT now(),
    updated_at TIMESTAMPTZ DEFAULT now()
);
CREATE TABLE client_family_members (
    id SERIAL PRIMARY KEY,
    client_id INTEGER NOT NULL,
    full_name VARCHAR NOT NULL
);
CREATE TABLE practices (
    id BIGSERIAL PRIMARY KEY,
    uuid UUID NOT NULL DEFAULT gen_random_uuid(),
    client_id BIGINT NOT NULL,
    practice_type_code VARCHAR,
    title VARCHAR,
    status VARCHAR DEFAULT 'in_progress',
    documents JSONB DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ DEFAULT now(),
    updated_at TIMESTAMPTZ DEFAULT now()
);
CREATE TABLE document_instances (
    id BIGSERIAL PRIMARY KEY,
    blob_hash CHAR(64) NOT NULL,
    pipeline_version VARCHAR(32) NOT NULL,
    blob_path TEXT NOT NULL,
    first_source VARCHAR(8) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (blob_hash, pipeline_version)
);
CREATE TABLE intake_queue (
    id BIGSERIAL PRIMARY KEY,
    instance_id BIGINT NOT NULL REFERENCES document_instances(id),
    source VARCHAR(8) NOT NULL,
    source_ref TEXT NOT NULL,
    blob_path TEXT NOT NULL,
    blob_hash CHAR(64) NOT NULL,
    pipeline_version VARCHAR(32) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'review_pending',
    stage_output JSONB NOT NULL DEFAULT '{}'::jsonb,
    intake_key TEXT NOT NULL UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE document_routing_proposal (
    id BIGSERIAL PRIMARY KEY,
    queue_id BIGINT NOT NULL REFERENCES intake_queue(id) ON DELETE CASCADE,
    doc_index INT NOT NULL DEFAULT 0,
    pipeline_version VARCHAR(32) NOT NULL,
    routing_key TEXT NOT NULL UNIQUE,
    entity_resolution JSONB NOT NULL,
    routing JSONB NOT NULL,
    commit_gate JSONB NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'review_claimed',
    lease_owner TEXT,
    lease_expires_at TIMESTAMPTZ,
    claim_token UUID,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE documents (
    id BIGSERIAL PRIMARY KEY,
    client_id BIGINT REFERENCES clients(id) ON DELETE CASCADE,
    document_type VARCHAR(100),
    document_category VARCHAR(50),
    file_name VARCHAR(255),
    file_id VARCHAR(255),
    file_url TEXT,
    google_drive_file_url TEXT,
    notes TEXT,
    family_member_id BIGINT,
    practice_id BIGINT,
    status VARCHAR(50) DEFAULT 'received',
    storage_type VARCHAR(50),
    ocr_status VARCHAR(20),
    intake_idempotency_key TEXT,
    intake_proposal_id BIGINT,
    client_visible BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMPTZ DEFAULT now(),
    updated_at TIMESTAMPTZ DEFAULT now()
);
CREATE UNIQUE INDEX uq_documents_intake_key
    ON documents (client_id, intake_idempotency_key)
    WHERE intake_idempotency_key IS NOT NULL;
CREATE TABLE intake_corrections (
    id BIGSERIAL PRIMARY KEY,
    queue_id BIGINT NOT NULL REFERENCES intake_queue(id) ON DELETE CASCADE,
    blob_hash CHAR(64) NOT NULL,
    doc_type TEXT NOT NULL,
    field_name TEXT NOT NULL,
    source VARCHAR(8) NOT NULL,
    ai_value TEXT,
    human_value TEXT,
    ai_confidence REAL,
    outcome TEXT NOT NULL,
    model_id TEXT,
    model_version TEXT,
    stage TEXT,
    rule_passed BOOLEAN,
    verified_by TEXT NOT NULL,
    verified_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE intake_commit_audit (
    id BIGSERIAL PRIMARY KEY,
    proposal_id BIGINT NOT NULL REFERENCES document_routing_proposal(id) ON DELETE CASCADE,
    queue_id BIGINT REFERENCES intake_queue(id) ON DELETE SET NULL,
    client_id BIGINT,
    doc_id BIGINT,
    practice_id BIGINT,
    decision VARCHAR(20),
    committed_by TEXT NOT NULL,
    dry_run BOOLEAN NOT NULL DEFAULT true,
    outcome VARCHAR(16) NOT NULL,
    idempotency_key TEXT,
    plan JSONB NOT NULL DEFAULT '{}'::jsonb,
    error TEXT,
    committed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT chk_ica_outcome CHECK (outcome IN ('committed','dry_run','blocked','failed','rolled_back')),
    CONSTRAINT chk_ica_decision CHECK (decision IS NULL OR decision IN ('AUTO_ATTACH','LINK_CANDIDATE','AMBIGUOUS','NO_MATCH'))
);
"""

_INVOICE_OBJECT = {
    "invoice": {
        "invoice_number": "INV-SYNTH-0001",
        "invoice_drive_id": "drive-synthetic-invoice-0001",
        "invoice_drive_link": "https://drive.invalid/file/d/drive-synthetic-invoice-0001/view",
        "invoice_generated_at": "2026-12-01T09:30:00+08:00",
        "source": "local_pdf",
        "email_sent": False,
        "accounting_notified": False,
        "issuer_entity_key": "synthetic_entity",
        "issuer_routed_at": "2026-12-01T09:30:01+08:00",
    }
}


@pytest_asyncio.fixture(params=["codec", "no-codec"])
async def pool(request: pytest.FixtureRequest) -> AsyncIterator[asyncpg.Pool]:
    """Per-test schema on the local test DB or the disposable cluster (pgrun.sh)."""
    dsn = os.environ.get("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    local_test_db = (
        bool(dsn) and url.hostname in {"localhost", "127.0.0.1", "::1"} and "test" in url.path
    )
    expected_system = os.environ.get("NUZ_UNIVERSAL_PG_SYSTEM_ID")
    disposable = bool(expected_system) and "universal_db_test" in url.path
    if not (local_test_db or disposable):
        pytest.skip("Requires a local test database or the mandate-owned disposable PostgreSQL")
    schema = "intake_invoice_shape_" + uuid4().hex
    admin = await asyncpg.connect(dsn)
    db = None
    try:
        if disposable:
            identity = await admin.fetchrow(
                "SELECT current_database() AS db, system_identifier::text AS system_id "
                "FROM pg_control_system()"
            )
            if dict(identity) != {"db": "universal_db_test", "system_id": expected_system}:
                pytest.fail("Refusing a database outside this disposable test cluster")
        await admin.execute(f'CREATE SCHEMA "{schema}"')
        db = await asyncpg.create_pool(
            dsn,
            min_size=1,
            max_size=4,
            server_settings={"search_path": schema},
            init=init_asyncpg_connection if request.param == "codec" else None,
        )
        await db.execute(_SCHEMA_SQL)
        yield db
    finally:
        if db is not None:
            await db.close()
        await admin.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await admin.close()


@pytest_asyncio.fixture
async def seed(pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch) -> dict:
    """One synthetic client, an invoiced practice and an array practice, each with a proposal."""
    monkeypatch.setenv("INTAKE_WRITER_ENABLED", "1")
    tag = f"5binv-{uuid4().hex[:8]}"
    bh = uuid4().hex + uuid4().hex
    npwp = "01.234.567.8-901.000"

    async with pool.acquire() as conn:
        cid = await conn.fetchval(
            "INSERT INTO clients (full_name, assigned_to) VALUES ($1, $2) RETURNING id",
            f"{tag}-client",
            ADMIN["email"],
        )
        invoiced_practice = await conn.fetchval(
            """INSERT INTO practices (client_id, practice_type_code, title, status, documents)
               VALUES ($1, 'kitas_application', $2, 'in_progress', $3::text::jsonb)
               RETURNING id""",
            cid,
            f"{tag}-invoiced",
            json.dumps(_INVOICE_OBJECT),
        )
        array_practice = await conn.fetchval(
            """INSERT INTO practices (client_id, practice_type_code, title, status, documents)
               VALUES ($1, 'kitas_application', $2, 'in_progress', '[]'::jsonb)
               RETURNING id""",
            cid,
            f"{tag}-array",
        )
        inst = await conn.fetchval(
            """INSERT INTO document_instances (blob_hash, pipeline_version, blob_path, first_source)
               VALUES ($1, $2, $3, 'drive') RETURNING id""",
            bh,
            PIPELINE,
            f"/tmp/{tag}.pdf",
        )

        async def mk_proposal(practice_id: int, source_ref: str) -> tuple[int, str]:
            ikey = f"drive|{source_ref}|{bh}|{PIPELINE}|{uuid4().hex[:6]}"
            qid = await conn.fetchval(
                """INSERT INTO intake_queue
                   (instance_id, source, source_ref, blob_path, blob_hash, pipeline_version,
                    status, stage_output, intake_key)
                   VALUES ($1, 'drive', $2, $3, $4, $5, 'review_pending', $6::text::jsonb, $7)
                   RETURNING id""",
                inst,
                source_ref,
                f"/tmp/{tag}.pdf",
                bh,
                PIPELINE,
                json.dumps(
                    {
                        "doc_type": "npwp",
                        "file_id": f"drive-{source_ref}",
                        "file_name": f"{source_ref}.pdf",
                    }
                ),
                ikey,
            )
            routing = {
                "client_id": cid,
                "company_id": None,
                "practice_id": practice_id,
                "doc_type": "npwp",
                "fields": {"npwp_number": {"value": npwp, "confidence": 0.99}},
            }
            entity = {
                "decision": "LINK_CANDIDATE",
                "candidates": [{"table": "clients", "id": cid, "method": "npwp", "score": 0.99}],
            }
            pid = await conn.fetchval(
                """INSERT INTO document_routing_proposal
                   (queue_id, doc_index, pipeline_version, routing_key,
                    entity_resolution, routing, commit_gate, status,
                    lease_owner, lease_expires_at, claim_token)
                   VALUES ($1, 0, $2, $3, $4::text::jsonb, $5::text::jsonb, $6::text::jsonb,
                           'review_claimed', $7, now() + interval '15 min', $8)
                   RETURNING id""",
                qid,
                PIPELINE,
                f"{tag}-{source_ref}",
                json.dumps(entity),
                json.dumps(routing),
                json.dumps({"requires_human": True, "decision": "LINK_CANDIDATE"}),
                ADMIN["email"],
                uuid4(),
            )
            idem = intake_writer.compute_idempotency_key("drive", source_ref, bh, 0, PIPELINE)
            return pid, idem

        inv_pid, inv_idem = await mk_proposal(invoiced_practice, "refInvoiced")
        arr_pid, arr_idem = await mk_proposal(array_practice, "refArray")

    return {
        "cid": cid,
        "invoiced_practice": invoiced_practice,
        "array_practice": array_practice,
        "inv_pid": inv_pid,
        "inv_idem": inv_idem,
        "arr_pid": arr_pid,
        "arr_idem": arr_idem,
        "npwp": npwp,
    }


async def _practice_documents_row(pool: asyncpg.Pool, practice_id: int) -> asyncpg.Record:
    async with pool.acquire() as conn:
        return await conn.fetchrow(
            "SELECT documents, documents::text AS raw_text, updated_at "
            "FROM practices WHERE id = $1",
            practice_id,
        )


def _decoded(value) -> object:  # noqa: ANN001
    return json.loads(value) if isinstance(value, str) else value


async def _commit(pool: asyncpg.Pool, proposal_id: int) -> intake_writer.CommitResult:
    async with pool.acquire() as conn:
        async with conn.transaction():
            prop = await conn.fetchrow(
                "SELECT * FROM document_routing_proposal WHERE id = $1", proposal_id
            )
            plan = await intake_writer.plan_commit(prop, conn, committed_by=ADMIN["email"])
            assert plan.blocked is False, plan.block_reasons
            return await intake_writer.execute_commit(plan, conn, dry_run=False)


async def test_append_on_invoice_object_preserves_documents_and_commits(pool, seed):
    before = await _practice_documents_row(pool, seed["invoiced_practice"])
    assert _decoded(before["documents"]) == _INVOICE_OBJECT

    result = await _commit(pool, seed["inv_pid"])

    assert result.outcome == "committed"
    assert result.doc_id is not None
    after = await _practice_documents_row(pool, seed["invoiced_practice"])
    assert after["raw_text"] == before["raw_text"], "stored jsonb must stay byte-identical"
    assert after["updated_at"] == before["updated_at"], "practice row must not be rewritten"

    async with pool.acquire() as conn:
        doc = await conn.fetchrow("SELECT * FROM documents WHERE id = $1", result.doc_id)
        audit = await conn.fetchrow(
            "SELECT outcome, practice_id, doc_id FROM intake_commit_audit "
            "WHERE proposal_id = $1 AND outcome = 'committed'",
            seed["inv_pid"],
        )
        status = await conn.fetchval(
            "SELECT status FROM document_routing_proposal WHERE id = $1", seed["inv_pid"]
        )
    assert doc["practice_id"] == seed["invoiced_practice"]
    assert doc["intake_proposal_id"] == seed["inv_pid"]
    assert audit["practice_id"] == seed["invoiced_practice"]
    assert audit["doc_id"] == result.doc_id
    assert status == "routed"


async def test_append_on_array_appends_entry_and_is_idempotent(pool, seed):
    before = await _practice_documents_row(pool, seed["array_practice"])
    assert _decoded(before["documents"]) == []

    first = await _commit(pool, seed["arr_pid"])
    assert first.outcome == "committed"
    after_first = await _practice_documents_row(pool, seed["array_practice"])
    members = _decoded(after_first["documents"])
    assert members == [
        {
            "name": "npwp",
            "drive_file_id": "drive-refArray",
            "uploaded_by": ADMIN["email"],
            "status": "received",
            "doc_id": first.doc_id,
        }
    ]

    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE document_routing_proposal SET status = 'review_claimed' WHERE id = $1",
            seed["arr_pid"],
        )
    second = await _commit(pool, seed["arr_pid"])
    assert second.outcome == "committed"
    assert second.doc_id == first.doc_id
    after_second = await _practice_documents_row(pool, seed["array_practice"])
    assert _decoded(after_second["documents"]) == members, "re-commit must not duplicate the entry"


async def test_rollback_on_invoice_object_preserves_documents(pool, seed):
    committed = await _commit(pool, seed["inv_pid"])
    assert committed.outcome == "committed"
    before = await _practice_documents_row(pool, seed["invoiced_practice"])
    assert _decoded(before["documents"]) == _INVOICE_OBJECT

    async with pool.acquire() as conn:
        async with conn.transaction():
            rolled = await intake_writer.rollback_commit(
                conn,
                client_id=seed["cid"],
                idempotency_key=seed["inv_idem"],
                committed_by=ADMIN["email"],
            )

    assert rolled.outcome == "rolled_back"
    assert rolled.doc_id == committed.doc_id
    after = await _practice_documents_row(pool, seed["invoiced_practice"])
    assert after["raw_text"] == before["raw_text"], "rollback must not replace the invoice object"
    assert after["updated_at"] == before["updated_at"]

    async with pool.acquire() as conn:
        assert (
            await conn.fetchval("SELECT count(*) FROM documents WHERE id = $1", committed.doc_id)
            == 0
        )
        status = await conn.fetchval(
            "SELECT status FROM document_routing_proposal WHERE id = $1", seed["inv_pid"]
        )
        audit = await conn.fetchrow(
            "SELECT outcome, practice_id, doc_id FROM intake_commit_audit "
            "WHERE proposal_id = $1 AND outcome = 'rolled_back'",
            seed["inv_pid"],
        )
    assert status == "review_claimed"
    assert audit["practice_id"] == seed["invoiced_practice"]
    assert audit["doc_id"] == committed.doc_id


async def test_rollback_on_array_removes_only_its_entry(pool, seed):
    existing = {
        "name": "passport",
        "drive_file_id": "drive-synthetic-existing",
        "uploaded_by": "synthetic.staff@example.invalid",
        "status": "received",
        "doc_id": 999999,
    }
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE practices SET documents = $1::text::jsonb WHERE id = $2",
            json.dumps([existing]),
            seed["array_practice"],
        )

    committed = await _commit(pool, seed["arr_pid"])
    assert committed.outcome == "committed"
    before = await _practice_documents_row(pool, seed["array_practice"])
    assert len(_decoded(before["documents"])) == 2

    async with pool.acquire() as conn:
        async with conn.transaction():
            rolled = await intake_writer.rollback_commit(
                conn,
                client_id=seed["cid"],
                idempotency_key=seed["arr_idem"],
                committed_by=ADMIN["email"],
            )

    assert rolled.outcome == "rolled_back"
    assert rolled.doc_id == committed.doc_id
    after = await _practice_documents_row(pool, seed["array_practice"])
    assert _decoded(after["documents"]) == [existing]


async def _insert_existing_document(
    pool: asyncpg.Pool, seed: dict, *, practice_id: int | None
) -> int:
    async with pool.acquire() as conn:
        return await conn.fetchval(
            """INSERT INTO documents (
                   client_id, document_type, document_category, file_name, file_id,
                   practice_id, status, storage_type, ocr_status,
                   intake_idempotency_key, intake_proposal_id
               ) VALUES ($1, 'npwp', 'tax', 'refInvoiced.pdf', 'drive-refInvoiced',
                         $2, 'received', 'google_drive', 'completed', $3, $4)
               RETURNING id""",
            seed["cid"],
            practice_id,
            seed["inv_idem"],
            seed["inv_pid"],
        )


async def test_commit_on_invoice_object_invalidates_crm_stats_and_preserves_documents(
    pool, seed, monkeypatch
):
    invalidate = AsyncMock(return_value=0)
    monkeypatch.setattr(intake_writer, "invalidate_crm_stats", invalidate)
    before = await _practice_documents_row(pool, seed["invoiced_practice"])

    result = await _commit(pool, seed["inv_pid"])

    assert result.outcome == "committed"
    invalidate.assert_awaited_once_with()
    after = await _practice_documents_row(pool, seed["invoiced_practice"])
    assert after["raw_text"] == before["raw_text"], "stored jsonb must stay byte-identical"
    assert after["updated_at"] == before["updated_at"]


async def test_commit_on_invoice_object_backfills_null_document_practice_id(pool, seed):
    existing_doc_id = await _insert_existing_document(pool, seed, practice_id=None)
    before = await _practice_documents_row(pool, seed["invoiced_practice"])

    result = await _commit(pool, seed["inv_pid"])

    assert result.outcome == "committed"
    assert result.doc_id == existing_doc_id
    after = await _practice_documents_row(pool, seed["invoiced_practice"])
    assert after["raw_text"] == before["raw_text"]
    assert after["updated_at"] == before["updated_at"]

    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT id, practice_id FROM documents "
            "WHERE client_id = $1 AND intake_idempotency_key = $2",
            seed["cid"],
            seed["inv_idem"],
        )
    assert [dict(r) for r in rows] == [
        {"id": existing_doc_id, "practice_id": seed["invoiced_practice"]}
    ]


async def test_commit_on_invoice_object_rejects_document_linked_to_another_practice(pool, seed):
    other_practice = seed["array_practice"]
    existing_doc_id = await _insert_existing_document(pool, seed, practice_id=other_practice)

    async with pool.acquire() as conn:
        doc_before = await conn.fetchrow("SELECT * FROM documents WHERE id = $1", existing_doc_id)
        prop_before = await conn.fetchrow(
            "SELECT * FROM document_routing_proposal WHERE id = $1", seed["inv_pid"]
        )
    inv_before = await _practice_documents_row(pool, seed["invoiced_practice"])
    other_before = await _practice_documents_row(pool, other_practice)

    with pytest.raises(RuntimeError, match="mid-TX"):
        await _commit(pool, seed["inv_pid"])

    async with pool.acquire() as conn:
        doc_after = await conn.fetchrow("SELECT * FROM documents WHERE id = $1", existing_doc_id)
        prop_after = await conn.fetchrow(
            "SELECT * FROM document_routing_proposal WHERE id = $1", seed["inv_pid"]
        )
        committed_audits = await conn.fetchval(
            "SELECT count(*) FROM intake_commit_audit "
            "WHERE proposal_id = $1 AND outcome = 'committed'",
            seed["inv_pid"],
        )
        doc_count = await conn.fetchval(
            "SELECT count(*) FROM documents WHERE client_id = $1 AND intake_idempotency_key = $2",
            seed["cid"],
            seed["inv_idem"],
        )
    inv_after = await _practice_documents_row(pool, seed["invoiced_practice"])
    other_after = await _practice_documents_row(pool, other_practice)

    assert dict(doc_after) == dict(doc_before), (
        "rollback must undo even the UPSERT's updated_at touch"
    )
    assert inv_after["raw_text"] == inv_before["raw_text"]
    assert inv_after["updated_at"] == inv_before["updated_at"]
    assert other_after["raw_text"] == other_before["raw_text"]
    assert other_after["updated_at"] == other_before["updated_at"]
    assert dict(prop_after) == dict(prop_before)
    assert committed_audits == 0
    assert doc_count == 1


async def test_recommit_on_invoice_object_keeps_single_linked_document_and_object(pool, seed):
    first = await _commit(pool, seed["inv_pid"])
    assert first.outcome == "committed"
    before = await _practice_documents_row(pool, seed["invoiced_practice"])

    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE document_routing_proposal SET status = 'review_claimed' WHERE id = $1",
            seed["inv_pid"],
        )
    second = await _commit(pool, seed["inv_pid"])

    assert second.outcome == "committed"
    assert second.doc_id == first.doc_id
    after = await _practice_documents_row(pool, seed["invoiced_practice"])
    assert after["raw_text"] == before["raw_text"]
    assert after["updated_at"] == before["updated_at"]

    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT id, practice_id FROM documents "
            "WHERE client_id = $1 AND intake_idempotency_key = $2",
            seed["cid"],
            seed["inv_idem"],
        )
    assert [dict(r) for r in rows] == [
        {"id": first.doc_id, "practice_id": seed["invoiced_practice"]}
    ]


async def test_rollback_after_list_commit_turned_invoice_object_preserves_object(pool, seed):
    committed = await _commit(pool, seed["arr_pid"])
    assert committed.outcome == "committed"
    linked = await _practice_documents_row(pool, seed["array_practice"])
    assert [d["doc_id"] for d in _decoded(linked["documents"])] == [committed.doc_id]

    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE practices SET documents = $1::text::jsonb, updated_at = NOW() WHERE id = $2",
            json.dumps(_INVOICE_OBJECT),
            seed["array_practice"],
        )
    before = await _practice_documents_row(pool, seed["array_practice"])
    assert _decoded(before["documents"]) == _INVOICE_OBJECT

    async with pool.acquire() as conn:
        async with conn.transaction():
            rolled = await intake_writer.rollback_commit(
                conn,
                client_id=seed["cid"],
                idempotency_key=seed["arr_idem"],
                committed_by=ADMIN["email"],
            )

    assert rolled.outcome == "rolled_back"
    assert rolled.doc_id == committed.doc_id
    after = await _practice_documents_row(pool, seed["array_practice"])
    assert after["raw_text"] == before["raw_text"]
    assert after["updated_at"] == before["updated_at"]

    async with pool.acquire() as conn:
        assert (
            await conn.fetchval("SELECT count(*) FROM documents WHERE id = $1", committed.doc_id)
            == 0
        )
        status = await conn.fetchval(
            "SELECT status FROM document_routing_proposal WHERE id = $1", seed["arr_pid"]
        )
    assert status == "review_claimed"


async def _relative(pool: asyncpg.Pool, client_id: int) -> int:
    return await pool.fetchval(
        "INSERT INTO client_family_members (client_id, full_name) VALUES ($1, 'synthetic relative')"
        " RETURNING id",
        client_id,
    )


def _name_relative(monkeypatch: pytest.MonkeyPatch, relative_id: int) -> None:
    """No proposal names a relative today: put one where the writer reads it."""
    build = intake_writer._document_payload
    monkeypatch.setattr(
        intake_writer,
        "_document_payload",
        lambda *a, **k: {**build(*a, **k), "family_member_id": relative_id},
    )


async def test_the_right_relative_passes_and_the_document_keeps_them(pool, seed, monkeypatch):
    relative = await _relative(pool, seed["cid"])
    _name_relative(monkeypatch, relative)

    result = await _commit(pool, seed["arr_pid"])

    assert result.outcome == "committed"
    filed = await pool.fetchrow(
        "SELECT client_id, family_member_id FROM documents WHERE id = $1", result.doc_id
    )
    assert dict(filed) == {"client_id": seed["cid"], "family_member_id": relative}


@pytest.mark.parametrize("whose", ["another client", "nobody"])
async def test_a_relative_who_is_not_the_clients_stops_the_document(pool, seed, monkeypatch, whose):
    relative = 987_654
    if whose == "another client":
        other = await pool.fetchval(
            "INSERT INTO clients (full_name) VALUES ('synthetic other client') RETURNING id"
        )
        relative = await _relative(pool, other)
    _name_relative(monkeypatch, relative)

    async with pool.acquire() as conn, conn.transaction():
        prop = await conn.fetchrow(
            "SELECT * FROM document_routing_proposal WHERE id = $1", seed["arr_pid"]
        )
        plan = await intake_writer.plan_commit(prop, conn, committed_by=ADMIN["email"])

    assert plan.blocked is True
    assert plan.block_reasons == [
        f"family_member {relative} does not belong to client {seed['cid']}"
    ]
    assert plan.ops == []
