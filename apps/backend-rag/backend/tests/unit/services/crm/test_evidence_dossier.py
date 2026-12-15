from unittest.mock import AsyncMock, MagicMock

import pytest

_ADMIN = {"email": "admin@example.test", "role": "admin"}


@pytest.mark.asyncio
async def test_build_evidence_dossiers_reads_db_and_kg_rows() -> None:
    from backend.services.crm.evidence_dossier import build_evidence_dossiers

    conn = AsyncMock()
    conn.fetch = AsyncMock(
        side_effect=[
            [
                {
                    "client_id": 42,
                    "client_name": "Person Alpha",
                    "client_folder_id": "client_drive_42",
                    "assigned_to": "setup@balizero.com",
                    "tax_consultant": "tax-owner@example.test",
                    "company_id": 7,
                    "company_name": "EXAMPLE TRADING PT",
                    "company_type": "PT PMA",
                    "nib": "1234567890123",
                    "npwp_company": "01.234.567.8-901.000",
                    "kbli_code": "47711",
                    "company_status": "active",
                    "link_role": "Director",
                    "is_primary": True,
                },
            ],
            [
                {
                    "client_id": 42,
                    "file_name": "SPT 2025.pdf",
                    "document_type": "SPT company",
                    "document_category": "tax",
                    "file_id": "drive_file_spt",
                    "google_drive_file_url": "https://drive.google.com/file/d/drive_file_spt/view",
                    "file_url": None,
                    "status": "uploaded",
                    "client_visible": False,
                    "ocr_status": "completed",
                    "expiry_date": None,
                },
                {
                    "client_id": 42,
                    "file_name": "Profil Perseroan.pdf",
                    "document_type": "company_profile",
                    "document_category": "company",
                    "file_id": "drive_file_profile",
                    "google_drive_file_url": "https://drive.google.com/file/d/drive_file_profile/view",
                    "file_url": None,
                    "status": "uploaded",
                    "client_visible": False,
                    "ocr_status": "completed",
                    "expiry_date": None,
                },
            ],
            [
                {
                    "client_id": 42,
                    "document_file_id": "drive_file_profile",
                    "document_name": "Profil Perseroan.pdf",
                    "target_type": "crm_company",
                    "target_name": "EXAMPLE TRADING PT",
                    "relationship_type": "DESCRIBES",
                    "edge_tier": "direct",
                    "confidence": 1.0,
                },
            ],
            [
                {
                    "company_id": 7,
                    "provider": "notebooklm",
                    "notebook_id": "notebook_example",
                    "note_id": "note_example",
                    "source_file_ids": ["drive_file_profile", "drive_file_spt"],
                    "facts": [
                        {
                            "category": "identity",
                            "label": "Company profile",
                            "detail": "PT PMA in Canggu with active NIB and NPWP.",
                            "source_file_ids": ["drive_file_profile"],
                            "confidence": "confirmed",
                        },
                        {
                            "category": "person",
                            "label": "Director",
                            "detail": "Person Beta is listed as Director.",
                            "source_file_ids": ["drive_file_profile"],
                            "confidence": "confirmed",
                        },
                        {
                            "category": "compliance",
                            "label": "Formation status",
                            "detail": "Company formation and tax registration are present.",
                            "source_file_ids": ["drive_file_profile", "drive_file_spt"],
                            "confidence": "confirmed",
                        },
                        {
                            "category": "gap",
                            "label": "KITAS gap",
                            "detail": "KITAS evidence was not found in the company documents.",
                            "source_file_ids": ["drive_file_profile"],
                            "confidence": "medium",
                        },
                        {
                            "category": "next_action",
                            "label": "Review roles",
                            "detail": "Confirm roles in CRM and review investor KITAS path.",
                            "source_file_ids": ["drive_file_profile"],
                            "confidence": "medium",
                        },
                    ],
                    "approved_by": "team@balizero.com",
                    "approved_at": "2026-05-12T15:50:00+00:00",
                    "created_at": "2026-05-12T15:45:00+00:00",
                },
            ],
        ],
    )
    pool = _pool(conn)

    result = await build_evidence_dossiers(
        pool, current_user=_ADMIN, companies=["example"], limit=5
    )

    assert len(result) == 1
    dossier = result[0]
    assert dossier.key == "dynamic-7"
    assert dossier.company.name == "EXAMPLE TRADING PT"
    assert dossier.tax_member.name == "tax-owner@example.test"
    assert dossier.persons[0].name == "Person Alpha"
    assert dossier.persons[0].role == "Director"
    assert {document.group for document in dossier.documents} == {"company", "tax"}
    assert dossier.readiness.status == "ready"
    assert dossier.readiness.score == 100
    assert dossier.readiness.label == "Ready to operate"
    assert dossier.readiness.reasons == [
        "Tax owner, person folder, company evidence, tax trail, and KG links are present."
    ]
    assert dossier.workspace_ai is not None
    assert dossier.workspace_ai.provider == "notebooklm"
    assert dossier.workspace_ai.notebook_id == "notebook_example"
    assert dossier.workspace_ai.approved_by == "team@balizero.com"
    assert dossier.workspace_ai.facts[0].detail == "PT PMA in Canggu with active NIB and NPWP."
    assert dossier.business_story[0] == "PT PMA in Canggu with active NIB and NPWP."
    assert dossier.evidence_stories[0].next_action == (
        "Confirm roles in CRM and review investor KITAS path."
    )
    assert any(
        item.label == "Reviewed Workspace AI"
        and item.detail == "PT PMA in Canggu with active NIB and NPWP."
        for item in dossier.evidence_stories[0].evidence_items
    )
    assert dossier.evidence_stories[0].relationship_path == [
        "Person Alpha",
        "EXAMPLE TRADING PT",
        "Tax: tax-owner@example.test",
    ]
    assert dossier.evidence_stories[0].portal_rule == (
        "Client portal: download approved documents only."
    )
    assert any("KG direct" in item.detail for item in dossier.evidence_stories[0].evidence_items)
    assert conn.fetch.await_count == 4
    assert "client_company_links" in conn.fetch.await_args_list[0].args[0]
    assert "documents" in conn.fetch.await_args_list[1].args[0]
    assert "crm_kg_nodes" in conn.fetch.await_args_list[2].args[0]
    assert "crm_workspace_ai_snapshots" in conn.fetch.await_args_list[3].args[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("companies", [None, ["example"], ["nothing-matches"]])
async def test_build_evidence_dossiers_returns_nothing_when_no_dynamic_rows(
    companies: list[str] | None,
) -> None:
    from backend.services.crm.evidence_dossier import build_evidence_dossiers

    conn = AsyncMock()
    conn.fetch = AsyncMock(return_value=[])
    pool = _pool(conn)

    result = await build_evidence_dossiers(pool, current_user=_ADMIN, companies=companies, limit=5)

    assert result == []
    assert conn.fetch.await_count == 1


@pytest.mark.asyncio
async def test_build_evidence_dossiers_flags_operational_next_actions() -> None:
    from backend.services.crm.evidence_dossier import build_evidence_dossiers

    conn = AsyncMock()
    conn.fetch = AsyncMock(
        side_effect=[
            [
                {
                    "client_id": 77,
                    "client_name": "Unassigned Founder",
                    "client_folder_id": None,
                    "assigned_to": None,
                    "tax_consultant": None,
                    "company_id": 12,
                    "company_name": "QUIET HOLDING PT",
                    "company_type": "PT PMA",
                    "nib": None,
                    "npwp_company": None,
                    "kbli_code": None,
                    "company_status": "active",
                    "link_role": None,
                    "is_primary": True,
                },
            ],
            [
                {
                    "client_id": 77,
                    "file_name": "Passport.pdf",
                    "document_type": "passport",
                    "document_category": "personal",
                    "file_id": "passport_file",
                    "google_drive_file_url": "https://drive.google.com/file/d/passport_file/view",
                    "file_url": None,
                    "status": "uploaded",
                    "client_visible": False,
                    "ocr_status": "pending",
                    "expiry_date": None,
                },
            ],
            [],
            [],
        ],
    )
    pool = _pool(conn)

    result = await build_evidence_dossiers(pool, current_user=_ADMIN, companies=["quiet"], limit=5)

    assert len(result) == 1
    dossier = result[0]
    gap_codes = {gap.code for gap in dossier.gaps}
    assert {
        "missing_tax_owner",
        "missing_person_folder",
        "missing_company_registry",
        "missing_tax_trail",
        "missing_kg_edges",
    }.issubset(gap_codes)
    assert [action.label for action in dossier.next_best_actions[:2]] == [
        "Assign tax owner before using this story operationally.",
        "Connect the canonical person Drive folder.",
    ]
    assert dossier.readiness.status == "blocked"
    assert dossier.readiness.score == 5
    assert dossier.readiness.label == "Blocked"
    assert dossier.readiness.reasons[:2] == [
        "Assign tax owner before using this story operationally.",
        "Attach company registry evidence.",
    ]
    assert dossier.evidence_stories[0].next_action == (
        "Assign tax owner before using this story operationally."
    )


def test_company_sql_counts_only_active_links() -> None:
    from backend.services.crm.evidence_dossier import _COMPANY_SQL
    from backend.services.crm.practice_subject_company import ACTIVE_LINK_SQL

    # The outer people list and the scope EXISTS both carry the one predicate,
    # imported from practice_subject_company — never a second copy.
    assert _COMPANY_SQL.count(ACTIVE_LINK_SQL) == 2


def _pool(conn: AsyncMock) -> MagicMock:
    pool = MagicMock()

    class _Acquire:
        async def __aenter__(self) -> AsyncMock:
            return conn

        async def __aexit__(self, *exc: object) -> bool:
            return False

    pool.acquire = lambda: _Acquire()
    return pool
