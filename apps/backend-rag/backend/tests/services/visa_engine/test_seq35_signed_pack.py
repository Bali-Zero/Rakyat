"""The distributed sequence 35 envelope binds the reviewed eligibility source to signed 34."""

import hashlib
import json
from datetime import datetime

from backend.scripts.visa_engine.gold_replay_driver import PACKS_DIR, _repository_trust_store
from backend.services.visa_engine.bundle import verify_rule_pack
from backend.services.visa_engine.compiler import compile_rule_pack


def test_reviewed_source_matches_signed_successor_of_sequence_34():
    raw = (PACKS_DIR / "rulepack-prod-035.source.json").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == (
        "198c83bae3e9d476ea92e789c24f63c4e361c0c02658f30ea0c8f5488cde3c6b"
    )
    source = json.loads(raw)
    signed = json.loads((PACKS_DIR / "rulepack-prod-035.signed.json").read_bytes())
    previous = json.loads((PACKS_DIR / "rulepack-prod-034.signed.json").read_bytes())
    observed_at = datetime.fromisoformat(signed["protected"]["signed_at"])
    trust_store = _repository_trust_store()
    parent = verify_rule_pack(previous, trust_store=trust_store, observed_at=observed_at)
    current = verify_rule_pack(signed, trust_store=trust_store, observed_at=observed_at)
    assert current.pack.payload.sequence == parent.pack.payload.sequence + 1 == 35
    assert current.pack.protected.kid == "prod-2026-07-1"
    assert source["previous_payload_sha256"] == parent.payload_sha256.hex()
    assert current.payload_sha256.hex() == (
        "79b5fea9de8ad06073779562cb51db82bde5cf7285a01abd598dd4f829933a4c"
    )
    assert signed["payload"] == source
    assert compile_rule_pack(current.pack).ok
