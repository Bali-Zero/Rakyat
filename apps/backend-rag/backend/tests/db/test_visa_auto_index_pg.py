"""PostgreSQL arrival, late association and automatic permit worker tests."""

import asyncio
import json
import os
from datetime import date
from pathlib import Path
from unittest.mock import AsyncMock
from urllib.parse import urlparse
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

from backend.services.documents import visa_ocr_jobs as jobs
from backend.tests.db.test_permit_evidence_pg import DDL, SEED, STAY
from backend.tests.db.test_permit_evidence_pg import MIGRATION as READER
from backend.tests.unit.routers.test_issued_stay_permits import pdf
from backend.tests.unit.services.crm.test_permit_evidence import stay

SCRIPT = (
    Path(__file__).parents[2] / "db/migrations_v2/498_crm_visa_ocr_enrollment.sql"
).read_text()
MIGRATION, ROLLBACK = SCRIPT.split("-- === ROLLBACK ===")


@pytest_asyncio.fixture
async def pool(monkeypatch):
    url = os.environ["TEST_DATABASE_URL"]
    target = urlparse(url)
    assert target.hostname in {"localhost", "127.0.0.1"}
    assert target.path == "/test" or target.path.split("_gw")[0].endswith("_test")
    schema = "visa_auto_" + uuid4().hex
    admin = await asyncpg.connect(url)
    await admin.execute(f'CREATE SCHEMA "{schema}"')
    db = await asyncpg.create_pool(
        url, min_size=1, max_size=3, server_settings={"search_path": schema}
    )
    try:
        async with db.acquire() as conn, conn.transaction():
            await conn.execute(DDL + SEED)
            await conn.execute(READER)
            await conn.execute(MIGRATION)
        monkeypatch.setattr(jobs, "invalidate_cache", AsyncMock())
        monkeypatch.setattr(jobs, "business_today", lambda: date(2026, 12, 16))
        yield db
    finally:
        await db.close()
        await admin.execute(f'DROP SCHEMA "{schema}" CASCADE')
        await admin.close()


async def test_real_worker_read_and_idempotence(pool, monkeypatch):
    data = pdf(stay())
    drive = AsyncMock()
    drive.get_file_metadata.return_value = {
        "id": "file-first-01",
        "trashed": False,
        "size": len(data),
        "mimeType": "application/pdf",
    }
    drive.download_file_content.return_value = data
    monkeypatch.setattr(jobs, "ServiceAccountDriveService", lambda: drive)
    assert await pool.fetchval("SELECT count(*) FROM crm_visa_ocr_jobs") == 1
    worker, api = await asyncio.gather(
        jobs.process_one(pool), jobs.process_one(pool, 42, "file-first-01", 1)
    )
    assert sorted([worker["status"], api["status"]]) == ["completed", "not_claimed"]
    drive.download_file_content.assert_awaited_once()
    assert tuple(
        await pool.fetchrow(
            "SELECT current_visa_type,visa_expiry_date,current_visa_sponsor FROM clients"
        )
    ) == ("D12", date(2027, 5, 14), "PT SYNTHETIC EXAMPLE")
    assert tuple(
        await pool.fetchrow(
            "SELECT issue_date,expiry_date,ocr_extracted_data->'raw_response'->>'visa_index' FROM documents WHERE id=1"
        )
    ) == (date(2026, 11, 5), date(2027, 5, 14), "D122B15")
    assert (await jobs.process_one(pool))["status"] == "not_claimed"


async def test_reassociation_and_protected_documents(pool):
    await pool.execute("""INSERT INTO documents(id,document_type,file_id) VALUES(3,'IMK','file-third-03');
        INSERT INTO documents(id,client_id,document_type,file_id,is_archived) VALUES
        (4,42,'ITK','file-fourth-04',true),(5,42,'passport','file-other-05',false);
        UPDATE documents SET client_id=42 WHERE id=3;""")
    assert await pool.fetchval(
        "SELECT array_agg(document_id ORDER BY document_id) FROM crm_visa_ocr_jobs"
    ) == [1, 3]
    job = await jobs.claim(pool, 42, "file-first-01", 1)
    await pool.execute("UPDATE documents SET family_member_id=5 WHERE id=1")
    assert (await jobs.finish(pool, job, STAY))[0] == "superseded"
    other = await jobs.claim(pool, 42, "file-first-01", 1)
    assert await jobs.finish(pool, other, STAY) == ("review", False)
    assert await pool.fetchval("SELECT expiry_date FROM documents WHERE id=1") is None
    assert await pool.fetchval("SELECT current_visa_type FROM clients") is None


