"""Production schema profile projection on disposable PostgreSQL."""

import json
from datetime import date
from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio

from backend.app.routers import crm_enhanced as route
from backend.services.documents import visa_ocr_jobs as jobs
from backend.tests.db.test_permit_evidence_pg import STAY
from backend.tests.db.test_permit_evidence_pg import pool as pool


@pytest_asyncio.fixture
async def read_profile(pool, monkeypatch):
    # Exercise the real documents and catalogue queries. Stub unrelated modules.
    await pool.execute("""ALTER TABLE documents ADD COLUMN fiscal_year int, ADD COLUMN fiscal_period text,
        ADD COLUMN uploaded_source text;
        CREATE TABLE issued_visa_receipts(document_id int,file_id text,client_id int,family_member_id int);""")
    monkeypatch.setattr(route, "today_wita", lambda: date(2026, 12, 17))
    monkeypatch.setattr(route, "verify_client_access", AsyncMock())
    connection = AsyncMock()
    connection.fetchrow.return_value = {"id": 42, "status": "lead"}
    proxy = MagicMock()
    proxy.acquire.return_value.__aenter__.return_value = connection

    async def read(sql, *args):
        if "FROM documents d" in sql or "FROM visa_types" in sql:
            return await pool.fetch(sql, *args)
        return [{"id": 5, "full_name": "SAMPLE"}] if "FROM client_family_members" in sql else []

    connection.fetch.side_effect = read

    async def profile():
        result = await route.get_client_profile(42, pool=proxy, current_user={"role": "admin"})
        assert result["attention_error"] is None
        connection.execute.assert_not_awaited()
        return result

    return profile


@pytest.mark.parametrize(
    ("kind", "family"),
    [("itk", "itk"), ("itas", "kitas"), ("itap", "kitap"), ("imk", "merp"), ("evisa", "evisa")],
)
async def test_profile_projects_the_enrolled_row_without_starting_work(
    pool, read_profile, kind, family
):
    await pool.execute("""        UPDATE documents SET document_type='other',document_category='immigration' WHERE id=1;
        UPDATE crm_visa_ocr_jobs SET available_at=now()-interval '12 minutes';""")

    async def profile(doc_id=1):
        result = await read_profile()
        return next(d for d in result["documents"] if d["id"] == doc_id)

    await pool.execute(
        "UPDATE documents SET document_type='visa', file_name='D12_permohonan.pdf' WHERE id=2"
    )
    supporting = await profile(2)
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


@pytest.mark.parametrize("holder", [None, 5])
@pytest.mark.parametrize("caption", ["E28A", "Visa E28A", "E28A2C11", "visa"])
@pytest.mark.parametrize("job", ["pending", "review"])
async def test_passive_profile_exposes_the_prior_stay_role_once(
    pool, read_profile, holder, caption, job
):
    await pool.execute("""        UPDATE documents SET document_category='immigration',document_type='other',file_name='photo.jpg',expiry_date='2028-05-05' WHERE id=1;
        UPDATE documents SET expiry_date='2026-12-17',ocr_status='completed' WHERE id=2;
        INSERT INTO documents(id,client_id,document_type,file_id,ocr_status,expiry_date,issue_date)
        VALUES(3,42,'e_visa','file-third-03','completed','2027-01-10','2026-12-01');""")
    await pool.execute("UPDATE documents SET family_member_id=$1", holder)
    await pool.execute("UPDATE crm_visa_ocr_jobs SET status=$1", job)
    await pool.execute(
        "UPDATE documents SET document_type=$1,ocr_extracted_data=$2 WHERE id=2",
        caption,
        json.dumps({"raw_response": {"visa_type": "E28A"}}) if caption == "visa" else None,
    )
    await pool.execute(
        "UPDATE documents SET ocr_extracted_data=$1 WHERE id=3",
        json.dumps(
            {
                "raw_response": {
                    "permit_kind": "evisa",
                    "visa_index": "E28A",
                    "visa_type": "E28A",
                    "entry_deadline": "2027-01-10",
                }
            }
        ),
    )

    for _ in range(2):
        response = await read_profile()
        (alert,) = response["attention"]
        assert alert["document_id"] == 2 and alert["days"] == 0 and alert["code"] == "E28A"
        assert alert["subject_id"] == holder
        docs = {d["id"]: d for d in response["documents"]}
        assert docs[2]["permit_date_role"] == "stay" and docs[2]["permit_code"] == "E28A"
        assert docs[3]["permit_date_role"] == "entry" and docs[3]["entry_deadline"] == "2027-01-10"
        assert not docs[1].get("permit_date_role") and docs[1]["permit_tracked"]
        assert all(
            not d.get("permit_preexisting_expiry") and "ocr_extracted_data" not in d
            for d in docs.values()
        )
    assert [
        tuple(r)
        for r in await pool.fetch("SELECT document_id,status,attempts FROM crm_visa_ocr_jobs")
    ] == [(1, job, 0)]


