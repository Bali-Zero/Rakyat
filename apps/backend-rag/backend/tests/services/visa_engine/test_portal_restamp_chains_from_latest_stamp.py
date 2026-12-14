"""The weekly portal re-stamp fold chains from the signed seq-37 pack.

Seq 37 appended the C12 portal record with its own stamp, so its portal records carry two
stamps. ``anchor_portal_stamp`` anchors on the LATEST one, and the fold re-stamps every
portal record, C12 included, back to one stamp.
"""

import copy
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from backend.scripts.visa_engine.fold_pack_generic import anchor_portal_stamp, fold
from backend.scripts.visa_engine.fold_pack_seq25 import Ledger
from backend.scripts.visa_engine.portal_read_receipt import fingerprint
from backend.services.visa_engine.bundle import StaticTrustStore

PACKS = Path(__file__).resolve().parents[3] / "services/visa_engine/contracts/packs"
OLD = "2026-11-27T09:47:36Z"
C12 = "2026-12-08T13:40:10Z"
NOW = datetime(2026, 12, 14, 9, 0, 0, tzinfo=UTC)


def _portals(name: str) -> list[dict]:
    pack = json.loads((PACKS / name).read_bytes())
    return [r for r in pack["source_records"] if r["authority_type"] == "OFFICIAL_PORTAL"]


def test_the_committed_seq37_pack_anchors_on_its_latest_portal_stamp():
    portals = _portals("rulepack-prod-037.source.json")
    assert len(portals) == 19
    assert {r["verified_at"] for r in portals} == {OLD, C12}
    assert anchor_portal_stamp(portals) == C12


def test_the_committed_seq36_pack_still_anchors_on_its_unanimous_stamp():
    assert anchor_portal_stamp(_portals("rulepack-prod-036.source.json")) == OLD


def test_mixed_stamps_anchor_on_the_latest_by_instant_not_by_text():
    portals = copy.deepcopy(_portals("rulepack-prod-036.source.json"))
    portals[0]["verified_at"] = "2026-12-01T00:00:00Z"
    portals[1]["verified_at"] = "2026-12-01T00:00:01Z"
    portals[2]["verified_at"] = "2026-09-30T23:59:59Z"
    assert anchor_portal_stamp(portals) == "2026-12-01T00:00:01Z"


@pytest.mark.parametrize("bad", ["2026-12-01", "not a stamp", "2026-12-01T00:00:00+00:00", None])
def test_an_unparsable_stamp_fails_closed(bad):
    portals = copy.deepcopy(_portals("rulepack-prod-036.source.json"))
    portals[3]["verified_at"] = bad
    with pytest.raises(SystemExit, match="verified_at"):
        anchor_portal_stamp(portals)


def test_no_portal_record_fails_closed():
    with pytest.raises(SystemExit, match="no OFFICIAL_PORTAL record"):
        anchor_portal_stamp([])


def _ledger(portals: list[dict], tmp_path: Path, fetched_at: str) -> Ledger:
    text_dir = tmp_path / "text"
    text_dir.mkdir()
    ledger = Ledger(text_dir=text_dir)
    for record in portals:
        rid = record["source_record_id"]
        body = f"Fake portal page for {rid[:8]}"
        (text_dir / f"{rid[:8]}.txt").write_text(body + "\n", encoding="utf-8")
        ledger.receipts.append(
            {
                "source_record_id": rid,
                "canonical_url": record["canonical_url"],
                "final_url": record["canonical_url"],
                "fetched_at": fetched_at,
                "http_status": 200,
                "key_phrase_found": True,
                "visible_text_sha256": fingerprint(body),
                "text_file": f"text/{rid[:8]}.txt",
            }
        )
        ledger.judgements.append(
            {
                "source_record_id": rid,
                "reader": "test-reader",
                "judge": "reader",
                "judged_at": "2026-12-14T08:55:00Z",
                "semantic_change": "none",
                "checked_sentence": "Fake portal page",
            }
        )
    return ledger


def _fold(tmp_path: Path, fetched_at: str, monkeypatch) -> dict:
    anchor = json.loads((PACKS / "rulepack-prod-037.source.json").read_bytes())
    portals = [r for r in anchor["source_records"] if r["authority_type"] == "OFFICIAL_PORTAL"]
    # The seq-37 signature is not what is under test: keep the digest check, skip the key.
    monkeypatch.setattr(
        "backend.scripts.visa_engine.fold_pack_generic.verify_anchor",
        lambda a, s, **kw: (37, "0" * 64),
    )
    return fold(
        anchor,
        {},
        _ledger(portals, tmp_path, fetched_at),
        trust_store=StaticTrustStore([]),
        version="2026.12.14",
        created_at="2026-12-14T09:00:00Z",
        created_by="test",
        verified_by="test",
        observed_at=NOW,
    )


def test_the_fold_from_seq37_restamps_every_portal_record_to_one_stamp(tmp_path, monkeypatch):
    out = _fold(tmp_path, "2026-12-14T08:50:00Z", monkeypatch)
    assert out["sequence"] == 38
    portals = [r for r in out["source_records"] if r["authority_type"] == "OFFICIAL_PORTAL"]
    assert len(portals) == 19
    assert {r["verified_at"] for r in portals} == {"2026-12-14T08:50:00Z"}
    assert anchor_portal_stamp(portals) == "2026-12-14T08:50:00Z"


@pytest.mark.parametrize("fetched_at", [C12, "2026-12-08T13:40:09Z", OLD])
def test_a_read_equal_to_or_before_the_latest_stamp_is_refused(tmp_path, monkeypatch, fetched_at):
    with pytest.raises(SystemExit, match=f"is not after the previous stamp {C12}"):
        _fold(tmp_path, fetched_at, monkeypatch)