@pytest.mark.parametrize("kind", ["evisa", "imk", "itas", "itk", "itap"])
async def test_intakes_enrol_without_ocr_status_and_keep_receipt(pool, kind):
    grant = kind == "evisa"
    value = "E28A" if kind == "itas" else "C1"
    old = {
        "source": "issued_visa_pdf" if grant else "issued_stay_pdf",
        "raw_response": {"visa_type": value, "application_reference": "reference"},
    }
    await pool.execute(
        """INSERT INTO documents(id,client_id,document_type,file_id,ocr_extracted_data)
                           VALUES(3,42,$1,'file-third-03',$2::jsonb)""",
        kind,
        json.dumps(old),
    )
    job = await jobs.claim(pool, 42, "file-third-03", 3)
    fields = dict(STAY, permit_kind=kind, visa_index=value, visa_type=value)
    if grant:
        fields.pop("expiry_date")
        fields["entry_deadline"] = "2027-01-09"
    assert await jobs.finish(pool, job, fields) == ("completed", kind not in ("evisa", "imk"))
    saved = await pool.fetchrow("SELECT expiry_date,ocr_extracted_data FROM documents WHERE id=3")
    payload = json.loads(saved["ocr_extracted_data"])
    assert payload["source"] == old["source"]
    assert payload["raw_response"]["application_reference"] == "reference"
    if grant:
        assert saved["expiry_date"] is None
        assert payload["raw_response"]["entry_deadline"] == "2027-01-09"
    if kind in ("evisa", "imk"):
        assert await pool.fetchval("SELECT visa_expiry_date FROM clients") is None


@pytest.mark.parametrize(
    "label,kind,code",
    [
        ("Kartu Izin Tinggal Terbatas", "itas", "E28A"),
        ("Kartu Ijin Tinggal Tetap", "itap", "E28A"),
        ("Investor Visa Example", "itas", "E28D"),
        ("Working Visa Researcher", "itas", "E29"),
        ("Family Visa Example", "itas", "E31F"),
        ("Repatriation Visa 2 Tahun", "itas", "E32C"),
    ],
)
async def test_uncoded_upload_title_uses_the_index_from_the_document(pool, label, kind, code):
    if code != "E28A":
        await pool.execute("INSERT INTO visa_types VALUES ($1,$2)", code, label)
    await pool.execute(
        """INSERT INTO documents(id,client_id,document_type,document_category,file_id,file_name)
       VALUES(3,42,$1,'other','file-third-03','paper.pdf')""",
        label,
    )
    assert (
        await pool.fetchval("SELECT status FROM crm_visa_ocr_jobs WHERE document_id=3") == "pending"
    )
    job = await jobs.claim(pool, 42, "file-third-03", 3)
    fields = dict(STAY, permit_kind=kind, visa_type=code, visa_index=code)
    assert await jobs.finish(pool, job, fields) == ("completed", True)
    assert await pool.fetchval("SELECT current_visa_type FROM clients") == code


async def test_common_intake_labels_and_previous_folder(pool):
    await pool.execute("""INSERT INTO documents(id,client_id,document_category,document_type,file_id)
       SELECT i,42,'immigration',t,'synthetic-file-'||i FROM
         (VALUES (3,'ITK 180 days (arrival)'),(4,'E-Visa 2 years'),(5,'D12 - Pre Investment'),
           (6,'document'),(7,'e28a - Investor KITAS'),(8,'working permit'),
           (9,'sponsor letter'),(10,'evisa payment receipt'),(11,'RPTKA')) AS labels(i,t)""")
    assert await pool.fetchval(
        "SELECT array_agg(document_id ORDER BY document_id) FROM crm_visa_ocr_jobs"
    ) == [1, 3, 4, 5, 6, 7]
    await pool.execute("UPDATE documents SET subfolder='Previous Visa' WHERE id=3")
    job = await jobs.claim(pool, 42, "synthetic-file-3", 3)
    assert await jobs.finish(pool, job, STAY) == ("completed", False)
    assert await pool.fetchval("SELECT current_visa_type FROM clients") is None


async def test_real_approved_intake_is_idempotent_and_keeps_its_receipt(pool):
    from backend.services.intake.writer import write_client_document

    async def intake():
        async with pool.acquire() as conn, conn.transaction():
            return await write_client_document(
                conn,
                42,
                {
                    "file_id": "approved-file-01",
                    "document_type": "visa_kunjungan",
                    "document_category": "immigration",
                    "file_name": "scan.pdf",
                    "ocr_status": "completed",
                },
                proposal_id=11,
                idempotency_key="approved-synthetic-01",
            )

    doc_id = await intake()
    job = await jobs.claim(pool, 42, "approved-file-01", doc_id)
    assert job is not None
    assert await intake() == doc_id
    assert await jobs.finish(pool, job, STAY) == ("completed", True)
    assert await intake() == doc_id
    assert await jobs.claim(pool, 42, "approved-file-01", doc_id) is None
    assert tuple(
        await pool.fetchrow(
            "SELECT status,ocr_status,expiry_date,intake_proposal_id FROM documents WHERE id=$1",
            doc_id,
        )
    ) == ("received", "completed", date(2027, 5, 14), 11)


async def _neutral(pool):
    await pool.execute("""INSERT INTO documents(id,client_id,document_type,file_id,ocr_status)
           VALUES(11,42,'other','file-synthetic-11','pending')""")
    return (pool, 42, "file-synthetic-11", "misc", "photo.pdf", 11, "other")


