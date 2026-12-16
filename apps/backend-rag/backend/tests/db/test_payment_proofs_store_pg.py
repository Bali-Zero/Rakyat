"""Payment-proof store against a disposable PostgreSQL schema and a counted fake Drive (synthetic data)."""

import base64
import hashlib
import os
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
import pytest

from backend.services.accounting import payment_proofs as proofs
from backend.tests.fixtures.prod_shaped_pool import init_prod_shaped_connection

MIGRATIONS = Path(__file__).parents[2] / "db" / "migrations_v2"
PNG = b"\x89PNG\r\n\x1a\n" + b"synthetic proof bytes"
FOLDER = "folder-1"


class FakeDrive:
    def __init__(self):
        self.files: dict[str, dict] = {}
        self.uploads = 0
        self.fail_next_upload = False

    async def find_file(self, name, parent):
        return next(
            (f for f in self.files.values() if f["name"] == name and f["parent"] == parent), None
        )

    async def upload_file_to_folder(self, folder, data, name, mime, app_properties=None, **_):
        if self.fail_next_upload:
            self.fail_next_upload = False
            raise RuntimeError("synthetic drive failure")
        self.uploads += 1
        meta = {
            "id": f"f{self.uploads}",
            "name": name,
            "parent": folder,
            "data": data,
            "props": app_properties,
        }
        self.files[meta["id"]] = meta
        return meta

    async def get_file_metadata(self, file_id, checksums=False):
        f = self.files[file_id]
        return {
            "id": file_id, "trashed": False, "parents": [f["parent"]], "size": str(len(f["data"])),
            "md5Checksum": hashlib.md5(f["data"], usedforsecurity=False).hexdigest(),
        }  # fmt: skip


def proof(**over) -> proofs.Proof:
    body = {
        "group_hash": "a" * 64,
        "source_sha256": hashlib.sha256(PNG).hexdigest(),
        "source_message_id": 7,
        "posted_at": "2026-12-01T10:00:00+08:00",
        "poster": {"name": "Sender A", "phone": "+620000000001", "email": None},
        "caption": [{"seconds": 3, "text": "synthetic caption 1", "attached": True}],
        "file_mime": "image/png",
        "file_content": base64.b64encode(PNG).decode(),
    }
    body.update(over)
    return proofs.Proof.model_validate(body)


