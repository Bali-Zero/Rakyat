"""The head pack's official-portal stamps are judged per read ledger, as the fold makes them.

The fold (``fold_pack_generic.attestation_instant``) gives EVERY portal record the same
``verified_at``: the earliest successful read of the whole ledger it consumed.
``baseline_ledger.attested_reads`` states the other half: one read at that instant qualifies the
ledger, and each record then needs a judged successful read in that same ledger. So a record is
covered by a tracked ledger L when, in L alone (ledgers are never combined):

1. the earliest successful read over the pack's portal records equals the record's ``verified_at``;
2. L holds a successful read of the record (same id, same canonical_url, HTTP 200, key phrase
   found) not before that stamp;
3. L holds a judgement for the record.

Instants must be timezone-aware; a naive one never covers. The head pack's uncovered records are
a strict, reasoned debt map: a paid debt fails the census, and so does a new uncovered record.
"""

from __future__ import annotations

import copy
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

# Reuse the house helpers: the same row reader and the same "successful read" test the baseline
# organ and the fold use. Their instant parser reads a naive string as UTC, so the tz-aware
# check is ours (``_aware``).
from backend.scripts.visa_engine.baseline_ledger import (
    _rows,
    attested_reads,
    is_success,
)
from backend.scripts.visa_engine.gold_replay_driver import select_highest_repository_pack

REPO_ROOT = Path(__file__).resolve().parents[6]
PACKS_DIR = Path(__file__).resolve().parents[3] / "services/visa_engine/contracts/packs"
LEDGER_ROOT = REPO_ROOT / "research/visa"

Ledger = tuple[list[dict[str, Any]], list[dict[str, Any]]]  # (receipts, judgements)

RENEWAL_STAMP = "2026-11-27T09:47:36Z"
RENEWAL_DEBT = (
    "stamped 2026-11-27T09:47:36Z by the seq-34 renewal from a read ledger that was never "
    "committed: no tracked ledger has that instant as its earliest read"
)
C12_ID = "beac7609-f2eb-5d16-9453-a60777f7543e"
HEAD_PACK_PORTAL_DEBT = {
    "bc309fa9-d14e-5625-b914-72fe4a68c19d": RENEWAL_DEBT,
    "3da72c7b-783e-51e3-9168-6c54bce709ed": RENEWAL_DEBT,
    "dcf08e19-fbc3-5f96-93fa-0325b1ffe91d": RENEWAL_DEBT,
    "950a9f63-0b78-5a9e-ba12-9454e4b7dfb2": RENEWAL_DEBT,
    "570f2bc4-5120-561f-90ba-58fcd9507514": RENEWAL_DEBT,
    "40523028-431b-5ae0-a937-277882f0f243": RENEWAL_DEBT,
    "50457cd0-b67f-5b88-bf66-33bcf62f3d9b": RENEWAL_DEBT,
    "ecd22722-3e42-5808-be18-45fbb7d8e9c5": RENEWAL_DEBT,
    "f9306203-0bdc-5dd8-9603-554e7eefedc8": RENEWAL_DEBT,
    "86880290-68c2-5220-8f9e-2350678e5f09": RENEWAL_DEBT,
    "153beca1-a24b-5440-bac0-b46c3d19da6f": RENEWAL_DEBT,
    "2d090f3a-5a93-5181-b3d1-253d87a1a17c": RENEWAL_DEBT,
    "ca5a2ce8-83bb-58ec-b2d9-285833cf085a": RENEWAL_DEBT,
    "d3ad622e-f2d9-5b31-8ede-bc87e6b9cc0e": RENEWAL_DEBT,
    "5e64ec6b-8fcc-5518-b70f-87bf22aa5e29": RENEWAL_DEBT,
    "38242587-f4da-5c31-b0ea-662f7fdc475c": RENEWAL_DEBT,
    "cb1b7182-1e29-58df-9aec-4e9bf66e10de": RENEWAL_DEBT,
    "38a6cb08-041f-51e4-86e4-9e73243acd3a": RENEWAL_DEBT,
    C12_ID: (
        "portal stamp typed by fold_pack_seq37, not folded from any read ledger; no tracked read "
        "of it on the address pack 37 names"
    ),
}
# The debt belongs to a pack, not to whichever pack is the head: 38 re-read every portal record
# on its new address from one tracked ledger and owes nothing.
PORTAL_DEBT_BY_SEQUENCE: dict[int, dict[str, str]] = {37: HEAD_PACK_PORTAL_DEBT, 38: {}, 39: {}, 40: {}}