async def test_classifier_routes_only_the_exact_bound_source(pool, monkeypatch):
    from backend.app.routers import crm_enhanced
    from backend.services.documents import ocr_dispatcher_service as routing

    args = await _neutral(pool)
    extract = AsyncMock(return_value=STAY)
    monkeypatch.setattr(jobs, "extract", extract)
    monkeypatch.setattr(routing, "_kg_link_after_ocr", AsyncMock())
    result = {"document_type": "visa", "confidence": 0.995, "visa_index": "C1"}
    classifier = AsyncMock(return_value=result)
    monkeypatch.setattr(crm_enhanced, "_auto_classify_content", classifier)
    dispatched = await routing.dispatch_ocr_by_folder(*args)
    assert dispatched["tier"] == "content"
    assert dispatched["result"]["status"] == "completed"
    classifier.assert_awaited_once_with("file-synthetic-11")
    extract.assert_awaited_once()
    assert tuple(
        await pool.fetchrow("""SELECT document_type,ocr_status,ocr_extracted_data
      ->'raw_response'->>'visa_index' FROM documents WHERE id=11""")
    ) == ("other", "completed", "D122B15")
    assert await jobs.claim(pool, 42, args[2], 11) is None
    await pool.execute(
        "UPDATE documents SET content_hash=repeat('a',32),ocr_status='pending' WHERE id=11"
    )
    assert not await pool.fetchval("SELECT crm_visa_ocr_candidate(d) FROM documents d WHERE id=11")
    assert await jobs.claim(pool, 42, args[2], 11) is None


@pytest.mark.parametrize("confidence", [0.5, 1.1, True, float("nan"), None, "unknown"])
async def test_low_or_invalid_confidence_cannot_route(pool, monkeypatch, confidence):
    from backend.app.routers import crm_enhanced
    from backend.services.documents.ocr_dispatcher_service import dispatch_ocr_by_folder

    args = await _neutral(pool)
    monkeypatch.setattr(
        crm_enhanced,
        "_auto_classify_content",
        AsyncMock(return_value={"document_type": "visa", "confidence": confidence}),
    )
    assert not (await dispatch_ocr_by_folder(*args))["dispatched"]
    assert not await pool.fetchval("SELECT 1 FROM crm_visa_ocr_jobs WHERE document_id=11")


@pytest.mark.parametrize(
    "edit",
    [
        "expiry_date='2028-01-02'",
        "file_id='file-changed-11'",
        "verified_at=now()",
        "family_member_id=5",
        "document_type='passport'",
    ],
)
async def test_classifier_observation_cannot_cross_an_edit(pool, monkeypatch, edit):
    from backend.app.routers import crm_enhanced
    from backend.services.documents.ocr_dispatcher_service import dispatch_ocr_by_folder

    args = await _neutral(pool)

    async def classify(_):
        await pool.execute("UPDATE documents SET " + edit + " WHERE id=11")
        return {"document_type": "visa", "confidence": 1}

    monkeypatch.setattr(crm_enhanced, "_auto_classify_content", classify)
    assert not (await dispatch_ocr_by_folder(*args))["dispatched"]
    assert not await pool.fetchval("SELECT 1 FROM crm_visa_ocr_jobs WHERE document_id=11")


async def test_seed_is_recent_bounded_and_reversible(pool):
    async with pool.acquire() as conn, conn.transaction():
        await conn.execute(ROLLBACK)
        assert await conn.fetchval("SELECT crm_visa_ocr_candidate(d) FROM documents d WHERE id=1")
        await conn.execute("""DELETE FROM crm_visa_ocr_jobs;
            INSERT INTO documents (id,client_id,file_id,document_type,ocr_status,expiry_date)
            SELECT i,42,'file-synthetic-' || i,'ITK','pending','2027-05-14'
            FROM generate_series(10,115) i""")
        await conn.execute(MIGRATION)
        assert tuple(
            await conn.fetchrow(
                "SELECT count(*),min(document_id),max(document_id) FROM crm_visa_ocr_jobs"
            )
        ) == (100, 16, 115)
    job = await jobs.claim(pool, 42, "file-synthetic-115", 115)
    assert await jobs.finish(pool, job, STAY) == ("completed", True)
    assert await pool.fetchval("SELECT current_visa_type FROM clients") == "D12"


