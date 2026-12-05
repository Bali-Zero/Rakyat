"""D12 initial stay, approved extension, and exclusions at the public decision boundary."""

import json
from pathlib import Path

import pytest

from backend.scripts.visa_engine import gold_coverage_eval as replay
from backend.scripts.visa_engine.compile_pack import compile_pack_source, wrap_as_unsigned_pack
from backend.scripts.visa_engine.fold_pack_seq32 import D12_RULE_IDS
from backend.scripts.visa_engine.fold_pack_seq36 import CREATED_AT, PACKS, build_source
from backend.services.visa_engine.compiler import build_compiled_pack

SOURCE = PACKS / "rulepack-prod-036.source.json"
WALK = (
    Path(__file__).parent
    / "gold_coverage/fixtures/walks/offshore_business_exploring_offshore_application.json"
)


def test_fold_changes_only_d12_policy_and_duration_bounds():
    source = json.loads(SOURCE.read_bytes())
    assert build_source() == source
    parent = json.loads((PACKS / "rulepack-prod-035.source.json").read_bytes())
    identity = {
        "created_at",
        "created_by",
        "rule_pack_id",
        "previous_payload_sha256",
        "sequence",
        "version",
    }
    assert {k for k in source if source[k] != parent[k]} == identity | {"rules", "products"}
    assert len(source["products"]) == len(parent["products"])
    for old, new in zip(parent["products"], source["products"], strict=True):
        if old["product_code"] == "D12":
            assert new["stay_policy"]["maximum_days"] == 180
            assert new == {
                **old,
                "extension_policy": {
                    "status": "VERIFIED",
                    "allowed": True,
                    "reason_code": None,
                    "days_per_extension": 180,
                    "maximum_extensions": 1,
                },
            }
        else:
            assert old == new
    changed = []
    for old, new in zip(parent["rules"], source["rules"], strict=True):
        if old == new:
            continue
        changed.append(old["rule_id"])
        assert old["when"]["args"][-1] == {"op": "lte", "fact": "intent.stay_days", "value": 180}
        old["when"]["args"][-1]["value"] = 360
        assert old == new
    assert set(changed) == set(D12_RULE_IDS)


@pytest.fixture(scope="module")
def compiled():
    payload, report = compile_pack_source(SOURCE, observed_at=CREATED_AT)
    assert report.ok, report.errors
    return build_compiled_pack(wrap_as_unsigned_pack(payload, observed_at=CREATED_AT))


@pytest.mark.parametrize(
    ("days", "purpose", "conversion", "overstay_days", "eligible"),
    [
        (180, "INVESTMENT", False, 0, True),
        (181, "INVESTMENT", False, 0, True),
        (360, "INVESTMENT", False, 0, True),
        (361, "INVESTMENT", False, 0, False),
        (181, "TOURISM", False, 0, False),
        (181, "BUSINESS_MEETINGS", False, 0, False),
        (181, "INVESTMENT", True, 0, False),
        (181, "INVESTMENT", False, 1, False),
    ],
)
def test_public_decision(compiled, monkeypatch, days, purpose, conversion, overstay_days, eligible):
    facts = json.loads(WALK.read_bytes())["overrides"]
    facts["intent.stay_days"] = {"status": "KNOWN", "value": days}
    facts["immigration.overstay_days"] = {"status": "KNOWN", "value": overstay_days}
    facts["intent.purposes"] = {"status": "KNOWN", "value": [purpose]}
    facts["process.wants_onshore_conversion"] = {"status": "KNOWN", "value": conversion}
    monkeypatch.setattr(replay, "_verified_compiled_pack", lambda _: (SOURCE, compiled))
    actual = replay._evaluate(facts, "d12-extension", as_of=CREATED_AT)["actual"]
    assert ("D12" in actual["candidates"]) is eligible
