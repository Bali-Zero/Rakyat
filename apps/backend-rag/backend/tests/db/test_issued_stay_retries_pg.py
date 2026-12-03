"""Exercise the stay-permit writer against disposable PostgreSQL and a counted Drive."""

import asyncio
import hashlib
import json
import os
from datetime import date
from unittest.mock import AsyncMock, MagicMock
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
import pytest

from backend.app.routers.crm_enhanced import VERIFIED_MULTIPLE_REENTRY_EXPIRY
from backend.services.crm import issued_stay_delivery as stay
from backend.tests.fixtures.prod_shaped_pool import init_prod_shaped_connection


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("kind", "legacy"), [("itk", None), ("itas", None), ("itas", "visa"), ("itas", "kitas")]
)
async def test_private_delivery_recovers_lost_ack_and_preserves_entry(
    monkeypatch: pytest.MonkeyPatch,
    kind: str,
    legacy: str | None,
) -> None:
    dsn = os.getenv("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    if url.hostname not in ("localhost", "127.0.0.1", "::1") or "test" not in url.path:
        pytest.skip("Requires a local disposable test database")
    schema = "issued_stay_test_" + uuid4().hex
    admin = await asyncpg.connect(dsn)
    pool = None
    try:
        await admin.execute(f"CREATE SCHEMA {schema}")
        pool = await asyncpg.create_pool(
            dsn,
            min_size=1,
            max_size=4,
            init=init_prod_shaped_connection,
            server_settings={"search_path": schema},
        )
        await pool.execute("""
        CREATE TABLE clients(id integer PRIMARY KEY,full_name text,passport_number text,passport_ocr_data jsonb,
            date_of_birth date,birth_date date,deleted_at timestamptz);
        CREATE TABLE client_family_members(id bigint PRIMARY KEY,client_id int,full_name text,passport_number text,date_of_birth date);
        CREATE TABLE practice_types(id int PRIMARY KEY,code text);
        INSERT INTO practice_types VALUES(3,'visa_c1_tourism');
        CREATE TABLE practices(id int PRIMARY KEY,client_id int,family_member_id bigint,status text,practice_type_id int,
            payment_status text,start_date date,inquiry_date date,created_at timestamptz,completion_date date,actual_completion_date date);
        CREATE TABLE practice_status_log(practice_id int,changed_at timestamptz,new_status text);
        CREATE TABLE related_subject_identifiers(subject_id int,id_type text,id_norm text);
        CREATE TABLE related_subject_link_reviews(subject_id int,client_id int);
        CREATE TABLE documents(id serial PRIMARY KEY,client_id int,family_member_id bigint,practice_id int,document_type text,
            document_category text,file_name text,storage_type text,file_id text,file_url text,google_drive_file_url text,
            content_hash text,mime_type text,status text,client_visible bool,uploaded_by text,uploaded_source text,
            intake_idempotency_key text UNIQUE,issue_date date,expiry_date date,ocr_extracted_data jsonb,deleted_at timestamptz,is_archived bool);
        CREATE TABLE practice_delivery_slots(practice_id int,slot_key text,document_id int,waiver_reason text,service_code text);
        CREATE TABLE issued_visa_receipts(emission_key text PRIMARY KEY,visa_key text UNIQUE,holder_binding text,client_id int,
            family_member_id bigint,practice_id int,folder_id text,file_id text UNIQUE,sha256 text,document_id int);
        INSERT INTO clients(id,full_name,passport_number,date_of_birth) VALUES (7,'TEST HOLDER','TEST12345','1980-02-06');
        INSERT INTO practices(id,client_id,status,practice_type_id,start_date) VALUES(11,7,'sending_invoice',3,'2026-01-01');
        INSERT INTO documents(client_id,practice_id,document_type,file_id,issue_date,ocr_extracted_data) VALUES
            (7,11,'evisa','prior-entry','2026-02-10','{"raw_response":{"visa_type":"C1"}}');
        INSERT INTO practice_delivery_slots VALUES(11,'electronic_visa',1,NULL,'visa_c1_tourism');
        """)
        fields = {
            "kind": kind,
            "name": "TEST HOLDER",
            "passport": "TEST12345",
            "birth_date": "1980-02-06",
            "issue_date": "2026-02-13",
            "expiry_date": "2026-04-01",
            "index": "C12B14",
            "permit_number": "TESTSTAY",
        }
        if kind == "itas":
            fields.update(embedded_reentry="multiple", reentry_expiry_date="2026-03-31")
        if legacy:
            await pool.execute("""UPDATE practice_types SET code='kitas_dependent_1yr_offshore';
                UPDATE practice_delivery_slots SET service_code='kitas_dependent_1yr_offshore';
                UPDATE documents SET ocr_extracted_data='{"raw_response":{"visa_type":"E31A"}}'""")
            fields["index"] = "E31A"
        # A concurrently filed entry visa for another passport must not
        # invalidate this permit's pre-upload evidence snapshot.
        async with pool.acquire() as proof_conn:
            tx = proof_conn.transaction()
            await tx.start()
            try:
                evidence = stay.visa.DatabaseEvidence(proof_conn)
                assert not await stay.receipt_owners(evidence, fields)
                await proof_conn.execute("""INSERT INTO documents(id,client_id,document_type,file_id,issue_date,ocr_extracted_data)
                  VALUES(550,7,'evisa','unrelated-file','2026-02-10','{"raw_response":{"visa_type":"C1","visa_number":"SYNTHETICNUM","application_reference":"SYNTHETICREF"}}')""")

                def keys(passport):
                    grant = {
                        **fields,
                        "visa_number": "SYNTHETICNUM",
                        "reference": "SYNTHETICREF",
                        "passport": passport,
                        "visa_type": "C1",
                        "issue_date": "2026-02-10",
                    }
                    return stay.visa.token(
                        grant, ("visa_number", "reference", "passport")
                    ), stay.visa.token(grant, ("name", "birth_date", "visa_type", "issue_date"))

                await proof_conn.execute(
                    """INSERT INTO issued_visa_receipts(emission_key,holder_binding,client_id,file_id,document_id)
                  VALUES($1,$2,7,'unrelated-file',550)""",
                    *keys("OTHERPASSPORT"),
                )
                await evidence.recheck()
                await proof_conn.execute(
                    "UPDATE issued_visa_receipts SET emission_key=$1", keys(fields["passport"])[0]
                )
                assert await stay.receipt_owners(proof_conn, fields) == {(7, None)}
                with pytest.raises(stay.visa.Hold):
                    await evidence.recheck()
            finally:
                await tx.rollback()
        drive = MagicMock()
        drive.service.files.return_value.list.return_value.execute.return_value = {"files": []}
        drive.service.files.return_value.generateIds.return_value.execute.return_value = {
            "ids": ["new-permit"]
        }
        monkeypatch.setattr(stay.visa, "ServiceAccountDriveService", lambda **_: drive)
        monkeypatch.setattr(stay.visa, "destination", AsyncMock(return_value="private-folder"))
        # The workflow detail query is tested by the final delivery suite. This
        # practice is not yet entitled to a workflow transition.
        monkeypatch.setattr(stay, "link_slot", AsyncMock(return_value="case_document"))
        stored = {}

        async def store(_, receipt, data, **kw):
            if receipt["file_id"] not in stored:
                stored[receipt["file_id"]] = data
                raise TimeoutError("lost acknowledgement")
            assert stored[receipt["file_id"]] == data
            return {"md5Checksum": hashlib.md5(data, usedforsecurity=False).hexdigest()}

        monkeypatch.setattr(stay.visa, "store_original", store)
        monkeypatch.setattr(stay.visa.final, "invalidate_delivery_cache", AsyncMock())
        pid = 11 if kind == "itk" or legacy else None
        target = stay.Destination(
            client_id=7,
            family_member_id=None,
            practice_id=pid,
            action="attach" if pid else "dossier",
        )
        raw = b"%PDF-synthetic-one"
        assert (await stay.reconcile(pool, False, raw, fields, "fixture"))["practice_id"] == pid
        with pytest.raises(stay.visa.Hold, match="destination_or_action_changed"):
            await stay.reconcile(
                pool,
                True,
                raw,
                fields,
                "fixture",
                target=target.model_copy(update={"practice_id": 12}),
            )
        assert not stored
        with pytest.raises(TimeoutError):
            await stay.reconcile(pool, True, raw, fields, "fixture", target=target)
        if legacy:
            # An independent filing registered the same physical original before the retry.
            await pool.execute(
                """INSERT INTO documents(client_id,document_type,file_id,ocr_extracted_data)
                VALUES(7,$1,'new-permit',$2::text::jsonb)""",
                legacy,
                json.dumps(
                    {
                        "legacy_evidence": "preserve",
                        "raw_response": {
                            "visa_number": fields["permit_number"],
                            "visa_type": fields["index"],
                        },
                    }
                ),
            )
        a, b = await asyncio.gather(
            *(stay.reconcile(pool, True, raw, fields, "fixture", target=target) for _ in range(2))
        )
        assert (
            a == b and a["outcome"] == ("linked" if pid else "archived") and a["practice_id"] == pid
        )
        assert len(stored) == await pool.fetchval("SELECT count(*) FROM issued_visa_receipts") == 1
        recorded = await pool.fetchrow(
            """SELECT jsonb_typeof(ocr_extracted_data) AS shape,
                      ocr_extracted_data->'raw_response'->>'visa_number' AS permit,
                      ocr_extracted_data->'raw_response'->>'visa_type' AS visa_type
               FROM documents WHERE id=$1""",
            a["document_id"],
        )
        assert tuple(recorded) == ("object", fields["permit_number"], fields["index"])
        if kind == "itas":
            doc = a["document_id"]
            projection = f"SELECT {VERIFIED_MULTIPLE_REENTRY_EXPIRY} FROM documents d WHERE d.id=$1"
            assert await pool.fetchval(projection, doc) == fields["reentry_expiry_date"]
            if legacy:
                assert (
                    await pool.fetchval(
                        "SELECT ocr_extracted_data->>'legacy_evidence' FROM documents WHERE id=$1",
                        doc,
                    )
                    == "preserve"
                )
            with pytest.raises(stay.visa.Hold, match="existing_issuance_conflict"):
                await stay.reconcile(
                    pool, False, raw, {**fields, "reentry_expiry_date": "2026-03-30"}, "fixture"
                )
            async with pool.acquire() as conn:
                for tamper in (
                    "UPDATE issued_visa_receipts SET file_id='elsewhere' WHERE document_id=$1",
                    "UPDATE issued_visa_receipts SET family_member_id=88 WHERE document_id=$1",
                    "DELETE FROM issued_visa_receipts WHERE document_id=$1",
                    "UPDATE documents SET document_type='imk' WHERE id=$1",
                ):
                    tx = conn.transaction()
                    await tx.start()
                    try:
                        await conn.execute(tamper, doc)
                        assert await conn.fetchval(projection, doc) is None
                    finally:
                        await tx.rollback()
            for conflicting in ("[]", '{"issued_stay_reentry":{"mode":"single"}}'):
                await pool.execute(
                    "UPDATE documents SET ocr_extracted_data=$2::text::jsonb WHERE id=$1",
                    doc,
                    conflicting,
                )
                with pytest.raises(stay.visa.Hold, match="existing_reentry_evidence_conflict"):
                    await stay.reconcile(pool, True, raw, fields, "fixture", target=target)
        assert await pool.fetchval("SELECT count(*) FROM documents") == 2
        assert await pool.fetchval("SELECT document_id FROM practice_delivery_slots") == 1
        assert await pool.fetchval("SELECT status FROM practices") == "sending_invoice"
        assert await pool.fetchval(
            "SELECT expiry_date FROM documents WHERE id=$1", a["document_id"]
        ) == date(2026, 4, 1)
        with pytest.raises(stay.visa.Hold):
            await stay.reconcile(pool, True, raw, {**fields, "birth_date": "1981-02-06"}, "fixture")
    finally:
        if pool:
            await pool.close()
        await admin.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        await admin.close()