@pytest.mark.parametrize("origin", ["staff", "drive"])
async def test_new_imk_does_not_retire_a_live_stay_before_reading(pool, monkeypatch, origin):
    import base64

    from fastapi import BackgroundTasks

    from backend.app.core.config import settings
    from backend.app.routers import crm_enhanced_documents as route
    from backend.services.crm import drive_poll_service as polling
    from backend.services.documents import ocr_dispatcher_service as routing

    await pool.execute("""ALTER TABLE clients ADD COLUMN google_drive_folder_id text DEFAULT 'root',
          ADD COLUMN client_type text DEFAULT 'individual',ADD COLUMN phone text,
          ADD COLUMN phone_normalized text, ADD COLUMN whatsapp text;
        ALTER TABLE documents ADD COLUMN uploaded_by text, ADD COLUMN uploaded_source text;
        UPDATE documents SET ocr_status='completed',document_type='ITK',subfolder='Actual Visa',
            expiry_date=current_date + 180, issue_date=current_date - 2 WHERE id=1;
        UPDATE clients SET current_visa_type='D12',visa_expiry_date=current_date + 180;""")
    key = "file-enter-31"
    data = pdf(stay("imk", "E28A"))
    drive = AsyncMock()
    drive.download_file_content.return_value = data
    drive.get_file_metadata.return_value = {
        "id": key,
        "mimeType": "application/pdf",
        "size": len(data),
        "trashed": False,
    }
    monkeypatch.setattr(jobs, "ServiceAccountDriveService", lambda: drive)
    monkeypatch.setattr(routing, "_kg_link_after_ocr", AsyncMock())
    if origin == "drive":
        monkeypatch.setattr(polling, "forget_forbidden_file", AsyncMock())
        async with pool.acquire() as conn:
            ident = await polling._register_polled_document(
                conn,
                client_id=42,
                file_id=key,
                file_name="IMK.pdf",
                document_type="imk",
                doc_category="immigration",
                subfolder_value="Actual Visa",
                content_hash=None,
                client_visible=False,
            )
        assert (await jobs.process_one(pool, 42, key, ident))["status"] == "completed"
    else:
        uploader = AsyncMock()
        uploader.get_file_metadata.return_value = {
            "id": "root",
            "name": "Root",
            "trashed": False,
            "parents": ["individuals"],
            "mimeType": "application/vnd.google-apps.folder",
        }
        uploader.resolve_canonical_folder.return_value = "folder"
        uploader.upload_file_to_folder.return_value = {
            "id": key,
            "webViewLink": "https://drive.google.com/file/d/" + key + "/view",
        }
        monkeypatch.setattr(route, "ServiceAccountDriveService", lambda: uploader)
        monkeypatch.setattr(route, "invalidate_cache", AsyncMock())
        monkeypatch.setattr(settings, "gdrive_individuals_folder_id", "individuals")
        monkeypatch.setattr(settings, "gdrive_companies_folder_id", "companies")
        tasks = BackgroundTasks()
        response = await route.upload_document_base64(
            client_id=42,
            data=route.DocumentUploadBase64(
                file=base64.b64encode(data).decode(),
                file_name="scan.pdf",
                document_type="visa",
                document_category="immigration",
                subfolder_hint="Actual Visa",
            ),
            current_user={"email": "staff@example.test", "role": "admin"},
            access_already_verified=True,
            background_tasks=tasks,
            pool=pool,
        )
        ident = response["document_id"]
        await tasks()
        uploader.move_file.assert_not_awaited()
    assert await pool.fetchval("SELECT subfolder FROM documents WHERE id=1") == "Actual Visa"
    assert await pool.fetchval("SELECT current_visa_type FROM clients") == "D12"
    assert (
        await pool.fetchval(
            "SELECT ocr_extracted_data->'raw_response'->>'permit_kind' FROM documents WHERE id=$1",
            ident,
        )
        == "imk"
    )
    drive.download_file_content.assert_awaited_once()


