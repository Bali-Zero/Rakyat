"""Seq-37 source parity while its production signature is intentionally absent."""

from __future__ import annotations

import json
from datetime import datetime

from backend.scripts.visa_engine.compile_pack import wrap_as_unsigned_pack
from backend.scripts.visa_engine.fold_pack_seq37 import CREATED_AT, build_source
from backend.scripts.visa_engine.gold_replay_driver import PACKS_DIR, _repository_trust_store
from backend.services.visa_engine.bundle import verify_rule_pack
from backend.services.visa_engine.compiler import compile_rule_pack
from backend.services.visa_engine.models import RulePackPayload


def test_seq37_source_is_a_deterministic_successor_of_verified_seq36() -> None:
    """The unsigned candidate has a verified parent; this asserts no signature
    or digest for seq-37 before the authorized signing step creates one."""
    source = json.loads((PACKS_DIR / "rulepack-prod-037.source.json").read_bytes())
    parent_signed = json.loads((PACKS_DIR / "rulepack-prod-036.signed.json").read_bytes())
    parent = verify_rule_pack(
        parent_signed,
        trust_store=_repository_trust_store(),
        observed_at=CREATED_AT,
    )

    assert source == build_source()
    assert source["sequence"] == parent.pack.payload.sequence + 1 == 37
    assert source["previous_payload_sha256"] == parent.payload_sha256.hex()
    candidate = wrap_as_unsigned_pack(RulePackPayload.model_validate(source), observed_at=CREATED_AT)
    assert compile_rule_pack(candidate).ok

    signed_path = PACKS_DIR / "rulepack-prod-037.signed.json"
    if not signed_path.exists():
        return

    signed = json.loads(signed_path.read_bytes())
    observed_at = datetime.fromisoformat(signed["protected"]["signed_at"])
    verified = verify_rule_pack(
        signed,
        trust_store=_repository_trust_store(),
        observed_at=observed_at,
    )
    assert verified.pack.payload.sequence == parent.pack.payload.sequence + 1 == 37
    assert signed["payload"] == source
    assert verified.payload_sha256.hex() == signed["payload_sha256"]
