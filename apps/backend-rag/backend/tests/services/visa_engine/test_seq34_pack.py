"""Sequence 34 renews the 18 official portal attestations on signed sequence 33."""

import hashlib
import json
from datetime import datetime

from backend.scripts.visa_engine.gold_replay_driver import PACKS_DIR, _repository_trust_store
from backend.services.visa_engine.bundle import verify_rule_pack
from backend.services.visa_engine.compiler import compile_rule_pack


def test_reviewed_source_matches_signed_successor_of_sequence_33():
    raw = (PACKS_DIR / "rulepack-prod-034.source.json").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == (
        "48fa36810e627f2c4868c0064dccba8585ef070020b3eeabe5b396e423fc99f9"
    )
    source = json.loads(raw)
    signed = json.loads((PACKS_DIR / "rulepack-prod-034.signed.json").read_bytes())
    previous = json.loads((PACKS_DIR / "rulepack-prod-033.signed.json").read_bytes())
    observed_at = datetime.fromisoformat(signed["protected"]["signed_at"])
    trust_store = _repository_trust_store()
    parent = verify_rule_pack(previous, trust_store=trust_store, observed_at=observed_at)
    current = verify_rule_pack(signed, trust_store=trust_store, observed_at=observed_at)
    assert current.pack.payload.sequence == parent.pack.payload.sequence + 1 == 34
    assert current.pack.protected.kid == "prod-2026-07-1"
    assert source["previous_payload_sha256"] == parent.payload_sha256.hex()
    assert current.payload_sha256.hex() == (
        "334becd0ac6b8f14447a77e0d3e5483d4740fb0f445fbaaf2a35a6706242fb30"
    )
    assert signed["payload"] == source
    assert compile_rule_pack(current.pack).ok


def test_renewal_preserves_rules_products_and_all_non_attestation_source_fields():
    source = json.loads((PACKS_DIR / "rulepack-prod-034.source.json").read_bytes())
    parent = json.loads((PACKS_DIR / "rulepack-prod-033.signed.json").read_bytes())["payload"]
    assert source["rules"] == parent["rules"]
    assert source["products"] == parent["products"]
    renewed = 0
    for old, new in zip(parent["source_records"], source["source_records"], strict=True):
        if old["authority_type"] == "OFFICIAL_PORTAL":
            assert new == {
                **old,
                "verified_at": "2026-11-27T09:47:36Z",
                "verified_by": "organ-sonnet-20261127",
            }
            renewed += 1
        else:
            assert old == new
    assert renewed == 18
