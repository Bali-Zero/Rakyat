"""
Unit tests for backend/app/routers/crm_enhanced.py

Tests route handler functions directly (no TestClient) with mocked dependencies.
Covers all endpoints and helper functions:
- GET  /clients/{id}/profile       -> get_client_profile
- PATCH /clients/{id}/profile      -> update_client_profile
- GET  /companies/by-client/{id}   -> get_client_companies
- GET  /companies/{id}/documents   -> get_company_documents
- GET  /clients/{id}/family        -> get_family_members
- POST /clients/{id}/family        -> create_family_member
- PATCH /clients/{id}/family/{mid} -> update_family_member
- DELETE /clients/{id}/family/{mid}-> delete_family_member

Plus helper functions:
- _auto_ocr_passport
- _auto_ocr_visa
- _auto_ocr_nib, _auto_ocr_npwp
- _auto_ocr_company_profile
- _dispatch_ocr_by_folder
"""

import json
from datetime import date, datetime, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.tests.unit.routers.visa_ocr_fixture import visa_read

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def admin_user() -> dict[str, Any]:
    return {
        "id": "admin-uuid-1",
        "email": "zero@balizero.com",
        "role": "admin",
        "full_name": "Admin User",
    }


@pytest.fixture
def client_row() -> dict[str, Any]:
    return {
        "id": 42,
        "uuid": "test-uuid",
        "full_name": "Test Client",
        "email": "client@example.com",
        "phone": "+628123456",
        "whatsapp": "+628123456",
        "nationality": "Australian",
        "passport_number": "PA123456",
        "passport_expiry": "2028-01-01",
        "date_of_birth": "1990-01-01",
        "gender": "M",
        "avatar_url": None,
        "company_name": None,
        "google_drive_folder_id": None,
        "status": "active",
        "client_type": "individual",
        "assigned_to": "team@balizero.com",
        "address": "Bali, Indonesia",
        "notes": None,
        "tags": None,
        "custom_fields": None,
        "first_contact_date": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "last_interaction_date": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "updated_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
    }


# ---------------------------------------------------------------------------
# GET /clients/{id}/profile
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("invalid", ["0001-01-01", "9999-12-31"])
def test_client_document_date_models_reject_outside_supported_range(invalid: str) -> None:
    """Every CRM route that writes a tracked document date rejects infinities.

    asyncpg maps the two dates below to PostgreSQL -/+infinity.  Keeping the
    assertion at the request-model boundary makes FastAPI return its normal
    422 before any UPDATE/INSERT is attempted.
    """
    from pydantic import ValidationError

    from backend.app.routers.crm_enhanced import (
        ClientProfileUpdate,
        FamilyMemberCreate,
        FamilyMemberUpdate,
    )

    for model, field in (
        (ClientProfileUpdate, "passport_expiry"),
        (FamilyMemberCreate, "passport_expiry"),
        (FamilyMemberCreate, "visa_expiry"),
        (FamilyMemberUpdate, "passport_expiry"),
        (FamilyMemberUpdate, "visa_expiry"),
    ):
        payload = {field: invalid}
        if model is FamilyMemberCreate:
            payload.update(full_name="Synthetic Member", relationship="child")
        with pytest.raises(ValidationError, match="1900-01-01"):
            model(**payload)


def test_client_document_date_models_accept_normal_date() -> None:
    from backend.app.routers.crm_enhanced import (
        ClientProfileUpdate,
        FamilyMemberCreate,
        FamilyMemberUpdate,
    )

    assert ClientProfileUpdate(passport_expiry="2030-01-01").passport_expiry == "2030-01-01"
    assert (
        FamilyMemberCreate(
            full_name="Synthetic Member",
            relationship="child",
            passport_expiry="2030-01-01",
            visa_expiry="2030-01-01",
        ).passport_expiry
        == "2030-01-01"
    )
    assert FamilyMemberUpdate(visa_expiry="2030-01-01").visa_expiry == "2030-01-01"


