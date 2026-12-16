"""Exercise the optical path through the same Drive, lease and PostgreSQL settlement."""

import json
from unittest.mock import AsyncMock

import pytest

from backend.services.crm import visa_optical as optical
from backend.services.documents import visa_ocr_jobs as jobs
from backend.tests.db.test_permit_evidence_pg import pool as pool
from backend.tests.unit.routers.test_issued_stay_permits import pdf
from backend.tests.unit.services.crm.test_visa_optical import image_data, scan_grant, scan_stay


def observe(monkeypatch, content, mime, rows, *, second=None, rc=0, changed=False):
    drive = AsyncMock()
    meta = {
        "id": "file-first-01",
        "mimeType": mime,
        "size": len(content),
        "trashed": False,
        "headRevisionId": "v1",
    }
    drive.get_file_metadata.side_effect = [
        meta,
        dict(meta, headRevisionId="v2" if changed else "v1"),
    ]
    drive.download_file_content.return_value = content
    monkeypatch.setattr(jobs, "ServiceAccountDriveService", lambda: drive)
    process = AsyncMock()
    process.returncode = rc
    process.communicate.return_value = (
        json.dumps(["\n".join(rows), "\n".join(second or rows)]).encode(),
        None,
    )
    spawn = AsyncMock(return_value=process)
    monkeypatch.setattr(optical.asyncio, "create_subprocess_exec", spawn)
    return spawn


@pytest.mark.parametrize(
    "fmt,mime", [("PNG", "image/png"), ("JPEG", "image/jpeg"), ("PDF", "application/pdf")]
)
@pytest.mark.parametrize(
    "kind,code",
    [("itk", "D122B15"), ("itas", "E28A2C11"), ("itap", "E28A"), ("imk", "E28A"), ("evisa", "D12")],
)
async def test_real_lease_applies_verified_observations(pool, monkeypatch, fmt, mime, kind, code):
    await pool.execute("""UPDATE documents SET intake_proposal_id=11,status='received',
      ocr_status='completed',ocr_extracted_data='{"receipt":{"source":"intake"}}' WHERE id=1""")
    rows = scan_grant() if kind == "evisa" else scan_stay(kind, code)
    spawn = observe(monkeypatch, image_data(fmt), mime, rows)
    result = await jobs.process_one(pool)
    assert result["status"] == "completed"
    spawn.assert_awaited_once()
    assert await jobs.claim(pool) is None
    data = await pool.fetchrow(
        """SELECT ocr_extracted_data,expiry_date FROM documents WHERE id=1"""
    )
    saved = json.loads(data["ocr_extracted_data"])
    assert saved["receipt"] == {"source": "intake"}
    evidence = saved["raw_response"]
    assert evidence["permit_kind"] == kind and evidence["visa_index"] == code
    assert evidence["visa_number"] and evidence["sponsor"] and evidence["permit_address"]
    if kind == "evisa":
        assert data["expiry_date"] is None and evidence["entry_deadline"] == "2027-12-01"
    if kind == "itas":
        assert (
            evidence["reentry_expiry_date"] == "2027-01-31"
            and str(data["expiry_date"]) == "2027-05-14"
        )
    expected = None if kind in ("evisa", "imk") else ("D12" if kind == "itk" else "E28A")
    assert await pool.fetchval("SELECT current_visa_type FROM clients") == expected


@pytest.mark.parametrize(
    "risk",
    [
        "changed",
        "passport",
        "disagree",
        "extra",
        "invalid",
        "missing_engine",
        "native",
        "ambiguous",
        "serial_five",
        "serial_s",
        "joined_letters",
        "split_letter",
    ],
)
async def test_adverse_readings_cannot_change_document_fields(pool, monkeypatch, risk):
    if risk == "passport":
        await pool.execute("UPDATE clients SET passport_number='OTHER'")
    serials = {
        "ambiguous": "2CO7BX8826-R",
        "serial_five": "2C57AG7676-R",
        "serial_s": "2CS7AG7676-R",
        "joined_letters": "2CWAUV747-U",
        "split_letter": "2CVVAUV747-U",
    }
    rows = scan_stay(number=serials[risk]) if risk in serials else scan_stay()
    if risk == "extra":
        rows.append("DATE OF ISSUE : 01/01/2027")
    native = risk == "native"
    content = pdf(scan_stay() + ["UNDISCLOSED EXTRA INFO"]) if native else image_data()
    spawn = observe(
        monkeypatch,
        content,
        "application/pdf" if native else "image/png",
        rows,
        second=scan_stay("itk", "C1") if risk == "disagree" else None,
        rc={"invalid": 2, "missing_engine": 3}.get(risk, 0),
        changed=risk == "changed",
    )
    result = await jobs.process_one(pool)
    assert result["status"] == ("pending" if risk == "missing_engine" else "review")
    assert spawn.await_count == int(not native)
    assert await pool.fetchval("SELECT current_visa_type FROM clients") is None
    assert await pool.fetchval(
        "SELECT ocr_extracted_data IS NULL AND expiry_date IS NULL FROM documents WHERE id=1"
    )
