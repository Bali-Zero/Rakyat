"""Tests for CRM Workspace AI snapshot persistence."""

from __future__ import annotations

import json
import random
import re
import signal
import time
from datetime import datetime, timezone
from typing import Any

import pytest

from backend.services.crm.tax_company_pilot import TaxCompanyPilotWorkspaceAiFact
from backend.services.crm.workspace_ai_snapshots import (
    AUTO_APPROVE_POLICY_VERSION,
    WorkspaceAiSnapshotCreate,
    WorkspaceAiSnapshotResponse,
    _contains_credential_or_portal_secret,
    _contains_sensitive_financial_amount,
    approve_workspace_ai_snapshot,
    auto_approve_workspace_ai_snapshots,
    create_workspace_ai_snapshot,
    evaluate_workspace_ai_auto_approve_snapshot,
    fetch_workspace_ai_review_queue,
)

_ROUND_1_6AD585BE8_7A3DB376_RUPIAH_AMOUNT = (
    r"(?:(?:rp|idr)\.?\s*\d|"
    r"\d[\d.,]*\s*(?:(?:juta|miliar|ribu|million|billion|thousand)\s*)?rupiah\b)"
)
_ROUND_1_6AD585BE8_7A3DB376_TERMS = (
    r"(?:pph|ppn|vat|tax|pajak|omzet|withholding|salary|salaries|"
    r"revenue|income|profit|loss|debt|balance|invoice|fee|royalty)"
)
_ROUND_1_6AD585BE8_7A3DB376_PATTERN = re.compile(
    rf"\b{_ROUND_1_6AD585BE8_7A3DB376_TERMS}\b.{{0,80}}\b{_ROUND_1_6AD585BE8_7A3DB376_RUPIAH_AMOUNT}|"
    rf"\b{_ROUND_1_6AD585BE8_7A3DB376_RUPIAH_AMOUNT}.{{0,80}}\b{_ROUND_1_6AD585BE8_7A3DB376_TERMS}\b",
    re.IGNORECASE | re.DOTALL,
)


class _FakeAcquire:
    def __init__(self, conn: _FakeConn) -> None:
        self._conn = conn

    async def __aenter__(self) -> _FakeConn:
        return self._conn

    async def __aexit__(self, *_exc_info: object) -> None:
        return None


class _FakePool:
    def __init__(self, *, review_rows: list[dict[str, Any]] | None = None) -> None:
        self.conn = _FakeConn(review_rows=review_rows)

    def acquire(self) -> _FakeAcquire:
        return _FakeAcquire(self.conn)


class _FakeConn:
    def __init__(self, *, review_rows: list[dict[str, Any]] | None = None) -> None:
        self.args: tuple[Any, ...] | None = None
        self.fetch_args: tuple[Any, ...] | None = None
        self.approve_args: tuple[Any, ...] | None = None
        self.approved_ids: list[str] = []
        self._review_rows = review_rows

    async def fetchrow(self, _query: str, *args: Any) -> dict[str, Any]:
        self.args = args
        if "UPDATE crm_workspace_ai_snapshots" in _query:
            self.approve_args = args
            self.approved_ids.append(str(args[0]))
            return _snapshot_row(
                snapshot_id=args[0],
                status="approved",
                approved_by=args[1],
                approved_at=datetime(2026, 5, 13, tzinfo=timezone.utc),
            )

        facts_arg = args[7]
        assert isinstance(facts_arg, str)
        return {
            "id": "draft-1",
            "company_id": args[0],
            "client_id": args[1],
            "company_name": args[2],
            "provider": args[3],
            "notebook_id": args[4],
            "note_id": args[5],
            "source_file_ids": args[6],
            "facts": facts_arg,
            "status": "draft",
            "created_by": args[8],
            "approved_by": None,
            "approved_at": None,
            "created_at": datetime(2026, 5, 12, tzinfo=timezone.utc),
        }

    async def fetch(self, _query: str, *args: Any) -> list[dict[str, Any]]:
        self.fetch_args = args
        if self._review_rows is not None:
            return self._review_rows
        return [_snapshot_row(snapshot_id="snapshot-draft", status=args[0])]


