"""Only scoped, corroborated stay/visa pairs appear as review candidates."""

from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio

from backend.app.routers import crm_practices

pytestmark = pytest.mark.asyncio
STAFF = {"email": "reviewer@example.test", "role": "consultant"}


@pytest_asyncio.fixture
async def dossier(db_tx, monkeypatch):
    # Temporary tables live in the test transaction and shadow the normal schema.
    monkeypatch.delenv("PROCESS_VIEW_GRANTS_JSON", raising=False)
    monkeypatch.setattr("backend.app.utils.client_pools._VALIDATED", ())
    await db_tx.execute("""
        CREATE TEMP TABLE clients (id int, full_name text, assigned_to text, status text,
            deleted_at timestamptz, current_visa_sponsor text, visa_expiry_date date,
            passport_number text);
        CREATE TEMP TABLE practice_types (id int, category text, name text);
        CREATE TEMP TABLE practices (id int, client_id int, family_member_id int,
            practice_type_id int, status text, assigned_to text,
            next_renewal_date date, expiry_date date);
        CREATE TEMP TABLE team_members (id int, email text, full_name text, name text,
            active bool, department text, role text, created_at timestamptz);
        CREATE TEMP TABLE client_family_members (id int, client_id int, full_name text);
        CREATE TEMP TABLE documents (id int, client_id int, family_member_id int,
            practice_id int, document_category text, status text, deleted_at timestamptz,
            is_archived bool, file_id text, content_hash text, issue_date date,
            expiry_date date, ocr_status text, ocr_extracted_data jsonb,document_type text,created_at timestamptz default now());
        INSERT INTO practice_types VALUES (1,'single_entry_visa','Visit');
        INSERT INTO practices VALUES
            (1,1,NULL,1,'completed','reviewer@example.test',NULL,NULL),
            (2,1,NULL,1,'completed','other@example.test',NULL,NULL);
    """)
    today = datetime.now(timezone(timedelta(hours=8))).date()
    await db_tx.execute(
        """INSERT INTO clients VALUES
        (1,'Synthetic Holder','reviewer@example.test','active',NULL,'Test Sponsor',$1,'test-only')""",
        today + timedelta(days=70),
    )
    await db_tx.execute(
        """
        INSERT INTO documents
        SELECT n,1,NULL,NULL,'immigration','active',NULL,false,'file-'||n,md5(n::text),
               issued,expires,'completed',jsonb_build_object(
                 'file_id','file-'||n,'raw_response',jsonb_build_object(
                   'full_name','SYNTHETIC HOLDER','sponsor','Test Sponsor','visa_type',kind,
                   'issue_date',issued,'expiry_date',expires))
          FROM (VALUES (1,'Visit Visa',$1::date-21,$1::date+70),
                       (2,'VISIT STAY PERMIT',$1::date-15,$1::date+3)) v(n,kind,issued,expires)
    """,
        today,
    )

    class Pool:
        @asynccontextmanager
        async def acquire(self):
            yield db_tx

    async def read(user=STAFF, full=False):
        answer = await crm_practices.get_renewal_review(Pool(), user)
        assert answer["rows"] == []
        return answer if full else answer["document_conflicts"]

    return db_tx, read, today


async def test_distinct_dates_without_a_scheduled_practice(dossier):
    _, read, today = dossier
    assert await read() == [
        {
            "client_id": 1,
            "holder": "Synthetic Holder",
            "permit_id": 2,
            "permit_date": today + timedelta(days=3),
            "visa_id": 1,
            "profile_date": today + timedelta(days=70),
        }
    ]


@pytest.mark.parametrize(
    "change",
    [
        "UPDATE practices SET assigned_to='other@example.test'",
        "UPDATE clients SET assigned_to='other@example.test'",
        "UPDATE clients SET deleted_at=now()",
        "UPDATE practices SET family_member_id=5",
        "UPDATE documents SET practice_id=2 WHERE id=1",
        "UPDATE documents SET family_member_id=5 WHERE id=2",
        "UPDATE documents SET file_id='new-upload' WHERE id=1",
        "UPDATE documents SET is_archived=true WHERE id=2",
        "UPDATE documents SET ocr_status='pending' WHERE id=1",
        "UPDATE documents SET expiry_date=expiry_date+1 WHERE id=2",
        "UPDATE clients SET current_visa_sponsor='Different'",
        """UPDATE documents SET ocr_extracted_data=jsonb_set(
           ocr_extracted_data,'{raw_response,full_name}','"Different Person"') WHERE id=2""",
        """UPDATE documents SET ocr_extracted_data=jsonb_set(
           ocr_extracted_data,'{raw_response,passport_number}','"wrong"') WHERE id=1""",
        """UPDATE documents SET ocr_extracted_data=jsonb_set(
           ocr_extracted_data,'{raw_response,visa_type}','"Visit Visa"') WHERE id=2""",
    ],
)
async def test_no_leak_or_unsupported_match(dossier, change):
    conn, read, _ = dossier
    await conn.execute(change)
    assert await read() == []


