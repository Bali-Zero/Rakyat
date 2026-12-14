"""Every seq-37 official-portal stamp needs tracked read evidence."""

from __future__ import annotations

import copy
import json
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[6]
PACK_PATH = (
    Path(__file__).resolve().parents[3]
    / "services/visa_engine/contracts/packs/rulepack-prod-037.signed.json"
)
PORTAL_RECEIPT_DEBT = {
    "beac7609-f2eb-5d16-9453-a60777f7543e": (
        "portal stamp typed by fold_pack_seq37; no committed read ledger (be-visa-h16)"
    )
}


def _load_pack() -> dict[str, Any]:
    return json.loads(PACK_PATH.read_bytes())["payload"]


def _tracked_receipts() -> list[dict[str, Any]]:
    paths = subprocess.run(
        ["git", "ls-files", "*.jsonl"],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()
    rows = []
    for relative_path in paths:
        path = Path(relative_path)
        if "receipt" not in path.name and "read-ledger" not in path.name:
            continue
        for line in (REPO_ROOT / path).read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                if isinstance(row, dict):
                    rows.append(row)
    return rows


def _instant(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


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
        # Identity is the full source_record_id plus canonical_url, never source_key or URL alone.
        # Select the earliest successful read as source_read_ledger.py requires. These historical
        # stamps are later re-attestations, so that evidence instant must not postdate verified_at.
        matches = [
            row
            for row in receipts
            if row.get("source_record_id") == record_id
            and row.get("canonical_url") == record["canonical_url"]
            and row.get("http_status") == 200
            and row.get("key_phrase_found") is True
            and isinstance(row.get("fetched_at"), str)
        ]
        if not matches:
            failures[record_id] = "no successful tracked receipt with matching id and canonical_url"
            continue
        try:
            first_read = min(_instant(row["fetched_at"]) for row in matches)
            verified_at = _instant(record["verified_at"])
        except (TypeError, ValueError) as exc:
            failures[record_id] = f"invalid receipt or verified_at instant: {exc}"
            continue
        if first_read > verified_at:
            failures[record_id] = (
                f"earliest successful read {first_read.isoformat()} postdates "
                f"verified_at {verified_at.isoformat()}"
            )
    return failures


def _assert_receipt_census(
    pack: dict[str, Any], receipts: list[dict[str, Any]], debt: dict[str, str]
) -> None:
    failures = _receipt_failures(pack, receipts)
    assert set(failures) == set(debt), json.dumps(failures, indent=2, sort_keys=True)


def test_every_seq37_portal_record_has_read_evidence_or_declared_debt() -> None:
    _assert_receipt_census(_load_pack(), _tracked_receipts(), PORTAL_RECEIPT_DEBT)


def test_portal_receipt_debt_is_present_in_pack_and_still_unpaid() -> None:
    pack = _load_pack()
    portal_ids = {
        record["source_record_id"]
        for record in pack["source_records"]
        if record["authority_type"] == "OFFICIAL_PORTAL"
    }
    receipt_ids = {row.get("source_record_id") for row in _tracked_receipts()}
    assert set(PORTAL_RECEIPT_DEBT) <= portal_ids
    assert not set(PORTAL_RECEIPT_DEBT) & receipt_ids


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
