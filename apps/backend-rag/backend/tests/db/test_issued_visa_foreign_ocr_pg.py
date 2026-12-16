"""Exercise a narrowly explained foreign OCR against real synthetic PostgreSQL state."""

import os
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import urlsplit

import asyncpg
import pytest
import pytest_asyncio

from backend.services.crm import issued_visa_delivery as service


@pytest_asyncio.fixture
async def historical_case():
    dsn = os.environ.get("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    if url.hostname not in ("127.0.0.1", "localhost", "::1") or "test" not in url.path:
        pytest.skip("Requires a local disposable test database")
    db = await asyncpg.connect(dsn)
    try:
        await db.execute("""
            CREATE TEMP TABLE clients(id int,full_name text,passport_number text,
                passport_expiry date,date_of_birth date,birth_date date,deleted_at timestamptz,passport_ocr_data jsonb);
            CREATE TEMP TABLE client_family_members(client_id int,id bigint,full_name text,
                passport_number text,passport_expiry date,date_of_birth date);
            CREATE TEMP TABLE documents(id int,client_id int,family_member_id bigint,document_type text,
                deleted_at timestamptz,is_archived bool,status text,file_id text);
            CREATE TEMP TABLE crm_audit_log(id serial,entity_id int,entity_type text,change_type text,
                timestamp timestamptz,old_state jsonb,new_state jsonb);
            CREATE TEMP TABLE practice_types(id int,code text,name text,category text);
            CREATE TEMP TABLE practices(id int,client_id int,family_member_id bigint,assigned_to text,
                client_visible bool,status text,payment_status text,start_date date,inquiry_date date,
                created_at timestamptz,completion_date date,actual_completion_date date,metadata jsonb,
                custom_fields jsonb,practice_type_id int);
            CREATE TEMP TABLE practice_status_log(practice_id int,changed_at timestamptz,new_status text);
            CREATE TEMP TABLE visa_records(practice_id int,visa_number text,client_id int);
            INSERT INTO clients VALUES(1,'TEST HOLDER','TEST20002','2033-02-03','2003-01-01',NULL,NULL,
              '{"file_id":"member-file","auto_triggered":true,"raw_response":{"full_name":"OCR OTHER SPELLING",
              "passport_number":"TEST20002","date_of_birth":"2003-01-01","expiry_date":"2033-02-03"}}');
            INSERT INTO client_family_members VALUES(1,2,'TEST MEMBER','TEST20002','2033-02-03',NULL);
            INSERT INTO documents(id,client_id,family_member_id,document_type,file_id)
                VALUES(3,1,NULL,'passport','holder-file'),(4,1,2,'passport','member-file');
            INSERT INTO crm_audit_log(entity_id,entity_type,change_type,timestamp,new_state)
                VALUES(1,'client','create','2024-01-01',
                '{"full_name":"TEST HOLDER","passport_number":"TEST10001","date_of_birth":"1981-12-12",
                "passport_expiry":"2030-01-02"}');
            INSERT INTO crm_audit_log(entity_id,entity_type,change_type,timestamp,old_state,new_state)
                VALUES(1,'client','update','2024-02-01',
                '{"full_name":"TEST HOLDER","passport_number":"TEST20002","date_of_birth":"2003-01-01",
                "passport_expiry":"2033-02-03"}','{"status":"active"}');
            INSERT INTO practice_types VALUES(1,'visa_c2_business','C2 visa','visa');
            INSERT INTO practices(id,client_id,status,created_at,completion_date,practice_type_id)
                VALUES(5,1,'completed','2024-01-01','2024-05-01',1);
        """)
        grant = {
            "name": "TEST HOLDER",
            "passport": "TEST10001",
            "birth_date": "1981-12-12",
            "passport_expiry": "2030-01-02",
            "issue_date": "2024-04-01",
            "visa_type": "C2",
            "visa_number": "TEST-VISA-1",
            "reference": "TEST-REF-1",
        }
        req = service.Instruction(
            group_hash="a" * 64,
            client_id=1,
            practice_id=5,
            action="repair",
            apply=False,
            file_content="fixture",
            passport_document_id=3,
            passport_document_md5="c" * 32,
            foreign_ocr_source={
                "document_id": 4,
                "md5": "d" * 32,
                "member_id": 2,
                "member_name_hash": service.digest(b"TEST MEMBER"),
                "member_identity_hash": service.digest(
                    b'["TEST MEMBER","TEST20002","2003-01-01","2033-02-03"]'
                ),
            },
        )
        metadata = {"holder-file": "c" * 32, "member-file": "d" * 32}
        drive = AsyncMock()
        drive.get_file_metadata.side_effect = lambda fid, checksums: {
            "trashed": False,
            "md5Checksum": metadata[fid],
        }
        yield db, req, grant, drive, metadata
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_historical_passports_are_rechecked_and_repeatable(historical_case):
    db, req, grant, drive, _ = historical_case
    evidence = service.DatabaseEvidence(db)
    for connection in (db, evidence):
        case = await service.resolve_live(connection, req, grant, drive)
        assert case["id"] == 5 and case["status"] == "completed"
    await evidence.recheck()
    await db.execute("UPDATE client_family_members SET full_name='OTHER BENEFICIARY'")
    with pytest.raises(service.Hold, match="identity_or_destination_changed"):
        await evidence.recheck()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE clients SET passport_ocr_data=jsonb_set(passport_ocr_data,'{auto_triggered}',to_jsonb('true'::text))",
        "UPDATE clients SET passport_ocr_data=jsonb_set(passport_ocr_data,'{file_id}',to_jsonb('holder-file'::text))",
        "UPDATE clients SET birth_date='1982-01-01'",
        "UPDATE clients SET passport_ocr_data=jsonb_set(passport_ocr_data,'{raw_response,full_name}',to_jsonb(full_name))",
        "UPDATE client_family_members SET date_of_birth='2003-01-02'",
        "UPDATE client_family_members SET full_name='WRONG HOLDER'",
        "UPDATE client_family_members SET passport_expiry='2032-03-03'",
        "UPDATE documents SET family_member_id=NULL WHERE id=4",
        "UPDATE documents SET status='rejected' WHERE id=3",
        "UPDATE crm_audit_log SET timestamp='2024-04-01' WHERE change_type='create'",
        "INSERT INTO crm_audit_log SELECT * FROM crm_audit_log WHERE change_type='create'",
        "UPDATE crm_audit_log SET old_state=jsonb_set(old_state,'{passport_number}',to_jsonb('TEST00003'::text)) WHERE change_type='update'",
        "INSERT INTO clients(id,full_name) VALUES(8,' TEST  HOLDER ')",
        'INSERT INTO clients(id,full_name,passport_ocr_data) VALUES(8,\'OTHER\',\'{"raw_response":{"passport_number":"TEST10001"}}\')',
        "INSERT INTO clients(id,full_name) VALUES(9,'OCR OTHER SPELLING')",
        "UPDATE practices SET status='on_process'",
        "UPDATE practices SET family_member_id=2",
        "INSERT INTO practices(id,client_id,status,created_at,completion_date,practice_type_id) VALUES(6,1,'completed','2024-01-01','2024-05-01',1)",
    ],
)
async def test_changed_business_evidence_holds(historical_case, sql):
    db, req, grant, drive, _ = historical_case
    await db.execute(sql)
    with pytest.raises(service.Hold):
        await service.resolve_live(db, req, grant, drive)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change", ["md5", "member", "identity_digest", "action", "claim_kind", "lost_id"]
)
async def test_signed_proof_cannot_redirect_or_skip_current_files(historical_case, change):
    db, req, grant, drive, metadata = historical_case
    if change == "md5":
        metadata["member-file"] = "e" * 32
    elif change == "member":
        req.foreign_ocr_source.member_id = 9
    elif change == "identity_digest":
        req.foreign_ocr_source.member_identity_hash = "f" * 64
    elif change == "action":
        req.action = "deliver"
    elif change == "claim_kind":
        req.family_member_id = 2
    else:
        req.passport_document_id = None
    with pytest.raises(service.Hold):
        await service.resolve_live(db, req, grant, drive)