class TestGetClientProfile:
    @pytest.mark.asyncio
    async def test_profile_success(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict, client_row: dict
    ) -> None:
        from backend.app.routers.crm_enhanced import get_client_profile

        with patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()):
            mock_db_conn.fetchrow = AsyncMock(return_value=client_row)
            mock_db_conn.fetch = AsyncMock(return_value=[])
            result = await get_client_profile(
                client_id=42, pool=mock_db_pool, current_user=admin_user
            )

        assert "client" in result
        assert "family_members" in result
        assert "stats" in result
        assert result["stats"]["family_count"] == 0

    @pytest.mark.asyncio
    async def test_profile_carries_attention_next_to_legacy_alerts(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict, client_row: dict
    ) -> None:
        """`attention`/`attention_stats` are ADDITIVE: `expiry_alerts`/`stats` stay."""
        from datetime import date, timedelta

        from backend.app.routers.crm_enhanced import get_client_profile

        soon = date.today() + timedelta(days=30)
        doc_row = {
            "id": 11,
            "document_type": "kitas",
            "document_category": "immigration",
            "status": "active",
            "expiry_date": soon,
            "issue_date": None,
            "fiscal_year": 2025,
            "fiscal_period": None,
            "family_member_id": None,
            "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
            "deleted_at": None,
            "ocr_extracted_data": None,
        }

        async def fetch(sql: str, *_args: Any) -> list[dict[str, Any]]:
            if "FROM documents d" in sql:
                assert "d.issue_date" in sql and "d.fiscal_year" in sql
                assert "d.fiscal_period" in sql
                return [doc_row]
            return []

        with patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()):
            mock_db_conn.fetchrow = AsyncMock(return_value=client_row)
            mock_db_conn.fetch = AsyncMock(side_effect=fetch)
            result = await get_client_profile(
                client_id=42, pool=mock_db_pool, current_user=admin_user
            )

        assert result["expiry_alerts"] == []
        assert result["stats"]["documents_count"] == 1
        # The Tax tab lists SPT history per fiscal year from this payload.
        assert result["documents"][0]["fiscal_year"] == 2025
        assert "fiscal_period" in result["documents"][0] and "issue_date" in result["documents"][0]
        assert [(i["kind"], i["label"], i["state"]) for i in result["attention"]] == [
            ("permit", "KITAS", "urgent")
        ]
        assert result["attention_stats"] == {"expired": 0, "urgent": 1, "upcoming": 0, "done": 0}

    @pytest.mark.asyncio
    async def test_profile_survives_attention_failure(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict, client_row: dict
    ) -> None:
        from backend.app.routers.crm_enhanced import get_client_profile

        with (
            patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()),
            patch(
                "backend.app.routers.crm_enhanced.build_client_attention",
                side_effect=RuntimeError("boom"),
            ),
        ):
            mock_db_conn.fetchrow = AsyncMock(return_value=client_row)
            mock_db_conn.fetch = AsyncMock(return_value=[])
            result = await get_client_profile(
                client_id=42, pool=mock_db_pool, current_user=admin_user
            )

        assert result["attention"] == []
        assert result["attention_error"] == "attention_build_failed"
        assert "boom" not in str(result["attention_error"])
        assert "stats" in result and "expiry_alerts" in result

    @pytest.mark.asyncio
    async def test_profile_attention_error_is_null_on_success(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict, client_row: dict
    ) -> None:
        from backend.app.routers.crm_enhanced import get_client_profile

        with patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()):
            mock_db_conn.fetchrow = AsyncMock(return_value=client_row)
            mock_db_conn.fetch = AsyncMock(return_value=[])
            result = await get_client_profile(
                client_id=42, pool=mock_db_pool, current_user=admin_user
            )

        assert "attention_error" in result and result["attention_error"] is None

    @pytest.mark.asyncio
    async def test_profile_selects_practice_payment_and_client_identity_fields(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict, client_row: dict
    ) -> None:
        """Pins the SELECT column lists the kita overview reads (all verified in prod)."""
        from backend.app.routers.crm_enhanced import get_client_profile

        seen: dict[str, str] = {}

        async def fetch(sql: str, *_args: Any) -> list[dict[str, Any]]:
            if "FROM practices p" in sql:
                seen["practices"] = sql
            return []

        async def fetchrow(sql: str, *_args: Any) -> dict[str, Any]:
            if "FROM clients" in sql and "uuid" in sql:
                seen["client"] = sql
            return client_row

        with patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()):
            mock_db_conn.fetchrow = AsyncMock(side_effect=fetchrow)
            mock_db_conn.fetch = AsyncMock(side_effect=fetch)
            await get_client_profile(client_id=42, pool=mock_db_pool, current_user=admin_user)

        for col in (
            "p.paid_amount",
            "p.updated_at",
            "p.expected_completion_date AS estimated_completion",
        ):
            assert col in seen["practices"], col
        for col in ("birthplace", "npwp", "nib", "lead_source"):
            assert col in seen["client"], col

    @pytest.mark.asyncio
    async def test_profile_client_carries_saved_tax_consultant(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict, client_row: dict
    ) -> None:
        """A saved tax_consultant must come back on reload of the client detail page.

        The detail page (mouth ``useClientDetail`` -> ``ClientDetailClient`` /
        ``TaxTab``) reads ``profile.client.tax_consultant`` from THIS endpoint,
        not from ``GET /api/crm/clients/{id}``. The PATCH saved the value, but
        this SELECT did not project the column, so the select showed empty
        after every reload. The fake ``fetchrow`` behaves like Postgres: it
        returns only the columns the SQL names, so the test fails when the
        projection drops the column, whatever the stored row holds.
        """
        import re

        from backend.app.routers.crm_enhanced import get_client_profile

        stored = {**client_row, "tax_consultant": "staff@example.test"}

        async def projecting_fetchrow(sql: str, *_args: Any) -> dict[str, Any]:
            select_list = sql.split("FROM", 1)[0]
            named = set(re.findall(r"\b[a-z_]+\b", select_list))
            return {k: v for k, v in stored.items() if k in named}

        with patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()):
            mock_db_conn.fetchrow = AsyncMock(side_effect=projecting_fetchrow)
            mock_db_conn.fetch = AsyncMock(return_value=[])
            result = await get_client_profile(
                client_id=42, pool=mock_db_pool, current_user=admin_user
            )

        assert result["client"]["tax_consultant"] == "staff@example.test"
        # Innocence side: the projection still carries the columns it had.
        assert result["client"]["assigned_to"] == "team@balizero.com"

    @pytest.mark.asyncio
    async def test_profile_documents_query_projects_deleted_at(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict, client_row: dict
    ) -> None:
        """The documents SELECT must name d.deleted_at and d.uploaded_source.

        Guilt-proof for portal audit finding F-02: a document the CLIENT removed
        from their vault is soft-deleted (deleted_at set, file kept in Drive,
        restorable for 30 days) but is NOT archived, so it stays in this list —
        and until 2026-09-11 the projection did not carry deleted_at, so the
        team's CRM rendered it exactly like a live document. The assertion is on
        the SQL text because the handler forwards every projected column
        unchanged (``dict(d)`` per row, before the permit-label derivation
        added 2026-09-21 only ever *adds* fields): a row-level mock would only
        prove the mock. Drop either column from the SELECT and this test goes red.
        """
        from backend.app.routers.crm_enhanced import get_client_profile

        with patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()):
            mock_db_conn.fetchrow = AsyncMock(return_value=client_row)
            mock_db_conn.fetch = AsyncMock(return_value=[])
            await get_client_profile(client_id=42, pool=mock_db_pool, current_user=admin_user)

        doc_queries = [
            call.args[0]
            for call in mock_db_conn.fetch.await_args_list
            if "FROM documents d" in call.args[0]
        ]
        assert len(doc_queries) == 1, "expected exactly one SELECT ... FROM documents d"
        assert "d.deleted_at" in doc_queries[0]
        assert "d.uploaded_source" in doc_queries[0]

    @pytest.mark.asyncio
    async def test_profile_documents_return_stored_client_visible(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict, client_row: dict
    ) -> None:
        """One stored-true and one stored-false row both surface their flag.

        The fake fetch hands back only the ``d.<column>`` names the documents
        SELECT projects, so dropping ``d.client_visible`` from the query turns
        this red.
        """
        import re

        from backend.app.routers.crm_enhanced import get_client_profile

        stored = [{"id": 1, "client_visible": True}, {"id": 2, "client_visible": False}]

        async def _fetch(sql: str, *_args: object) -> list[dict]:
            if "FROM documents d" not in sql:
                return []
            projected = set(re.findall(r"\bd\.(\w+)", sql.split("FROM documents")[0]))
            return [{k: v for k, v in row.items() if k in projected} for row in stored]

        with patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()):
            mock_db_conn.fetchrow = AsyncMock(return_value=client_row)
            mock_db_conn.fetch = AsyncMock(side_effect=_fetch)
            result = await get_client_profile(
                client_id=42, pool=mock_db_pool, current_user=admin_user
            )

        assert {d["id"]: d["client_visible"] for d in result["documents"]} == {1: True, 2: False}

    @pytest.mark.asyncio
    async def test_profile_documents_carry_resolved_permit_label(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict, client_row: dict
    ) -> None:
        """The generic 'visa' document_type resolves to the precise family the
        OCR extraction already captured — the bug this PR fixes (kita.balizero.com
        showed "Type: visa" for a document whose OCR data already said KITAP).
        The raw OCR blob itself must NOT leak into the response.
        """
        from backend.app.routers.crm_enhanced import get_client_profile

        generic_visa_doc = {
            "id": 1001,
            "document_type": "visa",
            "document_category": "immigration",
            "file_name": "doc.pdf",
            "file_id": None,
            "file_url": None,
            "google_drive_file_url": "https://drive.google.com/file/d/TEST/view",
            "status": "verified",
            "expiry_date": None,
            "notes": None,
            "family_member_id": None,
            "practice_id": None,
            "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
            "updated_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
            "deleted_at": None,
            "uploaded_source": "team",
            "ocr_extracted_data": {
                "raw_response": {
                    "visa_type": "KITAP (ELECTRONIC PERMANENT STAY PERMIT)",
                    "visa_number": "TEST-0000",
                    "sponsor": "Example Sponsor",
                }
            },
            "family_member_name": None,
            "alert_color": "green",
        }

        async def fetch_side_effect(query: str, *args: Any) -> list[dict[str, Any]]:
            if "FROM documents d" in query:
                return [generic_visa_doc]
            return []

        with patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()):
            mock_db_conn.fetchrow = AsyncMock(return_value=client_row)
            mock_db_conn.fetch = AsyncMock(side_effect=fetch_side_effect)
            result = await get_client_profile(
                client_id=42, pool=mock_db_pool, current_user=admin_user
            )

        doc = result["documents"][0]
        assert doc["document_type"] == "visa"  # stored value untouched
        assert doc["permit_family"] == "kitap"
        assert doc["permit_label"] == "KITAP / ITAP — Permanent Stay Permit"
        # No index parses out of this OCR string — family label doubles as
        # the secondary field, and there is no stay sub-index either.
        assert doc["permit_family_label"] == "KITAP / ITAP — Permanent Stay Permit"
        assert doc["permit_stay_index"] is None
        assert doc["permit_number"] == "TEST-0000"
        assert doc["permit_sponsor"] == "Example Sponsor"
        assert "ocr_extracted_data" not in doc

    @pytest.fixture
    def permit_profile(self, mock_db_pool, mock_db_conn, admin_user, client_row):
        from backend.app.routers.crm_enhanced import get_client_profile

        async def profile(*rows):
            async def fetch(query: str, *_args: Any) -> list[dict[str, Any]]:
                if "FROM documents d" in query:
                    return list(rows)
                if "FROM client_family_members" in query:
                    return [{"id": 5}]
                if "FROM visa_types" in query:
                    keys = ("C1", "C2", "C22A", "E28A", "E31A", "D12")
                    return [{"code": key, "name": "Example"} for key in keys]
                return []

            mock_db_conn.fetchrow = AsyncMock(return_value=client_row)
            mock_db_conn.fetch = AsyncMock(side_effect=fetch)
            with (
                patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()),
                patch(
                    "backend.app.routers.crm_enhanced.today_wita", return_value=date(2026, 12, 17)
                ),
            ):
                return await get_client_profile(
                    client_id=42, pool=mock_db_pool, current_user=admin_user
                )

        return profile

    @pytest.mark.asyncio
    @pytest.mark.parametrize("holder", [None, 5])
    @pytest.mark.parametrize(
        "title,family,code,alert_code",
        [
            ("Visit Visa (C1)", "itk", "C1", "C1"),
            ("e-Visa on Arrival", "evisa", "e-Visa", None),
            ("Electronic Visa on Arrival", "evisa", "e-Visa", None),
            ("ITK C2 2A", "itk", "C2", "C2"),
        ],
    )
    async def test_profile_and_reminders_share_permit_evidence(
        self,
        permit_profile,
        holder: int | None,
        title: str,
        family: str,
        code: str,
        alert_code: str | None,
    ) -> None:
        stamp = code == "C2"
        old = {
            "id": 1,
            "document_type": "Visa C2" if stamp else "KITAS E28A",
            "family_member_id": holder,
            "issue_date": "2026-09-10",
            "expiry_date": "2027-05-01" if stamp else "2026-12-22",
        }
        raw = {
            "visa_type": title,
            "permit_kind": "itk" if stamp else "itas",
            "visa_index": "C2" if stamp else None,
            "visa_number": "SAMPLE",
            "sponsor": "TEST",
        }
        new = {
            **old,
            "id": 2,
            "document_type": "visa",
            "issue_date": "2026-12-10",
            "expiry_date": "2026-12-22" if stamp else "2027-05-01",
            "ocr_extracted_data": json.dumps({"raw_response": raw}),
        }

        result = await permit_profile(new, old)
        doc = result["documents"][0]
        assert (doc["permit_family"], doc["permit_code"]) == (family, code)
        assert "ocr_extracted_data" not in doc
        if stamp:
            assert doc["permit_stay_index"] == "2A"
            assert (doc["permit_number"], doc["permit_sponsor"]) == ("SAMPLE", "TEST")
        else:
            assert not {"permit_number", "permit_sponsor"}.intersection(doc)
        assert result["attention_error"] is None
        assert result["attention_stats"]["urgent" if stamp else "upcoming"] == 1
        (alert,) = [item for item in result["attention"] if item["kind"] == "permit"]
        assert (
            alert["subject_id"],
            alert["document_id"],
            alert["code"],
            alert["days"],
            alert["note"],
        ) == (holder, 2, alert_code, 5 if stamp else 135, None if stamp else "itk_missing")

    @pytest.mark.asyncio
    @pytest.mark.parametrize("holder", [None, 5])
    @pytest.mark.parametrize("slot", [None, "family_document"])
    async def test_profile_dates_a_bilingual_stay_and_an_ordinal_stamp_independently(
        self, permit_profile, holder, slot
    ):
        other = None if holder else 5
        old = {
            "id": 1,
            "document_type": "KITAS E28A",
            "family_member_id": holder,
            "issue_date": "2026-09-10",
            "expiry_date": "2026-12-22",
        }
        visa = dict(
            old, id=2, document_type="Visa D12", family_member_id=other, expiry_date="2027-05-01"
        )

        def issued(previous, number, title, expiry, token):
            raw = {
                "permit_kind": "itas",
                "visa_index": token,
                "visa_number": "SAMPLE",
                "sponsor": "TEST",
            }
            if slot:
                raw["visa_type"] = title
            return dict(
                previous,
                id=number,
                document_type=slot or title,
                expiry_date=expiry,
                issue_date="2026-12-10",
                ocr_extracted_data=json.dumps({"raw_response": raw}),
            )

        heading = "Izin Tinggal Terbatas Elektronik / Electronic Limited Stay Permit E28A 2C11"
        stay = issued(old, 3, heading, "2027-01-11", "E28A")
        stamp = issued(visa, 4, "itk_d12_ke_2", "2026-12-22", "D12")
        result = await permit_profile(stamp, old, visa, stay)
        docs = {doc["id"]: doc for doc in result["documents"]}
        assert docs[3]["permit_family"] == "kitas" and docs[3]["permit_stay_index"] == "2C11"
        assert (docs[3]["permit_number"], docs[3]["permit_sponsor"]) == ("SAMPLE", "TEST")
        assert (docs[4]["permit_family"], docs[4]["permit_code"]) == ("itk", "D12")
        assert not {"permit_number", "permit_sponsor", "ocr_extracted_data"}.intersection(docs[4])
        assert result["attention_error"] is None
        assert {
            (row["subject_id"], row["document_id"], row["days"], row["code"], row["note"])
            for row in result["attention"]
            if row["kind"] == "permit"
        } == {(holder, 3, 25, "E28A", None), (other, 4, 5, "D12", None)}

    @pytest.mark.asyncio
    @pytest.mark.parametrize("holder", [None, 5])
    @pytest.mark.parametrize("slot", [None, "visa"])
    @pytest.mark.parametrize(
        "heading,kind,product",
        [
            ("Izin Tinggal Terbatas Elektronik / Izin Masuk Kembali", "itas", "E28A"),
            ("Electronic Limited Stay Permit / Electronic Re-entry Permit", "itas", "E28A"),
            ("Electronic Limited Stay Permit E28A / Electronic Re-entry Permit", "itas", "E28A"),
            ("Electronic Limited Stay Permit / Multiple Re-entry Permit", "itas", "E28A"),
            ("Izin Tinggal Tetap Elektronik / Multiple Exit Re-entry Permit", "itap", "E31A"),
        ],
    )
    async def test_profile_keeps_the_stay_when_the_upload_key_cuts_a_reentry_qualifier(
        self, permit_profile, holder, slot, heading, kind, product
    ):
        from backend.services.crm.document_requests import derive_document_type

        key = derive_document_type(heading)
        assert len(key) == 50 and key != heading
        old = {
            "id": 1,
            "document_type": "KITAS E28A",
            "family_member_id": holder,
            "issue_date": "2026-09-10",
            "expiry_date": "2026-12-22",
        }
        other = dict(old, id=3, family_member_id=None if holder else 5, expiry_date="2026-12-24")
        for value in (heading, key):
            raw = {
                "permit_kind": kind,
                "visa_index": product + "2C11",
                "visa_number": "SAMPLE",
                "sponsor": "TEST",
            }
            if slot:
                raw["visa_type"] = value
            for expiry, days, state in (
                ("2027-01-11", 25, "urgent"),
                ("2026-12-10", -7, "expired"),
                ("2027-05-01", 135, None),
            ):
                current = dict(
                    old,
                    id=2,
                    document_type=slot or value,
                    issue_date="2026-12-01",
                    expiry_date=expiry,
                    ocr_extracted_data=json.dumps({"raw_response": raw}),
                )
                previous = dict(old, expiry_date="2026-11-30") if days < 0 else dict(old)
                result = await permit_profile(current, dict(other), previous)
                card = result["documents"][0]
                assert card["permit_family"] == ("kitas" if kind == "itas" else "kitap")
                assert (card["permit_code"], card["permit_stay_index"]) == (product, "2C11")
                assert (card["permit_number"], card["permit_sponsor"]) == ("SAMPLE", "TEST")
                assert "ocr_extracted_data" not in card
                assert result["attention_error"] is None
                expected = {(other["family_member_id"], 3, 7, "urgent", "E28A")}
                if state:
                    expected.add((holder, 2, days, state, product))
                assert {
                    (row["subject_id"], row["document_id"], row["days"], row["state"], row["code"])
                    for row in result["attention"]
                    if row["kind"] == "permit"
                } == expected

    @pytest.mark.asyncio
    @pytest.mark.parametrize("holder", [None, 5])
    @pytest.mark.parametrize("slot", [None, "visa"])
    @pytest.mark.parametrize(
        "heading,kind,token,code,state,note",
        [
            ("ITAS / IMK C1", "itas", "C1", None, "urgent", None),
            ("MERP C12B15 / ITAS", "itas", "C12B15", None, "urgent", None),
            ("ITAS E28A / IMK C1", "itas", "C1", "E28A", "urgent", None),
            ("IMK / Investor Visa E28A", "imk", "C1", "E28A", "urgent", None),
            ("Visa C1 / Izin Masuk Kembali", "imk", "C1", "C1", "upcoming", "itk_missing"),
        ],
    )
    async def test_profile_keeps_the_card_and_discards_the_return_reading(
        self, permit_profile, holder, slot, heading, kind, token, code, state, note
    ):
        from backend.services.crm.document_requests import derive_document_type

        old = {
            "id": 1,
            "document_type": "KITAS E28A",
            "family_member_id": holder,
            "issue_date": "2026-09-10",
            "expiry_date": "2026-12-22",
        }
        for value in (heading, derive_document_type(heading)):
            raw = {
                "permit_kind": kind,
                "visa_index": token,
                "visa_number": "STALE",
                "sponsor": "STALE",
            }
            if slot:
                raw["visa_type"] = value
            current = dict(
                old,
                id=2,
                document_type=slot or value,
                issue_date="2026-12-10",
                expiry_date="2027-01-11",
                ocr_extracted_data={"raw_response": raw},
            )
            result = await permit_profile(current, dict(old))
            card = result["documents"][0]
            assert card["permit_code"] == (code or "KITAS / ITAS")
            assert card["permit_family"] == ("kitas" if kind == "itas" else "evisa")
            assert not card.get("permit_stay_index")
            assert not {"permit_number", "permit_sponsor", "ocr_extracted_data"}.intersection(card)
            assert result["attention_error"] is None
            assert {
                (r["subject_id"], r["document_id"], r["days"], r["state"], r["code"], r["note"])
                for r in result["attention"]
                if r["kind"] == "permit"
            } == {(holder, 2, 25, state, code, note)}

    @pytest.mark.asyncio
    @pytest.mark.parametrize("holder", [None, 5])
    @pytest.mark.parametrize("slot", [None, "visa"])
    @pytest.mark.parametrize(
        "heading,token,suffix",
        [
            ("ITAS E28A/2C11 / IMK C1", "E28A2C11", "2C11"),
            ("IMK C1/2B15 / ITAS", "E28A", None),
            ("IMK C1/2B15 + ITAS E28A/2C11", "E28A", "2C11"),
            ("ITAS E28A/2C11 + IMK", "E28A2C11", "2C11"),
        ],
    )
    async def test_profile_keeps_each_slash_reference_with_its_own_form(
        self, permit_profile, holder, slot, heading, token, suffix
    ):
        from backend.services.crm.document_requests import derive_document_type

        old = {
            "id": 1,
            "document_type": "KITAS E31A",
            "family_member_id": holder,
            "issue_date": "2026-09-10",
            "expiry_date": "2026-12-22",
        }
        for value in (heading, derive_document_type(heading)):
            raw = {
                "permit_kind": "itas",
                "visa_index": token,
                "visa_number": "SAMPLE",
                "sponsor": "TEST",
            }
            if slot:
                raw["visa_type"] = value
            for expiry in ("2027-01-11", "2027-05-01"):
                new = dict(
                    old,
                    id=2,
                    issue_date="2026-12-10",
                    expiry_date=expiry,
                    document_type=slot or value,
                    ocr_extracted_data={"raw_response": raw},
                )
                result = await permit_profile(new, dict(old))
                card = result["documents"][0]
                assert (card["permit_code"], card["permit_stay_index"]) == ("E28A", suffix)
                assert (card["permit_number"], card["permit_sponsor"]) == ("SAMPLE", "TEST")
                assert result["attention_error"] is None
                expected = {(holder, 2, 25, "E28A")} if expiry == "2027-01-11" else set()
                assert {
                    (r["subject_id"], r["document_id"], r["days"], r["code"])
                    for r in result["attention"]
                    if r["kind"] == "permit"
                } == expected

    @pytest.mark.asyncio
    @pytest.mark.parametrize("holder", [None, 5])
    @pytest.mark.parametrize("slot", [None, "visa", "family_document"])
    async def test_return_never_replaces_the_profile_stay_even_with_a_cached_stay_kind(
        self, permit_profile, holder, slot
    ):
        old = {
            "id": 1,
            "document_type": "KITAS E28A",
            "family_member_id": holder,
            "issue_date": "2026-09-10",
            "expiry_date": "2026-12-22",
        }
        for title in ("Izin MasukKembali E28A", "IjinMasukKembaliE28A", "InvestorIMKE28A"):
            raw = {
                "permit_kind": "itas",
                "visa_index": "E28A",
                "visa_number": "STALE",
                "sponsor": "STALE",
            }
            if slot:
                raw["visa_type"] = title
            later = dict(
                old,
                id=2,
                document_type=slot or title,
                issue_date="2026-12-10",
                expiry_date="2028-12-01",
                ocr_extracted_data={"raw_response": raw},
            )
            result = await permit_profile(later, dict(old))
            companion = result["documents"][0]
            assert (companion["permit_family"], companion["permit_code"]) == ("merp", "E28A")
            assert not {"permit_number", "permit_sponsor", "ocr_extracted_data"}.intersection(
                companion
            )
            assert result["attention_error"] is None
            assert {
                (r["subject_id"], r["document_id"], r["days"], r["code"])
                for r in result["attention"]
                if r["kind"] == "permit"
            } == {(holder, 1, 5, "E28A")}

    @pytest.mark.asyncio
    @pytest.mark.parametrize("reading", ["Visa Tinggal Terbatas (E23)", "E23 EITAS 2 years"])
    async def test_profile_documents_use_catalogue_for_index_primary_label(
        self,
        mock_db_pool: MagicMock,
        mock_db_conn: AsyncMock,
        admin_user: dict,
        client_row: dict,
        reading: str,
    ) -> None:
        """The visa index leads the primary label, using the official name
        from a single `visa_types` catalogue query — the family label moves
        to `permit_family_label` (secondary in the UI)."""
        from backend.app.routers.crm_enhanced import get_client_profile

        indexed_visa_doc = {
            "id": 1003,
            "document_type": "visa",
            "document_category": "immigration",
            "file_name": None,
            "file_id": None,
            "file_url": None,
            "google_drive_file_url": None,
            "status": None,
            "expiry_date": None,
            "notes": None,
            "family_member_id": None,
            "practice_id": None,
            "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
            "updated_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
            "deleted_at": None,
            "uploaded_source": "team",
            "ocr_extracted_data": {"raw_response": {"visa_type": reading}},
            "family_member_name": None,
            "alert_color": "green",
        }

        async def fetch_side_effect(query: str, *args: Any) -> list[dict[str, Any]]:
            if "FROM documents d" in query:
                return [indexed_visa_doc]
            if "FROM visa_types" in query:
                return [{"code": "E23", "name": "E23 - Working KITAS"}]
            return []

        with patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()):
            mock_db_conn.fetchrow = AsyncMock(return_value=client_row)
            mock_db_conn.fetch = AsyncMock(side_effect=fetch_side_effect)
            result = await get_client_profile(
                client_id=42, pool=mock_db_pool, current_user=admin_user
            )

        doc = result["documents"][0]
        assert doc["permit_code"] == "E23"
        assert doc["permit_label"] == "E23 — Working KITAS"
        assert doc["permit_family_label"] == "KITAS / ITAS — Limited Stay Permit"

    @pytest.mark.asyncio
    async def test_profile_catalogue_query_failure_falls_back_to_code_only_label(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict, client_row: dict
    ) -> None:
        """A broken `visa_types` query must not break the profile — the
        resolver still parses the index, just without the official name."""
        from backend.app.routers.crm_enhanced import get_client_profile

        indexed_visa_doc = {
            "id": 1004,
            "document_type": "visa",
            "document_category": "immigration",
            "file_name": None,
            "file_id": None,
            "file_url": None,
            "google_drive_file_url": None,
            "status": None,
            "expiry_date": None,
            "notes": None,
            "family_member_id": None,
            "practice_id": None,
            "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
            "updated_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
            "deleted_at": None,
            "uploaded_source": "team",
            "ocr_extracted_data": {"raw_response": {"visa_type": "D12"}},
            "family_member_name": None,
            "alert_color": "green",
        }

        async def fetch_side_effect(query: str, *args: Any) -> list[dict[str, Any]]:
            if "FROM documents d" in query:
                return [indexed_visa_doc]
            if "FROM visa_types" in query:
                raise RuntimeError("connection reset")
            return []

        with patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()):
            mock_db_conn.fetchrow = AsyncMock(return_value=client_row)
            mock_db_conn.fetch = AsyncMock(side_effect=fetch_side_effect)
            result = await get_client_profile(
                client_id=42, pool=mock_db_pool, current_user=admin_user
            )

        doc = result["documents"][0]
        assert doc["permit_code"] == "D12"
        assert doc["permit_label"] == "D12"  # no catalogue name available

    @pytest.mark.asyncio
    async def test_profile_documents_keep_original_text_when_unresolved(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict, client_row: dict
    ) -> None:
        """No OCR data and no family keyword in document_type: never invent a
        label — no permit_* keys at all, frontend falls back to the raw text."""
        from backend.app.routers.crm_enhanced import get_client_profile

        unresolved_doc = {
            "id": 1002,
            "document_type": "visa",
            "document_category": "immigration",
            "file_name": None,
            "file_id": None,
            "file_url": None,
            "google_drive_file_url": None,
            "status": None,
            "expiry_date": None,
            "notes": None,
            "family_member_id": None,
            "practice_id": None,
            "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
            "updated_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
            "deleted_at": None,
            "uploaded_source": "team",
            "ocr_extracted_data": None,
            "family_member_name": None,
            "alert_color": "green",
        }

        async def fetch_side_effect(query: str, *args: Any) -> list[dict[str, Any]]:
            if "FROM documents d" in query:
                return [unresolved_doc]
            return []

        with patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()):
            mock_db_conn.fetchrow = AsyncMock(return_value=client_row)
            mock_db_conn.fetch = AsyncMock(side_effect=fetch_side_effect)
            result = await get_client_profile(
                client_id=42, pool=mock_db_pool, current_user=admin_user
            )

        doc = result["documents"][0]
        assert "permit_family" not in doc
        assert "permit_label" not in doc

    @pytest.mark.asyncio
    async def test_profile_not_found(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from fastapi import HTTPException

        from backend.app.routers.crm_enhanced import get_client_profile

        with patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()):
            mock_db_conn.fetchrow = AsyncMock(return_value=None)
            with pytest.raises(HTTPException) as exc_info:
                await get_client_profile(client_id=999, pool=mock_db_pool, current_user=admin_user)
            assert exc_info.value.status_code == 404

    @pytest.mark.asyncio
    async def test_profile_access_denied(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock
    ) -> None:
        from fastapi import HTTPException

        from backend.app.routers.crm_enhanced import get_client_profile

        user = {"id": "u1", "email": "nobody@example.com", "role": "team", "full_name": "Nobody"}
        with patch(
            "backend.app.routers.crm_enhanced.verify_client_access",
            new=AsyncMock(side_effect=HTTPException(403, "Forbidden")),
        ):
            with pytest.raises(HTTPException) as exc_info:
                await get_client_profile(client_id=42, pool=mock_db_pool, current_user=user)
            assert exc_info.value.status_code == 403

    @pytest.mark.asyncio
    async def test_profile_stats_counts(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict, client_row: dict
    ) -> None:
        from backend.app.routers.crm_enhanced import get_client_profile

        alerts = [
            {
                "alert_color": "expired",
                "entity_type": "p",
                "entity_id": 1,
                "entity_name": "X",
                "document_type": "pp",
                "expiry_date": "2025-01-01",
                "days_until_expiry": -100,
            },
            {
                "alert_color": "red",
                "entity_type": "v",
                "entity_id": 2,
                "entity_name": "Y",
                "document_type": "v",
                "expiry_date": "2026-06-01",
                "days_until_expiry": 60,
            },
            {
                "alert_color": "yellow",
                "entity_type": "p",
                "entity_id": 3,
                "entity_name": "Z",
                "document_type": "pp",
                "expiry_date": "2027-01-01",
                "days_until_expiry": 270,
            },
        ]
        # Fetch order: family_members, documents, visa_types catalogue,
        # expiry_alerts, practices, company_links, company_documents.
        fetch_calls = [[], [], [], alerts, [], [], []]
        idx = [0]

        async def mock_fetch(*a, **k):
            i = idx[0]
            idx[0] += 1
            return fetch_calls[i] if i < len(fetch_calls) else []

        with patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()):
            mock_db_conn.fetchrow = AsyncMock(return_value=client_row)
            mock_db_conn.fetch = AsyncMock(side_effect=mock_fetch)
            result = await get_client_profile(
                client_id=42, pool=mock_db_pool, current_user=admin_user
            )

        assert result["stats"]["expired_count"] == 1
        assert result["stats"]["red_alerts"] == 1
        assert result["stats"]["yellow_alerts"] == 1


