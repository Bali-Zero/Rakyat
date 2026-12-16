"""The distributed sequence 36 envelope binds the reviewed eligibility source to signed 35."""

import hashlib
import json
from datetime import datetime

from backend.scripts.visa_engine.gold_replay_driver import PACKS_DIR, _repository_trust_store
from backend.services.visa_engine.bundle import verify_rule_pack
from backend.services.visa_engine.compiler import compile_rule_pack


def test_reviewed_source_matches_signed_successor_of_sequence_35():
    raw = (PACKS_DIR / "rulepack-prod-036.source.json").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == (
        "f9ad2ea502fbad8cea3cb0087de07ad4f873f47a4f2004016dec8cd813e40d85"
    )
    source = json.loads(raw)
    signed = json.loads((PACKS_DIR / "rulepack-prod-036.signed.json").read_bytes())
    previous = json.loads((PACKS_DIR / "rulepack-prod-035.signed.json").read_bytes())
    observed_at = datetime.fromisoformat(signed["protected"]["signed_at"])
    trust_store = _repository_trust_store()
    parent = verify_rule_pack(previous, trust_store=trust_store, observed_at=observed_at)
    current = verify_rule_pack(signed, trust_store=trust_store, observed_at=observed_at)
    assert current.pack.payload.sequence == parent.pack.payload.sequence + 1 == 36
    assert current.pack.protected.kid == "prod-2026-07-1"
    assert source["previous_payload_sha256"] == parent.payload_sha256.hex()
    assert current.payload_sha256.hex() == (
        "2ddb06123fc5dfbbe3b7f551248aa3364666b43a50af736f395a44f8c43eddb8"
    )
    assert signed["payload"] == source
    assert compile_rule_pack(current.pack).ok
