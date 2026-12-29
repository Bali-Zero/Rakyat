"""The distributed sequence 40 envelope is the reviewed candidate, signed, on top of signed 39."""

from __future__ import annotations

import json
from datetime import datetime

from backend.scripts.visa_engine.compile_pack import wrap_as_unsigned_pack
from backend.scripts.visa_engine.gold_replay_driver import PACKS_DIR, _repository_trust_store
from backend.services.visa_engine.bundle import verify_rule_pack
from backend.services.visa_engine.compiler import compile_rule_pack
from backend.services.visa_engine.models import RulePackPayload

#: The JCS payload digest the gate of the candidate authorised for signing, and no other.
REVIEWED_PAYLOAD_SHA256 = "e27c3e93a1fa89951cf276970595ca8f383d40024c36180d3be036446d0f8052"


def test_seq40_envelope_signs_the_reviewed_candidate_on_top_of_verified_seq39() -> None:
    source = json.loads((PACKS_DIR / "rulepack-prod-040.source.json").read_bytes())
    signed = json.loads((PACKS_DIR / "rulepack-prod-040.signed.json").read_bytes())
    parent_signed = json.loads((PACKS_DIR / "rulepack-prod-039.signed.json").read_bytes())
    observed_at = datetime.fromisoformat(signed["protected"]["signed_at"])
    trust_store = _repository_trust_store()
    parent = verify_rule_pack(parent_signed, trust_store=trust_store, observed_at=observed_at)
    verified = verify_rule_pack(signed, trust_store=trust_store, observed_at=observed_at)

    candidate = wrap_as_unsigned_pack(
        RulePackPayload.model_validate(source), observed_at=observed_at
    )
    assert compile_rule_pack(candidate).ok

    assert signed["payload"] == source
    assert signed["payload_sha256"] == verified.payload_sha256.hex() == REVIEWED_PAYLOAD_SHA256
    assert signed["protected"]["kid"] == "prod-2026-07-1"
    assert verified.pack.payload.sequence == parent.pack.payload.sequence + 1 == 40
    assert source["previous_payload_sha256"] == parent.payload_sha256.hex()
