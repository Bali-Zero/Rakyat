"""The distributed sequence 39 envelope is the reviewed candidate, signed, on top of signed 38."""

from __future__ import annotations

import json
from datetime import datetime

from backend.scripts.visa_engine.compile_pack import wrap_as_unsigned_pack
from backend.scripts.visa_engine.fold_pack_seq39 import DEFAULT_LEDGER, build_source
from backend.scripts.visa_engine.gold_replay_driver import PACKS_DIR, _repository_trust_store
from backend.services.visa_engine.bundle import verify_rule_pack
from backend.services.visa_engine.compiler import compile_rule_pack
from backend.services.visa_engine.models import RulePackPayload

#: The JCS payload digest the gate of the candidate authorised for signing, and no other.
REVIEWED_PAYLOAD_SHA256 = "1537d8d58cfcfbded1b351982be11cb624675a9ddf574b3bcae55c1c47491f21"


def test_seq39_envelope_signs_the_reviewed_candidate_on_top_of_verified_seq38() -> None:
    source = json.loads((PACKS_DIR / "rulepack-prod-039.source.json").read_bytes())
    signed = json.loads((PACKS_DIR / "rulepack-prod-039.signed.json").read_bytes())
    parent_signed = json.loads((PACKS_DIR / "rulepack-prod-038.signed.json").read_bytes())
    observed_at = datetime.fromisoformat(signed["protected"]["signed_at"])
    trust_store = _repository_trust_store()
    parent = verify_rule_pack(parent_signed, trust_store=trust_store, observed_at=observed_at)
    verified = verify_rule_pack(signed, trust_store=trust_store, observed_at=observed_at)

    assert source == build_source(DEFAULT_LEDGER)
    candidate = wrap_as_unsigned_pack(
        RulePackPayload.model_validate(source), observed_at=observed_at
    )
    assert compile_rule_pack(candidate).ok

    assert signed["payload"] == source
    assert signed["payload_sha256"] == verified.payload_sha256.hex() == REVIEWED_PAYLOAD_SHA256
    assert signed["protected"]["kid"] == "prod-2026-07-1"
    assert verified.pack.payload.sequence == parent.pack.payload.sequence + 1 == 39
    assert source["previous_payload_sha256"] == parent.payload_sha256.hex()