@pytest.mark.parametrize("stage", ["pending", "leased", "review"])
async def test_tracked_upload_does_not_promote_an_unconfirmed_intake_result(
    pool, read_profile, stage
):
    await pool.execute(
        """        UPDATE documents SET status='received', intake_proposal_id=11,ocr_status='completed',expiry_date='2027-01-06' WHERE id=1;"""
    )
    await pool.execute(
        "UPDATE documents SET ocr_extracted_data=$1 WHERE id=1",
        json.dumps(
            {
                "raw_response": {
                    "permit_kind": "itas",
                    "visa_type": "E28A",
                    "visa_index": "E28A",
                    "visa_number": "TEST-OLD",
                    "permit_address": "SYNTHETIC",
                    "sponsor": "SAMPLE",
                }
            }
        ),
    )
    await pool.execute(
        "UPDATE crm_visa_ocr_jobs SET status=$1, lease_token=CASE WHEN $1='leased' THEN gen_random_uuid() END",
        stage,
    )

    result = await read_profile()
    row = next(d for d in result["documents"] if d["id"] == 1)
    assert row["permit_tracked"]
    assert (
        not {"permit_kind", "permit_date_role", "permit_address", "permit_sponsor", "permit_number"}
        & row.keys()
    )
    assert not result["attention"]


@pytest.mark.parametrize("automatic", [True, False])
@pytest.mark.parametrize("holder", [None, 5])
async def test_completed_intake_receipt_survives_manual_review(
    pool, read_profile, automatic, holder
):
    payload = {
        "auto_triggered": automatic,
        "raw_response": {
            "permit_kind": "itas",
            "visa_type": "E28A",
            "visa_index": "E28A",
            "visa_number": "SAMPLE012",
            "issue_date": "2026-11-01",
            "expiry_date": "2026-12-19",
        },
    }
    await pool.execute(
        """UPDATE documents SET status='received',intake_proposal_id=9,ocr_status='completed',
        ocr_extracted_data=$1,expiry_date='2026-12-19',issue_date='2026-11-01',family_member_id=$2
        WHERE id=1""",
        json.dumps(payload),
        holder,
    )
    await pool.execute("UPDATE crm_visa_ocr_jobs SET status='completed' WHERE document_id=1")
    retry = await jobs.claim(pool, 42, "file-first-01", 1, manual=True)
    assert retry and retry["manual"]
    for pending in (True, False):
        if not pending:
            assert await jobs.finish(pool, retry, {}) == ("review", False)
        result = await read_profile()
        row = next(d for d in result["documents"] if d["id"] == 1)
        assert row["permit_reading"] is pending and row["ocr_status"] == "completed"
        assert row["permit_kind"] == "itas" and row["permit_code"] == "E28A"
        assert row["permit_date_role"] == "stay" and row["permit_number"] == "SAMPLE012"
        (alert,) = result["attention"]
        assert alert["document_id"] == 1 and alert["days"] == 2 and alert["subject_id"] == holder
    assert (
        json.loads(await pool.fetchval("SELECT ocr_extracted_data FROM documents WHERE id=1"))
        == payload
    )


@pytest.mark.parametrize("holder", [None, 5])
async def test_legacy_index_controls_both_the_display_and_the_reminder(pool, read_profile, holder):
    # A competing old caption cannot supply a different product for the alert.
    await pool.execute("""UPDATE documents SET document_type='e-Visa ITK',
        created_at='2026-11-02',issue_date='2026-11-02',expiry_date='2026-12-25'
        WHERE id=2;
        INSERT INTO documents(id,client_id,document_type,file_id,ocr_status,expiry_date,issue_date)
        VALUES(3,42,'e-Visa','file-third-03','completed','2026-12-26','2026-10-01');""")
    await pool.execute("UPDATE documents SET family_member_id=$1", holder)

    async def project(caption, **raw):
        await pool.execute(
            "UPDATE documents SET document_type=$1,ocr_extracted_data=$2 WHERE id=3",
            caption,
            json.dumps({"raw_response": {**raw, "ignored": "RAW_OCR_SENTINEL"}}),
        )
        result = await read_profile()
        assert "RAW_OCR_SENTINEL" not in str(result)
        docs = {d["id"]: d for d in result["documents"]}
        assert docs[2]["permit_date_role"] == "itk"
        return docs[3], result["attention"]

    row, alerts = await project("e-Visa", visa_type="Visit Visa (C1)", visa_index="E28A")
    assert row["permit_code"] == "E28A" and row["permit_date_role"] == "entry"
    assert not alerts

    row, (alert,) = await project("visa", visa_index="E28A")
    assert row["permit_code"] == alert["code"] == "E28A"
    assert row["permit_date_role"] == "stay" and "permit_kind" not in row
    assert (alert["document_id"], alert["subject_id"], alert["days"]) == (3, holder, 9)

    row, (alert,) = await project(
        "e-Visa", permit_kind="evisa", visa_index="D12", permit_address=" \t "
    )
    assert "permit_address" not in row
    assert row["permit_date_role"] == "entry" and row["permit_code"] == "D12"
    assert (alert["document_id"], alert["subject_id"], alert["days"]) == (2, holder, 8)

    row, alerts = await project("IMK", permit_kind="imk", visa_index="D12", permit_address=" TEST ")
    assert row["permit_address"] == "TEST" and row["permit_date_role"] == "reentry"
    assert not alerts


