"""Fold the E33G employment agreement and ordinary E31E/E31H sponsor restrictions.

The ordinary E31E and E31H product pages exclude family dependants of Golden
Visa holders. Shared permit codes therefore require an explicit answer about
the sponsor's actual permit. The E33G immigration guide requires an employment
agreement with an employer established outside Indonesia.

https://www.imigrasi.go.id/wna/daftar-visa-indonesia/E31E
https://www.imigrasi.go.id/wna/daftar-visa-indonesia/E31H
https://www.peraturan.go.id/files/permenkumham-no-22-tahun-2023.pdf#page=44
https://www.imigrasi.go.id/wna/daftar-visa-indonesia/E33G
https://singaraja.imigrasi.go.id/golden-visa/
https://kanwilsultra.imigrasi.go.id/wna/daftar-visa-indonesia
https://www.peraturan.go.id/files/permenkumham-no-22-tahun-2023.pdf#page=105
"""

import argparse
import copy
import json
from datetime import UTC, datetime
from pathlib import Path

from backend.scripts.visa_engine.fold_pack_generic import verify_anchor
from backend.scripts.visa_engine.fold_pack_seq28 import _fact_paths, _rule_pack_id
from backend.scripts.visa_engine.gold_replay_driver import _repository_trust_store
from backend.services.visa_engine.models import RulePackPayload

PACKS = Path(__file__).resolve().parents[2] / "services/visa_engine/contracts/packs"
PARENT_DIGEST = "334becd0ac6b8f14447a77e0d3e5483d4740fb0f445fbaaf2a35a6706242fb30"
AGREEMENT = "work.foreign_employment_agreement_confirmed"
GOLDEN = "family.sponsor_golden_visa_confirmed"
PERMIT = "family.sponsor_status_code"
# The published E33A/B/C pages offer the special-talent or world-figure
# permits only for five or ten years (Golden Visa articles 185 and 189).
# E33F and ordinary family codes also occur in the Golden catalogue; their
# code alone does not establish which permit the family member holds.
GOLDEN_CODES = ["E28B", "E28C", "E28D", "E28F", "E33", "E33A", "E33B", "E33C", "E33E"]
FAMILY_PERMITS = ["E31A", "E31B", "E31C", "E31D", "E31E", "E31F", "E31G", "E31H", "E31J"]
FAMILY_SUPPORT = {
    "el.e31e-child-itas-support",
    "el.e31e-sponsor-itas-itap",
    "el.e31h-parent-itas-child-support",
    "el.e31h-sponsor-itas-itap",
}


def exclusion(support: dict, rule_id: str, condition: dict, reason: str) -> dict:
    return {
        "rule_id": rule_id,
        "stage": "HARD_FILTER",
        "scope": "PRODUCTS",
        "product_version_ids": support["product_version_ids"],
        "when": condition,
        "effect": {"type": "EXCLUDE", "reason_code": reason},
        "on_unknown": "NO_EFFECT",
        "priority": 100,
        "required_facts": _fact_paths(condition),
        "source_refs": support["source_refs"],
        "valid_period": {"from": "2026-12-04T07:36:00Z", "to": None},
        "explanation_key": f"explain.{rule_id}",
        "safety_critical": False,
    }


