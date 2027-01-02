"""Daily client expiry emails read the one stay rule through PostgreSQL."""

from __future__ import annotations

from datetime import date, datetime

import pytest

from backend.app.modules.notifications.checker import ExpiryChecker
from backend.app.modules.notifications.models import AlertType
from backend.app.modules.notifications.router import get_clients_from_db


class _ConnCtx:
    def __init__(self, conn):
        self._conn = conn

    async def __aenter__(self):
        return self._conn

    async def __aexit__(self, *_a):
        return False


class _Pool:
    def __init__(self, conn):
        self._conn = conn

    def acquire(self):
        return _ConnCtx(self._conn)


@pytest.mark.asyncio
async def test_daily_expiry_emails_follow_stay_dates_on_postgres(db_tx) -> None:
    today = date(2027, 1, 2)
    await db_tx.execute("""
        CREATE TEMP TABLE clients (
            id bigint,
            email text,
            full_name text,
            status text,
            assigned_to text,
            date_of_birth date,
            passport_expiry date,
            passport_number text,
            client_type text,
            visa_expiry_date date,
            deleted_at timestamptz
        );
        CREATE TEMP TABLE documents (
            id bigint,
            client_id bigint,
            family_member_id bigint,
            document_type text,
            file_name text,
            status text,
            expiry_date date,
            issue_date date,
            created_at timestamptz,
            deleted_at timestamptz,
            is_archived boolean,
            ocr_extracted_data jsonb,
            file_id text,
            file_url text,
            google_drive_file_url text
        );
        CREATE TEMP TABLE practice_types (id int, code text, category text, name text);
        CREATE TEMP TABLE practices (
            id int,
            client_id bigint,
            family_member_id bigint,
            practice_type_id int,
            practice_type_code text,
            status text,
            created_at timestamptz,
            start_date date,
            inquiry_date timestamptz,
            completion_date timestamptz
        );
    """)

    await db_tx.execute(
        """
        INSERT INTO practice_types VALUES (1, 'kitas_renewal', 'kitas', 'Sample KITAS');

        INSERT INTO clients VALUES
            (1, 'holder1' || chr(64) || 'example.invalid', 'Holder One', 'active', NULL,
             NULL, NULL, NULL, 'individual', '2027-02-11', NULL),
            (2, 'holder2' || chr(64) || 'example.invalid', 'Holder Two', 'active', NULL,
             '1990-01-02', '2027-07-21', NULL, 'individual', '2027-01-22', NULL),
            (3, 'holder3' || chr(64) || 'example.invalid', 'Holder Three', 'active', NULL,
             NULL, NULL, NULL, 'individual', NULL, NULL),
            (4, 'holder4' || chr(64) || 'example.invalid', 'Holder Four', 'active', NULL,
             NULL, NULL, NULL, 'individual', '2027-01-30', NULL),
            (5, 'holder5' || chr(64) || 'example.invalid', 'Holder Five', 'active', NULL,
             NULL, NULL, NULL, 'individual', '2027-02-11', NULL),
            (6, 'holder6' || chr(64) || 'example.invalid', 'Holder Six', 'active', NULL,
             NULL, NULL, NULL, 'individual', '2027-01-20', now()),
            (7, 'holder7' || chr(64) || 'example.invalid', 'Holder Seven', 'inactive', NULL,
             NULL, NULL, NULL, 'individual', '2027-01-20', NULL);

        INSERT INTO documents VALUES
            (101, 1, NULL, 'KITAS', 'kitas.pdf', 'verified', '2027-02-11', '2026-02-11',
             now(), NULL, false, '{"raw_response":{"full_name":"Holder One"}}'::jsonb),
            (102, 2, NULL, 'visit visa', 'evisa_c1.pdf', 'verified', '2027-01-22', '2026-12-20',
             now(), NULL, false, '{"raw_response":{"full_name":"Holder Two","permit_kind":"evisa","entry_deadline":"2027-01-22"}}'::jsonb),
            (103, 3, NULL, 'EPO', 'epo.pdf', 'verified', NULL, '2026-12-10',
             now(), NULL, false, '{"raw_response":{"full_name":"Holder Three"}}'::jsonb),
            (104, 4, NULL, 'KITAS', 'other.pdf', 'verified', '2027-01-30', '2026-01-30',
             now(), NULL, false, '{"raw_response":{"full_name":"Another Person"}}'::jsonb),
            (105, 5, NULL, 'KITAS', 'kitas5.pdf', 'verified', '2027-02-11', '2026-02-11',
             now(), NULL, false, '{"raw_response":{"full_name":"Holder Five"}}'::jsonb);

        INSERT INTO practices VALUES
            (500, 5, NULL, 1, NULL, 'on_process', now());
        """
    )

    clients = await get_clients_from_db(_Pool(db_tx), today=today)
    by_id = {c.id: c for c in clients}

    assert set(by_id) == {1, 2, 3, 4, 5}
    assert by_id[1].visa_expiry == datetime(2027, 2, 11)
    assert by_id[1].visa_type == "KITAS"
    assert by_id[2].visa_expiry is None
    assert by_id[2].visa_type is None
    assert by_id[3].visa_expiry is None
    assert by_id[4].visa_expiry is None
    assert by_id[5].visa_expiry is None

    checker = ExpiryChecker(today=today)
    alerts_by_client = {c.id: {a.alert_type for a in checker.check_client(c)} for c in clients}
    assert alerts_by_client[1] == {AlertType.VISA_CRITICAL}
    assert alerts_by_client[2] == {AlertType.PASSPORT_CRITICAL, AlertType.BIRTHDAY}
    assert alerts_by_client[3] == set()
    assert alerts_by_client[4] == set()
    assert alerts_by_client[5] == set()