@pytest.mark.parametrize(
    ("kind", "family"),
    [("itk", "itk"), ("itas", "kitas"), ("itap", "kitap"), ("imk", "merp"), ("evisa", "evisa")],
)
async def test_profile_projects_the_enrolled_row_without_starting_work(
    pool, monkeypatch, kind, family
):
    from unittest.mock import MagicMock

    from backend.app.routers import crm_enhanced as route

    await pool.execute("""ALTER TABLE documents ADD COLUMN fiscal_year int, ADD COLUMN fiscal_period text,
          ADD COLUMN uploaded_source text;
        CREATE TABLE issued_visa_receipts(document_id int,file_id text,client_id int,family_member_id int);
        UPDATE documents SET document_type='other',document_category='immigration' WHERE id=1;
        UPDATE crm_visa_ocr_jobs SET available_at=now()-interval '12 minutes';""")

    async def read(sql, *args):
        if "FROM documents d" in sql or "FROM visa_types" in sql:
            return await pool.fetch(sql, *args)
        return []

    connection = AsyncMock()
    connection.fetch.side_effect = read
    connection.fetchrow.return_value = {"id": 42, "status": "lead"}
    proxy = MagicMock()
    proxy.acquire.return_value.__aenter__.return_value = connection
    monkeypatch.setattr(route, "verify_client_access", AsyncMock())

    async def profile():
        result = await route.get_client_profile(42, pool=proxy, current_user={"role": "admin"})
        assert result["attention_error"] is None
        return next(d for d in result["documents"] if d["id"] == 1)

    await pool.execute(
        "UPDATE documents SET document_type='visa', file_name='D12_permohonan.pdf' WHERE id=1"
    )
    supporting = await profile()
    assert supporting["permit_supporting"] and not supporting["permit_reading"]
    await pool.execute(
        "UPDATE documents SET document_type='other', file_name='scan.pdf' WHERE id=1"
    )
    await pool.execute("UPDATE crm_visa_ocr_jobs SET available_at=now()-interval '12 minutes'")
    before = await profile()
    assert not before.get("permit_supporting")
    assert before["permit_reading"] and before["permit_tracked"] and before["permit_delayed"]
    assert await pool.fetchval("SELECT attempts FROM crm_visa_ocr_jobs WHERE document_id=1") == 0
    fields = dict(STAY, permit_kind=kind, permit_address="EXAMPLE ROAD")
    if kind == "itas":
        fields["reentry_expiry_date"] = "2027-03-05"
    if kind == "evisa":
        fields["entry_deadline"] = fields.pop("expiry_date")
    assert (await jobs.finish(pool, await jobs.claim(pool), fields))[0] == "completed"
    doc = await profile()
    assert doc["permit_tracked"] and not doc["permit_reading"] and not doc["permit_delayed"]
    assert doc["permit_family"] == family and doc["permit_kind"] == kind
    assert (
        doc["permit_label"],
        doc["permit_address"],
        doc["permit_sponsor"],
        doc["permit_number"],
    ) == ("D12 — Pre-Investment", "EXAMPLE ROAD", STAY["sponsor"], STAY["visa_number"])
    assert not {"ocr_extracted_data", "passport_number", "holder_name"}.intersection(doc)
    assert doc.get("entry_deadline") == fields.get("entry_deadline")
    assert doc.get("reentry_expiry_date") == fields.get("reentry_expiry_date")
    if kind == "evisa":
        assert doc["expiry_date"] is None


@pytest.mark.parametrize(
    "dtype,filename,queued",
    [
        ("Visa D12", "entry.pdf", True),
        ("Visa C1", "scan.pdf", True),
        ("D122B15", "scan.pdf", True),
        ("EITASE28A", "form.pdf", True),
        ("ITKD122B15", "form.pdf", True),
        ("ElectronicVisaD12", "form.pdf", True),
        ("Visit Stay Permit D12", "form.pdf", True),
        ("Electronic Limited Stay Permit", "form.pdf", True),
        ("Multiple Exit Re-Entry Permit", "scan.pdf", True),
        ("REENTRY_PERMIT E28A", "scan.pdf", True),
        ("ITK", "passport cover.pdf", True),
        ("immigration—document", "upload.pdf", True),
        ("passport", "D122B15.pdf", False),
        ("other", "passport-D122B15.pdf", False),
        ("other", "PPort-D12.pdf", False),
        ("family_document", "copy_C1_PPORT.pdf", False),
        ("other", "support_D12.pdf", True),
        ("other", "D12 payment receipt.pdf", False),
        ("other", "visa letter.pdf", False),
        ("visa payment receipt", "D12.pdf", False),
        ("other", "EITASE28A.pdf", True),
        ("other", "Izin Masuk Kembali.pdf", True),
        ("document", "Re-entry permit.jpg", True),
        ("profile_document", "C1.pdf", True),
        ("family_document", "MERP.pdf", True),
        ("family_document", "ID.pdf", False),
        ("unknown", "ElectronicVisaD12.png", True),
        ("uncategorized", "D12 pre-investment.png", True),
        ("other", "Identitas.pdf", False),
        ("misc document", "ITK.pdf", True),
        ("family   document", "E28A.pdf", True),
        ("Profile—Document", "C1-visa.pdf", True),
        ("profile_document", "NPWP_A4.pdf", False),
        ("profile_document", "NIB_C1.pdf", False),
        ("other", "Akta-A1.pdf", False),
        ("other", "SPT_1770_A4.pdf", False),
        ("other", "LKPM_Q1_B2.pdf", False),
        ("other", "invoice_D12.pdf", False),
        ("visa", "D12 payment receipt.pdf", False),
        ("ITK", "ITK_sponsor_letter.pdf", False),
        ("Kitas", "KITAS_invoice.pdf", False),
        ("immigration_document", "IMK_application.pdf", False),
        ("other", "E28A_Bukti_Pembayaran.pdf", False),
        ("e_visa", "D12_tourism.pdf", True),
        ("other", "ROSS_D12.pdf", True),
        ("other", "VOA_receipt.pdf", False),
        ("other", "A4_work_permit.pdf", False),
        ("other", "ITK_work_permit.pdf", True),
        ("other", "A4 Akta Pendirian.pdf", False),
        ("other", "Investor Visa Pendirian Cabang atau Anak Perusahaan.pdf", True),
        ("other", "ticket123.pdf", False),
    ],
)
async def test_arrival_vocabulary_is_recognized_before_any_optional_dispatch(
    pool, dtype, filename, queued
):
    await pool.execute(
        """INSERT INTO documents(id,client_id,document_type,file_id,file_name)
       VALUES(24,42,$1,'synthetic-file-arrival',$2)""",
        dtype,
        filename,
    )
    assert (
        await pool.fetchval("SELECT EXISTS(SELECT FROM crm_visa_ocr_jobs WHERE document_id=24)")
        is queued
    )
    job = await jobs.claim(pool, 42, "synthetic-file-arrival", 24)
    assert bool(job) is queued


