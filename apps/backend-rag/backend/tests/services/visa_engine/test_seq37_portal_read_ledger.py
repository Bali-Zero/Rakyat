"""Every official-portal stamp in the repository head pack needs tracked read evidence."""

from __future__ import annotations

import copy
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from backend.scripts.visa_engine.fold_pack_seq25 import load_ledger
from backend.scripts.visa_engine.gold_replay_driver import select_highest_repository_pack

REPO_ROOT = Path(__file__).resolve().parents[6]
RE_ATTESTATION_DEBT = "2026-11-27 re-attestation stamp; read ledger not committed"
PORTAL_RECEIPT_DEBT = {
    "bc309fa9-d14e-5625-b914-72fe4a68c19d": RE_ATTESTATION_DEBT,
    "3da72c7b-783e-51e3-9168-6c54bce709ed": RE_ATTESTATION_DEBT,
    "dcf08e19-fbc3-5f96-93fa-0325b1ffe91d": RE_ATTESTATION_DEBT,
    "950a9f63-0b78-5a9e-ba12-9454e4b7dfb2": RE_ATTESTATION_DEBT,
    "570f2bc4-5120-561f-90ba-58fcd9507514": RE_ATTESTATION_DEBT,
    "40523028-431b-5ae0-a937-277882f0f243": RE_ATTESTATION_DEBT,
    "50457cd0-b67f-5b88-bf66-33bcf62f3d9b": RE_ATTESTATION_DEBT,
    "ecd22722-3e42-5808-be18-45fbb7d8e9c5": RE_ATTESTATION_DEBT,
    "f9306203-0bdc-5dd8-9603-554e7eefedc8": RE_ATTESTATION_DEBT,
    "86880290-68c2-5220-8f9e-2350678e5f09": RE_ATTESTATION_DEBT,
    "153beca1-a24b-5440-bac0-b46c3d19da6f": RE_ATTESTATION_DEBT,
    "2d090f3a-5a93-5181-b3d1-253d87a1a17c": RE_ATTESTATION_DEBT,
    "ca5a2ce8-83bb-58ec-b2d9-285833cf085a": RE_ATTESTATION_DEBT,
    "d3ad622e-f2d9-5b31-8ede-bc87e6b9cc0e": RE_ATTESTATION_DEBT,
    "5e64ec6b-8fcc-5518-b70f-87bf22aa5e29": RE_ATTESTATION_DEBT,
    "38242587-f4da-5c31-b0ea-662f7fdc475c": RE_ATTESTATION_DEBT,
    "cb1b7182-1e29-58df-9aec-4e9bf66e10de": RE_ATTESTATION_DEBT,
    "38a6cb08-041f-51e4-86e4-9e73243acd3a": RE_ATTESTATION_DEBT,
    "beac7609-f2eb-5d16-9453-a60777f7543e": (
        "portal stamp typed by fold_pack_seq37; no committed read ledger (be-visa-h16)"
    ),
}


def _load_pack() -> dict[str, Any]:
    _, envelope = select_highest_repository_pack()
    return envelope["payload"]


