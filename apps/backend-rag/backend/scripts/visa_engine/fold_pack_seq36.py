"""Correct the D12 continuous-stay ceiling on the verified sequence 35 parent.

Immigration permits an initial 180 days and one approved extension of up to
180 days. The one- or two-year visa validity is independent of this stay.
https://www.imigrasi.go.id/wna/daftar-visa-indonesia/D12
"""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

from backend.scripts.visa_engine.fold_pack_generic import verify_anchor
from backend.scripts.visa_engine.fold_pack_seq28 import _rule_pack_id
from backend.scripts.visa_engine.fold_pack_seq32 import D12_RULE_IDS, _d12_when
from backend.scripts.visa_engine.gold_replay_driver import _repository_trust_store
from backend.services.visa_engine.models import RulePackPayload

PACKS = Path(__file__).resolve().parents[2] / "services/visa_engine/contracts/packs"
PARENT_DIGEST = "79b5fea9de8ad06073779562cb51db82bde5cf7285a01abd598dd4f829933a4c"
CREATED_AT = datetime(2026, 12, 5, 8, 49, tzinfo=UTC)


def build_source() -> dict:
    pack = json.loads((PACKS / "rulepack-prod-035.source.json").read_bytes())
    signed = json.loads((PACKS / "rulepack-prod-035.signed.json").read_bytes())
    if verify_anchor(
        pack, signed, trust_store=_repository_trust_store(), observed_at=CREATED_AT
    ) != (35, PARENT_DIGEST):
        raise ValueError("Expected signed production sequence 35")

    pack.update(
        sequence=36,
        rule_pack_id=str(_rule_pack_id(36)),
        version="2026.12.5",
        previous_payload_sha256=PARENT_DIGEST,
        created_at=CREATED_AT.isoformat().replace("+00:00", "Z"),
        created_by="visa-oracle.d12-extension",
    )
    product = next(product for product in pack["products"] if product["product_code"] == "D12")
    product["extension_policy"].update(allowed=True, days_per_extension=180, maximum_extensions=1)
    rules = {rule["rule_id"]: rule for rule in pack["rules"]}
    for rule_id in D12_RULE_IDS:
        rule = rules[rule_id]
        if rule["when"] != _d12_when(180):
            raise ValueError(f"Unexpected D12 support condition in {rule_id}")
        rule["when"] = _d12_when(360)
    RulePackPayload.model_validate(pack)
    return pack


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    source = PACKS / "rulepack-prod-036.source.json"
    rendered = json.dumps(build_source(), ensure_ascii=False, indent=2) + "\n"
    if args.check:
        if source.read_text(encoding="utf-8") != rendered:
            raise SystemExit("Sequence 36 differs from its deterministic fold")
    else:
        source.write_text(rendered, encoding="utf-8")


if __name__ == "__main__":
    main()