@pytest.mark.parametrize(
    "bucket,category,filename,status,advance",
    [
        ("Residence Card", "other", "scan.pdf", "verified", False),
        ("Temporary_Residence", "other", "scan.pdf", "verified", False),
        ("KIMS", "other", "scan.pdf", "active", False),
        ("other", "immigration", "scan.pdf", "active", False),
        ("other", "immigration", "scan.pdf", "verified", False),
        ("other", "other", "copy-ITAS.pdf", "google_drive", False),
        ("document", "other", "ITK_new.pdf", "verified", False),
        ("family_document", "other", "E28A.pdf", "verified", False),
        ("other", "immigration", "passport.pdf", "verified", True),
        ("other", "immigration", "pport_E28A.pdf", "verified", True),
        ("passport", "immigration", "E28A.pdf", "active", True),
        ("other", "other", "invoice.pdf", "active", True),
        ("Kartu Identitas", "other", "scan.pdf", "verified", True),
        ("IMK", "immigration", "E28A.pdf", "active", True),
        ("E-Visa", "immigration", "D12.pdf", "active", True),
    ],
)
async def test_newer_unread_permit_can_hold_an_older_automatic_summary(
    pool, bucket, category, filename, status, advance
):
    await pool.execute(
        """UPDATE documents SET document_type=$1,document_category=$2,file_name=$3,status=$4,
        issue_date='2026-12-07',expiry_date='2027-07-17' WHERE id=2""",
        bucket,
        category,
        filename,
        status,
    )
    job = await jobs.claim(pool, 42, "file-first-01", 1)
    assert await jobs.finish(pool, job, STAY) == ("completed", advance)
    assert await pool.fetchval("SELECT expiry_date FROM documents WHERE id=1") == date(2027, 5, 14)
    assert await pool.fetchval("SELECT current_visa_type FROM clients") == (
        "D12" if advance else None
    )


async def test_archive_registration_never_enrolls(pool, monkeypatch):
    from backend.app.routers import crm_enhanced_documents as route

    await pool.execute("ALTER TABLE documents ADD COLUMN uploaded_by text")
    for key in ("verify_client_access", "_assert_document_drive_files", "invalidate_cache"):
        monkeypatch.setattr(route, key, AsyncMock())
    body = route.ClientArchiveDocumentCreate(
        file_id="archive-file-001", document_type="visa", file_name="D12.pdf", client_visible=False
    )
    result = await route.register_archive_document(
        42, body, pool, {"role": "admin", "email": "admin@example.test"}
    )
    assert not result["ocr_triggered"]
    assert not await pool.fetchval(
        "SELECT EXISTS(SELECT FROM crm_visa_ocr_jobs WHERE document_id=$1)", result["id"]
    )
    assert (
        await pool.fetchval("SELECT ocr_status FROM documents WHERE id=$1", result["id"])
        == "skipped"
    )
    assert not await jobs.claim(pool, 42, body.file_id, result["id"], manual=True)


@pytest.mark.parametrize("old_state", ["pending", None, "completed"])
@pytest.mark.parametrize(
    "change",
    [
        "file_name=file_name, document_type=document_type, document_category=document_category",
        "client_visible=true, file_name=file_name, document_type=document_type, document_category=document_category",
        "file_name='current stay.pdf'",
        "document_category='immigration'",
        "document_type='kitas'",
        "google_drive_file_url='https://drive.google.com/open?id=file-older-02'",
    ],
)
async def test_existing_dated_stay_is_not_a_new_link(pool, old_state, change):
    # Old linked permit, never enrolled. A normal save re-sends all three fields.
    async with pool.acquire() as c, c.transaction():
        await c.execute(ROLLBACK)
        await c.execute(
            """UPDATE documents SET document_type='KITAS', expiry_date='2027-01-05',
              ocr_status=$1, status=CASE WHEN $1::text='completed' THEN 'received' ELSE 'active' END,
              intake_proposal_id=CASE WHEN $1='completed' THEN 37 END WHERE id=2""",
            old_state,
        )
        await c.execute(MIGRATION)
        assert not await c.fetchval("SELECT true FROM crm_visa_ocr_jobs WHERE document_id=2")
        await c.execute("UPDATE documents SET " + change + " WHERE id=2")
        assert not await c.fetchval("SELECT true FROM crm_visa_ocr_jobs WHERE document_id=2")
        assert tuple(
            await c.fetchrow("SELECT expiry_date,ocr_status FROM documents WHERE id=2")
        ) == (date(2027, 1, 5), old_state)