def _tracked_receipts() -> list[dict[str, Any]]:
    paths = subprocess.run(
        ["git", "ls-files", "research/visa/*.jsonl"],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()
    ledger_dirs = sorted(
        {
            (REPO_ROOT / path).parent
            for relative_path in paths
            if (path := Path(relative_path)).name.endswith("-receipts.jsonl")
        }
    )
    # These ledgers already use canonical_url/fetched_at, so no schema mapping is needed.
    return [row for ledger_dir in ledger_dirs for row in load_ledger(ledger_dir).receipts]


def _instant(value: Any) -> datetime:
    if not isinstance(value, str):
        raise TypeError("instant must be a string")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("instant must be timezone-aware")
    return parsed.astimezone(timezone.utc)


def _receipt_failures(
    pack: dict[str, Any], receipts: list[dict[str, Any]]
) -> dict[str, str]:
    failures = {}
    portals = [
        record
        for record in pack["source_records"]
        if record["authority_type"] == "OFFICIAL_PORTAL"
    ]
    for record in portals:
        record_id = record["source_record_id"]
        try:
            verified_at = _instant(record["verified_at"])
        except (TypeError, ValueError) as exc:
            failures[record_id] = f"invalid verified_at instant: {exc}"
            continue
        # A fold derives verified_at from the earliest successful read of its ledger. Coverage
        # therefore requires a successful receipt at that exact instant, not merely an older read.
        matches = [
            row
            for row in receipts
            if row.get("source_record_id") == record_id
            and row.get("canonical_url") == record["canonical_url"]
            and row.get("http_status") == 200
            and row.get("key_phrase_found") is True
        ]
        for row in matches:
            try:
                fetched_at = _instant(row.get("fetched_at"))
            except (TypeError, ValueError):
                continue
            if fetched_at == verified_at:
                break
        else:
            failures[record_id] = (
                "no successful tracked receipt with matching id and canonical_url "
                f"exactly at verified_at {verified_at.isoformat()}"
            )
    return failures


def _assert_receipt_census(
    pack: dict[str, Any], receipts: list[dict[str, Any]], debt: dict[str, str]
) -> None:
    failures = _receipt_failures(pack, receipts)
    assert set(failures) == set(debt), json.dumps(failures, indent=2, sort_keys=True)


def test_every_head_pack_portal_record_has_exact_read_evidence_or_declared_debt() -> None:
    _assert_receipt_census(_load_pack(), _tracked_receipts(), PORTAL_RECEIPT_DEBT)


def test_portal_receipt_debt_is_the_complete_unpaid_portal_census() -> None:
    pack = _load_pack()
    portal_ids = {
        record["source_record_id"]
        for record in pack["source_records"]
        if record["authority_type"] == "OFFICIAL_PORTAL"
    }
    failures = _receipt_failures(pack, _tracked_receipts())
    assert len(portal_ids) == 19
    assert set(PORTAL_RECEIPT_DEBT) == portal_ids
    assert set(failures) == portal_ids


def test_census_rejects_a_fabricated_portal_record_without_a_receipt() -> None:
    pack = copy.deepcopy(_load_pack())
    extra = copy.deepcopy(
        next(
            record
            for record in pack["source_records"]
            if record["authority_type"] == "OFFICIAL_PORTAL"
        )
    )
    extra["source_record_id"] = "00000000-0000-5000-8000-000000000000"
    extra["canonical_url"] = "https://example.test/portal-without-receipt"
    pack["source_records"].append(extra)

    with pytest.raises(AssertionError, match=extra["source_record_id"]):
        _assert_receipt_census(pack, _tracked_receipts(), PORTAL_RECEIPT_DEBT)


TEST_RECORD_ID = "00000000-0000-5000-8000-000000000001"


def _covered_case() -> tuple[dict[str, Any], dict[str, Any]]:
    record = {
        "source_record_id": TEST_RECORD_ID,
        "authority_type": "OFFICIAL_PORTAL",
        "canonical_url": "https://example.test/portal",
        "verified_at": "2026-12-01T00:00:00Z",
    }
    receipt = {
        "source_record_id": TEST_RECORD_ID,
        "canonical_url": record["canonical_url"],
        "http_status": 200,
        "key_phrase_found": True,
        "fetched_at": record["verified_at"],
    }
    return {"source_records": [record]}, receipt


def test_exactly_dated_successful_receipt_covers_a_portal_record() -> None:
    pack, receipt = _covered_case()
    assert _receipt_failures(pack, [receipt]) == {}


def test_covered_record_remaining_in_debt_fails_the_strict_census() -> None:
    pack, receipt = _covered_case()
    with pytest.raises(AssertionError):
        _assert_receipt_census(pack, [receipt], {TEST_RECORD_ID: "already paid"})


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("canonical_url", "https://example.test/wrong"),
        ("http_status", 201),
        ("key_phrase_found", False),
        ("fetched_at", "2026-12-01T00:00:01Z"),
        ("fetched_at", "2026-11-30T23:59:59Z"),
    ],
    ids=["wrong-url", "wrong-status", "key-phrase-not-found", "later-read", "stale-read"],
)
def test_receipt_guards_reject_non_covering_evidence(field: str, value: Any) -> None:
    pack, receipt = _covered_case()
    receipt[field] = value
    assert set(_receipt_failures(pack, [receipt])) == {TEST_RECORD_ID}


@pytest.mark.parametrize("value", [None, "not-an-instant"])
def test_receipt_without_a_valid_instant_does_not_cover(value: Any) -> None:
    pack, receipt = _covered_case()
    receipt["fetched_at"] = value
    assert set(_receipt_failures(pack, [receipt])) == {TEST_RECORD_ID}


def test_invalid_pack_stamp_fails_closed() -> None:
    pack, receipt = _covered_case()
    pack["source_records"][0]["verified_at"] = "not-an-instant"
    assert set(_receipt_failures(pack, [receipt])) == {TEST_RECORD_ID}