def _snapshot_row(
    *,
    snapshot_id: str,
    status: str,
    approved_by: str | None = None,
    approved_at: datetime | None = None,
    facts: list[dict[str, Any]] | None = None,
    source_file_ids: list[str] | None = None,
) -> dict[str, Any]:
    safe_source_file_ids = source_file_ids or ["drive-file-1"]
    return {
        "id": snapshot_id,
        "company_id": 7,
        "client_id": 3,
        "company_name": "OCEAN CLOTHES AND SHOES PT",
        "provider": "gemini",
        "notebook_id": None,
        "note_id": "crm-drive-autowatcher:v1:7:test",
        "source_file_ids": safe_source_file_ids,
        "facts": json.dumps(
            facts
            or [
                {
                    "category": "identity",
                    "label": "Company evidence",
                    "detail": "Company source documents are indexed for review.",
                    "source_file_ids": safe_source_file_ids,
                    "confidence": "medium",
                }
            ]
        ),
        "status": status,
        "created_by": "crm-drive-autowatcher",
        "approved_by": approved_by,
        "approved_at": approved_at,
        "created_at": datetime(2026, 5, 12, tzinfo=timezone.utc),
    }


@pytest.mark.asyncio
async def test_create_workspace_ai_snapshot_serializes_facts_for_jsonb() -> None:
    pool = _FakePool()
    payload = WorkspaceAiSnapshotCreate(
        company_id=1762,
        client_id=146,
        company_name="PT FEC Rixo Rujiha Consulting",
        provider="gemini",
        note_id="crm-drive-autowatcher:v1:1762:test",
        source_file_ids=["drive-file-1"],
        facts=[
            TaxCompanyPilotWorkspaceAiFact(
                category="identity",
                label="Company evidence",
                detail="Company source documents are indexed for review.",
                source_file_ids=["drive-file-1"],
                confidence="medium",
            )
        ],
    )

    response = await create_workspace_ai_snapshot(
        pool,  # type: ignore[arg-type]
        payload,
        created_by="test",
    )

    assert response.status == "draft"
    assert response.facts[0].category == "identity"
    assert pool.conn.args is not None
    assert json.loads(pool.conn.args[7])[0]["category"] == "identity"


@pytest.mark.asyncio
async def test_fetch_workspace_ai_review_queue_returns_draft_snapshots() -> None:
    pool = _FakePool()

    result = await fetch_workspace_ai_review_queue(
        pool,  # type: ignore[arg-type]
        status="draft",
        limit=10,
    )

    assert result[0].id == "snapshot-draft"
    assert result[0].status == "draft"
    assert result[0].facts[0].label == "Company evidence"
    assert pool.conn.fetch_args == ("draft", 10)


@pytest.mark.asyncio
async def test_approve_workspace_ai_snapshot_marks_draft_approved() -> None:
    pool = _FakePool()

    result = await approve_workspace_ai_snapshot(
        pool,  # type: ignore[arg-type]
        snapshot_id="snapshot-approve",
        approved_by="team@balizero.com",
    )

    assert result.status == "approved"
    assert result.approved_by == "team@balizero.com"
    assert result.approved_at == "2026-05-13T00:00:00+00:00"
    assert pool.conn.approve_args == ("snapshot-approve", "team@balizero.com")


def _snapshot_response(
    *,
    facts: list[TaxCompanyPilotWorkspaceAiFact],
    snapshot_id: str = "snapshot-policy",
    source_file_ids: list[str] | None = None,
) -> WorkspaceAiSnapshotResponse:
    return WorkspaceAiSnapshotResponse(
        id=snapshot_id,
        company_id=7,
        client_id=3,
        company_name="OCEAN CLOTHES AND SHOES PT",
        provider="gemini",
        note_id="crm-drive-autowatcher:v1:7:test",
        source_file_ids=["drive-file-1"] if source_file_ids is None else source_file_ids,
        facts=facts,
        status="draft",
        created_by="crm-drive-autowatcher",
        created_at="2026-05-12T00:00:00+00:00",
    )