@pytest.mark.parametrize(
    "before,after",
    [
        ("client_id=NULL", "client_id=42"),
        ("document_type='other'", "document_category='immigration'"),
        ("file_id=NULL", "file_id='file-older-02'"),
        ("status='received'", "intake_proposal_id=43,ocr_status='completed'"),
        ("family_member_id=NULL", "family_member_id=5"),
        ("content_hash=repeat('a',32)", "content_hash=repeat('b',32)"),
        ("file_id='file-replaced-20'", "file_id='file-older-02'"),
    ],
)
async def test_genuine_arrival_enrolls_once_even_with_an_expiry(pool, before, after):
    async with pool.acquire() as c, c.transaction():
        await c.execute(ROLLBACK)
        await c.execute("UPDATE documents SET expiry_date='2027-01-05'," + before + " WHERE id=2")
        await c.execute(MIGRATION)
        await c.execute("UPDATE documents SET " + after + " WHERE id=2")
    job = await jobs.claim(pool, 42, "file-older-02", 2)
    assert job and not job["manual"]
    assert not await pool.fetchval(
        "SELECT existing_expiry IS NOT NULL FROM crm_visa_ocr_jobs WHERE document_id=2"
    )
    await pool.execute("UPDATE documents SET client_visible=true," + after + " WHERE id=2")
    assert await jobs.claim(pool, 42, "file-older-02", 2) is None
    assert (
        await pool.fetchval("SELECT lease_token FROM crm_visa_ocr_jobs WHERE document_id=2")
        == job["token"]
    )


async def test_only_recovery_has_continuity_while_pending_or_in_review(pool):
    async with pool.acquire() as c, c.transaction():
        await c.execute(ROLLBACK)
        await c.execute("DELETE FROM crm_visa_ocr_jobs WHERE document_id=1")
        await c.execute(
            "UPDATE documents SET document_type='kitas', expiry_date='2027-01-05' WHERE id=1"
        )
        await c.execute(MIGRATION)
        await c.execute("""INSERT INTO documents(id,client_id,document_type,file_id,expiry_date)
               VALUES(3,42,'KITAS','file-third-03','2027-01-05')""")

    async def covered():
        return await pool.fetchval("""SELECT array_agg(d.id) FROM documents d
            JOIN crm_visa_ocr_jobs j ON j.document_id=d.id
            WHERE j.existing_expiry=crm_visa_ocr_expiry_binding(d)""")

    assert await covered() == [1]
    job = await jobs.claim(pool, 42, "file-first-01", 1)
    assert await jobs.finish(pool, job, None) == ("review", False)
    assert await covered() == [1]
    await pool.execute(
        "UPDATE documents SET document_category='immigration', file_name='stay.pdf' WHERE id=1"
    )
    assert await covered() == [1]
    assert (
        await pool.fetchval("SELECT status FROM crm_visa_ocr_jobs WHERE document_id=1") == "review"
    )
    await pool.execute("UPDATE documents SET expiry_date='2027-01-06' WHERE id=1")
    assert await covered() is None


@pytest.mark.parametrize(
    "binding", ["file_id='file-replaced-99'", "family_member_id=5", "content_hash=repeat('a',32)"]
)
async def test_recovery_cannot_cross_a_new_link(pool, binding):
    async with pool.acquire() as c, c.transaction():
        await c.execute(ROLLBACK)
        await c.execute("DELETE FROM crm_visa_ocr_jobs WHERE document_id=1")
        await c.execute(
            "UPDATE documents SET document_type='kitas', expiry_date='2027-01-05' WHERE id=1"
        )
        await c.execute(MIGRATION)
    job = await jobs.claim(pool, 42, "file-first-01", 1)
    await pool.execute("UPDATE documents SET " + binding + " WHERE id=1")
    assert await jobs.finish(pool, job, STAY) == ("superseded", False)
    assert tuple(
        await pool.fetchrow(
            "SELECT status,existing_expiry FROM crm_visa_ocr_jobs WHERE document_id=1"
        )
    ) == ("pending", None)


async def test_editor_does_not_cancel_a_staff_retry(pool):
    retry = await jobs.claim(pool, 42, "file-older-02", 2, manual=True)
    assert retry and retry["manual"]
    await pool.execute("""UPDATE documents SET client_visible=true, file_name=file_name,
        document_type=document_type, document_category=document_category WHERE id=2""")
    assert await jobs.claim(pool, 42, "file-older-02", 2) is None
    assert tuple(
        await pool.fetchrow("""SELECT lease_token, requested_snapshot FROM crm_visa_ocr_jobs
           WHERE document_id=2""")
    ) == (retry["token"], retry["snapshot"])
    assert await jobs.finish(pool, retry, STAY) == ("completed", True)