@pytest.mark.asyncio
@pytest.mark.parametrize("can_repair", [True, False])
async def test_reconcile_previews_only_an_allowed_historical_repair(
    historical_case, monkeypatch, can_repair
):
    db, req, grant, drive, _ = historical_case

    @asynccontextmanager
    async def acquire():
        yield db

    monkeypatch.setattr(service, "ServiceAccountDriveService", lambda **_: drive)
    monkeypatch.setattr(service, "destination", AsyncMock(return_value="folder"))
    monkeypatch.setattr(service, "slot_snapshot", AsyncMock(return_value=None))
    monkeypatch.setattr(
        service.final,
        "state",
        AsyncMock(return_value={"slots": [{"key": service.SLOT, "can_repair": can_repair}]}),
    )
    monkeypatch.setattr(service, "existing_receipt", AsyncMock(return_value=None))
    monkeypatch.setattr(service, "check_recorded_destination", AsyncMock())
    reserve = AsyncMock()
    monkeypatch.setattr(service, "reserved_file", reserve)
    if can_repair:
        result = await service.reconcile(
            SimpleNamespace(acquire=acquire), req, b"synthetic", grant, "fixture"
        )
        assert result["outcome"] == "preview" and result["practice_id"] == req.practice_id
    else:
        req.apply = True
        with pytest.raises(service.Hold, match="missing_permit_repair_unavailable"):
            await service.reconcile(
                SimpleNamespace(acquire=acquire), req, b"synthetic", grant, "fixture"
            )
    reserve.assert_not_awaited()