def build_source() -> dict:
    anchor = json.loads((PACKS / "rulepack-prod-034.source.json").read_bytes())
    signed = json.loads((PACKS / "rulepack-prod-034.signed.json").read_bytes())
    if verify_anchor(
        anchor,
        signed,
        trust_store=_repository_trust_store(),
        observed_at=datetime(2026, 12, 4, 6, 24, tzinfo=UTC),
    ) != (34, PARENT_DIGEST):
        raise ValueError("Expected the signed production sequence 34")
    pack = copy.deepcopy(anchor)
    pack.update(
        sequence=35,
        rule_pack_id=str(_rule_pack_id(35)),
        version="2026.12.4",
        previous_payload_sha256=PARENT_DIGEST,
        created_at="2026-12-04T07:36:00Z",
        created_by="visa-oracle.eligibility",
    )
    sources = {source["source_key"]: source for source in pack["source_records"]}
    # Article 63(1)–(3) of the original regulation requires a contract with
    # an employer incorporated abroad. The existing classification record
    # includes the national E33G page. Both records predate this policy.
    regulation_id = sources["peraturan-bpk.permenkumham-22-2023.visa-izin-tinggal"][
        "source_record_id"
    ]
    catalog_id = sources["kepmen-mip-08-gr-01-01-2025-visa-catalog"]["source_record_id"]
    rules = {rule["rule_id"]: rule for rule in pack["rules"]}
    for identifier in FAMILY_SUPPORT:
        rules[identifier]["source_refs"].extend(
            [
                regulation_id,
                sources["peraturan-bpk.permenkumham-11-2024.perubahan-22-2023"]["source_record_id"],
            ]
        )
    remote = rules["el.e33g.remote-work"]
    remote["source_refs"].extend([regulation_id, catalog_id])
    local_employer = rules["hf.e33g.indonesian-employer"]
    local_employer["when"] = {
        "op": "any",
        "args": [
            local_employer["when"],
            {
                "op": "all",
                "args": [
                    {"op": "known", "fact": "work.employer_country_code"},
                    {"op": "eq", "fact": "work.employer_country_code", "value": "ID"},
                ],
            },
        ],
    }
    local_employer["required_facts"] = _fact_paths(local_employer["when"])
    local_employer["source_refs"].extend([regulation_id, catalog_id])
    remote["when"]["args"].append({"op": "eq", "fact": AGREEMENT, "value": True})
    remote["required_facts"] = sorted([*remote["required_facts"], AGREEMENT])
    pack["rules"].append(
        exclusion(
            remote,
            "hf.e33g.no-foreign-employment-agreement",
            {
                "op": "all",
                "args": [
                    {"op": "intersects", "fact": "intent.purposes", "values": ["REMOTE_WORK"]},
                    {"op": "eq", "fact": AGREEMENT, "value": False},
                ],
            },
            "E33G_FOREIGN_EMPLOYMENT_AGREEMENT_REQUIRED",
        )
    )
    for product, relation in (("e31e", "PARENT"), ("e31h", "CHILD")):
        pack["rules"].append(
            exclusion(
                rules[f"el.{product}-sponsor-itas-itap"],
                f"hf.{product}.golden-sponsor",
                {
                    "op": "all",
                    "args": [
                        {"op": "intersects", "fact": "intent.purposes", "values": ["FAMILY"]},
                        {"op": "eq", "fact": "family.relation_to_sponsor", "value": relation},
                        {
                            "op": "any",
                            "args": [
                                {"op": "in", "fact": PERMIT, "values": GOLDEN_CODES},
                                {"op": "eq", "fact": GOLDEN, "value": True},
                            ],
                        },
                    ],
                },
                "ORDINARY_FAMILY_GOLDEN_SPONSOR_EXCLUDED",
            )
        )
        family_rule = rules[f"el.{product}-sponsor-itas-itap"]
        scope = [
            {"op": "intersects", "fact": "intent.purposes", "values": ["FAMILY"]},
            {"op": "eq", "fact": "family.relation_to_sponsor", "value": relation},
        ]
        # Article 33(7), as amended in 2024, covers points 5 (child) and 8
        # (parent). A known family permit or an explicit family basis suffices.
        pack["rules"].append(
            exclusion(
                family_rule,
                f"hf.{product}.family-reunification-sponsor",
                {
                    "op": "all",
                    "args": [
                        *scope,
                        {
                            "op": "any",
                            "args": [
                                {"op": "in", "fact": PERMIT, "values": FAMILY_PERMITS},
                                {
                                    "op": "eq",
                                    "fact": "family.sponsor_permit_basis",
                                    "value": "FAMILY_REUNIFICATION",
                                },
                            ],
                        },
                    ],
                },
                "FAMILY_REUNIFICATION_SPONSOR_EXCLUDED",
            )
        )
        pack["rules"].append(
            exclusion(
                family_rule,
                f"hf.{product}.unconfirmed-family-support",
                {
                    "op": "all",
                    "args": [
                        *scope,
                        {"op": "eq", "fact": "family.sponsor_confirmed", "value": False},
                    ],
                },
                "FAMILY_SPONSOR_SUPPORT_REQUIRED",
            )
        )
    for rule_id in FAMILY_SUPPORT:
        rule = rules[rule_id]
        # Previously an incomplete family match had NO_EFFECT. Preserve that
        # outcome and request Golden status only for otherwise eligible cases.
        previous_facts = rule["required_facts"]
        rule["when"] = {
            "op": "all",
            "args": [
                *({"op": "known", "fact": fact} for fact in previous_facts),
                rule["when"],
                {"op": "not_in", "fact": PERMIT, "values": GOLDEN_CODES},
                {"op": "eq", "fact": GOLDEN, "value": False},
                {"op": "eq", "fact": "family.sponsor_confirmed", "value": True},
            ],
        }
        rule["required_facts"] = sorted(set(previous_facts) | {GOLDEN, "family.sponsor_confirmed"})
        rule["on_unknown"] = "NEEDS_INPUT"
    RulePackPayload.model_validate(pack)
    return pack


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    path = PACKS / "rulepack-prod-035.source.json"
    data = json.dumps(build_source(), ensure_ascii=False, indent=2) + "\n"
    if args.check:
        if path.read_text(encoding="utf-8") != data:
            raise SystemExit("Sequence 35 differs from the deterministic fold")
    else:
        path.write_text(data, encoding="utf-8")


if __name__ == "__main__":
    main()
