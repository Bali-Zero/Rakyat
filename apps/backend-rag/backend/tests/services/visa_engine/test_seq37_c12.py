"""Regression contract for the unsigned C12 seq-37 fold."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import pytest

from backend.scripts.visa_engine import gold_coverage_eval as replay
from backend.scripts.visa_engine.compile_pack import wrap_as_unsigned_pack
from backend.scripts.visa_engine.fold_pack_seq37 import (
    C12_PAID_WORK_EXCLUDE_RULE_ID,
    C12_RULE_ID,
    C12_SOURCE_ID,
    C12_SOURCE_URL,
    CREATED_AT,
    build_source,
)
from backend.services.visa_engine.compiler import build_compiled_pack
from backend.services.visa_engine.evaluate_path import _preinvestment_tagline
from backend.services.visa_engine.models import ProductNames, RulePackPayload

WALK = (
    Path(__file__).parent
    / "gold_coverage/fixtures/walks/offshore_business_exploring_offshore_application.json"
)


@pytest.fixture(scope="module")
def compiled():
    return build_compiled_pack(
        wrap_as_unsigned_pack(
            RulePackPayload.model_validate(build_source()), observed_at=CREATED_AT
        )
    )


def _actual(
    compiled,
    monkeypatch,
    *,
    sponsor: bool | None,
    survey: bool | None = True,
    paid: bool | None = None,
    entry: str | None = "SINGLE",
    sponsor_type: str | None = None,
    purpose: str | list[str] = "INVESTMENT",
    days: int = 150,
    onshore: bool = False,
    committed: bool | None = None,
    conversion: bool = False,
):
    facts = copy.deepcopy(json.loads(WALK.read_bytes())["overrides"])
    facts["intent.stay_days"] = {"status": "KNOWN", "value": days}
    if survey is not None:
        facts["intent.preinvestment_survey"] = {"status": "KNOWN", "value": survey}
    else:
        facts.pop("intent.preinvestment_survey", None)
    facts["intent.entry_pattern"] = (
        {"status": "KNOWN", "value": entry}
        if entry
        else {"status": "UNKNOWN", "reason": "UNVERIFIED"}
    )
    if sponsor_type is not None:
        facts["sponsor.type"] = {"status": "KNOWN", "value": sponsor_type}
    facts["intent.purposes"] = {
        "status": "KNOWN",
        "value": [purpose] if isinstance(purpose, str) else purpose,
    }
    facts["family.sponsor_confirmed"] = (
        {"status": "KNOWN", "value": sponsor}
        if sponsor is not None
        else {"status": "UNKNOWN", "reason": "NOT_ASKED"}
    )
    facts["immigration.currently_in_indonesia"] = {"status": "KNOWN", "value": onshore}
    facts["process.wants_onshore_conversion"] = {"status": "KNOWN", "value": conversion}
    if committed is not None:
        facts["investment.pt_pma_committed"] = {"status": "KNOWN", "value": committed}
    facts["work.indonesia_source_compensation"] = (
        {"status": "KNOWN", "value": paid}
        if paid is not None
        else {"status": "UNKNOWN", "reason": "NOT_ASKED"}
    )
    monkeypatch.setattr(replay, "_verified_compiled_pack", lambda _: (Path("seq37"), compiled))
    return replay._evaluate(facts, "seq37-c12", as_of=CREATED_AT)["actual"]


def test_c12_contract_is_single_entry_sponsor_backed_and_unpriced():
    pack = build_source()
    product = next(p for p in pack["products"] if p["product_code"] == "C12")
    rule = next(r for r in pack["rules"] if r["rule_id"] == C12_RULE_ID)
    source = next(s for s in pack["source_records"] if s["source_record_id"] == C12_SOURCE_ID)
    assert product["pricing_key"] is None
    assert product["entry_policy"] == {"entry_count": "SINGLE"}
    assert product["stay_policy"] == {"kind": "FIXED_DAYS", "minimum_days": 60, "maximum_days": 180}
    assert source["canonical_url"] == C12_SOURCE_URL
    assert source["source_key"] == "imigrasi.go.id.c12.daftar-visa-indonesia"
    card = json.loads(
        (Path(__file__).parents[3] / "services/visa_engine/families/law/C/C12.json").read_bytes()
    )
    assert (
        source["content_sha256"] == hashlib.sha256(card["jenis_visa_verbatim"].encode()).hexdigest()
    )
    assert source["legal_period"]["from"] == "2025-06-01T00:00:00Z"
    assert source["retrieved_at"] == "2026-12-08T13:40:10Z"
    assert rule["effect"]["reason_code"] == "C12_SINGLE_ENTRY_PREINVESTMENT"
    assert rule["on_unknown"] == "NEEDS_INPUT"
    assert {a["fact"] for a in rule["when"]["args"] if "fact" in a} == set(rule["required_facts"])


def test_150_day_single_entry_preinvestment_is_c12_first_with_confirmed_sponsor(
    compiled, monkeypatch
):
    supported = _actual(compiled, monkeypatch, sponsor=True)
    denied = _actual(compiled, monkeypatch, sponsor=False)
    unknown = _actual(compiled, monkeypatch, sponsor=None)
    assert supported["candidates"] and supported["candidates"][0] == "C12", json.dumps(
        supported, indent=2
    )
    assert "C2" not in supported["candidates"]
    for actual in (denied, unknown):
        assert "C12" not in actual["candidates"]
        assert "D12" in actual["candidates"]
        assert "C2" not in actual["candidates"]
        assert actual["candidates"][0] == "D12"


@pytest.mark.parametrize("survey", [None, False])
def test_ordinary_investment_keeps_its_previous_candidates(compiled, monkeypatch, survey):
    result = _actual(compiled, monkeypatch, sponsor=False, paid=False, survey=survey)
    assert result["candidates"] == ["C2", "D12"]


@pytest.mark.parametrize("entry", ["SINGLE", "MULTIPLE"])
def test_explicit_meetings_preserve_c2_for_mixed_meeting_investment(compiled, monkeypatch, entry):
    result = _actual(
        compiled,
        monkeypatch,
        sponsor=False,
        paid=False,
        entry=entry,
        purpose=["BUSINESS_MEETINGS", "INVESTMENT"],
    )
    assert ("C2" in result["candidates"]) == (entry == "SINGLE"), result


def test_survey_with_mixed_purpose_and_unknown_entries_cannot_recommend_c2(compiled, monkeypatch):
    result = _actual(
        compiled,
        monkeypatch,
        sponsor=False,
        entry=None,
        purpose=["INVESTMENT", "BUSINESS_MEETINGS"],
    )
    assert "C2" not in result["candidates"]
    assert "intent.entry_pattern" in result["missing_facts"]


def test_explicit_absence_of_sponsor_prevents_c12_even_if_another_answer_says_yes(
    compiled, monkeypatch
):
    result = _actual(compiled, monkeypatch, sponsor=True, sponsor_type="NONE", paid=False)
    assert "C12" not in result["candidates"]


def test_c12_single_entry_and_180_day_bounds_are_strict(compiled, monkeypatch):
    multiple = _actual(compiled, monkeypatch, sponsor=True, entry="MULTIPLE")
    too_long = _actual(compiled, monkeypatch, sponsor=True, days=181)
    assert "C12" not in multiple["candidates"]
    assert multiple["candidates"][0] == "D12"
    assert "C2" not in multiple["candidates"]
    assert "C12" not in too_long["candidates"]


def test_paid_work_true_excludes_visit_routes_but_unknown_or_no_keeps_c12(compiled, monkeypatch):
    paid = _actual(compiled, monkeypatch, sponsor=True, paid=True)
    unpaid = _actual(compiled, monkeypatch, sponsor=True, paid=False)
    unknown = _actual(compiled, monkeypatch, sponsor=True)
    ordinary = _actual(
        compiled, monkeypatch, sponsor=False, paid=False, purpose="BUSINESS_MEETINGS"
    )
    assert not {"C2", "C12", "D12"}.intersection(paid["candidates"])
    assert unpaid["candidates"][0] == "C12"
    assert unknown["candidates"][0] == "C12"
    assert ordinary["candidates"] and ordinary["candidates"][0] == "C2", json.dumps(
        ordinary, indent=2
    )
    rule = next(r for r in build_source()["rules"] if r["rule_id"] == C12_PAID_WORK_EXCLUDE_RULE_ID)
    assert rule["on_unknown"] == "NO_EFFECT"


@pytest.mark.parametrize("days", [14, 60, 61, 150, 180, 181, 360, 361])
def test_only_the_sourced_initial_stay_is_supported(compiled, monkeypatch, days):
    result = _actual(compiled, monkeypatch, sponsor=True, days=days, paid=False)
    assert ("C12" in result["candidates"]) == (days <= 180)


def test_offshore_conversion_plans_and_company_commitment_are_not_c12_bans(compiled, monkeypatch):
    offshore = _actual(compiled, monkeypatch, sponsor=True, committed=True, conversion=True)
    onshore = _actual(compiled, monkeypatch, sponsor=True, onshore=True)
    assert "C12" in offshore["candidates"]
    assert "C12" not in onshore["candidates"]


def test_verified_law_overlay_preserves_both_initial_options(compiled):
    from backend.services.visa_engine.evaluate_path import _apply_law_overlay

    product = next(p for p in compiled.source_pack.payload.products if p.product_code == "C12")
    stay = product.stay_policy.model_dump(mode="json")
    display = {"product_code": "C12", "stay_policy": {"stay": dict(stay)}}
    assert _apply_law_overlay(display, product)
    assert display["stay_policy"]["stay"] == stay
    assert (stay["minimum_days"], stay["maximum_days"]) == (60, 180)


@pytest.mark.parametrize("days", [None, 60, 61, 150, 180])
def test_c12_filing_options_fit_public_text_contract(compiled, days):
    product = next(p for p in compiled.source_pack.payload.products if p.product_code == "C12")
    message = ProductNames.model_validate(_preinvestment_tagline(product, days))
    assert "60 or 180 days" in message.en
    assert "60 atau 180 hari" in message.id
    assert "Immigration decides" in message.en
    assert ("without an extension" in message.en) == (days is not None and 60 < days <= 180)