def test_auto_approve_policy_allows_factual_structural_snapshot() -> None:
    snapshot = _snapshot_response(
        facts=[
            TaxCompanyPilotWorkspaceAiFact(
                category="identity",
                label="Company document inventory",
                detail="NPWP company document is present in indexed source evidence.",
                source_file_ids=["drive-file-1"],
                confidence="low",
            )
        ]
    )

    decision = evaluate_workspace_ai_auto_approve_snapshot(snapshot)

    assert decision.eligible is True
    assert decision.policy_version == AUTO_APPROVE_POLICY_VERSION
    assert decision.reason == "factual_structural_snapshot"
    assert decision.blocked_reasons == []


def test_auto_approve_policy_allows_guarded_consultant_narrative_snapshot() -> None:
    snapshot = _snapshot_response(
        facts=[
            TaxCompanyPilotWorkspaceAiFact(
                category="identity",
                label="Foundation narrative",
                detail=(
                    "PT Bimala Investments Bali began as a PMA company in Badung with "
                    "foundational capital of Rp 25,000,000,000 and a real estate, "
                    "hospitality, commerce, and digital trade scope."
                ),
                source_file_ids=["akta", "nib"],
                confidence="confirmed",
            ),
            TaxCompanyPilotWorkspaceAiFact(
                category="person",
                label="Leadership and residency",
                detail=(
                    "Jeliqipi Cegosed is the Director with 60 percent ownership, "
                    "Wefize Cej Cejuliv is the Commissioner with 40 percent ownership, "
                    "and both investor ITAS records support the long-term Bali presence."
                ),
                source_file_ids=["profile", "itas-jeliqipi", "itas-wefize"],
                confidence="confirmed",
            ),
            TaxCompanyPilotWorkspaceAiFact(
                category="compliance",
                label="Tax posture",
                detail=(
                    "The tax story moves from a 2024 setup year filed as Nihil into "
                    "active 2025-2026 reporting, with PPh 21, PPh 23, and PKP readiness "
                    "as consultant watchpoints rather than client-facing conclusions."
                ),
                source_file_ids=["spt-2024", "rekap-2026"],
                confidence="high",
            ),
            TaxCompanyPilotWorkspaceAiFact(
                category="gap",
                label="Document review gaps",
                detail=(
                    "Document review gaps to keep visible: LKPM or capital reporting, "
                    "updated property due diligence files, and role evidence for each "
                    "investment or visa decision."
                ),
                source_file_ids=["travel", "profile"],
                confidence="medium",
            ),
            TaxCompanyPilotWorkspaceAiFact(
                category="next_action",
                label="Consultant prompts",
                detail=(
                    "Consultant prompts: align investor visa roles with the company "
                    "structure, review LKPM capital reporting, and prepare the monthly "
                    "tax workflow before the story becomes client-facing."
                ),
                source_file_ids=["profile", "rekap-2026"],
                confidence="medium",
            ),
        ]
    )

    decision = evaluate_workspace_ai_auto_approve_snapshot(snapshot)

    assert decision.eligible is True
    assert decision.reason == "consultant_narrative_snapshot"
    assert decision.blocked_reasons == []


@pytest.mark.parametrize(
    ("fact", "expected_reason"),
    [
        (
            TaxCompanyPilotWorkspaceAiFact(
                category="compliance",
                label="Tax recommendation",
                detail="Client should file an amended tax return next month.",
                source_file_ids=["drive-file-1"],
                confidence="confirmed",
            ),
            "unsafe_advice_claim",
        ),
        (
            TaxCompanyPilotWorkspaceAiFact(
                category="identity",
                label="Raw Drive source",
                detail="Evidence is visible at https://drive.google.com/file/d/raw-id/view.",
                source_file_ids=["drive-file-1"],
                confidence="confirmed",
            ),
            "raw_drive_reference",
        ),
        (
            TaxCompanyPilotWorkspaceAiFact(
                category="identity",
                label="Company profile",
                detail="Profile document is indexed.",
                source_file_ids=[],
                confidence="confirmed",
            ),
            "missing_explicit_evidence",
        ),
    ],
)
def test_auto_approve_policy_blocks_risky_or_weak_snapshots(
    fact: TaxCompanyPilotWorkspaceAiFact,
    expected_reason: str,
) -> None:
    snapshot = _snapshot_response(
        facts=[fact],
        source_file_ids=[] if expected_reason == "missing_explicit_evidence" else None,
    )

    decision = evaluate_workspace_ai_auto_approve_snapshot(snapshot)

    assert decision.eligible is False
    assert expected_reason in decision.blocked_reasons