def _aware(value: Any) -> datetime | None:
    """A timezone-aware UTC instant, or None (not a string, malformed, or naive)."""
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone(timezone.utc) if parsed.tzinfo else None


def _portals(pack: dict[str, Any]) -> list[dict[str, Any]]:
    return [r for r in pack["source_records"] if r["authority_type"] == "OFFICIAL_PORTAL"]


def _covered_by(portals: list[dict[str, Any]], ledger: Ledger) -> set[str]:
    """The portal records ONE ledger covers (thin adapter over the rule in the module docstring)."""
    receipts, judgements = ledger
    ids = {p["source_record_id"] for p in portals}
    reads = [
        (r, at)
        for r in receipts
        if r.get("source_record_id") in ids and is_success(r) and (at := _aware(r["fetched_at"]))
    ]
    if not reads:
        return set()
    earliest = min(at for _, at in reads)
    judged = {j.get("source_record_id") for j in judgements}
    covered = set()
    for record in portals:
        rid = record["source_record_id"]
        stamp = _aware(record.get("verified_at"))
        if stamp is None or stamp != earliest or rid not in judged:
            continue
        # "not before the stamp" holds for every read once the stamp is the ledger's earliest read.
        if any(
            r.get("source_record_id") == rid
            and r.get("canonical_url") == record["canonical_url"]
            and at >= stamp
            for r, at in reads
        ):
            covered.add(rid)
    return covered


def _uncovered(pack: dict[str, Any], ledgers: list[Ledger]) -> set[str]:
    portals = _portals(pack)
    covered: set[str] = set()
    for ledger in ledgers:  # one ledger at a time: ledgers are never combined
        covered |= _covered_by(portals, ledger)
    return {p["source_record_id"] for p in portals} - covered


