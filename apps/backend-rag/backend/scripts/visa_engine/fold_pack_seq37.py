"""Fold seq-37: add the sponsor-backed, single-entry C12 pre-investment route.

C12 is grounded solely in the verified official C12 law card: pre-investment or
starting a business (including field survey / feasibility study), single entry,
initial 60- or 180-day stay, and a required sponsor.  It deliberately carries
no commercial pricing key and does not import D12's CV/itinerary conditions.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from backend.scripts.visa_engine.fold_pack_generic import verify_anchor
from backend.scripts.visa_engine.fold_pack_seq28 import _rule_pack_id
from backend.scripts.visa_engine.gold_replay_driver import _repository_trust_store
from backend.services.visa_engine.models import RulePackPayload

PACKS = Path(__file__).resolve().parents[2] / "services/visa_engine/contracts/packs"
CREATED_AT = datetime(2026, 12, 8, 13, 41, tzinfo=UTC)
EFFECTIVE_FROM = "2026-12-08T13:41:00Z"
C12_PRODUCT_ID = str(uuid.uuid5(uuid.NAMESPACE_URL, "visa-oracle/product/C12/seq37"))
C12_SOURCE_ID = "beac7609-f2eb-5d16-9453-a60777f7543e"
CLASSIFICATION_SOURCE_ID = "e3572ad2-08a9-55bd-b818-353b3e9db715"
C12_RULE_ID = "el.c12.single-entry-preinvestment"
C12_PAID_WORK_EXCLUDE_RULE_ID = "hf.visit.indonesia-paid-work-excluded"
C12_SOURCE_URL = "https://www.imigrasi.go.id/wna/daftar-visa-indonesia/C12"


def build_source() -> dict[str, Any]:
    """Build the unsigned candidate from a verified signed seq-36 parent."""
    parent = json.loads((PACKS / "rulepack-prod-036.source.json").read_bytes())
    signed = json.loads((PACKS / "rulepack-prod-036.signed.json").read_bytes())
    verified_sequence, parent_digest = verify_anchor(
        parent, signed, trust_store=_repository_trust_store(), observed_at=CREATED_AT
    )
    if (verified_sequence, parent_digest) != (
        36,
        "2ddb06123fc5dfbbe3b7f551248aa3364666b43a50af736f395a44f8c43eddb8",
    ):
        raise ValueError("Expected signed production sequence 36")
    pack = parent
    pack.update(
        sequence=37,
        rule_pack_id=str(_rule_pack_id(37)),
        version="2026.12.8",
        previous_payload_sha256=parent_digest,
        created_at=CREATED_AT.isoformat().replace("+00:00", "Z"),
        created_by="visa-oracle.c12-preinvestment",
    )
    law = json.loads((PACKS.parents[1] / "families/law/C/C12.json").read_bytes())
    classification = next(
        row for row in pack["source_records"] if row["source_record_id"] == CLASSIFICATION_SOURCE_ID
    )
    checked = "2026-12-08T13:40:10Z"
    # History of a signed pack: this record carries its own stamp. fold_pack_generic.anchor_portal_stamp
    # anchors on the latest portal stamp, so the next fold chains from here and re-stamps all records.
    # The stored quotation fingerprint covers the law card's official visa-type
    # paragraph. The portal reading receipt fingerprints the entire visible page.
    quote_hash = hashlib.sha256(law["jenis_visa_verbatim"].encode("utf-8")).hexdigest()
    pack["source_records"].append(
        {
            "source_record_id": C12_SOURCE_ID,
            "source_key": "imigrasi.go.id.c12.daftar-visa-indonesia",
            "canonical_url": C12_SOURCE_URL,
            "status": "VERIFIED",
            "version": 1,
            "language": "id",
            "locators": [],
            "title": "Visa Kunjungan Pra-Investasi (C12) — Direktorat Jenderal Imigrasi",
            "publisher": "Direktorat Jenderal Imigrasi (Ditjen Imigrasi)",
            "authority_type": "OFFICIAL_PORTAL",
            "document_number": None,
            "verified_by": "oracle-c12-m5",
            "jurisdiction": "ID",
            # Decree M.IP-08.GR.01.01/2025 lists C12 in annex row 12 (PDF p. 23).
            # KELIMA (p. 3) takes effect 30 days after 2 May 2025; the portal check is dated below.
            "legal_period": dict(classification["legal_period"]),
            "recorded_period": {"from": checked, "to": None},
            "content_sha256": quote_hash,
            "retrieved_at": checked,
            "verified_at": checked,
            "freshness_policy": {"kind": "MAX_AGE_SINCE_VERIFIED_AT", "max_age_seconds": 2764800},
            "supersedes_source_record_id": None,
        }
    )
    pack["products"].append(
        {
            "names": {
                "en": "Pre-Investment Visit Visa (C12)",
                "id": "Visa Kunjungan Pra-Investasi (C12)",
            },
            "status": "ACTIVE",
            "category": "SHORT_STAY",
            "pricing_key": None,
            "source_refs": [C12_SOURCE_ID, CLASSIFICATION_SOURCE_ID],
            "stay_policy": {"kind": "FIXED_DAYS", "minimum_days": 60, "maximum_days": 180},
            "clock_policy": {"anchor": "NOT_APPLICABLE", "available": False, "checkpoints": []},
            "entry_policy": {"entry_count": "SINGLE"},
            "legacy_codes": [],
            "legacy_slugs": [],
            "product_code": "C12",
            "valid_period": {"from": EFFECTIVE_FROM, "to": None},
            # Immigration requires a guarantor but does not restrict them to
            # an employer, school or other specific sponsor category.
            "sponsor_types": [],
            "public_catalog": True,
            "covered_purposes": ["INVESTMENT"],
            # The card confirms extension up to 12 months but does not state a
            # per-extension duration.  Do not manufacture one from the 60/180
            # *initial* options.
            "extension_policy": {
                "status": "UNKNOWN",
                "allowed": False,
                "reason_code": "C12_EXTENSION_SHAPE_NOT_STATED",
                "days_per_extension": None,
                "maximum_extensions": 0,
            },
            "product_version_id": C12_PRODUCT_ID,
            "prohibited_activities": ["selling_goods_services", "indonesian_source_remuneration"],
        }
    )
    pack["rules"].append(
        {
            "rule_id": C12_RULE_ID,
            "scope": "PRODUCTS",
            "stage": "ELIGIBILITY",
            "priority": 90,
            "when": {
                "op": "all",
                "args": [
                    {"op": "intersects", "fact": "intent.purposes", "values": ["INVESTMENT"]},
                    {"op": "known", "fact": "intent.preinvestment_survey"},
                    {"op": "eq", "fact": "intent.preinvestment_survey", "value": True},
                    {"op": "eq", "fact": "immigration.currently_in_indonesia", "value": False},
                    {"op": "eq", "fact": "intent.entry_pattern", "value": "SINGLE"},
                    {"op": "lte", "fact": "intent.stay_days", "value": 180},
                    {"op": "eq", "fact": "family.sponsor_confirmed", "value": True},
                ],
            },
            "effect": {
                "type": "SUPPORT",
                "reason_code": "C12_SINGLE_ENTRY_PREINVESTMENT",
                "covered_purposes": ["INVESTMENT"],
            },
            "on_unknown": "NEEDS_INPUT",
            "source_refs": [C12_SOURCE_ID, CLASSIFICATION_SOURCE_ID],
            "valid_period": {"from": EFFECTIVE_FROM, "to": None},
            "required_facts": [
                "intent.purposes",
                "intent.preinvestment_survey",
                "immigration.currently_in_indonesia",
                "intent.entry_pattern",
                "intent.stay_days",
                "family.sponsor_confirmed",
            ],
            "explanation_key": "explain.el.c12.single-entry-preinvestment",
            "safety_critical": False,
            "product_version_ids": [C12_PRODUCT_ID],
        }
    )
    c2 = next(product for product in pack["products"] if product["product_code"] == "C2")
    d12 = next(product for product in pack["products"] if product["product_code"] == "D12")
    # Only an explicit disclosure of local remuneration excludes these
    # visit routes. Salary received solely abroad is not this condition.
    pack["rules"].append(
        {
            "rule_id": C12_PAID_WORK_EXCLUDE_RULE_ID,
            "scope": "PRODUCTS",
            "stage": "HARD_FILTER",
            "priority": 80,
            "when": {
                "op": "all",
                "args": [
                    {"op": "eq", "fact": "intent.preinvestment_survey", "value": True},
                    {"op": "eq", "fact": "work.indonesia_source_compensation", "value": True},
                ],
            },
            "effect": {"type": "EXCLUDE", "reason_code": "BUSINESS_LOCAL_COMPENSATION_NOT_ALLOWED"},
            "on_unknown": "NO_EFFECT",
            "source_refs": [*c2["source_refs"], *d12["source_refs"], C12_SOURCE_ID],
            "valid_period": {"from": EFFECTIVE_FROM, "to": None},
            "required_facts": ["intent.preinvestment_survey", "work.indonesia_source_compensation"],
            "explanation_key": "explain.hf.visit.indonesia-paid-work-excluded",
            "safety_critical": False,
            "product_version_ids": [
                c2["product_version_id"],
                d12["product_version_id"],
                C12_PRODUCT_ID,
            ],
        }
    )
    # Survey answers carve out the specialised route without changing parent C2.
    pack["rules"].append(
        {
            "rule_id": "hf.c2.preinvestment-survey-special-route",
            "scope": "PRODUCTS",
            "stage": "HARD_FILTER",
            "priority": 80,
            "when": {
                "op": "all",
                "args": [
                    {"op": "eq", "fact": "intent.preinvestment_survey", "value": True},
                    {
                        "op": "not",
                        "arg": {
                            "op": "intersects",
                            "fact": "intent.purposes",
                            "values": ["BUSINESS_MEETINGS"],
                        },
                    },
                ],
            },
            "effect": {"type": "EXCLUDE", "reason_code": "C2_PREINVESTMENT_SURVEY_SPECIAL_ROUTE"},
            "on_unknown": "NO_EFFECT",
            "source_refs": c2["source_refs"],
            "valid_period": {"from": EFFECTIVE_FROM, "to": None},
            "required_facts": ["intent.preinvestment_survey", "intent.purposes"],
            "explanation_key": "explain.hf.c2.preinvestment-survey-special-route",
            "safety_critical": False,
            "product_version_ids": [c2["product_version_id"]],
        }
    )
    pack["rules"].append(
        {
            "rule_id": "hf.c2.preinvestment-survey-multiple-entries",
            "scope": "PRODUCTS",
            "stage": "HARD_FILTER",
            "priority": 80,
            "when": {
                "op": "all",
                "args": [
                    {"op": "known", "fact": "intent.preinvestment_survey"},
                    {"op": "eq", "fact": "intent.preinvestment_survey", "value": True},
                    {"op": "eq", "fact": "intent.entry_pattern", "value": "MULTIPLE"},
                ],
            },
            "effect": {
                "type": "EXCLUDE",
                "reason_code": "C2_PREINVESTMENT_SURVEY_SINGLE_ENTRY_ONLY",
            },
            "on_unknown": "NEEDS_INPUT",
            "source_refs": c2["source_refs"],
            "valid_period": {"from": EFFECTIVE_FROM, "to": None},
            "required_facts": ["intent.preinvestment_survey", "intent.entry_pattern"],
            "explanation_key": "explain.hf.c2.preinvestment-survey-multiple-entries",
            "safety_critical": False,
            "product_version_ids": [c2["product_version_id"]],
        }
    )
    pack["rules"].append(
        {
            "rule_id": "hf.c12.no-sponsor",
            "scope": "PRODUCTS",
            "stage": "HARD_FILTER",
            "priority": 80,
            "when": {
                "op": "all",
                "args": [
                    {"op": "eq", "fact": "intent.preinvestment_survey", "value": True},
                    {"op": "eq", "fact": "sponsor.type", "value": "NONE"},
                ],
            },
            "effect": {"type": "EXCLUDE", "reason_code": "C12_GUARANTOR_REQUIRED"},
            "on_unknown": "NO_EFFECT",
            "source_refs": [C12_SOURCE_ID, CLASSIFICATION_SOURCE_ID],
            "valid_period": {"from": EFFECTIVE_FROM, "to": None},
            "required_facts": ["intent.preinvestment_survey", "sponsor.type"],
            "explanation_key": "explain.hf.c12.no-sponsor",
            "safety_critical": False,
            "product_version_ids": [C12_PRODUCT_ID],
        }
    )
    RulePackPayload.model_validate(pack)
    return pack


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    source = PACKS / "rulepack-prod-037.source.json"
    rendered = json.dumps(build_source(), ensure_ascii=False, indent=2) + "\n"
    if args.check:
        if source.read_text(encoding="utf-8") != rendered:
            raise SystemExit("Sequence 37 differs from its deterministic fold")
    else:
        source.write_text(rendered, encoding="utf-8")


if __name__ == "__main__":
    main()