@pytest.fixture
async def pool():
    dsn = os.getenv("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    if url.hostname not in ("localhost", "127.0.0.1", "::1") or "test" not in url.path:
        pytest.skip("Requires a local disposable test database")
    schema = "payment_proofs_test_" + uuid4().hex
    admin = await asyncpg.connect(dsn)
    p = None
    try:
        await admin.execute(f"CREATE SCHEMA {schema}")
        p = await asyncpg.create_pool(
            dsn,
            min_size=1,
            max_size=4,
            init=init_prod_shaped_connection,
            statement_cache_size=0,
            server_settings={"search_path": schema},
        )
        await p.execute("CREATE TABLE bank_transactions (id BIGSERIAL PRIMARY KEY)")
        for name in ("471_payment_proofs.sql", "476_payment_proof_suggestion.sql"):
            await p.execute((MIGRATIONS / name).read_text().split("-- === ROLLBACK ===")[0])
        yield p
    finally:
        if p:
            await p.close()
        await admin.close()


async def rows(pool):
    return await pool.fetch("SELECT * FROM payment_proofs")


@pytest.mark.asyncio
async def test_migration_constraints_and_the_to_link_index(pool):
    assert {r["indexname"] for r in await pool.fetch("SELECT indexname FROM pg_indexes WHERE schemaname = current_schema()")} >= {
        "idx_payment_proofs_to_link", "idx_payment_proofs_link_invoice", "idx_payment_proofs_link_bank_txn",
    }  # fmt: skip
    cols = {
        r["column_name"]
        for r in await pool.fetch(
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'payment_proofs' AND table_schema = current_schema()"
        )
    }
    assert {"capture_section", "delivery_mode", "link_version"} <= cols
    assert not cols & {"amount", "currency", "kind", "ocr_text", "company", "payer"}
    base = "INSERT INTO payment_proofs (source_sha256, source_message_id, group_key, posted_at, file_mime, file_size, file_md5{}) VALUES ('{}', 1, '{}', now(), 'image/png', 1, '{}'{})"
    ok = "a" * 64
    for bad in (
        base.format("", "x", "tax", "b" * 32, ""),
        base.format("", ok, "other", "b" * 32, ""),
        base.format(", capture_section", ok, "tax", "b" * 32, ", 'maybe'"),
        base.format(", delivery_mode", ok, "tax", "b" * 32, ", 'later'"),
    ):
        with pytest.raises(asyncpg.CheckViolationError):
            await pool.execute(bad)
    await pool.execute(base.format("", ok, "tax", "b" * 32, ""))
    row = (await rows(pool))[0]
    assert (
        row["capture_section"],
        row["delivery_mode"],
        row["drive_file_id"],
        row["link_invoice_id"],
        row["link_bank_txn_id"],
    ) == ("proof", "live", None, None, None)


@pytest.mark.asyncio
async def test_happy_path_resend_and_conflict(pool):
    drive = FakeDrive()

    async def get_drive():
        return drive

    p = proof()
    first = await proofs.ingest(pool, get_drive, FOLDER, p, PNG, "tax")
    assert first["outcome"] == "stored"
    again = await proofs.ingest(pool, get_drive, FOLDER, p, PNG, "tax")
    assert again == {"outcome": "already_stored", "proof_id": first["proof_id"]}
    (row,) = await rows(pool)
    assert drive.uploads == 1 and list(drive.files.values())[0]["name"] == f"{p.source_sha256}.png"
    assert list(drive.files.values())[0]["props"] == {"nz_payment_proof": p.source_sha256}
    assert (
        row["drive_file_id"] == "f1"
        and row["link_invoice_id"] is None
        and row["link_bank_txn_id"] is None
    )
    assert row["caption"] == [{"seconds": 3, "text": "synthetic caption 1", "attached": True}]
    assert await pool.fetchval("SELECT jsonb_typeof(caption) FROM payment_proofs") == "array"
    other = proof(caption=[{"seconds": 4, "text": "synthetic caption 2", "attached": False}])
    with pytest.raises(proofs.Conflict):
        await proofs.ingest(pool, get_drive, FOLDER, other, PNG, "tax")
    assert len(await rows(pool)) == 1 and drive.uploads == 1
    backfill = proof(delivery_mode="backfill")
    assert (await proofs.ingest(pool, get_drive, FOLDER, backfill, PNG, "tax"))[
        "outcome"
    ] == "already_stored"


@pytest.mark.asyncio
async def test_drive_failure_keeps_the_reservation_and_the_retry_stores_one_file(pool):
    drive = FakeDrive()
    drive.fail_next_upload = True

    async def get_drive():
        return drive

    p = proof()
    with pytest.raises(proofs.Unavailable):
        await proofs.ingest(pool, get_drive, FOLDER, p, PNG, "tax")
    (row,) = await rows(pool)
    assert row["drive_file_id"] is None
    done = await proofs.ingest(pool, get_drive, FOLDER, p, PNG, "tax")
    assert done["outcome"] == "stored" and drive.uploads == 1 and len(drive.files) == 1
    assert (await rows(pool))[0]["drive_file_id"] == "f1"


@pytest.mark.asyncio
async def test_a_file_already_in_the_folder_is_adopted_not_uploaded_twice(pool):
    drive = FakeDrive()
    p = proof()
    await drive.upload_file_to_folder(FOLDER, PNG, f"{p.source_sha256}.png", "image/png")

    async def get_drive():
        return drive

    assert (await proofs.ingest(pool, get_drive, FOLDER, p, PNG, "tax"))["outcome"] == "stored"
    assert drive.uploads == 1


@pytest.mark.asyncio
async def test_a_file_whose_bytes_changed_is_not_accepted(pool):
    drive = FakeDrive()
    p = proof()
    await drive.upload_file_to_folder(FOLDER, b"other bytes", f"{p.source_sha256}.png", "image/png")

    async def get_drive():
        return drive

    with pytest.raises(proofs.Unavailable):
        await proofs.ingest(pool, get_drive, FOLDER, p, PNG, "tax")
    assert (await rows(pool))[0]["drive_file_id"] is None


@pytest.mark.asyncio
async def test_an_empty_caption_is_stored_as_an_array_under_the_production_codec(pool):
    drive = FakeDrive()

    async def get_drive():
        return drive

    done = await proofs.ingest(pool, get_drive, FOLDER, proof(caption=[]), PNG, "tax")
    assert done["outcome"] == "stored"
    assert await pool.fetchval("SELECT jsonb_typeof(caption) FROM payment_proofs") == "array"
