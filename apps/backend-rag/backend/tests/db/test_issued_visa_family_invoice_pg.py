"""Reconcile a synthetic named family invoice through the writer without live CRM or Drive."""

import hashlib
import os
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import urlsplit

import asyncpg
import pytest
import pytest_asyncio

from backend.services.crm import issued_visa_delivery as svc
from backend.tests.unit.routers.test_issued_visa_family_invoice import invoice_pdf

FOLDER_MIME = "application/vnd.google-apps.folder"


@pytest_asyncio.fixture
async def family_dossier(monkeypatch):
    parsed = urlsplit(dsn := os.getenv("TEST_DATABASE_URL", ""))
    if parsed.hostname not in ("localhost", "127.0.0.1", "::1") or "test" not in parsed.path:
        pytest.skip("Requires a local disposable test database")
    db = await asyncpg.connect(dsn)
    try:
        await db.execute("""
          CREATE TEMP TABLE clients(id int,full_name text,passport_number text,passport_expiry date,
            date_of_birth date,birth_date date,deleted_at timestamptz,passport_ocr_data jsonb,
            google_drive_folder_id text,client_type text);
          CREATE TEMP TABLE client_family_members(id bigint, client_id int,full_name text,
            passport_number text,passport_expiry date,date_of_birth date,created_at timestamptz);
          CREATE TEMP TABLE related_subjects(id int,display_name text,date_of_birth date,kind text,merged_into int);
          CREATE TEMP TABLE related_subject_identifiers(subject_id int,id_type text,id_norm text);
          CREATE TEMP TABLE related_subject_link_reviews(subject_id int,client_id int,decision text,id serial,created_at timestamptz DEFAULT now());
          CREATE TEMP TABLE related_subject_links(subject_id int,client_id int);
          CREATE TEMP TABLE related_subject_documents(subject_id int,doc_type text,sha256 text);
          CREATE TEMP TABLE invoices(id int,invoice_number text,drive_file_id text,practice_id int,
            client_id int,generated_at timestamptz);
          CREATE TEMP TABLE practice_types(id int,code text,name text,category text);
          CREATE TEMP TABLE practices(id int,client_id int,family_member_id bigint,assigned_to text,client_visible bool,
            status text,payment_status text,start_date date,inquiry_date date,created_at timestamptz,
            completion_date date,actual_completion_date date,metadata jsonb,custom_fields jsonb,practice_type_id int,documents jsonb);
          CREATE TEMP TABLE practice_status_log(practice_id int,changed_at timestamptz,new_status text);
          CREATE TEMP TABLE visa_records(practice_id int,visa_number text,client_id int);
          CREATE TEMP TABLE practice_delivery_fingerprints(practice_id int,sha256 text,slot_key text);
          CREATE TEMP TABLE issued_visa_receipts(emission_key text PRIMARY KEY,visa_key text UNIQUE,
            holder_binding text,client_id int,family_member_id int,practice_id int,folder_id text,
            file_id text UNIQUE,sha256 text,document_id int);
          CREATE TEMP TABLE documents(id serial PRIMARY KEY,client_id int,family_member_id int,
            practice_id int,document_type text,document_category text,file_name text,storage_type text,
            file_id text,file_url text,google_drive_file_url text,content_hash text,mime_type text,
            status text,client_visible bool,uploaded_by text,uploaded_source text,intake_idempotency_key text UNIQUE,
            issue_date date,ocr_extracted_data jsonb,deleted_at timestamptz,is_archived bool);
          INSERT INTO clients(id,full_name,google_drive_folder_id,client_type)
            VALUES(1,'FIXTURE PRINCIPAL','fixture-root','individual');
          INSERT INTO client_family_members(id,client_id,full_name,created_at) VALUES(2,1,'FIXTURE DEPENDENT','2024-01-01');
          INSERT INTO related_subjects VALUES(3,'FIXTURE DEPENDENT','2003-01-01','person',NULL);
          INSERT INTO related_subject_identifiers VALUES(3,'passport','TEST10001');
          INSERT INTO related_subject_documents VALUES(3,'passport',repeat('e',64));
          INSERT INTO practice_types VALUES(4,'visa_c2_business','Business C2','visa');
          INSERT INTO practices(id,client_id,practice_type_id,status,created_at,completion_date,documents)
            VALUES(5,1,4,'completed','2024-01-01','2024-06-01',
                   '{"invoice":{"invoice_drive_id":"fixture-invoice","invoice_number":"FIXTURE-INV-1"}}');
          INSERT INTO invoices VALUES(6,'FIXTURE-INV-1','fixture-invoice',5,1,'2024-02-02');
        """)
        pdf = invoice_pdf()
        files = {}
        for fid, par, mime in [
            ("fixture-invoice", "fixture-billing", "application/pdf"),
            ("fixture-billing", "fixture-root", FOLDER_MIME),
            ("fixture-root", "individuals", FOLDER_MIME),
            ("fixture-immigration", "fixture-root", FOLDER_MIME),
        ]:
            files[fid] = {
                "id": fid,
                "parents": [par],
                "mimeType": mime,
                "trashed": False,
                "owners": [{"emailAddress": "fixture@balizero.com"}],
            }
        files["fixture-invoice"].update({"size": str(len(pdf)), "sha256Checksum": svc.digest(pdf)})
        drive = AsyncMock()
        drive.get_file_metadata.side_effect = lambda fid, **kwargs: files.get(fid, {})
        drive.find_folder.side_effect = lambda name, root: (
            {"id": "fixture-immigration"} if name == "02_Immigration" else None
        )
        drive.download_file_content.return_value = pdf
        files["fixture-invoice"]["headRevisionId"] = "revision-one"
        drive.get_file_revision.return_value = {
            "id": "revision-one",
            "modifiedTime": "2024-02-02T00:00:00Z",
            "md5Checksum": hashlib.md5(pdf, usedforsecurity=False).hexdigest(),
        }
        monkeypatch.setattr(svc, "ServiceAccountDriveService", lambda **kwargs: drive)
        monkeypatch.setattr(svc.settings, "gdrive_individuals_folder_id", "individuals")
        monkeypatch.setattr(svc.settings, "gdrive_companies_folder_id", "companies")
        grant = {
            "name": "FIXTURE DEPENDENT",
            "passport": "TEST10001",
            "birth_date": "2003-01-01",
            "passport_expiry": "2032-01-01",
            "issue_date": "2024-05-01",
            "visa_number": "FIXTURE-VISA",
            "reference": "FIXTURE-REF",
            "visa_type": "C2",
        }
        req = svc.Instruction(
            group_hash="a" * 64,
            client_id=1,
            family_member_id=2,
            action="archive_only",
            apply=False,
            file_content="test",
            family_invoice={
                "subject_id": 3,
                "invoice_id": 6,
                "invoice_sha256": svc.digest(pdf),
                "page_sha256": "e" * 64,
            },
        )

        @asynccontextmanager
        async def acquire():
            yield db

        pool = SimpleNamespace(acquire=acquire)
        yield db, pool, req, grant, drive, files
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_writer_only_previews_the_dossier(family_dossier):
    db, pool, req, grant, drive, _ = family_dossier
    result = await svc.reconcile(pool, req, b"synthetic", grant, "fixture")
    assert result == svc.response("preview", "verified_subject_and_destination")
    assert await db.fetchval("SELECT count(*) FROM issued_visa_receipts") == 0
    drive.upload_file_to_folder.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change",
    [
        "same_name",
        "wrong_service",
        "mixed_claims",
        "replaced_revision",
        "future_revision",
        "missing_revision",
        "invalid_file_id",
        "wrong_person",
        "wrong_case",
        "other_folder",
        "passport_digest",
        "passport_record_person",
        "passport_record_type",
        "trash_folder",
        "foreign_owner",
        "other_immigration",
        "disputed",
        "two_roots",
        "disconnect_invoice",
        "later_invoice",
        "deliver",
        "repair",
        "duplicate_invoice",
        "individual_case_now_exists",
    ],
)
async def test_writer_refuses_to_file_with_other_or_stale_evidence(family_dossier, change):
    db, pool, req, grant, drive, files = family_dossier
    if change == "same_name":
        await db.execute(
            "INSERT INTO client_family_members(id,client_id,full_name) VALUES(7,1,'FIXTURE DEPENDENT')"
        )
    elif change in ("wrong_service", "wrong_person"):
        # The signature is good and the current file hash agrees. Its contents do not.
        data = invoice_pdf(
            **({"service": "C1"} if change == "wrong_service" else {"member": "FIXTURE OTHER"})
        )
        files["fixture-invoice"].update(size=str(len(data)), sha256Checksum=svc.digest(data))
        drive.download_file_content.return_value = data
        req.family_invoice.invoice_sha256 = svc.digest(data)
    elif change == "wrong_case":
        await db.execute("UPDATE invoices SET practice_id=9")
    elif change == "passport_digest":
        req.family_invoice.page_sha256 = "d" * 64
    elif change == "passport_record_person":
        await db.execute("UPDATE related_subject_documents SET subject_id=9")
    elif change == "passport_record_type":
        await db.execute("UPDATE related_subject_documents SET doc_type='visa'")
    elif change == "replaced_revision":
        drive.get_file_revision.return_value["md5Checksum"] = "1" * 32
    elif change == "future_revision":
        drive.get_file_revision.return_value["modifiedTime"] = "2025-01-01T00:00:00Z"
    elif change == "missing_revision":
        files["fixture-invoice"].pop("headRevisionId")
    elif change == "mixed_claims":
        req.full_passport_page = True
    elif change == "invalid_file_id":
        await db.execute("""UPDATE invoices SET drive_file_id='not/a/drive-id';
            UPDATE practices SET documents=jsonb_set(documents,'{invoice,invoice_drive_id}','"not/a/drive-id"')""")
    elif change == "other_folder":
        files["fixture-billing"]["parents"] = ["other-root"]
    elif change == "trash_folder":
        files["fixture-billing"]["trashed"] = True
    elif change == "foreign_owner":
        files["fixture-invoice"]["owners"] = [{"emailAddress": "fixture@example.invalid"}]
    elif change == "other_immigration":
        files["fixture-immigration"]["parents"] = ["other-root"]
    elif change == "disputed":
        await db.execute("INSERT INTO related_subject_link_reviews VALUES(3,1,'rejected')")
    elif change == "two_roots":
        await db.execute(
            "INSERT INTO clients(id,full_name,google_drive_folder_id) VALUES(8,'OTHER ROOT','fixture-root')"
        )
    elif change == "disconnect_invoice":
        await db.execute("UPDATE practices SET documents='{}'::jsonb")
    elif change == "later_invoice":
        await db.execute("UPDATE invoices SET generated_at='2024-12-01'")
    elif change == "individual_case_now_exists":
        await db.execute("""INSERT INTO practices(id,client_id,family_member_id,status,created_at,practice_type_id)
                            SELECT 80,client_id,2,'on_process',created_at,practice_type_id FROM practices LIMIT 1""")
    elif change == "duplicate_invoice":
        await db.execute(
            "INSERT INTO invoices SELECT 8,invoice_number,drive_file_id,practice_id,client_id,generated_at FROM invoices"
        )
    else:
        req.action = change
        req.practice_id = 5
    req.apply = True
    with pytest.raises(svc.Hold):
        await svc.reconcile(pool, req, b"synthetic", grant, "fixture")
    assert await db.fetchval("SELECT count(*) FROM issued_visa_receipts") == 0
    drive.upload_file_to_folder.assert_not_awaited()