@pytest.mark.parametrize(
    ("detail", "expected_reason"),
    [
        (
            "DJP/Coretax is accessed via uxxxxxxxxxxxxxxxxxxxxxxx1@gmail.com with EFIN 9900000015.",
            "credential_or_portal_secret",
        ),
        (
            "The company stands as proof of legal and regulatory excellence with no compliance risk.",
            "absolute_compliance_claim",
        ),
        (
            "PPh Final for February is Rp 213,954 and PPh Final for March is Rp 200,553.",
            "sensitive_financial_amount",
        ),
        (
            "Sources: Akta Pendirian.pdf, NPWP.pdf, transaction_history_permata_paging-2.pdf.",
            "backstage_source_reference",
        ),
        (
            "Client should file an amended tax return next month.",
            "unsafe_advice_claim",
        ),
    ],
)
def test_auto_approve_policy_blocks_sensitive_consultant_narrative_details(
    detail: str,
    expected_reason: str,
) -> None:
    snapshot = _snapshot_response(
        facts=[
            TaxCompanyPilotWorkspaceAiFact(
                category="compliance",
                label="Sensitive detail",
                detail=detail,
                source_file_ids=["drive-file-1"],
                confidence="confirmed",
            )
        ]
    )

    decision = evaluate_workspace_ai_auto_approve_snapshot(snapshot)

    assert decision.eligible is False
    assert expected_reason in decision.blocked_reasons


@pytest.mark.asyncio
async def test_auto_approve_workspace_ai_snapshots_dry_run_does_not_update() -> None:
    pool = _FakePool(
        review_rows=[
            _snapshot_row(
                snapshot_id="safe-snapshot",
                status="draft",
                facts=[
                    {
                        "category": "identity",
                        "label": "Company document inventory",
                        "detail": "NPWP company document is present in indexed source evidence.",
                        "source_file_ids": ["drive-file-1"],
                        "confidence": "low",
                    }
                ],
            ),
            _snapshot_row(
                snapshot_id="blocked-snapshot",
                status="draft",
                facts=[
                    {
                        "category": "next_action",
                        "label": "Tax next action",
                        "detail": "Client should submit a tax correction.",
                        "source_file_ids": ["drive-file-2"],
                        "confidence": "confirmed",
                    }
                ],
                source_file_ids=["drive-file-2"],
            ),
        ]
    )

    result = await auto_approve_workspace_ai_snapshots(
        pool,  # type: ignore[arg-type]
        limit=10,
        dry_run=True,
    )

    assert result.dry_run is True
    assert result.evaluated == 2
    assert result.eligible_count == 1
    assert result.blocked_count == 1
    assert result.approved_count == 0
    assert pool.conn.approved_ids == []


@pytest.mark.asyncio
async def test_auto_approve_workspace_ai_snapshots_apply_reuses_approve_path() -> None:
    pool = _FakePool(
        review_rows=[
            _snapshot_row(
                snapshot_id="safe-snapshot",
                status="draft",
                facts=[
                    {
                        "category": "identity",
                        "label": "Company document inventory",
                        "detail": "NPWP company document is present in indexed source evidence.",
                        "source_file_ids": ["drive-file-1"],
                        "confidence": "low",
                    }
                ],
            )
        ]
    )

    result = await auto_approve_workspace_ai_snapshots(
        pool,  # type: ignore[arg-type]
        limit=10,
        dry_run=False,
    )

    expected_actor = f"system:auto-approve:{AUTO_APPROVE_POLICY_VERSION}"
    assert result.dry_run is False
    assert result.evaluated == 1
    assert result.approved_count == 1
    assert result.decisions[0].approved is True
    assert pool.conn.approved_ids == ["safe-snapshot"]
    assert pool.conn.approve_args == ("safe-snapshot", expected_actor)