# ---------------------------------------------------------------------------
# PATCH /clients/{id}/profile
# ---------------------------------------------------------------------------


class TestUpdateClientProfile:
    @pytest.mark.asyncio
    async def test_update_avatar(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_enhanced import ClientProfileUpdate, update_client_profile

        mock_db_conn.execute = AsyncMock(return_value=None)
        with (
            patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()),
            patch("backend.app.routers.crm_enhanced.invalidate_cache", new=AsyncMock()),
        ):
            result = await update_client_profile(
                client_id=42,
                data=ClientProfileUpdate(avatar_url="https://x.com/a.png"),
                pool=mock_db_pool,
                current_user=admin_user,
            )
        assert result["success"] is True

    @pytest.mark.asyncio
    async def test_update_multiple_fields(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_enhanced import ClientProfileUpdate, update_client_profile

        mock_db_conn.execute = AsyncMock(return_value=None)
        with (
            patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()),
            patch("backend.app.routers.crm_enhanced.invalidate_cache", new=AsyncMock()),
        ):
            data = ClientProfileUpdate(
                avatar_url="x",
                date_of_birth="1990-01-01",
                passport_expiry="2028-01-01",
                company_name="Test Co",
            )
            result = await update_client_profile(
                client_id=42, data=data, pool=mock_db_pool, current_user=admin_user
            )
        assert result["success"] is True

    @pytest.mark.asyncio
    async def test_update_dates_bind_date_objects(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_enhanced import ClientProfileUpdate, update_client_profile

        mock_db_conn.execute = AsyncMock(return_value=None)
        with (
            patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()),
            patch("backend.app.routers.crm_enhanced.invalidate_cache", new=AsyncMock()),
        ):
            data = ClientProfileUpdate(
                date_of_birth="1990-05-01",
                passport_expiry="2030-05-01",
            )
            result = await update_client_profile(
                client_id=42, data=data, pool=mock_db_pool, current_user=admin_user
            )

        assert result["success"] is True
        mock_db_conn.execute.assert_awaited_once()
        sql, *params = mock_db_conn.execute.await_args.args
        assert "date_of_birth = $1" in sql
        assert "passport_expiry = $2" in sql
        assert params == [date(1990, 5, 1), date(2030, 5, 1), 42]
        assert all(type(value) is date for value in params[:2])

    @pytest.mark.asyncio
    @pytest.mark.parametrize("field", ["date_of_birth", "passport_expiry"])
    async def test_update_invalid_date_rejected_without_update(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict, field: str
    ) -> None:
        from fastapi import HTTPException

        from backend.app.routers.crm_enhanced import ClientProfileUpdate, update_client_profile

        mock_db_conn.execute = AsyncMock(return_value=None)
        with (
            patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()),
            patch("backend.app.routers.crm_enhanced.invalidate_cache", new=AsyncMock()),
            pytest.raises(HTTPException) as exc_info,
        ):
            await update_client_profile(
                client_id=42,
                data=ClientProfileUpdate(**{field: "31/12/2030"}),
                pool=mock_db_pool,
                current_user=admin_user,
            )

        assert exc_info.value.status_code == 422
        assert field in exc_info.value.detail
        mock_db_conn.execute.assert_not_awaited()

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("invalid_dob", "match"),
        [
            ("2015-06-01", "MINORE"),
            ("2200-01-01", "MINORE"),
            ("9999-12-31", "MINORE|0001-01-01 or 9999-12-31"),
            ("0001-01-01", "0001-01-01 or 9999-12-31"),
        ],
    )
    async def test_update_invalid_birth_date_rejected_without_update(
        self,
        mock_db_pool: MagicMock,
        mock_db_conn: AsyncMock,
        admin_user: dict,
        invalid_dob: str,
        match: str,
    ) -> None:
        """Minors, future dates and asyncpg infinity sentinels fail model validation (422)."""
        from pydantic import ValidationError

        from backend.app.routers.crm_enhanced import ClientProfileUpdate, update_client_profile

        mock_db_conn.execute = AsyncMock(return_value=None)
        with (
            patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()),
            patch("backend.app.routers.crm_enhanced.invalidate_cache", new=AsyncMock()),
            pytest.raises(ValidationError, match=match),
        ):
            data = ClientProfileUpdate(date_of_birth=invalid_dob)
            await update_client_profile(
                client_id=42,
                data=data,
                pool=mock_db_pool,
                current_user=admin_user,
            )

        mock_db_conn.execute.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_update_adult_birth_date_still_binds_date(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_enhanced import ClientProfileUpdate, update_client_profile

        mock_db_conn.execute = AsyncMock(return_value=None)
        with (
            patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()),
            patch("backend.app.routers.crm_enhanced.invalidate_cache", new=AsyncMock()),
        ):
            result = await update_client_profile(
                client_id=42,
                data=ClientProfileUpdate(date_of_birth="1990-05-01"),
                pool=mock_db_pool,
                current_user=admin_user,
            )

        assert result["success"] is True
        mock_db_conn.execute.assert_awaited_once()
        assert mock_db_conn.execute.await_args.args[1:] == (date(1990, 5, 1), 42)

    @pytest.mark.asyncio
    async def test_update_no_fields(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from fastapi import HTTPException

        from backend.app.routers.crm_enhanced import ClientProfileUpdate, update_client_profile

        with patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()):
            with pytest.raises(HTTPException) as exc_info:
                await update_client_profile(
                    client_id=42,
                    data=ClientProfileUpdate(),
                    pool=mock_db_pool,
                    current_user=admin_user,
                )
            assert exc_info.value.status_code == 400

    def test_google_drive_folder_id_is_not_a_settable_field(self) -> None:
        """Guilt-shaped regression (adversarial review, 2026-08-09): this
        column is the trust anchor `assert_drive_file_belongs_to_client`
        checks new document `file_id`s against. Accepting it from a generic
        profile PATCH let any caller with write access to a client set it to
        an arbitrary folder id, poisoning the anchor the new write guard
        relies on. `extra="ignore"` is Pydantic's default, so a caller that
        still sends the field gets silently dropped rather than erroring —
        that is the point: the model must never expose this as an attribute
        the router code could read."""
        from backend.app.routers.crm_enhanced import ClientProfileUpdate

        data = ClientProfileUpdate.model_validate(
            {"avatar_url": "x", "google_drive_folder_id": "attacker-controlled-folder"}
        )
        assert not hasattr(data, "google_drive_folder_id")


