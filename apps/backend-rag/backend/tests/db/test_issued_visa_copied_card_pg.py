"""Exercise the provenance query and holder competition on a disposable PostgreSQL connection."""

import os
from unittest.mock import AsyncMock
from urllib.parse import urlsplit

import asyncpg
import pytest

from backend.services.crm import issued_visa_delivery as service


@pytest.mark.asyncio
async def test_circular_source_is_discounted_only_until_independent_evidence_appears():
    dsn = os.environ.get("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    if url.hostname not in ("127.0.0.1", "localhost", "::1") or "test" not in url.path:
        pytest.skip("Requires a local disposable test database")
    db = await asyncpg.connect(dsn)
    try:
        await db.execute("""
            CREATE TEMP TABLE clients(id int, full_name text, passport_number text, passport_expiry date,
                date_of_birth date, birth_date date, passport_ocr_data jsonb, created_by text,
                created_at timestamptz, deleted_at timestamptz);
            CREATE TEMP TABLE client_family_members(client_id int,id bigint,full_name text,
                passport_number text,passport_expiry date,date_of_birth date);
            CREATE TEMP TABLE documents(id int,client_id int,family_member_id bigint,practice_id int,
                document_type text,deleted_at timestamptz,is_archived bool,status text,
                verified_at timestamptz,file_id text);
            CREATE TEMP TABLE practices(client_id int);
            CREATE TEMP TABLE related_subject_link_reviews(client_id int);
            CREATE TEMP TABLE visa_records(client_id int);
            CREATE TEMP TABLE crm_audit_log(entity_type text,entity_id int,change_type text,
                timestamp timestamptz,new_state jsonb);
            INSERT INTO clients(id,full_name,passport_number,date_of_birth,created_by,created_at)
                VALUES (1,'TEST HOLDER','TEST12345','1990-01-02','fixture','2024-01-01'),
                (2,'OTHER CARD','TEST12345','1990-01-02','wa-mirror-crm-writer@balizero.com','2024-03-01');
            UPDATE clients SET passport_ocr_data=jsonb_build_object('file_id','fixture-image',
                'raw_response',jsonb_build_object('full_name','TEST HOLDER','passport_number',
                'TEST12345','date_of_birth','1990-01-02')) WHERE id=2;
            INSERT INTO crm_audit_log VALUES('client',1,'create','2024-01-01',
                '{"full_name":"TEST HOLDER","passport_number":"TEST12345","date_of_birth":"1990-01-02"}');
            INSERT INTO documents(id,client_id,document_type,file_id) VALUES(7,2,'passport','fixture-image');
        """)
        req = service.Instruction(
            group_hash="a" * 64,
            client_id=1,
            practice_id=8,
            action="repair",
            file_content="fixture",
            apply=False,
            copied_grant_image={"document_id": 7, "sha256": "a" * 64},
        )
        grant = {
            "name": "TEST HOLDER",
            "passport": "TEST12345",
            "birth_date": "1990-01-02",
            "issue_date": "2025-01-01",
        }
        drive = AsyncMock()
        drive.get_file_metadata.return_value = {
            "trashed": False,
            "mimeType": "image/jpeg",
            "sha256Checksum": "a" * 64,
        }
        owner, possible, contenders = await service.verified_subject(db, req, grant, drive)
        assert owner == (1, None) and possible == {(1, None), (2, None)} and contenders == {owner}
        await db.execute("INSERT INTO practices VALUES(2)")
        with pytest.raises(service.Hold, match="copied_grant_provenance_changed"):
            await service.verified_subject(db, req, grant, drive)
        await db.execute("UPDATE clients SET full_name='TEST HOLDER' WHERE id=2")
        with pytest.raises(service.Hold, match="copied_grant_competing_identity"):
            await service.verified_subject(db, req, grant, drive)
    finally:
        await db.close()
