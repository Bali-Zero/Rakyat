"""The sequence 40 source is what the generic fold makes of its tracked read ledger on signed 39."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from backend.scripts.visa_engine.fold_pack_generic import fold
from backend.scripts.visa_engine.fold_pack_seq25 import load_ledger
from backend.scripts.visa_engine.gold_replay_driver import PACKS_DIR, _repository_trust_store

LEDGER = Path(__file__).resolve().parents[6] / "research/visa/2026-12-29-organ-reattest-seq40"


def test_seq40_source_reproduces_from_its_ledger_and_moves_only_identity_and_stamps() -> None:
    source = json.loads((PACKS_DIR / "rulepack-prod-040.source.json").read_bytes())
    parent = json.loads((PACKS_DIR / "rulepack-prod-039.source.json").read_bytes())
    parent_signed = json.loads((PACKS_DIR / "rulepack-prod-039.signed.json").read_bytes())

    # The fold itself refuses anything beyond identity fields and portal stamps.
    folded = fold(
        parent,
        parent_signed,
        load_ledger(LEDGER),
        trust_store=_repository_trust_store(),
        version=source["version"],
        created_at=source["created_at"],
        created_by=source["created_by"],
        verified_by="organ-gpt-6-1-sol-20261229",
        observed_at=datetime.fromisoformat(source["created_at"]),
        ledger_dir=LEDGER,
    )

    assert folded == source
    assert source["sequence"] == 40
    assert source["previous_payload_sha256"] == parent_signed["payload_sha256"]
    assert source["rules"] == parent["rules"]
    assert source["products"] == parent["products"]