# ---------------------------------------------------------------------------
# GET /companies/by-client/{id}
# ---------------------------------------------------------------------------


class TestGetClientCompanies:
    @pytest.mark.asyncio
    async def test_success(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_enhanced import get_client_companies

        mock_db_conn.fetch = AsyncMock(return_value=[{"link_id": 1, "company_name": "PT X"}])
        with patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()):
            result = await get_client_companies(
                client_id=42, pool=mock_db_pool, current_user=admin_user
            )
        assert len(result) == 1

    @pytest.mark.asyncio
    async def test_empty(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_enhanced import get_client_companies

        mock_db_conn.fetch = AsyncMock(return_value=[])
        with patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()):
            result = await get_client_companies(
                client_id=42, pool=mock_db_pool, current_user=admin_user
            )
        assert result == []


# ---------------------------------------------------------------------------
# GET /companies/{id}/documents
# ---------------------------------------------------------------------------


class TestGetCompanyDocuments:
    @pytest.mark.asyncio
    async def test_all_docs(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_enhanced import get_company_documents

        mock_db_conn.fetch = AsyncMock(return_value=[{"id": 1, "document_type": "akta"}])
        result = await get_company_documents(
            company_id=10, doc_type=None, pool=mock_db_pool, current_user=admin_user
        )
        assert len(result) == 1

    @pytest.mark.asyncio
    async def test_filtered(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_enhanced import get_company_documents

        mock_db_conn.fetch = AsyncMock(return_value=[])
        result = await get_company_documents(
            company_id=10, doc_type="nib", pool=mock_db_pool, current_user=admin_user
        )
        assert result == []


# ---------------------------------------------------------------------------
# GET /clients/{id}/family
# ---------------------------------------------------------------------------


class TestGetFamilyMembers:
    @pytest.mark.asyncio
    async def test_success(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_enhanced import get_family_members

        mock_db_conn.fetch = AsyncMock(return_value=[{"id": 1, "full_name": "Spouse"}])
        with patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()):
            result = await get_family_members(
                client_id=42, pool=mock_db_pool, current_user=admin_user
            )
        assert len(result) == 1

    @pytest.mark.asyncio
    async def test_empty(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_enhanced import get_family_members

        mock_db_conn.fetch = AsyncMock(return_value=[])
        with patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()):
            result = await get_family_members(
                client_id=42, pool=mock_db_pool, current_user=admin_user
            )
        assert result == []


# ---------------------------------------------------------------------------
# POST /clients/{id}/family
# ---------------------------------------------------------------------------


class TestCreateFamilyMember:
    @pytest.mark.asyncio
    async def test_create_basic(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_enhanced import FamilyMemberCreate, create_family_member

        mock_db_conn.fetchval = AsyncMock(return_value=99)
        with (
            patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()),
            patch("backend.app.routers.crm_enhanced.invalidate_cache", new=AsyncMock()),
        ):
            result = await create_family_member(
                client_id=42,
                data=FamilyMemberCreate(full_name="Jane", relationship="spouse"),
                pool=mock_db_pool,
                current_user=admin_user,
            )
        assert result["id"] == 99 and result["success"]

    @pytest.mark.asyncio
    async def test_create_with_dates(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_enhanced import FamilyMemberCreate, create_family_member

        mock_db_conn.fetchval = AsyncMock(return_value=100)
        with (
            patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()),
            patch("backend.app.routers.crm_enhanced.invalidate_cache", new=AsyncMock()),
        ):
            data = FamilyMemberCreate(
                full_name="Kid",
                relationship="child",
                date_of_birth="2020-06-15",
                passport_expiry="2030-01-01",
                visa_expiry="2027-06-01",
            )
            result = await create_family_member(
                client_id=42, data=data, pool=mock_db_pool, current_user=admin_user
            )
        assert result["success"]

    @pytest.mark.asyncio
    async def test_create_invalid_dates(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_enhanced import FamilyMemberCreate, create_family_member

        mock_db_conn.fetchval = AsyncMock(return_value=101)
        with (
            patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()),
            patch("backend.app.routers.crm_enhanced.invalidate_cache", new=AsyncMock()),
        ):
            data = FamilyMemberCreate(
                full_name="P",
                relationship="sibling",
                date_of_birth="bad",
                passport_expiry="bad",
                visa_expiry="bad",
            )
            result = await create_family_member(
                client_id=42, data=data, pool=mock_db_pool, current_user=admin_user
            )
        assert result["success"]


# ---------------------------------------------------------------------------
# PATCH /clients/{id}/family/{mid}
# ---------------------------------------------------------------------------


class TestUpdateFamilyMember:
    @pytest.mark.asyncio
    async def test_update_name(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_enhanced import FamilyMemberUpdate, update_family_member

        mock_db_conn.execute = AsyncMock(return_value="UPDATE 1")
        with (
            patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()),
            patch("backend.app.routers.crm_enhanced.invalidate_cache", new=AsyncMock()),
        ):
            result = await update_family_member(
                client_id=42,
                member_id=1,
                data=FamilyMemberUpdate(full_name="New"),
                pool=mock_db_pool,
                current_user=admin_user,
            )
        assert result["success"]

    @pytest.mark.asyncio
    async def test_update_not_found(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from fastapi import HTTPException

        from backend.app.routers.crm_enhanced import FamilyMemberUpdate, update_family_member

        mock_db_conn.execute = AsyncMock(return_value="UPDATE 0")
        with (
            patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()),
            patch("backend.app.routers.crm_enhanced.invalidate_cache", new=AsyncMock()),
        ):
            with pytest.raises(HTTPException) as exc_info:
                await update_family_member(
                    client_id=42,
                    member_id=999,
                    data=FamilyMemberUpdate(full_name="X"),
                    pool=mock_db_pool,
                    current_user=admin_user,
                )
            assert exc_info.value.status_code == 404

    @pytest.mark.asyncio
    async def test_update_no_fields(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from fastapi import HTTPException

        from backend.app.routers.crm_enhanced import FamilyMemberUpdate, update_family_member

        with patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()):
            with pytest.raises(HTTPException) as exc_info:
                await update_family_member(
                    client_id=42,
                    member_id=1,
                    data=FamilyMemberUpdate(),
                    pool=mock_db_pool,
                    current_user=admin_user,
                )
            assert exc_info.value.status_code == 400

    @pytest.mark.asyncio
    async def test_update_with_dates(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_enhanced import FamilyMemberUpdate, update_family_member

        mock_db_conn.execute = AsyncMock(return_value="UPDATE 1")
        with (
            patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()),
            patch("backend.app.routers.crm_enhanced.invalidate_cache", new=AsyncMock()),
        ):
            data = FamilyMemberUpdate(
                date_of_birth="1990-01-01", passport_expiry="2030-01-01", visa_expiry="2027-06-01"
            )
            result = await update_family_member(
                client_id=42, member_id=1, data=data, pool=mock_db_pool, current_user=admin_user
            )
        assert result["success"]

    @pytest.mark.asyncio
    async def test_update_empty_date(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from fastapi import HTTPException

        from backend.app.routers.crm_enhanced import FamilyMemberUpdate, update_family_member

        with patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()):
            with pytest.raises(HTTPException) as exc_info:
                await update_family_member(
                    client_id=42,
                    member_id=1,
                    data=FamilyMemberUpdate(date_of_birth=""),
                    pool=mock_db_pool,
                    current_user=admin_user,
                )
            assert exc_info.value.status_code == 400


# ---------------------------------------------------------------------------
# DELETE /clients/{id}/family/{mid}
# ---------------------------------------------------------------------------


class TestDeleteFamilyMember:
    @pytest.mark.asyncio
    async def test_delete_success(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from backend.app.routers.crm_enhanced import delete_family_member

        mock_db_conn.execute = AsyncMock(return_value="DELETE 1")
        with (
            patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()),
            patch("backend.app.routers.crm_enhanced.invalidate_cache", new=AsyncMock()),
        ):
            result = await delete_family_member(
                client_id=42, member_id=1, pool=mock_db_pool, current_user=admin_user
            )
        assert result["success"]

    @pytest.mark.asyncio
    async def test_delete_not_found(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, admin_user: dict
    ) -> None:
        from fastapi import HTTPException

        from backend.app.routers.crm_enhanced import delete_family_member

        mock_db_conn.execute = AsyncMock(return_value="DELETE 0")
        with patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()):
            with pytest.raises(HTTPException) as exc_info:
                await delete_family_member(
                    client_id=42, member_id=999, pool=mock_db_pool, current_user=admin_user
                )
            assert exc_info.value.status_code == 404


# ---------------------------------------------------------------------------
# OCR helpers
# ---------------------------------------------------------------------------


class TestGeminiOcrPIIGate:
    """PII sovereignty (SYMBIOSIS Law 2 / UU PDP Art. 56): when local Ollama OCR
    is unavailable, the Gemini CLI + API fallbacks must be BLOCKED unless
    ever (cloud Gemini OCR is permanently disabled) — the document image must not cross the border."""

    @pytest.mark.asyncio
    async def test_blocked_raises_before_any_cloud_tier(self) -> None:
        """Ollama down + cloud blocked → RuntimeError raised before shutil.which
        (CLI tier) or the genai client (API tier) are ever consulted."""
        from backend.app.routers import crm_enhanced

        which_spy = MagicMock(side_effect=AssertionError("CLI tier must not run when blocked"))
        with (
            # Tier 1 (Ollama) unavailable → cascade would proceed to cloud
            patch(
                "backend.llm.ollama_client.is_ollama_available",
                new=AsyncMock(return_value=False),
            ),
            patch(
                "backend.services.multimodal.cloud_vision_gate.note_cloud_ocr_blocked",
            ) as note,
            patch("shutil.which", which_spy),
        ):
            with pytest.raises(RuntimeError, match="PII sovereignty"):
                await crm_enhanced._gemini_ocr(b"\xff\xd8\xff", "image/jpeg", "extract")
        note.assert_called_once()
        assert "crm_enhanced._gemini_ocr" in note.call_args.args[0]

    @pytest.mark.asyncio
    async def test_bound_job_defers_when_cloud_and_local_vision_are_unavailable(self, mock_db_pool):
        from backend.app.routers.crm_enhanced import _auto_ocr_passport
        from backend.services.documents import passport_ocr_processing as processing

        drive = AsyncMock()
        drive.get_file_metadata.return_value = {
            "id": "file-1",
            "size": "5",
            "trashed": False,
            "mimeType": "image/jpeg",
        }
        drive.download_file_content.return_value = b"image"
        job = {"client_id": 42, "file_id": "file-1", "full_name": "Example"}
        with (
            patch.object(processing.jobs, "claim", AsyncMock(return_value=job)),
            patch.object(processing, "ServiceAccountDriveService", return_value=drive),
            patch.object(processing, "_image_for_vision", return_value=(b"image", "image/jpeg")),
            patch(
                "backend.app.routers.documents_proxy.assert_drive_file_belongs_to_client",
                AsyncMock(),
            ),
            patch("backend.llm.ollama_client.is_ollama_available", AsyncMock(return_value=False)),
            patch.object(processing.jobs, "finish", AsyncMock(return_value="deferred")) as finish,
        ):
            result = await _auto_ocr_passport(mock_db_pool, 42, "file-1", 5)
        assert result == {"success": False, "status": "deferred"}
        finish.assert_awaited_once_with(mock_db_pool, job, reason="ocr_unavailable", retryable=True)


class TestAutoOCRPassport:
    @pytest.mark.asyncio
    async def test_document_id_is_required_before_claim(self, mock_db_pool):
        from backend.app.routers.crm_enhanced import _auto_ocr_passport

        with patch("backend.services.documents.passport_ocr_jobs.claim", AsyncMock()) as claim:
            result = await _auto_ocr_passport(mock_db_pool, 42, "file-1")
        assert result == {"success": False, "status": "missing_document"}
        claim.assert_not_awaited()


class TestAutoOCRVisa:
    @pytest.mark.asyncio
    async def test_parse_fail(self, mock_db_pool: MagicMock) -> None:
        from backend.app.routers.crm_enhanced import _auto_ocr_visa

        with visa_read(mock_db_pool, ValueError("x")):
            result = await _auto_ocr_visa(mock_db_pool, 42, "f1")
        assert not result["success"]

    @pytest.mark.asyncio
    async def test_success(self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock) -> None:
        from backend.app.routers.crm_enhanced import _auto_ocr_visa

        mock_db_conn.execute = AsyncMock()
        ext = {
            "visa_type": "KITAS",
            "visa_index": "E28A",
            "permit_kind": "itas",
            "passport_number": "AB123456",
            "visa_number": "V1",
            "expiry_date": "2027-12-31",
            "issue_date": "2026-01-01",
            "sponsor": "PT T",
            "confidence": 0.9,
        }
        with visa_read(mock_db_pool, ext):
            result = await _auto_ocr_visa(mock_db_pool, 42, "f1", doc_id=5)
        assert result["success"]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("expiry", ["0001-01-01", "9999-12-31"])
    async def test_out_of_range_expiry_never_reaches_clients_visa_expiry(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, expiry: str
    ) -> None:
        from backend.app.routers.crm_enhanced import _auto_ocr_visa

        mock_db_conn.execute = AsyncMock()
        mock_db_conn.fetchrow = AsyncMock(return_value={"passport_number": "P1", "full_name": "X"})
        ext = {
            "visa_type": "KITAS",
            "visa_number": "V1",
            "expiry_date": expiry,
            "issue_date": "2026-01-01",
            "sponsor": "PT T",
            "confidence": 0.9,
            "passport_number": "P1",
        }
        with visa_read(mock_db_pool, ext):
            await _auto_ocr_visa(mock_db_pool, 42, "f1", doc_id=5)

        written = [call.args for call in mock_db_conn.execute.await_args_list]
        assert written, "the OCR sync must still run its UPDATE"
        # No usable expiry, so no visa field of the card is touched, the type included.
        assert not any("UPDATE clients" in str(args[0]) for args in written)
        assert not any("visa_expiry_date" in str(args[0]) for args in written)
        assert not any(
            isinstance(arg, date) and arg.year in (1, 9999) for args in written for arg in args[1:]
        )

    @pytest.mark.asyncio
    async def test_exception(self, mock_db_pool: MagicMock) -> None:
        from backend.app.routers.crm_enhanced import _auto_ocr_visa

        with visa_read(mock_db_pool, RuntimeError("e")):
            result = await _auto_ocr_visa(mock_db_pool, 42, "f1")
        assert not result["success"]


class TestAutoOCRTaxDocuments:
    """NIB and NPWP: read on the Pro, written to a card only when the printed name is the card's.
    The statements run on real tables in tests/app/routers/test_n{ib,pwp}_ocr_*_pg.py."""

    R = "backend.app.routers.crm_enhanced"

    async def _run(self, handler, pool, reading):
        from backend.app.routers import crm_enhanced

        reader = AsyncMock(
            **{"side_effect" if isinstance(reading, Exception) else "return_value": reading}
        )
        with (
            patch(
                f"{self.R}._download_drive_file", new=AsyncMock(return_value=(b"x", "image/jpeg"))
            ),
            patch(f"{self.R}.read_document", new=reader),
        ):
            result = await getattr(crm_enhanced, handler)(pool, 42, "f1", doc_id=5)
        reader.assert_awaited_once()
        assert reader.await_args.args[0] == handler.rsplit("_", 1)[1]
        return result

    @pytest.mark.asyncio
    @pytest.mark.parametrize("handler", ["_auto_ocr_nib", "_auto_ocr_npwp"])
    async def test_a_page_not_read_writes_nothing_and_says_why(
        self, handler, mock_db_pool: MagicMock, mock_db_conn: AsyncMock
    ) -> None:
        from backend.services.passport_scan.pro_client import ProOcrUnavailable, ProOcrUnreadable

        mock_db_conn.execute = AsyncMock()
        for failure, words in (
            (ProOcrUnreadable("x"), "could not be read"),
            (ProOcrUnavailable("x"), "unavailable right now"),
        ):
            result = await self._run(handler, mock_db_pool, failure)
            assert result["success"] is False and words in result["error"]
        mock_db_conn.execute.assert_not_awaited()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("handler", ["_auto_ocr_nib", "_auto_ocr_npwp"])
    async def test_an_exception_never_reaches_the_answer(
        self, handler, mock_db_pool: MagicMock
    ) -> None:
        result = await self._run(handler, mock_db_pool, RuntimeError("synthetic detail"))
        assert result["success"] is False and "synthetic detail" not in result["error"]

    @pytest.mark.asyncio
    async def test_the_printed_name_is_neither_stored_nor_returned(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock
    ) -> None:
        mock_db_conn.execute = AsyncMock(return_value="UPDATE 1")
        company = {"id": 10, "company_name": "PT Synthetic"}
        mock_db_conn.fetchrow = AsyncMock(return_value=company)
        reading = {"npwp_number": "00.000.000.0-000.000", "printed_name": "PT. SYNTHETIC"}
        result = await self._run("_auto_ocr_npwp", mock_db_pool, reading)
        assert result == {
            "success": True,
            "extracted": {"npwp_number": "00.000.000.0-000.000"},
            "card_updated": True,
        }
        assert "SYNTHETIC" not in str(mock_db_conn.execute.await_args_list)


class TestAutoOCRPermitRead:
    """Visa pages are read as digital forms; the passport number gates the client write."""

    R = "backend.app.routers.crm_enhanced"

    async def _visa(self, pool, conn, ext, status="UPDATE 1"):
        from backend.app.routers.crm_enhanced import _auto_ocr_visa

        conn.execute = AsyncMock(return_value=status)
        with visa_read(pool, ext):
            result = await _auto_ocr_visa(pool, 42, "f1", doc_id=5)
        return result, [call.args for call in conn.execute.await_args_list]

    EXT = {
        "visa_type": "ITAS",
        "visa_index": "E28A",
        "permit_kind": "itas",
        "visa_number": "D12ZZ500ZZ260500001",
        "expiry_date": "2027-06-08",
        "issue_date": "2026-12-11",
        "passport_number": "AB 123456",
    }

    @pytest.mark.asyncio
    async def test_the_passport_read_is_bound_in_the_client_update(
        self, mock_db_pool, mock_db_conn
    ) -> None:
        result, calls = await self._visa(mock_db_pool, mock_db_conn, dict(self.EXT))
        assert result["success"] and result["client_updated"] is True
        (sync,) = [c for c in calls if "UPDATE clients" in c[0]]
        assert "regexp_replace(upper(passport_number), '[^A-Z0-9]', '', 'g') = $3" in sync[0]
        assert sync[1:] == (date(2027, 6, 8), "E28A", "AB123456", 42, 5, None)
        assert "current_visa_sponsor=coalesce" in sync[0]

    @pytest.mark.asyncio
    async def test_a_client_the_statement_does_not_match_is_reported(
        self, mock_db_pool, mock_db_conn
    ) -> None:
        result, calls = await self._visa(mock_db_pool, mock_db_conn, dict(self.EXT), "UPDATE 0")
        assert result["success"] and result["client_updated"] is False
        assert any("UPDATE documents SET" in c[0] and "expiry_date" in c[0] for c in calls)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("read", [None, "", " - "])
    async def test_no_passport_read_never_touches_the_client(
        self, mock_db_pool, mock_db_conn, read
    ) -> None:
        ext = {**self.EXT, "passport_number": read}
        result, calls = await self._visa(mock_db_pool, mock_db_conn, ext)
        assert result["status"] == "review" and result["client_updated"] is False
        assert any("UPDATE documents SET" in c[0] for c in calls)
        assert not any("UPDATE clients" in c[0] for c in calls)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("error", "hint"),
        [
            ("unreadable", "original digital PDF"),
            ("unavailable", "try again later"),
            ("boom", "try again later"),
        ],
    )
    async def test_failures_tell_staff_what_to_do_never_the_exception(
        self, mock_db_pool, error, hint
    ) -> None:
        from backend.app.routers import crm_enhanced
        from backend.services.passport_scan.pro_client import ProOcrUnavailable

        exc = {
            "unreadable": ValueError("QQ-secret"),
            "unavailable": ProOcrUnavailable("QQ-secret"),
            "boom": RuntimeError("QQ-secret"),
        }[error]
        handler = crm_enhanced._auto_ocr_visa
        with visa_read(mock_db_pool, exc):
            result = await handler(mock_db_pool, 42, "f1", doc_id=5)
        assert result["success"] is False
        assert hint in result["error"]
        assert "QQ-secret" not in result["error"]

    @pytest.mark.asyncio
    async def test_the_visa_reader_receives_only_the_bound_file(self, mock_db_pool) -> None:
        from backend.app.routers import crm_enhanced

        with visa_read(mock_db_pool, ValueError("visa"), mime="application/pdf") as reader:
            await crm_enhanced._auto_ocr_visa(mock_db_pool, 42, "f1")
        reader.assert_called_once_with(b"bytes")


