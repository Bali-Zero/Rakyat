"""Persisted Drive reservation and client-document link across failed/concurrent deliveries."""

import asyncio
import json
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
import pytest

from backend.services.crm import issued_visa_delivery as service


@pytest.mark.asyncio
async def test_lost_upload_and_concurrent_replays_share_one_document(monkeypatch):
    dsn = os.environ.get("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    if url.hostname not in ("127.0.0.1", "localhost", "::1") or "test" not in url.path:
        pytest.skip("Requires a local disposable test database")
    schema = "issued_visa_test_" + uuid4().hex
    admin = await asyncpg.connect(dsn)
    await admin.execute(f"CREATE SCHEMA {schema}")
    pool = None
    try:
        pool = await asyncpg.create_pool(
            dsn, min_size=1, max_size=4, server_settings={"search_path": schema}
        )
        async with pool.acquire() as c:
            await c.execute("""
                CREATE TABLE clients(id integer PRIMARY KEY);
                CREATE TABLE practices(id integer PRIMARY KEY);
                CREATE TABLE practice_delivery_fingerprints(practice_id int, sha256 text, slot_key text DEFAULT 'electronic_visa');
                CREATE TABLE visa_records(practice_id int, visa_number text);
                CREATE TABLE client_family_members(id integer PRIMARY KEY);
                CREATE TABLE documents(id serial PRIMARY KEY,client_id int,family_member_id int,practice_id int,
                  document_type text,document_category text,file_name text,storage_type text,file_id text,
                  file_url text,google_drive_file_url text,content_hash text,mime_type text,status text,
                  client_visible boolean,uploaded_by text,uploaded_source text,intake_idempotency_key text UNIQUE,
                  issue_date date,ocr_extracted_data jsonb,deleted_at timestamptz,is_archived boolean,updated_at timestamptz);
                INSERT INTO clients VALUES(1);
            """)
            path = (
                Path(__file__).resolve().parents[2]
                / "db/migrations_v2/444_issued_visa_receipts.sql"
            )
            await c.execute(path.read_text().split("-- === ROLLBACK ===")[0])
        # Exercise the real PostgreSQL expression under C collation against Python split.
        whitespace = [chr(i) for i in range(0x3100) if chr(i).isspace()]
        samples = [ch + "VISA" + ch + ch + "TEST" + ch for ch in whitespace]
        for compact in (False, True):
            stmt = f"SELECT {service.sql_normalized('sample', remove_spaces=compact)} n FROM unnest($1::text[]) x(sample)"
            normalized = [
                r["n"]
                for r in await pool.fetch(
                    stmt.replace("coalesce(sample,'')", "coalesce(sample COLLATE \"C\",'')"),
                    samples,
                )
            ]
            assert normalized == [
                ("".join(s.split()) if compact else " ".join(s.split())).upper() for s in samples
            ]
        drive = MagicMock()
        drive.service.files.return_value.generateIds.return_value.execute.return_value = {
            "ids": ["fixture-file"]
        }
        monkeypatch.setattr(service, "ServiceAccountDriveService", lambda **_: drive)
        monkeypatch.setattr(service, "destination", AsyncMock(return_value="fixture-folder"))
        monkeypatch.setattr(service, "resolve_live", AsyncMock(return_value=None))
        monkeypatch.setattr(service, "existing_drive_pdf", AsyncMock(return_value=None))
        data = b"%PDF-fixture"
        stored = {}

        async def upload(_, receipt, content):
            assert receipt["sha256"] == service.digest(content)
            if not stored:
                stored[receipt["file_id"]] = {"name": "document.pdf", "md5Checksum": "a" * 32}
                raise TimeoutError("Upload acknowledgement lost")
            return stored[receipt["file_id"]]

        monkeypatch.setattr(service, "store_original", upload)
        req = SimpleNamespace(
            client_id=1, family_member_id=None, practice_id=None, action="archive_only", apply=True
        )
        g = dict(
            name="TEST HOLDER",
            birth_date="1990-01-02",
            visa_type="C1",
            issue_date="2025-11-02",
            visa_number="VISA-TEST",
            reference="REFERENCE-TEST",
            passport="TESTPASSPORT",
        )

        async def apply():
            return await service.reconcile(pool, req, data, g, "fixture")

        # A failed first upload must not latch a practice whose evidence later changes.
        req.practice_id = 88
        with pytest.raises(TimeoutError):
            await apply()
        assert await pool.fetchval("SELECT practice_id FROM issued_visa_receipts") is None
        req.practice_id = None
        assert await pool.fetchval("SELECT count(*) FROM issued_visa_receipts") == 1
        assert await pool.fetchval("SELECT count(*) FROM documents") == 0
        a, b = await asyncio.gather(apply(), apply())
        assert a == b and a["outcome"] == "archived"
        assert await pool.fetchval("SELECT count(*) FROM documents") == 1
        doc = await pool.fetchrow("SELECT client_visible,ocr_extracted_data FROM documents")
        assert (
            not doc["client_visible"]
            and json.loads(doc["ocr_extracted_data"])["raw_response"]["visa_number"] == "VISA-TEST"
        )
        assert len(stored) == 1
        await pool.execute(
            "INSERT INTO practice_delivery_fingerprints VALUES(44,$1)", service.digest(data)
        )
        with pytest.raises(service.Hold, match="other_recorded_practice"):
            await apply()
        assert await pool.fetchval("SELECT count(*) FROM documents") == 1
        # A populated final slot and the durable reservation must identify the very same file.
        await pool.execute("DELETE FROM practice_delivery_fingerprints WHERE practice_id=44")
        persisted_id = await pool.fetchval("SELECT id FROM documents")
        monkeypatch.setattr(
            service, "slot_snapshot", AsyncMock(return_value={"file_id": "fixture-file"})
        )
        monkeypatch.setattr(
            service, "verified_slot", AsyncMock(return_value=(persisted_id, "b" * 64))
        )
        for applying in (False, True):
            req.apply = applying
            with pytest.raises(service.Hold, match="receipt_conflicts_with_final_slot"):
                await apply()
        assert await pool.fetchval("SELECT count(*) FROM documents") == 1
    finally:
        if pool:
            await pool.close()
        await admin.execute(f"DROP SCHEMA {schema} CASCADE")
        await admin.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("collation", ['COLLATE "C"', ""])
async def test_real_name_discovery_matches_python_for_non_ascii_cards(collation):
    dsn = os.environ.get("TEST_DATABASE_URL", "")
    target = urlsplit(dsn)
    if target.hostname not in ("127.0.0.1", "localhost", "::1") or "test" not in target.path:
        pytest.skip("Requires a local disposable test database")
    conn = await asyncpg.connect(dsn)
    try:
        await conn.execute(f"""
            CREATE TEMP TABLE clients(id int, full_name text {collation}, passport_number text,
                passport_expiry date, date_of_birth date, birth_date date, passport_ocr_data jsonb, deleted_at timestamptz);
            CREATE TEMP TABLE client_family_members(client_id int, id int,full_name text {collation},
                passport_number text,passport_expiry date,date_of_birth date);
        """)
        for name in ("Großmann", "Müller", "Grossmann", "Ipek", "E\u0301lodie"):
            canonical = service.normalized(name)
            await conn.execute("TRUNCATE clients")
            await conn.execute(
                "INSERT INTO clients(id,full_name,passport_number,date_of_birth) VALUES (1,$1,'TESTA0001','1990-01-02'),(2,$2,NULL,NULL),(3,$3,NULL,NULL)",
                canonical,
                name,
                "Étranger",
            )
            req = service.Instruction(
                group_hash="a" * 64,
                client_id=1,
                action="archive_only",
                apply=False,
                file_content="test",
            )
            g = dict(name=canonical, passport="TESTA0001", birth_date="1990-01-02")
            owner, possible, competitors = await service.verified_subject(conn, req, g, None)
            assert owner == (1, None) and possible == competitors == {(1, None), (2, None)}
    finally:
        await conn.close()