@pytest.mark.asyncio
async def test_repair_right_lost_after_upload_rolls_back_kita(historical_case, monkeypatch):
    db, req, grant, drive, _ = historical_case
    req.apply = True
    data = b"synthetic"
    key = service.token(grant, ("visa_number", "reference", "passport"))
    await db.execute("""
        CREATE TEMP TABLE final_document_test(id integer);
        CREATE TEMP TABLE issued_visa_receipts(emission_key text,document_id integer,practice_id integer);
    """)
    await db.execute("INSERT INTO issued_visa_receipts(emission_key) VALUES($1)", key)
    receipt = {"file_id": "reserved-test-file", "sha256": service.digest(data), "document_id": None}

    @asynccontextmanager
    async def acquire():
        yield db

    async def write_document(conn, *args):
        return await conn.fetchval("INSERT INTO final_document_test VALUES(11) RETURNING id")

    monkeypatch.setattr(service, "ServiceAccountDriveService", lambda **_: drive)
    monkeypatch.setattr(service, "destination", AsyncMock(return_value="folder"))
    monkeypatch.setattr(service, "slot_snapshot", AsyncMock(return_value=None))
    monkeypatch.setattr(service, "existing_receipt", AsyncMock(return_value=receipt))
    monkeypatch.setattr(service, "reserved_file", AsyncMock(return_value=receipt))
    monkeypatch.setattr(service, "case_file_conflict", AsyncMock(return_value=False))
    monkeypatch.setattr(service, "store_original", AsyncMock(return_value={}))
    monkeypatch.setattr(service, "check_recorded_destination", AsyncMock())
    monkeypatch.setattr(service, "ensure_document", write_document)
    monkeypatch.setattr(
        service.final,
        "state",
        AsyncMock(
            side_effect=[
                {"slots": [{"key": service.SLOT, "can_repair": True}]},
                {"slots": [{"key": service.SLOT, "can_repair": False}]},
            ]
        ),
    )

    with pytest.raises(service.Hold, match="missing_permit_repair_unavailable"):
        await service.reconcile(SimpleNamespace(acquire=acquire), req, data, grant, "fixture")
    assert await db.fetchval("SELECT count(*) FROM final_document_test") == 0
    assert await db.fetchval("SELECT document_id IS NULL FROM issued_visa_receipts")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("registered", "transcription"), [("Test öther", "TEST ÖTHER"), ("TEST GROß", "TEST GROSS")]
)
async def test_unicode_competing_ocr_holder_blocks_repair(
    historical_case, registered, transcription
):
    db, req, grant, drive, _ = historical_case
    await db.execute("INSERT INTO clients(id,full_name) VALUES(9,$1)", registered)
    await db.execute(
        "UPDATE clients SET passport_ocr_data=jsonb_set(passport_ocr_data,'{raw_response,full_name}',to_jsonb($1::text)) WHERE id=1",
        transcription,
    )
    with pytest.raises(service.Hold, match="historical_ocr_names_another_holder"):
        await service.resolve_live(db, req, grant, drive)


@pytest.mark.asyncio
async def test_unrelated_partial_identity_history_holds(historical_case):
    db, req, grant, drive, _ = historical_case
    await db.execute("""INSERT INTO crm_audit_log(entity_type,entity_id,change_type,new_state)
        VALUES('client',1,'update','{"full_name":"UNRELATED HOLDER"}')""")
    with pytest.raises(service.Hold, match="historical_passport_audit_conflict"):
        await service.resolve_live(db, req, grant, drive)


@pytest.mark.asyncio
async def test_mixed_proof_families_are_rejected(historical_case):
    db, req, grant, drive, _ = historical_case
    req.full_passport_page = True
    with pytest.raises(service.Hold, match="conflicting_issuer_evidence"):
        await service.resolve_live(db, req, grant, drive)