async def test_joined_upload_titles_agree_across_routing_and_profile(pool):
    from backend.services.crm.permit_label import permit_upload_bucket, resolve_permit_label

    families = (
        "VisitStayPermit",
        "StayPermit",
        "ElectronicStayPermit",
        "LimitedStayPermit",
        "PermanentStayPermit",
        "MultipleExitReEntryPermit",
        "ElectronicVisa",
        "ReEntryPermit",
        "IzinMasukKembali",
        "IzinTinggalTetap",
        "IzinTinggalKunjungan",
        "KartuIjinTinggalTerbatas",
        "ITK",
        "KITAS",
        "MERP",
        "ITAP",
        "IMK",
        "Visa",
        "EVoa",
        "InvestorITK",
        "WorkingKITAP",
        "VisitVisa",
        "VisaKunjungan",
        "VisaOnArrival",
        "ResidencePermit",
        "KartuVisaTinggalTerbatas",
        "VisaTinggalTetap",
    )
    titles = [
        title
        for marker in families
        for token in ("D12", "E28A", "D122B15")
        for title in (token + marker, marker + token, marker)
    ]
    for filename in (True, False):
        names = ["copy_" + s + ".pdf" if filename else s for s in titles]
        matches = await pool.fetch(
            """SELECT name,crm_visa_ocr_signal(name,$1) AS recognized
               FROM unnest($2::text[]) AS src(name)""",
            filename,
            names,
        )
        assert all(r["recognized"] for r in matches)
        assert not [name for name in names if not permit_upload_bucket(name, filename=filename)]

    await pool.execute("""INSERT INTO documents(id, client_id, document_type, file_id)
                           VALUES (3,42,'D12StayPermit','file-third-03')""")
    job = await jobs.claim(pool, 42, "file-third-03", 3)
    assert await jobs.finish(pool, job, STAY) == ("completed", True)
    raw = await pool.fetchval("SELECT ocr_extracted_data FROM documents WHERE id=3")
    label = resolve_permit_label(
        "D12StayPermit", json.loads(raw), catalogue={"D12": "Pre-Investment"}
    )
    assert label and (label["permit_code"], label["permit_family"]) == ("D12", "itk")


@pytest.mark.parametrize("state", ["pending", "leased", "review"])
async def test_recovery_binds_existing_expiry_without_restarting_work(pool, state):
    async with pool.acquire() as c, c.transaction():
        await c.execute(ROLLBACK)
        await c.execute("""UPDATE documents SET expiry_date='2027-01-06',document_type='KITAS' WHERE id=1;
                            DELETE FROM crm_visa_ocr_jobs""")
    retry = await jobs.claim(pool, 42, "file-first-01", 1, manual=True)
    assert retry
    if state != "leased":
        await pool.execute(
            "UPDATE crm_visa_ocr_jobs SET status=$1, lease_token=NULL WHERE document_id=1", state
        )
    check = "SELECT status, lease_token, requested_snapshot, available_at, attempts FROM crm_visa_ocr_jobs WHERE document_id=1"
    before = await pool.fetchrow(check)
    async with pool.acquire() as c, c.transaction():
        await c.execute(MIGRATION)
    assert await pool.fetchrow(check) == before
    assert await pool.fetchval("""SELECT j.existing_expiry=crm_visa_ocr_expiry_binding(d)
               FROM crm_visa_ocr_jobs j JOIN documents d ON j.document_id=d.id WHERE d.id=1""")
    assert await pool.fetchval("SELECT count(*) FROM crm_visa_ocr_jobs") == 1


@pytest.mark.parametrize("state", [None, "pending", "completed"])
@pytest.mark.parametrize(
    "title,filename,corrected",
    [
        ("Dependent KITAS", "scan.pdf", "KITAS"),
        ("Retirement KITAS", "scan.pdf", "KITAS"),
        ("KITAS", "Surat KITAS.pdf", "KITAS"),
        ("KITAP", "KITAP letter.pdf", "KITAP"),
        ("ITK", "ITK request.pdf", "ITK"),
    ],
)
async def test_correcting_an_old_caption_is_not_a_new_association(
    pool, state, title, filename, corrected
):
    async with pool.acquire() as conn, conn.transaction():
        await conn.execute(ROLLBACK)
        await conn.execute(
            """UPDATE documents SET expiry_date='2027-01-05',document_type=$1,file_name=$2,
            ocr_status=$3, intake_proposal_id=CASE WHEN $3::text='completed' THEN 11 END,
            status=CASE WHEN $3='completed' THEN 'received' ELSE 'active' END WHERE id=2""",
            title,
            filename,
            state,
        )
        await conn.execute(MIGRATION)
        assert not await conn.fetchval(
            "SELECT crm_visa_ocr_candidate(d) FROM documents d WHERE id=2"
        )
        await conn.execute(
            """UPDATE documents SET document_type=$1, file_name='permit.pdf',
             document_category='immigration' WHERE id=2""",
            corrected,
        )
        assert await conn.fetchval("SELECT crm_visa_ocr_candidate(d) FROM documents d WHERE id=2")
        assert not await conn.fetchval("SELECT true FROM crm_visa_ocr_jobs WHERE document_id=2")
        assert await conn.fetchval("SELECT expiry_date FROM documents WHERE id=2") == date(
            2027, 1, 5
        )