def _tracked_ledgers() -> list[Ledger]:
    paths = subprocess.run(
        ["git", "ls-files", "research/visa/*.jsonl"],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()
    dirs = sorted({(REPO_ROOT / p).parent for p in paths if p.endswith("-receipts.jsonl")})
    return [(_rows(d, "*-receipts.jsonl"), _rows(d, "*-judgements.jsonl")) for d in dirs]


def _assert_census(pack: dict[str, Any], ledgers: list[Ledger], debt: dict[str, str]) -> None:
    uncovered = _uncovered(pack, ledgers)
    assert uncovered == set(debt), (
        f"uncovered but not declared: {sorted(uncovered - set(debt))}; "
        f"declared but now covered: {sorted(set(debt) - uncovered)}"
    )


def _signed_pack(sequence: int) -> dict[str, Any]:
    path = PACKS_DIR / f"rulepack-prod-{sequence:03d}.signed.json"
    return json.loads(path.read_text(encoding="utf-8"))["payload"]


# --- real data -------------------------------------------------------------------------------


@pytest.mark.parametrize("sequence", [25, 29])
def test_older_packs_are_covered_by_their_tracked_ledgers(sequence: int) -> None:
    pack = _signed_pack(sequence)
    ledgers = _tracked_ledgers()
    assert len(ledgers) >= 4  # a loader that returns [] would pass an empty pack, not this
    assert len(_portals(pack)) == 18
    assert _uncovered(pack, ledgers) == set()


def test_seq29_coverage_agrees_with_the_baseline_organ() -> None:
    pack = _signed_pack(29)
    portals = _portals(pack)
    assert len(portals) == 18
    attested = attested_reads(LEDGER_ROOT, portals)
    assert set(attested) == {p["source_record_id"] for p in portals}


def test_head_pack_portal_stamps_are_covered_or_declared_debt() -> None:
    _, envelope = select_highest_repository_pack()
    pack = envelope["payload"]
    _assert_census(pack, _tracked_ledgers(), PORTAL_DEBT_BY_SEQUENCE[pack["sequence"]])


def test_the_seq38_source_owes_no_portal_read() -> None:
    """Every portal stamp of 38 is the earliest read of one tracked ledger, with its judgement."""
    pack = json.loads((PACKS_DIR / "rulepack-prod-038.source.json").read_text(encoding="utf-8"))
    assert len(_portals(pack)) == 16
    _assert_census(pack, _tracked_ledgers(), PORTAL_DEBT_BY_SEQUENCE[38])


def test_the_seq39_source_owes_no_portal_read() -> None:
    """39 reads no page: its sixteen portal stamps are those of 38, from the same tracked ledger."""
    pack = json.loads((PACKS_DIR / "rulepack-prod-039.source.json").read_text(encoding="utf-8"))
    parent = json.loads((PACKS_DIR / "rulepack-prod-038.source.json").read_text(encoding="utf-8"))
    assert len(_portals(pack)) == 16
    assert _portals(pack) == _portals(parent)
    _assert_census(pack, _tracked_ledgers(), PORTAL_DEBT_BY_SEQUENCE[39])


def test_the_seq40_source_owes_no_portal_read() -> None:
    """40 reads all sixteen portal pages again, in one tracked ledger of its own."""
    pack = json.loads((PACKS_DIR / "rulepack-prod-040.source.json").read_text(encoding="utf-8"))
    assert len(_portals(pack)) == 16
    _assert_census(pack, _tracked_ledgers(), PORTAL_DEBT_BY_SEQUENCE[40])


def test_seq37_debt_reasons_are_true() -> None:
    pack = _signed_pack(37)
    portals = {p["source_record_id"]: p for p in _portals(pack)}
    assert len(portals) == 19
    assert set(HEAD_PACK_PORTAL_DEBT) == set(portals)
    for rid, reason in HEAD_PACK_PORTAL_DEBT.items():
        if reason == RENEWAL_DEBT:
            assert portals[rid]["verified_at"] == RENEWAL_STAMP
    tracked = {
        (r.get("source_record_id"), r.get("canonical_url"))
        for receipts, _ in _tracked_ledgers()
        for r in receipts
    }
    assert (C12_ID, portals[C12_ID]["canonical_url"]) not in tracked
    assert portals[C12_ID]["verified_at"] != RENEWAL_STAMP


# --- synthetic: the rule and each of its guards --------------------------------------------------

STAMP = "2026-12-01T00:00:00Z"
URL = "https://example.test/portal"
ID_A = "00000000-0000-5000-8000-00000000000a"
ID_B = "00000000-0000-5000-8000-00000000000b"


def _record(rid: str, stamp: str = STAMP) -> dict[str, Any]:
    return {
        "source_record_id": rid,
        "authority_type": "OFFICIAL_PORTAL",
        "canonical_url": f"{URL}/{rid[-1]}",
        "verified_at": stamp,
    }


def _read(rid: str, at: str = STAMP, **overrides: Any) -> dict[str, Any]:
    row = {
        "source_record_id": rid,
        "canonical_url": f"{URL}/{rid[-1]}",
        "http_status": 200,
        "key_phrase_found": True,
        "fetched_at": at,
    }
    return {**row, **overrides}


def _judgement(rid: str) -> dict[str, Any]:
    return {"source_record_id": rid, "semantic_change": "none"}


def _case() -> tuple[dict[str, Any], list[Ledger]]:
    """Two portal records, one ledger: A read first (at the stamp), B read 5 s later, both judged."""
    pack = {"source_records": [_record(ID_A), _record(ID_B)]}
    receipts = [_read(ID_A), _read(ID_B, "2026-12-01T00:00:05Z")]
    return pack, [(receipts, [_judgement(ID_A), _judgement(ID_B)])]


def test_a_later_read_record_is_covered_by_the_ledger_that_stamped_the_earliest() -> None:
    pack, ledgers = _case()
    assert _uncovered(pack, ledgers) == set()  # the per-record rule would fail B


def test_each_record_may_be_covered_by_its_own_ledger() -> None:
    pack = {"source_records": [_record(ID_A), _record(ID_B)]}
    ledgers = [([_read(ID_A)], [_judgement(ID_A)]), ([_read(ID_B)], [_judgement(ID_B)])]
    assert _uncovered(pack, ledgers) == set()


def test_a_read_and_a_judgement_in_different_ledgers_do_not_combine() -> None:
    pack = {"source_records": [_record(ID_A)]}
    ledgers = [([_read(ID_A)], []), ([], [_judgement(ID_A)])]
    assert _uncovered(pack, ledgers) == {ID_A}


@pytest.mark.parametrize(
    "change",
    [
        {"source_record_id": "00000000-0000-5000-8000-0000000000ff"},
        {"canonical_url": "https://example.test/elsewhere"},
        {"http_status": 201},
        {"key_phrase_found": False},
        {"fetched_at": "2026-12-01T00:00:00"},  # naive
        {"fetched_at": "not-an-instant"},
        {"fetched_at": None},
    ],
    ids=["wrong-id", "wrong-url", "status-not-200", "key-phrase-false", "naive", "malformed", "missing"],
)
def test_a_read_that_does_not_qualify_leaves_the_record_uncovered(change: dict[str, Any]) -> None:
    pack = {"source_records": [_record(ID_A)]}
    ledgers = [([_read(ID_A, **change)], [_judgement(ID_A)])]
    assert _uncovered(pack, ledgers) == {ID_A}


def test_another_records_read_does_not_stand_in_for_this_one() -> None:
    pack = {"source_records": [_record(ID_A), _record(ID_B)]}
    stray = _read(ID_B, canonical_url=_record(ID_A)["canonical_url"])  # B's id, A's url
    ledgers = [([_read(ID_B), stray], [_judgement(ID_A), _judgement(ID_B)])]
    assert _uncovered(pack, ledgers) == {ID_A}


def test_a_stamp_earlier_than_every_read_of_the_ledger_is_not_covered() -> None:
    pack = {"source_records": [_record(ID_A, "2026-11-30T00:00:00Z")]}
    ledgers = [([_read(ID_A)], [_judgement(ID_A)])]
    assert _uncovered(pack, ledgers) == {ID_A}


def test_a_read_before_the_stamp_leaves_the_record_uncovered() -> None:
    pack = {"source_records": [_record(ID_A)]}
    ledgers = [([_read(ID_A, "2026-11-30T23:59:59Z")], [_judgement(ID_A)])]
    assert _uncovered(pack, ledgers) == {ID_A}


def test_a_ledger_whose_earliest_read_differs_from_the_stamp_covers_nothing() -> None:
    pack, [(receipts, judgements)] = _case()
    receipts[1] = _read(ID_B, "2026-11-30T12:00:00Z")  # B was read before A: earliest != stamp
    assert _uncovered(pack, [(receipts, judgements)]) == {ID_A, ID_B}


def test_a_naive_read_cannot_become_the_earliest_instant() -> None:
    pack, [(receipts, judgements)] = _case()
    receipts.append(_read(ID_B, "2026-11-01T00:00:00"))  # naive and earlier: ignored, not minimum
    assert _uncovered(pack, [(receipts, judgements)]) == set()


def test_a_naive_stamp_is_never_covered() -> None:
    pack, ledgers = _case()
    pack["source_records"][0]["verified_at"] = "2026-12-01T00:00:00"
    assert ID_A in _uncovered(pack, ledgers)


def test_a_record_without_a_judgement_is_uncovered() -> None:
    pack, [(receipts, judgements)] = _case()
    assert _uncovered(pack, [(receipts, [_judgement(ID_A)])]) == {ID_B}
    assert _uncovered(pack, [(receipts, [])]) == {ID_A, ID_B}
    assert _uncovered(pack, [(receipts, [{"source_record_id": "other"}])]) == {ID_A, ID_B}


def test_the_census_is_strict_in_both_directions() -> None:
    pack, ledgers = _case()
    with pytest.raises(AssertionError, match="declared but now covered"):
        _assert_census(pack, ledgers, {ID_A: "paid"})
    with pytest.raises(AssertionError, match="uncovered but not declared"):
        _assert_census(pack, [], {ID_A: "declared"})
    _assert_census(pack, [], {ID_A: "x", ID_B: "y"})


def test_a_fabricated_head_portal_record_fails_the_census() -> None:
    _, envelope = select_highest_repository_pack()
    pack = copy.deepcopy(envelope["payload"])
    extra = copy.deepcopy(_portals(pack)[0])
    extra["source_record_id"] = "00000000-0000-5000-8000-000000000000"
    pack["source_records"].append(extra)
    with pytest.raises(AssertionError, match="00000000-0000-5000-8000-000000000000"):
        _assert_census(pack, _tracked_ledgers(), PORTAL_DEBT_BY_SEQUENCE[pack["sequence"]])