@pytest.mark.parametrize("kind,key", [("evisa", "entry_deadline"), ("itas", "reentry_expiry_date")])
async def test_no_blank_permit_dates(pool, read_profile, kind, key):
    for value in (" \t ", " 2027-10-15 "):
        raw = {"permit_kind": kind, "visa_index": "E28A", key: value}
        await pool.execute(
            "UPDATE documents SET ocr_status='completed',ocr_extracted_data=$1 WHERE id=2",
            json.dumps({"raw_response": raw}),
        )
        doc = next(d for d in (await read_profile())["documents"] if d["id"] == 2)
        assert doc["permit_kind"] == kind
        if value.strip():
            assert doc[key] == value.strip()
        else:
            assert key not in doc


@pytest.mark.parametrize("holder", [None, 5])
async def test_profile_and_alerts_share_the_same_trust_decision(pool, read_profile, holder):
    await pool.execute("""INSERT INTO visa_types(code,name) VALUES('BRIDGING','Sample product') ON CONFLICT DO NOTHING;
        UPDATE documents SET document_type='KITAS E28A', issue_date='2026-11-02', expiry_date='2026-12-22' WHERE id=2;
        INSERT INTO documents(id,client_id,document_type,file_id,ocr_status,expiry_date,issue_date)
        VALUES(3,42,'BRIDGING','file-third-03','completed','2027-08-01','2026-10-01');""")
    await pool.execute("UPDATE documents SET family_member_id=$1", holder)

    async def project(title, kind, **extra):
        raw = {
            "permit_kind": kind,
            "permit_address": " SAMPLE ",
            "entry_deadline": "2027-08-01",
            **extra,
        }
        await pool.execute(
            "UPDATE documents SET document_type=$1,document_category='immigration',ocr_extracted_data=$2 WHERE id=3",
            title,
            json.dumps({"raw_response": raw}),
        )
        profile = await read_profile()
        row = next(d for d in profile["documents"] if d["id"] == 3)
        if "permit_kind" not in row:
            assert "permit_address" not in row and "entry_deadline" not in row
        return row, [(a["document_id"], a["subject_id"], a["days"]) for a in profile["attention"]]

    for kind in ("evisa", "imk", "itas", "itk", "itap"):
        row, alerts = await project("BRIDGING", kind)
        assert row["permit_code"] == "BRIDGING" and "permit_date_role" not in row
        assert alerts == [(2, holder, 5)]
        row, alerts = await project("EPO", kind)
        assert "permit_kind" not in row and not alerts

    await pool.execute("UPDATE documents SET document_type='ITK D12' WHERE id=2")
    for title in (
        "Invoice D12",
        "Travel Itinerary D12",
        "passport E28A",
        "D12 application",
        "RPTKA KITAS",
        "ITK receipt",
        "Visit Visa (C1) invoice",
        "Address slip E28A",
    ):
        row, alerts = await project(
            title, "evisa", visa_index="D12", sponsor="HIDDEN", visa_number="HIDDEN"
        )
        assert "permit_family" not in row and "permit_date_role" not in row
        assert "HIDDEN" not in str(row) and not alerts
        assert bool(row.get("permit_supporting")) == ("passport" not in title)

    row, alerts = await project("visa", " EVISA ", visa_index="D12")
    assert (row["permit_kind"], row["permit_date_role"], row["permit_address"]) == (
        "evisa",
        "entry",
        "SAMPLE",
    )
    assert alerts == [(2, holder, 5)]
    # Start the next visit after the previous stamp. The legacy visit
    # chronology would otherwise use that stamp for its countdown.
    await pool.execute(
        "UPDATE documents SET issue_date='2026-12-01',expiry_date='2026-12-27' WHERE id=3"
    )
    row, alerts = await project("Visit Visa (C1)", "visit")
    assert "permit_kind" not in row and row["permit_date_role"] == "visit"
    assert alerts == [(3, holder, 10)]