def _amount_blocked(detail: str, category: str = "compliance") -> bool:
    snapshot = _snapshot_response(
        facts=[
            TaxCompanyPilotWorkspaceAiFact(
                category=category,
                label="Amount check",
                detail=detail,
                source_file_ids=["drive-file-1"],
                confidence="confirmed",
            )
        ]
    )
    decision = evaluate_workspace_ai_auto_approve_snapshot(snapshot)
    return "sensitive_financial_amount" in decision.blocked_reasons


@pytest.mark.parametrize(
    "amount",
    [
        "Rp 5.000.000",
        "Rp. 5.000.000",
        "rp.5.000.000",
        "IDR. 12.500.000",
        "IDR.12500000",
        "5.000.000 rupiah",
        "5 juta rupiah",
        "2,5 miliar rupiah",
    ],
)
@pytest.mark.parametrize("category", ["compliance", "next_action"])
def test_auto_approve_policy_blocks_every_written_form_of_a_rupiah_amount(
    amount: str, category: str
) -> None:
    assert _amount_blocked(f"PPh owed {amount} outstanding", category)
    assert _amount_blocked(f"{amount} of tax outstanding", category)


@pytest.mark.parametrize(
    "detail",
    [
        "PPh,5 juta rupiah",
        "tax .5 million rupiah",
        "PPh ,5 rupiah",
        "income x,5 rupiah",
        ",5 juta rupiah of PPh",
        ".5 million rupiah owed as tax",
    ],
)
@pytest.mark.parametrize("category", ["compliance", "next_action"])
def test_auto_approve_policy_blocks_rupiah_amounts_with_leading_separators(
    detail: str, category: str
) -> None:
    assert _amount_blocked(detail, category)


@pytest.mark.parametrize("offset", [79, 80, 81])
@pytest.mark.parametrize(
    ("amount", "digit_offset"),
    [
        ("5 rupiah", 0),
        (".,5 rupiah", 2),
    ],
    ids=["plain", "leading-separators"],
)
def test_term_first_window_is_measured_to_qualifying_digit(
    amount: str, digit_offset: int, offset: int
) -> None:
    detail = "PPh" + " " * (offset - digit_offset) + amount
    assert _contains_sensitive_financial_amount(detail) is (offset <= 80)
    if offset == 80:
        assert _amount_blocked(detail)


@pytest.mark.parametrize("offset", [79, 80, 81])
def test_term_first_window_for_word_glued_run_uses_qualifying_digit(offset: int) -> None:
    detail = "PPh x" + "1" * (offset - 3) + ",5 rupiah"
    assert _contains_sensitive_financial_amount(detail) is (offset <= 80)
    if offset == 80:
        assert _amount_blocked(detail)


@pytest.mark.parametrize("offset", [79, 80, 81])
def test_amount_first_window_is_measured_to_term_start(offset: int) -> None:
    detail = "5 rupiah" + " " * offset + "tax"
    assert _contains_sensitive_financial_amount(detail) is (offset <= 80)
    if offset == 80:
        assert _amount_blocked(detail)


@pytest.mark.parametrize(
    "detail",
    [
        "tax " + "." * 80 + "5 rupiah",
        "tax x" + "1" * 80 + ",5 rupiah",
    ],
)
def test_reading_one_counterexamples_are_not_sensitive(detail: str) -> None:
    assert not _contains_sensitive_financial_amount(detail)


def _round_one_short_texts() -> list[str]:
    texts: list[str] = []
    terms = ["PPh", "tax", "income"]
    left_contexts = ["", " ", ",", ".", "x", "x,", "_", "(", "\n"]
    number_forms = [
        "5",
        "5.000.000",
        "2,5",
        ".5",
        ",5",
        "5,-",
        "1.2.3",
        "5x5",
        "٥",
        "Rp 5",
        "rp\n5",
    ]
    units = ["", "juta", "miliar", "ribu", "million", "billion", "thousand"]
    for term in terms:
        for left_context in left_contexts:
            for number in number_forms:
                for unit in units:
                    amount = (
                        number
                        if number.lower().startswith(("rp", "idr"))
                        else f"{number} {unit} rupiah"
                    )
                    for filler_size in range(78, 83):
                        filler = "z" * filler_size
                        texts.extend(
                            [
                                f"{term}{left_context}{filler}{amount}",
                                f"{amount}{filler}{left_context}{term}",
                            ]
                        )
    chooser = random.Random(20261124)
    pieces = [
        "PPh",
        "tax",
        "income",
        "5",
        ".5",
        ",5",
        "rupiah",
        "Rp",
        "juta",
        "x",
        " ",
        "\n",
        ".",
        ",",
        "z" * 20,
        "1" * 30,
        "_",
        "(",
    ]
    for _ in range(20000):
        texts.append("".join(chooser.choice(pieces) for _ in range(chooser.randrange(1, 10))))
    return texts