class TestAutoOCRCompanyProfile:
    @pytest.mark.asyncio
    async def test_parse_fail(self, mock_db_pool: MagicMock) -> None:
        from backend.app.routers.crm_enhanced import _auto_ocr_company_profile

        with (
            patch(
                "backend.app.routers.crm_enhanced._download_drive_file",
                new=AsyncMock(return_value=(b"x", "image/jpeg")),
            ),
            patch(
                "backend.app.routers.crm_enhanced._gemini_ocr", new=AsyncMock(return_value="bad")
            ),
            patch(
                "backend.app.routers.crm_enhanced.extract_json_from_llm_response", return_value=None
            ),
        ):
            result = await _auto_ocr_company_profile(mock_db_pool, 42, "f1")
        assert not result["success"]

    @pytest.mark.asyncio
    async def test_success(self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock) -> None:
        from backend.app.routers.crm_enhanced import _auto_ocr_company_profile

        mock_db_conn.execute = AsyncMock()
        mock_db_conn.fetchval = AsyncMock(side_effect=[10, "object"])
        ext = {
            "company_name": "PT T",
            "akta_no": "AK1",
            "sk_no": "SK1",
            "registered_address": "Jl X",
            "shareholders": [{"name": "J"}],
            "authorized_capital": 1000000000,
        }
        with (
            patch(
                "backend.app.routers.crm_enhanced._download_drive_file",
                new=AsyncMock(return_value=(b"x", "image/jpeg")),
            ),
            patch("backend.app.routers.crm_enhanced._gemini_ocr", new=AsyncMock(return_value="{}")),
            patch(
                "backend.app.routers.crm_enhanced.extract_json_from_llm_response", return_value=ext
            ),
            patch("backend.app.routers.crm_enhanced.to_jsonb", return_value="{}"),
        ):
            result = await _auto_ocr_company_profile(mock_db_pool, 42, "f1", doc_id=5)
        assert result["success"]

        fetched_sql = [c.args[0] for c in mock_db_conn.fetchval.await_args_list]
        assert not any("SELECT custom_fields FROM companies" in sql for sql in fetched_sql)
        company_updates = [
            c for c in mock_db_conn.fetchval.await_args_list if "UPDATE companies" in c.args[0]
        ]
        assert len(company_updates) == 1
        sql, *params = company_updates[0].args
        assert (
            "custom_fields = CASE WHEN custom_fields IS NULL "
            "OR jsonb_typeof(custom_fields) = 'object' "
            "THEN COALESCE(custom_fields, '{}'::jsonb) || $1::text::jsonb "
            "ELSE custom_fields END" in sql
        )
        assert "registered_address = $2" in sql
        assert "akta_pendirian_no = $3" in sql
        assert "sk_menhumkam_no = $4" in sql
        assert "WHERE id = $5" in sql
        assert "RETURNING jsonb_typeof(custom_fields)" in sql
        assert json.loads(params[0]) == {
            "akta_no": "AK1",
            "sk_no": "SK1",
            "shareholders": '[{"name": "J"}]',
            "authorized_capital": "1000000000",
        }
        assert params[1:] == ["Jl X", "AK1", "SK1", 10]

    @pytest.mark.asyncio
    async def test_non_object_custom_fields_logs_closed_warning(
        self, mock_db_pool: MagicMock, mock_db_conn: AsyncMock, caplog: pytest.LogCaptureFixture
    ) -> None:
        import logging

        from backend.app.routers.crm_enhanced import _auto_ocr_company_profile

        mock_db_conn.execute = AsyncMock()
        mock_db_conn.fetchval = AsyncMock(side_effect=[10, "array"])
        ext = {"akta_no": "AK-SECRET", "shareholders": [{"name": "HOLDER-SECRET"}]}
        with (
            patch(
                "backend.app.routers.crm_enhanced._download_drive_file",
                new=AsyncMock(return_value=(b"x", "image/jpeg")),
            ),
            patch("backend.app.routers.crm_enhanced._gemini_ocr", new=AsyncMock(return_value="{}")),
            patch(
                "backend.app.routers.crm_enhanced.extract_json_from_llm_response", return_value=ext
            ),
        ):
            caplog.set_level(logging.DEBUG, logger="backend.app.routers.crm_enhanced")
            result = await _auto_ocr_company_profile(mock_db_pool, 42, "f1")

        assert result["success"]
        warnings = [
            r
            for r in caplog.records
            if r.name == "backend.app.routers.crm_enhanced" and r.levelno == logging.WARNING
        ]
        assert len(warnings) == 1
        assert warnings[0].args == ("10", "array")
        assert "not merged" in warnings[0].getMessage()
        assert "AK-SECRET" not in warnings[0].getMessage()
        assert "HOLDER-SECRET" not in warnings[0].getMessage()

    @pytest.mark.asyncio
    async def test_exception(self, mock_db_pool: MagicMock) -> None:
        from backend.app.routers.crm_enhanced import _auto_ocr_company_profile

        with patch(
            "backend.app.routers.crm_enhanced._download_drive_file",
            new=AsyncMock(side_effect=RuntimeError("e")),
        ):
            result = await _auto_ocr_company_profile(mock_db_pool, 42, "f1")
        assert not result["success"]


# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------


class TestPydanticModels:
    def test_family_create(self) -> None:
        from backend.app.routers.crm_enhanced import FamilyMemberCreate

        assert FamilyMemberCreate(full_name="T", relationship="spouse").full_name == "T"

    def test_family_update(self) -> None:
        from backend.app.routers.crm_enhanced import FamilyMemberUpdate

        assert FamilyMemberUpdate(full_name="U").full_name == "U"

    def test_doc_create(self) -> None:
        from backend.app.routers.crm_enhanced import DocumentCreate

        assert DocumentCreate(document_type="passport").document_type == "passport"

    def test_doc_update(self) -> None:
        from backend.app.routers.crm_enhanced import DocumentUpdate

        assert DocumentUpdate(status="verified").status == "verified"

    def test_profile_update(self) -> None:
        from backend.app.routers.crm_enhanced import ClientProfileUpdate

        assert ClientProfileUpdate(avatar_url="x").avatar_url == "x"


# ---------------------------------------------------------------------------
# _dispatch_ocr_by_folder
# ---------------------------------------------------------------------------


class TestDispatchOCR:
    @pytest.mark.asyncio
    async def test_delegates(self, mock_db_pool: MagicMock) -> None:
        from backend.app.routers.crm_enhanced import _dispatch_ocr_by_folder

        with patch(
            "backend.services.documents.ocr_dispatcher_service.dispatch_ocr_by_folder",
            new=AsyncMock(return_value={"success": True}),
        ):
            result = await _dispatch_ocr_by_folder(
                db_pool=mock_db_pool,
                client_id=42,
                file_id="a",
                folder_name="P",
                filename="p.jpg",
                doc_id=1,
                document_type="passport",
            )
        assert result["success"]