async def test_deny_nonhuman_identity_even_when_assigned(dossier):
    _, read, _ = dossier
    assert await read({**STAFF, "auth_method": "api_key"}) == []


@pytest.mark.parametrize(
    "change,visible",
    [
        ("", True),
        ("UPDATE clients SET status='lead', visa_expiry_date=NULL", True),
        ("UPDATE documents SET practice_id=NULL WHERE id=2", False),
        ("UPDATE documents SET practice_id=2 WHERE id=2", False),
        ("UPDATE clients SET assigned_to='other@example.test'", False),
        ("UPDATE documents SET family_member_id=7 WHERE id=2", False),
        ("UPDATE documents SET ocr_extracted_data='{}'::jsonb WHERE id=2", False),
        ("UPDATE documents SET created_at=now()-interval '32 days' WHERE id=2", False),
        ("UPDATE documents SET is_archived=true WHERE id=2", False),
        ("UPDATE documents SET status='rejected' WHERE id=2", False),
    ],
)
async def test_recent_undated_itk_is_an_inspection_only(dossier, change, visible):
    conn, read, today = dossier
    await conn.execute("""
        UPDATE documents SET document_type='itk',practice_id=1,expiry_date=NULL,
            ocr_status='pending',ocr_extracted_data=NULL WHERE id=2
    """)
    if change:
        await conn.execute(change)
    answer = await read(full=True)
    assert answer["document_conflicts"] == []
    expected = [
        {"client_id": 1, "client_name": "Synthetic Holder", "document_id": 2, "added_on": today}
    ]
    assert answer["undated_permits"] == (expected if visible else [])


@pytest.mark.parametrize("alias", ["VISIT STAY PERMIT", "KITAS"])
async def test_later_permit_blocks_the_older_date(dossier, alias):
    conn, read, _ = dossier
    await conn.execute(
        """
        INSERT INTO documents(id,client_id,document_category,status,issue_date,ocr_extracted_data)
        SELECT 3,1,'immigration','active',issue_date+1,
               jsonb_set(ocr_extracted_data,'{raw_response,visa_type}',to_jsonb($1::text))
        FROM documents WHERE id=2
    """,
        alias,
    )
    assert await read() == []


@pytest.mark.parametrize("days,shown", [(-1, False), (0, True), (29, True), (30, False)])
async def test_permit_review_window(dossier, days, shown):
    conn, read, today = dossier
    await conn.execute(
        """
        UPDATE documents SET expiry_date=$1::date,ocr_extracted_data=jsonb_set(
            ocr_extracted_data,'{raw_response,expiry_date}',to_jsonb($1::date)) WHERE id=2
    """,
        today + timedelta(days=days),
    )
    assert bool(await read()) is shown


@pytest.mark.parametrize("ocr", ["pending", "completed"])
async def test_unbound_later_itk_blocks_comparison_even_without_extracted_kind(dossier, ocr):
    conn, read, _ = dossier
    await conn.execute(
        """
        INSERT INTO documents(id,client_id,document_category,document_type,status,ocr_status)
        VALUES(3,1,'immigration','itk','active',$1)
    """,
        ocr,
    )
    answer = await read(full=True)
    assert answer["document_conflicts"] == []
    assert answer["undated_permits"] == []


@pytest.mark.parametrize(
    "label,recognized",
    [
        ("ITK 180 Days (Arrival)", True),
        (" itk 09-06-2032 ", True),
        ("ITK 30 DAYS (arrival)", True),
        ("ITK  02-10-2031", True),
        ("ITK application receipt", False),
        ("ITK 180 Days (Arrival) copy", False),
        ("ITK 09-06-2032 invoice", False),
        ("ITK-X", False),
        ("NOT ITK", False),
        ("ITK", True),
    ],
)
async def test_unread_permit_label_has_one_effect_in_both_lists(dossier, label, recognized):
    conn, read, today = dossier
    await conn.execute(
        """
        INSERT INTO documents(id,client_id,document_category,document_type,
                              status,practice_id,file_id,ocr_status)
        VALUES (3,1,'immigration',$1,'active',1,'pending-file','pending')
        """,
        label,
    )
    report = await read(full=True)
    assert bool(report["document_conflicts"]) is not recognized
    assert report["undated_permits"] == (
        [{"client_id": 1, "client_name": "Synthetic Holder", "document_id": 3, "added_on": today}]
        if recognized
        else []
    )


@pytest.mark.parametrize("label", ["ITK 180 Days (Arrival)", "ITK 09-06-2032"])
async def test_decorated_family_permit_cannot_change_primary_review(dossier, label):
    conn, read, _ = dossier
    await conn.execute(
        """
        INSERT INTO documents(id,client_id,document_category,document_type,
                              status,practice_id,file_id,ocr_status,family_member_id)
        VALUES (3,1,'immigration',$1,'active',1,'family-file','pending',7)
        """,
        label,
    )
    report = await read(full=True)
    assert report["document_conflicts"]
    assert report["undated_permits"] == []