def test_financial_amount_matches_round_one_on_short_texts() -> None:
    failures = [
        text
        for text in _round_one_short_texts()
        if _contains_sensitive_financial_amount(text)
        != bool(_ROUND_1_6AD585BE8_7A3DB376_PATTERN.search(text))
    ]
    assert not failures, failures[:20]


@pytest.mark.parametrize(
    "detail",
    [
        "RPTKA renewal due",
        "IDR currency risk noted",
        "the rupiah weakened against the tax base",
        "PPh step 2 of 5 is done",
        "PPh owed Rp. soon",
        "Rp. ",
        "IDR. tax reminder",
        "x5 rupiah tax",
        "PPh x5 juta rupiah",
        "harp 5 tax",
        "Rp 5.000.000",
    ],
)
def test_auto_approve_policy_does_not_flag_text_without_an_amount(detail: str) -> None:
    assert not _amount_blocked(detail)


_LINEAR_TIME_CPU_BUDGET_SECONDS = 5.0


@pytest.mark.parametrize(
    "detail",
    [
        "1." * 50000,
        "PPh " + "1." * 50000,
        "1," * 50000 + " PPh",
        "PPh " + "1.2 " * 50000 + "rupiah",
        "a." * 50000,
        "PPh " + ",5" * 50000,
        ",1" * 50000 + " tax",
        "PPh x" + "1" * 50000,
        "x" + "1" * 50000 + " tax",
        "PPh " + "x1" * 50000,
        "tax " * 20 + ",1" * 50000,
        "PPh " * 50000,
        "rp " * 50000,
    ],
    ids=[
        "dotted-run",
        "term-then-run",
        "run-then-term",
        "many-runs",
        "address-like-run",
        "separator-run-after-term",
        "separator-run-before-term",
        "word-glued-run-after-term",
        "word-glued-run-before-term",
        "many-word-glued-runs",
        "term-dense-before-separator-run",
        "repeated-terms",
        "repeated-prefixes",
    ],
)
def test_a_long_run_of_digits_is_judged_in_linear_time(detail: str) -> None:
    # Idle cost is <0.1 s; a super-linear pattern needs minutes on 100k characters.
    # CPU time (not wall time) with the best of three runs keeps a loaded runner's
    # scheduling stalls out of the measure, so the bound can sit far above the
    # idle cost and still far below what any quadratic pattern costs. A CPU-time
    # timer cuts a runaway match so the test fails fast instead of hanging.
    def _cut(_signum: int, _frame: object) -> None:
        raise AssertionError("amount check exceeded its CPU budget: not linear")

    previous = signal.signal(signal.SIGPROF, _cut)
    best = float("inf")
    try:
        for _ in range(3):
            started = time.process_time()
            signal.setitimer(signal.ITIMER_PROF, _LINEAR_TIME_CPU_BUDGET_SECONDS)
            try:
                _amount_blocked(detail)
            finally:
                signal.setitimer(signal.ITIMER_PROF, 0)
            best = min(best, time.process_time() - started)
    finally:
        signal.signal(signal.SIGPROF, previous)
    assert best < _LINEAR_TIME_CPU_BUDGET_SECONDS


@pytest.mark.parametrize(
    "address",
    ["john.doe+tax@gmail.com", "a_b-c.d@outlook.co.id", "x@yahoo.com"],
)
def test_a_personal_mailbox_is_still_a_credential_reference(address: str) -> None:
    assert _contains_credential_or_portal_secret(f"write to {address} today")
    assert not _contains_credential_or_portal_secret("write to the office today")