@pytest.mark.asyncio
async def test_audit_changed_after_external_read_aborts_dossier(family_dossier):
    db, _, req, grant, drive, _ = family_dossier
    evidence = svc.DatabaseEvidence(db)
    assert await svc.resolve_live(evidence, req, grant, drive) is None
    await db.execute("INSERT INTO related_subject_link_reviews VALUES(3,9,'confirmed')")
    with pytest.raises(svc.Hold, match="identity_or_destination_changed"):
        await evidence.recheck()


@pytest.mark.asyncio
async def test_repeated_apply_links_one_private_member_document_and_no_practice(
    family_dossier, monkeypatch
):
    db, pool, req, grant, drive, files = family_dossier
    data = b"synthetic"
    req.apply = True
    files["fixture-visa"] = {
        "id": "fixture-visa",
        "name": "Fixture visa.pdf",
        "parents": ["fixture-immigration"],
        "mimeType": "application/pdf",
        "trashed": False,
        "sha256Checksum": svc.digest(data),
        "md5Checksum": "f" * 32,
    }
    monkeypatch.setattr(svc, "existing_drive_pdf", AsyncMock(return_value=files["fixture-visa"]))
    completed = AsyncMock()
    monkeypatch.setattr(svc.final, "finish", completed)
    slot = AsyncMock()
    monkeypatch.setattr(svc, "write_slot", slot)
    first = await svc.reconcile(pool, req, data, grant, "fixture")
    assert await svc.reconcile(pool, req, data, grant, "fixture") == first
    assert first["outcome"] == "archived" and first["practice_id"] is None
    assert [
        tuple(r)
        for r in await db.fetch(
            "SELECT client_id,family_member_id,practice_id,client_visible FROM documents"
        )
    ] == [(1, 2, None, False)]
    assert (
        await db.fetchval("SELECT count(*) FROM issued_visa_receipts WHERE practice_id IS NULL")
        == 1
    )
    completed.assert_not_awaited()
    slot.assert_not_awaited()
    drive.upload_file_to_folder.assert_not_awaited()
